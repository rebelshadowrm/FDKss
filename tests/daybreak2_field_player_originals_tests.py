"""Verify the pinned Daybreak II field controller and its original selection consumer."""
import json
from pathlib import Path
import struct
import unittest

from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import emulator, store, value
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).parent / 'fixtures/daybreak2_field_player_originals.json'
ROOT, MANAGER, PLAYER, FIRST, SECOND = (0x270000000 + i * 0x10000 for i in range(5))
MANAGER_SLOT, MODE_SLOT = 0xa7e3f0, 0xa7e3b8
TABLE, GETTER, ASSIGN, CONSUMER = 0x926800, 0x2d3470, 0x2d2fc0, 0x27d020


class FieldPlayerOriginals(unittest.TestCase):
    @private_evidence
    def setUp(self):
        self.frozen = json.loads(FIXTURE.read_bytes())
        self.assertEqual(self.frozen['executable_sha256'], PROFILES['kuro2.exe']['sha256'])
        self.base = self.frozen['preferred_image_base']
        self.bodies = {r['entry']: r['function'] for r in self.frozen['fixtures']}
        self.leaf, = self.frozen['leaf_sequences']
        self.assertEqual(self.leaf['entry'], GETTER)
        self.assertEqual({a['rva'] for a in self.leaf['anchors']}, {'0x926808', '0x926810'})

    def test_manager_owns_constructs_and_retires_controller(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        self.assertTrue(all(body['walk']['complete_static_walk'] for body in self.bodies.values()))
        decoder = Cs(CS_ARCH_X86, CS_MODE_64)
        decoder.detail = True
        instructions = {i: row for body in self.bodies.values() for i, row in decode(decoder, body).items()}
        for at, target in ((0x3201a, MANAGER_SLOT), (0x27d12c, MANAGER_SLOT), (0x27d145, MANAGER_SLOT),
                           (0x2c589d, TABLE), (0x2d2fe4, MODE_SLOT), (0x2d300f, MANAGER_SLOT)):
            row = instructions[at]
            mem, = (op.mem for op in row.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP)
            self.assertEqual(at + row.size + mem.disp, target)
        for at, expected in (
                (0x32010, 'call 0x28d190'), (0x32024, 'call 0x28dd20'),
                (0x28d40a, 'mov qword ptr [rsi + 0x590], rbp'), (0x28e270, 'call 0x2c5890'),
                (0x28e27a, 'mov qword ptr [rdi + 0x590], rax'), (0x2c58a4, 'mov qword ptr [rcx], rax'),
                (0x2c5934, 'mov qword ptr [rbx + 0xd8], rdx'), (0x2c59a9, 'mov qword ptr [rbx + 0x160], rbx'),
                (0x28edad, 'mov rcx, qword ptr [rdi + 0x590]'), (0x28edc1, 'call qword ptr [rax]'),
                (0x28edc3, 'mov qword ptr [rdi + 0x590], r14')):
            row = instructions[at]
            self.assertEqual(f'{row.mnemonic} {row.op_str}', expected, hex(at))

    def test_original_selection_then_dispatched_position_read(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RSP

        base = self.base
        transitions = (0x2d46d0, 0x2d47b0)
        words = [(base+GETTER, bytes.fromhex(self.leaf['code_hex'])),
                 (base+MANAGER_SLOT, struct.pack('<Q', MANAGER)), (base+MODE_SLOT, struct.pack('<Q', ROOT)),
                 *((base+int(a['rva'], 16), bytes.fromhex(a['code_hex'])) for a in self.leaf['anchors']),
                 *((base+callee, b'\xc3') for callee in transitions)]
        uc = emulator(self.frozen, self.bodies, (ASSIGN, CONSUMER), words)
        for page in (MANAGER, PLAYER, FIRST, SECOND):
            uc.mem_map(page, 0x1000)
        uc.mem_map(ROOT, 0x4000)
        set_stack(uc)
        stack = uc.reg_read(UC_X86_REG_RSP)
        store(uc, MANAGER+0x590, PLAYER)
        store(uc, PLAYER, base+TABLE)
        store(uc, PLAYER+0x3e8, 0xffffffff, 4)
        calls = []

        def observe(machine, address, size, user):
            calls.append((address-base, machine.reg_read(UC_X86_REG_RCX), value(machine, PLAYER+0xd8)))

        for callee in transitions:
            uc.hook_add(UC_HOOK_CODE, observe, begin=base+callee, end=base+callee)
        poses = {FIRST: struct.pack('<3f', -0., 2., 3.), SECOND: struct.pack('<3f', 4., -5., 6.)}
        for actor, raw in poses.items():
            uc.mem_write(actor+0xf0, raw)
        for previous, selected, mode in ((0, 0, 0), (0, FIRST, 0), (FIRST, FIRST, 0),
                                         (FIRST, SECOND, 0), (SECOND, 0, 0), (FIRST, SECOND, 1)):
            with self.subTest(previous=previous, selected=selected, mode=mode):
                calls.clear()
                store(uc, PLAYER+0xd8, previous)
                store(uc, ROOT+0x3ab8, mode, 1)
                uc.reg_write(UC_X86_REG_RSP, stack)
                uc.reg_write(UC_X86_REG_RCX, PLAYER)
                uc.reg_write(UC_X86_REG_RDX, selected)
                bounded_run(uc, base+ASSIGN, base+0x2d3097)
                self.assertEqual(value(uc, PLAYER+0xd8), selected)
                self.assertEqual(calls, [(callee, PLAYER, previous) for callee in transitions]
                                 if previous != selected and mode == 0 else [])
                uc.reg_write(UC_X86_REG_RSP, stack)
                uc.mem_write(stack+0x30, bytes([0xff])*12)
                bounded_run(uc, base+0x27d12c, base+(0x27d183 if selected else 0x27d185))
                self.assertEqual(bytes(uc.mem_read(stack+0x30, 12)), poses.get(selected, bytes([0xff])*12))


if __name__ == '__main__':
    unittest.main()
