"""Audit saved game-test receipts and emit compact coverage/cleanup results.

Read-only consistency checks on historical evidence, never fresh live acceptance.
"""
import argparse
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import re

from game_state_trace import compact,check_core,validate_options
from run_game_tests import SKY1_FRAMEWORK_TABLE_RVA, external_startup_timing, require_sky1_background_case, select_profile

RUNNER_PHASES = (
    'preflight-and-backup', 'launch-owned-process', 'bind-fresh-identity',
    'capture-originals-and-attach', 'execute-scenario-and-assert', 'cleanup',
)
PHASE_ROUNDING_TOLERANCE = 0.0002


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def phase_timings(value):
    """Extract bounded monotonic durations from a terminal shared-runner receipt."""
    if (value.get('format'), value.get('version'), value.get('status')) not in (
        ('fdkss.live-integration', 1, 'passed'), ('fdkss.live-integration', 1, 'failed')
    ) or 'game' not in value:
        return dict(status='unavailable')

    rows = value.get('phases')
    if not isinstance(rows, list) or len(rows) > len(RUNNER_PHASES) or any(not isinstance(row, dict) for row in rows):
        raise ValueError('Malformed runner phase list')
    if 'seconds' not in value and all('elapsed_start' not in row and 'seconds' not in row for row in rows):
        return dict(status='unavailable')
    if not rows:
        raise ValueError('Recorded runner elapsed time requires phases')

    game, scenario = value.get('game'), value.get('scenario')
    if not isinstance(game, str) or len(game) > 24 or not isinstance(scenario, str) or len(scenario) > 24:
        raise ValueError('Runner phase timings require a game and scenario')
    select_profile(game, scenario)

    def seconds(number):
        if type(number) not in (int, float) or not 0 <= number <= 86400:
            raise ValueError('Runner phase seconds must be finite and within one day')
        return number

    total = seconds(value.get('seconds'))
    names = tuple(row.get('name') for row in rows)
    work = names[:-1] if names[-1] == 'cleanup' else names
    if not work or len(work) >= len(RUNNER_PHASES) or work != RUNNER_PHASES[:len(work)]:
        raise ValueError('Runner phase order differs')

    runner_status = value['status']
    if runner_status == 'passed' and (names != RUNNER_PHASES or any(row.get('status') != 'passed' for row in rows)):
        raise ValueError('Passed runner requires all completed timing phases')

    phases = []
    previous_end = 0.0
    error = value.get('error')
    interrupted = runner_status == 'failed' and isinstance(error, dict) and error.get('type') == 'KeyboardInterrupt'
    for idx, row in enumerate(rows):
        status = row.get('status')
        if status not in ('passed', 'failed'):
            if status != 'running' or not interrupted or not row.get('completed_utc') or idx != len(work) - 1:
                raise ValueError('Runner phase completion differs')
            status = 'interrupted'
        if idx < len(work) - 1 and status != 'passed':
            raise ValueError('Runner phase continued after failure')
        start = seconds(row.get('elapsed_start'))
        duration = seconds(row.get('seconds'))
        end = start + duration
        # Each runner timestamp or interval is rounded independently to 4 places.
        if start + PHASE_ROUNDING_TOLERANCE < previous_end or end > total + PHASE_ROUNDING_TOLERANCE:
            raise ValueError('Runner phases overlap or extend beyond total elapsed time')
        previous_end = end
        phases.append(dict(name=row['name'], status=status, seconds=duration))
    return dict(status='recorded', game=game, scenario=scenario, runner_status=runner_status, seconds=total, phases=phases)


def known_field_evidence(value,directory,profile):
    """Recompute persisted known-field matches; never supply fresh observations."""
    contract_path=directory/'known-field-contract.json'
    inputs=value['inputs']
    present=('known_field_contract_sha256' in inputs or 'known_field_samples' in value or
             contract_path.exists() or contract_path.is_symlink())
    if not present:return None
    if value['scenario']!='core-lifecycle':raise ValueError('Known-field packet requires core lifecycle reload evidence')
    if (value.get('launch_arguments')!=['-resume_latest'] or
            value['cleanup'].get('save_isolation',{}).get('originals_restored') is not True):
        raise ValueError('Known-field packet requires builtin resume and restored isolated saves')
    if contract_path.is_symlink() or not contract_path.is_file() or contract_path.resolve().parent!=directory.resolve():
        raise ValueError('Known-field contract must be a direct regular receipt file')
    digest=hashlib.sha256(contract_path.read_bytes()).hexdigest()
    if inputs.get('known_field_contract_sha256')!=digest:
        raise ValueError('Known-field copied contract hash differs or is missing')
    from known_field import validate_contract_inventory,compare
    contract=validate_contract_inventory(read(contract_path),profile,inputs['test_save_fixture'])
    if read(directory/'identity.json')['sha256']!=profile['sha256']:
        raise ValueError('Known-field bound process build differs')
    core=value['samples'][-1]
    updates=core['api']['updates'];owner=core['independent']['owner_thread']
    if (type(owner) is not int or owner<=0 or core['api']['build_sha256']!=profile['sha256'] or
            updates['source']!='fdk.application.update' or type(updates['thread']) is not int or
            updates['thread']!=owner or type(updates['count']) is not int or updates['count']<=0):
        raise ValueError('Known-field independent core owner/update binding is invalid')
    groups=value.get('known_field_samples')
    if not isinstance(groups,list) or [g['label'] for g in groups]!=['before-reload','after-reload']:
        raise ValueError('Known-field before/after reload samples are missing or duplicated')
    previous=None;first=None;observations=0
    for group in groups:
        samples=group['observations']
        if not isinstance(samples,list) or len(samples)!=2:
            raise ValueError('Known-field requires two observations per reload generation')
        for sample in samples:
            match=compare(sample['before'],sample['api'],sample['battle'],sample['after'],contract)
            if match is None:raise ValueError('Known-field observation is unavailable')
            if json.dumps(match,sort_keys=True,allow_nan=False)!=json.dumps(sample['match'],sort_keys=True,allow_nan=False):
                raise ValueError('Known-field stored match differs from independently recomputed evidence')
            if match['owner_thread']!=owner or match['update_count']<=updates['count']:
                raise ValueError('Known-field sample differs from independent core owner/progress')
            if previous and (match['owner_thread']!=previous['owner_thread'] or match['update_count']<=previous['update_count']):
                raise ValueError('Known-field owner/progress does not advance within and across reload generations')
            if first is None:first=match
            previous=match;observations+=1
    return dict(contract_sha256=digest,map_id=contract['map_id'],observations=observations,
                owner_thread=first['owner_thread'],first_update=first['update_count'],last_update=previous['update_count'])


def scene_inventory_evidence(value,profile):
    marker='independent-scene-inventory-across-reload';present='scene_inventory_samples' in value
    if not present and marker not in value.get('assertions',[]):return None
    from scene_inventory import PROFILES,compare,validate
    from runtime_status import validate as validate_status
    binding=PROFILES.get(profile['id'])
    if (not present or marker not in value.get('assertions',[]) or value['scenario']!='core-lifecycle' or
            binding is None or any(profile[k]!=binding[k] for k in ('executable','sha256'))):
        raise ValueError('Scene inventory requires its complete supported core packet')
    groups=value['scene_inventory_samples']
    if not isinstance(groups,list) or [g['label'] for g in groups]!=['startup','before-reload','after-reload']:
        raise ValueError('Scene inventory comparison phases are missing or duplicated')
    owner=value['samples'][-1]['independent']['owner_thread'];previous=None;observations=0
    if type(owner) is not int or owner<=0:raise ValueError('Scene inventory core owner is invalid')
    for group in groups:
        if not isinstance(group['observations'],list) or len(group['observations'])!=2:
            raise ValueError('Two Scene inventory observations required per phase')
        for row in group['observations']:
            snapshot=compare(row['before'],row['api'],row['after'],profile);status=row['status'];section=status['scene_inventory']
            checked=validate_status(status['observation'],profile)
            if (checked['ready'] is not True or status['ready'] is not True or
                    status['observation']['capabilities'].get('scene_inventory') is not True or
                    section['supported'] is not True or section['available'] is not (snapshot is not None) or
                    validate(section['snapshot'],profile)!=snapshot):
                raise ValueError('Scene inventory status/capability differs from copied data')
            u=row['updates'];native=row['independent']
            if (u!=status['observation']['updates'] or type(u['thread']) is not int or u['thread']!=owner or
                    type(u['count']) is not int or u['count']<=0 or type(native['owner_thread']) is not int or
                    native['owner_thread']!=owner or native['entry_jump'] is not True or native['original_tail_matches'] is not True):
                raise ValueError('Scene inventory independent owner/progress differs')
            if previous is not None and u['count']<=previous['count']:raise ValueError('Scene inventory progress did not advance')
            previous=u;observations+=1
    return dict(observations=observations,last=groups[-1]['observations'][-1]['api'])


def scene_actors_evidence(value,profile):
    marker='independent-scene-actors-across-reload';present='scene_actors_samples' in value
    if not present and marker not in value.get('assertions',[]):return None
    from scene_actors import PROFILES,compare,validate
    from runtime_status import validate as validate_status
    binding=PROFILES.get(profile['id'])
    if (not present or marker not in value.get('assertions',[]) or value['scenario']!='core-lifecycle' or
            binding is None or any(profile[k]!=binding[k] for k in ('executable','sha256'))):
        raise ValueError('Scene actors requires its complete supported core packet')
    groups=value['scene_actors_samples']
    if not isinstance(groups,list) or [g['label'] for g in groups]!=['startup','before-reload','after-reload']:
        raise ValueError('Scene actors comparison phases are missing or duplicated')
    owner=value['samples'][-1]['independent']['owner_thread'];previous=None;observations=0
    if type(owner) is not int or owner<=0:raise ValueError('Scene actors core owner is invalid')
    for group in groups:
        if not isinstance(group['observations'],list) or len(group['observations'])!=2:
            raise ValueError('Two Scene actors observations required per phase')
        for row in group['observations']:
            snapshot=compare(row['before'],row['api'],row['after'],profile);status=row['status'];section=status['scene_actors']
            checked=validate_status(status['observation'],profile)
            if (checked['ready'] is not True or status['ready'] is not True or
                    status['observation']['capabilities'].get('scene_actors') is not True or
                    section['supported'] is not True or section['available'] is not (snapshot is not None) or
                    validate(section['snapshot'],profile)!=snapshot):
                raise ValueError('Scene actors status/capability differs from copied data')
            u=row['updates'];native=row['independent']
            if (u!=status['observation']['updates'] or type(u['thread']) is not int or u['thread']!=owner or
                    type(u['count']) is not int or u['count']<=0 or type(native['owner_thread']) is not int or
                    native['owner_thread']!=owner or native['entry_jump'] is not True or native['original_tail_matches'] is not True):
                raise ValueError('Scene actors independent owner/progress differs')
            if previous is not None and u['count']<=previous['count']:raise ValueError('Scene actors progress did not advance')
            previous=u;observations+=1
    return dict(observations=observations,last=groups[-1]['observations'][-1]['api'])



def scene_actor_metadata_evidence(value,profile):return owned_actor_evidence(value,profile,'scene_actor_metadata')

def scene_actor_spatial_evidence(value,profile):return owned_actor_evidence(value,profile,'scene_actor_spatial')


def owned_actor_evidence(value,profile,kind):
    import importlib
    module=importlib.import_module(kind)
    PROFILES,compare,validate=module.PROFILES,module.compare,module.validate
    wire_bytes=importlib.import_module("export_"+kind).wire_bytes
    signature=getattr(module,"bits",lambda value:value)
    name=kind.removeprefix("scene_actor_")
    marker='independent-'+kind.replace('_','-')+'-across-reload';present=kind+'_samples' in value
    if not present and marker not in value.get('assertions',[]):return None
    from runtime_status import validate as validate_status
    binding=PROFILES.get(profile['id'])
    if (not present or marker not in value.get('assertions',[]) or value['scenario']!='core-lifecycle' or
            binding is None or any(profile[k]!=binding[k] for k in ('executable','sha256'))):
        raise ValueError(f'Actor {name} requires its complete supported core packet')
    groups=value[kind+'_samples']
    if not isinstance(groups,list) or [g['label'] for g in groups]!=['startup','before-reload','after-reload']:
        raise ValueError(f'Actor {name} comparison phases are missing or duplicated')
    owner=value['samples'][-1]['independent']['owner_thread'];previous=None;observations=0
    if type(owner) is not int or owner<=0:raise ValueError(f'Actor {name} core owner is invalid')
    for group in groups:
        if not isinstance(group['observations'],list) or len(group['observations'])!=2:
            raise ValueError(f'Two Actor {name} observations required per phase')
        for row in group['observations']:
            snapshot=compare(row['before'],row['api'],row['after'],profile);status=row['status'];section=status[kind]
            checked=validate_status(status['observation'],profile)
            transfer=section.get('transfer')
            if (not isinstance(transfer,dict) or transfer.get('cleanup_confirmed') is not True or transfer.get('cleanup_state')!='deleted' or
                    type(transfer.get('bytes')) is not int or not 4<=transfer['bytes']<=2*1024*1024 or
                    transfer['bytes']!=wire_bytes(snapshot) or type(transfer.get('pages')) is not int or transfer['pages']!=(transfer['bytes']+8191)//8192 or
                    not isinstance(transfer.get('key'),str) or re.fullmatch(r'__fdkss_owned_[0-9a-f]{32}',transfer['key']) is None):
                raise ValueError(f'Actor {name} transfer receipt is missing or unresolved')
            if (checked['ready'] is not True or status['ready'] is not True or
                    status['observation']['capabilities'].get(kind) is not True or
                    section['supported'] is not True or section['available'] is not (snapshot is not None) or
                    signature(validate(section['snapshot'],profile))!=signature(snapshot)):
                raise ValueError(f'Actor {name} status/capability differs from copied data')
            u=row['updates'];native=row['independent']
            if (u!=status['observation']['updates'] or type(u['thread']) is not int or u['thread']!=owner or
                    type(u['count']) is not int or u['count']<=0 or type(native['owner_thread']) is not int or
                    native['owner_thread']!=owner or native['entry_jump'] is not True or native['original_tail_matches'] is not True):
                raise ValueError(f'Actor {name} independent owner/progress differs')
            if previous is not None and u['count']<=previous['count']:raise ValueError(f'Actor {name} progress did not advance')
            previous=u;observations+=1
    return dict(observations=observations,last=groups[-1]['observations'][-1]['api'])


def timing_evidence(value,profile,kind):
    marker='independent-'+kind.replace('_','-')+'-across-reload'
    present=kind+'_samples' in value
    if not present and marker not in value.get('assertions',[]):return None
    if kind=='application_timing':
        from application_timing import PROFILES,validate_packet,validate as validate_timing
        binding=PROFILES.get(profile['id']);same=lambda a,b:a==b
    elif kind=='framework_timing':
        from functools import partial
        from framework_timing import PROFILES,validate_packet,validate as validate_timing,bits
        binding=PROFILES.get(profile['id']);same=lambda a,b:bits(a,profile)==bits(b,profile)
        validate_packet=partial(validate_packet,profile=profile)
        validate_timing=partial(validate_timing,profile=profile)
    else:raise ValueError('Unknown timing evidence kind')
    from runtime_status import validate as validate_status
    if (not present or marker not in value.get('assertions',[]) or value['scenario']!='core-lifecycle' or
            binding is None or any(profile[k]!=binding[k] for k in ('executable','sha256'))):
        raise ValueError('Timing requires its complete supported core comparison packet')
    groups=value[kind+'_samples']
    if not isinstance(groups,list) or [g['label'] for g in groups]!=['startup','before-reload','after-reload']:
        raise ValueError('Timing comparison phases are missing or duplicated')
    owner=value['samples'][-1]['independent']['owner_thread'];previous=None;observations=0
    if type(owner) is not int or owner<=0:raise ValueError('Timing core owner is invalid')
    for group in groups:
        rows=group['observations']
        if not isinstance(rows,list) or len(rows)!=2:raise ValueError('Two timing observations required per phase')
        for row in rows:
            api=validate_packet(row['comparison']);status=row['status']
            checked=validate_status(status['observation'],profile);section=status[kind]
            if (status['ready'] is not True or checked['ready'] is not True or
                    status['observation']['capabilities'].get(kind) is not True or
                    section['supported'] is not True or section['available'] is not True or not same(validate_timing(section['snapshot']),api)):
                raise ValueError('Timing status/capability differs from independent comparison')
            u=row['updates'];native=row['independent']
            if (u!=status['observation']['updates'] or type(u['count']) is not int or u['count']<=0 or
                    type(u['thread']) is not int or u['thread']!=owner or
                    type(native['owner_thread']) is not int or native['owner_thread']!=owner or
                    native['entry_jump'] is not True or native['original_tail_matches'] is not True):
                raise ValueError('Timing independent core owner/progress differs')
            if previous is not None and u['count']<=previous['count']:raise ValueError('Timing Framework progress did not advance')
            previous=u;observations+=1
    return dict(observations=observations,last=groups[-1]['observations'][-1]['comparison']['api'])


def application_timing_evidence(value,profile):return timing_evidence(value,profile,'application_timing')
def framework_timing_evidence(value,profile):return timing_evidence(value,profile,'framework_timing')


def native_clock_evidence(value, directory, profile):
    if 'native_clock_inputs' not in value:
        return None
    from game_test_inputs import file_bytes,digest
    from run_game_tests import validate_core

    inputs=value['native_clock_inputs']
    if (value['scenario']!='core-lifecycle' or not isinstance(inputs,dict) or
            set(inputs)!={'Native/main.dll','Scripts/main.lua'} or
            any(not isinstance(sha,str) or not re.fullmatch('[0-9a-f]{64}',sha) for sha in inputs.values()) or
            value['native_clock_sha256']!=inputs['Native/main.dll']):
        raise ValueError('NativeClock stage declaration differs')
    directory=directory.resolve()
    mod=directory/'stage/bin/Mods/NativeClock'
    for name,expected in inputs.items():
        artifact=mod/name
        if not artifact.resolve().is_relative_to(directory) or digest(file_bytes(artifact))!=expected:
            raise ValueError('NativeClock staged fixture differs: '+name)
    marker=mod/'enabled.txt'
    if not marker.resolve().is_relative_to(directory) or file_bytes(marker):
        raise ValueError('NativeClock enable marker differs')

    generations=[row['generation'] for row in value['probe_sources']]
    ready=[row['evidence'] for row in value['startup_transitions'] if row['transition']=='core-owner-lifecycle-and-timer-ready']
    samples=value['native_clock_samples']
    if not isinstance(samples,list) or len(samples)!=len(ready) or len(samples)!=len(generations) or len(samples)!=2:
        raise ValueError('NativeClock requires both reload generations')
    for row,readiness,generation in zip(samples,ready,generations):
        native=readiness['independent']
        validate_core(readiness['api'],native,profile,generation)
        if (set(row)!={'elapsed','frames','pre','post','engine_thread','callback_thread','generation'} or
                row['generation']!=generation or type(row['callback_thread']) is not int or
                not 0<row['callback_thread']<=0xffffffff or row['callback_thread']!=native['owner_thread'] or
                type(row['elapsed']) not in (int,float) or not math.isfinite(row['elapsed']) or row['elapsed']<=0 or
                any(type(row[key]) is not int or not 0<=row[key]<=0x7fffffffffffffff for key in ('frames','pre','post','engine_thread')) or
                not row['frames'] or row['engine_thread']>0xffffffff):
            raise ValueError('NativeClock owner/progress evidence differs')
    if value['cleanup'].get('native_clock_stopped') is not True:
        raise ValueError('NativeClock stop evidence is missing')
    return dict(samples=len(samples),dll_sha256=inputs['Native/main.dll'],lua_sha256=inputs['Scripts/main.lua'])


def sky2_title_evidence(value, directory, profile):
    path = directory/'sky2-title-before-attach.json'
    transitions = value.get('startup_transitions', [])
    names = [row.get('transition') if isinstance(row,dict) else None for row in transitions]
    title = 'sky2-title-before-attach'
    if 'sky2_title_state' not in value and title not in names and not path.exists() and not path.is_symlink():
        return None
    from sky2_title_state import MAX_BYTES, audit as audit_title, load

    if (profile['id'] != 'sky2' or value['scenario'] != 'core-lifecycle' or value.get('launch_arguments', []) != [] or
            names.count(title) != 1 or not path.is_file() or path.is_symlink() or path.resolve().parent != directory):
        raise ValueError('Invalid natural Sky2 title observation route')
    baseline = 'original-engine-contract-ready'
    owner = 'core-owner-lifecycle-and-timer-ready'
    if baseline not in names or owner not in names or not names.index(baseline) < names.index(title) < names.index(owner):
        raise ValueError('Sky2 title receipt must precede core attachment evidence')
    recorded, sha256 = load(path, limit=MAX_BYTES)
    expected = dict(receipt=path.name, sha256=sha256, status='condition-met')
    if value['sky2_title_state'] != expected or transitions[names.index(title)]['evidence'] != expected:
        raise ValueError('Sky2 title receipt hash or transition differs')
    if not isinstance(recorded,dict) or recorded.get('version') != 1:
        raise ValueError('Owned Sky2 title receipt requires the phase-5 view')
    summary = audit_title(recorded,profile)
    limits = recorded['options']
    if limits['enabled'] is not True or limits['samples'] != 3 or limits['interval'] != .25 or limits['timeout'] > 45:
        raise ValueError('Sky2 title receipt differs from the owned runner condition')
    identity = read(directory/'identity.json')
    captured = recorded['identity']
    if (any(captured[key] != identity[key] for key in ('pid','creation_filetime','sha256','image_base')) or
            PureWindowsPath(captured['path']) != PureWindowsPath(identity['path'])):
        raise ValueError('Sky2 title receipt belongs to a different process')
    return dict(sha256=sha256, **summary)


def external_startup_evidence(value,directory,profile):
    name = 'external-startup-state'
    path = directory/(name+'.json')
    transitions = value.get('startup_transitions',[])
    names = [row.get('transition') if isinstance(row,dict) else None for row in transitions]
    if 'external_startup_state' not in value and name not in names and not path.exists() and not path.is_symlink():
        return None
    from live_actor_query_report import load
    from memory_state_report import check
    from memory_state_trace import MAX_BYTES

    baseline = 'original-engine-contract-ready'
    owner = 'core-owner-lifecycle-and-timer-ready'
    if (value['scenario']!='core-lifecycle' or names.count(baseline)!=1 or names.count(name)!=1 or owner not in names or
            not names.index(baseline)<names.index(name)<names.index(owner) or not path.is_file() or
            path.is_symlink() or path.resolve().parent!=directory):
        raise ValueError('External startup trace must follow original evidence and precede attachment')
    recorded,digest = load(path,limit=MAX_BYTES)
    summary = check(recorded)
    if summary['status']!='passed' or summary['game']!=profile['id'] or summary['attachment_observed'] is not False:
        raise ValueError('External startup trace requires the pinned game and no observed FDKss module')
    declaration = value['external_startup_state']
    timing = declaration.get('timing') if isinstance(declaration,dict) else None
    expected = dict(receipt=path.name,sha256=digest,status=recorded['status'])
    if timing is not None:
        if timing!=external_startup_timing(profile,True):
            raise ValueError('External startup timing differs from the pinned game mode')
        expected['timing'] = timing
    if declaration!=expected or transitions[names.index(name)]['evidence']!=expected:
        raise ValueError('External startup receipt hash or transition differs')
    map_id = None
    if 'known_field_contract_sha256' in value.get('inputs',{}):
        map_id = read(directory/'known-field-contract.json')['map_id']
    limits = recorded['limits']
    version = {None:1,'framework_timing':2,'application_timing':3}[timing]
    if (recorded['version']!=version or limits['samples']!=2 or limits['interval_seconds']!=.2 or limits['timeout_seconds']>10 or
            limits['map_id']!=map_id or limits['state_id'] is not None or limits['scene_identifier'] is not None):
        raise ValueError('External startup trace differs from the owned runner conditions')
    identity = read(directory/'identity.json')
    captured = recorded['identity']
    if (any(captured[key]!=identity[key] for key in ('pid','creation_filetime','sha256','image_base')) or
            PureWindowsPath(captured['path'])!=PureWindowsPath(identity['path'])):
        raise ValueError('External startup trace belongs to a different process')
    result = dict(sha256=digest,observations=summary['stored_observations'],transition_gaps=summary['transition_gaps'],
                  attachment_observed=False,last=summary['last'])
    if timing:
        result['timing'] = timing
    return result


def current_scene_evidence(value,profile):
    marker='independent-stored-scene-field-across-reload'
    present='current_scene_samples' in value
    if not present and marker not in value.get('assertions',[]):return None
    if not present or marker not in value.get('assertions',[]) or value['scenario']!='core-lifecycle':
        raise ValueError('Current-scene packet or assertion is missing')
    if value['cleanup'].get('current_scene_observer_stopped') is not True:
        raise ValueError('Current scene observer cleanup is missing')
    from current_scene import compare,observer_matches,validate
    groups=value['current_scene_samples']
    if not isinstance(groups,list) or [g['label'] for g in groups]!=['startup','before-reload','after-reload']:
        raise ValueError('Current-scene phases are missing or duplicated')
    previous=None;observations=0
    legacy=None
    expected=None
    if value.get('scene_load_samples'):
        from current_scene import expected_from_path
        path=value['scene_load_samples'][0]['api']['path']
        expected=expected_from_path(path,profile)
    for group in groups:
        rows=group['observations']
        if not isinstance(rows,list) or len(rows)!=2:raise ValueError('Two current-scene copies required per phase')
        for row in rows:
            snapshot=compare(row['before'],row['api'],row['after'],profile)
            observer=row['observer']
            if legacy is None:
                legacy=isinstance(observer,dict) and set(observer)=={'observations','snapshot'}
            if not observer_matches(observer,snapshot,profile,legacy=legacy):
                raise ValueError('Current scene observer does not match copied API evidence')
            if not legacy and observer!=rows[0]['observer']:
                raise ValueError('Current scene pair crosses an observation boundary')
            u=row['updates'];owner=row['independent']['owner_thread']
            if (type(owner) is not int or owner<=0 or u['source']!='fdk.framework.frame' or
                    type(u['thread']) is not int or u['thread']!=owner or type(u['count']) is not int or u['count']<=0):
                raise ValueError('Current-scene independent owner/update evidence differs')
            if previous and (u['thread']!=previous['thread'] or u['count']<=previous['count']):
                raise ValueError('Current-scene observations do not advance across phases')
            if group['label']!='startup' and expected is not None and (snapshot!=expected or validate(row['expected'],profile)!=expected):
                raise ValueError('Current-scene field differs from the accepted fixture')
            previous=u;observations+=1
    return dict(observations=observations,last=groups[-1]['observations'][-1]['api'])


def scene_trace_evidence(trace,profile):
    """Recompute new scene conditions, retaining legacy traces without that field."""
    condition=trace['condition'];observations=trace['observations']
    present=any('current_scene' in row['evidence']['api'] for row in observations)
    if 'current_scene' not in condition and not present:return None
    if condition.get('current_scene') is not True or 'scene_identifier' not in condition or not present:
        raise ValueError('Requested scene trace condition/copy evidence is missing')
    required=condition['consecutive_samples'];target=condition['scene_identifier'];state_id=condition['state_id']
    validate_options(required,1,.1,state_id,profile,True,target)
    from current_scene import compare as compare_scene
    from runtime_status import validate as validate_status
    events=[]
    for kind,rows in (('sample',observations),('gap',trace['gaps'])):
        previous=-1
        for row in rows:
            elapsed=row['elapsed_seconds']
            if type(elapsed) not in (int,float) or not math.isfinite(elapsed) or elapsed<previous or elapsed<0:
                raise ValueError('Scene trace event time is invalid or regressed')
            previous=elapsed
            events.append((elapsed,0 if kind=='sample' else 1,kind,row))
    last=None;streak=0
    # A tied gap conservatively resets after a sample; no guessed event ordering.
    for _,_,kind,row in sorted(events,key=lambda x:(x[0],x[1])):
        if kind=='gap':streak=0;continue
        evidence=row['evidence'];api=evidence['api'];before=evidence['independent_before'];after=evidence['independent_after']
        validated=validate_status(api['observation'],profile)
        if api['ready'] is not validated['ready']:raise ValueError('Scene trace copied readiness differs from core values')
        check_core(api,before['framework'],after['framework'],profile)
        from application_state import compare as compare_state
        for key in ('application_state','application_viewport'):
            if key in before:compare_state(before[key],api[key]['snapshot'],after[key])
        section=api['current_scene']
        if (api['observation']['capabilities'].get('current_scene') is not True or section['supported'] is not True or
                section['available'] is not (section['snapshot'] is not None)):
            raise ValueError('Scene trace capability/availability differs')
        compare_scene(before['current_scene'],section['snapshot'],after['current_scene'],profile)
        current=compact(evidence)
        if last and (current['owner_thread']!=last['owner_thread'] or current['update_count']<last['update_count']):
            raise ValueError('Scene trace owner/progress regressed')
        matches=state_id is None or current['application_state']==dict(state_id=state_id)
        if target is not None:matches=matches and current['current_scene'] is not None and current['current_scene']['value']==target
        advancing=last is None or current['update_count']>last['update_count']
        streak=streak+1 if matches and advancing else 0;last=current
    if (type(trace['summary']['consecutive_matches']) is not int or trace['summary']['consecutive_matches']!=streak or streak<required):
        raise ValueError('Scene trace condition streak does not follow its evidence/gaps')
    return dict(samples=len(observations),target=target,consecutive_matches=streak)


def extra_native_evidence(value,identity,profile):
    from scene_loads import LOADERS
    from title_phase import ENTRY,SIZE,BODY_SHA256,compare as compare_title
    restored=[]
    title=any(s.get('api',{}).get('capabilities',{}).get('title_phase') is True for s in value.get('samples',[]))
    title=title or value.get('scene_preparation',{}).get('kind')=='native-title-phase'
    native_route=value.get('scene_preparation',{}).get('kind') in ('native-title-phase','native-title-memory')
    checks=[('scene_loader_baseline','scene_loader_restored',bool(value.get('scene_load_samples')) or native_route,LOADERS.get(profile['executable'])),
            ('title_phase_baseline','title_phase_restored',title,(profile['sha256'],ENTRY,SIZE,BODY_SHA256) if profile['id']=='daybreak1' else None)]
    for baseline_key,cleanup_key,required,pin in checks:
        before=value.get(baseline_key);after=value['cleanup'].get(cleanup_key)
        if before is None and after is None and not required:continue
        if pin is None or not isinstance(before,dict) or not isinstance(after,dict):
            raise ValueError('Missing additional native restoration evidence: '+cleanup_key)
        expected=dict(pid=identity['pid'],entry_rva=hex(pin[1]),bytes=pin[2],sha256=pin[3],verified=True)
        if any(row.get(k)!=v for row in (before,after) for k,v in expected.items()):
            raise ValueError('Additional native restoration identity/body differs: '+cleanup_key)
        restored.append(cleanup_key)
    prep=value.get('scene_preparation',{})
    if native_route:
        memory=prep['kind']=='native-title-memory'
        kyoto=profile['id']=='kyoto'
        allowed=('daybreak2','horizon','kyoto') if memory else ('daybreak1',)
        phases=[4,8,8] if kyoto else [7,14] if profile['id']=='horizon' else [6,13]
        keys=[13,87,13] if kyoto else [13,13]
        if profile['id'] not in allowed or [g['phase'] for g in prep['gates']]!=phases or len(prep['inputs'])!=len(keys):
            raise ValueError('Native title route gates/inputs differ')
        if kyoto and (type(prep.get('version')) is not int or prep['version']!=5 or
                      any(g['selection_index']!=expected or type(g['selection_index']) is not type(expected)
                          for g,expected in zip(prep['gates'],(None,1,0))) or
                      any(g['main_selection_id']!=expected or type(g['main_selection_id']) is not type(expected)
                          for g,expected in zip(prep['gates'],(0,None,None)))):
            raise ValueError('Kyoto title route version/selections differ')
        if 'input_method' in prep:
            labels = ('continue-known-copied-save', 'select-confirmation-yes', 'confirm-known-copied-save')
            if not kyoto or prep['input_method'] != 'protected-kyoto-dispatch' or any(
                    item != dict(label=label, vk=vk, pressed_flags=7, released_flags=8)
                    for item, label, vk in zip(prep['inputs'], labels, keys)):
                raise ValueError('Protected Kyoto route input or release differs')
        elif any(i.get('vk')!=vk or i.get('held_ms')!=80 for i,vk in zip(prep['inputs'],keys)):
            raise ValueError('Native title route input differs')
        for gate in prep['gates']:
            observations=gate['observations']
            if len(observations)!=2:raise ValueError('Two title observations required per gate')
            if memory:
                from application_state import compare as compare_application
                for sample in observations:
                    before,after=sample['before'],sample['after']
                    for row in (before,after):
                        if row['state_id']!=gate['phase'] or row['requested_state_id']!=gate['phase'] or type(row['frame_count']) is not int or not 1<=row['frame_count']<=0x7ffffff8 or type(row['stack_position']) is not int or not 0<=row['stack_position']<(16 if kyoto else 4):
                            raise ValueError('Diagnostic title gate contains invalid/wrong state')
                        if kyoto and (row['selection_index']!=gate['selection_index'] or
                                      type(row['selection_index']) is not type(gate['selection_index']) or
                                      row['main_selection_id']!=gate['main_selection_id'] or
                                      type(row['main_selection_id']) is not type(gate['main_selection_id'])):
                            raise ValueError('Kyoto title selection differs from the required input gate')
                    if before['stack_position']!=after['stack_position'] or after['frame_count']<before['frame_count']:
                        raise ValueError('Diagnostic title source transitioned/reset during gate')
                    evidence=sample['application_state_evidence']
                    compare_application(evidence['before'],evidence['api'],evidence['after'])
                    application=3 if kyoto else 4
                    if sample['application_state']!=dict(state_id=application) or evidence['api']!=sample['application_state']:
                        raise ValueError('Diagnostic title gate lacks independently checked application baseline'+str(application))
                if observations[1]['after']['frame_count']<=observations[0]['after']['frame_count']:
                    raise ValueError('Diagnostic title counter stalled across gate observations')
                if kyoto and (observations[1]['before']['stack_position']!=observations[0]['after']['stack_position'] or
                              observations[1]['before']['frame_count']<observations[0]['after']['frame_count']):
                    raise ValueError('Kyoto title record changed/reset across gate observations')
                continue
            for sample in observations:
                compare_title(sample['before'],sample['api'],sample['after'])
                api=sample['api']
                if api['state_id']!=gate['phase'] or api['requested_state_id']!=gate['phase'] or api['frame_count']<1 or api['age_milliseconds']>250:
                    raise ValueError('Native title gate contains a stale/wrong phase')
            a,b=[s['api'] for s in observations]
            if b['samples']<=a['samples'] or b['update_thread']!=a['update_thread']:
                raise ValueError('Native title gate did not advance on its recorded thread')
    return restored


def background_trace_evidence(value, identity, traces):
    packets=value.get('background_traces')
    if packets is None:return None
    if (value['scenario']!='core-lifecycle' or not isinstance(packets,list) or
            [r['label'] for r in packets]!=['before-reload','after-reload'] or
            [r['label'] for r in traces]!=['before-reload','after-reload']):
        raise ValueError('Background traces require both linked core generations')
    ids=[];samples=0
    def state(row,hwnd,elapsed=False):
        if (not isinstance(row,dict) or set(row)!={'hwnd','minimized','visible','foreground'}|({'elapsed_seconds'} if elapsed else set()) or
                type(row['hwnd']) is not int or row['hwnd']!=hwnd or
                type(row['minimized']) is not bool or type(row['visible']) is not bool or
                type(row['foreground']) is not int or not 0<=row['foreground']<=0xffffffffffffffff):
            raise ValueError('Invalid observed background OS state')
        if elapsed and (type(row['elapsed_seconds']) not in (int,float) or not 0<=row['elapsed_seconds']<=3600):
            raise ValueError('Invalid OS request observation time')
    def request(row,hwnd,target):
        fields={'version','request_id','pid','creation_filetime','hwnd','minimized','before','observations','omitted_observations','last','request_started','request_completed','status'}
        if (not isinstance(row,dict) or set(row)!=fields or type(row['version']) is not int or row['version']!=1 or
                type(row['request_id']) is not int or not 0<row['request_id']<=0xffffffff or
                row['pid']!=identity['pid'] or type(row['pid']) is not int or
                row['creation_filetime']!=identity['creation_filetime'] or type(row['creation_filetime']) is not int or
                type(row['hwnd']) is not int or row['hwnd']!=hwnd or row['minimized'] is not target or
                row['request_completed'] is not True or row['status']!='completed' or type(row['request_started']) is not bool):
            raise ValueError('Completed owned OS window request required')
        ids.append(row['request_id']);state(row['before'],hwnd)
        observations=row['observations']
        if not isinstance(observations,list) or len(observations)>64 or type(row['omitted_observations']) is not int or row['omitted_observations']!=0:
            raise ValueError('Unexpected OS request history bounds')
        previous=-1
        for item in observations:
            state(item,hwnd,True)
            if item['elapsed_seconds']<previous:raise ValueError('OS request history regressed')
            previous=item['elapsed_seconds']
        if row['request_started']:
            if not observations or row['last']!=observations[-1]:raise ValueError('Queued OS request lacks completion evidence')
            state(row['last'],hwnd,True)
        elif observations or row['last']!=row['before'] or row['before']['minimized'] is not target:
            raise ValueError('Unissued OS request differs from its already-observed state')
        if row['last']['minimized'] is not target:raise ValueError('OS request target was not observed')
    hwnd=None
    for packet in packets:
        if (not isinstance(packet,dict) or set(packet)!={'label','version','status','initial','minimize','readiness','after_operation','monitor','restore'} or
                type(packet['version']) is not int or packet['version']!=1 or packet['status']!='passed'):
            raise ValueError('Background phase is failed or incomplete')
        current=packet['initial']['hwnd']
        if type(current) is not int or not 0<current<=0xffffffffffffffff or hwnd is not None and current!=hwnd:raise ValueError('Background window identity changed')
        hwnd=current;state(packet['initial'],hwnd)
        request(packet['minimize'],hwnd,True);request(packet['restore'],hwnd,packet['initial']['minimized'])
        ready=packet['readiness']
        if (not isinstance(ready,dict) or set(ready)!={'ready','observations'} or ready['ready'] is not True or
                not isinstance(ready['observations'],list) or not 1<=len(ready['observations'])<=64):
            raise ValueError('Background readiness observation missing')
        for item in ready['observations']:state(item,hwnd)
        last=ready['observations'][-1]
        if not last['minimized'] or last['foreground'] in (0,hwnd):raise ValueError('Non-game foreground was not observed')
        after=packet['after_operation'];state(after,hwnd)
        if not after['minimized'] or after['foreground']==hwnd:raise ValueError('Game left background state before phase completed')
        monitor=packet['monitor']
        if (not isinstance(monitor,dict) or set(monitor)!={'interval_seconds','samples','game_foreground_samples','non_minimized_samples','no_foreground_samples','error','joined'} or
                monitor['interval_seconds']!=.05 or monitor['joined'] is not True or monitor['error'] is not False or
                type(monitor['samples']) is not int or not 2<=monitor['samples']<=10000 or
                any(type(monitor[k]) is not int or not 0<=monitor[k]<=monitor['samples'] for k in ('game_foreground_samples','non_minimized_samples','no_foreground_samples')) or
                monitor['game_foreground_samples'] or monitor['non_minimized_samples']):
            raise ValueError('Background OS monitor evidence is missing or failed')
        samples+=monitor['samples']
    if len(set(ids))!=len(ids) or ids!=sorted(ids):raise ValueError('Background OS request IDs duplicated or regressed')
    return dict(phases=2,sampled_window_observations=samples,scope='Recorded50ms OS samples only; no atomic desktop history or performance proof')


def sky1_background_evidence(value, directory, identity, frameworks):
    packet = value['sky1_background_updates']
    cleanup = value['cleanup']
    require_sky1_background_case(value['game'],value['scenario'],
        isolated=cleanup.get('save_isolation',{}).get('originals_restored') is True,
        state_trace=bool(frameworks),background_trace=bool(value.get('background_traces')))
    if (not isinstance(packet,dict) or set(packet)!={'original','originals_sha256','phases'} or
            type(packet['original']) is not int or packet['original'] not in (0,1)):
        raise ValueError('Invalid Sky1 background preference declaration')
    original = packet['original']
    original_path = directory/'originals.json'
    restored_path = directory/'originals.json.verified.json'
    for path in (original_path,restored_path):
        if path.is_symlink() or path.resolve().parent!=directory or not path.is_file() or path.stat().st_size>8*1024*1024:
            raise ValueError('Sky1 background preference requires bounded local restoration evidence')
    original_bytes = original_path.read_bytes()
    baseline = json.loads(original_bytes)
    restored = read(restored_path)
    if (hashlib.sha256(original_bytes).hexdigest()!=packet['originals_sha256'] or
            type(baseline.get('expected_background')) is not int or baseline['expected_background']!=original or
            any(baseline[key]!=identity[key] for key in ('pid','creation_filetime','path','sha256','image_base')) or
            restored!=cleanup['hooks_restored'] or restored.get('verified') is not True or
            type(restored.get('background')) is not int or restored['background']!=original or
            any(restored[key]!=identity[key] for key in ('pid','creation_filetime'))):
        raise ValueError('Sky1 background preference differs from original or restored evidence')
    phases = packet['phases']
    labels = ['before-reload','after-reload']
    if not isinstance(phases,list) or [phase['label'] for phase in phases]!=labels or len(frameworks)!=2:
        raise ValueError('Expected Sky1 background preference evidence for both minimized phases')
    keys = ('root','table','owner_thread')
    table = hex(identity['image_base']+SKY1_FRAMEWORK_TABLE_RVA)
    previous = None
    for index,(phase,trace) in enumerate(zip(phases,frameworks)):
        wrote = index==0 and original==0
        required = {'label','before','write_attempted','ready','after'} | ({'ack'} if wrote else set())
        if (set(phase)!=required or phase['write_attempted'] is not wrote or wrote and phase['ack']!='applied'):
            raise ValueError('Sky1 background preference did not use its single declared write')
        before,ready,after = (phase[key] for key in ('before','ready','after'))
        for copy in (before,ready,after):
            if (not isinstance(copy,dict) or set(copy)!=set(keys)|{'active','preference'} or
                    not re.fullmatch(r'0x[1-9a-f][0-9a-f]{0,15}',copy['root']) or copy['table']!=table or
                    type(copy['owner_thread']) is not int or not 0<copy['owner_thread']<=0xffffffff or
                    any(type(copy[key]) is not int or copy[key] not in (0,1) for key in ('active','preference'))):
                raise ValueError('Invalid copied Sky1 background Framework evidence')
        if (before['preference']!=(original if index==0 else 1) or ready['active']!=1 or ready['preference']!=1 or
                after!=ready or previous is not None and before!=previous or
                any(ready[key]!=before[key] for key in keys) or not trace or
                any(any(row[key]!=ready[key] for key in keys) for row in trace)):
            raise ValueError('Sky1 background preference or Framework differs across traces')
        previous = after
    return dict(original=original,restored=restored['background'],writes=int(original==0),phases=len(phases))


def passive_batch_evidence(value,directory,profile,identity,traces=None):
    from pathlib import PureWindowsPath
    from passive_game_report import audit as audit_batch,regular,equal,load,MAX_BATCH_BYTES
    from passive_game_tests import load_manifest
    from prepare_passive_game_tests import configuration
    rows=value['passive_batches']
    if (value['scenario']!='core-lifecycle' or not isinstance(rows,list) or
            [r.get('label') for r in rows]!=['before-reload','after-reload']):
        raise ValueError('Passive checks require both core reload phases')
    summaries=[];modes=set();seen=set();previous=None
    for row in rows:
        label=row['label'];prefix='passive-'+label
        if (set(row)!={'label','manifest','preparation','batch','sha256','manifest_sha256','preparation_sha256','source','mode'} or
                row['manifest']!=prefix+'-manifest.json' or row['preparation']!=prefix+'-preparation.json' or
                row['batch']!=prefix+'/result.json' or row['mode'] not in ('reused-batch','supported-counts')):
            raise ValueError('Passive receipt paths or mode differ')
        folder=directory/prefix
        if folder.is_symlink():raise ValueError('Linked passive batch directory refused')
        checked=audit_batch(folder)
        if checked['status']!='passed' or checked['sha256']!=row['sha256']:raise ValueError('Linked passive batch is failed or changed')
        if checked['sha256'] in seen:raise ValueError('Duplicate passive phase capture')
        seen.add(checked['sha256'])
        batch,digest=load(regular(folder/'result.json'),limit=MAX_BATCH_BYTES)
        if digest!=checked['sha256']:raise ValueError('Passive batch changed after audit')
        config,raw=load_manifest(regular(directory/row['manifest']))
        _,batch_raw=load_manifest(regular(folder/'manifest.json'))
        if (raw!=batch_raw or hashlib.sha256(raw).hexdigest()!=checked['manifest_sha256'] or
                hashlib.sha256(raw).hexdigest()!=row['manifest_sha256']):
            raise ValueError('Prepared passive manifest differs from executed batch')
        prepared,digest=load(regular(directory/row['preparation']),limit=65536)
        if digest!=row['preparation_sha256']:raise ValueError('Passive preparation bytes differ')
        source=directory/'passive-source'
        if source.is_symlink():raise ValueError('Linked saved passive source refused')
        options=dict(reuse_batch=source) if row['mode']=='reused-batch' else dict(with_owned_counts=True)
        expected=configuration(profile['id'],None,'IntegrationProbe',**options)
        if (not equal(config['checks'],expected['checks']) or not equal(config['budget_seconds'],expected['budget']) or
                not equal(row['source'],expected['reused_batch']) or not equal(prepared.get('reused_batch'),expected['reused_batch']) or
                prepared.get('status')!='prepared' or prepared.get('game')!=profile['id'] or
                prepared.get('pid_selection')!='explicit' or prepared.get('manifest_sha256')!=hashlib.sha256(raw).hexdigest() or
                type(prepared.get('checks')) is not int or prepared['checks']!=len(config['checks'])):
            raise ValueError('Passive preflight definitions or preparation differ')
        sessions=config['sessions']
        if len(sessions)!=1:raise ValueError('Owned passive batch must use one session')
        session=sessions[0];module=value['module']
        if (session['id']!=profile['id'] or session['game']!=profile['id'] or session['mod']!='IntegrationProbe' or
                session['pid']!=identity['pid'] or session['creation_filetime']!=identity['creation_filetime'] or
                PureWindowsPath(session['module_path'])!=PureWindowsPath(module['path']) or session['module_sha256']!=module['sha256']):
            raise ValueError('Passive session differs from owned parent')
        current=batch['identities'][session['id']]
        if any(not equal(current[k],identity[k]) for k in ('pid','creation_filetime','path','sha256','image_base')):
            raise ValueError('Passive sampler identity differs from owned parent')
        if (len(current['modules'])!=1 or current['modules'][0]['base']!=module['base'] or
                PureWindowsPath(current['modules'][0]['path'])!=PureWindowsPath(module['path']) or
                current['modules'][0]['disk_sha256']!=module['sha256']):
            raise ValueError('Passive sampler attachment differs from owned parent')
        updates=[]
        for check,linked in zip(config['checks'],batch['checks']):
            child,digest=load(regular(folder/(check['id']+'.json')),limit=8*1024*1024)
            if digest!=linked['sha256']:raise ValueError('Passive sampler changed after audit')
            for sample in child['observations']:
                evidence=sample['evidence'];api=evidence['api'] if check['kind']=='core' else evidence['status']
                updates.append(api['observation']['updates'])
        owners={u['thread'] for u in updates};first=min(u['count'] for u in updates);last=max(u['count'] for u in updates)
        if len(owners)!=1 or previous is not None and (owners!={previous['owner']} or first<=previous['last']):
            raise ValueError('Passive owner/progress did not advance across reload phases')
        owner=next(iter(owners))
        if traces is not None:
            trace=next(t for t in traces if t['label']==label)['last']
            if owner!=trace['owner_thread'] or first<trace['update_count'] or previous is not None and previous['last']>trace['update_count']:
                raise ValueError('Passive samples do not follow their linked state traces')
        previous=dict(owner=owner,last=last)
        modes.add(row['mode']);summaries.append(dict(label=label,sha256=row['sha256'],checks=len(checked['checks']),
            observations=checked['observations'],source=row['source'],owner_thread=owner,first_update=first,last_update=last))
    if len(modes)!=1 or ('supported-counts' in modes and (directory/'passive-source').exists()):
        raise ValueError('Passive source declaration differs across phases')
    return dict(mode=next(iter(modes)),phases=summaries,checks=sum(r['checks'] for r in summaries),
                observations=sum(r['observations'] for r in summaries),scope='Linked passive checks inside monitored owned phases; no rendering or performance proof')


def audit(path, require_traces=False, *, with_timings=False):
    path = Path(path).resolve()
    if path.is_dir(): path = path/'result.json'
    result = dict(receipt=str(path), status='failed')
    try:
        value = read(path)
        if with_timings:
            try:
                result['phase_timings'] = phase_timings(value)
            except ValueError as error:
                result['phase_timings'] = dict(status='invalid', error=str(error))
        if (value.get('format'), value.get('version'), value.get('status')) != ('fdkss.live-integration', 1, 'passed'):
            raise ValueError('Runner receipt is missing, failed or unsupported')
        game, scenario = value['game'], value['scenario']
        result.update(game=game, scenario=scenario)
        profile = select_profile(game, scenario)
        if value['inputs']['executable_sha256'] != profile['sha256']:
            raise ValueError('Runner executable differs from pinned build')
        if value.get('error') or not value['phases'] or any(p['status'] != 'passed' for p in value['phases']):
            raise ValueError('Runner contains a failed/unfinished phase')
        cleanup = value['cleanup']
        if cleanup.get('errors') != [] or cleanup.get('saves_unchanged') is not True or cleanup.get('owned_process_exited') is not True or cleanup.get('hooks_restored', {}).get('verified') is not True:
            raise ValueError('Cleanup evidence is missing or failed')
        if 'save_isolation' in cleanup and cleanup['save_isolation'].get('originals_restored') is not True:
            raise ValueError('Protected original saves were not restored')
        if scenario == 'core-lifecycle' and cleanup.get('lifecycle_stopped_once_per_generation') is not True:
            raise ValueError('Core generation stop evidence is missing')
        field=known_field_evidence(value,path.parent,profile)
        if field is not None:result['known_field']=field
        scene=current_scene_evidence(value,profile)
        if scene is not None:result['current_scene']=scene
        timing=application_timing_evidence(value,profile)
        if timing is not None:result['application_timing']=timing
        framework_timing=framework_timing_evidence(value,profile)
        if framework_timing is not None:result['framework_timing']=framework_timing
        clock=native_clock_evidence(value,path.parent,profile)
        if clock is not None:result['native_clock']=clock
        sky2_title = sky2_title_evidence(value, path.parent, profile)
        if sky2_title is not None:result['sky2_title_state'] = sky2_title
        external_startup = external_startup_evidence(value,path.parent,profile)
        if external_startup is not None:result['external_startup_state'] = external_startup
        inventory=scene_inventory_evidence(value,profile)
        if inventory is not None:result['scene_inventory']=inventory
        metadata=scene_actor_metadata_evidence(value,profile)
        if metadata is not None:result['scene_actor_metadata']=metadata
        spatial=scene_actor_spatial_evidence(value,profile)
        if spatial is not None:result['scene_actor_spatial']=spatial
        actors=scene_actors_evidence(value,profile)
        if actors is not None:result['scene_actors']=actors
        if 'probe_sources' in value:
            probes=value['probe_sources']
            if scenario!='core-lifecycle' or len(probes)!=2 or len({p['generation'] for p in probes})!=2:
                raise ValueError('Expected distinct archived probe generations')
            for probe in probes:
                if not re.fullmatch('[0-9a-f]{32}',probe['generation']) or probe['receipt']!='probes/'+probe['generation']+'.lua':
                    raise ValueError('Invalid archived probe path/generation')
                source=path.parent/probe['receipt']
                if source.is_symlink() or not source.resolve().is_relative_to(path.parent.resolve()) or hashlib.sha256(source.read_bytes()).hexdigest()!=probe['sha256']:
                    raise ValueError('Archived probe source differs')
        if any(value.get(k) is not None for k in ('title_phase_baseline','scene_loader_baseline','scene_preparation')) or value.get('scene_load_samples') or any(s.get('api',{}).get('capabilities',{}).get('title_phase') is True for s in value.get('samples',[])):
            result['additional_native_restoration']=extra_native_evidence(value,read(path.parent/'identity.json'),profile)
        traces = value.get('state_traces', [])
        labels = ['before-reload', 'after-reload'] if scenario == 'core-lifecycle' else ['saved-field']
        if (require_traces or traces) and [t['label'] for t in traces] != labels:
            raise ValueError('Expected state trace generations are missing/duplicated')
        trace_summaries = []
        sky1_frameworks = []
        for row in traces:
            trace_path = path.parent/row['receipt']
            if trace_path.resolve().parent != path.parent or trace_path.is_symlink():
                raise ValueError('Trace receipt must be a direct file beside runner result')
            trace = read(trace_path)
            scene_trace=scene_trace_evidence(trace,profile)
            declared=value.get('scene_trace')
            if declared is not None:
                if (not isinstance(declared,dict) or declared.get('version')!=1 or type(declared.get('version')) is not int or
                        scene_trace is None or declared['expected_identifier']!=scene_trace['target']):
                    raise ValueError('Runner scene trace declaration differs from linked condition')
            if (trace.get('format'), trace.get('version'), trace.get('game'), trace.get('status')) != ('fdkss.game-state-trace', 1, game, 'passed'):
                raise ValueError('Trace is failed or differs from runner game')
            identity = read(path.parent/'identity.json')
            if any(trace['identity'][key] != identity[key] for key in ('pid', 'creation_filetime', 'path', 'sha256', 'image_base')):
                raise ValueError('Trace process identity differs from original bound process')
            module = value['module']
            if not any(m['path'] == module['path'] and m['base'] == module['base'] and m['disk_sha256'] == module['sha256'] for m in trace['identity']['modules']):
                raise ValueError('Trace stage module differs from runner attachment')
            samples, summary = trace['observations'], trace['summary']
            if trace.get('error') or len(samples) < 2 or summary['verified_samples'] != len(samples) or summary['transition_gaps'] != len(trace['gaps']) or summary['consecutive_matches'] < trace['condition']['consecutive_samples'] or summary['last'] != compact(samples[-1]['evidence']):
                raise ValueError('Trace summary disagrees with its evidence')
            # This checks persisted ordering/progress, not original-memory values anew.
            updates = [compact(s['evidence']) for s in samples]
            if any(b['owner_thread'] != a['owner_thread'] or b['update_count'] < a['update_count'] for a, b in zip(updates, updates[1:])) or updates[-1]['update_count'] <= updates[0]['update_count']:
                raise ValueError('Trace owner/progress history is inconsistent')
            trace_summaries.append(dict(label=row['label'], sha256=hashlib.sha256(trace_path.read_bytes()).hexdigest(), **summary))
            if 'sky1_background_updates' in value:
                sky1_frameworks.append([sample['evidence'][side]['framework'] for sample in samples
                                        for side in ('independent_before','independent_after')])
        if value.get('scene_trace') is not None and len(traces)!=2:raise ValueError('Scene trace declaration requires both reload generations')
        if value.get('background_traces') is not None:
            result['background_state']=background_trace_evidence(value,read(path.parent/'identity.json'),traces)
        if 'sky1_background_updates' in value:
            result['sky1_background_updates']=sky1_background_evidence(value,path.parent,read(path.parent/'identity.json'),sky1_frameworks)
        if 'passive_batches' in value:
            if 'background_state' not in result:raise ValueError('Passive checks lack monitored background phases')
            result['passive_checks']=passive_batch_evidence(value,path.parent,profile,read(path.parent/'identity.json'),trace_summaries)
        result.update(status='passed', sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                      state_traces=trace_summaries, cleanup_verified_in_receipt=True)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError,AssertionError,RecursionError,OverflowError) as error:
        result['error'] = str(error)
    return result


def audit_matrix(path,require_traces=False,*,with_timings=False):
    """Validate a saved matrix, archived method inputs and linked real receipts."""
    path=Path(path).resolve();result=dict(receipt=str(path),status='failed',runs=[],errors=[])
    try:
        value=read(path)
        if value.get('format')!='fdkss.game-matrix-result' or value.get('version') not in (1,2):
            raise ValueError('Unknown matrix result format')
        if value['status']!='passed' or value['planned_runs']!=len(value['runs']) or not value['runs']:
            result['errors'].append('Matrix is failed, stopped or incomplete')
        snapshot=None;plan=None
        if 'input_snapshot' in value:
            from game_test_inputs import audit as audit_inputs
            descriptor=value['input_snapshot']
            if descriptor['receipt']!='input-snapshot/inputs.json':raise ValueError('Unexpected input snapshot location')
            result['input_snapshot']=audit_inputs(path.parent/'input-snapshot',descriptor['sha256'])
            snapshot=read(path.parent/descriptor['receipt'])
            plan=read(path.parent/'input-snapshot/files/matrix/manifest.json')
        elif value['version']==2:raise ValueError('Version2 matrix requires its input snapshot')
        else:result['input_snapshot']=dict(status='unavailable',scope='Legacy native-only matrix; no selected input archive')
        names=set()
        for row in value['runs']:
            name=row['output']
            if not isinstance(name,str) or not re.fullmatch('[a-z0-9][a-z0-9-]{0,80}',name) or name in names:
                raise ValueError('Unique direct matrix trial directories required')
            names.add(name);directory=path.parent/name
            if directory.is_symlink() or directory.resolve().parent!=path.parent:raise ValueError('Linked matrix trial escaped')
            accepted=audit(directory,require_traces,with_timings=with_timings);result['runs'].append(accepted)
            if row['status']!='passed' or accepted['status']!='passed':
                result['errors'].append('Failed linked trial: '+name);continue
            trial=read(directory/'result.json')
            if row['game']!=trial['game'] or row['scenario']!=trial['scenario']:
                raise ValueError('Matrix trial profile differs from runner')
            for filename,key in (('fdkss.dll','dll_sha256'),('fdkss_inject.exe','injector_sha256')):
                expected=value['native_inputs'][filename]
                if trial['stage'][key]!=expected or hashlib.sha256((directory/'stage/bin'/filename).read_bytes()).hexdigest()!=expected:
                    raise ValueError('Matrix native input differs from actual stage: '+name)
            if trial['module']['sha256']!=value['native_inputs']['fdkss.dll']:raise ValueError('Matrix loaded native module differs')
            if snapshot is not None:
                if row['input_snapshot_sha256']!=value['input_snapshot']['sha256']:raise ValueError('Trial input snapshot link differs')
                matches=[c for c in plan['cases'] if c['id']==row['case']]
                if len(matches)!=1:raise ValueError('Trial absent from archived matrix manifest')
                case=matches[0]
                if ('with-current-scene' in case.get('options',[])) != ('current_scene' in accepted):
                    raise ValueError('Declared current-scene case requires its complete observation packet')
                if ('with-application-timing' in case.get('options',[])) != ('application_timing' in accepted):
                    raise ValueError('Declared timing case requires its complete observation packet')
                if ('with-framework-timing' in case.get('options',[])) != ('framework_timing' in accepted):
                    raise ValueError('Declared Framework timing case requires its complete observation packet')
                if ('with-scene-inventory' in case.get('options',[])) != ('scene_inventory' in accepted):
                    raise ValueError('Declared Scene inventory case requires its complete observation packet')
                if ('with-scene-actors' in case.get('options',[])) != ('scene_actors' in accepted):
                    raise ValueError('Declared Scene actors case requires its complete observation packet')
                if ('with-scene-actor-metadata' in case.get('options',[])) != ('scene_actor_metadata' in accepted):
                    raise ValueError('Actor metadata packet differs from matrix case declaration')
                if ('with-scene-actor-spatial' in case.get('options',[])) != ('scene_actor_spatial' in accepted):
                    raise ValueError('Actor spatial packet differs from archived case declaration')
                if 'with-scene-trace' in case.get('options',[]):
                    declared=trial.get('scene_trace')
                    if not isinstance(declared,dict):raise ValueError('Declared scene-trace case is missing its linked condition')
                    expected=None
                    if 'with-scene-loads' in case.get('options',[]):
                        from current_scene import expected_from_path
                        scene_path=case['expected_scene_path']
                        expected=expected_from_path(scene_path,select_profile(case['game'],case['scenario']))['value']
                    if declared['expected_identifier']!=expected:raise ValueError('Scene trace target differs from archived fixture case')
                if ('with-background-trace' in case.get('options',[])) != ('background_state' in accepted):
                    raise ValueError('Declared background case requires both complete observed/restored window phases')
                if ('with-sky1-background-updates' in case.get('options',[])) != ('sky1_background_updates' in accepted):
                    raise ValueError('Declared Sky1 background preference differs from the audited trial')
                if 'sky1_background_updates' in accepted:
                    options = case.get('options',[])
                    require_sky1_background_case(case['game'],case['scenario'],isolated='isolate-saves' in options,
                        state_trace='with-state-trace' in options,background_trace='with-background-trace' in options)
                if ('with-passive-checks' in case.get('options',[])) != ('passive_checks' in accepted):
                    raise ValueError('Declared passive case requires both linked batches')
                if 'passive_checks' in accepted:
                    if not {'with-background-trace','with-state-trace'}<=set(case.get('options',[])) or case['scenario']!='core-lifecycle':
                        raise ValueError('Archived passive case lacks required core background/state options')
                    source='passive_batch_source' in case
                    if source and (not isinstance(case['passive_batch_source'],str) or not case['passive_batch_source']):
                        raise ValueError('Archived passive source path is invalid')
                    if accepted['passive_checks']['mode']!=('reused-batch' if source else 'supported-counts'):
                        raise ValueError('Passive source mode differs from archived case')
                    prefix='cases/'+case['id']+'/passive-batch/'
                    archived={r['name'][len(prefix):]:r for r in snapshot['files'] if r['name'].startswith(prefix)}
                    if source:
                        from prepare_passive_game_tests import batch_inputs
                        files=batch_inputs(path.parent/'input-snapshot/files'/prefix)
                        if set(files)!=set(archived):raise ValueError('Archived passive source file set differs')
                        original=hashlib.sha256(files['result.json'].read_bytes()).hexdigest()
                        if any(r['source']['batch_sha256']!=original for r in accepted['passive_checks']['phases']):
                            raise ValueError('Passive source differs from archived batch')
                    elif archived:raise ValueError('Undeclared passive source in input archive')
                if any(case[k]!=row[k] for k in ('game','scenario')) or case.get('options',[])!=row['options']:
                    raise ValueError('Trial differs from archived matrix case')
                if ('with-sky2-title-state' in row['options']) != ('sky2_title_state' in accepted):
                    raise ValueError('Declared Sky2 title case requires its checked pre-attachment receipt')
                if ('with-external-startup-trace' in row['options']) != ('external_startup_state' in accepted):
                    raise ValueError('Declared external startup case requires its checked pre-attachment receipt')
                if ('with-external-startup-timing' in row['options']) != ('timing' in accepted.get('external_startup_state',{})):
                    raise ValueError('Declared external startup timing differs from the linked receipt')
                from game_test_inputs import staged_mods
                native_clock='native_clock' in case
                if native_clock != ('native_clock' in accepted):
                    raise ValueError('Declared NativeClock case requires its fixture and two generations')
                if native_clock and (not isinstance(case['native_clock'],str) or not case['native_clock']):
                    raise ValueError('Archived NativeClock declaration has an invalid fixture path')
                accepted['staged_mod_inputs']=staged_mods(directory/'stage/bin',snapshot,row['options'],
                    native_clock_case=case['id'] if native_clock else None)
                archived_name='cases/'+case['id']+'/known_field_contract.json'
                archived_rows=[r for r in snapshot['files'] if r['name']==archived_name]
                has_packet='known_field' in accepted
                if 'known_field_contract' in case:
                    if not isinstance(case['known_field_contract'],str) or not case['known_field_contract'] or not has_packet or len(archived_rows)!=1:
                        raise ValueError('Archived known-field case requires its linked contract and complete packet')
                    if (not {'isolate-saves','resume-latest'}<=set(case.get('options',[])) or
                            not isinstance(case.get('save_fixture'),str) or not case['save_fixture']):
                        raise ValueError('Archived known-field case requires isolated fixture and builtin resume')
                    archived=path.parent/'input-snapshot/files'/archived_name
                    # The runner serializes its checked contract canonically;
                    # the archive preserves the user's original formatting.
                    if read(archived)!=read(directory/'known-field-contract.json'):
                        raise ValueError('Known-field trial contract differs from archived case')
                    prefix='cases/'+case['id']+'/fixture/'
                    files={r['name'][len(prefix):]:r['sha256'] for r in snapshot['files'] if r['name'].startswith(prefix)}
                    if not files or files!=trial['inputs']['test_save_fixture']:
                        raise ValueError('Known-field trial fixture differs from archived case')
                    from known_field import validate_contract_inventory
                    validate_contract_inventory(read(archived),select_profile(case['game'],case['scenario']),files)
                    accepted['known_field']['archived_contract_sha256']=archived_rows[0]['sha256']
                elif has_packet or archived_rows:
                    raise ValueError('Known-field packet or archived contract lacks its matrix case declaration')
                if 'expected_scene_path' in case:
                    from scene_loads import compare
                    samples=trial['scene_load_samples']
                    if len(samples)!=2:raise ValueError('Two scene samples across reload required')
                    for sample in samples:
                        api,journal=sample['api'],sample['journal']
                        compare(sample['independent'],api,sample['independent'])
                        if api['path']!=case['expected_scene_path'] or api['succeeded'] is not True or api['sequence']<1 or any(journal[k]!=api[k] for k in ('sequence','path','succeeded')):
                            raise ValueError('Scene evidence differs from archived case or Lua journal')
        result['status']='passed' if not result['errors'] else 'failed'
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,AssertionError) as error:
        result['errors'].append(str(error))
    return result


def report(paths, require_games=(), require_traces=False, *, with_timings=False):
    rows=[];matrices=[]
    for path in paths:
        path=Path(path)
        try:is_matrix=path.is_file() and read(path).get('format')=='fdkss.game-matrix-result'
        except (OSError,ValueError,AttributeError):is_matrix=False
        if is_matrix:
            matrix=audit_matrix(path,require_traces,with_timings=with_timings);matrices.append(matrix);rows.extend(matrix['runs'])
        else:rows.append(audit(path,require_traces,with_timings=with_timings))
    covered = sorted({row['game'] for row in rows if row['status'] == 'passed'})
    missing = sorted(set(require_games)-set(covered))
    return dict(format='fdkss.game-test-report', version=1,
                status='passed' if rows and not missing and all(row['status']=='passed' for row in rows) and all(m['status']=='passed' for m in matrices) else 'failed',
                scope='Read-only consistency of saved receipts; historical evidence, no fresh game observation or new capability acceptance',
                covered_games=covered, missing_games=missing, runs=rows,matrices=matrices)


def archived_launch_binding(trial_dir, audit_row):
    """Verify just the launch/binding fields of an already audited saved trial."""
    receipt_path = trial_dir / 'result.json'
    identity_path = trial_dir / 'identity.json'
    if not identity_path.is_file():
        return dict(status='unavailable', reason='archived process identity is absent')
    for path in (receipt_path, identity_path):
        if path.is_symlink() or path.resolve().parent != trial_dir:
            raise ValueError('Archived launch link is outside its trial directory')
    raw = receipt_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != audit_row.get('sha256'):
        raise ValueError('Archived result changed after the receipt audit')
    value = json.loads(raw)
    identities = identity_path.read_bytes()
    identity = json.loads(identities)
    phases = []
    for name in ('launch-owned-process', 'bind-fresh-identity'):
        matches = [phase for phase in value['phases'] if phase.get('name') == name]
        if not matches or 'completed_utc' not in matches[0]:
            return dict(status='unavailable', reason='archived launch or binding phase is absent')
        if len(matches) != 1 or matches[0].get('status') != 'passed':
            raise ValueError('Archived launch or binding phase is invalid')
        phases.append(matches[0]['completed_utc'])
    launch, bound = map(datetime.fromisoformat, phases)
    if launch.utcoffset() is None or bound.utcoffset() is None or launch > bound:
        raise ValueError('Archived launch and binding timestamps are invalid')
    transitions = [row for row in value.get('startup_transitions', []) if row.get('transition') == 'fresh-process-readable']
    if not transitions:
        return dict(status='unavailable', reason='archived process binding observation is absent')
    if len(transitions) != 1:
        raise ValueError('Archived process binding observation is ambiguous')
    if 'utc' not in transitions[0]:
        return dict(status='unavailable', reason='archived process binding timestamp is absent')
    observed_at = datetime.fromisoformat(transitions[0]['utc'])
    if observed_at.utcoffset() is None or not launch <= observed_at <= bound:
        raise ValueError('Archived process observation falls outside its launch and binding phases')
    observed = transitions[0]['evidence']
    pid, creation = identity['pid'], identity['creation_filetime']
    if (type(pid) is not int or pid <= 0 or type(creation) is not int or creation <= 0
            or type(value['launch_pid']) is not int or value['launch_pid'] != pid
            or identity['sha256'] != value['inputs']['executable_sha256']
            or any(identity[key] != observed[key] for key in ('pid', 'creation_filetime', 'sha256', 'path'))):
        raise ValueError('Archived launch identity differs from the bound process')
    return dict(status='passed', pid=pid, creation_filetime=creation, build_sha256=identity['sha256'],
                identity_sha256=hashlib.sha256(identities).hexdigest(), launch_completed_utc=phases[0], bound_utc=phases[1])


def archived_launch_report(path, require_traces=False):
    """Project audited launch bindings from one saved matrix without granting fresh acceptance."""
    path = Path(path).resolve()
    with path.open('rb') as stream:
        raw = stream.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError('Archived launch matrix exceeds the input bound')
    matrix = json.loads(raw)
    if (not isinstance(matrix, dict) or matrix.get('format') != 'fdkss.game-matrix-result'
            or not isinstance(matrix.get('runs'), list) or not 0 < len(matrix['runs']) <= 512):
        raise ValueError('Expected a bounded archived game-test matrix')
    audit = audit_matrix(path, require_traces)
    with path.open('rb') as stream:
        unchanged = stream.read(len(raw) + 1) == raw
    if not unchanged:
        raise ValueError('Archived matrix changed during receipt audit')
    by_trial = {Path(row['receipt']).parent.name: row for row in audit['runs']}
    runs, names = [], set()
    for trial in matrix['runs']:
        name = trial['output']
        if not isinstance(name, str) or not re.fullmatch('[a-z0-9][a-z0-9-]{0,80}', name) or name in names:
            raise ValueError('Invalid archived launch trial directory')
        names.add(name)
        row = by_trial.get(name)
        launch = dict(status='unavailable', reason='matrix and trial must pass the saved-receipt audit')
        if trial['status'] != 'passed' or (row and row['status'] != 'passed'):
            launch = dict(status='failed', reason=str(row.get('error', 'archived trial failed') if row else 'archived trial failed')[:256])
        elif row and audit['status'] == 'passed':
            try:
                launch = archived_launch_binding(path.parent / name, row)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                launch = dict(status='failed', reason=str(error)[:256])
        saved_field = None
        if launch['status'] == 'passed' and trial['scenario'] == 'saved-field':
            saved_field = next((entry['sha256'] for entry in row.get('state_traces', []) if entry.get('label') == 'saved-field'), None)
        runs.append(dict(trial=name, game=trial['game'], scenario=trial['scenario'],
                         receipt_status=row['status'] if row else 'unavailable', receipt_sha256=row.get('sha256') if row else None,
                         launch=launch, saved_field_trace_sha256=saved_field))
    errors = [str(error)[:256] for error in audit['errors'][:32]]
    return dict(format='fdkss.game-test-launch-evidence', version=1, fresh_live_acceptance=False,
                matrix=dict(sha256=hashlib.sha256(raw).hexdigest(), status=audit['status'], errors=errors,
                            errors_omitted=max(len(audit['errors'])-len(errors), 0)), runs=runs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('receipts', type=Path, nargs='+', help='Runner result.json files or their directories')
    parser.add_argument('--require-traces', action='store_true')
    parser.add_argument('--require-games', nargs='+', default=[])
    parser.add_argument('--launch-evidence', action='store_true', help='Export historical launch bindings from one archived matrix')
    args = parser.parse_args()
    if args.launch_evidence:
        if len(args.receipts) != 1 or args.require_games:
            parser.error('--launch-evidence requires one matrix and leaves game coverage to the structured acceptance tool')
        try:
            value = archived_launch_report(args.receipts[0], args.require_traces)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            parser.exit(2, f'{error}\n')
        print(json.dumps(value, indent=2, allow_nan=False))
        return 1 if value['matrix']['status'] == 'failed' or any(row['launch']['status'] == 'failed' for row in value['runs']) else 0
    value = report(args.receipts, args.require_games, args.require_traces)
    print(json.dumps(value, indent=2, allow_nan=False))
    return 0 if value['status']=='passed' else 1


if __name__ == '__main__': raise SystemExit(main())
