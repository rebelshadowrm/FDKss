"""Console protocol tests with synthetic messages. No game or live console required."""
import contextlib
import ctypes as C
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
PHASES = ('request write', 'reply read', 'acknowledgment write')


def load_client(*, native=False):
    spec = importlib.util.spec_from_file_location('console_client', TOOLS / 'console.py')
    module = importlib.util.module_from_spec(spec)
    kernel = contextlib.nullcontext() if native else patch.object(C, 'WinDLL', create=True, return_value=Mock())
    with kernel:
        spec.loader.exec_module(module)
    return module


def win_error(code, text='test error'):
    error = OSError(f'[WinError {code}] {text}')
    error.winerror = code
    return error


class ScriptedPipe:
    """Issue at most one request, reply and acknowledgment with distinct events."""
    def __init__(self, client, stall=None, result=0, *, race=False, immediate=False):
        self.client = client
        self.stall = stall
        self.result = result
        self.race = race
        self.immediate = immediate
        self.error = 0
        self.wait_code = 5
        self.trace = []
        self.ops = []
        self.sizes = []
        self.events = iter((71, 72, 73))
        self.short = None
        self.reply = b'OK\nvalue'
        self.timeout = 137
        client.wait_pipe.return_value = True
        client.open_pipe.return_value = 41
        client.set_mode.return_value = True
        client.create_event.side_effect = lambda *_: next(self.events)
        client.write.side_effect = self.issue_write
        client.read.side_effect = self.issue_read
        client.wait_event.side_effect = self.wait
        client.cancel.side_effect = self.cancel
        client.get_result.side_effect = self.finish
        client.close.side_effect = lambda handle: self.trace.append(('close', handle))

    def issue(self, pipe, operation, name, size):
        i = len(self.ops)
        if pipe != 41 or PHASES[i] != name or operation._obj.event != 71 + i:
            raise AssertionError('Wrong pipe, sequence or event')
        self.ops.append(operation._obj)
        self.trace.append(('start', name))
        self.sizes.append(size - int(self.short == i))
        self.error = 997  # ERROR_IO_PENDING
        return self.immediate

    def issue_write(self, pipe, buf, length, count, operation):
        name = 'request write' if not self.ops else 'acknowledgment write'
        if buf.raw[:length] != (b'Mod\nreturn 1' if not self.ops else b'\x01'):
            raise AssertionError('Unexpected request or acknowledgment')
        return self.issue(pipe, operation, name, length)

    def issue_read(self, pipe, buf, length, count, operation):
        buf.raw = self.reply
        return self.issue(pipe, operation, 'reply read', len(self.reply))

    def wait(self, event, timeout):
        if event != self.ops[-1].event or timeout != self.timeout:
            raise AssertionError('Wrong wait event or deadline')
        self.trace.append(('wait', event))
        self.error = self.wait_code
        return self.result if len(self.ops) - 1 == self.stall else 0

    def cancel(self, pipe, operation):
        if pipe != 41 or operation._obj is not self.ops[-1]:
            raise AssertionError('Wrong operation canceled')
        self.trace.append(('cancel', operation._obj.event))
        self.error = 1168  # ERROR_NOT_FOUND if completion won the race
        return not self.race

    def finish(self, pipe, operation, count, drain):
        if pipe != 41 or operation._obj is not self.ops[-1]:
            raise AssertionError('Wrong operation drained')
        self.trace.append(('drain' if drain else 'finish', operation._obj.event))
        count._obj.value = self.sizes[-1]
        self.error = 995  # Do not report the drain's ERROR_OPERATION_ABORTED.
        return not drain or self.race

    def call(self):
        return self.client.execute(42, 'Mod', 'return 1', self.timeout)


class ConsoleTests(unittest.TestCase):
    def pipe(self, *args, **kwargs):
        client = load_client()
        pipe = ScriptedPipe(client, *args, **kwargs)
        self.enterContext(patch.object(C, 'get_last_error', create=True, side_effect=lambda: pipe.error))
        if not hasattr(C, 'WinError'):
            self.enterContext(patch.object(C, 'WinError', create=True, side_effect=win_error))
        return pipe

    def test_success_pending_and_immediate(self):
        for immediate in (False, True):
            with self.subTest(immediate=immediate):
                pipe = self.pipe(immediate=immediate)
                self.assertEqual(pipe.call(), 'value')
                self.assertEqual(pipe.client.wait_event.call_count, 0 if immediate else 3)
                self.assertEqual([v for event, v in pipe.trace if event == 'close'], [71, 72, 73, 41])
                self.assertEqual([v for event, v in pipe.trace if event == 'finish'], [71, 72, 73])
                pipe.client.cancel.assert_not_called()

    def test_transfer_wait_failure_is_not_timeout(self):
        for index, phase in enumerate(PHASES):
            for result in (258, 0xffffffff, 0x80):
                for race in (False, True):
                    with self.subTest(phase=phase, result=result, race=race):
                        pipe = self.pipe(index, result, race=race)
                        with self.assertRaises(OSError) as caught:
                            pipe.call()
                        error = caught.exception
                        self.assertEqual(isinstance(error, TimeoutError), result == 258)
                        self.assertEqual((error.phase, error.wait_result, error.timeout_ms), (phase, result, 137))
                        self.assertIn(phase, str(error))
                        self.assertIn('Check game state before retrying.', str(error))
                        self.assertNotIn('return 1', str(error))
                        if result == 258:
                            self.assertEqual(str(error), f'FDKss console timed out during {phase}. Check game state before retrying.')
                        elif result == 0xffffffff:
                            self.assertEqual(error.winerror, 5)
                            self.assertIn('wait failed', str(error))
                        else:
                            self.assertIn('0x80', str(error))
                        self.assertEqual(len(pipe.ops), index + 1)
                        self.assertEqual(pipe.client.cancel.call_count, 1)
                        self.assertEqual(pipe.client.get_result.call_count, index + 1)
                        handle = 71 + index
                        self.assertEqual(pipe.trace[-5:], [('wait', handle), ('cancel', handle),
                                                           ('drain', handle), ('close', handle), ('close', 41)])

    def test_failed_wait_preserves_timeout_like_windows_codes(self):
        for code in (0, 121, 258, 10060, -1):
            with self.subTest(code=code):
                pipe = self.pipe(1, 0xffffffff)
                pipe.wait_code = code
                with self.assertRaises(OSError) as caught:
                    pipe.call()
                error = caught.exception
                self.assertNotIsInstance(error, TimeoutError)
                self.assertEqual(error.winerror, code & 0xffffffff)
                self.assertIn(f'[WinError {code & 0xffffffff}]', str(error))
                self.assertEqual((error.wait_result, error.phase), (0xffffffff, 'reply read'))
                self.assertEqual(len(pipe.ops), 2)

    def test_short_writes_are_not_success(self):
        for index, reason in ((0, 'incomplete console request'), (2, 'Incomplete console acknowledgment')):
            with self.subTest(index=index):
                pipe = self.pipe()
                pipe.short = index
                with self.assertRaisesRegex(OSError, reason):
                    pipe.call()
                self.assertEqual(len(pipe.ops), index + 1)
                self.assertEqual(pipe.trace[-1], ('close', 41))

    def test_io_errors_do_not_become_wait_failures(self):
        for during in ('issue', 'completion'):
            with self.subTest(during=during):
                pipe = self.pipe()
                pipe.error = 109  # ERROR_BROKEN_PIPE
                if during == 'issue':
                    pipe.client.write.side_effect = None
                    pipe.client.write.return_value = False
                else:
                    def broken(*args):
                        pipe.error = 109
                        return False

                    pipe.client.get_result.side_effect = broken
                with self.assertRaises(OSError) as failed:
                    pipe.call()
                self.assertEqual(failed.exception.winerror, 109)
                self.assertFalse(hasattr(failed.exception, 'wait_result'))
                pipe.client.cancel.assert_not_called()
                pipe.client.read.assert_not_called()
                self.assertEqual(pipe.trace[-2:], [('close', 71), ('close', 41)])

    def test_connection_error_does_not_attempt_transfer(self):
        pipe = self.pipe()
        pipe.client.wait_pipe.return_value = False
        pipe.error = 121
        with self.assertRaises(OSError) as failed:
            pipe.call()
        self.assertEqual(failed.exception.winerror, 121)
        self.assertFalse(hasattr(failed.exception, 'phase'))
        pipe.client.open_pipe.assert_not_called()
        self.assertFalse(pipe.trace)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows overlapped pipe required')
    def test_request_reply_and_acknowledgment_on_a_local_pipe(self):
        from multiprocessing import Pipe
        from multiprocessing.reduction import duplicate

        client = load_client(native=True)
        local, peer = Pipe()
        with local, peer:
            # Supply only the connection. Use the real message mode, transfers
            # and handle cleanup. The peer never interprets the source.
            peer.send_bytes(b'OK\nvalue')
            with (patch.object(client, 'wait_pipe', return_value=True),
                  patch.object(client, 'open_pipe', side_effect=lambda *_: duplicate(local.fileno()))):
                self.assertEqual(client.execute(42, 'Fixture', 'return 1', 1000), 'value')
            for expected in (b'Fixture\nreturn 1', b'\x01'):
                self.assertTrue(peer.poll(2))
                self.assertEqual(peer.recv_bytes(), expected)
            self.assertFalse(peer.poll())

    @unittest.skipUnless(sys.platform == 'win32', 'Windows overlapped pipe required')
    def test_pending_read_is_drained_on_a_local_pipe(self):
        from multiprocessing import Pipe

        client = load_client(native=True)

        def fail_wait(event, timeout):
            C.set_last_error(5)
            return 0xffffffff

        # The peer deliberately sends nothing until after the client cancels.
        # In the second case only the wait is simulated. The read, cancellation,
        # drain and subsequent message still go through Windows.
        for failed in (False, True):
            with self.subTest(failed=failed):
                reader, writer = Pipe()
                wait = patch.object(client, 'wait_event', fail_wait) if failed else contextlib.nullcontext()
                with reader, writer:
                    buf = C.create_string_buffer(64)
                    with wait, self.assertRaises(OSError) as caught:
                        client.transfer(reader.fileno(), client.read, buf, len(buf), 25, 'reply read')
                    error = caught.exception
                    self.assertEqual(error.phase, 'reply read')
                    if failed:
                        self.assertNotIsInstance(error, TimeoutError)
                        self.assertEqual((error.wait_result, error.winerror), (0xffffffff, 5))
                    else:
                        self.assertIsInstance(error, TimeoutError)
                        self.assertEqual(error.wait_result, 258)
                    writer.send_bytes(b'after')
                    self.assertTrue(reader.poll(2))
                    self.assertEqual(reader.recv_bytes(), b'after')

    def test_console_command_errors_stay_distinct(self):
        pipe = self.pipe()
        pipe.reply = b'ERROR\nrefused'
        with self.assertRaisesRegex(RuntimeError, '^refused$'):
            pipe.call()
        self.assertEqual(len(pipe.ops), 3)
        self.assertEqual(pipe.trace[-1], ('close', 41))

    @unittest.skipUnless(sys.platform == 'win32', 'Windows inspector required')
    def test_inspector_client_keeps_the_wait_error(self):
        with patch.object(sys, 'path', [str(TOOLS), *sys.path]):
            from inspector import Client

        sky1 = '4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf'
        with patch.object(Client, 'query', side_effect=[sky1, 'nil']):
            inspector = Client(42, 'Mod')
        pipe = self.pipe(2, 0xffffffff, race=True)
        pipe.timeout = 10000
        with patch('inspector.execute', pipe.client.execute), self.assertRaises(OSError) as caught:
            inspector.query('return 1')
        self.assertEqual(caught.exception.phase, 'acknowledgment write')
        self.assertEqual(caught.exception.winerror, 5)
        self.assertEqual(len(pipe.ops), 3)
        self.assertFalse(inspector.transport_lock.locked())

    def test_cli_and_stdio_report_the_failed_phase(self):
        for stdio in (False, True):
            with self.subTest(stdio=stdio):
                pipe = self.pipe(1, 0xffffffff)
                argv = ['console.py', '--stdio'] if stdio else ['console.py', '42', 'Mod', 'return 1', '--timeout', '0.137']
                request = dict(pid=42, mod='Mod', source='return 1', timeout=137)
                output, errors = io.StringIO(), io.StringIO()
                with (patch.object(sys, 'argv', argv), patch.object(sys, 'stdin', io.StringIO(json.dumps(request) + '\n')),
                      contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors)):
                    self.assertEqual(pipe.client.main(), 0 if stdio else 1)
                if stdio:
                    response = json.loads(output.getvalue())
                    self.assertEqual(set(response), {'ok', 'error'})
                    self.assertFalse(response['ok'])
                    self.assertFalse(errors.getvalue())
                    message = response['error']
                else:
                    self.assertFalse(output.getvalue())
                    message = errors.getvalue()
                self.assertIn('wait failed during reply read', message)
                self.assertNotIn('return 1', message)
                self.assertEqual(len(pipe.ops), 2)


if __name__ == '__main__':
    unittest.main()
