"""Audit saved passive batches without opening games or displaying Actor values."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import struct

import application_state
import current_scene
import game_state_trace as core
import runtime_status
from passive_game_tests import load_manifest,validate,pinned_identity,SCOPE as PASSIVE_SCOPE
from live_actor_query_report import load,fields,identity_check,number,digest,check as check_query,MAX_BYTES
from verify_framework_restoration import PROFILES as FRAMEWORKS

MAX_BATCH_BYTES=2*1024*1024
SCOPE='Saved passive-batch consistency only; no fresh observation, authentication, native acceptance, current process lease or owned-launch cleanup'


class AuditError(ValueError):
    pass


def require(ok,message):
    if not ok:raise AuditError(message)


def equal(a,b):
    """Reject numeric booleans and preserve recorded floating-point signs."""
    if type(a) is not type(b):return False
    if isinstance(a,dict):return a.keys()==b.keys() and all(equal(a[k],b[k]) for k in a)
    if isinstance(a,list):return len(a)==len(b) and all(equal(x,y) for x,y in zip(a,b))
    if type(a) is float:return struct.pack('<d',a)==struct.pack('<d',b)
    return a==b


def timestamp(value):
    require(isinstance(value,str) and len(value)<=64,'Invalid recorded timestamp')
    parsed=datetime.fromisoformat(value)
    require(parsed.utcoffset() is not None,'Timestamp lacks timezone')


def regular(path):
    path=Path(path)
    require(path.is_file() and not path.is_symlink(),'Regular local receipt file required')
    return path


def canonical_api(api,profile,scene,native=None,timing=None):
    # Reuse the actual status/scalar codecs with a file-only response provider.
    # No pipe, process helper, raw original or game is opened by this callback.
    values={runtime_status.STATUS_LUA:api['observation']}
    for source,field in [(runtime_status.STATE_LUA,'application_state'),(runtime_status.VIEWPORT_LUA,'application_viewport')]:
        values[source]=api[field]['snapshot'] if native is None else native.get(field,{}).get('snapshot')
    if scene:values[runtime_status.CURRENT_SCENE_LUA]=api['current_scene']['snapshot'] if native is None else native['current_scene']
    if timing=='framework_timing':values[runtime_status.FRAMEWORK_TIMING_LUA]=api[timing]['snapshot']
    if timing=='application_timing':values[runtime_status.TIMING_LUA]=api[timing]['snapshot']
    return runtime_status.capture(lambda source:json.dumps(values[source],allow_nan=False),profile,True,True,scene,
                                  with_framework_timing=timing=='framework_timing',with_application_timing=timing=='application_timing')


def check_framework(value,profile,identity):
    keys='root table owner_thread atomic'
    if profile['family']!='sky':keys+=' frame_body_sha256 entry_jump original_tail_matches body_bytes'
    fields(value,keys)
    for key in ('root','table'):
        text=value[key]
        require(isinstance(text,str) and re.fullmatch('0x[0-9a-f]{1,12}',text) is not None and
                0x10000<=int(text,16)<=0x7fffffffffff and int(text,16)%8==0,'Invalid saved Framework pointer context')
    require(value['atomic'] is False,'Framework copy claims atomicity')
    if profile['family']!='sky':
        contract=FRAMEWORKS[profile['executable']]
        require(value['table']==hex(identity['image_base']+contract['table']) and
                digest(value['frame_body_sha256']) and type(value['body_bytes']) is int and
                value['body_bytes']==contract['body_bytes'],'Saved Framework table/body contract differs')
    elif profile['id']=='sky2':
        require(value['table']==hex(identity['image_base']+0xb1ad08),'Saved Sky2 Framework table differs')


def check_core_trace(value,profile,check,identity,limit,mod):
    timing=core.select_timing(check.get('framework_timing',False),check.get('application_timing',False))
    required='format version game status started_utc observations transitions gaps condition scope identity completed_utc seconds summary'
    fields(value,required+(' limits' if timing else ''))
    require(value['format']=='fdkss.game-state-trace' and type(value['version']) is int and value['version']==core.TIMING_VERSIONS[timing] and
            value['game']==profile['id'] and value['status']=='passed','Core trace is incomplete or differs from manifest')
    identity_check(value['identity'],profile);require(equal(value['identity'],identity),'Core identity differs from batch')
    scene=check.get('current_scene',False) or check.get('scene_identifier') is not None
    condition=dict(state_id=check.get('state_id'),consecutive_samples=check['samples'])
    if scene:condition.update(current_scene=True,scene_identifier=check.get('scene_identifier'))
    if timing:condition[timing]=True
    require(equal(value['condition'],condition),'Core condition differs from declared check')
    if timing:
        require(equal(value['limits'],dict(timeout_seconds=limit,interval_seconds=check['interval'])),
                'Core timing limits differ from declared allocation')
    expected_scope=core.trace_scope(scene,timing)
    require(value['scope']==expected_scope,'Unknown core scope')
    timestamp(value['started_utc']);timestamp(value['completed_utc'])
    require(number(value['seconds']) and value['seconds']<=round(limit,4),'Core trace exceeds recorded allocation')
    observations,gaps=value['observations'],value['gaps']
    require(isinstance(observations,list) and isinstance(gaps,list) and 1<=len(observations)+len(gaps)<=240,'Invalid core event bounds')
    events=[]
    for label,rows in [('observation',observations),('gap',gaps)]:
        previous=-1
        for row in rows:
            required='elapsed_seconds '+('evidence' if label=='observation' else 'reason')
            if timing and label=='gap' and timing in row:
                core.timing_reader(timing).validate_gap(row[timing],profile)
                required+=' '+timing
            fields(row,required)
            elapsed=row['elapsed_seconds']
            require(number(elapsed) and previous<=elapsed<=value['seconds'],'Invalid core event time')
            previous=elapsed
            if label=='gap':require(isinstance(row['reason'],str) and 0<len(row['reason'])<=1024,'Invalid core gap reason')
            events.append((elapsed,label,row))
    require(len({t for t,_,_ in events})==len(events),'Ambiguous legacy core event ordering')
    events.sort(key=lambda row:row[0]);last=None;streak=0;transitions=[];verified=0
    expected_native={'framework'}
    if profile['executable'] in application_state.PROFILES:expected_native.add('application_state')
    if profile['id']=='kyoto':expected_native.add('application_viewport')
    if scene:expected_native.add('current_scene')
    for elapsed,label,row in events:
        if label=='gap':streak=0;continue
        e=row['evidence'];fields(e,'api independent_before independent_after atomic'+(' '+timing+'_comparison' if timing else ''))
        require(e['atomic'] is False,'Core evidence claims atomicity')
        api=e['api'];fields(api['observation'],'build_sha256 capabilities updates mods')
        fields(api['observation']['updates'],'source thread count delta_seconds')
        canonical=canonical_api(api,profile,scene,timing=timing)
        timestamp(api['observed_utc'])
        require(set(api)==set(canonical) and equal({k:v for k,v in api.items() if k!='observed_utc'},
                                                 {k:v for k,v in canonical.items() if k!='observed_utc'}),'Core API schema/capabilities differ')
        require(mod in api['observation']['mods'],'Requested mod absent from core sample')
        before,after=e['independent_before'],e['independent_after']
        for native in (before,after):
            fields(native,' '.join(sorted(expected_native)));canonical_api(api,profile,scene,native)
            check_framework(native['framework'],profile,identity)
        require(equal(before['framework'],after['framework']),'Framework changed across recorded observation')
        core.check_core(api,before['framework'],after['framework'],profile)
        for field in ('application_state','application_viewport'):
            if field in before:application_state.compare(before[field],api[field]['snapshot'],after[field])
        if scene:current_scene.compare(before['current_scene'],api['current_scene']['snapshot'],after['current_scene'],profile)
        if timing:core.check_timing(e,profile,timing)
        current=core.compact(e)
        if last is not None:
            require(current['owner_thread']==last['owner_thread'] and current['update_count']>=last['update_count'],'Core owner changed or progress regressed')
        changed={k:v for k,v in current.items() if k!='update_count' and (last is None or not equal(last[k],v))}
        if changed:transitions.append(dict(elapsed_seconds=elapsed,values=changed))
        matches=check.get('state_id') is None or current['application_state']==dict(state_id=check['state_id'])
        if check.get('scene_identifier') is not None:
            matches=matches and current['current_scene'] is not None and current['current_scene']['value']==check['scene_identifier']
        advancing=last is None or current['update_count']>last['update_count']
        streak=streak+1 if matches and advancing else 0;last=current;verified+=1
        require(streak<check['samples'] or row is observations[-1] and row is events[-1][2],'Core trace continues after its successful stopping condition')
    expected=dict(verified_samples=verified,transition_gaps=len(gaps),consecutive_matches=streak,last=last)
    require(streak>=check['samples'] and equal(value['summary'],expected) and equal(value['transitions'],transitions),'Core summary/transitions disagree with replay')
    result=dict(observations=verified,transition_gaps=len(gaps),condition_met=True,legacy_core_limits_recorded=False)
    if timing:result.update({timing+'_comparisons':verified,'deadline_limits_recorded':True})
    return result


def audit(path):
    path=Path(path);path=path/'result.json' if path.is_dir() else path
    result=dict(receipt=str(path),status='failed',scope=SCOPE)
    try:
        value,digest=load(regular(path),limit=MAX_BATCH_BYTES)
        require(isinstance(value,dict),'Invalid passive batch')
        status=value.get('status')
        result['reported_status']=status if isinstance(status,str) and status in ('passed','stopped','refused','budget-exhausted','interrupted','failed','running') else 'invalid'
        require(value.get('status')=='passed','Passive batch is not a complete pass; no subset promotion')
        fields(value,'format version scope status started_utc manifest_sha256 checks identities budget_seconds lifecycle completed_utc seconds planned_checks remaining_checks')
        require(value['format']=='fdkss.passive-game-test-result' and type(value['version']) is int and value['version']==1 and value['scope']==PASSIVE_SCOPE,'Unsupported passive batch format/scope')
        require(value['lifecycle']=='Existing sessions are preserved; no detach/exit/save restoration is performed','Unknown passive lifecycle declaration')
        manifest_path=regular(path.parent/'manifest.json');manifest,raw=load_manifest(manifest_path);selected=validate(manifest)
        require(hashlib.sha256(raw).hexdigest()==value['manifest_sha256'],'Passive manifest bytes differ')
        require(equal(value['budget_seconds'],manifest['budget_seconds']) and number(value['seconds']) and value['seconds']<=round(manifest['budget_seconds'],4),'Passive budget differs or was exceeded')
        timestamp(value['started_utc']);timestamp(value['completed_utc'])
        checks=value['checks'];require(isinstance(checks,list) and len(checks)==len(manifest['checks']) and type(value['planned_checks']) is int and value['planned_checks']==len(checks) and type(value['remaining_checks']) is int and value['remaining_checks']==0,'Incomplete declared passive checks')
        require(isinstance(value['identities'],dict) and set(value['identities'])==set(selected),'Passive identity set differs')
        for key,(session,profile) in selected.items():
            idn=value['identities'][key];pinned_identity(session,profile,lambda *args:idn)
        summaries=[];sample_seconds=0
        for row,check in zip(checks,manifest['checks']):
            fields(row,'id session kind receipt sha256 outcome timeout_seconds status')
            require(all(equal(row[k],check[k]) for k in ('id','session','kind')) and row['status']=='passed' and row['receipt']==check['id']+'.json','Passive check order/declaration differs')
            limit=row['timeout_seconds'];require(number(limit) and .1<=limit<=check['timeout'] and limit<=manifest['budget_seconds'],'Invalid passive check time allocation')
            require(limit<=manifest['budget_seconds']-sample_seconds+.00005*len(summaries)+1e-12,'Allocation cannot fit after preceding sequential samples')
            child_path=regular(path.parent/row['receipt']);child,child_hash=load(child_path,limit=MAX_BYTES)
            require(child_hash==row['sha256'] and row['outcome']==child['status'],'Passive child hash/outcome differs')
            session,profile=selected[check['session']];idn=value['identities'][check['session']]
            identity_check(child['identity'],profile);require(equal(child['identity'],idn),'Sampler identity differs from batch')
            require(number(child['seconds']),'Invalid sampler duration')
            if check['kind']=='core':summary=check_core_trace(child,profile,check,idn,limit,session['mod'])
            else:
                request_path=regular(path.parent/(check['id']+'.query.json'))
                canonical=json.dumps(check['criteria'],separators=(',',':'),allow_nan=False).encode('utf8')
                with request_path.open('rb') as stream:query_raw=stream.read(8193)
                require(query_raw==canonical and hashlib.sha256(query_raw).hexdigest()==child['query_sha256'],'Canonical query bytes differ from manifest')
                summary=check_query(child)
                require(child['kind']==check['kind'] and child['game']==profile['id'] and child['mod']==session['mod'] and
                        equal(child['criteria'],check['criteria']) and equal(child['max_records'],check['max_records']) and child['condition']['consecutive_samples']==check['samples'],'Query differs from passive check')
                require(child['status'] in ('observed','condition-met'),'Passive query did not meet its condition')
                require(number(child['seconds']) and child['seconds']<=round(limit,4),'Query exceeds passive allocation')
                if child['version']==2:
                    require(equal(child['limits']['timeout_seconds'],limit) and equal(child['limits']['interval_seconds'],check['interval']),'Query recorded limits differ from passive allocation')
            checked=dict(id=check['id'],game=profile['id'],kind=check['kind'],sha256=child_hash,observations=summary['observations'],transition_gaps=summary['transition_gaps'],
                         deadline_limits_recorded=summary.get('deadline_limits_recorded',False))
            if check['kind']!='core':
                checked.update(available=summary['available'],stored_references=child['summary']['last']['stored_references'],matched_references=summary['matched_references'])
            else:
                for key in ('framework_timing_comparisons','application_timing_comparisons'):
                    if key in summary:checked[key]=summary[key]
            summaries.append(checked)
            sample_seconds+=child['seconds']
        require(sample_seconds<=value['seconds']+.00005*(len(checks)+1)+1e-12,'Sequential sampler durations exceed batch duration')
        result.update(status='passed',sha256=digest,manifest_sha256=value['manifest_sha256'],games=sorted({s['game'] for s,_ in selected.values()}),sessions=len(selected),checks=summaries,
                      observations=sum(r['observations'] for r in summaries),legacy_core_limits_recorded=False,
                      lifecycle='Existing-session scope; no owned-launch exit/save restoration inferred',timing='Recorded rounded monotonic times and linked allocations only; no sub-resolution deadline or polling-cadence proof')
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,RecursionError,AssertionError) as error:
        result['error']=str(error) if isinstance(error,AuditError) else 'Malformed or inconsistent passive batch'
    return result


def report(paths):
    require(isinstance(paths,list) and 1<=len(paths)<=64,'Expected1..64 saved passive batches')
    rows=[];seen_paths=set();seen_hashes=set()
    for path in paths:
        normalized=Path(path);normalized=normalized/'result.json' if normalized.is_dir() else normalized
        resolved=normalized.resolve();row=audit(path)
        if resolved in seen_paths or row.get('sha256') in seen_hashes:
            row.update(status='failed',error='Duplicate saved batch capture')
        seen_paths.add(resolved)
        if row.get('sha256') is not None:seen_hashes.add(row['sha256'])
        rows.append(row)
    return dict(format='fdkss.passive-game-test-report',version=1,status='passed' if all(r['status']=='passed' for r in rows) else 'failed',scope=SCOPE,
                batches=rows,passed=sum(r['status']=='passed' for r in rows),failed=sum(r['status']!='passed' for r in rows))


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('batches',nargs='+',type=Path);args=parser.parse_args()
    try:result=report(args.batches)
    except ValueError as error:result=dict(status='failed',scope=SCOPE,error=str(error))
    print(json.dumps(result,indent=2,allow_nan=False));return 0 if result['status']=='passed' else 1


if __name__=='__main__':raise SystemExit(main())
