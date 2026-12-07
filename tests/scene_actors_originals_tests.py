"""Opt-in own full constructor, string initializer/setter and teardown bodies.

Reconstruct with freeze_engine_evidence.py at scene_actors_profiles.h entries.
These selected paths do not prove all writers, exceptional callees or lifetime.
"""
import hashlib
import json
from pathlib import Path
import re
import unittest
from publication_fixtures import private_evidence

class Originals(unittest.TestCase):
    def check(self,game,ctor,initializer,setter,destructor,plain):
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        root=Path(__file__).resolve().parents[1]
        d=json.loads((root/'tests/fixtures/scene_actors_originals.json').read_text())
        self.assertEqual((d['format'],d['version']),('fdkss.scene-actors-originals',1))
        self.assertIs(d['runtime_profile_accepted'],False)
        p=next(p for p in d['profiles'] if p['game']==game)
        h=(root/'src/windows/scene_actors_profiles.h').read_text();a=h.index('{"'+p['sha256']+'",');z=h.find('\n{',a+1);part=h[a:z if z!=-1 else len(h)]
        pins={int(at,16):(int(n),sha) for at,n,sha in re.findall(r'\{(0x[0-9a-f]+),(\d+),"([0-9a-f]{64})"',part)}
        self.assertEqual(set(pins),{ctor,initializer,setter,destructor,plain});ins={}
        for f in p['fixtures']:
            body=f['function'];raw=bytes.fromhex(body['code_hex']);w=body['walk']
            self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),pins[f['entry']])
            self.assertTrue(w['complete_static_walk']);self.assertEqual(w['unresolved'],[])
            decoded=list(Cs(CS_ARCH_X86,CS_MODE_64).disasm(raw,f['entry']))
            self.assertEqual(sum(i.size for i in decoded),len(raw));ins.update({i.address:i for i in decoded})
        def op(at,mnemonic,operands):self.assertEqual((ins[at].mnemonic,ins[at].op_str),(mnemonic,operands),hex(at))
        op(ctor+0x1d,'add','rcx, 0x10');op(ctor+0x21,'call',hex(initializer))
        op(ctor+0x2a,'mov','dword ptr [rbx + 0x34], edi');op(ctor+0x65,'mov','dword ptr [rbx + 0x18c], 7')
        op(initializer+0x11,'mov','dword ptr [rcx + 0x20], 0');op(initializer+0x20,'mov','edx, 0x1f')
        op(initializer+0x47,'mov','byte ptr [rax + rbx], 0')
        op(setter+0xf,'lea','rdi, [rcx + 0x10]');op(setter+0x23,'mov','edx, 0x1f')
        op(setter+0x31,'mov','dword ptr [rdi + 0x20], eax');op(setter+0x4a,'mov','byte ptr [rax + rdi], 0')
        # Recover imported targets from the separately frozen PE import table.
        # This establishes bounded length and byte copy, without invoking them.
        from capstone.x86 import X86_OP_MEM,X86_REG_RIP
        detail=Cs(CS_ARCH_X86,CS_MODE_64);detail.detail=True
        for at,expected in ((setter+0x2b,'strnlen'),(setter+0x41,'strncpy')):
            i=next(detail.disasm(ins[at].bytes,at));operand=i.operands[0]
            self.assertEqual(operand.type,X86_OP_MEM);self.assertEqual(operand.mem.base,X86_REG_RIP)
            self.assertEqual(p['imports'][hex(at+i.size+operand.mem.disp)],expected)
        # Hash is computed through the input pointer, after bounded storage copy;
        # no equality between a truncated stored name and its hash is required.
        op(setter+0x4e,'movzx','eax, byte ptr [rbx]');op(setter+0x61,'lea','rcx, [rbx + 1]')
        op(setter+0x73,'mov','dword ptr [rsi + 0x34], eax');op(setter+0x8b,'mov','dword ptr [rsi + 0x34], 0xffffffff')
        op(destructor+0x49,'mov','byte ptr [rbx + 0x10], 0');op(destructor+0x53,'mov','edx, 0x1a8')
        op(plain+0x3f,'mov','byte ptr [rbx + 0x10], 0')

    @private_evidence
    def test_original_own_names_and_opaque_flags(self):self.check('ysx',0x68c650,0x78310,0x68c7c0,0x68c6e0,0x68c750)

    @private_evidence
    def test_proud_own_names_and_opaque_flags(self):self.check('ysxpn',0x7427d0,0x747f0,0x742940,0x742860,0x7428d0)

if __name__=='__main__':unittest.main()
