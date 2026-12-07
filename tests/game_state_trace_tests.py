"""Synthetic recorder contracts: no game files, memory access, input or launches."""
import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from application_state import ObservationTransition
from game_state_trace import checked_sample, record, validate_options
from run_game_tests import select_profile
from runtime_status import STATUS_LUA, STATE_LUA,CURRENT_SCENE_LUA


class Clock:
    def __init__(self): self.now = 0
    def __call__(self): return self.now
    def sleep(self, seconds): self.now += seconds


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.profile = select_profile('daybreak1', 'core-lifecycle')
        self.identity = dict(pid=123, creation_filetime=456, path='synthetic', sha256=self.profile['sha256'],
                             modules=[dict(path='synthetic/fdkss.dll', base=100, disk_sha256='a'*64)])
        self.clock = Clock()

    def sample(self, count=1, state=2, owner=10):
        return dict(api=dict(observation=dict(updates=dict(count=count, thread=owner)),
                             application_state=dict(snapshot=None if state is None else dict(state_id=state)),
                             application_viewport=dict(snapshot=None)))

    def scene_sample(self,count,value,state=2):
        sample=self.sample(count,state)
        snapshot=None if value is None else dict(kind='name',value=value,atomic=False)
        sample['api']['current_scene']=dict(supported=True,available=snapshot is not None,snapshot=snapshot)
        return sample

    def test_scene_target_requires_consecutive_progress_and_combines_state(self):
        values=[self.scene_sample(1,None),self.scene_sample(2,'c0000',1),self.scene_sample(3,'c0000'),
            self.scene_sample(4,'e2000'),self.scene_sample(5,'c0000'),self.scene_sample(6,'c0000')]
        result=self.run_trace(values,samples=2,state_id=2,scene_identifier='c0000')
        self.assertEqual(result['status'],'passed');self.assertEqual(result['summary']['verified_samples'],6)
        self.assertEqual(result['summary']['last']['current_scene']['value'],'c0000')
        self.assertTrue(result['condition']['current_scene'])
        self.assertEqual(result['condition']['scene_identifier'],'c0000')
        self.assertEqual(result['summary']['consecutive_matches'],2)

    def test_scene_gap_missing_schema_and_unmatched_deadline(self):
        result=self.run_trace([self.scene_sample(1,'c0000'),ObservationTransition('scene replaced'),
            self.scene_sample(2,'c0000'),self.scene_sample(3,'c0000')],samples=2,scene_identifier='c0000')
        self.assertEqual(result['status'],'passed');self.assertEqual(len(result['gaps']),1)
        for bad in [self.sample(),self.scene_sample(1,'c0000')]:
            if 'current_scene' in bad['api']:bad['api']['current_scene']['snapshot']['atomic']=0
            self.assertEqual(self.run_trace([bad],with_current_scene=True)['status'],'failed')
        self.clock=Clock()
        result=self.run_trace([self.scene_sample(i,'wrong') for i in range(1,10)],samples=2,timeout=.6,scene_identifier='c0000')
        self.assertEqual(result['status'],'failed');self.assertEqual(result['error']['type'],'TimeoutError')
        result=self.run_trace([self.scene_sample(1,None),self.scene_sample(2,None)],samples=2,with_current_scene=True)
        self.assertEqual(result['status'],'passed')

    def test_scene_options_refuse_unsupported_or_invalid_targets_without_queries(self):
        for game in ('sky1','sky2'):
            profile=select_profile(game,'core-lifecycle')
            with self.assertRaises(ValueError):
                record(profile,lambda:self.fail('identity queried'),lambda:self.fail('sample queried'),with_current_scene=True)
            with self.assertRaises(ValueError):
                checked_sample(profile,lambda _:self.fail('query'),lambda:self.fail('framework'),lambda _:self.fail('scalar'),True)
        for value in ('',False,1,'x'*32,'bad\n','bad\0','\u2603'):
            with self.assertRaises(ValueError):validate_options(2,1,.1,None,self.profile,scene_identifier=value)
        with self.assertRaises(ValueError):validate_options(2,1,.1,None,self.profile,with_current_scene=1)
        result=self.run_trace([self.sample(1),self.sample(2)],samples=2)
        self.assertEqual(set(result['condition']),{'state_id','consecutive_samples'})
        self.assertNotIn('current_scene',result['summary']['last'])

    def test_nordics_path_conditions_use_their_own_bound(self):
        for game in ('ysx','ysxpn'):
            profile=select_profile(game,'core-lifecycle')
            validate_options(2,1,.1,None,profile,scene_identifier='scene/a0000.json')
            validate_options(2,1,.1,None,profile,scene_identifier='x'*255)
            with self.assertRaises(ValueError):validate_options(2,1,.1,None,profile,scene_identifier='x'*256)

    def test_scene_checked_copies_refuse_stable_mismatch_and_detect_transition(self):
        profile=self.profile;scene=dict(kind='name',value='c0000',atomic=False)
        status=dict(build_sha256=profile['sha256'],capabilities=dict(update_source='fdk.framework.frame',
            engine_properties=False,actor_api=False,vm_api=False,application_state=True,application_viewport=False,current_scene=True),
            updates=dict(source='fdk.framework.frame',count=2,thread=10,delta_seconds=.016),mods=[])
        def checked(before,api,after):
            scenes=iter([before,after])
            def scalar(kind):return next(scenes) if kind=='current_scene' else dict(snapshot=dict(state_id=2))
            def query(code):return json.dumps(status if code==STATUS_LUA else api if code==CURRENT_SCENE_LUA else dict(state_id=2))
            return checked_sample(profile,query,lambda:dict(owner_thread=10,entry_jump=True,original_tail_matches=True),scalar,True)
        self.assertEqual(checked(scene,scene,scene)['api']['current_scene']['snapshot'],scene)
        self.assertIsNone(checked(None,None,None)['api']['current_scene']['snapshot'])
        other=dict(scene,value='e2000')
        with self.assertRaises(AssertionError):checked(scene,other,scene)
        with self.assertRaises(ObservationTransition):checked(scene,other,other)

    def run_trace(self, values, **options):
        iterator = iter(values)
        def sample():
            value = next(iterator)
            if isinstance(value, Exception): raise value
            return value
        return record(self.profile, lambda: copy.deepcopy(self.identity), sample,
                      clock=self.clock, sleep=self.clock.sleep, **options)

    def test_matching_progress_and_copied_summary(self):
        result = self.run_trace([self.sample(1), self.sample(2), self.sample(3)])
        self.assertEqual(result['status'], 'passed')
        self.assertEqual(result['summary']['verified_samples'], 3)
        self.assertEqual(len(result['transitions']), 1)
        self.assertEqual(result['identity'], self.identity)

    def test_condition_requires_consecutive_progressing_samples(self):
        result = self.run_trace([self.sample(1, 1), self.sample(2, 4), self.sample(3, 1),
                                 self.sample(4, 4), self.sample(5, 4)], samples=2, state_id=4)
        self.assertEqual(result['status'], 'passed')
        self.assertEqual(result['summary']['verified_samples'], 5)
        self.assertEqual(len(result['transitions']), 4)

    def test_gap_resets_condition_and_retains_reason(self):
        result = self.run_trace([self.sample(1), ObservationTransition('changed stack'),
                                 self.sample(2), self.sample(3)], samples=2, state_id=2)
        self.assertEqual(result['status'], 'passed')
        self.assertEqual(result['summary']['verified_samples'], 3)
        self.assertEqual(result['gaps'][0]['reason'], 'changed stack')

    def test_mismatch_is_terminal_never_retried(self):
        result = self.run_trace([AssertionError('independent mismatch'), self.sample(1)])
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['error']['type'], 'AssertionError')
        self.assertEqual(result['summary']['verified_samples'], 0)
        self.assertEqual(result['gaps'], [])

    def test_stalled_updates_never_satisfy_condition(self):
        result = self.run_trace([self.sample(5)]*10, samples=2, timeout=.6)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['error']['type'], 'TimeoutError')

    def test_owner_change_and_regression_refuse(self):
        for value in (self.sample(2, owner=11), self.sample(0)):
            result = self.run_trace([self.sample(1), value], samples=2)
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(result['error']['type'], 'AssertionError')

    def test_creation_and_module_changes_refuse_even_on_gap(self):
        for gap in (False, True):
            changed = copy.deepcopy(self.identity)
            changed['modules'][0]['base'] += 1
            identities = iter([self.identity, self.identity, changed])
            def sample():
                if gap: raise ObservationTransition('state changed')
                return self.sample()
            result = record(self.profile, lambda: next(identities), sample)
            self.assertEqual(result['status'], 'failed')
            self.assertIn('identity changed', result['error']['message'])
        result = self.run_trace([], expected_creation=789)
        self.assertEqual(result['status'], 'failed')
        self.assertIn('creation time', result['error']['message'])

    def test_no_module_no_query_and_deadline_after_slow_sample(self):
        self.identity['modules'] = []
        result = self.run_trace([])
        self.assertEqual(result['status'], 'failed')
        self.assertIn('does not attach', result['error']['message'])
        self.identity['modules'] = ['synthetic']
        count = 0
        def sample():
            nonlocal count
            count += 1
            self.clock.now += .6
            return self.sample(count)
        result = record(self.profile, lambda: self.identity, sample, samples=2, timeout=1,
                        clock=self.clock, sleep=self.clock.sleep)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['error']['type'], 'TimeoutError')

    def test_bounds_and_profile_specific_conditions(self):
        for game, valid, invalid in (('daybreak1', 7, 8), ('daybreak2', 5, 6),
                                    ('kyoto', 5, 6), ('horizon', 5, 6), ('ysx', 11, 12), ('ysxpn', 11, 12)):
            profile = select_profile(game, 'core-lifecycle')
            validate_options(2, 1, .1, valid, profile)
            with self.assertRaises(ValueError): validate_options(2, 1, .1, invalid, profile)
        for game in ('sky1', 'sky2'):
            with self.assertRaises(ValueError): validate_options(2, 1, .1, 0, select_profile(game, 'core-lifecycle'))
        for args in ((1, 1, .1), (121, 1, .1), (2, float('nan'), .1), (2, 61, .1), (2, 1, 0)):
            with self.assertRaises(ValueError): validate_options(*args, None, self.profile)

    def checked(self, game, *, before=None, after=None, api_state=None, owner=10, tail=True):
        profile = select_profile(game, 'core-lifecycle')
        supported = profile['family'] != 'sky'
        source = 'fdk.framework.frame' if supported else 'fdk.application.update'
        caps = dict(update_source=source, engine_properties=profile['actor_api'], actor_api=profile['actor_api'],
                    vm_api=profile['actor_api'], application_state=supported, application_viewport=game=='kyoto')
        status = dict(build_sha256=profile['sha256'], capabilities=caps,
                      updates=dict(count=3, thread=owner, source=source, delta_seconds=.016), mods=['Synthetic'])
        reads = iter([dict(snapshot=before), dict(snapshot=after)])
        viewport = dict(x=0, y=0, width=800, height=600)
        def scalar(kind): return next(reads) if kind == 'application_state' else dict(snapshot=viewport)
        def query(code):
            return json.dumps(status if code == STATUS_LUA else api_state if code == STATE_LUA else viewport)
        return checked_sample(profile, query, lambda: dict(owner_thread=10, entry_jump=True, original_tail_matches=tail), scalar)

    def test_all_eight_use_only_accepted_copies(self):
        for game in ('sky1', 'sky2', 'ysx', 'ysxpn', 'daybreak1', 'daybreak2', 'kyoto', 'horizon'):
            result = self.checked(game)
            self.assertFalse(result['atomic'])
            self.assertEqual(result['api']['application_state']['supported'], game not in ('sky1', 'sky2'))
            self.assertEqual(result['api']['application_viewport']['supported'], game == 'kyoto')

    def test_transient_and_stable_disagreement_have_different_outcomes(self):
        with self.assertRaises(ObservationTransition):
            self.checked('ysx', before=dict(state_id=1), after=dict(state_id=2), api_state=dict(state_id=2))
        with self.assertRaises(AssertionError):
            self.checked('ysx', before=dict(state_id=1), after=dict(state_id=1), api_state=dict(state_id=2))
        for kwargs in (dict(owner=99), dict(tail=False)):
            with self.assertRaises(AssertionError): self.checked('horizon', **kwargs)


if __name__ == '__main__': unittest.main()
