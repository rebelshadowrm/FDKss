"""Read pinned title/application state without input, injection or a Lua mod.

Numerical conditions are diagnostics, not permission to navigate or evidence of
save loading. Missing/inactive title records and transitions remain in receipts.
"""
import argparse
import copy
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import time

from application_state import ObservationTransition, PROFILES

BOUNDS={'daybreak1':('kuro.exe',26,4,8),'daybreak2':('kuro2.exe',38,4,6),
        'horizon':('kai.exe',45,4,6),'kyoto':('kyoto_xanadu.exe',16,16,6)}


def selected(profile):
    own=BOUNDS.get(profile.get('id'))
    if own is None or (profile.get('executable'),profile.get('sha256'))!=(own[0],PROFILES[own[0]][0]):
        raise ValueError('No title-state trace for this exact game/build')
    return own


def validate_options(profile,samples,timeout,interval,phase_id,application_state_id):
    _,phases,_,slots=selected(profile)
    if type(samples) is not int or not 2<=samples<=120:raise ValueError('samples must be 2..120')
    for name,value,low,high in [('timeout',timeout,.1,60),('interval',interval,.05,5)]:
        if type(value) not in (int,float) or not math.isfinite(value) or not low<=value<=high:
            raise ValueError(name+' outside bounded seconds')
    if phase_id is not None and (type(phase_id) is not int or not 0<=phase_id<phases):raise ValueError('phase-id outside pinned dispatch bounds')
    if application_state_id is not None and (phase_id is None or type(application_state_id) is not int or not 0<=application_state_id<slots):
        raise ValueError('application-state-id requires a phase-id and an in-range ID')


def validate_side(value,profile):
    _,phases,positions,slots=selected(profile)
    if not isinstance(value,dict) or set(value)!={'application','title'}:raise ValueError('Invalid title trace side')
    app=value['application'];title=value['title']
    if app is not None and (not isinstance(app,dict) or set(app)!={'state_id'} or type(app['state_id']) is not int or not 0<=app['state_id']<slots):
        raise ValueError('Invalid application trace ID')
    if title is not None:
        fields={'stack_position':positions,'state_id':phases,'requested_state_id':phases,'frame_count':0x7ffffff9}
        if not isinstance(title,dict) or set(title)!=set(fields) or any(type(title[k]) is not int or not 0<=title[k]<bound for k,bound in fields.items()):
            raise ValueError('Invalid title trace scalars')


def checked_sample(profile,application,title):
    before=dict(application=application()['snapshot'],title=title())
    after=dict(title=title(),application=application()['snapshot'])
    return validate_sample(dict(before=before,after=after,atomic=False),profile)


def validate_sample(value,profile):
    if not isinstance(value,dict) or set(value)!={'before','after','atomic'} or value['atomic'] is not False:
        raise ValueError('Invalid non-atomic title observation')
    before=value['before'];after=value['after'];validate_side(before,profile);validate_side(after,profile)
    if before['application']!=after['application']:raise ObservationTransition('Application changed around title reads')
    a=before['title'];b=after['title']
    if (a is None)!=(b is None):raise ObservationTransition('Title became available/inactive around reads')
    if a is not None and (any(a[k]!=b[k] for k in ('stack_position','state_id','requested_state_id')) or b['frame_count']<a['frame_count']):
        raise ObservationTransition('Title record changed around reads')
    return value


def record(profile,identity,sample,*,samples=3,timeout=5,interval=.2,phase_id=None,
           application_state_id=None,expected_creation=None,clock=time.monotonic,sleep=time.sleep):
    validate_options(profile,samples,timeout,interval,phase_id,application_state_id)
    started=clock();last=None;streak=0;missing=0;result=dict(format='fdkss.title-state-trace',version=1,game=profile['id'],
        status='running',started_utc=datetime.now(timezone.utc).isoformat(),observations=[],gaps=[],
        condition=dict(phase_id=phase_id,application_state_id=application_state_id,consecutive_samples=samples),
        scope='Independent non-atomic diagnostic copies; no input, native calls, save acceptance, cached API freshness, lifetime or atomicity proof')
    try:
        original=copy.deepcopy(identity());result['identity']=original
        if expected_creation is not None and original['creation_filetime']!=expected_creation:raise ValueError('Process creation identity differs')
        while clock()-started<timeout:
            if identity()!=original:raise ValueError('Process/module identity changed')
            value=None;gap=None
            try:value=validate_sample(copy.deepcopy(sample()),profile)
            except ObservationTransition as error:gap=str(error)
            if identity()!=original:raise ValueError('Process/module identity changed during observation')
            elapsed=clock()-started
            if gap is not None:
                result['gaps'].append(dict(elapsed_seconds=round(elapsed,4),reason=gap));streak=0;last=None
            else:
                current=value['after'];title=current['title'];missing+=title is None
                result['observations'].append(dict(elapsed_seconds=round(elapsed,4),evidence=value))
                if phase_id is None:
                    if len(result['observations'])>=samples and elapsed<timeout:result['status']='recorded';last=current;break
                else:
                    matches=(title is not None and title['state_id']==phase_id and title['requested_state_id']==phase_id and title['frame_count']>=1 and
                             (application_state_id is None or current['application']==dict(state_id=application_state_id)))
                    previous=last['title'] if last else None
                    same=previous is not None and title is not None and all(previous[k]==title[k] for k in ('stack_position','state_id','requested_state_id'))
                    streak=(streak+1 if same and title['frame_count']>previous['frame_count'] else 1 if not same else 0) if matches else 0
                    if streak>=samples and elapsed<timeout:result['status']='condition-met';last=current;break
                last=current
            if elapsed>=timeout:break
            if len(result['observations'])+len(result['gaps'])>=240:
                result['limit']='Observation count bound exhausted';break
            sleep(min(interval,max(0,timeout-(clock()-started))))
        if result['status']=='running':result['status']='timed-out'
    except KeyboardInterrupt:result['status']='interrupted'
    except Exception as error:result.update(status='refused',error=dict(type=type(error).__name__,message=str(error)))
    result.update(completed_utc=datetime.now(timezone.utc).isoformat(),seconds=round(clock()-started,4),
        summary=dict(observations=len(result['observations']),transition_gaps=len(result['gaps']),missing_or_inactive_title=missing,consecutive_matches=streak,last=last))
    return result


def live_record(pid,profile,**options):
    from application_state import capture as application
    from runtime_status import process_identity
    from title_phase import capture,capture_daybreak2,capture_horizon,capture_kyoto
    reader={'daybreak1':capture,'daybreak2':capture_daybreak2,'horizon':capture_horizon,'kyoto':capture_kyoto}[profile['id']]
    return record(profile,lambda:process_identity(pid,profile),
        lambda:checked_sample(profile,lambda:application(pid,profile),lambda:reader(pid,profile)),**options)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game',required=True,choices=sorted(BOUNDS))
    parser.add_argument('--pid',required=True,type=int)
    parser.add_argument('--creation-filetime',type=int)
    parser.add_argument('--samples',type=int,default=3)
    parser.add_argument('--timeout',type=float,default=5)
    parser.add_argument('--interval',type=float,default=.2)
    parser.add_argument('--phase-id',type=int,help='Wait for this numeric state/request and advancing frames; grants no navigation permission')
    parser.add_argument('--application-state-id',type=int)
    parser.add_argument('--output',required=True,type=Path,help='New private receipt; existing files are refused')
    args=parser.parse_args()
    from run_game_tests import select_profile
    try:
        profile=select_profile(args.game,'core-lifecycle')
        validate_options(profile,args.samples,args.timeout,args.interval,args.phase_id,args.application_state_id)
        if sys.platform!='win32' or not 0<args.pid<=0xffffffff:raise ValueError('Windows and positive bounded PID required')
        if args.creation_filetime is not None and args.creation_filetime<=0:raise ValueError('Positive creation identity required')
        with args.output.open('x',encoding='utf8') as stream:
            result=live_record(args.pid,profile,samples=args.samples,timeout=args.timeout,interval=args.interval,
                phase_id=args.phase_id,application_state_id=args.application_state_id,expected_creation=args.creation_filetime)
            stream.write(json.dumps(result,indent=2,allow_nan=False)+'\n')
    except (ValueError,OSError) as error:
        print(json.dumps(dict(status='refused',error=str(error))));return 2
    print(json.dumps({k:result[k] for k in ('status','game','seconds','summary','error') if k in result}))
    return 0 if result['status'] in ('recorded','condition-met') else 1


if __name__=='__main__':raise SystemExit(main())
