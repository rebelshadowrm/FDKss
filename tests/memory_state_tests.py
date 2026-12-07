"""External stored observations over generated data, without games or native RPC."""
import copy,io,json,struct,sys,tempfile,unittest
from pathlib import Path
from contextlib import redirect_stdout
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
import memory_state_trace as trace
import memory_state_report as report
from run_game_tests import select_profile
from live_actor_query_report import identity_check
from application_state import ObservationTransition
from known_field import capture_from
from known_field_tests import Memory
from passive_game_report_tests import GAMES,Clock,identity
from current_scene import PROFILES as SCENES

def data(game):
    p=select_profile(game,'core-lifecycle')
    if game.startswith('sky'):
        field=capture_from(Memory(game),p);field['position'][0]=-0.
        return dict(kind='sky-field',field=field,application_state=None,current_scene=None,atomic=False)
    return dict(kind='application-scene',field=None,application_state=dict(state_id=1),
                current_scene=dict(kind=SCENES[game]['kind'],value='scene/test.json' if SCENES[game]['kind']=='path' else 'c0000',atomic=False),atomic=False)

def idn(game):
    value=identity(game);value['modules']=[];return value

def timed_data(game):
    value=data(game)
    capacity=30 if game=='horizon' else 16
    value['framework_timing']=dict(clamped_step_seconds=-0.,scaled_step_seconds=.125,smoothed_step_seconds=.25,
                                  time_scale=struct.unpack('<f',bytes.fromhex('01000000'))[0],history_next=capacity-1,history_count=capacity,atomic=False)
    return value


def application_data(game):
    return dict(data(game),application_timing=dict(update_counter=0xffffffff,delta_seconds=-0.,reported_fps=60.))

def record(game='sky1',read=None,identify=None,**kwargs):
    clock=Clock();p=select_profile(game,'core-lifecycle')
    return trace.record(p,identify or (lambda:copy.deepcopy(idn(game))),read or (lambda:copy.deepcopy(data(game))),
                        clock=clock,sleep=clock.sleep,**kwargs)


class MemoryStateTests(unittest.TestCase):
    def test_nordics_application_mode_uses_one_handle_without_native_owner(self):
        from unittest.mock import MagicMock
        for game in ('ysx','ysxpn'):
            profile = select_profile(game,'core-lifecycle')
            process = object()
            context = MagicMock()
            context.__enter__.return_value = process
            events = []
            with patch('game_live_backend.ProfileProcess',return_value=context) as opened, \
                 patch('application_state.capture_from',return_value={'snapshot':{'state_id':1}}), \
                 patch('current_scene.capture_from',return_value=data(game)['current_scene']), \
                 patch('application_timing.read_external',side_effect=lambda p,g:events.append('copy') or application_data(game)['application_timing']), \
                 patch('application_timing.verify_external_originals',side_effect=lambda p,g:events.append('verify')):
                pair = trace.capture_pair(12,profile,application_timing=True)
                opened.assert_called_once_with(12,profile)
                self.assertEqual(pair,(application_data(game),application_data(game)))
                self.assertEqual(events,['verify','copy','copy','verify'])
            value = record(game,read=lambda:application_data(game),application_timing=True)
            self.assertEqual(value['version'],3)
            self.assertIs(value['limits']['application_timing'],True)
            summary = report.check(value)
            self.assertFalse(summary['attachment_observed'])
            self.assertFalse(summary['owner_progress_tested'])
            self.assertIn('application_timing',summary['last'])

    def test_application_timing_signed_zero_pairs_and_wrong_format_refusal(self):
        negative = application_data('ysx')
        positive = copy.deepcopy(negative)
        positive['application_timing']['delta_seconds'] = 0.
        wrapped = copy.deepcopy(negative)
        wrapped['application_timing']['update_counter'] = 0
        pairs = iter([(negative,positive),(positive,positive),(wrapped,wrapped)])
        value = record('ysx',application_timing=True,read_pair=lambda:next(pairs))
        replay = report.check(value)
        self.assertEqual(replay['transition_gaps'],1)
        self.assertEqual(replay['last']['application_timing']['update_counter'],0)
        self.assertEqual(struct.pack('<f',replay['last']['application_timing']['delta_seconds']),bytes.fromhex('00000080'))
        for mutate in (lambda v:v.update(version=2),lambda v:v['limits'].update(framework_timing=True),
                       lambda v:v['limits'].update(application_timing=1),
                       lambda v:v['observations'][0]['after'].pop('application_timing'),
                       lambda v:v['observations'][0]['after']['application_timing'].update(delta_seconds=.1)):
            invalid = copy.deepcopy(value)
            mutate(invalid)
            with self.assertRaises(ValueError):
                report.check(invalid)

    def test_application_timing_selection_refuses_before_process_access(self):
        with patch('game_live_backend.ProfileProcess',side_effect=AssertionError('Opened unsupported process')):
            for game in ('sky1','sky2','daybreak1','daybreak2','horizon','kyoto'):
                with self.assertRaises(ValueError):
                    trace.capture_pair(12,select_profile(game,'core-lifecycle'),application_timing=True)
            with self.assertRaises(ValueError):
                trace.options(select_profile('ysx','core-lifecycle'),framework_timing=True,application_timing=True)

    def test_no_module_startup_refuses_before_memory_reads(self):
        calls = []
        value = record('ysx',identify=lambda:identity('ysx'),read=lambda:calls.append('read'),require_no_module=True)
        self.assertEqual(value['status'],'refused')
        self.assertIn('module was observed',value['error']['message'])
        self.assertEqual(calls,[])
        result = record('ysx',require_no_module=True)
        self.assertEqual(result['version'],1)
        self.assertFalse(report.check(result)['attachment_observed'])

    def test_clock_pair_uses_one_verified_handle_with_body_checks_around_both_copies(self):
        from unittest.mock import MagicMock
        for game in ('daybreak1','daybreak2','horizon','kyoto'):
            profile=select_profile(game,'core-lifecycle');process=object();context=MagicMock();context.__enter__.return_value=process;events=[]
            with patch('game_live_backend.ProfileProcess',return_value=context) as opened,\
                 patch('application_state.capture_from',side_effect=lambda p,g:dict(snapshot=dict(state_id=1))) as app,\
                 patch('current_scene.capture_from',return_value=data(game)['current_scene']) as scene,\
                 patch('framework_timing.read',side_effect=lambda p,g:events.append('copy') or timed_data(game)['framework_timing']) as clock,\
                 patch('framework_timing.verify_originals',side_effect=lambda p,g:events.append('verify')) as verify,\
                 patch('application_state.capture',side_effect=AssertionError('Reopened process')):
                pair=trace.capture_pair(12,profile)
                self.assertEqual(pair,(timed_data(game),timed_data(game)));opened.assert_called_once_with(12,profile)
                self.assertEqual(events,['verify','copy','copy','verify'])
                for reader in (app,scene,clock,verify):self.assertEqual(reader.call_count,2)
                context.__exit__.assert_called_once()

    def test_paired_provider_keeps_exact_match_gaps_and_refuses_partial_packets(self):
        negative=timed_data('daybreak1');positive=copy.deepcopy(negative);positive['framework_timing']['clamped_step_seconds']=0.
        pairs=iter([(negative,positive),(positive,positive),(negative,negative)])
        value=record('daybreak1',framework_timing=True,read_pair=lambda:next(pairs),read=lambda:self.fail('Pair reopened'))
        self.assertEqual(value['status'],'stored-recorded');self.assertEqual(report.check(value)['transition_gaps'],1)
        for bad in ((negative,),[negative,negative],(negative,data('daybreak1'))):
            value=record('daybreak1',framework_timing=True,read_pair=lambda:bad,read=lambda:self.fail('Pair fell back'))
            self.assertEqual(value['status'],'refused');self.assertEqual(value['observations'],[])

    def test_external_clock_needs_no_attachment_or_owner_advancement(self):
        with patch.dict(sys.modules,{'console':None}),patch('ctypes.WinDLL',create=True,side_effect=AssertionError('Game opened')):
            for game in ('daybreak1','daybreak2','horizon','kyoto'):
                value=record(game,read=lambda:timed_data(game),framework_timing=True)
                checked=report.check(value)
                self.assertEqual(value['version'],2);self.assertIs(value['limits']['framework_timing'],True)
                self.assertEqual(checked['status'],'passed');self.assertFalse(checked['attachment_observed'])
                self.assertFalse(checked['owner_progress_tested']);self.assertFalse(checked['native_api_tested'])
                self.assertIn('framework_timing',checked['last'])
                self.assertEqual(trace.wire(value['observations'][0]['after'],select_profile(game,'core-lifecycle')),
                                 trace.wire(timed_data(game),select_profile(game,'core-lifecycle')))

    def test_clock_signed_zero_transition_is_a_gap_and_later_words_can_change(self):
        negative=timed_data('daybreak1');positive=copy.deepcopy(negative);positive['framework_timing']['clamped_step_seconds']=0.
        advanced=copy.deepcopy(positive);advanced['framework_timing']['history_next']=0
        values=iter([negative,positive,positive,positive,advanced,advanced])
        value=record('daybreak1',read=lambda:next(values),framework_timing=True)
        self.assertEqual(value['status'],'stored-recorded');self.assertEqual(len(value['gaps']),1)
        self.assertEqual(report.check(value)['stored_observations'],2)
        self.assertEqual(value['summary']['last']['framework_timing']['history_next'],0)

    def test_clock_replay_binds_version_definition_and_every_packet(self):
        good=record('daybreak2',read=lambda:timed_data('daybreak2'),framework_timing=True)
        changes=[lambda v:v.update(version=1),lambda v:v['limits'].pop('framework_timing'),
                 lambda v:v['limits'].update(framework_timing=False),lambda v:v['limits'].update(framework_timing=1),
                 lambda v:v['observations'][0]['before'].pop('framework_timing'),
                 lambda v:v['observations'][0]['after']['framework_timing'].update(history_count=True),
                 lambda v:v['observations'][0]['after']['framework_timing'].update(clamped_step_seconds=0.),
                 lambda v:v['summary']['last'].pop('framework_timing')]
        for change in changes:
            value=copy.deepcopy(good);change(value)
            with self.assertRaises(ValueError):report.check(value)
        legacy=record('daybreak2');legacy['observations'][0]['after']['framework_timing']=timed_data('daybreak2')['framework_timing']
        with self.assertRaises(ValueError):report.check(legacy)
        missing=record('daybreak2',framework_timing=True)
        self.assertEqual(missing['status'],'refused');self.assertEqual(missing['observations'],[])

    def test_clock_capture_dispatch_and_profile_refusal_precede_reads(self):
        for game in GAMES:
            profile=select_profile(game,'core-lifecycle')
            with patch('application_state.capture',return_value=dict(snapshot=dict(state_id=1))) as state,\
                 patch('current_scene.capture',return_value=data(game)['current_scene']) as scene,\
                 patch('framework_timing.capture',return_value=timed_data(game)['framework_timing']) as clock:
                if game in ('daybreak1','daybreak2','horizon','kyoto'):
                    value=trace.capture(12,profile,True);self.assertEqual(value,timed_data(game));clock.assert_called_once_with(12,profile)
                else:
                    with self.assertRaises(ValueError):trace.capture(12,profile,True)
                    state.assert_not_called();scene.assert_not_called();clock.assert_not_called()

    def test_clock_cli_plans_supported_profiles_and_refuses_other_builds_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            for game in GAMES:
                output=Path(tmp)/(game+'.json');args=['trace','--game',game,'--framework-timing','--plan','--output',str(output)]
                with patch('sys.argv',args),patch.object(trace,'live_record',side_effect=AssertionError('Process opened')),redirect_stdout(io.StringIO()):
                    self.assertEqual(trace.main(),0 if game in ('daybreak1','daybreak2','horizon','kyoto') else 2)
                self.assertFalse(output.exists())

    def test_all_eight_identical_stored_observations_need_no_module_or_progress(self):
        with patch.dict(sys.modules,{'console':None}),patch('ctypes.WinDLL',create=True,side_effect=AssertionError('Game opened')):
            for game in GAMES:
                value=record(game);checked=report.check(value)
                self.assertEqual(value['status'],'stored-recorded');self.assertEqual(checked['status'],'passed')
                self.assertFalse(checked['attachment_observed']);self.assertFalse(checked['owner_progress_tested']);self.assertFalse(checked['native_api_tested'])
                self.assertEqual(value['observations'][0]['after'],value['observations'][1]['after'])

    def test_each_own_state_scene_or_map_condition_preserves_representation(self):
        for game in GAMES:
            value=data(game)
            conditions=dict(map_id=value['field']['map_id']) if game.startswith('sky') else dict(state_id=1,scene_identifier=value['current_scene']['value'])
            result=record(game,**conditions);self.assertEqual(result['status'],'stored-condition-met')
            self.assertEqual(report.check(result)['status'],'passed')

    def test_capture_dispatch_uses_existing_independent_readers_only(self):
        for game in GAMES:
            p=select_profile(game,'core-lifecycle');expected=data(game)
            if game.startswith('sky'):
                with patch('known_field.capture',return_value=expected['field']) as reader:
                    actual=trace.capture(12,p);reader.assert_called_once_with(12,p)
            else:
                with patch('application_state.capture',return_value=dict(snapshot=expected['application_state'])) as state,\
                     patch('current_scene.capture',return_value=expected['current_scene']) as scene:
                    actual=trace.capture(12,p);state.assert_called_once_with(12,p);scene.assert_called_once_with(12,p)
            self.assertEqual(trace.wire(actual,p),trace.wire(expected,p))

    def test_signed_zero_pair_change_is_a_gap_then_new_stored_samples(self):
        negative=data('sky1');positive=copy.deepcopy(negative);positive['field']['position'][0]=0.
        values=iter([negative,positive,positive,positive,positive,positive])
        result=record(read=lambda:next(values));self.assertEqual(result['status'],'stored-recorded')
        self.assertEqual(len(result['gaps']),1);self.assertEqual(report.check(result)['transition_gaps'],1)

    def test_internal_reader_transition_resets_without_hiding_refusal(self):
        calls=[0]
        def read():
            calls[0]+=1
            if calls[0]==1:raise ObservationTransition('generated root transition')
            return data('sky2')
        value=record('sky2',read=read);self.assertEqual(value['status'],'stored-recorded');self.assertEqual(len(value['gaps']),1)
        self.assertEqual(report.check(value)['status'],'passed')
        for error in (ValueError('bad field type'),OSError('unreadable source')):
            with self.subTest(error=type(error).__name__):
                value=record(read=lambda:(_ for _ in ()).throw(error));self.assertEqual(value['status'],'refused')
                self.assertEqual(value['observations'],[]);self.assertEqual(report.check(value)['status'],'failed')

    def test_checked_absence_records_but_never_satisfies_a_map_or_state(self):
        for game in ('sky1','kyoto'):
            value=data(game)
            if game=='sky1':value['field']=None;condition=dict(map_id='mp0001')
            else:value.update(application_state=None,current_scene=None);condition=dict(state_id=1)
            self.assertEqual(report.check(record(game,read=lambda:copy.deepcopy(value)))['status'],'passed')
            failed=record(game,read=lambda:copy.deepcopy(value),timeout=.2,interval=.05,**condition)
            self.assertEqual(failed['status'],'timed-out');self.assertEqual(report.check(failed)['status'],'failed')

    def test_fresh_identity_and_shared_provider_races_refuse(self):
        for field in ('creation_filetime','image_base'):
            shared=idn('sky1');calls=[0]
            def identify():
                calls[0]+=1
                if calls[0]==3:shared[field]+=1
                return shared
            value=record(identify=identify);self.assertEqual(value['status'],'refused');self.assertEqual(value['observations'],[])
            self.assertNotEqual(value['identity'][field],shared[field])

    def test_external_identity_mode_never_weakens_default_native_guard(self):
        p=select_profile('sky1','core-lifecycle');value=idn('sky1')
        with self.assertRaises(ValueError):identity_check(value,p)
        identity_check(value,p,require_attachment=False)
        with self.assertRaises(ValueError):identity_check(value,p,require_attachment=0)
        value['sha256']='0'*64
        with self.assertRaises(ValueError):identity_check(value,p,require_attachment=False)

    def test_invalid_options_and_builds_refuse_before_read(self):
        for game in GAMES:
            p=select_profile(game,'core-lifecycle')
            for bad in [dict(samples=True),dict(samples=1),dict(timeout=float('nan')),dict(interval=0),
                        dict(state_id=1) if game.startswith('sky') else dict(map_id='mp0001')]:
                with self.subTest(game=game,bad=bad),self.assertRaises(ValueError):trace.options(p,**bad)
            with self.assertRaises(ValueError):trace.options(dict(p,sha256='0'*64))

    def test_late_final_read_cannot_complete_a_stored_condition(self):
        clock=Clock();p=select_profile('sky1','core-lifecycle')
        def read():clock.now+=.03;return data('sky1')
        value=trace.record(p,lambda:idn('sky1'),read,timeout=.16,interval=.05,clock=clock,sleep=clock.sleep)
        self.assertEqual(value['status'],'timed-out');self.assertEqual(len(value['observations']),2)
        self.assertEqual(report.check(value)['status'],'failed')

    def test_snapshot_schemas_float32_and_unsupported_fields_refuse(self):
        p=select_profile('sky1','core-lifecycle')
        for change in [lambda v:v.update(atomic=0),lambda v:v.update(kind='application-scene'),
                       lambda v:v['field']['position'].__setitem__(0,.1),lambda v:v['field']['position'].__setitem__(1,True),
                       lambda v:v['field'].update(battle_count=True)]:
            value=data('sky1');change(value)
            with self.assertRaises((ValueError,OverflowError)):trace.snapshot(value,p)
        value=data('kyoto');value['application_state']['state_id']=True
        with self.assertRaises(ValueError):trace.snapshot(value,select_profile('kyoto','core-lifecycle'))

    def test_saved_summary_limits_identity_source_and_scope_corruptions_refuse(self):
        good=record('kyoto')
        changes=[lambda v:v.update(owner_progress_tested=True),lambda v:v.update(native_api_tested=True),
                 lambda v:v.update(format='fdkss.game-state-trace'),lambda v:v['limits'].update(samples=3),
                 lambda v:v['summary'].update(stored_observations=9),lambda v:v['observations'][0].update(identity_after='0'*64),
                 lambda v:v['observations'][0]['after']['application_state'].update(state_id=2),
                 lambda v:v['identity'].update(sha256='0'*64)]
        for change in changes:
            value=copy.deepcopy(good);change(value)
            with self.assertRaises(ValueError):report.check(value)

    def test_event_order_and_continuation_after_success_refuse(self):
        value=record();value['observations'][1]['elapsed_seconds']=value['observations'][0]['elapsed_seconds']
        with self.assertRaises(ValueError):report.check(value)
        value=record();extra=copy.deepcopy(value['observations'][-1]);extra['elapsed_seconds']+=.2
        value['observations'].append(extra);value['seconds']+=.2
        with self.assertRaises(ValueError):report.check(value)

    def test_file_audit_preserves_failures_and_refuses_duplicate_captures(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'one.json';p.write_text(json.dumps(record()),encoding='utf8')
            self.assertEqual(report.audit(p)['status'],'passed');q=Path(tmp)/'copy.json';q.write_bytes(p.read_bytes())
            self.assertEqual(report.report([p,q])['status'],'failed')
            p.write_text('{"status":"refused"}',encoding='utf8');self.assertEqual(report.audit(p)['status'],'failed')
            p.write_bytes(b'x'*(trace.MAX_BYTES+1));self.assertEqual(report.audit(p)['status'],'failed')

    def test_cli_plan_is_offline_for_all_eight_and_never_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for game in GAMES:
                p=Path(tmp)/(game+'.json');stdout=io.StringIO()
                with patch('sys.argv',['trace','--game',game,'--plan','--output',str(p)]),patch.object(trace,'live_record',side_effect=AssertionError('Plan opened process')),redirect_stdout(stdout):
                    self.assertEqual(trace.main(),0)
                value=json.loads(stdout.getvalue());self.assertFalse(value['requires_fdkss_module']);self.assertFalse(p.exists())

    def test_cli_output_race_preserves_other_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'trace.json'
            def race(*a,**kw):p.write_text('other writer');return record()
            with patch('sys.argv',['trace','--game','sky1','--pid','12','--output',str(p)]),patch('sys.platform','win32'),patch.object(trace,'live_record',side_effect=race),redirect_stdout(io.StringIO()):
                self.assertEqual(trace.main(),2)
            self.assertEqual(p.read_text(),'other writer')

if __name__=='__main__':unittest.main()
