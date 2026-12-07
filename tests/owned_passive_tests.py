"""Owned passive orchestration over real codecs and generated sessions only."""
import copy,hashlib,json,shutil,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
import prepare_passive_game_tests as preparation
import passive_game_tests as passive
from game_test_report import passive_batch_evidence
from run_game_tests import Runner,select_profile
from passive_game_report_tests import GAMES,Clock,core_fixture,identity,batch
from live_actor_query_report_tests import fixture as query_fixture

def read(p):return json.loads(p.read_text(encoding='utf8'))
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf8')

def run_generated(manifest,output,idn,raw):
    clock=Clock();base=300 if 'after-reload' in str(output) else 100
    def sample(check,session,profile,limit):
        if check['kind']=='core':value=core_fixture(profile,check,idn,limit,session['mod'],base)
        else:
            value=query_fixture(profile['id'],check['kind'],spec=check['criteria'],mod=session['mod'],
                                maximum=check['max_records'],timeout=limit,interval=check['interval'],counts=(base+1,base+2))
            value['identity']=copy.deepcopy(idn)
        clock.now+=value['seconds']+.001;return value
    result=passive.run(manifest,output,raw=raw,identify=lambda s,p:copy.deepcopy(idn),sample=sample,clock=clock)
    assert result['status']=='passed',result

def runner(root,game,source=None):
    root.mkdir();r=Runner.__new__(Runner);r.output=root;r.repo=ROOT;r.profile=select_profile(game,'core-lifecycle')
    idn=identity(game);idn.update(pid=777,creation_filetime=999);m=idn['modules'][0]
    r.args=SimpleNamespace(passive_batch_source=source,with_passive_checks=True,with_background_trace=True)
    r.backend=SimpleNamespace(child=SimpleNamespace(pid=777),original=copy.deepcopy(idn))
    r.result=dict(scenario='core-lifecycle',module=dict(path=m['path'],base=m['base'],sha256=m['disk_sha256']))
    options=dict(reuse_batch=source) if source else dict(with_owned_counts=True)
    r.passive_configuration=preparation.configuration(game,None,'IntegrationProbe',**options);r.commands=[]
    def command(args,limit):
        r.commands.append(args)
        if Path(args[1]).name=='prepare_passive_game_tests.py':
            def option(name):return args[args.index(name)+1]
            extra=dict(reuse_batch=option('--reuse-batch')) if '--reuse-batch' in args else dict(with_owned_counts=True)
            value=preparation.prepare(game,int(option('--pid')),option('--mod'),option('--output'),identify=lambda *a:copy.deepcopy(idn),**extra)
            return json.dumps(value)
        if Path(args[1]).name=='passive_game_tests.py':
            manifest,raw=passive.load_manifest(args[2]);run_generated(manifest,args[args.index('--output')+1],idn,raw);return '{}'
        raise AssertionError('Unexpected subprocess')
    r.run_command=command
    return r,idn


class OwnedPassiveTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)

    def test_failed_spatial_triplets_are_saved_classified_and_still_raise(self):
        import scene_actor_spatial as spatial
        from scene_actor_spatial_tests import Memory
        good=spatial.capture_from(Memory('daybreak1'),select_profile('daybreak1','core-lifecycle'))
        for mode,classification in [('value','record-values-mismatch'),('order','record-order-or-header-mismatch'),('absent','api-absence')]:
            r,idn=runner(self.root/mode,'daybreak1');bad=copy.deepcopy(good)
            if mode=='value':bad['actors'][0]['translation'][1]=99.
            elif mode=='order':bad['actors'].reverse()
            else:bad=None
            r.run_command=lambda *a,**kw:json.dumps(dict(scene_actor_spatial=dict(snapshot=bad)))
            r.poll=lambda operation,predicate,timeout:operation()
            with patch.object(spatial,'capture',side_effect=[good,good]),self.assertRaisesRegex(AssertionError,'Spatial API differs'):
                r.copied_actor_sample('after-reload','scene_actor_spatial')
            summary=r.result['copied_actor_failures'][0];self.assertEqual(summary['classification'],classification)
            self.assertTrue(summary['source_stable']);self.assertEqual(summary['status'],'failed-comparison')
            artifact=r.output/summary['artifact'];packet=read(artifact)
            self.assertEqual(summary['sha256'],hashlib.sha256(artifact.read_bytes()).hexdigest())
            self.assertEqual(spatial.bits(packet['before']),spatial.bits(good));self.assertEqual(spatial.bits(packet['after']),spatial.bits(good))
            self.assertEqual(spatial.bits(packet['api']),spatial.bits(bad));self.assertEqual(packet['identity']['pid'],777)

    def test_all_eight_actual_helper_paths_and_fourteen_owned_defaults_replay(self):
        checks=0;observations=0
        with patch('ctypes.WinDLL',create=True,side_effect=AssertionError('Synthetic game access')):
            for game in GAMES:
                r,idn=runner(self.root/game,game)
                for label in ('before-reload','after-reload'):r.passive_check_sample(label)
                result=passive_batch_evidence(r.result,r.output,r.profile,idn)
                self.assertEqual(result['mode'],'supported-counts');self.assertEqual(len(r.commands),4)
                checks+=result['checks'];observations+=result['observations']
                for command in r.commands[::2]:self.assertIn('--pid',command);self.assertIn('--with-owned-counts',command)
        self.assertEqual((checks,observations),(44,88))

    def test_reused_source_is_frozen_declared_only_and_historical_pins_are_replaced(self):
        source=batch(self.root/'source');(source.parent/'unlisted.txt').write_text('not a declared input')
        r,idn=runner(self.root/'owned','ysx',source)
        r.passive_check_sample('before-reload')
        self.assertFalse((r.output/'passive-source/unlisted.txt').exists())
        original=read(source);original['status']='stopped';write(source,original)
        # The second phase consumes the already audited frozen copy.
        r.passive_check_sample('after-reload');result=passive_batch_evidence(r.result,r.output,r.profile,idn)
        self.assertEqual(result['mode'],'reused-batch')
        for row in r.result['passive_batches']:
            value,_=passive.load_manifest(r.output/row['manifest']);session=value['sessions'][0]
            self.assertEqual((session['pid'],session['creation_filetime'],session['mod']),(777,999,'IntegrationProbe'))
            self.assertEqual(row['source']['batch_sha256'],hashlib.sha256((r.output/'passive-source/result.json').read_bytes()).hexdigest())

    def test_phase_mode_identity_manifest_and_child_corruptions_refuse(self):
        r,idn=runner(self.root/'base','kyoto')
        for label in ('before-reload','after-reload'):r.passive_check_sample(label)
        for mode in ('missing-phase','reordered','mode','stale-parent','module','prepared-manifest','preparation','child'):
            folder=self.root/mode;shutil.copytree(r.output,folder);value=copy.deepcopy(r.result);current=copy.deepcopy(idn)
            row=value['passive_batches'][0]
            if mode=='missing-phase':value['passive_batches'].pop()
            elif mode=='reordered':value['passive_batches'].reverse()
            elif mode=='mode':row['mode']='reused-batch'
            elif mode=='stale-parent':current['creation_filetime']+=1
            elif mode=='module':value['module']['base']+=1
            elif mode=='prepared-manifest':
                p=folder/row['manifest'];v=read(p);v['checks'][0]['timeout']=9;write(p,v)
            elif mode=='preparation':
                p=folder/row['preparation'];v=read(p);v['reused_batch']={};write(p,v)
            else:
                p=folder/'passive-before-reload/kyoto-spatial.json';v=read(p);v['status']='timed-out';write(p,v)
            with self.subTest(mode=mode),self.assertRaises((ValueError,KeyError,OSError,TypeError)):
                passive_batch_evidence(value,folder,r.profile,current)

    def test_prepared_identity_or_preflight_definition_mismatch_stops_before_sampler(self):
        for mode in ('pid','mod','checks','source'):
            r,idn=runner(self.root/mode,'daybreak1');original=r.run_command
            def command(args,limit):
                self.assertEqual(Path(args[1]).name,'prepare_passive_game_tests.py')
                raw=original(args,limit);value=json.loads(raw);p=Path(args[args.index('--output')+1]);manifest=read(p)
                if mode=='pid':manifest['sessions'][0]['pid']+=1
                elif mode=='mod':manifest['sessions'][0]['mod']='Other'
                elif mode=='checks':manifest['checks'][0]['timeout']=9
                else:value['reused_batch']={}
                write(p,manifest);value['manifest_sha256']=hashlib.sha256(p.read_bytes()).hexdigest();return json.dumps(value)
            r.run_command=command
            with self.subTest(mode=mode),self.assertRaisesRegex(AssertionError,'Prepared passive checks differ'):
                r.passive_check_sample('before-reload')
            self.assertEqual(len(r.commands),1);self.assertNotIn('passive_batches',r.result)

    def test_copied_or_retimestamped_phase_and_stale_trace_link_refuse(self):
        for retimestamp in (False,True):
            r,idn=runner(self.root/str(retimestamp),'kyoto')
            for label in ('before-reload','after-reload'):r.passive_check_sample(label)
            before=r.output/'passive-before-reload';after=r.output/'passive-after-reload';original=read(after/'result.json')
            shutil.copytree(before,after,dirs_exist_ok=True)
            if retimestamp:
                value=read(after/'result.json');value.update(started_utc=original['started_utc'],completed_utc=original['completed_utc']);write(after/'result.json',value)
            r.result['passive_batches'][1]['sha256']=hashlib.sha256((after/'result.json').read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError,'Duplicate passive|did not advance'):
                passive_batch_evidence(r.result,r.output,r.profile,idn)
        r,idn=runner(self.root/'stale-trace','sky1')
        for label in ('before-reload','after-reload'):r.passive_check_sample(label)
        traces=[dict(label='before-reload',last=dict(owner_thread=10,update_count=150)),
                dict(label='after-reload',last=dict(owner_thread=10,update_count=250))]
        with self.assertRaisesRegex(ValueError,'do not follow'):
            passive_batch_evidence(r.result,r.output,r.profile,idn,traces)

    def test_derived_progress_rereads_refuse_a_batch_or_sampler_race(self):
        import passive_game_report
        for target in ('result.json','kyoto-core.json'):
            r,idn=runner(self.root/target,'kyoto')
            for label in ('before-reload','after-reload'):r.passive_check_sample(label)
            original=passive_game_report.audit
            def race(path):
                result=original(path);file=Path(path)/target;file.write_bytes(file.read_bytes()+b' ');return result
            with patch.object(passive_game_report,'audit',side_effect=race),self.assertRaisesRegex(ValueError,'changed after audit'):
                passive_batch_evidence(r.result,r.output,r.profile,idn)

    def test_state_trace_and_passive_work_share_the_same_background_operation(self):
        r,idn=runner(self.root/'owned','sky2');r.window_controller=object();events=[]
        r.capture_state_trace=lambda label:events.append('trace-'+label)
        r.passive_check_sample=lambda label:events.append('passive-'+label)
        def background(controller,operation):
            self.assertIs(controller,r.window_controller);events.append('minimized');operation();events.append('restored');return dict(status='passed')
        with patch('game_window_state.run_background',side_effect=background):
            r.state_trace('before-reload');r.state_trace('after-reload')
        self.assertEqual(events,['minimized','trace-before-reload','passive-before-reload','restored',
                                 'minimized','trace-after-reload','passive-after-reload','restored'])
        self.assertEqual(len(r.result['background_traces']),2)

    def test_matrix_requires_background_state_and_selected_game_source_before_launch(self):
        from run_game_matrix import load_cases
        source=batch(self.root/'source');path=self.root/'matrix.json'
        base=dict(id='owned',game='ysx',scenario='core-lifecycle',executable='ysx.exe',save_root='saves')
        flags=['with-passive-checks','with-background-trace','with-state-trace']
        for game in GAMES:
            write(path,dict(format='fdkss.game-test-matrix',version=1,cases=[dict(base,game=game,options=flags)]))
            self.assertIn('with-passive-checks',load_cases(path)[0]['options'])
        invalid=[dict(options=['with-passive-checks']),dict(options=flags[:-1]),dict(options=flags,scenario='saved-field'),
                 dict(options=[],passive_batch_source=str(source)),dict(options=flags,game='kyoto',passive_batch_source=str(source))]
        for change in invalid:
            write(path,dict(format='fdkss.game-test-matrix',version=1,cases=[dict(base,**change)]))
            with self.subTest(change=change),self.assertRaises(ValueError):load_cases(path)
        write(path,dict(format='fdkss.game-test-matrix',version=1,cases=[dict(base,options=flags,passive_batch_source=str(source))]))
        self.assertEqual(load_cases(path)[0]['passive_batch_source'],source.resolve())

    def test_declared_source_archive_is_reusable_and_tracks_input_drift(self):
        from game_test_inputs import collect,capture,verify,audit
        source=batch(self.root/'source');(source.parent/'unlisted.txt').write_text('not included')
        repo=self.root/'repo'
        for name in ('tools','src/windows','include'):(repo/name).mkdir(parents=True)
        files=collect(repo,repo/'tools',[dict(id='owned',options=[],passive_batch_source=source)])
        self.assertEqual(len(files),9);self.assertTrue(all('unlisted' not in name for name in files))
        snapshot=self.root/'snapshot';value=capture(files,snapshot);self.assertEqual(audit(snapshot,value['content_sha256'])['files'],9)
        archived=snapshot/'files/cases/owned/passive-batch'
        self.assertEqual(set(preparation.batch_inputs(archived)),{name.rsplit('/',1)[1] for name in files})
        source.write_bytes(source.read_bytes()+b' ')
        with self.assertRaises(ValueError):verify(files,value)

    def test_full_saved_matrix_links_default_and_reused_batches_and_refuses_omissions(self):
        from game_test_report_tests import ReportTests
        from game_window_state_tests import background_fixture
        from game_test_report import report
        from game_test_inputs import capture
        for reused in (False,True):
            fixture=ReportTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
            old_path,matrix,old_directory=fixture.matrix()
            source=batch(self.root/('source'+str(reused)),('daybreak1',)) if reused else None
            r,idn=runner(self.root/('owned'+str(reused)),'daybreak1',source)
            native=matrix['native_inputs']['fdkss.dll'];idn['modules'][0]['disk_sha256']=native;r.result['module']['sha256']=native
            for label in ('before-reload','after-reload'):r.passive_check_sample(label)
            root=self.root/('matrix'+str(reused));root.mkdir();directory=root/'trial-01'
            shutil.copytree(old_directory,directory);shutil.copytree(r.output,directory,dirs_exist_ok=True)
            value=read(directory/'result.json');value.update(module=r.result['module'],passive_batches=r.result['passive_batches'])
            background,_,_=background_fixture()
            for phase in background['background_traces']:
                for action in ('minimize','restore'):phase[action].update(pid=idn['pid'],creation_filetime=idn['creation_filetime'])
            value.update(background_traces=background['background_traces']);write(directory/'result.json',value);write(directory/'identity.json',idn)
            for label in ('before-reload','after-reload'):
                trace=read(directory/(label+'.json'));trace['identity']=idn
                if label=='after-reload':
                    from game_state_trace import compact
                    for sample in trace['observations']:sample['evidence']['api']['observation']['updates']['count']+=200
                    trace['summary']['last']=compact(trace['observations'][-1]['evidence'])
                write(directory/(label+'.json'),trace)
            old_snapshot=read(fixture.root/'input-snapshot/inputs.json')
            files={row['name']:fixture.root/'input-snapshot/files'/row['name'] for row in old_snapshot['files']}
            plan=read(files['matrix/manifest.json']);flags=['with-state-trace','with-background-trace','with-passive-checks'];plan['cases'][0]['options']=flags
            if reused:
                plan['cases'][0]['passive_batch_source']=str(source)
                files.update({'cases/trial/passive-batch/'+name:path for name,path in preparation.batch_inputs(r.output/'passive-source').items()})
            plan_path=root/'source-plan.json';write(plan_path,plan);files['matrix/manifest.json']=plan_path
            snapshot=capture(files,root/'input-snapshot');matrix['input_snapshot']['sha256']=snapshot['content_sha256']
            matrix['runs'][0].update(options=flags,input_snapshot_sha256=snapshot['content_sha256'])
            path=root/'matrix.json';write(path,matrix)
            accepted=report([path],require_traces=True);self.assertEqual(accepted['status'],'passed',accepted)
            original=copy.deepcopy(value)
            for missing in ('passive_batches','background_traces'):
                value=copy.deepcopy(original);value.pop(missing);write(directory/'result.json',value)
                self.assertEqual(report([path],require_traces=True)['status'],'failed')
            write(directory/'result.json',original)
            (directory/original['passive_batches'][0]['preparation']).unlink()
            self.assertEqual(report([path],require_traces=True)['status'],'failed')

if __name__=='__main__':unittest.main()
