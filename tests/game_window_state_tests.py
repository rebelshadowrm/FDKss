"""Generated asynchronous window queues; no desktop or game actions."""
import copy
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from game_window_state import Controller, PendingWindowRequest, BackgroundPhaseError, run_background
import framework_window_flags as window_flags
from application_state import ObservationTransition


class Backend:
    def __init__(self):
        self.child=SimpleNamespace(pid=10);self.original=dict(pid=10,creation_filetime=123);self.hwnd=99;self.alive=True
    def guard(self):
        if not self.alive:raise ValueError('Test-owned process exited')
        return self.child.pid
    def window(self):self.guard();return self.hwnd


class Clock:
    def __init__(self):self.now=0.
    def time(self):return self.now
    def sleep(self,seconds):self.now+=seconds


class API:
    def __init__(self, clock):
        self.clock=clock;self.minimized=False;self.foreground=99;self.requests=[];self.delay=.2;self.queued=None;self.accept=True
    def read(self,hwnd):
        if self.queued is not None and self.clock.now>=self.queued[0]:
            self.minimized=self.queued[1];self.foreground=8 if self.minimized else 99;self.queued=None
        return dict(minimized=self.minimized,visible=True,foreground=self.foreground)
    def request(self,hwnd,minimized):
        self.requests.append((hwnd,minimized))
        if self.accept:self.queued=(self.clock.now+self.delay,minimized)
        return self.accept


class FakeMonitor:
    def __init__(self,controller):self.started=False;self.stopped=False
    def start(self):self.started=True
    def stop(self):
        self.stopped=True
        return dict(interval_seconds=.05,samples=3,game_foreground_samples=0,non_minimized_samples=0,no_foreground_samples=0,error=False,joined=True)


def background_fixture():
    backend=Backend();clock=Clock();api=API(clock);controller=Controller(backend,api=api,clock=clock.time,sleep=clock.sleep)
    packets=[]
    for label in ('before-reload','after-reload'):
        packet=run_background(controller,lambda:None,monitor_factory=FakeMonitor);packets.append(dict(label=label,**packet))
    return dict(scenario='core-lifecycle',background_traces=packets),backend.original,[dict(label=p['label']) for p in packets]


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.backend=Backend();self.clock=Clock();self.api=API(self.clock)
        self.controller=Controller(self.backend,api=self.api,clock=self.clock.time,sleep=self.clock.sleep)

    def test_queue_acknowledgment_requires_observed_state_then_restores(self):
        result=self.controller.change(True)
        self.assertEqual(result['status'],'completed');self.assertTrue(result['request_started']);self.assertTrue(result['request_completed'])
        self.assertGreaterEqual(len(result['observations']),2);self.assertFalse(result['observations'][0]['minimized']);self.assertTrue(result['last']['minimized'])
        self.assertTrue(self.controller.background_ready()['ready']);self.assertIsNone(self.controller.pending)
        restored=self.controller.change(False);self.assertEqual(restored['status'],'completed');self.assertFalse(restored['last']['minimized'])
        self.assertEqual(self.api.requests,[(99,True),(99,False)])

    def test_noop_and_not_started_are_not_queued_mutations(self):
        result=self.controller.change(False);self.assertEqual(result['status'],'completed');self.assertFalse(result['request_started']);self.assertEqual(self.api.requests,[])
        self.api.accept=False;result=self.controller.change(True);self.assertEqual(result['status'],'not-started');self.assertFalse(result['request_completed']);self.assertIsNone(self.controller.pending)

    def test_pending_blocks_replay_and_inversion_until_explicit_settle(self):
        self.api.delay=1
        first=self.controller.change(True,timeout=.1);self.assertEqual(first['status'],'pending')
        for target in (True,False):
            with self.assertRaises(PendingWindowRequest):self.controller.change(target)
        with self.assertRaises(PendingWindowRequest):self.controller.background_ready()
        self.assertEqual(len(self.api.requests),1)
        resolved=self.controller.settle(timeout=2);self.assertEqual(resolved['status'],'completed');self.assertEqual(resolved['request_id'],first['request_id'])
        self.assertEqual(first['status'],'pending') # earlier copied evidence is not rewritten
        self.controller.change(False);self.assertEqual(len(self.api.requests),2)

    def test_request_exception_remains_unknown_pending_without_duplicate(self):
        calls=[]
        def broken(hwnd,target):calls.append((hwnd,target));raise OSError('acknowledgment unavailable')
        self.api.request=broken
        with self.assertRaises(OSError):self.controller.change(True)
        self.assertIsNone(self.controller.pending['request_started'])
        with self.assertRaises(PendingWindowRequest):self.controller.change(False)
        self.assertEqual(len(calls),1)
        self.api.minimized=True;self.assertEqual(self.controller.settle()['status'],'completed')

    def test_minimize_completion_is_distinct_from_foreground_readiness(self):
        self.controller.change(True);self.api.foreground=99
        result=self.controller.background_ready(timeout=.1);self.assertFalse(result['ready']);self.assertIsNone(self.controller.pending)
        self.api.foreground=0;self.assertFalse(self.controller.background_ready(timeout=.1)['ready'])
        self.api.foreground=8;self.assertTrue(self.controller.background_ready()['ready']);self.assertEqual(len(self.api.requests),1)

    def test_pid_creation_window_drift_and_exit_refuse(self):
        for mutate in [lambda b:b.original.update(creation_filetime=456),lambda b:setattr(b,'hwnd',101),lambda b:setattr(b,'alive',False)]:
            old_original=copy.deepcopy(self.backend.original);mutate(self.backend)
            with self.assertRaises(ValueError):self.controller.change(True)
            self.assertEqual(self.api.requests,[])
            self.backend.original=old_original;self.backend.hwnd=99;self.backend.alive=True
        for field,value in [('pid',True),('pid',0),('creation_filetime',True),('creation_filetime',0)]:
            backend=Backend()
            if field=='pid':backend.child.pid=value
            else:backend.original[field]=value
            with self.assertRaises(ValueError):Controller(backend,api=self.api)

    def test_bounds_do_not_issue_requests_and_pending_history_is_bounded(self):
        for timeout in (0,6,True,float('nan'),float('inf')):
            with self.assertRaises(ValueError):self.controller.change(True,timeout=timeout)
        with self.assertRaises(ValueError):self.controller.change(1)
        self.assertEqual(self.api.requests,[])
        self.api.delay=999;self.controller.change(True,timeout=.1)
        for _ in range(10):self.controller.settle(timeout=5)
        self.assertEqual(len(self.controller.pending['observations']),128);self.assertGreater(self.controller.pending['omitted_observations'],0)
        self.assertEqual(len(self.api.requests),1)

    def test_background_phase_performs_one_read_and_restores_even_on_timeout(self):
        calls=[]
        def observe():self.assertTrue(self.api.minimized);calls.append(1)
        receipt=run_background(self.controller,observe,monitor_factory=FakeMonitor)
        self.assertEqual(receipt['status'],'passed');self.assertEqual(calls,[1]);self.assertFalse(self.api.minimized)
        def timed_out():calls.append(2);raise TimeoutError('Paused owner')
        with self.assertRaises(BackgroundPhaseError) as failure:run_background(self.controller,timed_out,monitor_factory=FakeMonitor)
        self.assertEqual(calls,[1,2]);self.assertFalse(self.api.minimized);self.assertEqual(failure.exception.receipt['restore']['status'],'completed')
        self.assertEqual(failure.exception.receipt['error_type'],'TimeoutError')

    def test_unresolved_minimize_never_samples_or_issues_restore(self):
        self.api.delay=99
        with self.assertRaises(BackgroundPhaseError) as failure:
            run_background(self.controller,lambda:self.fail('Read before minimize completion'),monitor_factory=FakeMonitor)
        self.assertEqual(self.api.requests,[(99,True)]);self.assertIsNotNone(self.controller.pending)
        self.assertEqual(failure.exception.receipt['settle']['status'],'pending');self.assertNotIn('restore',failure.exception.receipt)

    def test_monitor_failure_and_pending_restore_stay_failed(self):
        class BadMonitor(FakeMonitor):
            def stop(self):v=super().stop();v['game_foreground_samples']=1;return v
        with self.assertRaises(BackgroundPhaseError):run_background(self.controller,lambda:None,monitor_factory=BadMonitor)
        self.assertFalse(self.api.minimized)
        def slow_restore():self.api.delay=99
        with self.assertRaises(BackgroundPhaseError) as failure:run_background(self.controller,slow_restore,monitor_factory=FakeMonitor)
        self.assertEqual(failure.exception.receipt['restore']['status'],'pending');self.assertFalse(self.controller.pending['minimized'])

    def test_saved_window_phase_audit_refuses_missing_restore_or_forged_monitor(self):
        from game_test_report import background_trace_evidence
        value,identity,traces=background_fixture();self.assertEqual(background_trace_evidence(value,identity,traces)['phases'],2)
        mutations=[lambda v:v['background_traces'].pop(),lambda v:v['background_traces'][0]['restore'].update(status='pending'),
            lambda v:v['background_traces'][0]['minimize'].update(request_completed=False),
            lambda v:v['background_traces'][0]['minimize'].update(pid=99),
            lambda v:v['background_traces'][0]['minimize']['last'].update(minimized=False),
            lambda v:v['background_traces'][0]['readiness'].update(ready=False),
            lambda v:v['background_traces'][0]['monitor'].update(joined=False),
            lambda v:v['background_traces'][0]['monitor'].update(game_foreground_samples=1),
            lambda v:v['background_traces'][0]['monitor'].update(samples=True),
            lambda v:v['background_traces'][1]['restore'].update(request_id=1),
            lambda v:v['background_traces'][1]['initial'].update(hwnd=88)]
        for mutate in mutations:
            bad=copy.deepcopy(value);mutate(bad)
            with self.assertRaises((ValueError,KeyError,TypeError)):background_trace_evidence(bad,identity,traces)


class FrameworkWindowFlagsTests(unittest.TestCase):
    def setUp(self):
        self.base = 0x140000000
        self.root = 0x200000000
        self.code = b'\x90\xc3'
        self.own = dict(root=0x1000, table=0x1200, fields={'frame_gate_09': 9, 'frame_gate_0c': 0xc},
                        proofs=[('frame', 0x3000, len(self.code), hashlib.sha256(self.code).hexdigest())])
        self.pointers = {self.base + 0x1000: [self.root], self.root: [self.base + 0x1200]}
        self.bytes = {self.base + 0x3000: [self.code], self.root + 9: [b'\x00'], self.root + 0xc: [b'\xa5']}

    def process(self):
        def take(values):
            return values.pop(0) if len(values) > 1 else values[0]

        return SimpleNamespace(base=self.base, pointer=lambda address: take(self.pointers[address]),
                               read=lambda address, size: take(self.bytes[address]))

    def profiles(self):
        path = Path(__file__).resolve().parents[1] / 'tools/game_test_profiles.json'
        return {row['id']: row for row in json.loads(path.read_bytes())['profiles']}

    def test_offline_window_byte_plans_cover_the_proved_fields_for_all_eight(self):
        profiles = self.profiles()
        self.assertEqual(set(profiles), set(window_flags.EXECUTABLES))
        for game, profile in profiles.items():
            with self.subTest(game=game):
                plan = window_flags.plan(profile)
                expected = {} if game in ('sky1', 'sky2') else {'frame_gate_09': '0x9', 'frame_gate_0c': '0xc'}
                if game in ('sky1', 'sky2', 'kyoto'):
                    expected['wm_size_cache_0b'] = '0xb'
                self.assertEqual(plan['fields'], expected)
                self.assertEqual(plan['executable_sha256'], profile['sha256'])
                roles = {row['role'] for row in plan['originals']}
                self.assertEqual(roles, ({'frame'} if 'frame_gate_09' in expected else set()) |
                                 ({'window_callback'} if 'wm_size_cache_0b' in expected else set()))
        for change in (dict(sha256='0' * 64), dict(executable='kai.exe'), dict(verified_core_adapter=False)):
            with self.assertRaises(ValueError):
                window_flags.plan(dict(profiles['sky1'], **change))

    def test_window_byte_reads_keep_raw_values_and_reject_changed_fields(self):
        self.assertEqual(window_flags.read(self.process(), self.own),
                         dict(values=dict(frame_gate_09=0, frame_gate_0c=165), atomic=False))
        self.bytes[self.root + 9] = [b'\x00', b'\x01']
        with self.assertRaisesRegex(ObservationTransition, 'window bytes or receiver changed'):
            window_flags.read(self.process(), self.own)

    def test_probe_refuses_short_reads_changed_originals_and_unready_layouts(self):
        for sequence in ([b''], [self.code, b'\xcc\xc3']):
            self.bytes[self.base + 0x3000] = sequence
            with self.assertRaisesRegex(ValueError, 'Exact original frame body differs'):
                window_flags.read(self.process(), self.own)
        self.bytes[self.base + 0x3000] = [self.code]
        self.bytes[self.root + 9] = [b'']
        with self.assertRaisesRegex(ValueError, 'Incomplete Framework window-byte read'):
            window_flags.read(self.process(), self.own)
        self.bytes[self.root + 9] = [b'\x00']
        self.pointers[self.root] = [self.base + 0x9999]
        with self.assertRaisesRegex(ValueError, 'root or table differs'):
            window_flags.read(self.process(), self.own)

    def test_reread_detects_changed_framework_root_and_vtable(self):
        for address in (self.base + 0x1000, self.root):
            original = self.pointers[address][0]
            self.pointers[address] = [original, original + 8]
            with self.assertRaisesRegex(ObservationTransition, 'window bytes or receiver changed'):
                window_flags.read(self.process(), self.own)
            self.pointers[address] = [original]

    def test_capture_brackets_the_same_process_and_module_identity(self):
        from contextlib import nullcontext

        profile = self.profiles()['kyoto']
        before = dict(pid=17, creation_filetime=200, path='kyoto_xanadu.exe', sha256=profile['sha256'],
                      image_base=self.base, modules=[])
        observed = dict(values=dict(frame_gate_09=1, frame_gate_0c=0, wm_size_cache_0b=1), atomic=False)
        first = self.process()
        later = copy.deepcopy(before)
        status = SimpleNamespace(opened_process_identity=lambda process, profile: before,
                                 process_identity=lambda pid, profile: later)
        modules = {'game_live_backend': SimpleNamespace(ProfileProcess=lambda pid, profile: nullcontext(first)),
                   'runtime_status': status}
        with patch.dict(sys.modules, modules), patch.object(window_flags, 'read', return_value=observed) as read:
            report = window_flags.capture(17, profile)
            self.assertEqual((report['identity'], report['values'], report['atomic']), (before, observed['values'], False))
            self.assertIs(read.call_args.args[0], first)
            for change in (dict(creation_filetime=201), dict(modules=[{'name': 'fdkss.dll'}])):
                later.update(change)
                with self.assertRaisesRegex(ObservationTransition, 'Process or FDKss module identity changed'):
                    window_flags.capture(17, profile)
                later.clear()
                later.update(before)


if __name__=='__main__':unittest.main()
