"""Run the existing core lifecycle on a guarded desktop at a pinned title."""

from datetime import datetime
from pathlib import Path
import shutil
import sys
from threading import Event, Thread
import time
from types import SimpleNamespace

import game_process_resources as resources
from application_state import ObservationTransition
from current_scene import capture as capture_scene
from game_test_inputs import digest as digest_bytes, file_bytes, native_clock_files
from game_test_report import audit
from game_test_saves import SaveIsolation, directory_identity
from live_actor_query_report import load, require
from passive_game_report import equal, regular
from prepare_passive_game_tests import output_preflight
from run_game_tests import Runner, select_profile
from run_sky2_integration import digest, inventory, tree_digest
from save_isolation_recovery import OWNER_FORMAT
from title_phase import capture_kyoto


FORMAT = 'fdkss.isolated-core-lifecycle'
PROFILES = {
    'kyoto': dict(data_directory='KYOTO XANADU the Blooming Phantom',
                  title_scene='scene/e9999.json', title_phases=(3, 4)),
}
TIMEOUT = 75
ACTOR_QUERY_RECORDS = 2
ACTOR_QUERY_COMMAND_SECONDS = 7
ACTOR_QUERY_LABELS = ('before-reload', 'after-reload')
ACTOR_QUERY_BUDGET_SECONDS = len(ACTOR_QUERY_LABELS) * ACTOR_QUERY_COMMAND_SECONDS
INVENTORY_READY_SECONDS = 10
INVENTORY_READY_SAMPLES = 3
INVENTORY_READY_SPAN_NS = 400_000_000


def plan(game):
    if game not in PROFILES:
        raise ValueError('No protected title-only core route for this game')
    profile = select_profile(game, 'core-lifecycle')
    return dict(status='planned', game=game, executable=profile['executable'],
                executable_sha256=profile['sha256'], launch_arguments=[],
                window_state='unminimized', timeout_seconds=TIMEOUT, **PROFILES[game])


def title_advanced(first, last, config):
    scene = dict(kind='path', atomic=False, value=config['title_scene'])
    if first is None or last is None or first['scene'] != scene or last['scene'] != scene:
        return False
    a, b = first['title'], last['title']
    required = ('stack_position', 'state_id', 'requested_state_id', 'frame_count')
    return (all(type(row[key]) is int for row in (a, b) for key in required) and
            0 <= a['stack_position'] == b['stack_position'] < 16 and
            a['state_id'] == a['requested_state_id'] == b['state_id'] == b['requested_state_id'] and
            a['state_id'] in config['title_phases'] and 0 <= a['frame_count'] < b['frame_count'] <= 0x7ffffff8)


class DesktopRunner(Runner):
    def __init__(self, args, backend, profile, evidence, expected):
        super().__init__(args, backend, profile)
        self.evidence = evidence
        self.expected = expected
        self.pending = None

    def require_window(self):
        self.backend.require_window()

    def preflight(self):
        super().preflight()
        if self.result['stage']['dll_sha256'] != self.expected['dll'] or self.result['stage']['injector_sha256'] != self.expected['injector']:
            raise ValueError('Staged native files changed after preflight')

    def run_command(self, argv, limit=8):
        if Path(argv[0]) == self.injector:
            if self.pending:
                raise RuntimeError(f'Previous {self.pending} request is unresolved')
            self.pending = argv[3] if len(argv) > 3 else 'attach'
            self.backend.needs_restoration = True
        return super().run_command(argv, limit)

    def capture_originals(self):
        super().capture_originals()
        self.observe_context('before-attach')

    def ready_probe(self):
        super().ready_probe()
        self.pending = None
        self.observe_context('after-attach' if len(self.generations) == 1 else 'after-reload')

    def verify_restoration(self):
        result = super().verify_restoration()
        self.backend.needs_restoration = False
        self.pending = None
        return result


class TitleRunner(DesktopRunner):
    def observe_context(self, label):
        from application_state import capture as capture_application

        previous = None
        config = PROFILES[self.profile['id']]
        attempts = []

        def advancing_pair():
            nonlocal previous
            self.backend.guard()
            try:
                pid = self.backend.child.pid
                before = capture_scene(pid, self.profile)
                title = capture_kyoto(pid, self.profile)
                after = capture_scene(pid, self.profile)
                if before != after:
                    raise ObservationTransition('Kyoto stored scene changed around title observation')
                current = dict(title=title, scene=after) if title is not None else None
            except ObservationTransition as error:
                current = None
                attempts.append(dict(transition=str(error)))
            else:
                attempts.append(dict(title=title, scene=after))
            pair = [previous, current] if title_advanced(previous, current, config) else None
            previous = current
            return pair

        try:
            pair = self.poll(advancing_pair, bool, 15)
        except TimeoutError:
            diagnostics = dict(label=label, attempts=attempts)
            self.evidence['title_timeout'] = diagnostics
            try:
                diagnostics['application'] = capture_application(self.backend.child.pid, self.profile)
            except (OSError, ValueError) as error:
                diagnostics['application_error'] = str(error)[:256]
            raise
        self.evidence['title'].append(dict(label=label, samples=pair))

def verify_success(value, folder):
    from isolated_game_report import restored_journal

    config = plan(value['game'])
    require(value['launch_arguments'] == [], 'Title lifecycle used unexpected launch arguments')
    owned = value['owned']
    exit_receipt = value['cleanup']['process']
    require(exit_receipt == dict(method='wm-close', exit_code=0, active_processes=0, error=None),
            'The isolated game did not close normally with an empty job')
    require(value['cleanup']['monitor_joined'] is True and not value['monitor_errors'] and
            value['cleanup']['remaining_target_pids'] == [], 'Isolation monitor or exit verification failed')
    require(equal(value['job_ui'], dict(before=0x50, after=0x50, owned_process_member=True)) and
            equal(value['station'], dict(granted_access=0x203, child_handle_verified=True, desktop_name_only=True)),
            'Owned desktop job or inherited station protection differs')
    samples = value['foreground']
    require(len(samples) >= 2 and all(sample['desktop'].casefold() != value['desktop'].casefold()
                                    and sample['pid'] != owned['pid'] for sample in samples),
            'Input desktop observations include the game or are missing')
    require(samples[0]['began_ns'] <= value['launch_ns'] < value['exit_ns'] <= samples[-1]['ended_ns'],
            'Input desktop observations do not bracket ownership')
    require(all(a['ended_ns'] <= b['began_ns'] <= a['ended_ns'] + 500_000_000
                for a, b in zip(samples, samples[1:])), 'Input desktop observation gap')
    require(all(row['display_device'] == value['display_device'] and row['display_mode'] == value['display_before']
                for row in samples) and value['display_before'] == value['cleanup']['display_after'],
            'Primary display mode changed')
    require(value['owned_window']['visible'] is True and value['owned_window']['minimized'] is False,
            'Owned game window was not observed unminimized')
    journal = restored_journal(folder/'storage/save-isolation.json', value['data_sha256_before'])
    require(journal['fixture_inventory'] == journal['original_inventory'] and
            value['cleanup']['data_sha256_after'] == value['data_sha256_before'] and
            value['cleanup']['storage']['originals_restored'] is True and
            value['cleanup']['storage']['activated'] is True, 'Protected Kyoto data was not restored')
    require([row['label'] for row in value['title']] == ['before-attach', 'after-attach', 'after-reload'] and
            all(len(row['samples']) == 2 and title_advanced(*row['samples'], config)
                for row in value['title']), 'Title progress across lifecycle is missing')
    return audit_lifecycle(folder/'lifecycle', value['game'], owned, value['native_sha256'], value['lifecycle_sha256'])


def audit_lifecycle(folder, game, owned, native_sha256, expected_sha):
    from verify_framework_restoration import PROFILES as frame_profiles

    profile = select_profile(game, 'core-lifecycle')
    core_path = folder/'result.json'
    core, core_sha = load(regular(core_path), limit=1024*1024)
    identity, _ = load(regular(folder/'identity.json'), limit=1024*1024)
    keys = ('pid', 'creation_filetime', 'path', 'sha256', 'image_base')
    resources.check_selection(owned['pid'], owned['creation_filetime'])
    require(all(identity[key] == owned[key] for key in ('pid', 'creation_filetime')) and
            all(identity[key] == owned[key] for key in keys[2:] if key in owned) and
            identity['sha256'] == profile['sha256'] and core['game'] == game and core_sha == expected_sha and
            core['stage']['dll_sha256'] == core['module']['sha256'] == native_sha256 and
            digest(regular(folder/'stage/bin/fdkss.dll')) == native_sha256,
            'Core receipt identity or module differs from the owned desktop run')
    if profile['family'] != 'sky':
        original, _ = load(regular(folder/'originals.json'))
        restored, _ = load(regular(folder/'originals.json.verified.json'))
        frame = frame_profiles[profile['executable']]
        for record in (original, restored):
            require(all(record[key] == identity[key] for key in keys) and
                    (record['frame_rva'], record['body_bytes'], record['original_sha256']) ==
                    (frame['frame'], frame['body_bytes'], frame['body_hash']) and
                    digest_bytes(bytes.fromhex(record['original_hex'])) == frame['body_hash'] and
                    record['complete_original_matches'] is True, 'Complete original Framework frame evidence differs')
        require(original['verified'] is False and restored['verified'] is True and
                restored == core['cleanup']['hooks_restored'], 'Framework restoration receipt differs')
    result = audit(core_path, require_traces=True)
    require(result['status'] == 'passed' and result.get('native_clock', {}).get('samples') == 2 and
            (profile['family'] == 'sky' or 'scene_loader_restored' in result.get('additional_native_restoration', [])),
            'Core lifecycle evidence failed: ' + result.get('error', 'missing native or loader evidence'))
    return result


def prepare_inputs(repo, bin_dir, native_sha256):
    from isolated_copy_search import checked_binary

    repo, bin_dir = Path(repo).resolve(strict=True), Path(bin_dir).resolve(strict=True)
    dll, injector = (checked_binary(bin_dir/name) for name in ('fdkss.dll', 'fdkss_inject.exe'))
    require(digest(dll) == native_sha256, 'Candidate DLL hash differs')
    clock = checked_binary(bin_dir/'Mods/NativeClock/Native/main.dll')
    clock_inputs = {name: digest_bytes(file_bytes(path)) for name, path in native_clock_files(repo, clock).items()}
    return repo, bin_dir, clock, clock_inputs, dict(dll=native_sha256, injector=digest(injector))


def runner_args(inputs, game, executable, save_root, output, timeout):
    repo, bin_dir, clock, clock_inputs, _ = inputs
    return SimpleNamespace(executable=executable, save_root=save_root, output=output, bin_dir=bin_dir,
                           repo_root=repo, timeout=timeout, scenario_name='core-lifecycle',
                           scenario=repo/f'tests/live/{game}_core_lifecycle.json', with_state_trace=True,
                           native_clock=clock, native_clock_inputs=clock_inputs)


def copied_save_evidence(isolation, save_root, before):
    require(isolation.activated and directory_identity(isolation.original) == isolation.original_identity and
            directory_identity(isolation.root) == isolation.copy_identity,
            'Protected original or disposable profile identity changed')
    original = inventory(isolation.original)
    require(original == isolation.before, 'Protected original profile bytes changed')
    after = inventory(save_root)
    return dict(saves_unchanged=True, protected_profile_sha256=tree_digest(original),
                copied_save_changes=sorted(name for name in before.keys() | after.keys()
                                           if before.get(name) != after.get(name)))


def prepare_field_actor_query(profile, kind, path, *, ready_actor_count=None):
    from actor_export_query import MAX_QUERY_BYTES, parse_query
    from isolated_scene_field import FIELDS
    from live_actor_query import project
    from scene_inventory import MAX_ACTORS

    if profile['id'] not in FIELDS:
        raise ValueError('The protected Actor projection requires a supported non-Sky field route')
    with regular(path).open('rb') as stream:
        data = stream.read(MAX_QUERY_BYTES + 1)
    spec, sha256 = parse_query(data)
    project(None, profile, kind, spec, ACTOR_QUERY_RECORDS)
    declaration = dict(kind=kind, sha256=sha256)
    if ready_actor_count is not None:
        if type(ready_actor_count) is not int or not 0 <= ready_actor_count <= MAX_ACTORS:
            raise ValueError('Actor query readiness count must be a supported inventory size')
        declaration['ready_actor_count'] = ready_actor_count
    return data, declaration


def field_actor_query_budget(actor_query):
    if actor_query is None:
        return 0
    ready_seconds = INVENTORY_READY_SECONDS if 'ready_actor_count' in actor_query[1] else 0
    return ACTOR_QUERY_BUDGET_SECONDS + len(ACTOR_QUERY_LABELS) * ready_seconds


def run_field(job, profile, identity, contract, output, isolation, inputs, guard, receipt, *, actor_query=None):
    from game_live_backend import Backend, ProfileProcess
    from isolated_scene_field import FIELDS, capture_from as capture_scene_field
    from known_field import capture_from as capture_sky_field
    from run_isolated_game_test import field_matches
    from scene_inventory import capture as capture_inventory

    capture_field = capture_scene_field if profile['id'] in FIELDS else capture_sky_field
    window = receipt['window']

    class FieldRunner(DesktopRunner):
        def preflight(self):
            super().preflight()
            if actor_query is not None:
                with (self.output/'actor-query-input.json').open('xb') as stream:
                    stream.write(actor_query[0])

        def ready_probe(self):
            super().ready_probe()
            if actor_query is None:
                return
            label = ACTOR_QUERY_LABELS[len(self.generations) - 1]
            kind = actor_query[1]['kind']
            if 'ready_actor_count' in actor_query[1]:
                self.wait_actor_inventory(label, actor_query[1]['ready_actor_count'])
            destination = self.output/f'actor-query-{label}.json'
            tool = Path(__file__).with_name('live_actor_query.py').resolve()
            self.run_command([sys.executable, '-B', tool, '--game', profile['id'], '--pid', job.pid,
                              '--creation-filetime', job.creation_filetime, '--mod', 'IntegrationProbe',
                              '--kind', kind, '--query', self.output/'actor-query-input.json',
                              '--max-records', ACTOR_QUERY_RECORDS, '--samples', 2, '--timeout', 5,
                              '--output', destination], limit=ACTOR_QUERY_COMMAND_SECONDS)
            value, sha256 = load(regular(destination))
            require(value['status'] in ('observed', 'condition-met') and value['kind'] == kind and
                    value['query_sha256'] == actor_query[1]['sha256'], 'Owned Actor query did not match the requested projection')
            field = self.check_field(label)
            require(equal(field, self.result['field_context'][-1]['field']), 'Owned field changed across the Actor query')
            self.result.setdefault('live_actor_query_trials', []).append(dict(
                label=label, kind=kind, artifact=destination.name, summary=value['summary'],
                sha256=sha256, generation=self.generations[-1], field_after=field))

        def wait_actor_inventory(self, label, expected):
            from application_state import ObservationTransition

            row = dict(generation=self.generations[-1], expected=expected, attempts=[])
            self.result.setdefault('actor_query_readiness', {})[label] = row
            consecutive = []

            def sample():
                self.check_field(label)
                try:
                    inventory = capture_inventory(job.pid, profile)
                except ObservationTransition as error:
                    row['attempts'].append(dict(ns=time.monotonic_ns(), transition=str(error)))
                    consecutive.clear()
                    return None
                count = None if inventory is None else inventory['actor_count']
                row['attempts'].append(dict(ns=time.monotonic_ns(), count=count))
                if count != expected:
                    consecutive.clear()
                    return None
                owner = self.backend.framework()['owner_thread']
                updates = self.state()['updates']
                require(updates['thread'] == owner, 'Actor query readiness owner mismatch')
                observation = dict(ns=time.monotonic_ns(), owner=owner, update=updates['count'], inventory=inventory)
                if consecutive and (inventory != consecutive[-1]['inventory'] or owner != consecutive[-1]['owner'] or
                                    updates['count'] <= consecutive[-1]['update']):
                    consecutive.clear()
                consecutive.append(observation)
                recent = consecutive[-INVENTORY_READY_SAMPLES:]
                if len(recent) == INVENTORY_READY_SAMPLES and recent[-1]['ns'] - recent[0]['ns'] >= INVENTORY_READY_SPAN_NS:
                    return recent
                return None

            row['accepted'] = self.poll(sample, bool, INVENTORY_READY_SECONDS)

        def check_field(self, label):
            self.backend.require_window()
            with ProfileProcess(job.pid, profile) as process:
                value = capture_field(process, profile)
            if not field_matches(value, contract):
                raise RuntimeError(f'Owned field changed at {label}')
            return value

        def observe_context(self, label):
            self.result.setdefault('field_context', []).append(dict(phase=label, field=self.check_field(label)))

        def verify_restoration(self):
            result = super().verify_restoration()
            self.observe_context('after-detach')
            return result

        def verify_save_preservation(self, _errors):
            require(job.exit is not None and job.exit['active_processes'] == 0,
                    'Verify owned process exit before auditing the copied and protected saves')
            self.result['cleanup'].update(copied_save_evidence(isolation, self.save_root, self.before))

    class FieldBackend(Backend):
        needs_restoration = False

        def launch(self):
            guard()
            job.check_process_membership()
            self.child = job
            return job.pid

        def bind(self):
            current = super().bind()
            require(all(current[key] == identity[key] for key in ('pid', 'creation_filetime', 'image_base', 'path', 'sha256')),
                    'Existing field process changed before the core lifecycle')
            return current

        def guard(self):
            guard()
            return super().guard()

        def require_window(self):
            self.guard()
            require(window in job.windows(), 'Owned field window changed during the core lifecycle')

        def close(self, timeout):
            close_window = None
            if job.poll() is None and not self.needs_restoration:
                self.verify_game_restoration()
                self.require_window()
                close_window = window
            receipt['native_ns'][1] = time.monotonic_ns()
            cleanup = receipt['cleanup']
            cleanup['process'] = job.stop(close_window)
            cleanup['exit_ns'] = time.monotonic_ns()
            if cleanup['process']['method'] != 'wm-close' or cleanup['process']['exit_code'] != 0:
                raise RuntimeError('Owned game did not close normally')
            return True

    executable = Path(identity['path'])
    save_root = isolation.root if profile['id'] in FIELDS else isolation.root/'savedata'
    timeout = 20 + field_actor_query_budget(actor_query)
    args = runner_args(inputs, profile['id'], executable, save_root, output, timeout=timeout)
    runner = FieldRunner(args, FieldBackend(executable, profile, inputs[0]), profile, receipt, inputs[-1])
    result = runner.run()
    if result['status'] != 'passed':
        raise RuntimeError(f"Core lifecycle failed: {result.get('error') or result['cleanup']['errors']}")


def audit_field_actor_queries(folder, core, declaration):
    from live_actor_query_report import audit as audit_query, digest as is_digest, fields

    ready = 'ready_actor_count' in declaration
    fields(declaration, 'kind sha256 ready_actor_count' if ready else 'kind sha256')
    require(is_digest(declaration['sha256']), 'Invalid protected Actor query digest')
    query = regular(folder/'actor-query-input.json')
    trials = core['live_actor_query_trials']
    require(isinstance(trials, list) and len(trials) == len(ACTOR_QUERY_LABELS),
            'The protected Actor query must pass before and after reload')
    phase_names = ('capture-originals-and-attach', 'execute-scenario-and-assert')
    phases = {phase['name']: phase for phase in core['phases']}
    summaries = []
    for index, (label, phase_name, trial) in enumerate(zip(ACTOR_QUERY_LABELS, phase_names, trials)):
        artifact = f'actor-query-{label}.json'
        require(trial['label'] == label and trial['kind'] == declaration['kind'] and trial['artifact'] == artifact and
                trial['generation'] == core['native_clock_samples'][index]['generation'],
                'Protected Actor query role or NativeClock generation differs')
        require(equal(trial['field_after'], core['field_context'][index + 1]['field']),
                'Protected Actor query field changed')
        path = regular(folder/artifact)
        value, sha256 = load(path)
        phase = phases[phase_name]
        require(value['query_sha256'] == declaration['sha256'] and value['max_records'] == ACTOR_QUERY_RECORDS and
                value['status'] in ('observed', 'condition-met') and sha256 == trial['sha256'] and phase['status'] == 'passed' and
                datetime.fromisoformat(phase['started_utc']) <= datetime.fromisoformat(value['started_utc']) <=
                datetime.fromisoformat(value['completed_utc']) <= datetime.fromisoformat(phase['completed_utc']),
                'Protected Actor query input, timing or receipt differs')
        checked = audit_query(path, query_path=query, parent_path=folder/'result.json', require_clean_parent=True)
        require(checked['status'] == 'passed' and checked['sha256'] == sha256,
                'Protected Actor query does not verify against its lifecycle: ' + checked.get('error', 'receipt changed'))
        summary = dict(label=label, **checked)
        if ready:
            summary['ready_actor_count'] = audit_actor_query_readiness(core, label, trial['generation'],
                                                                        declaration['ready_actor_count'],
                                                                        core['native_clock_samples'][index]['callback_thread'])
        summaries.append(summary)
    return summaries


def audit_actor_query_readiness(core, label, generation, count, owner):
    from scene_inventory import MAX_ACTORS, validate

    require(type(count) is int and 0 <= count <= MAX_ACTORS, 'Invalid archived Actor readiness count')
    row = core['actor_query_readiness'][label]
    samples = row['accepted']
    require(type(row['expected']) is int and row['expected'] == count and row['generation'] == generation and
            isinstance(samples, list) and len(samples) == INVENTORY_READY_SAMPLES,
            'Actor query readiness declaration differs')
    profile = select_profile(core['game'], 'core-lifecycle')
    first = samples[0]
    inventory = validate(first['inventory'], profile)
    require(inventory is not None and inventory['actor_count'] == count, 'Actor query readiness inventory count differs')
    for sample in samples:
        require(all(type(sample[key]) is int and sample[key] > 0 for key in ('ns', 'owner', 'update')) and
                sample['owner'] == owner and equal(sample['inventory'], first['inventory']),
                'Unstable archived Actor query inventory or owner')
    require(all(a['ns'] < b['ns'] and a['update'] < b['update'] for a, b in zip(samples, samples[1:])) and
            samples[-1]['ns'] - first['ns'] >= INVENTORY_READY_SPAN_NS,
            'Actor query readiness samples did not advance for the required interval')
    return count


def audit_field(folder, expected_sha, profile, identity, native_sha256, contract, original_data_sha256, *, actor_query=None):
    from isolated_scene_field import FIELDS, validate_copy as validate_scene_field
    from known_field import validate_copy as validate_sky_field
    from run_isolated_game_test import field_matches

    result = audit_lifecycle(folder, profile['id'], identity, native_sha256, expected_sha)
    core, _ = load(regular(folder/'result.json'), limit=1024*1024)
    cleanup = core['cleanup']
    changes = cleanup['copied_save_changes']
    require(cleanup['protected_profile_sha256'] == original_data_sha256 and isinstance(changes, list) and
            all(isinstance(name, str) and name for name in changes) and changes == sorted(set(changes)),
            'Field lifecycle save evidence differs from the protected profile')
    phases = core['field_context']
    require([row['phase'] for row in phases] == ['before-attach', 'after-attach', 'after-reload', 'after-detach'],
            'Expected owned field checks across the core lifecycle')
    for row in phases:
        value = row['field']
        if profile['id'] in FIELDS:
            validate_scene_field(value, profile)
        else:
            validate_sky_field(value)
        require(field_matches(value, contract), 'Archived field differs from the protected contract')
    summary = dict(native_clock=result['native_clock'], state_traces=result['state_traces'],
                   field_checks=len(phases), cleanup_verified=result['cleanup_verified_in_receipt'],
                   copied_save_changes=changes)
    if actor_query is not None:
        summary['actor_queries'] = audit_field_actor_queries(folder, core, actor_query)
    return summary


def report(path):
    path = regular(Path(path))
    value, sha = load(path, limit=1024*1024)
    require(value['format'] == FORMAT and type(value['version']) is int and value['version'] == 1,
            'Unsupported isolated core receipt')
    result = dict(status=value['status'], game=value['game'], receipt=str(path), sha256=sha,
                  cleanup=value['cleanup'], error=value.get('error'))
    if value['status'] == 'passed':
        result['lifecycle'] = verify_success(value, path.parent)
    else:
        require(value['status'] == 'failed', 'Unfinished isolated core receipt')
    return result


def run(game, executable, bin_dir, native_sha256, output, repo):
    from ctypes import WinDLL
    from game_live_backend import Backend
    from game_test_desktop import DesktopJob, display_mode, foreground_sample, isolated_test_lease, primary_display, runner_identity, saved_games
    from run_isolated_game_test import PINS, json_file
    from sky2_live_backend import running

    config = plan(game)
    profile = select_profile(game, 'core-lifecycle')
    executable = Path(executable).resolve(strict=True)
    if WinDLL('shell32').IsUserAnAdmin() or executable.name.lower() != profile['executable'] or digest(executable) != profile['sha256']:
        raise ValueError('Unelevated launch of the exact pinned executable is required')
    inputs = prepare_inputs(repo, bin_dir, native_sha256)
    repo, bin_dir, _, _, expected = inputs
    base = saved_games()/'FALCOM'/config['data_directory']
    output = output_preflight(output).resolve()
    if any(output.is_relative_to(path) for path in (base.resolve(), executable.parent, bin_dir)):
        raise ValueError('Output must be outside the protected data, game, and native input directories')

    with isolated_test_lease():
        if running(PINS) or any(base.parent.glob('.fdkss-*.original')):
            raise ValueError('Preserve the existing game session or recover protected originals first')
        for path in (base, *base.parents):
            directory_identity(path)
        before = inventory(base)
        require('state.json' in before and (base/'savedata').is_dir(), 'Kyoto profile or savedata missing')
        output.mkdir()
        fixture, storage = output/'fixture', output/'storage'
        shutil.copytree(base, fixture)
        storage.mkdir()
        isolation = SaveIsolation(base, storage, fixture)
        require(isolation.before == isolation.fixture_before == before, 'Kyoto profile changed while copying')
        json_file(output/'runner-owner.json', dict(format=OWNER_FORMAT, version=1, game=game,
                                                   executable_sha256=profile['sha256'], controller=runner_identity()))
        result = dict(format=FORMAT, version=1, status='failed', game=game, started_utc=resources.utc(),
                      data_sha256_before=tree_digest(before), native_sha256=native_sha256, launch_arguments=[],
                      foreground=[], monitor_errors=[], title=[], cleanup={})
        cleanup = result['cleanup']
        args = runner_args(inputs, game, executable, base/'savedata', output/'lifecycle', TIMEOUT)
        stop = Event()
        primary = primary_display()
        result['display_device'] = primary
        result['display_before'] = display_mode(primary)

        def sample():
            row = foreground_sample()
            row['display_device'] = primary_display()
            row['display_mode'] = display_mode(primary)
            row['ended_ns'] = time.monotonic_ns()
            result['foreground'].append(row)
            if row['desktop'].casefold() == job.name.casefold() or (job.pid and row['pid'] == job.pid):
                raise RuntimeError('Owned game reached the user input desktop')
            if row['display_device'] != primary or row['display_mode'] != result['display_before']:
                raise RuntimeError('Primary display changed during the protected run')

        def monitor():
            try:
                while not stop.wait(.10):
                    sample()
            except (OSError, ValueError, RuntimeError) as error:
                result['monitor_errors'].append(str(error)[:512])

        def guard_desktop():
            if result['monitor_errors'] or (output/'ABORT').exists():
                raise RuntimeError('Desktop monitor failed or abort was requested')

        class DesktopBackend(Backend):
            needs_restoration = False

            def launch(self):
                guard_desktop()
                if running(PINS) or digest(executable) != profile['sha256']:
                    raise ValueError('Game sessions or executable changed before launch')
                result['job_ui'] = dict(before=job.protected_ui_flags())
                result['launch_ns'] = time.monotonic_ns()
                try:
                    job.launch(executable, [])
                finally:
                    if job.process is not None:
                        self.child = job
                        result['owned'] = dict(pid=job.pid, creation_filetime=job.creation_filetime)
                job.check_process_membership()
                result['job_ui'].update(after=job.protected_ui_flags(), owned_process_member=True)
                result['station'] = job.station_evidence
                return job.pid

            def bind(self):
                identity = super().bind()
                require(identity['creation_filetime'] == job.creation_filetime, 'Owned process creation identity changed')
                return identity

            def guard(self):
                guard_desktop()
                return super().guard()

            def require_window(self):
                self.guard()
                windows = [row for row in job.windows() if row['visible'] and not row['minimized']]
                if len(windows) != 1:
                    raise RuntimeError('Game window unavailable or ambiguous')
                result['owned_window'] = windows[0]
                return windows[0]

            def close(self, timeout):
                if job.poll() is None and not self.needs_restoration:
                    self.verify_game_restoration()
                    window = self.require_window()
                else:
                    window = None
                cleanup['process'] = job.stop(window)
                result['exit_ns'] = time.monotonic_ns()
                if cleanup['process']['method'] != 'wm-close' or cleanup['process']['exit_code'] != 0:
                    raise RuntimeError('Owned game did not close normally')
                return True

        try:
            with DesktopJob(restrict_ui=True, read_only_station=True) as job:
                result['desktop'] = job.name
                sample()
                thread = Thread(target=monitor, daemon=True)
                thread.start()
                try:
                    guard_desktop()
                    isolation.activate()
                    core = TitleRunner(args, DesktopBackend(executable, profile, repo), profile, result, expected).run()
                    result['lifecycle_sha256'] = digest(args.output/'result.json')
                    if core['status'] != 'passed':
                        raise RuntimeError(f"Core lifecycle failed: {core.get('error') or core['cleanup']['errors']}")
                finally:
                    try:
                        if job.process is not None and job.exit is None:
                            cleanup['process'] = job.stop()
                            result['exit_ns'] = time.monotonic_ns()
                    finally:
                        stop.set()
                        thread.join(1)
                        cleanup['monitor_joined'] = not thread.is_alive()
                        if cleanup['monitor_joined']:
                            sample()
            result['status'] = 'observed'
        except (OSError, ValueError, RuntimeError, KeyboardInterrupt) as error:
            result['error'] = dict(type=type(error).__name__, message=str(error)[:512])
        finally:
            try:
                cleanup['remaining_target_pids'] = running((profile['executable'],))
                require(not cleanup['remaining_target_pids'], 'Game still running; protected originals retained')
                cleanup['storage'] = isolation.restore()
                cleanup['data_sha256_after'] = tree_digest(inventory(base))
                cleanup['display_after'] = display_mode(primary)
                if result['status'] == 'observed':
                    verify_success(result, output)
                    result['status'] = 'passed'
            except (OSError, ValueError, TypeError, KeyError) as error:
                cleanup['error'] = str(error)[:512]
                result['status'] = 'failed'
            result['completed_utc'] = resources.utc()
            json_file(output/'result.json', result)
        return result
