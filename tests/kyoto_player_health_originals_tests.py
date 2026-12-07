"""Compare Kyoto's exact field ownership chain and selected original HP reads.

Freeze the entries in OWNER_ENTRIES and pointer words at ROOT, MANAGER_TABLE,
PLAYER_TABLE and ACTOR_TABLE with freeze_engine_evidence.py. The separate
selector fixture comes from trace_engine_calls.py --entry 0x67420 with the
same SHA. Its direct switch cases are tested only up to the common join.
"""
import hashlib
import json
from pathlib import Path
import struct
import unittest

from publication_fixtures import private_evidence


FIXTURES = Path(__file__).resolve().parent / 'fixtures'
SHA = '3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610'
ROOT = 0xb6dcb8
MANAGER_TABLE, PLAYER_TABLE, ACTOR_TABLE = 0xa1bdf0, 0xa1a478, 0xa12b90
OWNER_ENTRIES = (0x3e650,0x66d60,0xf8290,0xe2f10,0xe3bf0,0x186e40,0x187d40,0x195e50,0x1a3e10,0x1a47e0,0x2a4360)
GETTER = 0x67420


class KyotoHpOriginals(unittest.TestCase):
    @private_evidence
    def test_field_selection_and_original_integer_read(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP
        from pn_meshbatch_release_originals_tests import emulator, store, value
        from pn_framework_shutdown_originals_tests import set_stack
        from sky_window_size_originals_tests import decode
        import unicorn.x86_const as reg

        owners = json.loads((FIXTURES/'kyoto_selected_health_originals.json').read_bytes())
        switch = json.loads((FIXTURES/'kyoto_health_selector_originals.json').read_bytes())
        header = (FIXTURES.parents[1]/'src/windows/kyoto_player_health.h').read_text(encoding='utf-8')
        self.assertEqual(owners['executable_sha256'], SHA)
        self.assertEqual(switch['executable_sha256'], SHA)
        bodies = {row['entry']:row['function'] for row in owners['fixtures']}
        self.assertEqual(set(bodies),set(OWNER_ENTRIES))
        self.assertTrue(all(fn['walk']['complete_static_walk'] for fn in bodies.values()))
        getter, = switch['functions']
        self.assertEqual(getter['walk']['unresolved'],[dict(rva='0x67484',reason='indirect branch')])
        bodies[GETTER] = getter
        for entry, body in bodies.items():
            raw = bytes.fromhex(body['code_hex'])
            digest = hashlib.sha256(raw).hexdigest()
            self.assertEqual(digest,body['walk']['body_sha256'])
            self.assertIn(f'{{{entry:#x},{len(raw)},"{digest}"}}',header)

        cs = Cs(CS_ARCH_X86,CS_MODE_64)
        cs.detail = True
        decoded = {}
        for entry in OWNER_ENTRIES:
            decoded.update(decode(cs,bodies[entry]))

        def rip(at):
            ins = decoded[at]
            mem, = (op.mem for op in ins.operands if op.type==X86_OP_MEM and op.mem.base==X86_REG_RIP)
            return at+ins.size+mem.disp

        self.assertEqual(rip(0x41955),ROOT)
        self.assertEqual(rip(0x186e60),PLAYER_TABLE)
        self.assertEqual(rip(0xe2f59),ACTOR_TABLE)
        for address,mnemonic,args in (
            (0x4195f,'call','0x1a3e10'),(0x1a403b,'call','0x186e40'),
            (0x1a4045,'mov','qword ptr [rdi + 0x710], rax'),(0x187d98,'mov','qword ptr [rdi + 8], rsi'),
            (0x195e54,'mov','rax, qword ptr [rcx + 8]'),(0x195e64,'mov','r9, qword ptr [rax + 0x770]'),
            (0x195e8b,'mov','rax, qword ptr [r9]'),(0xf839f,'call','0x66d60'),
            (0xf83a7,'mov','qword ptr [rdi + 0x770], rbp'),(0x66d74,'mov','qword ptr [rcx], rdx'),
            (0x66dee,'mov','qword ptr [rcx + 0x880], r8'),(0x2a442f,'mov','ebx, dword ptr [rax + 0x1e8]'),
        ):
            self.assertEqual((decoded[address].mnemonic,decoded[address].op_str),(mnemonic,args),hex(address))

        base = owners['preferred_image_base']
        unit,status = 0x245000000,0x245010004
        words = [(base+x['rva'],bytes.fromhex(x['code_hex'])) for x in owners['pointer_words']]
        words.append((base+0xb0d040,struct.pack('<Q',0x123456789abcdef0)))
        uc = emulator(owners,bodies,[GETTER],words)
        uc.mem_map(unit,0x1000)
        uc.mem_map(status & ~0xfff,0x1000)
        store(uc,unit,status)
        set_stack(uc)
        stack = uc.reg_read(reg.UC_X86_REG_RSP)
        raw = bytes.fromhex(getter['code_hex'])
        self.assertEqual(struct.unpack_from('<III',raw,0x67cec-GETTER+4), (0x6748e,0x67497,0x674a0))

        def run(entry):
            uc.reg_write(reg.UC_X86_REG_RSP,stack)
            uc.emu_start(base+entry,base+0x67ca6,timeout=100000,count=80)
            self.assertEqual(uc.reg_read(reg.UC_X86_REG_RIP),base+0x67ca6)
            return uc.reg_read(reg.UC_X86_REG_EBX)

        for current,maximum,percent in ((0,0,0),(1,200,1),(77,100,77),(119,200,59),(16777217,16777219,99)):
            with self.subTest(current=current,maximum=maximum):
                store(uc,status+0x8,0x12345678,4)
                store(uc,status+0xc,current,4)
                store(uc,status+0x10,maximum,4)
                for selector,expected in ((1,current),(2,maximum)):
                    uc.reg_write(reg.UC_X86_REG_RCX,unit)
                    uc.reg_write(reg.UC_X86_REG_EDX,selector)
                    self.assertEqual(run(GETTER),expected)
                # Continue the original percentage branch after its two original reads.
                uc.reg_write(reg.UC_X86_REG_EDI,current)
                uc.reg_write(reg.UC_X86_REG_EAX,maximum)
                uc.reg_write(reg.UC_X86_REG_EBX,0)
                self.assertEqual(run(0x674bc),percent)
                self.assertEqual(value(uc,status+0x8,4),0x12345678)


if __name__ == '__main__':
    unittest.main()
