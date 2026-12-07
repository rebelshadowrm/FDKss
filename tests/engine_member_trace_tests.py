from publication_fixtures import private_evidence
import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from discover_actor_cleanup_callers import capstone_decoder
from trace_engine_members import fixed_rtti_adjustors, trace_members,trace_selected_members,select_entries,select_rtti_slots
from trace_engine_references import trace_references


class MemberTests(unittest.TestCase):
    def selected(self,code,members=(0x38,),entries=(0x100,),*,watches=()):
        image=bytes(0x100)+bytes.fromhex(code)
        class Family:
            def contiguous(self,at):return 0x100,len(image)
        return trace_selected_members(image,[(0x100,len(image))],Family(),members,entries,capstone_decoder(image),watches=watches)

    def test_selected_watches_match_wide_stores_and_lea_starts(self):
        result = self.selected('f30f7f4130488d5134488d5138488b4140c3',[],
                               watches=[(0x38,4),(0x3c,4),(0x40,1)])
        sites = result['functions'][0]['sites']
        self.assertEqual([site['member'] for site in sites],['0x30','0x38','0x40'])
        self.assertEqual(sites[0]['overlapping_watches'],result['watches'][:2])
        self.assertEqual((sites[0]['write'],sites[0]['operand_bytes']),(True,16))
        self.assertEqual(sites[1]['overlapping_watches'],result['watches'][:1])
        self.assertIs(sites[1]['address_taken'],True)
        self.assertEqual(sites[2]['overlapping_watches'],result['watches'][2:])
        self.assertIs(sites[2]['read'],True)

    def test_selected_watch_keeps_signed_displacement_and_exact_matches(self):
        result = self.selected('f30f7f41f8488b4108c3',[8],watches=[(0,8)])
        sites = result['functions'][0]['sites']
        self.assertEqual([site['member'] for site in sites],['-0x8','0x8'])
        self.assertEqual(sites[0]['overlapping_watches'],result['watches'])
        self.assertNotIn('overlapping_watches',sites[1])
        self.assertFalse(result['receiver_verified'])

    def test_member_watch_validates_nonempty_bounded_unique_ranges(self):
        cases = [[],[(0,0)],[(True,3)],[(-1,2)],[(0,0x100002)],[(0x100000,2)],[(4,2),(4,2)],
                 [(n,1) for n in range(65)],[(4,)],[(0,1.0)]]
        for watches in cases:
            with self.subTest(watches=watches), self.assertRaises(ValueError):
                self.selected('c3',[],watches=watches)

    def test_large_member_ceiling_applies_to_exact_and_overlapping_original_operands(self):
        counter = 0x2bf3a8
        raw = (b'\x0f\x11\x81' + struct.pack('<i', counter - 8) +
               b'\xf0\x48\x01\x91' + struct.pack('<i', counter) + b'\xc3')
        image = bytes(0x100) + raw
        section = [(0x100, len(image))]

        class Family:
            def contiguous(self, at):
                return 0x100, len(image)

        decoder = capstone_decoder(image)
        calls = ((trace_members, (decoder,)), (trace_selected_members, ((0x100,), decoder)))
        for scan, arguments in calls:
            with self.subTest(scan=scan.__name__):
                with self.assertRaises(ValueError):
                    scan(image, section, Family(), [counter], *arguments)
                result = scan(image, section, Family(), [counter], *arguments,
                              watches=[(counter, 8)], max_member_offset=0x300000)
                self.assertEqual(result['max_member_offset'], '0x300000')
                sites = result['functions'][0]['sites']
                self.assertEqual([(s['member'], s['operand_bytes'], s['locked']) for s in sites],
                                 [(hex(counter - 8), 16, False), (hex(counter), 8, True)])
                with self.assertRaisesRegex(ValueError, 'Member offset ceiling'):
                    scan(image, section, Family(), [counter], *arguments, max_member_offset=0x1000001)
                with self.assertRaisesRegex(ValueError, 'bounded range'):
                    scan(image, section, Family(), [], *arguments, watches=[(0x300000, 2)], max_member_offset=0x300000)
        with self.assertRaisesRegex(ValueError, '256 encoded displacement budget'):
            trace_members(image, section, Family(), [], decoder, watches=[(counter, 256)], max_member_offset=0x300000)

    def test_selected_disp8_read_write_address_and_zero_are_explicit(self):
        r=self.selected('488b413048ff4138488d5148488b01c3',[0,0x30,0x38,0x48])
        s=r['functions'][0]['sites'];self.assertEqual([v['member'] for v in s],['0x30','0x38','0x48','0x0'])
        self.assertEqual([(v['read'],v['write'],v['address_taken']) for v in s],[(True,False,False),(True,True,False),(True,False,True),(True,False,False)])
        self.assertEqual(r['selection']['requested_entries'],['0x100']);self.assertFalse(r['runtime_profile_accepted']);self.assertFalse(r['receiver_verified'])

    def test_selected_ignored_immediates_unreachable_and_rip_relative(self):
        for code in ('b838000000c3','eb0448894138c3','488b0538000000c3'):
            r=self.selected(code);self.assertEqual(r['functions'],[]);self.assertEqual(r['rejected'],[])
            self.assertEqual(r['unmatched_entries'][0]['entry_rva'],'0x100')

    def test_selected_unknown_branch_and_internal_entry_are_refused(self):
        r=self.selected('488b4138ffe0');self.assertEqual(r['functions'],[]);self.assertIn('incomplete',r['rejected'][0]['reason'])
        r=self.selected('488b4138c3',entries=[0x101]);self.assertEqual(r['functions'],[]);self.assertIn('Exact primary',r['rejected'][0]['reason'])
        class Missing:
            def contiguous(self,at):raise ValueError('unregistered entry')
        image=bytes(0x100)+b'\xc3';r=trace_selected_members(image,[(0x100,len(image))],Missing(),[0x38],[0x100],capstone_decoder(image))
        self.assertEqual(r['rejected'],[dict(entry_rva='0x100',reason='unregistered entry')])

    def test_selected_rmw_vectors_and_indexed_access_keep_effects(self):
        r=self.selected('f0836138fd864138660f7f4138488b44cb38c3')
        s=r['functions'][0]['sites'];self.assertTrue(s[0]['read'] and s[0]['write'] and s[0]['locked'])
        self.assertTrue(s[1]['atomic_memory_exchange']);self.assertEqual(s[2]['operand_bytes'],16)
        self.assertEqual((s[3]['base_register'],s[3]['index_register']),('rbx','rcx'))

    def test_selected_limits_do_not_relax_whole_image_disp32_scope(self):
        for members in ([],[True],[-1],[0x100001],[0x38,0x38]):
            with self.assertRaises(ValueError):self.selected('c3',members)
        for entries in ([],[True],[0x100,0x100],list(range(65))):
            with self.assertRaises(ValueError):self.selected('c3',entries=entries)
        with self.assertRaises(ValueError):self.scan('488b4138c3',[0x38])
        class Large:
            def contiguous(self,at):return 0x100,0x100101
        image=bytes(0x100101);r=trace_selected_members(image,[(0x100,len(image))],Large(),[0x38],[0x100],capstone_decoder(image))
        self.assertEqual(r['functions'],[]);self.assertIn('1MiB',r['rejected'][0]['reason'])

    def test_entry_ranges_select_primary_starts_without_truncating_families(self):
        from types import SimpleNamespace
        f=SimpleNamespace(families={(0x100,0x180,4):[],(0x200,0x280,8):[],(0x300,0x380,12):[]})
        self.assertEqual(select_entries(f,[0x300],(0x100,0x201)),[0x100,0x200,0x300])
        for span in ((0x100,0x100),(0,0x100001),(-1,4),(True,8),(0x400,0x500)):
            with self.assertRaises(ValueError):select_entries(f,entry_range=span)

    def test_rtti_slot_selection_rechecks_original_words_and_keeps_alias_slots(self):
        image_base = 0x140000000
        image = bytearray(0x200)
        struct.pack_into('<3Q', image, 0x80, image_base + 0x100, image_base + 0x100, image_base + 0x130)
        primary = dict(rva='0x80', subobject_offset=0, constructor_displacement=0,
                       methods=[dict(slot=slot, rva=hex(entry)) for slot, entry in enumerate((0x100, 0x100, 0x130))])
        name = '.?AVSynthetic@@'
        row = dict(name=name, type_descriptor_rva='0x60', vtables=[primary, dict(primary, subobject_offset=8)])
        entries, selected = select_rtti_slots(image, image_base, [row], name)
        self.assertEqual(entries, [0x100, 0x130])
        self.assertEqual(selected['slots'], [dict(slot=0, word_rva='0x80', entry_rva='0x100'),
                                             dict(slot=1, word_rva='0x88', entry_rva='0x100'),
                                             dict(slot=2, word_rva='0x90', entry_rva='0x130')])
        self.assertEqual(select_rtti_slots(image, image_base, [row], name, [1])[0], [0x100])
        for slots in ([True], [3], [1, 1]):
            with self.assertRaises(ValueError):
                select_rtti_slots(image, image_base, [row], name, slots)
        for classes in ([], [row, row], [dict(row, vtables=[primary, primary])]):
            with self.assertRaisesRegex(ValueError, 'absent or ambiguous'):
                select_rtti_slots(image, image_base, classes, name)
        image[0x88] ^= 1
        with self.assertRaisesRegex(ValueError, 'original pointer word'):
            select_rtti_slots(image, image_base, [row], name, [1])

    def test_explicit_secondary_table_checks_original_locator_type_offsets_and_slot_words(self):
        image_base = 0x140000000
        image = bytearray(0x400)
        name = '.?AVSynthetic@@'
        name_bytes = name.encode('ascii') + b'\0'
        image[0x190:0x190 + len(name_bytes)] = name_bytes
        struct.pack_into('<6I', image, 0x200, 1, 16, 4, 0x180, 0x1c0, 0x200)
        struct.pack_into('<3Q', image, 0x78, image_base + 0x200, image_base + 0x100, image_base + 0x100)
        secondary = dict(rva='0x80', subobject_offset=16, constructor_displacement=4,
                         methods=[dict(slot=slot, rva='0x100') for slot in (0, 1)])
        row = dict(name=name, type_descriptor_rva='0x180', vtables=[secondary])
        entries, selected = select_rtti_slots(image, image_base, [row], name, vtable_rva=0x80)
        self.assertEqual(entries, [0x100])
        self.assertEqual(selected, dict(class_name=name, type_descriptor_rva='0x180', vtable_rva='0x80',
                                        locator_rva='0x200', locator_code_hex=image[0x200:0x218].hex(),
                                        subobject_offset=16, constructor_displacement=4,
                                        slots=[dict(slot=slot, word_rva=hex(0x80 + slot*8), entry_rva='0x100')
                                               for slot in (0, 1)]))
        with self.assertRaisesRegex(ValueError, 'primary vtable is absent'):
            select_rtti_slots(image, image_base, [row], name)
        for at, error in ((0x78, 'locator is outside'), (0x204, 'locator differs'), (0x208, 'locator differs'),
                          (0x20c, 'locator differs'), (0x214, 'locator differs'), (0x190, 'class name'), (0x88, 'pointer word')):
            with self.subTest(rva=hex(at)):
                corrupted = bytearray(image)
                corrupted[at] ^= 1
                with self.assertRaisesRegex(ValueError, error):
                    select_rtti_slots(corrupted, image_base, [row], name, vtable_rva=0x80)
        for rva in (True, -1, 0x81, 0x408):
            with self.assertRaisesRegex(ValueError, 'aligned vtable RVA'):
                select_rtti_slots(image, image_base, [row], name, vtable_rva=rva)
        with self.assertRaisesRegex(ValueError, 'selected vtable is absent or ambiguous'):
            select_rtti_slots(image, image_base, [dict(row, vtables=[secondary, secondary])], name, vtable_rva=0x80)

    def test_fixed_secondary_adjustor_uses_original_offset_and_exact_registered_target(self):
        entry, target = 0x120, 0x220
        image = bytearray(0x400)
        code = b'\x48\x83\xe9\x10\xe9' + struct.pack('<i', target - (entry + 9))
        image[entry:entry + 9] = code
        selection = dict(vtable_rva='0x80', subobject_offset=16, constructor_displacement=0,
                         slots=[dict(entry_rva=hex(entry)), dict(entry_rva=hex(entry))])

        class Families:
            def __init__(self, *bounds):
                self.bounds = bounds

            def contiguous(self, at):
                for start, end in self.bounds:
                    if start <= at < end:
                        return start, end
                raise ValueError('Unregistered')

        sections = [(0x100, 0x400)]
        family = Families((target, target + 8))
        routes = fixed_rtti_adjustors(image, sections, family, selection)
        self.assertEqual(len(routes), 1)
        self.assertEqual(routes[0]['target_rva'], hex(target))
        self.assertEqual(routes[0]['receiver_delta'], -16)
        self.assertEqual(routes[0]['code_hex'], code.hex())
        wrong = (
            (family, selection | {'subobject_offset': 15}, sections),
            (Families(), selection, sections),
            (Families((target - 1, target + 8)), selection, sections),
            (Families((entry + 1, entry + 2), (target, target + 8)), selection, sections),
            (family, selection, [(entry, entry + 8), (target, target + 8)]),
        )
        for families, options, bounds in wrong:
            self.assertEqual(fixed_rtti_adjustors(image, bounds, families, options), [])
        with self.assertRaisesRegex(ValueError, 'zero constructor displacement'):
            fixed_rtti_adjustors(image, sections, family, selection | {'constructor_displacement': 4})
        image[entry + 2] = 0xe8
        self.assertEqual(fixed_rtti_adjustors(image, sections, family, selection), [])

    @private_evidence
    def test_original_direct_global_request_setters_are_rmw(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/engine_scheduler_originals.json').read_text())['fixtures']
        for entry,at in [(0x4bd3a0,0x4bd54f),(0x2283d0,0x2284a4)]:
            fn=next(r['function'] for r in fixture if r['entry']==entry)
            end=int(fn['walk']['end_rva'],16); image=bytearray(0xe25f40)
            image[entry:end]=bytes.fromhex(fn['code_hex'])
            class Family:
                def contiguous(self,candidate):
                    return entry,end
            result=trace_references(bytes(image),[(entry,end)],Family(),[0xe25f24],capstone_decoder(bytes(image)))
            effects=[s for row in result['functions'] for s in row['sites'] if s['operation']=='read_write']
            self.assertEqual([(int(s['rva'],16),s['operand_bytes'],s['locked']) for s in effects],[(at,4,True)])
            self.assertFalse(result['runtime_profile_accepted'])

    def scan(self,code,members=(0xfba34,),*,watches=()):
        image=bytes(0x100)+bytes.fromhex(code)
        class Family:
            def contiguous(self,at):
                return 0x100,len(image)
        return trace_members(image,[(0x100,len(image))],Family(),members,capstone_decoder(image),watches=watches)

    def test_whole_image_watches_find_wide_operands_before_the_requested_member(self):
        code = ('62f1fe487f81c10f0000'  # 64-byte store ending one byte into the watch
                'f30f7f81f00f0000'    # 16-byte store ending at the watch start
                'f30f7f81f40f0000'    # 16-byte store overlapping both watches
                '488d91f40f0000'      # LEA before the watch
                '488d9100100000'      # LEA in the first watch
                '488b8110100000c3')  # Separate exact member
        result = self.scan(code, [0x1010], watches=[(0x1000, 4), (0x1003, 1)])
        family, = result['functions']
        sites = family['sites']
        self.assertEqual([site['member'] for site in sites], ['0xfc1', '0xff4', '0x1000', '0x1010'])
        self.assertEqual((sites[0]['operand_bytes'], sites[0]['read'], sites[0]['write']), (64, False, True))
        self.assertEqual(sites[0]['overlapping_watches'], result['watches'][:1])
        self.assertEqual(sites[1]['overlapping_watches'], result['watches'])
        self.assertTrue(sites[2]['address_taken'])
        self.assertNotIn('overlapping_watches', sites[3])
        self.assertEqual(result['watch_discovery'], dict(encoded_displacements=68, max_decoded_operand_bytes=64))
        self.assertFalse(result['receiver_verified'])

    def test_legacy_vex_and_evex_vector_move_sources_and_destinations(self):
        for store, load, width in (('0f1181', '0f1081', 16), ('c5fe7f81', 'c5fe6f81', 32),
                                   ('62f1fe487f81', '62f1fe486f81', 64)):
            result = self.scan(store+'00100000'+load+'00100000c3', [0x1000])
            sites = result['functions'][0]['sites']
            self.assertEqual([(site['operand_bytes'], site['read'], site['write']) for site in sites],
                             [(width, False, True), (width, True, False)])

    def test_whole_image_watches_limit_encoded_starts_and_candidate_budget(self):
        matched = self.scan('488b817f000000488b8180000000c3', [], watches=[(128, 1)])
        site, = matched['functions'][0]['sites']
        self.assertEqual(site['member'], '0x80')
        for code in ('b800100000c3', '488b8100100000ffe0'):
            result = self.scan(code, [], watches=[(0x1000, 1)])
            self.assertFalse(result['functions'])
            self.assertTrue(result['rejected'])
        for watches in ([(127, 1)], [(0x1000, 194)], [(n * 0x1000, 1) for n in range(1, 6)],
                        [(0x1000, 1)] * 2, [(0x100000, 2)]):
            with self.subTest(watches=watches), self.assertRaises(ValueError):
                self.scan('c3', [], watches=watches)
        result = self.scan('c3', [], watches=[(n * 0x1000, 1) for n in range(1, 5)])
        self.assertEqual(result['watch_discovery']['encoded_displacements'], 256)

    @private_evidence
    def test_original_locked_request_clear_and_callback_reads(self):
        fixtures=json.loads((Path(__file__).parent/'fixtures/engine_scheduler_originals.json').read_text())['fixtures']
        for entry,member,expected in [(0x227420,0xfba34,[(0x227572,True,True,True)]),
                                     (0x229db0,0xfba30,[(0x229dc8,True,False,False),(0x229dec,True,False,False)])]:
            fn=next(r['function'] for r in fixtures if r['entry']==entry)
            end=int(fn['walk']['end_rva'],16); image=bytearray(end)
            image[entry:end]=bytes.fromhex(fn['code_hex'])
            class Family:
                def contiguous(self,at):
                    return entry,end
            result=trace_members(bytes(image),[(entry,end)],Family(),[member],capstone_decoder(bytes(image)))
            sites=[s for row in result['functions'] for s in row['sites']]
            self.assertEqual([(int(s['rva'],16),s['read'],s['write'],s['locked']) for s in sites],expected)
            self.assertFalse(result['receiver_verified'])
            self.assertFalse(result['runtime_profile_accepted'])

    def test_immediate_and_skipped_instruction_candidates_refused(self):
        for code in ('b834ba0f00c3','eb08f083a334ba0f00fdc3'):
            result=self.scan(code)
            self.assertFalse(result['functions'])
            self.assertTrue(result['rejected'])

    def test_changed_member_and_incomplete_walk_refused(self):
        self.assertTrue(self.scan('8b8334ba0f00c3')['functions'])
        self.assertFalse(self.scan('8b8338ba0f00c3')['functions'])
        result=self.scan('8b8334ba0f00ffe0')
        self.assertFalse(result['functions'])
        self.assertEqual(result['rejected'][0]['reason'],'incomplete static walk')
        for members in ([],[True],[127],[0x100001],[0x100,0x100]):
            with self.assertRaises(ValueError):
                self.scan('c3',members)

    def test_memory_exchange_and_vector_widths_stay_explicit(self):
        result=self.scan('868130ba0f00660f7f8334ba0f00c3',[0xfba30,0xfba34])
        sites=result['functions'][0]['sites']
        self.assertTrue(sites[0]['atomic_memory_exchange'])
        self.assertFalse(sites[0]['locked'])
        self.assertEqual(sites[0]['operand_bytes'],1)
        self.assertEqual(sites[1]['operand_bytes'],16)
        self.assertTrue(sites[1]['write'])


if __name__=='__main__':
    unittest.main()
