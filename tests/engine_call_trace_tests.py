"""Generic engine caller evidence must not promote raw byte matches."""
from publication_fixtures import private_evidence
import copy
import struct
import sys
import unittest
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from discover_actor_cleanup_callers import capstone_decoder
from trace_engine_calls import (analyze_barrier, compressed_switch_case, inspect_function, project_switch_case,
                                select_stop_calls, trace, trace_import_calls, trace_import_thunks)


class Families:
    def __init__(self, end=16, failure=None):
        self.end, self.failure = end, failure

    def contiguous(self, at):
        if self.failure:
            raise ValueError(self.failure)
        return (0, self.end)


class EngineCallTraceTests(unittest.TestCase):
    def direct_switch(self, value, *, table=0x14a, targets=(0x148, 0x144, 0x148, 0x13f), readable=None,
                      limit=3, image_offset=0, invalid_index=False, alternate_entry=False, before_data=None,
                      with_table_data=False):
        image = bytearray(0x400)
        image[0x13f] = image[0x140] = image[0x144] = image[0x148] = 0xc3
        if before_data is not None:
            image[0x148:0x14a] = before_data
        struct.pack_into('<4I', image, table, *targets)
        selector, end = 0x100, 0x15a
        block = b'\xff\xca\x81\xfa' + struct.pack('<I', limit)
        block += bytes((0x77, 0x140 - selector - len(block) - 2))
        block += b'\x48\x8d\x0d' + struct.pack('<i', image_offset - selector - len(block) - 7)
        block += (b'\x8b\x94\x51' if invalid_index else b'\x8b\x94\x91') + struct.pack('<I', table)
        block += b'\x48\x03\xd1\xff\xe2'
        image[selector:selector + len(block)] = block
        entry = 0xf8 if alternate_entry else selector
        if alternate_entry:
            image[entry:selector] = b'\x74\x08' + b'\x90' * 6
        image = bytes(image)
        executable = [(entry, end)]
        if readable is None:
            readable = [(table, table + 16)]
        families = SimpleNamespace(contiguous={entry: (entry, end)}.__getitem__)
        decode = capstone_decoder(image)
        original = inspect_function(image, executable, families, entry, decode)
        case = project_switch_case(image, executable, readable, families, original, selector, value, decode,
                                   with_table_data=with_table_data)
        return original, case

    def test_direct_switch_indexes_dwords_and_preserves_unsigned_default(self):
        for value, dest in enumerate((0x148, 0x144, 0x148, 0x13f), 1):
            with self.subTest(value=value):
                original, case = self.direct_switch(value)
                self.assertEqual(original['walk']['unresolved'], [dict(rva='0x11b', reason='indirect branch')])
                self.assertEqual(case['table_kind'], 'direct_dword')
                self.assertNotIn('byte_table_rva', case)
                self.assertEqual(case['normalized_index'], value - 1)
                self.assertEqual(case['selected_rva'], hex(dest))
                self.assertEqual(case['lookup'], dict(dword_rva=hex(0x14a + 4 * (value - 1)),
                                                     dword_hex=struct.pack('<I', dest).hex()))
                self.assertTrue(case['projected_walk']['complete_static_walk'])
        for value, index in ((0, 0xffffffff), (5, 4), (0xffffffff, 0xfffffffe)):
            _, case = self.direct_switch(value, readable=[])
            self.assertEqual((case['normalized_index'], case['selected_rva'], case['lookup']), (index, '0x140', None))

    def test_direct_switch_checks_shape_and_mapped_table_bounds(self):
        for options, reason in (
            (dict(invalid_index=True), 'register and operand'),
            (dict(image_offset=1), 'original image base'),
            (dict(alternate_entry=True), 'another decoded incoming edge'),
            (dict(readable=[(0x14a, 0x14d)]), 'table span leaves readable'),
            (dict(targets=(0x300, 0x144, 0x148, 0x13f)), 'destination leaves'),
            (dict(targets=(0x14a, 0x144, 0x148, 0x13f)), 'overlaps a selected table span'),
            (dict(limit=4096, with_table_data=True), 'full table data bound'),
            (dict(readable=[(0x14a, 0x14e)], with_table_data=True), 'table span leaves readable'),
            (dict(targets=(0x148, 0x14a, 0x148, 0x13f), with_table_data=True), 'target leaves code or overlaps'),
        ):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, reason):
                self.direct_switch(1, **options)

    def test_compact_direct_switch_table_checks_saved_cells_and_data_edges(self):
        from summarize_engine_evidence import summarize

        original, selected = self.direct_switch(1, before_data=b'\x90\x90', with_table_data=True)
        _, default = self.direct_switch(0, before_data=b'\x90\x90', with_table_data=True)
        self.assertEqual(selected['projected_walk']['unresolved'], [dict(rva='0x14a', reason='edge enters selected data')])
        self.assertTrue(default['projected_walk']['complete_static_walk'])
        report = dict(format='fdkss.engine_direct_calls', version=1, functions=[original], switch_cases=[selected, default])
        rows = summarize(report)['source_switch_cases']
        self.assertEqual(rows[0]['table_kind'], 'direct_dword')
        self.assertEqual(rows[0]['table_data'], rows[1]['table_data'])
        self.assertEqual(rows[0]['table_data'], dict(indexed_dwords=4,
            data_spans=[dict(start_rva='0x14a', end_rva='0x15a')]))
        for mutate in (
            lambda r: r['switch_cases'][0].update(table_kind='unknown'),
            lambda r: r['switch_cases'][0].update(byte_table_rva='0x100'),
            lambda r: r['switch_cases'][0]['lookup'].update(dword_rva='0x14e'),
            lambda r: r['switch_cases'][0]['table_data'].update(dword_hex='48010000' * 4),
            lambda r: r['switch_cases'][0]['projected_walk']['unresolved'].clear(),
        ):
            modified = copy.deepcopy(report)
            mutate(modified)
            with self.assertRaises(ValueError):
                summarize(modified)

    def compressed_switch(self, value, *, image_offset=0, readable=((0x300, 0x350),),
                          jump_target=0x148, alternate_entry=False, unresolved_case=False,
                          with_table_data=False, before_data=None, trap_wrapper=None, stop_site=None):
        image = bytearray(0x400)
        byte_table, jump_table, end = 0x300, 0x320, 0x150
        if before_data is not None or trap_wrapper is not None:
            byte_table, jump_table, end = 0x14a, 0x150, 0x160
            readable = ((0x100, end),)
        block = b'\x8d\x42\xff\x83\xf8\x03\x77\x38\x48\x8d\x15' + struct.pack('<i', -0x10f + image_offset)
        block += b'\x0f\xb6\x84\x02' + struct.pack('<I', byte_table)
        block += b'\x8b\x8c\x82' + struct.pack('<I', jump_table) + b'\x48\x03\xca\xff\xe1'
        image[0x100:0x100+len(block)] = block
        image[0x140] = image[0x144] = image[0x148] = 0xc3
        if unresolved_case:
            image[0x148:0x14a] = b'\xff\xe0'
        if before_data is not None:
            image[0x148:0x14a] = before_data
        image[byte_table:byte_table + 4] = bytes([1, 0, 1, 0])
        struct.pack_into('<II', image, jump_table, 0x144, jump_target)
        if trap_wrapper is not None:
            image[0x13f] = 0xc3
            image[0x140:0x14a] = b'\xe8' + struct.pack('<i', 0x220 - 0x145) + b'\x90' * 5
            struct.pack_into('<II', image, jump_table, 0x13f, 0x140)
            image[0x220:0x220 + len(trap_wrapper)] = trap_wrapper
        entry = 0xf8 if alternate_entry else 0x100
        if alternate_entry:
            image[0xf8:0x100] = b'\x74\x09' + b'\x90' * 6
        image = bytes(image)
        executable = [(entry, end)]
        ranges = {entry: (entry, end)}
        if trap_wrapper is not None:
            wrapper_end = 0x220 + len(trap_wrapper)
            executable.append((0x220, wrapper_end))
            ranges[0x220] = (0x220, wrapper_end)
        families = SimpleNamespace(contiguous=ranges.__getitem__)
        decode = capstone_decoder(image)
        original = inspect_function(image, executable, families, entry, decode)
        stops = [] if stop_site is None else select_stop_calls(image, executable, families, original,
                                                               [(stop_site, 0x220)], decode)
        case = compressed_switch_case(image, executable, readable, families, original, 0x100, value, decode,
                                      with_table_data=with_table_data, stop_calls={int(r['call_rva'], 16) for r in stops})
        if trap_wrapper is not None:
            return original, case, stops
        return original, case

    def test_compressed_switch_preserves_unresolved_original_and_checks_table_or_default(self):
        original, first = self.compressed_switch(1)
        self.assertEqual(original['walk']['unresolved'], [dict(rva='0x121', reason='indirect branch')])
        self.assertEqual((first['normalized_index'], first['index_limit'], first['selected_rva']), (0, 3, '0x148'))
        self.assertEqual(first['lookup'], dict(byte_rva='0x300', byte_value=1, dword_rva='0x324', dword_hex='48010000'))
        self.assertTrue(first['projected_walk']['complete_static_walk'])
        self.assertEqual(first['projected_walk']['body_sha256'], original['walk']['body_sha256'])
        _, last = self.compressed_switch(4)
        self.assertEqual((last['normalized_index'], last['selected_rva']), (3, '0x144'))
        for value, index in ((0, 0xffffffff), (5, 4), (0xffffffff, 0xfffffffe)):
            _, default = self.compressed_switch(value, readable=())
            self.assertEqual((default['normalized_index'], default['selected_rva']), (index, '0x140'))
            self.assertIsNone(default['lookup'])
            self.assertTrue(default['projected_walk']['complete_static_walk'])

    def test_compressed_switch_rejects_bad_bounds_base_and_alternate_entry(self):
        for options, reason in (
            (dict(value=-1), 'unsigned 32-bit value'),
            (dict(value=0x100000000), 'unsigned 32-bit value'),
            (dict(value=1, readable=((0x300, 0x303),)), 'table span leaves readable'),
            (dict(value=1, readable=((0x300, 0x326),)), 'table span leaves readable'),
            (dict(value=1, image_offset=1), 'original image base'),
            (dict(value=1, jump_target=0x300), 'destination leaves'),
            (dict(value=1, alternate_entry=True), 'another decoded incoming edge'),
        ):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, reason):
                self.compressed_switch(**options)
        _, case = self.compressed_switch(1, unresolved_case=True)
        self.assertFalse(case['projected_walk']['complete_static_walk'])
        self.assertEqual(case['projected_walk']['unresolved'], [dict(rva='0x148', reason='indirect branch')])

    def test_compact_switch_summary_checks_projection_against_the_original_body(self):
        from summarize_engine_evidence import summarize

        original, first = self.compressed_switch(1)
        _, default = self.compressed_switch(0)
        value = dict(format='fdkss.engine_direct_calls', version=1, functions=[original], switch_cases=[first, default])
        summary = summarize(value)
        self.assertFalse(summary['rows'][0]['complete_static_walk'])
        self.assertEqual([(r['selected_rva'], r['projected_complete']) for r in summary['source_switch_cases']],
                         [('0x148', True), ('0x140', True)])
        for mutate in (
            lambda r: r['switch_cases'][0].update(normalized_index=1),
            lambda r: r['switch_cases'][0].update(lookup=None),
            lambda r: r['switch_cases'][0]['lookup'].update(dword_hex='44010000'),
            lambda r: r['switch_cases'][1].update(selected_rva='0x148'),
            lambda r: r['switch_cases'][0]['projected_walk'].update(body_sha256='0' * 64),
            lambda r: r['switch_cases'][0]['projected_walk']['edges'].clear(),
        ):
            altered = copy.deepcopy(value)
            mutate(altered)
            with self.assertRaises(ValueError):
                summarize(altered)

    def test_full_switch_table_stops_projected_paths_at_data_and_preserves_original(self):
        scenarios = (
            (b'\x90\x90', dict(rva='0x14a', reason='edge enters selected data')),
            (b'\x90\x48', dict(rva='0x149', reason='undecodable or truncated before selected data', bound_rva='0x14a')),
        )
        for instructions, expected in scenarios:
            with self.subTest(instructions=instructions):
                original, prior = self.compressed_switch(1, before_data=instructions)
                checked_original, case = self.compressed_switch(1, before_data=instructions, with_table_data=True)
                self.assertEqual(checked_original, original)
                self.assertEqual(case['selected_rva'], prior['selected_rva'])
                self.assertEqual(case['projected_walk']['unresolved'], [expected])
                self.assertFalse(case['projected_walk']['complete_static_walk'])
                self.assertEqual(case['table_data'], dict(byte_hex='01000100', dword_cells=[
                    dict(byte_value=0, dword_hex='44010000'), dict(byte_value=1, dword_hex='48010000')]))

    def test_full_switch_table_checks_unselected_cells_even_on_default_path(self):
        readable = ((0x300, 0x304), (0x324, 0x328))
        _, selected = self.compressed_switch(1, readable=readable)
        self.assertEqual(selected['selected_rva'], '0x148')
        for value in (0, 1):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'table span leaves readable'):
                self.compressed_switch(value, readable=readable, with_table_data=True)
        for target in (0x14a, 0x150, 0x300):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, 'target leaves code or overlaps'):
                self.compressed_switch(2, before_data=b'\x90\x90', jump_target=target, with_table_data=True)

    def test_compact_full_switch_table_checks_saved_bytes_and_data_edges(self):
        from summarize_engine_evidence import summarize

        original, first = self.compressed_switch(1, before_data=b'\x90\x90', with_table_data=True)
        _, default = self.compressed_switch(0, before_data=b'\x90\x90', with_table_data=True)
        value = dict(format='fdkss.engine_direct_calls', version=1, functions=[original], switch_cases=[first, default])
        rows = summarize(value)['source_switch_cases']
        self.assertEqual(rows[0]['table_data'], rows[1]['table_data'])
        self.assertEqual(rows[0]['table_data']['remap_bytes'], 4)
        self.assertEqual(rows[0]['table_data']['referenced_dwords'], 2)
        for mutate in (
            lambda r: r['switch_cases'][0]['table_data'].update(byte_hex='01010000'),
            lambda r: r['switch_cases'][0]['table_data']['dword_cells'].pop(),
            lambda r: r['switch_cases'][0]['table_data']['dword_cells'][0].update(dword_hex='45010000'),
            lambda r: r['switch_cases'][0]['projected_walk']['unresolved'][0].update(rva='0x148'),
            lambda r: r['switch_cases'][0]['projected_walk'].update(unresolved=[], complete_static_walk=True),
        ):
            altered = copy.deepcopy(value)
            mutate(altered)
            with self.assertRaises(ValueError):
                summarize(altered)

    def test_switch_stop_call_preserves_ordinary_walk_and_only_removes_call_continuation(self):
        from summarize_engine_evidence import summarize

        options = dict(with_table_data=True, trap_wrapper=b'\xff\x15\x00\x00\x00\x00\xcc')
        original, table_only, _ = self.compressed_switch(1, **options)
        saved_original, case, stops = self.compressed_switch(1, **options, stop_site=0x140)
        _, bypass, _ = self.compressed_switch(2, **options, stop_site=0x140)
        self.assertEqual(saved_original, original)
        self.assertEqual(table_only['projected_walk']['unresolved'], [dict(rva='0x14a', reason='edge enters selected data')])
        self.assertTrue(case['projected_walk']['complete_static_walk'])
        self.assertEqual(case['selected_rva'], table_only['selected_rva'])
        self.assertEqual(case['reached_stop_calls'], ['0x140'])
        self.assertEqual(bypass['reached_stop_calls'], [])
        self.assertNotIn('0x140', {e['source'] for e in case['projected_walk']['edges']})
        value = dict(format='fdkss.engine_direct_calls', version=1, functions=[original],
                     switch_cases=[case, bypass], stop_calls=stops)
        summary = summarize(value)
        self.assertEqual(summary['source_stop_calls'][0]['stop_rva'], '0x226')
        for mutate in (
            lambda r: r['stop_calls'][0].update(stop_rva='0x225'),
            lambda r: r['stop_calls'][0].update(body_sha256='0' * 64),
            lambda r: r['switch_cases'][0].update(reached_stop_calls=[]),
            lambda r: r['switch_cases'][0]['projected_walk']['edges'].append(
                dict(source='0x140', destination='0x145', external=False)),
            lambda r: r.pop('stop_calls'),
        ):
            altered = copy.deepcopy(value)
            mutate(altered)
            with self.assertRaises(ValueError):
                summarize(altered)

    def test_switch_stop_call_rejects_returns_branches_and_inexact_anchors(self):
        for wrapper in (b'\xc3', b'\xeb\x00\xcc', b'\xff\xe0'):
            with self.subTest(wrapper=wrapper), self.assertRaisesRegex(ValueError, 'stop wrapper'):
                self.compressed_switch(1, trap_wrapper=wrapper, stop_site=0x140)
        with self.assertRaisesRegex(ValueError, 'decoded direct call'):
            self.compressed_switch(1, trap_wrapper=b'\x0f\x0b', stop_site=0x141)
        _, case, _ = self.compressed_switch(1, trap_wrapper=b'\x0f\x0b', stop_site=0x140)
        self.assertEqual(case['reached_stop_calls'], ['0x140'])

    def import_pe(self, descriptors=None):
        base = 0x140000000
        if descriptors is None:
            descriptors = [(b'EXAMPLE.dll', [(0x40, b'Signal', None), (0x48, None, 7)])]
        return SimpleNamespace(sections=[SimpleNamespace(VirtualAddress=0x38, Misc_VirtualSize=0x30,
                                                         Characteristics=0x40000000)],
                               OPTIONAL_HEADER=SimpleNamespace(ImageBase=base),
                               DIRECTORY_ENTRY_IMPORT=[
                                   SimpleNamespace(dll=dll, imports=[SimpleNamespace(address=base + rva, name=name,
                                                                                      ordinal=ordinal)
                                                                    for rva, name, ordinal in imports])
                                   for dll, imports in descriptors])

    def import_scan(self, code, targets=(0x40,), descriptors=None, families=None):
        image = code.ljust(128, b'\0')
        return trace_import_calls(image, [(0, len(code))], families or Families(len(code)), targets,
                                  capstone_decoder(image), self.import_pe(descriptors))

    def test_import_jump_entries_keep_real_rel32_anchors_and_unmatched_entries(self):
        for opcode, source_kind in ((b'\xe8', 'direct_call'), (b'\xe9', 'tail_jump')):
            code = bytearray(128)
            code[:6] = opcode + struct.pack('<i', 0x10 - 5) + b'\xc3'
            code[0x10:0x16] = b'\xff\x25' + struct.pack('<i', 0x40 - 0x16)
            code[0x18:0x1f] = b'\x48\xff\x25' + struct.pack('<i', 0x48 - 0x1f)
            image = bytes(code)
            report = trace_import_thunks(image, [(0, 0x20)], Families(6), [0x10, 0x18],
                                         capstone_decoder(image), self.import_pe())
            self.assertEqual([(r['entry_rva'], r['iat_rva'], r['incoming_sites']) for r in report['thunks']],
                             [('0x10', '0x40', 1), ('0x18', '0x48', 0)])
            caller, = report['callers']
            self.assertEqual(caller['sites'][0]['kind'], source_kind)
            self.assertEqual(caller['sites'][0]['target_rva'], '0x10')
            self.assertEqual(report['rejected'], [])
            self.assertFalse(report['runtime_profile_accepted'])

    def test_import_jump_requires_exact_rip_form_slot_and_reachable_anchor(self):
        code = bytearray(128)
        code[:6] = b'\xc3\xe8' + struct.pack('<i', 0x10 - 6)
        code[0x10:0x16] = b'\xff\x25' + struct.pack('<i', 0x40 - 0x16)
        image = bytes(code)
        result = trace_import_thunks(image, [(0, 0x20)], Families(6), [0x10], capstone_decoder(image), self.import_pe())
        self.assertEqual(result['thunks'][0]['incoming_sites'], 0)
        self.assertEqual(result['rejected'][0]['reason'], 'no entry-reachable decoded target edge')
        for jump, reason in ((b'\xff\xe0', 'expected a RIP-relative FF 25'),
                             (b'\x67\xff\x25' + struct.pack('<i', 0x40 - 0x17), 'expected a RIP-relative FF 25'),
                             (b'\xff\x25' + struct.pack('<i', 0x41 - 0x16), 'no normal PE import')):
            image = bytes(code[:0x10]) + jump + bytes(128 - 0x10 - len(jump))
            with self.assertRaisesRegex(ValueError, reason):
                trace_import_thunks(image, [(0, 0x20)], Families(6), [0x10], capstone_decoder(image), self.import_pe())

    def test_import_call_slots_are_named_and_entry_reachable(self):
        def call(at, target):
            return b'\xff\x15' + struct.pack('<i', target - at - 6)
        report = self.import_scan(call(0, 0x40) + call(6, 0x48) + b'\xc3', (0x48, 0x40))
        self.assertEqual(report['imports'], [dict(iat_rva='0x48', dll='EXAMPLE.dll', name=None, ordinal=7),
                                             dict(iat_rva='0x40', dll='EXAMPLE.dll', name='Signal', ordinal=None)])
        caller, = report['callers']
        self.assertTrue(caller['walk']['complete_static_walk'])
        self.assertEqual([(row['rva'], row['iat_rva'], row['kind']) for row in caller['sites']],
                         [('0x0', '0x40', 'import_call'), ('0x6', '0x48', 'import_call')])
        self.assertEqual(report['rejected'], [])
        self.assertFalse(report['runtime_profile_accepted'])

    def test_import_call_skips_unreachable_interior_and_other_indirect_forms(self):
        candidate_at_one = b'\xff\x15' + struct.pack('<i', 0x40 - 7)
        candidate_at_two = b'\xff\x15' + struct.pack('<i', 0x40 - 8)
        for code in (b'\xc3' + candidate_at_one, b'\x66' + candidate_at_one + b'\xc3',
                     b'\x48\xb8' + candidate_at_two + b'\0\0\xc3'):
            with self.subTest(code=code.hex()):
                report = self.import_scan(code)
                self.assertEqual(report['callers'], [])
                rejected, = report['rejected']
                self.assertEqual(rejected['reason'], 'no entry-reachable decoded target edge')
        for code in (b'\xff\x25' + struct.pack('<i', 0x40 - 6), b'\xff\xd0\xc3', b'\xc3\xff\x15\0\0\0'):
            report = self.import_scan(code)
            self.assertEqual((report['callers'], report['rejected']), ([], []))

    def test_import_call_keeps_unwalkable_families_and_refuses_unlisted_slots(self):
        call = b'\xff\x15' + struct.pack('<i', 0x40 - 6)
        report = self.import_scan(call + b'\xff\xe0')
        self.assertEqual(report['callers'], [])
        rejected, = report['rejected']
        self.assertEqual(rejected['reason'], 'incomplete static walk')
        self.assertEqual(rejected['sites'][0]['iat_rva'], '0x40')
        report = self.import_scan(call + b'\xc3', families=Families(failure='noncontiguous family'))
        self.assertEqual(report['rejected'], [dict(rva='0x0', iat_rva='0x40', reason='noncontiguous family')])
        for targets, reason in (((0x41,), 'no normal PE import'), ((0x70,), 'leaves readable mapped sections'),
                                ((0x40, 0x40), 'unique target RVAs')):
            with self.assertRaisesRegex(ValueError, reason):
                self.import_scan(call + b'\xc3', targets)
        duplicates = [(b'A.dll', [(0x40, b'Signal', None)]), (b'B.dll', [(0x40, b'Signal', None)])]
        with self.assertRaisesRegex(ValueError, 'multiple PE imports'):
            self.import_scan(call + b'\xc3', descriptors=duplicates)

    @private_evidence
    def test_original_ys_frame_wake_to_completion_wait_order(self):
        fixtures = json.loads((Path(__file__).parent / 'fixtures/engine_call_originals.json').read_text())['fixtures']
        row = next(row for row in fixtures if row['game'] == 'ysx' and row['begin'] == 0x6a8cf0)
        a, b = row['begin'], row['end']; image = bytearray(b)
        image[a:b] = bytes.fromhex(row['code_hex'])
        instructions = {i['rva']: i for i in row['instructions']}
        class OriginalFamily:
            def contiguous(self, at):
                return a, b
        function = inspect_function(bytes(image), [(a, b)], OriginalFamily(), a, lambda at, end: instructions.get(at))
        result = analyze_barrier(function, 0x6a8f52, 0x6a9209)
        self.assertTrue(result['barrier_on_every_static_path'])
        self.assertFalse(result['runtime_synchronization_verified'])
        self.assertFalse(analyze_barrier(function, 0x6a8f52, a)['barrier_reachable'])

    @private_evidence
    def test_original_frame_wake_to_completion_wait_order(self):
        fixtures = json.loads((Path(__file__).parent / 'fixtures/engine_call_originals.json').read_text())['fixtures']
        row = next(row for row in fixtures if row['game'] == 'ysxpn' and row['begin'] == 0x761520)
        a, b = row['begin'], row['end']
        image = bytearray(b); image[a:b] = bytes.fromhex(row['code_hex'])
        instructions = {i['rva']: i for i in row['instructions']}
        class OriginalFamily:
            def contiguous(self, at):
                return a, b
        function = inspect_function(bytes(image), [(a, b)], OriginalFamily(), a,
                                    lambda at, end: instructions.get(at))
        # Independently traced RIP-import calls: ReleaseSemaphore(Framework+e8)
        # then WaitForSingleObject(Framework+f0), not inferred from API names.
        result = analyze_barrier(function, 0x76176f, 0x761899)
        self.assertTrue(result['barrier_on_every_static_path'])
        self.assertEqual(result['bypass_exit_rvas'], [])
        self.assertFalse(result['runtime_synchronization_verified'])
        self.assertFalse(analyze_barrier(function, 0x76176f, 0x7616cb)['barrier_reachable'])
        with self.assertRaises(ValueError):
            analyze_barrier(function, 0x761770, 0x761899)

    def test_barrier_bypass_cycles_external_exits_and_incomplete_walk(self):
        def function(rows):
            image = bytes(64)
            instructions = {at: dict(size=size, kind=kind, target=target)
                            for at, size, kind, target in rows}
            return inspect_function(image, [(0, 64)], Families(12), 0,
                                    lambda at, end: instructions.get(at))
        bypass = function([(0, 2, 'conditional', 8), (2, 2, 'ordinary', None),
                           (4, 1, 'return', None), (8, 1, 'return', None)])
        result = analyze_barrier(bypass, 0, 4)
        self.assertTrue(result['barrier_reachable'])
        self.assertEqual(result['bypass_exit_rvas'], ['0x8'])
        self.assertFalse(result['barrier_on_every_static_path'])
        cyclic = function([(0, 2, 'conditional', 4), (2, 2, 'jump', 0), (4, 1, 'return', None)])
        result = analyze_barrier(cyclic, 0, 4)
        self.assertTrue(result['all_finite_static_exit_paths_cross_barrier'])
        self.assertTrue(result['avoiding_barrier_cycle_possible'])
        self.assertFalse(result['barrier_on_every_static_path'])
        external = function([(0, 2, 'conditional', 8), (2, 2, 'jump', 60), (8, 1, 'return', None)])
        self.assertEqual(analyze_barrier(external, 0, 8)['bypass_exit_rvas'], ['0x2'])
        incomplete = function([(0, 2, 'jump', None)])
        with self.assertRaises(ValueError):
            analyze_barrier(incomplete, 0, 8)

    @private_evidence
    def test_original_constructor_cleanup_and_scene_routes(self):
        fixtures = json.loads((Path(__file__).parent / 'fixtures/engine_call_originals.json').read_text())['fixtures']
        self.assertEqual({row['game'] for row in fixtures}, {'ysxpn', 'ysx', 'daybreak1', 'daybreak2'})
        for row in fixtures:
            with self.subTest(game=row['game'], begin=hex(row['begin'])):
                body = bytes.fromhex(row['code_hex'])
                self.assertEqual(hashlib.sha256(body).hexdigest(), row['body_sha256'])
                a, b = row['begin'], row['end']
                image = bytearray(max(b, max(row['targets']) + 1))
                image[a:b] = body
                instructions = {}
                for instruction in row['instructions']:
                    at, size = instruction['rva'], instruction['size']
                    self.assertEqual(image[at:at + size].hex(), instruction['code_hex'])
                    instructions[at] = instruction
                class OriginalFamily:
                    def contiguous(self, at):
                        if not a <= at < b:
                            raise ValueError('outside frozen family')
                        return a, b
                sections = [(a, b)] + [(at, at + 1) for at in row['targets'] if not a <= at < b]
                result = trace(bytes(image), sections, OriginalFamily(), row['targets'],
                               lambda at, end: instructions.get(at))
                self.assertEqual(len(result['callers']), 1)
                self.assertEqual(result['rejected'], [])
                self.assertEqual({int(site['target_rva'], 16) for site in result['callers'][0]['sites']}, set(row['targets']))
                inspected = inspect_function(bytes(image), sections, OriginalFamily(), a,
                                             lambda at, end: instructions.get(at))
                self.assertTrue(inspected['walk']['complete_static_walk'])
                self.assertEqual(inspected['code_hex'], row['code_hex'])
                self.assertEqual(inspected['walk']['body_sha256'], row['body_sha256'])

    def scan(self, rows, calls=(0,), opcode=0xe8, families=None):
        image = bytearray(64)
        for at in calls:
            image[at] = opcode
            struct.pack_into('<i', image, at + 1, 60 - at - 5)
        instructions = {at: dict(size=size, kind=kind, target=target)
                        for at, size, kind, target in rows}
        return trace(bytes(image), [(0, 64)], families or Families(), [60],
                     lambda at, end: instructions.get(at))

    def test_decoded_calls_and_tail_edges(self):
        for kind, opcode in [('call', 0xe8), ('jump', 0xe9)]:
            rows = [(0, 5, kind, 60)] + ([(5, 1, 'return', None)] if kind == 'call' else [])
            result = self.scan(rows, opcode=opcode)
            self.assertEqual(len(result['callers']), 1)
            self.assertEqual(result['callers'][0]['sites'][0]['target_rva'], '0x3c')
            self.assertEqual(result['callers'][0]['sites'][0]['kind'], 'direct_call' if kind == 'call' else 'tail_jump')
            self.assertFalse(result['runtime_profile_accepted'])

    def test_skipped_bytes_and_instruction_interiors(self):
        for rows in [[(0, 1, 'return', None)],
                     [(0, 6, 'ordinary', None), (6, 1, 'return', None)],
                     [(0, 2, 'jump', 7), (7, 1, 'return', None)]]:
            result = self.scan(rows, calls=(1,))
            self.assertEqual(result['callers'], [])
            self.assertEqual(result['rejected'][0]['reason'], 'no entry-reachable decoded target edge')

    def test_incomplete_walk_never_accepted_even_with_target(self):
        for rows in [[(0, 5, 'call', 60), (5, 2, 'jump', None)],
                     [(0, 5, 'call', 60), (5, 2, 'conditional', 40), (7, 1, 'return', None)]]:
            result = self.scan(rows)
            self.assertEqual(result['callers'], [])
            self.assertEqual(result['rejected'][0]['reason'], 'incomplete static walk')
            self.assertEqual(len(result['rejected'][0]['sites']), 1)

    def test_family_rejections_and_truncated_section_tail(self):
        for families in [Families(failure='noncontiguous family'), Families(end=4)]:
            result = self.scan([], families=families)
            self.assertEqual(result['callers'], [])
            self.assertEqual(result['rejected'][0]['rva'], '0x0')
        image = b'\0' * 60 + b'\xe8\0\0\0'
        self.assertEqual(trace(image, [(0, 64)], Families(), [60], lambda at, end: None)['rejected'], [])

    def test_unique_bounded_executable_targets(self):
        for sections, targets in [([], [60]), ([(0, 65)], [60]), ([(0, 64)], []),
                                  ([(0, 64)], [60, 60]), ([(0, 64)], [64]),
                                  ([(0, 64)], [True]), ([(0, 64)], list(range(65)))]:
            with self.subTest(sections=sections, targets=targets):
                with self.assertRaises(ValueError):
                    trace(bytes(64), sections, Families(), targets, lambda at, end: None)

    def test_two_targets_share_one_walk(self):
        image = bytearray(64)
        for at, target in [(0, 60), (5, 61)]:
            image[at] = 0xe8
            struct.pack_into('<i', image, at + 1, target - at - 5)
        rows = {0: dict(size=5, kind='call', target=60), 5: dict(size=5, kind='call', target=61),
                10: dict(size=1, kind='return', target=None)}
        seen = []
        def decode(at, end):
            seen.append(at)
            return rows.get(at)
        result = trace(bytes(image), [(0, 64)], Families(), [60, 61], decode)
        self.assertEqual(seen, [0, 5, 10])
        self.assertEqual(len(result['callers'][0]['sites']), 2)

    def test_exact_primary_entry_required_for_inspection(self):
        for entry, families, sections in [(1, Families(), [(0, 64)]),
                                          (0, Families(failure='separated family'), [(0, 64)]),
                                          (0, Families(), [(1, 64)])]:
            with self.assertRaises(ValueError):
                inspect_function(bytes(64), sections, families, entry, lambda at, end: None)
        rows = {0: dict(size=1, kind='return', target=None)}
        result = inspect_function(bytes(64), [(0, 64)], Families(), 0, lambda at, end: rows.get(at))
        self.assertTrue(result['walk']['complete_static_walk'])
        self.assertEqual([r['rva'] for r in result['instructions']], ['0x0'])
        self.assertEqual(len(bytes.fromhex(result['code_hex'])), 16)
        self.assertFalse(result['runtime_profile_accepted'])
        result = inspect_function(bytes(64), [(0, 64)], Families(), 0, lambda at, end: None)
        self.assertFalse(result['walk']['complete_static_walk'])


if __name__ == '__main__':
    unittest.main()
