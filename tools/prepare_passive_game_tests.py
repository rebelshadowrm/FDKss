"""Prepare a passive manifest from an explicitly selected existing attachment.

Only process/build/module identity is read. No engine RPC, game/window control,
attachment change or readiness/capability acceptance occurs here.
"""
import argparse
import copy
from datetime import datetime,timezone
import hashlib
import importlib
import json
import ntpath
from pathlib import Path
import sys

import live_actor_query
from actor_export_query import load_query
from game_state_trace import select_timing
from live_actor_query_report import identity_check
from passive_game_tests import validate,load_manifest,MAX_MANIFEST,MAX_CHECKS
from run_game_tests import select_profile

SCOPE='Pinned existing-session identity preparation only; readiness and active capabilities must be checked during passive execution'


def require(ok,message):
    if not ok:raise ValueError(message)


def audited_batch(path):
    """Read one complete saved batch without opening its historical processes."""
    from passive_game_report import audit,regular,load,MAX_BATCH_BYTES
    path=Path(path)
    require(not str(path).replace('/','\\').startswith(('\\\\.\\','\\\\?\\')) and not ntpath.isreserved(str(path)),
            'Regular saved batch path required')
    path=path/'result.json' if path.is_dir() else path
    evidence=audit(path)
    require(evidence['status']=='passed','Source passive batch did not pass offline audit')
    # The auditor reads its own bounded files. Reread the two files whose
    # definitions/identity we use, refusing changes between those operations.
    result,digest=load(regular(path),limit=MAX_BATCH_BYTES)
    value,raw=load_manifest(regular(path.parent/'manifest.json'))
    require(digest==evidence['sha256'] and hashlib.sha256(raw).hexdigest()==evidence['manifest_sha256'],
            'Saved batch changed after offline audit')
    return path,result,value,dict(batch_sha256=digest,manifest_sha256=evidence['manifest_sha256'])


def batch_inputs(path):
    """Only declared regular files, suitable for an owned matrix input archive."""
    from passive_game_report import regular
    path,result,value,provenance=audited_batch(path)
    files={'result.json':path,'manifest.json':regular(path.parent/'manifest.json')}
    for check in value['checks']:
        names=[check['id']+'.json']+([check['id']+'.query.json'] if check['kind']!='core' else [])
        for name in names:files[name]=regular(path.parent/name)
    return files


def reused_checks(path,game):
    """Copy audited definitions, never historical process/attachment pins."""
    path,result,value,provenance=audited_batch(path)
    sessions=[s for s in value['sessions'] if s['game']==game]
    require(len(sessions)==1,'Exactly one selected-game session required in saved batch')
    source=sessions[0];profile=select_profile(game,'core-lifecycle')
    require(result['identities'][source['id']]['sha256']==profile['sha256'],'Saved batch game build differs')
    checks=copy.deepcopy([c for c in value['checks'] if c['session']==source['id']])
    for check in checks:check['session']=game
    provenance.update(source_session=source['id'],build_sha256=profile['sha256'])
    return checks,value['budget_seconds'],provenance


def append_owned_queries(checks, definitions, game, samples, timeout, interval):
    from passive_game_report import regular

    require(len(checks) + len(definitions) <= MAX_CHECKS, 'Expected at most32 passive checks including the core check')
    sources = []
    for position, definition in enumerate(definitions, start=1):
        require(isinstance(definition, str), 'Owned query requires KIND:FILE')
        kind, separator, filename = definition.partition(':')
        require(separator and filename and kind in live_actor_query.KINDS, 'Owned query requires metadata, records or spatial followed by :FILE')
        path = regular(Path(filename))
        criteria, digest = load_query(path)
        check_id = f'{game}-{kind}-query-{position}'
        checks.append(dict(id=check_id, session=game, kind=kind, samples=samples, timeout=timeout, interval=interval,
                           criteria=criteria, max_records=0))
        sources.append(dict(check=check_id, kind=kind, path=str(path.resolve()), query_sha256=digest))
    return sources


def configuration(game,pid,mod,*,with_owned_counts=False,with_framework_timing=False,with_application_timing=False,
                  samples=None,timeout=None,interval=None,budget=None,reuse_batch=None,owned_queries=()):
    """Validate every requested check before process access or output creation."""
    require(type(with_owned_counts) is bool,'with-owned-counts must be boolean')
    require(type(owned_queries) in (list, tuple), 'Owned queries must be a list of KIND:FILE values')
    timing = select_timing(with_framework_timing,with_application_timing)
    profile=select_profile(game,'core-lifecycle');kinds=['core'];omitted=[]
    if with_owned_counts:
        for kind,(name,_) in live_actor_query.KINDS.items():
            module=importlib.import_module(name)
            if game not in module.BUILDS:omitted.append(kind);continue
            live_actor_query.binding(profile,kind) # A broken expected profile refuses.
            kinds.append(kind)
    reused=None;query_sources=[]
    if reuse_batch is not None:
        require(not with_owned_counts and not owned_queries and timing is None and all(v is None for v in (samples,timeout,interval,budget)),
                'Saved batch checks cannot be combined with check or budget overrides')
        checks,budget,reused=reused_checks(reuse_batch,game)
    else:
        samples=2 if samples is None else samples;timeout=10 if timeout is None else timeout
        interval=.2 if interval is None else interval;budget=30 if budget is None else budget
        checks=[]
        for kind in kinds:
            check=dict(id=game+'-'+kind,session=game,kind=kind,samples=samples,timeout=timeout,interval=interval)
            if kind!='core':check.update(criteria=dict(format='fdkss.actor-export-query',version=1,where={}),max_records=0)
            if kind=='core' and timing:check[timing]=True
            checks.append(check)
        if owned_queries:
            query_sources = append_owned_queries(checks, owned_queries, game, samples, timeout, interval)
    # These values exist only for offline schema validation, never as a prepared
    # manifest or a claimed process identity. Actual pins are captured below.
    session=dict(id=game,game=game,pid=1 if pid is None else pid,mod=mod,creation_filetime=1,
                 module_path='C:\\FDKss-preflight\\fdkss.dll',module_sha256='0'*64)
    validate(dict(format='fdkss.passive-game-tests',version=1,budget_seconds=budget,sessions=[session],checks=checks))
    result = dict(game=game,pid=pid,mod=mod,budget=budget,checks=checks,omitted_owned_kinds=omitted,reused_batch=reused)
    if query_sources:
        result['owned_query_sources'] = query_sources
    return result


def output_preflight(path):
    path=Path(path)
    require(not str(path).replace('/','\\').startswith(('\\\\.\\','\\\\?\\')) and not ntpath.isreserved(str(path)),
            'Regular Windows output filename required')
    require(not path.exists() and not path.is_symlink(),'Output already exists')
    require(path.parent.is_dir(),'Output parent directory must already exist')
    return path


def identify_live(pid,profile):
    from runtime_status import process_identity
    return process_identity(pid,profile)


def discover_live(profile):
    from sky2_live_backend import running
    return running((profile['executable'],))


def prepare(game,pid,mod,output,*,identify=None,discover=None,**options):
    config=configuration(game,pid,mod,**options);output=output_preflight(output)
    if identify is None:
        require(sys.platform=='win32','Windows required for identity capture')
        identify=identify_live
    profile=select_profile(game,'core-lifecycle')
    automatic=pid is None
    if automatic:
        if discover is None:
            require(sys.platform=='win32','Windows required for process discovery')
            discover=discover_live
        candidates=discover(profile)
        require(isinstance(candidates,list) and len(candidates)==1,'Exactly one running matching game required; use --pid to select explicitly')
        pid=candidates[0]
        require(type(pid) is int and 0<pid<=0xffffffff,'Discovered PID is invalid')
    before=copy.deepcopy(identify(pid,profile));identity_check(before,profile)
    require(before['pid']==pid,'Selected process PID differs')
    require(len(before['modules'])==1,'Exactly one existing FDKss module required')
    after=copy.deepcopy(identify(pid,profile));identity_check(after,profile)
    require(before==after,'Process or attachment changed during preparation')
    if automatic:
        candidates=discover(profile)
        require(isinstance(candidates,list) and len(candidates)==1 and type(candidates[0]) is int and candidates==[pid],
                'Running game selection changed during preparation')
    module=before['modules'][0]
    session=dict(id=game,game=game,pid=pid,creation_filetime=before['creation_filetime'],mod=mod,
                 module_path=module['path'],module_sha256=module['disk_sha256'])
    manifest=dict(format='fdkss.passive-game-tests',version=1,budget_seconds=config['budget'],sessions=[session],checks=config['checks'])
    validate(manifest)
    raw=(json.dumps(manifest,indent=2,allow_nan=False)+'\n').encode('utf8')
    require(len(raw)<=MAX_MANIFEST,'Prepared manifest exceeds64KiB')
    # Exclusive creation also handles a destination appearing during capture.
    with output.open('xb') as stream:stream.write(raw)
    result = dict(status='prepared',scope=SCOPE,prepared_utc=datetime.now(timezone.utc).isoformat(),game=game,reused_batch=config['reused_batch'],
                  checks=len(config['checks']),omitted_owned_kinds=config['omitted_owned_kinds'],pid_selection='sole-running-match' if automatic else 'explicit',
                  manifest=str(output),manifest_sha256=hashlib.sha256(raw).hexdigest())
    if 'owned_query_sources' in config:
        result['owned_query_sources'] = config['owned_query_sources']
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game',required=True)
    parser.add_argument('--pid',type=int,help='Explicit existing process; default requires one sole matching game')
    parser.add_argument('--mod',required=True)
    parser.add_argument('--with-owned-counts',action='store_true',help='Add only supported metadata/records/spatial count checks, selecting zero rows')
    parser.add_argument('--owned-query',action='append',default=[],help='KIND:FILE, add a saved Actor criterion with a count-only result')
    parser.add_argument('--with-framework-timing',action='store_true',help='Check native Framework timing independently alongside core progress')
    parser.add_argument('--with-application-timing',action='store_true',help='Check Nordics Application timing independently alongside core progress')
    parser.add_argument('--reuse-batch',type=Path,help='Audit a complete saved batch and reuse only this game\'s checks/budget with fresh pins')
    parser.add_argument('--samples',type=int)
    parser.add_argument('--timeout',type=float)
    parser.add_argument('--interval',type=float)
    parser.add_argument('--budget',type=float)
    parser.add_argument('--output',type=Path,help='New passive manifest; parent directory must exist')
    parser.add_argument('--plan',action='store_true',help='Offline check selection only; no identity capture or manifest write')
    args=parser.parse_args()
    options=dict(with_owned_counts=args.with_owned_counts,with_framework_timing=args.with_framework_timing,
                 with_application_timing=args.with_application_timing,
                 samples=args.samples,timeout=args.timeout,interval=args.interval,budget=args.budget,reuse_batch=args.reuse_batch,
                 owned_queries=args.owned_query)
    try:
        if args.plan:
            config=configuration(args.game,args.pid,args.mod,**options)
            if args.output is not None:output_preflight(args.output)
            result=dict(status='planned',scope=SCOPE,game=args.game,checks=[c['kind'] for c in config['checks']],
                        omitted_owned_kinds=config['omitted_owned_kinds'],budget_seconds=config['budget'],reused_batch=config['reused_batch'],
                        pid_selection='sole-running-match' if args.pid is None else 'explicit')
            for mode in ('framework_timing','application_timing'):
                if any(check.get(mode) is True for check in config['checks']):result[mode]=True
            if 'owned_query_sources' in config:
                result['owned_query_sources'] = config['owned_query_sources']
        else:
            require(args.output is not None,'New output manifest required')
            result=prepare(args.game,args.pid,args.mod,args.output,**options)
    except (OSError,ValueError,TypeError,KeyError) as error:
        print(json.dumps(dict(status='refused',reason=str(error))));return 2
    print(json.dumps(result,allow_nan=False));return 0


if __name__=='__main__':raise SystemExit(main())
