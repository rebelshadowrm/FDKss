"""Replay selected Kyoto WaveBattle writes and dispatcher reads on synthetic storage."""
import hashlib
import json
from pathlib import Path
import unittest

from publication_fixtures import private_evidence


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/fixtures/kyoto_wave_battle_originals.json'
SHA = '3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610'
ENTRIES = (0x41c20, 0x42060, 0x5e310, 0x5e5f0, 0x5e720, 0x607a0, 0x60ff0,
           0x61ac0, 0x61de0, 0x1a65c0, 0x271fd0)
SLOT, TABLE = 0xb6a160, 0xa0a490


class KyotoWaveBattleOriginals(unittest.TestCase):
    @private_evidence
    def test_manager_lifetime_and_wave_dispatch_boundary(self):
        # Regenerate with freeze_engine_evidence.py, SHA and ENTRIES, plus
        # --word for SLOT, TABLE-8, and TABLE. Skip allocation and engine calls.
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP
        from pn_framework_shutdown_originals_tests import set_stack
        from pn_meshbatch_release_originals_tests import emulator, store, value
        from sky_window_size_originals_tests import decode
        from unicorn import UC_PROT_READ, UC_PROT_WRITE
        import unicorn.x86_const as regs

        frozen = json.loads(FIXTURE.read_bytes())
        self.assertEqual(frozen['executable_sha256'], SHA)
        self.assertIs(frozen['runtime_profile_accepted'], False)
        base = frozen['preferred_image_base']
        bodies = {row['entry']: row['function'] for row in frozen['fixtures']}
        self.assertEqual(set(bodies), set(ENTRIES))
        header = (ROOT / 'src/windows/kyoto_wave_battle.h').read_text(encoding='utf-8')
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        code = {}
        for entry, body in bodies.items():
            raw = bytes.fromhex(body['code_hex'])
            digest = hashlib.sha256(raw).hexdigest()
            self.assertTrue(body['walk']['complete_static_walk'])
            self.assertIn(f'{{{entry:#x},{len(raw)},"{digest}"}}', header)
            code.update(decode(cs, body))
        words = {row['rva']: bytes.fromhex(row['code_hex']) for row in frozen['pointer_words']}

        def rip(at):
            ins = code[at]
            mem, = (op.mem for op in ins.operands if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP)
            return at + ins.size + mem.disp

        self.assertEqual(int.from_bytes(words[TABLE], 'little'), base + 0x5e5f0)
        self.assertEqual(rip(0x5e32c), TABLE)
        self.assertEqual(rip(0x42452), SLOT)
        self.assertEqual(rip(0x41d1b), SLOT)
        self.assertEqual(rip(0x1a6a61), SLOT)
        self.assertEqual(rip(0x271fd6), SLOT)
        self.assertEqual(code[0x42448].op_str, '0x5e310')
        self.assertEqual(code[0x1a6a68].op_str, '0x607a0')
        self.assertEqual(code[0x41d19].op_str, 'qword ptr [rax]')
        self.assertEqual(0x41d19 + code[0x41d19].size, 0x41d1b)
        self.assertEqual(code[0x61151].op_str, '0x61de0')
        self.assertEqual(code[0x61270].op_str, '0x61de0')
        self.assertEqual(rip(0x5e591), 0x60ff0)
        self.assertEqual(code[0x5e369].op_str, 'rcx, 0x40')
        self.assertEqual(code[0x5e36f].op_str, 'r8d, 0xc0')

        uc = emulator(frozen, bodies, ENTRIES, [(base + at, raw) for at, raw in words.items()])
        uc.mem_protect((base + SLOT) & ~0xfff, 0x1000, UC_PROT_READ | UC_PROT_WRITE)
        manager, wave, result = 0x240000000, 0x240010000, 0x240020000
        uc.mem_map(manager, 0x2000)
        uc.mem_map(wave, 0x1000)
        uc.mem_map(result, 0x1000)
        set_stack(uc)
        # The selected WaveBattle exit span begins after push rdi/sub rsp, 0x60.
        uc.reg_write(regs.UC_X86_REG_RSP, uc.reg_read(regs.UC_X86_REG_RSP)-0x68)

        def run(start, end):
            uc.emu_start(base + start, base + end, timeout=100000, count=85)
            self.assertEqual(uc.reg_read(regs.UC_X86_REG_RIP), base + end)

        def instruction(at):
            run(at, at + code[at].size)

        uc.reg_write(regs.UC_X86_REG_RCX, manager)
        uc.reg_write(regs.UC_X86_REG_RDI, manager)
        run(0x5e32c, 0x5e343)
        run(0x5e570, 0x5e5b2)
        self.assertEqual((value(uc, manager), value(uc, manager+8)), (base+TABLE, manager))
        self.assertEqual(value(uc, manager+0x28), base+0x60ff0)
        uc.reg_write(regs.UC_X86_REG_RAX, manager)
        instruction(0x42452)
        self.assertEqual(value(uc, base+SLOT), manager)
        run(0x271fd6, 0x271fee)

        store(uc, manager+0x14e8, wave)
        store(uc, manager+0x14f0, result)
        run(0x271fd6, 0x27200a)
        for level in (0, 7, 15):
            with self.subTest(level=level):
                selected = manager+0x40+12*level
                store(uc, manager+0x100, level, 4)
                store(uc, manager+0x104, level, 4)
                store(uc, selected, 0, 4)
                store(uc, selected+4, 0, 4)

                def dispatch(mode, handler):
                    uc.reg_write(regs.UC_X86_REG_RCX, manager)
                    uc.reg_write(regs.UC_X86_REG_RDI, manager)
                    run(0x607f5, 0x6086b)
                    self.assertEqual(value(uc, selected, 4), mode)
                    self.assertEqual(value(uc, manager+0x114, 4), mode)
                    self.assertEqual(uc.reg_read(regs.UC_X86_REG_RDX), base+handler)

                dispatch(0, 0x60ee0)
                uc.reg_write(regs.UC_X86_REG_RBX, manager)
                run(0x272026, 0x272085)
                self.assertEqual(value(uc, wave, 1), 1)
                self.assertEqual((value(uc, selected, 4), value(uc, selected+4, 4)), (0, 3))
                dispatch(3, 0x60ff0)

                uc.reg_write(regs.UC_X86_REG_RBX, manager)
                uc.reg_write(regs.UC_X86_REG_RBP, 0)
                instruction(0x61ebd)
                self.assertEqual(value(uc, manager+0x14e8), 0)
                uc.reg_write(regs.UC_X86_REG_RCX, manager)
                run(0x60ffa, 0x61024)
                self.assertEqual((value(uc, selected, 4), value(uc, selected+4, 4)), (3, 0))
                dispatch(0, 0x60ee0)
                store(uc, manager+0x14e8, wave)

                # The recovery path queues another handler after the wave result.
                store(uc, selected, 3, 4)
                store(uc, selected+4, 3, 4)
                store(uc, manager+0x1518, 3, 4)
                uc.reg_write(regs.UC_X86_REG_RBX, manager)
                run(0x6103c, 0x6105e)
                self.assertEqual((value(uc, selected, 4), value(uc, selected+4, 4)), (3, 5))
                dispatch(5, 0x613c0)

        uc.reg_write(regs.UC_X86_REG_RSI, 0)
        instruction(0x41d1b)
        self.assertEqual(value(uc, base+SLOT), 0)


if __name__ == '__main__':
    unittest.main()
