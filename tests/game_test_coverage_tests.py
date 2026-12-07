"""Synthetic aggregate tests over the saved-auditor interfaces."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import game_test_coverage as coverage
from game_process_resources_tests import paired_capture, saved, timing_capture
from inspect_job_manager import SERIES_FORMAT, SERIES_SCOPE, plan, series_limits
from renderer_accounting_tests import receipt as renderer_receipt, series_receipt as renderer_series
from run_game_tests import select_profile


def owned(*rows):
    return dict(runs=list(rows),matrices=[])


def passive(*rows):
    return dict(batches=list(rows))


def stored(*rows):
    return dict(receipts=list(rows))


def owned_case(game, scenario='core-lifecycle', **features):
    return dict(status='passed',game=game,scenario=scenario,cleanup_verified_in_receipt=True,
                state_traces=[{'phase':'before-reload'}],**features)


def job_receipt(game):
    profile = plan(game)
    base = 0x140000000
    members = dict.fromkeys(profile['members'], 0)
    identity = dict(pid=23, creation_filetime=42, path='E:\\Games\\' + profile['executable'],
                    sha256=profile['executable_sha256'], image_base=base)
    return dict(format=SERIES_FORMAT, version=1, scope=SERIES_SCOPE, game=game, status='recorded',
                identity=identity, worker_body=dict(rva=profile['worker_rva'], **profile['worker_body']),
                started_utc='2026-01-01T00:00:00+00:00', completed_utc='2026-01-01T00:00:01+00:00',
                limits=series_limits(2, 50), manager=0x12340000, table=base+int(profile['table_rva'],16),
                attachments_before=[], attachments_after=[],
                samples=[dict(began_ns=0,ended_ns=1,raw_members=dict(members)),
                         dict(began_ns=50_000_001,ended_ns=50_000_002,raw_members=dict(members, pending_group_count_60=4))])


class CoverageTests(unittest.TestCase):
    def test_renderer_snapshot_and_series_views_are_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            sky = select_profile('sky1', 'core-lifecycle')
            horizon = select_profile('horizon', 'core-lifecycle')
            snapshot = saved(folder, 'sky', renderer_receipt(sky))
            series = saved(folder, 'horizon', renderer_series(horizon))
            result = coverage.collect([], [], [], renderer_accounting=[snapshot, series], required=list(coverage.RENDERER_VIEWS))
            self.assertEqual(result['status'], 'incomplete')
            self.assertEqual(result['renderer_accounting_coverage']['sky1'],
                             dict(snapshot_count=1, series_count=0, series_sample_count=0))
            self.assertEqual(result['renderer_accounting_coverage']['horizon'],
                             dict(snapshot_count=0, series_count=1, series_sample_count=3))
            self.assertEqual(result['missing_required']['sky1'], ['renderer-accounting-series'])
            self.assertEqual(result['missing_required']['horizon'], ['renderer-accounting-snapshot'])
            self.assertEqual(result['games']['horizon']['external_attachment'], [])
            self.assertNotIn('process_resource_coverage', result)

    def test_renderer_manifest_replays_eight_series_and_refuses_modified_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            arguments, receipts = [], []
            for game in coverage.profiles():
                profile = select_profile(game, 'core-lifecycle')
                path = saved(folder, game, renderer_series(profile))
                receipts.append(path)
                arguments.extend(['--renderer-accounting', str(path)])
            manifest = Path(folder) / 'renderer-manifest.json'
            argv = ['coverage', *arguments, '--require', 'renderer-accounting-series', '--save-manifest', str(manifest)]
            with patch.object(sys, 'argv', argv), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 0)
            original = output.getvalue()
            parsed = coverage.read_manifest(manifest)
            self.assertEqual(parsed['version'], 4)
            self.assertEqual(len(parsed['inputs'][coverage.RENDERER_LANE]), 8)
            self.assertEqual(parsed['inputs'][coverage.RESOURCE_LANE], [])
            with patch.object(sys, 'argv', ['coverage', '--manifest', str(manifest)]), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 0)
            self.assertEqual(output.getvalue(), original)
            receipts[0].write_text(receipts[0].read_text(encoding='utf-8') + '\n', encoding='utf-8')
            with patch.object(sys, 'argv', ['coverage', '--manifest', str(manifest)]), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 2)
            self.assertIn('changed since', output.getvalue())

    def test_renderer_lane_refuses_duplicate_partial_and_changed_audit_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = select_profile('sky2', 'core-lifecycle')
            value = renderer_series(profile)
            first = saved(folder, 'original', value)
            duplicate = saved(folder, 'copy', value)
            partial = saved(folder, 'partial', dict(value, status='interrupted'))
            result = coverage.collect([], [], [], renderer_accounting=[first, duplicate, partial])
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(result['renderer_accounting_coverage']['sky2']['series_count'], 1)
            self.assertIn('Duplicate renderer accounting', result['failed_receipts'][0]['error'])
            self.assertIn('Expected a complete renderer accounting series', result['failed_receipts'][1]['error'])
            with (patch('inspect_renderer_accounting.report', return_value=dict(status='passed', sha256='0' * 64)),
                  self.assertRaisesRegex(ValueError, 'bytes differ from the pinned audit input')):
                selection = dict(owned=[], passive=[], stored=[], renderer_accounting=[first])
                coverage.audit_selection(selection, {})

    def test_resource_receipts_supply_their_own_views(self):
        with tempfile.TemporaryDirectory() as folder:
            receipt, _ = timing_capture('sky1', context='both')
            selected = [saved(folder, 'sky1', receipt), saved(folder, 'horizon', paired_capture('horizon'))]
            required = ['process-resources', 'process-resources-window', 'process-resources-clock', 'external-no-module']
            result = coverage.collect([], [], [], resources=selected, required=required)
            self.assertEqual(result['status'], 'incomplete')
            resource_coverage = result['process_resource_coverage']
            self.assertEqual(resource_coverage['sky1'], dict(receipt_count=1, os_window_receipt_count=1, game_timing_receipt_count=1))
            self.assertEqual(resource_coverage['horizon'], dict(receipt_count=1, os_window_receipt_count=0, game_timing_receipt_count=0))
            self.assertEqual(result['missing_required']['sky1'], ['external-no-module'])
            self.assertEqual(result['missing_required']['horizon'],
                             ['process-resources-window', 'process-resources-clock', 'external-no-module'])
            self.assertEqual(result['games']['sky1']['external_attachment'], [])
            self.assertNotIn('job_manager_coverage', result)

    def test_renderer_resource_pairs_and_standalone_renderer_coverage(self):
        with tempfile.TemporaryDirectory() as folder:
            pair, _ = timing_capture('sky1', renderer_raws=('00' * 8, '01' * 8))
            first = saved(folder, 'pair', pair)
            counters = saved(folder, 'counters', paired_capture('horizon'))
            snapshot = saved(folder, 'snapshot', renderer_receipt(select_profile('horizon', 'core-lifecycle')))
            required = [coverage.RESOURCE_RENDERER_VIEW, 'renderer-accounting-snapshot']
            result = coverage.collect([], [], [], resources=[first, counters], renderer_accounting=[snapshot], required=required)
            self.assertEqual(result['status'], 'incomplete')
            self.assertEqual(result['missing_required']['sky1'], ['renderer-accounting-snapshot'])
            self.assertEqual(result['missing_required']['horizon'], [coverage.RESOURCE_RENDERER_VIEW])
            self.assertEqual(result['process_resource_coverage']['sky1'][coverage.RESOURCE_RENDERER_COUNT], 1)
            self.assertEqual(result['process_resource_coverage']['horizon'][coverage.RESOURCE_RENDERER_COUNT], 0)
            self.assertEqual(result['renderer_accounting_coverage']['sky1']['snapshot_count'], 0)
            self.assertEqual(result['renderer_accounting_coverage']['horizon']['snapshot_count'], 1)

            duplicate = saved(folder, 'duplicate', pair)
            pair['renderer_accounting']['after_wait'] = None
            missing = saved(folder, 'missing', pair)
            failed = coverage.collect([], [], [], resources=[first, duplicate, missing], required=required)
            self.assertEqual(failed['status'], 'failed')
            self.assertEqual(failed['process_resource_coverage']['sky1'][coverage.RESOURCE_RENDERER_COUNT], 1)
            self.assertEqual(len(failed['failed_receipts']), 2)
            self.assertIn('Duplicate process resource', failed['failed_receipts'][0]['error'])

    def test_renderer_resource_manifest_replays_all_eight_and_binds_pins(self):
        with tempfile.TemporaryDirectory() as folder:
            receipts = []
            for game in coverage.profiles():
                value, _ = timing_capture(game, renderer_raws=('00' * 8, '00' * 8), with_timing=False)
                receipts.append(saved(folder, game, value))
            options = [arg for path in receipts for arg in ('--resources', str(path))]
            manifest = Path(folder) / 'manifest.json'
            argv = ['coverage', *options, '--require', coverage.RESOURCE_RENDERER_VIEW, '--save-manifest', str(manifest)]
            with patch.object(sys, 'argv', argv), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 0)
            original = output.getvalue()
            reported = json.loads(original)['process_resource_coverage']
            self.assertTrue(all(rows[coverage.RESOURCE_RENDERER_COUNT] == 1 for rows in reported.values()))
            parsed = coverage.read_manifest(manifest)
            self.assertEqual(parsed['version'], 5)
            self.assertEqual(len(parsed['inputs'][coverage.RESOURCE_LANE]), 8)
            self.assertEqual(parsed['inputs'][coverage.RENDERER_LANE], [])
            with patch.object(sys, 'argv', ['coverage', '--manifest', str(manifest)]), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 0)
            self.assertEqual(output.getvalue(), original)
            wrong_version = saved(folder, 'wrong-version', dict(parsed, version=4))
            with self.assertRaisesRegex(ValueError, 'Invalid coverage manifest requirements'):
                coverage.read_manifest(wrong_version)
            receipts[0].write_bytes(receipts[0].read_bytes() + b'\n')
            with patch.object(sys, 'argv', ['coverage', '--manifest', str(manifest)]), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 2)
            self.assertIn('changed since', output.getvalue())

    def test_resource_manifest_replays_all_eight_and_refuses_changed_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            arguments, receipts = [], []
            for game in coverage.profiles():
                value, _ = timing_capture(game, context='both')
                path = saved(folder, game, value)
                receipts.append(path)
                arguments.extend(['--resources', str(path)])
            manifest = Path(folder) / 'resource-manifest.json'
            argv = ['coverage', *arguments, '--require', 'process-resources-clock', '--save-manifest', str(manifest)]
            with patch.object(sys, 'argv', argv), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 0)
            original = output.getvalue()
            parsed = coverage.read_manifest(manifest)
            self.assertEqual(parsed['version'], 3)
            self.assertEqual(len(parsed['inputs'][coverage.RESOURCE_LANE]), 8)
            self.assertEqual(parsed['inputs'][coverage.JOB_LANE], [])
            with patch.object(sys, 'argv', ['coverage', '--manifest', str(manifest)]), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 0)
            self.assertEqual(output.getvalue(), original)
            receipts[0].write_text(receipts[0].read_text(encoding='utf-8') + '\n', encoding='utf-8')
            with patch.object(sys, 'argv', ['coverage', '--manifest', str(manifest)]), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 2)
            self.assertIn('changed since', output.getvalue())

    def test_resource_audit_counts_unique_passes_and_checks_actual_pins(self):
        with tempfile.TemporaryDirectory() as folder:
            first, _ = timing_capture('sky2')
            path = saved(folder, 'first', first)
            duplicate = saved(folder, 'duplicate', first)
            first['game_timing']['after_wait']['ended_ns'] = first['samples'][1]['began_ns'] + 1
            bad = saved(folder, 'bad', first)
            result = coverage.collect([], [], [], resources=[path, duplicate, bad])
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(result['process_resource_coverage']['sky2']['receipt_count'], 1)
            self.assertEqual([row['evidence'] for row in result['failed_receipts']], ['process-resources'] * 2)
            self.assertIn('Duplicate process resource', result['failed_receipts'][0]['error'])
            self.assertIn('ordered inside the counter interval', result['failed_receipts'][1]['error'])
            with (patch('game_process_resources.audit', return_value=dict(status='passed', sha256='0' * 64)),
                  self.assertRaisesRegex(ValueError, 'bytes differ from the pinned audit input')):
                coverage.audit_selection(dict(owned=[], passive=[], stored=[], job_manager=[], resources=[path]), {})

    def test_job_manager_lane_checks_series_and_keeps_base_views_independent(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            jobs = []
            for game in ('sky1', 'horizon'):
                path = root / f'{game}.json'
                path.write_text(json.dumps(job_receipt(game)), encoding='utf-8')
                jobs.append(path)
            result = coverage.collect([], [], [], job_manager=jobs, required=[coverage.JOB_VIEW, 'passive-core'])
            self.assertEqual(result['status'], 'incomplete')
            self.assertEqual(result['job_manager_coverage']['sky1'], dict(receipt_count=1, sample_count=2))
            self.assertEqual(result['missing_required']['sky1'], ['passive-core'])
            self.assertEqual(result['missing_required']['sky2'], [coverage.JOB_VIEW, 'passive-core'])
            self.assertEqual(result['games']['horizon']['external_attachment'], [])
            changed = job_receipt('horizon')
            changed['samples'][1]['raw_members']['worker_mask_d0'] = True
            jobs[1].write_text(json.dumps(changed), encoding='utf-8')
            refused = coverage.collect([], [], [], job_manager=jobs, required=[coverage.JOB_VIEW])
            self.assertEqual(refused['status'], 'failed')
            self.assertEqual(refused['job_manager_coverage']['horizon']['sample_count'], 0)
            self.assertEqual(refused['failed_receipts'][0]['evidence'], 'job-manager')
            self.assertIn('width', refused['failed_receipts'][0]['error'])

    def test_job_manager_manifest_replays_eight_receipts_and_refuses_changed_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            arguments, receipts = [], []
            for game in coverage.profiles():
                path = root / f'{game}.json'
                path.write_text(json.dumps(job_receipt(game)), encoding='utf-8')
                receipts.append(path)
                arguments.extend(['--job-manager', str(path)])
            manifest = root / 'jobs-manifest.json'
            argv = ['coverage', *arguments, '--require', coverage.JOB_VIEW, '--save-manifest', str(manifest)]
            with patch.object(sys, 'argv', argv), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 0)
            original = output.getvalue()
            value = coverage.read_manifest(manifest)
            self.assertEqual(value['version'], 2)
            self.assertEqual(len(value['inputs'][coverage.JOB_LANE]), 8)
            with patch.object(sys, 'argv', ['coverage', '--manifest', str(manifest)]), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 0)
            self.assertEqual(output.getvalue(), original)
            receipts[0].write_text(receipts[0].read_text(encoding='utf-8') + '\n', encoding='utf-8')
            with patch.object(sys, 'argv', ['coverage', '--manifest', str(manifest)]), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(coverage.main(), 2)
            self.assertIn('changed since', output.getvalue())

    def test_job_manager_manifest_binds_the_bytes_audited_and_rejects_duplicate_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'sky1.json'
            raw = json.dumps(job_receipt('sky1'))
            path.write_text(raw, encoding='utf-8')
            selected = dict(owned=[], passive=[], stored=[], job_manager=[path])
            with (patch('inspect_job_manager.report_series', return_value=dict(status='passed', sha256='0'*64)),
                  self.assertRaisesRegex(ValueError, 'bytes differ from the pinned audit input')):
                coverage.audit_selection(selected, {})
            path.write_text(raw.replace('"version": 1', '"version": 1, "version": 1', 1), encoding='utf-8')
            result = coverage.collect([], [], [], job_manager=[path], required=[coverage.JOB_VIEW])
            self.assertIn('Duplicate JobManager', result['failed_receipts'][0]['error'])

    def test_historical_views_are_scoped_per_game(self):
        core = owned(owned_case('sky1',framework_timing={}),owned_case('sky2','saved-field'))
        existing = passive(dict(status='passed',checks=[dict(game='sky2',kind='core')]))
        external = stored(dict(status='passed',game='sky2',attachment_observed=False))
        value = coverage.summarize(['sky1','sky2'],core,existing,external,required=coverage.VIEWS)
        self.assertEqual(value['status'],'incomplete')
        self.assertEqual(value['missing_required'],{'sky1':['passive-core','external-no-module'],'sky2':['owned-core']})
        self.assertEqual(value['games']['sky1']['owned_evidence'],['cleanup','framework_timing','state-trace'])
        self.assertEqual(value['games']['sky2']['external_attachment'],['absent'])

    def test_saved_failure_cannot_supply_coverage(self):
        core = owned(dict(status='failed',game='sky1',state_traces=[1],error='first'))
        core['matrices'] = [dict(status='failed',receipt='matrix',errors=['incomplete'])]
        existing = passive(dict(status='failed',checks=[dict(game='sky1',kind='core')],reported_status='stopped'))
        external = stored(dict(status='failed',game='sky1',attachment_observed=False,error='late'))
        value = coverage.summarize(['sky1'],core,existing,external,required=coverage.VIEWS,max_failures=2)
        self.assertEqual(value['status'],'failed')
        self.assertEqual(value['missing_required'],{'sky1':list(coverage.VIEWS)})
        self.assertEqual([row['evidence'] for row in value['failed_receipts']],['owned','owned-matrix'])
        self.assertEqual(value['failures_omitted'],2)
        self.assertTrue(all(not fields for fields in value['games']['sky1'].values()))

    def test_attached_external_observation_cannot_satisfy_no_module_view(self):
        value = coverage.summarize(['sky1'],owned(),passive(),stored(dict(status='passed',game='sky1',attachment_observed=True)),
                                   required=['external-no-module'])
        self.assertEqual(value['games']['sky1']['external_attachment'],['observed'])
        self.assertEqual(value['missing_required'],{'sky1':['external-no-module']})

    def test_owned_linked_external_trace_supplies_no_module_view(self):
        row = owned_case('ysx',external_startup_state={'attachment_observed':False})
        value = coverage.summarize(['ysx'],owned(row),passive(),stored(),required=['external-no-module'])
        self.assertEqual(value['status'],'passed')
        self.assertEqual(value['games']['ysx']['external_attachment'],['absent'])

    def test_timing_keeps_runtime_copies_and_external_stored_methods_distinct(self):
        nordics = owned_case('ysx', application_timing={'observations': 6},
                             external_startup_state={'timing': 'application_timing'})
        framework = owned_case('horizon', framework_timing={'observations': 6}, external_startup_state={})
        existing = passive(dict(status='passed', checks=[
            dict(game='ysx', kind='core', application_timing_comparisons=2),
            dict(game='horizon', kind='core'),
        ]))
        traces = stored(
            dict(status='passed', game='ysx', attachment_observed=False, last={'application_timing': {}}),
            dict(status='passed', game='horizon', attachment_observed=True, last={'framework_timing': {}}),
            dict(status='passed', game='horizon', attachment_observed=False, last={}),
        )
        result = coverage.summarize(['ysx', 'horizon', 'sky1', 'sky2'], owned(nordics, framework), existing, traces,
                                    required_timing=['owned-runtime', 'passive-runtime', 'external-no-module'])
        self.assertEqual(result['status'], 'incomplete')
        clocks = result['timing_coverage']
        self.assertEqual(clocks['missing_required'], {'horizon': ['passive-runtime', 'external-no-module']})
        self.assertEqual(clocks['games']['ysx'], dict(profile='application_timing',
            views=['owned-runtime', 'passive-runtime', 'external-no-module'], external_no_module_sources=['owned-startup', 'stored-input']))
        self.assertEqual(clocks['games']['horizon'], dict(profile='framework_timing',
            views=['owned-runtime', 'external-attached'], external_no_module_sources=[]))
        self.assertTrue(all(clocks['games'][game]['profile'] is None for game in ('sky1', 'sky2')))

    def test_timing_scope_uses_accepted_profiles_and_successful_saved_evidence(self):
        games = coverage.profiles()
        wrong_kind = owned_case('ysxpn', framework_timing={}, external_startup_state={'timing': 'framework_timing'})
        failed = dict(status='failed', game='kyoto', framework_timing={}, error='did not qualify')
        failed_batch = dict(status='failed', checks=[dict(game='daybreak1', kind='core', framework_timing_comparisons=2)])
        bad_kind = dict(status='passed', game='daybreak2', attachment_observed=False, last={'application_timing': {}})
        raw = coverage.summarize(games, owned(wrong_kind, failed), passive(failed_batch), stored(bad_kind),
                                 include_timing=True, required_timing=['external-no-module'])
        self.assertEqual(raw['status'], 'failed')
        scope = raw['timing_coverage']
        self.assertEqual({game for game, row in scope['games'].items() if row['profile'] == 'framework_timing'},
                         {'daybreak1', 'daybreak2', 'horizon', 'kyoto'})
        self.assertEqual({game for game, row in scope['games'].items() if row['profile'] == 'application_timing'},
                         {'ysx', 'ysxpn'})
        self.assertEqual(len(scope['missing_required']), 6)
        self.assertTrue(all(not row['views'] for row in scope['games'].values()))

    def test_optional_timing_report_preserves_default_state_summary(self):
        games = coverage.profiles()
        core = owned(owned_case('daybreak1', framework_timing={'observations': 6}))
        legacy = coverage.summarize(games, core, passive(), stored())
        expanded = coverage.summarize(games, core, passive(), stored(), include_timing=True)
        self.assertEqual(expanded.pop('timing_coverage')['games']['daybreak1']['views'], ['owned-runtime'])
        self.assertEqual(legacy, expanded)

    def test_repeated_selected_evidence_uses_set_membership(self):
        row = owned_case('sky2',native_clock={},background_state={})
        value = coverage.summarize(['sky2'],owned(row,row),passive(),stored(),required=['owned-core','owned-state-trace'])
        self.assertEqual(value['status'],'passed')
        self.assertEqual(value['games']['sky2']['owned_scenarios'],['core-lifecycle'])
        self.assertEqual(value['games']['sky2']['owned_evidence'],['background_state','cleanup','native_clock','state-trace'])

    def test_collect_uses_primary_auditors_and_profile_registry(self):
        paths = [Path('owned')],[Path('passive')],[Path('stored')]
        with (patch.object(coverage,'audit_owned',return_value=owned(owned_case('sky1'))) as audit_owned,
              patch.object(coverage,'audit_passive',return_value=passive()) as audit_passive,
              patch.object(coverage,'audit_stored',return_value=stored()) as audit_stored):
            result = coverage.collect(*paths,required=['owned-core','owned-core'])
        for audit, selected in zip((audit_owned,audit_passive,audit_stored),paths):
            audit.assert_called_once_with(selected)
        self.assertEqual(len(result['games']),8)
        self.assertEqual(result['required'],['owned-core'])
        self.assertNotIn('sky1',result['missing_required'])
        self.assertEqual(len(result['missing_required']),7)

    def test_collect_refuses_unbounded_or_unselected_input(self):
        for settings in (([],[],[],{}),([Path('existing')]*65,[],[],{}),
                         ([Path('existing')],[],[],{'max_failures':33}),
                         ([Path('existing')],[],[],{'required':['unknown']}),
                         ([Path('existing')],[],[],{'required_timing':['unknown']})):
            a,b,c,options = settings
            with self.assertRaises(ValueError):
                coverage.collect(a,b,c,**options)

    def test_manifest_cli_round_trip_keeps_receipts_and_options(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            receipt = base / 'result.json'
            receipt.write_text('{}', encoding='utf8')
            manifest = base / 'selection.json'
            with patch.object(coverage, 'collect', return_value={'status': 'passed'}) as collect:
                with patch.object(sys, 'argv', ['coverage', '--owned', str(base), '--require', 'owned-core',
                        '--require-timing', 'owned-runtime', '--max-failures', '3', '--save-manifest', str(manifest)]):
                    with redirect_stdout(io.StringIO()) as captured:
                        self.assertEqual(coverage.main(), 0)
                first_output = captured.getvalue()
                with patch.object(sys, 'argv', ['coverage', '--manifest', str(manifest)]):
                    with redirect_stdout(io.StringIO()) as captured:
                        self.assertEqual(coverage.main(), 0)
                self.assertEqual(captured.getvalue(), first_output)
                self.assertEqual(collect.call_args_list[0], collect.call_args_list[1])
            value = coverage.read_manifest(manifest)
            self.assertEqual(value['inputs']['owned'], [{'path': str(receipt.resolve()),
                'sha256': coverage.file_digest(b'{}')}])
            self.assertEqual(value['options'], dict(required=['owned-core'], max_failures=3,
                include_timing=False, required_timing=['owned-runtime']))
            with (patch.object(sys, 'argv', ['coverage', '--manifest', str(manifest), '--max-failures', '8']),
                  redirect_stdout(io.StringIO()) as captured):
                self.assertEqual(coverage.main(), 2)
            self.assertIn('supplies its own receipts and options', captured.getvalue())

    def test_manifest_refuses_changed_inputs_before_and_during_auditing(self):
        with tempfile.TemporaryDirectory() as folder:
            receipt = Path(folder) / 'saved.json'
            receipt.write_text('{}', encoding='utf8')
            selected = dict(owned=[], passive=[], stored=[receipt])
            pins = coverage.pin_receipts(selected)
            receipt.write_text('{ }', encoding='utf8')
            with patch.object(coverage, 'collect') as collect:
                with self.assertRaisesRegex(ValueError, 'since the manifest was saved'):
                    coverage.audit_selection(selected, {}, expected=pins)
                collect.assert_not_called()

            def change_during_audit(**_):
                receipt.write_text('{}', encoding='utf8')
                return {'status': 'passed'}

            with patch.object(coverage, 'collect', side_effect=change_during_audit):
                with self.assertRaisesRegex(ValueError, 'changed during the audit'):
                    coverage.audit_selection(selected, {})

    def test_manifest_validation_and_duplicate_path_refusal(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'manifest.json'
            value = dict(format=coverage.MANIFEST_FORMAT, version=1, inputs=dict(owned=[], passive=[],
                stored=[dict(path='relative.json', sha256='0'*64)]), options=dict(required=[], max_failures=8,
                include_timing=False, required_timing=[]))
            path.write_text(json.dumps(value), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'Invalid coverage manifest receipt pin'):
                coverage.read_manifest(path)
            with self.assertRaisesRegex(ValueError, 'Duplicate coverage receipt path'):
                coverage.pin_receipts(dict(owned=[path], passive=[], stored=[path]))


if __name__=='__main__':
    unittest.main()
