"""Opt-in replay of the original Nordics selected-character bodies."""
import hashlib
import json
from pathlib import Path
import struct
import unittest

from pn_controlled_character_originals_tests import ACTIVE, GAME, NEXT, check_distance_cases
from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RETURN, emulator, store, value
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).with_name('fixtures')/'ysx_controlled_character_originals.json'
APP_INIT, GAME_INIT, GAME_DROP = 0x1c8c20,0x292fe0,0x295f50
CHANGE, CONTROL, LOAD, DISTANCE = 0x208290,0x30e100,0x2a3770,0x1b4330
ROOT, TABLE, SELECTED, FLAG = 0xc0fc28,0xa52fc0,0x20360,0xb70


def originals():
    frozen = json.loads(FIXTURE.read_bytes())
    if (frozen['format'],frozen['version'],frozen['executable_sha256'])!=(
            'fdkss.frozen_engine_evidence',1,PROFILES['ysx.exe']['sha256']):
        raise ValueError('Original Nordics build differs')
    bodies = {row['entry']:row['function'] for row in frozen['fixtures']}
    if set(bodies)!={APP_INIT,GAME_INIT,GAME_DROP,CHANGE,CONTROL,LOAD,DISTANCE} or not all(
            body['walk']['complete_static_walk'] for body in bodies.values()):
        raise ValueError('Incomplete original Nordics controlled-character bodies')
    return frozen,bodies


class NordicsControlledCharacterOriginals(unittest.TestCase):
    @private_evidence
    def test_exact_application_game_selector_and_flag_slots(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_REG_RIP

        frozen,bodies = originals()
        base = frozen['preferred_image_base']
        cs = Cs(CS_ARCH_X86,CS_MODE_64)
        cs.detail = True
        decoded = {entry:decode(cs,body) for entry,body in bodies.items()}
        words = {row['rva']:int.from_bytes(bytes.fromhex(row['code_hex']),'little') for row in frozen['pointer_words']}
        self.assertEqual(words[ROOT],0)
        self.assertEqual(words[TABLE-8],base+0xaa8768)
        self.assertEqual(words[TABLE],base+0x16bac0)
        app = decoded[APP_INIT]
        self.assertEqual(app[0x1ccbcb].op_str,'ecx, 0x27668')
        self.assertEqual((app[0x1ccbef].mnemonic,app[0x1ccbef].op_str),('call',hex(GAME_INIT)))
        self.assertEqual(app[0x1ccbf7].op_str,'qword ptr [rsi + 0x488], rdi')
        self.assertEqual(app[0x1cabc2].op_str,'qword ptr [rsi + 0x480], rcx')
        self.assertEqual(decoded[GAME_DROP][0x295f72].op_str,'r15d, r15d')
        for entry,at,operand in ((GAME_INIT,0x29582a,0),(GAME_DROP,0x296026,0),(CHANGE,0x208d45,1),
                                 (CONTROL,0x30e157,1),(DISTANCE,0x1b4336,1)):
            instruction = decoded[entry][at]
            self.assertEqual(instruction.operands[operand].mem.base,X86_REG_RIP)
            self.assertEqual(at+instruction.size+instruction.operands[operand].mem.disp,ROOT)
        for entry,at in ((CHANGE,0x208d71),(CONTROL,0x30e183),(LOAD,0x2a3815)):
            instruction = decoded[entry][at]
            self.assertEqual(instruction.mnemonic,'mov')
            self.assertEqual(instruction.operands[0].mem.disp,SELECTED)
        self.assertEqual(decoded[DISTANCE][0x1b4347].op_str,'rcx, qword ptr [rax + 0x20360]')
        self.assertEqual(decoded[DISTANCE][0x1b436e].op_str,'xmm3, xmmword ptr [rcx + 0xf0]')
        for tag,slot,entry,instruction in (
                ('get',143,0x12f9f0,('movzx','eax, byte ptr [rcx + 0xb70]')),
                ('set',144,0x12f9e0,('mov','byte ptr [rcx + 0xb70], dl'))):
            leaf = frozen['control_flag_leaves'][tag]
            code = bytes.fromhex(leaf['code_hex'])
            self.assertEqual((leaf['slot'],leaf['entry'],words[leaf['slot']]),(TABLE+slot*8,entry,base+entry))
            self.assertEqual(leaf['body_sha256'],hashlib.sha256(code).hexdigest())
            self.assertEqual([(i.mnemonic,i.op_str) for i in cs.disasm(code,entry)],[instruction,('ret','')])

    @private_evidence
    def test_original_selection_and_load_clear_prefixes(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RDX, UC_X86_REG_R14

        frozen,bodies = originals()
        base = frozen['preferred_image_base']
        getter,setter = [frozen['control_flag_leaves'][key] for key in ('get','set')]
        words = [(base+ROOT,struct.pack('<Q',GAME))]
        words.extend((base+row['rva'],bytes.fromhex(row['code_hex'])) for row in frozen['pointer_words'] if row['rva']!=ROOT)
        words.extend((base+leaf['entry'],bytes.fromhex(leaf['code_hex'])) for leaf in (getter,setter))
        paths = ((CHANGE,0x208d40,0x208d78,UC_X86_REG_RDI,NEXT),
                 (CONTROL,0x30e152,0x30e18a,UC_X86_REG_RBX,NEXT),
                 (LOAD,0x2a37fb,0x2a381c,UC_X86_REG_R14,GAME))
        for entry,start,end,argument,input_ in paths:
            for previous in (0,NEXT,ACTIVE):
                with self.subTest(entry=entry,previous=previous):
                    uc = emulator(frozen,bodies,(entry,),words)
                    uc.mem_map(GAME,0x28000)
                    set_stack(uc)
                    for actor in (ACTIVE,NEXT):
                        uc.mem_map(actor,0x1000)
                        store(uc,actor,base+TABLE)
                        store(uc,actor+FLAG,int(actor==previous),1)
                    store(uc,GAME+SELECTED,previous)
                    seen = []

                    def control_call(machine,address,size,_):
                        seen.append((machine.reg_read(UC_X86_REG_RCX),machine.reg_read(UC_X86_REG_RDX)&0xff,
                                     value(machine,GAME+SELECTED)))

                    leaf = base+setter['entry']
                    uc.hook_add(UC_HOOK_CODE,control_call,begin=leaf,end=leaf)
                    uc.reg_write(argument,input_)
                    bounded_run(uc,base+start,base+end,count=55)
                    if entry==LOAD:
                        self.assertEqual(seen,[(previous,0,previous)] if previous else [])
                        self.assertEqual(value(uc,GAME+SELECTED),0)
                    else:
                        expected = [(NEXT,1,previous)]
                        if previous==ACTIVE:
                            expected.append((ACTIVE,0,ACTIVE))
                        self.assertEqual(seen,expected)
                        self.assertEqual(value(uc,GAME+SELECTED),NEXT)
                    self.assertEqual(value(uc,ACTIVE+FLAG,1),0)
                    uc.reg_write(UC_X86_REG_RCX,NEXT)
                    bounded_run(uc,base+getter['entry'],RETURN,count=3)
                    self.assertEqual(uc.reg_read(UC_X86_REG_RAX),int(entry!=LOAD))

    @private_evidence
    def test_distance_uses_original_selected_reference_or_absent_sentinel(self):
        frozen,bodies = originals()
        check_distance_cases(self,frozen,bodies,DISTANCE,ROOT,SELECTED)


if __name__=='__main__':
    unittest.main()
