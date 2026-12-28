"""Synthetic stop conditions, independent of game files and wall-clock timing."""
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch, sentinel

from checked_emulation import bounded_run


class CheckedEmulationTests(unittest.TestCase):
    def setUp(self):
        modules = {
            'unicorn': SimpleNamespace(UC_QUERY_TIMEOUT=sentinel.timeout),
            'unicorn.x86_const': SimpleNamespace(UC_X86_REG_RIP=sentinel.rip),
        }
        self.enterContext(patch.dict(sys.modules, modules))
        self.uc = Mock(spec=['emu_start', 'query', 'reg_read'])
        self.uc.query.return_value = 0
        self.uc.reg_read.return_value = 0x1020

    def test_normal_return_checks_current_timeout_and_instruction_pointer(self):
        bounded_run(self.uc, 0x1000, 0x1020)
        self.assertEqual(self.uc.mock_calls, [
            call.emu_start(0x1000, 0x1020, timeout=1_000_000, count=400),
            call.query(sentinel.timeout),
            call.reg_read(sentinel.rip),
        ])

    def test_timeout_reports_original_bounds_without_retry(self):
        self.uc.query.return_value = 1
        self.uc.reg_read.return_value = 0x1004
        with self.assertRaisesRegex(AssertionError, 'emulator timeout') as caught:
            bounded_run(self.uc, 0x1000, 0x1020, 35, timeout=100_000)
        self.uc.emu_start.assert_called_once_with(0x1000, 0x1020, timeout=100_000, count=35)
        message = str(caught.exception)
        self.assertIn('at 0x1004, expected 0x1020 from 0x1000', message)
        self.assertIn('timeout=100000 us, count=35, UC_QUERY_TIMEOUT=1', message)

    def test_timeout_fails_even_if_the_stop_address_matches(self):
        self.uc.query.return_value = 1
        with self.assertRaisesRegex(AssertionError, 'emulator timeout at 0x1020'):
            bounded_run(self.uc, 0x1000, 0x1020)

    def test_early_stop_does_not_infer_a_timeout(self):
        self.uc.reg_read.return_value = 0x1001
        with self.assertRaisesRegex(AssertionError, 'unexpected stop without timeout') as caught:
            bounded_run(self.uc, 0x1000, 0x1020, count=1)
        self.assertIn('UC_QUERY_TIMEOUT=0', str(caught.exception))
        self.uc.emu_start.assert_called_once_with(0x1000, 0x1020, timeout=1_000_000, count=1)

    def test_emulator_error_propagates_without_reading_a_previous_stop(self):
        error = RuntimeError('synthetic emulator error')
        self.uc.emu_start.side_effect = error
        with self.assertRaises(RuntimeError) as caught:
            bounded_run(self.uc, 0x1000, 0x1020)
        self.assertIs(caught.exception, error)
        self.assertEqual(self.uc.mock_calls, [call.emu_start(0x1000, 0x1020, timeout=1_000_000, count=400)])

    def test_fresh_stop_leaves_result_checks_to_the_caller(self):
        self.uc.query.side_effect = [1, 0]
        self.uc.reg_read.side_effect = [0x1004, 0x1020, 3]

        def check_result():
            bounded_run(self.uc, 0x1000, 0x1020)
            self.assertEqual(self.uc.reg_read(sentinel.result), 4, 'wrong value')

        with self.assertRaisesRegex(AssertionError, 'emulator timeout'):
            check_result()
        self.uc.reg_read.assert_called_once_with(sentinel.rip)
        with self.assertRaisesRegex(AssertionError, 'wrong value'):
            check_result()
        self.assertEqual(self.uc.emu_start.call_count, 2)
        self.uc.reg_read.assert_called_with(sentinel.result)


if __name__ == '__main__':
    unittest.main()
