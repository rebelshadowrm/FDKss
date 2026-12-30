"""Owned editor/API catalog boundaries; synthetic PE control flow, no game data."""
import hashlib
import io
import json
from contextlib import ExitStack, redirect_stdout, redirect_stderr
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import dump_sdk
from copied_api_sdk import (
    BUILDS, RUNTIME_ANNOTATION, RUNTIME_FIELDS, RUNTIME_FUNCTIONS, SPECS,
    annotation, catalog, runtime_declarations, selected,
)


def profile(game):
    exe,digest=BUILDS[game]
    return dict(id=game,executable=exe,sha256=digest)


class CatalogTests(unittest.TestCase):
    def test_each_own_build_selects_accepted_copy_scope_without_native_promotions(self):
        expected={'sky1':0,'sky2':0,'ysx':14,'ysxpn':14,'daybreak1':11,'daybreak2':11,'horizon':11,'kyoto':13}
        spatial=[]
        for game,count in expected.items():
            p=profile(game);self.assertEqual(dump_sdk.metadata_profile(p['sha256'])['id'],game)
            report,assets=catalog(p,ROOT/'include/fdkss')
            self.assertEqual(len(report['copied_operations']), count)
            stored = [op for op in report['copied_operations'] if op['capability']=='current_scene']
            self.assertEqual(len(stored), int(game not in ('sky1','sky2')))
            if stored:
                op, = stored
                self.assertEqual(op['observer_bindings'], ['engine.current_scene','engine.scene_load'])
                self.assertEqual(op['lua_functions'], ['fdk.current_scene_snapshot','fdk.observe_current_scene'])
                declaration = assets[op['annotation']].decode('utf-8')
                self.assertIn("---@param on_interruption? fun(reason:'read_failed'|'scene_changed')", declaration)
                self.assertIn('function fdk.observe_current_scene(seconds,callback,on_interruption) end', declaration)
            keys = [operation for operation in report['copied_operations'] if operation['capability']=='scene_actor_slot_keys']
            self.assertEqual([operation['binding'] for operation in keys], ['engine.scene_actor_slot_keys'] if game=='kyoto' else [])
            selectors = [op for op in report['copied_operations'] if op['capability']=='scene_actor_selector_page']
            self.assertEqual(len(selectors), int(game=='kyoto'))
            if selectors:
                op, = selectors
                self.assertEqual(op['binding'], 'engine.scene_actor_selector_page')
                self.assertEqual(op['observer_bindings'], [op['binding'], 'engine.current_scene', 'engine.scene_load'])
                self.assertEqual(op['lua_functions'], ['fdk.copy_scene_actor_pose_with_selector',
                                                       'fdk.observe_scene_actor_pose_with_selector'])
                annotation_text = assets[op['annotation']].decode('utf-8')
                self.assertIn('---@field actor_selector integer', annotation_text)
                self.assertIn("'actor_selector_changed'", annotation_text)
                self.assertIn('on_interruption,expected_slot_count,expected_selector) end', annotation_text)
            lookups = [op for op in report['copied_operations'] if op['capability']=='scene_actor_by_selector']
            self.assertEqual(len(lookups), int(game=='kyoto'))
            if lookups:
                op, = lookups
                self.assertEqual(op['binding'], 'engine.scene_actor_by_selector')
                self.assertEqual(op['lua_functions'], ['fdk.find_scene_actor_by_selector',
                                                       'fdk.observe_scene_actor_by_selector'])
                self.assertEqual(op['observer_bindings'], [op['binding'], 'engine.current_scene', 'engine.scene_load'])
                annotation = assets[op['annotation']]
                self.assertIn(b'---@field pose? FDKSceneActorSelectorPose', annotation)
                self.assertIn(b'---@class FDKSceneActorSelectorObservation: FDKSceneActorSelectorResult', annotation)
                self.assertIn(b'previous:FDKSceneActorSelectorObservation?,initial:boolean', annotation)
                self.assertIn(b'path,actor_selector,seconds,callback,on_interruption) end', annotation)
            boss = [operation for operation in report['copied_operations'] if operation['capability']=='nordics_boss_actor']
            self.assertEqual([operation['binding'] for operation in boss],
                             ['engine.nordics_boss_actor'] if game in ('ysx','ysxpn') else [])
            combat = report['combat_observation']
            activity = {'sky1':'battle_activity','sky2':'battle_activity','horizon':'turn_battle',
                        'daybreak1':'turn_battle','daybreak2':'turn_battle','kyoto':'wave_battle'}.get(game)
            resource_basis = 'controlled_party_member' if game in ('ysx','ysxpn') else 'player_resources'
            streams = {}
            if activity:
                streams['activity'] = dict(basis=activity)
            if game == 'kyoto':
                streams['resources'] = dict(basis='player_health', values=['hp'])
            else:
                names = ['hp'] if game in ('ysx','ysxpn') else ['hp','ep','cp']
                streams['resources'] = dict(basis=resource_basis, values=names)
            if game in ('ysx','ysxpn'):
                streams['party_resources'] = dict(basis='party_member', values=['hp'], party_ids=[1,2])
            expected_combat = dict(streams=streams,action_attribution=False,
                                   runtime_check='fdk.combat_observation_capabilities')
            if game in ('sky1','sky2'):
                expected_combat['resource_changes'] = 'status.resource_change'
                expected_combat['resource_target_status'] = 'roster_status_word'
            self.assertEqual(combat,expected_combat)
            if game in ('horizon','daybreak1','daybreak2'):
                health, = (row for row in report['copied_operations'] if row['capability']=='controlled_character_health')
                self.assertEqual(health['binding'],'engine.controlled_character_health_i32')
            resources = [row for row in report['copied_operations'] if row['capability']=='player_resources']
            self.assertEqual([row['lua_functions'] for row in resources],
                             [['fdk.player_resources','fdk.observe_player_resources']]
                             if game in ('horizon','daybreak1','daybreak2') else [])
            if resources:
                self.assertEqual(resources[0]['observer_bindings'],
                                 ['engine.player_resource_sample','engine.current_scene','engine.scene_load'])
            if game == 'kyoto':
                selected_hp, = (row for row in report['copied_operations'] if row['capability']=='player_health')
                self.assertEqual(selected_hp['binding'],'engine.player_health_sample')
                self.assertEqual(selected_hp['observer_bindings'],
                                 ['engine.player_health_sample','engine.current_scene','engine.scene_load'])
            if game in ('ysx','ysxpn','daybreak1','daybreak2','horizon'):
                character, = (row for row in report['copied_operations'] if row['capability']=='controlled_character')
                self.assertEqual(character['locator_binding'],'engine.controlled_character_slot')
                self.assertIn('fdk.controlled_character_slot',character['lua_functions'])
            self.assertEqual(len(assets), count + 1)
            core = report['lua_runtime']
            stub = assets[core['annotation']]
            self.assertEqual(stub, (ROOT / 'include/fdkss' / RUNTIME_ANNOTATION).read_bytes())
            self.assertEqual(hashlib.sha256(stub).hexdigest(), core['annotation_sha256'])
            self.assertEqual(core['lua_functions'], ['fdk.' + name for name in RUNTIME_FUNCTIONS])
            self.assertIn('fdk.request_self_reload', core['lua_functions'])
            self.assertIn('fdk.reload_status', core['lua_functions'])
            self.assertEqual(core['lua_fields'], ['fdk.' + name for name in RUNTIME_FIELDS])
            for field in ('native_properties','native_methods','native_calls'):self.assertEqual(report[field],[])
            self.assertFalse(report['runtime_support_inferred'])
            if game.startswith('sky'):self.assertEqual(report['catalog_status'],'use-existing-full-Sky-SDK')
            for op in report['copied_operations']:
                self.assertTrue(op['values_owned']);self.assertFalse(op['atomic']);self.assertFalse(op['retained_references']);self.assertFalse(op['native_receiver_calls'])
                self.assertEqual(hashlib.sha256(assets[op['annotation']]).hexdigest(),op['annotation_sha256'])
                self.assertEqual(assets[op['annotation']],(ROOT/'include/fdkss'/Path(op['annotation']).name).read_bytes())
                signature = {
                    'scene_inventory': 'observe_scene_actor_class(class_name, seconds, callback, include_derived, on_interruption)',
                    'scene_actor_metadata': 'observe_scene_actor_name_count(slot, name, seconds, callback, class_name, on_interruption)',
                    'scene_actor_details': 'observe_scene_actor_transform(slot, name, seconds, callback, class_name, on_interruption)',
                }.get(op['capability'])
                if signature:
                    declaration = assets[op['annotation']].decode('utf-8')
                    self.assertIn("---@param on_interruption? fun(reason:'scene_changed'|'read_failed')", declaration)
                    self.assertIn(f'function fdk.{signature} end', declaration)
                if op['capability']=='scene_actor_spatial':spatial.append(game)
                if op['capability']=='scene_inventory':
                    self.assertIn('fdk.observe_scene_actor_class',op['lua_functions'])
                    self.assertEqual(op.get('actor_group_count_binding'),
                        'engine.scene_tree_groups' if game in ('ysx','ysxpn') else None)
                    self.assertEqual(op.get('actor_group_member_count_binding'),
                        'engine.scene_tree_group_members' if game in ('ysx','ysxpn') else None)
                if op['capability']=='scene_actor_details':
                    self.assertIn(b'on_interruption?:fun(),resume_on_read_failure?:boolean',
                                  assets[op['annotation']])
                    health = op.get('selected_actor_health_properties')
                    resources = op.get('selected_actor_resource_properties')
                    if game in ('horizon','daybreak1','daybreak2','kyoto'):
                        self.assertEqual(health,dict(binding='engine.scene_actor_selected_health_page',
                                                    type='integer',names=['hp','max_hp']))
                    if game in ('horizon','daybreak1','daybreak2'):
                        self.assertEqual(resources,dict(binding='engine.scene_actor_selected_resources_page',
                                                       type='integer',names=['hp','max_hp','ep','max_ep','cp','max_cp']))
                    else:
                        self.assertIsNone(resources)
                        if game in ('ysx','ysxpn'):
                            self.assertEqual(health,dict(binding='engine.scene_actor_selected_nordics_health_page',
                                                        type='number',names=['hp','max_hp']))
                        elif game!='kyoto':
                            self.assertIsNone(health)
        self.assertEqual(spatial,['ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto'])
        timing=[cap for cap,name,games,functions in SPECS if 'daybreak2' in games and cap.endswith('timing')]
        self.assertEqual(timing,['framework_timing'])
        self.assertIn('framework_timing', [cap for cap,name,games,functions in SPECS if 'kyoto' in games])

    def test_annotation_functions_are_real_runtime_wrappers_and_assets_are_bounded(self):
        runtime=(ROOT/'src/runtime.cpp').read_text(encoding='utf8')
        for capability,name,games,functions in SPECS:
            data=(ROOT/'include/fdkss'/name).read_bytes();annotation(data,functions)
            for function in functions:self.assertIn('function fdk.'+function+'(',runtime)
            self.assertIn('engine.'+capability,runtime)

    def test_separate_pins_refuse_changed_registry_builds_and_profile_aliases(self):
        for bad in [None,{},dict(profile('ysx'),sha256='0'*64),dict(profile('ysx'),id='ysxpn'),dict(profile('ysx'),executable='other.exe')]:
            with self.assertRaises(ValueError):selected(bad)
        with self.assertRaises(ValueError):catalog(dict(profile('horizon'),sha256=BUILDS['daybreak2'][1]),ROOT/'missing')

    def test_annotations_refuse_executable_logic_missing_functions_and_oversize(self):
        data=(ROOT/'include/fdkss/current_scene.lua').read_bytes();functions=('current_scene_snapshot','observe_current_scene')
        for raw in [data+b'\nos.execute("bad")\n',data.replace(b'function fdk.current_scene_snapshot()',b'function fdk.unknown()'),b'',b'-'*65537,b'\xff']:
            with self.assertRaises((ValueError,UnicodeError)):annotation(raw,functions)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):catalog(profile('ysx'),Path(tmp))

    def test_pose_reader_carries_the_profile_specific_refusals(self):
        for game in BUILDS:
            with self.subTest(game=game):
                if game in ('sky1', 'sky2'):
                    with tempfile.TemporaryDirectory() as temp:
                        dump_sdk.write_sdk(Path(temp), [], [], game)
                        text = (Path(temp) / 'fdk.lua').read_text(encoding='utf8')
                    self.assertEqual(text.count('---@field bind_scene_actor_pose '), 1)
                    self.assertIn('expected_slot_count:integer,expected_name?:string):(FDKPoseReader?', text)
                    changed, other = 'reference_changed', 'actor_selector_changed'
                else:
                    report, assets = catalog(profile(game), ROOT / 'include/fdkss')
                    details, = [op for op in report['copied_operations'] if op['capability']=='scene_actor_details']
                    self.assertIn('fdk.bind_scene_actor_pose', details['lua_functions'])
                    text = assets[details['annotation']].decode('utf8')
                    self.assertIn('function fdk.bind_scene_actor_pose(path,direct_slot,class_name,expected_slot_count,expected_name)', text)
                    self.assertIn('---@return FDKBoundActorPose|FDKPoseFailure initial_or_reason', text)
                    changed, other = 'actor_selector_changed', 'reference_changed'
                failure, = [line for line in text.splitlines() if line.startswith('---@alias FDKPoseFailure ')]
                for name in ('scene_changed', 'scene_unavailable', 'slot_count_changed', 'no_match', 'read_failed', changed):
                    self.assertIn(name, failure)
                self.assertNotIn(other, failure)
                self.assertIn('---@alias FDKPoseReader fun():(', text)

    def test_location_binding_requires_verified_player_selection(self):
        for game in BUILDS:
            with self.subTest(game=game):
                if game in ('sky1','sky2'):
                    with tempfile.TemporaryDirectory() as temp:
                        dump_sdk.write_sdk(Path(temp), [], [], game)
                        text = (Path(temp) / 'fdk.lua').read_text(encoding='utf8')
                    self.assertEqual(text.count('---@field bind_player_location '), 1)
                    self.assertIn('fun():(FDKPlayerLocationReader?,FDKPlayerLocation|FDKPlayerLocationFailure)', text)
                    expected, other = 'reference_changed', 'slot_count_changed'
                else:
                    report, assets = catalog(profile(game), ROOT / 'include/fdkss')
                    rows = [op for op in report['copied_operations'] if 'fdk.bind_player_location' in op['lua_functions']]
                    if game == 'kyoto':
                        self.assertFalse(rows)
                        self.assertTrue(all(b'bind_player_location' not in data for data in assets.values()))
                        continue
                    op, = rows
                    self.assertEqual(op['capability'], 'controlled_character')
                    self.assertEqual(op['location_reader_bindings'],
                                     ['engine.controlled_character_location','engine.current_scene','engine.scene_load'])
                    text = assets[op['annotation']].decode('utf8')
                    self.assertIn('function fdk.bind_player_location() end', text)
                    expected, other = 'slot_count_changed', 'reference_changed'
                self.assertIn('---@alias FDKPlayerLocationReader fun():(FDKPlayerLocation?,FDKPlayerLocationFailure?)', text)
                failure, = [line for line in text.splitlines() if line.startswith('---@alias FDKPlayerLocationFailure ')]
                for name in ('scene_changed','scene_unavailable','player_unavailable','selection_changed','read_failed',expected):
                    self.assertIn(name, failure)
                self.assertNotIn(other, failure)

    def test_inventory_binding_is_only_declared_on_sky(self):
        header = (ROOT / 'include/fdkss/inventory_counts.lua').read_text(encoding='utf8')
        self.assertEqual(header.count('function fdk.bind_player_inventory(ids) end'), 1)
        self.assertIn('---@param ids integer[]', header.split('---@alias FDKPlayerInventoryReader ', 1)[1]
                      .split('function fdk.bind_player_inventory(', 1)[0])
        self.assertIn('---@return FDKPlayerInventoryReader? read\n'
                      '---@return FDKPlayerInventory|FDKPlayerInventoryFailure initial_or_reason\n'
                      'function fdk.bind_player_inventory(ids) end', header)
        types = header[header.index('---@class FDKBoundInventoryItem'):].split('\n\n', 1)[0]
        for game in BUILDS:
            with self.subTest(game=game):
                if game not in ('sky1', 'sky2'):
                    report, assets = catalog(profile(game), ROOT / 'include/fdkss')
                    self.assertFalse(any('fdk.bind_player_inventory' in op['lua_functions']
                                         for op in report['copied_operations']))
                    self.assertTrue(all(b'bind_player_inventory' not in data for data in assets.values()))
                    continue
                with tempfile.TemporaryDirectory() as temp:
                    dump_sdk.write_sdk(Path(temp), [], [], game)
                    text = (Path(temp) / 'fdk.lua').read_text(encoding='utf8')
                self.assertEqual(text.count('---@field bind_player_inventory '), 1)
                self.assertIn(types, text)
                self.assertIn('fun(ids:integer[]):(FDKPlayerInventoryReader?,FDKPlayerInventory|FDKPlayerInventoryFailure)', text)
                self.assertIn('---@alias FDKPlayerInventoryReader fun():(FDKPlayerInventory?,FDKPlayerInventoryFailure?)', text)
                self.assertIn('---@field items table<integer,FDKBoundInventoryItem>', text)
                item = text.split('---@class FDKBoundInventoryItem\n', 1)[1].split('---@class ', 1)[0]
                for name in ('initial_count', 'count', 'count_delta'):
                    self.assertIn('---@field ' + name + ' integer', item)
                for name in ('initial_acquisition_mark', 'acquisition_mark'):
                    self.assertIn('---@field ' + name + '? boolean', item)
                failure, = [line for line in text.splitlines() if line.startswith('---@alias FDKPlayerInventoryFailure ')]
                for name in ('scene_changed', 'scene_unavailable', 'player_unavailable', 'selection_changed',
                             'reference_changed', 'inventory_unavailable', 'read_failed'):
                    self.assertIn('"' + name + '"', failure)

    def test_slot_pose_observer_declares_count_guard_in_both_sdks(self):
        details = (ROOT / 'include/fdkss/scene_actor_details.lua').read_text(encoding='utf8')
        observer = details.split('function fdk.copy_scene_actor_at_path(', 1)[1].split(
            'function fdk.observe_scene_actor_at_path(', 1)
        self.assertIn("|'slot_count_changed'", observer[0])
        self.assertIn('---@param expected_slot_count? integer', observer[0])
        self.assertTrue(observer[1].startswith(
            'path,direct_slot,class_name,expected_name,seconds,callback,on_interruption,expected_slot_count) end'))
        for game in ('sky1', 'sky2'):
            with tempfile.TemporaryDirectory() as temp:
                output = Path(temp)
                dump_sdk.write_sdk(output, [], [], game)
                full = (output / 'fdk.lua').read_text(encoding='utf8')
                declaration, = [line for line in full.splitlines() if line.startswith('---@field observe_scene_actor_at_path ')]
                self.assertIn('|"slot_count_changed"),expected_slot_count?:integer):integer', declaration)

    def test_runtime_annotation_is_composed_into_the_full_sky_sdk_once(self):
        data = (ROOT / 'include/fdkss' / RUNTIME_ANNOTATION).read_bytes()
        shared = '\n'.join(runtime_declarations(data)) + '\n'
        for game in ('sky1', 'sky2'):
            with tempfile.TemporaryDirectory() as temp:
                output = Path(temp)
                dump_sdk.write_sdk(output, [], [], game)
                full = (output / 'fdk.lua').read_text(encoding='utf8')
                self.assertTrue(full.startswith(shared))
                self.assertEqual(full.count('fdk = fdk or {}'), 1)
                self.assertIn('---@class FDKApi: FDKLuaRuntime', full)
                for field in ('mod_panel', 'set_overlay_text', 'set_asset_exclusions', 'quartz_slots'):
                    self.assertNotIn('---@field ' + field + ' ', shared)
                    self.assertIn('---@field ' + field + ' ', full)
                for field in RUNTIME_FIELDS + RUNTIME_FUNCTIONS:
                    self.assertEqual(full.count('---@field ' + field + ' '), 1)
        for malformed in (b'', b' ' * 65537, b'print("bad")\n' + data,
                          data.replace(b'---@field delay ', b'---@field misplaced '),
                          data.replace(b'---@field request_self_reload ', b'---@field reload_status '),
                          data.replace(b'request_self_reload fun():boolean', b'request_self_reload fun(name:string):boolean'),
                          data.replace(b'request_self_reload fun():boolean', b'request_self_reload fun():integer'),
                          data.replace(b'request_self_reload fun():boolean ', b'request_self_reload fun():boolean | nil '),
                          data.replace(b'"queued"|"failed" ', b'"queued"|"failed" | "lost" '),
                          data.replace(b'reload_status fun()', b'reload_status fun(name:string)'),
                          data.replace(b'"queued"|"failed"', b'"queued"|"lost"'),
                          data.replace(b'fdk = fdk or {}', b'fdk = {}')):
            with self.assertRaises(ValueError):
                runtime_declarations(malformed)

    def run_cli(self,extra,output_exists=False,magic=0x20b,size=0x2000):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);exe=root/'synthetic.exe';exe.write_bytes(b'synthetic PE input')
            output=root/'sdk'
            if output_exists:output.mkdir();(output/'sentinel').write_bytes(b'keep')
            pe=SimpleNamespace(FILE_HEADER=SimpleNamespace(Machine=0x8664),OPTIONAL_HEADER=SimpleNamespace(Magic=magic,SizeOfImage=size),sections=[])
            args=['sdk',str(exe),'--output',str(output),*extra]
            with patch('sys.argv',args),patch('pefile.PE',return_value=pe),patch.object(dump_sdk,'metadata_profile',return_value=profile('daybreak2')),\
                 patch.object(dump_sdk,'recover',side_effect=AssertionError('RTTI scan in copied-only mode')),redirect_stdout(io.StringIO()) as stdout,redirect_stderr(io.StringIO()):
                try:dump_sdk.main();code=0
                except SystemExit as error:code=error.code
            files={p.relative_to(output).as_posix():p.read_bytes() for p in output.rglob('*') if p.is_file()} if output.exists() else {}
            self.assertEqual(exe.read_bytes(),b'synthetic PE input')
            return code,stdout.getvalue(),files

    def test_copied_only_cli_avoids_rtti_and_writes_exact_selected_assets(self):
        code,stdout,files=self.run_cli(['--copied-api-only'])
        self.assertEqual(code,0);self.assertEqual(json.loads(stdout)['copied_operations'],11)
        report=json.loads(files.pop('metadata.json'));self.assertEqual(report['format'],'fdkss.copied-api-sdk')
        self.assertEqual(set(files), {r['annotation'] for r in report['copied_operations']} |
                         {report['lua_runtime']['annotation']})
        self.assertFalse(any(p.endswith('.hpp') for p in files))

    def test_full_sky_cli_exports_the_same_combat_discovery(self):
        with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
            root = Path(temp)
            executable = root / 'fixture.exe'
            executable.write_bytes(b'synthetic executable')
            output = root / 'sdk'
            p = profile('sky1')
            digest = hashlib.sha256(executable.read_bytes()).hexdigest()
            pe = SimpleNamespace(FILE_HEADER=SimpleNamespace(Machine=0x8664),
                                 OPTIONAL_HEADER=SimpleNamespace(ImageBase=0x140000000))
            stack.enter_context(patch('sys.argv', ['sdk', str(executable), '--output', str(output)]))
            stack.enter_context(patch('pefile.PE', return_value=pe))
            stack.enter_context(patch.object(dump_sdk, 'SKY1_HASH', digest))
            stack.enter_context(patch.object(dump_sdk, 'metadata_profile', return_value=p))
            for name in ('recover', 'verified_properties', 'verified_methods', 'verified_native_scalars',
                         'verified_native_selections', 'verified_native_square_roots',
                         'verified_native_resource_setters', 'verified_native_status_getters'):
                stack.enter_context(patch.object(dump_sdk, name, return_value=[]))
            stack.enter_context(redirect_stdout(io.StringIO()))
            dump_sdk.main()
            report = json.loads((output / 'metadata.json').read_bytes())
            copy, _ = catalog(p, ROOT/'include/fdkss')
            self.assertEqual(report['combat_observation'], copy['combat_observation'])
            self.assertTrue((output / 'fdk.lua').is_file())

    def test_existing_outputs_ambiguous_modes_and_non_pe32plus_are_refused(self):
        for extra,exists,magic,size in [(['--copied-api-only'],True,0x20b,0x2000),
                (['--copied-api-only','--metadata-only'],False,0x20b,0x2000),
                (['--copied-api-only'],False,0x10b,0x2000),(['--copied-api-only'],False,0x20b,128*1024*1024+1)]:
            code,_,files=self.run_cli(extra,exists,magic,size);self.assertEqual(code,2)
            self.assertEqual(files,{'sentinel':b'keep'} if exists else {})

    def test_default_metadata_report_retains_its_discovery_only_shape(self):
        p=profile('horizon');pe=SimpleNamespace(OPTIONAL_HEADER=SimpleNamespace(ImageBase=0x140000000))
        with patch.object(dump_sdk,'recover',return_value=[{'name':'Synthetic'}]):report=dump_sdk.metadata_only_report(pe,p['sha256'],p)
        self.assertEqual(report['mode'],'metadata-only');self.assertNotIn('copied_operations',report)
        self.assertEqual(report['verified_properties'],[]);self.assertFalse(report['runtime_support_inferred'])

    def test_vector_call_requires_supported_original_in_file_backed_code(self):
        section=SimpleNamespace(Characteristics=0x20000000,VirtualAddress=0x72f70,
                                Misc_VirtualSize=390,SizeOfRawData=390)
        calls=[]
        def read(rva,size):
            calls.append((rva,size))
            return bytes(size)
        pe=SimpleNamespace(sections=[section],get_data=read)
        root=ROOT/'include/fdkss'
        for key in ('Characteristics','Misc_VirtualSize','SizeOfRawData'):
            with self.subTest(key=key),patch.object(section,key,0):
                with self.assertRaisesRegex(ValueError,'outside'):
                    dump_sdk.value_call_catalog(pe,profile('ysx'),root)
        for game in ('sky1','sky2'):
            with self.assertRaisesRegex(ValueError,'outside'):
                dump_sdk.value_call_catalog(pe,profile(game),root)
        self.assertEqual(calls,[])
        with self.assertRaisesRegex(ValueError,'routine differs'):
            dump_sdk.value_call_catalog(pe,profile('ysx'),root)
        self.assertEqual(calls,[(0x72f70,390)])
        for game,rva in (('daybreak1',0x4df70),('daybreak2',0x55500)):
            with patch.object(section,'VirtualAddress',rva),self.assertRaisesRegex(ValueError,'routine differs'):
                dump_sdk.value_call_catalog(pe,profile(game),root)
            self.assertEqual(calls[-1],(rva,390))
        with patch.object(section,'VirtualAddress',0x4d380):
            with self.assertRaisesRegex(ValueError,'outside'):
                dump_sdk.value_call_catalog(pe,profile('kyoto'),root)
            section.Misc_VirtualSize=section.SizeOfRawData=393
            with self.assertRaisesRegex(ValueError,'routine differs'):
                dump_sdk.value_call_catalog(pe,profile('kyoto'),root)
            self.assertEqual(calls[-1],(0x4d380,393))
        for game,rva in (('sky1',0x5af40),('sky2',0x61e10)):
            with patch.object(section,'VirtualAddress',rva),self.assertRaisesRegex(ValueError,'routine differs'):
                dump_sdk.value_call_catalog(pe,profile(game),root)
            self.assertEqual(calls[-1],(rva,393))
        self.assertEqual(self.run_cli(['--value-calls-only'])[::2],(2,{}))
        self.assertEqual(self.run_cli(['--value-calls-only','--copied-api-only'])[::2],(2,{}))

    def test_failed_catalog_write_leaves_output_available_for_retry(self):
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)/'sdk'
            with self.assertRaises(TypeError):
                dump_sdk.write_catalog(out,{'bad':object()},{'lua/vector_rotation.lua':b'--test'})
            self.assertEqual(list(out.parent.iterdir()),[])
            dump_sdk.write_catalog(out,{'ok':True},{'lua/vector_rotation.lua':b'--test'})
            self.assertEqual(json.loads((out/'metadata.json').read_bytes()),{'ok':True})

    def test_unknown_file_is_refused_before_pe_parse_or_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);exe=root/'unknown.exe';exe.write_bytes(b'unknown')
            with patch('sys.argv',['sdk',str(exe),'--copied-api-only','--output',str(root/'out')]),\
                 patch('pefile.PE',side_effect=AssertionError('PE parse after unknown hash')),redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:dump_sdk.main()
            self.assertEqual(error.exception.code,2);self.assertFalse((root/'out').exists())


if __name__=='__main__':unittest.main()
