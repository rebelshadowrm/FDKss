"""Compact saved game-test audit results; never launch or mutate a game.

Only allowlisted aggregates and bounded diagnostic messages are emitted. Raw
evidence fields and individual Actor names are omitted. This is historical receipt
consistency, not a fresh process observation or a new capability acceptance.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

from game_test_report import RUNNER_PHASES, report

MAX_RUNS=512
MAX_ERRORS=8
MAX_ERROR_CHARS=256
FEATURES=('current_scene','application_timing','framework_timing','native_clock','scene_inventory','scene_actors',
          'scene_actor_metadata','scene_actor_spatial','known_field','sky2_title_state','external_startup_state')


def errors(values):
    if not isinstance(values,list):return ['Malformed audit error list']
    return [str(value)[:MAX_ERROR_CHARS] for value in values[:MAX_ERRORS]]


def actor_counts(snapshot):
    if snapshot is None:return dict(available=False)
    rows=snapshot['actors'];names=[row['name_hex'] for row in rows]
    nonempty=[name for name in names if name]
    lengths=[len(name)//2 for name in names]
    # The auditor validates the underlying copied schema and known class set.
    # Totals describe stored references, including pools, not active instances.
    return dict(available=True,stored_references=snapshot['actor_count'],scenes=snapshot['scene_count'],
        classes=len({row['class_name'] for row in rows}),named_references=len(nonempty),
        distinct_nonempty_names=len(set(nonempty)),duplicate_nonempty_names=len(nonempty)-len(set(nonempty)),
        name_bytes_min=min(lengths,default=0),name_bytes_max=max(lengths,default=0),
        distinct_flag_values=len({row['update_flags'] for row in rows}))


def metadata_counts(snapshot):
    if snapshot is None:return dict(available=False)
    count=snapshot['actor_count'];scenes=snapshot['scene_count'];hashes=snapshot['string_hashes']
    if (type(count) is not int or not 0<=count<=4096 or type(scenes) is not int or not 1<=scenes<=128 or
        not isinstance(hashes,list) or not 1<=len(hashes)<=2 or any(type(v) is not bool for v in hashes)):
        raise ValueError('Invalid audited metadata counts/layout')
    return dict(available=True,stored_references=count,scenes=scenes,string_hashes=list(hashes))


def durations(values):
    return dict(samples=len(values), minimum_seconds=min(values), median_seconds=round(median(values), 4),
                maximum_seconds=max(values))


def summarize_timings(rows):
    statuses = Counter()
    groups = {}
    for row in rows:
        timing = row.get('phase_timings', {'status': 'unavailable'})
        state = timing['status']
        if state not in ('recorded', 'unavailable', 'invalid'):
            raise ValueError('Unknown phase timing status')
        statuses[state] += 1
        if state != 'recorded':
            continue
        key = (timing['game'], timing['scenario'], row['status'], timing['runner_status'])
        elapsed, phases = groups.setdefault(key, ([], defaultdict(list)))
        elapsed.append(timing['seconds'])
        for phase in timing['phases']:
            phases[phase['name'], phase['status']].append(phase['seconds'])

    summaries = []
    for (game, scenario, audit_status, runner_status), (elapsed, phases) in sorted(groups.items()):
        ordered = sorted(phases, key=lambda phase: (RUNNER_PHASES.index(phase[0]), phase[1]))
        summaries.append(dict(game=game, scenario=scenario, audit_status=audit_status, runner_status=runner_status,
                              runner=durations(elapsed),
                              phases=[dict(name=name, status=status, **durations(phases[name, status]))
                                      for name, status in ordered]))
    return dict(recorded=statuses['recorded'], unavailable=statuses['unavailable'], invalid=statuses['invalid'], groups=summaries)


def summarize(audit,*,max_rows=32,with_timings=False):
    if type(max_rows) is not int or not 0<=max_rows<=64:raise ValueError('max-rows must be0..64')
    if (not isinstance(audit,dict) or audit.get('format')!='fdkss.game-test-report' or audit.get('version')!=1 or
            audit.get('status') not in ('passed','failed') or not isinstance(audit.get('runs'),list) or
            len(audit['runs'])>MAX_RUNS or not isinstance(audit.get('matrices'),list) or len(audit['matrices'])>MAX_RUNS):
        raise ValueError('Bounded version1 game-test report required')
    rows=[];features=Counter();games=Counter()
    for row in audit['runs']:
        if not isinstance(row,dict) or row.get('status') not in ('passed','failed'):
            raise ValueError('Explicit audited trial status required')
        out={key:row[key] for key in ('receipt','game','scenario','status','cleanup_verified_in_receipt') if key in row}
        error_values=row.get('errors',[row['error']] if row.get('error') else [])
        if not isinstance(error_values,list):raise ValueError('Audited trial errors must be a list')
        out['errors']=errors(error_values)
        out['errors_omitted']=max(0,len(error_values)-MAX_ERRORS)
        if with_timings:
            timing = row.get('phase_timings', {'status': 'unavailable'})
            out['timings_status'] = timing['status']
            if timing['status'] == 'invalid':
                out['timings_error'] = str(timing['error'])[:MAX_ERROR_CHARS]
        if row['status']=='passed':
            if not isinstance(row.get('game'),str) or not row['game']:raise ValueError('Accepted trial game required')
            games[row['game']]+=1
            accepted=[key for key in FEATURES if key in row]
            features.update(accepted);out['evidence']=accepted
            if 'scene_actor_metadata' in row:
                snapshot=row['scene_actor_metadata']['last']
                out['scene_actor_metadata']=metadata_counts(snapshot)
            if 'scene_actor_spatial' in row:
                snapshot=row['scene_actor_spatial']['last']
                if snapshot is None:out['scene_actor_spatial']=dict(available=False)
                else:
                    count=snapshot['actor_count'];scenes=snapshot['scene_count']
                    if type(count) is not int or not 0<=count<=4096 or type(scenes) is not int or not 1<=scenes<=128:
                        raise ValueError('Invalid audited spatial counts')
                    out['scene_actor_spatial']=dict(available=True,stored_references=count,scenes=scenes)
            if 'scene_inventory' in row:
                snapshot=row['scene_inventory']['last']
                out['scene_inventory']=dict(available=False) if snapshot is None else dict(available=True,
                    stored_references=snapshot['actor_count'],scenes=snapshot['scene_count'],classes=len(snapshot['classes']))
            if 'scene_actors' in row:out['scene_actors']=actor_counts(row['scene_actors']['last'])
        rows.append(out)
    matrices=[]
    for matrix in audit['matrices']:
        matrices.append({key:matrix[key] for key in ('receipt','status') if key in matrix})
        matrices[-1]['errors']=errors(matrix.get('errors',[]))
    status='passed' if audit['status']=='passed' and rows and not audit.get('missing_games') and all(r['status']=='passed' for r in rows) and all(m.get('status')=='passed' for m in matrices) else 'failed'
    result = dict(format='fdkss.game-test-summary',version=1,status=status,
        scope='Historical saved-receipt audit; no fresh identity or new capability acceptance. Actor totals include pools.',
        trials=len(rows),passed=sum(r['status']=='passed' for r in rows),failed=sum(r['status']=='failed' for r in rows),
        games=dict(sorted(games.items())),evidence_trials=dict(sorted(features.items())),
        missing_games=list(audit.get('missing_games',[])),
        matrices=sorted(matrices,key=lambda r:r.get('status')=='passed')[:max_rows],
        matrices_omitted=max(0,len(matrices)-max_rows),
        runs=sorted(rows,key=lambda r:r['status']=='passed')[:max_rows],runs_omitted=max(0,len(rows)-max_rows))
    if with_timings:
        result['timings'] = summarize_timings(audit['runs'])
        if result['timings']['invalid']:
            result['status'] = 'failed'
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('receipts',type=Path,nargs='+')
    parser.add_argument('--require-traces',action='store_true')
    parser.add_argument('--require-games',nargs='+',default=[])
    parser.add_argument('--max-rows',type=int,default=32,help='Show0..64 trial/matrix rows, failed rows first; totals include all audited trials')
    parser.add_argument('--timings', action='store_true', help='Summarize recorded monotonic runner phase durations')
    args=parser.parse_args()
    if len(args.receipts)>MAX_RUNS:parser.error('At most512 receipt paths')
    try:
        audited = report(args.receipts, args.require_games, args.require_traces, with_timings=args.timings)
        value = summarize(audited, max_rows=args.max_rows, with_timings=args.timings)
    except (ValueError,KeyError,TypeError,IndexError) as error:
        print(json.dumps(dict(format='fdkss.game-test-summary',version=1,status='refused',error=str(error)[:MAX_ERROR_CHARS])))
        return 2
    print(json.dumps(value,indent=2,allow_nan=False))
    return 0 if value['status']=='passed' else 1


if __name__=='__main__':raise SystemExit(main())
