"""Synthetic Windows resource receipt checks; no game required."""
from contextlib import contextmanager, nullcontext
import copy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import game_process_resources as resources
import framework_window_flags as window_flags
from application_state import ObservationTransition
from run_game_tests import select_profile


GAMES = ('sky1', 'sky2', 'ysx', 'ysxpn', 'daybreak1', 'daybreak2', 'kyoto', 'horizon')
CLOCK_GAMES = GAMES
PID = 23
CREATION = 132000000000000000


def identity(profile):
    return dict(pid=PID, creation_filetime=CREATION, path='E:\\Games\\' + profile['executable'],
                image_base=0x140000000, sha256=profile['sha256'], modules=[])


def capture(game='daybreak1', *, identities=None, counters=None, times=None, sleeper=lambda _: None, read_window=None):
    profile = select_profile(game, 'core-lifecycle')
    if identities is None:
        identities = [identity(profile), identity(profile)]
    if counters is None:
        counters = [dict(creation_filetime=CREATION, kernel_100ns=3, user_100ns=6,
                         working_set_bytes=100, private_commit_bytes=125),
                    dict(creation_filetime=CREATION, kernel_100ns=5, user_100ns=10000004,
                         working_set_bytes=90, private_commit_bytes=150)]
    if times is None:
        times = ([0, 0, 10, 1_000_000_010, 1_000_000_010] if read_window is None else
                 [0, 0, 2_000_000_000, 2_000_000_010, 2_000_000_020, 3_000_000_020, 3_000_000_020, 3_000_000_030, 6_000_000_000])
    selection = iter(identities)
    observations = iter(counters)
    elapsed = iter(times)
    return resources.record(profile, PID, CREATION, 1000, lambda: next(selection),
                            lambda: nullcontext(lambda: next(observations)), clock=lambda: next(elapsed), sleep=sleeper,
                            read_window=read_window)


def window_probe(profile, byte):
    names = window_flags.binding(profile)['fields']
    return dict(format='fdkss.framework-window-flags', version=1, game=profile['id'], identity=identity(profile),
                values=dict.fromkeys(names, byte), atomic=False, scope=window_flags.SCOPE)


def paired_capture(game='daybreak1'):
    profile = select_profile(game, 'core-lifecycle')
    values = iter((window_probe(profile, 1), window_probe(profile, 0)))
    return capture(game, read_window=lambda: next(values))


def os_capture(game='daybreak1', *, duration=1000, with_framework=False, slow_wake_ns=0, change=None):
    profile = select_profile(game, 'core-lifecycle')
    original = capture(game)['samples']
    counters = iter({k: row[k] for k in ('creation_filetime', *resources.COUNTERS)} for row in original)
    hwnd, now, owner_samples = 0x12345, 0, 0

    def sleep(seconds):
        nonlocal now
        now += round(seconds * 1_000_000_000) + slow_wake_ns

    def read_os():
        nonlocal now, owner_samples
        now += 1_000_000
        row = dict(pid=PID, thread_id=147, minimized=owner_samples >= 4, visible=True,
                   foreground=hwnd if owner_samples < 4 else 0x500 if owner_samples < 9 else 0)
        if owner_samples == 1 and change is not None:
            row.update(change)
        owner_samples += 1
        return row

    def read_framework():
        nonlocal now
        now += 2_000_000_000
        return window_probe(profile, 1 if owner_samples == 0 else 0)

    return resources.record(profile, PID, CREATION, duration, lambda: identity(profile),
                            lambda: nullcontext(lambda: next(counters)), clock=lambda: now, sleep=sleep,
                            read_window=read_framework if with_framework else None, hwnd=hwnd, read_os_window=read_os)


def measurement(slot, user_delta=10_000_000, interval_ns=1_000_000_000):
    value = capture(times=[0, 0, 10, interval_ns + 10, interval_ns + 10])
    started = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=slot * 3)
    value.update(started_utc=started.isoformat(), completed_utc=(started + timedelta(seconds=2)).isoformat())
    first, last = value['samples']
    first.update(user_100ns=slot * 50_000_000, kernel_100ns=5)
    last.update(user_100ns=first['user_100ns'] + user_delta, kernel_100ns=5)
    value['summary'] = resources.summarize(value['samples'], value['limits'], CREATION)
    return value


def saved(folder, name, value):
    path = Path(folder) / (name + '.json')
    path.write_text(json.dumps(value), encoding='utf8')
    return path


def window_measurement(slot, game='daybreak1', *, minimized=False, **options):
    value = os_capture(game, with_framework=bool(slot), **options)
    start, end = value['samples']
    stamp = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=slot * 10)
    value.update(started_utc=stamp.isoformat(), completed_utc=(stamp + timedelta(seconds=7)).isoformat())
    start.update(kernel_100ns=5, user_100ns=slot * 50_000_000)
    end.update(kernel_100ns=5, user_100ns=start['user_100ns'] + (3_000_000 if minimized else 9_000_000))
    hwnd = value['os_window']['hwnd']
    for row in value['os_window']['samples']:
        row.update(minimized=minimized, foreground=0x500 if minimized else hwnd)
    value['summary'] = resources.summarize(value['samples'], value['limits'], CREATION)
    return value


def timing_capture(game, *, context=None, transitions=0, unchanged=False, failure=None,
                   renderer_raws=(), with_timing=True, renderer_qwords=1):
    profile = select_profile(game, 'core-lifecycle')
    counters = iter(capture(game)['samples'])
    now, reads = 0, 0
    events = []
    kind = resources.timing_binding(profile)[0]
    renderer_values = iter(renderer_raws)

    def sleep(seconds):
        nonlocal now
        now += round(seconds * 1_000_000_000)

    def count():
        nonlocal now
        now += 10
        events.append('counter')
        return {key: value for key, value in next(counters).items() if key not in ('began_ns', 'ended_ns')}

    def read():
        nonlocal reads, now
        reads += 1
        now += 100
        events.append('timing')
        if reads <= transitions:
            raise ObservationTransition('Clock changed during copy')
        changed = int(reads > transitions + 1 and not unchanged)
        if kind == 'application':
            return dict(update_counter=0xffffffff if not changed else 0, delta_seconds=.125, reported_fps=8.)
        if game == 'sky1':
            return dict(clamped_step_seconds=.125, scaled_step_seconds=.125, smoothed_step_seconds=.125,
                        time_scale=1., history_next=changed, history_count=2, atomic=False)
        return dict(clamped_step_seconds=.125, scaled_step_seconds=.125, smoothed_step_seconds=.125,
                    time_scale=1., history_next=2 + changed, history_count=2 + changed, atomic=False)

    @contextmanager
    def opened(before):
        events.append('verified-before')
        if before != identity(profile):
            raise ValueError('Unexpected input identity')
        try:
            yield read
            events.append('verified-after')
            if failure is not None:
                raise ValueError(failure)
        finally:
            events.append('closed')

    def os_window():
        return dict(pid=PID, thread_id=9, minimized=True, visible=True, foreground=0x600)

    def read_renderer():
        nonlocal now
        now += 200
        events.append('renderer')
        raw = next(renderer_values)
        if isinstance(raw, Exception):
            raise raw
        return raw

    @contextmanager
    def opened_renderer(before):
        if before != identity(profile):
            raise ValueError('Unexpected renderer identity')
        events.append('renderer-opened')
        try:
            yield read_renderer
        finally:
            events.append('renderer-closed')

    result = resources.record(profile, PID, CREATION, 1000, lambda: identity(profile), lambda: nullcontext(count),
                              clock=lambda: now, sleep=sleep, open_timing=opened if with_timing else None,
                              open_renderer=opened_renderer if renderer_raws else None,
                              renderer_qwords=renderer_qwords,
                              read_window=(lambda: window_probe(profile, 1)) if context == 'both' else None,
                              hwnd=0x500 if context else None, read_os_window=os_window if context else None)
    return result, events


def timing_measurement(game, slot, *, unchanged=False, renderer_raws=(), renderer_qwords=1):
    value, _ = timing_capture(game, context='both', unchanged=unchanged, renderer_raws=renderer_raws,
                              renderer_qwords=renderer_qwords)
    stamp = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=slot * 5)
    value.update(started_utc=stamp.isoformat(), completed_utc=(stamp + timedelta(seconds=2)).isoformat())
    for row in value['samples']:
        for name in resources.CPU_COUNTERS:
            row[name] += slot * 100_000_000
    for row in value['os_window']['samples']:
        row.update(minimized=bool(slot), foreground=0x600 if slot else 0x500)
    value['summary'] = resources.summarize(value['samples'], value['limits'], CREATION)
    return value


class ProcessResourceTests(unittest.TestCase):
    def test_comparison_requires_selected_clock_changes_together_with_window_conditions(self):
        kwargs = dict(baseline_window='foreground', candidate_window='minimized-background',
                      baseline_clock_change=True, candidate_clock_change=True)
        with tempfile.TemporaryDirectory() as folder:
            for game in CLOCK_GAMES:
                with self.subTest(game=game):
                    a = saved(folder, game + '-left', timing_measurement(game, 0))
                    b = saved(folder, game + '-right', timing_measurement(game, 1))
                    result = resources.compare([a], [b], **kwargs)
                    self.assertEqual(result['clock_change_requirements'], ['baseline', 'candidate'])
                    field, kind = ('update_counter', 'application') if game in ('ysx', 'ysxpn') else ('history_cursor', 'framework')
                    for group, condition in (('baseline', 'foreground'), ('candidate', 'minimized-background')):
                        sample = result['groups'][group]['captures'][0]
                        self.assertEqual(sample['checked_clock_change'], dict(kind=kind, field=field))
                        self.assertEqual(sample['checked_window_condition']['condition'], condition)
                    ordinary = resources.compare([a], [b])
                    self.assertNotIn('clock_change_requirements', ordinary)
                    self.assertEqual(result['candidate_minus_baseline_cpu_core_equivalents'],
                                     ordinary['candidate_minus_baseline_cpu_core_equivalents'])

    def test_clock_requirement_refuses_unchanged_other_field_only_or_missing_clocks(self):
        with tempfile.TemporaryDirectory() as folder:
            for game in CLOCK_GAMES:
                with self.subTest(game=game):
                    a = saved(folder, game + '-left', timing_measurement(game, 0))
                    unchanged = timing_measurement(game, 1, unchanged=True)
                    b = saved(folder, game + '-unchanged', unchanged)
                    result = resources.compare([a], [b], baseline_clock_change=True)
                    self.assertEqual(result['clock_change_requirements'], ['baseline'])
                    with self.assertRaisesRegex(ValueError, 'counter or history cursor did not change'):
                        resources.compare([a], [b], candidate_clock_change=True)
                    other = next(key for key in ('delta_seconds', 'scaled_step_seconds')
                                 if key in unchanged['game_timing']['after_wait']['values'])
                    unchanged['game_timing']['after_wait']['values'][other] = .5
                    b = saved(folder, game + '-other-field', unchanged)
                    self.assertIs(resources.audit(b)['game_timing']['values_changed'], True)
                    with self.assertRaisesRegex(ValueError, 'counter or history cursor did not change'):
                        resources.compare([a], [b], candidate_clock_change=True)
                    unchanged['version'] = 3
                    del unchanged['game_timing']
                    b = saved(folder, game + '-missing-clock', unchanged)
                    with self.assertRaisesRegex(ValueError, 'requires paired game timing'):
                        resources.compare([a], [b], candidate_clock_change=True)

    def test_game_timing_uses_one_clock_and_two_inner_samples_on_each_pinned_profile(self):
        with tempfile.TemporaryDirectory() as folder:
            for game in CLOCK_GAMES:
                for window_context in (None, 'both'):
                    with self.subTest(game=game, context=window_context):
                        receipt, events = timing_capture(game, context=window_context)
                        self.assertEqual(receipt['status'], 'recorded')
                        self.assertEqual(receipt['version'], 4)
                        self.assertEqual(events, ['verified-before', 'counter', 'timing', 'timing', 'counter',
                                                  'verified-after', 'closed'])
                        first, last = receipt['samples']
                        timing = receipt['game_timing']
                        self.assertEqual(timing['before_wait']['began_ns'], first['ended_ns'])
                        self.assertEqual(timing['after_wait']['began_ns'] - first['ended_ns'], 1_000_000_000)
                        self.assertEqual(timing['after_wait']['ended_ns'], last['began_ns'])
                        result = resources.audit(saved(folder, game + str(window_context), receipt))
                        self.assertEqual(result['status'], 'passed')
                        fields = result['game_timing']
                        self.assertIs(fields['values_changed'], True)
                        change = 'update_counter_changed' if game in ('ysx', 'ysxpn') else 'history_cursor_changed'
                        self.assertIs(fields[change], True)
                        self.assertEqual('os_window' in result, window_context is not None)
                        self.assertEqual('framework_window' in result, window_context is not None)

    def test_unchanged_retries_and_failed_verification_preserve_diagnostic_scope(self):
        game = 'kyoto'
        receipt, events = timing_capture(game, transitions=3, unchanged=True)
        self.assertEqual(events.count('timing'), 5)
        current = resources.observation_context(receipt)['game_timing']
        self.assertIs(current['history_cursor_changed'], False)
        self.assertIs(current['values_changed'], False)
        receipt, events = timing_capture(game, transitions=4)
        self.assertEqual(receipt['status'], 'refused')
        self.assertEqual(events.count('timing'), 4)
        self.assertEqual(len(receipt['samples']), 1)
        self.assertEqual(events[-1], 'closed')
        self.assertIsNone(receipt['game_timing']['before_wait'])
        receipt, events = timing_capture(game, failure='Original timing producer differs')
        self.assertEqual(receipt['status'], 'refused')
        self.assertEqual(len(receipt['samples']), 2)
        self.assertIsNotNone(receipt['game_timing']['after_wait'])
        self.assertEqual(events[-2:], ['verified-after', 'closed'])

    def test_live_timing_handle_checks_identity_and_originals_before_and_after(self):
        profile = select_profile('daybreak2', 'core-lifecycle')
        expected = identity(profile)
        events = []
        process = object()

        @contextmanager
        def open_process(pid, selected):
            self.assertEqual((pid, selected), (PID, profile))
            try:
                yield process
            finally:
                events.append('closed')

        def verify(received, selected, *, external):
            self.assertTrue(external)
            self.assertEqual((received, selected), (process, profile))
            events.append('verify')

        def read(received, selected, *, external):
            self.assertTrue(external)
            self.assertEqual((received, selected), (process, profile))
            events.append('read')

        mock_backend = SimpleNamespace(ProfileProcess=open_process)
        mock_status = SimpleNamespace(opened_process_identity=lambda proc, game: expected)
        with patch.dict(sys.modules, game_live_backend=mock_backend, runtime_status=mock_status), \
                patch('framework_timing.verify_originals', side_effect=verify), patch('framework_timing.read', side_effect=read):
            with resources.open_game_timing(profile, PID, expected) as snapshot:
                snapshot()
                snapshot()
            self.assertEqual(events, ['verify', 'read', 'read', 'verify', 'closed'])
            with self.assertRaisesRegex(ValueError, 'handle identity differs'):
                with resources.open_game_timing(profile, PID, expected | {'creation_filetime': CREATION + 1}):
                    self.fail('Stale identity admitted')
            self.assertEqual(events[-2:], ['closed', 'closed'])

    def test_version_four_audit_refuses_wrong_scope_kind_timestamps_and_cells(self):
        value, _ = timing_capture('ysxpn', context='both')
        late = value['samples'][1]['began_ns'] + 1
        cases = (
            ('Version', lambda edit: edit.update(version=3)),
            ('Kind', lambda edit: edit['game_timing'].update(kind='framework')),
            ('Too early', lambda edit: edit['game_timing']['after_wait'].update(began_ns=5)),
            ('Too late', lambda edit: edit['game_timing']['after_wait'].update(ended_ns=late)),
            ('Overflow', lambda edit: edit['game_timing']['after_wait']['values'].update(update_counter=2**32)),
            ('Wrong width', lambda edit: edit['game_timing']['after_wait']['values'].update(delta_seconds=.1)),
        )
        with tempfile.TemporaryDirectory() as folder:
            for label, damage in cases:
                with self.subTest(label=label):
                    edited = copy.deepcopy(value)
                    damage(edited)
                    self.assertEqual(resources.audit(saved(folder, label, edited))['status'], 'failed')
        for game in ('sky1', 'sky2'):
            with self.assertRaisesRegex(ValueError, 'No Framework timing reader'):
                profile = select_profile(game, 'core-lifecycle')
                resources.timing_binding(profile | {'sha256': '0' * 64})

    def test_renderer_endpoints_are_audited_on_each_pinned_profile(self):
        with tempfile.TemporaryDirectory() as folder:
            for game in GAMES:
                for with_timing in (False, True):
                    with self.subTest(game=game, with_timing=with_timing):
                        receipt, events = timing_capture(game, context='both' if with_timing else None,
                                                         renderer_raws=('ffffffffffffffff', '0100000000000000'),
                                                         with_timing=with_timing)
                        self.assertEqual((receipt['status'], receipt['version']), ('recorded', 5))
                        expected = ['renderer-opened', 'counter', 'renderer', 'renderer', 'counter', 'renderer-closed']
                        if with_timing:
                            expected = ['verified-before', 'renderer-opened', 'counter', 'timing', 'renderer',
                                        'timing', 'renderer', 'counter', 'renderer-closed', 'verified-after', 'closed']
                        self.assertEqual(events, expected)
                        first, last = receipt['samples']
                        endpoints = receipt['renderer_accounting']
                        self.assertGreaterEqual(endpoints['before_wait']['began_ns'], first['ended_ns'])
                        self.assertGreaterEqual(endpoints['after_wait']['began_ns'] - first['ended_ns'], 1_000_000_000)
                        self.assertEqual(endpoints['after_wait']['ended_ns'], last['began_ns'])
                        checked = resources.audit(saved(folder, f'{game}-{with_timing}', receipt))
                        self.assertEqual(checked['status'], 'passed')
                        self.assertEqual(checked['renderer_accounting']['accounting_uint64_endpoints'], [2**64 - 1, 1])
                        self.assertIs(checked['renderer_accounting']['accounting_changed'], True)
                        for key in ('game_timing', 'framework_window', 'os_window'):
                            self.assertEqual(key in checked, with_timing)

    def test_renderer_partial_capture_preserves_prefix_and_malformed_pairs_refuse(self):
        raw = '0000000000000000'
        receipt, events = timing_capture('horizon', renderer_raws=(raw, ValueError('Renderer root changed')))
        self.assertEqual(receipt['status'], 'refused')
        self.assertEqual(receipt['error']['message'], 'Renderer root changed')
        self.assertEqual(len(receipt['samples']), 1)
        self.assertEqual(events[-2:], ['renderer-closed', 'closed'])
        self.assertEqual(receipt['renderer_accounting']['before_wait']['accounting_le_hex'], raw)
        self.assertIsNone(receipt['renderer_accounting']['after_wait'])
        complete, _ = timing_capture('horizon', renderer_raws=(raw, raw))
        self.assertIs(resources.observation_context(complete)['renderer_accounting']['accounting_changed'], False)
        edits = (
            lambda row: row.update(version=4),
            lambda row: row.pop('renderer_accounting'),
            lambda row: row['renderer_accounting'].update(after_wait=None),
            lambda row: row['renderer_accounting']['before_wait'].update(accounting_le_hex='FF' * 8),
            lambda row: row['renderer_accounting']['after_wait'].update(began_ns=100),
            lambda row: row['renderer_accounting']['after_wait'].update(ended_ns=2**64),
        )
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(resources.audit(saved(folder, 'partial', receipt))['status'], 'failed')
            for index, edit in enumerate(edits):
                with self.subTest(index=index):
                    candidate = copy.deepcopy(complete)
                    edit(candidate)
                    self.assertEqual(resources.audit(saved(folder, f'malformed-{index}', candidate))['status'], 'failed')

    def test_renderer_pair_comparison_keeps_scope_and_replays_version_four(self):
        with tempfile.TemporaryDirectory() as folder:
            before = saved(folder, 'legacy', timing_measurement('sky1', 0))
            after = saved(folder, 'combined', timing_measurement('sky1', 1, renderer_raws=('00' * 8, '01' * 8)))
            result = resources.compare([before], [after], baseline_clock_change=True, candidate_clock_change=True)
            self.assertEqual(result['status'], 'passed')
            self.assertNotIn('renderer_accounting', result['groups']['baseline']['captures'][0])
            context = result['groups']['candidate']['captures'][0]['renderer_accounting']
            self.assertEqual(context['accounting_uint64_endpoints'], [0, 0x0101010101010101])

    def test_all_eight_triplet_resource_endpoints_and_legacy_comparison(self):
        from renderer_accounting_tests import triplet_bytes

        first, second = (2**64 - 1, 1, 2**63), (2**64 - 1, 7, 0)
        raw = tuple(triplet_bytes(edge).hex() for edge in (first, second))
        with tempfile.TemporaryDirectory() as folder:
            for game in GAMES:
                with self.subTest(game=game):
                    legacy = timing_measurement(game, 0, renderer_raws=('ff' * 8, 'ff' * 8))
                    candidate = timing_measurement(game, 1, renderer_raws=raw, renderer_qwords=3)
                    self.assertEqual((candidate['status'], candidate['version']), ('recorded', 6))
                    base_path = saved(folder, f'{game}-legacy', legacy)
                    candidate_path = saved(folder, f'{game}-triplet', candidate)
                    checked = resources.audit(candidate_path)
                    self.assertEqual(checked['status'], 'passed')
                    renderer = checked['renderer_accounting']
                    self.assertEqual(renderer['accounting_uint64_endpoints'], [list(first), list(second)])
                    self.assertEqual(renderer['accounting_fields_changed'], [False, True, True])
                    self.assertIs(renderer['accounting_changed'], True)
                    self.assertEqual(renderer['qword_count'], 3)
                    compare = resources.compare([base_path], [candidate_path], baseline_clock_change=True,
                                                candidate_clock_change=True, baseline_window='foreground',
                                                candidate_window='minimized-background')
                    baseline = compare['groups']['baseline']['captures'][0]['renderer_accounting']
                    self.assertEqual(baseline['accounting_uint64_endpoints'], [2**64 - 1, 2**64 - 1])
                    self.assertEqual(compare['groups']['candidate']['captures'][0]['renderer_accounting'], renderer)

    def test_triplet_resource_scope_width_and_partial_prefix(self):
        raw = '00' * 24
        fixture, _ = timing_capture('kyoto', renderer_raws=(raw, raw), renderer_qwords=3, with_timing=False)
        checked = resources.observation_context(fixture)['renderer_accounting']
        self.assertIs(checked['accounting_changed'], False)
        self.assertEqual(checked['accounting_fields_changed'], [False, False, False])
        partial, events = timing_capture('kyoto', renderer_raws=(raw, ValueError('Renderer copy changed')),
                                         renderer_qwords=3, with_timing=False)
        self.assertEqual((partial['version'], partial['status'], len(partial['samples'])), (6, 'refused', 1))
        self.assertEqual(events[-1], 'renderer-closed')
        self.assertEqual(partial['renderer_accounting']['before_wait']['accounting_le_hex'], raw)
        self.assertIsNone(partial['renderer_accounting']['after_wait'])
        edits = (
            lambda row: row.update(version=5),
            lambda row: row.pop('renderer_accounting'),
            lambda row: row['renderer_accounting']['after_wait'].update(accounting_le_hex='0' * 16),
            lambda row: row['renderer_accounting']['after_wait'].update(ended_ns=row['samples'][1]['began_ns'] + 1),
        )
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(resources.audit(saved(folder, 'partial-triplet', partial))['status'], 'failed')
            for index, change in enumerate(edits):
                with self.subTest(index=index):
                    candidate = copy.deepcopy(fixture)
                    change(candidate)
                    self.assertEqual(resources.audit(saved(folder, f'invalid-triplet-{index}', candidate))['status'], 'failed')

    def test_live_renderer_reader_reuses_one_handle_and_refuses_root_change(self):
        from renderer_accounting_tests import CREATION as renderer_creation, Memory, PID as renderer_pid
        from renderer_accounting_tests import identity as renderer_identity

        memory = Memory('horizon', b'\x01' * 8)
        profile = memory.profile
        expected = renderer_identity(profile)
        events = []

        @contextmanager
        def open_process(pid, selected):
            self.assertEqual((pid, selected), (renderer_pid, profile))
            events.append('opened')
            try:
                yield memory
            finally:
                events.append('closed')

        mock_backend = SimpleNamespace(ProfileProcess=open_process)
        mock_status = SimpleNamespace(opened_process_identity=lambda *_: expected)
        with patch.dict(sys.modules, game_live_backend=mock_backend, runtime_status=mock_status), \
                patch('inspect_renderer_accounting.binding', return_value=memory.own):
            with resources.open_renderer_accounting(profile, renderer_pid, expected) as reader:
                self.assertEqual(reader(), '01' * 8)
                memory.data[memory.counter] = b'\x02' * 8
                self.assertEqual(reader(), '02' * 8)
                replacement = memory.pointers[memory.root] + 0x1000
                memory.pointers.update({memory.root: replacement, replacement: memory.table})
                with self.assertRaisesRegex(ValueError, 'root changed between samples'):
                    reader()
            with self.assertRaisesRegex(ValueError, 'Selected process identity differs'):
                with resources.open_renderer_accounting(profile, renderer_pid,
                                                        expected | {'creation_filetime': renderer_creation + 1}):
                    self.fail('Stale identity admitted')
        self.assertEqual(events, ['opened', 'closed', 'opened', 'closed'])

    def test_comparison_checks_both_required_windows_and_uses_bracket_spacing(self):
        required = dict(baseline_window='foreground', candidate_window='minimized-background')
        with tempfile.TemporaryDirectory() as folder:
            for game in GAMES:
                with self.subTest(game=game):
                    baseline = [saved(folder, 'foreground', window_measurement(0, game))]
                    candidate = [saved(folder, 'minimized', window_measurement(1, game, minimized=True))]
                    result = resources.compare(baseline, candidate, **required)
                    self.assertEqual(result['candidate_minus_baseline_cpu_core_equivalents'], -.6)
                    self.assertEqual(result['window_requirements']['maximum_gap_ms'], 250)
                    row = result['groups']['candidate']['captures'][0]
                    self.assertEqual(row['checked_window_condition'],
                                     dict(condition='minimized-background', maximum_possible_spacing_ns=101_000_000))
                    self.assertEqual(row['os_window']['maximum_between_sample_brackets_ns'], 99_000_000)
                    with self.assertRaisesRegex(ValueError, 'spacing exceeds'):
                        resources.compare(baseline, candidate, **required, max_window_gap_ms=100)

    def test_window_requirement_rejects_missing_samples_state_changes_and_changed_window(self):
        required = dict(baseline_window='foreground', candidate_window='minimized-background')
        before, after = window_measurement(0), window_measurement(1, minimized=True)
        with tempfile.TemporaryDirectory() as folder:
            baseline = [saved(folder, 'first', before)]
            for change, reason in (
                (lambda r: r['os_window']['samples'][0].update(minimized=False), 'do not all match'),
                (lambda r: r['os_window']['samples'][0].update(foreground=0), 'do not all match'),
                (lambda r: r['os_window'].update(hwnd=0x12346), 'same selected HWND and thread'),
                (lambda r: [s.update(thread_id=148) for s in r['os_window']['samples']], 'same selected HWND and thread'),
            ):
                altered = copy.deepcopy(after)
                change(altered)
                with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                    resources.compare(baseline, [saved(folder, 'candidate', altered)], **required)
            legacy = [saved(folder, 'older', measurement(0))]
            candidate = [saved(folder, 'candidate', after)]
            with self.assertRaisesRegex(ValueError, 'requires timed OS window samples'):
                resources.compare(legacy, candidate, **required)
            accepted = resources.compare(legacy, candidate, candidate_window='minimized-background')
            self.assertEqual(accepted['window_requirements']['groups'], {'candidate': 'minimized-background'})
            with self.assertRaisesRegex(ValueError, 'Maximum window gap requires a window condition'):
                resources.compare(legacy, candidate, max_window_gap_ms=200)

    def test_window_requirement_preserves_one_sample_as_raw_context_only(self):
        with tempfile.TemporaryDirectory() as folder:
            baseline = [saved(folder, 'first', window_measurement(0, duration=250, slow_wake_ns=400_000_000))]
            candidate = [saved(folder, 'candidate', window_measurement(1, duration=250, minimized=True))]
            self.assertEqual(resources.compare(baseline, candidate)['status'], 'passed')
            with self.assertRaisesRegex(ValueError, 'requires at least two'):
                resources.compare(baseline, candidate, baseline_window='foreground')

    def test_os_samples_share_counter_timebase_with_or_without_framework_brackets(self):
        for index, game in enumerate(GAMES):
            with_framework = index % 2 == 0
            with self.subTest(game=game):
                value = os_capture(game, with_framework=with_framework)
                self.assertEqual((value['version'], value['status']), (3, 'recorded'))
                self.assertEqual(value['summary']['interval_ns'], 1_000_000_000)
                self.assertEqual('framework_window' in value, with_framework)
                context = resources.observation_context(value)['os_window']
                self.assertEqual(context, dict(hwnd=0x12345, thread_id=147, period_ms=100, sample_count=10,
                    minimized_samples=6, visible_samples=10, foreground_samples=4, no_foreground_samples=1,
                    minimized_background_samples=5, maximum_between_sample_brackets_ns=99_000_000))
                first, last = value['samples']
                self.assertEqual(value['os_window']['samples'][0]['began_ns'], first['ended_ns'])
                self.assertLessEqual(value['os_window']['samples'][-1]['ended_ns'], last['began_ns'])
                if with_framework:
                    self.assertEqual(first['ended_ns'], 2_000_000_000)
                    self.assertEqual(value['framework_window']['after']['began_ns'], last['ended_ns'])

    def test_os_timing_skips_missed_samples_and_preserves_actual_counter_delay(self):
        value = os_capture(duration=250, slow_wake_ns=400_000_000)
        self.assertEqual(value['status'], 'recorded')
        self.assertEqual(value['summary']['interval_ns'], 500_000_000)
        context = resources.observation_context(value)['os_window']
        self.assertEqual(context['sample_count'], 1)
        self.assertEqual(context['maximum_between_sample_brackets_ns'], 499_000_000)
        late = os_capture(duration=250, slow_wake_ns=2_000_000_000)
        self.assertEqual(late['status'], 'timed-out')
        self.assertEqual(len(late['os_window']['samples']), 1)

    def test_os_window_owner_or_thread_change_retains_only_valid_partial_samples(self):
        for change in (dict(pid=PID + 1), dict(thread_id=148), dict(thread_id=True),
                       dict(minimized=1), dict(foreground=-1)):
            with self.subTest(change=change):
                value = os_capture(change=change)
                self.assertEqual((value['status'], len(value['samples']), len(value['os_window']['samples'])), ('refused', 1, 1))
                self.assertIsNone(value['summary'])

    def test_os_window_saved_report_and_legacy_comparison_validate_sample_scope(self):
        value = os_capture(with_framework=True)
        standard, later = measurement(0), measurement(1)
        value.update(started_utc=later['started_utc'], completed_utc=later['completed_utc'])
        for row, reference in zip(value['samples'], later['samples']):
            row.update({key: reference[key] for key in resources.COUNTERS})
        value['summary'] = resources.summarize(value['samples'], value['limits'], CREATION)
        with tempfile.TemporaryDirectory() as folder:
            new_path = saved(folder, 'with-os', value)
            summary = resources.audit(new_path)
            self.assertEqual(summary['status'], 'passed')
            result = resources.compare([saved(folder, 'older', standard)], [new_path])
            self.assertNotIn('os_window', result['groups']['baseline']['captures'][0])
            self.assertEqual(result['groups']['candidate']['captures'][0]['os_window'], summary['os_window'])
            for mutate in (
                lambda r: r['os_window'].update(hwnd=0),
                lambda r: r['os_window'].update(period_ms=99),
                lambda r: r['os_window'].update(samples=[]),
                lambda r: r['os_window']['samples'][0].update(began_ns=0),
                lambda r: r['os_window']['samples'][1].update(pid=PID + 1),
                lambda r: r['os_window']['samples'][1].update(began_ns=r['os_window']['samples'][0]['ended_ns']),
                lambda r: r['os_window']['samples'][-1].update(ended_ns=r['samples'][-1]['began_ns'] + 1),
                lambda r: r['framework_window']['after'].update(began_ns=r['samples'][-1]['ended_ns'] - 1),
                lambda r: r.update(version=2),
            ):
                invalid = copy.deepcopy(value)
                mutate(invalid)
                self.assertEqual(resources.audit(saved(folder, 'altered', invalid))['status'], 'failed')

    def test_paired_window_reads_stay_outside_counter_interval_for_all_eight(self):
        for game in GAMES:
            with self.subTest(game=game):
                value = paired_capture(game)
                self.assertEqual((value['version'], value['status']), (2, 'recorded'))
                self.assertEqual(value['summary'], capture(game)['summary'])
                before, after = (value['framework_window'][phase] for phase in ('before', 'after'))
                self.assertEqual(before['ended_ns'], 2_000_000_000)
                self.assertEqual(after['ended_ns'], 6_000_000_000)
                self.assertEqual(set(before['observation']['values'].values()), {1})
                self.assertEqual(set(after['observation']['values'].values()), {0})
        self.assertNotIn('framework_window', capture())

    def test_window_samples_bracket_the_counter_handle_as_well_as_its_interval(self):
        profile = select_profile('sky2', 'core-lifecycle')
        raw = capture()['samples']
        counters = iter({k: row[k] for k in ('creation_filetime', *resources.COUNTERS)} for row in raw)
        times = iter([0, 0, 100, 200, 210, 1_000_000_210, 1_000_000_210, 1_000_000_220, 1_000_000_230])
        events = []

        def flags():
            events.append('window')
            return window_probe(profile, 255)

        def counter():
            events.append('counter')
            return next(counters)

        @contextmanager
        def open_counters():
            events.append('open')
            try:
                yield counter
            finally:
                events.append('close')

        result = resources.record(profile, PID, CREATION, 1000, lambda: identity(profile), open_counters,
                                  clock=lambda: next(times), sleep=lambda _: events.append('sleep'), read_window=flags)
        self.assertEqual(result['status'], 'recorded')
        self.assertEqual(events, ['window', 'open', 'counter', 'sleep', 'counter', 'close', 'window'])

    def test_changed_window_probe_identity_retains_the_correct_partial_scope(self):
        profile = select_profile('daybreak1', 'core-lifecycle')
        bad = window_probe(profile, 0)
        bad['identity']['creation_filetime'] += 1
        before = capture(read_window=lambda: bad)
        self.assertEqual((before['status'], before['samples'], before['summary']), ('refused', [], None))
        values = iter((window_probe(profile, 1), bad))
        after = capture(read_window=lambda: next(values))
        self.assertEqual((after['status'], len(after['samples']), after['summary']), ('refused', 2, None))
        self.assertIsNotNone(after['framework_window']['before'])
        self.assertIsNone(after['framework_window']['after'])

    def test_saved_paired_audit_and_mixed_comparison_preserve_context_and_refuse_tampering(self):
        value = paired_capture()
        with tempfile.TemporaryDirectory() as folder:
            result = resources.audit(saved(folder, 'paired', value))
            self.assertEqual(result['status'], 'passed')
            self.assertEqual(result['framework_window'], resources.window_context(value['framework_window']))
            self.assertNotIn('identity', result['framework_window']['before'])
            mutations = (
                lambda r: r['framework_window']['before'].update(ended_ns=r['samples'][0]['began_ns'] + 1),
                lambda r: r['framework_window']['after'].update(began_ns=r['samples'][1]['ended_ns'] - 1),
                lambda r: r['framework_window']['before']['observation']['values'].update(frame_gate_09=256),
                lambda r: r['framework_window']['after']['observation']['values'].update(frame_gate_09=True),
                lambda r: r['framework_window']['before']['observation']['identity'].update(pid=PID + 1),
                lambda r: r['framework_window']['before']['observation'].update(atomic=True),
                lambda r: r['framework_window'].update(after=None),
                lambda r: r.update(version=1),
            )
            for mutate in mutations:
                altered = copy.deepcopy(value)
                mutate(altered)
                self.assertEqual(resources.audit(saved(folder, 'tampered', altered))['status'], 'failed')
            ordinary, later = measurement(0), measurement(1)
            value.update(started_utc=later['started_utc'], completed_utc=later['completed_utc'])
            for paired, conventional in zip(value['samples'], later['samples']):
                for key in resources.COUNTERS:
                    paired[key] = conventional[key]
            value['summary'] = resources.summarize(value['samples'], value['limits'], CREATION)
            compared = resources.compare([saved(folder, 'ordinary', ordinary)], [saved(folder, 'later', value)])
            self.assertNotIn('framework_window', compared['groups']['baseline']['captures'][0])
            self.assertEqual(compared['groups']['candidate']['captures'][0]['framework_window'], result['framework_window'])

    def test_exact_process_only_deltas_across_all_eight_pins(self):
        for game in GAMES:
            with self.subTest(game=game):
                value = capture(game)
                self.assertEqual(value['status'], 'recorded')
                self.assertEqual(value['summary'], dict(interval_ns=1_000_000_000, sample_uncertainty_ns=10,
                    cpu_delta_100ns={'kernel_100ns': 2, 'user_100ns': 9999998}, cpu_core_equivalents=1.,
                    working_set_bytes=[100, 90], private_commit_bytes=[125, 150]))

    def test_stale_or_wrong_build_refuses_before_opening_counter_handle(self):
        profile = select_profile('daybreak1', 'core-lifecycle')
        for change in (dict(creation_filetime=CREATION+1), dict(pid=PID+1), dict(sha256='0'*64)):
            value = resources.record(profile, PID, CREATION, 1000, lambda: dict(identity(profile), **change),
                                     lambda: self.fail('Opened counters for an invalid selected process'))
            self.assertEqual(value['status'], 'refused')
            self.assertEqual(value['samples'], [])

    def test_changed_attachment_or_handle_identity_and_regressed_counters_refuse(self):
        profile = select_profile('daybreak1', 'core-lifecycle')
        before = identity(profile)
        module = dict(name='fdkss.dll', path='E:\\Stage\\fdkss.dll', base=0x190000000, size=0x1000, disk_sha256='0'*64)
        changed = capture(identities=[before, dict(before, modules=[module])])
        self.assertEqual(changed['status'], 'refused')
        self.assertEqual(len(changed['samples']), 2)
        self.assertEqual(capture(identities=[dict(before, modules=[module])]*2)['status'], 'recorded')
        samples = capture()['samples']
        counters = [{key: row[key] for key in ('creation_filetime', *resources.COUNTERS)} for row in samples]
        for change in (dict(creation_filetime=CREATION+1), dict(user_100ns=5), dict(working_set_bytes=True)):
            value = capture(counters=[counters[0], dict(counters[1], **change)])
            self.assertEqual(value['status'], 'refused')
            self.assertIsNone(value['summary'])

    def test_short_and_late_measurements_keep_raw_observations(self):
        for second, status in ((1_000_000_009, 'refused'), (2_000_000_001, 'timed-out')):
            value = capture(times=[0, 0, 10, second, second])
            self.assertEqual(value['status'], status)
            self.assertEqual(len(value['samples']), 2)
            self.assertIsNone(value['summary'])

    def test_interrupt_releases_counter_handle(self):
        profile = select_profile('daybreak1', 'core-lifecycle')
        raw = {key: capture()['samples'][0][key] for key in ('creation_filetime', *resources.COUNTERS)}
        closed = []

        @contextmanager
        def open_counters():
            try:
                yield lambda: raw
            finally:
                closed.append(True)

        def interrupt(_):
            raise KeyboardInterrupt

        value = resources.record(profile, PID, CREATION, 1000, lambda: identity(profile), open_counters, sleep=interrupt)
        self.assertEqual(value['status'], 'interrupted')
        self.assertEqual(closed, [True])
        self.assertEqual(len(value['samples']), 1)

    def test_offline_audit_recalculates_and_rejects_drift_or_partial_receipts(self):
        value = capture()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'receipt.json'

            def audit(receipt):
                path.write_text(json.dumps(receipt), encoding='utf8')
                return resources.audit(path)

            result = audit(value)
            self.assertEqual(result['status'], 'passed')
            self.assertEqual(result['summary'], value['summary'])
            self.assertNotIn('identity_before', result)
            for changes in ({'status': 'refused'}, {'summary': dict(value['summary'], cpu_core_equivalents=1)},
                            {'limits': dict(value['limits'], maximum_interval_ms=2500)}, {'version': True},
                            {'identity_after': dict(value['identity_after'], image_base=0x150000000)}, {'game': 'other'}):
                self.assertEqual(audit(dict(value, **changes))['status'], 'failed')
            tampered = copy.deepcopy(value)
            tampered['samples'][1]['kernel_100ns'] += 1
            self.assertEqual(audit(tampered)['status'], 'failed')
            path.write_text('{"status":"recorded","status":"recorded"}', encoding='utf8')
            self.assertEqual(resources.audit(path)['status'], 'failed')

    def test_comparison_weights_actual_windows_and_preserves_endpoint_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            before = measurement(0)
            longer = measurement(1, 30_000_000, 1_500_000_000)
            after = measurement(2, 5_000_000)
            first = saved(folder, 'first', before)
            second = saved(folder, 'second', longer)
            last = saved(folder, 'last', after)
            result = resources.compare([second, first], [last])
            self.assertEqual(result['status'], 'passed')
            self.assertFalse(result['attachment_observed'])
            self.assertEqual(result['requested_duration_ms'], 1000)
            self.assertEqual(result['candidate_minus_baseline_cpu_core_equivalents'], -1.1)
            baseline = result['groups']['baseline']
            self.assertEqual((baseline['capture_count'], baseline['interval_ns']), (2, 2_500_000_000))
            self.assertEqual(baseline['cpu_core_equivalents'], 1.6)
            self.assertEqual(baseline['cpu_delta_100ns'], {'kernel_100ns': 0, 'user_100ns': 40_000_000})
            self.assertEqual([row['summary'] for row in baseline['captures']], [longer['summary'], before['summary']])
            self.assertEqual(baseline['captures'][0]['sha256'], resources.audit(second)['sha256'])
            self.assertEqual(result['groups']['candidate']['captures'][0]['summary'], after['summary'])

    def test_comparison_refuses_mixed_pins_and_incomplete_or_duplicate_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            before, after = measurement(0), measurement(1)
            baseline = saved(folder, 'baseline', before)
            copied = saved(folder, 'copy', before)
            with self.assertRaisesRegex(ValueError, 'Duplicate resource receipt'):
                resources.compare([baseline], [copied])
            module = dict(name='fdkss.dll', path='E:\\Stage\\fdkss.dll', base=0x190000000, size=0x1000, disk_sha256='0'*64)
            for changed in (dict(after['identity_before'], modules=[module]),
                            dict(after['identity_before'], image_base=0x150000000)):
                changed_pins = dict(after, identity_before=changed, identity_after=changed)
                with self.assertRaisesRegex(ValueError, 'same game process, attachment and requested duration'):
                    resources.compare([baseline], [saved(folder, 'mixed', changed_pins)])
            changed_limits = dict(after, limits=resources.limits(900))
            with self.assertRaisesRegex(ValueError, 'same game process, attachment and requested duration'):
                resources.compare([baseline], [saved(folder, 'different-limits', changed_limits)])
            with self.assertRaisesRegex(ValueError, 'candidate receipt.*did not complete'):
                resources.compare([baseline], [saved(folder, 'refused', dict(after, status='refused'))])
            with self.assertRaisesRegex(ValueError, 'two nonempty groups'):
                resources.compare([baseline], [])

    def test_comparison_checks_cross_receipt_order_and_counter_progression(self):
        with tempfile.TemporaryDirectory() as folder:
            before, after = measurement(0), measurement(1)
            baseline = saved(folder, 'baseline', before)
            with self.assertRaisesRegex(ValueError, 'overlapping resource receipt UTC ranges'):
                resources.compare([baseline], [saved(folder, 'overlap', dict(after, started_utc=before['started_utc']))])
            with self.assertRaisesRegex(ValueError, 'UTC bounds are not increasing'):
                resources.compare([baseline], [saved(folder, 'reversed', dict(after, completed_utc=before['completed_utc']))])
            for row in after['samples']:
                row['user_100ns'] -= 50_000_000
            regressed = saved(folder, 'regressed', after)
            self.assertEqual(resources.audit(regressed)['status'], 'passed')
            with self.assertRaisesRegex(ValueError, 'regressed between resource receipts'):
                resources.compare([baseline], [regressed])

    @unittest.skipUnless(sys.platform == 'win32', 'Win32 process counters')
    def test_windows_query_only_own_process_and_observed_exit(self):
        with resources.windows_counters(os.getpid()) as counters:
            value = counters()
        self.assertGreater(value['creation_filetime'], 0)
        self.assertGreater(value['working_set_bytes'], 0)
        self.assertGreater(value['private_commit_bytes'], 0)
        child = subprocess.Popen([sys.executable, '-c', 'import sys; sys.stdin.read()'],
                                 stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            with resources.windows_counters(child.pid) as counters:
                self.assertGreater(counters()['creation_filetime'], 0)
                child.stdin.close()
                child.wait(timeout=10)
                with self.assertRaisesRegex(ValueError, 'exited'):
                    counters()
        finally:
            if child.poll() is None:
                child.stdin.close()
                child.wait(timeout=10)


if __name__ == '__main__':
    unittest.main()
