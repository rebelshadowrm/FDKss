"""Verify saved Release and protected-candidate phases without reopening their build or game."""
from datetime import datetime
from pathlib import Path
import hashlib
import re

from audio_session_observation import PROBE
from isolated_copy_search import checked_binary
from isolated_game_report import report as game_report
from live_actor_query_report import digest as valid_digest, fields, load, require
from passive_game_report import equal, regular, timestamp
from run_isolated_acceptance import BINARIES, FORMAT, check_live_options
from run_isolated_game_test import plan
from run_sky2_integration import digest


MAX_LOG_BYTES = 32 * 1024 * 1024
CTEST_SUMMARY = re.compile(rb'(\d+)% tests passed, (\d+) tests failed out of (\d+)')


def linked_file(folder, relative):
    path = folder/relative
    for item in (path, *path.parents):
        if item == folder:
            break
        require(not item.is_symlink() and not item.is_junction(), 'Linked acceptance artifact refused')
    return regular(path)


def command_summary(folder, step):
    name, status = step['name'], step['status']
    optional = (' exit_code' if 'exit_code' in step else '') + (' error' if 'error' in step else '')
    fields(step, 'name status log log_sha256' + optional)
    code = step.get('exit_code')
    error = step.get('error')
    require(step['log']==name+'.log' and valid_digest(step['log_sha256']), 'Invalid phase log link')
    require(('exit_code' not in step or type(code) is int) and
            ('error' not in step or isinstance(error,str) and 0 < len(error) <= 512), 'Invalid phase result')
    if status=='passed':
        require(code==0 and error is None, 'Passing phase has an error or nonzero exit code')
    else:
        require((code is None and error is not None) or (type(code) is int and code!=0) or
                (name=='stage-candidate' and code==0 and error is not None), 'Failed phase has no recorded failure')
    log = linked_file(folder,step['log'])
    with log.open('rb') as stream:
        raw = stream.read(MAX_LOG_BYTES + 1)
    require(len(raw)<=MAX_LOG_BYTES and hashlib.sha256(raw).hexdigest()==step['log_sha256'],
            'Phase log exceeds bounds or differs from its saved hash')
    summary = dict(name=name,status=status,log_sha256=step['log_sha256'],exit_code=code)
    if name.startswith('ctest-') and status=='passed':
        parsed = CTEST_SUMMARY.findall(raw)
        require(len(parsed)==1, 'Passing CTest phase lacks one test summary')
        percent, failed, total = (int(cell) for cell in parsed[0])
        require(percent==100 and failed==0 and total>0, 'Passing CTest phase has failed or missing tests')
        summary['tests_passed'] = total
    return summary


def checked_candidate(folder, value, audio_sessions, *, authored=False):
    fields(value,'stage binaries' + (' audio_probe_sha256' if audio_sessions else '') +
           (' authored_preflight_sha256' if authored else ''))
    require(value['stage']=='candidate', 'Invalid candidate stage')
    binaries = value['binaries']
    fields(binaries,' '.join(BINARIES))
    require(all(valid_digest(sha) for sha in binaries.values()), 'Invalid candidate binary digest')
    for name, sha in binaries.items():
        path = checked_binary(linked_file(folder,Path('candidate/bin')/name))
        require(digest(path)==sha, 'Candidate binary differs from the staged digest')
    if audio_sessions:
        path = checked_binary(linked_file(folder,Path('candidate/tools')/PROBE))
        require(valid_digest(value['audio_probe_sha256']) and digest(path)==value['audio_probe_sha256'],
                'Candidate audio probe differs from the staged digest')
    if authored:
        from isolated_script_authoring import verify_preflight

        require(valid_digest(value['authored_preflight_sha256']),'Invalid authored preflight digest')
        proof,_ = verify_preflight(folder/'candidate',value['authored_preflight_sha256'])
        return dict(value,authored_proof=proof)
    return value


def live_summary(folder, step, selection, candidate):
    failed = step['status']=='failed'
    fields(step, 'name status receipt receipt_sha256' + (' error cleanup' if failed else ' observation'))
    require(step['receipt']=='live/result.json' and valid_digest(step['receipt_sha256']), 'Invalid live receipt link')
    path = linked_file(folder, step['receipt'])
    raw, sha = load(path,limit=1024*1024)
    external = selection.get('external_only',False)
    expected_native = None if external else candidate['binaries']['fdkss.dll']
    require(isinstance(raw,dict) and sha==step['receipt_sha256'] and ('native_stage_sha256' in raw) is not external and
            raw.get('native_stage_sha256')==expected_native and
            raw.get('native_actor_methods',False) is selection['actor_methods'] and
            raw.get('native_authored_script',False) is selection.get('authored_script',False) and
            raw.get('clock_only',False) is selection.get('clock_only',False) and
            raw.get('native_class_observer',False) is selection.get('class_observer',False) and
            raw.get('native_character_pose',False) is selection.get('character_pose',False) and
            raw.get('native_character_health',False) is selection.get('character_health',False) and
            raw.get('native_scene_history',False) is selection.get('scene_history',False) and
            raw.get('startup_audio',False) is selection.get('startup_audio',False) and
            raw.get('native_time_scale',False) is selection.get('time_scale',False) and
            raw.get('native_placement',False) is selection.get('placement',False) and
            raw.get('native_resource_edit',False) is selection.get('resource_edit',False) and
            raw.get('gpu_observation',False) is selection.get('gpu_observation',False) and
            raw.get('read_only_station',False) is selection.get('read_only_station',False),
            'Linked live candidate or operation differs')
    require(('audio_probe_sha256' in raw)==selection.get('audio_sessions',False) and
            raw.get('audio_probe_sha256')==candidate.get('audio_probe_sha256'), 'Linked live audio selection or probe differs')
    child = game_report(path)
    require(child['sha256']==step['receipt_sha256'] and child['status']==step['status'] and
            child['game']==selection['game'] and child['window_state']==selection['window_state'], 'Linked live result differs')
    if failed:
        require(equal(child['error'],step['error']) and equal(child['cleanup'],step['cleanup']), 'Linked live failure differs')
    else:
        recorded = step['observation']
        require(isinstance(recorded,dict) and 'receipt' in recorded and
                equal({key:value for key,value in child.items() if key!='receipt'},
                      {key:value for key,value in recorded.items() if key!='receipt'}), 'Linked live observation differs')
        if not external:
            for name, expected in candidate['binaries'].items():
                archived = checked_binary(linked_file(folder,Path('live/native/stage')/name))
                require(digest(archived)==expected, 'Live binary differs from the staged candidate')
        if 'authored_proof' in candidate:
            from isolated_script_authoring import verify_live_preflight

            verify_live_preflight(folder/'live/native',candidate['authored_proof'])
    result = dict(name='live',status=step['status'],receipt_sha256=child['sha256'],game=child['game'],
                  window_state=child['window_state'])
    if failed:
        result['cleanup_verification'] = child['cleanup_verification']
    if external:
        result['external_only'] = True
    if selection.get('clock_only'):
        result['clock_only'] = True
    if selection.get('class_observer'):
        result['class_observer'] = True
    if selection.get('character_pose'):
        result['character_pose'] = True
    if selection.get('character_health'):
        result['character_health'] = True
    if selection.get('time_scale'):
        result['time_scale'] = True
    if selection.get('placement'):
        result['placement'] = True
    return result


def report(path):
    path = Path(path).absolute()
    value, sha = load(regular(path),limit=1024*1024)
    require(isinstance(value,dict) and value.get('format')==FORMAT and type(value.get('version')) is int and
            value['version'] in (1,2,3) and value.get('configuration')=='Release', 'Unknown acceptance receipt')
    status, mode = value['status'], value['mode']
    require(status in ('running','failed','passed') and mode in ('offline','live'), 'Invalid acceptance result')
    fields(value, 'format version status mode started_utc source build configuration steps active_step' +
           (' private_ctest' if value['version']>=2 else '') + (' selection' if mode=='live' else '') +
           (' candidate' if 'candidate' in value else '') + (' error' if status=='failed' else '') +
           (' completed_utc' if status!='running' else ''))
    timestamp(value['started_utc'])
    if status!='running':
        timestamp(value['completed_utc'])
        require(datetime.fromisoformat(value['started_utc'])<=datetime.fromisoformat(value['completed_utc']),
                'Acceptance timestamps regressed')
    require(all(isinstance(value[key],str) and 0<len(value[key])<=32768 for key in ('source','build')),
            'Invalid recorded source or build path')
    selection = value.get('selection')
    authored_gate = value['version']==3
    require(not authored_gate or mode=='live','Authored preflight requires a live selection')
    audio = False
    if mode=='live':
        audio = isinstance(selection,dict) and 'audio_sessions' in selection
        authored = isinstance(selection,dict) and 'authored_script' in selection
        station = isinstance(selection,dict) and 'read_only_station' in selection
        external = isinstance(selection,dict) and 'external_only' in selection
        clock_only = isinstance(selection,dict) and 'clock_only' in selection
        class_observer = isinstance(selection,dict) and 'class_observer' in selection
        character_pose = isinstance(selection,dict) and 'character_pose' in selection
        character_health = isinstance(selection,dict) and 'character_health' in selection
        scene_history = isinstance(selection,dict) and 'scene_history' in selection
        startup_audio = isinstance(selection,dict) and 'startup_audio' in selection
        time_scale = isinstance(selection,dict) and 'time_scale' in selection
        placement = isinstance(selection,dict) and 'placement' in selection
        resource_edit = isinstance(selection,dict) and 'resource_edit' in selection
        gpu = isinstance(selection,dict) and 'gpu_observation' in selection
        fields(selection,'game window_state actor_methods' + (' audio_sessions' if audio else '') +
               (' authored_script' if authored else '') + (' read_only_station' if station else '') +
               (' external_only' if external else '') + (' clock_only' if clock_only else '') +
               (' class_observer' if class_observer else '') + (' scene_history' if scene_history else '') +
               (' character_pose' if character_pose else '') + (' character_health' if character_health else '') +
               (' startup_audio' if startup_audio else '') + (' time_scale' if time_scale else '') +
               (' placement' if placement else '') + (' resource_edit' if resource_edit else '')+
               (' gpu_observation' if gpu else ''))
        require(not audio or selection['audio_sessions'] is True,'Invalid audio observation selection')
        require(not authored or selection['authored_script'] is True,'Invalid authored script selection')
        require(not authored_gate or authored,'Authored preflight requires the authored script operation')
        require(not station or selection['read_only_station'] is True,'Invalid read-only window station selection')
        require(not external or (value['version']>=2 and selection['external_only'] is True),'Invalid external-only selection')
        require(not clock_only or (value['version']>=2 and selection['clock_only'] is True),'Invalid clock-only selection')
        require(not class_observer or (value['version']>=2 and selection['class_observer'] is True),'Invalid Actor class observer selection')
        require(not character_pose or (value['version']>=2 and selection['character_pose'] is True),'Invalid selected pose operation')
        require(not character_health or (value['version']>=2 and selection['character_health'] is True),
                'Invalid controlled-health selection')
        require(not scene_history or (value['version']>=2 and selection['scene_history'] is True),'Invalid Scene history selection')
        require(not startup_audio or (value['version']>=2 and selection['startup_audio'] is True),'Invalid startup audio selection')
        require(not time_scale or (value['version']>=2 and selection['time_scale'] is True),'Invalid conditional time-scale selection')
        require(not placement or (value['version']>=2 and selection['placement'] is True),'Invalid placement selection')
        require(not resource_edit or (value['version']>=2 and selection['resource_edit'] is True),'Invalid CP edit selection')
        require(not gpu or (value['version']>=2 and selection['gpu_observation'] is True),'Invalid GPU observation selection')
        require(type(selection['actor_methods']) is bool,'Invalid live operation selection')
        cfg = plan(selection['game'],selection['window_state'])
        check_live_options(cfg,external_only=external,actor_methods=selection['actor_methods'],audio_sessions=audio,
                           authored_script=authored,read_only_station=station,class_observer=class_observer,
                           scene_history=scene_history,startup_audio=startup_audio,time_scale=time_scale,placement=placement,
                           resource_edit=resource_edit,character_health=character_health,character_pose=character_pose)
    if status=='failed':
        fields(value['error'],'type message')
        require(all(isinstance(part,str) and len(part)<=512 for part in value['error'].values()), 'Invalid acceptance error')
    steps = value['steps']
    require(isinstance(steps,list) and len(steps)<=5 and all(isinstance(step,dict) for step in steps),
            'Invalid acceptance phase count')
    names = [step['name'] for step in steps]
    active = value['active_step']
    private = value.get('private_ctest')
    require(value['version']==1 or type(private) is bool, 'Invalid private CTest selection')
    had_private = private if private is not None else ('ctest-private' in names or active=='ctest-private')
    expected = ['build','ctest-public'] + (['ctest-private'] if had_private else [])
    if mode=='live':
        expected += ['stage-candidate','live']
    require(names==expected[:len(names)], 'Acceptance phase order differs')
    states = [step['status'] for step in steps]
    require(all(state=='passed' for state in states[:-1]) and
            (not states or states[-1] in ('passed','failed')), 'Acceptance continued after a failed phase')
    last_failed = bool(states and states[-1]=='failed')
    next_phase = expected[len(names)] if len(names)<len(expected) else None
    if status=='passed':
        require(not last_failed and names==expected and active is None, 'Passing acceptance has an unfinished phase')
    elif status=='failed':
        require(active==names[-1] if last_failed else active in (None,next_phase), 'Acceptance failure phase differs')
    else:
        require(not last_failed and active in (None,next_phase), 'Incomplete acceptance prefix differs')

    staged = any(step['name']=='stage-candidate' and step['status']=='passed' for step in steps)
    require(('candidate' in value)==staged, 'Candidate evidence differs from completed staging')
    candidate = checked_candidate(path.parent,value['candidate'],audio,authored=authored_gate) if staged else None
    summaries = []
    for step in steps:
        if step['name']=='live':
            summaries.append(live_summary(path.parent,step,selection,candidate))
        else:
            summaries.append(command_summary(path.parent,step))
    summary = dict(status='incomplete' if status=='running' else status, receipt=str(path), sha256=sha, mode=mode,
                   scope='Saved phase and artifact consistency',private_ctest_requested=private,active_step=active,
                   steps=summaries,candidate_binaries=candidate['binaries'] if candidate else None,
                   audio_probe_sha256=candidate.get('audio_probe_sha256') if candidate else None)
    if candidate and authored_gate:
        summary['authored_job_structure'] = candidate['authored_proof']['structure']
    return summary
