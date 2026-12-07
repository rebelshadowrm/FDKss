"""Replay selected pinned Kyoto source submissions using synthetic XAudio2 receivers."""
import json
from pathlib import Path
import struct
import unittest

from pn_framework_shutdown_originals_tests import bounded_run, set_stack
from pn_meshbatch_release_originals_tests import RETURN, STACK, emulator, store, value
from publication_fixtures import private_evidence
from sky_window_size_originals_tests import decode
from verify_framework_restoration import PROFILES


FIXTURE = Path(__file__).with_name('fixtures') / 'kyoto_audio_submission_originals.json'
AUDIO_START_FIXTURE = FIXTURE.with_name('kyoto_audio_start_originals.json')
INDEXED_START_FIXTURE = FIXTURE.with_name('kyoto_audio_indexed_start_originals.json')
MASTER, AUDIO_MAIN, AUDIO_OUT, OPTION_GAIN = 0x5b8920, 0x5bade0, 0x5e13d0, 0x38c960
OUTPUT_START, OUTPUT_FORMAT = 0x5e0e70, 0x5e17b0
INDEXED_START, INDEXED_RESUME = 0x5de890, 0x5deb00
VOICE_OWNER, VOICE, DATA = 0x231000000, 0x231100000, 0x231200000


def originals(path=FIXTURE):
    frozen = json.loads(path.read_bytes())
    if (frozen['format'],frozen['version'],frozen['executable_sha256']) != (
            'fdkss.frozen_engine_evidence',1,PROFILES['kyoto_xanadu.exe']['sha256']):
        raise ValueError('Unexpected Kyoto audio executable')
    bodies = {row['entry']:row['function'] for row in frozen['fixtures']}
    if not all(body['walk']['complete_static_walk'] for body in bodies.values()):
        raise ValueError('Incomplete original Kyoto audio body')
    return frozen,bodies


class KyotoAudioSubmissionOriginals(unittest.TestCase):
    @private_evidence
    def test_indexed_start_and_submit_select_the_same_layout(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64

        frozen,bodies = originals(INDEXED_START_FIXTURE)
        base = frozen['preferred_image_base']
        words = {row['rva']:int.from_bytes(bytes.fromhex(row['code_hex']),'little')-base
                 for row in frozen['pointer_words']}
        self.assertEqual(words,{0xa46840:0xa8f218,0xa46858:0x5d9800,0xa46868:0x5df360,
                                0xa46978:INDEXED_START,0xa469c0:INDEXED_RESUME,0xa46988:0x5d82d0,
                                0xa469a8:0x5d8420,0xa433e8:AUDIO_MAIN})
        cs = Cs(CS_ARCH_X86, CS_MODE_64)
        cs.detail = True
        rows = {entry:decode(cs,bodies[entry]) for entry in (INDEXED_START,INDEXED_RESUME,AUDIO_MAIN)}
        for entry,array,count,site,method in (
                (INDEXED_START,0x5de971,0x5de97d,0x5de9ab,0x98),
                (INDEXED_RESUME,0x5deb14,0x5deb22,0x5deb7d,0x98),
                (AUDIO_MAIN,0x5bb1b2,0x5bb1be,0x5bb211,0xa8)):
            code = rows[entry]
            self.assertTrue(code[array].op_str.endswith(' + 0xe8]'))
            self.assertTrue(code[count].op_str.endswith(' + 0xf0]'))
            self.assertEqual(code[site].op_str,f'qword ptr [rax + {method:#x}]')
        start = rows[INDEXED_START]
        self.assertEqual((start[0x5de960].op_str,start[0x5de96e].op_str),
                         ('qword ptr [rax + 0x10]','qword ptr [rax + 0x20]'))
        self.assertEqual((start[0x5de9a5].op_str,rows[INDEXED_RESUME][0x5deb77].op_str),
                         ('r8d, dword ptr [r8 + 0x18]','r8d, dword ptr [r8 + 0x18]'))

    @private_evidence
    def test_indexed_voice_immediate_deferred_and_refused_start(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R8, UC_X86_REG_R9, UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX,
                                      UC_X86_REG_RIP, UC_X86_REG_RSP, UC_X86_REG_XMM2)

        frozen,bodies = originals(INDEXED_START_FIXTURE)
        base = frozen['preferred_image_base']
        sources, control, states = VOICE_OWNER+0x100,VOICE_OWNER+0x200,VOICE_OWNER+0x400
        state = states+0x180
        scratch = DATA+0x558
        stream = VOICE+0x80
        refused = 0x80004005
        cases = (
            ('immediate',0,2,VOICE,0,0,True,(1,0),False),
            ('immediate failure',0,2,VOICE,41,refused,False,(0,0),False),
            ('deferred',1,2,VOICE,41,0,True,(1,1),True),
            ('deferred resume failure',1,2,VOICE,41,refused,True,(1,1),True),
            ('positive HRESULT',0,2,VOICE,0,1,True,(1,0),False),
            ('absent voice',0,2,0,0,0,False,(0,0),False),
            ('index beyond voice count',0,1,VOICE,41,0,False,(0,0),False),
        )
        first_prep = (0x5de92f,0x5de94d,0x5de960,0x5de96e)
        for label,defer,count,source,operation,hr,success,flags,resume in cases:
            with self.subTest(label=label):
                uc = emulator(frozen,bodies,(INDEXED_START,INDEXED_RESUME))
                for page in (VOICE_OWNER,VOICE,DATA):
                    uc.mem_map(page,0x1000)
                set_stack(uc)
                rsp = uc.reg_read(UC_X86_REG_RSP)
                owned = ((0,VOICE_OWNER+0x800),(8,control),(0xa8,states),(0xb8,DATA),(0xe8,sources))
                for offset,word in owned:
                    store(uc,VOICE_OWNER+offset,word)
                for offset,word in ((0xb0,2),(0xc0,2),(0xf0,count)):
                    store(uc,VOICE_OWNER+offset,word,4)
                store(uc,sources+8,source)
                store(uc,control+0x18,operation,4)
                store(uc,state+0x80,stream)
                store(uc,state+0x74,316,4)
                store(uc,VOICE,VOICE+0x100)
                seen = []

                def call(machine,address,size,_):
                    at = address-base
                    rcx,rdx,r8,r9 = (machine.reg_read(reg) for reg in (
                        UC_X86_REG_RCX,UC_X86_REG_RDX,UC_X86_REG_R8,UC_X86_REG_R9))
                    if at in first_prep:
                        seen.append(at)
                        if at==0x5de92f:
                            self.assertEqual((rcx,rdx,r8,r9),(scratch+8,state+0x108,316,stream))
                        elif at==0x5de94d:
                            self.assertEqual((rcx,rdx,r8,r9),(scratch+0x60,state+0x120,VOICE_OWNER+0xc4,VOICE_OWNER+0xd4))
                        elif at==0x5de960:
                            self.assertEqual((rcx,rdx,r9&0xff),(VOICE_OWNER,1,1))
                            self.assertEqual(machine.reg_read(UC_X86_REG_XMM2)&0xffffffff,0)
                        else:
                            self.assertEqual((rcx,rdx,r8&0xff),(VOICE_OWNER,1,1))
                    elif at in (0x5de9ab,0x5deb7d):
                        seen.append(at)
                        self.assertEqual((rcx,rdx,r8),(VOICE,0,operation))
                        machine.reg_write(UC_X86_REG_RAX,hr)
                    machine.reg_write(UC_X86_REG_RIP,address+size)

                for site in (*first_prep,0x5de9ab,0x5deb7d,0x5de9e4,0x5debc3):
                    uc.hook_add(UC_HOOK_CODE,call,begin=base+site,end=base+site)
                for reg,word in ((UC_X86_REG_RCX,VOICE_OWNER),(UC_X86_REG_RDX,1),(UC_X86_REG_R8,defer)):
                    uc.reg_write(reg,word)
                bounded_run(uc,base+INDEXED_START,RETURN,count=200)
                expected = (0x5de9ab,) if not defer and source and count==2 else ()
                self.assertEqual(tuple(seen),first_prep+expected)
                self.assertEqual(uc.reg_read(UC_X86_REG_RAX)&0xff,int(success))
                self.assertEqual(tuple(uc.mem_read(state+1,2)),flags)
                if resume:
                    for reg,word in ((UC_X86_REG_RSP,rsp),(UC_X86_REG_RCX,VOICE_OWNER),(UC_X86_REG_RDX,1)):
                        uc.reg_write(reg,word)
                    bounded_run(uc,base+INDEXED_RESUME,RETURN,count=100)
                    self.assertEqual(seen[-1],0x5deb7d)
                    self.assertEqual(uc.reg_read(UC_X86_REG_RAX)&0xff,int(hr==0))
                    self.assertEqual(tuple(uc.mem_read(state+1,2)),(1,int(hr!=0)))

    @private_evidence
    def test_output_create_start_gain_and_submit_hold_the_expected_slots(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64

        frozen,bodies = originals(AUDIO_START_FIXTURE)
        base = frozen['preferred_image_base']
        words = {row['rva']:bytes.fromhex(row['code_hex']) for row in frozen['pointer_words']}
        self.assertEqual({at:int.from_bytes(words[at],'little')-base for at in (0xa47070,0xa47080,0xa433b8)},
                         {0xa47070:OUTPUT_START,0xa47080:AUDIO_OUT,0xa433b8:0x5b55e0})
        cs = Cs(CS_ARCH_X86,CS_MODE_64)
        cs.detail = True
        start = decode(cs,bodies[OUTPUT_START])
        submit = decode(cs,bodies[AUDIO_OUT])
        self.assertEqual(start[0x5e1048].op_str,'r10, qword ptr [rax + 0x28]')
        self.assertEqual(start[0x5e1064].mnemonic,'js')
        self.assertEqual(start[0x5e1072].op_str,'qword ptr [r12], rax')
        self.assertEqual(start[0x5e115e].op_str,'qword ptr [rax + 0x98]')
        self.assertEqual(start[0x5e1171].op_str,'qword ptr [rax + 0x60]')
        self.assertEqual(start[0x5e0ee5].op_str,submit[0x5e142e].op_str)
        self.assertEqual(start[0x5e1178].op_str,submit[0x5e158a].op_str)
        self.assertEqual(submit[0x5e15bd].op_str,'qword ptr [rax + 0xa8]')
        self.assertEqual(submit[0x5e15d6].op_str,submit[0x5e142e].op_str)

    @private_evidence
    def test_output_fresh_voice_uses_start_then_zero_gain_and_handles_early_failures(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R8, UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RDX,
                                      UC_X86_REG_RIP, UC_X86_REG_RSP, UC_X86_REG_XMM1)

        frozen,bodies = originals(AUDIO_START_FIXTURE)
        base = frozen['preferred_image_base']
        source_words = {row['rva']:bytes.fromhex(row['code_hex']) for row in frozen['pointer_words']}
        source_words[0xb6dd30] = struct.pack('<Q',DATA)
        config = VOICE_OWNER+0x600
        selector = VOICE_OWNER+0x680
        engine = VOICE_OWNER+0x700
        send = VOICE_OWNER+0x800
        state = VOICE_OWNER+0x1c8  # Selected output index 1.
        refused = 0x80004005
        cases = (
            ('success',1,False,0,True,0,0,True,
             ('lock','select','create','allocate','start','zero-gain','unlock')),
            ('start HRESULT',1,False,0,True,refused,0,True,
             ('lock','select','create','allocate','start','zero-gain','unlock')),
            ('gain HRESULT',1,False,0,True,0,refused,True,
             ('lock','select','create','allocate','start','zero-gain','unlock')),
            ('create HRESULT',1,False,refused,True,0,0,False,('lock','select','create','unlock','discard')),
            ('allocation failure',1,False,0,False,0,0,False,('lock','select','create','allocate','unlock','discard')),
            ('existing output',1,True,0,True,0,0,False,('lock','unlock')),
            ('invalid output',4,False,0,True,0,0,False,('discard',)),
        )
        sites = {
            0x5e0ee5:'lock',0x5e0ffb:'select',0x5e105f:'create',0x5e10de:'allocate',
            0x5e115e:'start',0x5e1171:'zero-gain',0x5e1178:'unlock',0x5e1129:'unlock',0x5e0f45:'unlock',
            0x5e11ab:'unlock',0x5e11b9:'unlock',0x5e11e5:'discard',
            0x5e0f39:'log',0x5e0f61:'log',0x5e1145:'log',0x5e119f:'log',0x5e11d7:'log',0x5e11f4:'cookie',
        }
        for label,index,existing,create_hr,allocate,start_hr,gain_hr,success,order in cases:
            with self.subTest(label=label):
                words = [(base+at,raw) for at,raw in source_words.items()]
                uc = emulator(frozen,bodies,(OUTPUT_START,OUTPUT_FORMAT),words)
                for page in (VOICE_OWNER,VOICE,DATA):
                    uc.mem_map(page,0x1000)
                set_stack(uc)
                words = ((VOICE_OWNER,VOICE_OWNER+0x900), (VOICE_OWNER+0x500,selector),
                         (VOICE_OWNER+0x4f8,engine+0x80), (engine+0x80,engine), (engine,engine+0x100),
                         (selector,selector+0x100), (send,VOICE_OWNER+0x950),(VOICE,VOICE+0x80))
                for address,word in words:
                    store(uc,address,word)
                store(uc,VOICE_OWNER+0xac,48000,4)
                uc.mem_write(config,struct.pack('<5I',1,2,0,512,48000))
                if existing:
                    store(uc,state,VOICE)
                seen = []
                held = False

                def call(machine,address,size,_):
                    nonlocal held
                    event = sites[address-base]
                    rcx,rdx,r8 = (machine.reg_read(reg) for reg in (UC_X86_REG_RCX,UC_X86_REG_RDX,UC_X86_REG_R8))
                    if event not in ('log','cookie'):
                        seen.append(event)
                    if event=='lock':
                        self.assertFalse(held)
                        self.assertEqual(rcx,VOICE_OWNER+0x58)
                        held = True
                        machine.reg_write(UC_X86_REG_RAX,0)
                    elif event=='unlock':
                        self.assertTrue(held)
                        self.assertEqual(rcx,VOICE_OWNER+0x58)
                        held = False
                    elif event=='select':
                        self.assertTrue(held)
                        self.assertEqual((rcx,r8 & 0xffffffff),(selector,1))
                        machine.reg_write(UC_X86_REG_RAX,send)
                    elif event=='create':
                        self.assertTrue(held)
                        self.assertEqual((rcx,value(machine,state)),(engine,0))
                        self.assertEqual(struct.unpack('<HHIIHHH',bytes(machine.mem_read(r8,18))),
                                         (1,2,48000,192000,4,16,0))
                        rsp = machine.reg_read(UC_X86_REG_RSP)
                        self.assertEqual(value(machine,rsp+0x20,4),0x40800000)
                        self.assertEqual(value(machine,rsp+0x28),state+0x100)
                        if create_hr==0:
                            store(machine,rdx,VOICE)
                        machine.reg_write(UC_X86_REG_RAX,create_hr)
                    elif event=='allocate':
                        self.assertTrue(held)
                        self.assertEqual((rcx,rdx,value(machine,state)),(DATA+8,6144,VOICE))
                        machine.reg_write(UC_X86_REG_RAX,DATA if allocate else 0)
                    elif event in ('start','zero-gain'):
                        self.assertTrue(held)
                        self.assertEqual((rcx,r8,value(machine,state)),(VOICE,0,VOICE))
                        self.assertEqual([value(machine,state+at) for at in (0x60,0x68,0x70,0x80,0x88,0xf0)],
                                         [DATA,DATA+2048,DATA+4096,6144,2048,DATA])
                        if event=='start':
                            self.assertEqual(rdx,0)
                            machine.reg_write(UC_X86_REG_RAX,start_hr)
                        else:
                            self.assertEqual(machine.reg_read(UC_X86_REG_XMM1)&0xffffffff,0)
                            machine.reg_write(UC_X86_REG_RAX,gain_hr)
                    elif event=='discard':
                        self.assertFalse(held)
                        self.assertEqual((rcx,rdx & 0xffffffff),(VOICE_OWNER,index))
                    machine.reg_write(UC_X86_REG_RIP,address+size)

                for site in sites:
                    uc.hook_add(UC_HOOK_CODE,call,begin=base+site,end=base+site)
                for reg,word in ((UC_X86_REG_RCX,VOICE_OWNER),(UC_X86_REG_RDX,index),(UC_X86_REG_R8,config)):
                    uc.reg_write(reg,word)
                bounded_run(uc,base+OUTPUT_START,RETURN,count=500)
                self.assertFalse(held)
                self.assertEqual(tuple(seen),order)
                self.assertEqual(uc.reg_read(UC_X86_REG_RAX)&0xff,int(success))

    @private_evidence
    def test_master_initializers_virtual_submission_sites_and_option_calls(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64

        frozen,bodies = originals()
        base = frozen['preferred_image_base']
        self.assertEqual({row['rva']:int.from_bytes(bytes.fromhex(row['code_hex']),'little')-base
                          for row in frozen['pointer_words']},
                         {0xa433e8:AUDIO_MAIN,0xa47080:AUDIO_OUT,0xa43130:0x5b8d60,
                          0xa43140:0x5b9500,0xa433b8:0x5b55e0})
        cs = Cs(CS_ARCH_X86,CS_MODE_64)
        cs.detail = True
        master = decode(cs,bodies[MASTER])
        self.assertEqual([master[rva].op_str for rva in (0x5b8b07,0x5b8ba9,0x5b8bb2,0x5b8bc5,0x5b8bd8)],
                         [f'qword ptr [rax + {hex(offset)}]' for offset in (0x38,0x60,0x180,0x170,0x3f8)])
        main = decode(cs,bodies[AUDIO_MAIN])
        out = decode(cs,bodies[AUDIO_OUT])
        self.assertEqual(main[0x5bae07].op_str,'r15, rdx')
        self.assertEqual(main[0x5bb1b2].op_str,'rcx, qword ptr [r15 + 0xe8]')
        self.assertEqual(main[0x5bb211].op_str,out[0x5e15bd].op_str)
        self.assertEqual(out[0x5e15bd].op_str,'qword ptr [rax + 0xa8]')
        option = decode(cs,bodies[OPTION_GAIN])
        self.assertEqual([option[rva].op_str for rva in (0x38ca2c,0x38ca88,0x38cae7,0x38cb45)],
                         ['0x51c020','0x51c020','0x51c020','0x51bef0'])

    @private_evidence
    def test_indexed_source_checks_bounds_and_copies_the_prepared_buffer_descriptor(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R8, UC_X86_REG_RAX, UC_X86_REG_RBP, UC_X86_REG_RCX, UC_X86_REG_RDX,
                                      UC_X86_REG_RIP, UC_X86_REG_RSP, UC_X86_REG_R12, UC_X86_REG_R14, UC_X86_REG_R15,
                                      UC_X86_REG_XMM1, UC_X86_REG_XMM2)

        frozen,bodies = originals()
        base = frozen['preferred_image_base']
        stack, voices = STACK+0x800, VOICE_OWNER+0x300
        for array,count,index,source,end_flag,hr,stop in (
            (voices,2,1,VOICE,True,0,0x5bb21f),
            (voices,1,0,VOICE,False,0x80004005,0x5bb30d),
            (voices,1,1,VOICE,False,0,0x5bb339),
            (0,2,0,VOICE,False,0,0x5bb339),
            (voices,2,1,0,False,0,0x5bb339),
        ):
            with self.subTest(array=array,count=count,index=index,source=source,end_flag=end_flag,hr=hr):
                uc = emulator(frozen,bodies,(AUDIO_MAIN,))
                for page in (VOICE_OWNER,VOICE,STACK):
                    uc.mem_map(page,0x1000)
                store(uc,VOICE_OWNER+0xe8,array)
                store(uc,VOICE_OWNER+0xf0,count,4)
                store(uc,voices+index*8,source)
                store(uc,VOICE,VOICE+0x80)
                seen=[]

                def submit(machine,address,size,_):
                    target,buffer,wma = (machine.reg_read(reg) for reg in (UC_X86_REG_RCX,UC_X86_REG_RDX,UC_X86_REG_R8))
                    self.assertEqual((target,buffer,wma),(VOICE,stack+0xd0,0))
                    seen.append(struct.unpack('<IIQII',bytes(machine.mem_read(buffer,24))))
                    machine.reg_write(UC_X86_REG_RAX,hr)
                    machine.reg_write(UC_X86_REG_RIP,address+size)

                uc.hook_add(UC_HOOK_CODE,submit,begin=base+0x5bb211,end=base+0x5bb211)
                samples=int.from_bytes(struct.pack('<4I',15,0,50,80),'little')
                for reg,word in ((UC_X86_REG_RSP,stack),(UC_X86_REG_R15,VOICE_OWNER),(UC_X86_REG_R12,index),
                                 (UC_X86_REG_RBP,DATA),(UC_X86_REG_R14,64),(UC_X86_REG_XMM1,samples),
                                 (UC_X86_REG_XMM2,0x100 if end_flag else 0)):
                    uc.reg_write(reg,word)
                bounded_run(uc,base+0x5bb158,base+stop,count=100)
                expected = [(0x40 if end_flag else 0,64,DATA,35,30)] if array and index<count and source else []
                self.assertEqual(seen,expected)

    @private_evidence
    def test_audio_out_submits_its_ring_only_at_the_selected_wrap_boundary(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R8, UC_X86_REG_RBP, UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RDI,
                                      UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_R12, UC_X86_REG_R13)

        frozen,bodies = originals()
        base = frozen['preferred_image_base']
        frame, state = STACK+0x800, VOICE_OWNER+0xb8
        for source,offset,written,stop,wrapped,submitted in (
            (VOICE,80,20,0x5e15c3,0,True),
            (VOICE,96,9,0x5e15c3,5,True),
            (VOICE,80,19,0x5e15ec,99,False),
            (0,95,10,0x5e160a,5,False),
        ):
            with self.subTest(source=source,offset=offset,written=written):
                uc = emulator(frozen,bodies,(AUDIO_OUT,))
                for page in (VOICE_OWNER,VOICE,STACK):
                    uc.mem_map(page,0x1000)
                store(uc,frame-1,written)
                store(uc,state,source)
                store(uc,state+0x88,100)
                store(uc,state+0xf8,offset)
                store(uc,VOICE,VOICE+0x80)
                seen=[]

                def submit(machine,address,size,_):
                    rcx,rdx,r8 = (machine.reg_read(reg) for reg in (UC_X86_REG_RCX,UC_X86_REG_RDX,UC_X86_REG_R8))
                    if address==base+0x5e158a:
                        self.assertEqual(rcx,VOICE_OWNER+0x58)
                        seen.append('unlock')
                    else:
                        self.assertEqual((rcx,rdx,r8),(VOICE,frame-0x49,0))
                        # XAUDIO2_BUFFER in the SDK is byte-packed, including pContext at +0x24.
                        seen.append(struct.unpack('<IIQIIIIIQ',bytes(machine.mem_read(rdx,44))))
                    machine.reg_write(UC_X86_REG_RIP,address+size)

                for site in (0x5e158a,0x5e15bd):
                    uc.hook_add(UC_HOOK_CODE,submit,begin=base+site,end=base+site)
                for reg,word in ((UC_X86_REG_RBP,frame),(UC_X86_REG_RBX,state),(UC_X86_REG_R12,DATA),
                                 (UC_X86_REG_R13,VOICE_OWNER),(UC_X86_REG_RDI,0)):
                    uc.reg_write(reg,word)
                bounded_run(uc,base+0x5e1548,base+stop,count=80)
                self.assertEqual(value(uc,state+0xf8),wrapped)
                self.assertEqual(seen,['unlock',(0,100,DATA,0,0,0,0,0,DATA)] if submitted else [])

    @private_evidence
    def test_option_gain_helpers_enqueue_commands_and_recycle_on_refusal(self):
        from unicorn import UC_HOOK_CODE
        from unicorn.x86_const import (UC_X86_REG_R8, UC_X86_REG_RAX, UC_X86_REG_RBP, UC_X86_REG_RBX, UC_X86_REG_RCX, UC_X86_REG_RDI,
                                      UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSP, UC_X86_REG_XMM6, UC_X86_REG_XMM7)

        frozen,bodies = originals()
        base = frozen['preferred_image_base']
        queue,message,payload = VOICE_OWNER+0x200, VOICE_OWNER+0x300, VOICE_OWNER+0x400
        for entry,kind,start,reset,allocate,enqueue,recycle,stop in (
            (0x51c020,8,0x51c0bd,0x51c0d4,0x51c0e9,0x51c119,0x51c132,0x51c135),
            (0x51bef0,6,0x51bf8d,0x51bfa4,0x51bfb9,0x51bfe9,0x51c002,0x51c005),
        ):
            for accepted in (False,True):
                with self.subTest(kind=kind,accepted=accepted):
                    uc = emulator(frozen,bodies,(entry,),[(base+0xb6dd30,struct.pack('<Q',DATA))])
                    for page in (VOICE_OWNER,STACK):
                        uc.mem_map(page,0x1000)
                    store(uc,VOICE_OWNER+0xa0,queue)
                    store(uc,queue,VOICE_OWNER+0x500)
                    seen = []

                    def call(machine,address,size,_):
                        rcx,rdx,r8 = (machine.reg_read(reg) for reg in (UC_X86_REG_RCX,UC_X86_REG_RDX,UC_X86_REG_R8))
                        at = address-base
                        if at==reset:
                            seen.append('reset')
                            self.assertEqual(rcx,message+0x10)
                        elif at==allocate:
                            seen.append('allocate')
                            self.assertEqual((rcx,rdx),(DATA+8,16))
                            machine.reg_write(UC_X86_REG_RAX,payload)
                        elif at==enqueue:
                            seen.append('enqueue')
                            self.assertEqual((rcx,rdx,r8),(queue,0,message))
                            self.assertEqual((value(machine,message+4,4),value(machine,message+8,4),value(machine,message+0x10)),
                                             (0,kind,payload))
                            self.assertEqual(bytes(machine.mem_read(payload,16)),struct.pack('<IffI',3,1e-5,0,0))
                            machine.reg_write(UC_X86_REG_RAX,int(accepted))
                        else:
                            seen.append('recycle')
                            self.assertEqual((rcx,rdx),(queue,message))
                        machine.reg_write(UC_X86_REG_RIP,address+size)

                    for site in (reset,allocate,enqueue,recycle):
                        uc.hook_add(UC_HOOK_CODE,call,begin=base+site,end=base+site)
                    gain = int.from_bytes(struct.pack('<f',1e-5),'little')
                    for reg,word in ((UC_X86_REG_RAX,message),(UC_X86_REG_RBX,message),(UC_X86_REG_RBP,3),
                                     (UC_X86_REG_RDI,VOICE_OWNER),(UC_X86_REG_RSP,STACK+0x800),
                                     (UC_X86_REG_XMM6,gain),(UC_X86_REG_XMM7,0)):
                        uc.reg_write(reg,word)
                    bounded_run(uc,base+start,base+stop,count=80)
                    self.assertEqual(seen,['reset','allocate','enqueue']+([] if accepted else ['recycle']))


if __name__ == '__main__':
    unittest.main()
