"""Exercise Present-counter sampling and receipt guards with synthetic memory."""
from contextlib import nullcontext, redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from renderer_accounting_tests import BASE, CREATION, GAMES, Memory, PID, RENDERER, identity
import inspect_renderer_present as present


class PresentMemory(Memory):
    def __init__(self, game):
        super().__init__(game, bytes(8))
        self.own = present.binding(self.profile)
        self.slot = self.table + self.own['present_slot'] * 8
        self.pointers[self.slot] = BASE + int(self.own['present_rva'], 16)
        self.counter = RENDERER + int(self.own['present_counter_offset'], 16)
        for index, span in enumerate(self.own['originals']):
            start = BASE + int(span['rva'], 16)
            raw = bytes([index + 1]) * span['bytes']
            self.data[start] = raw
            span['sha256'] = hashlib.sha256(raw).hexdigest()
            self.spans.append((start, start + len(raw)))
        self.set_counter(0)

    def set_counter(self, value):
        self.data[self.counter] = value.to_bytes(4, 'little')


def sample(memory, values=(0xfffffffe, 1, 1), *, failure=None):
    now = 0
    pending = iter(values)
    memory.set_counter(next(pending))
    before = identity(memory.profile)

    def wait(_):
        nonlocal now
        if failure == 'interrupt':
            raise KeyboardInterrupt
        if failure == 'root':
            memory.pointers[memory.root] = RENDERER + 8
            memory.pointers[RENDERER + 8] = memory.table
        if failure == 'read':
            del memory.data[memory.counter]
        now += 2_000_000_000 if failure == 'timeout' else 25_000_000
        if failure != 'read':
            memory.set_counter(next(pending))

    read = memory.read

    def read_bytes(at, size):
        if at not in memory.data:
            raise OSError('Interrupted memory read')
        return read(at, size)

    recheck = ValueError('Changed module') if failure == 'module' else None
    with (patch.object(present.renderer, 'open_selected_process', return_value=nullcontext((memory, before))) as opened,
          patch.object(present.renderer, 'recheck_identity', return_value=deepcopy(before), side_effect=recheck),
          patch.object(memory, 'read', side_effect=read_bytes)):
        recorded = present.capture_series(memory.profile, memory.own, PID, CREATION,
                                          present.series_limits(len(values), 25), clock=lambda: now, sleep=wait)
    opened.assert_called_once_with(memory.profile, memory.own, PID, CREATION)
    return recorded


class RendererPresentTests(unittest.TestCase):
    def test_all_eight_profiles_read_and_report_uint32_wrap(self):
        for game in GAMES:
            with self.subTest(game=game):
                memory = PresentMemory(game)
                receipt = sample(memory)
                self.assertEqual(receipt['status'], 'recorded')
                self.assertEqual(memory.reads.count((memory.counter, 4)), 6)
                self.assertEqual(receipt['samples'][0]['present_le_hex'], 'feffffff')
                report = present.summarize(receipt)
                self.assertEqual(report['present_uint32_samples'], [0xfffffffe, 1, 1])
                self.assertEqual(report['present_uint32_deltas'], [3, 0])
                self.assertEqual(report['observed_modulo_advance'], 3)
                self.assertTrue(report['counter_changed'])
                self.assertEqual(report['elapsed_ns'], 50_000_000)
                with self.assertRaisesRegex(ValueError, 'executable identity'):
                    present.binding(memory.profile | {'sha256': '0' * 64})

    def test_bad_slot_and_invalid_root_fail_before_counter(self):
        for field in ('slot', 'root'):
            with self.subTest(field=field):
                memory = PresentMemory('sky1')
                address = memory.slot if field == 'slot' else memory.root
                memory.pointers[address] = 1
                with self.assertRaisesRegex(ValueError, 'slot differs|root or primary'):
                    present.read_counter(memory, memory.own)
                self.assertNotIn((memory.counter, 4), memory.reads)

    def test_present_and_both_horizon_helper_pins_bracket_copy(self):
        for role in ('present', 'present-helper-1', 'present-helper-2'):
            for phase in ('before', 'after'):
                with self.subTest(role=role, phase=phase):
                    memory = PresentMemory('horizon')
                    code = next(span for span in memory.own['originals'] if span['role'] == role)
                    address = BASE + int(code['rva'], 16)
                    raw_read = memory.read

                    def change_code(at, size):
                        if at == memory.counter:
                            memory.data[address] = bytes(code['bytes'])
                        return raw_read(at, size)

                    if phase == 'before':
                        memory.data[address] = bytes(code['bytes'])
                    with patch.object(memory, 'read', side_effect=change_code):
                        with self.assertRaisesRegex(ValueError, f'Original renderer body differs for {role}'):
                            present.read_counter(memory, memory.own)
                    self.assertEqual(memory.reads.count((memory.counter, 4)), 2 if phase == 'after' else 0)

    def test_post_copy_slot_drift_and_unstable_or_short_reads(self):
        for failure in ('slot', 'changed', 'short'):
            with self.subTest(failure=failure):
                memory = PresentMemory('sky2')
                raw_read = memory.read

                def change(at, size):
                    raw = raw_read(at, size)
                    if at == memory.counter:
                        if failure == 'slot':
                            memory.pointers[memory.slot] += 1
                        if failure == 'changed':
                            memory.set_counter(1)
                        if failure == 'short':
                            return raw[:3]
                    return raw

                with patch.object(memory, 'read', side_effect=change):
                    with self.assertRaisesRegex(ValueError, 'slot changed|counter changed'):
                        present.read_counter(memory, memory.own)

    def test_failures_preserve_prefix_without_claiming_success(self):
        expected = dict(timeout='timed-out', interrupt='interrupted', root='refused', module='refused', read='refused')
        for failure, status in expected.items():
            with self.subTest(failure=failure):
                receipt = sample(PresentMemory('horizon'), failure=failure)
                self.assertIsNone(receipt['identity_after'])
                result = present.summarize(receipt)
                self.assertEqual(result['status'], status)
                self.assertEqual(result['sample_count'], 3 if failure == 'module' else 1)
                self.assertNotIn('counter_changed', result)

    def test_flat_counter_and_receipt_tampering(self):
        original = sample(PresentMemory('sky1'), (44, 44, 44))
        self.assertFalse(present.summarize(original)['counter_changed'])
        for change in ('width', 'identity', 'spacing', 'limit', 'length', 'forget-identity'):
            with self.subTest(change=change):
                receipt = deepcopy(original)
                if change == 'width':
                    receipt['samples'][0]['present_le_hex'] += '00'
                if change == 'identity':
                    receipt['identity_after']['creation_filetime'] += 1
                if change == 'spacing':
                    receipt['samples'][1]['began_ns'] -= 1
                if change == 'limit':
                    receipt['limits']['maximum_elapsed_ms'] += 1
                if change == 'length':
                    receipt['samples'].pop()
                if change == 'forget-identity':
                    receipt['identity_before'] = None
                with self.assertRaises(ValueError):
                    present.summarize(receipt)

    def test_cli_collision_and_refused_process_produce_distinct_results(self):
        memory = PresentMemory('sky1')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'present.json'
            command = ['inspect_renderer_present.py', 'record', '--game', 'sky1', '--pid', str(PID),
                       '--creation-filetime', str(CREATION), '--output', str(path)]
            with (patch.object(sys, 'argv', command), patch.object(sys, 'platform', 'win32'),
                  patch.object(present.renderer, 'open_selected_process', side_effect=ValueError('Wrong creation time')) as opened,
                  redirect_stdout(io.StringIO())):
                self.assertEqual(present.main(), 1)
                data = path.read_bytes()
                self.assertEqual(present.main(), 2)
                opened.assert_called_once()
                self.assertEqual(path.read_bytes(), data)
            self.assertEqual(json.loads(data)['samples'], [])
            with (patch.object(sys, 'argv', ['inspect_renderer_present.py', 'report', str(path)]),
                  redirect_stdout(io.StringIO()) as stdout):
                self.assertEqual(present.main(), 1)
            self.assertEqual(json.loads(stdout.getvalue())['error']['message'], 'Wrong creation time')


if __name__ == '__main__':
    unittest.main()
