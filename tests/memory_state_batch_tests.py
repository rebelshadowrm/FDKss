"""Synthetic external batches: no game, console, window or original bytes."""
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT/'tools'))
import memory_state_batch as batch
from memory_state_tests import application_data, data, timed_data, idn, record, GAMES
from passive_game_report_tests import Clock
from run_game_tests import select_profile


def plan(games=GAMES, checks=2, budget=30):
    sessions = []
    for game in games:
        profile = select_profile(game, 'core-lifecycle'); value = data(game)
        condition = dict(map_id=value['field']['map_id']) if game.startswith('sky') else dict(state_id=1, scene_identifier=value['current_scene']['value'])
        rows = [dict(name=f'check-{i}', limits=batch.options(profile, **({} if i == 0 else condition)), source_trace_sha256=None) for i in range(checks)]
        sessions.append(dict(name=game, game=game, identity=idn(game), checks=rows))
    return dict(format='fdkss.memory-state-batch-plan', version=1, budget_seconds=budget, sessions=sessions)


def write(path, value):
    path.write_bytes(batch.encoded(value, batch.MAX_BYTES))


def execute(value, output, identify=None, read=None, clock=None):
    clock = clock or Clock()
    return batch.run(value, output, identify or (lambda s: copy.deepcopy(s['identity'])),
                     read or (lambda s: data(s['game'])), clock=clock, sleep=clock.sleep)


class MemoryBatchTests(unittest.TestCase):
    def test_nordics_batch_reuses_copy_definitions_and_dispatches_version_three(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            game = 'ysxpn'
            trace_path = root/'clock.json'
            write(trace_path,record(game,read=lambda:application_data(game),application_timing=True))
            profile,checks,_ = batch.checked_inputs(game,[trace_path])
            self.assertIs(checks[0]['limits']['application_timing'],True)
            with self.assertRaises(ValueError):
                batch.checked_inputs(game,[trace_path],application_timing=False)
            value = plan((game,))
            value['sessions'][0]['checks'][1] = dict(checks[0],name='clock')
            clock = Clock()
            def pair(session,limits):
                self.assertIs(limits['application_timing'],True)
                copy = application_data(session['game'])
                return copy,copy
            output = root/'mixed'
            result = batch.run(value,output,lambda session:session['identity'],lambda session:data(session['game']),
                               read_pair_check=pair,clock=clock,sleep=clock.sleep)
            self.assertEqual(result['status'],'passed')
            self.assertEqual(batch.audit(output)['status'],'passed')
            self.assertEqual([json.loads((output/row['receipt']).read_bytes())['version'] for row in result['checks']],[1,3])

    def test_mixed_legacy_clock_checks_dispatch_selected_fields_without_modules(self):
        value=plan(('daybreak1','daybreak2','horizon','kyoto'));calls=[];pair_calls=[];clock=Clock()
        for session in value['sessions']:
            session['checks'][1]['limits']=batch.options(select_profile(session['game'],'core-lifecycle'),framework_timing=True)
        def read_check(session,limits):
            enabled=limits.get('framework_timing',False);calls.append((session['game'],enabled))
            self.assertFalse(enabled);return data(session['game'])
        def read_pair(session,limits):
            self.assertIs(limits.get('framework_timing'),True);pair_calls.append(session['game'])
            return timed_data(session['game']),timed_data(session['game'])
        with tempfile.TemporaryDirectory() as temp,patch.dict(sys.modules,{'console':None}):
            output=Path(temp)/'mixed';result=batch.run(value,output,lambda s:copy.deepcopy(s['identity']),None,
                read_check=read_check,read_pair_check=read_pair,clock=clock,sleep=clock.sleep)
            self.assertEqual(result['status'],'passed');checked=batch.audit(output)
            self.assertEqual(checked['status'],'passed');self.assertEqual(checked['stored_observations'],16)
            self.assertEqual([json.loads((output/r['receipt']).read_text(encoding='utf8'))['version'] for r in result['checks']],[1,2]*4)
            self.assertEqual(set(calls),{('daybreak1',False),('daybreak2',False),('horizon',False),('kyoto',False)})
            self.assertEqual(pair_calls,['daybreak1','daybreak1','daybreak2','daybreak2','horizon','horizon','kyoto','kyoto'])
            self.assertTrue(all(not r['attachment_observed'] for r in checked['checks']))

    def test_reused_clock_definition_preserved_and_explicit_override_refuses(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'clock.json';write(path,record('daybreak1',read=lambda:timed_data('daybreak1'),framework_timing=True))
            profile,checks,pins=batch.checked_inputs('daybreak1',[path])
            self.assertIs(checks[0]['limits']['framework_timing'],True)
            value=batch.prepare(profile,checks,lambda:idn('daybreak1'));self.assertEqual(value['sessions'][0]['checks'],checks)
            for flag in (False,True):
                with self.assertRaises(ValueError):batch.checked_inputs('daybreak1',[path],framework_timing=flag)
            with self.assertRaises(ValueError):batch.checked_inputs('daybreak2',[path])

    def test_clock_batch_plan_refuses_unproved_profiles_or_nonboolean_flags_before_access(self):
        for game in GAMES:
            for flag in (True,1,False):
                if type(flag) is bool and (not flag or game in ('daybreak1','daybreak2','horizon','kyoto')):
                    _,checks,_=batch.checked_inputs(game,[],framework_timing=flag)
                    self.assertEqual('framework_timing' in checks[0]['limits'],flag)
                else:
                    with self.assertRaises(ValueError):batch.checked_inputs(game,[],framework_timing=flag)

    def test_all_eight_complete_ordered_stored_batches_without_rpc_or_modules(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(sys.modules, {'console': None}), \
             patch('ctypes.WinDLL', create=True, side_effect=AssertionError('Process opened')):
            root = Path(temp)/'batch'; result = execute(plan(), root); checked = batch.audit(root)
            self.assertEqual(result['status'], 'passed'); self.assertEqual(checked['status'], 'passed')
            self.assertEqual(checked['sessions'], 8); self.assertEqual(len(checked['checks']), 16)
            self.assertEqual(checked['stored_observations'], 32)
            self.assertFalse(checked['native_api_tested']); self.assertFalse(checked['owner_progress_tested'])
            self.assertTrue(all(not row['attachment_observed'] for row in checked['checks']))

    def test_prepare_copies_only_definitions_and_requires_two_fresh_equal_identities(self):
        for game in GAMES:
            with tempfile.TemporaryDirectory() as temp:
                source = Path(temp)/'old.json'; old_identity = idn(game); old_identity['pid'] += 1000
                old = record(game, identify=lambda: copy.deepcopy(old_identity)); write(source, old)
                profile, checks, pins = batch.checked_inputs(game, [source]); current = idn(game)
                identify = unittest.mock.Mock(return_value=current)
                value = batch.prepare(profile, checks, identify, expected_pid=current['pid'], expected_creation=current['creation_filetime'])
                self.assertEqual(identify.call_count, 2); self.assertEqual(value['sessions'][0]['identity'], current)
                self.assertNotEqual(value['sessions'][0]['identity']['pid'], old['identity']['pid'])
                self.assertEqual(value['sessions'][0]['checks'][0]['limits'], old['limits'])
                self.assertEqual(pins[0][1], checks[0]['source_trace_sha256'])
                current['creation_filetime'] += 1
                self.assertNotEqual(value['sessions'][0]['identity'], current)

    def test_prepare_refuses_bad_definitions_before_any_provider_and_shared_identity_race(self):
        p = select_profile('sky1', 'core-lifecycle'); read = unittest.mock.Mock(side_effect=AssertionError('Opened'))
        for checks in ([], [dict(name='../bad', limits=batch.options(p), source_trace_sha256=None)]):
            with self.assertRaises(ValueError):batch.prepare(p, checks, read)
        read.assert_not_called()
        shared = idn('sky1'); calls = [0]
        def identify():
            calls[0] += 1
            if calls[0] == 2:shared['creation_filetime'] += 1
            return shared
        with self.assertRaises(ValueError):batch.prepare(p, plan(('sky1',))['sessions'][0]['checks'], identify)

    def test_stale_pin_and_between_check_attachment_change_stop_without_replay(self):
        for change_after in (1, 6):
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)/'out'; value = plan(('sky1',)); calls = [0]
                def identify(session):
                    calls[0] += 1; observed = copy.deepcopy(session['identity'])
                    if calls[0] >= change_after:observed['creation_filetime'] += 1
                    return observed
                result = execute(value, root, identify=identify)
                self.assertEqual(result['status'], 'failed'); self.assertEqual(batch.audit(root)['status'], 'failed')
                self.assertEqual(len(result['checks']), 1 if change_after == 1 else 2)
                trace = json.loads((root/result['checks'][-1]['receipt']).read_text())
                self.assertEqual(trace['status'], 'refused')
        with tempfile.TemporaryDirectory() as temp:
            value = plan(('kyoto',)); root = Path(temp)/'out'; calls = [0]
            def identify(session):
                calls[0] += 1; observed = copy.deepcopy(session['identity'])
                if calls[0] >= 6:
                    from passive_game_report_tests import identity
                    observed['modules'] = identity('kyoto')['modules']
                return observed
            self.assertEqual(execute(value, root, identify=identify)['status'], 'failed')

    def test_aggregate_budget_clips_next_trace_and_late_file_completion_cannot_pass(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'out'; value = plan(('sky1',), budget=.35); clock = Clock()
            result = execute(value, root, clock=clock)
            self.assertEqual(result['status'], 'timed-out'); self.assertEqual(len(result['checks']), 2)
            self.assertLess(result['checks'][1]['timeout_seconds'], .2)
            self.assertEqual(batch.audit(root)['status'], 'failed')
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'out'; clock = Clock(); original = batch.exclusive
            def exclusive(path, raw):
                original(path, raw)
                if path.name.startswith('trace-'):clock.now += 1
            with patch.object(batch, 'exclusive', side_effect=exclusive):
                result = execute(plan(('sky2',), checks=1, budget=.5), root, clock=clock)
            self.assertEqual(result['status'], 'timed-out')

    def test_read_refusal_interrupt_and_unmet_condition_remain_failed(self):
        for error in (ValueError('bad layout'), OSError('unreadable'), KeyboardInterrupt()):
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)/'out'
                result = execute(plan(('kyoto',)), root, read=lambda s: (_ for _ in ()).throw(error))
                self.assertEqual(result['status'], 'interrupted' if isinstance(error, KeyboardInterrupt) else 'failed')
                self.assertEqual(batch.audit(root)['status'], 'failed'); self.assertEqual(len(result['checks']), 1)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'out'; value = plan(('sky1',), checks=1); value['sessions'][0]['checks'][0]['limits']['map_id'] = 'other-map'
            self.assertEqual(execute(value, root)['status'], 'failed'); self.assertEqual(batch.audit(root)['status'], 'failed')

    def test_invalid_manifest_and_existing_output_refuse_before_process_or_new_writes(self):
        original = plan(('sky1',)); variants = []
        for key, bad in [('budget_seconds', True), ('budget_seconds', float('inf')), ('version', True), ('sessions', [])]:
            value = copy.deepcopy(original); value[key] = bad; variants.append(value)
        value = copy.deepcopy(original); value['sessions'] *= 2; variants.append(value)
        value = copy.deepcopy(original); value['sessions'][0]['identity']['sha256'] = 'a'*64; variants.append(value)
        value = copy.deepcopy(original); value['sessions'][0]['checks'][0]['limits']['state_id'] = 1; variants.append(value)
        value = copy.deepcopy(original); value['sessions'][0]['checks'][0]['name'] = '../escape'; variants.append(value)
        variants.append(plan(checks=16))
        variants.append(plan(('sky1',), checks=17))
        for value in variants:
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)/'new'; provider = unittest.mock.Mock(side_effect=AssertionError('Opened'))
                with self.assertRaises(ValueError):execute(value, root, identify=provider)
                provider.assert_not_called(); self.assertFalse(root.exists())
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); provider = unittest.mock.Mock(side_effect=AssertionError('Opened'))
            with self.assertRaises(ValueError):execute(original, root, identify=provider)
            provider.assert_not_called(); self.assertEqual(list(root.iterdir()), [])

    def test_source_failures_duplicates_wrong_game_and_overrides_refuse(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); path = root/'source.json'; write(path, record('sky1'))
            for game, sources, kwargs in [('sky2',[path],{}),('sky1',[path,path],{}),('sky1',[path],dict(samples=2))]:
                with self.assertRaises(ValueError):batch.checked_inputs(game, sources, **kwargs)
            failed = record('sky1'); failed['status'] = 'timed-out'; write(path, failed)
            with self.assertRaises(ValueError):batch.checked_inputs('sky1', [path])

    def test_saved_corruption_missing_children_and_false_native_claims_refuse(self):
        mutations = [lambda v:v.update(native_api_tested=True), lambda v:v.update(planned_checks=True),
                     lambda v:v['checks'].pop(), lambda v:v['checks'].append(copy.deepcopy(v['checks'][0])),
                     lambda v:v['checks'][0].update(receipt='../elsewhere.json'), lambda v:v.update(seconds=.01),
                     lambda v:v['checks'][0].update(timeout_seconds=61), lambda v:v.update(manifest_sha256='0'*64)]
        for mutate in mutations:
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)/'out'; value = execute(plan(('sky1',)), root); mutate(value); write(root/'result.json', value)
                self.assertEqual(batch.audit(root)['status'], 'failed')
        for operation in ('missing', 'changed'):
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)/'out'; value = execute(plan(('kyoto',)), root); child = root/value['checks'][0]['receipt']
                if operation == 'missing':child.unlink()
                else:child.write_bytes(child.read_bytes()+b' ')
                self.assertEqual(batch.audit(root)['status'], 'failed')

    def test_child_definition_identity_and_duplicate_copy_refuse_even_with_updated_hash(self):
        for operation in ('identity', 'definition', 'duplicate'):
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)/'out'; value = execute(plan(('sky1',)), root)
                row = value['checks'][1]; child = root/row['receipt']; trace = json.loads(child.read_text())
                if operation == 'identity':trace['identity']['pid'] += 1
                elif operation == 'definition':trace['limits']['interval_seconds'] = .1
                else:trace = json.loads((root/value['checks'][0]['receipt']).read_text())
                write(child, trace); row['sha256'] = batch.hashlib.sha256(child.read_bytes()).hexdigest(); write(root/'result.json', value)
                self.assertEqual(batch.audit(root)['status'], 'failed')

    def test_offline_cli_plans_never_open_process_or_write(self):
        with tempfile.TemporaryDirectory() as temp, patch('ctypes.WinDLL', create=True, side_effect=AssertionError('Opened')):
            root = Path(temp); manifest = root/'plan.json'; write(manifest, plan())
            for args in [['run',str(manifest),'--plan','--output',str(root/'new')]] + \
                        [['prepare','--game',game,'--plan','--output',str(root/'new')] for game in GAMES]:
                with patch.object(sys, 'argv', ['batch']+args), redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(batch.main(), 0); self.assertEqual(json.loads(output.getvalue())['status'], 'planned')
                self.assertFalse((root/'new').exists())

    def test_saved_reread_races_and_oversize_manifest_refuse(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'out'; execute(plan(('sky1',)), root); original = batch.load; counts = {}
            def load(path, **kwargs):
                value, digest = original(path, **kwargs); counts[str(path)] = counts.get(str(path), 0)+1
                if path.name == 'trace-001.json' and counts[str(path)] == 2:digest = '0'*64
                return value, digest
            with patch.object(batch, 'load', side_effect=load):self.assertEqual(batch.audit(root)['status'], 'failed')
            (root/'manifest.json').write_bytes(b' '*(batch.PLAN_BYTES+1))
            self.assertEqual(batch.audit(root)['status'], 'failed')

    def test_batch_cannot_start_a_check_with_less_than_minimum_budget(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'out'; result = execute(plan(('sky1',), budget=.25), root)
            self.assertEqual(result['status'], 'timed-out'); self.assertEqual(len(result['checks']), 1)
            self.assertEqual(batch.audit(root)['status'], 'failed')


if __name__ == '__main__':
    unittest.main()
