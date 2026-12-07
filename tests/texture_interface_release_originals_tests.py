"""Replay the eight selected TextureDX11 interface release prefixes with inert calls."""
from dataclasses import dataclass
import hashlib
from itertools import product
import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))

from freeze_engine_evidence import fixed_rcx_tail_target
from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import emulator, store, value
from pn_meshbatch_worker_originals_tests import pointer_words
from publication_fixtures import private_evidence
from run_game_tests import select_profile
from sky_window_size_originals_tests import decode


@dataclass(frozen=True)
class ReleaseLayout:
    first: int
    count: int
    prefix_end: int
    calls: tuple
    first_condition: bool = True

    @property
    def array(self):
        return self.first + 16

    @property
    def capacity(self):
        return (self.count - self.array) // 8


LAYOUTS = {
    'sky1': ReleaseLayout(0x58, 0xc8, 0x5055a3, (0x505559, 0x50556c, 0x505592)),
    'sky2': ReleaseLayout(0x60, 0xd0, 0x6399d3, (0x639989, 0x63999c, 0x6399c2)),
    'ysx': ReleaseLayout(0x58, 0xc8, 0x728843, (0x7287f9, 0x72880c, 0x728832)),
    'ysxpn': ReleaseLayout(0x58, 0xc8, 0x7e3f63, (0x7e3f19, 0x7e3f2c, 0x7e3f52)),
    'daybreak1': ReleaseLayout(0x40, 0xb0, 0x45d403, (0x45d3b3, 0x45d3c6, 0x45d3f2), first_condition=False),
    'daybreak2': ReleaseLayout(0x50, 0xc0, 0x5f2623, (0x5f25d3, 0x5f25e6, 0x5f2612), first_condition=False),
    'kyoto': ReleaseLayout(0x60, 0xd0, 0x571393, (0x571349, 0x57135c, 0x571382)),
    'horizon': ReleaseLayout(0x58, 0xc8, 0x731173, (0x731129, 0x73113c, 0x731162)),
}
FIXTURE = Path(__file__).parent / 'fixtures/texture_interface_release_originals.json'
TEXTURE, INTERFACES, INERT_RELEASE = 0x200000000, 0x201000000, 0x202000000
RENDERER, POOL = 0x203000000, 0x204000000
TAIL_FIXTURE = FIXTURE.with_name('texture_deletion_tail_originals.json')


@dataclass(frozen=True)
class DeletionTail:
    root: int
    counter: int
    amount: int
    fallback: int
    size: int | None = None
    pool_root: int | None = None
    pool_delete: int | None = None


TAILS = {
    'sky1': DeletionTail(0x8ff010, 0xea780, 0x50, 0x5055fa, 0xd0),
    'sky2': DeletionTail(0xc60ea0, 0x358, 0x58, 0x639a63, pool_root=0xc60e78, pool_delete=0x639a59),
    'ysx': DeletionTail(0xd0bbf0, 0xea778, 0x50, 0x72889a, 0xd0),
    'ysxpn': DeletionTail(0xe26960, 0xea780, 0x50, 0x7e3fbb, 0xd0),
    'daybreak1': DeletionTail(0x90ee08, 0xea780, 0x3c, 0x45d45a, 0xb8),
    'daybreak2': DeletionTail(0xa7ec08, 0xea7a8, 0x48, 0x5f267a, 0xc8),
    'kyoto': DeletionTail(0xb6dd88, 0x358, 0x58, 0x571423, pool_root=0xb6dd30, pool_delete=0x571419),
    'horizon': DeletionTail(0xd61450, 0x2bf3a8, 0x50, 0x73118a, 0xd0),
}


def originals():
    data = json.loads(FIXTURE.read_bytes())
    if (data['format'], data['version'], data['profiles'].keys()) != (
            'fdkss.texture-interface-release-originals', 1, LAYOUTS.keys()):
        raise ValueError('Unexpected original texture interface fixture')
    for game, row in data['profiles'].items():
        if row['frozen']['executable_sha256'] != select_profile(game, 'core-lifecycle')['sha256']:
            raise ValueError(f'Unexpected texture executable identity for {game}')
    return data['profiles']


def deletion_tails():
    data = json.loads(TAIL_FIXTURE.read_bytes())
    if (data['format'], data['version'], data['profiles'].keys()) != (
            'fdkss.texture-deletion-tail-originals', 1, TAILS.keys()):
        raise ValueError('Unexpected original texture deletion fixture')
    return data['profiles']


class TextureInterfaceReleaseOriginals(unittest.TestCase):
    @private_evidence
    def test_both_original_slots_and_three_release_sites(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        for game, row in originals().items():
            with self.subTest(game=game):
                spec = LAYOUTS[game]
                evidence = row['frozen']
                base = evidence['preferred_image_base']
                entry = row['entry']
                fixture, = evidence['fixtures']
                self.assertEqual(fixture['entry'], entry)
                self.assertTrue(fixture['function']['walk']['complete_static_walk'])
                self.assertEqual({at - base: int.from_bytes(raw, 'little') - base for at, raw in pointer_words(evidence)}, {
                    row['primary_table']: entry, row['secondary_table']: row['adjustor'],
                })
                thunk, = evidence['tail_thunks']
                self.assertEqual(fixed_rcx_tail_target(bytes.fromhex(thunk['code_hex']), row['adjustor'], 16), entry)
                rows = decode(cs, fixture['function'])
                self.assertTrue(all(site < spec.prefix_end for site in spec.calls))
                self.assertEqual([ins.address for ins in rows.values()
                                  if ins.mnemonic == 'call' and ins.op_str == 'qword ptr [rax + 0x10]'],
                                 list(spec.calls))
                for site, expected in zip(spec.calls, (spec.first, spec.first + 8, spec.array)):
                    clear = rows[site + rows[site].size]
                    self.assertEqual((clear.mnemonic, clear.operands[0].type, clear.operands[0].mem.disp), ('mov', X86_OP_MEM, expected))
                    self.assertEqual(clear.reg_name(clear.operands[1].reg), 'r14')
                guards = [i for i in rows.values() if i.op_str == 'qword ptr [rcx + 0x30], r14']
                self.assertEqual([i.mnemonic for i in guards], ['cmp'] if spec.first_condition else [])
                test_count, = [i for i in rows.values() if i.mnemonic == 'cmp' and i.op_str == f'dword ptr [rbx + {spec.count:#x}], r14d']
                self.assertEqual(rows[test_count.address + test_count.size].operands[0].imm, spec.prefix_end)
                self.assertEqual(spec.capacity, 12)
                table_loads = []
                for ins in rows.values():
                    if ins.address >= spec.calls[0] or ins.mnemonic != 'lea':
                        continue
                    table_loads.extend(ins.address + ins.size + op.mem.disp for op in ins.operands
                                       if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP)
                self.assertEqual(table_loads, [row['primary_table'], row['secondary_table']])

    @private_evidence
    def test_original_primary_and_secondary_entries_release_only_present_selected_slots(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RSP

        for game, row in originals().items():
            spec = LAYOUTS[game]
            frozen = row['frozen']
            base = frozen['preferred_image_base']
            entry, adjustor = row['entry'], row['adjustor']
            body, = frozen['fixtures']
            thunk, = frozen['tail_thunks']
            words = pointer_words(frozen) + [(base + adjustor, bytes.fromhex(thunk['code_hex'])), (INERT_RELEASE, b'\xc3')]
            for secondary, mode in product((False, True), range(4)):
                with self.subTest(game=game, secondary=secondary, mode=mode):
                    uc = emulator(frozen, {entry: body['function']}, (entry,), words)
                    uc.mem_map(TEXTURE, 0x1000)
                    uc.mem_map(INTERFACES, 0x1000)
                    set_stack(uc)
                    count = (0, 3, spec.capacity, spec.capacity)[mode]
                    protected_first = mode == 2 and spec.first_condition
                    data = bytearray([0xa5]) * 0x1000
                    struct.pack_into('<Q', data, 0x30, int(mode == 2))
                    struct.pack_into('<I', data, spec.count, count)
                    slot_offsets = [spec.first, spec.first + 8, *(spec.array + 8 * i for i in range(spec.capacity))]
                    mask = (0b10000, 0b10111, 0x1555, 0x3fff)[mode]
                    selected, expected = {}, []
                    for index, offset in enumerate(slot_offsets):
                        receiver = INTERFACES + 0x40 + 8*index if mask & (1 << index) else 0
                        struct.pack_into('<Q', data, offset, receiver)
                        if receiver:
                            store(uc, receiver, INTERFACES)
                        if receiver and (index != 0 or not protected_first) and index < count + 2:
                            selected[receiver] = offset
                            site = spec.calls[min(index, 2)]
                            expected.append((receiver, site + 3))
                    uc.mem_write(TEXTURE, bytes(data))
                    store(uc, INTERFACES + 0x10, INERT_RELEASE)
                    uc.reg_write(UC_X86_REG_RCX, TEXTURE + (16 if secondary else 0))
                    uc.reg_write(UC_X86_REG_RDX, mode % 2)
                    seen = []

                    def inert_release(machine, _address, _size, _user):
                        receiver = machine.reg_read(UC_X86_REG_RCX)
                        return_at = value(machine, machine.reg_read(UC_X86_REG_RSP)) - base
                        self.assertIn(receiver, selected)
                        self.assertEqual(value(machine, TEXTURE + selected[receiver]), receiver)
                        for previous, _ in seen:
                            self.assertEqual(value(machine, TEXTURE + selected[previous]), 0)
                        seen.append((receiver, return_at))
                        machine.reg_write(UC_X86_REG_RAX, 0x13)

                    uc.hook_add(UC_HOOK_CODE, inert_release, begin=INERT_RELEASE, end=INERT_RELEASE)
                    bounded_run(uc, base + (adjustor if secondary else entry), base + spec.prefix_end)
                    self.assertEqual(seen, expected)
                    struct.pack_into('<Q', data, 0, base + row['primary_table'])
                    struct.pack_into('<Q', data, 0x10, base + row['secondary_table'])
                    for offset in selected.values():
                        struct.pack_into('<Q', data, offset, 0)
                    self.assertEqual(bytes(uc.mem_read(TEXTURE, len(data))), bytes(data))


class TextureDeletionTailOriginals(unittest.TestCase):
    @private_evidence
    def test_original_base_transitions_counter_width_and_deletion_routes(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        saved = deletion_tails()
        for game, release in originals().items():
            with self.subTest(game=game):
                spec = TAILS[game]
                tail = saved[game]
                self.assertEqual(tail['executable_sha256'], release['frozen']['executable_sha256'])
                fixture, = release['frozen']['fixtures']
                rows = decode(cs, fixture['function'])
                after_release = [i for i in rows.values() if i.address >= LAYOUTS[game].prefix_end]
                base_work = after_release
                if game == 'horizon':
                    leaf = tail['base_leaf']
                    raw = bytes.fromhex(leaf['code_hex'])
                    self.assertEqual((leaf['entry_rva'], leaf['end_rva'], leaf['registered']), (0x67dff0, 0x67e03f, False))
                    self.assertEqual((len(raw), hashlib.sha256(raw).hexdigest()), (79, leaf['sha256']))
                    call = rows[leaf['caller_rva']]
                    self.assertEqual((call.address, call.mnemonic, call.op_str, call.bytes.hex()),
                                     (0x731176, 'call', '0x67dff0', leaf['call_hex']))
                    base_work = list(cs.disasm(raw, leaf['entry_rva']))
                    self.assertEqual((base_work[-1].mnemonic, base_work[-1].address + base_work[-1].size),
                                     ('ret', leaf['end_rva']))
                    jumps = [i.operands[0].imm for i in base_work if i.mnemonic.startswith('j')]
                    self.assertEqual(jumps, [0x67e021])
                tables = tail['base_table_words']
                self.assertEqual([row['rtti'] for row in tables], [
                    ['.?AVTexture@fdk@@', 0, 0], ['.?AVTexture@fdk@@', 16, 0],
                    ['.?AVGraphicsResource@fdk@@', 0, 0], ['.?AVResourceBase@fdk@@', 0, 0],
                ])
                lea_targets = [i.address + i.size + op.mem.disp for i in base_work if i.mnemonic == 'lea'
                               for op in i.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
                self.assertEqual(lea_targets, [r['rva'] for r in tables])
                self.assertTrue(all(len(bytes.fromhex(r['code_hex'])) == 8 for r in tables))
                root_reads = [i.address + i.size + op.mem.disp for i in base_work if i.mnemonic == 'mov'
                              for op in i.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
                self.assertEqual(root_reads, [spec.root] + ([spec.pool_root] if spec.pool_root is not None else []))
                add, = [i for i in base_work if i.mnemonic == 'lock add']
                self.assertEqual((add.operands[0].type, add.operands[0].size, add.operands[0].mem.disp),
                                 (X86_OP_MEM, 8, spec.counter))
                source = [i for i in base_work if i.mnemonic == 'mov' and i.op_str.startswith('eax, dword ptr [')]
                self.assertEqual([(i.operands[1].size, i.operands[1].mem.disp) for i in source], [(4, spec.amount)])
                self.assertEqual([i.op_str for i in base_work if i.mnemonic == 'neg'], ['eax'])
                self.assertEqual([i.op_str for i in after_release if i.mnemonic == 'test' and i.op_str.startswith('bpl,')], ['bpl, 1'])
                self.assertEqual(rows[spec.fallback].mnemonic, 'call')
                if spec.pool_delete is not None:
                    self.assertEqual(rows[spec.pool_delete].mnemonic, 'call')
                    self.assertEqual([i.operands[0].mem.disp for i in after_release
                                      if i.mnemonic == 'cmp' and i.op_str.startswith('qword ptr [rax +')],
                                     [0x38e8, 0x7248])
                    self.assertEqual([i.operands[1].mem.disp for i in after_release
                                      if i.mnemonic == 'cmp' and i.op_str.startswith('rbx, qword ptr [rax +')],
                                     [0x38f0, 0x7250])

    @private_evidence
    def test_original_accounting_and_inert_deallocation_on_selected_flags_and_pool_boundaries(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RIP
        from pn_meshbatch_release_originals_tests import RETURN

        saved = deletion_tails()
        for game, release in originals().items():
            tail = saved[game]
            spec, layout = TAILS[game], LAYOUTS[game]
            evidence = release['frozen']
            base = evidence['preferred_image_base']
            entry, = evidence['fixtures']
            tables = tail['base_table_words']
            words = pointer_words(evidence) + [(base + r['rva'], bytes.fromhex(r['code_hex'])) for r in tables]
            if game == 'horizon':
                leaf = tail['base_leaf']
                words.append((base + leaf['entry_rva'], bytes.fromhex(leaf['code_hex'])))
            cases = [(0, False, 0, None), (1, False, 1, None), (2, True, 1, None), (3, True, 0x80000000, None),
                     (1, True, 0x7fffffff, None), (0, True, 0xffffffff, None)]
            if spec.pool_root is not None:
                cases.extend((1, True, 3, boundary) for boundary in ('first-low', 'first-high', 'second-low', 'second-high', 'outside'))
            for flags, renderer, amount, boundary in cases:
                with self.subTest(game=game, flags=flags, renderer=renderer, amount=amount, boundary=boundary):
                    roots = [(base + spec.root, struct.pack('<Q', RENDERER if renderer else 0))]
                    if spec.pool_root is not None:
                        roots.append((base + spec.pool_root, struct.pack('<Q', POOL if boundary is not None else 0)))
                    uc = emulator(evidence, {entry['entry']: entry['function']}, (entry['entry'],), words + roots)
                    uc.mem_map(TEXTURE, 0x1000)
                    counter = RENDERER + spec.counter
                    uc.mem_map(counter & ~0xfff, 0x1000)
                    initial = 2**64 - 2
                    store(uc, counter, initial)
                    data = bytearray([0xa5]) * 0x1000
                    struct.pack_into('<Q', data, 0x30, 0)
                    struct.pack_into('<I', data, spec.amount, amount)
                    struct.pack_into('<2Q', data, layout.first, 0, 0)
                    struct.pack_into('<I', data, layout.count, 0)
                    uc.mem_write(TEXTURE, bytes(data))
                    set_stack(uc)
                    if boundary is not None:
                        uc.mem_map(POOL, 0x8000)
                        if boundary.startswith('first'):
                            low = TEXTURE if boundary.endswith('low') else TEXTURE - 1
                            store(uc, POOL + 0x38e8, low)
                            store(uc, POOL + 0x38f0, low + 1)
                        elif boundary.startswith('second'):
                            low = TEXTURE if boundary.endswith('low') else TEXTURE - 1
                            store(uc, POOL + 0x7248, low)
                            store(uc, POOL + 0x7250, low + 1)
                    signed_delta = ((-amount + 2**31) % 2**32) - 2**31
                    expected_counter = (initial + (signed_delta if renderer else 0)) % 2**64
                    seen = []
                    expected = []
                    if flags & 1:
                        expected.append(spec.pool_delete if boundary in ('first-low', 'second-low') else spec.fallback)

                    def inert_call(machine, address, size, _):
                        site = address - base
                        rcx, rdx = machine.reg_read(UC_X86_REG_RCX), machine.reg_read(UC_X86_REG_RDX)
                        self.assertEqual(value(machine, counter), expected_counter)
                        self.assertEqual(value(machine, TEXTURE + 8), 0)
                        if site == spec.pool_delete:
                            self.assertEqual((rcx, rdx), (POOL + 8, TEXTURE))
                        else:
                            self.assertEqual(rcx, TEXTURE)
                            if spec.size is not None:
                                self.assertEqual(rdx, spec.size)
                        seen.append(site)
                        machine.reg_write(UC_X86_REG_RIP, address + size)

                    for site in (spec.fallback, spec.pool_delete):
                        if site is not None:
                            uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + site, end=base + site)
                    uc.reg_write(UC_X86_REG_RCX, TEXTURE)
                    uc.reg_write(UC_X86_REG_RDX, flags)
                    bounded_run(uc, base + entry['entry'], RETURN)
                    self.assertEqual(seen, expected)
                    self.assertEqual(uc.reg_read(UC_X86_REG_RAX), TEXTURE)
                    self.assertEqual(value(uc, counter), expected_counter)
                    struct.pack_into('<2Q', data, 0, base + tables[-1]['rva'], 0)
                    struct.pack_into('<Q', data, 0x10, base + tables[-2]['rva'])
                    self.assertEqual(bytes(uc.mem_read(TEXTURE, len(data))), bytes(data))


if __name__ == '__main__':
    unittest.main()
