"""Verify Release candidate phase ordering and refusal paths without launching games."""
import json
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from run_isolated_acceptance import BINARIES, command, live_selection, run
from run_sky2_integration import digest
from isolated_acceptance_report import report
from audio_session_observation import PROBE


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source=self.root/'source'
        self.source.mkdir()
        self.build=self.root/'build'
        self.build.mkdir()
        self.output=self.root/'receipt'
        (self.source/'CMakeLists.txt').write_text('project(FDKss)\n',encoding='utf8')
        self.cache = self.build/'CMakeCache.txt'
        self.cache.write_text(f'CMAKE_PROJECT_NAME:STATIC=FDKss\nCMAKE_BUILD_TYPE:STRING=Release\n'
                              f'CMAKE_HOME_DIRECTORY:INTERNAL={self.source.as_posix()}\n'
                              f'CMAKE_COMMAND:INTERNAL={Path(sys.executable).as_posix()}\n'
                              f'CMAKE_CTEST_COMMAND:INTERNAL={Path(sys.executable).as_posix()}\n',encoding='utf8')
        self.calls=[]

    def record(self, args, source, environment, output, name, timeout, *, fail_at=None):
        self.assertEqual(source,self.source)
        self.assertGreater(timeout,0)
        self.calls.append((name,environment.get('FDKSS_PRIVATE_EVIDENCE'),args))
        return dict(name=name,status='failed' if name==fail_at else 'passed')

    def test_offline_commands_are_sequential_and_private_sweep_is_opt_in(self):
        with patch('run_isolated_acceptance.command',side_effect=self.record):
            receipt=run(self.build,self.output,private_tests=True)
        self.assertEqual(receipt['status'],'passed')
        self.assertEqual(receipt['mode'],'offline')
        self.assertIsNone(receipt['active_step'])
        self.assertEqual([(name,env) for name,env,_ in self.calls],
                         [('build',None),('ctest-public',None),('ctest-private','1')])
        self.assertIn('--no-tests=error',self.calls[1][2])
        self.assertEqual(json.loads((self.output/'acceptance.json').read_bytes()),receipt)

    def test_build_or_regression_failure_short_circuits_the_requested_live_stage(self):
        for name in ('build','ctest-public','ctest-private'):
            with self.subTest(name=name):
                output=self.root/('failed-'+name)
                live=dict(game='sky2',window_state='minimized',actor_methods=True)
                with patch('run_isolated_acceptance.command',side_effect=lambda *args:self.record(*args,fail_at=name)):
                    receipt=run(self.build,output,live=live,private_tests=True)
                self.assertEqual(receipt['status'],'failed')
                self.assertEqual(receipt['active_step'],name)
                self.assertEqual(receipt['steps'][-1]['name'],name)
                self.assertFalse((output/'live').exists())
                self.assertFalse((output/'candidate').exists())

    def test_stage_contents_must_match_completed_release_artifacts(self):
        for name in BINARIES:
            (self.build/name).write_bytes(name.encode('ascii'))

        def alter_staged(*args):
            row=self.record(*args)
            if row['name']=='stage-candidate':
                target=self.output/'candidate/bin'
                target.mkdir(parents=True)
                for name in BINARIES:
                    (target/name).write_bytes(b'mismatched')
            return row

        live=dict(game='sky2',window_state='minimized',actor_methods=False)
        with patch('run_isolated_acceptance.command',side_effect=alter_staged):
            receipt=run(self.build,self.output,live=live)
        self.assertEqual(receipt['active_step'],'stage-candidate')
        self.assertEqual(receipt['status'],'failed')
        self.assertIn('differ',receipt['steps'][-1]['error'])
        self.assertNotIn('candidate',receipt)
        self.assertFalse((self.output/'live').exists())

    def test_authored_checker_refusal_stops_before_game_process_creation(self):
        from isolated_script_authoring import INPUT, INSTRUMENT, OUTPUT, PREFLIGHT_DIR, prepare

        for name in (*BINARIES,INSTRUMENT):
            (self.build/name).write_bytes(name.encode('ascii'))
        source,_,code = prepare()

        def stage(args,cwd,environment,output,name,timeout):
            row = self.record(args,cwd,environment,output,name,timeout)
            log = output/(name+'.log')
            log.write_text('100% tests passed, 0 tests failed out of 1\n' if name=='ctest-public' else 'finished\n',
                           encoding='utf8')
            if name=='stage-candidate':
                target = output/'candidate'
                (target/'bin').mkdir(parents=True)
                (target/'examples/scripts').mkdir(parents=True)
                (target/'examples/scripts'/INPUT).write_bytes(source.read_bytes())
                for binary in (*BINARIES,INSTRUMENT):
                    (target/'bin'/binary).write_bytes((self.build/binary).read_bytes())
            return dict(row,log=log.name,log_sha256=digest(log),exit_code=0)

        def refusal(args,**options):
            self.assertEqual(Path(args[0]).name,INSTRUMENT)
            self.assertEqual(args[-2:],['0','--check-job'])
            self.assertEqual(Path(args[1]).read_bytes(),code)
            self.assertLessEqual(options['timeout'],5)
            return subprocess.CompletedProcess(args,1,b'',b'unsupported instruction')

        live = dict(game='sky2',window_state='minimized',actor_methods=False,authored_script=True)
        with (patch('run_isolated_acceptance.command',side_effect=stage),
              patch('isolated_script_authoring.subprocess.run',side_effect=refusal),
              patch('run_isolated_game_test.run') as game):
            receipt = run(self.build,self.output,live=live)
        game.assert_not_called()
        self.assertEqual(receipt['version'],3)
        self.assertEqual(receipt['active_step'],'stage-candidate')
        self.assertIn('unsupported instruction',receipt['steps'][-1]['error'])
        self.assertFalse((self.output/'live').exists())
        self.assertTrue((self.output/'candidate'/PREFLIGHT_DIR/OUTPUT).is_file())
        self.assertNotIn('candidate',receipt)
        self.assertEqual(report(self.output/'acceptance.json')['status'],'failed')

    def test_named_field_history_requires_explicit_compatible_startup_selection(self):
        from run_isolated_game_test import plan

        desktop = SimpleNamespace(saved_games=lambda:self.root/'saves',local_app_data=lambda:self.root/'local')
        with (patch.dict(sys.modules,game_test_desktop=desktop),patch('sys.platform','win32'),
              patch('run_isolated_acceptance.read_contract'),patch('run_isolated_acceptance.digest') as sha):
            for game in ('daybreak1','daybreak2','horizon'):
                cfg = plan(game,None)
                exe = self.build/cfg['executable']
                exe.touch()
                sha.return_value = cfg['executable_sha256']
                def select(state=None,**opts):
                    return live_selection(game,state,exe,self.build,self.build,False,self.output,
                                          audio_sessions=True,read_only_station=True,**opts)
                with self.subTest(game=game):
                    default = select()
                    self.assertFalse(default['scene_history'])
                    self.assertEqual(default['external_only'],game!='daybreak2')
                    choice = select(scene_history=True)
                    self.assertTrue(choice['scene_history'])
                    self.assertFalse(choice['external_only'])
                    self.assertEqual(choice['window_state'],'unminimized')
                    for other in (dict(state='minimized'),dict(external_only=True),dict(class_observer=True)):
                        with self.assertRaises(ValueError):
                            select(scene_history=True,**other)

    def test_live_arguments_and_wrong_cmake_project_refuse_before_build(self):
        with self.assertRaisesRegex(ValueError,'requires'):
            live_selection('sky2','minimized',None,None,None,False,self.output)
        with self.assertRaisesRegex(ValueError,'No protected'):
            live_selection('kyoto','minimized',self.build,self.build,self.build,False,self.output)
        with self.assertRaisesRegex(ValueError,'External-only'):
            live_selection('horizon','unminimized',self.build,self.build,self.build,True,self.output,
                           audio_sessions=True,read_only_station=True)
        with self.assertRaisesRegex(ValueError,'Live acceptance requires'):
            live_selection(None,'minimized',None,None,None,False,self.output,audio_sessions=True)
        with self.assertRaisesRegex(ValueError,'requires --game'):
            live_selection(None,'minimized',None,None,None,False,self.output,authored_script=True)
        with self.assertRaisesRegex(ValueError,'requires --game'):
            live_selection(None,'minimized',None,None,None,False,self.output,read_only_station=True)
        with self.assertRaisesRegex(ValueError,'requires --game'):
            live_selection(None,None,None,None,None,False,self.output,external_only=True)
        with self.assertRaisesRegex(ValueError,'combined Actor native profile'):
            live_selection('horizon',None,self.build,self.build,self.build,False,self.output,
                           audio_sessions=True,read_only_station=True,external_only=True,class_observer=True)
        with self.assertRaisesRegex(ValueError,'unminimized Actor details route'):
            live_selection('daybreak1','minimized',self.build,self.build,self.build,False,self.output,
                           audio_sessions=True,read_only_station=True,class_observer=True)
        with self.assertRaisesRegex(ValueError,'Scene history acceptance'):
            live_selection('ysxpn','minimized',self.build,self.build,self.build,False,self.output,
                           audio_sessions=True,read_only_station=True,scene_history=True)
        with self.assertRaisesRegex(ValueError,'sole native check'):
            live_selection('ysxpn',None,self.build,self.build,self.build,False,self.output,
                           audio_sessions=True,read_only_station=True,scene_history=True,class_observer=True)
        with self.assertRaisesRegex(ValueError,'Startup audio requires'):
            live_selection('ysxpn',None,self.build,self.build,self.build,False,self.output,startup_audio=True)
        with self.assertRaisesRegex(ValueError,'Conditional time-scale acceptance'):
            live_selection('sky2',None,self.build,self.build,self.build,False,self.output,
                           external_only=True,time_scale=True)
        with self.assertRaisesRegex(ValueError,'Conditional time-scale acceptance'):
            live_selection('ysxpn',None,self.build,self.build,self.build,False,self.output,time_scale=True)
        with self.assertRaisesRegex(ValueError,'Placement acceptance'):
            live_selection('sky1',None,self.build,self.build,self.build,False,self.output,placement=True)
        with self.assertRaisesRegex(ValueError,'Placement acceptance'):
            live_selection('sky2',None,self.build,self.build,self.build,False,self.output,external_only=True,placement=True)
        with self.assertRaisesRegex(ValueError,'CP edit acceptance'):
            live_selection('sky1',None,self.build,self.build,self.build,False,self.output,resource_edit=True)
        with self.assertRaisesRegex(ValueError,'CP edit acceptance'):
            live_selection('sky2',None,self.build,self.build,self.build,False,self.output,external_only=True,resource_edit=True)
        with self.assertRaisesRegex(ValueError,'requires --game'):
            live_selection(None,None,None,None,None,False,self.output,time_scale=True)
        with self.assertRaisesRegex(ValueError,'unminimized Actor details route'):
            live_selection('ysxpn','minimized',self.build,self.build,self.build,False,self.output,
                           audio_sessions=True,read_only_station=True)
        self.cache.write_text('CMAKE_PROJECT_NAME:STATIC=Unrelated\n',encoding='utf8')
        with self.assertRaisesRegex(ValueError,'FDKss Release'):
            run(self.build,self.output)
        self.assertFalse(self.output.exists())

    def test_requested_audio_stage_must_match_the_compiled_probe(self):
        for name in (*BINARIES,PROBE):
            (self.build/name).write_bytes(name.encode('ascii'))

        def bad_probe(*args):
            row=self.record(*args)
            if row['name']=='stage-candidate':
                stage=self.output/'candidate'
                (stage/'bin').mkdir(parents=True)
                (stage/'tools').mkdir()
                for name in BINARIES:
                    (stage/'bin'/name).write_bytes((self.build/name).read_bytes())
                (stage/'tools'/PROBE).write_bytes(b'wrong audio executable')
            return row

        selected=dict(game='sky2',window_state='minimized',actor_methods=True,audio_sessions=True)
        with patch('run_isolated_acceptance.command',side_effect=bad_probe):
            receipt=run(self.build,self.output,live=selected)
        self.assertEqual(receipt['status'],'failed')
        self.assertEqual(receipt['active_step'],'stage-candidate')
        self.assertTrue(receipt['selection']['audio_sessions'])
        self.assertNotIn('candidate',receipt)
        self.assertFalse((self.output/'live').exists())

    def test_external_acceptance_records_no_native_stage_and_detects_conflicting_evidence(self):
        for name in (*BINARIES,PROBE):
            (self.build/name).write_bytes(name.encode('ascii'))

        def stage(args,source,environment,output,name,timeout):
            row=self.record(args,source,environment,output,name,timeout)
            if name=='stage-candidate':
                stage_dir=output/'candidate'
                (stage_dir/'bin').mkdir(parents=True)
                (stage_dir/'tools').mkdir()
                for product in (*BINARIES,PROBE):
                    folder='tools' if product==PROBE else 'bin'
                    (stage_dir/folder/product).write_bytes((self.build/product).read_bytes())
            log=output/(name+'.log')
            text='100% tests passed, 0 tests failed out of 1\n' if name=='ctest-public' else 'finished\n'
            log.write_text(text,encoding='utf8')
            return dict(row,log=log.name,log_sha256=digest(log),exit_code=0)

        def trial(game,window,exe,fixture,contract,output,*,native_bin,native_sha256,audio_probe,**flags):
            self.assertIsNone(native_bin)
            self.assertIsNone(native_sha256)
            self.assertTrue(flags['read_only_station'])
            self.assertTrue(flags['clock_only'])
            output.mkdir()
            value=dict(format='fdkss.isolated-game-test',version=2,status='failed',game=game,window_state=window,
                       error=dict(type='ValueError',message='no clock progress'),cleanup={},read_only_station=True,
                       audio_probe_sha256=digest(audio_probe),clock_only=True)
            (output/'result.json').write_text(json.dumps(value),encoding='utf8')
            return value

        selection=dict(game='horizon',window_state='unminimized',actor_methods=False,external_only=True,
                       executable=self.build,fixture=self.build,contract=self.build,audio_sessions=True,read_only_station=True,
                       clock_only=True)
        with patch('run_isolated_acceptance.command',side_effect=stage), patch('run_isolated_game_test.run',side_effect=trial):
            value=run(self.build,self.output,live=selection)
        path=self.output/'acceptance.json'
        self.assertTrue(report(path)['steps'][-1]['external_only'])
        self.assertTrue(report(path)['steps'][-1]['clock_only'])
        child=self.output/'live/result.json'
        raw=json.loads(child.read_bytes())
        raw['native_stage_sha256']=value['candidate']['binaries']['fdkss.dll']
        child.write_text(json.dumps(raw),encoding='utf8')
        value['steps'][-1]['receipt_sha256']=digest(child)
        path.write_text(json.dumps(value),encoding='utf8')
        with self.assertRaisesRegex(ValueError,'candidate or operation differs'):
            report(path)

    def test_command_failure_preserves_the_actual_log_and_exit_code(self):
        self.output.mkdir()
        row=command([sys.executable,'-c',"print('fixture failure'); raise SystemExit(7)"],
                    self.source,None,self.output,'fixture',3)
        self.assertEqual(row['status'],'failed')
        self.assertEqual(row['exit_code'],7)
        path=self.output/row['log']
        self.assertEqual(row['log_sha256'],digest(path))
        self.assertIn('fixture failure',path.read_text(encoding='utf8'))

    def test_saved_replay_preserves_completed_failed_and_incomplete_prefixes(self):
        self.output.mkdir()
        path=self.output/'acceptance.json'
        now='2026-11-21T00:00:00+00:00'
        logs = {'build':'Finished Release build\n','ctest-public':'100% tests passed, 0 tests failed out of 21\n'}
        steps = []
        for name,text in logs.items():
            log=self.output/(name+'.log')
            log.write_text(text,encoding='utf8')
            steps.append(dict(name=name,status='passed',log=log.name,log_sha256=digest(log),exit_code=0))
        value=dict(format='fdkss.isolated-acceptance',version=2,status='passed',mode='offline',
                   source=str(self.root/'removed-source'),build=str(self.root/'removed-build'),configuration='Release',
                   started_utc=now,completed_utc=now,active_step=None,steps=steps,private_ctest=False)

        def save(record):
            path.write_text(json.dumps(record),encoding='utf8')
            return report(path)

        self.assertEqual(save(value)['steps'][1]['tests_passed'],21)
        legacy=deepcopy(value)
        del legacy['private_ctest']
        legacy['version']=1
        self.assertIsNone(save(legacy)['private_ctest_requested'])
        partial=deepcopy(value)
        del partial['completed_utc']
        partial.update(status='running',active_step='ctest-public',steps=steps[:1])
        self.assertEqual(save(partial)['status'],'incomplete')
        failed=deepcopy(value)
        failed.update(status='failed',active_step='ctest-public',error=dict(type='ValueError',message='test failed'))
        failed['steps'][1].update(status='failed',exit_code=1)
        self.assertEqual(save(failed)['status'],'failed')

        reordered=deepcopy(value)
        reordered['steps'].reverse()
        with self.assertRaisesRegex(ValueError,'phase order'):
            save(reordered)
        missing_private=deepcopy(value)
        missing_private['private_ctest']=True
        with self.assertRaisesRegex(ValueError,'unfinished phase'):
            save(missing_private)
        log=self.output/'ctest-public.log'
        log.write_text('0% tests passed, 1 tests failed out of 1\n',encoding='utf8')
        with self.assertRaisesRegex(ValueError,'saved hash'):
            save(value)
        value['steps'][1]['log_sha256']=digest(log)
        with self.assertRaisesRegex(ValueError,'failed or missing tests'):
            save(value)


if __name__=='__main__':
    unittest.main()
