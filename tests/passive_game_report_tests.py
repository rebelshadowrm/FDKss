"""Synthetic saved batches, independent evidence replay and corruption refusal."""
import copy
import hashlib
import importlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import application_state
import game_state_trace as core
import live_actor_query
import passive_game_tests as passive
import passive_game_report as tool
import runtime_status
from live_actor_query_report_tests import fixture as query_fixture
from run_game_tests import select_profile
from verify_framework_restoration import PROFILES as FRAMEWORKS

GAMES=('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto')


class Clock:
    def __init__(self):self.now=0.
    def __call__(self):return self.now
    def sleep(self,n):self.now+=n


def identity(game):
    p=select_profile(game,'core-lifecycle');index=GAMES.index(game)
    return dict(pid=12+index,creation_filetime=123+index,path='C:\\test\\'+p['executable'],sha256=p['sha256'],image_base=0x140000000,
                modules=[dict(name='fdkss.dll',path='E:\\stage\\fdkss.dll',base=0x200000000,size=65536,disk_sha256='a'*64)])


def core_fixture(profile,check,idn,limit,mod='Probe',count_base=0,advance=True,gap_at=None):
    source='fdk.application.update' if profile['family']=='sky' else 'fdk.framework.frame';sky=profile['family']=='sky'
    caps=dict(update_source=source,engine_properties=profile['actor_api'],actor_api=profile['actor_api'],vm_api=profile['actor_api'],
              application_state=not sky,application_viewport=profile['id']=='kyoto',current_scene=not sky)
    timing_mode=core.select_timing(check.get('framework_timing',False),check.get('application_timing',False))
    if timing_mode:caps[timing_mode]=True
    horizon=profile['id']=='horizon'
    timing=dict(clamped_step_seconds=-0.,scaled_step_seconds=.125,smoothed_step_seconds=.0625,time_scale=.5,
                history_next=29 if horizon else 15,history_count=30 if horizon else 16,atomic=False)
    application_clock = dict(update_counter=0xffffffff,delta_seconds=-0.0,reported_fps=60.0)
    frame=dict(root='0x400000000',table=hex(idn['image_base']+(0xb1ad08 if profile['id']=='sky2' else 0x1000)),owner_thread=10,atomic=False)
    if not sky:
        c=FRAMEWORKS[profile['executable']];frame.update(table=hex(idn['image_base']+c['table']),frame_body_sha256='b'*64,entry_jump=True,original_tail_matches=True,body_bytes=c['body_bytes'])
    state=dict(state_id=check.get('state_id',1)) if not sky else None
    viewport=dict(x=0,y=0,width=1280,height=720) if profile['id']=='kyoto' else None
    scene=dict(kind='path' if profile['id'] in ('ysx','ysxpn','kyoto') else 'name',value=check.get('scene_identifier','scene/test.json'),atomic=False)
    count=[count_base]
    def rpc(source_text):
        if source_text==runtime_status.STATUS_LUA:
            if advance:count[0]+=1
            return json.dumps(dict(build_sha256=profile['sha256'],capabilities=caps,updates=dict(source=source,thread=10,count=max(1,count[0]),delta_seconds=.01),mods=[mod]))
        return json.dumps({runtime_status.STATE_LUA:state,runtime_status.VIEWPORT_LUA:viewport,
                           runtime_status.CURRENT_SCENE_LUA:scene,runtime_status.FRAMEWORK_TIMING_LUA:timing,
                           runtime_status.TIMING_LUA:application_clock}[source_text])
    def scalar(kind):return scene if kind=='current_scene' else dict(snapshot=state if kind=='application_state' else viewport)
    scene_mode=check.get('current_scene',False) or check.get('scene_identifier') is not None
    clock=Clock()
    def clock_bracket(query):
        api=query()
        if timing_mode=='application_timing':
            if count[0]==gap_at:
                from application_timing import SamplingGap
                raise SamplingGap(api,[dict(application_clock,update_counter=0)])
            return dict(api=api,matching_native=copy.deepcopy(application_clock),independent_samples=1,matching_index=0,atomic=False)
        if count[0]==gap_at:
            from framework_timing import SamplingGap
            raise SamplingGap(api,[dict(timing,clamped_step_seconds=0.)],profile)
        return dict(api=api,matching_native=copy.deepcopy(timing),independent_samples=1,matching_index=0,atomic=False)
    return core.record(profile,lambda:copy.deepcopy(idn),lambda:core.checked_sample(profile,rpc,
                       lambda:copy.deepcopy(frame),scalar,scene_mode,clock_bracket if timing_mode else None,timing=timing_mode),
                       samples=check['samples'],timeout=limit,interval=check['interval'],state_id=check.get('state_id'),
                       with_current_scene=check.get('current_scene',False),scene_identifier=check.get('scene_identifier'),
                       with_framework_timing=timing_mode=='framework_timing',with_application_timing=timing_mode=='application_timing',
                       clock=clock,sleep=clock.sleep)


def batch(root,games=('ysx',),owned=True,scene=False,configure=None):
    sessions=[];checks=[];identities={}
    for game in games:
        idn=identity(game);identities[game]=idn;module=idn['modules'][0]
        sessions.append(dict(id=game,game=game,pid=idn['pid'],creation_filetime=idn['creation_filetime'],mod='Probe',module_path=module['path'],module_sha256=module['disk_sha256']))
        check=dict(id=game+'-core',session=game,kind='core',samples=2,timeout=2,interval=.2)
        if scene:check.update(state_id=2,current_scene=True,scene_identifier='scene/test.json')
        checks.append(check)
        if owned:
            for kind,(module_name,_) in live_actor_query.KINDS.items():
                if game in importlib.import_module(module_name).BUILDS:
                    checks.append(dict(id=game+'-'+kind,session=game,kind=kind,samples=2,timeout=2,interval=.2,
                                       criteria=dict(format='fdkss.actor-export-query',version=1,where={}),max_records=2))
    manifest=dict(format='fdkss.passive-game-tests',version=1,budget_seconds=30,sessions=sessions,checks=checks)
    if configure is not None:configure(manifest)
    clock=Clock()
    def sample(check,session,profile,limit):
        if check['kind']=='core':data=core_fixture(profile,check,identities[session['id']],limit)
        else:
            data=query_fixture(profile['id'],check['kind'],spec=check['criteria']);data['identity']=copy.deepcopy(identities[session['id']])
            data['limits'].update(timeout_seconds=limit,interval_seconds=check['interval'])
        clock.now+=data['seconds']+.001
        return data
    result=passive.run(manifest,root,identify=lambda session,p:copy.deepcopy(identities[session['id']]),sample=sample,clock=clock)
    assert result['status']=='passed',result
    return root/'result.json'


def read(path):return json.loads(Path(path).read_text(encoding='utf8'))
def write(path,value):Path(path).write_text(json.dumps(value,indent=2)+'\n',encoding='utf8')


def mutate_child(parent,kind,mutate):
    value=read(parent);row=next(r for r in value['checks'] if r['kind']==kind);path=parent.parent/row['receipt'];data=read(path);mutate(data);write(path,data)
    row['sha256']=hashlib.sha256(path.read_bytes()).hexdigest();write(parent,value)


class ReportTests(unittest.TestCase):
    def test_application_timing_v3_replays_mixed_batch_and_refuses_changed_bits(self):
        from prepare_passive_game_tests import configuration
        with tempfile.TemporaryDirectory() as tmp:
            def select(manifest):
                for check in manifest['checks'][:2]:
                    check['application_timing']=True
            p = batch(Path(tmp)/'batch',('ysx','ysxpn','sky1'),owned=False,configure=select)
            audited = tool.audit(p)
            self.assertEqual(audited['status'],'passed')
            self.assertEqual([row.get('application_timing_comparisons') for row in audited['checks']],[2,2,None])
            reuse = configuration('ysxpn',99,'OtherProbe',reuse_batch=p)
            self.assertIs(reuse['checks'][0]['application_timing'],True)
            with self.assertRaises(ValueError):
                configuration('ysxpn',99,'OtherProbe',reuse_batch=p,with_application_timing=True)
            def changed_sign(value):
                value['observations'][0]['evidence']['application_timing_comparison']['matching_native']['delta_seconds']=0.0
            mutate_child(p,'core',changed_sign)
            self.assertEqual(tool.audit(p)['status'],'failed')

    def test_application_timing_gap_restarts_streak_and_wrap_diagnostics(self):
        for game in ('ysx','ysxpn'):
            profile, idn = select_profile(game,'core-lifecycle'), identity(game)
            check = dict(samples=2,interval=.2,application_timing=True)
            value = core_fixture(profile,check,idn,2,gap_at=2)
            self.assertEqual((value['version'],value['status']),(3,'passed'))
            summary = tool.check_core_trace(value,profile,check,idn,2,'Probe')
            self.assertEqual((summary['application_timing_comparisons'],summary['transition_gaps']),(3,1))
            gap = value['gaps'][0]['application_timing']
            self.assertEqual(gap['nearest_native'][0]['update_counter'],0)
            gap['nearest_native'][0] = copy.deepcopy(gap['api'])
            with self.assertRaises(ValueError):
                tool.check_core_trace(value,profile,check,idn,2,'Probe')

    def test_passive_clock_packets_are_scoped_and_preserve_reused_definition(self):
        from prepare_passive_game_tests import configuration
        with tempfile.TemporaryDirectory() as tmp:
            def select(manifest):
                for check in manifest['checks']:
                    check['framework_timing']=True
            p=batch(Path(tmp)/'batch',('daybreak1','daybreak2','horizon','kyoto'),owned=False,configure=select)
            value=tool.audit(p)
            self.assertEqual(value['status'],'passed')
            self.assertEqual([row['framework_timing_comparisons'] for row in value['checks']],[2,2,2,2])
            self.assertTrue(all(row['deadline_limits_recorded'] for row in value['checks']))
            config=configuration('horizon',99,'OtherProbe',reuse_batch=p)
            self.assertIs(config['checks'][0]['framework_timing'],True)
            with self.assertRaises(ValueError):configuration('horizon',99,'OtherProbe',reuse_batch=p,with_framework_timing=True)

    def test_clock_receipts_refuse_missing_mismatched_and_legacy_evidence(self):
        mutations=(lambda v:v.update(version=1),lambda v:v['limits'].update(interval_seconds=.4),
                   lambda v:v['condition'].pop('framework_timing'),
                   lambda v:v['observations'][0]['evidence'].pop('framework_timing_comparison'),
                   lambda v:v['observations'][0]['evidence']['framework_timing_comparison']['matching_native'].update(clamped_step_seconds=0.),
                   lambda v:v['observations'][0]['evidence']['framework_timing_comparison']['api'].update(history_count=31))
        with tempfile.TemporaryDirectory() as tmp:
            for index,mutate in enumerate(mutations):
                p=batch(Path(tmp)/str(index),('horizon',),owned=False,
                        configure=lambda manifest:manifest['checks'][0].update(framework_timing=True))
                mutate_child(p,'core',mutate)
                self.assertEqual(tool.audit(p)['status'],'failed')

    def test_matching_native_clock_cannot_satisfy_stalled_owner(self):
        profile=select_profile('horizon','core-lifecycle')
        check=dict(samples=2,interval=.2,framework_timing=True)
        value=core_fixture(profile,check,identity('horizon'),.75,advance=False)
        self.assertEqual(value['status'],'failed')
        self.assertEqual(value['error']['type'],'TimeoutError')
        self.assertGreaterEqual(len(value['observations']),2)
        self.assertTrue(all(row['evidence']['framework_timing_comparison']['api']['history_count']==30
                            for row in value['observations']))

    def test_native_clock_gap_restarts_streak_and_audits_bounded_diagnostics(self):
        profile=select_profile('daybreak1','core-lifecycle');idn=identity('daybreak1')
        check=dict(samples=2,interval=.2,framework_timing=True)
        value=core_fixture(profile,check,idn,2,gap_at=2)
        self.assertEqual(value['status'],'passed')
        self.assertEqual([row['evidence']['api']['observation']['updates']['count'] for row in value['observations']],[1,3,4])
        self.assertEqual(len(value['gaps']),1)
        self.assertEqual(tool.check_core_trace(value,profile,check,idn,2,'Probe')['framework_timing_comparisons'],3)
        gap=value['gaps'][0]['framework_timing']
        gap['last_distinct'][0]=copy.deepcopy(gap['api'])
        with self.assertRaises(ValueError):tool.check_core_trace(value,profile,check,idn,2,'Probe')

    def test_all_eight_core_and_fourteen_owned_checks_without_windows_access(self):
        with tempfile.TemporaryDirectory() as tmp,patch('ctypes.WinDLL',create=True,side_effect=AssertionError('Game opened by offline auditor')):
            p=batch(Path(tmp)/'batch',GAMES);a=tool.audit(p)
            self.assertEqual(a['status'],'passed',a);self.assertEqual(len(a['checks']),22);self.assertEqual(a['observations'],44)
            self.assertEqual(a['games'],sorted(GAMES));self.assertFalse(a['legacy_core_limits_recorded'])
            self.assertEqual(sum(r['deadline_limits_recorded'] for r in a['checks']),14)

    def test_linked_scene_condition_uses_independent_native_and_api_copies(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch',owned=False,scene=True);self.assertEqual(tool.audit(p)['status'],'passed')
            mutate_child(p,'core',lambda v:v['observations'][-1]['evidence']['independent_after']['current_scene'].update(value='scene/other.json'))
            self.assertEqual(tool.audit(p)['status'],'failed')

    def test_partial_failed_and_unrun_batches_never_promote(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch');original=read(p)
            for status in ('stopped','refused','budget-exhausted','interrupted','failed','running'):
                write(p,dict(original,status=status));a=tool.audit(p)
                self.assertEqual((a['status'],a['reported_status']),('failed',status))
            value=copy.deepcopy(original);value['checks'].pop();value['remaining_checks']=1;write(p,value)
            self.assertEqual(tool.audit(p)['status'],'failed')

    def test_manifest_hash_and_child_hashes_are_not_optional(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch');original=read(p)
            for mutate in [lambda v:v.update(manifest_sha256='0'*64),lambda v:v['checks'][0].update(sha256='0'*64)]:
                value=copy.deepcopy(original);mutate(value);write(p,value);self.assertEqual(tool.audit(p)['status'],'failed')

    def test_declared_order_paths_and_numeric_booleans_refuse(self):
        mutations=[lambda v:v['checks'].reverse(),lambda v:v['checks'][0].update(receipt='../outside.json'),
                   lambda v:v['checks'][0].update(receipt='C:\\outside.json'),lambda v:v.update(version=True),
                   lambda v:v.update(planned_checks=True),lambda v:v.update(remaining_checks=False),lambda v:v.update(seconds=True),
                   lambda v:v['checks'][0].update(timeout_seconds=True),lambda v:v.update(extra=1)]
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch');original=read(p)
            for mutate in mutations:
                value=copy.deepcopy(original);mutate(value);write(p,value);self.assertEqual(tool.audit(p)['status'],'failed')

    def test_wrong_session_process_build_and_sole_module_pins_refuse(self):
        mutations=[lambda v:v['identities']['ysx'].update(pid=99),lambda v:v['identities']['ysx'].update(creation_filetime=True),
                   lambda v:v['identities']['ysx'].update(sha256='0'*64),lambda v:v['identities']['ysx']['modules'][0].update(disk_sha256='b'*64),
                   lambda v:v['identities'].update(other=copy.deepcopy(v['identities']['ysx']))]
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch');original=read(p)
            for mutate in mutations:
                value=copy.deepcopy(original);mutate(value);write(p,value);self.assertEqual(tool.audit(p)['status'],'failed')

    def test_rehashed_child_identity_cannot_override_manifest_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch');mutate_child(p,'metadata',lambda v:v['identity']['modules'][0].update(base=0x300000000))
            self.assertEqual(tool.audit(p)['status'],'failed')

    def test_rehashed_core_owner_scalar_schema_and_condition_corruptions_refuse(self):
        mutations=[lambda v:v['condition'].update(consecutive_samples=3),lambda v:v['summary'].update(consecutive_matches=True),
                   lambda v:v['transitions'].clear(),lambda v:v['observations'][-1]['evidence']['api']['observation']['updates'].update(count=1),
                   lambda v:v['observations'][-1]['evidence']['api']['observation']['updates'].update(count=2**64),
                   lambda v:v['observations'][0]['evidence']['independent_before']['framework'].update(atomic=0),
                   lambda v:v['observations'][0]['evidence']['api']['application_state']['snapshot'].update(state_id=True),
                   lambda v:v['observations'][0]['evidence']['independent_after']['application_state']['snapshot'].update(state_id=True)]
        for index,mutate in enumerate(mutations):
            with tempfile.TemporaryDirectory() as tmp:
                p=batch(Path(tmp)/'batch');mutate_child(p,'core',mutate);self.assertEqual(tool.audit(p)['status'],'failed',index)

    def test_rehashed_query_criteria_rows_limits_mods_and_signed_zero_refuse(self):
        mutations=[lambda v:v['criteria'].update(expect_count=dict(min=1)),lambda v:v.update(max_records=0),
                   lambda v:v.update(mod='Other'),lambda v:v['limits'].update(interval_seconds=.3),
                   lambda v:v['observations'][0]['evidence']['api']['records'][0]['value']['translation'].__setitem__(1,0.)]
        for index,mutate in enumerate(mutations):
            with tempfile.TemporaryDirectory() as tmp:
                p=batch(Path(tmp)/'batch');mutate_child(p,'spatial',mutate);self.assertEqual(tool.audit(p)['status'],'failed',index)

    def test_query_sidecar_canonical_bytes_must_match_the_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch');q=p.parent/'ysx-metadata.query.json';q.write_text(json.dumps(read(q),indent=2))
            self.assertEqual(tool.audit(p)['status'],'failed')

    def test_rounding_allows_only_the_combined_recorded_time_cells(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch');v=read(p)
            durations=[read(p.parent/r['receipt'])['seconds'] for r in v['checks']]
            v['seconds']=round(sum(durations),4);write(p,v);self.assertEqual(tool.audit(p)['status'],'passed')
            v['seconds']-=.001;write(p,v);self.assertEqual(tool.audit(p)['status'],'failed')

    def test_allocations_and_total_budget_refuse_impossible_sequential_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch');original=read(p)
            for mutate in [lambda v:v.update(seconds=31),lambda v:v['checks'][0].update(timeout_seconds=3),lambda v:v['checks'][0].update(timeout_seconds=.1)]:
                value=copy.deepcopy(original);mutate(value);write(p,value);self.assertEqual(tool.audit(p)['status'],'failed')

    def test_duplicate_paths_and_copied_captures_do_not_inflate_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=batch(root/'batch');r=tool.report([p,p.parent])
            self.assertEqual((r['status'],r['passed'],r['failed']),('failed',1,1))
            shutil.copytree(p.parent,root/'copied');r=tool.report([p,root/'copied'])
            self.assertEqual((r['passed'],r['failed']),(1,1))

    def test_legacy_queries_keep_the_missing_limits_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch')
            def legacy(v):
                v['version']=1;del v['limits']
                for row in v['observations']:del row['sequence']
            mutate_child(p,'metadata',legacy);a=tool.audit(p);self.assertEqual(a['status'],'passed',a)
            self.assertFalse(next(r for r in a['checks'] if r['kind']=='metadata')['deadline_limits_recorded'])

    def test_loader_bounds_duplicate_fields_nonfinite_and_no_raw_values_in_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/'result.json'
            for raw in [b'{"status":"passed","status":"passed"}',b'{"x":NaN}',b'['*2000,b'x'*(tool.MAX_BATCH_BYTES+1)]:
                path.write_bytes(raw);self.assertEqual(tool.audit(path)['status'],'failed')
            write(path,dict(status={'private_actor_value':'do-not-echo'}))
            self.assertNotIn('do-not-echo',json.dumps(tool.audit(path)))
            p=batch(root/'batch');stdout=io.StringIO()
            with patch('sys.argv',['report',str(p)]),redirect_stdout(stdout):self.assertEqual(tool.main(),0)
            output=stdout.getvalue();self.assertNotIn('rotation_xyzw',output);self.assertNotIn('name_hex',output);self.assertNotIn('state_id',output)
            self.assertEqual(json.loads(output)['passed'],1)

    def test_ambiguous_core_event_times_and_rehashed_streak_resets_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch')
            mutate_child(p,'core',lambda v:v['observations'][1].update(elapsed_seconds=v['observations'][0]['elapsed_seconds']))
            self.assertEqual(tool.audit(p)['status'],'failed')
        with tempfile.TemporaryDirectory() as tmp:
            p=batch(Path(tmp)/'batch')
            def with_gap(v):
                v['observations'][1]['elapsed_seconds']=.4
                last=copy.deepcopy(v['observations'][1]);last['elapsed_seconds']=.6
                last['evidence']['api']['observation']['updates']['count']=3
                v['observations'].append(last);v['gaps']=[dict(elapsed_seconds=.2,reason='generated transition')]
                v['seconds']=.6;v['summary'].update(verified_samples=3,transition_gaps=1,last=core.compact(last['evidence']))
            mutate_child(p,'core',with_gap);value=read(p);value['seconds']+=.4;write(p,value)
            self.assertEqual(tool.audit(p)['status'],'passed')
            def broken_streak(v):
                v['observations'].pop();v['seconds']=.4
                v['summary'].update(verified_samples=2,last=core.compact(v['observations'][-1]['evidence']))
            mutate_child(p,'core',broken_streak)
            self.assertEqual(tool.audit(p)['status'],'failed')


if __name__=='__main__':unittest.main()
