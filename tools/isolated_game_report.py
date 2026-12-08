"""Verify the saved evidence from a protected separate-desktop game test."""
from datetime import datetime
import hashlib
from pathlib import Path

import game_process_resources as resources
import inspect_renderer_present as present
from inspect_job_manager import check_sample_window
import isolated_scene_field as scene_field
from isolated_yaml_preferences import (MAX_BYTES as PREFERENCES_BYTES, SETTINGS as YAML_SETTINGS,
    check_daybreak1_settings, quiet_settings, quiet_template)
from known_field import validate_copy
from live_actor_query_report import digest, fields, load, require, uint
from passive_game_report import equal, regular, timestamp
from run_game_tests import select_profile
from run_isolated_game_test import (
    CLOCK_RECHECK_LIMITS, DISPLAY_MAX_GAP_NS, DISPLAY_MAX_SAMPLES, FORMAT, PRESENT_LIMITS, PROFILES, RESOURCE_MS, WINDOW_STATES,
    clock_advanced, field_matches, fixture_saves, plan, read_contract,
)
from run_sky2_integration import tree_digest


MAX_RECEIPT_BYTES = 1024 * 1024
MAX_GAP_NS = 250_000_000
MAX_MATRIX_RECEIPTS = 32
PENDING = {
    'ysx': 'Protected display, cursor and preference launch is configured. Live acceptance requires a selected Adamas receipt.',
    'ysxpn': 'Protected display, cursor and preference launch is configured. Live acceptance requires a selected Adamas receipt.',
    'daybreak1': 'Protected field launch is configured. Live acceptance requires a selected Montmart Bistro receipt.',
    'daybreak2': 'Protected external field launch is configured. Live acceptance requires a selected Montmart Bistro receipt.',
    'horizon': 'Protected external field launch is configured. Live acceptance requires a selected VAR-halla Sector receipt.',
    'kyoto': 'The title lifecycle has separate evidence. Protected copied-save navigation remains open.',
}


def restored_journal(path, expected):
    journal, _ = load(regular(path), limit=MAX_RECEIPT_BYTES)
    original = journal['original_inventory']
    require(journal['state']=='complete' and isinstance(original,dict) and all(digest(word) for word in original.values()) and
            digest(expected) and tree_digest(original)==expected, 'Restored save or preference journal differs')
    return journal


def check_storage_cleanup(value, folder, *, require_activation):
    paired = value['game'] in scene_field.FIELDS
    cleanup = value['cleanup']
    require(cleanup.get('remaining_target_pids') == [], 'Target absence was not confirmed before restoration')
    settings_before = value['settings_sha256_before']
    settings_missing = settings_before is None and PROFILES[value['game']].get('allow_missing_preferences',False)
    require(digest(value.get('data_sha256_before')) and value['data_sha256_before'] == cleanup['data_sha256_after'] and
            (settings_missing or digest(settings_before)) and settings_before == cleanup['settings_sha256_after'],
            'Saved game data or settings differ')
    journal = restored_journal(folder/'storage/save-isolation.json',value['data_sha256_before'])
    if paired:
        expected = value['preferences_sha256_before']
        pref = restored_journal(folder/'preferences-storage/save-isolation.json',expected)
        require(not cleanup.get('preferences_error') and
                cleanup['preferences_sha256_after']==expected and pref['original_inventory'].get(YAML_SETTINGS)==settings_before and
                cleanup['preferences']['originals_restored'] is True and type(cleanup['preferences']['activated']) is bool,
                'Restored preference journal differs')
    require(cleanup['storage']['originals_restored'] is True and type(cleanup['storage']['activated']) is bool,
            'Copied-save isolation did not complete')
    if require_activation:
        require(cleanup['storage']['activated'] and (not paired or cleanup['preferences']['activated']),
                'Copied fixture was never activated')
    if paired and require_activation:
        settings = regular(folder/'preferences-fixture'/YAML_SETTINGS)
        with settings.open('rb') as stream:
            copied = stream.read(PREFERENCES_BYTES+1)
        environment_volume = value.get('quiet_environment_volume',False)
        require(type(environment_volume) is bool and (not environment_volume or value['game'] in ('daybreak1','daybreak2')),
                'Unexpected environment volume profile')
        require(quiet_settings(copied,coop_off=value['game']=='ysx',environment_volume=environment_volume)==copied and digest(value['copied_settings_sha256']) and
                pref['fixture_inventory'][YAML_SETTINGS]==value['copied_settings_sha256'] and
                hashlib.sha256(copied).hexdigest()==value['copied_settings_sha256'], 'Staged quiet settings differ')
        if settings_missing:
            require(copied==quiet_template(environment_volume=environment_volume) and YAML_SETTINGS not in pref['original_inventory'],
                    'Generated quiet settings or original absence differs')
    if not paired:
        require(journal['original_inventory']['setting.json']==value['settings_sha256_before'], 'Restored settings hash differs')
    result = dict(status='verified', saves_activated=cleanup['storage']['activated'])
    if paired:
        result['preferences_activated'] = cleanup['preferences']['activated']
    return result


def check_cleanup(value, folder):
    cleanup = value['cleanup']
    require(isinstance(cleanup, dict) and not cleanup.get('error') and not cleanup.get('preferences_error') and
            'close_discovery_error' not in cleanup and cleanup.get('remaining_target_pids') == [],
            'Recorded cleanup left an error or running target')
    check_storage_cleanup(value,folder,require_activation=True)
    require(equal(value['display_before'], cleanup['display_after']), 'Display mode differs after teardown')
    require(cleanup['monitor_joined'] is True, 'Foreground observer did not finish')
    process = cleanup['process']
    fields(process, 'method exit_code active_processes error')
    require(process['method'] == 'wm-close' and type(process['exit_code']) is int and process['exit_code'] == 0 and
            type(process['active_processes']) is int and process['active_processes'] == 0 and process['error'] is None,
            'Owned process did not close normally with an empty job')


def check_failed_process_exit(value, cleanup):
    launch = value.get('launch_ns')
    process = cleanup.get('process')
    if process is None and not set(value).intersection(
            ('launch_ns','owned','identity','station','field_before','observed_ns','native_ns')):
        return dict(status='not_started')
    require(uint(launch,resources.UINT64_MAX) and uint(cleanup.get('exit_ns'),resources.UINT64_MAX) and
            launch<cleanup['exit_ns'], 'Owned launch or exit time is missing or invalid')
    owner = value.get('owned')
    fields(owner, 'pid creation_filetime')
    require(uint(owner['pid']) and uint(owner['creation_filetime'],resources.UINT64_MAX),
            'Owned process identity is missing or invalid')
    if 'identity' in value:
        resources.check_identity(value['identity'],select_profile(value['game'],'core-lifecycle'),**owner)
    require(cleanup.get('remaining_target_pids') == [], 'Target process absence was not confirmed')
    fields(process, 'method exit_code active_processes error')
    require(process['method'] in ('wm-close','already-exited','job-termination') and
            type(process['exit_code']) is int and 0<=process['exit_code']<=0xffffffff and
            type(process['active_processes']) is int and process['active_processes']==0 and
            (process['error'] is None or isinstance(process['error'],str)),
            'Owned process exit or empty job was not confirmed')
    return dict(status='verified', **owner, method=process['method'], exit_code=process['exit_code'],
                pinned_identity_checked='identity' in value)


def failed_cleanup(value, folder):
    cleanup = value.get('cleanup',{})
    if not isinstance(cleanup,dict):
        invalid = dict(status='unverified', reason='Invalid recorded cleanup')
        return dict(process=invalid, storage=dict(invalid))
    try:
        process = check_failed_process_exit(value, cleanup)
    except (OSError, ValueError, TypeError, KeyError) as error:
        process = dict(status='unverified',reason=str(error)[:512])
    try:
        storage = check_storage_cleanup(value, folder, require_activation=False)
    except (OSError, ValueError, TypeError, KeyError) as error:
        storage = dict(status='unverified',reason=str(error)[:512])
    return dict(process=process, storage=storage)


def check_window(window, window_class, window_state):
    fields(window, 'hwnd tid visible minimized window_class')
    require(uint(window['hwnd'], (1 << 64)-1) and uint(window['tid']) and window['visible'] is True and
            window['minimized'] is (window_state == 'minimized') and window['window_class'] == window_class,
            'Owned window differs from the requested condition')


def foreground_evidence(value, cfg):
    launch = value['launch_ns']
    start, end = value['observed_ns']
    exited = value['cleanup']['exit_ns']
    require(all(type(number) is int for number in (launch, start, end, exited)) and 0 < launch <= start < end <= exited,
            'Recorded launch, observation and teardown are out of order')
    native_window = value.get('native_ns')
    startup_history = value.get('native_scene_history',False)
    startup_resources = value.get('resource_startup',False)
    if native_window is not None:
        require(isinstance(native_window, list) and len(native_window) == 2 and
                all(type(number) is int for number in native_window) and native_window[1]<=exited and
                (launch<=native_window[0]<start<end<=native_window[1] if startup_history else
                 launch<=native_window[0]<native_window[1]<=start if startup_resources else
                 end<=native_window[0]<native_window[1]), 'Native observation interval is out of order')
    observed_end = max(end,native_window[1]) if native_window is not None else end
    require(observed_end - launch <= cfg['budget_seconds'] * 1_000_000_000 and 0 <= exited - observed_end <= 7_000_000_000,
            'Recorded launch, observation or teardown exceeded the ordered budget')
    rows = value['foreground']
    require(isinstance(rows, list) and 2 <= len(rows) <= 1000 and value['monitor_errors'] == [],
            'Foreground observer did not complete within its bounds')
    require(isinstance(value['desktop'], str) and value['desktop'].startswith('FDKss-') and len(value['desktop']) == 38,
            'Missing isolated desktop identity')
    window = value['window']
    check_window(window, cfg['window_class'], cfg['window_state'])
    require(equal(value['window_after'], window), 'Owned window changed during sampling')
    if 'minimize_requested_ns' in value:
        requested, observed = value['minimize_requested_ns'], value['minimize_observed_ns']
        require(window['minimized'] and type(requested) is int and type(observed) is int and
                launch < requested <= observed <= start and observed - requested <= 2_000_000_000,
                'Minimize request did not settle before the observation')
    else:
        require('minimize_observed_ns' not in value, 'Minimize observation has no matching request')
    prior = None
    gaps = []
    bracketed = []
    native_rows = []
    pids = set()
    for row in rows:
        fields(row, 'began_ns ended_ns desktop hwnd pid owned_window')
        began, ended = row['began_ns'], row['ended_ns']
        require(type(began) is int and type(ended) is int and 0 < began <= ended and
                (prior is None or prior <= began), 'Foreground timestamps regressed')
        require(isinstance(row['desktop'], str) and 0 < len(row['desktop']) <= 256 and
                row['desktop'].casefold() != value['desktop'].casefold() and type(row['pid']) is int and
                0 <= row['pid'] <= 0xffffffff and row['pid'] != value['owned']['pid'] and
                type(row['hwnd']) is int and 0 <= row['hwnd'] < 1 << 64, 'Owned desktop or process reached sampled foreground')
        if prior is not None:
            gaps.append(ended - prior)
        prior = ended
        if start <= began <= ended <= end:
            require(equal(row['owned_window'], window), 'Required window condition changed inside the observation')
            bracketed.append(row)
            if row['pid'] and row['hwnd']:
                pids.add(row['pid'])
        if native_window is not None and native_window[0] <= began <= ended <= native_window[1]:
            if startup_resources:
                if began>=value['journal_field_ns']:
                    require(equal(row['owned_window'],window),'Known field window changed during journal observation')
            elif not startup_history or began>=start:
                require(equal(row['owned_window'], window), 'Required window condition changed during the native observation')
            native_rows.append(row)
    require(rows[0]['ended_ns'] <= launch and exited - rows[-1]['ended_ns'] <= MAX_GAP_NS and
            max(gaps) <= MAX_GAP_NS, 'Foreground sampling does not cover the owned process')
    require(len(bracketed) >= 2 and pids and bracketed[0]['ended_ns']-start <= MAX_GAP_NS and
            end-bracketed[-1]['began_ns'] <= MAX_GAP_NS, 'Foreground/window samples do not bracket the test interval')
    summary = dict(foreground_samples=len(rows), in_observation_samples=len(bracketed),
                   maximum_sample_gap_ms=round(max(gaps)/1e6, 3), unrelated_foreground_pids=len(pids))
    if native_window is not None:
        require(len(native_rows) >= 2 and native_rows[0]['ended_ns']-native_window[0] <= MAX_GAP_NS and
                native_window[1]-native_rows[-1]['began_ns'] <= MAX_GAP_NS,
                'Foreground/window samples do not bracket the native search')
        summary['in_native_samples'] = len(native_rows)
    return summary


def clock_recheck_advanced(path, expected_hash, profile, identity):
    packet, sha = load(regular(path), limit=64 * 1024)
    fields(packet, 'limits samples identity_after')
    require(sha == expected_hash and equal(packet['identity_after'], identity) and
            equal(packet['limits'], CLOCK_RECHECK_LIMITS), 'Clock recheck identity, hash or limits differ')
    rows = packet['samples']
    require(isinstance(rows, list) and len(rows) == CLOCK_RECHECK_LIMITS['sample_count'], 'Clock recheck is incomplete')
    kind, _, _, validate, _ = resources.timing_binding(profile)
    words = ('update_counter',) if kind == 'application' else ('history_next', 'history_count')
    previous = None
    counters = []
    for row in rows:
        fields(row, 'began_ns ended_ns values')
        check_sample_window(row['began_ns'], row['ended_ns'], previous, CLOCK_RECHECK_LIMITS, label='game clock recheck')
        values = validate(row['values'], profile)
        counters.append(tuple(values[key] for key in words))
        previous = row['ended_ns']
    return len(set(counters)) > 1


def check_display_timeline(timeline, baseline, launch, exited):
    has_mode = isinstance(timeline,dict) and 'mode_before' in timeline
    fields(timeline,'device samples'+(' mode_before' if has_mode else ''))
    if has_mode:
        baseline = timeline['mode_before']
    fields(baseline,'bits width height flags frequency')
    require(all(type(item) is int and 0<=item<=0xffffffff for item in baseline.values()) and
            baseline['width']>0 and baseline['height']>0,'Invalid original display mode')
    device = timeline['device']
    rows = timeline['samples']
    require(isinstance(device,str) and 1<=len(device)<=32 and device.isascii() and '\0' not in device and
            isinstance(rows,list) and 2<=len(rows)<=DISPLAY_MAX_SAMPLES,'Invalid primary display timeline')
    previous = None
    gaps = []
    for row in rows:
        fields(row,'began_ns ended_ns device device_after mode')
        began, ended = row['began_ns'],row['ended_ns']
        require(type(began) is int and type(ended) is int and 0<began<=ended<=began+DISPLAY_MAX_GAP_NS and
                (previous is None or previous<=began),'Primary display timestamps differ')
        require(all(isinstance(row[key],str) and row[key].casefold()==device.casefold() for key in ('device','device_after')) and
                equal(row['mode'],baseline),'Primary display identity or configured mode changed')
        if previous is not None:
            gaps.append(ended-previous)
        previous = ended
    require(type(launch) is int and type(exited) is int and rows[0]['ended_ns']<=launch<exited<=rows[-1]['began_ns'] and
            max(gaps)<=DISPLAY_MAX_GAP_NS and rows[-1]['ended_ns']-exited<=DISPLAY_MAX_GAP_NS,
            'Primary display samples do not cover the owned interval')
    return dict(samples=len(rows),device=device,maximum_sample_gap_ms=round(max(gaps)/1e6,3),mode=dict(baseline))


def read_verified_field_contract(artifacts, folder, profile):
    field_file = regular(folder/'field-contract.json')
    _, field_hash = load(field_file, limit=64 * 1024)
    require(field_hash == artifacts['field-contract'], 'Known field contract hash differs')
    return read_contract(field_file, profile, fixture_saves(folder, profile))


def verify_sky1_title(value, folder, cfg, profile):
    from sky1_title_state import advances, valid_record

    require(value['sky1_title'] is True and value['game'] == 'sky1' and value['window_state'] == 'unminimized'
            and value.get('read_only_station') is True and value['version'] == 3 and value.get('launch_arguments') == []
            and not any(key in value for key in ('native_ns', 'native_stage_sha256', 'audio_probe_sha256', 'clock_only',
                                                 'field_before', 'field_after', 'minimize_requested_ns')),
            'Unexpected protected Sky 1 title scope')
    artifacts = value['artifacts']
    fields(artifacts, 'field-contract sky1-title-state')
    read_verified_field_contract(artifacts, folder, profile)
    saved, sha = load(regular(folder/'sky1-title-state.json'), limit=64 * 1024)
    require(sha == artifacts['sky1-title-state'], 'Sky 1 title sample hash differs')
    fields(saved, 'identity samples')
    require(saved['identity'] == dict(value['owned'], sha256=profile['sha256']),
            'Sky 1 title samples belong to another process')
    rows = saved['samples']
    require(isinstance(rows, list) and len(rows) == 3, 'Expected three advancing Sky 1 title samples')
    for row in rows:
        fields(row, 'ns window snapshot')
        require(type(row['ns']) is int and row['window'] == value['window'], 'Sky 1 sampled window or timestamp differs')
        snapshot = row['snapshot']
        fields(snapshot, 'record_index state_id requested_state_id frame_count top_menu atomic')
        require(valid_record(snapshot['record_index'], snapshot['state_id'], snapshot['requested_state_id'],
                             snapshot['frame_count']) and snapshot['top_menu'] is True and snapshot['atomic'] is False,
                'Sky 1 title copy failed its record or TopMenu contract')
    require(value['observed_ns'] == [rows[0]['ns'], rows[-1]['ns']] and
            all(before['ns'] < after['ns'] and advances(before['snapshot'], after['snapshot'])
                for before, after in zip(rows, rows[1:])), 'Sky 1 title samples did not advance in a stable record')
    primary = check_display_timeline(value['display_timeline'], value['display_before'],
                                     value['launch_ns'], value['cleanup']['exit_ns'])
    return dict(status='passed', game='sky1', window_state='unminimized', sky1_title=rows[-1]['snapshot'],
                foreground=foreground_evidence(value, cfg), primary_display=primary)


def verify_success(value, folder):
    require(value['format'] == FORMAT and type(value['version']) is int and value['version'] in (1, 2, 3),
            'Unsupported isolated game receipt')
    require(value['status'] in ('passed', 'observed'), 'Isolated game trial did not complete')
    cfg = plan(value['game'], value['window_state'])
    profile = select_profile(value['game'], 'core-lifecycle')
    paired = 'preferences_directory' in cfg
    started, completed = value['started_utc'], value['completed_utc']
    timestamp(started)
    timestamp(completed)
    require(datetime.fromisoformat(started) <= datetime.fromisoformat(completed), 'Receipt timestamps regressed')
    check_cleanup(value, folder)
    ui = value['version'] >= 2
    display_timeline = value['version'] >= 3
    require(('display_timeline' in value)==display_timeline,'Primary display timeline does not match receipt version')
    clock_only = 'clock_only' in value
    require(not clock_only or (ui and value['clock_only'] is True), 'Invalid clock-only selection')
    require(('job_ui' in value) == ui, 'Missing or unexpected owned job UI evidence')
    if ui:
        flags = value['job_ui']
        fields(flags, 'before after owned_process_member')
        require(type(flags['before']) is int and type(flags['after']) is int and
                flags['before'] == flags['after'] == 0x50 and flags['owned_process_member'] is True,
                'Owned job UI limit or membership evidence differs')
    station = 'read_only_station' in value
    require(('station' in value) == station and (not station or (ui and value['read_only_station'] is True)),
            'Missing or unexpected read-only station evidence')
    if station:
        access = value['station']
        fields(access, 'granted_access child_handle_verified desktop_name_only')
        require(type(access['granted_access']) is int and access['granted_access']==0x203 and
                access['child_handle_verified'] is True and access['desktop_name_only'] is True,
                'Read-only window station handle evidence differs')
    fields(value['owned'], 'pid creation_filetime')
    identity = value['identity']
    resources.check_identity(identity, profile, **value['owned'])
    require(identity['modules'] == [], 'Unexpected FDKss attachment in the external-only test')
    if 'sky1_title' in value:
        return verify_sky1_title(value, folder, cfg, profile)
    if value['game']=='daybreak1':
        settings = value['loaded_settings']
        fields(settings,'before after')
        check_daybreak1_settings(settings['before'])
        check_daybreak1_settings(settings['after'])
    artifacts = value['artifacts']
    recheck = 'clock-recheck' in artifacts
    native = 'native_stage_sha256' in value
    core_lifecycle = 'native_core_lifecycle' in value
    require('core_actor_query' not in value or (core_lifecycle and isinstance(value['core_actor_query'], dict)),
            'Actor query declaration requires a protected core lifecycle')
    methods = 'native_actor_methods' in value
    audio = 'audio_probe_sha256' in value
    authored = 'native_authored_script' in value
    class_observer = 'native_class_observer' in value
    character_pose = 'native_character_pose' in value
    character_health = 'native_character_health' in value
    scene_history = 'native_scene_history' in value
    resource_startup = 'resource_startup' in value
    startup_audio = 'startup_audio' in value
    time_scale = 'native_time_scale' in value
    placement = 'native_placement' in value
    resource_edit = 'native_resource_edit' in value
    gpu = 'gpu_observation' in value
    require(not paired or (station and audio), 'Protected preferences trial requires verified station and audio')
    require(not core_lifecycle or (native and station and value['native_core_lifecycle'] is True and
            value['window_state']=='unminimized' and not any((methods,authored,class_observer,
                character_pose,character_health,scene_history,resource_startup,time_scale,placement,resource_edit))),
            'Invalid protected field core lifecycle selection')
    require(not cfg.get('external_only') or not native or core_lifecycle or class_observer or character_pose or character_health,
            'Protected field native receipt requires an explicit class observer or controlled-health selection')
    require(not paired or (not methods and not authored and (not native or value['window_state']=='unminimized')),
            'Protected scene trial requires a supported native selection')
    require(not methods or (native and value['native_actor_methods'] is True), 'Actor method check requires a native phase')
    require(not authored or (native and value['native_authored_script'] is True), 'Authored script check requires a native phase')
    require(not time_scale or (native and value['game'] in ('sky1','sky2') and value['native_time_scale'] is True),
            'Conditional time-scale check requires a Sky native phase')
    require(not placement or (native and value['game']=='sky2' and value['native_placement'] is True),
            'Placement check requires a Sky2 native phase')
    require(not resource_edit or (native and value['game']=='sky2' and value['native_resource_edit'] is True),
            'CP edit check requires a Sky2 native phase')
    require(not gpu or (value['version']>=3 and value['gpu_observation'] is True),'Invalid GPU observation selection')
    require(not class_observer or (native and paired and ui and value['native_class_observer'] is True),
            'Actor class observer check requires a combined Actor native phase')
    require(not character_pose or
            (native and paired and value['version']>=3 and startup_audio and value['game'] in ('horizon','ysx','ysxpn') and
             value['native_character_pose'] is True),'Selected pose requires a protected native phase and startup audio')
    require(not character_health or
            (native and paired and value['version']>=3 and startup_audio and value['game'] in ('ysx','ysxpn') and
             value['native_character_health'] is True),
            'Controlled-health check requires the protected Nordics native and startup audio phases')
    require(not startup_audio or (audio and station and value['startup_audio'] is True),
            'Startup audio check requires the read-only station and exact probe')
    if scene_history:
        from isolated_scene_history import GAMES

        require(native and value['game'] in GAMES and value['native_scene_history'] is True and
                not (class_observer or character_pose or character_health),
                'Protected Scene history selection differs')
    require(not resource_startup or (value['resource_startup'] is True and native and audio and station and
            (value['game']=='sky1' or (value['game']=='sky2' and startup_audio)) and
            cfg['window_state']=='unminimized' and not any((methods,authored,time_scale,
                placement,resource_edit,scene_history,clock_only))), 'Invalid protected resource startup selection')
    if core_lifecycle:
        native_artifact = 'native-core-lifecycle'
    else:
        native_artifact = 'native-scene-history' if scene_history else 'native-actor-details' if paired else 'native-copy-search'
    fields(artifacts, 'field-contract present resources' + (' clock-recheck' if recheck else '') +
           (' '+native_artifact if native else '') + (' audio' if audio else '') +
           (' startup-audio' if startup_audio else '') + (' gpu-engine' if gpu else ''))
    require(native == ('native_ns' in value), 'Native copy-search timing differs from the request')
    contract = read_verified_field_contract(artifacts, folder, profile)
    for key in ('field_before','field_after'):
        if paired:
            scene_field.validate_copy(value[key],profile)
        else:
            validate_copy(value[key])
    require(field_matches(value['field_before'], contract) and field_matches(value['field_after'], contract),
            'Known field did not match the protected copied-save contract')
    fg = foreground_evidence(value, cfg)
    observed_identity = identity
    if scene_history:
        from isolated_scene_history import audit

        module, history_summary = audit(folder/'native',artifacts[native_artifact],profile,identity,value['native_stage_sha256'],
                                        contract,value['native_ns'],value['observed_ns'])
        observed_identity = dict(identity,modules=[module])
        resources.check_identity(observed_identity,profile,**value['owned'])
    if resource_startup:
        from isolated_copy_search import audit as audit_copy
        from isolated_resource_startup import audit as audit_startup_journals
        folder_native = folder/'native'
        copy_summary = audit_copy(folder_native,artifacts[native_artifact],profile,identity,value['native_stage_sha256'],
                                  contract,resource_startup=True)
        packet,sha = load(regular(folder_native/'lua-copy.json'),limit=64*1024)
        require(sha==artifacts[native_artifact], 'Startup copy receipt changed')
        journal_summary = audit_startup_journals(folder_native,value,packet,contract)
    resource_row, resource_hash, usage, context = resources.validated_receipt(folder/'resources.json')
    raw, present_hash = load(regular(folder/'present.json'), limit=64 * 1024)
    require(resource_hash == artifacts['resources'] and present_hash == artifacts['present'], 'Linked observation hash differs')
    if resource_startup and raw['identity_before']['modules']:
        observed_identity = dict(identity,modules=[packet['stage_module']])
        resources.check_identity(observed_identity,profile,**value['owned'])
    require(equal(resource_row['identity_before'],observed_identity) and equal(raw['identity_before'],observed_identity),
            'Observation process identities differ')
    require(resource_row['limits']['minimum_interval_ms'] == RESOURCE_MS and equal(raw['limits'], PRESENT_LIMITS),
            'Observation limits differ from the isolated test')
    counter = present.summarize(raw)
    primary_moved = clock_advanced(context['game_timing'])
    require(not (primary_moved and recheck), 'Extra clock recheck after observed progress')
    clock_recheck = recheck and clock_recheck_advanced(folder/'clock-recheck.json',artifacts['clock-recheck'],profile,observed_identity)
    clock_moved = primary_moved or clock_recheck
    if clock_only:
        require(counter['status']=='passed', 'Missing verified CPU-side Present observation')
    else:
        present_error = 'No verified CPU-side Present progress'
        if not clock_moved:
            present_error += ' or game clock progress'
        require(counter['status']=='passed' and counter['counter_changed'], present_error)
    require(clock_moved, 'No verified game clock progress')
    summary = dict(status='passed', game=value['game'], window_state=cfg['window_state'],
                   present_advance=counter['observed_modulo_advance'], clock_cursor_changed=True,
                   clock_recheck_used=recheck, **fg, resources=usage)
    if display_timeline:
        summary['primary_display'] = check_display_timeline(value['display_timeline'],value['display_before'],
                                                            value['launch_ns'],value['cleanup']['exit_ns'])
    if gpu:
        from game_gpu_engine import report as gpu_report

        packet,sha = load(regular(folder/'gpu-engine.json'),limit=256*1024)
        require(sha==artifacts['gpu-engine'],'Linked GPU engine samples differ')
        summary['gpu_engine'] = gpu_report(packet,observed_identity)
        start,end = value['observed_ns']
        require(start<=packet['samples'][0]['began_ns'] and packet['samples'][-1]['ended_ns']<=end,
                'GPU samples are outside the owned field observation')
    if clock_only:
        summary['clock_only'] = True
    scene_key = scene_field.FIELDS[value['game']][1] if paired else 'map_id'
    summary[scene_key] = contract[scene_key]
    if value['game']=='daybreak1':
        summary['quiet_settings_observed'] = True
    if ui:
        summary['job_ui'] = dict(value['job_ui'])
    if station:
        summary['station'] = dict(value['station'])
    if scene_history:
        summary['native_scene_history'] = history_summary
    elif resource_startup:
        summary.update(native_copy_search=copy_summary,resource_startup=journal_summary)
    elif core_lifecycle:
        from isolated_core_lifecycle import audit_field

        summary['native_core_lifecycle'] = audit_field(folder/'native',artifacts[native_artifact],profile,identity,
                                                       value['native_stage_sha256'],contract,value['data_sha256_before'],
                                                       actor_query=value.get('core_actor_query'))
    elif native and paired:
        from isolated_actor_details import audit

        summary['native_actor_details'] = audit(folder/'native',artifacts[native_artifact],profile,identity,
                                               value['native_stage_sha256'],contract,with_class_observer=class_observer,
                                               with_character_health=character_health,with_character_pose=character_pose)
    elif native:
        from isolated_copy_search import audit
        summary['native_copy_search'] = audit(folder/'native', artifacts[native_artifact], profile, identity,
                                              value['native_stage_sha256'], contract, actor_methods=methods,
                                              authored_script=authored,time_scale=time_scale,placement=placement,
                                              resource_edit=resource_edit)
    if audio:
        from audio_session_observation import audit

        summary['audio_sessions'] = audit(folder,artifacts['audio'],observed_identity,value['audio_probe_sha256'],value['observed_ns'],
                                         startup_hash=artifacts.get('startup-audio'))
        if paired:
            observed_audio = summary['audio_sessions']
            active = observed_audio['active_samples']
            require(observed_audio['incomplete_attribution_samples']==0 and
                    (not active or observed_audio['all_attributed_active_muted_samples']==active or
                     (observed_audio['meter_samples']>=active and observed_audio['maximum_reported_peak']==0)),
                    'Protected game session samples did not establish mute or zero peak')
    if startup_audio:
        from audio_session_observation import audit_startup

        work_end = max(value['native_ns'][1],value['observed_ns'][1]) if native else value['observed_ns'][1]
        summary['startup_audio'] = audit_startup(folder,artifacts['startup-audio'],identity,value['audio_probe_sha256'],
                                                 value['launch_ns'],value['observed_ns'],work_end,value['cleanup']['exit_ns'])
    return summary


def report(path):
    path = regular(Path(path))
    receipt, sha256 = load(path, limit=MAX_RECEIPT_BYTES)
    require(isinstance(receipt, dict) and receipt.get('format') == FORMAT and type(receipt.get('version')) is int and
            receipt['version'] in (1, 2, 3), 'Unsupported isolated game receipt')
    if receipt['status'] == 'failed':
        return dict(status='failed', receipt=str(path), sha256=sha256, game=receipt.get('game'),
                    window_state=receipt.get('window_state'), error=receipt.get('error'),
                    cleanup=receipt.get('cleanup'), cleanup_verification=failed_cleanup(receipt,path.parent))
    require(receipt['status'] == 'passed', 'Unfinished isolated game receipt')
    return dict(receipt=str(path), sha256=sha256, **verify_success(receipt, path.parent))


def matrix(paths):
    from game_test_coverage import profiles

    require(len(paths) <= MAX_MATRIX_RECEIPTS, 'Too many selected separate-desktop receipts')
    games = {}
    for game in profiles():
        profile = select_profile(game, 'core-lifecycle')
        pin = present.binding(profile)
        games[game] = dict(game=game, executable=pin['executable'], executable_sha256=pin['sha256'],
                           offline_present_plan=True, resume_argument_discovered=profile['resume_latest']['pinned_string_verified'],
                           separate_desktop_launch_profile=game in PROFILES, next_dependency=PENDING.get(game),
                           windows={state: dict(accepted=[], failed=[]) for state in WINDOW_STATES})
    hashes = set()
    for path in paths:
        result = report(path)
        plan(result['game'], result['window_state'])
        require(result['sha256'] not in hashes, 'Duplicate separate-desktop receipt')
        hashes.add(result['sha256'])
        state = games[result['game']]['windows'][result['window_state']]
        key = 'accepted' if result['status'] == 'passed' else 'failed'
        linked = dict(path=str(path), sha256=result['sha256'])
        if result.get('clock_only'):
            linked['clock_only'] = True
        if 'sky1_title' in result:
            linked['sky1_title'] = True
        if 'gpu_engine' in result:
            linked['gpu_engine'] = result['gpu_engine']['status']
        if 'cleanup_verification' in result:
            linked['cleanup_verification'] = result['cleanup_verification']
        state[key].append(linked)
        if result['game'] in scene_field.FIELDS and key=='accepted':
            games[result['game']]['next_dependency'] = 'Native and additional window/state conditions require their own receipts.'
    return dict(status='passed', format='fdkss.isolated-game-coverage', version=1,
                scope='Offline profile checks and explicitly selected separate-desktop receipts.',
                receipt_count=len(hashes), games=list(games.values()))
