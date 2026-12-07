"""Generated receipts exercise saved audits without private files or game access."""
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from actor_export_summary_tests import artifact, spatial_artifact
from live_actor_query import KINDS, build_source, project, record
from live_actor_query_report import AuditError, audit, check, load, main, MAX_BYTES
from run_game_tests import select_profile
from runtime_status import validate
from verify_framework_restoration import PROFILES


def fixture(game='ysx', kind='metadata', *, spec=None, snapshots=None, counts=(1, 2), gap=False,mod='Probe',maximum=2,timeout=2,interval=.2):
    profile = select_profile(game, 'core-lifecycle')
    spec = spec or dict(format='fdkss.actor-export-query', version=1, where={})
    snapshot = (spatial_artifact(game) if kind == 'spatial' else artifact(game, kind))['snapshot']
    snapshots = snapshots if snapshots is not None else [snapshot] * len(counts)
    identity = dict(pid=12, creation_filetime=123, path='C:\\test\\'+profile['executable'], sha256=profile['sha256'],
                    image_base=0x140000000, modules=[dict(name='fdkss.dll', path='E:\\stage\\fdkss.dll', base=0x200000000,
                                                       size=65536, disk_sha256='a'*64)])
    framework = PROFILES[profile['executable']]
    core = dict(root='0x400000000', table=hex(identity['image_base']+framework['table']), owner_thread=10, atomic=False,
                frame_body_sha256='b'*64, entry_jump=True, original_tail_matches=True, body_bytes=framework['body_bytes'])
    evidence = []
    for count, snapshot in zip(counts, snapshots):
        projection = project(snapshot, profile, kind, spec, maximum)
        status = validate(dict(build_sha256=profile['sha256'], capabilities=dict(update_source='fdk.framework.frame', engine_properties=False,
            actor_api=False, vm_api=False, **{KINDS[kind][0]:True}), updates=dict(source='fdk.framework.frame', thread=10, count=count, delta_seconds=.01),
            mods=[mod]), profile)
        evidence.append(dict(before=copy.deepcopy(projection), api=copy.deepcopy(projection), after=copy.deepcopy(projection), status=status,
            independent_before=copy.deepcopy(core), independent_after=copy.deepcopy(core), lua_source_sha256=hashlib.sha256(build_source(profile, kind, spec, maximum).encode('ascii')).hexdigest(),
            reply_bytes=512, atomic=False))
    now = [0.0]; index = [0]
    def attempt():
        if gap and index[0] == 1:
            from application_state import ObservationTransition
            index[0] += 1; raise ObservationTransition('generated transition')
        n = index[0] - (1 if gap and index[0] > 1 else 0); index[0] += 1
        return copy.deepcopy(evidence[min(n, len(evidence)-1)])
    def sleep(seconds):now[0] += seconds
    value = record(profile, kind, spec, lambda:identity, attempt, maximum=maximum, timeout=timeout,interval=interval,
                   clock=lambda:now[0], sleep=sleep, expected_mod=mod)
    value.update(mod=mod, query_sha256=hashlib.sha256(json.dumps(spec).encode()).hexdigest())
    return value


class ReportTests(unittest.TestCase):
    def assert_bad(self, value):
        with self.assertRaises((AuditError, ValueError, TypeError, KeyError, AssertionError)):
            check(value)

    def test_all_fourteen_kind_build_combinations_without_platform_imports(self):
        import importlib
        count = 0
        with patch('ctypes.WinDLL', create=True, side_effect=AssertionError('Game access in offline audit')):
            for kind, (module, _) in KINDS.items():
                for game in importlib.import_module(module).PROFILES:
                    value = fixture(game, kind); result = check(value)
                    self.assertEqual(result['game'], game); self.assertEqual(result['observations'], 2)
                    self.assertTrue(result['deadline_limits_recorded']); count += 1
        self.assertEqual(count, 14)

    def test_signed_zero_is_compared_by_bits_in_independent_and_summary_values(self):
        value = fixture(kind='spatial'); check(value)
        for field in ('before', 'api', 'after'):
            bad = copy.deepcopy(value); bad['observations'][0]['evidence'][field]['records'][0]['value']['translation'][1] = 0.
            self.assert_bad(bad)
        bad = copy.deepcopy(value); bad['summary']['last']['records'][0]['value']['translation'][1] = 0.; self.assert_bad(bad)

    def test_raw_flags_byte_predicates_and_selected_row_membership(self):
        spec = dict(format='fdkss.actor-export-query', version=1, where=dict(flags=dict(mask=0, value=0)), expect_count=dict(min=1))
        value = fixture(spec=spec); self.assertEqual(check(value)['query_status'], 'condition-met')
        bad = copy.deepcopy(value); bad['criteria']['where']['flags'] = dict(mask=1, value=1); self.assert_bad(bad)
        for where in [dict(stored_string=dict(slot=1, hex_contains='a')), dict(translation=dict(component=1,min=0)), dict(unknown=1)]:
            bad = copy.deepcopy(value); bad['criteria']['where'] = where; self.assert_bad(bad)

    def test_replays_stalled_updates_gaps_and_absent_versus_empty(self):
        value = fixture(counts=(1, 1, 2, 3)); self.assertEqual(check(value)['observations'], 4)
        value = fixture(counts=(1, 2, 3), gap=True); self.assertEqual(check(value)['transition_gaps'], 1)
        value = fixture(snapshots=[None, None]); self.assertEqual(check(value)['query_status'], 'unavailable')
        bad = copy.deepcopy(value); bad['status']='condition-met'; self.assert_bad(bad)
        empty = artifact(count=0)['snapshot']; spec=dict(format='fdkss.actor-export-query',version=1,where={},expect_count=dict(max=0))
        self.assertEqual(check(fixture(spec=spec, snapshots=[empty, empty]))['matched_references'], 0)

    def test_forged_streak_summary_progress_context_and_source_refuse(self):
        value = fixture()
        mutations = [lambda v:v['summary'].update(consecutive_matches=99), lambda v:v['summary'].update(reply_bytes=0),
            lambda v:v['summary'].update(verified_observations=True), lambda v:v['condition'].update(expected_count=dict(min=0)),
            lambda v:v['observations'][1]['evidence']['status']['observation']['updates'].update(count=1),
            lambda v:v['observations'][1]['evidence']['status']['observation']['updates'].update(thread=11),
            lambda v:v['observations'][0]['evidence']['independent_after'].update(root='0x4444'),
            lambda v:v['observations'][0]['evidence']['independent_before'].update(owner_thread=True),
            lambda v:v['observations'][0]['evidence'].update(lua_source_sha256='f'*64),
            lambda v:v['observations'][0]['evidence'].update(reply_bytes=12289),
            lambda v:v['observations'][0]['evidence']['status']['observation'].update(mods=[]),
            lambda v:v['observations'][0]['evidence']['status']['observation']['capabilities'].update(scene_actor_metadata=False),
            lambda v:v['observations'][0]['evidence']['api'].update(omitted_records=True)]
        for mutate in mutations:
            bad=copy.deepcopy(value); mutate(bad); self.assert_bad(bad)

    def test_version_two_order_and_deadlines_and_legacy_limit_gap(self):
        value = fixture(); legacy=copy.deepcopy(value); legacy['version']=1; del legacy['limits']
        for row in legacy['observations']:del row['sequence']
        self.assertFalse(check(legacy)['deadline_limits_recorded'])
        mutations=[lambda v:v['limits'].update(timeout_seconds=.1), lambda v:v['limits'].update(maximum_attempts=True),
            lambda v:v['observations'][0].update(sequence=2), lambda v:v['observations'][0].update(elapsed_seconds=1),
            lambda v:v.update(seconds=.01), lambda v:v.update(version=True)]
        for mutate in mutations:
            bad=copy.deepcopy(value); mutate(bad); self.assert_bad(bad)
        # Explicit event sequence disambiguates four-decimal elapsed timestamps.
        for row in value['observations']:row['elapsed_seconds']=0
        check(value)
        del value['limits']; value['version']=1
        for row in value['observations']:del row['sequence']
        self.assert_bad(value)

    def test_identity_schema_unknown_profiles_and_numeric_booleans_refuse(self):
        value=fixture()
        mutations=[lambda v:v['identity'].update(pid=True), lambda v:v['identity'].update(sha256='0'*64),
            lambda v:v['identity'].update(path='relative.exe'), lambda v:v['identity'].update(modules=[]),
            lambda v:v['identity']['modules'][0].update(name='other.dll'), lambda v:v['identity']['modules'][0].update(base=True),
            lambda v:v.update(kind='other'), lambda v:v.update(game='unknown'), lambda v:v.update(max_records=True),
            lambda v:v.update(extra=1),lambda v:v.update(status='refused')]
        for mutate in mutations:
            bad=copy.deepcopy(value); mutate(bad); self.assert_bad(bad)

    def test_fractional_allocations_use_the_recorded_four_decimal_precision(self):
        value=fixture();value['limits'].update(timeout_seconds=.123456,interval_seconds=.05)
        value['observations'][0]['elapsed_seconds']=.01
        value['observations'][1]['elapsed_seconds']=value['seconds']=.1235
        self.assertTrue(check(value)['deadline_limits_recorded'])
        # The next representable recorded time is outside the allocation's cell.
        value['observations'][1]['elapsed_seconds']=value['seconds']=.1236
        self.assert_bad(value)

    def test_loader_bounds_duplicates_nonfinite_and_cli_omits_actor_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'query.json'
            for raw in [b'{"version":1,"version":2}', b'{"x":NaN}', b'['*2000, b'x'*(MAX_BYTES+1)]:
                path.write_bytes(raw)
                with self.assertRaises(AuditError):load(path)
            value=fixture(); path.write_text(json.dumps(value),encoding='utf8')
            out=io.StringIO()
            with patch('sys.argv',['report',str(path)]),redirect_stdout(out):self.assertEqual(main(),0)
            result=json.loads(out.getvalue()); self.assertEqual(result['status'],'passed')
            self.assertNotIn('records',out.getvalue()); self.assertNotIn('strings',out.getvalue())

    def test_query_file_byte_identity_and_failed_parent_remains_diagnostic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); path=root/'saved.json'; parent_path=root/'result.json'; query_path=root/'spec.json'; value=fixture()
            path.write_text(json.dumps(value),encoding='utf8'); query_path.write_text(json.dumps(value['criteria']),encoding='utf8')
            identity=value['identity']; module=identity['modules'][0]
            (root/'identity.json').write_text(json.dumps({k:v for k,v in identity.items() if k!='modules'}))
            parent=dict(format='fdkss.live-integration',version=1,scenario='core-lifecycle',status='failed',game=value['game'],launch_pid=identity['pid'],
                module=dict(base=module['base'],path=module['path'],sha256=module['disk_sha256']),
                live_actor_query_trials=[dict(kind=value['kind'],artifact=path.name,summary=value['summary'])])
            parent_path.write_text(json.dumps(parent))
            result=audit(path,query_path=query_path,parent_path=parent_path)
            self.assertEqual((result['status'],result['parent']),('passed','diagnostic-only')); self.assertTrue(result['query_file_verified'])
            # A parent contains many complete before/API/after snapshots and
            # can exceed a small query receipt's bound without being malformed.
            parent['diagnostic_padding']='x'*(MAX_BYTES+1)
            parent_path.write_text(json.dumps(parent))
            self.assertEqual(audit(path,parent_path=parent_path)['parent'],'diagnostic-only')
            with patch('live_actor_query_report.MAX_PARENT_BYTES',1024):
                self.assertEqual(audit(path,parent_path=parent_path)['status'],'failed')
            # The larger parent allowance never raises the query's 8 MiB bound.
            path.write_text(json.dumps(dict(value,padding='x'*(MAX_BYTES+1))))
            self.assertEqual(audit(path,parent_path=parent_path)['status'],'failed')
            path.write_text(json.dumps(value));del parent['diagnostic_padding'];parent_path.write_text(json.dumps(parent))
            self.assertEqual(audit(path,parent_path=parent_path,require_clean_parent=True)['status'],'failed')
            parent['status']='passed'; parent_path.write_text(json.dumps(parent))
            self.assertEqual(audit(path,parent_path=parent_path)['parent'],'diagnostic-only') # incomplete cleanup cannot be promoted
            parent['launch_pid']+=1;parent_path.write_text(json.dumps(parent));self.assertEqual(audit(path,parent_path=parent_path)['status'],'failed')
            query_path.write_text(json.dumps(value['criteria'],indent=1));self.assertEqual(audit(path,query_path=query_path)['status'],'failed')


if __name__ == '__main__':unittest.main()
