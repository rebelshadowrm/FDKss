"""Replay the Daybreak I field controller's published Actor link and transform consumer."""
import json
from pathlib import Path
import struct
import unittest

from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RETURN, emulator, store, value
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).parent/'fixtures/daybreak1_field_player_originals.json'
GETTER, ASSIGN, CONSUMER = 0x236ea0, 0x236b00, 0x27b460
MANAGER, PLAYER, FIRST, SECOND = (0x270000000 + i*0x10000 for i in range(4))


def originals():
    frozen = json.loads(FIXTURE.read_bytes())
    if frozen['executable_sha256'] != PROFILES['kuro.exe']['sha256']:
        raise ValueError('Daybreak field player fixture build differs')
    return frozen, {row['entry']:row['function'] for row in frozen['fixtures']}


class FieldPlayerOriginals(unittest.TestCase):
    @private_evidence
    def test_manager_publication_controller_creation_and_retirement(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_REG_RIP

        frozen,bodies = originals()
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        decoded = {entry:decode(cs,body) for entry,body in bodies.items()}
        self.assertTrue(all(body['walk']['complete_static_walk'] for body in bodies.values()))
        for entry,at,index in ((0x31d50,0x33809,0),(CONSUMER,0x27b946,1),(0x318e00,0x318e60,1)):
            ins = decoded[entry][at]
            mem = ins.operands[index].mem
            self.assertEqual((mem.base,at+ins.size+mem.disp),(X86_REG_RIP,0x90d4b8))
        for entry,at,mnemonic,operand in (
                (0x31d50,0x33801,'call','0x207610'),(0x31d50,0x33813,'call','0x208020'),
                (0x207610,0x207860,'mov','qword ptr [rdi + 0x4b8], rsi'),
                (0x208020,0x20826f,'call','0x22dab0'),(0x208020,0x208279,'mov','qword ptr [rdi + 0x4b8], rax'),
                (0x22dab0,0x22db16,'mov','qword ptr [rbx + 0x88], rdx'),
                (0x22dab0,0x22db69,'mov','qword ptr [rbx + 0xe8], rbx'),
                (0x208780,0x208ab2,'mov','rcx, qword ptr [rdi + 0x4b8]'),
                (0x208780,0x208ac8,'mov','qword ptr [rdi + 0x4b8], rbp'),
                (0x318e00,0x318e71,'call','qword ptr [rdx + 0x10]'),(0x318e00,0x318e74,'cmp','rax, rdi')):
            ins = decoded[entry][at]
            self.assertEqual((ins.mnemonic,ins.op_str),(mnemonic,operand))
        leaf, = frozen['leaf_sequences']
        self.assertEqual(leaf['entry'],GETTER)
        self.assertEqual({a['rva'] for a in leaf['anchors']},{'0x7ce608','0x7ce610'})

    @private_evidence
    def test_assignment_prefix_and_primary_getter(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RSP

        frozen,bodies = originals()
        base = frozen['preferred_image_base']
        leaf, = frozen['leaf_sequences']
        # The optional transition callee is inert. Stop before downstream Actor work.
        transition = base+0x237c20
        words = [(base+GETTER,bytes.fromhex(leaf['code_hex'])),(transition,b'\xc3'),
                 (base+0x90d480,struct.pack('<Q',MANAGER))]
        for previous,new,mode in ((0,0,0),(0,FIRST,0),(FIRST,FIRST,0),(FIRST,SECOND,0),
                                  (FIRST,0,0),(FIRST,SECOND,1)):
            with self.subTest(previous=previous,new=new,mode=mode):
                uc = emulator(frozen,bodies,(ASSIGN,),words)
                uc.mem_map(PLAYER,0x1000)
                uc.mem_map(MANAGER,0x4000)
                set_stack(uc)
                stack = uc.reg_read(UC_X86_REG_RSP)
                store(uc,PLAYER+0x88,previous)
                store(uc,MANAGER+0x3638,mode,1)
                store(uc,PLAYER+0x333,0xff,1)
                store(uc,PLAYER+0x31c,0xffffffff,4)
                calls = []
                def observe(machine,address,size,user):
                    calls.append((machine.reg_read(UC_X86_REG_RCX),value(machine,PLAYER+0x88)))
                uc.hook_add(UC_HOOK_CODE,observe,begin=transition,end=transition)
                uc.reg_write(UC_X86_REG_RCX,PLAYER)
                uc.reg_write(UC_X86_REG_RDX,new)
                bounded_run(uc,base+ASSIGN,base+0x236b53)
                self.assertEqual(calls,[(PLAYER,previous)] if previous!=new and mode==0 else [])
                self.assertEqual((value(uc,PLAYER+0x88),value(uc,PLAYER+0x333,1),value(uc,PLAYER+0x31c,4)),(new,0,0))
                uc.reg_write(UC_X86_REG_RSP,stack)
                uc.reg_write(UC_X86_REG_RCX,PLAYER)
                bounded_run(uc,base+GETTER,RETURN)
                self.assertEqual(uc.reg_read(UC_X86_REG_RAX),new)

    @private_evidence
    def test_dispatched_consumer_reads_the_selected_actor_position(self):
        from unicorn.x86_const import UC_X86_REG_RBX, UC_X86_REG_XMM6

        frozen,bodies = originals()
        base = frozen['preferred_image_base']
        leaf, = frozen['leaf_sequences']
        uc = emulator(frozen,bodies,(CONSUMER,),[(base+GETTER,bytes.fromhex(leaf['code_hex'])),
                      (base+0x7ce610,bytes.fromhex(next(a['code_hex'] for a in leaf['anchors'] if a['rva']=='0x7ce610')))])
        for page in (MANAGER,PLAYER,FIRST,SECOND):
            uc.mem_map(page,0x1000)
        set_stack(uc)
        store(uc,MANAGER+0x4b8,PLAYER)
        store(uc,PLAYER,base+0x7ce600)
        for actor,position in ((FIRST,(-0.,2.,3.,91.)),(SECOND,(4.,5.,6.,-19.))):
            raw = struct.pack('<4f',*position)
            uc.mem_write(actor+0x70,raw)
            store(uc,PLAYER+0x88,actor)
            uc.reg_write(UC_X86_REG_RBX,MANAGER)
            bounded_run(uc,base+0x27b96c,base+0x27b984)
            self.assertEqual(uc.reg_read(UC_X86_REG_XMM6).to_bytes(16,'little'),raw)


if __name__=='__main__':
    unittest.main()
