"""Opt-in complete original collection paths and pinned RTTI data.

Reconstruct each profile's eight complete entries from scene_inventory_profiles.h
with freeze_engine_evidence.py. Type table[-1:1], COL24 and type name+NUL bytes
come from the pinned executable at the RVAs in that header. No game is launched.
Kyoto also freezes the two registration receiver entries named in its check.
Selected paths do not establish all writers, exceptional callees or liveness.
"""
import hashlib
import json
from pathlib import Path
import re
import struct
import unittest
from publication_fixtures import private_evidence


class Originals(unittest.TestCase):
    def evidence(self,game):
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'tests/fixtures/scene_inventory_originals.json').read_text(encoding='utf8'))
        self.assertEqual((data['format'],data['version']),('fdkss.scene-inventory-originals',1));self.assertFalse(data['runtime_profile_accepted'])
        p=next(p for p in data['profiles'] if p['game']==game)
        header=(root/'src/windows/scene_inventory_profiles.h').read_text(encoding='utf8');start=header.index('{"'+p['sha256']+'",');end=header.find('\n    {"',start+1)
        part=header[start:end if end!=-1 else len(header)]
        pins={int(a,16):(int(n),h) for a,n,h in re.findall(r'\{(0x[0-9a-f]+),(\d+),"([0-9a-f]{64})"',part)}
        self.assertEqual(len(pins),8);self.assertEqual({r['entry'] for r in p['fixtures']},set(pins));self.instructions={}
        for row in p['fixtures']:
            f=row['function'];raw=bytes.fromhex(f['code_hex']);digest=hashlib.sha256(raw).hexdigest()
            self.assertEqual((len(raw),digest),pins[row['entry']]);self.assertEqual(f['walk']['body_sha256'],digest)
            self.assertTrue(f['walk']['complete_static_walk']);self.assertEqual(f['walk']['unresolved'],[])
            decoded=list(Cs(CS_ARCH_X86,CS_MODE_64).disasm(raw,row['entry']));self.assertEqual(sum(i.size for i in decoded),len(raw))
            self.instructions.update({i.address:i for i in decoded})
        # The independent data profile must match the separately frozen data.
        public=json.loads((root/'tools/scene_inventory_profiles.json').read_text(encoding='utf8'))
        self.assertEqual(next(v for v in public['profiles'] if v['id']==game),p['layout'])
        return p,header

    def op(self,at,mnemonic,operands):
        value=self.instructions[at];self.assertEqual((value.mnemonic,value.op_str),(mnemonic,operands),hex(at))

    def metadata(self,game):
        p,header=self.evidence(game)
        for group in p['types']:
            self.assertEqual(len(group['types']),2 if group['kind']=='scenes' else len(p['layout']['actor_classes']))
            mapping=p['layout']['scene_tables' if group['kind']=='scenes' else 'actor_classes']
            self.assertEqual({hex(t['table']):t['name'] for t in group['types']},mapping)
            for t in group['types']:
                self.assertEqual(struct.unpack('<QQ',bytes.fromhex(t['table_word_hex'])),(p['preferred_image_base']+t['locator'],p['preferred_image_base']+t['first']))
                self.assertEqual(struct.unpack('<6I',bytes.fromhex(t['locator_hex'])),(1,0,0,t['type'],t['hierarchy'],t['locator']))
                self.assertEqual(bytes.fromhex(t['name_hex']),t['name'].encode('ascii')+b'\0');self.assertLess(len(t['name']),128)
                fields='{'+','.join(hex(t[k]) for k in ('table','locator','type','hierarchy','first'))+','+json.dumps(t['name'])
                self.assertRegex(header,re.escape(fields)+r'[,}]')

    @private_evidence
    def test_original_own_type_pins(self):self.metadata('ysx')

    @private_evidence
    def test_proud_own_type_pins(self):self.metadata('ysxpn')

    def update(self,game,entry,children,child_count,actor_call,child_call,flags=0x18c,child_slot=0x48):
        p,_=self.evidence(game)
        self.op(entry+0x17,'cmp','qword ptr [rcx + 0x38], rbx')
        self.op(entry+0x20,'mov','rax, qword ptr [rdi + 0x30]')
        self.op(entry+0x24,'mov','rcx, qword ptr [rax + rdx*8]')
        self.op(entry+0x28,'mov','eax, dword ptr [rcx + '+hex(flags)+']')
        self.op(entry+0x42,'call','qword ptr [rax + '+hex(actor_call)+']')
        self.op(entry+0x4f,'mov','rbx, qword ptr [rdi + '+hex(children)+']')
        self.op(child_count,'mov','rax, qword ptr [rdi + '+hex(children+8)+']')
        self.op(child_call,'call','qword ptr [rax + '+hex(child_slot)+']')
        self.assertEqual(p['layout']['children_offset'],children)

    @private_evidence
    def test_original_update_own_child_layout_and_virtual_slot(self):
        self.update('ysx',0x69a600,0xd8,0x69a656,0x60,0x69a679)

    @private_evidence
    def test_proud_update_own_child_layout_and_virtual_slot(self):
        self.update('ysxpn',0x750230,0x48,0x750283,0x50,0x750299)

    def registration(self,game,entry,reserve):
        self.evidence(game)
        self.op(entry+0x24,'cmp','r9, qword ptr [rcx + 0x40]')
        self.op(entry+0x40,'lea','rcx, [rbp + 0x30]');self.op(entry+0x4b,'call',hex(reserve))
        self.op(entry+0x5d,'mov','qword ptr [rax + r8*8], rdi');self.op(entry+0x61,'inc','qword ptr [rbp + 0x38]')

    @private_evidence
    def test_original_registration_pointer_count_capacity(self):self.registration('ysx',0x699e30,0x35f30)

    @private_evidence
    def test_proud_registration_pointer_count_capacity(self):self.registration('ysxpn',0x74fc00,0x38aa0)

    def teardown(self,game,clear,reserve,free,recurse):
        self.evidence(game)
        self.op(clear+0x40,'call','qword ptr [rax]');self.op(clear+0x42,'mov','qword ptr [rbx], rbp')
        self.op(clear+0x4e,'mov','qword ptr [rsi + 0x38], rbp');self.op(recurse,'call',hex(clear))
        self.op(reserve+0x33,'mov','r8, qword ptr [rbx + 8]');self.op(reserve+0x3a,'shl','r8, 3')
        self.op(reserve+0x4b,'call',hex(free));self.op(reserve+0x50,'mov','qword ptr [rbx], rsi')
        self.op(reserve+0x58,'mov','qword ptr [rbx + 0x10], rdi')

    @private_evidence
    def test_original_delete_and_free_precede_clear_and_publication(self):self.teardown('ysx',0x699d90,0x35f30,0x853e90,0x699e03)

    @private_evidence
    def test_proud_delete_and_free_precede_clear_and_publication(self):self.teardown('ysxpn',0x74fb70,0x38aa0,0x924c00,0x74fbd6)


    @private_evidence
    def test_daybreak_own_type_pins(self):self.metadata('daybreak1')

    @private_evidence
    def test_daybreak_own_update_flags_and_virtual_slots(self):
        self.update('daybreak1',0x40b8e0,0x48,0x40b933,0x40,0x40b949,flags=0x1a8,child_slot=0x40)

    @private_evidence
    def test_daybreak_registration_and_capacity(self):self.registration('daybreak1',0x40b2e0,0x2f2b0)

    @private_evidence
    def test_daybreak_delete_and_free_before_clear_and_publish(self):self.teardown('daybreak1',0x40b250,0x2f2b0,0x5c52f0,0x40b2b6)

    @private_evidence
    def test_daybreak2_own_type_pins(self):self.metadata('daybreak2')

    @private_evidence
    def test_daybreak2_own_update_flags_and_virtual_slots(self):
        self.update('daybreak2',0x59a920,0x48,0x59a973,0x48,0x59a989,flags=0x18c,child_slot=0x40)

    @private_evidence
    def test_daybreak2_registration_and_capacity(self):self.registration('daybreak2',0x59a410,0x4a3d0)

    @private_evidence
    def test_daybreak2_delete_and_free_before_clear_and_publish(self):self.teardown('daybreak2',0x59a380,0x4a3d0,0x745a40,0x59a3e6)

    @private_evidence
    def test_horizon_own_type_pins(self):self.metadata('horizon')

    @private_evidence
    def test_horizon_update_uses_descriptor_and_separate_flag_accessor(self):
        self.evidence('horizon')
        self.op(0x6a3e3c,'cmp','qword ptr [rcx + 0x38], rbx')
        self.op(0x6a3e50,'mov','rax, qword ptr [rsi + 0x30]')
        self.op(0x6a3e54,'mov','rdi, qword ptr [rax + rdx*8]')
        self.op(0x6a3e60,'call','0x67b540');self.op(0x6a3e71,'call','0x67b540')
        self.op(0x6a3e83,'call','qword ptr [rax + 0x48]')
        self.op(0x6a3e90,'mov','rbx, qword ptr [rsi + 0x48]')
        self.op(0x6a3e94,'mov','rax, qword ptr [rsi + 0x50]')
        self.op(0x6a3eaa,'call','qword ptr [rax + 0x40]')

    @private_evidence
    def test_horizon_registration_delegates_to_own_count_capacity_append(self):
        self.evidence('horizon')
        self.op(0x69cd2a,'lea','rcx, [rbp + 0x30]');self.op(0x69cd33,'call','0x6a4c90')
        self.op(0x6a4c9b,'mov','r10, qword ptr [rcx + 0x10]')
        self.op(0x6a4ca2,'mov','r9, qword ptr [rcx + 8]')
        self.op(0x6a4d2a,'mov','qword ptr [rcx + rdx*8], rax')
        self.op(0x6a4d2e,'inc','qword ptr [rbx + 8]')

    @private_evidence
    def test_horizon_delete_and_inlined_reserve_free_precede_publication(self):
        self.evidence('horizon')
        self.op(0x69dfd0,'call','qword ptr [rax]');self.op(0x69dfd2,'mov','qword ptr [rbx], rbp')
        self.op(0x69dfde,'mov','qword ptr [rsi + 0x38], rbp');self.op(0x69dff6,'call','0x69df90')
        self.op(0x6a4cf2,'mov','r8, qword ptr [rbx + 8]');self.op(0x6a4cf9,'shl','r8, 3')
        self.op(0x6a4d0a,'call','0xa9c640');self.op(0x6a4d0f,'mov','qword ptr [rbx], rsi')
        self.op(0x6a4d17,'mov','qword ptr [rbx + 0x10], rdi')

    @private_evidence
    def test_kyoto_own_type_pins_and_differing_descriptor(self):
        self.metadata('kyoto');p,_=self.evidence('kyoto')
        self.assertEqual((p['layout']['actor_offset'],p['layout']['children_offset']),(0x158,0x170))
        self.op(0x5081d3,'mov','qword ptr [r15 + 0x158], r12')
        self.op(0x5081da,'mov','qword ptr [r15 + 0x160], r12')
        self.op(0x5081e1,'mov','qword ptr [r15 + 0x168], r12')

    @private_evidence
    def test_kyoto_update_own_primary_children_flags_and_slots(self):
        self.evidence('kyoto')
        self.op(0x509442,'cmp','qword ptr [rdi + 0x160], rsi')
        self.op(0x509450,'mov','rax, qword ptr [rdi + 0x158]')
        self.op(0x509464,'mov','eax, dword ptr [rcx + 0x190]')
        self.op(0x50947e,'call','qword ptr [rax + 0x40]')
        self.op(0x50948e,'mov','rbx, qword ptr [rdi + 0x170]')
        self.op(0x509495,'mov','rax, qword ptr [rdi + 0x178]')
        self.op(0x5094b9,'call','qword ptr [rax + 0x38]')

    @private_evidence
    def test_kyoto_genuine_registration_count_capacity_and_publication(self):
        self.evidence('kyoto')
        self.op(0x1b08d8,'mov','rsi, qword ptr [rcx + 0x198]')
        self.op(0x1b0930,'lea','rbx, [rsi + 0x158]')
        self.op(0x1b093b,'mov','r9, qword ptr [rbx + 8]')
        self.op(0x1b093f,'cmp','r9, qword ptr [rbx + 0x10]')
        self.op(0x1b0959,'mov','rcx, rbx');self.op(0x1b0963,'call','0x25be0')
        self.op(0x1b0975,'mov','qword ptr [rax + rdx*8], rdi')
        self.op(0x1b097c,'inc','qword ptr [rbx + 8]')

    @private_evidence
    def test_kyoto_virtual_call_and_descriptor_cleanup_precede_reset_and_publish(self):
        self.evidence('kyoto')
        self.op(0x509060,'call','qword ptr [rax]');self.op(0x509062,'mov','qword ptr [rbx], rbp')
        self.op(0x50906e,'mov','qword ptr [rsi + 0x160], rbp');self.op(0x509093,'call','0x509020')
        self.op(0x25c1e,'mov','r8, qword ptr [rbx + 8]');self.op(0x25c25,'shl','r8, 3')
        self.op(0x25c31,'call','0x2b670');self.op(0x25c36,'mov','qword ptr [rbx], rsi')
        self.op(0x25c3e,'mov','qword ptr [rbx + 0x10], rdi')

    @private_evidence
    def test_kyoto_selected_registration_receivers_load_the_pinned_manager_root(self):
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        p,_=self.evidence('kyoto')
        expected={0x1c95b0:(0x1c96c5,0x1c9715,'rcx',523,'8cedf72386348401ca85326288a2e71f0febad68b17d45eef4ab43721c25fa83'),
                  0x1c9ee0:(0x1c9f11,0x1c9fcb,'rdi',499,'259afd1154f3bff625315537bfbb69711d5e8f138a0e20c2d06dd862ca00b7dd')}
        self.assertEqual({f['entry'] for f in p['registration_receivers']},set(expected))
        md=Cs(CS_ARCH_X86,CS_MODE_64);md.detail=True
        for fixture in p['registration_receivers']:
            entry=fixture['entry'];load,call,register,size,digest=expected[entry]
            f=fixture['function'];raw=bytes.fromhex(f['code_hex'])
            self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(size,digest))
            self.assertTrue(f['walk']['complete_static_walk']);self.assertEqual(f['walk']['unresolved'],[])
            ins={i.address:i for i in md.disasm(raw,entry)}
            self.assertEqual((ins[load].mnemonic,ins[load].reg_name(ins[load].operands[0].reg)),('mov',register))
            self.assertEqual(ins[load].address+ins[load].size+ins[load].operands[1].mem.disp,p['layout']['root'])
            self.assertEqual((ins[call].mnemonic,ins[call].op_str),('call','0x1b08b0'))
            # These two selected straight portions preserve the root register.
            # Intervening calls in the rdi case use Windows x64 nonvolatile rdi;
            # they do not prove arbitrary callee behavior or all receiver paths.
            for at,i in ins.items():
                if load<at<call:
                    self.assertNotIn(register,[i.reg_name(r) for r in i.regs_access()[1]])
            if register=='rdi':self.assertEqual((ins[0x1c9fc8].mnemonic,ins[0x1c9fc8].op_str),('mov','rcx, rdi'))


if __name__=='__main__':unittest.main()
