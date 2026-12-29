"""Synthetic saved-evidence audit: missing/tampered receipts cannot pass."""
import copy
import json,hashlib,shutil
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from game_test_report import archived_launch_report, audit, report
from game_state_trace import compact
from run_game_tests import select_profile


class ReportTests(unittest.TestCase):
    def test_archived_launch_requires_audited_phase_order_and_process_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            matrix = Path(folder).resolve() / 'matrix.json'
            trial = matrix.parent / 'sky2-field'
            trial.mkdir()
            matrix.write_text(json.dumps(dict(format='fdkss.game-matrix-result', runs=[
                dict(output=trial.name, game='sky2', scenario='saved-field', status='passed')])), encoding='utf8')
            build = '1' * 64
            identity = dict(pid=41, creation_filetime=398, path='C:/Games/sky2.exe', sha256=build)
            receipt = trial / 'result.json'
            value = dict(launch_pid=41, inputs=dict(executable_sha256=build), phases=[
                dict(name='launch-owned-process', status='passed', completed_utc='2026-11-16T10:00:00+00:00'),
                dict(name='bind-fresh-identity', status='passed', completed_utc='2026-11-16T10:00:02+00:00')],
                startup_transitions=[dict(transition='fresh-process-readable', utc='2026-11-16T10:00:01+00:00',
                                          evidence=identity)])
            receipt.write_text(json.dumps(value), encoding='utf8')
            audited = dict(status='passed', errors=[], runs=[
                dict(receipt=str(receipt), status='passed', sha256=hashlib.sha256(receipt.read_bytes()).hexdigest(),
                     state_traces=[dict(label='saved-field', sha256='9' * 64)])])
            identity_path = trial / 'identity.json'
            with patch('game_test_report.audit_matrix', return_value=audited) as audit_saved:
                unavailable = archived_launch_report(matrix, require_traces=True)['runs'][0]
                self.assertEqual(unavailable['launch']['status'], 'unavailable')
                self.assertIsNone(unavailable['saved_field_trace_sha256'])
                identity_path.write_text(json.dumps(identity), encoding='utf8')
                passed = archived_launch_report(matrix, require_traces=True)
                audit_saved.assert_called_with(matrix, True)
                self.assertFalse(passed['fresh_live_acceptance'])
                self.assertEqual(passed['runs'][0]['launch']['pid'], identity['pid'])
                self.assertEqual(passed['runs'][0]['saved_field_trace_sha256'], '9' * 64)
                identity_path.write_text(json.dumps(dict(identity, creation_filetime=399)), encoding='utf8')
                failed = archived_launch_report(matrix)['runs'][0]
                self.assertIn('differs', failed['launch']['reason'])
                self.assertEqual(failed['launch']['status'], 'failed')
                identity_path.write_text(json.dumps(identity), encoding='utf8')
                receipt.write_text(json.dumps(value) + '\n', encoding='utf8')
                self.assertIn('changed', archived_launch_report(matrix)['runs'][0]['launch']['reason'])
                audited.update(status='failed', errors=['saved matrix failed'])
                withheld = archived_launch_report(matrix)
                self.assertEqual(withheld['matrix']['errors'], ['saved matrix failed'])
                self.assertEqual(withheld['runs'][0]['launch']['status'], 'unavailable')

    def test_sky1_background_update_audit_binds_original_process_frames_and_single_write(self):
        from game_test_report import sky1_background_evidence
        from run_game_tests import SKY1_FRAMEWORK_TABLE_RVA

        profile = select_profile('sky1','core-lifecycle')
        identity = dict(pid=11,creation_filetime=100,sha256=profile['sha256'],image_base=0x140000000,
                        path='C:/Games/sora_1st.exe')
        framework = dict(root='0x7a00000',table=hex(identity['image_base']+SKY1_FRAMEWORK_TABLE_RVA),owner_thread=10)
        ready = dict(framework,active=1,preference=1)
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder).resolve()
            for initial in (0,1):
                original = directory/'originals.json'
                original.write_text(json.dumps(dict(identity,expected_background=initial)),encoding='utf8')
                restored = dict(verified=True,background=initial,pid=11,creation_filetime=100)
                (directory/'originals.json.verified.json').write_text(json.dumps(restored),encoding='utf8')
                first = dict(label='before-reload',before=dict(ready,preference=initial),ready=ready,after=ready,
                             write_attempted=initial==0)
                if initial==0:
                    first['ack']='applied'
                after = dict(label='after-reload',before=ready,ready=ready,after=ready,write_attempted=False)
                packet = dict(original=initial,originals_sha256=hashlib.sha256(original.read_bytes()).hexdigest(),phases=[first,after])
                value = dict(game='sky1',scenario='core-lifecycle',sky1_background_updates=packet,background_traces=[{},{}],
                             cleanup=dict(save_isolation=dict(originals_restored=True),hooks_restored=restored))
                frames = [[framework],[framework]]
                self.assertEqual(sky1_background_evidence(value,directory,identity,frames),
                                 dict(original=initial,restored=initial,writes=1-initial,phases=2))
                with self.assertRaisesRegex(ValueError,'Framework differs across traces'):
                    sky1_background_evidence(value,directory,identity,[[framework],[dict(framework,owner_thread=11)]])
                after['write_attempted']=True
                with self.assertRaisesRegex(ValueError,'single declared write'):
                    sky1_background_evidence(value,directory,identity,frames)
                after['write_attempted']=False
                (directory/'originals.json.verified.json').write_text(json.dumps(dict(restored,background=1-initial)),encoding='utf8')
                with self.assertRaisesRegex(ValueError,'original or restored evidence'):
                    sky1_background_evidence(value,directory,identity,frames)

    def test_external_startup_requires_linked_order_no_module_and_exact_condition(self):
        from game_test_report import external_startup_evidence
        from memory_state_tests import application_data,record
        from passive_game_report_tests import identity

        profile = select_profile('ysx','core-lifecycle')
        trace = record('ysx')
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder).resolve()
            path = directory/'external-startup-state.json'
            parent_identity = directory/'identity.json'
            parent_identity.write_text(json.dumps(trace['identity']),encoding='utf8')
            parent = dict(scenario='core-lifecycle',startup_transitions=[dict(transition='original-engine-contract-ready'),
                         dict(transition='external-startup-state'),dict(transition='core-owner-lifecycle-and-timer-ready'),
                         dict(transition='core-owner-lifecycle-and-timer-ready')])

            def link(value,timing=None):
                path.write_text(json.dumps(value),encoding='utf8')
                evidence = dict(receipt=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),status=value['status'])
                if timing:
                    evidence['timing'] = timing
                parent['external_startup_state'] = evidence
                parent['startup_transitions'][1]['evidence'] = evidence

            link(trace)
            self.assertEqual(external_startup_evidence(parent,directory,profile)['observations'],2)
            inverted = dict(parent,startup_transitions=list(reversed(parent['startup_transitions'])))
            with self.assertRaisesRegex(ValueError,'precede attachment'):
                external_startup_evidence(inverted,directory,profile)
            link(record('ysx',identify=lambda:identity('ysx')))
            with self.assertRaisesRegex(ValueError,'no observed FDKss module'):
                external_startup_evidence(parent,directory,profile)
            link(record('ysx',samples=3))
            with self.assertRaisesRegex(ValueError,'owned runner conditions'):
                external_startup_evidence(parent,directory,profile)
            timed = record('ysx',read=lambda:application_data('ysx'),application_timing=True)
            link(timed,'application_timing')
            self.assertEqual(external_startup_evidence(parent,directory,profile)['timing'],'application_timing')
            link(timed)
            with self.assertRaisesRegex(ValueError,'owned runner conditions'):
                external_startup_evidence(parent,directory,profile)
            link(timed,'framework_timing')
            with self.assertRaisesRegex(ValueError,'pinned game mode'):
                external_startup_evidence(parent,directory,profile)
            link(trace)
            parent_identity.write_text(json.dumps(dict(trace['identity'],pid=765)),encoding='utf8')
            with self.assertRaisesRegex(ValueError,'different process'):
                external_startup_evidence(parent,directory,profile)

    def test_sky2_title_observation_replays_order_and_exact_process_link(self):
        from game_test_report import sky2_title_evidence
        from sky2_title_state import audit as audit_title, options, record
        from sky2_title_state_tests import Clock, sample

        profile = select_profile('sky2', 'core-lifecycle')
        identity = dict(pid=8, creation_filetime=17, path='C:/Games/sora_2nd.exe', sha256=profile['sha256'],
                        image_base=0x140000000, modules=[])
        clock = Clock()
        history = iter([sample(1), sample(5), sample(8)])
        proof = record(profile, options(3,45,.25,True), lambda: identity, history.__next__, lambda: None,
                       clock=clock.read, sleep=clock.sleep)
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder).resolve()
            path = directory/'sky2-title-before-attach.json'
            path.write_text(json.dumps(proof), encoding='utf8')
            (directory/'identity.json').write_text(json.dumps(identity), encoding='utf8')
            evidence = dict(receipt=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), status='condition-met')
            parent = dict(scenario='core-lifecycle', sky2_title_state=evidence, startup_transitions=[
                dict(transition='original-engine-contract-ready'), dict(transition='sky2-title-before-attach', evidence=evidence),
                dict(transition='core-owner-lifecycle-and-timer-ready')])
            self.assertEqual(sky2_title_evidence(parent,directory,profile)['consecutive_matches'],3)
            for change in (lambda value: value['startup_transitions'].reverse(),
                           lambda value: value.update(launch_arguments=['-resume_latest']),
                           lambda value: value['sky2_title_state'].update(sha256='0'*64)):
                bad = copy.deepcopy(parent)
                change(bad)
                with self.assertRaises(ValueError):
                    sky2_title_evidence(bad,directory,profile)
            (directory/'identity.json').write_text(json.dumps(dict(identity,creation_filetime=18)),encoding='utf8')
            with self.assertRaisesRegex(ValueError,'different process'):
                sky2_title_evidence(parent,directory,profile)

            clock = Clock()
            history = iter([dict(state='confirmation-enabled',source='b'*64,snapshot=dict(
                phase_index=0,phase_words=[18,18,count],atomic=False,
                menu=dict(flags=[0,0,0,0,1],item_count=2,selected_index=0,active=1,enable_latch=1)))
                for count in (1,5,8)])
            confirmation = record(profile,options(3,45,.25,True,True),lambda:identity,history.__next__,lambda:None,
                                  clock=clock.read,sleep=clock.sleep)
            self.assertEqual(audit_title(confirmation,profile)['consecutive_matches'],3)
            path.write_text(json.dumps(confirmation),encoding='utf8')
            (directory/'identity.json').write_text(json.dumps(identity),encoding='utf8')
            evidence['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError,'requires the phase-5 view'):
                sky2_title_evidence(parent,directory,profile)

    def test_native_clock_fixture_requires_both_owners_and_stage_bytes(self):
        from game_test_report import native_clock_evidence
        from game_orchestrator_tests import state

        profile=select_profile('ysx','core-lifecycle')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);mod=root/'stage/bin/Mods/NativeClock'
            files={'Native/main.dll':b'example DLL','Scripts/main.lua':b'example Lua'}
            for name,data in files.items():
                target=mod/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
            (mod/'enabled.txt').write_bytes(b'')
            inputs={name:hashlib.sha256(data).hexdigest() for name,data in files.items()}
            generations=['1'*32,'2'*32]
            original=dict(scenario='core-lifecycle',native_clock_sha256=inputs['Native/main.dll'],
                native_clock_inputs=inputs,probe_sources=[dict(generation=g) for g in generations],
                startup_transitions=[dict(transition='core-owner-lifecycle-and-timer-ready',evidence=dict(
                        api=state(profile,g),independent=dict(owner_thread=10,entry_jump=True,original_tail_matches=True)))
                        for g in generations],
                native_clock_samples=[dict(generation=g,callback_thread=10,engine_thread=0,elapsed=.125,frames=2,pre=0,post=0)
                                      for g in generations],cleanup=dict(native_clock_stopped=True))
            self.assertEqual(native_clock_evidence(original,root,profile)['samples'],2)
            for mutate in (lambda x:x['native_clock_samples'].pop(),lambda x:x['native_clock_samples'].reverse(),
                           lambda x:x['native_clock_samples'][0].update(callback_thread=11),
                           lambda x:x['native_clock_samples'][1].update(frames=True),
                           lambda x:x['native_clock_samples'][1].update(elapsed=float('inf')),
                           lambda x:x['cleanup'].update(native_clock_stopped=False)):
                bad=copy.deepcopy(original);mutate(bad)
                with self.assertRaises(ValueError):native_clock_evidence(bad,root,profile)
            (mod/'Scripts/main.lua').write_bytes(b'changed Lua')
            with self.assertRaisesRegex(ValueError,'staged fixture differs'):native_clock_evidence(original,root,profile)

    def test_spatial_packets_preserve_signed_zero_bits_wire_bytes_and_cleanup(self):
        from game_test_report import scene_actor_spatial_evidence
        from runtime_status import capture,STATUS_LUA
        from scene_actor_spatial_tests import Memory
        from scene_actor_spatial import capture_from
        from export_scene_actor_spatial import wire_bytes
        for game in ('ysx','ysxpn','daybreak2','daybreak1','horizon','kyoto'):
            p=select_profile(game,'core-lifecycle');snapshot=capture_from(Memory(game),p)
            value=dict(scenario='core-lifecycle',assertions=['independent-scene-actor-spatial-across-reload'],samples=[dict(independent=dict(owner_thread=10))],scene_actor_spatial_samples=[])
            for n,label in enumerate(('startup','before-reload','after-reload')):
                rows=[]
                for count in (n*2+1,n*2+2):
                    obs=dict(build_sha256=p['sha256'],capabilities=dict(update_source='fdk.framework.frame',engine_properties=False,actor_api=False,vm_api=False,scene_actor_spatial=True),updates=dict(source='fdk.framework.frame',thread=10,count=count,delta_seconds=.125),mods=[])
                    size=wire_bytes(snapshot);transfer=dict(key='__fdkss_owned_'+'a'*32,bytes=size,pages=(size+8191)//8192,cleanup_confirmed=True,cleanup_state='deleted')
                    with patch('export_scene_actor_spatial.capture',return_value=dict(snapshot=copy.deepcopy(snapshot),transfer=transfer)):
                        status=capture(lambda _:json.dumps(obs),p,with_scene_actor_spatial=True)
                    rows.append(dict(before=copy.deepcopy(snapshot),api=copy.deepcopy(snapshot),after=copy.deepcopy(snapshot),status=status,updates=obs['updates'],independent=dict(owner_thread=10,entry_jump=True,original_tail_matches=True)))
                value['scene_actor_spatial_samples'].append(dict(label=label,observations=rows))
            self.assertEqual(scene_actor_spatial_evidence(value,p)['observations'],6)
            mutations=[lambda v:v['assertions'].clear(),lambda v:v['scene_actor_spatial_samples'].pop(),
                lambda v:v['scene_actor_spatial_samples'][0]['observations'][0]['api']['actors'][0]['translation'].__setitem__(0,0.0),
                lambda v:v['scene_actor_spatial_samples'][0]['observations'][0]['status']['scene_actor_spatial']['transfer'].update(cleanup_confirmed=False),
                lambda v:v['scene_actor_spatial_samples'][0]['observations'][0]['status']['scene_actor_spatial']['transfer'].update(bytes=4),
                lambda v:v['scene_actor_spatial_samples'][0]['observations'][0]['status']['scene_actor_spatial']['transfer'].update(key='foreign'),
                lambda v:v['scene_actor_spatial_samples'][1]['observations'][0]['updates'].update(count=1)]
            for mutate in mutations:
                bad=copy.deepcopy(value);mutate(bad)
                with self.assertRaises((ValueError,AssertionError)):scene_actor_spatial_evidence(bad,p)
    def test_metadata_packets_require_optional_hashes_wire_bytes_and_cleanup(self):
        from game_test_report import scene_actor_metadata_evidence
        from runtime_status import capture,STATUS_LUA
        from scene_actor_metadata_tests import Memory
        from scene_actor_metadata import capture_from
        from export_scene_actor_metadata import wire_bytes
        p=select_profile('daybreak2','core-lifecycle');snapshot=capture_from(Memory('daybreak2'),p)
        value=dict(scenario='core-lifecycle',assertions=['independent-scene-actor-metadata-across-reload'],samples=[dict(independent=dict(owner_thread=10))],scene_actor_metadata_samples=[])
        for n,label in enumerate(('startup','before-reload','after-reload')):
            rows=[]
            for count in (n*2+1,n*2+2):
                obs=dict(build_sha256=p['sha256'],capabilities=dict(update_source='fdk.framework.frame',engine_properties=False,actor_api=False,vm_api=False,scene_actor_metadata=True),updates=dict(source='fdk.framework.frame',thread=10,count=count,delta_seconds=.125),mods=[])
                size=wire_bytes(snapshot);transfer=dict(key='__fdkss_owned_'+'a'*32,bytes=size,pages=(size+8191)//8192,cleanup_confirmed=True,cleanup_state='deleted')
                with patch('export_scene_actor_metadata.capture',return_value=dict(snapshot=copy.deepcopy(snapshot),transfer=transfer)):
                    status=capture(lambda _:json.dumps(obs),p,with_scene_actor_metadata=True)
                rows.append(dict(before=copy.deepcopy(snapshot),api=copy.deepcopy(snapshot),after=copy.deepcopy(snapshot),status=status,updates=obs['updates'],independent=dict(owner_thread=10,entry_jump=True,original_tail_matches=True)))
            value['scene_actor_metadata_samples'].append(dict(label=label,observations=rows))
        self.assertEqual(scene_actor_metadata_evidence(value,p)['observations'],6)
        mutations=[lambda v:v['assertions'].clear(),lambda v:v['scene_actor_metadata_samples'].pop(),
            lambda v:v['scene_actor_metadata_samples'][0]['observations'][0]['api']['actors'][0]['strings'][0].update(hash=0),
            lambda v:v['scene_actor_metadata_samples'][0]['observations'][0]['status']['scene_actor_metadata']['transfer'].update(cleanup_confirmed=False),
            lambda v:v['scene_actor_metadata_samples'][0]['observations'][0]['status']['scene_actor_metadata']['transfer'].update(bytes=4),
            lambda v:v['scene_actor_metadata_samples'][0]['observations'][0]['status']['scene_actor_metadata']['transfer'].update(key='foreign'),
            lambda v:v['scene_actor_metadata_samples'][1]['observations'][0]['updates'].update(count=1)]
        for mutate in mutations:
            bad=copy.deepcopy(value);mutate(bad)
            with self.assertRaises((ValueError,AssertionError)):scene_actor_metadata_evidence(bad,p)
    def test_inventory_packet_schema_progress_and_status_links(self):
        from game_test_report import scene_inventory_evidence
        from runtime_status import capture,STATUS_LUA
        from scene_inventory_tests import Memory
        from scene_inventory import capture_from
        profile=select_profile('ysxpn','core-lifecycle');m=Memory('ysxpn');snapshot=capture_from(m,profile)
        value=dict(scenario='core-lifecycle',assertions=['independent-scene-inventory-across-reload'],samples=[dict(independent=dict(owner_thread=10))],scene_inventory_samples=[])
        for n,label in enumerate(('startup','before-reload','after-reload')):
            rows=[]
            for count in (n*2+1,n*2+2):
                obs=dict(build_sha256=profile['sha256'],capabilities=dict(update_source='fdk.framework.frame',engine_properties=False,actor_api=False,vm_api=False,scene_inventory=True),updates=dict(source='fdk.framework.frame',thread=10,count=count,delta_seconds=.125),mods=[])
                status=capture(lambda source:json.dumps(obs if source==STATUS_LUA else snapshot),profile,with_scene_inventory=True)
                rows.append(dict(before=copy.deepcopy(snapshot),api=copy.deepcopy(snapshot),after=copy.deepcopy(snapshot),status=status,updates=obs['updates'],independent=dict(owner_thread=10,entry_jump=True,original_tail_matches=True)))
            value['scene_inventory_samples'].append(dict(label=label,observations=rows))
        self.assertEqual(scene_inventory_evidence(value,profile)['observations'],6)
        mutations=(lambda v:v['assertions'].clear(),lambda v:v['scene_inventory_samples'].pop(),
            lambda v:v['scene_inventory_samples'][0]['observations'][0]['api'].update(atomic=0),
            lambda v:v['scene_inventory_samples'][0]['observations'][0]['after']['classes'][0].update(count=999),
            lambda v:v['scene_inventory_samples'][0]['observations'][0]['status']['scene_inventory'].update(available=1),
            lambda v:v['scene_inventory_samples'][0]['observations'][0]['independent'].update(owner_thread=True),
            lambda v:v['scene_inventory_samples'][1]['observations'][0]['updates'].update(count=1))
        for mutate in mutations:
            bad=copy.deepcopy(value);mutate(bad)
            with self.assertRaises((ValueError,AssertionError)):scene_inventory_evidence(bad,profile)
        self.assertIsNone(scene_inventory_evidence(dict(assertions=[]),profile))

    def test_actors_packet_schema_progress_and_status_links(self):
        from game_test_report import scene_actors_evidence
        from runtime_status import capture,STATUS_LUA
        from scene_actors_tests import memory
        from scene_actors import capture_from
        profile=select_profile('ysxpn','core-lifecycle');m=memory('ysxpn');snapshot=capture_from(m,profile)
        value=dict(scenario='core-lifecycle',assertions=['independent-scene-actors-across-reload'],samples=[dict(independent=dict(owner_thread=10))],scene_actors_samples=[])
        for n,label in enumerate(('startup','before-reload','after-reload')):
            rows=[]
            for count in (n*2+1,n*2+2):
                obs=dict(build_sha256=profile['sha256'],capabilities=dict(update_source='fdk.framework.frame',engine_properties=False,actor_api=False,vm_api=False,scene_actors=True),updates=dict(source='fdk.framework.frame',thread=10,count=count,delta_seconds=.125),mods=[])
                wire=dict(snapshot,actors=[[r[k] for k in ('class_name','name_hex','name_hash','update_flags')] for r in snapshot['actors']])
                status=capture(lambda source:json.dumps(obs if source==STATUS_LUA else wire),profile,with_scene_actors=True)
                rows.append(dict(before=copy.deepcopy(snapshot),api=copy.deepcopy(snapshot),after=copy.deepcopy(snapshot),status=status,updates=obs['updates'],independent=dict(owner_thread=10,entry_jump=True,original_tail_matches=True)))
            value['scene_actors_samples'].append(dict(label=label,observations=rows))
        self.assertEqual(scene_actors_evidence(value,profile)['observations'],6)
        mutations=(lambda v:v['assertions'].clear(),lambda v:v['scene_actors_samples'].pop(),
            lambda v:v['scene_actors_samples'][0]['observations'][0]['api'].update(atomic=0),
            lambda v:v['scene_actors_samples'][0]['observations'][0]['after']['actors'][0].update(name_hex='fe'),
            lambda v:v['scene_actors_samples'][0]['observations'][0]['status']['scene_actors'].update(available=1),
            lambda v:v['scene_actors_samples'][0]['observations'][0]['independent'].update(owner_thread=True),
            lambda v:v['scene_actors_samples'][1]['observations'][0]['updates'].update(count=1))
        for mutate in mutations:
            bad=copy.deepcopy(value);mutate(bad)
            with self.assertRaises((ValueError,AssertionError)):scene_actors_evidence(bad,profile)
        self.assertIsNone(scene_actors_evidence(dict(assertions=[]),profile))

    def test_timing_comparisons_require_all_phases_and_strict_linked_evidence(self):
        from game_test_report import application_timing_evidence
        from runtime_status import capture,STATUS_LUA
        profile=select_profile('ysxpn','core-lifecycle')
        value=dict(scenario='core-lifecycle',assertions=['independent-application-timing-across-reload'],
            samples=[dict(independent=dict(owner_thread=10))],application_timing_samples=[])
        for n,label in enumerate(('startup','before-reload','after-reload')):
            rows=[]
            for count in (n*2+1,n*2+2):
                # Application counter may wrap independently of Framework progress.
                timing=dict(update_counter=0xffffffff if count==1 else 0,delta_seconds=.125,reported_fps=8)
                obs=dict(build_sha256=profile['sha256'],capabilities=dict(update_source='fdk.framework.frame',engine_properties=False,actor_api=False,vm_api=False,application_timing=True),updates=dict(source='fdk.framework.frame',thread=10,count=count,delta_seconds=.125),mods=[])
                status=capture(lambda source:json.dumps(obs if source==STATUS_LUA else timing),profile,with_application_timing=True)
                packet=dict(api=timing,matching_native=dict(timing),independent_samples=1,matching_index=0,atomic=False)
                rows.append(dict(status=status,comparison=packet,updates=obs['updates'],independent=dict(owner_thread=10,entry_jump=True,original_tail_matches=True)))
            value['application_timing_samples'].append(dict(label=label,observations=rows))
        self.assertEqual(application_timing_evidence(value,profile)['observations'],6)
        mutations=(lambda v:v['assertions'].clear(),lambda v:v['application_timing_samples'].pop(),
            lambda v:v['application_timing_samples'][0]['observations'].pop(),
            lambda v:v['application_timing_samples'][0]['observations'][0]['comparison'].update(atomic=0),
            lambda v:v['application_timing_samples'][0]['observations'][0]['comparison'].update(matching_index=True),
            lambda v:v['application_timing_samples'][0]['observations'][0]['comparison']['matching_native'].update(update_counter=1),
            lambda v:v['application_timing_samples'][0]['observations'][0]['status']['application_timing'].update(available=False),
            lambda v:v['application_timing_samples'][0]['observations'][0]['independent'].update(owner_thread=True),
            lambda v:v['application_timing_samples'][1]['observations'][0]['updates'].update(count=1))
        for mutate in mutations:
            bad=copy.deepcopy(value);mutate(bad)
            with self.assertRaises((ValueError,AssertionError)):application_timing_evidence(bad,profile)
        with self.assertRaises(ValueError):application_timing_evidence(value,select_profile('horizon','core-lifecycle'))
        self.assertIsNone(application_timing_evidence(dict(assertions=[]),profile))

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        profile = select_profile('daybreak1', 'core-lifecycle')
        self.identity = dict(pid=1, creation_filetime=2, path='synthetic.exe', sha256=profile['sha256'], image_base=100)
        self.module = dict(path='stage/fdkss.dll', base=200, sha256='a'*64)
        self.result = dict(format='fdkss.live-integration', version=1, status='passed', game=profile['id'],
                           scenario='core-lifecycle', inputs=dict(executable_sha256=profile['sha256']),
                           phases=[dict(status='passed')], cleanup=dict(errors=[], saves_unchanged=True,
                           owned_process_exited=True, hooks_restored=dict(verified=True), lifecycle_stopped_once_per_generation=True),
                           module=self.module, state_traces=[])
        observations = [dict(evidence=dict(api=dict(observation=dict(updates=dict(count=i, thread=10)),
                             application_state=dict(snapshot=dict(state_id=4)), application_viewport=dict(snapshot=None)))) for i in (1, 2, 3)]
        self.trace = dict(format='fdkss.game-state-trace', version=1, game=profile['id'], status='passed',
                          identity=dict(**self.identity, modules=[dict(path=self.module['path'], base=200, disk_sha256='a'*64)]),
                          observations=observations, gaps=[], condition=dict(consecutive_samples=3),
                          summary=dict(verified_samples=3, transition_gaps=0, consecutive_matches=3, last=compact(observations[-1]['evidence'])))
        for label in ('before-reload', 'after-reload'):
            self.result['state_traces'].append(dict(label=label, receipt=label+'.json'))
            self.write(label+'.json', self.trace)
        self.write('identity.json', self.identity)
        self.write('result.json', self.result)

    def write(self, name, value):
        (self.root/name).write_text(json.dumps(value))

    def test_current_scene_packet_recomputes_and_refuses_drift(self):
        from game_test_report import current_scene_evidence
        profile=select_profile('horizon','core-lifecycle')
        snapshot=dict(kind='name',value='d6010',atomic=False)
        groups=[]
        for n,label in enumerate(('startup','before-reload','after-reload')):
            rows=[dict(before=copy.deepcopy(snapshot),api=copy.deepcopy(snapshot),after=copy.deepcopy(snapshot),
                updates=dict(source='fdk.framework.frame',thread=10,count=10+n*10+i),
                independent=dict(owner_thread=10),expected=None if n==0 else copy.deepcopy(snapshot),
                observer=dict(observations=1,snapshot=copy.deepcopy(snapshot))) for i in range(2)]
            groups.append(dict(label=label,observations=rows))
        value=dict(scenario='core-lifecycle',assertions=['independent-stored-scene-field-across-reload'],
            cleanup=dict(current_scene_observer_stopped=True),
            current_scene_samples=groups,scene_load_samples=[dict(api=dict(path='scene/d6010.json'))])
        self.assertEqual(current_scene_evidence(value,profile)['observations'],6)
        mutations=(lambda v:v.pop('current_scene_samples'),lambda v:v['assertions'].clear(),
            lambda v:v['current_scene_samples'].pop(),
            lambda v:v['current_scene_samples'][1]['observations'].pop(),
            lambda v:v['current_scene_samples'][1]['observations'][0]['api'].update(value='e2000'),
            lambda v:v['current_scene_samples'][1]['observations'][0]['after'].update(atomic=0),
            lambda v:v['current_scene_samples'][1]['observations'][0]['updates'].update(thread=11),
            lambda v:v['current_scene_samples'][1]['observations'][0]['updates'].update(count=1),
            lambda v:v['current_scene_samples'][1]['observations'][0].update(expected=None),
            lambda v:v['current_scene_samples'][1]['observations'][0]['observer']['snapshot'].update(atomic=0),
            lambda v:v['current_scene_samples'][1]['observations'][0]['expected'].update(atomic=0))
        for mutate in mutations:
            changed=copy.deepcopy(value);mutate(changed)
            with self.assertRaises((ValueError,AssertionError)):current_scene_evidence(changed,profile)

    def test_current_scene_report_distinguishes_absence_from_an_interrupted_example(self):
        from game_test_report import current_scene_evidence
        profile = select_profile('kyoto', 'core-lifecycle')
        count = iter(range(1,7))
        def sample():
            return dict(before=None, api=None, after=None, independent=dict(owner_thread=10),
                        updates=dict(source='fdk.framework.frame', thread=10, count=next(count)),
                        observer=dict(observations=1, interruptions=1, interrupted=False, snapshot=None))
        groups = [dict(label=label, observations=[sample(),sample()])
                  for label in ('startup','before-reload','after-reload')]
        value = dict(scenario='core-lifecycle', assertions=['independent-stored-scene-field-across-reload'],
                     cleanup=dict(current_scene_observer_stopped=True), current_scene_samples=groups)
        self.assertEqual(current_scene_evidence(value,profile), dict(observations=6,last=None))
        for change in (dict(interrupted=True), dict(interruptions=0), dict(observations=2),
                       dict(interrupted=None), dict(observations=0, interruptions=0)):
            changed = copy.deepcopy(value)
            changed['current_scene_samples'][1]['observations'][1]['observer'].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                current_scene_evidence(changed,profile)
        for row in groups[0]['observations']:
            row['observer'] = dict(observations=1, snapshot=None)
        with self.assertRaises(ValueError):
            current_scene_evidence(value,profile)

    def test_scene_trace_condition_copies_gaps_and_runner_declaration(self):
        from game_test_report import scene_trace_evidence
        profile=select_profile('daybreak1','core-lifecycle')
        trace=copy.deepcopy(self.trace);trace['condition'].update(current_scene=True,scene_identifier='c0000',consecutive_samples=2,state_id=2)
        trace['observations']=[]
        for count in (1,2,3):
            scene=None if count==1 else dict(kind='name',value='c0000',atomic=False)
            core=dict(build_sha256=profile['sha256'],capabilities=dict(update_source='fdk.framework.frame',engine_properties=False,
                actor_api=False,vm_api=False,current_scene=True),updates=dict(source='fdk.framework.frame',thread=10,count=count,delta_seconds=.016),mods=[])
            api=dict(observation=core,ready=True,application_state=dict(snapshot=dict(state_id=2)),application_viewport=dict(snapshot=None),
                current_scene=dict(supported=True,available=scene is not None,snapshot=copy.deepcopy(scene)))
            frame=dict(owner_thread=10,entry_jump=True,original_tail_matches=True)
            independent=dict(framework=frame,current_scene=scene)
            trace['observations'].append(dict(elapsed_seconds=count*.2,evidence=dict(api=api,
                independent_before=copy.deepcopy(independent),independent_after=copy.deepcopy(independent))))
        trace['summary'].update(verified_samples=3,consecutive_matches=2,last=compact(trace['observations'][-1]['evidence']))
        self.assertEqual(scene_trace_evidence(trace,profile),dict(samples=3,target='c0000',consecutive_matches=2))
        self.result['scene_trace']=dict(version=1,expected_identifier='c0000')
        for row in self.result['state_traces']:self.write(row['receipt'],trace)
        self.write('result.json',self.result);self.assertEqual(audit(self.root)['status'],'passed')
        mutations=(lambda t:t['condition'].pop('current_scene'),lambda t:t['condition'].pop('scene_identifier'),
            lambda t:t['condition'].update(scene_identifier='e2000'),
            lambda t:t['observations'][-1]['evidence']['api']['current_scene']['snapshot'].update(atomic=0),
            lambda t:t['observations'][-1]['evidence']['independent_after']['current_scene'].update(value='e2000'),
            lambda t:t['observations'][-1]['evidence']['api']['observation']['updates'].update(count=2),
            lambda t:t['observations'][-1]['evidence']['api'].update(ready=1),
            lambda t:t['observations'][-1]['evidence']['independent_before']['framework'].update(entry_jump=1),
            lambda t:t['gaps'].append(dict(elapsed_seconds=.7,reason='replaced')),
            lambda t:t['gaps'].append(dict(elapsed_seconds=.5,reason='replaced')),
            lambda t:t['summary'].update(consecutive_matches=True),
            lambda t:t['observations'][-1].update(elapsed_seconds=False))
        for mutate in mutations:
            changed=copy.deepcopy(trace);mutate(changed)
            with self.assertRaises((ValueError,AssertionError)):scene_trace_evidence(changed,profile)
        # A gap before both final matching observations is allowed and retained.
        changed=copy.deepcopy(trace);changed['gaps']=[dict(elapsed_seconds=.3,reason='loading')]
        self.assertEqual(scene_trace_evidence(changed,profile)['consecutive_matches'],2)
        self.result['scene_trace']['expected_identifier']='wrong';self.write('result.json',self.result)
        self.assertEqual(audit(self.root)['status'],'failed')

    def known_field(self):
        profile=select_profile('sky1','core-lifecycle')
        self.result.update(game='sky1',launch_arguments=['-resume_latest'])
        self.result['cleanup']['save_isolation']=dict(originals_restored=True)
        self.result['inputs']['executable_sha256']=profile['sha256']
        self.identity['sha256']=profile['sha256']
        self.trace['game']='sky1';self.trace['identity']['sha256']=profile['sha256']
        self.field_fixture=self.root/'fixture';(self.field_fixture/'save007').mkdir(parents=True)
        (self.field_fixture/'save007/user.dat').write_bytes(b'synthetic selected save')
        files={'save007/user.dat':hashlib.sha256(b'synthetic selected save').hexdigest()}
        self.field_contract=dict(format='fdkss.known-field',version=1,game='sky1',build_sha256=profile['sha256'],
            fixture_tree_sha256=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
            save_file='save007/user.dat',save_sha256=files['save007/user.dat'],map_id='mp0001',position=[1,2,3],empty_battle=True)
        self.write('source-contract.json',self.field_contract)
        self.write_field_contract(self.field_contract)
        self.result['inputs']['test_save_fixture']=files
        self.result['samples']=[dict(api=dict(build_sha256=profile['sha256'],
            updates=dict(source='fdk.application.update',thread=42,count=count)),independent=dict(owner_thread=42))
            for count in (1,2)]
        samples=[]
        for count in range(3,7):
            native=dict(map_id='mp0001',position=[1,2,3],player_address='0x50000000',scene_address='0x30000000',battle_count=0,atomic=False)
            api=dict(build_sha256=profile['sha256'],scene=dict(available=True,map_id='mp0001',object=dict(address=native['scene_address'])),
                player=dict(available=True,actor=dict(address=native['player_address']),position=dict(x=1,y=2,z=3)),
                updates=dict(source='fdk.application.update',thread=42,count=count))
            battle=dict(build_sha256=profile['sha256'],available=True,atomic=False,count=0,records=[])
            match=dict(format='fdkss.known-field-match',version=1,game='sky1',map_id='mp0001',position=[1,2,3],
                player_address=native['player_address'],scene_address=native['scene_address'],battle_count=0,atomic=False,owner_thread=42,update_count=count)
            samples.append(dict(before=copy.deepcopy(native),api=api,battle=battle,after=copy.deepcopy(native),match=match))
        self.result['known_field_samples']=[dict(label=label,observations=samples[index:index+2])
            for label,index in (('before-reload',0),('after-reload',2))]
        self.write('identity.json',self.identity)
        for label in ('before-reload','after-reload'):self.write(label+'.json',self.trace)
        self.write('result.json',self.result)

    def write_field_contract(self,value):
        path=self.root/'known-field-contract.json'
        path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf8')
        self.result['inputs']['known_field_contract_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()

    def test_complete_and_no_trace_legacy_receipts(self):
        value = audit(self.root, True)
        self.assertEqual(value['status'], 'passed')
        self.assertEqual(len(value['state_traces']), 2)
        self.assertEqual(len(value['sha256']), 64)
        self.result.pop('state_traces'); self.write('result.json', self.result)
        self.assertEqual(audit(self.root)['status'], 'passed')
        self.assertEqual(audit(self.root, True)['status'], 'failed')

    def test_generated_probe_archives_are_checked_without_current_source(self):
        self.result['probe_sources']=[]
        for token in ('a'*32,'b'*32):
            source=b'synthetic Lua';relative='probes/'+token+'.lua';p=self.root/relative;p.parent.mkdir(exist_ok=True);p.write_bytes(source)
            self.result['probe_sources'].append(dict(generation=token,receipt=relative,sha256=hashlib.sha256(source).hexdigest()))
        self.write('result.json',self.result);self.assertEqual(audit(self.root,True)['status'],'passed')
        p.write_bytes(b'changed')
        self.assertIn('probe source differs',audit(self.root,True)['error'])

    def matrix(self,scene=False,scene_trace=False,timing=False,inventory=False,actors=False):
        from game_test_inputs import capture
        directory=self.root/'trial-01';directory.mkdir()
        options=['with-scene-loads'] if scene else []
        if timing:options.append('with-application-timing')
        if inventory:options.append('with-scene-inventory')
        if actors:options.append('with-scene-actors')
        if scene_trace:
            options.append('with-scene-trace')
            self.result['scene_trace']=dict(version=1,expected_identifier='c0000')
        case=dict(id='trial',game=self.result['game'],scenario='core-lifecycle',options=options)
        files={}
        if 'known_field_samples' in self.result:
            options.extend(('isolate-saves','resume-latest'))
            case.update(known_field_contract=str(self.root/'source-contract.json'),save_fixture=str(self.field_fixture))
            files['cases/trial/known_field_contract.json']=self.root/'source-contract.json'
            files.update({'cases/trial/fixture/'+p.relative_to(self.field_fixture).as_posix():p
                for p in self.field_fixture.rglob('*') if p.is_file()})
            shutil.copy2(self.root/'known-field-contract.json',directory/'known-field-contract.json')
        if scene:
            case['expected_scene_path']='scene/c0000.json'
            api=dict(path=case['expected_scene_path'],sequence=1,succeeded=True)
            self.result['scene_load_samples']=[dict(api=api,independent=dict(native_name='c0000'),journal=api)]*2
            self.result['scene_loader_baseline']=self.scene_baseline()
            self.result['cleanup']['scene_loader_restored']=self.scene_baseline()
            for relative in ('Scripts/main.lua','enabled.txt'):
                source=self.root/('mod-'+Path(relative).name);source.write_bytes(b'synthetic Lua')
                files['mods/SceneLoadJournal/'+relative]=source
                target=directory/'stage/bin/Mods/SceneLoadJournal'/relative;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(source.read_bytes())
        plan=self.root/'plan.json';plan.write_text(json.dumps(dict(cases=[case])))
        files['matrix/manifest.json']=plan
        snapshot=capture(files,self.root/'input-snapshot')
        native={}
        for filename in ('fdkss.dll','fdkss_inject.exe'):
            data=('synthetic '+filename).encode();native[filename]=hashlib.sha256(data).hexdigest()
            p=directory/'stage/bin'/filename;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        self.result['module']['sha256']=native['fdkss.dll']
        self.result['stage']=dict(path=str(directory/'stage/bin'),dll_sha256=native['fdkss.dll'],injector_sha256=native['fdkss_inject.exe'])
        self.write('result.json',self.result)
        for label in ('before-reload','after-reload'):
            self.trace['identity']['modules'][0]['disk_sha256']=native['fdkss.dll'];self.write(label+'.json',self.trace)
        for name in ('identity.json','result.json','before-reload.json','after-reload.json'):shutil.copy2(self.root/name,directory/name)
        value=dict(format='fdkss.game-matrix-result',version=2,status='passed',planned_runs=1,native_inputs=native,
                   input_snapshot=dict(receipt='input-snapshot/inputs.json',sha256=snapshot['content_sha256']),
                   runs=[dict(case='trial',game=self.result['game'],scenario='core-lifecycle',output='trial-01',status='passed',options=options,input_snapshot_sha256=snapshot['content_sha256'])])
        path=self.root/'matrix.json';path.write_text(json.dumps(value));return path,value,directory

    def test_matrix_one_file_audits_links_archive_and_actual_native_inputs(self):
        path,value,directory=self.matrix()
        result=report([path],['daybreak1'],True);self.assertEqual(result['status'],'passed')
        self.assertEqual(result['matrices'][0]['input_snapshot']['status'],'passed')
        (directory/'stage/bin/fdkss.dll').write_bytes(b'wrong build')
        self.assertEqual(report([path],[],True)['status'],'failed')

    def test_matrix_scene_checks_exact_archived_path_journal_and_staged_mod(self):
        path,value,directory=self.matrix(True)
        self.assertEqual(report([path],[],True)['status'],'passed')
        p=directory/'result.json';trial=json.loads(p.read_text());trial['scene_load_samples'][0]['journal']['path']='scene/wrong.json';p.write_text(json.dumps(trial))
        self.assertEqual(report([path],[],True)['status'],'failed')
        shutil.copy2(self.root/'result.json',p)
        (directory/'stage/bin/Mods/SceneLoadJournal/Scripts/main.lua').write_bytes(b'changed stage')
        self.assertEqual(report([path],[],True)['status'],'failed')

    def test_scene_trace_matrix_keeps_receipt_path_across_repeated_trials(self):
        from game_test_report import audit_matrix
        path,value,directory=self.matrix(True,True)
        second=self.root/'trial-02';shutil.copytree(directory,second)
        value['runs'].append(dict(value['runs'][0],output='trial-02'));value['planned_runs']=2
        path.write_text(json.dumps(value))
        # Isolate matrix linkage/path handling. Standalone copy/condition semantics
        # are exercised above with actual synthetic trace packets.
        with patch('game_test_report.audit',side_effect=lambda *args, **options:dict(status='passed')):
            result=audit_matrix(path,True)
            self.assertEqual(result['status'],'passed',result['errors'])
            self.assertEqual(len(result['runs']),2)
            trial=json.loads((second/'result.json').read_text());trial.pop('scene_trace')
            (second/'result.json').write_text(json.dumps(trial))
            self.assertEqual(audit_matrix(path,True)['status'],'failed')

    def test_matrix_declared_timing_cannot_omit_or_add_comparison_packet(self):
        from game_test_report import audit_matrix
        path,value,directory=self.matrix(timing=True)
        with patch('game_test_report.audit',return_value=dict(status='passed')):
            result=audit_matrix(path,True)
            self.assertEqual(result['status'],'failed');self.assertIn('Declared timing',result['errors'][0])
        with patch('game_test_report.audit',return_value=dict(status='passed',application_timing=dict(observations=6))):
            self.assertEqual(audit_matrix(path,True)['status'],'passed')

    def test_matrix_declared_inventory_requires_its_comparison_packet(self):
        from game_test_report import audit_matrix
        path,value,directory=self.matrix(inventory=True)
        with patch('game_test_report.audit',return_value=dict(status='passed')):
            result=audit_matrix(path,True);self.assertEqual(result['status'],'failed');self.assertIn('Declared Scene inventory',result['errors'][0])
        with patch('game_test_report.audit',return_value=dict(status='passed',scene_inventory=dict(observations=6))):
            self.assertEqual(audit_matrix(path,True)['status'],'passed')

    def test_matrix_declared_actors_requires_its_comparison_packet(self):
        from game_test_report import audit_matrix
        path,value,directory=self.matrix(actors=True)
        with patch('game_test_report.audit',return_value=dict(status='passed')):
            result=audit_matrix(path,True);self.assertEqual(result['status'],'failed');self.assertIn('Declared Scene actors',result['errors'][0])
        with patch('game_test_report.audit',return_value=dict(status='passed',scene_actors=dict(observations=6))):
            self.assertEqual(audit_matrix(path,True)['status'],'passed')

    def test_matrix_missing_snapshot_or_case_and_path_escape_refuse(self):
        path,value,directory=self.matrix();original=copy.deepcopy(value)
        for mutate in (lambda v:v.pop('input_snapshot'),lambda v:v['runs'][0].update(output='../escape'),
                       lambda v:v['runs'][0].update(case='absent'),lambda v:v['runs'][0].update(input_snapshot_sha256='0'*64),
                       lambda v:v.update(planned_runs=2)):
            value=copy.deepcopy(original);mutate(value);path.write_text(json.dumps(value))
            self.assertEqual(report([path],[],True)['status'],'failed')

    def test_known_field_recomputes_four_copied_matches_and_keeps_reload_progress(self):
        self.known_field();value=audit(self.root,True)
        self.assertEqual(value['status'],'passed')
        self.assertEqual(value['known_field'],dict(contract_sha256=self.result['inputs']['known_field_contract_sha256'],
            map_id='mp0001',observations=4,owner_thread=42,first_update=3,last_update=6))

    def test_known_field_contract_schema_hash_build_and_inventory_refuse(self):
        self.known_field();original=copy.deepcopy(self.result)
        changes=(lambda v:v['inputs'].pop('known_field_contract_sha256'),
                 lambda v:v['inputs'].update(known_field_contract_sha256='0'*64),
                 lambda v:v['inputs'].pop('test_save_fixture'),
                 lambda v:v['inputs']['test_save_fixture'].update({'save007/user.dat':'0'*64}),
                 lambda v:v['inputs']['test_save_fixture'].update({'save008/user.dat':'0'*64}),
                 lambda v:v.pop('launch_arguments'),lambda v:v.update(launch_arguments=['-latest']),
                 lambda v:v['cleanup'].pop('save_isolation'))
        for change in changes:
            self.result=copy.deepcopy(original);change(self.result);self.write('result.json',self.result)
            self.assertEqual(audit(self.root)['status'],'failed')
        for change in (dict(version=2),dict(version=True),dict(game='sky2'),dict(build_sha256='0'*64),
                       dict(empty_battle=False),dict(extra='unknown'),dict(save_file='save008/user.dat')):
            self.result=copy.deepcopy(original);self.write_field_contract(dict(self.field_contract,**change))
            self.write('result.json',self.result);self.assertEqual(audit(self.root)['status'],'failed')
        self.result=copy.deepcopy(original);self.write_field_contract(self.field_contract);self.write('result.json',self.result)
        self.identity['sha256']='0'*64;self.write('identity.json',self.identity)
        self.assertIn('process build',audit(self.root)['error'])

    def test_known_field_samples_cannot_be_missing_duplicated_or_forged(self):
        self.known_field();original=copy.deepcopy(self.result)
        changes=(lambda v:v.pop('known_field_samples'),lambda v:v.update(known_field_samples=[]),
                 lambda v:v['known_field_samples'].reverse(),
                 lambda v:v['known_field_samples'][1].update(label='before-reload'),
                 lambda v:v['known_field_samples'][0]['observations'].pop(),
                 lambda v:v['known_field_samples'][0]['observations'].append(v['known_field_samples'][0]['observations'][0]),
                 lambda v:v['known_field_samples'][0]['observations'][0].pop('match'),
                 lambda v:v['known_field_samples'][0]['observations'][0]['match'].update(update_count=999),
                 lambda v:v['known_field_samples'][0]['observations'][0]['match'].update(version=True))
        for change in changes:
            self.result=copy.deepcopy(original);change(self.result);self.write('result.json',self.result)
            self.assertEqual(audit(self.root)['status'],'failed')
        self.write('result.json',original);(self.root/'known-field-contract.json').unlink()
        self.assertIn('direct regular',audit(self.root)['error'])

    def test_known_field_requires_stable_native_agreement_and_available_empty_battle(self):
        self.known_field();original=copy.deepcopy(self.result)
        changes=(lambda s:s.update(before=None,after=None),lambda s:s.update(battle=None),
                 lambda s:s['battle'].update(available=False),lambda s:s['battle'].update(count=1),
                 lambda s:s['battle'].update(build_sha256='0'*64),lambda s:s['after'].update(map_id='mp0002'),
                 lambda s:s['api']['scene'].update(map_id='mp0002'),
                 lambda s:s['api']['player']['position'].update(x=2),
                 lambda s:s['api']['player']['actor'].update(address='0x50000008'),
                 lambda s:s['api'].update(build_sha256='0'*64),
                 lambda s:s.update(before=None,after=None,api=dict(s['api'],scene=dict(available=False),player=dict(available=False)),
                                   battle=dict(s['battle'],available=False)))
        for change in changes:
            self.result=copy.deepcopy(original);change(self.result['known_field_samples'][0]['observations'][0])
            self.write('result.json',self.result);self.assertEqual(audit(self.root)['status'],'failed')

    def test_known_field_owner_must_advance_within_and_across_reload(self):
        self.known_field();original=copy.deepcopy(self.result)
        for group,index,thread,count in ((0,1,42,3),(1,0,42,4),(1,1,42,5)):
            self.result=copy.deepcopy(original);sample=self.result['known_field_samples'][group]['observations'][index]
            sample['api']['updates'].update(thread=thread,count=count)
            sample['match'].update(owner_thread=thread,update_count=count)
            self.write('result.json',self.result)
            self.assertIn('within and across',audit(self.root)['error'])

    def test_known_field_owner_binds_to_independently_validated_core_sample(self):
        self.known_field();original=copy.deepcopy(self.result)
        changes=(lambda v:v.pop('samples'),lambda v:v.update(samples=[]),
                 lambda v:v['samples'][-1]['independent'].update(owner_thread=99),
                 lambda v:v['samples'][-1]['independent'].update(owner_thread=True),
                 lambda v:v['samples'][-1]['api'].update(build_sha256='0'*64),
                 lambda v:v['samples'][-1]['api']['updates'].update(source='fdk.framework.frame'),
                 lambda v:v['samples'][-1]['api']['updates'].update(thread=99),
                 lambda v:v['samples'][-1]['api']['updates'].update(count=0),
                 lambda v:v['samples'][-1]['api']['updates'].update(count=True),
                 lambda v:v['samples'][-1]['api']['updates'].update(count=3))
        for change in changes:
            self.result=copy.deepcopy(original);change(self.result);self.write('result.json',self.result)
            self.assertEqual(audit(self.root)['status'],'failed')
        self.result=copy.deepcopy(original)
        for group in self.result['known_field_samples']:
            for sample in group['observations']:
                sample['api']['updates']['thread']=99;sample['match']['owner_thread']=99
        self.write('result.json',self.result)
        self.assertIn('independent core owner',audit(self.root)['error'])

    def test_matrix_known_field_preserves_source_formatting_and_links_semantic_contract(self):
        self.known_field();path,value,directory=self.matrix()
        archived=self.root/'input-snapshot/files/cases/trial/known_field_contract.json'
        self.assertNotEqual(archived.read_bytes(),(directory/'known-field-contract.json').read_bytes())
        accepted=report([path],['sky1'],True);self.assertEqual(accepted['status'],'passed')
        self.assertEqual(accepted['runs'][0]['known_field']['archived_contract_sha256'],hashlib.sha256(archived.read_bytes()).hexdigest())
        changed=dict(self.field_contract,position=[1.01,2,3])
        copied=directory/'known-field-contract.json';copied.write_text(json.dumps(changed))
        trial=json.loads((directory/'result.json').read_text());trial['inputs']['known_field_contract_sha256']=hashlib.sha256(copied.read_bytes()).hexdigest()
        (directory/'result.json').write_text(json.dumps(trial))
        self.assertEqual(audit(directory,True)['status'],'passed')
        failed=report([path],[],True);self.assertEqual(failed['status'],'failed')
        self.assertIn('contract differs from archived',failed['matrices'][0]['errors'][0])

    def test_matrix_known_field_cannot_drop_complete_packet_to_look_legacy(self):
        self.known_field();path,value,directory=self.matrix()
        trial=json.loads((directory/'result.json').read_text())
        trial.pop('known_field_samples');trial['inputs'].pop('known_field_contract_sha256')
        (directory/'known-field-contract.json').unlink();(directory/'result.json').write_text(json.dumps(trial))
        self.assertEqual(audit(directory,True)['status'],'passed')
        failed=report([path],[],True);self.assertEqual(failed['status'],'failed')
        self.assertIn('complete packet',failed['matrices'][0]['errors'][0])

    def test_matrix_known_field_fixture_inventory_must_equal_archived_bytes(self):
        self.known_field();(self.field_fixture/'save007/user.dat').write_bytes(b'different archived fixture')
        path,value,directory=self.matrix()
        self.assertEqual(audit(directory,True)['status'],'passed')
        failed=report([path],[],True);self.assertEqual(failed['status'],'failed')
        self.assertIn('fixture differs from archived',failed['matrices'][0]['errors'][0])

    def test_matrix_known_field_archive_and_case_declaration_cannot_disappear(self):
        from game_test_inputs import canonical,digest
        self.known_field();path,matrix,directory=self.matrix()
        snapshot_path=self.root/'input-snapshot/inputs.json'
        manifest_path=self.root/'input-snapshot/files/matrix/manifest.json'
        original_snapshot=json.loads(snapshot_path.read_text());original_plan=json.loads(manifest_path.read_text())
        changes=(lambda plan,snapshot:plan['cases'][0].pop('known_field_contract'),
                 lambda plan,snapshot:plan['cases'][0].update(known_field_contract=None),
                 lambda plan,snapshot:plan['cases'][0].pop('save_fixture'),
                 lambda plan,snapshot:snapshot.update(files=[r for r in snapshot['files']
                    if r['name']!='cases/trial/known_field_contract.json']))
        for change in changes:
            snapshot=copy.deepcopy(original_snapshot);plan=copy.deepcopy(original_plan);change(plan,snapshot)
            manifest_path.write_text(json.dumps(plan))
            for row in snapshot['files']:
                data=(self.root/'input-snapshot/files'/row['name']).read_bytes()
                row.update(bytes=len(data),sha256=digest(data))
            snapshot['total_bytes']=sum(row['bytes'] for row in snapshot['files'])
            snapshot.pop('content_sha256');snapshot['content_sha256']=digest(canonical(snapshot))
            snapshot_path.write_text(json.dumps(snapshot))
            matrix['input_snapshot']['sha256']=snapshot['content_sha256']
            matrix['runs'][0]['input_snapshot_sha256']=snapshot['content_sha256'];path.write_text(json.dumps(matrix))
            failed=report([path],[],True);self.assertEqual(failed['status'],'failed')
            self.assertIn('known-field',failed['matrices'][0]['errors'][0].lower())

    def test_required_coverage_and_failed_attempts_are_not_dropped(self):
        self.assertEqual(report([self.root], ['daybreak1'], True)['status'], 'passed')
        self.assertEqual(report([self.root], ['daybreak1', 'kyoto'], True)['missing_games'], ['kyoto'])
        value = report([self.root, self.root/'missing.json'], ['daybreak1'], True)
        self.assertEqual(value['status'], 'failed')
        self.assertEqual(len(value['runs']), 2)
        self.assertEqual(report([])['status'], 'failed')

    def test_cleanup_and_phase_failures_are_terminal(self):
        original = copy.deepcopy(self.result)
        for mutate in (lambda v:v.update(status='failed'), lambda v:v['cleanup'].update(saves_unchanged=False),
                       lambda v:v['cleanup'].update(errors=['partial detach']), lambda v:v['cleanup'].update(owned_process_exited=False),
                       lambda v:v['cleanup'].update(hooks_restored={}), lambda v:v['cleanup'].update(lifecycle_stopped_once_per_generation=False),
                       lambda v:v['cleanup'].update(save_isolation=dict(originals_restored=False)),
                       lambda v:v['phases'][0].update(status='running')):
            self.result = copy.deepcopy(original); mutate(self.result); self.write('result.json', self.result)
            self.assertEqual(audit(self.root, True)['status'], 'failed')

    def test_trace_tampering_and_missing_generation_refuse(self):
        original = copy.deepcopy(self.trace)
        for mutate in (lambda t:t.update(status='failed'), lambda t:t.update(game='kyoto'),
                       lambda t:t['identity'].update(creation_filetime=3), lambda t:t['identity']['modules'][0].update(base=300),
                       lambda t:t['summary'].update(verified_samples=999), lambda t:t['summary'].update(last={}),
                       lambda t:t['observations'][1]['evidence']['api']['observation']['updates'].update(count=0)):
            self.trace = copy.deepcopy(original); mutate(self.trace); self.write('before-reload.json', self.trace)
            self.assertEqual(audit(self.root, True)['status'], 'failed')
        self.result['state_traces'].pop(); self.write('result.json', self.result)
        self.assertEqual(audit(self.root, True)['status'], 'failed')

    def test_external_link_malformed_and_unknown_build_refuse(self):
        self.result['state_traces'][0]['receipt'] = '../outside.json'; self.write('result.json', self.result)
        self.assertIn('direct file', audit(self.root, True)['error'])
        self.result['inputs']['executable_sha256'] = '0'*64; self.write('result.json', self.result)
        self.assertEqual(audit(self.root)['status'], 'failed')
        self.write('result.json', None)
        self.assertEqual(audit(self.root)['status'], 'failed')

    def title_baseline(self):
        from title_phase import ENTRY,SIZE,BODY_SHA256
        return dict(pid=1,entry_rva=hex(ENTRY),bytes=SIZE,sha256=BODY_SHA256,verified=True)

    def scene_baseline(self,executable='kuro.exe'):
        from scene_loads import LOADERS
        _,entry,size,sha=LOADERS[executable]
        return dict(pid=1,entry_rva=hex(entry),bytes=size,sha256=sha,verified=True)

    def test_additional_native_bodies_require_linked_complete_restoration(self):
        self.result['samples']=[dict(api=dict(capabilities=dict(title_phase=True)))]
        self.write('result.json',self.result)
        self.assertEqual(audit(self.root)['status'],'failed')
        self.result['title_phase_baseline']=self.title_baseline()
        self.result['cleanup']['title_phase_restored']=self.title_baseline()
        self.write('result.json',self.result)
        self.assertEqual(audit(self.root)['status'],'passed')
        original=copy.deepcopy(self.result)
        for change in (dict(pid=99),dict(bytes=5),dict(sha256='0'*64),dict(verified=False)):
            self.result=copy.deepcopy(original);self.result['cleanup']['title_phase_restored'].update(change)
            self.write('result.json',self.result);self.assertEqual(audit(self.root)['status'],'failed')

    def test_title_gate_staleness_counter_mismatch_and_missing_input_refuse(self):
        def sample(phase,sequence):
            native=dict(stack_position=0,state_id=phase,requested_state_id=phase,frame_count=10)
            return dict(before=native,after=native,api=dict(native,frame_count=9,samples=sequence,age_milliseconds=1,update_thread=42))
        self.result['title_phase_baseline']=self.title_baseline()
        self.result['cleanup']['title_phase_restored']=self.title_baseline()
        self.result['scene_loader_baseline']=self.scene_baseline()
        self.result['cleanup']['scene_loader_restored']=self.scene_baseline()
        self.result['scene_preparation']=dict(kind='native-title-phase',
            gates=[dict(phase=p,observations=[sample(p,1),sample(p,2)]) for p in (6,13)],inputs=[dict(vk=13,held_ms=80)]*2)
        self.write('result.json',self.result);self.assertEqual(audit(self.root)['status'],'passed')
        original=copy.deepcopy(self.result)
        for mutate in (lambda p:p['inputs'].pop(),lambda p:p['gates'][0]['observations'][0]['api'].update(age_milliseconds=999),
                       lambda p:p['gates'][0]['observations'][0]['api'].update(frame_count=50),
                       lambda p:p['gates'][0]['observations'][1]['api'].update(samples=1)):
            self.result=copy.deepcopy(original);mutate(self.result['scene_preparation']);self.write('result.json',self.result)
            self.assertEqual(audit(self.root)['status'],'failed')

    def test_memory_gates_require_independent_application_copy_and_advancing_counter(self):
        profile=select_profile('daybreak2','core-lifecycle')
        self.result.update(game='daybreak2',state_traces=[],inputs=dict(executable_sha256=profile['sha256']))
        self.result['scene_loader_baseline']=self.scene_baseline('kuro2.exe')
        self.result['cleanup']['scene_loader_restored']=self.scene_baseline('kuro2.exe')
        def sample(phase,count):
            native=dict(stack_position=0,state_id=phase,requested_state_id=phase,frame_count=count)
            state=dict(state_id=4)
            return dict(before=native,after=native,application_state=state,
                        application_state_evidence=dict(before=dict(snapshot=state),api=state,after=dict(snapshot=state)))
        self.result['scene_preparation']=dict(kind='native-title-memory',
            gates=[dict(phase=p,observations=[sample(p,1),sample(p,2)]) for p in (6,13)],inputs=[dict(vk=13,held_ms=80)]*2)
        self.write('result.json',self.result);self.assertEqual(audit(self.root)['status'],'passed')
        original=copy.deepcopy(self.result)
        for mutate in (lambda p:p['gates'][0]['observations'][0].update(application_state=dict(state_id=3)),
                       lambda p:p['gates'][0]['observations'][1]['after'].update(frame_count=1),
                       lambda p:p['gates'][0]['observations'][0]['application_state_evidence'].update(api=dict(state_id=3))):
            self.result=copy.deepcopy(original);mutate(self.result['scene_preparation']);self.write('result.json',self.result)
            self.assertEqual(audit(self.root)['status'],'failed')

    def test_horizon_memory_gates_refuse_daybreak_phase_ids(self):
        from game_test_report import extra_native_evidence
        profile=select_profile('horizon','core-lifecycle')
        def sample(phase,count):
            native=dict(stack_position=0,state_id=phase,requested_state_id=phase,frame_count=count)
            state=dict(state_id=4)
            return dict(before=native,after=native,application_state=state,
                application_state_evidence=dict(before=dict(snapshot=state),api=state,after=dict(snapshot=state)))
        baseline=self.scene_baseline('kai.exe')
        value=dict(scene_loader_baseline=baseline,cleanup=dict(scene_loader_restored=baseline),
            scene_preparation=dict(kind='native-title-memory',gates=[dict(phase=p,observations=[sample(p,1),sample(p,2)]) for p in (7,14)],
                                   inputs=[dict(vk=13,held_ms=80)]*2))
        self.assertEqual(extra_native_evidence(value,dict(pid=1),profile),['scene_loader_restored'])
        value['scene_preparation']['gates'][0]['phase']=6
        with self.assertRaises(ValueError):extra_native_evidence(value,dict(pid=1),profile)

    def kyoto_route(self):
        profile=select_profile('kyoto','core-lifecycle')
        self.result.update(game='kyoto',state_traces=[],inputs=dict(executable_sha256=profile['sha256']))
        self.result['scene_loader_baseline']=self.scene_baseline('kyoto_xanadu.exe')
        self.result['cleanup']['scene_loader_restored']=self.scene_baseline('kyoto_xanadu.exe')
        def sample(phase,selection,main_selection,count):
            # Kyoto's controller has sixteen records, unlike the four-record
            # Daybreak/Horizon controllers. Exercise its highest accepted index.
            native=dict(stack_position=15,state_id=phase,requested_state_id=phase,
                        frame_count=count,selection_index=selection,main_selection_id=main_selection)
            state=dict(state_id=3)
            return dict(before=copy.deepcopy(native),after=copy.deepcopy(native),application_state=state,
                        application_state_evidence=dict(before=dict(snapshot=state),api=state,after=dict(snapshot=state)))
        self.result['scene_preparation']=dict(kind='native-title-memory',version=5,
            gates=[dict(phase=p,selection_index=s,main_selection_id=m,
                        observations=[sample(p,s,m,1),sample(p,s,m,2)])
                   for p,s,m in ((4,None,0),(8,1,None),(8,0,None))],
            inputs=[dict(vk=vk,held_ms=80) for vk in (13,87,13)])
        return copy.deepcopy(self.result)

    def test_kyoto_three_inputs_and_exact_selection_gates(self):
        original=self.kyoto_route();self.write('result.json',self.result)
        self.assertEqual(audit(self.root)['status'],'passed')
        changes=(lambda p:p.pop('version'),lambda p:p.update(version=4),
                 lambda p:p['inputs'].pop(),lambda p:p['gates'].pop(),
                 lambda p:p['inputs'][1].update(vk=13),lambda p:p['inputs'][1].update(held_ms=79),
                 lambda p:p['gates'][0].update(phase=6),
                 lambda p:p['gates'][0].update(selection_index=0),
                 lambda p:p['gates'][1].update(selection_index=True),
                 lambda p:p['gates'][1].update(selection_index=0),
                 lambda p:p['gates'][2].update(selection_index=1),
                 lambda p:p['gates'][0].pop('main_selection_id'),
                 lambda p:p['gates'][0].update(main_selection_id=1),
                 lambda p:p['gates'][0].update(main_selection_id=False),
                 lambda p:p['gates'][1].update(main_selection_id=0),
                 lambda p:p['gates'][0]['observations'][0]['before'].pop('selection_index'),
                 lambda p:p['gates'][0]['observations'][0]['before'].update(selection_index=0),
                 lambda p:p['gates'][0]['observations'][1]['after'].update(main_selection_id=1),
                 lambda p:p['gates'][0]['observations'][0]['before'].update(main_selection_id=False),
                 lambda p:p['gates'][1]['observations'][0]['before'].pop('main_selection_id'),
                 lambda p:p['gates'][1]['observations'][0]['before'].update(main_selection_id=0),
                 lambda p:p['gates'][1]['observations'][1]['after'].update(selection_index=0),
                 lambda p:p['gates'][1]['observations'][0]['before'].update(selection_index=True))
        for change in changes:
            self.result=copy.deepcopy(original);change(self.result['scene_preparation']);self.write('result.json',self.result)
            self.assertEqual(audit(self.root)['status'],'failed')

    def test_kyoto_gate_progress_application_and_loader_cleanup_refuse_drift(self):
        original=self.kyoto_route()
        changes=(lambda p:p['gates'][0]['observations'].pop(),
                 lambda p:p['gates'][0]['observations'][0]['before'].update(stack_position=16),
                 lambda p:p['gates'][0]['observations'][0]['before'].update(stack_position=-1),
                 lambda p:p['gates'][0]['observations'][0]['before'].update(stack_position=True),
                 lambda p:p['gates'][0]['observations'][1]['after'].update(frame_count=1),
                 lambda p:p['gates'][0]['observations'][1]['before'].update(frame_count=0),
                 lambda p:p['gates'][0]['observations'][1]['before'].update(stack_position=14),
                 lambda p:p['gates'][0]['observations'][0].update(application_state=dict(state_id=4)),
                 lambda p:p['gates'][0]['observations'][0]['application_state_evidence'].update(api=dict(state_id=4)))
        for change in changes:
            self.result=copy.deepcopy(original);change(self.result['scene_preparation']);self.write('result.json',self.result)
            self.assertEqual(audit(self.root)['status'],'failed')
        # Both samples can be internally consistent yet describe different native
        # records; an increasing counter alone cannot make that a stable gate.
        self.result=copy.deepcopy(original)
        for side in ('before','after'):
            self.result['scene_preparation']['gates'][0]['observations'][1][side]['stack_position']=14
        self.write('result.json',self.result);self.assertEqual(audit(self.root)['status'],'failed')
        for change in (dict(pid=2),dict(bytes=5),dict(sha256='0'*64),dict(verified=False)):
            self.result=copy.deepcopy(original);self.result['cleanup']['scene_loader_restored'].update(change)
            self.write('result.json',self.result);self.assertEqual(audit(self.root)['status'],'failed')
        self.result=copy.deepcopy(original);self.result['cleanup'].pop('scene_loader_restored')
        self.write('result.json',self.result);self.assertEqual(audit(self.root)['status'],'failed')
if __name__ == '__main__': unittest.main()
