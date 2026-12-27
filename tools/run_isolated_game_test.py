"""Run a protected copied-save test on a Windows desktop that receives no user input."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import sys
from threading import Event, Thread
import time

from application_state import ObservationTransition
import game_process_resources as resources
from game_test_saves import SaveIsolation
import inspect_renderer_present as present
from inspect_job_manager import check_sample_window, series_limits
import isolated_scene_field as scene_field
from isolated_yaml_preferences import (SETTINGS as YAML_SETTINGS, TUNING as YAML_TUNING,
    capture_daybreak1_settings, prepare_copy as prepare_yaml_preferences)
import known_field as sky_field
from passive_game_report import equal
from prepare_passive_game_tests import output_preflight
from run_game_tests import select_profile
from run_sky2_integration import digest, inventory, tree_digest
from save_isolation_recovery import AREAS, OWNER_FORMAT


FORMAT = 'fdkss.isolated-game-test'
PROFILES = {
    'sky1': {'data_directory': 'Trails in the Sky 1st Chapter', 'window_class': 'FDKAppClass'},
    'sky2': {'data_directory': 'Trails in the Sky 2nd Chapter', 'window_class': 'FDKAppClass'},
    'ysx': {'data_directory': 'YsX', 'window_class': 'YsX', 'preferences_directory': 'YsX',
            'default_window_state': 'unminimized'},
    'ysxpn': {'data_directory': 'YsX_PN', 'window_class': 'YsX_PN', 'preferences_directory': 'YsX_PN',
              'default_window_state': 'unminimized'},
    'daybreak1': {'data_directory': 'Kuro', 'window_class': 'Kuro', 'preferences_directory': 'Kuro',
                  'default_window_state': 'unminimized', 'external_only': True, 'allow_missing_preferences': True},
    'daybreak2': {'data_directory': 'Kuro2', 'window_class': 'Kuro2', 'preferences_directory': 'Kuro2',
                  'default_window_state': 'unminimized'},
    'horizon': {'data_directory': 'Kai', 'window_class': 'Kai', 'preferences_directory': 'Kai',
                'default_window_state': 'unminimized', 'external_only': True},
}
WINDOW_STATES = ('unminimized', 'minimized')
GRAPHICS = dict(window_mode=0, resolution=dict(width=1280, height=720), frame_rate_limit=30, hdr=False)
RESOURCE_MS = 1147
DISPLAY_INTERVAL_NS = 200_000_000
DISPLAY_MAX_GAP_NS = 550_000_000
DISPLAY_MAX_SAMPLES = 200
CLOCK_RECHECK_LIMITS = series_limits(8, 25, label='game clock recheck')
PRESENT_LIMITS = present.series_limits(7, 150)
PINS = ('sora_1st.exe', 'sora_2nd.exe', 'ysx.exe', 'ysx_pn.exe', 'kuro.exe', 'kuro2.exe', 'kai.exe', 'kyoto_xanadu.exe')


def plan(game, window_state):
    if game in PROFILES and window_state is None:
        window_state = PROFILES[game].get('default_window_state','minimized')
    if game not in PROFILES or window_state not in WINDOW_STATES:
        raise ValueError('No protected isolated-desktop profile for the requested game/window condition')
    profile = select_profile(game, 'core-lifecycle')
    return dict(status='planned', game=game, executable=profile['executable'], executable_sha256=profile['sha256'],
                launch_argument=profile['resume_latest']['argument'], window_state=window_state,
                graphics=YAML_TUNING['Display'] if game in scene_field.FIELDS else GRAPHICS,
                budget_seconds=30, resource_interval_ms=RESOURCE_MS,
                clock_recheck_limits=CLOCK_RECHECK_LIMITS, present_limits=PRESENT_LIMITS,
                **PROFILES[game])


def json_file(path, data):
    with path.open('x', encoding='utf8') as file:
        json.dump(data, file, indent=2, allow_nan=False)
        file.write('\n')


def field_matches(value, contract):
    if 'state_id' in contract:
        key = 'scene_path' if 'scene_path' in contract else 'scene_name'
        return value is not None and value[key]==contract[key] and value['state_id']==contract['state_id']
    return (value is not None and value['map_id'] == contract['map_id'] and value['battle_count'] == 0 and
            math.dist(value['position'], contract['position']) <= .05)


def read_contract(path,profile,fixture):
    reader = scene_field if profile['id'] in scene_field.FIELDS else sky_field
    return reader.read_contract(path,profile,fixture)


def fixture_saves(output,profile):
    fixture = output/'fixture'
    return fixture if profile['id'] in scene_field.FIELDS else fixture/'savedata'


def select_window(rows, window_class):
    candidates = [row for row in rows if row['visible'] and row['window_class'] == window_class]
    if len(candidates) > 1:
        raise ValueError('More than one owned game window matches the pinned class')
    return candidates[0] if candidates else None


def wait_for_identity(job, profile, executable, guard):
    from game_live_backend import ProfileProcess
    from runtime_status import opened_process_identity

    while True:
        guard()
        try:
            with ProfileProcess(job.pid, profile) as process:
                identity = opened_process_identity(process, profile)
        except StopIteration:
            pass  # Main image absent from an early loader snapshot.
        except OSError as error:
            if error.winerror not in (24, 299):
                raise
        else:
            resources.check_identity(identity, profile, job.pid, job.creation_filetime)
            if identity['modules'] or Path(identity['path']).resolve() != executable:
                raise ValueError('Owned executable path or unexpected preloaded FDKss module differs')
            return identity
        time.sleep(.05)


def sky_window_settings(game, original, primary_display, display_mode):
    """Select a measurable display for the disposable windowed profile."""
    if not isinstance(original, dict):
        raise ValueError('Sky Graphics must be a JSON object')
    graphics = original.copy()
    device = primary_display() if game == 'sky1' else graphics.get('display_name')
    if not isinstance(device, str) or not device or '\0' in device:
        raise ValueError('Sky Graphics requires a display name')
    try:
        mode = display_mode(device)
    except OSError:
        # Windows can renumber display names. Keep Sky 2's stored display ID
        # and change only the device name in the copied graphics settings.
        if game != 'sky2' or not re.fullmatch(r'\\\\\.\\DISPLAY[1-9][0-9]*', device):
            raise
        current = primary_display()
        if current == device:
            raise
        device = current
        mode = display_mode(device)
    graphics.update(GRAPHICS, display_name=device)
    return graphics, mode


def prepare_storage(game, base, source, output):
    from game_test_desktop import display_mode, primary_display

    before = inventory(base)
    fixture = output/'fixture'
    evidence = output/'storage'
    evidence.mkdir()
    if game in scene_field.FIELDS:
        device = primary_display()
        mode = display_mode(device)
        shutil.copytree(source,fixture)
        isolation = SaveIsolation(base,evidence,fixture)
        if isolation.before != before:
            raise ValueError('Original game save data changed during preparation')
        return isolation,device,mode
    settings = json.loads((base/'setting.json').read_text('utf8'))
    graphics, mode = sky_window_settings(game, settings['Graphics'], primary_display, display_mode)
    settings['Graphics'] = graphics
    device = graphics['display_name']
    fixture.mkdir()
    shutil.copytree(source, fixture/'savedata')
    (fixture/'scene').mkdir()
    json_file(fixture/'setting.json', settings)
    shutil.copy2(base/'state.json', fixture/'state.json')
    isolation = SaveIsolation(base, evidence, fixture)
    if isolation.before != before:
        raise ValueError('Original game data changed during preparation')
    return isolation, device, mode


def record_field_audio(write, packet):
    """Retain partial samples and stop the trial before any further native checks."""
    write('audio',packet)
    if packet['status']!='recorded':
        raise RuntimeError('Field audio observation failed: '+packet['error']['message'])


def observe(job, profile, renderer, contract, window_class, write, report, guard, *, audio=None, startup_audio=None, identity=None, journal_log=None):
    capture_field = scene_field.capture_from if profile['id'] in scene_field.FIELDS else sky_field.capture_from
    journal_phase = journal_log is not None
    with present.renderer.open_selected_process(profile, renderer, job.pid, job.creation_filetime) as (memory, selected):
        if not equal(report['identity'] if identity is None else identity, selected):
            raise ValueError('Read handle identity differs from the owned process')
        window = None
        field = None
        check_settings = profile['id']=='daybreak1'
        while window is None or not field_matches(field, contract):
            guard()
            window = select_window(job.windows(), window_class)
            field, problem = None, None
            prefix = None
            if window is not None:
                if journal_log is not None:
                    from isolated_resource_startup import started_prefix
                    prefix = started_prefix(journal_log, profile['sha256'], require_unavailable=profile['id']=='sky1')
                    if prefix is not None:
                        journal_log = None
                if check_settings and 'loaded_settings' not in report:
                    report['loaded_settings'] = dict(before=capture_daybreak1_settings(memory,profile))
                try:
                    field = capture_field(memory, profile)
                except ObservationTransition as error:
                    problem = str(error)
            report['startup'].append(dict(ns=time.monotonic_ns(), window=window, field=field, gap=problem))
            if prefix is not None:
                report['startup'][-1]['journal_prefix'] = prefix
            if window is None or not field_matches(field, contract):
                time.sleep(.2)
        if journal_phase:
            report['journal_field_ns'] = report['startup'][-1]['ns']
            return
        report['field_before'] = field
        if report['window_state'] == 'minimized' and not window['minimized']:
            report['minimize_requested_ns'] = time.monotonic_ns()
            job.minimize(window)
            settle = time.monotonic() + 2
            window = window | {'minimized': True}
            stable_since = None
            while True:
                guard()
                now = time.monotonic()
                if now >= settle:
                    raise TimeoutError('Owned window did not reach the requested minimized state')
                if window not in job.windows():
                    stable_since = None
                elif stable_since is None:
                    stable_since = now
                elif now - stable_since >= .2:
                    break
                time.sleep(.05)
            report['minimize_observed_ns'] = time.monotonic_ns()
        if window['minimized'] != (report['window_state'] == 'minimized'):
            raise ValueError('Initial owned window differs from the requested condition')
        report['window'] = window
        report['observed_ns'] = [time.monotonic_ns(), None]
        gpu = report.get('gpu_observation',False)
        with ThreadPoolExecutor(max_workers=2+bool(audio)+gpu) as probes:
            counters = probes.submit(present.capture_series, profile, renderer, job.pid, job.creation_filetime, PRESENT_LIMITS)
            usage = probes.submit(resources.live_record, profile, job.pid, job.creation_filetime, RESOURCE_MS, game_timing=True)
            audio_capture = None
            gpu_capture = None
            if audio is not None:
                from audio_session_observation import capture

                audio_capture = probes.submit(capture, audio, profile, selected, report['audio_probe_sha256'], guard,
                                              startup=startup_audio)
            if gpu:
                from game_gpu_engine import capture as capture_gpu

                gpu_packet = {}
                gpu_capture = probes.submit(capture_gpu,profile,selected,guard,gpu_packet)
            try:
                write('present', counters.result())
                measured = usage.result()
                write('resources', measured)
                if audio_capture is not None:
                    record_field_audio(write,audio_capture.result())
                if gpu_capture is not None:
                    gpu_capture.result()
            finally:
                if gpu_capture is not None:
                    gpu_capture.exception()
                    write('gpu-engine',gpu_packet)
        if measured['status'] == 'recorded':
            measured_clock = resources.observation_context(measured)['game_timing']
            if not clock_advanced(measured_clock):
                recheck_clock(profile, selected, write, guard)
        report['observed_ns'][1] = time.monotonic_ns()
        report['field_after'] = capture_field(memory, profile)
        report['window_after'] = select_window(job.windows(), window_class)
        if check_settings:
            report['loaded_settings']['after'] = capture_daybreak1_settings(memory,profile)
        guard()
        if not field_matches(report['field_after'], contract) or not equal(window, report['window_after']):
            raise ValueError('Known field or window state changed during observation')


def clock_advanced(value):
    flag = 'update_counter_changed' if value['kind'] == 'application' else 'history_cursor_changed'
    return value[flag]


def recheck_clock(profile, identity, write, guard):
    limits = CLOCK_RECHECK_LIMITS
    rows = []
    result = dict(limits=limits, samples=rows, identity_after=None)
    try:
        with resources.open_game_timing(profile, identity['pid'], identity) as read:
            origin = time.monotonic_ns()

            def elapsed():
                return time.monotonic_ns() - origin

            for index in range(limits['sample_count']):
                if index:
                    time.sleep(limits['interval_ms'] / 1000)
                guard()
                latest = resources.read_game_timing(read, elapsed)
                previous = rows[-1]['ended_ns'] if rows else None
                check_sample_window(latest['began_ns'], latest['ended_ns'], previous, limits, label='game clock recheck')
                rows.append(latest)
        result['identity_after'] = present.renderer.recheck_identity(profile, identity)
    finally:
        write('clock-recheck', result)


def observe_sky1_title(job, profile, window_class, write, receipt, guard):
    from game_live_backend import ProfileProcess
    from sky1_title_state import advances, capture_pair, live_identity, verify_originals

    samples = []
    with ProfileProcess(job.pid, profile) as process:
        identity = live_identity(process)
        if identity['creation_filetime'] != job.creation_filetime:
            raise ValueError('Owned Sky 1 creation identity changed')
        verify_originals(process)
        while len(samples) < 3:
            guard()
            window = select_window(job.windows(), window_class)
            sample = capture_pair(process) if window and not window['minimized'] else {}
            snapshot = sample.get('snapshot')
            if not snapshot or not snapshot['top_menu']:
                samples.clear()
            else:
                if samples:
                    prior = samples[-1]
                    if window != prior['window'] or not advances(prior['snapshot'], snapshot):
                        samples.clear()
                samples.append(dict(ns=time.monotonic_ns(), window=window, snapshot=snapshot))
            if len(samples) < 3:
                time.sleep(.15)
        verify_originals(process)
        if live_identity(process) != identity:
            raise ValueError('Owned Sky 1 identity changed during the title observation')
    receipt['observed_ns'] = [samples[0]['ns'], samples[-1]['ns']]
    receipt['window'] = samples[0]['window']
    receipt['window_after'] = select_window(job.windows(), window_class)
    write('sky1-title-state', dict(identity=identity, samples=samples))


def stop_owned_game(job, window_class, cleanup):
    window = None
    try:
        if job.process and job.poll() is None:
            window = select_window(job.windows(), window_class)
    except (OSError, ValueError) as error:
        cleanup['close_discovery_error'] = str(error)[:512]
    cleanup['process'] = job.stop(window)
    cleanup['exit_ns'] = time.monotonic_ns()


def sample_display(timeline, baseline, read_primary, read_mode):
    rows = timeline['samples']
    if len(rows)>=DISPLAY_MAX_SAMPLES:
        raise RuntimeError('Primary display observation exceeded its sample bound')
    began = time.monotonic_ns()
    device = read_primary()
    mode = read_mode(device)
    reaffirmed = read_primary()
    ended = time.monotonic_ns()
    rows.append(dict(began_ns=began,ended_ns=ended,device=device,device_after=reaffirmed,mode=mode))
    if device.casefold()!=timeline['device'].casefold() or reaffirmed.casefold()!=device.casefold() or not equal(mode,baseline):
        raise RuntimeError('Primary display identity or configured mode changed during the protected run')


def trial(job, profile, renderer, config, executable, contract, isolation, output, report, *, native=None, audio=None,
          authored=None, preferences=None, core_inputs=None, actor_query=None):
    from game_test_desktop import display_mode, foreground_sample, primary_display
    from sky2_live_backend import running

    stop_monitor = Event()
    monitor_error = report['monitor_errors']
    cleanup = report['cleanup']
    deadline = time.monotonic() + config['budget_seconds']
    startup_audio = None
    timeline = report['display_timeline']

    def observe_display():
        sample_display(timeline,timeline['mode_before'],primary_display,display_mode)

    def monitor():
        try:
            while not stop_monitor.is_set():
                row = foreground_sample()
                row['owned_window'] = select_window(job.windows(), config['window_class']) if job.pid else None
                row['ended_ns'] = time.monotonic_ns()
                report['foreground'].append(row)
                if row['desktop'].casefold() == job.name.casefold() or row['pid'] == job.pid:
                    raise RuntimeError('Owned game reached the user input desktop')
                if row['ended_ns']-timeline['samples'][-1]['ended_ns']>=DISPLAY_INTERVAL_NS:
                    observe_display()
                stop_monitor.wait(.05)
        except (OSError, ValueError, RuntimeError) as error:
            monitor_error.append(str(error))

    def guard():
        if monitor_error:
            raise RuntimeError(monitor_error[-1])
        if startup_audio is not None:
            startup_audio.guard()
        if (output/'ABORT').exists():
            raise InterruptedError('Abort marker observed')
        if time.monotonic() >= deadline:
            raise TimeoutError('Isolated game test exceeded its deadline')
        if job.process and job.poll() is not None:
            raise RuntimeError(f'Owned game exited before teardown ({job.poll()})')

    def write(name, data):
        path = output/(name+'.json')
        json_file(path, data)
        report['artifacts'][name] = digest(path)

    observe_display()
    thread = Thread(target=monitor, daemon=True)
    thread.start()
    try:
        guard()
        if running(PINS):
            raise RuntimeError('A pinned game is already running')
        if preferences is not None:
            isolation.record('preparing')
            preferences.record('preparing')
        isolation.activate()
        if preferences is not None:
            guard()
            preferences.activate()
        guard()
        if running(PINS):
            raise RuntimeError('A pinned game appeared before owned launch')
        if digest(executable) != profile['sha256']:
            raise ValueError('Executable changed before owned launch')
        report['job_ui'] = dict(before=job.protected_ui_flags())
        report['launch_ns'] = time.monotonic_ns()
        arguments = [] if report.get('sky1_title') else [config['launch_argument']]
        if report.get('sky1_title'):
            report['launch_arguments'] = arguments
        try:
            job.launch(executable, arguments)
        finally:
            if job.pid is not None and job.creation_filetime is not None:
                report['owned'] = dict(pid=job.pid, creation_filetime=job.creation_filetime)
        job.check_process_membership()
        report['job_ui'].update(after=job.protected_ui_flags(),owned_process_member=True)
        if report.get('startup_audio'):
            from audio_session_observation import StartupObservation

            startup_audio = StartupObservation(audio,report['audio_probe_sha256'],report['owned'])
        if report.get('read_only_station'):
            if job.station_evidence is None:
                raise ValueError('Owned game launch has no read-only station evidence')
            report['station'] = job.station_evidence
        report['identity'] = wait_for_identity(job, profile, executable, guard)
        def observe_field(identity=None):
            log = output/'native/stage/FDKss.log' if report.get('resource_startup') and 'journal_field_ns' not in report else None
            observe(job,profile,renderer,contract,config['window_class'],write,report,guard,audio=audio,
                    startup_audio=startup_audio,identity=identity,journal_log=log)

        if report.get('sky1_title'):
            observe_sky1_title(job, profile, config['window_class'], write, report, guard)
        elif report.get('native_scene_history'):
            from isolated_scene_history import probe

            report['native_ns'] = [time.monotonic_ns(),None]
            sidecar = output/'native/scene-history.json'
            try:
                probe(job,profile,report['identity'],contract,sidecar.parent,native,guard,observe_field)
            finally:
                report['native_ns'][1] = time.monotonic_ns()
                if sidecar.is_file():
                    report['artifacts']['native-scene-history'] = digest(sidecar)
            guard()
        elif not report.get('resource_startup'):
            observe_field()
        if core_inputs is not None:
            from isolated_core_lifecycle import field_actor_query_budget, run_field

            deadline += field_actor_query_budget(actor_query)
            report['native_ns'] = [time.monotonic_ns(), None]
            sidecar = output/'native/result.json'
            try:
                run_field(job,profile,report['identity'],contract,sidecar.parent,isolation,core_inputs,guard,report,
                          actor_query=actor_query)
            finally:
                if report['native_ns'][1] is None:
                    report['native_ns'][1] = time.monotonic_ns()
                if sidecar.is_file():
                    report['artifacts']['native-core-lifecycle'] = digest(sidecar)
        elif native is not None and not report.get('native_scene_history'):
            combined = profile['id'] in scene_field.FIELDS
            report['native_ns'] = [time.monotonic_ns(), None]
            try:
                if combined:
                    from isolated_actor_details import probe

                    character = {'with_'+name:True for name in ('character_health','character_pose') if report.get('native_'+name)}
                    probe(job,profile,report['identity'],contract,output/'native',native,guard,
                          with_class_observer=report.get('native_class_observer',False),**character)
                else:
                    from isolated_copy_search import probe

                    restored_identity = probe(job, profile, report['identity'], contract, output/'native', native, guard,
                          actor_methods=report.get('native_actor_methods', False), authored=authored,
                          time_scale=report.get('native_time_scale',False),placement=report.get('native_placement',False),
                          resource_edit=report.get('native_resource_edit',False),
                          startup_field=observe_field if report.get('resource_startup') else None)
            finally:
                report['native_ns'][1] = time.monotonic_ns()
                sidecar = output/'native'/('actor-details.json' if combined else 'lua-copy.json')
                if sidecar.is_file():
                    name = 'native-actor-details' if combined else 'native-copy-search'
                    report['artifacts'][name] = digest(sidecar)
            guard()
            if report.get('resource_startup'):
                observe_field(restored_identity)
    finally:
        try:
            if startup_audio is not None:
                write('startup-audio',startup_audio.finish())
        finally:
            try:
                if core_inputs is None or job.exit is None:
                    stop_owned_game(job, config['window_class'], cleanup)
            finally:
                stop_monitor.set()
                thread.join(1)
                cleanup['monitor_joined'] = not thread.is_alive()
                if cleanup['monitor_joined']:
                    try:
                        observe_display()
                    except (OSError, ValueError, RuntimeError) as error:
                        monitor_error.append(str(error))


def run(game, window_state, executable, source, contract_path, output, *, keep_awake=False,
        native_bin=None, native_sha256=None, native_actor_methods=False, audio_probe=None, native_authored_script=False,
        read_only_station=False, clock_only=False, native_class_observer=False, native_scene_history=False,
        startup_audio=False,native_time_scale=False,authored_preflight_sha256=None,native_placement=False,
        native_resource_edit=False,gpu_observation=False,native_character_health=False,native_character_pose=False,
        resource_startup=False, core_lifecycle_repo=None, core_actor_query=None, core_query_ready_count=None,
        sky1_title=False):
    from game_test_desktop import isolated_test_lease

    with isolated_test_lease():
        return run_owned(game, window_state, executable, source, contract_path, output, keep_awake=keep_awake,
                         native_bin=native_bin, native_sha256=native_sha256, native_actor_methods=native_actor_methods,
                         audio_probe=audio_probe, native_authored_script=native_authored_script,
                         read_only_station=read_only_station, clock_only=clock_only,native_class_observer=native_class_observer,
                         native_scene_history=native_scene_history,startup_audio=startup_audio,native_time_scale=native_time_scale,
                         authored_preflight_sha256=authored_preflight_sha256,native_placement=native_placement,
                         native_resource_edit=native_resource_edit,gpu_observation=gpu_observation,
                         native_character_health=native_character_health,native_character_pose=native_character_pose,
                         resource_startup=resource_startup, core_lifecycle_repo=core_lifecycle_repo,
                         core_actor_query=core_actor_query, core_query_ready_count=core_query_ready_count,
                         sky1_title=sky1_title)


def run_owned(game, window_state, executable, source, contract_path, output, *, keep_awake, native_bin, native_sha256,
              native_actor_methods, audio_probe, native_authored_script, read_only_station, clock_only,native_class_observer,
              native_scene_history=False,startup_audio=False,native_time_scale=False,authored_preflight_sha256=None,
              native_placement=False,native_resource_edit=False,gpu_observation=False,native_character_health=False,native_character_pose=False,
              resource_startup=False, core_lifecycle_repo=None, core_actor_query=None, core_query_ready_count=None,
              sky1_title=False):
    from ctypes import WinDLL
    from game_test_desktop import DesktopJob, display_mode, local_app_data, prevent_idle_sleep, primary_display, runner_identity, saved_games
    from isolated_game_report import verify_success
    from sky2_live_backend import running

    if type(sky1_title) is not bool:
        raise ValueError('Sky 1 title selection must be boolean')
    if sky1_title:
        if game != 'sky1' or window_state not in (None, 'unminimized') or any((
                native_bin, core_lifecycle_repo, audio_probe, clock_only, gpu_observation)):
            raise ValueError('Sky 1 title requires its own unminimized, external observation')
        window_state, read_only_station = 'unminimized', True
    config = plan(game, window_state)
    window_state = config['window_state']
    paired = 'preferences_directory' in config
    profile = select_profile(game, 'core-lifecycle')
    renderer = present.binding(profile)
    audio_input = None
    if audio_probe is not None:
        from audio_session_observation import stage_input

        audio_input = stage_input(audio_probe)
    if (native_bin is None) != (native_sha256 is None):
        raise ValueError('The native copy-search test requires both --native-bin and --native-sha256')
    core_lifecycle = core_lifecycle_repo is not None
    actor_query = None
    if core_query_ready_count is not None and core_actor_query is None:
        raise ValueError('Actor query readiness requires --core-actor-query')
    if core_actor_query is not None:
        if not core_lifecycle:
            raise ValueError('An Actor query requires --core-lifecycle-repo')
        from isolated_core_lifecycle import prepare_field_actor_query

        kind, query_path = core_actor_query
        actor_query = prepare_field_actor_query(profile, kind, query_path, ready_actor_count=core_query_ready_count)
    if core_lifecycle and (native_bin is None or window_state != 'unminimized' or not read_only_station or
            any((native_actor_methods,native_authored_script,native_class_observer,native_character_pose,
                 native_character_health,native_scene_history,native_time_scale,native_placement,
                 native_resource_edit,resource_startup))):
        raise ValueError('Field core lifecycle requires the unminimized read-only desktop and a dedicated native stage')
    if type(resource_startup) is not bool or (resource_startup and
            (game not in ('sky1','sky2') or window_state != 'unminimized' or native_bin is None or audio_input is None or
             not read_only_station or (game == 'sky2' and not startup_audio) or any((native_actor_methods,native_authored_script,
                 native_time_scale,native_placement,native_resource_edit,native_scene_history,clock_only)))):
        raise ValueError('Startup journals require a protected unminimized Sky trial with audio sampling and Sky2 startup audio')
    if type(native_actor_methods) is not bool or (native_actor_methods and native_bin is None):
        raise ValueError('The Actor method check requires a pinned native stage')
    if type(native_authored_script) is not bool or (native_authored_script and native_bin is None):
        raise ValueError('The authored script check requires a pinned native stage')
    if authored_preflight_sha256 is not None and not native_authored_script:
        raise ValueError('Authored preflight requires the authored script check')
    if type(native_time_scale) is not bool or (native_time_scale and (game not in ('sky1','sky2') or native_bin is None)):
        raise ValueError('The conditional time-scale check requires a pinned Sky native stage')
    if type(native_placement) is not bool or (native_placement and (game!='sky2' or native_bin is None)):
        raise ValueError('The placement check requires a pinned Sky2 native stage')
    if type(native_resource_edit) is not bool or (native_resource_edit and (game!='sky2' or native_bin is None)):
        raise ValueError('The CP edit check requires a pinned Sky2 native stage')
    if type(gpu_observation) is not bool:
        raise ValueError('GPU observation selection must be boolean')
    if type(native_class_observer) is not bool or (native_class_observer and (not paired or native_bin is None)):
        raise ValueError('The Actor class observer check requires a pinned combined Actor stage')
    if type(native_character_pose) is not bool or (native_character_pose and
            (game not in ('horizon','ysx','ysxpn') or native_bin is None or not startup_audio)):
        raise ValueError('The controlled-pose check requires a supported native stage and startup audio observation')
    if type(native_character_health) is not bool or (native_character_health and
            (game not in ('ysx','ysxpn') or native_bin is None or not startup_audio)):
        raise ValueError('The controlled-health check requires a pinned Nordics stage and startup audio observation')
    if type(native_scene_history) is not bool:
        raise ValueError('Scene history selection must be boolean')
    if native_scene_history:
        from isolated_scene_history import GAMES

        if (game not in GAMES or native_bin is None or window_state!='unminimized' or
                native_class_observer or native_character_pose or native_character_health or native_actor_methods or native_authored_script):
            raise ValueError('Scene history requires a supported unminimized startup stage as the sole native check')
    if type(read_only_station) is not bool:
        raise ValueError('Read-only window station selection must be boolean')
    if type(clock_only) is not bool:
        raise ValueError('Clock-only selection must be boolean')
    if type(startup_audio) is not bool or (startup_audio and (audio_input is None or not read_only_station)):
        raise ValueError('Startup audio requires the read-only station and exact audio probe')
    if paired and (not read_only_station or audio_input is None):
        raise ValueError('This isolated trial requires read-only station and audio evidence')
    if config.get('external_only') and native_bin is not None and not (
            core_lifecycle or native_class_observer or native_character_pose or native_character_health or native_scene_history):
        raise ValueError('This protected field requires an explicit lifecycle, Actor, character or Scene history operation')
    if paired and (native_actor_methods or native_authored_script or (native_bin is not None and window_state!='unminimized')):
        raise ValueError('Native Actor details require an unminimized window and their own copied-field operations')
    authored = None
    if native_authored_script:
        from isolated_script_authoring import prepare, verify_preflight

        if authored_preflight_sha256 is None:
            authored = prepare()
        else:
            _,authored = verify_preflight(native_bin.parent,authored_preflight_sha256)
    native = None
    core_inputs = None
    if native_bin is not None:
        from isolated_copy_search import stage_inputs
        native = stage_inputs(native_bin, native_sha256, game=game)
    if core_lifecycle:
        from isolated_core_lifecycle import prepare_inputs
        core_inputs = prepare_inputs(core_lifecycle_repo, native_bin, native_sha256)
    executable = executable.resolve(strict=True)
    if WinDLL('shell32').IsUserAnAdmin() or executable.name.lower() != profile['executable']:
        raise ValueError('Unelevated launch and the pinned executable name are required')
    image = executable.read_bytes()
    if hashlib.sha256(image).hexdigest() != profile['sha256'] or (config['launch_argument'].encode('ascii') + b'\0') not in image:
        raise ValueError('Executable or built-in resume argument differs from the pinned profile')
    del image
    if running(PINS):
        raise ValueError('An existing pinned game must be preserved')
    base = saved_games()/'FALCOM'/config['data_directory']
    preferences_root = local_app_data()/'Falcom'/config['preferences_directory'] if paired else None
    originals = (base,) if preferences_root is None else (base,preferences_root)
    if any(item for path in originals for item in path.parent.glob('.fdkss-*.original')):
        raise ValueError('A protected original remains in game data; recover its isolated test before continuing')
    if any(not path.is_dir() or any(p.is_symlink() or p.is_junction() for p in (path,*path.rglob('*'))) for path in originals):
        raise ValueError('Game data must be a regular directory with no linked content')
    contract = read_contract(contract_path, profile, source)
    source = source.resolve(strict=True)
    output = output_preflight(output).resolve()
    input_paths = (*originals,source,executable.parent) + ((native_bin,) if core_lifecycle else ())
    if any(output.is_relative_to(path.resolve()) for path in input_paths):
        raise ValueError('Output must be outside the game installation, protected data and fixture directories')
    output.mkdir()
    owner = dict(format=OWNER_FORMAT,version=2 if paired else 1,game=game,
                 executable_sha256=profile['sha256'],controller=runner_identity())
    if paired:
        owner['protected_areas'] = list(AREAS)
    json_file(output/'runner-owner.json',owner)
    result = dict(format=FORMAT, version=3, status='running', game=game, window_state=window_state,
                  started_utc=resources.utc(), keep_awake=keep_awake, foreground=[], startup=[], monitor_errors=[],
                  cleanup={}, artifacts={})
    if sky1_title:
        result['sky1_title'] = True
    if native is not None:
        result['native_stage_sha256'] = native_sha256
    if core_lifecycle:
        result['native_core_lifecycle'] = True
    if actor_query is not None:
        result['core_actor_query'] = actor_query[1]
    if native_actor_methods:
        result['native_actor_methods'] = True
    if native_authored_script:
        result['native_authored_script'] = True
    if native_class_observer:
        result['native_class_observer'] = True
    if native_character_pose:
        result['native_character_pose'] = True
    if native_character_health:
        result['native_character_health'] = True
    if native_scene_history:
        result['native_scene_history'] = True
    if resource_startup:
        result['resource_startup'] = True
    if read_only_station:
        result['read_only_station'] = True
    if startup_audio:
        result['startup_audio'] = True
    if native_time_scale:
        result['native_time_scale'] = True
    if native_placement:
        result['native_placement'] = True
    if native_resource_edit:
        result['native_resource_edit'] = True
    if gpu_observation:
        result['gpu_observation'] = True
    if clock_only:
        result['clock_only'] = True
    if audio_input is not None:
        result['audio_probe_sha256'] = audio_input[1]
    isolation = None
    preferences = None
    cleanup = result['cleanup']
    try:
        audio = None
        if audio_input is not None:
            from audio_session_observation import stage_copy

            audio = stage_copy(*audio_input, output)
        isolation, device, mode = prepare_storage(game, base, source, output)
        # Validate the staged copy before it can replace the original game directory.
        read_contract(contract_path, profile, fixture_saves(output,profile))
        json_file(output/'field-contract.json', contract)
        result['artifacts']['field-contract'] = digest(output/'field-contract.json')
        result['display_before'] = mode
        primary = primary_display()
        result['display_timeline'] = dict(device=primary,mode_before=display_mode(primary),samples=[])
        result['data_sha256_before'] = tree_digest(isolation.before)
        if preferences_root is None:
            result['settings_sha256_before'] = isolation.before['setting.json']
        else:
            storage_name,fixture_name = AREAS['preferences']
            storage = output/storage_name
            storage.mkdir()
            daybreak_audio = game in ('daybreak1','daybreak2')
            if daybreak_audio:
                result['quiet_environment_volume'] = True
            staged = prepare_yaml_preferences(preferences_root,output/fixture_name,coop_off=game=='ysx',environment_volume=daybreak_audio,
                                             allow_missing=config.get('allow_missing_preferences',False))
            preferences = SaveIsolation(preferences_root,storage,output/fixture_name)
            original_preferences = tree_digest(preferences.before)
            if original_preferences!=staged['preferences_sha256_before']:
                raise ValueError('Original preferences changed before protecting the copy')
            result.update(settings_sha256_before=staged['settings_sha256_before'],
                          copied_settings_sha256=staged['copied_settings_sha256'],
                          preferences_sha256_before=original_preferences)
        with prevent_idle_sleep(keep_awake), DesktopJob(restrict_ui=True, read_only_station=read_only_station) as job:
            result['desktop'] = job.name
            trial(job, profile, renderer, config, executable, contract, isolation, output, result, native=native,
                  audio=audio, authored=authored, preferences=preferences, core_inputs=core_inputs, actor_query=actor_query)
        result['status'] = 'observed'
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, KeyboardInterrupt) as error:
        result.update(status='failed', error=dict(type=type(error).__name__, message=str(error)[:512]))
    finally:
        if isolation is not None:
            try:
                cleanup['remaining_target_pids'] = running((profile['executable'],))
                if cleanup['remaining_target_pids']:
                    raise ValueError('Target process remains active; originals retained in the protected location')
                if preferences is not None:
                    try:
                        cleanup['preferences'] = preferences.restore()
                        restored = inventory(preferences_root)
                        cleanup['preferences_sha256_after'] = tree_digest(restored)
                        cleanup['settings_sha256_after'] = restored.get(YAML_SETTINGS)
                    except (OSError,ValueError) as error:
                        cleanup['preferences_error'] = str(error)[:512]
                cleanup['storage'] = isolation.restore()
                cleanup['data_sha256_after'] = tree_digest(inventory(base))
                if preferences_root is None:
                    cleanup['settings_sha256_after'] = digest(base/'setting.json')
                cleanup['display_after'] = display_mode(device)
            except (OSError, ValueError) as error:
                cleanup['error'] = str(error)[:512]
        result['completed_utc'] = resources.utc()
        if result['status'] == 'observed':
            try:
                verify_success(result, output)
                result['status'] = 'passed'
            except (OSError, ValueError, TypeError, KeyError) as error:
                result.update(status='failed', error=dict(type=type(error).__name__, message=str(error)[:512]))
        json_file(output/'result.json', result)
    return result


def recover(game, output):
    from game_test_desktop import isolated_test_lease, local_app_data, runner_active, saved_games
    from save_isolation_recovery import record_recovery, restore, restore_pair
    from sky2_live_backend import running

    from isolated_core_lifecycle import PROFILES as CORE_PROFILES, plan as core_plan

    config = core_plan(game) if game in CORE_PROFILES else plan(game, 'minimized')
    profile = select_profile(game, 'core-lifecycle')
    output = output.absolute()
    root = saved_games()/'FALCOM'/config['data_directory']
    with isolated_test_lease():
        def game_is_running():
            return bool(running((profile['executable'],)))

        if 'preferences_directory' in config:
            preferences = local_app_data()/'Falcom'/config['preferences_directory']
            result = restore_pair(output,dict(saves=root,preferences=preferences),profile,owner_is_active=runner_active,
                                  game_is_running=game_is_running)
        else:
            result = restore(output, root, profile, owner_is_active=runner_active, game_is_running=game_is_running)
        return record_recovery(output,profile,result,resources.utc())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    for command in ('plan', 'run'):
        options = modes.add_parser(command)
        options.add_argument('--game', required=True)
        options.add_argument('--window-state', choices=WINDOW_STATES, help='use the game profile default when omitted')
        if command == 'run':
            options.add_argument('--executable', type=Path, required=True)
            options.add_argument('--fixture', type=Path, required=True)
            options.add_argument('--field-contract', type=Path, required=True)
            options.add_argument('--output', type=Path, required=True)
            options.add_argument('--keep-awake', action='store_true')
            options.add_argument('--native-bin', type=Path, help='opt into a staged native Lua copy-search check')
            options.add_argument('--native-sha256', help='expected SHA-256 of the candidate fdkss.dll')
            options.add_argument('--core-lifecycle-repo', type=Path,
                                 help='run the NativeClock lifecycle with this checkout after field readiness')
            options.add_argument('--core-actor-query', nargs=2, metavar=('KIND', 'QUERY'),
                                 help='run a metadata, records or spatial Actor query before and after core reload')
            options.add_argument('--core-query-ready-count', type=int, metavar='COUNT',
                                 help='require a stable complete Actor inventory of this size before each core query')
            options.add_argument('--with-native-actor-methods', action='store_true',
                                 help='also verify the native declaration catalog and read-only Actor getters')
            options.add_argument('--audio-probe', type=Path, help='bounded read-only render-session observations')
            options.add_argument('--with-startup-audio',action='store_true',help='sample owned shared audio from launch until before teardown')
            options.add_argument('--with-authored-script', action='store_true', help='compile and test the authored private-wait fixture')
            options.add_argument('--with-native-class-observer', action='store_true', help='verify the native Scene class observation')
            options.add_argument('--with-native-character-pose',action='store_true',help='compare the selected character pose with independent memory')
            options.add_argument('--with-native-character-health',action='store_true',
                                 help='compare controlled-character health and callback on a pinned Nordics stage')
            options.add_argument('--with-native-scene-history',action='store_true',help='verify Scene-load history at protected startup on Nordics, Daybreak or Horizon')
            options.add_argument('--with-native-time-scale',action='store_true',help='verify a conditional Sky time-scale edit and detach restoration')
            options.add_argument('--with-native-placement',action='store_true',help='verify a protected Sky2 X adjustment and restoration')
            options.add_argument('--with-native-resource-edit',action='store_true',help='verify a guarded Sky2 CP edit and restoration')
            options.add_argument('--with-resource-startup',action='store_true',help='record Sky resource and roster journals during protected resume')
            options.add_argument('--with-gpu-observation',action='store_true',help='sample the owned Windows GPU Engine Running Time counters')
            options.add_argument('--read-only-station', action='store_true', help='inherit only a read-only window station handle')
            options.add_argument('--clock-only', action='store_true', help='require clock movement and a valid Present observation')
            options.add_argument('--with-sky1-title', action='store_true',
                                 help='observe the ordinary Sky 1 title on the protected desktop')
    modes.add_parser('report').add_argument('receipt', type=Path)
    modes.add_parser('plan-core').add_argument('--game', required=True)
    core = modes.add_parser('run-core')
    core.add_argument('--game', required=True)
    core.add_argument('--executable', type=Path, required=True)
    core.add_argument('--native-bin', type=Path, required=True)
    core.add_argument('--native-sha256', required=True)
    core.add_argument('--output', type=Path, required=True)
    core.add_argument('--repo-root', type=Path, default=Path(__file__).resolve().parents[1])
    core.add_argument('--kyoto-copied-route', nargs=2, metavar=('FIXTURE', 'CALIBRATION'),
                      help='use the pinned copied autosave to reach the protected Kyoto field')
    core.add_argument('--core-actor-query', nargs=2, metavar=('KIND', 'QUERY'),
                      help='compare a metadata or spatial projection across Kyoto field reload')
    modes.add_parser('report-core').add_argument('receipt', type=Path)
    modes.add_parser('report-recovery').add_argument('receipt', type=Path)
    modes.add_parser('matrix').add_argument('receipts', type=Path, nargs='*')
    recovery = modes.add_parser('recover')
    recovery.add_argument('--game', required=True)
    recovery.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.mode == 'plan':
            result = plan(args.game, args.window_state)
        elif args.mode == 'plan-core':
            from isolated_core_lifecycle import plan as core_plan
            result = core_plan(args.game)
        elif args.mode == 'run-core':
            if sys.platform != 'win32':
                raise ValueError('Live isolated tests require Windows')
            from isolated_core_lifecycle import run as core_run
            recorded = core_run(args.game, args.executable, args.native_bin, args.native_sha256, args.output, args.repo_root,
                                kyoto_copied_route=args.kyoto_copied_route, core_actor_query=args.core_actor_query)
            result = dict(status=recorded['status'], receipt=str(args.output/'result.json'),
                          error=recorded.get('error'), cleanup_error=recorded['cleanup'].get('error'))
        elif args.mode == 'report-core':
            from isolated_core_lifecycle import report as core_report
            result = core_report(args.receipt)
        elif args.mode == 'report':
            from isolated_game_report import report
            result = report(args.receipt)
        elif args.mode == 'report-recovery':
            from save_isolation_recovery import report_recovery
            result = report_recovery(args.receipt)
        elif args.mode == 'matrix':
            from isolated_game_report import matrix
            result = matrix(args.receipts)
        elif args.mode == 'recover':
            if sys.platform != 'win32':
                raise ValueError('Live save restoration requires Windows')
            result = recover(args.game, args.output)
        else:
            if sys.platform != 'win32':
                raise ValueError('Live isolated tests require Windows')
            result = run(args.game, args.window_state, args.executable, args.fixture, args.field_contract,
                         args.output, keep_awake=args.keep_awake, native_bin=args.native_bin, native_sha256=args.native_sha256,
                         native_actor_methods=args.with_native_actor_methods, audio_probe=args.audio_probe,
                         native_authored_script=args.with_authored_script, read_only_station=args.read_only_station,
                         clock_only=args.clock_only,native_class_observer=args.with_native_class_observer,
                         native_scene_history=args.with_native_scene_history,startup_audio=args.with_startup_audio,
                         native_time_scale=args.with_native_time_scale,native_placement=args.with_native_placement,
                         native_resource_edit=args.with_native_resource_edit,gpu_observation=args.with_gpu_observation,
                         native_character_health=args.with_native_character_health,native_character_pose=args.with_native_character_pose,
                         resource_startup=args.with_resource_startup, core_lifecycle_repo=args.core_lifecycle_repo,
                         core_actor_query=args.core_actor_query, core_query_ready_count=args.core_query_ready_count,
                         sky1_title=args.with_sky1_title)
            result = dict(status=result['status'], receipt=str(args.output/'result.json'),
                          error=result.get('error'), cleanup_error=result['cleanup'].get('error'))
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        print(json.dumps(dict(status='refused', error=str(error)[:512])))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 1 if result['status'] == 'failed' else 0


if __name__ == '__main__':
    raise SystemExit(main())
