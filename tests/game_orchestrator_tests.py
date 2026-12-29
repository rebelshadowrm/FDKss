"""Synthetic shared runner tests; no game files, memory or launches."""
import json
import hashlib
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
    return dict(build_sha256=profile['sha256'], capabilities=dict(engine_properties=False, actor_api=False, vm_api=False,title_phase=profile['id']=='daybreak1',scene_loads=profile['id'] in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto')),
                updates=dict(source='fdk.framework.frame', thread=10, count=count), mods=['IntegrationProbe'],
                probe=dict(generation=token, starts=1, timers=1, updates=count))


class CoreFake(fixtures.Fake):
    def framework(self): return dict(owner_thread=10, entry_jump=True, original_tail_matches=True)

    def verify_frame(self, identity, manifest, *, verify, repo_root):
        assert verify is True and identity == self.runner.output/'identity.json'
        assert manifest == self.runner.originals and repo_root == self.runner.repo
        self.events.append('verify-frame')
        result = dict(verified=True, complete_original_matches=True)
        Path(str(manifest)+'.verified.json').write_text(json.dumps(result), encoding='utf8')
        return result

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
    def test_sky1_background_preference_writes_once_and_preserves_restart_boundary(self):
        from unittest.mock import Mock

        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        runner = shared.Runner.__new__(shared.Runner)
        runner.originals = fixture.args.output/'originals.json'
        runner.originals.parent.mkdir()
        ready = dict(root='0x90001',table='0x802d80',owner_thread=1,active=1,preference=1)

        for initial in (0,1):
            with self.subTest(original=initial):
                runner.originals.write_text(json.dumps(dict(expected_background=initial)),encoding='utf8')
                runner.result = dict(module={'base':1})
                runner.query = Mock(return_value='applied')
                runner.backend = SimpleNamespace(sky1_background=Mock(side_effect=[dict(ready,preference=initial),ready,ready,ready]))
                before = runner.prepare_sky1_background('before-reload')
                before['after'] = ready
                after = runner.prepare_sky1_background('after-reload')
                self.assertIs(before['write_attempted'],initial==0)
                self.assertFalse(after['write_attempted'])
                self.assertEqual(runner.query.call_count,1-initial)
                with self.assertRaisesRegex(ValueError,'Unexpected Sky1 background preference phase'):
                    runner.prepare_sky1_background('before-reload')

        runner.originals.write_text('{"expected_background":0}',encoding='utf8')
        runner.result = dict(module={'base':1})
        runner.query = Mock(side_effect=TimeoutError)
        runner.backend = SimpleNamespace(sky1_background=Mock(return_value=dict(ready,preference=0)))
        with self.assertRaises(TimeoutError):
            runner.prepare_sky1_background('before-reload')
        self.assertTrue(runner.result['sky1_background_updates']['phases'][0]['write_attempted'])
        with self.assertRaisesRegex(ValueError,'Unexpected Sky1 background preference phase'):
            runner.prepare_sky1_background('before-reload')
        self.assertEqual(runner.query.call_count,1)

    def test_external_startup_trace_passes_exact_identity_and_preserves_failure(self):
        from memory_state_tests import application_data,idn,record

        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        runner = shared.Runner.__new__(shared.Runner)
        runner.args = SimpleNamespace()
        runner.profile = shared.select_profile('ysx','core-lifecycle')
        identity = idn('ysx')
        runner.backend = SimpleNamespace(guard=lambda:identity['pid'],original=identity)
        runner.output = fixture.args.output
        runner.output.mkdir()
        runner.result = {}
        runner.remaining = lambda: 30
        runner.known_field_contract = None
        runner.observe = lambda name,value:runner.result.update(transition=(name,value))
        with patch('memory_state_trace.live_record',return_value=record('ysx')) as observe:
            runner.capture_external_startup_trace()
        observe.assert_called_once_with(identity['pid'],runner.profile,samples=2,timeout=10,interval=.2,map_id=None,
                                        expected_creation=identity['creation_filetime'],require_no_module=True)
        self.assertEqual(runner.result['transition'][0],'external-startup-state')
        self.assertEqual(runner.result['external_startup_state']['receipt'],'external-startup-state.json')

        original_output = runner.output
        runner.output = original_output/'timed'
        runner.output.mkdir()
        runner.args.with_external_startup_timing = True
        packet = record('ysx',read=lambda:application_data('ysx'),application_timing=True)
        with patch('memory_state_trace.live_record',return_value=packet) as observe:
            runner.capture_external_startup_trace()
        self.assertIs(observe.call_args.kwargs['application_timing'],True)
        self.assertEqual(runner.result['external_startup_state']['timing'],'application_timing')

        runner.output = original_output/'failed'
        runner.output.mkdir()
        with patch('memory_state_trace.live_record',return_value={'status':'timed-out'}):
            with self.assertRaisesRegex(ValueError,'failed before attachment'):
                runner.capture_external_startup_trace()
        self.assertEqual(json.loads((runner.output/'external-startup-state.json').read_bytes()),{'status':'timed-out'})

    def test_sky2_title_option_refuses_other_routes_before_output(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        for game, scenario, resume in (('sky1','core-lifecycle',False), ('sky2','saved-field',False),
                                       ('sky2','core-lifecycle',True)):
            args = SimpleNamespace(**vars(fixture.args))
            args.scenario_name, args.with_sky2_title_state, args.resume_latest = scenario, True, resume
            runner = shared.Runner(args, fixture.fake, shared.select_profile(game, scenario), fixture.fake.command)
            with self.assertRaisesRegex(ValueError, 'natural-startup Sky2 core-lifecycle'):
                runner.preflight()
            self.assertFalse(runner.output_created)

    def test_sky2_title_timeout_preserves_receipt_and_prevents_attach(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        profile = shared.select_profile('sky2', 'core-lifecycle')
        runner = shared.Runner.__new__(shared.Runner)
        runner.backend = SimpleNamespace(guard=lambda: 123, original=dict(pid=123, creation_filetime=100))
        runner.profile = profile
        runner.output = fixture.args.output
        runner.output.mkdir()
        runner.attached = False
        runner.result = {}
        runner.remaining = lambda: 20
        runner.observe = lambda name, value: runner.result.update(transition=(name, value))
        runner.capture_originals = runner.capture_sky2_title_state
        runner.run_command = lambda *args, **options: self.fail('Attach reached after failed title observation')
        with patch('sky2_title_state.live_record', return_value=dict(status='timed-out')) as record:
            with self.assertRaisesRegex(RuntimeError, 'failed before attachment'):
                runner.attach()
            record.assert_called_once_with(123, profile, dict(samples=3, timeout=20, interval=.25, enabled=True),
                                           expected_creation=100)
        self.assertFalse(runner.attached)
        path = runner.output/'sky2-title-before-attach.json'
        self.assertEqual(json.loads(path.read_bytes())['status'], 'timed-out')
        self.assertEqual(runner.result['sky2_title_state']['sha256'], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_background_trace_requires_core_and_state_trace_before_output(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        for scenario,trace in [('core-lifecycle',False),('saved-field',True)]:
            args=SimpleNamespace(**vars(fixture.args));args.scenario_name=scenario;args.with_background_trace=True;args.with_state_trace=trace
            runner=shared.Runner(args,fixture.fake,shared.select_profile('sky2',scenario),fixture.fake.command)
            with self.assertRaisesRegex(ValueError,'Background traces require'):runner.preflight()
            self.assertFalse(runner.output_created)

    def test_pending_window_cleanup_preserves_process_without_detach_or_save_moves(self):
        runner=shared.Runner.__new__(shared.Runner);runner.result=dict(cleanup={});runner.observe=lambda *args:None
        class Pending:
            pending=dict(status='pending',request_started=True,minimized=True)
            def settle(self):return dict(status='pending')
        runner.window_controller=Pending()
        with patch('run_sky2_integration.Runner.cleanup',side_effect=AssertionError('Native cleanup before pending OS request resolved')):
            self.assertFalse(runner.cleanup())
        self.assertEqual(runner.result['cleanup']['pending_window_request']['status'],'pending')

    def test_resume_scene_completion_precedes_inspection_without_replaying_copies(self):
        runner=shared.Runner.__new__(shared.Runner)
        runner.args=SimpleNamespace(scenario_name='core-lifecycle',resume_latest=True,with_scene_loads=True,with_scene_inventory=True)
        runner.profile=shared.select_profile('ysxpn','core-lifecycle');runner.result={};runner.generations=['old']
        runner.known_field_contract=None;runner.scene_preparation=None
        runner.injector=Path('synthetic-injector');runner.dll=Path('synthetic-dll')
        runner.backend=SimpleNamespace(child=SimpleNamespace(pid=123),framework=lambda:dict(owner_thread=10,entry_jump=True,original_tail_matches=True))
        counts=iter(range(1,20));runner.state=lambda:state(runner.profile,runner.generations[-1],next(counts))
        events=[];loaded=[False]
        def completion():loaded[0]=True;events.append('scene-complete')
        def inventory(label):
            if not loaded[0]:raise RuntimeError('native copy context is still initializing')
            events.append('inventory-'+label)
        runner.scene_load_sample=completion;runner.scene_inventory_sample=inventory
        runner.write_probe=lambda:runner.generations.append('new');runner.run_command=lambda *a,**kw:None;runner.ready_probe=lambda:None;runner.remaining=lambda:20
        with patch.object(shared.time,'sleep'):runner.load()
        self.assertEqual(events[0:2],['scene-complete','inventory-startup'])
        self.assertEqual(events.count('scene-complete'),2)
        self.assertEqual(events.count('inventory-startup'),1)

    def test_spatial_refuses_unapproved_fields_before_mutation(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        for game in ('sky1','sky2'):
            args=SimpleNamespace(**vars(fixture.args));args.scenario_name='core-lifecycle';args.with_scene_actor_spatial=True
            runner=shared.Runner(args,fixture.fake,shared.select_profile(game,'core-lifecycle'),fixture.fake.command)
            with self.assertRaisesRegex(ValueError,'Scene actor spatial copy'):runner.preflight()
            self.assertFalse(runner.output_created)

    def test_spatial_samples_require_cleanup_and_advancing_owner(self):
        from scene_actor_spatial_tests import Memory
        from scene_actor_spatial import capture_from
        from export_scene_actor_spatial import wire_bytes
        p=shared.select_profile('ysxpn','core-lifecycle');snapshot=capture_from(Memory('ysxpn'),p)
        runner=shared.Runner.__new__(shared.Runner);runner.profile=p;runner.result={};runner.repo=Path('synthetic')
        runner.backend=SimpleNamespace(child=SimpleNamespace(pid=123),framework=lambda:dict(owner_thread=10,entry_jump=True,original_tail_matches=True))
        counts=iter(range(1,30));cleanup=[True]
        def command(argv,limit):
            self.assertIn('--scene-actor-spatial',argv)
            return json.dumps(dict(ready=True,observation=dict(updates=dict(thread=10,count=next(counts))),scene_actor_spatial=dict(snapshot=snapshot,
                transfer=dict(cleanup_confirmed=cleanup[0],bytes=wire_bytes(snapshot)))))
        runner.run_command=command;runner.observe=lambda *args:None
        def poll(action,accept,timeout):
            for _ in range(8):
                value=action()
                if accept(value):return value
            self.fail('spatial never accepted')
        runner.poll=poll
        with patch('scene_actor_spatial.capture',return_value=snapshot):
            for label in ('startup','before-reload','after-reload'):runner.scene_actor_spatial_sample(label)
            self.assertEqual([v['label'] for v in runner.result['scene_actor_spatial_samples']],['startup','before-reload','after-reload'])
            cleanup[0]=False
            with self.assertRaisesRegex(AssertionError,'cleanup'):runner.scene_actor_spatial_sample('after-reload')
    def test_metadata_refuses_unapproved_fields_before_mutation(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        for game in ('sky1','sky2'):
            args=SimpleNamespace(**vars(fixture.args));args.scenario_name='core-lifecycle';args.with_scene_actor_metadata=True
            runner=shared.Runner(args,fixture.fake,shared.select_profile(game,'core-lifecycle'),fixture.fake.command)
            with self.assertRaisesRegex(ValueError,'Scene actor metadata comparison'):runner.preflight()
            self.assertFalse(runner.output_created)

    def test_metadata_samples_require_cleanup_and_advancing_owner(self):
        from scene_actor_metadata_tests import Memory
        from scene_actor_metadata import capture_from
        from export_scene_actor_metadata import wire_bytes
        p=shared.select_profile('daybreak2','core-lifecycle');snapshot=capture_from(Memory('daybreak2'),p)
        runner=shared.Runner.__new__(shared.Runner);runner.profile=p;runner.result={};runner.repo=Path('synthetic')
        runner.backend=SimpleNamespace(child=SimpleNamespace(pid=123),framework=lambda:dict(owner_thread=10,entry_jump=True,original_tail_matches=True))
        counts=iter(range(1,30));cleanup=[True]
        def command(argv,limit):
            self.assertIn('--scene-actor-metadata',argv)
            return json.dumps(dict(ready=True,observation=dict(updates=dict(thread=10,count=next(counts))),scene_actor_metadata=dict(snapshot=snapshot,
                transfer=dict(cleanup_confirmed=cleanup[0],bytes=wire_bytes(snapshot)))))
        runner.run_command=command;runner.observe=lambda *args:None
        def poll(action,accept,timeout):
            for _ in range(8):
                value=action()
                if accept(value):return value
            self.fail('metadata never accepted')
        runner.poll=poll
        with patch('scene_actor_metadata.capture',return_value=snapshot):
            for label in ('startup','before-reload','after-reload'):runner.scene_actor_metadata_sample(label)
            self.assertEqual([v['label'] for v in runner.result['scene_actor_metadata_samples']],['startup','before-reload','after-reload'])
            cleanup[0]=False
            with self.assertRaisesRegex(AssertionError,'cleanup'):runner.scene_actor_metadata_sample('after-reload')
    def test_inventory_options_refuse_before_mutation(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        for game in ('sky1','sky2'):
            args=SimpleNamespace(**vars(fixture.args));args.scenario_name='core-lifecycle';args.with_scene_inventory=True
            runner=shared.Runner(args,fixture.fake,shared.select_profile(game,'core-lifecycle'),fixture.fake.command)
            with self.assertRaisesRegex(ValueError,'Scene inventory comparison'):runner.preflight()
            self.assertFalse(runner.output_created)

    def test_inventory_comparison_resets_transitions_and_requires_progress(self):
        from application_state import ObservationTransition
        from scene_inventory_tests import Memory
        from scene_inventory import capture_from
        profile=shared.select_profile('ysxpn','core-lifecycle');m=Memory('ysxpn');value=capture_from(m,profile)
        runner=shared.Runner.__new__(shared.Runner);runner.profile=profile;runner.result={};runner.repo=Path('synthetic')
        runner.backend=SimpleNamespace(child=SimpleNamespace(pid=123),framework=lambda:dict(owner_thread=10,entry_jump=True,original_tail_matches=True))
        counts=iter(range(1,30));attempts=[]
        def command(argv,limit):
            self.assertIn('--scene-inventory',argv)
            return json.dumps(dict(ready=True,observation=dict(updates=dict(source='fdk.framework.frame',thread=10,count=next(counts))),scene_inventory=dict(supported=True,available=True,snapshot=value)))
        runner.run_command=command;runner.observe=lambda *args:None
        def poll(action,accept,timeout):
            for _ in range(8):
                result=action();attempts.append(result)
                if accept(result):return result
            self.fail('inventory never ready')
        runner.poll=poll
        with patch('scene_inventory.capture',side_effect=[value,value,ObservationTransition('changed'),value,value,value,value]):
            runner.scene_inventory_sample('startup')
        self.assertEqual(len(attempts),4)
        with patch('scene_inventory.capture',return_value=value):
            runner.scene_inventory_sample('before-reload');runner.scene_inventory_sample('after-reload')
        self.assertEqual([g['label'] for g in runner.result['scene_inventory_samples']],['startup','before-reload','after-reload'])
        with patch('scene_inventory.capture',return_value=None),self.assertRaises(AssertionError):runner.scene_inventory_sample('after-reload')

    def test_actors_options_refuse_before_mutation(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        for game in ('sky1','sky2','daybreak1','daybreak2','kyoto','horizon'):
            args=SimpleNamespace(**vars(fixture.args));args.scenario_name='core-lifecycle';args.with_scene_actors=True
            runner=shared.Runner(args,fixture.fake,shared.select_profile(game,'core-lifecycle'),fixture.fake.command)
            with self.assertRaisesRegex(ValueError,'Scene actors comparison'):runner.preflight()
            self.assertFalse(runner.output_created)

    def test_actors_comparison_resets_transitions_and_requires_progress(self):
        from application_state import ObservationTransition
        from scene_actors_tests import memory
        from scene_actors import capture_from
        profile=shared.select_profile('ysxpn','core-lifecycle');m=memory('ysxpn');value=capture_from(m,profile)
        runner=shared.Runner.__new__(shared.Runner);runner.profile=profile;runner.result={};runner.repo=Path('synthetic')
        runner.backend=SimpleNamespace(child=SimpleNamespace(pid=123),framework=lambda:dict(owner_thread=10,entry_jump=True,original_tail_matches=True))
        counts=iter(range(1,30));attempts=[]
        def command(argv,limit):
            self.assertIn('--scene-actors',argv)
            return json.dumps(dict(ready=True,observation=dict(updates=dict(source='fdk.framework.frame',thread=10,count=next(counts))),scene_actors=dict(supported=True,available=True,snapshot=value)))
        runner.run_command=command;runner.observe=lambda *args:None
        def poll(action,accept,timeout):
            for _ in range(8):
                result=action();attempts.append(result)
                if accept(result):return result
            self.fail('actors never ready')
        runner.poll=poll
        with patch('scene_actors.capture',side_effect=[value,value,ObservationTransition('changed'),value,value,value,value]):
            runner.scene_actors_sample('startup')
        self.assertEqual(len(attempts),4)
        with patch('scene_actors.capture',return_value=value):
            runner.scene_actors_sample('before-reload');runner.scene_actors_sample('after-reload')
        self.assertEqual([g['label'] for g in runner.result['scene_actors_samples']],['startup','before-reload','after-reload'])
        with patch('scene_actors.capture',return_value=None),self.assertRaises(AssertionError):runner.scene_actors_sample('after-reload')

    def test_timing_options_refuse_before_any_mutation(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        for game in ('sky1','sky2','daybreak1','daybreak2','horizon','kyoto'):
            args=SimpleNamespace(**vars(fixture.args));args.scenario_name='core-lifecycle';args.with_application_timing=True
            runner=shared.Runner(args,fixture.fake,shared.select_profile(game,'core-lifecycle'),fixture.fake.command)
            with self.assertRaisesRegex(ValueError,'Application timing comparison'):runner.preflight()
            self.assertFalse(runner.output_created)

    def test_timing_samples_reset_on_transition_and_require_owner_progress(self):
        from application_state import ObservationTransition
        from runtime_status import STATUS_LUA,capture
        profile=shared.select_profile('ysxpn','core-lifecycle');value=dict(update_counter=0,delta_seconds=.125,reported_fps=8)
        runner=shared.Runner.__new__(shared.Runner);runner.profile=profile;runner.result={};runner.repo=Path('synthetic')
        runner.backend=SimpleNamespace(child=SimpleNamespace(pid=123),framework=lambda:dict(owner_thread=10,entry_jump=True,original_tail_matches=True))
        counts=iter(range(10,40));attempts=[]
        def query(source):
            status=dict(build_sha256=profile['sha256'],capabilities=dict(update_source='fdk.framework.frame',engine_properties=False,actor_api=False,vm_api=False,application_timing=True),updates=dict(source='fdk.framework.frame',thread=10,count=next(counts),delta_seconds=.125),mods=[])
            return json.dumps(status if source==STATUS_LUA else value)
        runner.query=query;runner.observe=lambda *args:None
        def command(argv,limit):
            self.assertIn('--application-timing',argv);self.assertIn('IntegrationProbe',argv)
            return json.dumps(capture(query,profile,with_application_timing=True))
        runner.run_command=command
        def poll(action,accept,timeout):
            for _ in range(8):
                result=action();attempts.append(result)
                if accept(result):return result
            self.fail('timing never became ready')
        runner.poll=poll;calls=[]
        def bracket(pid,profile,query):
            calls.append(pid)
            if len(calls)==2:raise ObservationTransition('counter changed')
            api=query();return dict(api=api,matching_native=dict(api),independent_samples=1,matching_index=0,atomic=False)
        with patch('application_timing.bracket',side_effect=bracket):
            runner.application_timing_sample('startup');self.assertEqual(len(attempts),4)
            runner.application_timing_sample('before-reload');runner.application_timing_sample('after-reload')
            self.assertEqual([g['label'] for g in runner.result['application_timing_samples']],['startup','before-reload','after-reload'])
            runner.backend.framework=lambda:dict(owner_thread=11,entry_jump=True,original_tail_matches=True)
            with self.assertRaises(AssertionError):runner.application_timing_sample('after-reload')

    def test_scene_trace_options_refuse_before_mutation(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        for current,trace in ((False,False),(True,False),(False,True)):
            args=SimpleNamespace(**vars(fixture.args));args.scenario_name='core-lifecycle'
            args.with_scene_trace=True;args.with_current_scene=current;args.with_state_trace=trace
            runner=shared.Runner(args,fixture.fake,shared.select_profile('daybreak1','core-lifecycle'),fixture.fake.command)
            with self.assertRaisesRegex(ValueError,'Scene traces require'):runner.preflight()
            self.assertFalse(runner.output_created)

    def test_scene_trace_command_uses_fixture_identifier_and_preserves_unconstrained_mode(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            for game,path,expected in [('kyoto','scene/d0052.json','scene/d0052.json'),('horizon','scene/d6010.json','d6010'),
                                       ('daybreak1','scene/c0000.json','c0000'),('daybreak2','scene/c0000.json','c0000'),('ysx','scene/mp_s0001.json','scene/mp_s0001.json'),('ysxpn','scene/mp_s0001.json','scene/mp_s0001.json')]:
                runner=shared.Runner.__new__(shared.Runner);runner.output=Path(directory);runner.repo=Path(directory)
                runner.profile=shared.select_profile(game,'core-lifecycle');runner.result={}
                runner.args=SimpleNamespace(with_scene_trace=True,with_scene_loads=True,expected_scene_path=path)
                runner.backend=SimpleNamespace(child=SimpleNamespace(pid=123),original=dict(creation_filetime=456))
                commands=[]
                def command(argv,limit):
                    commands.append(argv)
                    (runner.output/'state-trace-before-reload.json').write_text(json.dumps(dict(status='passed',game=game)))
                runner.run_command=command;runner.state_trace('before-reload')
                self.assertIn('--current-scene',commands[-1]);at=commands[-1].index('--scene-identifier')
                self.assertEqual(commands[-1][at+1],expected)
                self.assertEqual(runner.result['scene_trace'],dict(version=1,expected_identifier=expected))
                runner.args.with_scene_loads=False;runner.state_trace('before-reload')
                self.assertNotIn('--scene-identifier',commands[-1]);self.assertIsNone(runner.result['scene_trace']['expected_identifier'])

    def test_current_scene_samples_progress_reset_and_fail_closed(self):
        from application_state import ObservationTransition
        from runtime_status import CURRENT_SCENE_LUA
        profile=shared.select_profile('horizon','core-lifecycle')
        value=dict(kind='name',value='d6010',atomic=False)
        runner=shared.Runner.__new__(shared.Runner)
        runner.args=SimpleNamespace(with_scene_loads=True,expected_scene_path='scene/d6010.json')
        runner.profile=profile;runner.generations=['new'];runner.result={}
        runner.backend=SimpleNamespace(child=SimpleNamespace(pid=123),guard=lambda:None,
            framework=lambda:dict(owner_thread=10,entry_jump=True,original_tail_matches=True))
        count=iter(range(10,40))
        runner.state=lambda:state(profile,count=next(count))
        runner.query=lambda source,*args:json.dumps(value if source==CURRENT_SCENE_LUA else dict(observations=1,snapshot=value,interruptions=0,interrupted=False))
        runner.observe=lambda *args:None
        attempts=[]
        def poll(action,accept,timeout):
            for _ in range(8):
                result=action();attempts.append(result)
                if accept(result):return result
            self.fail('Condition did not become ready')
        runner.poll=poll
        with patch('current_scene.capture',side_effect=[value,value,ObservationTransition('replaced'),value,value,value,value]):
            runner.current_scene_sample('startup')
        self.assertEqual(len(attempts),4)
        self.assertEqual(len(runner.result['current_scene_samples'][0]['observations']),2)
        with patch('current_scene.capture',return_value=value):
            runner.current_scene_sample('before-reload');runner.current_scene_sample('after-reload')
        self.assertEqual([r['label'] for r in runner.result['current_scene_samples']],['startup','before-reload','after-reload'])
        runner.backend.framework=lambda:dict(owner_thread=11,entry_jump=True,original_tail_matches=True)
        with patch('current_scene.capture',return_value=value),self.assertRaises(AssertionError):runner.current_scene_sample('after-reload')

    def test_current_scene_requires_two_samples_after_a_gap_even_when_absent(self):
        from runtime_status import CURRENT_SCENE_LUA
        profile = shared.select_profile('horizon','core-lifecycle')
        runner = shared.Runner.__new__(shared.Runner)
        runner.profile = profile
        runner.result = {}
        runner.generations = ['new']
        runner.backend = SimpleNamespace(child=SimpleNamespace(pid=123),guard=lambda:None,
            framework=lambda:dict(owner_thread=10,entry_jump=True,original_tail_matches=True))
        count = iter(range(10, 20))
        runner.state = lambda: state(profile, count=next(count))
        def row(observations, interruptions, interrupted=False):
            return dict(observations=observations, interruptions=interruptions,
                        interrupted=interrupted, snapshot=None)
        # One gap is visible. Another closes between polls without changing the identifier.
        replies = iter([row(1,0), row(1,1,True), row(2,1), row(3,2), row(3,2)])
        runner.query = lambda source,*args: json.dumps(None if source==CURRENT_SCENE_LUA else next(replies))
        runner.observe = lambda *args: None
        def poll(action,accept,timeout):
            for _ in range(5):
                observed = action()
                if accept(observed): return observed
            self.fail('A new pair of verified absent copies did not arrive')
        runner.poll = poll
        with patch('current_scene.capture',return_value=None):
            runner.current_scene_sample('startup')
        samples = runner.result['current_scene_samples'][0]['observations']
        self.assertEqual([r['updates']['count'] for r in samples], [13,14])
        self.assertEqual([r['observer'] for r in samples], [row(3,2)]*2)

    def test_current_scene_unsupported_refuses_before_mutation(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        fixture.args.scenario_name='core-lifecycle';fixture.args.with_current_scene=True
        runner=shared.Runner(fixture.args,fixture.fake,shared.select_profile('sky1','core-lifecycle'),fixture.fake.command)
        with self.assertRaisesRegex(ValueError,'Current scene comparison'):runner.preflight()
        self.assertFalse(runner.output_created)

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

    def test_known_field_refuses_unsupported_options_before_mutation(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        for game,isolated,resume,copied,scenario in (
                ('kyoto',True,True,True,'core-lifecycle'),('sky1',False,True,True,'core-lifecycle'),
                ('sky1',True,False,True,'core-lifecycle'),('sky1',True,True,False,'core-lifecycle'),
                ('sky2',True,True,True,'saved-field')):
            args=SimpleNamespace(**vars(fixture.args))
            args.known_field_contract=Path('must-not-be-read.json')
            args.scenario_name=scenario;args.isolate_saves=isolated;args.resume_latest=resume
            args.save_fixture=fixture.args.save_root if copied else None
            runner=shared.Runner(args,fixture.fake,shared.select_profile(game,scenario),fixture.fake.command)
            with self.assertRaisesRegex(ValueError,'Known field requires'):runner.preflight()
            self.assertFalse(runner.output_created)

    def field_runner(self):
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        fixture.args.scenario_name='core-lifecycle'
        profile=shared.select_profile('sky2','core-lifecycle')
        fake=CoreFake();fake.child=SimpleNamespace(pid=123)
        runner=shared.Runner(fixture.args,fake,profile,fake.command);fake.runner=runner
        runner.result['samples']=[dict(independent=dict(owner_thread=10),api=dict(updates=dict(count=9)))]
        runner.known_field_contract=dict(format='fdkss.known-field',version=1,game='sky2',
            build_sha256=profile['sha256'],fixture_tree_sha256='a'*64,save_sha256='b'*64,
            save_file='save007/savedata',map_id='mp2000',position=[1,2,3],empty_battle=True)
        native=dict(map_id='mp2000',position=[1,2,3],player_address='0x100',
                    scene_address='0x200',battle_count=0,atomic=False)
        battle=dict(build_sha256=profile['sha256'],available=True,atomic=False,count=0,records=[])
        # Exercise the actual comparator with synthetic native reads and API data.
        def query(count,thread=10):
            return json.dumps(dict(build_sha256=profile['sha256'],
                scene=dict(available=True,map_id='mp2000',object=dict(address='0x200')),
                player=dict(available=True,actor=dict(address='0x100'),position=dict(x=1,y=2,z=3)),
                updates=dict(source='fdk.application.update',thread=thread,count=count)))
        def poll(action,accept,timeout):
            for _ in range(20):
                value=action()
                if accept(value):return value
            raise AssertionError('Synthetic known-field poll did not converge')
        runner.poll=poll
        return runner,native,battle,query

    def test_known_field_transition_and_unavailable_reset_consecutive_samples(self):
        from application_state import ObservationTransition
        for gap in (None,ObservationTransition('native source replaced')):
            runner,native,battle,query=self.field_runner()
            copies=[native,native,gap,native,native,native,native]
            with patch('known_field.capture',side_effect=copies) as capture, \
                 patch('export_battle.capture',return_value=battle), \
                 patch.object(runner,'query',side_effect=[query(10),query(11),query(12)]):
                value=runner.known_field_sample('before-reload')
            self.assertEqual(capture.call_count,7)
            self.assertEqual([s['match']['update_count'] for s in value['observations']],[11,12])
            self.assertEqual(runner.result['known_field_samples'],[value])
            transitions=[s['transition'] for s in runner.result['startup_transitions']]
            self.assertEqual('known-field-copy-transition' in transitions,isinstance(gap,ObservationTransition))

    def test_known_field_samples_advance_in_both_reload_generations(self):
        runner,native,battle,query=self.field_runner()
        with patch('known_field.capture',return_value=native), \
             patch('export_battle.capture',return_value=battle), \
             patch.object(runner,'query',side_effect=[query(n) for n in (10,10,11,12,12,13)]):
            before=runner.known_field_sample('before-reload')
            after=runner.known_field_sample('after-reload')
        self.assertEqual([s['label'] for s in runner.result['known_field_samples']],['before-reload','after-reload'])
        self.assertEqual([s['match']['update_count'] for s in before['observations']],[10,11])
        self.assertEqual([s['match']['update_count'] for s in after['observations']],[12,13])
        # An internally increasing second pair may still replay old updates across
        # reload. It must not be appended as accepted evidence.
        for next_counts in ((13,14),(12,13)):
            with patch('known_field.capture',return_value=native), \
                 patch('export_battle.capture',return_value=battle), \
                 patch.object(runner,'query',side_effect=[query(n) for n in next_counts]):
                with self.assertRaisesRegex(AssertionError,'across reload'):
                    runner.known_field_sample('after-reload')
            self.assertEqual(len(runner.result['known_field_samples']),2)

    def test_known_field_rejects_independent_owner_mismatch_and_counter_regression(self):
        for samples in (((10,11),),((10,10),(11,11)),((10,10),(9,10)),((9,10),),((8,10),)):
            runner,native,battle,query=self.field_runner()
            with patch('known_field.capture',return_value=native), \
                 patch('export_battle.capture',return_value=battle), \
                 patch.object(runner,'query',side_effect=[query(count,thread) for count,thread in samples]):
                with self.assertRaises(AssertionError):runner.known_field_sample('before-reload')
            self.assertNotIn('known_field_samples',runner.result)

    def test_known_field_fixture_drift_refuses_before_save_isolation_activation(self):
        from game_test_saves import SaveIsolation
        fixture=fixtures.IntegrationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        profile=shared.select_profile('sky2','core-lifecycle')
        copied=fixture.root/'copied';(copied/'save007').mkdir(parents=True)
        selected=copied/'save007/savedata';selected.write_bytes(b'selected copied save')
        contract=dict(format='fdkss.known-field',version=1,game='sky2',build_sha256=profile['sha256'],
            fixture_tree_sha256=sky.tree_digest(sky.inventory(copied)),save_file='save007/savedata',
            save_sha256=sky.digest(selected),map_id='mp2000',position=[1,2,3],empty_battle=True)
        contract_path=fixture.root/'field.json';contract_path.write_text(json.dumps(contract))
        fixture.args.scenario_name='core-lifecycle';fixture.args.isolate_saves=True
        fixture.args.resume_latest=True;fixture.args.save_fixture=copied;fixture.args.known_field_contract=contract_path
        fixture.exe.write_bytes(b'synthetic executable -resume_latest\0')
        fixture.scenario.write_text(json.dumps(dict(format='fdkss.core-scenario',version=1,game='sky2',
            kind='core-lifecycle',build_sha256=profile['sha256'])))
        runner=shared.Runner(fixture.args,fixture.fake,profile,fixture.fake.command)
        prepare=runner.prepare_stage
        def drift(*args,**kwargs):
            prepare(*args,**kwargs)
            selected.write_bytes(b'changed after contract validation')
        original_digest=sky.digest
        with patch.object(runner,'prepare_stage',side_effect=drift), \
             patch.object(sky,'digest',side_effect=lambda p:profile['sha256'] if Path(p)==fixture.exe else original_digest(p)), \
             patch.dict(sys.modules,{'sky2_live_backend':SimpleNamespace(running=lambda name:False)}), \
             patch.object(SaveIsolation,'activate') as activate:
            with self.assertRaisesRegex(ValueError,'save differs|tree differs'):runner.preflight()
        activate.assert_not_called()
        self.assertEqual(fixture.save.read_bytes(),b'synthetic save fixture')
        self.assertFalse(runner.save_isolation.moved_original)
        self.assertFalse(fixture.fake.events)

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

    def test_installation_guide_matches_executable_pins(self):
        root = Path(__file__).resolve().parents[1]
        profiles = json.loads((root / 'tools/game_test_profiles.json').read_bytes())['profiles']
        guide = (root / 'docs/reference/installation.md').read_text(encoding='utf-8')
        section = guide.partition('## Pinned game builds\n')[2].partition('\n## ')[0]
        rows = [line for line in section.splitlines() if line.startswith('|')]
        documented = [
            tuple(cell.strip().strip('`') for cell in row.strip('|').split('|'))
            for row in rows[2:]
        ]
        expected = [(p['name'], p['executable'], p['sha256']) for p in profiles]
        self.assertCountEqual(documented, expected)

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
                s['capabilities'].update(engine_properties=True,actor_api=True,vm_api=True)
            shared.validate_core(s,CoreFake().framework(),p,'new')

    def test_owner_mismatch_refuses(self):
        p=shared.select_profile('ysx','core-lifecycle'); independent=CoreFake().framework(); independent['owner_thread']=11
        with self.assertRaises(AssertionError): shared.validate_core(state(p),independent,p,'new')

    def test_timer_generation_capability_and_patch_failures(self):
        p=shared.select_profile('ysx','core-lifecycle')
        for mutate in (lambda s:s['probe'].update(timers=0), lambda s:s['probe'].update(generation='old'), lambda s:s['capabilities'].update(actor_api=True), lambda s:s['capabilities'].update(title_phase=True), lambda s:s['updates'].update(source='wrong')):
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
        with patch.object(sky,'digest',side_effect=lambda path:p['sha256'] if Path(path)==fixture.exe else original(path)), \
             patch.object(sky.time,'sleep'), patch('verify_framework_restoration.capture',side_effect=runner.backend.verify_frame):
            return runner.run()

    def test_complete_core_workflow_and_timestamped_readiness(self):
        fixture, p, fake, runner = self.core_runner()
        result = self.execute(fixture, p, runner)
        self.assertEqual(result['status'],'passed')
        self.assertEqual(fake.keys,[])
        self.assertEqual(fake.events.count('reload'),1); self.assertEqual(fake.events.count('detach'),1)
        self.assertEqual(fake.events.count('verify-frame'),1)
        self.assertTrue(result['cleanup']['lifecycle_stopped_once_per_generation'])
        self.assertTrue(result['cleanup']['saves_unchanged'])
        self.assertFalse(result['optimizations']['save_loading_safe']['verified'])
        transitions=result['startup_transitions']
        self.assertEqual([x['elapsed_seconds'] for x in transitions],sorted(x['elapsed_seconds'] for x in transitions))
        self.assertTrue(all(x['utc'] and x['evidence'] for x in transitions))
        self.assertTrue(all('started_utc' in x and 'completed_utc' in x for x in result['phases']))

    def test_pending_frame_restoration_repolls_only_the_read(self):
        fixture, p, fake, runner = self.core_runner()
        original = fake.verify_frame
        calls = []

        def verify(*args, **options):
            calls.append(True)
            if len(calls) == 1:
                raise ValueError('Complete original frame body is not restored')
            return original(*args, **options)

        fake.verify_frame = verify
        result = self.execute(fixture, p, runner)
        self.assertEqual(result['status'], 'passed')
        self.assertEqual(len(calls), 2)
        self.assertEqual(fake.events.count('detach'), 1)
        self.assertTrue(result['cleanup']['hooks_restored']['complete_original_matches'])

    def test_matrix_native_clock_rechecks_preflight_pins_before_launch(self):
        fixture,p,fake,runner=self.core_runner()
        lua=runner.repo/'examples/Mods/NativeClock/Scripts/main.lua'
        dll=runner.output.parent/'clock.dll';dll.write_bytes(b'initial DLL')
        runner.args.native_clock=dll
        runner.args.native_clock_inputs={'Native/main.dll':hashlib.sha256(dll.read_bytes()).hexdigest(),
                                         'Scripts/main.lua':hashlib.sha256(lua.read_bytes()).hexdigest()}
        dll.write_bytes(b'changed after preflight')
        result=self.execute(fixture,p,runner)
        self.assertEqual(result['status'],'failed')
        self.assertIn('NativeClock input changed before staging',result['error']['message'])
        self.assertNotIn('launch',fake.events)
        self.assertNotIn('attach',fake.events)

    def test_in_process_frame_restoration_refuses_late_evidence_and_missing_baseline(self):
        _, _, fake, runner = self.core_runner()
        runner.originals = runner.output/'originals.json'
        runner.remaining = lambda: 30
        runner.run_command = lambda *args, **options: self.fail('Used a restoration subprocess')
        proof = dict(verified=True, complete_original_matches=True)
        for times, effect, error in (([10, 14], [proof], TimeoutError),
                                     ([10, 11], [FileNotFoundError('Missing baseline')], RuntimeError),
                                     ([10, 15], [ValueError('Complete original frame body is not restored')], TimeoutError)):
            with patch.object(shared.time, 'monotonic', side_effect=times), \
                 patch('verify_framework_restoration.capture', side_effect=effect) as capture:
                with self.assertRaises(error):
                    runner.verify_restoration()
                capture.assert_called_once_with(runner.output/'identity.json', runner.originals,
                                                verify=True, repo_root=runner.repo)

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

    def test_state_trace_runs_on_both_generations_and_failure_still_cleans_up(self):
        for fail in (False, True):
            fixture, p, fake, runner = self.core_runner()
            fixture.args.with_state_trace = True
            calls = []
            def trace(label):
                calls.append((label, len(runner.generations)))
                if fail: raise AssertionError('Independent trace mismatch')
            runner.state_trace = trace
            result = self.execute(fixture, p, runner)
            self.assertEqual(result['status'], 'failed' if fail else 'passed')
            self.assertEqual(calls, [('before-reload', 1)] if fail else [('before-reload', 1), ('after-reload', 2)])
            self.assertEqual(fake.events.count('reload'), 0 if fail else 1)
            self.assertTrue(result['cleanup']['hooks_restored']['verified'])
            self.assertTrue(result['cleanup']['owned_process_exited'])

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
        self.assertTrue(result['startup_window_wait']['ready'])
        self.assertEqual(result['startup_window_wait']['timeout_seconds'],10)
        self.assertEqual(result['startup_window_wait']['gaps'],{'Genuine foreground activation failed':1})

    def test_kyoto_window_budget_and_unknown_errors_before_attachment(self):
        for unexpected in (False,True):
            fixture,p,fake,runner=self.core_runner()
            runner.profile=shared.select_profile('kyoto','core-lifecycle')
            runner.output.mkdir();runner.originals=runner.output/'originals.json'
            runner.args.scenario_name='core-lifecycle'
            attempts=[];budgets=[]
            def focus():
                attempts.append(1)
                if unexpected:raise RuntimeError('Unexpected focus guard failure')
                if len(attempts)<3:raise RuntimeError('Game window unavailable or ambiguous')
            fake.focus=focus
            def poll(action,accept,timeout):
                budgets.append(timeout)
                for _ in range(3):
                    if accept(action()):return True
                self.fail('Window condition did not recover')
            runner.poll=poll
            if unexpected:
                with self.assertRaisesRegex(RuntimeError,'Unexpected focus guard'):runner.capture_originals()
                self.assertFalse(runner.originals.exists())
            else:
                runner.capture_originals()
                self.assertEqual(budgets,[30,15])
                self.assertTrue(runner.originals.exists())
                self.assertEqual(runner.result['startup_window_wait']['gaps'],{'Game window unavailable or ambiguous':2})
            self.assertEqual(fake.keys,[])
            self.assertNotIn('attach',fake.events)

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
