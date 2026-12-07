"""Opt-in pinned stored-prefix paths; no callee ABI/all-writer/lifetime approval.

Reconstruct the Daybreak arrays in scene_actor_metadata_profiles.h with the
complete-entry freezer. Nordics profiles reuse the existing five-body fixture.
Daybreak I linked helpers remain unmodeled; only their selected call-site use of
the stored count/copy/terminator is asserted. No original code is executed.
"""
import hashlib
import json
from pathlib import Path
import re
import unittest
from publication_fixtures import private_evidence

class Originals(unittest.TestCase):
    def check(self,game):
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        root=Path(__file__).resolve().parents[1]
        d=json.loads((root/'tests/fixtures/scene_actor_metadata_originals.json').read_text(encoding='utf8'))
        self.assertEqual((d['format'],d['version']),('fdkss.scene-actor-metadata-originals',1));self.assertIs(d['runtime_profile_accepted'],False)
        p=next(p for p in d['profiles'] if p['game']==game)
        header=(root/'src/windows/scene_actor_metadata_profiles.h').read_text(encoding='utf8')
        own_json=json.loads((root/'tools/scene_actor_metadata_profiles.json').read_text(encoding='utf8'))
        layout=next(v for v in own_json['profiles'] if v['id']==game)
        self.assertEqual(layout['sha256'],p['sha256'])
        if game in ('ysx','ysxpn'):
            legacy=(root/'src/windows/scene_actors_profiles.h').read_text(encoding='utf8')
            a=legacy.index('{"'+p['sha256']+'",');z=legacy.find('\n{',a+1);part=legacy[a:z if z!=-1 else len(legacy)]
            self.assertEqual(layout['strings'],[dict(offset=0x10,has_hash=True)]);self.assertEqual(layout['flags'],0x18c)
            index=0 if game=='ysx' else 1
            self.assertIn('{"'+p['sha256']+'",{{0x10,0}},1,1,0x18c,scene_actors::profiles['+str(index)+'].bodies.data(),5}',header)
        else:
            a=header.index(game+'_bodies[]={');z=header.index('};',a);part=header[a:z]
            second=0x34 if game in ('daybreak1','daybreak2') else 0x38
            self.assertEqual(layout['strings'],[dict(offset=0x10,has_hash=False),dict(offset=second,has_hash=False)])
            self.assertEqual(layout['flags'],0x1a8 if game=='daybreak1' else 0x190 if game=='kyoto' else 0x18c)
            self.assertIn('{"'+p['sha256']+'",{{0x10,'+hex(second)+'}},2,0,'+hex(layout['flags'])+','+game+'_bodies',header)
        pins={int(at,16):(int(n),sha) for at,n,sha in re.findall(r'\{(0x[0-9a-f]+),(\d+),"([0-9a-f]{64})"',part)}
        self.assertEqual({f['entry'] for f in p['fixtures']},set(pins));self.assertEqual(len(pins),5 if game in ('ysx','ysxpn') else 3 if game in ('horizon','kyoto') else 4)
        ins={}
        for fixture in p['fixtures']:
            f=fixture['function'];raw=bytes.fromhex(f['code_hex'])
            self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),pins[fixture['entry']])
            self.assertTrue(f['walk']['complete_static_walk']);self.assertEqual(f['walk']['unresolved'],[])
            decoded=list(Cs(CS_ARCH_X86,CS_MODE_64).disasm(raw,fixture['entry']));self.assertEqual(sum(v.size for v in decoded),len(raw))
            ins.update({v.address:v for v in decoded})
        return p,ins

    def op(self,ins,at,mnemonic,operands):self.assertEqual((ins[at].mnemonic,ins[at].op_str),(mnemonic,operands),hex(at))

    @private_evidence
    def test_nordics_reuse_only_their_own_hashed_prefixes(self):
        for game in ('ysx','ysxpn'):self.check(game)

    @private_evidence
    def test_daybreak1_two_counted_strings_and_distinct_flags(self):
        p,i=self.check('daybreak1')
        for at,mnemonic,operands in [(0x3f1f7d,'add','rcx, 0x10'),(0x3f1f81,'call','0x2ccc0'),
            (0x3f1f86,'lea','rcx, [rbx + 0x34]'),(0x3f1f8a,'call','0x2ccc0'),(0x3f20a6,'mov','dword ptr [rbx + 0x1a8], 7'),
            (0x2ccd1,'mov','dword ptr [rcx + 0x20], 0'),(0x2cce0,'mov','edx, 0x1f'),
            (0x2cce8,'call','0x5ea724'),(0x2cced,'mov','dword ptr [rbx + 0x20], eax'),
            (0x2ccf4,'mov','r8d, eax'),(0x2ccfd,'call','0x5ea5c0'),
            (0x2cd02,'mov','eax, dword ptr [rbx + 0x20]'),(0x2cd05,'mov','byte ptr [rax + rbx], 0'),
            (0x3f20ff,'mov','byte ptr [rbx + 0x10], 0'),(0x3f2103,'mov','byte ptr [rbx + 0x34], 0'),
            (0xa3815,'mov','byte ptr [rbx + 0x34], 0'),(0xa3819,'mov','byte ptr [rbx + 0x10], 0')]:self.op(i,at,mnemonic,operands)
        self.assertFalse(p['initializer_calls']['callee_abi_approved'])

    @private_evidence
    def test_daybreak2_two_counted_strings_and_named_copy_imports(self):
        p,i=self.check('daybreak2')
        for at,mnemonic,operands in [(0x5793ed,'add','rcx, 0x10'),(0x5793f1,'call','0x2e430'),
            (0x5793f6,'lea','rcx, [rbx + 0x34]'),(0x5793fa,'call','0x2e430'),(0x579432,'mov','dword ptr [rbx + 0x18c], 7'),
            (0x2e441,'mov','dword ptr [rcx + 0x20], 0'),(0x2e450,'mov','edx, 0x1f'),
            (0x2e45e,'mov','dword ptr [rbx + 0x20], eax'),(0x2e465,'mov','r8d, eax'),
            (0x2e474,'mov','eax, dword ptr [rbx + 0x20]'),(0x2e477,'mov','byte ptr [rax + rbx], 0')]:self.op(i,at,mnemonic,operands)
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        md=Cs(CS_ARCH_X86,CS_MODE_64);md.detail=True
        for at,name in [(0x2e458,'strnlen'),(0x2e46e,'strncpy')]:
            ins=next(md.disasm(i[at].bytes,at));self.assertEqual(p['imports'][hex(at+ins.size+ins.operands[0].mem.disp)],name)

    @private_evidence
    def test_horizon_own_inlined_counted_slots_and_auxiliary_omissions(self):
        p,i=self.check('horizon')
        for at,mnemonic,operands in [(0x67b02c,'lea','rdi, [rcx + 0x10]'),(0x67b030,'mov','dword ptr [rdi + 0x20], esi'),
            (0x67b033,'mov','edx, 0x1f'),(0x67b048,'mov','dword ptr [rdi + 0x20], eax'),
            (0x67b063,'mov','eax, dword ptr [rdi + 0x20]'),(0x67b066,'mov','byte ptr [rax + rdi], sil'),
            (0x67b06d,'lea','rdi, [rbx + 0x38]'),(0x67b071,'mov','dword ptr [rdi + 0x20], esi'),
            (0x67b082,'mov','dword ptr [rdi + 0x20], eax'),(0x67b09d,'mov','eax, dword ptr [rdi + 0x20]'),
            (0x67b0a0,'mov','byte ptr [rax + rdi], 0'),(0x67b0d4,'mov','dword ptr [rbx + 0x18c], 7'),
            (0x67b1b5,'mov','byte ptr [rdi + 0x10], bpl'),(0x67b1b9,'mov','byte ptr [rdi + 0x38], bpl'),
            (0x67b274,'mov','byte ptr [rdi + 0x38], r14b'),(0x67b278,'mov','byte ptr [rdi + 0x10], r14b')]:self.op(i,at,mnemonic,operands)
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        md=Cs(CS_ARCH_X86,CS_MODE_64);md.detail=True
        for at,name in [(0x67b042,'strnlen'),(0x67b05d,'strncpy'),(0x67b07c,'strnlen'),(0x67b097,'strncpy')]:
            ins=next(md.disasm(i[at].bytes,at));self.assertEqual(p['imports'][hex(at+ins.size+ins.operands[0].mem.disp)],name)
        self.assertEqual(p['unproved_aux_words'],[0x34,0x5c])

    @private_evidence
    def test_kyoto_registered_counted_prefixes_exclude_the_unregistered_accessor(self):
        p,i=self.check('kyoto')
        self.assertEqual({f['entry'] for f in p['fixtures']},{0x4d04d0,0x49c40,0x4d0570})
        self.assertNotIn(0x4d05b0,{f['entry'] for f in p['fixtures']})
        for at,mnemonic,operands in [(0x4d04ed,'add','rcx, 0x10'),(0x4d04f1,'call','0x49c40'),
            (0x4d04f6,'lea','rcx, [rbx + 0x38]'),(0x4d04fd,'call','0x49c40'),
            (0x4d053c,'mov','dword ptr [rbx + 0x190], 7'),(0x49c4d,'mov','dword ptr [rcx + 0x20], 0'),
            (0x49c5b,'mov','edx, 0x1f'),(0x49c68,'mov','dword ptr [rbx + 0x20], eax'),
            (0x49c74,'mov','r8d, eax'),(0x49c82,'mov','eax, dword ptr [rbx + 0x20]'),
            (0x49c85,'mov','byte ptr [rax + rbx], 0'),(0x4d059d,'mov','byte ptr [rbx + 0x38], 0'),
            (0x4d05a1,'mov','byte ptr [rbx + 0x10], 0')]:self.op(i,at,mnemonic,operands)
        self.assertEqual(p['unproved_aux_words'],[0x34,0x5c])

if __name__=='__main__':unittest.main()
