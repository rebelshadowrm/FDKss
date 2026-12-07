"""Replay the selected Proud Nordics MeshBatch release path with synthetic storage."""
import json
from pathlib import Path
import struct
import unittest

from publication_fixtures import private_evidence
from scene_actor_spatial_originals_tests import machine
from sky_window_size_originals_tests import decode
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).parent / 'fixtures/pn_meshbatch_release_command_originals.json'
ROOT_SLOT = 0xe26960
RENDERER = 0x200000000
CONTEXT = 0x200100000
STACK = 0x200200000
MESH = 0x200300000
RETURN = 0x200400000
QUEUE_LIMIT = 40000


def original():
    frozen = json.loads(FIXTURE.read_bytes())
    if frozen['executable_sha256'] != PROFILES['ysx_pn.exe']['sha256']:
        raise ValueError('Unexpected Proud Nordics executable pin')
    return frozen, {r['entry']: r['function'] for r in frozen['fixtures']}


def emulator(frozen, functions, entries, words=()):
    base = frozen['preferred_image_base']
    code = [(base + entry, bytes.fromhex(functions[entry]['code_hex'])) for entry in entries]
    (address, raw), *additional = code
    return machine(raw, address, [*additional, *words])


def value(uc, at, size=8):
    return int.from_bytes(uc.mem_read(at, size), 'little')


def store(uc, at, number, size=8):
    uc.mem_write(at, number.to_bytes(size, 'little'))


class ProudNordicsMeshBatchReleaseOriginals(unittest.TestCase):
    @private_evidence
    def test_renderer_publication_and_exact_holder_command_slots(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        frozen, functions = original()
        self.assertTrue(all(r['walk']['complete_static_walk'] for r in functions.values()))
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        rows = {entry: decode(cs, body) for entry, body in functions.items()}

        def check(entry, rva, mnemonic, operands):
            row = rows[entry][rva]
            self.assertEqual((row.mnemonic, row.op_str), (mnemonic, operands), hex(rva))

        def rip_target(entry, rva):
            row = rows[entry][rva]
            operand, = [op.mem for op in row.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
            return rva + row.size + operand.disp

        base = frozen['preferred_image_base']
        slots = {w['rva']: int.from_bytes(bytes.fromhex(w['code_hex']), 'little') - base for w in frozen['pointer_words']}
        self.assertEqual(slots, {0xb75ad0: 0x7e55d0, 0xb75c18: 0x7a1550, 0xb72228: 0x7a1550, 0xb707c8: 0x765e10})
        self.assertEqual(rip_target(0x774690, 0x7748b6), 0xb75ad0)
        check(0x774690, 0x7748bd, 'mov', 'qword ptr [rbx], rax')
        self.assertEqual(rip_target(0x774690, 0x774997), ROOT_SLOT)
        self.assertEqual(rip_target(0x775380, 0x7753af), ROOT_SLOT)
        check(0x7a83d0, 0x7a860d, 'imul', 'rdi, r14, 0x160')
        check(0x7a83d0, 0x7a863e, 'lea', 'rdx, [rbx + 0x52d8]')
        check(0x7a83d0, 0x7a8645, 'add', 'rdx, rdi')
        check(0x7a83d0, 0x7a8650, 'call', '0x7b2a70')
        check(0x7b2a70, 0x7b2adc, 'mov', 'qword ptr [rdi + 0x18], rax')
        check(0x7a8ee0, 0x7a91d9, 'lea', 'rbx, [rbp + 0x51e8]')
        check(0x7a8ee0, 0x7a91ec, 'add', 'rbx, 0xe0')
        check(0x7a8ee0, 0x7a9221, 'mov', 'rdx, qword ptr [rbx + 0x28]')
        self.assertEqual(rip_target(0x7a8ee0, 0x7a922a), ROOT_SLOT)
        check(0x7a8ee0, 0x7a9231, 'call', '0x7a12b0')
        check(0x7a8ee0, 0x7a9236, 'mov', 'qword ptr [rbx + 0x28], r12')
        check(0x7a12b0, 0x7a1342, 'call', 'qword ptr [rax + 0x148]')
        check(0x7a1410, 0x7a14ce, 'call', 'qword ptr [rax + 0x148]')
        check(0x7a1550, 0x7a15ac, 'call', 'qword ptr [rax]')
        check(0x765e10, 0x765e1f, 'call', '0x765e50')
        self.assertEqual(0x52d8 + 0x18, 0x51e8 + 0xe0 + 0x28)
        self.assertEqual(frozen['imports'][hex(rip_target(0x7a12b0, 0x7a1304))], 'GetCurrentThreadId')
        self.assertEqual(frozen['imports'][hex(rip_target(0x7a12b0, 0x7a12e6))], '_Thrd_yield')

    @private_evidence
    def test_cleanup_walks_four_records_and_forwards_each_guarded_pointer(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R12, UC_X86_REG_RBP, UC_X86_REG_RCX,
                                      UC_X86_REG_RDX, UC_X86_REG_RIP)

        frozen, functions = original()
        base = frozen['preferred_image_base']
        for holder_mask, allocation_mask, virtual_mask in ((0, 0, 0), (15, 0, 0), (5, 10, 3), (10, 5, 12)):
            with self.subTest(holder=holder_mask, allocation=allocation_mask, virtual=virtual_mask):
                uc = emulator(frozen, functions, (0x7a8ee0,), [(base + ROOT_SLOT, struct.pack('<Q', RENDERER))])
                uc.mem_map(CONTEXT, 0x6000)
                uc.mem_map(MESH, 0x1000)
                expected = []
                for index in range(4):
                    record = CONTEXT + 0x51e8 + 0x160 * index
                    holder, allocation, virtual = (MESH + 0x20 * index + delta for delta in (0x400, 0x300, 0x200))
                    store(uc, record + 0x100, 0xf00d + index)
                    if virtual_mask & (1 << index):
                        store(uc, record + 0x140, virtual)
                        store(uc, virtual, MESH)
                        expected.append((0x7a9204, virtual, 1))
                    if allocation_mask & (1 << index):
                        store(uc, record + 0xe0, allocation)
                        expected.append((0x7a9219, RENDERER, allocation))
                    if holder_mask & (1 << index):
                        store(uc, record + 0x108, holder)
                        expected.append((0x7a9231, RENDERER, holder))
                observed = []

                def inert_return(machine, address, size, _):
                    observed.append((address - base, machine.reg_read(UC_X86_REG_RCX), machine.reg_read(UC_X86_REG_RDX)))
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                for site in (0x7a9204, 0x7a9219, 0x7a9231):
                    uc.hook_add(UC_HOOK_CODE, inert_return, begin=base + site, end=base + site)
                uc.reg_write(UC_X86_REG_RBP, CONTEXT)
                uc.reg_write(UC_X86_REG_R12, 0)
                stop = base + 0x7a924d
                uc.emu_start(base + 0x7a91d9, stop, timeout=100000, count=320)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), stop)
                self.assertEqual(observed, expected)
                for index in range(4):
                    record = CONTEXT + 0x51e8 + 0x160 * index
                    self.assertEqual([value(uc, record + offset) for offset in (0xe0, 0x108, 0x140)], [0, 0, 0])
                    self.assertEqual(value(uc, record + 0x100), 0xf00d + index)

    @private_evidence
    def test_immediate_dispatch_reserved_queue_and_full_queue(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R14, UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX,
                                      UC_X86_REG_RDI, UC_X86_REG_RIP, UC_X86_REG_RSI, UC_X86_REG_RSP)

        frozen, functions = original()
        base = frozen['preferred_image_base']
        table = [(base + row['rva'], bytes.fromhex(row['code_hex'])) for row in frozen['pointer_words']]
        entries = (0x7a12b0, 0x7a1390, 0x7a1410, 0x7a1550, 0x765e10)
        cases = ((False, 11, 4, False, False), (True, 9, 4, False, False),
                 (False, 9, QUEUE_LIMIT - 1, False, False), (False, 9, 4, True, False),
                 (False, 9, 4, False, True))
        for flag_set, thread, index, first_busy, full in cases:
            with self.subTest(flag_set=flag_set, thread=thread, index=index, first_busy=first_busy, full=full):
                words = [*table, (base + 0xc87680, b'\x00' * 8), (RETURN, b'\xcc')]
                uc = emulator(frozen, functions, entries, words)
                uc.mem_map(RENDERER, 0xeb000)
                uc.mem_map(STACK, 0x1000)
                uc.mem_map(MESH, 0x1000)
                store(uc, RENDERER, base + 0xb75ad0)
                store(uc, MESH, base + 0xb707c8)
                store(uc, RENDERER + 0xea640, index, 4)
                store(uc, RENDERER + 0xea644, int(flag_set), 1)
                store(uc, RENDERER + 0xea648, 11, 4)
                store(uc, RENDERER + 0xea650, 42, 4)
                next_index = (index + 1) % QUEUE_LIMIT
                busy_record = RENDERER + 0x40 + next_index * 0x18
                if first_busy:
                    store(uc, busy_record, 2, 4)
                    store(uc, busy_record + 8, 0xbeef)
                    next_index = (next_index + 1) % QUEUE_LIMIT
                if full:
                    uc.mem_write(RENDERER + 0x40, struct.pack('<I20x', 2) * QUEUE_LIMIT)
                stack = STACK + 0x800
                store(uc, stack, RETURN)
                uc.reg_write(UC_X86_REG_RSP, stack)
                uc.reg_write(UC_X86_REG_RCX, RENDERER)
                uc.reg_write(UC_X86_REG_RDX, MESH)
                deletes, thread_queries = [], []

                def inert_call(machine, address, size, _):
                    if address == base + 0x7a1304:
                        thread_queries.append(thread)
                        machine.reg_write(UC_X86_REG_RAX, thread)
                    machine.reg_write(UC_X86_REG_RIP, address + size)

                def inert_deleting_slot(machine, address, _size, _):
                    self.assertEqual(address, base + 0x765e10)
                    deletes.append((machine.reg_read(UC_X86_REG_RCX), machine.reg_read(UC_X86_REG_RDX)))
                    rsp = machine.reg_read(UC_X86_REG_RSP)
                    machine.reg_write(UC_X86_REG_RSP, rsp + 8)
                    machine.reg_write(UC_X86_REG_RIP, value(machine, rsp))

                uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + 0x7a1304, end=base + 0x7a1304)
                uc.hook_add(UC_HOOK_CODE, inert_call, begin=base + 0x7a136e, end=base + 0x7a136e)
                uc.hook_add(UC_HOOK_CODE, inert_deleting_slot, begin=base + 0x765e10, end=base + 0x765e10)
                uc.emu_start(base + 0x7a12b0, RETURN, timeout=2_000_000, count=900_000)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), RETURN)
                self.assertEqual(thread_queries, [] if flag_set else [thread])
                self.assertEqual(value(uc, RENDERER + 0xea64c, 4), 0)
                if flag_set or thread == 11:
                    self.assertEqual(deletes, [(MESH, 1)])
                    self.assertEqual(value(uc, RENDERER + 0xea640, 4), index)
                    continue
                self.assertEqual(deletes, [])
                if full:
                    self.assertEqual(value(uc, RENDERER + 0xea640, 4), index)
                    self.assertEqual(value(uc, RENDERER + 0x48), 0)
                    continue
                record = RENDERER + 0x40 + next_index * 0x18
                self.assertEqual(value(uc, RENDERER + 0xea640, 4), next_index)
                if first_busy:
                    self.assertEqual((value(uc, busy_record, 4), value(uc, busy_record + 8)), (2, 0xbeef))
                self.assertEqual((value(uc, record, 4), value(uc, record + 8), value(uc, record + 0x10, 4),
                                  value(uc, record + 0x14, 4)), (2, MESH, 1, 42))
                uc.reg_write(UC_X86_REG_RDI, record)
                uc.reg_write(UC_X86_REG_RSI, RENDERER)
                uc.reg_write(UC_X86_REG_R14, 0)
                stop = base + 0x7a14e1
                uc.emu_start(base + 0x7a14bb, stop, timeout=100000, count=96)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), stop)
                self.assertEqual((deletes, value(uc, record, 4), value(uc, record + 8)), ([], 2, MESH))
                store(uc, RENDERER + 0xea650, 43, 4)
                uc.emu_start(base + 0x7a14bb, stop, timeout=100000, count=96)
                self.assertEqual(uc.reg_read(UC_X86_REG_RIP), stop)
                self.assertEqual((deletes, value(uc, record, 4), value(uc, record + 8)), ([(MESH, 1)], 0, 0))


if __name__ == '__main__':
    unittest.main()
