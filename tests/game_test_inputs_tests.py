"""Synthetic input drift and archived-evidence checks; no game or private bytes."""
import json
from pathlib import Path
import sys,tempfile,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from game_test_inputs import capture,verify,audit,collect,staged_mods,compare_matrices


class InputTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name).resolve()
        self.source=self.root/'method.py';self.source.write_bytes(b'print("synthetic")\n')
        self.files={'tools/method.py':self.source};self.output=self.root/'snapshot'
        self.env=patch('game_test_inputs.environment',return_value=dict(python='synthetic'))
        self.env.start();self.addCleanup(self.env.stop)

    def matrix(self, name, files, *, status='passed', native=None):
        path = self.root/name/'matrix.json'
        snapshot = capture(files, path.parent/'input-snapshot')
        inputs = dict(receipt='input-snapshot/inputs.json', files=len(snapshot['files']), bytes=snapshot['total_bytes'],
                      sha256=snapshot['content_sha256'])
        if native is None:
            native = {'fdkss.dll':'a'*64, 'fdkss_inject.exe':'b'*64}
        value = dict(format='fdkss.game-matrix-result', version=2, status=status, input_snapshot=inputs, native_inputs=native)
        path.write_text(json.dumps(value), encoding='utf8')
        return path

    def test_identical_copied_bytes_match_across_source_paths_and_statuses(self):
        before = self.matrix('before', self.files, status='failed')
        moved = self.root/'other-method.py'
        moved.write_bytes(self.source.read_bytes())
        after = self.matrix('after', {'tools/method.py':moved})
        report = compare_matrices(before,after)
        self.assertTrue(report['selected_inputs_match'])
        self.assertNotEqual(report['before']['snapshot_sha256'],report['after']['snapshot_sha256'])
        self.assertEqual(report['before']['matrix_status'],'failed')
        self.assertEqual(report['copied_files'],dict(added=0,removed=0,changed=0,unchanged=1,rows=[],omitted=0))

    def test_compare_bounds_output_and_keeps_native_environment_differences(self):
        before = self.matrix('before', self.files | {'old.txt':self.source,'unchanged.txt':self.source})
        other = self.root/'new-source.py'
        other.write_bytes(b'Private fixture data')
        with patch('game_test_inputs.environment',return_value={'python':'changed','package_versions':{}}):
            after = self.matrix('after', {'tools/method.py':other,'new.txt':other,'unchanged.txt':self.source},
                                status='stopped',native={'fdkss.dll':'c'*64,'fdkss_inject.exe':'b'*64})
        report = compare_matrices(before,after,max_rows=2)
        self.assertFalse(report['selected_inputs_match'])
        self.assertEqual(report['copied_files']['omitted'],1)
        self.assertEqual([row['status'] for row in report['copied_files']['rows']],['changed','added'])
        self.assertEqual(report['copied_files']['changed'],1)
        self.assertEqual(report['copied_files']['unchanged'],1)
        self.assertEqual(report['changed_environment_fields'],['package_versions','python'])
        self.assertEqual(report['changed_native_pins'],[dict(name='fdkss.dll',before='a'*64,after='c'*64)])
        self.assertNotIn('Private fixture data',json.dumps(report))
        self.assertEqual(compare_matrices(before,after,max_rows=0)['copied_files']['omitted'],3)

    def test_compare_refuses_legacy_missing_and_tampered_archives(self):
        before = self.matrix('before', self.files)
        after = self.matrix('after', self.files)
        original = json.loads(after.read_text(encoding='utf8'))
        for mutate in (lambda value:value.update(version=1),lambda value:value['input_snapshot'].update(files=17),
                       lambda value:value['input_snapshot'].update(receipt='../inputs.json'),
                       lambda value:value['native_inputs'].update({'fdkss.dll':'unknown'})):
            invalid = json.loads(json.dumps(original))
            mutate(invalid)
            after.write_text(json.dumps(invalid),encoding='utf8')
            with self.assertRaises(ValueError):
                compare_matrices(before,after)
        after.write_text(json.dumps(original),encoding='utf8')
        (after.parent/'input-snapshot/files/tools/method.py').write_bytes(b'drift')
        with self.assertRaisesRegex(ValueError,'Saved input differs'):
            compare_matrices(before,after)

    def test_archive_is_reusable_after_working_file_changes_and_tampering_refuses(self):
        value=capture(self.files,self.output);key=value['content_sha256']
        self.source.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'Matrix input changed'):verify(self.files,value)
        self.assertEqual(audit(self.output,key)['files'],1)
        (self.output/'files/tools/method.py').write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError,'Saved input differs'):audit(self.output,key)

    def test_deleted_added_or_renamed_inputs_and_manifest_hash_refuse(self):
        value=capture(self.files,self.output)
        for files in ({},dict(self.files,extra=self.source),{'renamed.py':self.source}):
            with self.assertRaisesRegex(ValueError,'input set changed'):verify(files,value)
        p=self.output/'inputs.json';changed=json.loads(p.read_text());changed['files'][0]['sha256']='0'*64;p.write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValueError,'manifest hash'):audit(self.output,value['content_sha256'])

    def test_size_and_path_bounds_and_no_existing_output_overwrite(self):
        with self.assertRaisesRegex(ValueError,'Unsafe input'):capture({'../outside':self.source},self.output)
        self.assertFalse((self.root/'outside').exists())
        with self.assertRaises(FileExistsError):capture(self.files,self.output)
        with patch('game_test_inputs.MAX_FILE_BYTES',2),self.assertRaises(ValueError):capture(self.files,self.root/'large')
        with patch('game_test_inputs.MAX_TOTAL_BYTES',2),self.assertRaises(ValueError):capture(self.files,self.root/'total')

    def test_catalogue_covers_tools_contracts_mods_and_fixture_without_caches(self):
        for folder in ('tools','src/windows','include/fdkss','examples/Mods/SceneLoadJournal/Scripts','fixture'):
            (self.root/folder).mkdir(parents=True)
        for name in ('tools/helper.py','tools/template.lua','tools/profiles.json','tools/helper.pyc','src/windows/contract.inc','include/fdkss/types.h',
                     'examples/Mods/SceneLoadJournal/Scripts/main.lua','fixture/save.dat'):
            (self.root/name).write_bytes(b'synthetic')
        scenario=self.root/'scenario.json';scenario.write_text('{}')
        case=dict(id='scene',options=['with-scene-loads'],scenario_file=scenario,save_fixture=self.root/'fixture',known_field_contract=scenario)
        files=collect(self.root,self.root/'tools',[case])
        for name in ('runner-tools/helper.py','runner-tools/template.lua','source-tools/template.lua','source-tools/profiles.json','source-windows/contract.inc',
                     'source-include/fdkss/types.h','mods/SceneLoadJournal/Scripts/main.lua','cases/scene/fixture/save.dat','cases/scene/scenario_file.json','cases/scene/known_field_contract.json'):
            self.assertIn(name,files)
        self.assertFalse(any(name.endswith('.pyc') for name in files))
        (self.root/'tools/late.py').write_text('')
        self.assertNotEqual(set(files),set(collect(self.root,self.root/'tools',[case])))

    def test_only_this_cases_mods_are_compared_with_actual_stage(self):
        files={f'mods/{mod}/{name}':self.source for mod in ('SceneLoadJournal','RuntimeDiagnostics') for name in ('Scripts/main.lua','enabled.txt')}
        value=capture(files,self.output)
        stage=self.root/'stage';target=stage/'Mods/SceneLoadJournal/Scripts/main.lua';target.parent.mkdir(parents=True);target.write_bytes(self.source.read_bytes())
        (stage/'Mods/SceneLoadJournal/enabled.txt').write_bytes(self.source.read_bytes())
        self.assertEqual(staged_mods(stage,value,['with-scene-loads'])['files'],2)
        target.write_bytes(b'changed stage')
        with self.assertRaisesRegex(ValueError,'Staged mod differs'):staged_mods(stage,value,['with-scene-loads'])

    def test_native_clock_compares_the_case_specific_archive_and_enable_marker(self):
        for folder in ('tools','src/windows','include/fdkss','examples/Mods/NativeClock/Scripts'):
            (self.root/folder).mkdir(parents=True)
        lua=self.root/'examples/Mods/NativeClock/Scripts/main.lua';lua.write_bytes(b'synthetic Lua')
        dll=self.root/'clock.dll';dll.write_bytes(b'synthetic DLL')
        files=collect(self.root,self.root/'tools',[dict(id='clock',options=[],native_clock=dll)])
        prefix='cases/clock/native-clock/'
        self.assertEqual(files,{prefix+'Native/main.dll':dll,prefix+'Scripts/main.lua':lua})
        snapshot=capture(files,self.output)
        stage=self.root/'stage';mod=stage/'Mods/NativeClock'
        for name,path in files.items():
            target=mod/name[len(prefix):];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(path.read_bytes())
        marker=mod/'enabled.txt';marker.write_bytes(b'')
        self.assertEqual(staged_mods(stage,snapshot,[],native_clock_case='clock')['files'],2)
        with self.assertRaisesRegex(ValueError,'fixture inputs missing'):staged_mods(stage,snapshot,[],native_clock_case='other')
        marker.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'enable marker'):staged_mods(stage,snapshot,[],native_clock_case='clock')
        marker.write_bytes(b'');(mod/'Native/main.dll').write_bytes(b'changed stage')
        with self.assertRaisesRegex(ValueError,'Staged NativeClock input differs'):staged_mods(stage,snapshot,[],native_clock_case='clock')


if __name__=='__main__':unittest.main()
