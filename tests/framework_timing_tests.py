"""Generated stored Framework fields and independent sampling; no game required."""
import copy
import argparse
import hashlib
import json
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
import framework_timing as timing
from application_state import ObservationTransition
from run_game_tests import select_profile
parser=argparse.ArgumentParser(add_help=False);parser.add_argument('--library',type=Path)
parser.add_argument('--contract-tool', type=Path)
options,remaining=parser.parse_known_args()


def snapshot(game='daybreak2'):
    capacity=30 if game=='horizon' else 16
    return dict(clamped_step_seconds=-0.,scaled_step_seconds=.125,smoothed_step_seconds=.25,
                time_scale=2.,history_next=capacity-1,history_count=capacity,atomic=False)


class Memory:
    base=0x140000000;root=0x200000000
    def __init__(self,game='daybreak2', *, external=False):
        profile=select_profile(game,'core-lifecycle')
        own = timing.profile_check(profile, external=external)
        root,table,_,_=timing.layout(profile, external=external)
        clamped,scaled,history,capacity=timing.field_layout(profile, external=external)
        self.pointers={self.base+root:self.root,self.root:self.base+table}
        self.raw={self.root+history:struct.pack('<2I',capacity-1,capacity)}
        if own.get('has_capacity_word'):
            self.raw[self.root+history] += struct.pack('<I', capacity)
        if clamped is None:clamped=own['ring']+4*(capacity-2)
        if clamped+4==scaled:self.raw[self.root+clamped]=struct.pack('<4f',-0.,.125,.25,2.)
        else:
            self.raw[self.root+clamped]=struct.pack('<f',-0.)
            if 'scale' in own:
                self.raw[self.root+scaled]=struct.pack('<3f',.125,.25,4.)
                self.raw[self.root+own['scale']]=struct.pack('<f',2.)
            else:
                self.raw[self.root+scaled]=struct.pack('<3f',.125,.25,2.)
    def pointer(self,at):return self.pointers[at]
    def read(self,at,n):return self.raw[at][:n]


class FrameworkTimingTests(unittest.TestCase):
    def setUp(self):self.profile=select_profile('daybreak2','core-lifecycle')

    def test_sky_external_scope_bounds_ring_reads_and_pins_scale(self):
        for game, capacity, ring, history in (('sky1', 2, 0x40, 0x4c), ('sky2', 15, 0x44, 0x84)):
            profile = select_profile(game, 'core-lifecycle')
            memory = Memory(game, external=True)
            with self.subTest(game=game):
                self.assertNotIn(game, timing.PROFILES)
                with self.assertRaises(ValueError):
                    timing.read(memory, profile)
                self.assertEqual(timing.bits(timing.read(memory, profile, external=True), profile, external=True),
                                 struct.pack('<4f2I', -0., .125, .25, 2., capacity-1, capacity))
                tail = struct.pack('<I', capacity) if game == 'sky2' else b''
                address = memory.root + history
                for cursor, count, slot in ((1, 1, 0), (0, capacity, capacity-1)):
                    memory.raw[address] = struct.pack('<2I', cursor, count) + tail
                    memory.raw[memory.root + ring + 4*slot] = struct.pack('<f', .5)
                    value = timing.read(memory, profile, external=True)
                    self.assertEqual(value['clamped_step_seconds'], .5)
                for cursor, count in ((0, 0), (0, 1)):
                    memory.raw[address] = struct.pack('<2I', cursor, count) + tail
                    with self.assertRaises(ObservationTransition):
                        timing.read(memory, profile, external=True)
                memory.pointers[memory.root] += 8
                with self.assertRaisesRegex(ValueError, 'root/table differs'):
                    timing.read(memory, profile, external=True)

    def test_sky2_external_capacity_and_separate_scale_are_bracketed(self):
        profile = select_profile('sky2', 'core-lifecycle')
        cases = ((0x84, 1, '<3I', (14, 15, 14), ValueError, 'capacity differs'),
                 (0x84, 2, '<3I', (14, 15, 14), ValueError, 'capacity differs'),
                 (0x84, 2, '<3I', (0, 15, 15), ObservationTransition, 'sources changed'),
                 (0x40, 2, '<f', (-0.,), ObservationTransition, 'sources changed'))
        for at, attempt, layout, values, error, message in cases:
            with self.subTest(at=at, attempt=attempt, values=values):
                memory = Memory('sky2', external=True)
                original, seen = memory.read, 0

                def read(address, size):
                    nonlocal seen
                    if address == memory.root + at:
                        seen += 1
                        if seen == attempt:
                            return struct.pack(layout, *values)
                    return original(address, size)

                memory.read = read
                with self.assertRaisesRegex(error, message):
                    timing.read(memory, profile, external=True)

    def test_compiled_contracts_match_independent_profiles(self):
        if options.contract_tool is None:
            self.skipTest('Windows Framework timing fixture executable required')
        from verify_framework_restoration import PROFILES as core_profiles

        result = subprocess.run([str(options.contract_tool), '--contract-manifest'], check=True,
                                capture_output=True, text=True, timeout=10)
        manifest = json.loads(result.stdout)
        self.assertEqual(set(manifest), {'version', 'value_bytes', 'profiles'})
        self.assertEqual((manifest['version'], manifest['value_bytes']), (1, struct.calcsize('<4f2I')))
        profiles = {row['sha256']: row for row in manifest['profiles']}
        self.assertEqual(len(manifest['profiles']), len(timing.PROFILES))
        self.assertEqual(set(profiles), {row['sha256'] for row in timing.PROFILES.values()})
        for game, profile in timing.PROFILES.items():
            root, table, one, pins = timing.layout(profile)
            clamped, scaled, history, capacity = timing.field_layout(profile)
            frame = profile.get('owned_frame', 0)
            # Kyoto's frame body is checked by the owned bridge. The other
            # native body pins are present in the compiled timing contract.
            expected = dict(sha256=profile['sha256'], root=root, table=table,
                            owner=core_profiles[profile['executable']]['owner'], one=one,
                            clamped=0 if clamped is None else clamped, scaled=scaled,
                            history=history, capacity=capacity, half=profile.get('half', 0),
                            ring=profile.get('ring', 0), double_one=profile.get('double_one', 0), frame=frame,
                            bodies=[list(pin) for pin in pins if pin[0] != frame])
            with self.subTest(game=game):
                self.assertEqual(profiles[profile['sha256']], expected)

    def test_external_capture_verifies_originals_at_both_ends_without_query(self):
        from unittest.mock import MagicMock
        for game in ('daybreak1','daybreak2','horizon'):
            profile=select_profile(game,'core-lifecycle');memory=Memory(game);context=MagicMock();context.__enter__.return_value=memory
            with patch('game_live_backend.ProfileProcess',return_value=context) as process,patch.object(timing,'verify_originals') as verify:
                held=timing.capture(12,profile)
                process.assert_called_once_with(12,profile);self.assertEqual(verify.call_count,2)
                self.assertEqual(timing.bits(held,profile),timing.bits(snapshot(game),profile))
                clamped=timing.field_layout(profile)[0]
                memory.raw[memory.root+clamped]=struct.pack('<4f',1.,1.,1.,1.)
                self.assertEqual(timing.bits(held,profile),timing.bits(snapshot(game),profile));context.__exit__.assert_called_once()
            with patch('game_live_backend.ProfileProcess',return_value=context),patch.object(timing,'verify_originals',side_effect=[None,ValueError('Late body change')]):
                with self.assertRaises(ValueError):timing.capture(12,profile)
        with patch('game_live_backend.ProfileProcess') as process:
            with self.assertRaises(ValueError):timing.capture(12,select_profile('sky1','core-lifecycle'))
            process.assert_not_called()

    def test_kyoto_raw_step_comes_from_last_populated_slot_only(self):
        profile=select_profile('kyoto','core-lifecycle')
        memory=Memory('kyoto');root=memory.root;reads=[];original=memory.read
        def read(address,size):
            reads.append(address)
            return original(address,size)
        memory.read=read
        for slot,count,last in ((0,16,15),(1,1,0),(8,16,7)):
            memory.raw[root+0x84]=struct.pack('<2I',slot,count)
            latest=root+0x40+4*last;memory.raw[latest]=struct.pack('<f',-0.)
            reads.clear()
            result=timing.read(memory,profile)
            self.assertEqual(timing.bits(result,profile)[:4],struct.pack('<f',-0.))
            self.assertEqual(reads.count(latest),2)
        for slot,count in ((0,0),(5,6)):
            memory.raw[root+0x84]=struct.pack('<2I',slot,count);reads.clear()
            with self.assertRaises(ObservationTransition):timing.read(memory,profile)
            self.assertEqual(reads,[root+0x84])
            with self.assertRaises(ValueError):timing.validate(dict(snapshot(),history_next=slot,history_count=count),profile)
        memory.raw[root+0x84]=struct.pack('<2I',16,16)
        with self.assertRaises(ValueError):timing.read(memory,profile)

    def test_kyoto_original_and_owned_frame_guards(self):
        profile=select_profile('kyoto','core-lifecycle')
        own=timing.profile_check(profile);base=Memory.base
        entry=base+own['owned_frame'];trampoline=base+0x1000000;relay=trampoline+19
        module=base+0x2000000;destination=module+0x1000
        data={entry:b'original',base+own['one']:struct.pack('<f',1.),base+own['double_one']:struct.pack('<d',1.)}
        pins=[(0x4f7f10,8,hashlib.sha256(b'original').hexdigest())]
        process=SimpleNamespace(base=base,read=lambda address,size:data[address][:size],
            modules=[dict(name='fdkss.dll',base=module,size=0x10000)],
            in_executable_image=lambda address,image:address==destination and image==module)
        absolute=b'\xff\x25\0\0\0\0'
        code=b'origi'+absolute+struct.pack('<Q',entry+5)+absolute+struct.pack('<Q',destination)
        with patch.dict(timing.PROFILES,{'kyoto':dict(own,pins=pins)}):
            timing.verify_originals(process,profile)
            with self.assertRaisesRegex(ValueError,'No active'):
                timing.verify_originals(process,profile,attached=True)
            patch_bytes=b'\xe9'+struct.pack('<i',relay-entry-5)
            data[entry]=patch_bytes+b'nal';data[trampoline]=code
            with self.assertRaises(ValueError):timing.verify_originals(process,profile)
            self.assertEqual(timing.verify_originals(process,profile,attached=True),(relay,code))
            for offset in (0,5,11,19,25):
                data[trampoline]=code[:offset]+bytes([code[offset]^1])+code[offset+1:]
                with self.assertRaises(ValueError):timing.verify_originals(process,profile,attached=True)
            data[trampoline]=code;data[entry]=patch_bytes+b'zzz'
            with self.assertRaises(ValueError):timing.verify_originals(process,profile,attached=True)
            data[entry]=patch_bytes+b'nal';process.modules*=2
            with self.assertRaisesRegex(ValueError,'loaded FDKss'):
                timing.verify_originals(process,profile,attached=True)

    def test_owned_exact_fields_signed_zero_and_full_finite_scale_range(self):
        value=timing.read(Memory(),self.profile);self.assertEqual(value,snapshot())
        self.assertEqual(timing.bits(value)[:4],struct.pack('<f',-0.))
        for scale in (-100.,-0.,0.,1.,struct.unpack('<f',bytes.fromhex('ffff7f7f'))[0]):
            value=snapshot();value['time_scale']=scale;held=timing.validate(value);value['time_scale']=9.
            self.assertEqual(held['time_scale'],scale)
        for game in ('daybreak1','daybreak2','horizon'):
            profile=select_profile(game,'core-lifecycle');memory=Memory(game)
            self.assertEqual(timing.bits(timing.read(memory,profile),profile),timing.bits(snapshot(game),profile))
            _,table,_,_=timing.layout(profile);other=timing.TABLE if game=='daybreak1' else timing.PROFILES['daybreak1']['table']
            memory.pointers[memory.root]=memory.base+other
            self.assertNotEqual(table,other)
            with self.assertRaises(ValueError):timing.read(memory,profile)

    def test_schema_wrong_tags_nonfinite_and_non_float32_refuse(self):
        for key in timing.FLOATS:
            for bad in (True,1,'1',float('nan'),float('inf'),.1,1e100):
                value=snapshot();value[key]=bad
                with self.subTest(key=key,bad=bad),self.assertRaises(ValueError):timing.validate(value)
        for key,bad in [('history_next',16),('history_count',17),('history_next',-1),('history_count',True),('history_next',1.)]:
            value=snapshot();value[key]=bad
            with self.assertRaises(ValueError):timing.validate(value)
        for value in (None,[],dict(snapshot(),atomic=0),dict(snapshot(),pointer=123)):
            with self.assertRaises(ValueError):timing.validate(value)

    def test_source_root_table_and_signed_zero_transitions_are_explicit(self):
        for source in ('root','table','float','history'):
            p=Memory();calls=[0]
            if source in ('root','table'):
                at=p.base+timing.ROOT if source=='root' else p.root;old=p.pointer
                def pointer(address):
                    if address==at:
                        calls[0]+=1
                        if calls[0]>1:return old(address)+8
                    return old(address)
                p.pointer=pointer
            else:
                at=p.root+(0x34 if source=='float' else 0x88);old=p.read
                def read(address,n):
                    if address==at:
                        calls[0]+=1
                        if calls[0]>1:return struct.pack('<4f',0.,.125,.25,2.) if source=='float' else struct.pack('<2I',0,16)
                    return old(address,n)
                p.read=read
            with self.subTest(source=source),self.assertRaises(ObservationTransition):timing.read(p,self.profile)
        p=Memory();p.pointers[p.root]+=8
        with self.assertRaises(ValueError):timing.read(p,self.profile)
        p=Memory();p.pointers[p.base+timing.ROOT]=0
        with self.assertRaises(ValueError):timing.read(p,self.profile)

    def test_unsupported_build_refuses_before_read_query_or_process(self):
        for game in ('sky1','sky2','ysx','ysxpn'):
            profile=select_profile(game,'core-lifecycle')
            with self.assertRaises(ValueError):timing.bracket(12,profile,lambda:self.fail('queried'))
            with self.assertRaises(ValueError):timing.read(None,profile)
        with self.assertRaises(ValueError):timing.read(None,dict(self.profile,sha256='0'*64))
        from application_timing import profile_check
        with self.assertRaises(ValueError):profile_check(self.profile)

    def test_complete_constructor_producer_and_constant_guard(self):
        body=b'synthetic code';pins=[(0x100,len(body),hashlib.sha256(body).hexdigest())]
        for bad in ('none','body','constant'):
            p=SimpleNamespace(base=0x140000000,read=lambda at,n: (b'bad' if bad=='body' else body) if at==0x140000100 else struct.pack('<f',2. if bad=='constant' else 1.))
            with patch.object(timing,'PINS',pins):
                if bad=='none':timing.verify_originals(p,self.profile)
                else:
                    with self.assertRaises(ValueError):timing.verify_originals(p,self.profile)

    def test_horizon_median_guard_and_history_bounds_stay_profile_specific(self):
        profile=select_profile('horizon','core-lifecycle');base=Memory.base
        half=timing.profile_check(profile)['half'];one=timing.profile_check(profile)['one'];body=b'horizon producer'
        pins=[(0x100,len(body),hashlib.sha256(body).hexdigest())]
        for factor in (.5,1.):
            data={base+0x100:body,base+half:struct.pack('<f',factor),base+one:struct.pack('<f',1.)}
            process=SimpleNamespace(base=base,read=lambda at,n:data[at][:n])
            with patch.dict(timing.PROFILES,{'horizon':dict(timing.PROFILES['horizon'],pins=pins)}):
                if factor==.5:timing.verify_originals(process,profile)
                else:
                    with self.assertRaisesRegex(ValueError,'median constant'):timing.verify_originals(process,profile)
        value=snapshot('horizon');self.assertEqual(timing.validate(value,profile),value)
        for bad_profile in (None,self.profile,dict(profile,sha256='0'*64)):
            with self.assertRaises(ValueError):timing.validate(value,bad_profile)
        for key,number in [('history_count',31),('history_next',30)]:
            with self.assertRaises(ValueError):timing.validate(dict(value,**{key:number}),profile)

    def test_sampler_matching_mismatch_error_and_late_pin_change_always_join(self):
        for mode in ('match','signed-zero-mismatch','query-error','read-error','late-pin-change','transition'):
            closed=[];verify_calls=[0];reads=[0]
            class Process:
                def __init__(self,*args):pass
                def __enter__(self):return self
                def __exit__(self,*args):closed.append(True)
            def verify(*args):
                verify_calls[0]+=1
                if mode=='late-pin-change' and verify_calls[0]==2:raise ValueError('changed code')
            def read(*args):
                reads[0]+=1
                if mode=='read-error':raise ValueError('unreadable')
                if mode=='transition' and reads[0]==1:raise ObservationTransition('changed source')
                return snapshot()
            def query():
                if mode=='read-error':self.fail('queried after failed source')
                if mode=='query-error':raise RuntimeError('failed query')
                value=snapshot()
                if mode=='signed-zero-mismatch':value['clamped_step_seconds']=0.
                return value
            with patch.dict(sys.modules,{'game_live_backend':SimpleNamespace(ProfileProcess=Process)}), \
                 patch.object(timing,'verify_originals',side_effect=verify),patch.object(timing,'read',side_effect=read):
                if mode in ('match','transition'):
                    packet=timing.bracket(12,self.profile,query);self.assertEqual(timing.validate_packet(packet),snapshot())
                else:
                    with self.assertRaises(timing.SamplingGap if mode=='signed-zero-mismatch' else RuntimeError if mode=='query-error' else ValueError):
                        timing.bracket(12,self.profile,query)
            self.assertEqual(closed,[True])

    def test_sampler_reads_publication_at_query_completion(self):
        profile=select_profile('horizon','core-lifecycle')
        previous=snapshot('horizon')
        published=dict(previous,clamped_step_seconds=.125,history_next=0)
        current=previous
        started,stop,waiting=threading.Event(),threading.Event(),threading.Event()
        events=iter((started,stop))
        sampler_threads=SimpleNamespace(Event=lambda:next(events),Thread=threading.Thread)

        def pause_before_next_sample(_):
            waiting.set()
            self.assertTrue(stop.wait(2))

        def query():
            nonlocal current
            self.assertTrue(waiting.wait(2))
            current=published
            return published

        class Process:
            def __init__(self,*args):pass
            def __enter__(self):return self
            def __exit__(self,*args):pass

        with patch.dict(sys.modules,{'game_live_backend':SimpleNamespace(ProfileProcess=Process)}), \
             patch.object(timing,'threading',sampler_threads), \
             patch.object(timing,'time',SimpleNamespace(monotonic=time.monotonic,sleep=pause_before_next_sample)), \
             patch.object(timing,'verify_originals') as verify, \
             patch.object(timing,'read',side_effect=lambda *args:current):
            packet=timing.bracket(12,profile,query)
        self.assertEqual(timing.validate_packet(packet,profile),published)
        self.assertEqual((packet['independent_samples'],packet['matching_index']),(2,1))
        self.assertEqual(verify.call_count,2)

    def test_strict_saved_packet_and_bounded_gap_do_not_infer_progress(self):
        v=snapshot();packet=dict(api=v,matching_native=copy.deepcopy(v),independent_samples=1,matching_index=0,atomic=False)
        self.assertEqual(timing.validate_packet(packet),v)
        for change in (dict(matching_index=True),dict(independent_samples=4097),dict(atomic=0)):
            with self.assertRaises(ValueError):timing.validate_packet(dict(packet,**change))
        other=dict(v,clamped_step_seconds=0.)
        with self.assertRaises(ValueError):timing.validate_packet(dict(packet,matching_native=other))
        gap=timing.SamplingGap(v,[dict(v,history_next=i) for i in range(16)])
        self.assertEqual(len(gap.evidence['last_distinct']),8);self.assertEqual(gap.evidence['independent_samples'],16)

    def test_status_capability_gate_exact_snapshot_and_signed_zero_wire(self):
        import runtime_status as status
        import json
        from passive_game_report_tests import GAMES
        for game in GAMES:
            profile=select_profile(game,'core-lifecycle');supported=game in ('daybreak1','daybreak2','horizon','kyoto');sky=profile['family']=='sky'
            source='fdk.application.update' if sky else 'fdk.framework.frame'
            observation=dict(build_sha256=profile['sha256'],capabilities=dict(update_source=source,
                engine_properties=sky,actor_api=sky,vm_api=sky,framework_timing=supported),
                updates=dict(source=source,count=1,thread=12,delta_seconds=.125),mods=['Probe'])
            calls=[]
            def query(text):
                calls.append(text)
                return json.dumps(observation if text==status.STATUS_LUA else snapshot(game))
            result=status.capture(query,profile,with_framework_timing=True)
            self.assertIs(result['framework_timing']['supported'],supported)
            self.assertEqual(len(calls),2 if supported else 1)
            if supported:self.assertEqual(timing.bits(result['framework_timing']['snapshot'],profile),timing.bits(snapshot(game),profile))
            observation['capabilities']['framework_timing']=not supported
            with self.assertRaises(ValueError):status.capture(query,profile,with_framework_timing=True)
        self.assertIn("t=t..'.0'",status.FRAMEWORK_TIMING_LUA)

    def test_shared_runner_three_phases_replay_and_require_separate_owner_progress(self):
        for game in ('daybreak1','daybreak2','horizon'):
            with self.subTest(game=game):
                self.profile=select_profile(game,'core-lifecycle')
                self.check_three_phases_replay_and_separate_owner_progress()

    def check_three_phases_replay_and_separate_owner_progress(self):
        import json
        import runtime_status as status
        from run_game_tests import Runner
        from game_test_report import framework_timing_evidence
        runner=object.__new__(Runner);runner.profile=self.profile;runner.repo=ROOT
        frame=dict(owner_thread=12,entry_jump=True,original_tail_matches=True)
        runner.backend=SimpleNamespace(child=SimpleNamespace(pid=12),framework=lambda:copy.deepcopy(frame))
        runner.result=dict(scenario='core-lifecycle',assertions=['independent-framework-timing-across-reload'],
                           samples=[dict(independent=frame)])
        count=[0]
        def run_command(args,limit):
            self.assertIn('--framework-timing',args);count[0]+=1
            observation=dict(build_sha256=self.profile['sha256'],capabilities=dict(update_source='fdk.framework.frame',
                engine_properties=False,actor_api=False,vm_api=False,framework_timing=True),
                updates=dict(source='fdk.framework.frame',count=count[0],thread=12,delta_seconds=.125),mods=['IntegrationProbe'])
            return json.dumps(status.capture(lambda text:json.dumps(observation if text==status.STATUS_LUA else snapshot(self.profile['id'])),
                                             self.profile,with_framework_timing=True))
        runner.run_command=run_command;runner.observe=lambda *args:None
        def poll(action,accept,timeout):
            for _ in range(4):
                value=action()
                if accept(value):return value
            raise TimeoutError('Synthetic bounded poll did not finish')
        runner.poll=poll
        def bracket(pid,profile,query):
            value=query()
            return dict(api=value,matching_native=copy.deepcopy(value),independent_samples=1,matching_index=0,atomic=False)
        with patch.object(timing,'bracket',side_effect=bracket):
            for label in ('startup','before-reload','after-reload'):runner.framework_timing_sample(label)
        self.assertEqual(framework_timing_evidence(runner.result,self.profile)['observations'],6)
        mutations=[lambda v:v['assertions'].clear(),lambda v:v['framework_timing_samples'].pop(),
            lambda v:v['framework_timing_samples'][0]['observations'][0]['comparison']['matching_native'].update(clamped_step_seconds=0.),
            lambda v:v['framework_timing_samples'][0]['observations'][0]['status']['framework_timing'].update(available=False),
            lambda v:v['framework_timing_samples'][1]['observations'][0]['updates'].update(count=1)]
        for mutate in mutations:
            value=copy.deepcopy(runner.result);mutate(value)
            with self.assertRaises(ValueError):framework_timing_evidence(value,self.profile)
        with self.assertRaises(ValueError):framework_timing_evidence(runner.result,select_profile('ysx','core-lifecycle'))

    def test_inspector_requests_timing_only_when_current_attachment_advertises_it(self):
        import inspector
        import runtime_status as status
        import json
        for advertised in (True,False,None):
            client=object.__new__(inspector.Client);client.profile=self.profile;client.pid=12;client.identity=dict(pid=12)
            caps=dict(update_source='fdk.framework.frame',engine_properties=False,actor_api=False,vm_api=False,
                      application_state=True,application_viewport=False,current_scene=True)
            if advertised is not None:caps['framework_timing']=advertised
            observation=dict(build_sha256=self.profile['sha256'],capabilities=caps,updates=dict(source='fdk.framework.frame',count=1,thread=12,delta_seconds=.125),mods=[])
            replies={status.STATUS_LUA:observation,status.STATE_LUA:dict(state_id=1),status.CURRENT_SCENE_LUA:None,
                     status.FRAMEWORK_TIMING_LUA:snapshot()};calls=[]
            def query(source):calls.append(source);return json.dumps(replies[source])
            client.query=query
            with patch.object(status,'process_identity',return_value=client.identity):value=client.runtime_status()
            self.assertEqual(status.FRAMEWORK_TIMING_LUA in calls,advertised is True)
            self.assertEqual('framework_timing' in value,advertised is True)

    @unittest.skipUnless(options.library,'Runtime library required for real Lua wire check')
    def test_real_lua_status_wire_preserves_float32_bits_and_integer_tags(self):
        import json
        from scene_actor_export_tests import ExportTests
        from live_actor_query_tests import lua
        from runtime_status import FRAMEWORK_TIMING_LUA
        ExportTests.setUpClass();vm=ExportTests();self.addCleanup(vm.doCleanups);vm.setUp()
        for number in (-0.,0.,1.,struct.unpack('<f',bytes.fromhex('01000000'))[0],struct.unpack('<f',bytes.fromhex('ffff7f7f'))[0]):
            value=snapshot();value['clamped_step_seconds']=number
            vm.query('fdk.framework_timing_snapshot=function() return '+lua(value)+' end')
            actual=json.loads(vm.query(FRAMEWORK_TIMING_LUA))
            self.assertEqual(timing.bits(actual),timing.bits(value));self.assertIs(type(actual['history_count']),int)


if __name__=='__main__':unittest.main(argv=[sys.argv[0],*remaining])
