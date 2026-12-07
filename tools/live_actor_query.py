"""Read a bounded projection of existing owned Actor snapshot APIs.

One read-only Lua request, no export cache, injection, input or native receiver
call. Independent memory projections and core owner/progress validate each read.
"""
import argparse
import copy
from datetime import datetime,timezone
import hashlib
import importlib
import json
import math
from pathlib import Path
import re
import struct
import sys
import time

from application_state import ObservationTransition
from actor_export_query import compile_predicate,select_rows,count_matches,load_query
import runtime_status

KINDS={'metadata':('scene_actor_metadata','scene_actor_metadata_snapshot'),
       'records':('scene_actors','scene_actors_snapshot'),
       'spatial':('scene_actor_spatial','scene_actor_spatial_snapshot')}
MAX_RECORDS=16
MAX_REPLY_BYTES=12288
SCOPE='Independent non-atomic query projections only; no full-snapshot stability, gameplay, retained identity, all-writer or lifetime proof'


def binding(profile,kind):
    if kind not in KINDS:raise ValueError('Unknown owned Actor query kind')
    module=importlib.import_module(KINDS[kind][0]);module.validate(None,profile)
    return module


def project(snapshot,profile,kind,spec,maximum=0):
    if type(maximum) is not int or not 0<=maximum<=MAX_RECORDS:raise ValueError('Live max-records must be 0..16')
    snapshot=binding(profile,kind).validate(snapshot,profile)
    predicate,_=compile_predicate(spec,kind,profile['id'])
    return select_rows(snapshot,predicate,max_records=maximum)


def literal(value):return json.dumps(value,ensure_ascii=True,separators=(',',':'))


def bound_expression(field,operator,value):
    # Stored operands are float32. For an integer rounded toward a float32 grid
    # point by binary64 conversion, exclude that endpoint when necessary. No
    # other float32 lies inside this much smaller binary64 rounding interval.
    number=float(value)
    if type(value) is int:
        if operator=='>=' and number<value:operator='>'
        if operator=='<=' and number>value:operator='<'
    return field+operator+repr(number)


def build_source(profile,kind,spec,maximum=0):
    module=binding(profile,kind);project(None,profile,kind,spec,maximum)
    from scene_inventory import PROFILES
    own=module.PROFILES[profile['id']]
    hashes=[s['has_hash'] for s in own['strings']] if kind=='metadata' else []
    terms=[];where=spec['where']
    if 'class_name' in where:terms.append('r.class_name=='+literal(where['class_name']))
    if 'flags' in where:
        flags=where['flags'];terms.append('(r.update_flags & '+str(flags['mask'])+')=='+str(flags['value']))
    if 'stored_string' in where:
        term=where['stored_string'];field='r.strings['+str(term['slot'])+']' if kind=='metadata' else 'r'
        raw=field+('.hex' if kind=='metadata' else '.name_hex')
        if 'hex_equals' in term:terms.append(raw+'=='+literal(term['hex_equals']))
        if 'hex_contains' in term:terms.append('contains('+raw+','+literal(term['hex_contains'])+')')
        if 'hash_equals' in term:terms.append(field+('.hash' if kind=='metadata' else '.name_hash')+'=='+str(term['hash_equals']))
    for name in ('translation','rotation_xyzw'):
        if name not in where:continue
        term=where[name];field='r.'+name+'['+str(term['component'])+']'
        if 'bits_le' in term:terms.append("hex(string.pack('<I4',float32_word("+field+')))=='+literal(term['bits_le']))
        for key,operator in [('min','>='),('max','<=')]:
            if key in term:terms.append(bound_expression(field,operator,term[key]))
    from export_scene_actor_spatial import FLOAT32_WIRE
    values=dict(__FDK_QUERY_FLOAT_WIRE__=FLOAT32_WIRE if kind=='spatial' else '',
        __FDK_QUERY_KIND__=literal(kind),__FDK_QUERY_BUILD__=literal(profile['sha256']),
        __FDK_QUERY_FUNCTION__=KINDS[kind][1],__FDK_QUERY_LIMIT__=str(maximum),
        __FDK_QUERY_HASHES__='{'+','.join('true' if v else 'false' for v in hashes)+'}',
        __FDK_QUERY_CLASSES__='{'+','.join('['+literal(name)+']=true' for name in sorted(set(PROFILES[profile['id']]['actor_classes'].values())))+'}',
        __FDK_QUERY_CAP_PATTERN__=literal('"'+KINDS[kind][0]+'"%s*:%s*true%s*[,}]'),
        __FDK_QUERY_PREDICATE__=' and '.join('('+term+')' for term in terms) or 'true',
        __FDK_QUERY_STATUS__=runtime_status.STATUS_LUA)
    template=Path(__file__).with_suffix('.lua').read_text(encoding='utf8')
    result=re.sub(r'__FDK_QUERY_[A-Z_]+__',lambda match:values[match[0]],template)
    if len(result.encode('ascii'))>32768:raise ValueError('Generated query exceeds source bound')
    return result


def wire(kind,projection):
    rows=[]
    for entry in projection['records']:
        r=entry['value'];n=entry['source_ordinal']
        if kind=='spatial':row=[n,r['class_name'],struct.pack('<7f',*r['translation'],*r['rotation_xyzw']).hex()]
        elif kind=='metadata':row=[n,r['class_name'],r['update_flags'],[[s['hex'],s['hash']] for s in r['strings']]]
        else:row=[n,r['class_name'],r['name_hex'],r['name_hash'],r['update_flags']]
        rows.append(row)
    return dict(available=projection['available'],source_count=projection['stored_references'],scene_count=projection['scene_count'],
        matched_count=projection['matched_references'],records=rows,atomic=False)


def decode_projection(value,profile,kind,maximum):
    if type(maximum) is not int or not 0<=maximum<=MAX_RECORDS:raise ValueError('Live max-records must be 0..16')
    module=binding(profile,kind)
    if not isinstance(value,dict) or set(value)!={'available','source_count','scene_count','matched_count','records','atomic'} or type(value['available']) is not bool or value['atomic'] is not False:
        raise ValueError('Invalid query projection envelope')
    rows=value['records']
    if not isinstance(rows,list):raise ValueError('Invalid selected query records')
    if not value['available']:
        if rows or any(value[k] is not None for k in ('source_count','scene_count','matched_count')):raise ValueError('Absent query contains counts/records')
        return dict(available=False,stored_references=None,scene_count=None,matched_references=None,records=[],omitted_records=None)
    source=value['source_count'];scenes=value['scene_count'];matched=value['matched_count']
    if (type(source) is not int or not 0<=source<=4096 or type(matched) is not int or not 0<=matched<=source or
            type(scenes) is not int or not 1<=scenes<=128 or len(rows)!=min(maximum,matched)):
        raise ValueError('Query projection counts/selection bounds differ')
    copies=[];ordinals=[]
    for r in rows:
        width=3 if kind=='spatial' else 4 if kind=='metadata' else 5
        if not isinstance(r,list) or len(r)!=width or type(r[0]) is not int or not 1<=r[0]<=source or ordinals and r[0]<=ordinals[-1]:raise ValueError('Selected query row/ordinal differs')
        ordinals.append(r[0])
        if kind=='spatial':
            if not isinstance(r[2],str) or re.fullmatch('[0-9a-f]{56}',r[2]) is None:raise ValueError('Invalid selected float32 bits')
            numbers=struct.unpack('<7f',bytes.fromhex(r[2]));row=dict(class_name=r[1],translation=list(numbers[:3]),rotation_xyzw=list(numbers[3:]))
        elif kind=='metadata':
            if not isinstance(r[3],list) or any(not isinstance(s,list) or len(s)!=2 for s in r[3]):raise ValueError('Invalid selected string slots')
            row=dict(class_name=r[1],update_flags=r[2],strings=[dict(hex=s[0],hash=s[1]) for s in r[3]])
        else:row=dict(class_name=r[1],name_hex=r[2],name_hash=r[3],update_flags=r[4])
        copies.append(row)
    snapshot=dict(actor_count=len(copies),scene_count=scenes,actors=copies,atomic=False)
    if kind=='metadata':snapshot['string_hashes']=[s['has_hash'] for s in module.PROFILES[profile['id']]['strings']]
    validated=module.validate(snapshot,profile)
    return dict(available=True,stored_references=source,scene_count=scenes,matched_references=matched,
        records=[dict(source_ordinal=n,value=r) for n,r in zip(ordinals,validated['actors'])],omitted_records=matched-len(copies))


def capture(query,profile,kind,spec,maximum=0):
    source=build_source(profile,kind,spec,maximum);reply=query(source)
    if not isinstance(reply,str) or len(reply.encode('utf8'))>MAX_REPLY_BYTES:raise ValueError('Query reply exceeds bound')
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:raise ValueError('Duplicate query reply field')
            result[k]=v
        return result
    try:value=json.loads(reply,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(ValueError('Nonfinite query reply')))
    except (ValueError,UnicodeError,RecursionError) as error:raise ValueError('Invalid bounded query JSON reply') from error
    if not isinstance(value,dict) or set(value)!={'status','projection'}:raise ValueError('Invalid query reply shape')
    status=runtime_status.validate(value['status'],profile)
    if status['observation']['capabilities'].get(KINDS[kind][0]) is not True or not status['ready']:raise ValueError('Required query capability/owner readiness missing')
    return dict(projection=decode_projection(value['projection'],profile,kind,maximum),status=status,
        lua_source_sha256=hashlib.sha256(source.encode('ascii')).hexdigest(),reply_bytes=len(reply.encode('utf8')))


def checked_sample(query,independent,framework,profile,kind,spec,maximum=0):
    return checked_projection_sample(query,lambda:project(independent(),profile,kind,spec,maximum),
                                     framework,profile,kind,spec,maximum)


def independent_projection_from(process,profile,kind,spec,maximum=0):
    """Traverse the complete pinned tree; copy only predicate/selected fields.

    Structural reads and every consumed field retain the inventory rereads.
    Unselected fields are outside this independent projection's claim; the
    native snapshot and generated Lua still validate all their source rows.
    """
    from actor_fields import copy_row
    from scene_inventory import capture_from as inventory_from
    module=binding(profile,kind);project(None,profile,kind,spec,maximum)
    own=module._profile(profile);predicate,_=compile_predicate(spec,kind,profile['id'])
    ordinal=0;matches=0;selected=[];ordinals=[];where=spec['where']
    def actor_copy(actor,class_name,raw,require):
        nonlocal ordinal,matches
        ordinal+=1
        if 'class_name' in where and class_name!=where['class_name']:return
        partial=copy_row(kind,own,actor,class_name,raw,require,where=where)
        if not predicate(partial):return
        matches+=1
        if len(selected)<maximum:
            row=copy_row(kind,own,actor,class_name,raw,require)
            # A second field read may have crossed a transition. Use the same
            # tracked-source refusal path before accepting the selected row.
            require(predicate(row),'Selected Actor no longer matches predicate')
            selected.append(row);ordinals.append(ordinal)
    tree=inventory_from(process,profile,actor_copy=actor_copy)
    if tree is None:return select_rows(None,predicate,max_records=maximum)
    snapshot=dict(actor_count=len(selected),scene_count=tree['scene_count'],actors=selected,atomic=False)
    if kind=='metadata':snapshot['string_hashes']=[slot['has_hash'] for slot in own['strings']]
    rows=module.validate(snapshot,profile)['actors']
    return dict(available=True,stored_references=tree['actor_count'],scene_count=tree['scene_count'],matched_references=matches,
                records=[dict(source_ordinal=n,value=row) for n,row in zip(ordinals,rows)],omitted_records=matches-len(rows))


def independent_projection(pid,profile,kind,spec,maximum=0):
    # Refuse invalid/unsupported queries before opening a process.
    project(None,profile,kind,spec,maximum)
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as process:return independent_projection_from(process,profile,kind,spec,maximum)


def checked_projection_sample(query,independent,framework,profile,kind,spec,maximum=0):
    from game_state_trace import check_core
    core_before=framework();before=decode_projection(wire(kind,independent()),profile,kind,maximum)
    api=capture(query,profile,kind,spec,maximum)
    after=decode_projection(wire(kind,independent()),profile,kind,maximum);core_after=framework()
    check_core(api['status'],core_before,core_after,profile)
    if wire(kind,before)!=wire(kind,after):raise ObservationTransition('Declared Actor query projection changed around API read')
    if wire(kind,before)!=wire(kind,api['projection']):raise AssertionError('Actor query API differs from stable independent projection')
    return dict(before=before,api=api['projection'],after=after,status=api['status'],independent_before=core_before,independent_after=core_after,
        lua_source_sha256=api['lua_source_sha256'],reply_bytes=api['reply_bytes'],atomic=False)


def validate_options(profile,kind,spec,samples,timeout,interval,maximum):
    project(None,profile,kind,spec,maximum)
    if type(samples) is not int or not 2<=samples<=120:raise ValueError('samples must be 2..120')
    for name,value,low,high in [('timeout',timeout,.1,60),('interval',interval,.05,5)]:
        if type(value) not in (int,float) or not low<=value<=high or not math.isfinite(value):raise ValueError(name+' outside bounded seconds')


def record(profile,kind,spec,identity,attempt,*,samples=2,timeout=10,interval=.2,maximum=0,
           expected_creation=None,expected_mod=None,clock=time.monotonic,sleep=time.sleep):
    validate_options(profile,kind,spec,samples,timeout,interval,maximum)
    started=clock();streak=0;last_updates=None;last_projection=None
    result=dict(format='fdkss.live-actor-query',version=2,game=profile['id'],kind=kind,scope=SCOPE,status='running',
        started_utc=datetime.now(timezone.utc).isoformat(),criteria=copy.deepcopy(spec),max_records=maximum,
        observations=[],gaps=[],condition=dict(consecutive_samples=samples,expected_count=copy.deepcopy(spec.get('expect_count'))),
        limits=dict(timeout_seconds=timeout,interval_seconds=interval,maximum_attempts=240))
    try:
        original=copy.deepcopy(identity());result['identity']=original
        if expected_creation is not None and original['creation_filetime']!=expected_creation:raise ValueError('Requested process creation identity differs')
        if not original['modules']:raise ValueError('Existing FDKss attachment required; query does not attach')
        while clock()-started<timeout:
            if identity()!=original:raise ValueError('Process/module identity changed before query')
            value=None;gap=None
            try:value=attempt()
            except ObservationTransition as error:gap=str(error)
            if identity()!=original:raise ValueError('Process/module identity changed around query')
            elapsed=clock()-started
            if gap is not None:
                result['gaps'].append(dict(sequence=len(result['observations'])+len(result['gaps'])+1,elapsed_seconds=round(elapsed,4),reason=gap));streak=0
            else:
                observation=value['status']['observation'];updates=observation['updates']
                if expected_mod is not None and expected_mod not in observation['mods']:raise ValueError('Requested query mod is not loaded')
                if last_updates is not None and (updates['thread']!=last_updates['thread'] or updates['count']<last_updates['count']):
                    raise AssertionError('Owner changed or update count regressed; rediscover a fresh query session')
                advancing=last_updates is None or updates['count']>last_updates['count']
                matches=count_matches(value['api'],spec.get('expect_count')) if 'expect_count' in spec else True
                streak=streak+1 if advancing and matches else 0
                last_updates=copy.deepcopy(updates);last_projection=copy.deepcopy(value['api'])
                result['observations'].append(dict(sequence=len(result['observations'])+len(result['gaps'])+1,elapsed_seconds=round(elapsed,4),evidence=copy.deepcopy(value)))
                if streak>=samples and elapsed<timeout:
                    result['status']=('condition-met' if 'expect_count' in spec else 'observed') if last_projection['available'] else 'unavailable'
                    break
            if elapsed>=timeout:break
            if len(result['observations'])+len(result['gaps'])>=240:
                result['limit']='Observation count bound exhausted';break
            sleep(min(interval,max(0,timeout-(clock()-started))))
        if result['status']=='running':result['status']='timed-out'
    except KeyboardInterrupt:result['status']='interrupted'
    except TimeoutError as error:result.update(status='timed-out',error=dict(type=type(error).__name__,message=str(error)))
    except Exception as error:result.update(status='refused',error=dict(type=type(error).__name__,message=str(error)))
    result.update(completed_utc=datetime.now(timezone.utc).isoformat(),seconds=round(clock()-started,4),
        summary=dict(verified_observations=len(result['observations']),transition_gaps=len(result['gaps']),consecutive_matches=streak,
            last=last_projection,reply_bytes=sum(r['evidence']['reply_bytes'] for r in result['observations'])))
    return result


def live_record(pid,profile,kind,spec,mod,repo_root,**options):
    validate_options(profile,kind,spec,options.get('samples',2),options.get('timeout',10),options.get('interval',.2),options.get('maximum',0))
    from console import execute
    from game_live_backend import capture_framework
    deadline=time.monotonic()+options.get('timeout',10)
    pinned=[None]
    def identity():
        value=runtime_status.process_identity(pid,profile)
        if pinned[0] is None:pinned[0]=copy.deepcopy(value)
        return value
    def rpc(source):
        if identity()!=pinned[0]:raise ValueError('Process/module identity changed before RPC')
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError('Actor query RPC deadline exhausted')
        reply=execute(pid,mod,source,timeout=max(1,int(min(3,remaining)*1000)))
        if identity()!=pinned[0]:raise ValueError('Process/module identity changed after RPC')
        return reply
    def attempt():
        maximum=options.get('maximum',0)
        return checked_projection_sample(rpc,lambda:independent_projection(pid,profile,kind,spec,maximum),
                                         lambda:capture_framework(pid,profile,repo_root),profile,kind,spec,maximum)
    return record(profile,kind,spec,identity,attempt,expected_mod=mod,**options)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game',required=True)
    parser.add_argument('--pid',required=True,type=int)
    parser.add_argument('--creation-filetime',type=int)
    parser.add_argument('--mod',required=True,help='An already loaded mod; no injection or reload')
    parser.add_argument('--kind',choices=sorted(KINDS),required=True)
    parser.add_argument('--query',required=True,type=Path)
    parser.add_argument('--max-records',type=int,default=0,help='0..16 owned rows; default returns counts')
    parser.add_argument('--samples',type=int,default=2)
    parser.add_argument('--timeout',type=float,default=10)
    parser.add_argument('--interval',type=float,default=.2)
    parser.add_argument('--repo-root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output',required=True,type=Path,help='New private evidence receipt; never overwritten')
    args=parser.parse_args()
    from run_game_tests import select_profile
    try:
        profile=select_profile(args.game,'core-lifecycle');spec,digest=load_query(args.query)
        validate_options(profile,args.kind,spec,args.samples,args.timeout,args.interval,args.max_records)
        if sys.platform!='win32' or not 0<args.pid<=0xffffffff:raise ValueError('Windows and positive bounded PID required')
        if not args.mod or len(args.mod.encode('utf8'))>255 or any(c in args.mod for c in '\0\r\n'):raise ValueError('Invalid existing mod name')
        if args.creation_filetime is not None and args.creation_filetime<=0:raise ValueError('Positive creation identity required')
        with args.output.open('x',encoding='utf8') as stream:
            result=live_record(args.pid,profile,args.kind,spec,args.mod,args.repo_root,samples=args.samples,timeout=args.timeout,
                interval=args.interval,maximum=args.max_records,expected_creation=args.creation_filetime)
            result.update(query_sha256=digest,mod=args.mod)
            stream.write(json.dumps(result,indent=2,allow_nan=False)+'\n')
    except (OSError,ValueError,KeyError,TypeError) as error:
        print(json.dumps(dict(status='refused',reason=str(error))));return 1
    print(json.dumps({key:result[key] for key in ('status','game','kind','seconds','summary','error') if key in result},allow_nan=False))
    return 0 if result['status'] in ('observed','condition-met') else 1


if __name__=='__main__':raise SystemExit(main())
