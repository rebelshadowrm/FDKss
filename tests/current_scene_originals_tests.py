"""Opt-in original producer evidence for copied stored Scene identifiers.

Reconstruct from the exact executable hashes, entries and complete function sizes
in current_scene.h, plus each loader in scene_loads.h. The one Kyoto CRT leaf is
an explicitly bounded decoded range. No game is launched and no lifetime,
all-writer exclusion or successful-load guarantee is established.
"""
import hashlib
import json
from pathlib import Path
import re
import unittest
from publication_fixtures import private_evidence


class CurrentSceneOriginals(unittest.TestCase):
    def evidence(self,game):
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'tests/fixtures/current_scene_originals.json').read_text(encoding='utf8'))
        self.assertEqual((data['format'],data['version']),('fdkss.current-scene-originals',1))
        self.assertFalse(data['runtime_profile_accepted'])
        profile=next(p for p in data['profiles'] if p['game']==game)
        self.profile=profile
        rows={r['entry']:r['function'] for r in profile['fixtures']}
        header=(root/'src/windows/current_scene.h').read_text()
        start=header.index('{"'+profile['executable_sha256']+'"')
        end=header.find('\n    {"',start+1)
        part=header[start:end if end!=-1 else header.index('\n};',start)]
        pins={int(a,16):(int(n),h) for a,n,h in re.findall(r'\{(0x[0-9a-f]+),(\d+),"([0-9a-f]{64})"',part)}
        loader={'kyoto':0x50d3c0,'horizon':0x6a0310,'daybreak1':0x40f8a0,'daybreak2':0x59e960,'ysx':0x2fe310,'ysxpn':0x3656a0}[game]
        self.assertEqual(set(rows),set(pins)|{loader})
        self.instructions={}
        for entry,row in rows.items():
            raw=bytes.fromhex(row['code_hex']);digest=hashlib.sha256(raw).hexdigest()
            if entry in pins:self.assertEqual((len(raw),digest),pins[entry])
            self.assertEqual(row['walk']['body_sha256'],digest)
            if not row.get('bounded_leaf'):
                self.assertTrue(row['walk']['complete_static_walk'])
                self.assertEqual(row['walk']['unresolved'],[])
            decoded=list(Cs(CS_ARCH_X86,CS_MODE_64).disasm(raw,entry))
            self.assertEqual(sum(i.size for i in decoded),len(raw))
            self.instructions.update({i.address:i for i in decoded})
        return rows

    def op(self,at,mnemonic,operands):
        i=self.instructions[at]
        self.assertEqual((i.mnemonic,i.op_str),(mnemonic,operands),hex(at))

    def rip(self,at,target):
        i=self.instructions[at]
        # Decode with details independently, without trusting cached instruction text.
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        from capstone.x86_const import X86_OP_MEM,X86_REG_RIP
        d=Cs(CS_ARCH_X86,CS_MODE_64);d.detail=True
        i=next(d.disasm(i.bytes,at))
        self.assertEqual([i.address+i.size+o.mem.disp for o in i.operands if o.type==X86_OP_MEM and o.mem.base==X86_REG_RIP],[target])

    @private_evidence
    def test_kyoto_publication_and_delete_before_clear(self):
        self.evidence('kyoto')
        self.op(0x4194b,'call','0x1a3330');self.rip(0x41955,0xb6dcb8)
        self.op(0x41d6b,'call','qword ptr [rax]');self.rip(0x41d6d,0xb6dcb8)
        self.op(0x1a4de8,'call','qword ptr [rax + 0x18]')
        self.op(0x1a4dff,'call','qword ptr [rax]')
        self.op(0x1a4e01,'mov','qword ptr [rdi + 0x198], r14')

    @private_evidence
    def test_kyoto_descriptor_clear_and_write_before_failure(self):
        self.evidence('kyoto')
        self.op(0x508df5,'mov','dword ptr [rbx + 0x154], ebp')
        self.op(0x508dfb,'mov','byte ptr [rbx + 0x54], bpl')
        self.op(0x50d73c,'lea','rbx, [r13 + 0x54]')
        self.op(0x50d745,'mov','edx, 0xff');self.op(0x50d74d,'call','0x798844')
        self.op(0x50d752,'mov','dword ptr [rbx + 0x100], eax')
        self.op(0x50d76a,'call','0x7986e0');self.op(0x50d775,'mov','byte ptr [rax + rbx], 0')
        self.op(0x50d7bd,'call','0x50f7f0');self.op(0x50d7c2,'test','al, al')
        self.op(0x50d7c6,'xor','bl, bl')

    @private_evidence
    def test_horizon_scene_publication_and_delete_before_clear(self):
        self.evidence('horizon')
        self.op(0x32613d,'call','0x370b00')
        self.op(0x326147,'mov','qword ptr [rdi + 0x148], rax')
        self.op(0x32b840,'call','0x370f30');self.op(0x32b84d,'call','0xab3680')
        self.op(0x32b852,'mov','qword ptr [rdi + 0x148], r14')
        self.op(0x66bab,'call','qword ptr [rax]');self.rip(0x66bad,0xd600b8)

    @private_evidence
    def test_horizon_stored_name_precedes_loader_success(self):
        self.evidence('horizon')
        self.op(0x6a0652,'lea','rcx, [rbx + 8]')
        self.op(0x6a0659,'call','0x69b930')
        self.op(0x6a0664,'call','0x6a1890');self.op(0x6a0669,'test','al, al')
        self.op(0x6a066d,'xor','bl, bl')

    @private_evidence
    def test_daybreak_own_root_tables_and_delete_before_clear(self):
        self.evidence('daybreak1')
        self.op(0x33801,'call','0x207610');self.rip(0x33809,0x90d4b8)
        self.rip(0x207627,0x7cca48);self.rip(0x23832c,0x7cec50)
        self.op(0x207631,'mov','qword ptr [rcx + 8], rcx')
        self.op(0x207c4d,'call','0x238310');self.op(0x207c5a,'mov','qword ptr [rdi + 0xe8], rcx')
        self.op(0x2087e7,'call','qword ptr [rax]');self.op(0x2087e9,'mov','qword ptr [rdi + 0xe8], rbp')
        self.op(0x33ac4,'call','qword ptr [rax]');self.rip(0x33ac6,0x90d4b8)

    @private_evidence
    def test_daybreak_name_descriptor_and_failure_order(self):
        self.evidence('daybreak1')
        self.op(0x40a6cf,'add','rcx, 8');self.op(0x40a6d3,'call','0x2ccc0')
        self.op(0x2ccd1,'mov','dword ptr [rcx + 0x20], 0');self.op(0x2cce0,'mov','edx, 0x1f')
        self.op(0x4128fc,'mov','dword ptr [rbx + 0x20], eax')
        self.op(0x412943,'mov','byte ptr [rax + rbx], 0')
        self.op(0x40fc78,'lea','rcx, [r12 + 8]');self.op(0x40fc80,'call','0x412610')
        self.op(0x40fc8f,'call','0x410c90');self.op(0x40fc94,'test','al, al');self.op(0x40fc98,'xor','r15b, r15b')

    @private_evidence
    def test_daybreak2_own_root_tables_and_delete_before_clear(self):
        self.evidence('daybreak2')
        self.op(0x32010,'call','0x28d190');self.rip(0x3201a,0xa7e3f0)
        self.rip(0x28d1a4,0x9246f8);self.rip(0x2d524c,0x926ea0)
        self.op(0x28d1ae,'mov','qword ptr [rcx + 8], rcx')
        self.op(0x28d80e,'call','0x2d5230');self.op(0x28d81b,'mov','qword ptr [rsi + 0x128], rcx')
        self.op(0x28e8d8,'call','qword ptr [rax]');self.op(0x28e8da,'mov','qword ptr [rdi + 0x128], r14')
        self.op(0x32308,'call','qword ptr [rax]');self.rip(0x3230a,0xa7e3f0)

    @private_evidence
    def test_daybreak2_name_descriptor_and_failure_order(self):
        self.evidence('daybreak2')
        self.op(0x59988f,'add','rcx, 8');self.op(0x599893,'call','0x2e430')
        self.op(0x2e441,'mov','dword ptr [rcx + 0x20], 0');self.op(0x2e450,'mov','edx, 0x1f')
        self.op(0x5a1d50,'mov','dword ptr [rbx + 0x20], eax')
        self.op(0x5a1d99,'mov','byte ptr [rax + rbx], 0')
        self.op(0x59f062,'lea','rcx, [r13 + 8]');self.op(0x59f06d,'call','0x5a1a50')
        self.op(0x59f07c,'call','0x59fec0');self.op(0x59f081,'test','al, al');self.op(0x59f085,'xor','r15b, r15b')

    def nordics_owner(self,game,ctor_table,storage,table,scene_table,scene_ctor_table,publish,clear,delete,unlink):
        self.evidence(game)
        self.rip(ctor_table,table);self.rip(ctor_table+7,storage)
        self.rip(scene_ctor_table,scene_table)
        self.op(publish,'mov','qword ptr [rsi + 0x480], rcx')
        self.op(clear,'call','qword ptr [rax + 0x18]')
        self.op(delete,'call','qword ptr [rax]')
        self.op(unlink,'mov','qword ptr [rdi + 0x480], rbp')
        # Static root is initially zero; accepted application-context validation
        # separately requires its runtime value to equal this exact CApp storage.
        self.assertEqual(self.profile['static_root_word']['code_hex'],'00'*8)
        self.assertEqual(self.profile['static_root_word']['expected_storage'],storage)
        self.assertEqual([t['name'] for t in self.profile['tables']],['.?AVCApp@ysX@@','.?AVCYsXScene@ysX@@'])
        self.assertEqual(self.profile['empty_source']['hex'],'00')

    @private_evidence
    def test_ysx_own_tables_publication_and_delete_before_clear(self):
        self.nordics_owner('ysx',0x1c82c0,0xc0ffb0,0xa5a590,0xa65be8,0x2fcead,
            0x1cabc2,0x1cdc2f,0x1cdc46,0x1cdc4f)
        self.op(0x2fceff,'lea','rcx, [rbx + 0x718]');self.op(0x2fcf06,'call','0x41fc0')
        self.op(0x2fd1f3,'call','0x853e90');self.op(0x2fd200,'mov','qword ptr [rbx + 0x718], rbp')

    @private_evidence
    def test_pn_own_tables_publication_and_delete_before_clear(self):
        self.nordics_owner('ysxpn',0x21f035,0xd2a4f0,0xb3ebf0,0xb4bcb8,0x3639a5,
            0x221bbf,0x224573,0x22458a,0x224593)
        self.op(0x3639f7,'lea','rcx, [rdi + 0x710]');self.op(0x3639fe,'call','0x455c0')
        self.op(0x3640f9,'call','0x924c00');self.op(0x364106,'mov','qword ptr [rbx + 0x710], rsi')

    def nordics_string(self,game,ctor,reserve,free,zero,threshold,inline,store,capacity,loader_record,loader_length):
        self.evidence(game)
        self.op(ctor+0x18,'mov','qword ptr [rcx], rax')
        self.op(ctor+0x1e,'mov','qword ptr [rcx + 0xc], rax')
        self.op(ctor+0x39,'call',hex(reserve))
        self.op(ctor+0x41,'mov','dword ptr [rdi + 0xc], ebx')
        self.op(reserve+0xf,'cmp','dword ptr [rcx + 0x10], edx')
        self.op(reserve+0x12,'jae',hex(reserve+0xa2))
        self.op(free,'call','0x853e90' if game=='ysx' else '0x924c00')
        self.op(zero,'mov','qword ptr [rbx], 0')
        self.op(zero+7,'mov','dword ptr [rbx + 0xc], 0')
        self.op(threshold,'cmp','esi, 4');self.op(inline,'lea','rdi, [rbx + 8]')
        self.op(store,'mov','qword ptr [rbx], rdi');self.op(capacity,'mov','dword ptr [rbx + 0x10], esi')
        self.op(loader_record,'lea','rdi, [rbp + 0x718]' if game=='ysx' else 'rdi, [rsi + 0x710]')
        self.op(loader_length,'mov','dword ptr [rdi + 0xc], ebx')

    @private_evidence
    def test_ysx_indirect_inline_capacity_and_free_before_clear(self):
        self.nordics_string('ysx',0x41fc0,0x397e0,0x39818,0x39825,0x39833,0x39838,
            0x39877,0x3987f,0x2fe339,0x2fe376)

    @private_evidence
    def test_pn_indirect_inline_capacity_and_free_before_clear(self):
        self.nordics_string('ysxpn',0x455c0,0x3c580,0x3c5b8,0x3c5c5,0x3c5d3,0x3c5d8,
            0x3c617,0x3c61f,0x3656c9,0x365706)


if __name__=='__main__':unittest.main()
