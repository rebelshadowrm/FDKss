"""Saved audit summary boundaries; no process, game files or screenshots."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from game_test_summary import summarize,MAX_RUNS
from game_test_report import RUNNER_PHASES, audit as audit_receipt, phase_timings


def audit():
    rows=[dict(class_name='Class',name_hex='61',name_hash=123,update_flags=7),
          dict(class_name='Class',name_hex='61',name_hash=456,update_flags=0),
          dict(class_name='Other',name_hex='',name_hash=0,update_flags=0)]
    return dict(format='fdkss.game-test-report',version=1,status='passed',missing_games=[],matrices=[dict(receipt='matrix.json',status='passed',errors=[])],
        runs=[dict(receipt='trial/result.json',status='passed',game='ysxpn',scenario='core-lifecycle',cleanup_verified_in_receipt=True,
                   original_hex='private_original_bytes',lua_source='private_lua_source',identity=dict(pid=12345),
                   scene_actors=dict(observations=6,last=dict(actor_count=3,scene_count=1,actors=rows,atomic=False)),current_scene={})])


def runner_receipt(duration=1):
    phases = [dict(name=phase, elapsed_start=idx*duration, seconds=duration, status='passed')
              for idx, phase in enumerate(RUNNER_PHASES)]
    return dict(format='fdkss.live-integration', version=1, game='ysxpn', scenario='core-lifecycle',
                status='passed', seconds=len(phases)*duration, phases=phases)


class SummaryTests(unittest.TestCase):
    def test_monotonic_timing_requires_bounded_phases_in_order(self):
        valid = runner_receipt()
        valid['phases'][2]['elapsed_start'] -= 0.0001
        self.assertEqual(phase_timings(valid)['status'], 'recorded')
        for change, error in (
            (lambda value: value.update(seconds=float('nan')), 'finite'),
            (lambda value: value.update(seconds=4.9), 'extend beyond'),
            (lambda value: value['phases'][2].update(elapsed_start=1.8), 'overlap'),
            (lambda value: value['phases'][2].update(seconds=True), 'finite'),
            (lambda value: value['phases'][2].update(name=RUNNER_PHASES[0]), 'order'),
            (lambda value: value['phases'].pop(), 'all completed'),
            (lambda value: value['phases'][2].update(status='failed'), 'all completed'),
        ):
            with self.subTest(error=error):
                invalid = copy.deepcopy(valid)
                change(invalid)
                with self.assertRaisesRegex(ValueError, error):
                    phase_timings(invalid)

    def test_failed_partial_and_legacy_receipts_preserve_timing_scope(self):
        failed = runner_receipt()
        failed.update(status='failed', error={'type': 'KeyboardInterrupt'})
        failed['phases'][1].update(status='running', completed_utc='observed')
        failed['phases'] = failed['phases'][:2] + failed['phases'][-1:]
        self.assertEqual([row['status'] for row in phase_timings(failed)['phases']], ['passed', 'interrupted', 'passed'])

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'result.json'
            path.write_text(json.dumps(failed), encoding='utf8')
            result = audit_receipt(path, with_timings=True)
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(result['phase_timings']['runner_status'], 'failed')
            self.assertNotIn('phase_timings', audit_receipt(path))

            failed['phases'][1].pop('completed_utc')
            path.write_text(json.dumps(failed), encoding='utf8')
            self.assertEqual(audit_receipt(path, with_timings=True)['phase_timings']['status'], 'invalid')

        legacy = runner_receipt()
        legacy.pop('seconds')
        legacy['phases'] = [{key: row[key] for key in ('name', 'status')} for row in legacy['phases']]
        self.assertEqual(phase_timings(legacy), {'status': 'unavailable'})

    def test_timing_aggregates_are_opt_in_and_keep_failed_runs_separate(self):
        report = audit()
        base = report['runs'][0] | {'native_clock': {}, 'framework_timing': {}}
        fast = base | {'phase_timings': phase_timings(runner_receipt(1))}
        slow = base | {'phase_timings': phase_timings(runner_receipt(2))}
        failed = runner_receipt(2)
        failed['status'] = failed['phases'][-1]['status'] = 'failed'
        failed_row = base | {'status': 'failed', 'phase_timings': phase_timings(failed), 'error': 'cleanup failed'}
        report['runs'] = [fast, slow, failed_row, base]

        normal = summarize(report)
        self.assertNotIn('timings', normal)
        self.assertEqual(normal['runs'][0]['errors'], ['cleanup failed'])
        self.assertEqual(normal['evidence_trials']['native_clock'], 3)
        self.assertEqual(normal['evidence_trials']['framework_timing'], 3)
        result = summarize(report, max_rows=0, with_timings=True)
        timings = result['timings']
        self.assertEqual((timings['recorded'], timings['unavailable'], timings['invalid']), (3, 1, 0))
        self.assertEqual(result['runs'], [])
        failed_group, passed_group = timings['groups']
        self.assertEqual(failed_group['runner_status'], 'failed')
        self.assertEqual(failed_group['phases'][-1]['status'], 'failed')
        self.assertEqual(passed_group['runner'], {
            'samples': 2, 'minimum_seconds': 6, 'median_seconds': 9, 'maximum_seconds': 12,
        })
        self.assertEqual([row['name'] for row in passed_group['phases']], list(RUNNER_PHASES))

    def test_invalid_timing_fails_only_the_requested_timing_summary(self):
        report = audit()
        report['runs'][0]['phase_timings'] = {'status': 'invalid', 'error': 'x'*1000}
        self.assertEqual(summarize(report)['status'], 'passed')
        result = summarize(report, with_timings=True)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['timings']['invalid'], 1)
        self.assertEqual(result['runs'][0]['timings_status'], 'invalid')
        self.assertEqual(len(result['runs'][0]['timings_error']), 256)

    def test_spatial_summary_keeps_counts_without_individual_components(self):
        a=audit();a['runs'][0]['scene_actor_spatial']=dict(last=dict(actor_count=50,scene_count=1,actors='private_spatial_values'))
        value=summarize(a)
        self.assertEqual(value['runs'][0]['scene_actor_spatial'],dict(available=True,stored_references=50,scenes=1))
        self.assertNotIn('private_spatial_values',json.dumps(value));self.assertEqual(value['evidence_trials']['scene_actor_spatial'],1)
        a['runs'][0]['scene_actor_spatial']['last']=None
        self.assertEqual(summarize(a)['runs'][0]['scene_actor_spatial'],dict(available=False))
        a['runs'][0]['scene_actor_spatial']['last']=dict(actor_count=True,scene_count=1)
        with self.assertRaises(ValueError):summarize(a)

    def test_metadata_summary_retains_layout_without_dumping_strings(self):
        a=audit();a['runs'][0]['scene_actor_metadata']=dict(last=dict(actor_count=2730,scene_count=14,string_hashes=[False,False],actors=[dict(strings='private_metadata')]))
        value=summarize(a)
        self.assertEqual(value['runs'][0]['scene_actor_metadata'],dict(available=True,stored_references=2730,scenes=14,string_hashes=[False,False]))
        self.assertNotIn('private_metadata',json.dumps(value));self.assertEqual(value['evidence_trials']['scene_actor_metadata'],1)
        a['runs'][0]['scene_actor_metadata']['last']['string_hashes']=[False]*100
        with self.assertRaises(ValueError):summarize(a)
    def test_allowlisted_aggregates_and_no_raw_sources_or_instance_names(self):
        a=audit();before=copy.deepcopy(a);v=summarize(a);self.assertEqual(a,before)
        self.assertEqual((v['trials'],v['passed'],v['failed']),(1,1,0));self.assertEqual(v['games'],{'ysxpn':1})
        self.assertEqual(v['runs'][0]['receipt'],'trial/result.json');self.assertTrue(v['runs'][0]['cleanup_verified_in_receipt'])
        c=v['runs'][0]['scene_actors'];self.assertEqual((c['stored_references'],c['named_references'],c['distinct_nonempty_names'],c['duplicate_nonempty_names']),(3,2,1,1))
        self.assertEqual((c['classes'],c['distinct_flag_values'],c['name_bytes_min'],c['name_bytes_max']),(2,2,0,1))
        text=json.dumps(v)
        for token in ('private_original_bytes','private_lua_source','12345','name_hex','name_hash'):self.assertNotIn(token,text)
        self.assertEqual(v['evidence_trials'],{'current_scene':1,'scene_actors':1})

    def test_nil_and_available_empty_remain_distinct(self):
        a=audit();a['runs'][0]['scene_actors']['last']=None
        self.assertEqual(summarize(a)['runs'][0]['scene_actors'],dict(available=False))
        a['runs'][0]['scene_actors']['last']=dict(actor_count=0,scene_count=1,actors=[],atomic=False)
        v=summarize(a)['runs'][0]['scene_actors'];self.assertTrue(v['available']);self.assertEqual(v['stored_references'],0)

    def test_recursive_inventory_counts_without_emitting_class_names(self):
        a=audit();a['runs'][0]['scene_inventory']=dict(last=dict(actor_count=1970,scene_count=83,classes=[dict(class_name='private_class',count=1970)]))
        v=summarize(a);self.assertEqual(v['runs'][0]['scene_inventory'],dict(available=True,stored_references=1970,scenes=83,classes=1))
        self.assertNotIn('private_class',json.dumps(v))
        a['runs'][0]['scene_inventory']['last']=None;self.assertEqual(summarize(a)['runs'][0]['scene_inventory'],dict(available=False))

    def test_failed_trials_matrices_and_missing_coverage_never_become_passed(self):
        for mutate in (lambda a:a.update(status='failed'),lambda a:a['runs'][0].update(status='failed'),
                       lambda a:a['matrices'][0].update(status='failed'),lambda a:a.update(missing_games=['sky1'])):
            a=audit();mutate(a);self.assertEqual(summarize(a)['status'],'failed')
        a=audit();a['runs'][0]['status']='failed';v=summarize(a)
        self.assertEqual((v['passed'],v['failed']),(0,1));self.assertEqual(v['games'],{});self.assertEqual(v['evidence_trials'],{})

    def test_error_text_and_count_are_bounded(self):
        a=audit();a['status']='failed';a['runs'][0].update(status='failed',errors=['x'*10000]*10)
        v=summarize(a)['runs'][0];self.assertEqual(len(v['errors']),8);self.assertEqual(v['errors_omitted'],2);self.assertTrue(all(len(e)==256 for e in v['errors']))

    def test_bounded_format_and_unknown_status_refuse(self):
        for mutate in (lambda a:a.update(format='other'),lambda a:a.update(version=2),lambda a:a.update(status='running'),
                       lambda a:a.update(runs=[a['runs'][0]]*(MAX_RUNS+1)),lambda a:a['runs'][0].update(status='unknown')):
            a=audit();mutate(a)
            with self.assertRaises(ValueError):summarize(a)
        a=audit();a['runs']=[];self.assertEqual(summarize(a)['status'],'failed')

    def test_display_limit_keeps_all_totals_and_prioritizes_failures(self):
        a=audit();a['runs']*=40;a['runs'].append(dict(receipt='failed/result.json',status='failed',errors=['missing receipt']))
        a['status']='failed';v=summarize(a,max_rows=1)
        self.assertEqual((v['trials'],v['passed'],v['failed'],v['runs_omitted']),(41,40,1,40))
        self.assertEqual(v['runs'][0]['receipt'],'failed/result.json');self.assertEqual(v['games'],{'ysxpn':40})
        self.assertEqual(summarize(a,max_rows=0)['runs'],[])
        for bad in (True,-1,65,1.5):
            with self.assertRaises(ValueError):summarize(a,max_rows=bad)


if __name__=='__main__':unittest.main()
