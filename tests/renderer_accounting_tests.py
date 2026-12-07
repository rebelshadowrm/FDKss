"""Exercise renderer accounting plans, raw reads and saved file replay without a game."""
from contextlib import contextmanager, nullcontext, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import inspect_renderer_accounting as accounting
from run_game_tests import select_profile


GAMES = ('sky1', 'sky2', 'ysx', 'ysxpn', 'daybreak1', 'daybreak2', 'horizon', 'kyoto')
PID, CREATION = 42, 132951170000000000
BASE, RENDERER = 0x143000000, 0x200000000


def identity(profile, attached=False):
    modules = [dict(name='fdkss.dll', path=r'C:\Owned\fdkss.dll', base=0x807000000, size=8192,
                    disk_sha256='a'*64)] if attached else []
    return dict(pid=PID, creation_filetime=CREATION, path='E:\\Games\\' + profile['executable'],
                sha256=profile['sha256'], image_base=BASE, modules=modules)


def receipt(profile, raw='ffffffffffffffff'):
    return dict(format=accounting.FORMAT, version=1, scope=accounting.SCOPE, game=profile['id'],
                identity_before=identity(profile), identity_after=identity(profile),
                observed_utc='2026-11-20T00:00:00+00:00', accounting_le_hex=raw)


def triplet_bytes(values):
    return b''.join(value.to_bytes(8, 'little') for value in values)


def triplet_receipt(profile, values):
    return dict(receipt(profile, triplet_bytes(values).hex()), version=3, scope=accounting.TRIPLET_SCOPE)


def series_receipt(profile, values=(0, 1, 2**64 - 1), *, triplet=False):
    limits = accounting.series_limits(len(values), 25, label=accounting.SERIES_LABEL)
    packet = receipt(profile)
    del packet['observed_utc'], packet['accounting_le_hex']
    rows = [dict(began_ns=i * 25_000_001, ended_ns=i * 25_000_001 + 1,
                 accounting_le_hex=(triplet_bytes(raw) if triplet else raw.to_bytes(8, 'little')).hex())
            for i, raw in enumerate(values)]
    return dict(packet, version=4 if triplet else 2, scope=accounting.TRIPLET_SCOPE if triplet else accounting.SCOPE,
                status='recorded', limits=limits, samples=rows,
                started_utc='2026-11-20T00:00:00+00:00', completed_utc='2026-11-20T00:00:01+00:00')


class Memory:
    base = BASE

    def __init__(self, game, raw, *, qwords=1):
        self.profile = select_profile(game, 'core-lifecycle')
        self.own = accounting.binding(self.profile, qwords=qwords)
        self.root = BASE + int(self.own['root_rva'], 16)
        self.table = BASE + int(self.own['primary_table_rva'], 16)
        self.counter = RENDERER + int(self.own['counter_offset'], 16)
        self.pointers = {self.root: RENDERER, RENDERER: self.table}
        self.data = {self.counter: raw}
        self.spans = []
        for index, pin in enumerate(self.own['originals']):
            start = BASE + int(pin['rva'], 16)
            self.data[start] = bytes([index + 1]) * pin['bytes']
            pin['sha256'] = hashlib.sha256(self.data[start]).hexdigest()
            self.spans.append((start, start + pin['bytes']))
        self.modules = [dict(name=self.profile['executable'], path=identity(self.profile)['path'],
                             base=BASE, size=self.own['image_bytes'])]
        self.reads = []

    def pointer(self, address):
        return self.pointers[address]

    def read(self, address, size):
        self.reads.append((address, size))
        return self.data[address][:size]

    def in_executable_image(self, address, base):
        return base == BASE and any(start <= address < end for start, end in self.spans)


class RendererAccountingTests(unittest.TestCase):
    def test_all_eight_exact_profiles_copy_one_stable_qword(self):
        for game in GAMES:
            with self.subTest(game=game):
                memory = Memory(game, b'\x01\x00\x01\x00\x00\x00\x00\x80')
                raw = accounting.read_qword(memory, memory.own)
                self.assertEqual(raw, '0100010000000080')
                self.assertEqual(memory.reads.count((memory.counter, 8)), 2)
                self.assertEqual(len(memory.reads), 2 + 2 * len(memory.own['originals']))
                self.assertEqual(accounting.summarize(receipt(memory.profile, raw))['accounting_uint64'], 2**63 + 65537)
                with self.assertRaisesRegex(ValueError, 'executable identity'):
                    accounting.binding(memory.profile | {'sha256': '0'*64})

    def test_all_eight_triplet_snapshots_recheck_whole_span_and_copy_pin(self):
        values = (2**64 - 1, 9, 2**63 + 1)
        for game in GAMES:
            with self.subTest(game=game):
                memory = Memory(game, triplet_bytes(values), qwords=3)
                expected = identity(memory.profile)
                with (patch.object(accounting, 'open_selected_process', return_value=nullcontext((memory, expected))),
                      patch.object(accounting, 'recheck_identity', return_value=expected)):
                    captured = accounting.capture(memory.profile, memory.own, PID, CREATION)
                self.assertEqual(captured['version'], 3)
                self.assertEqual(captured['accounting_le_hex'], triplet_bytes(values).hex())
                self.assertEqual(accounting.summarize(captured)['accounting_uint64_values'], list(values))
                self.assertEqual(memory.reads.count((memory.counter, 24)), 2)
                copy = next(row for row in memory.own['originals'] if row['role'] == 'counter-copy')
                self.assertEqual(memory.reads.count((BASE + int(copy['rva'], 16), copy['bytes'])), 2)
                memory.data[BASE + int(copy['rva'], 16)] = bytes(copy['bytes'])
                with self.assertRaisesRegex(ValueError, 'Original renderer body differs for counter-copy'):
                    accounting.read_accounting(memory, memory.own)
                self.assertEqual(memory.reads.count((memory.counter, 24)), 2)

    def test_triplet_series_audit_and_partial_third_qword_drift(self):
        profile = select_profile('horizon', 'core-lifecycle')
        vectors = ((3, 2**64 - 1, 0), (1, 0, 23), (2**63, 1, 7))
        saved = series_receipt(profile, vectors, triplet=True)
        checked = accounting.summarize(saved)
        self.assertEqual(checked['accounting_uint64_ranges'], [[1, 2**63], [0, 2**64 - 1], [0, 23]])
        self.assertEqual(checked['accounting_uint64_endpoints'], [list(vectors[0]), list(vectors[-1])])
        invalid = (dict(version=2), dict(scope=accounting.SCOPE),
                   dict(samples=[*saved['samples'][:-1], saved['samples'][-1] | {'accounting_le_hex': '0'*16}]))
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                accounting.summarize(saved | changes)
        with self.assertRaisesRegex(ValueError, 'Invalid raw renderer accounting triplet'):
            accounting.summarize(triplet_receipt(profile, vectors[0]) | {'accounting_le_hex': 'F'*48})

        memory = Memory('horizon', triplet_bytes(vectors[0]), qwords=3)
        before = identity(profile)
        read = memory.read
        now = 0
        closed = []

        @contextmanager
        def opened(*_):
            try:
                yield memory, before
            finally:
                closed.append(True)

        def delay(seconds):
            nonlocal now
            now += int(seconds * 1_000_000_000)
            memory.data[memory.counter] = triplet_bytes(vectors[1])

        def drifting(address, size):
            data = read(address, size)
            if address == memory.counter and memory.reads.count((address, 24)) == 4:
                return data[:-1] + b'\x01'
            return data

        with (patch.object(accounting, 'open_selected_process', side_effect=opened),
              patch.object(accounting, 'recheck_identity', return_value=before)):
            complete = accounting.capture_series(profile, memory.own, PID, CREATION, accounting.series_limits(2, 25),
                                                  clock=lambda: now, sleep=delay)
            self.assertEqual((complete['status'], complete['version']), ('recorded', 4))
            self.assertEqual(accounting.summarize(complete)['accounting_uint64_endpoints'],
                             [list(vectors[0]), list(vectors[1])])
            memory.reads.clear()
            memory.data[memory.counter] = triplet_bytes(vectors[0])
            memory.read = drifting
            partial = accounting.capture_series(profile, memory.own, PID, CREATION, accounting.series_limits(2, 25),
                                                 clock=lambda: now, sleep=delay)
        self.assertEqual(closed, [True, True])
        self.assertEqual((partial['status'], partial['version']), ('refused', 4))
        self.assertEqual(len(partial['samples']), 1)
        self.assertIn('24-byte span changed', partial['error']['message'])
        with self.assertRaisesRegex(ValueError, 'complete renderer accounting series'):
            accounting.summarize(partial)

    def test_root_counter_and_original_drift_fail_closed(self):
        for label in ('missing-root', 'wrong-table', 'late-root', 'changed-value', 'short-read', 'late-body', 'wrong-region'):
            with self.subTest(label=label):
                memory = Memory('horizon', bytes(8))
                original_read, original_pointer = memory.read, memory.pointer

                def pointer(address):
                    if address == memory.root:
                        if label == 'missing-root':
                            return 0
                        if label == 'late-root' and (memory.counter, 8) in memory.reads:
                            return RENDERER + 8
                    if address == RENDERER and label == 'wrong-table':
                        return memory.table + 8
                    return original_pointer(address)

                def read(address, size):
                    raw = original_read(address, size)
                    if label == 'short-read' and address == memory.counter:
                        return raw[:-1]
                    if label == 'changed-value' and address == memory.counter and memory.reads.count((address, 8)) == 2:
                        return b'\x01' + raw[1:]
                    if label == 'late-body' and address != memory.counter and (memory.counter, 8) in memory.reads:
                        return bytes(size)
                    return raw

                memory.pointer, memory.read = pointer, read
                if label == 'wrong-region':
                    memory.in_executable_image = lambda *_: False
                with self.assertRaises(ValueError):
                    accounting.read_qword(memory, memory.own)
                if label in ('missing-root', 'wrong-table', 'wrong-region'):
                    self.assertNotIn((memory.counter, 8), memory.reads)

    def test_live_wrapper_checks_creation_extent_module_drift_and_handle_closure(self):
        for failure in (None, 'stale', 'extent', 'module'):
            with self.subTest(failure=failure):
                memory = Memory('kyoto', b'\xff' * 8)
                before = identity(memory.profile)
                after = identity(memory.profile, attached=failure == 'module')
                if failure == 'extent':
                    memory.modules[0]['size'] -= 4096
                events = []

                @contextmanager
                def process(pid, profile):
                    self.assertEqual((pid, profile), (PID, memory.profile))
                    try:
                        yield memory
                    finally:
                        events.append('closed')

                def rediscover(pid, profile):
                    self.assertEqual((pid, profile), (PID, memory.profile))
                    self.assertEqual(events, ['closed'])
                    events.append('rediscovered')
                    return after

                backend = SimpleNamespace(ProfileProcess=process)
                status = SimpleNamespace(opened_process_identity=lambda *_: before, process_identity=rediscover)
                creation = CREATION + int(failure == 'stale')
                with patch.dict(sys.modules, game_live_backend=backend, runtime_status=status):
                    if failure is None:
                        result = accounting.capture(memory.profile, memory.own, PID, creation)
                        self.assertEqual(accounting.summarize(result)['accounting_uint64'], 2**64 - 1)
                    else:
                        with self.assertRaises(ValueError):
                            accounting.capture(memory.profile, memory.own, PID, creation)
                self.assertEqual(events, ['closed'] if failure in ('stale', 'extent') else ['closed', 'rediscovered'])
                if failure in ('stale', 'extent'):
                    self.assertEqual(memory.reads, [])

    def test_saved_receipts_are_strict_and_output_collision_precedes_capture(self):
        profile = select_profile('sky1', 'core-lifecycle')
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'renderer.json'
            target.write_text(json.dumps(receipt(profile)), encoding='utf-8')
            original = target.read_bytes()
            result = accounting.report(target)
            self.assertEqual(result['sha256'], hashlib.sha256(original).hexdigest())
            self.assertEqual(result['accounting_uint64'], 2**64 - 1)
            invalid = (dict(accounting_le_hex='F'*16), dict(accounting_le_hex='00'),
                       dict(identity_after=identity(profile, attached=True)), dict(observed_utc='2026-11-20'))
            for changes in invalid:
                with self.assertRaises(ValueError):
                    accounting.summarize(receipt(profile) | changes)
            argv = ['renderer', 'record', '--game', 'sky1', '--pid', str(PID), '--creation-filetime',
                    str(CREATION), '--output', str(target)]
            with (patch.object(sys, 'argv', argv), patch.object(sys, 'platform', 'win32'),
                  patch.object(accounting, 'capture') as live, redirect_stdout(io.StringIO()) as stdout):
                self.assertEqual(accounting.main(), 2)
            live.assert_not_called()
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(json.loads(stdout.getvalue())['status'], 'refused')
            new_target = Path(folder) / 'new-renderer.json'
            argv[-1] = str(new_target)
            with (patch.object(sys, 'argv', argv), patch.object(sys, 'platform', 'win32'),
                  patch.object(accounting, 'capture', return_value=receipt(profile)) as live,
                  redirect_stdout(io.StringIO()) as stdout):
                self.assertEqual(accounting.main(), 0)
            live.assert_called_once_with(profile, accounting.binding(profile), PID, CREATION)
            self.assertEqual(json.loads(stdout.getvalue())['status'], 'recorded')
            self.assertEqual(accounting.report(new_target)['accounting_uint64'], 2**64 - 1)

    def test_series_reads_all_eight_profiles_on_one_handle(self):
        for game in GAMES:
            with self.subTest(game=game):
                memory = Memory(game, bytes(8))
                now = 0
                events = []

                @contextmanager
                def opened(*args):
                    self.assertEqual(args, (memory.profile, memory.own, PID, CREATION))
                    events.append('open')
                    try:
                        yield memory, identity(memory.profile)
                    finally:
                        events.append('close')

                def delay(seconds):
                    nonlocal now
                    now += int(seconds * 1_000_000_000)
                    n = int.from_bytes(memory.data[memory.counter], 'little') + 1
                    memory.data[memory.counter] = n.to_bytes(8, 'little')

                with (patch.object(accounting, 'open_selected_process', side_effect=opened) as process,
                      patch.object(accounting, 'recheck_identity', return_value=identity(memory.profile)) as recheck):
                    outcome = accounting.capture_series(memory.profile, memory.own, PID, CREATION,
                             accounting.series_limits(3, 25), clock=lambda: now, sleep=delay)
                process.assert_called_once()
                recheck.assert_called_once()
                self.assertEqual(events, ['open', 'close'])
                self.assertEqual(memory.reads.count((memory.counter, 8)), 6)
                self.assertEqual(outcome['status'], 'recorded')
                self.assertNotIn('renderer', outcome)
                report = accounting.summarize(outcome)
                self.assertEqual(report['sample_count'], 3)
                self.assertEqual(report['elapsed_ns'], 50_000_000)
                self.assertEqual(report['accounting_uint64_range'], [0, 2])

    def test_series_retains_reads_on_root_change_timeout_interrupt_and_final_guard_failure(self):
        for failure in ('root', 'deadline', 'interrupt', 'module'):
            with self.subTest(failure=failure):
                memory = Memory('horizon', bytes(8))
                now = 0
                closed = []

                @contextmanager
                def opened(*_):
                    try:
                        yield memory, identity(memory.profile)
                    finally:
                        closed.append(True)

                def delay(_):
                    nonlocal now
                    now += 2_000_000_000 if failure == 'deadline' else 25_000_000
                    if failure == 'root':
                        memory.pointers[memory.root] = RENDERER + 8
                        memory.pointers[RENDERER + 8] = memory.table
                    if failure == 'interrupt':
                        raise KeyboardInterrupt()

                with (patch.object(accounting, 'open_selected_process', side_effect=opened),
                      patch.object(accounting, 'recheck_identity', side_effect=ValueError('Changed module')) as recheck):
                    result = accounting.capture_series(memory.profile, memory.own, PID, CREATION,
                                 accounting.series_limits(3, 25), clock=lambda: now, sleep=delay)
                self.assertEqual(recheck.call_count, 1 if failure == 'module' else 0)
                self.assertEqual(closed, [True])
                statuses = dict(root='refused', deadline='timed-out', interrupt='interrupted', module='refused')
                self.assertEqual(result['status'], statuses[failure])
                self.assertEqual(len(result['samples']), 3 if failure == 'module' else 1)
                self.assertIsNone(result['identity_after'])
                with self.assertRaisesRegex(ValueError, 'complete renderer accounting series'):
                    accounting.summarize(result)

    def test_series_audit_rejects_timestamps_raw_width_and_status_drift(self):
        profile = select_profile('daybreak1', 'core-lifecycle')
        original = series_receipt(profile)
        report = accounting.summarize(original)
        self.assertEqual(report['accounting_uint64_range'], [0, 2**64 - 1])
        self.assertEqual(report['accounting_uint64_endpoints'], [0, 2**64 - 1])
        for edits in (
            dict(completed_utc='2000-01-01T00:00:00+00:00'),
            dict(status='interrupted'), dict(limits=original['limits'] | {'maximum_elapsed_ms': 800}),
            dict(samples=original['samples'][:2]),
            dict(samples=[original['samples'][0], original['samples'][1] | {'began_ns': 0}, original['samples'][2]]),
            dict(samples=[*original['samples'][:2], original['samples'][2] | {'accounting_le_hex': '0'*18}]),
        ):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                accounting.summarize(original | edits)

    def test_partial_series_cli_saves_its_receipt_and_returns_failure(self):
        profile = select_profile('sky2', 'core-lifecycle')
        partial = series_receipt(profile)
        partial.update(status='timed-out', identity_after=None, samples=partial['samples'][:1],
                       error=dict(type='TimeoutError', message='renderer accounting series exceeded its deadline'))
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'partial.json'
            argv = ['renderer', 'record', '--game', 'sky2', '--pid', str(PID), '--creation-filetime', str(CREATION),
                    '--samples', '3', '--interval-ms', '25', '--output', str(target)]
            with (patch.object(sys, 'argv', argv), patch.object(sys, 'platform', 'win32'),
                  patch.object(accounting, 'capture_series', return_value=partial) as live,
                  redirect_stdout(io.StringIO()) as stdout):
                self.assertEqual(accounting.main(), 1)
            live.assert_called_once()
            self.assertEqual(json.loads(stdout.getvalue())['sample_count'], 1)
            self.assertEqual(json.loads(target.read_bytes()), partial)


if __name__ == '__main__':
    unittest.main()
