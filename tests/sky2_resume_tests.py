"""Opt-in Sky2 startup/savedata evidence from the pinned original executable.

Recreate the private fixture with freeze_engine_evidence.py and the entries
and words below. Omit its executable field and retain only import 0x89ed84.
"""
import hashlib
from itertools import product
import json
from pathlib import Path
import struct
import unittest

from publication_fixtures import private_evidence


BUILD = 'd8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf'
ENTRIES = (0x2bcc0, 0x30600, 0x30f70, 0x31090, 0x438190, 0x43d330, 0x4375e0, 0x437ea0,
           0x442030, 0x442470, 0x445100, 0x695bc0, 0x696180, 0x6967e0, 0x1e97e0, 0x6977d0)
WORDS = (0xae72e0, 0xae72e8, 0xae7ab8, 0xb22fa8, 0xb22fd0)


class Sky2ResumeTests(unittest.TestCase):
    def evidence(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64

        fixture = Path(__file__).with_name('fixtures')/'sky2_resume_originals.json'
        value = json.loads(fixture.read_text(encoding='utf8'))
        self.assertEqual((value['format'],value['version']),('fdkss.frozen_engine_evidence',1))
        self.assertEqual(value['executable_sha256'],BUILD)
        self.assertIs(value['runtime_profile_accepted'],False)
        self.base = value['preferred_image_base']
        entries = {row['entry']:row['function'] for row in value['fixtures']}
        self.assertEqual(tuple(entries),ENTRIES)
        self.words = {row['rva']:bytes.fromhex(row['code_hex']) for row in value['pointer_words']}
        self.assertEqual(tuple(self.words),WORDS)
        decoder = Cs(CS_ARCH_X86,CS_MODE_64)
        decoder.detail = True
        self.bodies = {}
        self.instructions = {}
        for entry, body in entries.items():
            code = bytes.fromhex(body['code_hex'])
            self.assertEqual(hashlib.sha256(code).hexdigest(),body['walk']['body_sha256'])
            self.assertIs(body['walk']['complete_static_walk'],True)
            self.assertEqual(body['walk']['unresolved'],[])
            selected = {int(row['rva'],16):row for row in body['instructions']}
            for ins in decoder.disasm(code,entry):
                if ins.address in selected:
                    self.assertEqual(ins.bytes.hex(),selected.pop(ins.address)['code_hex'])
                    self.instructions[ins.address] = ins
            self.assertFalse(selected)
            self.bodies[entry] = code

    def ops(self, expected):
        for address, operands in expected.items():
            ins = self.instructions[address]
            self.assertEqual((ins.mnemonic+' '+ins.op_str).strip(),operands,hex(address))

    def relative(self, address, target):
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP

        ins = self.instructions[address]
        targets = [address+ins.size+op.mem.disp for op in ins.operands
                   if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP]
        self.assertEqual(targets,[target],hex(address))

    @private_evidence
    def test_startup_flag_and_saved_slot_preconditions(self):
        self.evidence()
        self.assertEqual(struct.unpack('<Q',self.words[0xae7ab8])[0],self.base+0x2bcc0)
        self.assertEqual((self.words[0xae72e0]+self.words[0xae72e8]).split(b'\0',1)[0],b'-resume_latest')
        self.relative(0x2bd0b,0xae72e0)
        self.relative(0x310ba,0xc60e50)
        self.ops({0x2be0c:'je 0x2be1f',0x2be11:'je 0x2be26',0x2be16:'call 0x8a2fb0',0x2be1d:'jne 0x2be26',
                  0x2be1f:'mov byte ptr [rsi + 0xa09], 1',0x3071d:'cmp byte ptr [rbx + 0xa09], 0',
                  0x30729:'je 0x30776',0x30764:'mov dword ptr [rbx + rcx*4 + 0x174], 5',
                  0x3076f:'mov byte ptr [rbx + 0xa09], 0',0x30f9d:'call 0x438190',
                  0x4381db:'mov dword ptr [rbx + rax*4 + 8], 9',0x30fc0:'cmp dword ptr [rdx + rcx*4 + 0xa0], 0x11',
                  0x30fc8:'jne 0x3105a',0x30fce:'cmp dword ptr [rdx + 0x400f78], 1',0x30fd5:'jne 0x3101e',
                  0x30fd7:'cmp dword ptr [rdx + 0x400f94], -1',0x30fde:'je 0x3101e',
                  0x31011:'mov dword ptr [rbx + rcx*4 + 0x174], 6',0x3104f:'mov dword ptr [rbx + rcx*4 + 0x174], 3',
                  0x310c8:'mov edx, dword ptr [rdx + 0x400f94]',0x310ce:'call 0x43d330'})

    @private_evidence
    def test_original_receiver_registration_and_request(self):
        self.evidence()
        self.relative(0x44228b,0x445100)
        self.relative(0x695bee,0xb22f98)
        self.relative(0x695e62,0x6977d0)
        self.assertEqual(struct.unpack('<Q',self.words[0xb22fa8])[0],self.base+0x696180)
        self.assertEqual(struct.unpack('<Q',self.words[0xb22fd0])[0],self.base+0x6967e0)
        self.ops({0x4376cc:'call 0x695bc0',0x4376d6:'mov qword ptr [rbx + 0x6247a0], rax',
                  0x43776d:'mov rdx, qword ptr [rbx + 0x6247a0]',0x44204c:'mov qword ptr [rcx], rdx',
                  0x43d34f:'mov dword ptr [rax + 0x400f90], edx',0x43d393:'mov dword ptr [rdi + rax*4], 7',
                  0x442292:'mov qword ptr [rsi + 0x48], rax',0x44251e:'call qword ptr [rbx + rax*8 + 0x10]',
                  0x445260:'mov edx, dword ptr [rbx + 0x400f90]',0x445266:'call qword ptr [rax + 0x38]',
                  0x437ecf:'call qword ptr [rax + 0x10]',0x696813:'mov dword ptr [rcx + 0x3104], edx',
                  0x69685c:'mov edx, 0xa',0x696861:'call 0x1e97e0',0x695e69:'mov qword ptr [r14 + 0x718], rax',
                  0x696223:'call qword ptr [rbx + rax*8 + 0x6c8]',0x697960:'mov eax, dword ptr [rbx + 0x3104]',
                  0x697966:'mov dword ptr [rbx + 0x3108], eax'})

    def receive(self, phase, slot, index):
        from scene_actor_spatial_originals_tests import machine
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX, UC_X86_REG_RSP

        receiver, stack = 0x220000000, 0x220008000
        enter, transition = 0x6967e0, 0x1e97e0
        vm = machine(self.bodies[enter],self.base+enter,[(self.base+transition,self.bodies[transition])])
        vm.mem_map(receiver,0x4000)
        vm.mem_map(stack,0x1000)

        def put(offset, layout, *values):
            vm.mem_write(receiver+offset,struct.pack(layout,*values))

        put(0x774,'<I',slot)
        put(0x740,'<III',8,15,12)
        original_row = 0x740+slot*12
        put(original_row,'<III',phase,16,11)
        put(0x3100,'<II',99,0xabcdef01)
        vm.reg_write(UC_X86_REG_RCX,receiver)
        vm.reg_write(UC_X86_REG_RDX,index)
        vm.reg_write(UC_X86_REG_RSP,stack+0x808)
        exits = []

        def stop(uc,address,_size,_data):
            rva = address-self.base
            if rva in (0x696810,0x69686d):
                exits.append(rva)
                uc.emu_stop()

        vm.hook_add(UC_HOOK_CODE,stop)
        vm.emu_start(self.base+enter,self.base+0x69686e,timeout=100000,count=100)
        accepted = phase in (0,14)
        self.assertEqual(exits,[0x69686d if accepted else 0x696810])
        self.assertEqual(vm.reg_read(UC_X86_REG_RAX)&0xff,int(accepted))
        self.assertEqual(struct.unpack('<II',vm.mem_read(receiver+0x3100,8)),(0,index) if accepted else (99,0xabcdef01))
        self.assertEqual(struct.unpack('<I',vm.mem_read(receiver+0x774,4))[0],0 if accepted else slot)
        if slot or not accepted:
            self.assertEqual(struct.unpack('<III',vm.mem_read(receiver+original_row,12)),(phase,16,11))
        if accepted:
            progress = 12 if slot else 11
            self.assertEqual(struct.unpack('<III',vm.mem_read(receiver+0x740,12)),(0xffffffff,10,progress))
        elif slot:
            self.assertEqual(struct.unpack('<III',vm.mem_read(receiver+0x740,12)),(8,15,12))

    @private_evidence
    def test_pinned_receiver_rejects_busy_rows_and_schedules_row_zero(self):
        self.evidence()
        for phase, slot, index in product((0,10,14),range(4),(0,23,179)):
            with self.subTest(phase=phase,slot=slot,index=index):
                self.receive(phase,slot,index)


if __name__ == '__main__':
    unittest.main()
