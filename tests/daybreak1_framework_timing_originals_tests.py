"""Own Daybreak I Framework timing, separately pinned from Daybreak II.

Freeze entries31770,3f3df0,4cddb0,3ffdb0 and words7ea4b4,7dd8a8 from the exact
089f044a build. Selected initialization starts after allocation; scalar execution
starts after the unknown timer call with the separately established RSI/R15,
R13=16, EDI=0 and XMM6=1 context. No native call/lifetime/whole-ABI claim.
"""
import hashlib,json,math,struct,sys,unittest
from pathlib import Path
from publication_fixtures import private_evidence
from framework_timing_originals_tests import machine,expected,f32,numerical_cases
ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/'tests/fixtures/daybreak1_framework_timing_originals.json'
SHA='089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a'


def fixture():
    value=json.loads(FIXTURE.read_text(encoding='utf8'))
    if value['executable_sha256']!=SHA or value['runtime_profile_accepted'] is not False:raise ValueError('Wrong own timing proof')
    return value


def dominates(fn,source,target):
    """Normal intraprocedural edges only; calls return, exceptions unmodelled."""
    start=int(fn['walk']['function_rva'],16);edges={}
    for edge in fn['walk']['edges']:
        if not edge['external']:edges.setdefault(int(edge['source'],16),[]).append(int(edge['destination'],16))
    pending=[start];visited=set()
    while pending:
        at=pending.pop()
        if at==source or at in visited:continue
        if at==target:return False
        visited.add(at);pending.extend(edges.get(at,[]))
    return True


class DaybreakTimingOriginals(unittest.TestCase):
    @private_evidence
    def test_own_families_root_constant_and_upstream_register_context(self):
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        from capstone.x86_const import X86_OP_MEM,X86_REG_RIP
        value=fixture();rows={r['entry']:r['function'] for r in value['fixtures']}
        sizes={0x31770:866,0x3f3df0:2847,0x4cddb0:6247,0x3ffdb0:1346}
        self.assertEqual(set(rows),set(sizes));d=Cs(CS_ARCH_X86,CS_MODE_64);d.detail=True;decoded={}
        for entry,fn in rows.items():
            raw=bytes.fromhex(fn['code_hex']);self.assertEqual(len(raw),sizes[entry]);self.assertTrue(fn['walk']['complete_static_walk'])
            self.assertEqual(fn['walk']['unresolved'],[]);self.assertEqual(hashlib.sha256(raw).hexdigest(),fn['walk']['body_sha256'])
            decoded.update({i.address:i for i in d.disasm(raw,entry)})
        for at,text in {
            0x4cddef:('xor','edi, edi'),0x4ce224:('xor','edi, edi'),0x4cf31b:('mov','r13d, 0x10'),
            0x4cf333:('mov','eax, dword ptr [rsi + 0x28]'),0x4cf357:('movsd','xmm1, qword ptr [r15]'),
            0x4cf360:('minss','xmm1, xmm2'),0x4cf364:('maxss','xmm3, xmm1'),
            0x4cf368:('movss','dword ptr [rsi + 0x34], xmm3'),0x4cf375:('movss','dword ptr [rsi + 0x38], xmm0'),
            0x4cf38e:('and','eax, 0xf'),0x4cf39f:('cmp','edx, r13d'),0x4cf3a2:('cmova','edx, r13d'),
            0x4cf3b0:('mov','dword ptr [rsi + 0x84], edi'),0x4cf3f9:('movss','dword ptr [rsi + 0x3c], xmm0'),
            0x3f4845:('mov','dword ptr [rbx + 0x3c], edi'),0x3f4848:('mov','dword ptr [rbx + 0x40], 0x3f800000')}.items():
            self.assertEqual((decoded[at].mnemonic,decoded[at].op_str),text,hex(at))
        for at,target in [(0x4cf220,0x90edf0),(0x4cf313,0x7ea4b4),(0x3f4815,0x7dd8a8),(0x3f48f0,0x90edf0)]:
            i=decoded[at];self.assertEqual([i.address+i.size+o.mem.disp for o in i.operands if o.type==X86_OP_MEM and o.mem.base==X86_REG_RIP],[target])
        main=rows[0x4cddb0]
        for source in (0x4cddef,0x4cf220,0x4cf313,0x4cf31b):self.assertTrue(dominates(main,source,0x4cf333),hex(source))
        words={w['rva']:bytes.fromhex(w['code_hex']) for w in value['pointer_words']}
        self.assertEqual(struct.unpack_from('<I',words[0x7ea4b4])[0],0x3f800000)
        self.assertEqual(struct.unpack('<Q',words[0x7dd8a8])[0]-value['preferred_image_base'],0x3ff440)
        # The cleanup branch overwrites RSI but exits before the producer.
        self.assertEqual((decoded[0x4cf2fb].mnemonic,decoded[0x4cf2fb].op_str),('jmp','0x4cf5c8'))
        import framework_timing as timing
        own=timing.PROFILES['daybreak1'];self.assertEqual(own['sha256'],SHA)
        self.assertEqual((own['root'],own['table'],own['one']),(0x90edf0,0x7dd8a8,0x7ea4b4))
        header=(ROOT/'src/windows/framework_timing.h').read_text(encoding='utf8')
        self.assertIn('0x90edf0,0x7dd8a8,0x90ec38,0x7ea4b4',header)
        for entry,size,digest in own['pins']:
            self.assertEqual(len(bytes.fromhex(rows[entry]['code_hex'])),size)
            self.assertEqual(rows[entry]['walk']['body_sha256'],digest)
            self.assertIn('{'+hex(entry)+','+str(size)+',"'+digest+'"}',header)

    @private_evidence
    def test_own_post_allocation_initializer_values_and_canaries(self):
        from unicorn.x86_const import UC_X86_REG_RBX,UC_X86_REG_RDI
        value=fixture();uc=machine(value,0x3f3df0);target=0x200000000;uc.mem_map(target,0x1000)
        original=bytes([0xa5])*0x1000;uc.mem_write(target,original);uc.reg_write(UC_X86_REG_RBX,target);uc.reg_write(UC_X86_REG_RDI,0)
        uc.emu_start(value['preferred_image_base']+0x3f4815,value['preferred_image_base']+0x3f484f,timeout=100000,count=100)
        expected_bytes=bytearray(original);struct.pack_into('<Q',expected_bytes,0,value['preferred_image_base']+0x7dd8a8)
        expected_bytes[8:0xd]=bytes(5);expected_bytes[0x18:0x28]=bytes(16)
        struct.pack_into('<I',expected_bytes,0x28,60);struct.pack_into('<Q',expected_bytes,0x2c,60)
        expected_bytes[0x34:0x40]=bytes(12);struct.pack_into('<f',expected_bytes,0x40,1.)
        self.assertEqual(bytes(uc.mem_read(target,0x1000)),bytes(expected_bytes))

    @private_evidence
    def test_own_producer_matches_independent_numeric_contract(self):
        from unicorn import UC_HOOK_MEM_WRITE
        from unicorn.x86_const import UC_X86_REG_RSI,UC_X86_REG_R15,UC_X86_REG_R13,UC_X86_REG_RDI,UC_X86_REG_XMM6,UC_X86_REG_MXCSR
        value=fixture();target=0x200000000;timer_at=0x210000000;cases=numerical_cases();self.assertEqual(len(cases),54)
        for timer,a,b,scale,index,count in cases:
            with self.subTest(timer=timer,a=a,b=b,scale=scale,index=index,count=count):
                uc=machine(value,0x4cddb0);uc.mem_map(target,0x1000);uc.mem_map(timer_at,0x1000)
                original=bytearray([0xa5]*0x1000);history=[f32((i+1)/1024) for i in range(16)]
                struct.pack_into('<II',original,0x28,a,b);struct.pack_into('<f',original,0x40,scale)
                struct.pack_into('<16f',original,0x44,*history);struct.pack_into('<II',original,0x88,index,count)
                uc.mem_write(target,bytes(original));uc.mem_write(timer_at,struct.pack('<d',timer));writes=[]
                def on_write(machine,access,address,size,data,user):
                    writes.append((address-target,size));self.assertTrue(target+0x34<=address<address+size<=target+0x90)
                    self.assertFalse(address<target+0x44 and address+size>target+0x40)
                uc.hook_add(UC_HOOK_MEM_WRITE,on_write)
                for reg,n in [(UC_X86_REG_RSI,target),(UC_X86_REG_R15,timer_at),(UC_X86_REG_R13,16),(UC_X86_REG_RDI,0),
                              (UC_X86_REG_XMM6,0x3f800000),(UC_X86_REG_MXCSR,0x1f80)]:uc.reg_write(reg,n)
                uc.emu_start(value['preferred_image_base']+0x4cf333,value['preferred_image_base']+0x4cf3fe,timeout=100000,count=1000)
                output=bytes(uc.mem_read(target,0x1000));model=expected(timer,a,b,f32(scale),history,index,count);wanted=bytearray(original)
                for at,key in [(0x34,'raw'),(0x38,'scaled'),(0x3c,'smoothed'),(0x84,'average')]:struct.pack_into('<f',wanted,at,model[key])
                struct.pack_into('<16f',wanted,0x44,*model['history']);struct.pack_into('<II',wanted,0x88,model['index'],model['count'])
                for at in range(0,len(output),4):
                    got=output[at:at+4];raw=bytes(wanted[at:at+4])
                    if at in range(0x34,0x40,4) or at in range(0x44,0x88,4):
                        if math.isnan(struct.unpack('<f',raw)[0]):self.assertTrue(math.isnan(struct.unpack('<f',got)[0]));continue
                    self.assertEqual(got,raw,hex(at))
                self.assertGreaterEqual(len(writes),8)


if __name__=='__main__':unittest.main()
