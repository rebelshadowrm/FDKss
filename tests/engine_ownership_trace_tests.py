from publication_fixtures import private_evidence
import copy
import hashlib
import json
from pathlib import Path
import struct
import sys
import unittest
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from discover_actor_cleanup_callers import capstone_decoder, walk_function
from trace_engine_calls import inspect_function, analyze_barrier
from trace_engine_ownership import analyze_aliases, discover_root_readers
from trace_engine_references import reference, trace_references


def original_function(code):
    image = bytes(0x100) + bytes.fromhex(code)
    class Families:
        def contiguous(self, at):
            return 0x100, len(image)
    return inspect_function(image, [(0x100,len(image))], Families(), 0x100, capstone_decoder(image))


def root_reader_image(slot, forms, *, unregistered=()):
    image = bytearray(slot + 8)
    ranges = {}
    for entry, prefix, immediate, suffix in forms:
        end = entry + len(prefix) + 4 + len(immediate)
        code = prefix + struct.pack('<i', slot - end) + immediate + suffix
        image[entry:entry + len(code)] = code
        if entry not in unregistered:
            ranges[entry] = entry + len(code)

    class Families:
        def contiguous(self, address):
            for entry, end in ranges.items():
                if entry <= address < end:
                    return entry, end
            raise ValueError('Synthetic address is unregistered')

    return bytes(image), [(0x100, slot)], Families()


class OwnershipTests(unittest.TestCase):
    def selected_leaf(self,leaf_code):
        from freeze_engine_evidence import freeze_leaf_sequences

        caller_code='488d8900010000e874000000c3'
        caller = original_function(caller_code)
        image = bytearray(0x200)
        caller_bytes,leaf_bytes = bytes.fromhex(caller_code),bytes.fromhex(leaf_code)
        image[0x100:0x100+len(caller_bytes)] = caller_bytes
        image[0x180:0x180+len(leaf_bytes)] = leaf_bytes
        leaves = freeze_leaf_sequences(bytes(image),[(0x100,len(image))],[(0x100,0x100+len(caller_bytes))],
                                      [dict(function=caller)],[(0x107,0x180)])
        return caller,leaves

    def test_selected_direct_call_leaf_projects_only_its_known_receiver(self):
        caller,leaves = self.selected_leaf('48c7410801000000c3')
        report = analyze_aliases(caller,[(0x110c,4)],0x1000,leaves=leaves)
        self.assertEqual(report['effects'],[])
        call, = report['projected_leaf_calls']
        self.assertEqual((call['call_rva'],call['entry_rva'],call['receiver_candidates']),('0x107','0x180',['0x1100']))
        effect, = call['effects']
        self.assertEqual((effect['address_rvas'],effect['operand_bytes'],effect['immediate_bits']),(['0x1108'],8,'0x1'))
        self.assertTrue(effect['write'])
        self.assertFalse(effect['ambiguous'])
        unknown = analyze_aliases(caller,[(0x110c,4)],leaves=leaves)['projected_leaf_calls'][0]
        self.assertTrue(unknown['receiver_ambiguous'])
        self.assertEqual(unknown['effects'],[])
        self.assertFalse(report['lifetime_verified'])

    def test_selected_leaf_refuses_changed_call_and_unsupported_receiver_effects(self):
        caller,leaves = self.selected_leaf('48c7410801000000c3')
        leaves[0]['anchors'][0]['code_hex']='e873000000'
        with self.assertRaisesRegex(ValueError,'exact selected direct call'):
            analyze_aliases(caller,[(0x110c,4)],0x1000,leaves=leaves)
        for code in ('48c7420801000000c3','4889c348c7410801000000c3','4889c148c7410801000000c3'):
            caller,leaves = self.selected_leaf(code)
            with self.assertRaisesRegex(ValueError,'Projected leaf'):
                analyze_aliases(caller,[(0x110c,4)],0x1000,leaves=leaves)

    def test_explicit_scalar_index_resolves_bounded_offsets_without_inventing_aliases(self):
        body = '4889cf89d64869ee60010000488b842ff0520000c3'
        function = original_function(body)
        offsets = [0x52f0 + index*0x160 for index in (0,1,3)]
        watches = [(offset,8) for offset in offsets]
        baseline = analyze_aliases(function,watches,0)
        self.assertEqual(baseline['effects'],[])
        self.assertIn('indexed access',baseline['unresolved'][0]['reason'])
        selected = analyze_aliases(function,watches,0,scalar_indices={'edx':[3,1,0]})
        self.assertEqual(selected['scalar_index_hypotheses'],{'edx':[0,1,3]})
        self.assertEqual(selected['effects'][0]['address_rvas'],[hex(offset) for offset in offsets])
        self.assertTrue(selected['effects'][0]['ambiguous'])
        self.assertEqual(selected['unresolved'],[])
        self.assertEqual(selected['escapes'],[])
        self.assertFalse(selected['lifetime_verified'])
        self.assertFalse(selected['complete_producer_coverage'])

    def test_scalar_index_keeps_unknown_and_overflow_paths_explicit(self):
        base = '4889cf'
        scaled = '89d64869ee60010000488b842ff0520000c3'
        joined = original_function(base+'85c0740231d2'+scaled)
        checked = analyze_aliases(joined,[(0x52f0,8)],0,scalar_indices={'edx':[0]})
        self.assertEqual(checked['effects'][0]['address_rvas'],['0x52f0'])
        self.assertTrue(checked['effects'][0]['ambiguous'])
        self.assertTrue(checked['unresolved'])
        overflow = analyze_aliases(original_function(base+scaled),[(0x52f0,8)],0,scalar_indices={'edx':[0xffffffff]})
        self.assertEqual(overflow['effects'],[])
        self.assertTrue(any('bound exceeded' in row['reason'] for row in overflow['unresolved']))
        for hypotheses in ({'ecx':[0]}, {'edx':[]}, {'edx':[True]}, {'edx':[0,0]}, {'r8d':[-1]}, {'r9d':[0x100000000]}):
            with self.subTest(hypotheses=hypotheses),self.assertRaises(ValueError):
                analyze_aliases(joined,[(0x52f0,8)],0,scalar_indices=hypotheses)

    def test_low_word_hypothesis_requires_a_real_zero_extending_write(self):
        indexed_read = '488b8411f0520000c3'
        for prefix in ('','89d2','89d267'):
            with self.subTest(prefix=prefix):
                report = analyze_aliases(original_function(prefix+indexed_read),[(0x52f8,8)],0,scalar_indices={'edx':[8]})
                if prefix=='89d2':
                    self.assertEqual(report['effects'][0]['address_rvas'],['0x52f8'])
                else:
                    self.assertEqual(report['effects'],[])
                    self.assertTrue(report['unresolved'])

    def check_original_sites(self, functions, expected):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        for entry, sites in expected.items():
            fn = functions[entry]
            self.assertTrue(fn['walk']['complete_static_walk'])
            code = bytes.fromhex(fn['code_hex'])
            for address, wanted in sites.items():
                ins = next(cs.disasm(code[address-entry:address-entry+15],address,count=1))
                self.assertEqual((ins.mnemonic,ins.op_str),wanted)

    @private_evidence
    def test_proud_nordics_slot8_reads_the_published_holder_and_separate_resource(self):
        directory = Path(__file__).parent/'fixtures'
        route = json.loads((directory/'pn_meshbatch_slot8_route_originals.json').read_bytes())
        setup = json.loads((directory/'pn_meshbatch_render_flow_originals.json').read_bytes())
        self.assertEqual(route['executable_sha256'],setup['executable_sha256'])
        slots = {row['rva']:int.from_bytes(bytes.fromhex(row['code_hex']),'little')-route['preferred_image_base']
                 for row in route['pointer_words']}
        self.assertEqual(slots,{0xb72670:0x7a6c30,0xb70808:0x767ee0,0xb50e40:0x409960})

        functions = {row['entry']:row['function'] for fixture in (route,setup) for row in fixture['fixtures']}
        self.check_original_sites(functions,{
            0x7a83d0:{0x7a8c19:('imul','rsi, rax, 0x160'),0x7a8c26:('mov','edx, 0x40'),
                      0x7a8c31:('call','qword ptr [rax + 0x70]'),
                      0x7a8c34:('mov','qword ptr [rsi + rbx + 0x5328], rax')},
            0x7a6c30:{0x7a6c6e:('mov','rcx, qword ptr [rcx + 0x30]'),0x7a6c72:('call','0x7ad490')},
            0x7ad490:{0x7ad61c:('cmp','edx, 1'),0x7ad626:('mov','rcx, rbx'),0x7ad629:('call','0x7ae7d0')},
            0x7ae7d0:{0x7ae7f0:('imul','rbp, rsi, 0x160'),0x7ae7f7:('mov','rdi, rcx'),
                      0x7ae8d6:('mov','r8, qword ptr [rdi + rbp + 0x5328]'),
                      0x7ae8e7:('mov','rcx, qword ptr [rdi + rbp + 0x52f0]'),
                      0x7ae92e:('call','qword ptr [rax + 0x40]')},
            0x409960:{0x409ad8:('mov','rcx, qword ptr [rbx + 0x120]'),0x409ae4:('call','0x7a8ee0'),
                      0x409af5:('call','0x38f740'),0x409afa:('mov','qword ptr [rbx + 0x120], r12')},
            0x40a250:{0x40a44d:('mov','rcx, qword ptr [r15 + 0x120]'),0x40a459:('call','0x7a8ee0')},
        })
        self.assertEqual(0x52d8+0x18,0x52f0)
        self.assertFalse(route['runtime_profile_accepted'])

    @private_evidence
    def test_proud_nordics_render_flow_setter_writes_adjacent_fields_and_reads_count(self):
        directory = Path(__file__).parent / 'fixtures'
        route = json.loads((directory / 'pn_meshbatch_slot8_route_originals.json').read_bytes())
        setter = json.loads((directory / 'pn_render_flow_context_base_writer_originals.json').read_bytes())
        self.assertEqual(setter['executable_sha256'], route['executable_sha256'])
        functions = {row['entry']: row['function'] for fixture in (route, setter) for row in fixture['fixtures']}
        self.check_original_sites(functions, {
            0x40a250: {
                0x40a432: ('mov', 'edx, dword ptr [rbx + 0x5dc]'),
                0x40a438: ('mov', 'rcx, qword ptr [rsi + 0x30]'),
                0x40a43c: ('call', '0x7a94f0'),
            },
            0x7a94f0: {
                0x7a951f: ('mov', 'dword ptr [rcx + 0x5120], edx'),
                0x7a9525: ('mov', 'dword ptr [rcx + 0x5124], edx'),
                0x7a952d: ('shr', 'eax, 2'),
                0x7a9530: ('mov', 'dword ptr [rcx + 0x512c], eax'),
                0x7a9552: ('imul', 'rcx, rax, 0x1c'),
                0x7a9556: ('mov', 'dword ptr [rcx + rbx + 0x5154], r8d'),
            },
        })
        watches = [(offset, 4) for offset in (0x5120, 0x5124, 0x5128, 0x512c)]
        report = analyze_aliases(functions[0x7a94f0], watches, 0)
        writes = {row['rva']: row['address_rvas'] for row in report['effects'] if row['write']}
        self.assertEqual(writes, {'0x7a951f': ['0x5120'], '0x7a9525': ['0x5124'], '0x7a9530': ['0x512c']})
        count_reads = [row['rva'] for row in report['effects'] if row['read'] and row['address_rvas'] == ['0x5128']]
        self.assertEqual(count_reads, ['0x7a953a', '0x7a9560', '0x7a95e1', '0x7a9604', '0x7a96e5'])
        self.assertFalse(report['complete_producer_coverage'])
        self.assertFalse(report['lifetime_verified'])

    @private_evidence
    def test_kyoto_lookpoint_virtual_paths_write_and_consume_actor_flag_bits(self):
        directory = Path(__file__).parent / 'fixtures'
        metadata = json.loads((directory / 'scene_actor_metadata_originals.json').read_bytes())
        base = next(profile for profile in metadata['profiles'] if profile['game'] == 'kyoto')
        lookpoint = json.loads((directory / 'kyoto_lookpoint_flags_originals.json').read_bytes())
        self.assertEqual(lookpoint['executable_sha256'], base['sha256'])
        table = {row['rva']: int.from_bytes(bytes.fromhex(row['code_hex']), 'little') - lookpoint['preferred_image_base']
                 for row in lookpoint['pointer_words']}
        self.assertEqual(table, {0xa1ac50: 0x1a21f0, 0xa1acb0: 0x1a2410, 0xa1ace0: 0x1a27b0, 0xa39de0: 0x4d0670})
        functions = {row['entry']: row['function'] for fixture in (base, lookpoint) for row in fixture['fixtures']}
        self.check_original_sites(functions, {
            0x4d04d0: {
                0x4d04da: ('lea', 'rax, [rip + 0x56986f]'),
                0x4d04e4: ('mov', 'qword ptr [rcx], rax'),
                0x4d053c: ('mov', 'dword ptr [rbx + 0x190], 7'),
            },
            0x1a21f0: {
                0x1a2204: ('lea', 'rax, [rip + 0x878a45]'),
                0x1a220b: ('mov', 'qword ptr [rcx], rax'),
            },
            0x1a2410: {
                0x1a2437: ('mov', 'rbx, rcx'),
                0x1a2732: ('test', 'byte ptr [rbx + 0x1f0], 4'),
                0x1a2739: ('jne', '0x1a275e'),
                0x1a273b: ('test', 'byte ptr [rbx + 0x1f4], 1'),
                0x1a2742: ('jne', '0x1a275e'),
                0x1a2744: ('mov', 'edx, dword ptr [rbx + 0x190]'),
                0x1a274a: ('lock and', 'dword ptr [rbx + 0x190], 0xfffffff7'),
                0x1a2752: ('mov', 'rax, qword ptr [rbx]'),
                0x1a2755: ('mov', 'r8d, dword ptr [rbx + 0x190]'),
                0x1a275c: ('jmp', '0x1a2776'),
                0x1a275e: ('mov', 'edx, dword ptr [rbx + 0x190]'),
                0x1a2764: ('lock or', 'dword ptr [rbx + 0x190], 8'),
                0x1a276c: ('mov', 'rax, qword ptr [rbx]'),
                0x1a276f: ('mov', 'r8d, dword ptr [rbx + 0x190]'),
                0x1a2776: ('mov', 'rcx, rbx'),
                0x1a2779: ('call', 'qword ptr [rax + 0x90]'),
            },
            0x1a27b0: {
                0x1a27b6: ('mov', 'rbx, rcx'),
                0x1a27b9: ('call', '0x4d0670'),
                0x1a27be: ('cmp', 'byte ptr [rbx + 0x18c], 0'),
                0x1a27c5: ('jne', '0x1a2808'),
                0x1a27c7: ('mov', 'eax, dword ptr [rbx + 0x190]'),
                0x1a27cd: ('test', 'al, 1'),
                0x1a27cf: ('je', '0x1a2808'),
                0x1a27d1: ('mov', 'eax, dword ptr [rbx + 0x190]'),
                0x1a27d7: ('test', 'al, 8'),
                0x1a27d9: ('jne', '0x1a2808'),
                0x1a27db: ('test', 'byte ptr [rbx + 0x1f0], 4'),
                0x1a27e2: ('jne', '0x1a2808'),
                0x1a27f2: ('cmp', 'qword ptr [rcx + 0x180], rbx'),
                0x1a27f9: ('je', '0x1a2832'),
                0x1a27fb: ('mov', 'rcx, rbx'),
                0x1a2803: ('jmp', '0x1a2950'),
            },
        })
        setter = analyze_aliases(functions[0x1a2410], [(0x190, 4)], 0)
        self.assertEqual([(row['rva'], row['operand_bytes']) for row in setter['effects'] if row['write']],
                         [('0x1a274a', 4), ('0x1a2764', 4)])
        consumer = analyze_aliases(functions[0x1a27b0], [(0x190, 4)], 0)
        self.assertEqual([row['rva'] for row in consumer['effects'] if row['read']], ['0x1a27c7', '0x1a27d1'])
        self.assertFalse(consumer['lifetime_verified'])

    @private_evidence
    def test_kyoto_lightprobe_slot7_uses_its_actor_flag_for_the_pointer_replacement_path(self):
        directory = Path(__file__).parent / 'fixtures'
        metadata = json.loads((directory / 'scene_actor_metadata_originals.json').read_bytes())
        base = next(profile for profile in metadata['profiles'] if profile['game'] == 'kyoto')
        lightprobe = json.loads((directory / 'kyoto_lightprobe_slot7_originals.json').read_bytes())
        self.assertEqual(lightprobe['executable_sha256'], base['sha256'])
        pointer, = lightprobe['pointer_words']
        self.assertEqual(pointer['rva'], 0xa1ab50 + 7 * 8)
        self.assertEqual(int.from_bytes(bytes.fromhex(pointer['code_hex']), 'little'),
                         lightprobe['preferred_image_base'] + 0x1a16d0)
        functions = {row['entry']: row['function'] for row in lightprobe['fixtures']}
        self.check_original_sites(functions, {0x1a16d0: {
            0x1a16e8: ('mov', 'rbx, rcx'),
            0x1a16eb: ('call', '0x4d0f50'),
            0x1a16f0: ('mov', 'rdx, qword ptr [rbx + 0x330]'),
            0x1a16fa: ('je', '0x1a1713'),
            0x1a1703: ('call', '0x4fe660'),
            0x1a1708: ('mov', 'qword ptr [rbx + 0x330], 0'),
            0x1a1713: ('mov', 'eax, dword ptr [rbx + 0x190]'),
            0x1a1719: ('test', 'al, 2'),
            0x1a171b: ('je', '0x1a17b0'),
            0x1a1775: ('mov', 'rcx, rbx'),
            0x1a1778: ('call', '0x1a1c00'),
            0x1a177d: ('test', 'al, al'),
            0x1a177f: ('je', '0x1a179f'),
            0x1a1793: ('call', '0x4a640'),
            0x1a1798: ('mov', 'qword ptr [rbx + 0x330], rax'),
            0x1a17aa: ('call', '0x1a1a10'),
        }})
        effects = analyze_aliases(functions[0x1a16d0], [(0x190, 4), (0x330, 8)], 0)
        self.assertEqual([(row['rva'], row['address_rvas'], row['operand_bytes'], row['write'])
                          for row in effects['effects']], [
            ('0x1a16f0', ['0x330'], 8, False), ('0x1a1708', ['0x330'], 8, True),
            ('0x1a1713', ['0x190'], 4, False), ('0x1a1798', ['0x330'], 8, True),
        ])
        self.assertFalse(effects['lifetime_verified'])

    @private_evidence
    def test_kyoto_lightprobe_selected_resource_cache_links_and_clear_paths(self):
        directory = Path(__file__).parent / 'fixtures'
        slot = json.loads((directory / 'kyoto_lightprobe_slot7_originals.json').read_bytes())
        cache = json.loads((directory / 'kyoto_lightprobe_resourcecache_originals.json').read_bytes())
        self.assertEqual(cache['executable_sha256'], slot['executable_sha256'])
        words = {row['rva']: int.from_bytes(bytes.fromhex(row['code_hex']), 'little') - cache['preferred_image_base']
                 for row in cache['pointer_words']}
        self.assertEqual(words, {0xa1ab50: 0x1a0570, 0xa3c570: 0x4fc4f0})
        functions = {row['entry']: row['function'] for fixture in (slot, cache) for row in fixture['fixtures']}
        self.check_original_sites(functions, {
            0x4e9a00: {
                0x4ea270: ('mov', 'edx, 0x2488'),
                0x4ea2a8: ('lea', 'rax, [rip + 0x5522c1]'),
                0x4ea2af: ('mov', 'qword ptr [rbx], rax'),
                0x4ea367: ('mov', 'qword ptr [rip + 0x683a32], rbx'),
            },
            0x4ea830: {
                0x4ea847: ('xor', 'edi, edi'),
                0x4ea96b: ('mov', 'rcx, qword ptr [rip + 0x68342e]'),
                0x4ea97a: ('mov', 'edx, 1'),
                0x4ea97f: ('call', 'qword ptr [rax]'),
                0x4ea981: ('mov', 'qword ptr [rip + 0x683418], rdi'),
            },
            0x1a0570: {
                0x1a0589: ('mov', 'rdx, qword ptr [rcx + 0x330]'),
                0x1a0595: ('mov', 'rcx, qword ptr [rip + 0x9cd804]'),
                0x1a059c: ('call', '0x4fe660'),
                0x1a05a1: ('mov', 'qword ptr [rbx + 0x330], 0'),
            },
            0x1a16d0: {
                0x1a16fc: ('mov', 'rcx, qword ptr [rip + 0x9cc69d]'),
                0x1a1781: ('xor', 'r9d, r9d'),
                0x1a1784: ('xor', 'r8d, r8d'),
                0x1a1787: ('lea', 'rdx, [rsp + 0x20]'),
                0x1a178c: ('mov', 'rcx, qword ptr [rip + 0x9cc60d]'),
            },
            0x4a640: {
                0x4a6ca: ('lea', 'rdi, [rbx + 0x2428]'),
                0x4a6f9: ('mov', 'r8d, 0xb224cb11'),
                0x4a705: ('call', '0x4fd8d0'),
            },
            0x4fd8d0: {
                0x4fd9bc: ('call', '0x4fd440'),
                0x4fd9c1: ('mov', 'r14, rax'),
                0x4fda27: ('lock inc', 'dword ptr [r14 + 0x58]'),
                0x4fdab3: ('mov', 'r14, qword ptr [r14 + 0x50]'),
                0x4fdc8b: ('call', 'qword ptr [rax + 0x10]'),
                0x4fdc8e: ('mov', 'r14, rax'),
                0x4fdce8: ('mov', 'qword ptr [rsp + 0x28], r14'),
                0x4fdcfd: ('call', '0x4fd040'),
            },
            0x4fd040: {
                0x4fd050: ('mov', 'rbp, qword ptr [rsp + 0xb8]'),
                0x4fd0f2: ('mov', 'eax, 1'),
                0x4fd0fb: ('mov', 'dword ptr [rbx + 0x48], esi'),
                0x4fd105: ('mov', 'qword ptr [rbx + 0x50], rbp'),
                0x4fd10c: ('xchg', 'dword ptr [rbx + 0x58], eax'),
                0x4fd117: ('mov', 'qword ptr [rbp + 8], rbx'),
            },
            0x4fe660: {
                0x4fe676: ('mov', 'rdi, rdx'),
                0x4fe6d7: ('lea', 'rbx, [r15 + 0x2428]'),
                0x4fe71c: ('mov', 'rbp, qword ptr [rdi + 8]'),
                0x4fe766: ('lock dec', 'dword ptr [rbp + 0x58]'),
                0x4fe76d: ('jne', '0x4fe8a5'),
                0x4fe852: ('cmp', 'dword ptr [rbp + 0x48], 0xb224cb11'),
                0x4fe85b: ('mov', 'rdx, qword ptr [rbp + 0x50]'),
                0x4fe861: ('mov', 'qword ptr [rdx + 8], rax'),
                0x4fe865: ('mov', 'qword ptr [rbp + 0x50], rax'),
            },
        })
        global_references = {at + 7 + displacement for at, displacement in (
            (0x4ea367, 0x683a32), (0x4ea96b, 0x68342e), (0x4ea981, 0x683418),
            (0x1a0595, 0x9cd804), (0x1a16fc, 0x9cc69d), (0x1a178c, 0x9cc60d),
        )}
        self.assertEqual(global_references, {0xb6dda0})
        self.assertEqual(0x4ea2a8 + 7 + 0x5522c1, 0xa3c570)
        self.assertFalse(cache['runtime_profile_accepted'])

    @private_evidence
    def test_kyoto_resourcecache_dds_registration_and_renderer_call(self):
        directory = Path(__file__).parent / 'fixtures'
        cached = json.loads((directory / 'kyoto_lightprobe_resourcecache_originals.json').read_bytes())
        factory = json.loads((directory / 'kyoto_resourcecache_dds_originals.json').read_bytes())
        self.assertEqual(factory['executable_sha256'], cached['executable_sha256'])
        words = {row['rva']: int.from_bytes(bytes.fromhex(row['code_hex']), 'little') - factory['preferred_image_base']
                 for row in factory['pointer_words']}
        self.assertEqual(words, {0xa3c528 + 2 * 8: 0x13afc0, 0xa3f108 + 9 * 8: 0x5748b0})
        functions = {row['entry']: row['function'] for row in factory['fixtures']}
        self.check_original_sites(functions, {
            0x4f7600: {
                0x4f774d: ('mov', 'rcx, qword ptr [rip + 0x67664c]'),
                0x4f7754: ('call', '0x4fc580'),
            },
            0x4fc580: {
                0x4fc59a: ('mov', 'rbx, rcx'),
                0x4fc59d: ('lea', 'rdi, [rip + 0x53ff84]'),
                0x4fc7b0: ('mov', 'qword ptr [rbp + 0x70], rdi'),
                0x4fc7b4: ('lea', 'rax, [rip + 0x1b25]'),
                0x4fc7bb: ('mov', 'qword ptr [rbp + 0x78], rax'),
                0x4fc7eb: ('mov', 'qword ptr [rbp + 0x88], rbx'),
                0x4fc7fd: ('lea', 'r8, [rbp + 0x70]'),
                0x4fc801: ('mov', 'edx, 0xb224cb11'),
                0x4fc806: ('mov', 'rcx, rbx'),
                0x4fc809: ('call', '0x4fcf00'),
            },
            0x4fcf00: {
                0x4fcf13: ('mov', 'rax, qword ptr [rcx + 0x2418]'),
                0x4fcf34: ('add', 'rax, 0x48'),
                0x4fcf6f: ('call', 'qword ptr [rax]'),
                0x4fcf95: ('mov', 'dword ptr [rax + rcx*8], edx'),
                0x4fcfbd: ('call', 'qword ptr [rax]'),
                0x4fcfbf: ('mov', 'qword ptr [rdi + 0x38], rax'),
            },
            0x4fe2e0: {
                0x4fe379: ('mov', 'r9d, 0xb224cb11'),
                0x4fe387: ('call', '0x4fd4f0'),
                0x4fe38c: ('mov', 'rcx, qword ptr [rip + 0x66f9f5]'),
                0x4fe3a5: ('mov', 'rdx, rdi'),
                0x4fe3a8: ('call', 'qword ptr [rax + 0x48]'),
            },
            0x4fd4f0: {
                0x4fd556: ('cmp', 'r9d, 0xb224cb11'),
                0x4fd55d: ('jne', '0x4fd663'),
                0x4fd5bb: ('lea', 'r8, [rip + 0x53ebfe]'),
                0x4fd5d4: ('lea', 'r8, [rip + 0x53eba5]'),
                0x4fd5fe: ('lea', 'r8, [rip + 0x53eb8b]'),
            },
            0x4eb070: {
                0x4eb0d3: ('lea', 'rax, [rip + 0x55402e]'),
                0x4eb0da: ('mov', 'qword ptr [rbx], rax'),
                0x4eb22f: ('mov', 'qword ptr [rip + 0x682b52], rbx'),
            },
        })
        self.assertEqual(0x4f774d + 7 + 0x67664c, 0xb6dda0)
        self.assertEqual(0x4fc59d + 7 + 0x53ff84, 0xa3c528)
        self.assertEqual(0x4fc7b4 + 7 + 0x1b25, 0x4fe2e0)
        self.assertEqual(0x4fe38c + 7 + 0x66f9f5, 0x4eb22f + 7 + 0x682b52)
        self.assertEqual(0x4eb0d3 + 7 + 0x55402e, 0xa3f108)
        self.assertFalse(factory['runtime_profile_accepted'])

    @private_evidence
    def test_kyoto_texture_retirement_queue_preserves_subobject_and_separate_lanes(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64

        directory = Path(__file__).parent / 'fixtures'
        cached = json.loads((directory / 'kyoto_lightprobe_resourcecache_originals.json').read_bytes())
        retirement = json.loads((directory / 'kyoto_texture_retirement_originals.json').read_bytes())
        self.assertEqual(retirement['executable_sha256'], cached['executable_sha256'])
        pointers = {row['rva']: int.from_bytes(bytes.fromhex(row['code_hex']), 'little') - retirement['preferred_image_base']
                    for row in retirement['pointer_words']}
        self.assertEqual(pointers, {0xa3f2a0: 0x4fa4a0, 0xa3f398: 0x57aca0, 0xa3f3a8: 0x571300})
        thunk, = retirement['tail_thunks']
        self.assertEqual((thunk['entry'], thunk['tail_target_rva']), (0x57aca0, 0x571300))
        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        self.assertEqual([(ins.mnemonic, ins.op_str) for ins in decoder.disasm(bytes.fromhex(thunk['code_hex']), thunk['entry'])],
                         [('sub', 'rcx, 0x10'), ('jmp', '0x571300')])
        functions = {row['entry']: row['function'] for fixture in (cached, retirement) for row in fixture['fixtures']}
        self.check_original_sites(functions, {
            0x4fe660: {
                0x4fe86e: ('add', 'rdx, 0x10'),
                0x4fe872: ('mov', 'rcx, qword ptr [rip + 0x66f50f]'),
                0x4fe879: ('call', '0x4fa0a0'),
            },
            0x4f8820: {
                0x4f8841: ('xor', 'esi, esi'),
                0x4f885b: ('lea', 'rbx, [rcx + 0x38]'),
                0x4f8877: ('mov', 'edx, 0x18'),
                0x4f887c: ('mov', 'r8d, 3'),
                0x4f888a: ('mov', 'dword ptr [rbx + 0x48], esi'),
                0x4f88dd: ('mov', 'dword ptr [rbx + 0x80], 0x102'),
            },
            0x4fa0a0: {
                0x4fa0e9: ('cmp', 'byte ptr [rdi + 0x84], bl'),
                0x4fa0f1: ('call', 'qword ptr [rip + 0x2dbf81]'),
                0x4fa0f7: ('cmp', 'eax, dword ptr [rdi + 0x88]'),
                0x4fa10b: ('jne', '0x4fa150'),
                0x4fa10d: ('lea', 'rbx, [rdi + 0x108]'),
                0x4fa132: ('call', '0x4fa1b0'),
                0x4fa13c: ('mov', 'dword ptr [rax + 8], 1'),
                0x4fa143: ('mov', 'qword ptr [rax], rsi'),
                0x4fa150: ('mov', 'qword ptr [rsp + 0x28], 1'),
                0x4fa161: ('mov', 'r8b, 1'),
                0x4fa16c: ('call', 'qword ptr [rax + 0x198]'),
            },
            0x4fa1b0: {
                0x4fa1ba: ('mov', 'r8d, dword ptr [rcx + 0x80]'),
                0x4fa1c1: ('mov', 'eax, 0xaaaaaaab'),
                0x4fa1c6: ('mov', 'edi, dword ptr [rcx + 0x90]'),
                0x4fa1d7: ('sub', 'r8d, eax'),
                0x4fa227: ('mov', 'dword ptr [rax + rcx*8 + 0xc], edi'),
                0x4fa22b: ('inc', 'qword ptr [rbx + 0x40]'),
            },
            0x4fa330: {
                0x4fa339: ('movsxd', 'rax, dword ptr [rcx + 0x80]'),
                0x4fa384: ('movzx', 'r8d, r12b'),
                0x4fa394: ('call', 'qword ptr [rax + 0x198]'),
                0x4fa39c: ('je', '0x4fa3ff'),
                0x4fa3f3: ('dec', 'qword ptr [rdi + 0x40]'),
                0x4fa3ff: ('xor', 'bpl, bpl'),
                0x4fa484: ('mov', 'dword ptr [r15 + 0x80], r8d'),
            },
            0x4fa4a0: {
                0x4fa4a6: ('mov', 'eax, dword ptr [rcx + 0x90]'),
                0x4fa4af: ('cmp', 'dword ptr [rdx + 0xc], eax'),
                0x4fa4b4: ('test', 'r8b, r8b'),
                0x4fa4b9: ('xor', 'al, al'),
                0x4fa4d8: ('cmp', 'eax, 1'),
                0x4fa4dd: ('mov', 'rcx, qword ptr [rdx]'),
                0x4fa4e8: ('mov', 'edx, 1'),
                0x4fa4ed: ('call', 'qword ptr [rax]'),
                0x4fa4ef: ('mov', 'qword ptr [rbx], 0'),
            },
            0x4f9900: {0x4f9970: ('mov', 'dl, 1'), 0x4f9975: ('call', '0x4fa330')},
            0x4fa250: {0x4fa2c8: ('xor', 'edx, edx'), 0x4fa2cd: ('call', '0x4fa330')},
        })
        self.assertEqual(retirement['imports'][hex(0x4fa0f1 + 6 + 0x2dbf81)], 'GetCurrentThreadId')
        self.assertEqual(0x4fe872 + 7 + 0x66f50f, 0xb6dd88)
        init = analyze_aliases(functions[0x4f8820], [(0x80, 4), (0xb8, 4)], 0)
        self.assertEqual([(row['rva'], row['address_rvas']) for row in init['effects'] if row['write']],
                         [('0x4f888a', ['0x80']), ('0x4f88dd', ['0xb8'])])
        self.assertFalse(init['lifetime_verified'])

    @private_evidence
    def test_kyoto_present_branches_join_cpu_generation_and_event_path(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64

        directory = Path(__file__).parent / 'fixtures'
        renderer = json.loads((directory / 'kyoto_renderdevice_event_originals.json').read_bytes())
        retirement = json.loads((directory / 'kyoto_texture_retirement_originals.json').read_bytes())
        self.assertEqual(renderer['executable_sha256'], retirement['executable_sha256'])
        words = {row['rva']: bytes.fromhex(row['code_hex']) for row in renderer['pointer_words']}
        for word, entry in ((0xa3f110, 0x572d10), (0xa3f1e8, 0x577d10)):
            self.assertEqual(int.from_bytes(words[word], 'little') - renderer['preferred_image_base'], entry)
        factory_guid = words[0xa3f0d0] + words[0xa3f0d8]
        self.assertEqual(UUID(bytes_le=factory_guid), UUID('770aae78-f26f-4dba-a829-253c83d1b387'))
        self.assertEqual(words[0xa07ec8][0], 0)
        self.assertEqual(0x572d55 + 7 + 0x4cc374, 0xa3f0d0)
        self.assertEqual(0x4f9476 + 7 + 0x50ea4b, 0xa07ec8)
        self.assertEqual(0x4f9491 + 7 + 0x50ea30, 0xa07ec8)

        functions = {row['entry']: row['function'] for fixture in (renderer, retirement) for row in fixture['fixtures']}
        self.check_original_sites(functions, {
            0x572d10: {
                0x572d44: ('mov', 'rdi, rcx'),
                0x572d4e: ('lea', 'rdx, [rcx + 0x3c8]'),
                0x572d55: ('lea', 'rcx, [rip + 0x4cc374]'),
                0x572d5c: ('call', 'qword ptr [rip + 0x263986]'),
                0x572f9e: ('mov', 'rcx, qword ptr [rdi + 0x3c8]'),
                0x572fa8: ('lea', 'r9, [rdi + 0x3f8]'),
                0x572fb2: ('mov', 'rdx, qword ptr [rdi + 0x3d0]'),
                0x572fb9: ('call', 'qword ptr [rax + 0x50]'),
                0x572fbc: ('test', 'eax, eax'),
                0x572fbe: ('jns', '0x57300f'),
                0x573016: ('mov', 'rcx, qword ptr [rdi + 0x3f8]'),
            },
            0x573630: {
                0x573653: ('mov', 'rbx, rcx'),
                0x57366e: ('xor', 'ebp, ebp'),
                0x573821: ('mov', 'rcx, qword ptr [rbx + 0x3f8]'),
                0x573828: ('test', 'rcx, rcx'),
                0x573830: ('call', 'qword ptr [rax + 0x10]'),
                0x573833: ('mov', 'qword ptr [rbx + 0x3f8], rbp'),
            },
            0x577d10: {
                0x577d16: ('mov', 'rbx, rcx'),
                0x577d19: ('mov', 'rcx, qword ptr [rcx + 0x3f8]'),
                0x577d2d: ('call', 'qword ptr [rax + 0x40]'),
                0x577d4a: ('call', 'qword ptr [r9 + 0x40]'),
                0x577d4e: ('mov', 'eax, 1'),
                0x577d53: ('xchg', 'byte ptr [rbx + 0x94], al'),
                0x577d59: ('lock inc', 'dword ptr [rbx + 0x90]'),
                0x577d60: ('mov', 'rcx, qword ptr [rbx + 0xa8]'),
                0x577d67: ('call', 'qword ptr [rip + 0x25e373]'),
                0x577d6d: ('xor', 'eax, eax'),
            },
            0x4f8c60: {
                0x4f8c7f: ('call', '0x7bbec0'),
                0x4f8c98: ('mov', 'r14, rcx'),
                0x4f9476: ('lea', 'r9, [rip + 0x50ea4b]'),
                0x4f947d: ('xor', 'r8d, r8d'),
                0x4f9480: ('xor', 'edx, edx'),
                0x4f9482: ('xor', 'ecx, ecx'),
                0x4f9484: ('call', 'qword ptr [rip + 0x2dcc4e]'),
                0x4f948a: ('mov', 'qword ptr [r14 + 0xa8], rax'),
                0x4f9491: ('lea', 'r9, [rip + 0x50ea30]'),
                0x4f9498: ('xor', 'r8d, r8d'),
                0x4f949b: ('xor', 'edx, edx'),
                0x4f949d: ('xor', 'ecx, ecx'),
                0x4f949f: ('call', 'qword ptr [rip + 0x2dcc33]'),
                0x4f94a5: ('mov', 'qword ptr [r14 + 0xb0], rax'),
            },
            0x4fa250: {
                0x4fa25a: ('mov', 'rdi, rcx'),
                0x4fa282: ('mov', 'edx, 0xffffffff'),
                0x4fa287: ('mov', 'rcx, qword ptr [rdi + 0xa8]'),
                0x4fa28e: ('call', 'qword ptr [rip + 0x2dbe5c]'),
                0x4fa2aa: ('movzx', 'eax, byte ptr [rdi + 0x94]'),
                0x4fa2b5: ('movzx', 'eax, byte ptr [rdi + 0x95]'),
                0x4fa2c2: ('xchg', 'byte ptr [rdi + 0x94], al'),
                0x4fa2c8: ('xor', 'edx, edx'),
                0x4fa2cd: ('call', '0x4fa330'),
                0x4fa2dd: ('mov', 'rcx, qword ptr [rdi + 0xb0]'),
                0x4fa2e4: ('call', 'qword ptr [rip + 0x2dbdf6]'),
            },
        })
        for fixture, site, displacement, name in (
            (renderer, 0x572d5c, 0x263986, 'CreateDXGIFactory1'),
            (renderer, 0x4f9484, 0x2dcc4e, 'CreateEventA'),
            (renderer, 0x4f949f, 0x2dcc33, 'CreateEventA'),
            (renderer, 0x577d67, 0x25e373, 'SetEvent'),
            (retirement, 0x4fa28e, 0x2dbe5c, 'WaitForSingleObject'),
            (retirement, 0x4fa2e4, 0x2dbdf6, 'SetEvent'),
        ):
            self.assertEqual(fixture['imports'][hex(site + 6 + displacement)], name)
        for before, after in ((0x577d2d, 0x577d53), (0x577d4a, 0x577d53),
                              (0x577d53, 0x577d59), (0x577d59, 0x577d67)):
            barrier = analyze_barrier(functions[0x577d10], before, after)
            self.assertTrue(barrier['barrier_on_every_static_path'])
            self.assertFalse(barrier['runtime_synchronization_verified'])

        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.detail = True
        probe = functions[0x7bbec0]
        self.assertTrue(probe['walk']['complete_static_walk'])
        for row in probe['instructions']:
            ins, = decoder.disasm(bytes.fromhex(row['code_hex']), int(row['rva'], 16))
            self.assertNotEqual(row['kind'], 'call')
            self.assertFalse({'rcx', 'ecx', 'cx', 'cl', 'ch'} & {ins.reg_name(reg) for reg in ins.regs_access()[1]})
        init = functions[0x4f8c60]
        self.assertTrue(analyze_barrier(init, 0x4f8c60, 0x4f8c98)['barrier_on_every_static_path'])
        for store in (0x4f948a, 0x4f94a5):
            self.assertTrue(analyze_barrier(init, store, 0x4f94ac)['barrier_on_every_static_path'])
            self.assertFalse(analyze_barrier(init, 0x4f9694, store)['barrier_reachable'])
        r14_writes = []
        for row in init['instructions']:
            ins, = decoder.disasm(bytes.fromhex(row['code_hex']), int(row['rva'], 16))
            if any(ins.reg_name(reg).startswith('r14') for reg in ins.regs_access()[1]):
                r14_writes.append(ins.address)
        self.assertEqual(r14_writes, [0x4f8c98, 0x4f9694])

    @private_evidence
    def test_kyoto_renderer_worker_publication_preserves_callback_and_receiver(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64

        directory = Path(__file__).parent / 'fixtures'
        renderer = json.loads((directory / 'kyoto_renderdevice_event_originals.json').read_bytes())
        worker = json.loads((directory / 'kyoto_renderer_worker_originals.json').read_bytes())
        self.assertEqual(renderer['executable_sha256'], worker['executable_sha256'])
        functions = {row['entry']: row['function'] for fixture in (renderer, worker) for row in fixture['fixtures']}
        self.check_original_sites(functions, {
            0x4f8c60: {
                0x4f95e3: ('lea', 'rax, [rip + 0x5427e6]'),
                0x4f95ea: ('mov', 'qword ptr [rsp + 0x50], rax'),
                0x4f95ef: ('lea', 'rax, [rip + 0xc5a]'),
                0x4f95f6: ('mov', 'qword ptr [rsp + 0x58], rax'),
                0x4f95fb: ('mov', 'qword ptr [rsp + 0x60], r14'),
                0x4f9615: ('call', '0x4cef0'),
                0x4f9634: ('lea', 'rcx, [r14 + 0x98]'),
                0x4f963b: ('lea', 'rdx, [rbp + 0x160]'),
                0x4f9642: ('call', '0x5569d0'),
            },
            0x4cef0: {
                0x4cf43: ('cmp', 'rcx, rbx'),
                0x4cf4b: ('lea', 'rdx, [rsp + 0x20]'),
                0x4cf50: ('call', 'qword ptr [rax + 8]'),
                0x4cfe3: ('mov', 'rdx, rdi'),
                0x4cfe9: ('call', 'qword ptr [rax + 8]'),
                0x4cff1: ('mov', 'qword ptr [rdi + 0x38], rax'),
            },
            0x5569d0: {
                0x5569f4: ('mov', 'rbp, rcx'),
                0x556a35: ('mov', 'rcx, qword ptr [rsi + 0x38]'),
                0x556a44: ('call', 'qword ptr [rax]'),
                0x556a46: ('mov', 'qword ptr [rbx + 0x38], rax'),
                0x556a54: ('lea', 'rax, [rsp + 0x38]'),
                0x556a59: ('mov', 'qword ptr [rsp + 0x28], rax'),
                0x556a62: ('mov', 'r9, rbx'),
                0x556a65: ('lea', 'r8, [rip + 0x174]'),
                0x556a70: ('call', '0x7a3014'),
                0x556a75: ('mov', 'qword ptr [rsp + 0x30], rax'),
                0x556a7d: ('je', '0x556b45'),
                0x556a83: ('cmp', 'dword ptr [rbp + 8], 0'),
                0x556a87: ('jne', '0x556b3f'),
                0x556a8d: ('movaps', 'xmm1, xmmword ptr [rsp + 0x30]'),
                0x556a92: ('movups', 'xmmword ptr [rbp], xmm1'),
            },
            0x7a3014: {
                0x7a3044: ('mov', 'rdx, r9'),
                0x7a3047: ('mov', 'rcx, r8'),
                0x7a304a: ('call', '0x7a2fb4'),
                0x7a3064: ('lea', 'r8, [rip - 0x183]'),
                0x7a306f: ('mov', 'r9, rbx'),
                0x7a3079: ('call', 'qword ptr [rip + 0x330b1]'),
                0x7a3085: ('jne', '0x7a30d4'),
                0x7a30e2: ('mov', 'dword ptr [rcx], eax'),
            },
            0x7a2fb4: {
                0x7a2fc3: ('mov', 'rsi, rdx'),
                0x7a2fc6: ('mov', 'rdi, rcx'),
                0x7a2feb: ('mov', 'qword ptr [rbx], rdi'),
                0x7a2ff1: ('mov', 'qword ptr [rbx + 8], rsi'),
            },
            0x7a2ee8: {
                0x7a2eee: ('mov', 'rbx, rcx'),
                0x7a2f2b: ('mov', 'rcx, qword ptr [rbx + 8]'),
                0x7a2f2f: ('mov', 'rax, qword ptr [rbx]'),
                0x7a2f32: ('call', 'qword ptr [rip + 0x33848]'),
            },
            0x556be0: {
                0x556be9: ('mov', 'rcx, qword ptr [rcx + 0x38]'),
                0x556bf0: ('je', '0x556c6e'),
                0x556bf2: ('mov', 'rax, qword ptr [rcx]'),
                0x556bf5: ('call', 'qword ptr [rax + 0x10]'),
            },
        })
        words = {row['rva']: bytes.fromhex(row['code_hex']) for row in worker['pointer_words']}
        expected_words = {0xa3bdd0: 0x4fa5e0, 0xa3bdd8: 0x4fa5e0, 0xa3bde0: 0x95c50,
                          0xa53fe8: 0x7d6780, 0x7d6780: 0x7bfdd0}
        for word, target in expected_words.items():
            self.assertEqual(int.from_bytes(words[word], 'little') - worker['preferred_image_base'], target)
        self.assertEqual(0x4f95e3 + 7 + 0x5427e6, 0xa3bdd0)
        self.assertEqual(0x4f95ef + 7 + 0xc5a, 0x4fa250)
        self.assertEqual(0x556a65 + 7 + 0x174, 0x556be0)
        self.assertEqual(0x7a3064 + 7 - 0x183, 0x7a2ee8)
        self.assertEqual(0x7a2f32 + 6 + 0x33848, 0x7d6780)
        self.assertEqual(worker['imports'][hex(0x7a3079 + 6 + 0x330b1)], 'CreateThread')
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        leaf, = worker['leaf_sequences']
        self.assertEqual((leaf['entry'], [row['rva'] for row in leaf['anchors']]), (0x4fa5e0, ['0xa3bdd0', '0xa3bdd8']))
        clone = [(ins.mnemonic, ins.op_str) for ins in cs.disasm(bytes.fromhex(leaf['code_hex']), leaf['entry'])]
        self.assertEqual(clone[2:6], [('mov', 'rax, qword ptr [rcx + 8]'), ('mov', 'qword ptr [rdx + 8], rax'),
                                      ('mov', 'rax, qword ptr [rcx + 0x10]'), ('mov', 'qword ptr [rdx + 0x10], rax')])
        invoke = words[0x95c50] + words[0x95c58]
        self.assertEqual([(ins.mnemonic, ins.op_str) for ins in cs.disasm(invoke, 0x95c50, count=3)],
                         [('mov', 'rax, rcx'), ('mov', 'rcx, qword ptr [rcx + 0x10]'), ('jmp', 'qword ptr [rax + 8]')])
        self.assertEqual([(ins.mnemonic, ins.op_str) for ins in cs.disasm(words[0x7bfdd0], 0x7bfdd0, count=1)],
                         [('jmp', 'rax')])

    @private_evidence
    def test_kyoto_renderer_forced_drain_and_event_cleanup_have_separate_wait_paths(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64

        directory = Path(__file__).parent / 'fixtures'
        retirement = json.loads((directory / 'kyoto_texture_retirement_originals.json').read_bytes())
        worker = json.loads((directory / 'kyoto_renderer_worker_originals.json').read_bytes())
        self.assertEqual(retirement['executable_sha256'], worker['executable_sha256'])
        functions = {row['entry']: row['function'] for fixture in (retirement, worker) for row in fixture['fixtures']}
        self.check_original_sites(functions, {
            0x4f7ab0: {0x4f7b70: ('mov', 'r14, qword ptr [rip + 0x676211]'),
                       0x4f7b7c: ('mov', 'dl, 1'), 0x4f7b81: ('call', '0x4f9900')},
            0x4f9900: {
                0x4f990b: ('je', '0x4f9966'), 0x4f9914: ('jne', '0x4f9966'),
                0x4f9916: ('mov', 'byte ptr [rcx + 0x84], 1'),
                0x4f991d: ('mov', 'rcx, qword ptr [rcx + 0xa8]'),
                0x4f9924: ('call', 'qword ptr [rip + 0x2dc7b6]'),
                0x4f992a: ('cmp', 'dword ptr [rbx + 0xa0], 0'), 0x4f9931: ('je', '0x4f9966'),
                0x4f9933: ('call', '0x7bb0d0'), 0x4f993e: ('je', '0x4f9996'),
                0x4f9940: ('movups', 'xmm0, xmmword ptr [rbx + 0x98]'),
                0x4f9947: ('xor', 'edx, edx'), 0x4f9953: ('call', '0x7bb0d8'),
                0x4f995a: ('jne', '0x4f998b'), 0x4f995f: ('movups', 'xmmword ptr [rbx + 0x98], xmm0'),
                0x4f996b: ('mov', 'edi, 3'), 0x4f9970: ('mov', 'dl, 1'),
                0x4f9975: ('call', '0x4fa330'), 0x4f997e: ('jne', '0x4f9970'),
            },
            0x4fa250: {
                0x4fa269: ('cmp', 'byte ptr [rdi + 0x84], 0'), 0x4fa270: ('jne', '0x4fa2fc'),
                0x4fa2f3: ('cmp', 'byte ptr [rdi + 0x84], 0'), 0x4fa2fa: ('je', '0x4fa282'),
            },
            0x7bb0d8: {
                0x7bb0e2: ('mov', 'rdi, qword ptr [rcx]'),
                0x7bb0eb: ('xor', 'r8d, r8d'), 0x7bb0ee: ('or', 'edx, 0xffffffff'),
                0x7bb0f1: ('call', 'qword ptr [rip + 0x1b359]'),
                0x7bb0f7: ('cmp', 'eax, -1'), 0x7bb0fa: ('je', '0x7bb12d'),
                0x7bb0fc: ('test', 'rbx, rbx'), 0x7bb0ff: ('je', '0x7bb119'),
                0x7bb119: ('mov', 'rcx, rdi'), 0x7bb11c: ('call', 'qword ptr [rip + 0x1af8e]'),
                0x7bb128: ('and', 'eax, 4'), 0x7bb12d: ('mov', 'eax, 4'),
            },
            0x4f8b10: {0x4f8b30: ('add', 'rcx, 0x38'), 0x4f8b34: ('call', '0x4f8bb0')},
            0x572c20: {0x572c81: ('lea', 'rcx, [rdi + 0x38]'), 0x572c85: ('call', '0x4f8bb0')},
            0x4f8bb0: {
                0x4f8bb9: ('mov', 'rcx, qword ptr [rcx + 0x78]'),
                0x4f8bc2: ('call', 'qword ptr [rip + 0x2dd4e8]'),
                0x4f8bc8: ('mov', 'qword ptr [rbx + 0x78], 0'),
                0x4f8bd0: ('mov', 'rcx, qword ptr [rbx + 0x70]'),
                0x4f8bd9: ('call', 'qword ptr [rip + 0x2dd4d1]'),
                0x4f8bdf: ('mov', 'qword ptr [rbx + 0x70], 0'),
                0x4f8be7: ('cmp', 'dword ptr [rbx + 0x68], 0'),
                0x4f8bf7: ('movups', 'xmm0, xmmword ptr [rbx + 0x60]'),
                0x4f8c07: ('call', '0x7bb0d8'), 0x4f8c0e: ('jne', '0x4f8c4e'),
            },
        })
        self.assertEqual(0x4f7b70 + 7 + 0x676211, 0xb6dd88)
        words = {row['rva']: bytes.fromhex(row['code_hex']) for row in worker['pointer_words']}
        self.assertEqual(int.from_bytes(words[0xa3f108], 'little') - worker['preferred_image_base'], 0x572c20)
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        jump = next(cs.disasm(words[0x7bb0d0], 0x7bb0d0, count=1))
        self.assertEqual((jump.mnemonic, jump.op_str), ('jmp', 'qword ptr [rip + 0x1afa1]'))
        self.assertEqual(worker['imports'][hex(jump.address + jump.size + 0x1afa1)], 'GetCurrentThreadId')
        for at, displacement, name in ((0x4f9924, 0x2dc7b6, 'SetEvent'),
                                       (0x7bb0f1, 0x1b359, 'WaitForSingleObjectEx'), (0x7bb11c, 0x1af8e, 'CloseHandle'),
                                       (0x4f8bc2, 0x2dd4e8, 'CloseHandle'), (0x4f8bd9, 0x2dd4d1, 'CloseHandle')):
            self.assertEqual(worker['imports'][hex(at + 6 + displacement)], name)
        stop = functions[0x4f9900]
        self.assertIn('0x4f998a', analyze_barrier(stop, 0x4f9909, 0x4f9953)['bypass_exit_rvas'])
        self.assertFalse(analyze_barrier(stop, 0x4f9966, 0x4f9953)['barrier_reachable'])
        self.assertTrue(analyze_barrier(stop, 0x4f995c, 0x4f9975)['barrier_on_every_static_path'])
        join = functions[0x7bb0d8]
        self.assertIn('0x7bb13c', analyze_barrier(join, 0x7bb0f1, 0x7bb11c)['bypass_exit_rvas'])
        cleanup = functions[0x4f8bb0]
        self.assertTrue(analyze_barrier(cleanup, 0x4f8bc2, 0x4f8be7)['barrier_on_every_static_path'])
        self.assertTrue(analyze_barrier(cleanup, 0x4f8bd9, 0x4f8be7)['barrier_on_every_static_path'])

    @private_evidence
    def test_kyoto_selected_swap_chain_desc_and_present_use_separate_tearing_flags(self):
        directory = Path(__file__).parent / 'fixtures'
        names = ('kyoto_resourcecache_dds_originals.json', 'kyoto_renderdevice_event_originals.json',
                 'kyoto_renderer_present_flags_originals.json')
        fixtures = [json.loads((directory / name).read_bytes()) for name in names]
        self.assertEqual(len({fixture['executable_sha256'] for fixture in fixtures}), 1)
        functions = {row['entry']: row['function'] for fixture in fixtures for row in fixture['fixtures']}
        query = fixtures[-1]
        words = {row['rva']: bytes.fromhex(row['code_hex']) for row in query['pointer_words']}
        self.assertEqual(UUID(bytes_le=words[0xa3f0b0] + words[0xa3f0b8]),
                         UUID('7632e1f5-ee65-4dca-87fd-84cd75f8838d'))
        self.assertEqual(0x572e7a + 7 + 0x4cc22f, 0xa3f0b0)
        self.check_original_sites(functions, {
            0x4eb070: {
                0x4eb0d3: ('lea', 'rax, [rip + 0x55402e]'),
                0x4eb0da: ('mov', 'qword ptr [rbx], rax'),
                0x4eb0dd: ('xor', 'edi, edi'),
                0x4eb182: ('mov', 'byte ptr [rbx + 0x144a0], dil'),
            },
            0x572d10: {
                0x572d47: ('mov', 'r14, qword ptr [rip + 0x5f747a]'),
                0x572d6a: ('xor', 'r15d, r15d'),
                0x572e5f: ('xor', 'sil, sil'),
                0x572e62: ('mov', 'qword ptr [rbp + 0x100], r15'),
                0x572e69: ('mov', 'rcx, qword ptr [rdi + 0x3c8]'),
                0x572e73: ('lea', 'r8, [rbp + 0x100]'),
                0x572e7a: ('lea', 'rdx, [rip + 0x4cc22f]'),
                0x572e81: ('call', 'qword ptr [rax]'),
                0x572e83: ('mov', 'ebx, eax'),
                0x572e85: ('mov', 'dword ptr [rsp + 0x50], r15d'),
                0x572e94: ('je', '0x572ec5'),
                0x572e96: ('mov', 'sil, 1'),
                0x572e9c: ('mov', 'r10, qword ptr [rdx + 0xe0]'),
                0x572ea3: ('mov', 'r9d, 4'),
                0x572ea9: ('lea', 'r8, [rsp + 0x50]'),
                0x572eae: ('xor', 'edx, edx'),
                0x572eb0: ('call', 'r10'),
                0x572eb3: ('mov', 'rcx, qword ptr [rbp + 0x100]'),
                0x572ec2: ('call', 'qword ptr [rax + 0x10]'),
                0x572ec5: ('test', 'ebx, ebx'),
                0x572ec7: ('js', '0x572ed4'),
                0x572ec9: ('cmp', 'dword ptr [rsp + 0x50], 1'),
                0x572ece: ('jne', '0x572ed4'),
                0x572ed0: ('mov', 'al, 1'),
                0x572ed4: ('xor', 'al, al'),
                0x572ed6: ('mov', 'byte ptr [rdi + 0x144a0], al'),
                0x572edc: ('lea', 'rbx, [rdi + 0x400]'),
                0x572f66: ('mov', 'rax, qword ptr [r14 + 0xe8]'),
                0x572f6d: ('mov', 'qword ptr [rbx + 0x30], rax'),
                0x572f71: ('mov', 'dword ptr [rbx + 0x38], 1'),
                0x572f78: ('movzx', 'eax, sil'),
                0x572f7c: ('shl', 'eax, 2'),
                0x572f7f: ('mov', 'dword ptr [rbx + 0x3c], eax'),
                0x572f82: ('mov', 'dword ptr [rbx + 0x40], 2'),
                0x572f89: ('cmp', 'byte ptr [rdi + 0x144a0], r15b'),
                0x572f90: ('je', '0x572f9e'),
                0x572f92: ('test', 'sil, sil'),
                0x572f95: ('je', '0x572f9e'),
                0x572f97: ('mov', 'dword ptr [rbx + 0x40], 0x802'),
                0x572faf: ('mov', 'r8, rbx'),
                0x572fb9: ('call', 'qword ptr [rax + 0x50]'),
            },
            0x577d10: {
                0x577d22: ('je', '0x577d32'), 0x577d27: ('xor', 'r8d, r8d'),
                0x577d2a: ('movzx', 'edx, dl'), 0x577d2d: ('call', 'qword ptr [rax + 0x40]'),
                0x577d32: ('movzx', 'eax, byte ptr [rbx + 0x144a0]'),
                0x577d3c: ('neg', 'al'), 0x577d3e: ('sbb', 'r8d, r8d'),
                0x577d41: ('xor', 'edx, edx'), 0x577d43: ('and', 'r8d, 0x200'),
                0x577d4a: ('call', 'qword ptr [r9 + 0x40]'),
            },
        })
        setup = functions[0x572d10]
        for before, after in ((0x572e81, 0x572ed6), (0x572ed6, 0x572f82),
                              (0x572f82, 0x572fb9), (0x572f97, 0x572fb9)):
            self.assertTrue(analyze_barrier(setup, before, after)['barrier_on_every_static_path'])
        self.assertFalse(analyze_barrier(setup, 0x572e81, 0x572eb0)['barrier_on_every_static_path'])
        self.assertFalse(analyze_barrier(setup, 0x572f82, 0x572f97)['barrier_on_every_static_path'])

    @private_evidence
    def test_kyoto_window_state_feeds_separate_input_cursor_and_resize_paths(self):
        directory = Path(__file__).parent / 'fixtures'
        renderer = json.loads((directory / 'kyoto_renderdevice_event_originals.json').read_bytes())
        window = json.loads((directory / 'kyoto_window_size_originals.json').read_bytes())
        self.assertEqual(window['executable_sha256'], renderer['executable_sha256'])
        words = {row['rva']: bytes.fromhex(row['code_hex']) for row in window['pointer_words']}
        for at, target in ((0xa3ffa8, 0x58b760), (0xa3ffb8, 0x58b950), (0xa3f120, 0x573900)):
            self.assertEqual(int.from_bytes(words[at], 'little') - window['preferred_image_base'], target)
        case_index = words[0x6e63bc][5 - 1]
        self.assertEqual(0x6e6380 + case_index * 4, 0x6e6388)
        self.assertEqual(int.from_bytes(words[0x6e6388][:4], 'little'), 0x6e5b64)
        self.assertEqual(0x6e7230 + 7 - 0x1767, 0x6e5ad0)
        self.assertEqual(0x58b880 + 7 + 0x5de941, 0x572d47 + 7 + 0x5f747a)
        self.assertEqual(0x6e6572 + 7 + 0x48780f, 0xb6dd88)
        self.assertEqual(0x6e659b + 7 + 0x4877e6, 0xb6dd88)
        functions = {row['entry']: row['function'] for row in window['fixtures']}
        self.check_original_sites(functions, {
            0x58b760: {
                0x58b880: ('mov', 'rcx, qword ptr [rip + 0x5de941]'),
                0x58b887: ('mov', 'rcx, qword ptr [rcx + 0xe8]'),
                0x58b88e: ('call', 'qword ptr [rip + 0x24ade4]'),
                0x58b894: ('cmp', 'eax, 1'), 0x58b89c: ('sete', 'al'),
                0x58b89f: ('mov', 'byte ptr [rbx + 0x7b93], al'),
                0x58b8ce: ('call', 'qword ptr [rip + 0x24ac8c]'),
                0x58b8d9: ('mov', 'byte ptr [rbx + 0x7b94], al'),
            },
            0x58b950: {
                0x58b96c: ('cmp', 'byte ptr [rcx + 0x7b93], 0'), 0x58b973: ('jne', '0x58bc32'),
                0x58bc37: ('xor', 'al, al'), 0x58bc3e: ('ret', ''),
            },
            0x4eadd0: {
                0x4eae19: ('call', 'qword ptr [rip + 0x2eb769]'),
                0x4eae1f: ('cmp', 'rax, qword ptr [rbx + 0xe8]'),
                0x4eae8d: ('call', 'qword ptr [rip + 0x2eb6fd]'),
                0x4eaeb5: ('call', 'qword ptr [rip + 0x2eb6c5]'),
                0x4eaec3: ('call', 'qword ptr [rip + 0x2eb6b7]'),
            },
            0x6e6dd0: {
                0x6e7222: ('mov', 'dword ptr [rbp - 0x60], 0x50'),
                0x6e7230: ('lea', 'rax, [rip - 0x1767]'), 0x6e7237: ('mov', 'qword ptr [rbp - 0x58], rax'),
                0x6e726a: ('lea', 'rcx, [rbp - 0x60]'), 0x6e726e: ('call', 'qword ptr [rip + 0xef38c]'),
                0x6e7327: ('call', 'qword ptr [rip + 0xef2db]'),
                0x6e732d: ('mov', 'rdi, rax'), 0x6e7347: ('mov', 'qword ptr [r13 + 0xe8], rdi'),
            },
            0x6e65d0: {
                0x6e6622: ('mov', 'dword ptr [rbp + 7], 0x2c'),
                0x6e662d: ('call', 'qword ptr [rip + 0xeffed]'), 0x6e6635: ('je', '0x6e6868'),
            },
            0x6e6520: {
                0x6e653e: ('call', 'qword ptr [rip + 0xf0034]'),
                0x6e654e: ('sub', 'ebx, dword ptr [rsp + 0x20]'),
                0x6e6552: ('sub', 'edi, dword ptr [rsp + 0x24]'),
                0x6e6556: ('call', 'qword ptr [rip + 0xf005c]'),
                0x6e656b: ('call', 'qword ptr [rax + 0x48]'),
                0x6e6572: ('mov', 'rcx, qword ptr [rip + 0x48780f]'),
                0x6e6579: ('mov', 'r8d, edi'), 0x6e657c: ('mov', 'edx, ebx'),
                0x6e6581: ('call', 'qword ptr [rax + 0x18]'),
                0x6e6595: ('je', '0x6e65ad'), 0x6e6599: ('je', '0x6e65ad'),
                0x6e659b: ('mov', 'rcx, qword ptr [rip + 0x4877e6]'),
                0x6e65aa: ('call', 'qword ptr [rax + 0x18]'),
            },
            0x573900: {
                0x573928: ('je', '0x573a78'), 0x573931: ('je', '0x573a78'),
                0x573943: ('mov', 'dword ptr [rbx + 0x400], esi'),
                0x57394c: ('mov', 'dword ptr [rbx + 0x404], edi'),
                0x5739a2: ('mov', 'rcx, qword ptr [rbx + 0x3f8]'),
                0x5739c0: ('mov', 'r10, qword ptr [rax + 0x68]'),
                0x5739d8: ('call', 'r10'), 0x5739dd: ('js', '0x573a78'),
            },
        })
        for at, displacement, name in (
            (0x58b88e, 0x24ade4, 'IsIconic'), (0x58b8ce, 0x24ac8c, 'PtInRect'),
            (0x4eae19, 0x2eb769, 'GetForegroundWindow'), (0x4eae8d, 0x2eb6fd, 'SetCursor'),
            (0x4eaeb5, 0x2eb6c5, 'ShowCursor'), (0x4eaec3, 0x2eb6b7, 'ShowCursor'),
            (0x6e726e, 0xef38c, 'RegisterClassExA'), (0x6e7327, 0xef2db, 'CreateWindowExA'),
            (0x6e662d, 0xeffed, 'GetWindowPlacement'), (0x6e653e, 0xf0034, 'GetClientRect'),
            (0x6e6556, 0xf005c, 'ClipCursor'),
        ):
            self.assertEqual(window['imports'][hex(at + 6 + displacement)], name)
        resize = functions[0x573900]
        self.assertTrue(analyze_barrier(resize, 0x573937, 0x5739d8)['barrier_on_every_static_path'])
        self.assertFalse(analyze_barrier(resize, 0x573926, 0x5739d8)['barrier_on_every_static_path'])

    @private_evidence
    def test_proud_nordics_render_flow_descriptor_storage_has_its_own_count(self):
        directory = Path(__file__).parent / 'fixtures'
        names = ('pn_meshbatch_render_flow_originals.json', 'pn_render_flow_context_base_writer_originals.json',
                 'pn_render_flow_descriptor_callees_originals.json')
        fixtures = [json.loads((directory / name).read_bytes()) for name in names]
        self.assertEqual(len({fixture['executable_sha256'] for fixture in fixtures}), 1)
        functions = {row['entry']: row['function'] for fixture in fixtures for row in fixture['fixtures']}
        self.check_original_sites(functions, {
            0x7a83d0: {
                0x7a8705: ('call', '0x7a7000'),
                0x7a870f: ('mov', 'qword ptr [rbx + r13 + 0x1408], rax'),
                0x7a8d51: ('call', '0x7a7000'),
                0x7a8d59: ('mov', 'qword ptr [rbx + 0x57d0], r12'),
            },
            0x7a8ee0: {
                0x7a8fab: ('mov', 'rcx, qword ptr [rdi + 0x1408]'),
                0x7a8fb7: ('call', '0x7a9460'),
                0x7a8fbc: ('mov', 'qword ptr [rdi + 0x1408], r12'),
                0x7a91c1: ('mov', 'rcx, qword ptr [rbp + 0x57d0]'),
                0x7a91cd: ('call', '0x7a9460'),
                0x7a91d2: ('mov', 'qword ptr [rbp + 0x57d0], r12'),
            },
            0x7a94f0: {
                0x7a9625: ('imul', 'r14, rcx, 0x1448'),
                0x7a967f: ('mov', 'rcx, qword ptr [r14 + 0x1408]'),
                0x7a968b: ('call', '0x7a9460'),
                0x7a96d2: ('call', '0x7a7000'),
                0x7a96dc: ('mov', 'qword ptr [r14 + 0x1408], rax'),
                0x7a97ad: ('mov', 'rcx, qword ptr [rbx + 0x57d0]'),
                0x7a97b9: ('call', '0x7a9460'),
                0x7a9804: ('call', '0x7a7000'),
                0x7a980c: ('mov', 'qword ptr [rbx + 0x57d0], rsi'),
            },
            0x7a7000: {
                0x7a7025: ('mov', 'qword ptr [rcx], r14'),
                0x7a7028: ('mov', 'qword ptr [rcx + 8], r14'),
                0x7a702c: ('mov', 'qword ptr [rcx + 0x10], r14'),
                0x7a7064: ('call', 'qword ptr [rax + 0x58]'),
                0x7a70da: ('mov', 'qword ptr [rcx + rdx*8], rbp'),
                0x7a70de: ('inc', 'qword ptr [rbx + 8]'),
            },
            0x7a9460: {
                0x7a9474: ('mov', 'rbx, qword ptr [rcx]'),
                0x7a9479: ('mov', 'rax, qword ptr [rcx + 8]'),
                0x7a9480: ('lea', 'rsi, [rbx + rax*8]'),
                0x7a94a0: ('call', 'qword ptr [rax]'),
                0x7a94a2: ('mov', 'qword ptr [rbx], rbp'),
                0x7a94ae: ('mov', 'qword ptr [rdi + 8], rbp'),
                0x7a94c2: ('mov', 'edx, 0x18'),
                0x7a94ca: ('call', '0x9319ec'),
            },
        })
        for entry, expected in ((0x7a7000, ['0x7a7028', '0x7a70de']), (0x7a9460, ['0x7a94ae'])):
            report = analyze_aliases(functions[entry], [(8, 8), (0x5128, 8)], 0)
            writes = [row for row in report['effects'] if row['write']]
            self.assertEqual([row['rva'] for row in writes], expected)
            self.assertTrue(all(row['address_rvas'] == ['0x8'] and row['operand_bytes'] == 8 for row in writes))
            self.assertFalse(report['lifetime_verified'])

    @private_evidence
    def test_proud_nordics_render_flow_keeps_meshbatch_holder_and_release_slot_distinct(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64

        fixture = json.loads((Path(__file__).parent/'fixtures/pn_meshbatch_render_flow_originals.json').read_bytes())
        functions = {row['entry']:row['function'] for row in fixture['fixtures']}
        table = {row['rva']:int.from_bytes(bytes.fromhex(row['code_hex']),'little')-fixture['preferred_image_base']
                 for row in fixture['pointer_words']}
        self.assertEqual(table,dict.fromkeys((0xb72668,0xb69448,0xb69530),0x7a6120))
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        for entry in (0x389fc0,0x6c1150,0x7a5c60,0x7a83d0,0x7b2a70,0x7bc950,0x7c1610):
            fn = functions[entry]
            self.assertTrue(fn['walk']['complete_static_walk'])
            instructions = []
            for row in fn['instructions']:
                ins = next(cs.disasm(bytes.fromhex(row['code_hex']),int(row['rva'],16)))
                instructions.append((ins.mnemonic,ins.op_str))
            self.assertEqual(instructions.count(('call','0x765ce0')),1)
            at = instructions.index(('call','0x765ce0'))
            self.assertIn(('mov','ecx, 0x138'),instructions[at-20:at])
            self.assertIn(('mov','r8d, 0x138'),instructions[at-12:at])

        self.check_original_sites(functions,{
            0x7a83d0:{0x7a860d:('imul','rdi, r14, 0x160'),0x7a863e:('lea','rdx, [rbx + 0x52d8]'),
                      0x7a8645:('add','rdx, rdi'),0x7a8650:('call','0x7b2a70')},
            0x7b2a70:{0x7b2a84:('mov','rdi, rdx'),0x7b2adc:('mov','qword ptr [rdi + 0x18], rax')},
            0x7b2b40:{0x7b2b67:('mov','rax, qword ptr [rdx + 0x18]'),0x7b2b8f:('mov','byte ptr [rax + 0x130], 1'),
                      0x7b3421:('mov','rcx, qword ptr [r14 + 0x18]'),0x7b342b:('call','qword ptr [rax + 0x38]')},
            0x7a6120:{0x7a6bd6:('mov','rcx, qword ptr [rbp + 0x30]'),0x7a6bf8:('call','0x7a9840')},
            0x7a9840:{0x7a9ad1:('call','0x7a9be0'),0x7a9b05:('call','0x7acb50')},
            0x7a6000:{0x7a60a0:('mov','rcx, qword ptr [rdi + 0x30]'),0x7a60a9:('call','0x7a8ee0'),
                      0x7a60b7:('call','0x38f740'),0x7a60bc:('mov','qword ptr [rdi + 0x30], rsi')},
            0x7a8ee0:{0x7a91d9:('lea','rbx, [rbp + 0x51e8]'),0x7a91ec:('add','rbx, 0xe0'),
                      0x7a91f3:('mov','rcx, qword ptr [rbx + 0x60]'),0x7a9204:('call','qword ptr [rax]'),
                      0x7a923a:('add','rbx, 0x160')},
            0x7a8390:{0x7a8399:('mov','qword ptr [rcx + 0xf8], 0'),0x7a83a4:('mov','rcx, qword ptr [rcx + 0xf0]')},
        })
        holder_mesh = 0x52d8 - 0x51e8 + 0x18
        released = 0xe0 + 0x60
        self.assertEqual((holder_mesh,released),(0x108,0x140))
        self.assertFalse(fixture['receiver_verified'])

    @private_evidence
    def test_proud_nordics_meshbatch_capture_and_destructor_have_separate_contracts(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64

        directory = Path(__file__).parent/'fixtures'
        lifetime = json.loads((directory/'pn_meshbatch_lifetime_originals.json').read_bytes())
        scheduled = json.loads((directory/'engine_global_jobs_pn.json').read_bytes())
        self.assertEqual(lifetime['executable_sha256'],scheduled['executable_sha256'])
        table = {row['rva']:int.from_bytes(bytes.fromhex(row['code_hex']),'little')-lifetime['preferred_image_base']
                 for row in lifetime['pointer_words']}
        self.assertEqual(table,{0xb707c8:0x765e10,0xb70800:0x766fc0})

        functions = {row['entry']:row['function'] for captured in (lifetime,scheduled) for row in captured['fixtures']}
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        expected = {
            0x765ce0:{0x765cf6:('xor','eax, eax'),0x765ddf:('mov','word ptr [rcx + 0x130], ax')},
            0x765e10:{0x765e1f:('call','0x765e50'),0x765e24:('test','bl, 1'),
                      0x765e29:('mov','edx, 0x138'),0x765e2e:('mov','rcx, rdi')},
            0x765e50:{0x765e61:('mov','byte ptr [rcx + 0x130], 1'),0x765e92:('call','qword ptr [rax]'),
                      0x765f08:('call','qword ptr [rax + 0x20]')},
            0x766fc0:{0x766ff5:('mov','rdi, rcx'),0x766ff8:('cmp','byte ptr [rcx + 0x130], r12b'),
                      0x766fff:('je','0x7678d7'),0x7672ab:('mov','qword ptr [rbp - 0x10], rdi'),
                      0x7672eb:('movups','xmmword ptr [rsp + 0x70], xmm0'),0x767344:('call','0x7a4ff0'),
                      0x7678d0:('mov','byte ptr [rdi + 0x130], r12b')},
            0x767960:{0x767985:('mov','rax, qword ptr [rcx]'),0x767993:('cmp','dword ptr [rax + 0x58], r8d')},
        }
        self.check_original_sites(functions,expected)

        thunk = scheduled['tail_thunks'][0]
        instructions = [(i.mnemonic,i.op_str) for i in cs.disasm(bytes.fromhex(thunk['code_hex']),thunk['entry'])]
        self.assertEqual(instructions,[('mov','r8d, dword ptr [r8]'),('add','rcx, 8'),('jmp','0x767960')])
        bypass = analyze_barrier(functions[0x766fc0],0x766fff,0x767344)
        capture = analyze_barrier(functions[0x766fc0],0x7672ab,0x767344)
        self.assertTrue(bypass['barrier_reachable'])
        self.assertFalse(bypass['barrier_on_every_static_path'])
        self.assertTrue(capture['barrier_on_every_static_path'])
        self.assertFalse(capture['runtime_synchronization_verified'])
        self.assertFalse(lifetime['receiver_verified'])

    @private_evidence
    def test_original_ys_global_callback_forwarding_and_group_completion(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from freeze_engine_evidence import freeze_tail_thunks
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        for label, worker, callback, decrement, signal, implementation in [
                ('pn', 0x7a4c30, 0x7a4d83, 0x7a4e4e, 0x7a4efb, 0x767960),
                ('ysx', 0x6f2e40, 0x6f2f83, 0x6f304f, 0x6f30fb, 0x6b11e0)]:
            fixture = json.loads((Path(__file__).parent/'fixtures'/f'engine_global_jobs_{label}.json').read_text())
            thunk = fixture['tail_thunks'][0]
            pointer = fixture['pointer_words'][0]
            self.assertEqual(int.from_bytes(bytes.fromhex(pointer['code_hex']), 'little') -
                             fixture['preferred_image_base'], thunk['entry'])
            image = bytes(thunk['entry']) + bytes.fromhex(thunk['code_hex'])
            rebuilt = freeze_tail_thunks(image, [(implementation,len(image))], [thunk['entry']])[0]
            self.assertEqual(rebuilt, thunk)
            self.assertEqual(thunk['tail_target_rva'], implementation)
            fn = next(row['function'] for row in fixture['fixtures'] if row['entry'] == worker)
            decoded = {int(row['rva'],16): next(cs.disasm(bytes.fromhex(row['code_hex']),int(row['rva'],16)))
                       for row in fn['instructions']}
            self.assertEqual((decoded[callback].mnemonic, decoded[callback].op_str),
                             ('call','qword ptr [rax + 0x10]'))
            self.assertEqual((decoded[decrement].mnemonic, decoded[decrement].op_str),
                             ('dec','dword ptr [rax]'))
            ins = decoded[signal]
            self.assertEqual(fixture['imports'][hex(ins.address+ins.size+ins.operands[0].mem.disp)], 'SetEvent')
            order = analyze_barrier(fn, callback, decrement)
            self.assertTrue(order['barrier_reachable'])
            self.assertFalse(order['barrier_on_every_static_path'])
            self.assertFalse(order['runtime_synchronization_verified'])

    @private_evidence
    def test_original_ys_global_submission_wait_has_zero_and_absent_id_bypasses(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        for label, consumer, submit in [
                ('pn',0x766fc0,0x767344),
                ('ysx',0x6b0910,0x6b0c52)]:
            fixture = json.loads((Path(__file__).parent/'fixtures'/f'engine_global_jobs_{label}.json').read_text())
            fn = next(row['function'] for row in fixture['fixtures'] if row['entry'] == consumer)
            # Locate the original import rather than borrowing PN's inlined
            # wait offset for the different original-Ys compiler layout.
            waits = []
            for row in fn['instructions']:
                ins = next(cs.disasm(bytes.fromhex(row['code_hex']),int(row['rva'],16)))
                if ins.mnemonic == 'call' and ins.op_str.startswith('qword ptr [rip'):
                    if fixture['imports'].get(hex(ins.address+ins.size+ins.operands[0].mem.disp)) == 'WaitForSingleObject':
                        waits.append(ins.address)
            self.assertEqual(len(waits),1)
            order = analyze_barrier(fn,submit,waits[0])
            self.assertTrue(order['barrier_reachable'])
            self.assertFalse(order['barrier_on_every_static_path'])
            self.assertFalse(order['runtime_synchronization_verified'])

    @private_evidence
    def test_original_horizon_manager_extent_and_worker_mask_are_not_older_layout(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from trace_engine_members import trace_members
        fixture = json.loads((Path(__file__).parent/'fixtures/engine_global_jobs_horizon.json').read_text())
        functions = {row['entry']:row['function'] for row in fixture['fixtures']}
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        destructor = functions[0x679b70]
        row = next(r for r in destructor['instructions'] if r['rva']=='0x679c53')
        ins = next(cs.disasm(bytes.fromhex(row['code_hex']),0x679c53))
        self.assertEqual((ins.mnemonic,ins.op_str),('mov','edx, 0x190'))
        fn = functions[0x67a120]
        entry,end = 0x67a120,int(fn['walk']['end_rva'],16)
        image = bytes(entry)+bytes.fromhex(fn['code_hex'])
        class Family:
            def contiguous(self,at):
                return entry,end
        result = trace_members(image,[(entry,end)],Family(),[0xd0],capstone_decoder(image))
        sites = [site for row in result['functions'] for site in row['sites']]
        self.assertEqual({site['operand_bytes'] for site in sites},{4})
        self.assertTrue(any(site['write'] and site['locked'] for site in sites))
        borrowed = trace_members(image,[(entry,end)],Family(),[0x90],capstone_decoder(image))
        self.assertFalse(borrowed['functions'])
        self.assertFalse(result['receiver_verified'])
        self.assertFalse(result['runtime_profile_accepted'])

    @private_evidence
    def test_original_horizon_condition_wait_and_broadcast_follow_callback_bookkeeping(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        fixture = json.loads((Path(__file__).parent/'fixtures/engine_global_jobs_horizon.json').read_text())
        functions = {row['entry']:row['function'] for row in fixture['fixtures']}
        names = {}
        for word in fixture['pointer_words'][1:]:
            ins = next(cs.disasm(bytes.fromhex(word['code_hex']),word['rva']))
            self.assertEqual(ins.mnemonic,'jmp')
            self.assertEqual(ins.op_str.split()[0],'qword')
            names[word['rva']] = fixture['imports'][hex(ins.address+ins.size+ins.operands[0].mem.disp)]
        self.assertEqual(names[0xa9aec7],'_Cnd_wait')
        self.assertEqual(names[0xa9aecd],'_Cnd_broadcast')
        worker = functions[0x67a850]
        for at, expected in [(0x67a973,('call','qword ptr [rax + 0x10]')),
                             (0x67aa3e,('dec','dword ptr [rax]')),
                             (0x67ab66,('call','0xa9aecd'))]:
            row = next(r for r in worker['instructions'] if int(r['rva'],16)==at)
            ins = next(cs.disasm(bytes.fromhex(row['code_hex']),at))
            self.assertEqual((ins.mnemonic,ins.op_str),expected)
        order = analyze_barrier(worker,0x67a973,0x67aa3e)
        self.assertTrue(order['barrier_reachable'])
        self.assertFalse(order['barrier_on_every_static_path'])
        wait = functions[0x67aca0]
        order = analyze_barrier(wait,0x67aca0,0x67ad30)
        self.assertTrue(order['barrier_reachable'])
        self.assertFalse(order['barrier_on_every_static_path'])
        self.assertFalse(order['runtime_synchronization_verified'])

    @private_evidence
    def test_original_ys_global_fdk_job_manager_is_separate_from_embedded_scene_queue(self):
        from trace_engine_members import trace_members
        for name in ['engine_scheduler_originals.json', 'engine_scheduler_contrasts.json']:
            fixture = json.loads((Path(__file__).parent/'fixtures'/name).read_text())
            manager = fixture['global_fdk_job_manager']
            word = manager['vtable_word']
            self.assertEqual(int.from_bytes(bytes.fromhex(word['code_hex']), 'little') -
                             word['preferred_image_base'], manager['destructor_entry'])
            self.assertFalse(manager['embedded_scene_queue_same_type_verified'])
            fn = next(row['function'] for row in fixture['fixtures'] if row['entry'] == manager['reset_entry'])
            entry, end = manager['reset_entry'], int(fn['walk']['end_rva'], 16)
            image = bytearray(end)
            image[entry:end] = bytes.fromhex(fn['code_hex'])
            class Family:
                def contiguous(self, at):
                    return entry, end
            result = trace_members(bytes(image), [(entry, end)], Family(), [0x90], capstone_decoder(bytes(image)))
            sites = [site for row in result['functions'] for site in row['sites']]
            self.assertTrue(sites)
            self.assertEqual({site['operand_bytes'] for site in sites}, {4})
            self.assertTrue(any(site['write'] and site['locked'] for site in sites))
            self.assertFalse(result['receiver_verified'])
            self.assertFalse(result['runtime_profile_accepted'])

    @private_evidence
    def test_original_daybreak_worker_completion_follows_callback_on_normal_route(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        fixture = json.loads((Path(__file__).parent/'fixtures/engine_scheduler_contrasts.json').read_text())
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        for row, callback, decrement, remove_count, signal in zip(fixture['contrasts'],
                [0x3f7ea1, 0x57d7f3], [0x3f7f6c, 0x57d8bf],
                [0x3f7fdb, 0x57d92b], [0x3f801b, 0x57d96b]):
            fn = row['fixtures'][4]['function']
            decoded = {int(original['rva'], 16): next(cs.disasm(bytes.fromhex(original['code_hex']),
                        int(original['rva'], 16))) for original in fn['instructions']}
            self.assertEqual((decoded[callback].mnemonic, decoded[callback].op_str),
                             ('call', 'qword ptr [rax + 0x10]'))
            self.assertEqual((decoded[decrement].mnemonic, decoded[decrement].op_str),
                             ('dec', 'dword ptr [rax]'))
            self.assertEqual((decoded[remove_count].mnemonic, decoded[remove_count].op_str),
                             ('dec', 'qword ptr [rbx + 0x60]'))
            ins = decoded[signal]
            self.assertEqual(row['imports'].get(hex(ins.address + ins.size + ins.operands[0].mem.disp)),
                             'SetEvent')
            ordered = analyze_barrier(fn, callback, decrement)
            self.assertTrue(ordered['barrier_reachable'])
            # Mutex failures stop before bookkeeping; visiting the callback is
            # not universal completion or proof that its captured receiver lives.
            self.assertFalse(ordered['barrier_on_every_static_path'])
            self.assertFalse(ordered['runtime_synchronization_verified'])

    @private_evidence
    def test_original_daybreak_completion_wait_is_conditional_and_differs_from_ys_poll(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64, CS_GRP_CALL
        from capstone.x86_const import X86_OP_MEM
        fixture = json.loads((Path(__file__).parent/'fixtures/engine_scheduler_contrasts.json').read_text())
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        for row, wait_at in zip(fixture['contrasts'], [0x3f8490, 0x57ddf2]):
            fn = row['fixtures'][3]['function']
            names = []
            for original in fn['instructions']:
                ins = next(cs.disasm(bytes.fromhex(original['code_hex']), int(original['rva'], 16)))
                if ins.group(CS_GRP_CALL) and ins.operands[0].type == X86_OP_MEM:
                    operand = ins.operands[0].mem
                    if ins.reg_name(operand.base) == 'rip':
                        names.append(row['imports'].get(hex(ins.address + ins.size + operand.disp)))
            self.assertIn('WaitForSingleObject', names)
            # Zero ID / absent pending ID exit without waiting; after a wake the
            # loop rechecks the collection. Handle ownership and producer/record
            # removal semantics still require proof beyond this wait call.
            entry = int(fn['walk']['function_rva'], 16)
            result = analyze_barrier(fn, entry, wait_at)
            self.assertTrue(result['barrier_reachable'])
            self.assertFalse(result['barrier_on_every_static_path'])
            self.assertFalse(result['runtime_synchronization_verified'])

    @private_evidence
    def test_original_daybreak_job_managers_do_not_borrow_ys_embedded_queue_layout(self):
        from trace_engine_members import trace_members
        fixture = json.loads((Path(__file__).parent/'fixtures/engine_scheduler_contrasts.json').read_text())
        pn = json.loads((Path(__file__).parent/'fixtures/engine_scheduler_originals.json').read_text())
        pn_reset = next(row['function'] for row in pn['fixtures'] if row['entry'] == 0x2be510)
        bodies = [(pn_reset, False)] + [(row['fixtures'][1]['function'], True) for row in fixture['contrasts']]
        for fn, daybreak in bodies:
            entry, end = int(fn['walk']['function_rva'], 16), int(fn['walk']['end_rva'], 16)
            image = bytearray(end)
            image[entry:end] = bytes.fromhex(fn['code_hex'])
            class Family:
                def contiguous(self, at):
                    return entry, end
            result = trace_members(bytes(image), [(entry, end)], Family(), [0x90], capstone_decoder(bytes(image)))
            sites = [site for row in result['functions'] for site in row['sites']]
            self.assertTrue(sites)
            self.assertEqual({site['operand_bytes'] for site in sites}, {4 if daybreak else 8})
            self.assertEqual(any(site['locked'] and site['write'] for site in sites), daybreak)
            self.assertFalse(result['receiver_verified'])
            self.assertFalse(result['runtime_profile_accepted'])

    @private_evidence
    def test_original_ys_scene_job_keeps_offsets_and_shutdown_order_distinct(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from trace_engine_members import trace_members
        fixture = json.loads((Path(__file__).parent/'fixtures/engine_scheduler_contrasts.json').read_text())
        functions = {row['entry']: row['function'] for row in fixture['fixtures']}
        callback = fixture['callback_word']
        self.assertEqual(int.from_bytes(bytes.fromhex(callback['code_hex']), 'little') -
                         callback['preferred_image_base'], 0x1d3e10)
        fn = functions[0x1d3e10]
        entry, end = 0x1d3e10, int(fn['walk']['end_rva'], 16)
        image = bytearray(end)
        image[entry:end] = bytes.fromhex(fn['code_hex'])
        class Family:
            def contiguous(self, at):
                return entry, end
        original = trace_members(bytes(image), [(entry, end)], Family(), [0xfb368], capstone_decoder(bytes(image)))
        self.assertEqual([site['rva'] for row in original['functions'] for site in row['sites']],
                         ['0x1d3e28', '0x1d3e4c'])
        borrowed = trace_members(bytes(image), [(entry, end)], Family(), [0xfba30], capstone_decoder(bytes(image)))
        self.assertFalse(borrowed['functions'])
        self.assertFalse(original['receiver_verified'])
        self.assertFalse(original['runtime_profile_accepted'])
        contrasts = json.loads((Path(__file__).parent/'fixtures/engine_ownership_contrasts.json').read_text())
        ys_shutdown = next(row['function'] for row in contrasts['fixtures'] if row['name'] == 'ysx-0x1cd9c0')
        pn = json.loads((Path(__file__).parent/'fixtures/engine_ownership_originals.json').read_text())
        pn_shutdown = next(row['function'] for row in pn['fixtures']
                           if row['function']['walk']['function_rva'] == '0x224260')
        # Compare decoded original instruction order only. Conditional/null,
        # exceptional and self-join paths still preclude universal lifetime proof.
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        for body, root, reset_at, reset, scene_clear, reset_before in [
                (pn_shutdown, 0xd2a4f0, 0x2242d1, 0x2be510, 0x224593, True),
                (ys_shutdown, 0xc0ffb0, 0x1cdc56, 0x271050, 0x1cdc4f, False)]:
            row = next(row for row in body['instructions'] if int(row['rva'], 16) == reset_at)
            instruction = next(cs.disasm(bytes.fromhex(row['code_hex']), reset_at))
            self.assertEqual((instruction.mnemonic, instruction.op_str), ('call', hex(reset)))
            self.assertEqual(reset_at < scene_clear, reset_before)
            self.assertFalse(analyze_aliases(body, [(root + 0x480, 8)], root)['lifetime_verified'])
        conditional_join = analyze_barrier(functions[0x271050], 0x27107d, 0x2710b9)
        self.assertFalse(conditional_join['barrier_on_every_static_path'])
        self.assertFalse(conditional_join['runtime_synchronization_verified'])

    @private_evidence
    def test_original_state_eight_captures_scene_job_and_submission_has_two_modes(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        fixture = json.loads((Path(__file__).parent/'fixtures/engine_scheduler_originals.json').read_text())
        functions = {row['entry']: row['function'] for row in fixture['fixtures']}
        ownership = json.loads((Path(__file__).parent/'fixtures/engine_ownership_originals.json').read_text())
        startup = next(row['function'] for row in ownership['fixtures']
                       if row['function']['walk']['function_rva'] == '0x21f980')

        def instruction(fn, at):
            row = next(row for row in fn['instructions'] if int(row['rva'], 16) == at)
            decoded = list(cs.disasm(bytes.fromhex(row['code_hex']), at))
            self.assertEqual(len(decoded), 1)
            self.assertEqual(decoded[0].size, row['size'])
            return decoded[0].mnemonic, decoded[0].op_str

        # Independently preserved startup captures the CApp receiver and the
        # member-function address for state 8; a raw pointer-word scan misses it.
        self.assertEqual(instruction(startup, 0x223a53), ('lea', 'rbx, [rsi + 0x110]'))
        captured = next(row for row in startup['instructions'] if row['rva'] == '0x223c27')
        lea = next(cs.disasm(bytes.fromhex(captured['code_hex']), 0x223c27))
        self.assertEqual(lea.mnemonic, 'lea')
        self.assertEqual(lea.address + lea.size + lea.operands[1].mem.disp, 0x227420)
        self.assertEqual(instruction(startup, 0x223c3c), ('mov', 'qword ptr [rsp + 0x58], rsi'))
        self.assertEqual(instruction(startup, 0x223c50), ('mov', 'edx, 8'))
        self.assertEqual(instruction(startup, 0x223c58), ('call', '0x2290e0'))
        self.assertEqual(instruction(functions[0x2290e0], 0x229104), ('shl', 'rdi, 6'))
        self.assertEqual(instruction(functions[0x2290e0], 0x229108), ('add', 'rdi, rcx'))
        self.assertEqual(instruction(functions[0x2290e0], 0x22912c), ('mov', 'rdx, rdi'))
        self.assertEqual(instruction(functions[0x2290e0], 0x229134), ('call', '0x3f840'))
        self.assertEqual(instruction(functions[0x22a7a0], 0x22a807), ('mov', 'dword ptr [rcx + 4], esi'))
        self.assertEqual(instruction(functions[0x22a820], 0x22a879), ('mov', 'dword ptr [rbx], eax'))
        self.assertEqual(instruction(functions[0x229010], 0x22907d), ('shl', 'rax, 6'))
        self.assertEqual(instruction(functions[0x229010], 0x229087), ('mov', 'rcx, qword ptr [rax + rbx + 0x38]'))
        self.assertEqual(instruction(functions[0x229db0], 0x229e19), ('jmp', '0x2285e0'))
        self.assertEqual(instruction(functions[0x2285e0], 0x2285ed), ('mov', 'rsi, qword ptr [rcx + 0x480]'))
        self.assertEqual(instruction(functions[0x2285e0], 0x228684), ('call', '0x371470'))
        # Submission is queued on one path, inline on another (same worker or
        # descriptor flag). Neither mode supplies a universal receiver lease.
        submit = functions[0x2be5d0]
        self.assertEqual(instruction(submit, 0x2be740), ('je', '0x2be79b'))
        self.assertEqual(instruction(submit, 0x2be77d), ('mov', 'qword ptr [rcx], rbx'))
        self.assertEqual(instruction(submit, 0x2be7d2), ('call', 'qword ptr [rax + 0x10]'))
        self.assertFalse(analyze_barrier(submit, 0x2be65e, 0x2be7d2)['barrier_on_every_static_path'])
        self.assertFalse(analyze_aliases(functions[0x2285e0], [(0xd2a970, 8)], 0xd2a4f0)['lifetime_verified'])

    @private_evidence
    def test_original_additional_scene_job_is_polled_and_not_a_pool_join(self):
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64,CS_GRP_CALL
        from capstone.x86_const import X86_OP_MEM
        fixture=json.loads((Path(__file__).parent/'fixtures/engine_scheduler_originals.json').read_text())
        functions={r['entry']:r['function'] for r in fixture['fixtures']}
        callback=fixture['callback_word']
        self.assertEqual(int.from_bytes(bytes.fromhex(callback['code_hex']),'little')-callback['preferred_image_base'],0x229db0)
        ordered=analyze_barrier(functions[0x227420],0x2274f6,0x227555)
        self.assertTrue(ordered['barrier_on_every_static_path'])
        self.assertFalse(ordered['runtime_synchronization_verified'])
        decoder=Cs(CS_ARCH_X86,CS_MODE_64); decoder.detail=True
        imports_by_entry={}
        for entry in (0x2be510,0x2bec70):
            names=[]
            for ins in decoder.disasm(bytes.fromhex(functions[entry]['code_hex']),entry):
                if ins.group(CS_GRP_CALL) and ins.operands[0].type==X86_OP_MEM and ins.reg_name(ins.operands[0].mem.base)=='rip':
                    target=ins.address+ins.size+ins.operands[0].mem.disp
                    names.append(fixture['imports'].get(hex(target)))
            imports_by_entry[entry]=names
        self.assertIn('_Thrd_join',imports_by_entry[0x2be510])
        self.assertFalse(set(imports_by_entry[0x2bec70]) & {'_Thrd_join','WaitForSingleObject','WaitForMultipleObjects'})
        # Thread-ID zero and self-join failure paths bypass the join; neither
        # this conditional shutdown nor polling is universal synchronization.
        joined=analyze_barrier(functions[0x2be510],0x2be53d,0x2be56d)
        self.assertFalse(joined['barrier_on_every_static_path'])
        self.assertEqual(set(joined['bypass_exit_rvas']),{'0x2be5b9','0x2be5cf'})
        self.assertFalse(joined['runtime_synchronization_verified'])
        originals=json.loads((Path(__file__).parent/'fixtures/engine_call_originals.json').read_text())['fixtures']
        frame=next(r for r in originals if r['game']=='ysxpn' and r['begin']==0x761520)
        image=bytearray(frame['end']); image[frame['begin']:frame['end']]=bytes.fromhex(frame['code_hex'])
        class FrameFamily:
            def contiguous(self,at):
                return frame['begin'],frame['end']
        fn=inspect_function(bytes(image),[(frame['begin'],frame['end'])],FrameFamily(),frame['begin'],capstone_decoder(bytes(image)))
        gate=analyze_barrier(fn,0x76173d,0x76176f)
        self.assertTrue(gate['barrier_on_every_static_path'])
        self.assertFalse(gate['runtime_synchronization_verified'])

    @private_evidence
    def test_original_ys_and_daybreak_contrasts_keep_build_differences(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/engine_ownership_contrasts.json').read_text())
        for row in fixture['fixtures']:
            result=analyze_aliases(row['function'],row['watches'],row['receiver_hypothesis_rva'])
            observed={(int(e['rva'],16),e['operand_bytes']) for e in result['effects'] if e['write']}
            self.assertEqual(observed,{tuple(pair) for pair in row['expected_writes']},row['name'])
            self.assertFalse(result['runtime_profile_accepted'])
            # Applying the Ys slot assumptions to a Daybreak shutdown body
            # yields no known writer, rather than relabeling its other members.
            if row['name'].startswith('daybreak'):
                root=row['receiver_hypothesis_rva']
                changed=analyze_aliases(row['function'],[(root+0x480,16)],root)
                self.assertFalse(changed['effects'])
                self.assertFalse(changed['lifetime_verified'])

    @private_evidence
    def test_independent_original_scene_writers(self):
        fixture = json.loads((Path(__file__).parent/'fixtures/engine_ownership_originals.json').read_text())
        for row in fixture['fixtures']:
            result = analyze_aliases(row['function'], [(0xd2a970,8),(0xd2a978,8),(0xd2a280,8)], row.get('receiver_hypothesis_rva'))
            observed = {(int(effect['rva'],16),effect['operand_bytes']) for effect in result['effects'] if effect['write']}
            self.assertEqual(observed, {tuple(pair) for pair in row['expected_writes']}, row['name'])
            self.assertFalse(result['runtime_profile_accepted'])
            self.assertFalse(result['lifetime_verified'])
            self.assertFalse(result['complete_producer_coverage'])

    def test_branch_alias_union_and_partial_register_invalidation(self):
        # One branch retains RCX in RBX; the other clears EBX. Both reach write.
        row=original_function('488bd985d2740233db48894310c3')
        effects=analyze_aliases(row,[(0x1010,8)],0x1000)['effects']
        self.assertEqual(len(effects),1)
        self.assertTrue(effects[0]['ambiguous'])
        self.assertEqual(effects[0]['address_rvas'],['0x1010'])
        row=original_function('488bd983c30848894310c3')
        self.assertFalse(analyze_aliases(row,[(0x1018,8)],0x1000)['effects'])

    def test_calls_clobber_volatile_aliases_and_preserve_nonvolatile(self):
        row=original_function('488bd9e8000000004889411048894310c3')
        result=analyze_aliases(row,[(0x1010,8)],0x1000)
        self.assertEqual(len(result['effects']),1)
        self.assertIn('[rbx',result['effects'][0]['instruction'])
        self.assertEqual(result['escapes'][0]['register_addresses'],{'rcx':['0x1000']})

    def test_rip_address_transfer_and_index_refusal(self):
        row=original_function('488d1df90e00004889431048890453c3')
        result=analyze_aliases(row,[(0x1010,8)])
        self.assertEqual(len(result['effects']),1)
        self.assertEqual(result['effects'][0]['address_rvas'],['0x1010'])
        self.assertTrue(any('index range' in r['reason'] for r in result['unresolved']))

    def test_root_load_tracks_members_arguments_spills_and_return(self):
        row = original_function('488b1df90e0000488bcb488d9398000000488b839800000048898398000000e85c000000'
                                '488981980000004889839800000048895c2408488b44240848898898000000488bc3c3')
        result = analyze_aliases(row, [(0x1000, 8)], root_slot=0x1000, root_watches=[(0x98, 8)])
        self.assertEqual([(effect['rva'], effect['address_rvas']) for effect in result['effects']], [('0x100', ['0x1000'])])
        root = result['root_pointee']
        self.assertEqual(root['loads'], [dict(rva='0x100', code_hex='488b1df90e0000', destination='rbx')])
        effects = [(effect['rva'], effect['address_taken'], effect['read'], effect['write']) for effect in root['effects']]
        self.assertEqual(effects, [('0x10a', True, False, False), ('0x111', False, True, False),
                                   ('0x118', False, False, True), ('0x12b', False, False, True)])
        call, spill, returned = root['escapes']
        self.assertEqual((call['rva'], call['target_rva'], call['kind']), ('0x11f', '0x180', 'argument'))
        self.assertEqual(call['register_offsets'], {'rcx': ['0x0'], 'rdx': ['0x98']})
        self.assertEqual(call['ambiguous_registers'], [])
        self.assertEqual((spill['rva'], spill['kind'], spill['stored_offsets']), ('0x132', 'store', ['0x0']))
        self.assertEqual((returned['rva'], returned['kind'], returned['register_offsets']), ('0x146', 'return', {'rax': ['0x0']}))
        self.assertFalse(result['runtime_profile_accepted'])
        self.assertFalse(result['lifetime_verified'])

    def test_root_load_requires_exact_width_and_preserves_ambiguous_paths(self):
        for code in ('488d1df90e0000', '8b1dfa0e0000', '64488b1df80e0000', '488b1d010f0000'):
            with self.subTest(code=code):
                row = original_function(code + '48894310c3')
                root = analyze_aliases(row, [], root_slot=0x1000, root_watches=[(0x10, 8)])['root_pointee']
                self.assertEqual(root['loads'], [])
                self.assertEqual(root['effects'], [])
        row = original_function('488b1df90e000085d2740233db48894310674889431048890413c3')
        checked = analyze_aliases(row, [], root_slot=0x1000, root_watches=[(0x10, 8)])['root_pointee']
        effect, = checked['effects']
        self.assertEqual((effect['rva'], effect['member_offsets'], effect['ambiguous']), ('0x10d', ['0x10'], True))
        self.assertEqual([row['rva'] for row in checked['unresolved']], ['0x10d', '0x111', '0x116'])
        for slot, watches in ((0x1001, [(0, 8)]), (None, [(0, 8)]), (0x1000, []),
                              (0x1000, [(0, 0)]), (0x1000, [(0, 8), (0, 8)])):
            with self.subTest(slot=slot, watches=watches), self.assertRaises(ValueError):
                analyze_aliases(row, [], root_slot=slot, root_watches=watches)

    def test_root_reader_discovery_distinguishes_loads_and_scopes_rejections(self):
        slot = 0x800
        forms = ((0x100, b'\x48\x8b\x1d', b'', b'\xc3'), (0x120, b'\x48\x89\x1d', b'', b'\xc3'),
                 (0x140, b'\x8b\x1d', b'', b'\xc3'), (0x160, b'\x48\x83\x3d', b'\0', b'\xc3'),
                 (0x180, b'\x48\x8b\x1d', b'', b'\xc3'), (0x1a0, b'\x48\x8b\x1d', b'', b'\xff\xe0'))
        image, sections, families = root_reader_image(slot, forms, unregistered=(0x180,))
        decode = capstone_decoder(image)
        selected, scope = discover_root_readers(image, sections, families, slot, decode)
        self.assertEqual([row['walk']['function_rva'] for row in selected], ['0x100'])
        self.assertEqual(scope['readers'], [dict(entry_rva='0x100', load_rvas=['0x100'])])
        self.assertEqual([row['entry_rva'] for row in scope['other_references']], ['0x120', '0x140', '0x160'])
        self.assertTrue(any(row.get('rva') == '0x180' for row in scope['rejected']))
        self.assertTrue(any(row.get('entry_rva') == '0x1a0' and row['reason'] == 'incomplete static walk'
                            for row in scope['rejected']))
        _, narrowed = discover_root_readers(image, sections, families, slot, decode, (0x100, 0x140))
        self.assertEqual(narrowed['readers'], scope['readers'])
        self.assertEqual(narrowed['other_references'], scope['other_references'][:1])
        self.assertEqual(narrowed['rejected'], [])
        self.assertEqual(narrowed['outside_range'], len(scope['rejected']) + 2)
        with self.assertRaisesRegex(ValueError, 'entry range leaves'):
            discover_root_readers(image, sections, families, slot, decode, (slot, 0x100))

    def test_root_reader_discovery_requires_an_explicit_range_above_the_bound(self):
        slot = 0x800
        forms = [(0x100 + index * 16, b'\x48\x8b\x1d', b'', b'\xc3') for index in range(65)]
        image, sections, families = root_reader_image(slot, forms)
        decode = capstone_decoder(image)
        with self.assertRaisesRegex(ValueError, 'Found 65 complete root readers'):
            discover_root_readers(image, sections, families, slot, decode)
        selected, scope = discover_root_readers(image, sections, families, slot, decode, (0x100, 0x500))
        self.assertEqual(len(selected), 64)
        self.assertEqual(scope['outside_range'], 1)

    @private_evidence
    def test_original_audio_paths_and_inline_renderer_accounting(self):
        from pn_audio_child_originals_tests import AUDIO_ROOT, CAPP_START, CAST_CONSUMER, originals as audio_originals
        from texture_interface_release_originals_tests import TAILS, originals as texture_originals

        _, bodies = audio_originals()
        options = dict(root_slot=AUDIO_ROOT, root_watches=[(0x98, 8)])
        startup = analyze_aliases(bodies[CAPP_START], [], **options)['root_pointee']
        self.assertEqual([load['rva'] for load in startup['loads']], ['0x221262'])
        self.assertEqual(startup['effects'], [])
        escape, = startup['escapes']
        self.assertEqual((escape['rva'], escape['target_rva'], escape['register_offsets']),
                         ('0x221269', '0x785650', {'rcx': ['0x0']}))
        cast = analyze_aliases(bodies[CAST_CONSUMER], [], **options)['root_pointee']
        self.assertEqual([load['rva'] for load in cast['loads']], ['0x8283f3'])
        self.assertEqual([(row['rva'], row['member_offsets']) for row in cast['effects']], [('0x8283fa', ['0x98'])])
        self.assertEqual(cast['escapes'], [])

        for game, row in texture_originals().items():
            with self.subTest(game=game):
                spec = TAILS[game]
                fixture, = row['frozen']['fixtures']
                result = analyze_aliases(fixture['function'], [], root_slot=spec.root, root_watches=[(spec.counter, 8)])
                provenance = result['root_pointee']
                if game == 'horizon':
                    self.assertEqual(provenance['effects'], [])
                    continue
                self.assertEqual(len(provenance['loads']), 1)
                effect, = provenance['effects']
                self.assertTrue(effect['locked'] and effect['read'] and effect['write'])
                self.assertEqual(effect['member_offsets'], [hex(spec.counter)])
                self.assertFalse(result['complete_producer_coverage'])

    def test_loop_alternative_bound_terminates_without_lifetime_claim(self):
        row=original_function('4883c10885d275f8488901c3')
        result=analyze_aliases(row,[(0x1008,8)],0x1000)
        self.assertLess(result['fixed_point_steps'],100)
        self.assertTrue(result['unresolved'])
        self.assertFalse(result['lifetime_verified'])

    @private_evidence
    def test_original_vector_writer_and_supported_widths(self):
        for prefix,opcode,width in [('66','7f',16),('f3','7f',16),('','29',16),('66','29',16),('f3','11',4),('f2','11',8),('','11',16)]:
            code=bytes.fromhex(prefix+'0f'+opcode+'05'+'00000000')
            effect=reference(code,0,len(code))
            self.assertEqual((effect['operation'],effect['operand_bytes'],effect['target_rva']),('write',width,len(code)))
            self.assertIsNone(reference(code,0,len(code)-1))
        for code in ('0f7f0500000000','f20f7f0500000000','f30f290500000000','f348890500000000'):
            raw=bytes.fromhex(code)
            self.assertIsNone(reference(raw,0,len(raw)))
        fixture=json.loads((Path(__file__).parent/'fixtures/engine_ownership_originals.json').read_text())
        row=next(r for r in fixture['fixtures'] if r['name']=='pn-static-capp-initializer')['function']
        start=int(row['walk']['function_rva'],16)
        image=bytes(start)+bytes.fromhex(row['code_hex'])
        effect=reference(image,0x21f0d6,len(image))
        self.assertEqual((effect['target_rva'],effect['operand_bytes'],effect['operation']),(0xd2a970,16,'write'))
        # The controller root lies in the upper half of the SIMD store. Exact
        # target matching misses it; watched ranges preserve the overlapping write.
        image=bytearray(0xd2a990)
        end=int(row['walk']['end_rva'],16)
        image[start:end]=bytes.fromhex(row['code_hex'])
        class OriginalFamily:
            def contiguous(self,at):
                return start,end
        decode=capstone_decoder(bytes(image))
        exact=trace_references(bytes(image),[(start,end)],OriginalFamily(),[0xd2a978],decode)
        watched=trace_references(bytes(image),[(start,end)],OriginalFamily(),[],decode,[(0xd2a978,8)])
        self.assertFalse(exact['functions'])
        sites=[site for f in watched['functions'] for site in f['sites']]
        self.assertEqual([(s['rva'],s['operation']) for s in sites],[('0x21f0d6','write')])

    def test_missing_receiver_and_tampered_or_incomplete_evidence_refused(self):
        row=original_function('488bd948894310c3')
        self.assertFalse(analyze_aliases(row,[(0x1010,8)])['effects'])
        for mutate in (lambda r:r['walk'].update(complete_static_walk=False),
                       lambda r:r.update(code_hex='90'+r['code_hex'][2:]),
                       lambda r:r['instructions'][0].update(size=1),
                       lambda r:r['walk']['edges'].pop(),
                       lambda r:r['instructions'].pop()):
            altered=copy.deepcopy(row); mutate(altered)
            with self.assertRaises(ValueError):
                analyze_aliases(altered,[(0x1010,8)],0x1000)
        for watches in ([],[(True,8)],[(0,0)],[(0x8000000,1)]):
            with self.assertRaises(ValueError):
                analyze_aliases(row,watches)


if __name__=='__main__':
    unittest.main()
