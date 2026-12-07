"""Replay saved external stored-state receipts; no process or native API reads."""
import argparse,json
from pathlib import Path
from memory_state_trace import validate_limits,snapshot,wire,matches,compact,identity_digest,trace_version,SCOPE,MAX_BYTES
from live_actor_query_report import fields,load,identity_check,number
from passive_game_report import regular,timestamp,equal
from run_game_tests import select_profile

def require(ok,message):
    if not ok:raise ValueError(message)

def check(value):
    required='format version game status scope started_utc completed_utc seconds limits owner_progress_tested native_api_tested identity observations gaps summary'
    require(isinstance(value,dict),'Invalid stored-state receipt')
    if value.get('status') not in ('stored-recorded','stored-condition-met'):
        return dict(status='failed',observation_status=value.get('status') if isinstance(value.get('status'),str) and value['status'] in ('running','timed-out','refused','interrupted') else 'invalid',scope=SCOPE,error='Stored trace is not a complete success; no subset promotion')
    fields(value,required)
    require(value['format']=='fdkss.memory-state-trace' and type(value['version']) is int and value['scope']==SCOPE,
            'Invalid stored-state format/scope')
    require(value['owner_progress_tested'] is False and value['native_api_tested'] is False,'Stored reads cannot assert native/owner acceptance')
    profile=select_profile(value['game'],'core-lifecycle');limits=value['limits']
    expected=validate_limits(limits,profile)
    framework = limits.get('framework_timing',False)
    application = limits.get('application_timing',False)
    require(value['version']==trace_version(limits),'Stored version differs from selected fields')
    require(equal(limits,expected),'Stored limits differ')
    identity_check(value['identity'],profile,require_attachment=False);digest=identity_digest(value['identity'])
    timestamp(value['started_utc']);timestamp(value['completed_utc'])
    require(number(value['seconds']) and value['seconds']<=round(limits['timeout_seconds'],4),'Stored receipt exceeds its deadline')
    observations=value['observations'];gaps=value['gaps']
    require(isinstance(observations,list) and isinstance(gaps,list) and 1<=len(observations)+len(gaps)<=240,'Stored event bounds differ')
    events=[]
    for kind,rows in [('observation',observations),('gap',gaps)]:
        previous=-1
        for row in rows:
            fields(row,'elapsed_seconds before after identity_before identity_after'+(' reason' if kind=='gap' else ''))
            elapsed=row['elapsed_seconds']
            require(number(elapsed) and elapsed>previous and elapsed<=value['seconds'],'Invalid stored event times')
            require(row['identity_before']==row['identity_after']==digest,'Stored process/image/module bracket differs')
            previous=elapsed
            for key in ('before','after'):
                if kind=='observation' or row[key] is not None:snapshot(row[key],profile,framework,application)
            if kind=='observation':require(wire(row['before'],profile)==wire(row['after'],profile),'Stored observation source changed')
            else:
                require(isinstance(row['reason'],str) and 0<len(row['reason'])<=256,'Invalid stored transition reason')
                require(row['before'] is None or row['after'] is None or wire(row['before'],profile)!=wire(row['after'],profile),'Stored gap contains an unchanged pair')
            events.append((elapsed,kind,row))
    events.sort(key=lambda row:row[0]);require(len({r[0] for r in events})==len(events),'Stored event order is ambiguous')
    streak=0;last=None
    for index,(_,kind,row) in enumerate(events):
        if kind=='gap':streak=0
        else:
            last=snapshot(row['after'],profile,framework,application);streak=streak+1 if matches(last,limits) else 0
        require(streak<limits['samples'] or index==len(events)-1,'Stored trace continues after its stopping condition')
    require(streak>=limits['samples'],'Stored condition lacks consecutive observations')
    target=any(limits[k] is not None for k in ('state_id','scene_identifier','map_id'))
    require(value['status']==('stored-condition-met' if target else 'stored-recorded'),'Stored status differs from requested condition')
    expected=dict(stored_observations=len(observations),transition_gaps=len(gaps),consecutive_matches=streak,last=compact(last))
    require(equal(value['summary'],expected),'Stored summary differs from replay')
    return dict(status='passed',game=profile['id'],observation_status=value['status'],stored_observations=len(observations),transition_gaps=len(gaps),
                scope=SCOPE,owner_progress_tested=False,native_api_tested=False,attachment_observed=bool(value['identity']['modules']),last=compact(last),
                timing='Recorded rounded monotonic cells; no sub-resolution deadline or polling cadence proof')

def audit(path):
    result=dict(receipt=str(path),status='failed',scope=SCOPE)
    try:
        value,digest=load(regular(Path(path)),limit=MAX_BYTES);result.update(check(value),sha256=digest)
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,OverflowError,RecursionError,AssertionError):
        result['error']='Malformed or inconsistent external stored-state receipt'
    return result

def report(paths):
    require(1<=len(paths)<=64,'Expected1..64 stored-state receipts');rows=[];seen_paths=set();seen_hashes=set()
    for path in paths:
        result=audit(path);resolved=Path(path).resolve()
        if resolved in seen_paths or result.get('sha256') in seen_hashes:result.update(status='failed',error='Duplicate stored-state capture')
        seen_paths.add(resolved)
        if result.get('sha256'):seen_hashes.add(result['sha256'])
        rows.append(result)
    return dict(format='fdkss.memory-state-report',version=1,status='passed' if all(r['status']=='passed' for r in rows) else 'failed',scope=SCOPE,receipts=rows)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('receipts',nargs='+',type=Path);args=parser.parse_args()
    try:value=report(args.receipts)
    except ValueError as error:parser.error(str(error))
    print(json.dumps(value,indent=2));return 0 if value['status']=='passed' else 1

if __name__=='__main__':raise SystemExit(main())
