"""Replay the older Nordics selected-party status and health reading paths."""
import hashlib
import json
from pathlib import Path
import struct
import unittest

from pn_character_health_originals_tests import ACTOR, STATUS, CLAUSE, GAME, original_words
from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RETURN, STACK, emulator, store, value
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode


FIXTURE=Path(__file__).with_name('fixtures')/'ysx_character_health_originals.json'
BUILD='224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246'
PLAYER_TABLE, STATUS_TABLE, GAME_ROOT = 0xa52fc0,0xa5b868,0xc0fc28
LINK, OWNERSHIP, ROWS, STRIDE = 0x1428,0x1430,0x25a38,0x178
GET, ALLOCATE, DROP, BOOTSTRAP = 0x1f8e20,0x1f8dc0,0x201bb0,0x300220
RATIO, MAXIMUM, BONUS = 0x1845a0,0x31a910,0x31adb0


def originals():
    data=json.loads(FIXTURE.read_bytes())
    if data['executable_sha256']!=BUILD or data['runtime_profile_accepted'] is not False:
        raise ValueError('Unexpected original Nordics health build')
    bodies={row['entry']:row['function'] for row in data['fixtures']}
    if not all(body['walk']['complete_static_walk'] for body in bodies.values()):
        raise ValueError('Incomplete original Nordics health body')
    return data,bodies


class NordicsCharacterHealthOriginals(unittest.TestCase):
    @private_evidence
    def test_party_alias_and_health_ratio(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_REG_RIP
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RBP, UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RSI, UC_X86_REG_RSP, UC_X86_REG_XMM6

        data,bodies=originals()
        base=data['preferred_image_base']
        cs=Cs(CS_ARCH_X86,CS_MODE_64)
        cs.detail=True
        leaf,=data['leaf_sequences']
        code=bytes.fromhex(leaf['code_hex'])
        self.assertEqual((leaf['entry'],leaf['body_sha256']),(GET,hashlib.sha256(code).hexdigest()))
        self.assertEqual([(i.mnemonic,i.op_str) for i in cs.disasm(code,GET)],
                         [('mov','rax, qword ptr [rcx + 0x1428]'),('ret','')])
        bootstrap=decode(cs,bodies[BOOTSTRAP])
        root=bootstrap[0x3003b3]
        self.assertEqual(root.operands[1].mem.base,X86_REG_RIP)
        self.assertEqual(root.address+root.size+root.operands[1].mem.disp,GAME_ROOT)
        self.assertEqual(bootstrap[0x3003c4].op_str,'rax, [r8 + 0x25a38]')
        self.assertEqual(bootstrap[0x300438].op_str,'rsi, qword ptr [rcx + r8 + 0x25a48]')
        self.assertEqual(bootstrap[0x30044f].op_str,'byte ptr [rbx + 0x1430], 0')
        ctor=decode(cs,bodies[0x16b7a0])
        self.assertEqual(ctor[0x16b902].op_str,'qword ptr [rdi + 0x1428], rbx')
        self.assertEqual(ctor[0x16b909].op_str,'byte ptr [rdi + 0x1430], 1')
        cleanup=decode(cs,bodies[0x2cc040])
        self.assertEqual(cleanup[0x2cc04d].op_str,'rcx, qword ptr [rcx + 0x1690]')
        ratio=decode(cs,bodies[RATIO])
        self.assertEqual(ratio[0x18462d].op_str,'xmm6, dword ptr [rax + 0x14]')
        self.assertEqual(ratio[0x18463e].op_str,hex(MAXIMUM))
        words=original_words(data)+[(base+GET,code),(base+GAME_ROOT,struct.pack('<Q',GAME))]
        word_value={at:int.from_bytes(raw,'little') for at,raw in words if len(raw)==8}
        self.assertEqual(word_value[base+PLAYER_TABLE+216*8],base+ALLOCATE)
        self.assertEqual(word_value[base+PLAYER_TABLE+265*8],base+DROP)

        for number,index in ((1,0),(2,1),(3,2),(4,None)):
            with self.subTest(party_id=number):
                uc=emulator(data,bodies,(BOOTSTRAP,DROP),words)
                uc.mem_map(GAME,0x28000)
                uc.mem_map(ACTOR,0x2000)
                set_stack(uc)
                store(uc,ACTOR,base+PLAYER_TABLE)
                for row in range(3):
                    at=GAME+ROWS+row*STRIDE
                    store(uc,at,row+1,4)
                    store(uc,at+16,STATUS+row*0x100)
                uc.reg_write(UC_X86_REG_RBX,ACTOR)
                uc.reg_write(UC_X86_REG_RBP,number)
                uc.reg_write(UC_X86_REG_RSI,0)
                uc.reg_write(UC_X86_REG_RSP,STACK+0xf80)
                bounded_run(uc,base+0x3003b3,base+0x30045d,count=90)
                self.assertEqual((value(uc,ACTOR+LINK),value(uc,ACTOR+OWNERSHIP,1)),
                                 (STATUS+index*0x100 if index is not None else 0,0))

        for current,ceiling,expected in ((60.,80.,.75),(0.,20.,0.),(50.,25.,2.)):
            with self.subTest(current=current,ceiling=ceiling):
                uc=emulator(data,bodies,(RATIO,ALLOCATE,MAXIMUM,BONUS),words)
                for region,length in ((ACTOR,0x2000),(STATUS,0x1000),(CLAUSE,0x1000)):
                    uc.mem_map(region,length)
                set_stack(uc)
                store(uc,ACTOR,base+PLAYER_TABLE)
                store(uc,ACTOR+LINK,STATUS)
                store(uc,STATUS,base+STATUS_TABLE)
                uc.mem_write(STATUS+0x14,struct.pack('<ff',current,ceiling))
                uc.reg_write(UC_X86_REG_RCX,ACTOR)
                bounded_run(uc,base+GET,RETURN,count=3)
                self.assertEqual(uc.reg_read(UC_X86_REG_RAX),STATUS)
                uc.reg_write(UC_X86_REG_RBX,ACTOR)
                uc.reg_write(UC_X86_REG_RDI,CLAUSE)
                uc.reg_write(UC_X86_REG_RSP,STACK+0xf80)
                bounded_run(uc,base+0x184619,base+0x184649,count=120)
                word=struct.unpack('<I',struct.pack('<f',expected))[0]
                self.assertEqual(uc.reg_read(UC_X86_REG_XMM6)&0xffffffff,word)


if __name__=='__main__':
    unittest.main()
