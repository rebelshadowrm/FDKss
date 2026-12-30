"""Synthetic orchestrator tests; never launch or attach to a real game."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import run_sky2_integration as live


class Fake:
    def __init__(self):
        self.child = None
        self.original = None
        self.keys = []
        self.events = []
        self.count = 1
        self.existing = False
        self.detach_fail = False
        self.bad_map = False
        self.change_save = None

    def launch(self):
        self.events.append('launch')
        if self.existing: raise RuntimeError('Existing session')
        self.child = SimpleNamespace(pid=123, poll=lambda: None)
        return 123

    def bind(self):
        self.original = dict(pid=123, creation_filetime=10)
        return self.original

    def guard(self): return 123
    def focus(self): return 1
    def key(self, vk, ms): self.keys.append((vk, ms))
    def module(self, dll): return dict(path=str(dll), base=1000, size=4096)
    def close(self, timeout): self.events.append('close'); return True

    def independent(self):
        return dict(map_id='mp2000', player_address='0x100', scene_address='0x200', position=[1, 2, 3], atomic=False)

    def command(self, argv, **kw):
        self.events.append(Path(argv[0]).name if 'fdkss_inject.exe' in argv[0] else Path(argv[1]).name)
        if '--detach' in argv and self.detach_fail: raise subprocess.TimeoutExpired(argv, 1)
        if '--verify' in argv:
            Path(argv[3]+'.verified.json').write_text('{"verified":true}')
        if 'console.py' in argv[1]:
            source = argv[4]
            if 'fdk.battle_snapshot()' in source:
                return SimpleNamespace(returncode=0, stderr='', stdout=json.dumps(dict(build_sha256=live.PINNED, available=True, atomic=False, count=0, records=[])))
            self.count += 1
            loaded = len(self.keys) == 5
            if loaded and self.change_save: self.change_save.write_bytes(b'changed by game')
            value = dict(build_sha256=live.PINNED,
                         scene=dict(available=False), player=dict(available=False),
                         updates=dict(count=self.count, thread=10, source='fdk.application.update'))
            if loaded:
                value['scene'] = dict(available=True, map_id='wrong' if self.bad_map else 'mp2000', object=dict(address='0x200'))
                value['player'] = dict(available=True, actor=dict(address='0x100'), position=dict(x=1, y=2, z=3))
            return SimpleNamespace(returncode=0, stderr='', stdout=json.dumps(value))
        return SimpleNamespace(returncode=0, stderr='', stdout='')


class IntegrationTests(unittest.TestCase):
    def test_automation_helpers_are_headless_on_windows(self):
        seen=[]
        def command(argv,**kw):
            seen.append(kw);return SimpleNamespace(returncode=0,stdout='ok',stderr='')
        runner=live.Runner(self.args,self.fake,command)
        with patch.object(live.sys,'platform','win32'),patch.object(live.subprocess,'CREATE_NO_WINDOW',0x08000000,create=True):
            self.assertEqual(runner.run_command(['helper']), 'ok')
        self.assertEqual(seen[-1]['creationflags'],0x08000000)
        with patch.object(live.sys,'platform','linux'):
            self.assertEqual(runner.run_command(['helper']), 'ok')
        self.assertEqual(seen[-1]['creationflags'],0)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.saves = self.root/'savedata'
        (self.saves/'save170').mkdir(parents=True)
        self.save = self.saves/'save170/savedata'
        self.save.write_bytes(b'synthetic save fixture')
        (self.root/'setting.json').write_text('{}')
        (self.root/'state.json').write_text('{}')
        scenario = dict(format='fdkss.sky2-save-scenario', version=1, build_sha256=live.PINNED,
                        save_file='save170/savedata', save_sha256=live.digest(self.save),
                        save_tree_sha256=live.tree_digest(live.inventory(self.saves)),
                        settings_sha256=live.digest(self.root/'setting.json'), map_id='mp2000', position=[1,2,3], title_settle_seconds=20)
        self.scenario = self.root/'scenario.json'
        self.scenario.write_text(json.dumps(scenario))
        self.bin = self.root/'bin'; self.bin.mkdir()
        for name in ('fdkss.dll', 'fdkss_inject.exe'): (self.bin/name).write_bytes(b'synthetic binary identity')
        self.exe = self.root/'sora_2nd.exe'; self.exe.write_bytes(b'synthetic executable')
        self.args = SimpleNamespace(timeout=90, save_root=self.saves, scenario=self.scenario,
                                    executable=self.exe, bin_dir=self.bin, output=self.root/'result',
                                    repo_root=Path(__file__).resolve().parents[1])
        self.fake = Fake()

    def run_fake(self):
        original_digest = live.digest
        with patch.object(live, 'digest', side_effect=lambda p: live.PINNED if Path(p)==self.exe else original_digest(p)), patch.object(live.time, 'sleep'):
            return live.Runner(self.args, self.fake, self.fake.command).run()

    def test_end_to_end_requires_independent_state_and_cleanup(self):
        result = self.run_fake()
        self.assertEqual(result['status'], 'passed')
        self.assertEqual(self.fake.keys, [(83,80),(83,80),(13,80),(13,80),(13,80)])
        self.assertTrue(result['cleanup']['saves_unchanged'])
        self.assertTrue(result['cleanup']['hooks_restored']['verified'])
        self.assertEqual(self.fake.events[-1], 'close')
        self.assertEqual(json.loads((self.args.output/'result.json').read_text())['status'], 'passed')

    def test_initial_read_only_rpc_gaps_recover_without_reinjecting(self):
        original=self.fake.command;gaps=[
            'FDKss console timed out; the update thread may be paused',
            '[WinError 121] The semaphore timeout period has expired.',
            'FDKss console timed out during request write. Check game state before retrying.',
            'FDKss console timed out during reply read. Check game state before retrying.',
            'FDKss console timed out during acknowledgment write. Check game state before retrying.']
        expected=list(gaps)
        observed=[];injections=[]
        def command(argv,**kwargs):
            if Path(argv[0]).name=='fdkss_inject.exe' and not any(flag in argv for flag in ('--detach','--reload','--stop')):injections.append(1)
            if len(argv)>1 and 'console.py' in argv[1] and gaps:
                text=gaps.pop(0);observed.append(text)
                return SimpleNamespace(returncode=1,stdout='',stderr=text)
            return original(argv,**kwargs)
        self.fake.command=command
        result=self.run_fake()
        self.assertEqual(result['status'], 'passed')
        self.assertEqual(observed, expected)
        self.assertEqual(len(injections), 1)
        self.assertEqual([gap['reason'] for gap in result['initial_read_gaps']], expected)
        self.assertEqual(self.fake.keys,[(83,80),(83,80),(13,80),(13,80),(13,80)])
        self.assertTrue(result['cleanup']['hooks_restored']['verified'])

    def test_initial_other_errors_remain_terminal(self):
        original=self.fake.command;queries=[];injections=[]
        def command(argv,**kwargs):
            if Path(argv[0]).name=='fdkss_inject.exe' and not any(flag in argv for flag in ('--detach','--reload','--stop')):injections.append(1)
            if len(argv)>1 and 'console.py' in argv[1]:
                queries.append(1);return SimpleNamespace(returncode=1,stdout='',stderr='Stable build mismatch')
            return original(argv,**kwargs)
        self.fake.command=command
        result=self.run_fake()
        self.assertEqual(result['status'],'failed');self.assertEqual(result['error']['message'],'Stable build mismatch')
        self.assertEqual(len(injections),1);self.assertFalse(self.fake.keys)

    def test_initial_failed_wait_is_terminal(self):
        original = self.fake.command
        failure = '[WinError 5] FDKss console wait failed during reply read. Check game state before retrying.'
        queries = []

        def command(argv, **kwargs):
            if len(argv) > 1 and 'console.py' in argv[1]:
                queries.append(argv)
                return SimpleNamespace(returncode=1, stdout='', stderr=failure)
            return original(argv, **kwargs)

        self.fake.command = command
        result = self.run_fake()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['error']['message'], failure)
        self.assertEqual(len(queries), 1)
        self.assertNotIn('initial_read_gaps', result)
        self.assertFalse(self.fake.keys)
        self.assertTrue(result['cleanup']['hooks_restored']['verified'])

    def test_transfer_timeout_after_initial_read_is_terminal(self):
        original = self.fake.command
        failure = 'FDKss console timed out during reply read. Check game state before retrying.'
        queries = []

        def command(argv, **kwargs):
            if len(argv) > 1 and 'console.py' in argv[1]:
                queries.append(argv)
                if len(queries) == 2:
                    return SimpleNamespace(returncode=1, stdout='', stderr=failure)
            return original(argv, **kwargs)

        self.fake.command = command
        result = self.run_fake()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['error']['message'], failure)
        self.assertEqual(len(queries), 2)
        self.assertNotIn('initial_read_gaps', result)
        self.assertFalse(self.fake.keys)
        self.assertTrue(result['cleanup']['hooks_restored']['verified'])

    def test_existing_session_gets_no_input_injection_or_close(self):
        self.fake.existing = True
        result = self.run_fake()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(self.fake.events, ['launch'])
        self.assertFalse(self.fake.keys)
        self.assertIsNone(result['cleanup']['owned_process_exited'])

    def test_transient_loader_snapshots_are_retried_before_injection(self):
        original = self.fake.bind
        attempts = []
        def binding():
            attempts.append(1)
            if len(attempts) == 1:
                error = OSError('partial module list'); error.winerror = 299; raise error
            if len(attempts) == 2: raise StopIteration()
            return original()
        self.fake.bind = binding
        self.assertEqual(self.run_fake()['status'], 'passed')
        self.assertEqual(len(attempts), 3)

    def test_bad_save_identity_prevents_launch(self):
        self.save.write_bytes(b'changed before run')
        self.assertEqual(self.run_fake()['status'], 'failed')
        self.assertFalse(self.fake.events)

    def test_changed_inventory_prevents_wrong_menu_selection(self):
        (self.saves/'another-save').write_bytes(b'new save')
        self.assertEqual(self.run_fake()['status'], 'failed')
        self.assertFalse(self.fake.events)

    def test_wrong_map_cannot_pass_even_with_successful_cleanup(self):
        self.fake.bad_map = True
        result = self.run_fake()
        self.assertEqual(result['status'], 'failed')
        self.assertTrue(result['cleanup']['owned_process_exited'])
        self.assertEqual(self.fake.events[-1], 'close')

    def test_detach_timeout_is_not_retried_and_cannot_pass(self):
        self.fake.detach_fail = True
        result = self.run_fake()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(self.fake.events.count('fdkss_inject.exe'), 2)  # attach + one detach
        self.assertTrue(result['cleanup']['owned_process_exited'])
        self.assertFalse(result['cleanup'].get('hooks_restored'))

    def test_process_exit_before_restoration_is_not_a_pass(self):
        command = self.fake.command
        def exiting(argv, **kw):
            result = command(argv, **kw)
            if len(argv)>4 and 'fdk.battle_snapshot()' in argv[4]:
                self.fake.child.poll = lambda: 1
            return result
        self.fake.command = exiting
        result = self.run_fake()
        self.assertEqual(result['status'], 'failed')
        self.assertTrue(any('before hook restoration' in e for e in result['cleanup']['errors']))

    def test_changed_save_is_reported_without_repair(self):
        self.fake.change_save = self.save
        result = self.run_fake()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(self.save.read_bytes(), b'changed by game')
        self.assertEqual((self.args.output/'save-backup/save170/savedata').read_bytes(), b'synthetic save fixture')

    def test_output_inside_save_tree_is_refused(self):
        self.args.output = self.saves/'run'
        self.assertEqual(self.run_fake()['status'], 'failed')
        self.assertFalse(self.args.output.exists())

    def test_existing_output_is_never_overwritten(self):
        self.args.output.mkdir(); report=self.args.output/'result.json'; report.write_text('existing')
        self.assertEqual(self.run_fake()['status'], 'failed')
        self.assertEqual(report.read_text(), 'existing')

    @unittest.skipUnless(sys.platform == 'win32', 'Windows process helper')
    def test_failed_module_enumeration_closes_process_handle(self):
        import windows_process as wp
        def path_query(handle, flags, value, length):
            value.value = 'C:/fixture/sora_2nd.exe'
            return True
        with patch.object(wp.kernel, 'OpenProcess', return_value=777), patch.object(wp.kernel, 'QueryFullProcessImageNameW', side_effect=path_query), patch.object(wp.kernel, 'CloseHandle') as close, patch.object(wp.Process, '_modules', side_effect=OSError('partial module snapshot')):
            with self.assertRaises(OSError): wp.Process(123)
            close.assert_called_once_with(777)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows process helper')
    def test_absent_main_image_also_closes_process_handle(self):
        import windows_process as wp
        def path_query(handle, flags, value, length):
            value.value = 'C:/fixture/sora_2nd.exe'
            return True
        with patch.object(wp.kernel, 'OpenProcess', return_value=777), patch.object(wp.kernel, 'QueryFullProcessImageNameW', side_effect=path_query), patch.object(wp.kernel, 'CloseHandle') as close, patch.object(wp.Process, '_modules', return_value=[]):
            with self.assertRaises(StopIteration): wp.Process(123)
            close.assert_called_once_with(777)

    def test_nan_independent_position_cannot_pass(self):
        self.fake.independent = lambda: dict(map_id='mp2000', player_address='0x100',scene_address='0x200',position=[float('nan'),2,3])
        self.assertEqual(self.run_fake()['status'], 'failed')


if __name__ == '__main__': unittest.main()
