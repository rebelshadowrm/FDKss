"""Replay the original Nordics maximum and its independently pinned sources."""
import hashlib
import json
from pathlib import Path
import struct
import unittest

from pn_character_max_health_originals_tests import (
    BONUS_SCALE, HEALTH_CAP, CONFIG, TREE, RECORD, set_configuration)
from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RETURN, emulator, store
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode
from ysx_character_health_originals_tests import GAME, GAME_ROOT, MAXIMUM, BONUS, STATUS, originals


FIXTURE=Path(__file__).with_name('fixtures')/'ysx_character_max_health_originals.json'
CONFIG_ROOT, CONFIG_ALIAS = 0xc0fda8,0xd0bb50
ROWS, FLAGS, MODE, RECORDS = 0x25a38,0x243b8,0x1b6df,0x272a8
SELECT_RECORD, FLAG_TABLE, FLOAT_TABLE = 0x317fd0,0xa63b00,0xa6f3b8


class NordicsCharacterMaxHealthOriginals(unittest.TestCase):
    @private_evidence
    def test_older_maximum_uses_the_single_scale_and_independent_record(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_REG_RIP
        from unicorn.x86_const import UC_X86_REG_RCX, UC_X86_REG_XMM0

        fixture=json.loads(FIXTURE.read_bytes())
        health,bodies=originals()
        base=fixture['preferred_image_base']
        self.assertEqual((fixture['executable_sha256'],base),(health['executable_sha256'],health['preferred_image_base']))
        bodies.update((row['entry'],row['function']) for row in fixture['fixtures'])
        cs=Cs(CS_ARCH_X86,CS_MODE_64)
        cs.detail=True
        init=decode(cs,bodies[0x1c8c20])
        for site,member in ((0x1c8e51,CONFIG_ALIAS),(0x1c8e58,CONFIG_ROOT)):
            ins=init[site]
            self.assertEqual(ins.operands[0].mem.base,X86_REG_RIP)
            self.assertEqual(site+ins.size+ins.operands[0].mem.disp,member)
        maximum=decode(cs,bodies[MAXIMUM])
        self.assertEqual(maximum[0x31a9bf].op_str,'edx, 0xfdcfd0e2')
        self.assertEqual(maximum[0x31a9c4].op_str,'0x464620')
        self.assertEqual(maximum[0x31a9c9].op_str,'xmm0, xmm8')
        figure=decode(cs,bodies[BONUS])
        self.assertEqual(figure[0x31ae34].op_str,'rcx, [r8 + 0x272a8]')
        self.assertEqual(figure[0x31ae3d].op_str,hex(SELECT_RECORD))
        self.assertEqual(figure[0x31ae4c].op_str,'rcx, [rax + 0x60]')
        self.assertEqual([row['table'] for row in fixture['types']],[0xa5a1d0,FLAG_TABLE,FLOAT_TABLE])
        words=[(base+row['rva'],bytes.fromhex(row['code_hex'])) for row in fixture['pointer_words']
               if row['rva'] not in (CONFIG_ROOT,CONFIG_ALIAS)]
        words.extend(((base+CONFIG_ROOT,struct.pack('<Q',CONFIG)),(base+CONFIG_ALIAS,struct.pack('<Q',CONFIG)),
                      (base+GAME_ROOT,struct.pack('<Q',GAME))))
        for row in fixture['entry_sequences']+fixture['leaf_sequences']:
            raw=bytes.fromhex(row['code_hex'])
            self.assertEqual(hashlib.sha256(raw).hexdigest(),row['body_sha256'])
            words.append((base+row['entry'],raw))

        cases = ((0,False,8.,4.,0,157.),(1,False,8.,4.,0,213.),(0,True,8.,4.,0,213.),
                 (0,False,None,4.,0,37.),(0,False,8.,-20.,0,37.),(0,False,8.,4.,-5,117.))
        for mode,flag,scale,status_bonus,record_bonus,expected in cases:
            with self.subTest(mode=mode,flag=flag,scale=scale,status_bonus=status_bonus,record=record_bonus):
                uc=emulator(fixture,bodies,(MAXIMUM,BONUS,SELECT_RECORD),words)
                for address,length in ((GAME,0x28000),(STATUS,0x1000),(TREE,0x1000),(RECORD,0x1000)):
                    uc.mem_map(address,length)
                values={HEALTH_CAP:83.}
                if scale is not None:values[BONUS_SCALE]=scale
                set_configuration(uc,base,values,FLOAT_TABLE)
                set_stack(uc)
                store(uc,STATUS+8,1,4)
                store(uc,STATUS+0xc,1,4)
                uc.mem_write(STATUS+0x18,struct.pack('<f',37.))
                uc.mem_write(STATUS+0x34,struct.pack('<f',status_bonus))
                store(uc,GAME+ROWS,1,4)
                uc.mem_write(GAME+ROWS+0xbc,struct.pack('<f',11.))
                store(uc,GAME+MODE,mode,1)
                store(uc,GAME+FLAGS,base+FLAG_TABLE)
                store(uc,GAME+FLAGS+8,TREE)
                node=TREE+0x100
                store(uc,TREE+8,node)
                store(uc,TREE+0x19,1,1)
                store(uc,node,TREE)
                store(uc,node+0x10,TREE)
                store(uc,node+0x1c,4,4)
                store(uc,node+0x20,0x40 if flag else 0,1)
                store(uc,GAME+RECORDS,RECORD)
                uc.mem_write(RECORD+0x6c,struct.pack('<i',record_bonus))
                store(uc,GAME+RECORDS+0x10,RECORD+0x100)
                store(uc,RECORD+0x16c,7,4)
                uc.reg_write(UC_X86_REG_RCX,STATUS)
                bounded_run(uc,base+MAXIMUM,RETURN,count=1000)
                word=struct.unpack('<I',struct.pack('<f',expected))[0]
                self.assertEqual(uc.reg_read(UC_X86_REG_XMM0)&0xffffffff,word)


if __name__=='__main__':
    unittest.main()
