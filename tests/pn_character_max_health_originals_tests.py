"""Original Proud Nordics maximum-health replay on bounded synthetic sources."""
import hashlib
import json
from pathlib import Path
import struct
import unittest

from pn_character_health_originals_tests import BONUS, MAXIMUM, GAME_ROOT, GAME, STATUS, originals as health_originals
from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RETURN, STACK, emulator, store
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode


FIXTURE = Path(__file__).with_name('fixtures')/'pn_character_max_health_originals.json'
DELTA_FIXTURE = FIXTURE.with_name('pn_character_health_delta_originals.json')
NORMAL, FLAGS, SELECT_RECORD, GET_FLAG = 0xd2a270,0x24558,0x37ef60,0x25bc20
LOOKUP, GET_FLOAT = 0x4daa20,0x4dbe90
FLAG_TABLE, VALUE_TABLE = 0xb49748,0xb55ef8
CONFIG, BUCKETS, VALUES, TREE, RECORD = (0x251000000+index*0x100000 for index in range(5))
BONUS_CAP, BONUS_SCALE, HEALTH_CAP = 0x9f8d381e,0xfdcfd0e2,0xa5953853


def bucket(key):
    hash_ = 0xcbf29ce484222325
    for byte in key.to_bytes(4,'little'):
        hash_=((hash_^byte)*0x100000001b3)&0xffffffffffffffff
    return BUCKETS+(hash_&511)*16


def set_configuration(uc,base,values,value_table=VALUE_TABLE):
    uc.mem_map(CONFIG,0x1000)
    uc.mem_map(BUCKETS,0x2000)
    uc.mem_map(VALUES,0x1000)
    header=CONFIG+0x200
    store(uc,CONFIG+0x58,header)
    store(uc,CONFIG+0x68,BUCKETS)
    store(uc,CONFIG+0x80,511)
    uc.mem_write(BUCKETS,struct.pack('<QQ',header,header)*512)
    for index,(key,number) in enumerate(values.items()):
        node=VALUES+index*0x100
        entry=node+0x30
        uc.mem_write(bucket(key),struct.pack('<QQ',node,node))
        store(uc,node+0x10,key,4)
        store(uc,node+0x18,entry)
        store(uc,entry,base+value_table)
        uc.mem_write(entry+8,struct.pack('<f',number))
    if HEALTH_CAP in values:
        # Include one colliding node before the actual value for the cap key.
        stop=struct.unpack('<Q',uc.mem_read(bucket(HEALTH_CAP),8))[0]
        collision=VALUES+0x400
        store(uc,collision+8,stop)
        store(uc,collision+0x10,0x12345678,4)
        store(uc,bucket(HEALTH_CAP)+8,collision)


class ProudNordicsCharacterMaxHealthOriginals(unittest.TestCase):
    @private_evidence
    def test_replay_captured_inputs_and_modes_against_original_dependents(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_REG_RIP
        from unicorn.x86_const import UC_X86_REG_RCX, UC_X86_REG_XMM0

        proof=json.loads(FIXTURE.read_bytes())
        parent,bodies=health_originals()
        base=proof['preferred_image_base']
        self.assertEqual((proof['executable_sha256'],base),(parent['executable_sha256'],parent['preferred_image_base']))
        original_entries={row['entry']:row['function'] for row in proof['fixtures']}
        decoder=Cs(CS_ARCH_X86,CS_MODE_64)
        decoder.detail=True
        init=decode(decoder,original_entries[0x21f980])
        for at,target in ((0x21fd3d,0xb3e800),(0x21fde2,0xe26890),(0x21fde9,NORMAL)):
            ins=init[at]
            operand=ins.operands[1 if ins.mnemonic=='lea' else 0]
            self.assertEqual(operand.mem.base,X86_REG_RIP)
            self.assertEqual(at+ins.size+operand.mem.disp,target)
        self.assertEqual([row['table'] for row in proof['types']],[0xb3e800,FLAG_TABLE,VALUE_TABLE])
        self.assertEqual(proof['types'][1]['entries'][1],GET_FLAG)
        self.assertEqual(proof['types'][2]['entries'][1],GET_FLOAT)
        words=[(base+row['rva'],bytes.fromhex(row['code_hex'])) for row in proof['pointer_words'] if row['rva']!=NORMAL]
        words.append((base+NORMAL,struct.pack('<Q',CONFIG)))
        words.append((base+GAME_ROOT,struct.pack('<Q',GAME)))
        for row in proof['entry_sequences']+proof['leaf_sequences']:
            code=bytes.fromhex(row['code_hex'])
            self.assertEqual(hashlib.sha256(code).hexdigest(),row['body_sha256'])
            words.append((base+row['entry'],code))
        bodies.update(original_entries)

        # The first case uses the captured Adamas inputs. The additional cases
        # separate both selectors, the two caps, and a missing configuration key.
        cases = (
            (0,False,10000.,99999.,157.),
            (0x1000000,False,10000.,99999.,213.),
            (0,True,10000.,99999.,213.),
            (0,False,12.,99999.,133.),
            (0,False,10000.,83.,83.),
            (0,False,10000.,None,0.),
        )
        for mode,flag,bonus_cap,max_cap,expected in cases:
            with self.subTest(mode=mode,flag=flag,bonus_cap=bonus_cap,max_cap=max_cap):
                uc=emulator(proof,bodies,(MAXIMUM,BONUS,SELECT_RECORD),words)
                for address,length in ((GAME,0x28000),(STATUS,0x1000),(TREE,0x1000),(RECORD,0x1000)):
                    uc.mem_map(address,length)
                values={BONUS_CAP:bonus_cap,BONUS_SCALE:8.}
                if max_cap is not None:
                    values[HEALTH_CAP]=max_cap
                set_configuration(uc,base,values)
                set_stack(uc)
                store(uc,STATUS+8,1,4)
                store(uc,STATUS+0xc,1,4)
                uc.mem_write(STATUS+0x18,struct.pack('<f',37.))
                uc.mem_write(STATUS+0x34,struct.pack('<f',4.))
                store(uc,GAME+0x25bd8,1,4)
                uc.mem_write(GAME+0x25bd8+0xbc,struct.pack('<f',11.))
                store(uc,GAME+0x1ba64,mode,4)
                store(uc,GAME+FLAGS,base+FLAG_TABLE)
                store(uc,GAME+FLAGS+8,TREE)
                node=TREE+0x100
                store(uc,TREE+8,node)
                store(uc,TREE+0x19,1,1)
                store(uc,node,TREE)
                store(uc,node+0x10,TREE)
                store(uc,node+0x1c,4,4)
                store(uc,node+0x20,0x40 if flag else 0,1)
                store(uc,GAME+0x274f8,RECORD+0x100)
                store(uc,RECORD+0x16c,0,4)
                store(uc,GAME+0x27508,RECORD)
                store(uc,RECORD+0x6c,7,4)
                uc.reg_write(UC_X86_REG_RCX,STATUS)
                bounded_run(uc,base+MAXIMUM,RETURN,count=1000)
                word=struct.unpack('<I',struct.pack('<f',expected))[0]
                self.assertEqual(uc.reg_read(UC_X86_REG_XMM0)&0xffffffff,word)

    @private_evidence
    def test_original_slot_six_delta_and_current_field_effects(self):
        from unicorn import UC_HOOK_MEM_WRITE
        from unicorn.x86_const import UC_X86_REG_RCX, UC_X86_REG_XMM0, UC_X86_REG_XMM1

        proof=json.loads(FIXTURE.read_bytes())
        delta=json.loads(DELTA_FIXTURE.read_bytes())
        original,bodies=health_originals()
        base=proof['preferred_image_base']
        self.assertEqual((delta['executable_sha256'],delta['preferred_image_base']),
                         (original['executable_sha256'],base))
        for row in proof['fixtures']+delta['fixtures']:
            self.assertTrue(row['function']['walk']['complete_static_walk'])
            bodies[row['entry']]=row['function']
        entry=0x382e00
        words=[(base+row['rva'],bytes.fromhex(row['code_hex'])) for row in delta['pointer_words']]
        data = dict(words)
        self.assertEqual(struct.unpack('<Q',data[base+0xb3fef8])[0],base+entry)
        self.assertEqual(struct.unpack_from('<f',data[base+0xb7ea94])[0],1.)
        words.extend((base+row['rva'],bytes.fromhex(row['code_hex'])) for row in proof['pointer_words']
                     if row['rva']!=NORMAL)
        words.extend((base+row['entry'],bytes.fromhex(row['code_hex'])) for row in
                     proof['entry_sequences']+proof['leaf_sequences'])
        words.extend(((base+NORMAL,struct.pack('<Q',CONFIG)),(base+GAME_ROOT,struct.pack('<Q',GAME))))

        cases=((157.,-1.,156.),(156.,1.,157.),(156.,20.,157.),(1.,-.75,0.),(0.,.5,1.),(0.,0.,0.))
        for current,change,expected in cases:
            with self.subTest(current=current,delta=change):
                uc=emulator(proof,bodies,(entry,MAXIMUM,BONUS,SELECT_RECORD),words)
                for address,length in ((GAME,0x28000),(STATUS,0x1000),(TREE,0x1000),(RECORD,0x1000)):
                    uc.mem_map(address,length)
                set_configuration(uc,base,{BONUS_CAP:10000.,BONUS_SCALE:8.,HEALTH_CAP:99999.})
                set_stack(uc)
                store(uc,STATUS+8,1,4)
                store(uc,STATUS+0xc,1,4)
                uc.mem_write(STATUS+0x14,struct.pack('<ff',current,37.))
                uc.mem_write(STATUS+0x34,struct.pack('<f',4.))
                store(uc,GAME+0x25bd8,1,4)
                uc.mem_write(GAME+0x25bd8+0xbc,struct.pack('<f',11.))
                store(uc,GAME+FLAGS,base+FLAG_TABLE)
                store(uc,GAME+FLAGS+8,TREE)
                store(uc,TREE+8,TREE)
                store(uc,TREE+0x19,1,1)
                store(uc,GAME+0x274f8,RECORD)
                status=bytearray(uc.mem_read(STATUS,0x178))
                writes=[]

                def guard(machine,access,address,size,value,user):
                    if address==STATUS+0x14 and size==4:
                        writes.append(value&0xffffffff)
                    else:
                        self.assertTrue(STACK<=address<address+size<=STACK+0x2000)

                uc.hook_add(UC_HOOK_MEM_WRITE,guard)
                uc.reg_write(UC_X86_REG_RCX,STATUS)
                uc.reg_write(UC_X86_REG_XMM1,struct.unpack('<I',struct.pack('<f',change))[0])
                bounded_run(uc,base+entry,RETURN,count=1100)
                expected_bytes=struct.pack('<f',expected)
                expected_word=struct.unpack('<I',expected_bytes)[0]
                status[0x14:0x18]=expected_bytes
                self.assertEqual(writes,[expected_word])
                self.assertEqual(uc.reg_read(UC_X86_REG_XMM0)&0xffffffff,expected_word)
                self.assertEqual(bytes(uc.mem_read(STATUS,0x178)),status)


if __name__=='__main__':
    unittest.main()
