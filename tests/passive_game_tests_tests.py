"""Passive planning/identity/budget/transport checks; generated sessions only."""
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import passive_game_tests as passive
from run_game_tests import select_profile


GAMES=('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon')


def manifest(games=('ysx',), *, kind='core'):
    sessions=[];checks=[]
    for n,game in enumerate(games):
        sessions.append(dict(id=game,game=game,pid=10+n,creation_filetime=30+n,mod='Probe',module_path='E:\\stage\\fdkss.dll',module_sha256='a'*64))
        check=dict(id=game+'-check',session=game,kind=kind,samples=2,timeout=2,interval=.1)
        if kind!='core':check.update(criteria=dict(format='fdkss.actor-export-query',version=1,where={}),max_records=0)
        checks.append(check)
    return dict(format='fdkss.passive-game-tests',version=1,budget_seconds=10,sessions=sessions,checks=checks)


def identity(session, profile):
    return dict(pid=session['pid'],creation_filetime=session['creation_filetime'],path='C:\\Games\\'+profile['executable'],sha256=profile['sha256'],image_base=0x140000000,
        modules=[dict(name='fdkss.dll',path=session['module_path'],disk_sha256=session['module_sha256'],base=0x200000000,size=65536)])


def sample(check,session,profile,timeout):
    status=dict(observation=dict(mods=[session['mod']]))
    return dict(status='passed' if check['kind']=='core' else 'observed',identity=identity(session,profile),
        observations=[dict(evidence={('api' if check['kind']=='core' else 'status'):status})])


class PassiveTests(unittest.TestCase):
    def test_all_eight_core_and_all_supported_owned_kinds_validate_offline(self):
        import importlib
        with patch('ctypes.WinDLL',create=True,side_effect=AssertionError('Process access during plan')):
            self.assertEqual(len(passive.validate(manifest(GAMES))),8)
            for kind,(module,_) in passive.live_actor_query.KINDS.items():
                for game in importlib.import_module(module).PROFILES:passive.validate(manifest((game,),kind=kind))
            with self.assertRaises(ValueError):passive.validate(manifest(('sky1',),kind='metadata'))

    def test_invalid_plan_never_creates_output_or_queries_identity(self):
        mutations=[lambda v:v.update(version=True),lambda v:v.update(budget_seconds=float('nan')),lambda v:v.update(budget_seconds=61),
            lambda v:v['sessions'][0].update(pid=True),lambda v:v['sessions'][0].update(creation_filetime=0),lambda v:v['sessions'][0].update(module_path='fdkss.dll'),
            lambda v:v['sessions'][0].update(module_sha256='unknown'),lambda v:v['checks'][0].update(id='../escape'),lambda v:v['checks'][0].update(session='unknown'),
            lambda v:v['checks'][0].update(kind='lua',source='return 1'),lambda v:v['checks'][0].update(timeout=61),lambda v:v['checks'][0].update(state_id=999),
            lambda v:v['checks'][0].update(id='result'),lambda v:v['checks'][0].update(id='manifest'),
            lambda v:v['checks'][0].update(id='con'),lambda v:v['checks'][0].update(id='lpt1')]
        with tempfile.TemporaryDirectory() as tmp:
            for mutate in mutations:
                value=manifest();mutate(value);target=Path(tmp)/'new'
                with self.assertRaises((ValueError,TypeError)):
                    passive.run(value,target,identify=lambda *_:self.fail('Process access before complete validation'))
                self.assertFalse(target.exists())

    def test_sequential_checks_store_receipts_and_preserve_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            def checked(*args):calls.append(args[0]['session']);return sample(*args)
            result=passive.run(manifest(GAMES),Path(tmp)/'evidence',identify=identity,sample=checked)
            self.assertEqual(result['status'],'passed');self.assertEqual(calls,list(GAMES));self.assertEqual(result['remaining_checks'],0)
            self.assertEqual(len(result['identities']),8)
            for row in result['checks']:self.assertTrue((Path(tmp)/'evidence'/row['receipt']).is_file())
            with self.assertRaises(FileExistsError):passive.run(manifest(),Path(tmp)/'evidence',identify=identity,sample=checked)
            self.assertEqual(len(calls),8)

    def test_failed_or_paused_sample_stops_without_replay(self):
        value=manifest();value['checks'].append(dict(value['checks'][0],id='later'))
        for status in ('failed','timed-out','unavailable','refused'):
            with tempfile.TemporaryDirectory() as tmp:
                def fail(check,session,profile,timeout):return dict(status=status,identity=identity(session,profile),observations=[])
                runner=Mock(side_effect=fail);result=passive.run(value,Path(tmp)/'out',identify=identity,sample=runner)
                self.assertEqual(result['status'],'stopped');self.assertEqual(runner.call_count,1);self.assertEqual(result['remaining_checks'],1)

    def test_pid_creation_module_and_inflight_identity_changes_refuse(self):
        for mutate in [lambda v:v.update(creation_filetime=999),lambda v:v.update(sha256='0'*64),
                       lambda v:v['modules'][0].update(disk_sha256='b'*64),lambda v:v['modules'].append(dict(v['modules'][0],base=0x300000000))]:
            with tempfile.TemporaryDirectory() as tmp:
                def wrong(session,profile):v=identity(session,profile);mutate(v);return v
                runner=Mock(side_effect=sample);result=passive.run(manifest(),Path(tmp)/'out',identify=wrong,sample=runner)
                self.assertEqual(result['status'],'refused');runner.assert_not_called()
        with tempfile.TemporaryDirectory() as tmp:
            count=[0]
            def changed(session,profile):
                count[0]+=1;v=identity(session,profile)
                if count[0]==3:v['modules'][0]['base']+=4096
                return v
            result=passive.run(manifest(),Path(tmp)/'out',identify=changed,sample=sample)
            self.assertEqual(result['status'],'refused');self.assertEqual(len(result['checks']),1)
            self.assertTrue((Path(tmp)/'out'/result['checks'][0]['receipt']).exists())

    def test_budget_and_stop_control_do_not_start_another_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            now=[0.];value=manifest();value['budget_seconds']=1;value['checks'].append(dict(value['checks'][0],id='later'))
            def slow(*args):self.assertLessEqual(args[3],1);now[0]=2;return sample(*args)
            runner=Mock(side_effect=slow);result=passive.run(value,Path(tmp)/'out',identify=identity,sample=runner,clock=lambda:now[0])
            self.assertEqual(result['status'],'stopped');self.assertEqual(runner.call_count,1)
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/'out'
            def stop(session,profile):(target/'STOP').touch();return identity(session,profile)
            runner=Mock(side_effect=sample);result=passive.run(manifest(),target,identify=stop,sample=runner)
            self.assertEqual(result['status'],'stopped');runner.assert_not_called()

    def test_owned_query_files_bind_canonical_spec_and_loaded_mod(self):
        with tempfile.TemporaryDirectory() as tmp:
            value=manifest(kind='metadata');target=Path(tmp)/'out';result=passive.run(value,target,identify=identity,sample=sample)
            self.assertEqual(result['status'],'passed');query=json.loads((target/'ysx-check.query.json').read_text());self.assertEqual(query,value['checks'][0]['criteria'])
            receipt=json.loads((target/'ysx-check.json').read_text());self.assertEqual(receipt['mod'],'Probe');self.assertEqual(len(receipt['query_sha256']),64)
        with tempfile.TemporaryDirectory() as tmp:
            def absent(*args):v=sample(*args);v['observations'][0]['evidence']['api']['observation']['mods']=[];return v
            result=passive.run(manifest(),Path(tmp)/'out',identify=identity,sample=absent);self.assertEqual(result['status'],'refused')

    def test_cli_plan_duplicates_bounds_and_no_side_effects(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'manifest.json';path.write_text(json.dumps(manifest(GAMES)),encoding='utf8')
            with patch('sys.argv',['passive',str(path),'--plan']),patch('passive_game_tests.identify_live',side_effect=AssertionError('Live plan')),patch('sys.stdout',new=io.StringIO()) as out:
                self.assertEqual(passive.main(),0);self.assertEqual(json.loads(out.getvalue())['sessions'],8)
            for data in [b'{"x":1,"x":2}',b'{"x":NaN}',b'x'*(passive.MAX_MANIFEST+1)]:
                path.write_bytes(data)
                with self.assertRaises(ValueError):passive.load_manifest(path)

    def test_core_trace_transport_is_in_process_and_deadline_bounded(self):
        import game_state_trace
        execute=Mock(return_value='copied')
        modules={'console':SimpleNamespace(execute=execute),'game_live_backend':SimpleNamespace(capture_framework=Mock())}
        def consume(profile,query,*args):return query('fixed-read-only-source')
        def record(profile,identify,sample,**options):return sample()
        with patch.dict('sys.modules',modules),patch('game_state_trace.checked_sample',side_effect=consume),patch('game_state_trace.record',side_effect=record),patch('game_state_trace.time.monotonic',return_value=0):
            self.assertEqual(game_state_trace.live_record(10,select_profile('ysx','core-lifecycle'),'Probe',Path('.'),timeout=2),'copied')
        execute.assert_called_once_with(10,'Probe','fixed-read-only-source',timeout=2000)
        execute.reset_mock()
        with patch.dict('sys.modules',modules),patch('game_state_trace.checked_sample',side_effect=consume),patch('game_state_trace.record',side_effect=record),patch('game_state_trace.time.monotonic',side_effect=[0,4]):
            with self.assertRaises(TimeoutError):game_state_trace.live_record(10,select_profile('ysx','core-lifecycle'),'Probe',Path('.'),timeout=2)
        execute.assert_not_called()


if __name__=='__main__':unittest.main()
