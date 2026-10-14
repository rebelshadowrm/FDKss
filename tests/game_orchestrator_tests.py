"""Synthetic shared runner tests; no game files, memory or launches."""
import json
import subprocess
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import run_game_tests as shared
import run_sky2_integration as sky
import sky2_integration_tests as fixtures


def state(profile, token='new', count=2):
    return dict(build_sha256=profile['sha256'], capabilities=dict(engine_properties=False, actor_api=False, vm_api=False),
                updates=dict(source='fdk.framework.frame', thread=10, count=count), mods=['IntegrationProbe'],
                probe=dict(generation=token, starts=1, timers=1, updates=count))


class CoreFake(fixtures.Fake):
    def framework(self): return dict(owner_thread=10, entry_jump=True, original_tail_matches=True)

    def command(self, argv, **kw):
        if 'console.py' in argv[1]:
            self.count += 1
            value = state(self.runner.profile, self.runner.generations[-1], self.count)
            return SimpleNamespace(returncode=0, stdout=json.dumps(value), stderr='')
        if '--reload' in argv or '--detach' in argv:
            event = 'reload' if '--reload' in argv else 'detach'
            self.events.append(event)
            token = self.runner.generations[-2] if event == 'reload' else self.runner.generations[-1]
            with (self.runner.stage/'probe.log').open('a') as log:
                if event == 'reload':
                    log.write('INTEGRATION|start|'+token+'\n')
                log.write('INTEGRATION|stop|'+token+'\n')
                if event == 'reload': log.write('INTEGRATION|start|'+self.runner.generations[-1]+'\n')
        elif 'verify_framework_restoration.py' in argv[1] and '--verify' not in argv:
            Path(argv[3]).write_text('{"verified":true}')
        return super().command(argv, **kw)


class SharedTests(unittest.TestCase):
    def test_resume_refuses_without_isolation_or_verified_switch(self):
        fixture=fixtures.IntegrationTests(); fixture.setUp(); self.addCleanup(fixture.doCleanups)
        fixture.args.scenario_name='core-lifecycle'; fixture.args.resume_latest=True
        profile=shared.select_profile('ysx','core-lifecycle')
        runner=shared.Runner(fixture.args,fixture.fake,profile,fixture.fake.command)
        with self.assertRaisesRegex(ValueError,'requires save isolation'): runner.preflight()
        fixture.args.isolate_saves=True
        runner.profile=shared.select_profile('kyoto','core-lifecycle')
        with self.assertRaisesRegex(ValueError,'not verified'): runner.preflight()
        self.assertFalse(runner.output_created)

    def test_resume_bypasses_navigation_but_requires_loaded_state(self):
        fixture=fixtures.IntegrationTests(); fixture.setUp(); self.addCleanup(fixture.doCleanups)
        fixture.args.resume_latest=True
        runner=sky.Runner(fixture.args,fixture.fake,fixture.fake.command)
        loaded=dict(scene=dict(available=True),player=dict(available=True))
        with patch.object(runner,'state',return_value=loaded), patch.object(runner,'check_samples') as checks, \
             patch.object(sky.time,'sleep') as sleep:
            runner.load()
        self.assertEqual(runner.result['inputs_sent'],[])
        sleep.assert_not_called(); checks.assert_called_once()

    def test_separate_fixture_restores_original_and_archives_writes(self):
        import tempfile
        from game_test_saves import SaveIsolation
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'original'; fixture=Path(directory)/'fixture'; output=Path(directory)/'output'
            for p in (root,fixture,output): p.mkdir()
            (root/'save').write_bytes(b'original')
            (fixture/'save').write_bytes(b'known copied fixture')
            isolation=SaveIsolation(root,output,fixture); isolation.activate()
            self.assertEqual((root/'save').read_bytes(),b'known copied fixture')
            (root/'save').write_bytes(b'test autosave')
            isolation.restore()
            self.assertEqual((root/'save').read_bytes(),b'original')
            self.assertEqual((fixture/'save').read_bytes(),b'known copied fixture')
            self.assertEqual((output/'generated-saves/save').read_bytes(),b'test autosave')

    def test_fixture_output_overlap_refuses(self):
        import tempfile
        from game_test_saves import SaveIsolation
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'original'; root.mkdir(); (root/'save').write_bytes(b'original')
            with self.assertRaises(ValueError): SaveIsolation(root,root/'output',root)

    def test_saved_field_isolation_preserves_original_bytes(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        fixture.args.scenario_name='saved-field';fixture.args.isolate_saves=True
        profile=shared.select_profile('sky2','saved-field')
        runner=shared.Runner(fixture.args,fixture.fake,profile,fixture.fake.command)
        original_digest=sky.digest
        with patch.object(sky,'digest',side_effect=lambda p:sky.PINNED if Path(p)==fixture.exe else original_digest(p)), \
             patch.dict(sys.modules,{'sky2_live_backend':SimpleNamespace(running=lambda name:False)}):
            runner.preflight()
            self.assertTrue(runner.save_isolation.original.is_dir())
            fixture.save.write_bytes(b'game-written copied save')
            runner.restore_save_isolation()
        self.assertEqual(fixture.save.read_bytes(),b'synthetic save fixture')
        self.assertTrue(runner.result['cleanup']['save_isolation']['originals_restored'])

    def test_eight_profiles_and_eight_autonomous_profiles(self):
        registry=json.loads((Path(shared.__file__).with_name('game_test_profiles.json')).read_text())
        self.assertEqual(len(registry['profiles']),8)
        self.assertEqual([p['id'] for p in registry['profiles'] if p['autonomous_scenarios']],['sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'])

    def test_unverified_games_and_missing_scenarios_refuse(self):
        for game in ('unknown',):
            with self.subTest(game=game), self.assertRaises(ValueError): shared.select_profile(game,'core-lifecycle')

    def test_cross_game_scenario_refuses(self):
        with self.assertRaises(ValueError): shared.select_profile('ysx','saved-field')

    def test_registry_edits_cannot_enable_an_unimplemented_adapter(self):
        registry=dict(profiles=[dict(id='unknown',verified_core_adapter=True,autonomous_scenarios=['core-lifecycle'])])
        with self.assertRaises(ValueError): shared.select_profile('unknown','core-lifecycle',registry)

    def test_core_contract_matches(self):
        p=shared.select_profile('ysx','core-lifecycle')
        shared.validate_core(state(p),CoreFake().framework(),p,'new')

    def test_existing_sky_and_proud_core_contracts(self):
        for game in ('sky1','sky2','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            p=shared.select_profile(game,'core-lifecycle'); s=state(p)
            if game in ('sky1','sky2'):
                s['updates']['source']='fdk.application.update'
                s['capabilities']={k:True for k in s['capabilities']}
            shared.validate_core(s,CoreFake().framework(),p,'new')

    def test_owner_mismatch_refuses(self):
        p=shared.select_profile('ysx','core-lifecycle'); independent=CoreFake().framework(); independent['owner_thread']=11
        with self.assertRaises(AssertionError): shared.validate_core(state(p),independent,p,'new')

    def test_timer_generation_capability_and_patch_failures(self):
        p=shared.select_profile('ysx','core-lifecycle')
        for mutate in (lambda s:s['probe'].update(timers=0), lambda s:s['probe'].update(generation='old'), lambda s:s['capabilities'].update(actor_api=True), lambda s:s['updates'].update(source='wrong')):
            s=state(p); mutate(s)
            with self.assertRaises(AssertionError): shared.validate_core(s,CoreFake().framework(),p,'new')
        independent=CoreFake().framework(); independent['original_tail_matches']=False
        with self.assertRaises(AssertionError): shared.validate_core(state(p),independent,p,'new')

    def core_runner(self):
        fixture=fixtures.IntegrationTests(); fixture.setUp(); self.addCleanup(fixture.doCleanups)
        p=shared.select_profile('ysx','core-lifecycle')
        fixture.args.scenario_name='core-lifecycle'
        fixture.scenario.write_text(json.dumps(dict(format='fdkss.core-scenario',version=1,game='ysx',kind='core-lifecycle',build_sha256=p['sha256'])))
        fake=CoreFake(); runner=shared.Runner(fixture.args,fake,p,fake.command); fake.runner=runner
        return fixture, p, fake, runner

    def execute(self, fixture, p, runner):
        original=sky.digest
        with patch.object(sky,'digest',side_effect=lambda path:p['sha256'] if Path(path)==fixture.exe else original(path)),patch.object(sky.time,'sleep'):
            return runner.run()

    def test_complete_core_workflow_and_timestamped_readiness(self):
        fixture, p, fake, runner = self.core_runner()
        result = self.execute(fixture, p, runner)
        self.assertEqual(result['status'],'passed')
        self.assertEqual(fake.keys,[])
        self.assertEqual(fake.events.count('reload'),1); self.assertEqual(fake.events.count('detach'),1)
        self.assertTrue(result['cleanup']['lifecycle_stopped_once_per_generation'])
        self.assertTrue(result['cleanup']['saves_unchanged'])
        self.assertFalse(result['optimizations']['save_loading_safe']['verified'])
        transitions=result['startup_transitions']
        self.assertEqual([x['elapsed_seconds'] for x in transitions],sorted(x['elapsed_seconds'] for x in transitions))
        self.assertTrue(all(x['utc'] and x['evidence'] for x in transitions))
        self.assertTrue(all('started_utc' in x and 'completed_utc' in x for x in result['phases']))

    def test_reload_timeout_never_replays_mutation_and_cleanup_still_runs(self):
        fixture, p, fake, runner = self.core_runner()
        original = runner.command
        attempts = []
        def command(argv, **kw):
            if '--reload' in argv:
                attempts.append(argv)
                # Simulate completion with an uncertain response; must still stop both generations.
                original(argv, **kw)
                raise subprocess.TimeoutExpired(argv, 1)
            return original(argv, **kw)
        runner.command=command
        result=self.execute(fixture,p,runner)
        self.assertEqual(result['status'],'failed'); self.assertEqual(len(attempts),1)
        self.assertTrue(result['cleanup']['hooks_restored']['verified'])
        self.assertTrue(result['cleanup']['lifecycle_stopped_once_per_generation'])

    def test_missing_stop_record_fails_even_after_restoration(self):
        fixture, p, fake, runner = self.core_runner()
        original=fake.close
        def close(timeout):
            (runner.stage/'probe.log').write_text('lost lifecycle evidence')
            return original(timeout)
        fake.close=close
        result=self.execute(fixture,p,runner)
        self.assertEqual(result['status'],'failed')
        self.assertTrue(result['cleanup']['hooks_restored']['verified'])
        self.assertTrue(result['cleanup']['errors'])

    def test_transient_foreground_startup_is_polled_without_inputs(self):
        fixture,p,fake,runner=self.core_runner(); attempts=[]
        def focus():
            attempts.append(1)
            if len(attempts)==1:raise RuntimeError('Genuine foreground activation failed')
        fake.focus=focus
        result=self.execute(fixture,p,runner)
        self.assertEqual(result['status'],'passed'); self.assertGreater(len(attempts),1)
        self.assertEqual(fake.keys,[])

    def test_interrupt_after_attach_still_restores_and_closes(self):
        fixture, p, fake, runner = self.core_runner()
        runner.load=lambda: (_ for _ in ()).throw(KeyboardInterrupt())
        # Simulate the start log normally written during attachment.
        original_attach=runner.attach
        def attach():
            original_attach()
            (runner.stage/'probe.log').write_text('INTEGRATION|start|'+runner.generations[0]+'\n')
        runner.attach=attach
        result=self.execute(fixture,p,runner)
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['error']['type'],'KeyboardInterrupt')
        self.assertTrue(result['cleanup']['hooks_restored']['verified'])
        self.assertTrue(result['cleanup']['owned_process_exited'])


if __name__=='__main__': unittest.main()
