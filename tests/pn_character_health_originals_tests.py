"""Original Proud Nordics status storage, ownership and health consumers."""
import hashlib
import json
from pathlib import Path
import struct
import unittest

from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RETURN, STACK, emulator, store, value
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).with_name('fixtures')/'pn_character_health_originals.json'
PARTY_FIXTURE = FIXTURE.with_name('pn_character_party_status_originals.json')
ACTOR_CTOR, ACTOR_DROP, ALLOCATE, INITIALIZE = 0x1b14f0,0x22cc90,0x243160,0x382a20
GETTER, RATIO, MAXIMUM, BONUS, UI = 0x243200,0x1ca0f0,0x381860,0x381da0,0x588700
ACTOR_TABLE, STATUS_TABLE, STATUS_COL, STATUS_DROP = 0xb36950,0xb3fec8,0xb996a8,0x25ac90
STATUS_LINK, OWNERSHIP, HEALTH = 0x15f0,0x15f8,0x14
ACTOR, STATUS, CLAUSE = (0x250000000+index*0x100000 for index in range(3))
GAME_ROOT, PARTY_ROWS, ROW_SIZE = 0xd2a0e8,0x25bd8,0x178
GAME = 0x250300000


def originals():
    data = json.loads(FIXTURE.read_bytes())
    if (data['format'],data['version'],data['executable_sha256'])!=(
            'fdkss.frozen_engine_evidence',1,PROFILES['ysx_pn.exe']['sha256']):
        raise ValueError('Original health build differs')
    bodies = {row['entry']:row['function'] for row in data['fixtures']}
    if not all(body['walk']['complete_static_walk'] for body in bodies.values()):
        raise ValueError('Incomplete original status bodies')
    return data,bodies


def original_words(data):
    base = data['preferred_image_base']
    return [(base+row['rva'],bytes.fromhex(row['code_hex'])) for row in data['pointer_words']]


class ProudNordicsCharacterHealthOriginals(unittest.TestCase):
    @private_evidence
    def test_type_status_ownership_width_and_health_consumers(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_REG_RIP

        data,bodies = originals()
        base = data['preferred_image_base']
        decoder = Cs(CS_ARCH_X86,CS_MODE_64)
        decoder.detail = True
        word = {at:int.from_bytes(raw,'little') for at,raw in original_words(data)}
        self.assertEqual((word[base+STATUS_TABLE-8],word[base+STATUS_TABLE]),(base+STATUS_COL,base+STATUS_DROP))
        self.assertEqual((word[base+ACTOR_TABLE+227*8],word[base+ACTOR_TABLE+228*8]),(base+GETTER,base+ALLOCATE))
        leaf = data['status_leaf']
        code = bytes.fromhex(leaf['code_hex'])
        self.assertEqual(hashlib.sha256(code).hexdigest(),leaf['body_sha256'])
        self.assertEqual([(i.mnemonic,i.op_str) for i in decoder.disasm(code,GETTER)],
                         [('mov','rax, qword ptr [rcx + 0x15f0]'),('ret','')])
        locator = data['status_type']
        self.assertEqual(struct.unpack('<6I',bytes.fromhex(locator['locator_hex'])),(1,0,0,0xcbd6a8,0xb99678,STATUS_COL))
        self.assertEqual(bytes.fromhex(locator['name_hex']),b'.?AVCStatus@ysX@@\0')
        for entry,references in (
                (ACTOR_CTOR,((0x1b162b,'ecx, 0x178'),(0x1b165a,'qword ptr [rbx], rax'),
                             (0x1b167c,hex(INITIALIZE)),(0x1b1687,'qword ptr [rdi + 0x15f0], rbx'),
                             (0x1b168e,'byte ptr [rdi + 0x15f8], 1'),(0x1b16bc,'dword ptr [rbx + 0x14], xmm0'))),
                (ALLOCATE,((0x24316d,'rax, qword ptr [rcx + 0x15f0]'),(0x243179,'ecx, 0x178'),
                           (0x2431cc,hex(INITIALIZE)),(0x2431de,'byte ptr [rdi + 0x15f8], 1'))),
                (RATIO,((0x1ca177,'qword ptr [rax + 0x720]'),(0x1ca180,'xmm6, dword ptr [rax + 0x14]'),
                        (0x1ca191,hex(MAXIMUM)),(0x1ca198,'xmm6, xmm0'))),
                (MAXIMUM,((0x381875,'xmm6, dword ptr [rcx + 0x18]'),(0x3818d7,'xmm0, dword ptr [rax + 0xc4]'),
                          (0x3818f0,hex(BONUS)),(0x381929,'0x4daa20')))):
            instructions = decode(decoder,bodies[entry])
            for site,operand in references:
                self.assertEqual(instructions[site].op_str,operand)
        ui = decode(decoder,bodies[UI])
        self.assertEqual((ui[0x588770].op_str,ui[0x588798].op_str),(hex(MAXIMUM),'0x7d7c60'))
        label = ui[0x5887c0]
        data_label = data['health_ui_label']
        self.assertEqual(label.operands[1].mem.base,X86_REG_RIP)
        self.assertEqual(label.address+label.size+label.operands[1].mem.disp,data_label['rva'])
        self.assertEqual(bytes.fromhex(data_label['code_hex']),b'HpUp\0')

    @private_evidence
    def test_exact_borrowed_or_owned_cleanup_prefix(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RDX, UC_X86_REG_R14

        data,bodies = originals()
        base = data['preferred_image_base']
        # The deleting call is recorded and then returns through a synthetic RET.
        words = original_words(data)+[(base+STATUS_DROP,b'\xc3')]
        for owner,status in ((0,STATUS),(1,0),(1,STATUS)):
            with self.subTest(owner=owner,status=status):
                uc = emulator(data,bodies,(ACTOR_DROP,),words)
                uc.mem_map(ACTOR,0x2000)
                uc.mem_map(STATUS,0x1000)
                set_stack(uc)
                store(uc,ACTOR+STATUS_LINK,status)
                store(uc,ACTOR+OWNERSHIP,owner,1)
                store(uc,STATUS,base+STATUS_TABLE)
                calls = []

                def deleted(machine,address,size,_):
                    calls.append((machine.reg_read(UC_X86_REG_RCX),machine.reg_read(UC_X86_REG_RDX),
                                  value(machine,ACTOR+STATUS_LINK)))

                uc.hook_add(UC_HOOK_CODE,deleted,begin=base+STATUS_DROP,end=base+STATUS_DROP)
                uc.reg_write(UC_X86_REG_RDI,ACTOR)
                uc.reg_write(UC_X86_REG_RBX,ACTOR)
                uc.reg_write(UC_X86_REG_R14,0)
                bounded_run(uc,base+0x22d1e7,base+0x22d214,count=22)
                self.assertEqual(calls,[(STATUS,1,STATUS)] if (owner and status) else [])
                self.assertEqual((value(uc,ACTOR+STATUS_LINK),value(uc,ACTOR+OWNERSHIP,1)),(0,0))

    @private_evidence
    def test_current_health_ratio_uses_original_status_pointer_and_float32(self):
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RDI, UC_X86_REG_RSP, UC_X86_REG_XMM6

        data,bodies = originals()
        base = data['preferred_image_base']
        leaf = data['status_leaf']
        words = original_words(data)+[(base+GETTER,bytes.fromhex(leaf['code_hex']))]
        # Status IDs outside 1 and 2 with no additive modifiers exercise the
        # original maximum body without needing party or configuration tables.
        for current,maximum,ratio in ((75.,100.,.75),(0.,40.,0.),(15.,40.,.375),(60.,40.,1.5)):
            with self.subTest(current=current,maximum=maximum):
                uc = emulator(data,bodies,(RATIO,ALLOCATE,MAXIMUM,BONUS),words)
                uc.mem_map(ACTOR,0x2000)
                uc.mem_map(STATUS,0x1000)
                uc.mem_map(CLAUSE,0x1000)
                set_stack(uc)
                store(uc,ACTOR,base+ACTOR_TABLE)
                store(uc,ACTOR+STATUS_LINK,STATUS)
                store(uc,ACTOR+OWNERSHIP,1,1)
                store(uc,STATUS,base+STATUS_TABLE)
                uc.mem_write(STATUS+HEALTH,struct.pack('<ff',current,maximum))
                uc.reg_write(UC_X86_REG_RCX,ACTOR)
                bounded_run(uc,base+GETTER,RETURN,count=3)
                self.assertEqual(uc.reg_read(UC_X86_REG_RAX),STATUS)
                uc.reg_write(UC_X86_REG_RBX,ACTOR)
                uc.reg_write(UC_X86_REG_RDI,CLAUSE)
                uc.reg_write(UC_X86_REG_RSP,STACK+0xf80)
                bounded_run(uc,base+0x1ca16c,base+0x1ca19c,count=120)
                packed = struct.unpack('<I',struct.pack('<f',ratio))[0]
                self.assertEqual(uc.reg_read(UC_X86_REG_XMM6)&0xffffffff,packed)
                self.assertEqual(bytes(uc.mem_read(STATUS+HEALTH,8)),struct.pack('<ff',current,maximum))

    @private_evidence
    def test_original_party_status_borrow_and_teardown_sites(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_REG_RIP
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RBX, UC_X86_REG_RBP, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RSI, UC_X86_REG_RSP

        data = json.loads(PARTY_FIXTURE.read_bytes())
        bodies = {row['entry']:row['function'] for row in data['fixtures']}
        self.assertEqual(data['executable_sha256'],PROFILES['ysx_pn.exe']['sha256'])
        self.assertTrue(all(body['walk']['complete_static_walk'] for body in bodies.values()))
        base = data['preferred_image_base']
        self.assertEqual(original_words(data),[(base+ACTOR_TABLE+282*8,struct.pack('<Q',base+0x24ccc0))])
        cs = Cs(CS_ARCH_X86,CS_MODE_64)
        cs.detail = True
        constructor = decode(cs,bodies[0x32e050])
        self.assertEqual([constructor[site].op_str for site in (0x32e261,0x32e266,0x32e26c)],
                         ['edx, 0x178','r8d, 3','rcx, [rdi + 0x1680]'])
        destructor = decode(cs,bodies[0x32efd0])
        for offset,publish,call in ((0x1690,0x32efff,0x32effd),(0x1808,0x32f01c,0x32f01a),
                                    (0x1980,0x32f039,0x32f037)):
            self.assertEqual(destructor[publish].operands[0].mem.disp,offset)
            self.assertEqual(destructor[call].op_str,'qword ptr [rax]')
        bootstrap = decode(cs,bodies[0x367b50])
        load = bootstrap[0x367ce8]
        self.assertEqual(load.operands[1].mem.base,X86_REG_RIP)
        self.assertEqual(load.address+load.size+load.operands[1].mem.disp,GAME_ROOT)
        self.assertEqual(bootstrap[0x367cf9].op_str,'rax, [r8 + 0x25bd8]')
        self.assertEqual(bootstrap[0x367d67].op_str,'rsi, qword ptr [rcx + r8 + 0x25be8]')
        self.assertEqual(bootstrap[0x367d75].op_str,'qword ptr [rax + 0x8d0]')
        health,_ = originals()
        words = original_words(data)+original_words(health)+[
            (base+GAME_ROOT,struct.pack('<Q',GAME)),(base+STATUS_DROP,b'\xc3')]
        for id_,index,owner in ((1,0,1),(2,1,1),(3,2,0),(4,None,1)):
            with self.subTest(id=id_,owner=owner):
                uc = emulator(data,bodies,(0x367b50,0x24ccc0),words)
                uc.mem_map(GAME,0x28000)
                uc.mem_map(ACTOR,0x2000)
                uc.mem_map(STATUS,0x1000)
                set_stack(uc)
                store(uc,ACTOR,base+ACTOR_TABLE)
                store(uc,ACTOR+STATUS_LINK,STATUS)
                store(uc,ACTOR+OWNERSHIP,owner,1)
                store(uc,STATUS,base+STATUS_TABLE)
                for slot in range(3):
                    row = GAME+PARTY_ROWS+ROW_SIZE*slot
                    store(uc,row,slot+1,4)
                    store(uc,row+16,STATUS+0x100+slot*0x100)
                calls = []

                def deleted(machine,address,size,_):
                    calls.append((machine.reg_read(UC_X86_REG_RCX),machine.reg_read(UC_X86_REG_RDX)))

                uc.hook_add(UC_HOOK_CODE,deleted,begin=base+STATUS_DROP,end=base+STATUS_DROP)
                uc.reg_write(UC_X86_REG_RBX,ACTOR)
                uc.reg_write(UC_X86_REG_RBP,id_)
                uc.reg_write(UC_X86_REG_RSI,0)
                uc.reg_write(UC_X86_REG_RSP,STACK+0xf80)
                bounded_run(uc,base+0x367ce8,base+0x367d8c,count=90)
                expected = 0 if index is None else STATUS+0x100+index*0x100
                self.assertEqual(calls,[(STATUS,1)] if owner else [])
                self.assertEqual((value(uc,ACTOR+STATUS_LINK),value(uc,ACTOR+OWNERSHIP,1)),(expected,0))


if __name__=='__main__':
    unittest.main()
