"""External stored-state reads; no Lua, owner progress or window operations."""
import argparse,copy,hashlib,json,struct,sys,time
from datetime import datetime,timezone
from pathlib import Path
from application_state import ObservationTransition
from game_state_trace import validate_options as trace_options
from live_actor_query_report import identity_check
from run_game_tests import select_profile

SCOPE='External non-atomic stored fields only; no owner progress, native API/mod readiness, lifecycle or receiver lifetime acceptance'
MAX_BYTES=8*1024*1024

def require(ok,message):
    if not ok:raise ValueError(message)

def utc():return datetime.now(timezone.utc).isoformat()

def options(profile,samples=2,timeout=10,interval=.2,state_id=None,scene_identifier=None,map_id=None,
            framework_timing=False,application_timing=False):
    sky=profile['id'] in ('sky1','sky2')
    trace_options(samples,timeout,interval,state_id,profile,not sky,scene_identifier)
    if sky:
        from known_field import _profile,_map
        _profile(profile)
        require(map_id is None or _map(map_id),'Sky map-id must be printable ASCII1..31 characters')
    else:require(map_id is None,'Map-id condition is Sky-only; use scene-identifier for this build')
    require(type(framework_timing) is bool,'Framework timing selection must be boolean')
    require(type(application_timing) is bool and not (framework_timing and application_timing),
            'Select at most one supported timing mode')
    if framework_timing:
        from framework_timing import profile_check
        profile_check(profile)
    if application_timing:
        from application_timing import profile_check
        profile_check(profile)
    result=dict(samples=samples,timeout_seconds=timeout,interval_seconds=interval,state_id=state_id,scene_identifier=scene_identifier,map_id=map_id)
    if framework_timing:result['framework_timing']=True
    if application_timing:result['application_timing']=True
    return result

def validate_limits(value,profile):
    keys={'samples','timeout_seconds','interval_seconds','state_id','scene_identifier','map_id'}
    require(isinstance(value,dict) and set(value) in (keys,keys|{'framework_timing'},keys|{'application_timing'}),
            'Invalid stored limits schema')
    framework = 'framework_timing' in value
    application = 'application_timing' in value
    require(all(value[key] is True for key in set(value)-keys),'Stored timing selection must be true or omitted')
    return options(profile,value['samples'],value['timeout_seconds'],value['interval_seconds'],value['state_id'],
                   value['scene_identifier'],value['map_id'],framework,application)

def trace_version(limits):
    return 3 if 'application_timing' in limits else 2 if 'framework_timing' in limits else 1


def snapshot(value,profile,framework_timing=None,application_timing=None):
    require(isinstance(value,dict),'Invalid stored snapshot schema')
    if framework_timing is None and application_timing is None:
        framework_timing = 'framework_timing' in value
        application_timing = 'application_timing' in value
    else:
        framework_timing = False if framework_timing is None else framework_timing
        application_timing = False if application_timing is None else application_timing
    require(type(framework_timing) is bool and type(application_timing) is bool and not (framework_timing and application_timing),
            'Invalid stored timing selection')
    keys={'kind','field','application_state','current_scene','atomic'}
    if framework_timing:keys.add('framework_timing')
    if application_timing:keys.add('application_timing')
    require(set(value)==keys and value['atomic'] is False,'Invalid stored snapshot schema')
    result=copy.deepcopy(value);sky=profile['id'] in ('sky1','sky2')
    if framework_timing:
        from framework_timing import validate
        result['framework_timing']=validate(value['framework_timing'],profile)
    if application_timing:
        from application_timing import validate_external
        result['application_timing']=validate_external(value['application_timing'],profile)
    if sky:
        from known_field import validate_copy
        require(value['kind']=='sky-field' and value['application_state'] is None and value['current_scene'] is None,'Invalid Sky stored field scope')
        field=value['field'];validate_copy(field)
        if field is not None:
            copied=struct.unpack('<3f',struct.pack('<3f',*field['position']))
            require(all(a==b for a,b in zip(copied,field['position'])),'Stored position is not exact float32')
            result['field']['position']=list(copied)
            for key in ('player_address','scene_address'):result['field'][key]=hex(int(field[key],16))
    else:
        from current_scene import validate
        require(value['kind']=='application-scene' and value['field'] is None,'Invalid application/scene scope')
        state=value['application_state']
        if state is not None:
            require(isinstance(state,dict) and set(state)=={'state_id'},'Invalid stored application state')
            trace_options(2,1,.2,state['state_id'],profile)
        result['current_scene']=validate(value['current_scene'],profile)
    return result

def wire(value,profile):return json.dumps(snapshot(value,profile),sort_keys=True,separators=(',',':'),allow_nan=False)

def capture(pid,profile,framework_timing=False,application_timing=False):
    options(profile,framework_timing=framework_timing,application_timing=application_timing)
    if application_timing:
        return capture_pair(pid,profile,application_timing=True)[1]
    if profile['id'] in ('sky1','sky2'):
        from known_field import capture as field
        value=dict(kind='sky-field',field=field(pid,profile),application_state=None,current_scene=None,atomic=False)
    else:
        from application_state import capture as application
        from current_scene import capture as scene
        value=dict(kind='application-scene',field=None,application_state=application(pid,profile)['snapshot'],current_scene=scene(pid,profile),atomic=False)
    if framework_timing:
        from framework_timing import capture as timing
        value['framework_timing']=timing(pid,profile)
    return snapshot(value,profile,framework_timing)

def capture_pair(pid,profile,*,application_timing=False):
    """One verified handle for two immediate complete clock-mode copies.

    Reopening/hashing for every field can span several live frames. Keep exact
    pair equality and body guards while removing that avoidable sampling gap.
    """
    options(profile,framework_timing=not application_timing,application_timing=application_timing)
    from game_live_backend import ProfileProcess
    from application_state import capture_from as application
    from current_scene import capture_from as scene
    if application_timing:
        from application_timing import read_external as timing,verify_external_originals as verify_originals
        field = 'application_timing'
    else:
        from framework_timing import read as timing,verify_originals
        field = 'framework_timing'
    with ProfileProcess(pid,profile) as process:
        verify_originals(process,profile)
        def copy_fields():
            value = dict(kind='application-scene',field=None,application_state=application(process,profile)['snapshot'],
                         current_scene=scene(process,profile),atomic=False)
            value[field] = timing(process,profile)
            return snapshot(value,profile,not application_timing,application_timing)
        before=copy_fields();after=copy_fields()
        verify_originals(process,profile)
        return before,after

def matches(value,limits):
    return ((limits['state_id'] is None or value['application_state']==dict(state_id=limits['state_id'])) and
            (limits['scene_identifier'] is None or value['current_scene'] is not None and value['current_scene']['value']==limits['scene_identifier']) and
            (limits['map_id'] is None or value['field'] is not None and value['field']['map_id']==limits['map_id']))

def compact(value):
    if value is None:return None
    if value['kind']=='sky-field':
        field=value['field'];return dict(kind=value['kind'],available=field is not None,map_id=None if field is None else field['map_id'],battle_count=None if field is None else field['battle_count'])
    state=value['application_state'];scene=value['current_scene']
    result=dict(kind=value['kind'],state_id=None if state is None else state['state_id'],scene_kind=None if scene is None else scene['kind'],scene_identifier=None if scene is None else scene['value'])
    if 'framework_timing' in value:result['framework_timing']=copy.deepcopy(value['framework_timing'])
    if 'application_timing' in value:result['application_timing']=copy.deepcopy(value['application_timing'])
    return result

def identity_digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf8')).hexdigest()

def record(profile,identify,read,*,samples=2,timeout=10,interval=.2,state_id=None,scene_identifier=None,map_id=None,
           framework_timing=False,application_timing=False,
           expected_pid=None,expected_creation=None,require_no_module=False,read_pair=None,clock=time.monotonic,sleep=time.sleep):
    limits=options(profile,samples,timeout,interval,state_id,scene_identifier,map_id,framework_timing,application_timing)
    require(expected_pid is None or type(expected_pid) is int and 0<expected_pid<=0xffffffff,'Invalid selected PID')
    require(expected_creation is None or type(expected_creation) is int and 0<expected_creation<=0xffffffffffffffff,'Invalid selected creation identity')
    require(type(require_no_module) is bool,'No-module selection must be boolean')
    started=clock();streak=0;last=None;original=None;target=any(limits[k] is not None for k in ('state_id','scene_identifier','map_id'))
    result=dict(format='fdkss.memory-state-trace',version=trace_version(limits),game=profile['id'],status='running',scope=SCOPE,started_utc=utc(),limits=limits,
                owner_progress_tested=False,native_api_tested=False,identity=None,observations=[],gaps=[])
    def identity():
        value=copy.deepcopy(identify());identity_check(value,profile,require_attachment=False)
        require(expected_pid is None or value['pid']==expected_pid,'Selected PID differs')
        require(expected_creation is None or value['creation_filetime']==expected_creation,'Selected creation identity differs')
        require(not require_no_module or value['modules']==[],'An FDKss module was observed during pre-attachment recording')
        require(original is None or value==original,'Process/image/observed module identity changed')
        return value
    try:
        original=identity();result['identity']=copy.deepcopy(original)
        while clock()-started<timeout:
            first_identity=identity();before=after=None
            try:
                if read_pair is None:
                    before=snapshot(read(),profile,framework_timing,application_timing)
                    after=snapshot(read(),profile,framework_timing,application_timing)
                else:
                    pair=read_pair()
                    require(isinstance(pair,tuple) and len(pair)==2,'Expected a complete stored read pair')
                    before=snapshot(pair[0],profile,framework_timing,application_timing)
                    after=snapshot(pair[1],profile,framework_timing,application_timing)
                if wire(before,profile)!=wire(after,profile):raise ObservationTransition('Stored fields changed across independent reads')
            except ObservationTransition as error:
                last_identity=identity();streak=0;result['gaps'].append(dict(elapsed_seconds=round(clock()-started,4),reason=str(error)[:256],before=before,after=after,
                    identity_before=identity_digest(first_identity),identity_after=identity_digest(last_identity)))
            else:
                last_identity=identity();elapsed=clock()-started
                result['observations'].append(dict(elapsed_seconds=round(elapsed,4),before=before,after=after,
                    identity_before=identity_digest(first_identity),identity_after=identity_digest(last_identity)))
                streak=streak+1 if matches(after,limits) else 0;last=after
                if streak>=samples:
                    if elapsed>=timeout:raise TimeoutError('Final stored observation completed after deadline')
                    result['status']='stored-condition-met' if target else 'stored-recorded';break
            if len(result['observations'])+len(result['gaps'])>=240:raise TimeoutError('Stored observation budget exhausted')
            sleep(min(interval,max(0,timeout-(clock()-started))))
        else:raise TimeoutError('Stored observation condition did not complete')
    except (Exception,KeyboardInterrupt) as error:
        result.update(status='interrupted' if isinstance(error,KeyboardInterrupt) else 'timed-out' if isinstance(error,TimeoutError) else 'refused',
                      error=dict(type=type(error).__name__,message=str(error)[:512]))
    elapsed=clock()-started
    if result['status'] in ('stored-recorded','stored-condition-met') and elapsed>=timeout:
        result.update(status='timed-out',error=dict(type='TimeoutError',message='Stored receipt completion exceeded deadline'))
    result.update(completed_utc=utc(),seconds=round(elapsed,4),summary=dict(stored_observations=len(result['observations']),transition_gaps=len(result['gaps']),consecutive_matches=streak,last=compact(last)))
    return result

def live_record(pid,profile,**kwargs):
    from runtime_status import process_identity
    framework = kwargs.get('framework_timing',False)
    application = kwargs.get('application_timing',False)
    read_pair = None
    if framework:
        read_pair = lambda:capture_pair(pid,profile)
    elif application:
        read_pair = lambda:capture_pair(pid,profile,application_timing=True)
    return record(profile,lambda:process_identity(pid,profile),lambda:capture(pid,profile,framework),expected_pid=pid,
                  read_pair=read_pair,**kwargs)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game',required=True);parser.add_argument('--pid',type=int)
    parser.add_argument('--creation-filetime',type=int);parser.add_argument('--samples',type=int,default=2)
    parser.add_argument('--timeout',type=float,default=10);parser.add_argument('--interval',type=float,default=.2)
    parser.add_argument('--state-id',type=int);parser.add_argument('--scene-identifier');parser.add_argument('--map-id')
    parser.add_argument('--framework-timing',action='store_true',help='Include pinned Daybreak I/II, Horizon or original-frame Kyoto clock words')
    parser.add_argument('--application-timing',action='store_true',help='Include pinned original and Proud Nordics Application timing words')
    parser.add_argument('--output',type=Path);parser.add_argument('--plan',action='store_true');args=parser.parse_args()
    try:
        profile=select_profile(args.game,'core-lifecycle');limits=options(profile,args.samples,args.timeout,args.interval,args.state_id,
            args.scene_identifier,args.map_id,args.framework_timing,args.application_timing)
        require(args.pid is None or 0<args.pid<=0xffffffff,'Invalid selected PID')
        require(args.creation_filetime is None or 0<args.creation_filetime<=0xffffffffffffffff,'Invalid selected creation identity')
        from prepare_passive_game_tests import output_preflight
        if args.output is not None:output_preflight(args.output)
        if args.plan:
            print(json.dumps(dict(status='planned',game=args.game,scope=SCOPE,limits=limits,requires_fdkss_module=False)));return 0
        require(args.pid is not None and args.output is not None,'Explicit existing PID and new output required')
        require(sys.platform=='win32','Windows required for process reads')
        value=live_record(args.pid,profile,samples=args.samples,timeout=args.timeout,interval=args.interval,state_id=args.state_id,
                          scene_identifier=args.scene_identifier,map_id=args.map_id,framework_timing=args.framework_timing,
                          application_timing=args.application_timing,expected_creation=args.creation_filetime)
        raw=(json.dumps(value,indent=2,allow_nan=False)+'\n').encode('utf8');require(len(raw)<=MAX_BYTES,'Stored receipt exceeds8MiB')
        with args.output.open('xb') as stream:stream.write(raw)
        print(json.dumps(dict(status=value['status'],game=args.game,scope=SCOPE,summary=value['summary'],seconds=value['seconds'])))
        return 0 if value['status'] in ('stored-recorded','stored-condition-met') else 1
    except (OSError,ValueError,TypeError,KeyError,OverflowError) as error:
        print(json.dumps(dict(status='refused',reason=str(error)[:512])));return 2

if __name__=='__main__':raise SystemExit(main())
