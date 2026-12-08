"""Bounded copied-fixture Daybreak preparation through native phase observations.

Version1 retains the Daybreak I calibrated wait. Version2 independently compares
its public title observations. Versions3/4 use Daybreak II/Horizon's own uncached
diagnostic records. Each route permits two observed known-save inputs only.
"""
import json
import math
from pathlib import Path
import time

from run_sky2_integration import inventory,tree_digest


def validate(value,profile,fixture,expected_path):
    common={'format','version','game','build_sha256','fixture_tree_sha256','expected_scene_path'}
    if not isinstance(value,dict):raise ValueError('Unsupported scene-preparation record')
    routes={1:('daybreak1',None),2:('daybreak1','native-title-phase'),3:('daybreak2','native-title-memory'),4:('horizon','native-title-memory'),5:('kyoto','native-title-memory')}
    version=value.get('version')
    if type(version) is not int or version not in routes:raise ValueError('Unsupported scene-preparation version')
    game,method=routes[version];native=method is not None
    keys=common|({'method'} if native else {'title_wait_assumption_seconds','inter_input_seconds'})
    if set(value)!=keys or (value['format'],value['game'])!=('fdkss.scene-preparation',game):
        raise ValueError('Unsupported scene-preparation calibration')
    if native and value['method']!=method:raise ValueError('Unknown native preparation method')
    if profile['id']!=game or value['build_sha256']!=profile['sha256'] or value['expected_scene_path']!=expected_path:
        raise ValueError('Scene-preparation build/path differs from selected case')
    if expected_path!={'horizon':'scene/d6010.json','kyoto':'scene/d0052.json'}.get(game,'scene/c0000.json'):
        raise ValueError('Only the observed copied-save scene routes are supported')
    for key,low,high in ([] if native else [('title_wait_assumption_seconds',20,60),('inter_input_seconds',.7,3)]):
        n=value[key]
        if type(n) not in (int,float) or not math.isfinite(n) or not low<=n<=high:
            raise ValueError('Calibration delay outside bounded observed procedure')
    if fixture is None or not Path(fixture).is_dir() or not inventory(fixture) or tree_digest(inventory(fixture))!=value['fixture_tree_sha256']:
        raise ValueError('Copied scene-preparation fixture differs from calibration')
    return value


def read(path,profile,fixture,expected_path):
    return validate(json.loads(Path(path).read_text(encoding='utf8')),profile,fixture,expected_path)


def prepare(runner,calibration,sleep=time.sleep):
    if calibration['version']==5:return prepare_kyoto(runner)
    if calibration['version'] in (3,4):return prepare_memory(runner,calibration['game'])
    if calibration['version']==2:return prepare_native(runner,sleep)
    # The delay remains an explicit assumption. It is neither native initialization
    # skipping nor proof that a title/menu predicate has been recovered.
    runner.result['scene_preparation']=dict(kind='bounded-calibrated-title-input',menu_predicate_verified=False,
        title_wait_assumption_seconds=calibration['title_wait_assumption_seconds'],inputs=[])
    sleep(min(calibration['title_wait_assumption_seconds'],runner.remaining()))
    for label in ('continue-known-copied-save','confirm-known-copied-save'):
        runner.remaining()
        if runner.application_state_sample()!=dict(state_id=3):
            raise ValueError('Calibrated title route has changed; no further input')
        runner.backend.key(13,80)
        runner.result['scene_preparation']['inputs'].append(dict(label=label,vk=13,held_ms=80))
        if label=='continue-known-copied-save':sleep(min(calibration['inter_input_seconds'],runner.remaining()))


def prepare_native(runner,sleep):
    receipt=dict(kind='native-title-phase',menu_predicate_verified=True,
                 scope='Pinned copied-save Continue and confirmation route only',inputs=[],gates=[])
    runner.result['scene_preparation']=receipt
    for phase,label in ((6,'continue-known-copied-save'),(13,'confirm-known-copied-save')):
        started=time.monotonic()
        accepted=[]
        def sample():
            value=runner.title_phase_sample()
            api=value['api'] if value else None
            if not api or api['state_id']!=phase or api['requested_state_id']!=phase or api['frame_count']<1 or api['age_milliseconds']>250:
                accepted.clear();return None
            if accepted and (api['samples']<=accepted[-1]['api']['samples'] or api['update_thread']!=accepted[-1]['api']['update_thread']):
                accepted.clear();return None
            accepted.append(value)
            return list(accepted) if len(accepted)==2 else None
        observations=runner.poll(sample,lambda v:v is not None,45)
        receipt['gates'].append(dict(phase=phase,wait_seconds=round(time.monotonic()-started,4),observations=observations))
        if runner.application_state_sample()!=dict(state_id=3):
            raise ValueError('Title route left application state 3; no further input')
        # One request, never retried on input timeout. The next phase and final
        # native scene completion must establish that it actually took effect.
        runner.backend.key(13,80)
        receipt['inputs'].append(dict(label=label,vk=13,held_ms=80))
    if runner.query("return tostring(not pcall(fdk.title_phase_snapshot,1) and not pcall(fdk.invoke,'engine.title_phase',1))")!='true':
        raise AssertionError('Title phase accepted extra arguments')
    if runner.query("local a=fdk.title_phase_snapshot(); a.state_id=-99; return tostring(fdk.title_phase_snapshot().state_id~=-99)")!='true':
        raise AssertionError('Lua table mutation changed cached title observation')
    runner.result['optimizations']['save_loading_safe']=dict(verified=True,scope=receipt['scope'],method=receipt['kind'])


def prepare_kyoto(runner, *, dispatch=None):
    """Exact copied autosave route; title and selected confirmation are separate."""
    receipt=dict(kind='native-title-memory',version=5,menu_predicate_verified=True,
        title_api_supported=False,scope='Pinned Kyoto copied autosave179 Continue route only',inputs=[],gates=[])
    runner.result['scene_preparation']=receipt
    if dispatch is not None:
        receipt['input_method'] = 'protected-kyoto-dispatch'
    for phase,selection,vk,label in ((4,None,13,'continue-known-copied-save'),
            (8,1,87,'select-confirmation-yes'),(8,0,13,'confirm-known-copied-save')):
        accepted=[];started=time.monotonic()
        def sample():
            value=runner.title_memory_sample()
            if not value or any(value[side]['state_id']!=phase or value[side]['requested_state_id']!=phase
                    or value[side]['frame_count']<1 or 'main_selection_id' not in value[side]
                    or value[side]['main_selection_id']!=(0 if phase==4 else None) or 'selection_index' not in value[side] or value[side]['selection_index']!=selection
                    for side in ('before','after')):
                accepted.clear();return None
            if value['application_state']!=dict(state_id=3):
                raise ValueError('Kyoto route left its application baseline3; no further input')
            if accepted and (value['after']['frame_count']<=accepted[-1]['after']['frame_count']
                    or value['after']['stack_position']!=accepted[-1]['after']['stack_position']):
                accepted.clear();return None
            accepted.append(value)
            return list(accepted) if len(accepted)==2 else None
        observations=runner.poll(sample,lambda v:v is not None,45)
        receipt['gates'].append(dict(phase=phase,selection_index=selection,main_selection_id=0 if phase==4 else None,
            wait_seconds=round(time.monotonic()-started,4),observations=observations))
        # A timed-out input is never replayed. The next selection gate or final
        # independent scene/path journal determines whether the action completed.
        if dispatch is None:
            runner.backend.key(vk,80)
            receipt['inputs'].append(dict(label=label,vk=vk,held_ms=80))
        else:
            receipt['inputs'].append(dict(label=label,vk=vk,**dispatch(label)))
    runner.result['optimizations']['save_loading_safe']=dict(verified=True,scope=receipt['scope'],method=receipt['kind'])


def prepare_memory(runner,game):
    phases={'daybreak2':(6,13),'horizon':(7,14)}[game]
    receipt=dict(kind='native-title-memory',menu_predicate_verified=True,title_api_supported=False,
        scope='Pinned '+game+' copied-save route; uncached non-atomic diagnostics only',inputs=[],gates=[])
    runner.result['scene_preparation']=receipt
    for phase,label in zip(phases,('continue-known-copied-save','confirm-known-copied-save')):
        accepted=[];started=time.monotonic()
        def sample():
            value=runner.title_memory_sample()
            if not value or any(value[side]['state_id']!=phase or value[side]['requested_state_id']!=phase or value[side]['frame_count']<1 for side in ('before','after')):
                accepted.clear();return None
            if value['application_state']!=dict(state_id=4):
                raise ValueError('Diagnostic title route left its '+game+' application baseline4; no further input')
            if accepted and value['after']['frame_count']<=accepted[-1]['after']['frame_count']:
                accepted.clear();return None
            accepted.append(value)
            return list(accepted) if len(accepted)==2 else None
        observations=runner.poll(sample,lambda v:v is not None,45)
        receipt['gates'].append(dict(phase=phase,wait_seconds=round(time.monotonic()-started,4),observations=observations))
        runner.backend.key(13,80)
        receipt['inputs'].append(dict(label=label,vk=13,held_ms=80))
    runner.result['optimizations']['save_loading_safe']=dict(verified=True,scope=receipt['scope'],method=receipt['kind'])
