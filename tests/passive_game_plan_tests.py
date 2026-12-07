"""Fresh passive manifest pins and offline preflight; synthetic identities only."""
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
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import prepare_passive_game_tests as tool
from passive_game_tests import validate,load_manifest
from run_game_tests import select_profile

GAMES=('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto')


def identity(game='ysx',pid=12):
    p=select_profile(game,'core-lifecycle')
    return dict(pid=pid,creation_filetime=123,path='C:\\fixtures\\'+p['executable'],sha256=p['sha256'],image_base=0x140000000,
                modules=[dict(name='fdkss.dll',path='C:\\stage\\fdkss.dll',base=0x200000000,size=4096,disk_sha256='a'*64)])


class PlanTests(unittest.TestCase):
    def test_custom_owned_queries_keep_order_and_embed_exact_saved_criteria(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            metadata = dict(format='fdkss.actor-export-query', version=1,
                            where=dict(class_name='.?AVLightProbeActor@fieldmap@tx2@@', flags=dict(mask=2, value=2)),
                            expect_count={'min': 7})
            spatial = dict(format='fdkss.actor-export-query', version=1,
                           where=dict(translation=dict(component=2, bits_le='00000080')))
            definitions = [metadata, spatial]
            paths = [root / 'metadata query.json', root / 'spatial query.json']
            for path, criteria in zip(paths, definitions, strict=True):
                path.write_text(json.dumps(criteria), encoding='utf8')
            output = root / 'passive.json'
            calls = []
            result = tool.prepare('kyoto', 12, 'Probe', output, with_owned_counts=True,
                                  owned_queries=[f'metadata:{paths[0]}', f'spatial:{paths[1]}'],
                                  samples=3, interval=.25, timeout=5,
                                  identify=lambda *args: (calls.append(args), identity('kyoto'))[1])
            manifest, _ = load_manifest(output)
            checks = manifest['checks']
            self.assertEqual([row['kind'] for row in checks], ['core', 'metadata', 'spatial', 'metadata', 'spatial'])
            self.assertEqual([row['criteria'] for row in checks[-2:]], definitions)
            self.assertTrue(all(row['samples'] == 3 and row['timeout'] == 5 and row['interval'] == .25 for row in checks))
            self.assertTrue(all(row['max_records'] == 0 for row in checks[1:]))
            self.assertEqual([row['check'] for row in result['owned_query_sources']], [row['id'] for row in checks[-2:]])
            self.assertEqual([row['query_sha256'] for row in result['owned_query_sources']],
                             [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths])
            self.assertEqual(len(calls), 2)

    def test_custom_query_refuses_invalid_or_unsupported_input_before_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / 'valid.json'
            path.write_text(json.dumps(dict(format='fdkss.actor-export-query', version=1, where={'flags': {'mask': 2, 'value': 2}})),
                            encoding='utf8')
            malformed = root / 'malformed.json'
            malformed.write_text('{"where":{},"where":{}}', encoding='utf8')
            output = root / 'passive.json'
            cases = [('kyoto', ['metadata'], {}), ('kyoto', [f'core:{path}'], {}),
                     ('kyoto', [f'spatial:{path}'], {}), ('sky2', [f'metadata:{path}'], {}),
                     ('kyoto', [f'metadata:{malformed}'], {}), ('kyoto', [f'metadata:{path}'] * 32, {}),
                     ('kyoto', [f'metadata:{path}'], {'reuse_batch': root / 'unused.json'})]
            for game, queries, options in cases:
                with self.subTest(game=game, queries=len(queries), options=options), self.assertRaises(ValueError):
                    tool.prepare(game, None, 'Probe', output, owned_queries=queries,
                                 identify=lambda *_: self.fail('Opened identity before query validation'),
                                 discover=lambda *_: self.fail('Discovered process before query validation'), **options)
                self.assertFalse(output.exists())

    def test_custom_query_cli_plan_preserves_source_hash_without_capturing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            query = root / 'query.json'
            query.write_text(json.dumps(dict(format='fdkss.actor-export-query', version=1, where={})), encoding='utf8')
            output = root / 'passive.json'
            argv = ['prepare', '--game', 'ysx', '--mod', 'Probe', '--plan', '--output', str(output),
                    '--owned-query', f'metadata:{query}']
            with (patch('sys.argv', argv), patch.object(tool, 'identify_live', side_effect=AssertionError('Plan captured identity')),
                  patch.object(tool, 'discover_live', side_effect=AssertionError('Plan discovered a process')),
                  redirect_stdout(io.StringIO()) as stdout):
                self.assertEqual(tool.main(), 0)
            result = json.loads(stdout.getvalue())
            self.assertEqual(result['checks'], ['core', 'metadata'])
            self.assertEqual(result['owned_query_sources'][0]['query_sha256'], hashlib.sha256(query.read_bytes()).hexdigest())
            self.assertFalse(output.exists())

    def test_application_clock_plans_only_the_two_pinned_nordics(self):
        for game in GAMES:
            with self.subTest(game=game):
                if game in ('ysx','ysxpn'):
                    value = tool.configuration(game,12,'Probe',with_application_timing=True,with_owned_counts=True)
                    self.assertIs(value['checks'][0]['application_timing'],True)
                    self.assertTrue(all('application_timing' not in check for check in value['checks'][1:]))
                else:
                    with self.assertRaises(ValueError):
                        tool.configuration(game,12,'Probe',with_application_timing=True)
        with self.assertRaises(ValueError):
            tool.configuration('ysx',12,'Probe',with_application_timing=True,with_framework_timing=True)

    def test_optional_native_clock_refuses_unsupported_profiles_without_access(self):
        for game in GAMES:
            with tempfile.TemporaryDirectory() as temp:
                output=Path(temp)/'passive.json'
                with self.subTest(game=game):
                    if game in ('daybreak1','daybreak2','horizon','kyoto'):
                        value=tool.configuration(game,12,'Probe',with_framework_timing=True)
                        self.assertEqual([check['kind'] for check in value['checks']],['core'])
                        self.assertIs(value['checks'][0]['framework_timing'],True)
                    else:
                        identity_query=lambda *_:self.fail('Unsupported timing opened a process')
                        with self.assertRaises(ValueError):
                            tool.prepare(game,12,'Probe',output,identify=identity_query,with_framework_timing=True)
                    self.assertFalse(output.exists())

    def test_all_eight_core_and_fourteen_owned_checks_use_current_scopes(self):
        counts=dict(sky1=1,sky2=1,ysx=4,ysxpn=4,daybreak1=3,daybreak2=3,horizon=3,kyoto=3);owned=0
        with tempfile.TemporaryDirectory() as tmp:
            for game in GAMES:
                for enabled in (False,True):
                    output=Path(tmp)/(game+str(enabled)+'.json');calls=[]
                    def identify(pid,p):calls.append((pid,p['id']));return identity(game,pid)
                    result=tool.prepare(game,12,'Probe',output,with_owned_counts=enabled,identify=identify)
                    value,raw=load_manifest(output);validate(value)
                    self.assertEqual(len(value['checks']),counts[game] if enabled else 1)
                    self.assertEqual(calls,[(12,game)]*2)
                    self.assertEqual(result['manifest_sha256'],hashlib.sha256(raw).hexdigest())
                    self.assertEqual(value['sessions'][0]['creation_filetime'],123)
                    for check in value['checks'][1:]:
                        self.assertEqual(check['max_records'],0);self.assertEqual(check['criteria']['where'],{})
                    if enabled:owned+=len(value['checks'])-1
        self.assertEqual(owned,14)

    def test_invalid_options_refuse_before_process_or_output(self):
        invalid=[dict(game='unknown'),dict(pid=True),dict(pid=0),dict(pid=2**32),dict(mod=''),dict(mod='bad\nmod'),dict(mod='x'*256),
                 dict(with_owned_counts=1),dict(samples=1),dict(timeout=True),dict(interval=0),dict(interval=float('nan')),
                 dict(budget=float('inf')),dict(budget=61),dict(budget=True)]
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'plan.json'
            for bad in invalid:
                options=dict(game='ysx',pid=12,mod='Probe',output=output,identify=lambda *a:self.fail('Process opened before preflight'))
                options.update(bad)
                with self.subTest(bad=bad),self.assertRaises((ValueError,TypeError)):tool.prepare(**options)
                self.assertFalse(output.exists())

    def test_existing_missing_parent_and_reserved_paths_refuse_before_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);existing=root/'keep.json';existing.write_text('keep')
            paths=[existing,root,root/'missing/plan.json',root/'con.json',root/'nul.txt',root/'plan.json:stream',root/'plan.json.',root/'plan.json ',Path('\\\\.\\pipe\\plan')]
            for output in paths:
                with self.subTest(output=output),self.assertRaises((ValueError,OSError)):
                    tool.prepare('ysx',12,'Probe',output,identify=lambda *a:self.fail('Captured before destination refusal'))
            self.assertEqual(existing.read_text(),'keep')

    def test_missing_ambiguous_wrong_and_malformed_identity_never_writes(self):
        mutations=[lambda v:v.update(modules=[]),lambda v:v.update(pid=13),lambda v:v.update(sha256='0'*64),
                   lambda v:v.update(path='C:\\fixtures\\wrong.exe'),lambda v:v.update(creation_filetime=True),
                   lambda v:v['modules'][0].update(disk_sha256='g'*64),lambda v:v['modules'][0].update(size=True),
                   lambda v:v['modules'].append(dict(v['modules'][0],path='C:\\other\\fdkss.dll',base=0x300000000))]
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'plan.json'
            for mutate in mutations:
                value=identity();mutate(value)
                with self.assertRaises(ValueError):tool.prepare('ysx',12,'Probe',output,identify=lambda *a:value)
                self.assertFalse(output.exists())

    def test_creation_image_and_module_races_refuse_without_a_manifest(self):
        mutations=[lambda v:v.update(creation_filetime=124),lambda v:v.update(image_base=0x150000000),
                   lambda v:v['modules'][0].update(path='C:\\new\\fdkss.dll'),lambda v:v['modules'][0].update(disk_sha256='b'*64),
                   lambda v:v['modules'][0].update(base=0x300000000)]
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'plan.json'
            for mutate in mutations:
                after=identity();mutate(after);values=iter([identity(),after])
                with self.assertRaises(ValueError):tool.prepare('ysx',12,'Probe',output,identify=lambda *a:next(values))
                self.assertFalse(output.exists())

    def test_second_identity_is_validated_even_when_boolean_equals_integer(self):
        with tempfile.TemporaryDirectory() as tmp:
            before=identity();before['creation_filetime']=1;after=copy.deepcopy(before);after['creation_filetime']=True
            self.assertEqual(before,after);values=iter([before,after]);output=Path(tmp)/'plan.json'
            with self.assertRaises(ValueError):tool.prepare('ysx',12,'Probe',output,identify=lambda *a:next(values))
            self.assertFalse(output.exists())

    def test_identity_failure_and_shared_mutable_provider_races_do_not_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'plan.json';shared=identity();calls=[]
            def identify(*args):
                if calls:shared['creation_filetime']+=1
                calls.append(1);return shared
            with self.assertRaises(ValueError):tool.prepare('ysx',12,'Probe',output,identify=identify)
            self.assertFalse(output.exists())
            with self.assertRaises(OSError):tool.prepare('ysx',12,'Probe',output,identify=lambda *a:(_ for _ in ()).throw(OSError('closed process')))
            self.assertFalse(output.exists())

    def test_destination_appearing_during_capture_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'plan.json'
            def identify(*args):
                if not output.exists():output.write_text('other writer')
                return identity()
            with self.assertRaises(FileExistsError):tool.prepare('ysx',12,'Probe',output,identify=identify)
            self.assertEqual(output.read_text(),'other writer')

    def test_preparation_preserves_exact_pins_without_querying_engine_or_mod(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'plan.json';expected=identity('horizon');calls=[]
            with patch.dict(sys.modules,{'console':None}):
                result=tool.prepare('horizon',12,'UnobservedMod',output,with_owned_counts=True,
                                    identify=lambda *a:(calls.append(a),expected)[1])
            value,_=load_manifest(output);session=value['sessions'][0]
            self.assertEqual((session['pid'],session['creation_filetime'],session['module_path'],session['module_sha256']),
                             (12,123,expected['modules'][0]['path'],expected['modules'][0]['disk_sha256']))
            self.assertEqual(session['mod'],'UnobservedMod');self.assertEqual(len(calls),2)
            self.assertIn('readiness',result['scope']);self.assertNotIn('identity',value)

    def test_cli_plan_is_offline_and_does_not_create_requested_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'plan.json';stdout=io.StringIO()
            argv=['prepare','--game','sky1','--pid','12','--mod','Probe','--with-owned-counts','--plan','--output',str(output)]
            with patch('sys.argv',argv),patch('sys.platform','linux'),patch.object(tool,'identify_live',side_effect=AssertionError('Plan opened process')),redirect_stdout(stdout):
                self.assertEqual(tool.main(),0)
            result=json.loads(stdout.getvalue());self.assertEqual(result['checks'],['core'])
            self.assertEqual(result['omitted_owned_kinds'],['metadata','records','spatial']);self.assertFalse(output.exists())

    def test_cli_refusals_precede_live_capture_and_preserve_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'keep.json';output.write_text('keep')
            for extra in [[],['--output',str(output)],['--plan','--samples','1']]:
                with patch('sys.argv',['prepare','--game','ysx','--pid','12','--mod','Probe',*extra]),patch.object(tool,'identify_live',side_effect=AssertionError('Premature capture')),redirect_stdout(io.StringIO()):
                    self.assertEqual(tool.main(),2)
            self.assertEqual(output.read_text(),'keep')

    def test_sole_game_discovery_is_rechecked_and_exact_identity_still_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'plan.json';calls=[]
            result=tool.prepare('ysx',None,'Probe',output,identify=lambda pid,p:identity(pid=pid),
                                discover=lambda p:(calls.append(p['executable']),[12])[1])
            self.assertEqual(result['pid_selection'],'sole-running-match');self.assertEqual(calls,['ysx.exe']*2)
            self.assertEqual(load_manifest(output)[0]['sessions'][0]['pid'],12)
            output.unlink()
            for candidates in ([],[12,13],[True],['12'],None):
                with self.assertRaises(ValueError):
                    tool.prepare('ysx',None,'Probe',output,discover=lambda p:candidates,identify=lambda *a:self.fail('Read ambiguous process'))
                self.assertFalse(output.exists())
            selections=iter([[12],[12,13]])
            with self.assertRaises(ValueError):
                tool.prepare('ysx',None,'Probe',output,identify=lambda *a:identity(),discover=lambda p:next(selections))
            self.assertFalse(output.exists())
            wrong=identity();wrong['sha256']='0'*64
            with self.assertRaises(ValueError):tool.prepare('ysx',None,'Probe',output,identify=lambda *a:wrong,discover=lambda p:[12])
            self.assertFalse(output.exists())

    def test_cli_auto_selection_plan_never_enumerates_processes(self):
        stdout=io.StringIO()
        with patch('sys.argv',['prepare','--game','horizon','--mod','Probe','--with-owned-counts','--plan']),patch.object(tool,'discover_live',side_effect=AssertionError('Plan enumerated processes')),patch.object(tool,'identify_live',side_effect=AssertionError('Plan opened process')),redirect_stdout(stdout):
            self.assertEqual(tool.main(),0)
        result=json.loads(stdout.getvalue());self.assertEqual(result['pid_selection'],'sole-running-match')
        self.assertEqual(result['checks'],['core','metadata','spatial'])

    def test_reuse_all_eight_and_fourteen_owned_checks_replaces_every_old_pin(self):
        from passive_game_report_tests import batch
        with tempfile.TemporaryDirectory() as tmp,patch('ctypes.WinDLL',create=True,side_effect=AssertionError('Offline game access')):
            root=Path(tmp);source=batch(root/'batch',GAMES);original,raw=load_manifest(source.parent/'manifest.json')
            total=0
            for game in GAMES:
                output=root/(game+'.json');calls=[];fresh=identity(game,777)
                fresh.update(creation_filetime=999);fresh['modules'][0].update(path='E:\\new\\fdkss.dll',disk_sha256='b'*64)
                def identify(pid,p):
                    self.assertEqual((pid,p['id']),(777,game));calls.append(pid);return fresh
                result=tool.prepare(game,777,'NewMod',output,reuse_batch=source,identify=identify)
                value,_=load_manifest(output);session=value['sessions'][0]
                expected=[dict(c,session=game) for c in original['checks'] if c['session']==game]
                self.assertEqual(value['checks'],expected);total+=len(expected)-1
                self.assertEqual(session,dict(id=game,game=game,pid=777,creation_filetime=999,mod='NewMod',
                    module_path='E:\\new\\fdkss.dll',module_sha256='b'*64))
                self.assertEqual(calls,[777,777]);self.assertEqual(value['budget_seconds'],original['budget_seconds'])
                self.assertEqual(result['reused_batch']['manifest_sha256'],hashlib.sha256(raw).hexdigest())
                self.assertEqual(result['reused_batch']['build_sha256'],select_profile(game,'core-lifecycle')['sha256'])
            self.assertEqual(total,14);self.assertEqual((source.parent/'manifest.json').read_bytes(),raw)

    def test_reuse_preserves_scene_conditions_and_raw_float_predicates(self):
        from passive_game_report_tests import batch
        def configure(v):
            v['budget_seconds']=7.5
            c=next(c for c in v['checks'] if c['kind']=='spatial');c['timeout']=1.25
            c['criteria'].update(where=dict(translation=dict(component=2,bits_le='00000080')),expect_count=dict(min=3,max=3))
        with tempfile.TemporaryDirectory() as tmp:
            source=batch(Path(tmp)/'batch',('kyoto',),scene=True,configure=configure)
            original,_=load_manifest(source.parent/'manifest.json');config=tool.configuration('kyoto',None,'Other',reuse_batch=source.parent)
            self.assertEqual(config['checks'],original['checks']);self.assertEqual(config['budget'],7.5)
            self.assertEqual(config['checks'][0]['scene_identifier'],'scene/test.json')
            self.assertEqual(config['checks'][-1]['criteria']['where']['translation']['bits_le'],'00000080')

    def test_reuse_failed_malformed_changed_and_wrong_game_refuse_before_capture(self):
        from passive_game_report_tests import batch,read,write
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=batch(root/'batch');output=root/'new.json';original=source.read_bytes()
            for mode in ('failed','partial','hash','malformed','oversize','wrong-game'):
                source.write_bytes(original);value=read(source)
                if mode in ('failed','partial'):value['status']='failed' if mode=='failed' else 'stopped';write(source,value)
                elif mode=='hash':value['manifest_sha256']='0'*64;write(source,value)
                elif mode=='malformed':source.write_bytes(b'{"status":"passed","status":"passed"}')
                elif mode=='oversize':source.write_bytes(b'x'*(2*1024*1024+1))
                with self.subTest(mode=mode),self.assertRaises((ValueError,OSError)):
                    tool.prepare('kyoto' if mode=='wrong-game' else 'ysx',12,'Probe',output,reuse_batch=source,
                                 identify=lambda *a:self.fail('Unaudited source opened process'))
                self.assertFalse(output.exists())

    def test_reuse_refuses_check_overrides_before_loading_evidence(self):
        for options in [dict(with_owned_counts=True),dict(samples=2),dict(timeout=10),dict(interval=.2),dict(budget=30)]:
            with self.subTest(options=options),patch.object(tool,'reused_checks',side_effect=AssertionError('Conflicting evidence loaded')):
                with self.assertRaises(ValueError):tool.configuration('ysx',12,'Probe',reuse_batch='absent',**options)

    def test_reuse_cli_plan_is_file_only_and_reports_inherited_budget(self):
        from passive_game_report_tests import batch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=batch(root/'batch');output=root/'unused.json';stdout=io.StringIO()
            argv=['prepare','--game','ysx','--mod','Other','--reuse-batch',str(source),'--plan','--output',str(output)]
            with patch('sys.argv',argv),patch.object(tool,'identify_live',side_effect=AssertionError('Plan captured process')),\
                 patch.object(tool,'discover_live',side_effect=AssertionError('Plan enumerated process')),redirect_stdout(stdout):
                self.assertEqual(tool.main(),0)
            result=json.loads(stdout.getvalue());self.assertEqual(result['budget_seconds'],30)
            self.assertEqual(result['checks'],['core','metadata','records','spatial']);self.assertFalse(output.exists())
            self.assertEqual(result['reused_batch']['batch_sha256'],hashlib.sha256(source.read_bytes()).hexdigest())

    def test_reuse_detects_manifest_and_result_changes_after_audit(self):
        from passive_game_report_tests import batch
        import passive_game_report
        for target in ('result.json','manifest.json'):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);source=batch(root/'batch');original=passive_game_report.audit
                def race(path):
                    result=original(path);changed=source.parent/target;changed.write_bytes(changed.read_bytes()+b' ');return result
                with patch.object(passive_game_report,'audit',side_effect=race),self.assertRaisesRegex(ValueError,'changed after offline audit'):
                    tool.prepare('ysx',12,'Probe',root/'unused.json',reuse_batch=source,identify=lambda *a:self.fail('Raced source opened process'))

    def test_reuse_rejects_two_valid_same_game_sessions(self):
        from passive_game_report_tests import core_fixture,identity as old_identity,Clock
        import passive_game_tests as passive
        import passive_game_report
        config=tool.configuration('ysx',12,'Probe');sessions=[];checks=[];identities={}
        for n,key in enumerate(('first','second')):
            value=old_identity('ysx');value['pid']+=100*n;identities[key]=value;module=value['modules'][0]
            sessions.append(dict(id=key,game='ysx',pid=value['pid'],creation_filetime=value['creation_filetime'],mod='Probe',
                                 module_path=module['path'],module_sha256=module['disk_sha256']))
            checks.append(dict(config['checks'][0],id=key+'-core',session=key))
        manifest=dict(format='fdkss.passive-game-tests',version=1,budget_seconds=30,sessions=sessions,checks=checks);clock=Clock()
        def sample(check,session,profile,limit):
            value=core_fixture(profile,check,identities[session['id']],limit);clock.now+=value['seconds']+.001;return value
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);passive.run(manifest,root/'batch',identify=lambda s,p:identities[s['id']],sample=sample,clock=clock)
            source=root/'batch/result.json';self.assertEqual(passive_game_report.audit(source)['status'],'passed')
            with self.assertRaisesRegex(ValueError,'Exactly one selected-game'):
                tool.prepare('ysx',12,'Probe',root/'unused.json',reuse_batch=source,identify=lambda *a:self.fail('Ambiguous source opened process'))
            # A single aliased session is valid; only its check.session changes.
            single=dict(manifest,sessions=sessions[:1],checks=checks[:1]);clock.now=0
            passive.run(single,root/'single',identify=lambda s,p:identities[s['id']],sample=sample,clock=clock)
            output=root/'fresh.json'
            prepared=tool.prepare('ysx',777,'Other',output,reuse_batch=root/'single',identify=lambda pid,p:identity('ysx',pid))
            value,_=load_manifest(output);self.assertEqual(value['checks'],[dict(checks[0],session='ysx')])
            self.assertEqual(prepared['reused_batch']['source_session'],'first')


if __name__=='__main__':unittest.main()
