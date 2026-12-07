"""Replay scoped renderer accounting initialization and additive paths offline."""
from dataclasses import dataclass
import hashlib
from itertools import product
import json
from pathlib import Path
import struct
import unittest

from daybreak1_framework_timing_originals_tests import dominates
from horizon_framework_timing_originals_tests import instructions_on_routes
from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RETURN, STACK, emulator, store, value
from pn_meshbatch_worker_originals_tests import pointer_words
from publication_fixtures import private_evidence
from run_game_tests import select_profile
from sky_window_size_originals_tests import decode


@dataclass(frozen=True)
class AccountingSites:
    base_call: int
    table_load: int
    publication: int
    clear: int
    receiver: int
    zero: int
    producer_receiver: int


SITES = {
    'daybreak1': AccountingSites(0x3f4171, 0x3f4176, 0x3f4257, 0x400901, 0x40077a, 0x40078c, 0x46040a),
    'daybreak2': AccountingSites(0x57b3d5, 0x57b3da, 0x57b4bb, 0x58945b, 0x5892df, 0x5892f1, 0x5f5e0a),
    'horizon': AccountingSites(0x72f059, 0x72f060, 0x62f220, 0x67dd74, 0x67dc24, 0x67dc31, 0x7322ae),
    'kyoto': AccountingSites(0x4eb0ce, 0x4eb0d3, 0x4eb22f, 0x4f8abd, 0x4f882f, 0x4f8841, 0x57434c),
    'sky1': AccountingSites(0x481292, 0x481297, 0x4813d0, 0x483ebf, 0x483d2a, 0x483d3c, 0x5083ba),
    'sky2': AccountingSites(0x5ad02e, 0x5ad033, 0x5ad18e, 0x5aed6d, 0x5aeadf, 0x5aeaf1, 0x63cd1c),
    'ysx': AccountingSites(0x6c0d2d, 0x6c0d32, 0x6c0e13, 0x6ee69a, 0x6ee53f, 0x6ee551, 0x72beca),
    'ysxpn': AccountingSites(0x7748b1, 0x7748b6, 0x774997, 0x79ff49, 0x79fdef, 0x79fe01, 0x7e761a),
}
FIXTURE = Path(__file__).parent / 'fixtures/renderer_accounting_originals.json'
TRIPLET_FIXTURE = Path(__file__).parent / 'fixtures/renderer_accounting_triplets_originals.json'
RENDERER, COPIED = 0x203000000, 0x204000000
COUNTER_VALUES = (0, 1, 0x80000000, 0xffffffff)


def originals():
    data = json.loads(FIXTURE.read_bytes())
    if (data['format'], data['version'], data['profiles'].keys()) != (
            'fdkss.renderer-accounting-originals', 1, SITES.keys()):
        raise ValueError('Unexpected renderer accounting originals')
    for game, item in data['profiles'].items():
        if item['frozen']['executable_sha256'] != select_profile(game, 'core-lifecycle')['sha256']:
            raise ValueError(f'Unexpected renderer build pin for {game}')
    return data['profiles']


def functions(item):
    return {row['entry']: row['function'] for row in item['frozen']['fixtures']}


def signed_dword(n):
    return n if n < 2**31 else n - 2**32


def triplet_originals():
    data = json.loads(TRIPLET_FIXTURE.read_bytes())
    if (data['format'], data['version'], data['profiles'].keys()) != (
            'fdkss.renderer-accounting-triplets-originals', 1, SITES.keys()):
        raise ValueError('Unexpected renderer accounting triplet originals')
    return data['profiles']


class RendererAccountingOriginals(unittest.TestCase):
    def assert_register_kept(self, body, rows, start, stop, register):
        variants = {'rbx': ('rbx', 'ebx', 'bx', 'bl'), 'rsi': ('rsi', 'esi', 'si', 'sil'),
                    'rdi': ('rdi', 'edi', 'di', 'dil')}[register]
        self.assertTrue(dominates(body, start, stop))
        for at in instructions_on_routes(body, start, stop) - {start, stop}:
            ins = rows[at]
            writes = {ins.reg_name(reg) for reg in ins.regs_access()[1]}
            self.assertTrue(writes.isdisjoint(variants), f'{at:#x} changes {register}')

    @private_evidence
    def test_original_typed_publication_and_counter_initialization(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        for game, item in originals().items():
            with self.subTest(game=game):
                spec = SITES[game]
                frozen = item['frozen']
                bodies = functions(item)
                rows = {entry: decode(cs, body) for entry, body in bodies.items()}
                self.assertTrue(all(body['walk']['complete_static_walk'] for body in bodies.values()))

                def rip_target(ins):
                    op, = [op.mem for op in ins.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
                    return ins.address + ins.size + op.disp

                startup = rows[item['startup']]
                table_owner = rows[0x72f050] if game == 'horizon' else startup
                self.assertEqual(rip_target(table_owner[spec.table_load]), item['table'])
                table_store = table_owner[spec.table_load + table_owner[spec.table_load].size]
                self.assertEqual((table_store.mnemonic, table_store.op_str), ('mov', 'qword ptr [rbx], rax'))
                self.assertEqual((table_owner[spec.base_call].mnemonic, table_owner[spec.base_call].op_str),
                                 ('call', hex(item['base_ctor'])))
                publish = startup[spec.publication]
                self.assertEqual(rip_target(publish), item['root'])
                self.assertEqual(publish.reg_name(publish.operands[1].reg), 'rax' if game == 'horizon' else 'rbx')
                words = {at - frozen['preferred_image_base']: raw for at, raw in pointer_words(frozen)}
                self.assertIn(item['table'], words)
                if game == 'horizon':
                    self.assertEqual((startup[0x62f216].mnemonic, startup[0x62f216].op_str), ('call', '0x72f050'))
                    self.assertEqual((startup[0x62f21b].mnemonic, startup[0x62f21b].op_str), ('jmp', '0x62f220'))
                    self.assertEqual((table_owner[0x72f13b].mnemonic, table_owner[0x72f13b].op_str), ('mov', 'rax, rbx'))
                else:
                    walked = instructions_on_routes(bodies[item['startup']], table_store.address, spec.publication)
                    self.assertIn(spec.publication, walked)
                    for at in walked - {table_store.address, spec.publication}:
                        self.assertNotIn('rbx', {startup[at].reg_name(r) for r in startup[at].regs_access()[1]})

                base_ctor = rows[item['base_ctor']]
                clear = base_ctor[spec.clear]
                receiver = clear.reg_name(clear.operands[0].mem.base)
                source = clear.reg_name(clear.operands[1].reg)
                self.assertEqual((clear.mnemonic, clear.operands[0].size, clear.operands[0].mem.disp),
                                 ('mov', 8, item['offset']))
                self.assertEqual(base_ctor[spec.receiver].op_str, receiver + ', rcx')
                self.assertEqual(base_ctor[spec.zero].mnemonic, 'xor')
                self.assertEqual(base_ctor[spec.zero].op_str, ', '.join(('e' + source[1:],) * 2))
                self.assert_register_kept(bodies[item['base_ctor']], base_ctor, spec.receiver, spec.clear, receiver)
                self.assert_register_kept(bodies[item['base_ctor']], base_ctor, spec.zero, spec.clear, source)

    @private_evidence
    def test_packaged_read_profile_matches_own_original_body_pins_and_extent(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from inspect_renderer_accounting import binding

        extents = {'daybreak1': 0x3f4160, 'daybreak2': 0x57b3c4, 'horizon': 0x62f200,
                   'kyoto': 0x4eb0bd, 'sky1': 0x481281, 'sky2': 0x5ad01d, 'ysx': 0x6c0d1c, 'ysxpn': 0x7748a0}
        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.detail = True
        for game, item in originals().items():
            with self.subTest(game=game):
                own = binding(select_profile(game, 'core-lifecycle'))
                self.assertEqual([int(own[key], 16) for key in ('root_rva', 'primary_table_rva', 'counter_offset')],
                                 [item['root'], item['table'], item['offset']])
                bodies = functions(item)
                startup = decode(decoder, bodies[item['startup']])
                self.assertEqual(startup[extents[game]].operands[1].imm, own['renderer_bytes'])
                expected = {entry: (len(bytes.fromhex(body['code_hex'])), body['walk']['body_sha256'])
                            for entry, body in bodies.items()}
                if game == 'horizon':
                    copy, = item['frozen']['leaf_sequences']
                    for code in (item['positive_dispatch'], copy):
                        expected[code['entry']] = (len(bytes.fromhex(code['code_hex'])), code['body_sha256'])
                self.assertEqual({int(pin['rva'], 16): (pin['bytes'], pin['sha256']) for pin in own['originals']}, expected)

    @private_evidence
    def test_signed_increment_body_is_pinned_to_its_renderer_receiver(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RSI

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        for game, item in originals().items():
            if game == 'horizon':
                continue
            body = functions(item)[item['producer']]
            rows = decode(cs, body)
            at = item['producer_site']
            origin = SITES[game].producer_receiver
            self.assertEqual(rows[origin].op_str, 'rsi, rcx')
            self.assert_register_kept(body, rows, origin, at, 'rsi')
            self.assertEqual([(rows[pc].mnemonic, rows[pc].op_str) for pc in (at - 6, at - 3, at)], [
                ('movsxd', 'rdi, eax'), ('mov', 'rcx, rdi'),
                ('lock add', f'qword ptr [rsi + {item["offset"]:#x}], rcx'),
            ])
            frozen = item['frozen']
            base = frozen['preferred_image_base']
            counter = RENDERER + item['offset']
            for amount in COUNTER_VALUES:
                with self.subTest(game=game, amount=amount):
                    machine = emulator(frozen, {item['producer']: body}, (item['producer'],))
                    machine.mem_map(counter & ~0xfff, 0x1000)
                    store(machine, counter - 8, 23)
                    store(machine, counter, 17)
                    store(machine, counter + 8, 29)
                    machine.reg_write(UC_X86_REG_RAX, amount)
                    machine.reg_write(UC_X86_REG_RSI, RENDERER)
                    bounded_run(machine, base + at - 6, base + at + rows[at].size)
                    self.assertEqual([value(machine, counter + d) for d in (-8, 0, 8)],
                                     [23, (17 + signed_dword(amount)) % 2**64, 29])

    @private_evidence
    def test_horizon_anchored_selector_and_slot_36_copy(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from unicorn.x86_const import UC_X86_REG_R8, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RSP

        item = originals()['horizon']
        frozen = item['frozen']
        base = frozen['preferred_image_base']
        route = item['positive_dispatch']
        raw = bytes.fromhex(route['code_hex'])
        self.assertEqual((route['entry'], route['end'], route['registered']), (0x67ffe0, 0x680012, False))
        self.assertEqual((len(raw), hashlib.sha256(raw).hexdigest()), (0x32, route['body_sha256']))
        body = functions(item)[item['producer']]
        call = route['call_rva']
        start = item['producer']
        self.assertEqual(bytes.fromhex(body['code_hex'])[call - start:call - start + 5].hex(), route['call_hex'])
        self.assertEqual(call + 5 + int.from_bytes(bytes.fromhex(route['call_hex'])[1:], 'little', signed=True), route['entry'])
        self.assertEqual(bytes.fromhex(route['call_hex'])[0], 0xe8)
        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.detail = True
        rows = decode(decoder, body)
        self.assertEqual(rows[SITES['horizon'].producer_receiver].op_str, 'rdi, rcx')
        self.assert_register_kept(body, rows, SITES['horizon'].producer_receiver, call, 'rdi')
        self.assertEqual([(rows[at].mnemonic, rows[at].op_str) for at in (call - 8, call - 5, call - 3)], [
            ('mov', 'r8d, eax'), ('xor', 'edx, edx'), ('mov', 'rcx, rdi'),
        ])
        copy, = frozen['leaf_sequences']
        self.assertEqual((copy['entry'], copy['end_rva'], 0xb6b008 - 0xb6aee8), (0x67f110, 0x67f134, 36 * 8))
        words = dict(pointer_words(frozen))
        self.assertEqual(int.from_bytes(words[base + 0xb6b008], 'little'), base + copy['entry'])
        counter = RENDERER + item['offset']
        for selector, amount in product((0, 1, 2, 3, 0xffffffff), COUNTER_VALUES):
            with self.subTest(selector=selector, amount=amount):
                machine = emulator(frozen, {start: body}, (start,), [
                    (base + route['entry'], raw), (base + copy['entry'], bytes.fromhex(copy['code_hex']))])
                machine.mem_map(counter & ~0xfff, 0x1000)
                machine.mem_map(COPIED, 0x1000)
                set_stack(machine)
                expected = [17, 23, 29]
                for i, initial in enumerate(expected):
                    store(machine, counter + i*8, initial)
                if selector < 3:
                    expected[selector] = (expected[selector] + signed_dword(amount)) % 2**64
                machine.reg_write(UC_X86_REG_RCX, RENDERER)
                machine.reg_write(UC_X86_REG_RDX, selector)
                machine.reg_write(UC_X86_REG_R8, amount)
                bounded_run(machine, base + route['entry'], RETURN)
                machine.reg_write(UC_X86_REG_RSP, STACK + 0xff8)
                machine.reg_write(UC_X86_REG_RCX, RENDERER)
                machine.reg_write(UC_X86_REG_RDX, COPIED)
                bounded_run(machine, base + copy['entry'], RETURN)
                self.assertEqual([value(machine, counter+8*i) for i in range(3)], expected)
                self.assertEqual([value(machine, COPIED+8*i) for i in range(3)], expected)

    @private_evidence
    def test_three_qwords_are_zeroed_by_each_owned_base_constructor(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_OP_REG
        from unicorn.x86_const import UC_X86_REG_RBX, UC_X86_REG_RDI, UC_X86_REG_RSI

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        registers = {'rbx': UC_X86_REG_RBX, 'rdi': UC_X86_REG_RDI, 'rsi': UC_X86_REG_RSI}
        triplets = triplet_originals()
        for game, parent in originals().items():
            with self.subTest(game=game):
                item = triplets[game]
                frozen = item['frozen']
                previous = parent['frozen']
                spec = SITES[game]
                entry = parent['base_ctor']
                self.assertEqual(frozen['executable_sha256'], previous['executable_sha256'])
                body, = frozen['fixtures']
                self.assertEqual((body['entry'], body['function']), (entry, functions(parent)[entry]))
                body = body['function']
                rows = decode(cs, body)
                first = rows[spec.clear]
                receiver = first.reg_name(first.operands[0].mem.base)
                source = first.reg_name(first.operands[1].reg)
                offset = item['offset']
                self.assertEqual(offset, parent['offset'])
                end = spec.clear
                for index in range(3):
                    ins = rows[end]
                    dest, zero = ins.operands
                    self.assertEqual((ins.mnemonic, dest.type, dest.size, dest.mem.disp), ('mov', X86_OP_MEM, 8, offset + index * 8))
                    self.assertEqual((dest.mem.index, ins.reg_name(dest.mem.base), zero.type, ins.reg_name(zero.reg)),
                                     (0, receiver, X86_OP_REG, source))
                    end += ins.size
                last_clear = ins.address
                self.assert_register_kept(body, rows, spec.receiver, last_clear, receiver)
                self.assert_register_kept(body, rows, spec.zero, last_clear, source)

                machine = emulator(frozen, {entry: body}, (entry,))
                field = RENDERER + offset
                machine.mem_map(field & ~0xfff, 0x1000)
                for delta, initial in zip((-8, 0, 8, 16, 24), (19, 23, 29, 31, 37)):
                    store(machine, field + delta, initial)
                machine.reg_write(registers[receiver], RENDERER)
                machine.reg_write(registers[source], 0)
                base = frozen['preferred_image_base']
                bounded_run(machine, base + spec.clear, base + end)
                self.assertEqual([value(machine, field + delta) for delta in (-8, 0, 8, 16, 24)], [19, 0, 0, 0, 37])

    @private_evidence
    def test_each_exact_render_device_slot_copies_three_unsigned_words(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64, CS_AC_READ, CS_AC_WRITE
        from capstone.x86_const import X86_OP_MEM
        from inspect_renderer_accounting import binding
        from unicorn.x86_const import UC_X86_REG_RCX, UC_X86_REG_RDX

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        previous = originals()
        for game, item in triplet_originals().items():
            with self.subTest(game=game):
                frozen = item['frozen']
                self.assertEqual(frozen['executable_sha256'], previous[game]['frozen']['executable_sha256'])
                base = frozen['preferred_image_base']
                words = {at - base: raw for at, raw in pointer_words(frozen)}
                table, slot, entry, offset = (item[key] for key in ('table', 'slot', 'entry', 'offset'))
                locator = int.from_bytes(words[table - 8], 'little') - base
                signature, displacement, constructor, descriptor, _, own = struct.unpack('<6I',
                    b''.join(words[locator + i] for i in range(0, 24, 8)))
                self.assertEqual((signature, displacement, constructor, own), (1, 0, 0, locator))
                name = b''.join(words[descriptor + 16 + i] for i in (0, 8, 16)).split(b'\0')[0]
                self.assertEqual(name, b'.?AVRenderDevice@fdk@@')
                word = table + slot * 8
                self.assertEqual(int.from_bytes(words[word], 'little') - base, entry)
                leaf, = frozen['leaf_sequences']
                self.assertEqual(leaf['entry'], entry)
                self.assertEqual(leaf['anchors'], [dict(kind='pointer-word', rva=hex(word), code_hex=words[word].hex())])
                raw = bytes.fromhex(leaf['code_hex'])
                self.assertEqual(hashlib.sha256(raw).hexdigest(), leaf['body_sha256'])
                own = binding(select_profile(game, 'core-lifecycle'), qwords=3)
                self.assertEqual((own['qword_count'], int(own['counter_offset'], 16)), (3, offset))
                self.assertIn(dict(role='counter-copy', rva=hex(entry), bytes=len(raw), sha256=leaf['body_sha256']),
                              own['originals'])
                instructions = list(cs.disasm(raw, entry))
                self.assertEqual((instructions[-1].mnemonic, instructions[-1].address + instructions[-1].size),
                                 ('ret', leaf['end_rva']))
                self.assertTrue(all(ins.mnemonic == 'mov' or ins.mnemonic == 'nop' and not ins.operands
                                    for ins in instructions[:-1]))
                effects = [(ins.reg_name(op.mem.base), op.mem.disp, op.size, op.access) for ins in instructions
                           for op in ins.operands if op.type == X86_OP_MEM]
                self.assertEqual([e for e in effects if e[3] == CS_AC_READ], [('rcx', offset + 8 * i, 8, CS_AC_READ) for i in range(3)])
                self.assertEqual([e for e in effects if e[3] == CS_AC_WRITE], [('rdx', 8 * i, 8, CS_AC_WRITE) for i in range(3)])

                body, = frozen['fixtures']
                field = RENDERER + offset
                for source in ((7, 11, 13), (0, 2**63, 2**64 - 1), (2**64 - 1, 0, 2**31)):
                    machine = emulator(frozen, {body['entry']: body['function']}, (body['entry'],), [(base + entry, raw)])
                    machine.mem_map(field & ~0xfff, 0x1000)
                    machine.mem_map(COPIED, 0x1000)
                    copied = COPIED + 96
                    deltas = (-8, 0, 8, 16, 24)
                    source_words = (31, *source, 37)
                    for delta, original, prior in zip(deltas, source_words, (19, 23, 29, 41, 43)):
                        store(machine, field + delta, original)
                        store(machine, copied + delta, prior)
                    set_stack(machine)
                    machine.reg_write(UC_X86_REG_RCX, RENDERER)
                    machine.reg_write(UC_X86_REG_RDX, copied)
                    bounded_run(machine, base + entry, RETURN)
                    self.assertEqual([value(machine, field + delta) for delta in deltas], list(source_words))
                    self.assertEqual([value(machine, copied + delta) for delta in deltas], [19, *source, 43])


if __name__ == '__main__':
    unittest.main()
