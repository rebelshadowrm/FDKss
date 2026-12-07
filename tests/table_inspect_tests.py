import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from table_coverage import scan, section_index
from table_inspect import decode, load_schemas, load_game_schemas, width
from sky2_encounter_assets import join_placements
from publication_fixtures import private_evidence


def table(record, tail=b'', name=b'Test'):
    return b'#TBL' + struct.pack('<I', 1) + name.ljust(64, b'\0') + struct.pack('<4I', 0xabc, 88, len(record), 1) + record + tail


def schemas(fields):
    return {'Test': ({'version': 1, 'schema': fields}, {'sha256': 'fixture'})}


def arena_stage_table():
    record = bytearray(184)
    tail = 88 + len(record)
    label = b'Fixture stage\0'
    monsters = struct.pack('<2I', 31, 0xffffffff)
    placements = struct.pack('<8f', 1.5, -2, .25, 180, 12, 0, -15.5, -90)
    parallel = struct.pack('<2I', 6, 14)
    struct.pack_into('<Q', record, 0, tail)
    struct.pack_into('<i', record, 0x18, -9)
    struct.pack_into('<QI', record, 0x30, tail + len(label), 2)
    struct.pack_into('<QI', record, 0x40, tail + len(label + monsters), 8)
    struct.pack_into('<QI', record, 0x50, tail + len(label + monsters + placements), 2)
    record[-1] = 0xa5
    return table(record, label + monsters + placements + parallel, name=b'ArenaStage')


class TableTests(unittest.TestCase):
    def test_coverage_section_index_keeps_width_status_and_duplicate_locations(self):
        def header(index, occurrence, size, status, count):
            return dict(name='SkillParam', directory_index=index, name_occurrence=occurrence,
                        record_size=size, status=status, count=count)
        files = [dict(headers=[header(0, 0, 136, 'raw_unknown_schema', 2),
                               header(1, 1, 136, 'raw_unknown_schema', 3),
                               header(2, 2, 144, 'raw_unknown_schema', 0)]),
                 dict(container_refusal='Invalid table record bounds/budget'),
                 dict(headers=[header(0, 0, 136, 'raw_unknown_schema', 7),
                               header(1, 1, 136, 'raw_schema_decode_refused', 1)])]
        rows = section_index(files)
        self.assertEqual(len(rows), 3)
        unknown = next(row for row in rows if row['record_size'] == 136 and row['status'] == 'raw_unknown_schema')
        self.assertEqual((unknown['tables'], unknown['sections'], unknown['records']), (2, 3, 12))
        self.assertEqual(unknown['locations'], [dict(file_index=0, directory_index=0, name_occurrence=0),
                                              dict(file_index=0, directory_index=1, name_occurrence=1),
                                              dict(file_index=2, directory_index=0, name_occurrence=0)])
        self.assertEqual(rows[-1]['records'], 0)
        self.assertEqual(section_index([]), [])

    def test_arena_stage_collection_coverage_is_explicit_and_read_only(self):
        raw = arena_stage_table()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            copies = root / 'copies'
            copies.mkdir()
            source = copies / 'arena.tbl'
            source.write_bytes(raw)
            default = scan(copies, 'ysxpn', root / 'default')
            selected = scan(copies, 'ysxpn', root / 'selected', arena_stage=True, include_section_index=True)
            scan(copies, 'ysxpn', root / 'repeat', arena_stage=True, include_section_index=True)
            self.assertEqual((root / 'selected' / 'coverage.json').read_bytes(),
                             (root / 'repeat' / 'coverage.json').read_bytes())
            self.assertNotIn('inspection_options', default)
            self.assertNotIn('section_index', default)
            self.assertNotEqual(default['files'][0]['headers'][0]['schema']['source'],
                                'FDKss validated overlay')
            self.assertEqual(selected['inspection_options'], {'arena_stage': True})
            schemas, pin = load_game_schemas('ysxpn', arena_stage=True)
            inspected = decode(raw, schemas, 'ysxpn', pin)
            self.assertEqual(selected['files'][0]['headers'],
                             [{k: v for k, v in h.items() if k != 'records'}
                              for h in inspected['headers']])
            header, = selected['files'][0]['headers']
            self.assertTrue(header['schema']['read_only'])
            self.assertEqual(selected['summary']['decoded_records'], 1)
            self.assertEqual(selected['section_index'], [dict(name='ArenaStage', record_size=184,
                status='decoded', records=1, locations=[dict(file_index=0, directory_index=0,
                name_occurrence=0)], sections=1, tables=1)])
            self.assertEqual(selected['files'][0]['input_sha256'], hashlib.sha256(raw).hexdigest())
            self.assertFalse(selected['native_loading_verified'])
            self.assertEqual(source.read_bytes(), raw)
            for game in ('ysx', 'kyoto', 'sky2'):
                output = root / game
                with self.assertRaisesRegex(ValueError, 'ysxpn profile'):
                    scan(copies, game, output, arena_stage=True)
                self.assertFalse(output.exists())

    def test_arena_stage_collection_keeps_invalid_pointer_section_raw(self):
        raw = bytearray(arena_stage_table())
        struct.pack_into('<Q', raw, 88 + 0x30, len(raw) + 1)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            copies = root / 'copies'
            copies.mkdir()
            source = copies / 'invalid.tbl'
            source.write_bytes(raw)
            report = scan(copies, 'ysxpn', root / 'coverage', arena_stage=True)
            header, = report['files'][0]['headers']
            self.assertEqual(header['status'], 'raw_schema_decode_refused')
            self.assertEqual(report['summary']['decoded_records'], 0)
            self.assertEqual(source.read_bytes(), raw)

    def test_kyoto_mixed_section_coverage_preserves_records(self):
        kyoto, pin = load_game_schemas('kyoto')
        daybreak, _ = load_game_schemas('daybreak1')
        skill_schema, _ = daybreak['SkillParam'][0]
        foreign_width = sum(map(width, skill_schema['schema'].values()))
        item_rows = [struct.pack('<I', item_id) + bytes(172) for item_id in (7, 29)]
        for skill_width in (136, foreign_width):
            with self.subTest(skill_width=skill_width), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                copies = root / 'copies'
                copies.mkdir()
                skill_rows = [bytes(range(skill_width)), bytes(reversed(range(skill_width)))]
                skill_start = 8 + 2 * 80 + sum(map(len, item_rows))
                tail = b'\x00opaque\xff'
                raw = (b'#TBL' + struct.pack('<I', 2) +
                       b'ItemParam'.ljust(64, b'\0') + struct.pack('<4I', 0, 168, 176, 2) +
                       b'SkillParam'.ljust(64, b'\0') + struct.pack('<4I', 0, skill_start, skill_width, 2) +
                       b''.join(item_rows + skill_rows) + tail)
                source = copies / 'mixed.tbl'
                source.write_bytes(raw)

                report = scan(copies, 'kyoto', root / 'first')
                scan(copies, 'kyoto', root / 'repeat')
                first = (root / 'first' / 'coverage.json').read_bytes()
                self.assertEqual(first, (root / 'repeat' / 'coverage.json').read_bytes())
                self.assertEqual(json.loads(first), report)
                file, = report['files']
                self.assertEqual(file['input_sha256'], hashlib.sha256(raw).hexdigest())
                self.assertEqual([(h['name'], h['status'], h['record_size'], h['count']) for h in file['headers']],
                                 [('ItemParam', 'decoded', 176, 2), ('SkillParam', 'raw_unknown_schema', skill_width, 2)])

                inspected = decode(source.read_bytes(), kyoto, 'kyoto', pin)
                items, skills = inspected['headers']
                self.assertEqual(file['headers'], [{k: v for k, v in h.items() if k != 'records'}
                                                   for h in inspected['headers']])
                self.assertEqual(items['schema']['explicit_game'], 'Kyoto')
                self.assertEqual([row['fields']['id'] for row in items['records']], [7, 29])
                self.assertEqual([bytes.fromhex(row['raw_hex']) for row in items['records']], item_rows)
                self.assertNotIn('schema', skills)
                self.assertEqual(skills['records'], [{'raw_hex': row.hex()} for row in skill_rows])
                self.assertEqual(bytes.fromhex(inspected['trailing_data_hex']), tail)
                self.assertEqual(source.read_bytes(), raw)

    def test_proud_arena_stage_overlay_copies_bounded_arrays_and_keeps_opaque_bytes(self):
        raw = arena_stage_table()
        selected, pin = load_game_schemas('ysxpn', arena_stage=True)
        header, = decode(raw, selected, 'ysxpn', pin)['headers']
        self.assertEqual(header['status'], 'decoded')
        self.assertEqual(header['schema']['source'], 'FDKss validated overlay')
        self.assertTrue(header['schema']['read_only'])
        row, = header['records']
        self.assertEqual(row['raw_hex'], raw[88:272].hex())
        fields = row['fields']
        self.assertEqual(fields['stage_name'], 'Fixture stage')
        self.assertIsNone(fields['text_08'])
        self.assertIsNone(fields['text_10'])
        self.assertEqual(fields['stage_key'], -9)
        self.assertEqual(fields['monster_ids'], [31, 0xffffffff])
        self.assertEqual(fields['placement_components'], [1.5, -2, .25, 180, 12, 0, -15.5, -90])
        self.assertEqual(fields['parallel_values'], [6, 14])
        self.assertEqual(fields['unknown_5c'], {'raw_hex': 91 * '00' + 'a5'})
        unselected, other_pin = load_game_schemas('ysx')
        self.assertEqual(decode(raw, unselected, 'ysx', other_pin)['headers'][0]['status'], 'raw_unknown_schema')
        with self.assertRaisesRegex(ValueError, 'requires the ysxpn profile'):
            load_game_schemas('ysx', arena_stage=True)
        peer, peer_pin = load_game_schemas('ysxpn')
        prior, = decode(raw, peer, 'ysxpn', peer_pin)['headers']
        self.assertEqual(prior['schema']['source'], 'KuroTools')
        self.assertEqual(prior['records'][0]['fields']['arr2'][0], 0x3fc00000)

    def test_proud_arena_stage_refuses_invalid_placement_storage(self):
        raw = arena_stage_table()
        selected, pin = load_game_schemas('ysxpn', arena_stage=True)
        field = 88 + 0x40
        placement, = struct.unpack_from('<Q', raw, field)
        for offset, fmt, value, reason in (
                (placement, '<I', 0x7fc00000, 'Nonfinite table array float'),
                (field, '<Q', len(raw) - 2, 'Array pointer/count outside trailing data'),
                (field + 8, '<I', 0xffffffff, 'Array value budget exceeded')):
            with self.subTest(offset=offset, value=value):
                damaged = bytearray(raw)
                struct.pack_into(fmt, damaged, offset, value)
                with self.assertRaisesRegex(ValueError, reason):
                    decode(damaged, selected, 'ysxpn', pin)
                header, = decode(damaged, selected, 'ysxpn', pin, strict_schema=False)['headers']
                self.assertEqual(header['status'], 'raw_schema_decode_refused')
                self.assertNotIn('fields', header['records'][0])

    @private_evidence
    def test_sky2_original_records_attach_to_field_monster(self):
        from scene_actor_spatial_originals_tests import machine
        import unicorn.x86_const as reg

        fixture = Path(__file__).parent / 'fixtures/sky2_field_monster_originals.json'
        evidence = json.loads(fixture.read_bytes())
        self.assertEqual(evidence['executable_sha256'], 'd8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf')
        bodies = {row['entry']: row['function'] for row in evidence['fixtures']}
        area, monster, setting = 0x310000000, 0x320000000, 0x330000000
        for entry, stores, monster_register, setting_register, area_register in (
            (0x2af120, 0x2af1ed, reg.UC_X86_REG_RAX, reg.UC_X86_REG_RBX, reg.UC_X86_REG_RSI),
            (0x2af250, 0x2af4fd, reg.UC_X86_REG_RBX, reg.UC_X86_REG_RAX, reg.UC_X86_REG_R14),
        ):
            body = bodies[entry]
            self.assertTrue(body['walk']['complete_static_walk'])
            code = bytes.fromhex(body['code_hex'])
            address = evidence['preferred_image_base'] + entry
            emulator = machine(code, address, [])
            emulator.mem_map(monster, 4096)
            emulator.reg_write(monster_register, monster)
            emulator.reg_write(setting_register, setting)
            emulator.reg_write(area_register, area)
            start = address + stores - entry
            emulator.emu_start(start, start + 14, count=2)
            self.assertEqual(emulator.reg_read(reg.UC_X86_REG_RIP), start + 14)
            self.assertEqual(bytes(emulator.mem_read(monster + 0x1b0, 24)), struct.pack('<QQQ', setting, 0, area))

    def test_sky2_encounter_asset_join(self):
        point = {"x": 4.5, "y": 7.25, "z": -8}
        scene = {"Actor": [
            {"type": "MapObject", "name": "trail"},
            {"type": "MonsterArea", "name": "bridge", "translation": point},
            {"type": "MonsterArea", "name": "trail", "translation": point},
            {"type": "MonsterArea", "name": "trail", "translation": point},
        ]}
        records = [{"fields": {"string1": "mon", "battle": name, "unknown4": 42}}
                   for name in ("trail", "bridge", "absent", None)]
        rows = join_placements(scene, records)
        self.assertEqual(rows["areas"][0]["translation"], [4.5, 7.25, -8])
        self.assertEqual([(r["state"], r["actor_indices"]) for r in rows["settings"]],
                         [("ambiguous", [2, 3]), ("unique", [1]), ("unmatched", []), ("unmatched", [])])
        self.assertEqual(rows["settings"][0]["fields"]["unknown4"], 42)
        with self.assertRaises(ValueError):
            join_placements(scene, [{"fields": {"string1": "mon"}}])
        with self.assertRaises(ValueError):
            join_placements({"Actor": [{"type": "MonsterArea", "name": "bridge"}]}, [])

    def test_explicit_peer_profiles_and_validated_layouts(self):
        selected,pin=load_game_schemas('daybreak1')
        output=decode(table(bytes(248),name=b'ItemTableData'),selected,'daybreak1',pin)
        header=output['headers'][0]
        self.assertEqual(header['status'],'decoded')
        self.assertEqual(header['schema']['source'],'KuroTools')
        self.assertEqual(header['schema']['explicit_game'],'Kuro1')
        selected,pin=load_game_schemas('daybreak2')
        output=decode(table(bytes(152),name=b'NPCParam'),selected,'daybreak2',pin)
        self.assertEqual(output['headers'][0]['schema']['source'],'FDKss validated overlay')
        self.assertEqual(output['headers'][0]['records'][0]['fields']['start_flags'],[])
        for game,declared in [('sky1','Sora1'),('sky2','Sora2'),('ysxpn','Ys_X_Proud'),('kyoto','Kyoto')]:
            selected,pin=load_game_schemas(game)
            self.assertTrue(selected)
            self.assertTrue(all(identity.get('explicit_game',declared)==declared for candidates in selected.values() for _,identity in candidates))

    def test_schema_refusal_retains_all_records_raw(self):
        raw=table(struct.pack('<Q',8))
        output=decode(raw,schemas({'text':'ptr_str_utf8'}),'ysx',strict_schema=False)
        self.assertEqual(output['headers'][0]['status'],'raw_schema_decode_refused')
        self.assertNotIn('fields',output['headers'][0]['records'][0])
        with self.assertRaises(ValueError):decode(raw,schemas({'text':'ptr_str_utf8'}),'ysx')

    def test_scalars_strings_composites_and_raw_preservation(self):
        fields = {'id': 'u32', 'name': 'ptr_str_utf8', 'pairs': {'repeat': 2, 'type': {'id': 'u32', 'value': 'f32'}},
                  'values': {'repeat': 2, 'type': 's32'}}
        record = struct.pack('<IQIfIfii', 17, 124, 1, 1.5, 2, -2.5, -1, 9)
        raw = table(record, '名前'.encode() + b'\0')
        output = decode(raw, schemas(fields), 'ysx')
        row = output['headers'][0]['records'][0]
        self.assertEqual(row['fields'], {'id': 17, 'name': '名前', 'pairs': [{'id': 1, 'value': 1.5}, {'id': 2, 'value': -2.5}], 'values': [-1, 9]})
        self.assertEqual(row['raw_hex'], record.hex())
        self.assertEqual(output['input_sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(output['trailing_data_hex'], raw[124:].hex())

    def test_arrays_and_null_values(self):
        raw = table(struct.pack('<QI', 100, 3), struct.pack('<3I', 2, 0, 0xffffffff))
        self.assertEqual(decode(raw, schemas({'array': 'arr_u32'}), 'ysx')['headers'][0]['records'][0]['fields']['array'], [2, 0, 0xffffffff])
        raw = table(struct.pack('<Q', 0))
        self.assertIsNone(decode(raw, schemas({'name': 'ptr_str_utf8'}), 'ysx')['headers'][0]['records'][0]['fields']['name'])

    def test_unknown_and_mismatched_schemas_stay_raw(self):
        raw = table(struct.pack('<I', 7), b'unknown\0')
        for selected, status in [({}, 'raw_unknown_schema'), (schemas({'wrong': 'u64'}), 'raw_schema_size_mismatch')]:
            header = decode(raw, selected, 'ysx')['headers'][0]
            self.assertEqual(header['status'], status)
            self.assertNotIn('fields', header['records'][0])
            self.assertEqual(header['records'][0]['raw_hex'], '07000000')

    def test_refuses_malformed_ranges_pointers_and_values(self):
        good = table(struct.pack('<Q', 96), b'ok\0')
        samples = [good[:7], good[:87], b'BAD!' + good[4:]]
        for index, val in [(4, 4097), (76, 87), (80, 0), (84, 100001)]:
            data = bytearray(good); struct.pack_into('<I', data, index, val); samples.append(bytes(data))
        samples += [table(struct.pack('<Q', ptr), b'x\0') for ptr in (8, 95, 0xffffffffffffffff)]
        samples += [table(struct.pack('<Q', 96), b'unterminated'), table(struct.pack('<Q', 96), b'\xff\0')]
        for raw in samples:
            with self.subTest(raw=raw[:12]), self.assertRaises(ValueError):
                decode(raw, schemas({'name': 'ptr_str_utf8'}), 'ysx')
        with self.assertRaises(ValueError): decode(table(struct.pack('<f', float('nan'))), schemas({'f': 'f32'}), 'ysx')
        with self.assertRaises(ValueError): decode(good, schemas({'name': 'ptr_str_utf8'}), 'unknown')
        with self.assertRaises(ValueError): width({'repeat': 1025, 'type': 'u32'})
        with self.assertRaises(ValueError): width('unknown')

    def test_array_budget_and_overlap(self):
        for pointer, count in [(0, 1), (100, 1000001), (100, 2)]:
            with self.assertRaises(ValueError): decode(table(struct.pack('<QI', pointer, count), b'\0'*4), schemas({'x': 'arr_u32'}), 'ysx')
        raw = b'#TBL'+struct.pack('<I',2)
        raw += b'One'.ljust(64,b'\0')+struct.pack('<4I',0,168,4,1)
        raw += b'Two'.ljust(64,b'\0')+struct.pack('<4I',0,168,4,1)+b'\0'*4
        with self.assertRaises(ValueError): decode(raw, {}, 'ysx')

    def test_pinned_schema_identity(self):
        root=Path(__file__).resolve().parents[1]/'tools/schemas/falcom'
        result, manifest = load_schemas(root)
        self.assertEqual(len(result),39)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory);(path/'ys_X').mkdir()
            (path/'manifest.json').write_text(json.dumps(dict(manifest, common={}, profiles={'ysx': {'Test.json':'wrong'}})))
            (path/'ys_X/Test.json').write_text('{}')
            with self.assertRaises(ValueError):load_schemas(path)

    def test_game_profiles_references_and_manifest_match(self):
        root=Path(__file__).resolve().parents[1]/'tools/schemas/falcom'
        for game,count in [('daybreak1',113),('daybreak2',74)]:
            selected,manifest=load_schemas(root,game)
            self.assertEqual(len(selected),count)
            self.assertGreater(width(selected['ItemTableData'][0]['schema']['effects']),0)
            with self.assertRaisesRegex(ValueError,'match selected game'):
                decode(table(struct.pack('<I',1)),{},'ysx',manifest)

    def test_new_types_and_incompatible_schema_refusal(self):
        raw=table(struct.pack('<bhq2sQI',-1,-2,-3,b'xy',113,2),struct.pack('<2H',1,65535))
        fields={'a':'s8','b':'s16','c':'s64','opaque':'d2','array':'arr_u16'}
        row=decode(raw,schemas(fields),'daybreak1')['headers'][0]['records'][0]['fields']
        self.assertEqual(row,{'a':-1,'b':-2,'c':-3,'opaque':{'raw_hex':'7879'},'array':[1,65535]})
        manifest={'selected_game':'daybreak2','known_incompatible':{'daybreak2':{'Test':'Observed incompatible layout'}}}
        h=decode(raw,schemas(fields),'daybreak2',manifest)['headers'][0]
        self.assertEqual(h['status'],'raw_schema_unvalidated_layout')
        self.assertNotIn('fields',h['records'][0])

    def test_repeated_section_names_keep_directory_identity(self):
        raw=b'#TBL'+struct.pack('<I',2)
        raw+=b'Test'.ljust(64,b'\0')+struct.pack('<4I',0,168,4,1)
        raw+=b'Test'.ljust(64,b'\0')+struct.pack('<4I',0,172,4,1)+struct.pack('<2I',1,2)
        h=decode(raw,schemas({'id':'u32'}),'daybreak1')['headers']
        self.assertEqual([x['name_occurrence'] for x in h],[0,1])
        self.assertEqual([x['records'][0]['fields']['id'] for x in h],[1,2])

    def test_shared_pointer_text_expansion_is_bounded(self):
        raw = table(struct.pack('<2Q', 104, 104), b'text\0')
        with patch('table_inspect.MAX_TEXT', 7), self.assertRaisesRegex(ValueError, 'string budget'):
            decode(raw, schemas({'a': 'ptr_str_utf8', 'b': 'ptr_str_utf8'}), 'ysx')


if __name__ == '__main__': unittest.main()
