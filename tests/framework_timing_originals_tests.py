"""Opt-in Daybreak II Framework timing originals; no game or callable ABI claim.

Reconstruct with freeze_engine_evidence.py on the pinned executable using entries
2fc60,57b1d0,66c3b0,586e30 and words94de00,93e978,909488. Numeric execution starts
after the unknown timer call with a supplied timer value; initialization starts
after allocation with a supplied buffer. Calls, allocation, all writers, wall
clock accuracy and receiver lifetime are outside these tests.
"""
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import unittest

from checked_emulation import bounded_run
from publication_fixtures import private_evidence

ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT/'tools'))
FIXTURE = ROOT/'tests/fixtures/daybreak2_framework_timing_originals.json'
SHA = '2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27'


def fixture():
    value = json.loads(FIXTURE.read_text(encoding='utf8'))
    if value['executable_sha256'] != SHA or value['runtime_profile_accepted'] is not False:
        raise ValueError('Wrong Framework timing original scope')
    return value


def f32(value):
    try:
        return struct.unpack('<f', struct.pack('<f', value))[0]
    except OverflowError:
        return math.copysign(float('inf'), value)


def divide(a, b):
    if b == 0:
        if a == 0 or math.isnan(a):
            return float('nan')
        return math.copysign(float('inf'), math.copysign(1.,a)*math.copysign(1.,b))
    return f32(a/b)


def selected(a, b, minimum):
    # SSE MINSS/MAXSS select the second operand on unordered/equal inputs.
    if math.isnan(a) or math.isnan(b) or a == b:
        return b
    return min(a, b) if minimum else max(a, b)


def expected(timer, denominator_a, denominator_b, scale, history, index, count):
    low = divide(1., f32(denominator_b)); high = divide(1., f32(denominator_a))
    step = selected(low, selected(f32(timer), high, True), False)
    history = list(history); history[index] = step; count = min(count+1, 16)
    total = 0.
    for value in history[:count]:
        total = f32(total+value)
    average = divide(total, f32(count))
    return dict(raw=step, scaled=f32(step*scale), smoothed=f32(average*scale), average=average,
                index=(index+1)&15, count=count, history=history)


def machine(value, entry):
    from scene_actor_spatial_originals_tests import machine as original_machine
    row = next(r for r in value['fixtures'] if r['entry'] == entry)
    base = value['preferred_image_base']
    words = [(base+w['rva'], bytes.fromhex(w['code_hex'])) for w in value['pointer_words']]
    return original_machine(bytes.fromhex(row['function']['code_hex']), base+entry, words)


def numerical_cases():
    cases = [(1/75,30,120,1.,n if n < 16 else 0,n) for n in range(17)]
    cases += [(1/90,30,144,.5,i,16) for i in range(16)]
    cases += [(dt,30,120,2.,7,16) for dt in (-1.,-0.,1e-8,1/120,1/30,2.)]
    cases += [(1/75,30,120,scale,5,16) for scale in (0.,-0.,-1.,2.,100.,float('inf'),-float('inf'),float('nan'))]
    cases += [(dt,a,b,1.,0,0) for dt,a,b in [(float('nan'),30,120),(float('inf'),30,120),(-float('inf'),30,120),
                                           (1.,0,0),(1.,0,120),(1.,30,0),(1.,0xffffffff,0xffffffff)]]
    return cases


class FrameworkTimingOriginals(unittest.TestCase):
    @private_evidence
    def test_complete_own_families_root_constant_and_smoothed_consumer(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86_const import X86_OP_MEM, X86_REG_RIP
        value = fixture(); self.assertEqual(value['preferred_image_base'], 0x140000000)
        rows = {r['entry']:r['function'] for r in value['fixtures']}
        expected_sizes = {0x2fc60:828, 0x57b1d0:2919, 0x66c3b0:6457, 0x586e30:1477}
        self.assertEqual(set(rows), set(expected_sizes)); decoder = Cs(CS_ARCH_X86, CS_MODE_64); decoder.detail = True
        decoded = {}
        for entry, fn in rows.items():
            raw = bytes.fromhex(fn['code_hex']); self.assertEqual(len(raw), expected_sizes[entry])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), fn['walk']['body_sha256'])
            self.assertTrue(fn['walk']['complete_static_walk']); self.assertEqual(fn['walk']['unresolved'], [])
            decoded.update({i.address:i for i in decoder.disasm(raw, entry)})
        sites = {
            0x2fc95:('call','0x57b1d0'),
            0x57bc46:('mov','qword ptr [rbx], rax'),
            0x57bc6f:('mov','dword ptr [rbx + 0x3c], esi'),
            0x57bc72:('mov','dword ptr [rbx + 0x40], 0x3f800000'),
            0x66d9b9:('minss','xmm1, xmm2'), 0x66d9bd:('maxss','xmm3, xmm1'),
            0x66d9c1:('movss','dword ptr [r15 + 0x34], xmm3'),
            0x66d9d0:('movss','dword ptr [r15 + 0x38], xmm0'),
            0x66d9dd:('movss','dword ptr [rcx + rax*4], xmm3'),
            0x66d9e7:('and','eax, 0xf'), 0x66d9fa:('cmova','edx, eax'),
            0x66da2d:('divss','xmm1, xmm0'),
            0x66da36:('movss','xmm0, dword ptr [r15 + 0x84]'),
            0x66da3f:('mulss','xmm0, dword ptr [r15 + 0x40]'),
            0x66da45:('movss','dword ptr [r15 + 0x3c], xmm0'),
            0x586e94:('movss','xmm1, dword ptr [rbp + 0x3c]'),
            0x586ff3:('movss','xmm1, dword ptr [rbp + 0x3c]'),
            0x66db63:('call','0x586e30')}
        for at, text in sites.items():
            self.assertEqual((decoded[at].mnemonic, decoded[at].op_str), text, hex(at))
        for at, target in [(0x57bc3f,0x93e978),(0x57bd1a,0xa7ebf0),(0x66d5e9,0xa7ebf0),(0x66d851,0x94de00)]:
            i = decoded[at]
            self.assertEqual([i.address+i.size+o.mem.disp for o in i.operands if o.type == X86_OP_MEM and o.mem.base == X86_REG_RIP], [target])
        words = {w['rva']:bytes.fromhex(w['code_hex']) for w in value['pointer_words']}
        self.assertEqual(struct.unpack_from('<I', words[0x94de00])[0], 0x3f800000)
        self.assertEqual(struct.unpack('<Q', words[0x93e978])[0]-value['preferred_image_base'], 0x5863a0)
        self.assertEqual(struct.unpack('<Q', words[0x909488])[0]-value['preferred_image_base'], 0x33c60)
        import framework_timing as timing
        header=(ROOT/'src/windows/framework_timing.h').read_text(encoding='utf8')
        self.assertEqual(timing.PROFILE['sha256'],SHA)
        for entry,size,digest in timing.PINS:
            self.assertEqual(len(bytes.fromhex(rows[entry]['code_hex'])),size)
            self.assertEqual(rows[entry]['walk']['body_sha256'],digest)
            self.assertIn('{'+hex(entry)+','+str(size)+',"'+digest+'"}',header)

    @private_evidence
    def test_selected_initialization_after_allocation_keeps_zero_steps_and_unit_scale(self):
        from unicorn.x86_const import UC_X86_REG_RBX, UC_X86_REG_RSI
        value = fixture(); uc = machine(value, 0x57b1d0); target = 0x200000000
        uc.mem_map(target, 0x1000); original = bytes([0xa5])*0x1000; uc.mem_write(target, original)
        uc.reg_write(UC_X86_REG_RBX, target); uc.reg_write(UC_X86_REG_RSI, 0)
        base = value['preferred_image_base']
        bounded_run(uc, base + 0x57bc3f, base + 0x57bc79, timeout=100000, count=100)
        actual = bytes(uc.mem_read(target, 0x1000)); expected_bytes = bytearray(original)
        struct.pack_into('<Q', expected_bytes, 0, value['preferred_image_base']+0x93e978)
        expected_bytes[8:0xd] = bytes(5); expected_bytes[0x18:0x28] = bytes(16)
        struct.pack_into('<I', expected_bytes, 0x28, 60); struct.pack_into('<Q', expected_bytes, 0x2c, 60)
        expected_bytes[0x34:0x40] = bytes(12); struct.pack_into('<f', expected_bytes, 0x40, 1.)
        self.assertEqual(actual, bytes(expected_bytes))

    @private_evidence
    def test_original_clamp_scale_ring_and_average_against_float32_model(self):
        from unicorn import UC_HOOK_MEM_WRITE
        from unicorn.x86_const import UC_X86_REG_R15,UC_X86_REG_RDI,UC_X86_REG_XMM6,UC_X86_REG_MXCSR
        value = fixture(); target = 0x200000000; timer_at = 0x210000000
        cases = numerical_cases()
        self.assertEqual(len(cases), 54)
        for timer, a, b, scale, index, count in cases:
            with self.subTest(timer=timer,a=a,b=b,scale=scale,index=index,count=count):
                uc = machine(value, 0x66c3b0); uc.mem_map(target,0x1000); uc.mem_map(timer_at,0x1000)
                original = bytearray([0xa5]*0x1000); history = [f32((i+1)/1024) for i in range(16)]
                struct.pack_into('<II',original,0x28,a,b); struct.pack_into('<f',original,0x40,scale)
                struct.pack_into('<16f',original,0x44,*history); struct.pack_into('<II',original,0x88,index,count)
                uc.mem_write(target,bytes(original)); uc.mem_write(timer_at,struct.pack('<d',timer)); writes = []
                def write_hook(machine,access,address,size,data,user):
                    writes.append((address-target,size))
                    self.assertTrue(target+0x34 <= address < address+size <= target+0x90)
                    self.assertFalse(address < target+0x44 and address+size > target+0x40)
                uc.hook_add(UC_HOOK_MEM_WRITE,write_hook)
                uc.reg_write(UC_X86_REG_R15,target); uc.reg_write(UC_X86_REG_RDI,timer_at)
                uc.reg_write(UC_X86_REG_XMM6,0x3f800000); uc.reg_write(UC_X86_REG_MXCSR,0x1f80)
                base = value['preferred_image_base']
                bounded_run(uc, base + 0x66d98b, base + 0x66da4b, timeout=100000, count=1000)
                output = bytes(uc.mem_read(target,0x1000)); expected_value = expected(timer,a,b,f32(scale),history,index,count)
                expected_bytes = bytearray(original)
                for at,key in [(0x34,'raw'),(0x38,'scaled'),(0x3c,'smoothed'),(0x84,'average')]:
                    struct.pack_into('<f',expected_bytes,at,expected_value[key])
                struct.pack_into('<16f',expected_bytes,0x44,*expected_value['history'])
                struct.pack_into('<II',expected_bytes,0x88,expected_value['index'],expected_value['count'])
                # Finite values and signed zeros compare bit-for-bit. NaN payload
                # selection is not the public copied contract; verify its class.
                for at in range(0,len(output),4):
                    wanted = bytes(expected_bytes[at:at+4]); got = output[at:at+4]
                    if at in range(0x34,0x40,4) or at in range(0x44,0x88,4):
                        n = struct.unpack('<f',wanted)[0]
                        if math.isnan(n):
                            self.assertTrue(math.isnan(struct.unpack('<f',got)[0])); continue
                    self.assertEqual(got,wanted,hex(at))
                self.assertGreaterEqual(len(writes),8)


if __name__ == '__main__':
    unittest.main()
