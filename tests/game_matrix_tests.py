"""Synthetic matrix policy and supervision; never launch a game."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from run_game_matrix import load_cases,preflight,execute


class MatrixTests(unittest.TestCase):
    def test_sky1_background_preference_is_explicit_and_protected(self):
        option = 'with-sky1-background-updates'
        options = [option,'isolate-saves','with-state-trace','with-background-trace']
        self.write([dict(self.case,game='sky1',options=options)])
        self.assertEqual(load_cases(self.manifest)[0]['options'],options)
        missing = [('sky1',[value for value in options if value!=needed]) for needed in options[1:]]
        for game, requested in [('sky2',options), *missing]:
            self.write([dict(self.case,game=game,options=requested)])
            with self.assertRaisesRegex(ValueError,'Sky1 background updates require isolated saves'):
                load_cases(self.manifest)

    def test_external_startup_trace_selects_all_core_profiles(self):
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            self.write([dict(self.case,game=game,options=['with-external-startup-trace'])])
            self.assertEqual(load_cases(self.manifest)[0]['options'],['with-external-startup-trace'])
        self.write([dict(self.case,game='sky2',scenario='saved-field',options=['with-external-startup-trace'])])
        with self.assertRaisesRegex(ValueError,'External startup trace requires core-lifecycle'):
            load_cases(self.manifest)

    def test_external_startup_timing_uses_only_existing_clock_profiles(self):
        both = ['with-external-startup-trace','with-external-startup-timing']
        for game in ('ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            self.write([dict(self.case,game=game,options=both)])
            self.assertEqual(load_cases(self.manifest)[0]['options'],both)
        for game,options in (('sky1',both),('sky2',both),('ysx',both[1:])):
            self.write([dict(self.case,game=game,options=options)])
            with self.assertRaises(ValueError):
                load_cases(self.manifest)

    def test_sky2_title_option_requires_natural_core_startup(self):
        option = 'with-sky2-title-state'
        sky2 = dict(self.case, game='sky2', options=[option])
        self.write([sky2])
        self.assertEqual(load_cases(self.manifest)[0]['options'], [option])
        for case in (dict(sky2, game='sky1'), dict(sky2, scenario='saved-field'),
                     dict(sky2, options=[option, 'isolate-saves', 'resume-latest'])):
            self.write([case])
            with self.assertRaisesRegex(ValueError, 'natural-startup Sky2 core-lifecycle'):
                load_cases(self.manifest)

    def test_background_trace_requires_core_and_state_option_for_all_pins(self):
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            self.write([dict(self.case,game=game,options=['with-background-trace','with-state-trace'])])
            self.assertIn('with-background-trace',load_cases(self.manifest)[0]['options'])
        for scenario,options in [('core-lifecycle',['with-background-trace']),('saved-field',['with-state-trace','with-background-trace'])]:
            self.write([dict(self.case,game='sky2',scenario=scenario,options=options)])
            with self.assertRaises(ValueError):load_cases(self.manifest)

    def test_spatial_keeps_exact_build_scope_and_core_only(self):
        for game in ('ysx','ysxpn','daybreak2','daybreak1','horizon','kyoto'):
            self.write([dict(self.case,game=game,options=['with-scene-actor-spatial'])])
            self.assertIn('with-scene-actor-spatial',load_cases(self.manifest)[0]['options'])
        for game,scenario in [('sky1','core-lifecycle'),('sky2','core-lifecycle'),
                              ('horizon','saved-field'),('kyoto','saved-field'),('ysx','saved-field'),('daybreak2','saved-field')]:
            self.write([dict(self.case,game=game,scenario=scenario,options=['with-scene-actor-spatial'])])
            with self.assertRaises(ValueError):load_cases(self.manifest)

    def test_metadata_keeps_independent_field_scope_and_core_only(self):
        for game in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto'):
            self.write([dict(self.case,game=game,options=['with-scene-actor-metadata'])])
            self.assertIn('with-scene-actor-metadata',load_cases(self.manifest)[0]['options'])
        for game,scenario in [('sky1','core-lifecycle'),('horizon','saved-field'),('kyoto','saved-field'),('ysx','saved-field')]:
            self.write([dict(self.case,game=game,scenario=scenario,options=['with-scene-actor-metadata'])])
            with self.assertRaises(ValueError):load_cases(self.manifest)
    def test_inventory_is_supported_core_only(self):
        for game in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto'):
            self.write([dict(self.case,game=game,options=['with-scene-inventory'])]);self.assertIn('with-scene-inventory',load_cases(self.manifest)[0]['options'])
        for game,scenario in [('sky1','core-lifecycle'),('sky2','saved-field'),('kyoto','saved-field')]:
            self.write([dict(self.case,game=game,scenario=scenario,options=['with-scene-inventory'])])
            with self.assertRaises(ValueError):load_cases(self.manifest)

    def test_actors_is_supported_core_only(self):
        for game in ('ysx','ysxpn'):
            self.write([dict(self.case,game=game,options=['with-scene-actors'])]);self.assertIn('with-scene-actors',load_cases(self.manifest)[0]['options'])
        for game,scenario in [('sky1','core-lifecycle'),('sky2','saved-field'),('horizon','core-lifecycle')]:
            self.write([dict(self.case,game=game,scenario=scenario,options=['with-scene-actors'])])
            with self.assertRaises(ValueError):load_cases(self.manifest)

    def test_application_timing_is_supported_core_only(self):
        for game in ('ysx','ysxpn'):
            self.write([dict(self.case,game=game,options=['with-application-timing'])])
            self.assertIn('with-application-timing',load_cases(self.manifest)[0]['options'])
        for game,scenario in [('sky1','core-lifecycle'),('sky2','saved-field'),('horizon','core-lifecycle'),('daybreak1','core-lifecycle')]:
            self.write([dict(self.case,game=game,scenario=scenario,options=['with-application-timing'])])
            with self.assertRaises(ValueError):load_cases(self.manifest)

    def test_framework_timing_uses_only_proved_profiles(self):
        for game in ('daybreak1','daybreak2','horizon','kyoto'):
            self.write([dict(self.case,game=game,options=['with-framework-timing'])])
            self.assertIn('with-framework-timing',load_cases(self.manifest)[0]['options'])
        for game in ('sky1','sky2','ysx','ysxpn'):
            self.write([dict(self.case,game=game,options=['with-framework-timing'])])
            with self.assertRaises(ValueError):load_cases(self.manifest)

    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve();self.manifest=self.root/'matrix.json'
        self.case=dict(id='daybreak',game='daybreak1',scenario='core-lifecycle',executable='kuro.exe',save_root='saves',
                       options=['with-diagnostics','with-state-trace'])
        self.save=self.root/'saves';self.save.mkdir()
        self.exe=self.root/'kuro.exe';self.exe.write_bytes(b'synthetic executable')
        self.bin=self.root/'bin';self.bin.mkdir()
        for name in ('fdkss.dll','fdkss_inject.exe'):(self.bin/name).write_bytes(b'synthetic binary')
        (self.root/'tools').mkdir();(self.root/'tools/run_game_tests.py').write_text('')
        (self.root/'tests/live').mkdir(parents=True)
        self.write([self.case])

    def write(self,rows):
        self.manifest.write_text(json.dumps(dict(format='fdkss.game-test-matrix',version=1,cases=rows)))

    def value(self,status='passed',clean=True):
        return dict(status=status,error=None if status=='passed' else dict(type='AssertionError',message='mismatch'),
                    cleanup=dict(errors=[] if clean else ['partial cleanup'],owned_process_exited=clean,saves_unchanged=True))

    def test_manifest_paths_selection_and_supported_bounds(self):
        rows=load_cases(self.manifest)
        self.assertEqual(rows[0]['executable'],self.exe)
        self.assertEqual(rows[0]['save_root'],self.save)
        self.assertEqual(len(load_cases(self.manifest,['daybreak'])),1)
        with self.assertRaises(ValueError):load_cases(self.manifest,['missing'])
        for mutate in (lambda c:c.update(id='../escape'),lambda c:c.update(game='unknown'),
                       lambda c:c.update(options=['with-typo']),lambda c:c.update(timeout=float('nan')),
                       lambda c:c.update(options=['resume-latest']),lambda c:c.update(unknown=True),
                       lambda c:c.update(options=['with-application-viewport'])):
            case=copy.deepcopy(self.case);mutate(case);self.write([case])
            with self.assertRaises(ValueError):load_cases(self.manifest)

    def test_native_clock_is_core_only_and_preflight_pins_both_inputs(self):
        for bad in ('', True, ['clock.dll']):
            self.write([dict(self.case,native_clock=bad)])
            with self.assertRaises(ValueError):load_cases(self.manifest)
        self.write([dict(self.case,game='sky2',scenario='saved-field',native_clock='clock.dll')])
        with self.assertRaisesRegex(ValueError,'NativeClock fixture requires'):load_cases(self.manifest)
        self.write([dict(self.case,native_clock='clock.dll')]);cases=load_cases(self.manifest)
        selected=cases[0]
        self.assertEqual(selected['native_clock'],self.root/'clock.dll')
        sha=hashlib.sha256(self.exe.read_bytes()).hexdigest();selected['profile']=dict(selected['profile'],sha256=sha)
        scenario=self.root/'tests/live/daybreak1_core_lifecycle.json'
        scenario.write_text(json.dumps(dict(format='fdkss.core-scenario',version=1,game='daybreak1',kind='core-lifecycle',build_sha256=sha)))
        with self.assertRaisesRegex(ValueError,'Bounded regular matrix input'):preflight(cases,self.bin,self.root,self.root/'run',False)
        lua=self.root/'examples/Mods/NativeClock/Scripts/main.lua';lua.parent.mkdir(parents=True)
        lua.write_bytes(b'synthetic script');selected['native_clock'].write_bytes(b'synthetic DLL')
        preflight(cases,self.bin,self.root,self.root/'run',False)
        self.assertEqual(selected['native_clock_inputs'],{'Native/main.dll':hashlib.sha256(b'synthetic DLL').hexdigest(),
                                                          'Scripts/main.lua':hashlib.sha256(b'synthetic script').hexdigest()})
        with self.assertRaisesRegex(ValueError,'requires frozen preflight inputs'):
            execute(cases,self.root/'run',self.bin,self.root)
        self.assertFalse((self.root/'run').exists())

    def test_duplicate_ids_and_scene_fixture_dependencies_refuse(self):
        self.write([self.case,self.case])
        with self.assertRaises(ValueError):load_cases(self.manifest)

    def test_scene_trace_requires_explicit_supported_copy_and_trace_options(self):
        for options in (['with-scene-trace'],['with-scene-trace','with-current-scene'],['with-scene-trace','with-state-trace']):
            self.write([dict(self.case,options=options)])
            with self.assertRaises(ValueError):load_cases(self.manifest)
        options=['with-current-scene','with-state-trace','with-scene-trace']
        for game in ('daybreak1','daybreak2','horizon','kyoto','ysx','ysxpn'):
            self.write([dict(self.case,game=game,options=options)])
            self.assertIn('with-scene-trace',load_cases(self.manifest)[0]['options'])
        for game in ('sky1','sky2'):
            self.write([dict(self.case,game=game,options=options)])
            with self.assertRaises(ValueError):load_cases(self.manifest)

    def test_known_field_requires_isolated_sky_resume_and_contract_path(self):
        case=dict(self.case,game='sky1',executable='sora_1st.exe',save_fixture='fixture',
            known_field_contract='field.json',options=['isolate-saves','resume-latest'])
        self.write([case]);loaded=load_cases(self.manifest)[0]
        self.assertEqual(loaded['known_field_contract'],(self.manifest.parent/'field.json').resolve())
        for change in (dict(game='kyoto',executable='kyoto_xanadu.exe'),dict(options=['isolate-saves']),
                dict(options=['resume-latest']),dict(save_fixture=None),dict(known_field_contract=17)):
            altered=dict(case,**change)
            if altered.get('save_fixture') is None:altered.pop('save_fixture',None)
            self.write([altered])
            with self.assertRaises(ValueError):load_cases(self.manifest)

    def test_horizon_scene_requires_post_attachment_preparation(self):
        case=dict(self.case,game='horizon',executable='kai.exe',save_fixture='fixture',expected_scene_path='scene/d6010.json',
                  scene_preparation='preparation.json',options=['with-scene-loads','with-application-state','isolate-saves'])
        self.write([case]);self.assertEqual(load_cases(self.manifest)[0]['game'],'horizon')
        for change in (dict(options=case['options']+['resume-latest']),dict(scene_preparation=None)):
            altered=dict(case,**change)
            if altered['scene_preparation'] is None:del altered['scene_preparation']
            self.write([altered])
            with self.assertRaises(ValueError):load_cases(self.manifest)
        case=copy.deepcopy(self.case);case['options']=['with-scene-loads'];self.write([case])
        with self.assertRaises(ValueError):load_cases(self.manifest)

    def test_kyoto_scene_requires_post_attachment_preparation(self):
        case=dict(self.case,game='kyoto',executable='kyoto_xanadu.exe',save_fixture='fixture',expected_scene_path='scene/d0052.json',
                  scene_preparation='preparation.json',options=['with-scene-loads','with-application-state','isolate-saves'])
        self.write([case]);self.assertEqual(load_cases(self.manifest)[0]['game'],'kyoto')
        for change in (dict(options=case['options']+['resume-latest']),dict(scene_preparation=None)):
            altered=dict(case,**change)
            if altered['scene_preparation'] is None:del altered['scene_preparation']
            self.write([altered])
            with self.assertRaises(ValueError):load_cases(self.manifest)
        case=copy.deepcopy(self.case);case['options']=['with-scene-loads'];self.write([case])
        with self.assertRaises(ValueError):load_cases(self.manifest)

    def test_all_inputs_are_checked_before_execution_and_no_output_created(self):
        cases=load_cases(self.manifest);output=self.root/'out'
        with self.assertRaisesRegex(ValueError,'Unknown executable'):preflight(cases,self.bin,self.root,output,False)
        self.assertFalse(output.exists())
        cases[0]['profile']['sha256']=hashlib.sha256(self.exe.read_bytes()).hexdigest()
        p=self.root/'tests/live/daybreak1_core_lifecycle.json'
        p.write_text(json.dumps(dict(format='fdkss.core-scenario',version=1,game='daybreak1',kind='core-lifecycle',build_sha256=cases[0]['profile']['sha256'])))
        preflight(cases,self.bin,self.root,output,False)
        self.assertFalse(output.exists())
        cases[0]['save_root']=output
        with self.assertRaises(ValueError):preflight(cases,self.bin,self.root,output,False)

    def test_repeat_creates_distinct_trials_and_audits_each(self):
        calls=[];audits=[]
        def invoke(case,output,*args):calls.append(output.name);return self.value()
        def audit(output,required):audits.append(required);return dict(status='passed')
        result=execute(load_cases(self.manifest),self.root/'out',self.bin,self.root,repeat=3,invoke=invoke,audit=audit)
        self.assertEqual(result['status'],'passed')
        self.assertEqual(calls,['daybreak-01','daybreak-02','daybreak-03'])
        self.assertEqual(audits,[True]*3)
        self.assertEqual(json.loads((self.root/'out/matrix.json').read_text())['status'],'passed')

    def test_failed_trial_remains_failed_but_clean_failure_allows_other_trials(self):
        values=iter([self.value('failed'),self.value()])
        result=execute(load_cases(self.manifest),self.root/'out',self.bin,self.root,repeat=2,invoke=lambda *args:next(values))
        self.assertEqual(result['status'],'failed');self.assertEqual(len(result['runs']),2)

    def test_incomplete_cleanup_or_uncertain_exception_stops_all_launches(self):
        for index,mode in enumerate(('cleanup','exception','interrupt')):
            calls=[]
            def invoke(*args):
                calls.append(1)
                if mode=='exception':raise TimeoutError('uncertain runner')
                if mode=='interrupt':raise KeyboardInterrupt()
                return self.value('failed',False)
            result=execute(load_cases(self.manifest),self.root/str(index),self.bin,self.root,repeat=3,invoke=invoke)
            self.assertEqual(result['status'],'stopped');self.assertEqual(calls,[1])

    def test_stop_file_is_observed_after_cleanup_and_audit_mismatch_fails(self):
        output=self.root/'out'
        def invoke(*args):
            (output/'STOP').write_text('');return self.value()
        result=execute(load_cases(self.manifest),output,self.bin,self.root,repeat=3,invoke=invoke)
        self.assertEqual(result['status'],'stopped');self.assertEqual(len(result['runs']),1)
        result=execute(load_cases(self.manifest),self.root/'audit',self.bin,self.root,
                       invoke=lambda *args:self.value(),audit=lambda *args:dict(status='failed'))
        self.assertEqual(result['status'],'failed')

    def test_rebuild_between_trials_never_silently_mixes_binaries(self):
        calls=[]
        def invoke(*args):
            calls.append(1);(self.bin/'fdkss.dll').write_bytes(b'changed native build');return self.value()
        result=execute(load_cases(self.manifest),self.root/'changed',self.bin,self.root,repeat=2,invoke=invoke)
        self.assertEqual(result['status'],'stopped');self.assertEqual(calls,[1])
        self.assertIn('Native inputs changed',result['runs'][0]['input_error'])

    def test_method_drift_during_last_clean_trial_is_retained_and_stops(self):
        source=self.root/'method.py';source.write_text('synthetic')
        def invoke(*args):
            source.write_text('changed during trial')
            value=self.value();value['stage']=dict(path=str(self.bin),dll_sha256=hashlib.sha256(b'synthetic binary').hexdigest(),injector_sha256=hashlib.sha256(b'synthetic binary').hexdigest())
            return value
        cases=load_cases(self.manifest);cases[0]['options']=[]
        result=execute(cases,self.root/'inputs',self.bin,self.root,invoke=invoke,
                       input_provider=lambda:{'method.py':source})
        self.assertEqual(result['status'],'stopped')
        self.assertTrue(result['runs'][0]['cleanup']['owned_process_exited'])
        self.assertIn('method.py',result['runs'][0]['input_error'])
        self.assertEqual(result['runs'][0]['input_snapshot_sha256'],result['input_snapshot']['sha256'])
        self.assertTrue((self.root/'inputs/input-snapshot/inputs.json').is_file())

    def test_missing_method_input_refuses_before_any_game(self):
        calls=[]
        result=execute(load_cases(self.manifest),self.root/'missing-input',self.bin,self.root,
                       invoke=lambda *args:calls.append(1),input_provider=lambda:{'missing':self.root/'absent'})
        self.assertEqual(result['status'],'stopped');self.assertEqual(calls,[])
        self.assertIn('before launch',result['reason'])


if __name__=='__main__':unittest.main()
