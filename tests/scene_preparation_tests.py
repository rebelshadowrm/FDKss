"""Calibrated-input refusal contracts; no game or Windows input."""
import copy
from pathlib import Path
import sys,tempfile,unittest
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from scene_preparation import validate,prepare,prepare_kyoto
from run_game_tests import select_profile
from run_sky2_integration import inventory,tree_digest


class PreparationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.fixture=Path(temp.name)
        (self.fixture/'save.dat').write_bytes(b'synthetic fixture')
        self.profile=select_profile('daybreak1','core-lifecycle')
        self.calibration=dict(format='fdkss.scene-preparation',version=1,game='daybreak1',build_sha256=self.profile['sha256'],
            fixture_tree_sha256=tree_digest(inventory(self.fixture)),expected_scene_path='scene/c0000.json',
            title_wait_assumption_seconds=30,inter_input_seconds=1)

    def test_exact_copied_inputs_and_build_are_required(self):
        validate(self.calibration,self.profile,self.fixture,'scene/c0000.json')
        for mutate in (lambda v:v.update(build_sha256='0'*64),lambda v:v.update(expected_scene_path='other'),
                       lambda v:v.update(title_wait_assumption_seconds=0),lambda v:v.update(inter_input_seconds=float('nan')),
                       lambda v:v.update(arbitrary_keys=[13,13,13]),lambda v:v.update(fixture_tree_sha256='0'*64)):
            value=copy.deepcopy(self.calibration);mutate(value)
            with self.assertRaises(ValueError):validate(value,self.profile,self.fixture,'scene/c0000.json')
        (self.fixture/'save.dat').write_bytes(b'changed')
        with self.assertRaises(ValueError):validate(self.calibration,self.profile,self.fixture,'scene/c0000.json')

    def runner(self,states):
        keys=[];iterator=iter(states)
        return SimpleNamespace(result={},remaining=lambda:100,application_state_sample=lambda:next(iterator),
                               backend=SimpleNamespace(key=lambda vk,ms:keys.append((vk,ms)))),keys

    def test_exact_two_inputs_and_assumption_are_recorded(self):
        runner,keys=self.runner([dict(state_id=3),dict(state_id=3)]);delays=[]
        prepare(runner,self.calibration,delays.append)
        self.assertEqual(keys,[(13,80),(13,80)]);self.assertEqual(delays,[30,1])
        self.assertFalse(runner.result['scene_preparation']['menu_predicate_verified'])

    def test_changed_route_never_sends_further_input(self):
        for states,expected in (([dict(state_id=4)],[]),([dict(state_id=3),dict(state_id=4)],[(13,80)])):
            runner,keys=self.runner(states)
            with self.assertRaises(ValueError):prepare(runner,self.calibration,lambda seconds:None)
            self.assertEqual(keys,expected)

    def native_runner(self,values):
        runner,keys=self.runner([dict(state_id=3),dict(state_id=3)])
        samples=iter(values)
        runner.title_phase_sample=lambda:next(samples)
        runner.query=lambda source:'true'
        runner.result['optimizations']={}
        def poll(action,accept,timeout):
            for _ in range(8):
                value=action()
                if accept(value):return value
            raise TimeoutError('Synthetic gate did not advance')
        runner.poll=poll
        return runner,keys

    def phase(self,state,samples,age=1,thread=45):
        return dict(api=dict(state_id=state,requested_state_id=state,frame_count=2,
            samples=samples,age_milliseconds=age,update_thread=thread),before={},after={})

    def test_native_gates_require_fresh_advancing_independent_samples(self):
        value={k:v for k,v in self.calibration.items() if k not in ('title_wait_assumption_seconds','inter_input_seconds')}
        value.update(version=2,method='native-title-phase')
        validate(value,self.profile,self.fixture,'scene/c0000.json')
        runner,keys=self.native_runner([self.phase(3,1),self.phase(6,2),self.phase(6,3),
                                      self.phase(12,4),self.phase(13,5),self.phase(13,6)])
        prepare(runner,value,lambda seconds:self.fail('Native gate must not use calibrated sleeps'))
        self.assertEqual(keys,[(13,80),(13,80)])
        self.assertEqual([g['phase'] for g in runner.result['scene_preparation']['gates']],[6,13])
        self.assertTrue(runner.result['optimizations']['save_loading_safe']['verified'])

    def test_stale_stalled_and_wrong_native_phases_never_send_input(self):
        value=dict(self.calibration,version=2,method='native-title-phase')
        for samples in ([self.phase(6,1,age=1000)]*8,[self.phase(6,1)]*8,[self.phase(13,n) for n in range(8)]):
            runner,keys=self.native_runner(samples)
            with self.assertRaises(TimeoutError):prepare(runner,value,lambda seconds:None)
            self.assertEqual(keys,[])

    def test_daybreak2_uncached_memory_gates_and_changed_build_refusal(self):
        profile=select_profile('daybreak2','core-lifecycle')
        value={k:v for k,v in self.calibration.items() if k not in ('title_wait_assumption_seconds','inter_input_seconds')}
        value.update(version=3,method='native-title-memory',game='daybreak2',build_sha256=profile['sha256'])
        validate(value,profile,self.fixture,'scene/c0000.json')
        with self.assertRaises(ValueError):validate(value,self.profile,self.fixture,'scene/c0000.json')
        def memory(phase,count):
            native=dict(stack_position=0,state_id=phase,requested_state_id=phase,frame_count=count)
            return dict(before=native,after=native,application_state=dict(state_id=4),application_state_evidence={})
        runner,keys=self.native_runner([])
        iterator=iter([memory(3,1),memory(6,2),memory(6,3),memory(12,1),memory(13,2),memory(13,3)])
        runner.title_memory_sample=lambda:next(iterator)
        prepare(runner,value)
        self.assertEqual(keys,[(13,80),(13,80)])
        self.assertFalse(runner.result['scene_preparation']['title_api_supported'])
        for values in ([memory(6,2)]*8,[memory(13,n+1) for n in range(8)]):
            runner,keys=self.native_runner([]);iterator=iter(values);runner.title_memory_sample=lambda:next(iterator)
            with self.assertRaises(TimeoutError):prepare(runner,value)
            self.assertEqual(keys,[])
        runner,keys=self.native_runner([]);wrong=memory(6,1);wrong['application_state']=dict(state_id=3)
        runner.title_memory_sample=lambda:wrong
        with self.assertRaises(ValueError):prepare(runner,value)
        self.assertEqual(keys,[])

    def test_horizon_own_phases_path_and_version(self):
        profile=select_profile('horizon','core-lifecycle')
        value={k:v for k,v in self.calibration.items() if k not in ('title_wait_assumption_seconds','inter_input_seconds')}
        value.update(version=4,method='native-title-memory',game='horizon',build_sha256=profile['sha256'],expected_scene_path='scene/d6010.json')
        validate(value,profile,self.fixture,'scene/d6010.json')
        for changed in (dict(value,version=3),dict(value,expected_scene_path='scene/e2000.json'),dict(value,build_sha256='0'*64)):
            with self.assertRaises(ValueError):validate(changed,profile,self.fixture,'scene/d6010.json')
        def memory(phase,count):
            native=dict(stack_position=0,state_id=phase,requested_state_id=phase,frame_count=count)
            return dict(before=native,after=native,application_state=dict(state_id=4),application_state_evidence={})
        runner,keys=self.native_runner([])
        iterator=iter([memory(4,1),memory(7,2),memory(7,3),memory(13,1),memory(14,2),memory(14,3)])
        runner.title_memory_sample=lambda:next(iterator)
        prepare(runner,value,lambda seconds:self.fail('No calibrated sleeps for Horizon'))
        self.assertEqual(keys,[(13,80),(13,80)])
        self.assertEqual([g['phase'] for g in runner.result['scene_preparation']['gates']],[7,14])
        for values in ([memory(6,n+1) for n in range(8)],[memory(7,2)]*8):
            runner,keys=self.native_runner([]);iterator=iter(values);runner.title_memory_sample=lambda:next(iterator)
            with self.assertRaises(TimeoutError):prepare(runner,value)
            self.assertEqual(keys,[])


    def test_kyoto_distinct_confirmation_choice_gates(self):
        profile=select_profile('kyoto','core-lifecycle')
        calibration={k:v for k,v in self.calibration.items() if k not in ('title_wait_assumption_seconds','inter_input_seconds')}
        calibration.update(version=5,game='kyoto',method='native-title-memory',
            build_sha256=profile['sha256'],expected_scene_path='scene/d0052.json')
        validate(calibration,profile,self.fixture,'scene/d0052.json')
        with self.assertRaises(ValueError):validate(calibration,profile,self.fixture,'scene/c0000.json')
        def memory(phase,choice,count):
            native=dict(stack_position=0,state_id=phase,requested_state_id=phase,
                frame_count=count,selection_index=choice,main_selection_id=0 if phase==4 else None)
            return dict(before=native.copy(),after=native.copy(),application_state=dict(state_id=3))
        runner,keys=self.native_runner([])
        values=iter([memory(4,None,1),memory(4,None,2),memory(8,1,1),memory(8,1,2),
            memory(8,0,3),memory(8,0,4)])
        runner.title_memory_sample=lambda:next(values)
        prepare(runner,calibration,lambda seconds:self.fail('Kyoto gates must not sleep'))
        self.assertEqual(keys,[(13,80),(87,80),(13,80)])
        self.assertEqual([(g['phase'],g['selection_index']) for g in runner.result['scene_preparation']['gates']],[(4,None),(8,1),(8,0)])
        runner,keys=self.native_runner([])
        values=iter([memory(4,None,1),memory(4,None,2),memory(8,1,1),memory(8,1,2),memory(8,0,3),memory(8,0,4)])
        runner.title_memory_sample=lambda:next(values)
        calls=[]
        def dispatch(label):
            calls.append(label)
            return dict(pressed_flags=7,released_flags=8)
        prepare_kyoto(runner,dispatch=dispatch)
        self.assertEqual(keys,[])
        self.assertEqual(calls,['continue-known-copied-save','select-confirmation-yes','confirm-known-copied-save'])
        self.assertEqual(runner.result['scene_preparation']['input_method'],'protected-kyoto-dispatch')
        self.assertTrue(all(i['released_flags']==8 for i in runner.result['scene_preparation']['inputs']))
        # A phase match with wrong selection cannot confirm the save. No retries.
        for choice in (None,0,2):
            runner,keys=self.native_runner([])
            values=iter([memory(4,None,1),memory(4,None,2)]+[memory(8,choice,n+1) for n in range(8)])
            runner.title_memory_sample=lambda:next(values)
            with self.assertRaises(TimeoutError):prepare(runner,calibration)
            self.assertEqual(keys,[(13,80)])
        runner,keys=self.native_runner([])
        bad=memory(4,None,1);bad['application_state']=dict(state_id=4)
        runner.title_memory_sample=lambda:bad
        with self.assertRaises(ValueError):prepare(runner,calibration)
        self.assertEqual(keys,[])
        runner,keys=self.native_runner([])
        wrong=memory(4,None,1)
        for side in ('before','after'):wrong[side]['main_selection_id']=1
        runner.title_memory_sample=lambda:wrong
        with self.assertRaises(TimeoutError):prepare(runner,calibration)
        self.assertEqual(keys,[])
        runner,keys=self.native_runner([])
        missing=memory(4,None,1)
        for side in ('before','after'):del missing[side]['selection_index']
        runner.title_memory_sample=lambda:missing
        with self.assertRaises(TimeoutError):prepare(runner,calibration)
        self.assertEqual(keys,[])

if __name__=='__main__':unittest.main()
