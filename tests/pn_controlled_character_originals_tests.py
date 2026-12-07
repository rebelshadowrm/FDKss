"""Replay selected Proud Nordics current-character producers and reader."""
import hashlib
import json
from pathlib import Path
import struct
import unittest

from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RETURN, emulator, store, value
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).with_name('fixtures')/'pn_controlled_character_originals.json'
CHANGE, CONTROL, DISTANCE = 0x2538b0,0x344260,0x209a80
FACTORY, CONSTRUCTOR, DESTRUCTOR = 0x2ab1d0,0x1b14f0,0x1b1850
ROOT, PLAYER_TABLE, ALLOCATOR = 0xd2a0e8,0xb36950,0xe26930
SELECTED, CONTROL_FLAG = 0x20140,0xc50
GAME, ACTIVE, NEXT, CALLER = (0x260000000+index*0x100000 for index in range(4))


def originals():
    frozen = json.loads(FIXTURE.read_bytes())
    if (frozen['format'],frozen['version'],frozen['executable_sha256'])!=(
            'fdkss.frozen_engine_evidence',1,PROFILES['ysx_pn.exe']['sha256']):
        raise ValueError('Original controlled-character build differs')
    bodies = {row['entry']:row['function'] for row in frozen['fixtures']}
    if not all(body['walk']['complete_static_walk'] for body in bodies.values()):
        raise ValueError('Incomplete original controlled-character body')
    return frozen,bodies


def check_distance_cases(case,frozen,bodies,entry,root,selected_offset):
    from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX

    base = frozen['preferred_image_base']
    for selected,expected in ((ACTIVE,5.0),(NEXT,13.0),(0,None)):
        with case.subTest(selected=selected):
            uc = emulator(frozen,bodies,(entry,),[(base+root,struct.pack('<Q',GAME))])
            uc.mem_map(GAME,0x28000)
            for page in (ACTIVE,NEXT,CALLER):
                uc.mem_map(page,0x1000)
            set_stack(uc)
            store(uc,GAME+selected_offset,selected)
            store(uc,CALLER+0x108,CALLER+0x200)
            result = CALLER+0x400
            for at,p in ((CALLER+0x200,(0,0,0,0)),(ACTIVE,(3,4,0,0)),(NEXT,(5,12,0,0))):
                uc.mem_write(at+0xf0,struct.pack('<4f',*p))
            uc.reg_write(UC_X86_REG_RCX,result)
            uc.reg_write(UC_X86_REG_RDX,CALLER)
            bounded_run(uc,base+entry,RETURN,count=80)
            packed = 0x47c34ff3 if expected is None else struct.unpack('<I',struct.pack('<f',expected))[0]
            case.assertEqual((uc.reg_read(UC_X86_REG_RAX),value(uc,result,4),value(uc,result+0x20,1)),(result,packed,2))


class ProudNordicsControlledCharacterOriginals(unittest.TestCase):
    @private_evidence
    def test_exact_factory_root_flag_and_selection_consumers(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_REG_RIP

        frozen,bodies = originals()
        base = frozen['preferred_image_base']
        cs = Cs(CS_ARCH_X86,CS_MODE_64)
        cs.detail = True
        decoded = {entry:decode(cs,body) for entry,body in bodies.items()}
        words = {row['rva']:int.from_bytes(bytes.fromhex(row['code_hex']),'little') for row in frozen['pointer_words']}
        self.assertEqual(words[ROOT],0)
        self.assertEqual(words[PLAYER_TABLE-8],base+0xb93470)
        self.assertEqual(words[PLAYER_TABLE],base+DESTRUCTOR)
        self.assertEqual(decoded[FACTORY][0x2ab212].op_str,hex(CONSTRUCTOR))
        self.assertEqual(decoded[DESTRUCTOR][0x1b1883].op_str,'edx, 0x1c98')
        self.assertEqual(decoded[DESTRUCTOR][0x1b187e].op_str,'bl, 1')
        for tag,offset,at,expected in (
                ('get',0x4b8,0x174c30,('movzx','eax, byte ptr [rcx + 0xc50]')),
                ('set',0x4c0,0x174c20,('mov','byte ptr [rcx + 0xc50], dl'))):
            leaf = frozen['control_flag_leaves'][tag]
            code = bytes.fromhex(leaf['code_hex'])
            self.assertEqual((leaf['slot'],leaf['entry'],words[leaf['slot']]),(PLAYER_TABLE+offset,at,base+at))
            self.assertEqual(leaf['body_sha256'],hashlib.sha256(code).hexdigest())
            self.assertEqual([(i.mnemonic,i.op_str) for i in cs.disasm(code,at)],[expected,('ret','')])
        for entry,at,operand in ((0x2ee7a0,0x2f0f21,0),(0x2f1720,0x2f17f6,0),(DISTANCE,0x209a86,1),
                                 (CHANGE,0x25423b,1),(CONTROL,0x34435a,1),(0x374f80,0x374fd7,1)):
            instruction = decoded[entry][at]
            mem = instruction.operands[operand].mem
            self.assertEqual(mem.base,X86_REG_RIP)
            self.assertEqual(at+instruction.size+mem.disp,ROOT)
        for entry,at in ((CHANGE,0x254267),(CONTROL,0x344394),(0x374f80,0x375003)):
            self.assertIn(' + 0x20140]',decoded[entry][at].op_str.split(',')[0])
        self.assertEqual(decoded[DISTANCE][0x209a97].op_str,'rcx, qword ptr [rax + 0x20140]')
        self.assertEqual(decoded[DISTANCE][0x209abe].op_str,'xmm3, xmmword ptr [rcx + 0xf0]')

    @private_evidence
    def test_selection_publishes_after_enabling_new_and_disabling_distinct_old(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RDX

        frozen,bodies = originals()
        base = frozen['preferred_image_base']
        getter = frozen['control_flag_leaves']['get']
        setter = frozen['control_flag_leaves']['set']
        words = [(base+ROOT,struct.pack('<Q',GAME))]
        words.extend((base+row['rva'],bytes.fromhex(row['code_hex'])) for row in frozen['pointer_words'] if row['rva']!=ROOT)
        words.extend((base+leaf['entry'],bytes.fromhex(leaf['code_hex'])) for leaf in (getter,setter))
        routes = ((CHANGE,0x254236,0x25429c,0x254496),(CONTROL,0x34435a,0x3443c9,0x34443b))
        for entry,begin,swapped,unchanged in routes:
            for previous,other_index_match in ((0,False),(NEXT,False),(ACTIVE,False),(ACTIVE,True)):
                with self.subTest(entry=entry,previous=previous,other_index_match=other_index_match):
                    uc = emulator(frozen,bodies,(entry,),words)
                    uc.mem_map(GAME,0x28000)
                    uc.mem_map(ACTIVE,0x2000)
                    uc.mem_map(NEXT,0x2000)
                    set_stack(uc)
                    for actor in (ACTIVE,NEXT):
                        store(uc,actor,base+PLAYER_TABLE)
                        store(uc,actor+CONTROL_FLAG,int(actor==previous),1)
                    store(uc,GAME+SELECTED,previous)
                    store(uc,GAME+0x26040,0,4)
                    store(uc,GAME+0x26044,1,4)
                    store(uc,GAME+0x25be0+0x178,NEXT if other_index_match else ACTIVE)
                    seen = []

                    def control_call(machine,address,size,_):
                        seen.append((machine.reg_read(UC_X86_REG_RCX),machine.reg_read(UC_X86_REG_RDX)&0xff,
                                     value(machine,GAME+SELECTED)))

                    leaf = base+setter['entry']
                    uc.hook_add(UC_HOOK_CODE,control_call,begin=leaf,end=leaf)
                    uc.reg_write(UC_X86_REG_RDI,NEXT)
                    bounded_run(uc,base+begin,base+(swapped if other_index_match else unchanged),count=100)
                    expected = [(NEXT,1,previous)]
                    if previous==ACTIVE:
                        expected.append((ACTIVE,0,ACTIVE))
                    self.assertEqual(seen,expected)
                    self.assertEqual(value(uc,GAME+SELECTED),NEXT)
                    self.assertEqual((value(uc,GAME+0x26040,4),value(uc,GAME+0x26044,4)),
                                     (1,0) if other_index_match else (0,1))
                    self.assertEqual(value(uc,ACTIVE+CONTROL_FLAG,1),0)
                    uc.reg_write(UC_X86_REG_RCX,NEXT)
                    bounded_run(uc,base+getter['entry'],RETURN,count=3)
                    self.assertEqual(uc.reg_read(UC_X86_REG_RAX),1)

    @private_evidence
    def test_independent_consumer_uses_selected_position_or_missing_sentinel(self):
        frozen,bodies = originals()
        check_distance_cases(self,frozen,bodies,DISTANCE,ROOT,SELECTED)


if __name__=='__main__':
    unittest.main()
