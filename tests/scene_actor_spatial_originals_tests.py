"""Opt-in pinned constructor, stored-field consumer and original math evidence.

Reconstruct each profile with four own primary families (two consumers, math,
Actor constructor). Five use separately anchored initializer/getter sequences;
Daybreak I uses its registered inline constructor and an explicit conditional
suffix context. Preserve dependency words without inventing a leaf or full-ctor ABI.
These checks do not execute a game or approve retained/callable receivers.
"""
import hashlib,json,math,random,re,struct,sys,unittest
from pathlib import Path
from publication_fixtures import private_evidence
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))


def profiles():
    value=json.loads((ROOT/'tests/fixtures/scene_actor_spatial_originals.json').read_text(encoding='utf8'))
    if (value['format'],value['version'],value['runtime_profile_accepted'])!=('fdkss.scene-actor-spatial-originals',1,False):
        raise ValueError('Wrong original spatial fixture scope')
    return value['profiles']


def machine(code,at,words=()):
    from unicorn import Uc,UC_ARCH_X86,UC_MODE_64,UC_PROT_READ,UC_PROT_EXEC
    uc=Uc(UC_ARCH_X86,UC_MODE_64);pages=set()
    for address,raw in [(at,code),*words]:
        for page in range(address&~0xfff,(address+len(raw)+0xfff)&~0xfff,0x1000):
            if page not in pages:uc.mem_map(page,0x1000);pages.add(page)
        uc.mem_write(address,raw)
    for page in pages:uc.mem_protect(page,0x1000,UC_PROT_READ|UC_PROT_EXEC)
    return uc


def product(a,b):
    x,y,z,w=a;u,v,s,t=b
    return (w*u+x*t+y*s-z*v,w*v-x*s+y*t+z*u,w*s+x*v-y*u+z*t,w*t-x*u-y*v-z*s)


class Originals(unittest.TestCase):
    @private_evidence
    def test_leaf_read_dependencies_match_independently_frozen_words(self):
        from freeze_engine_evidence import freeze_pe
        from engine_leaf_data import validate
        for row in profiles():
            frozen=row['frozen'];calls=[];pointers=[]
            if row['game']=='daybreak1':
                self.assertEqual(frozen['leaf_sequences'],[])
                continue # Its initialization is inside the complete registered constructor.
            for leaf in frozen['leaf_sequences']:
                for anchor in leaf['anchors']:
                    (calls if anchor['kind']=='direct-call' else pointers).append((int(anchor['rva'],16),leaf['entry']))
            value=freeze_pe(Path(frozen['executable']),frozen['executable_sha256'],[r['entry'] for r in frozen['fixtures']],
                            leaf_calls=calls,leaf_words=pointers,leaf_data=True)
            refs=validate(value['leaf_data'],value['leaf_sequences'])
            self.assertEqual(len(refs),0 if row['game'] in ('ysxpn','horizon') else 4)
            words={r['rva']+i:b for r in frozen['pointer_words'] for i,b in enumerate(bytes.fromhex(r['code_hex']))}
            for ref in refs:
                expected=bytes(words[at] for at in range(ref['rva'],ref['rva']+ref['bytes']))
                self.assertEqual(bytes.fromhex(ref['code_hex']),expected)
            if row['game']=='daybreak2':self.assertEqual(refs[0]['rva'],0x94ebb0)

    @private_evidence
    def test_exact_profiles_keep_family_and_sequence_pins_distinct(self):
        from summarize_engine_evidence import summarize
        from scene_actor_spatial import PROFILES
        header=(ROOT/'src/windows/scene_actor_spatial_profiles.h').read_text(encoding='utf8')
        self.assertIn('Pin,4> families',header);self.assertIn('Pin,5> sequences',header)
        originals=profiles();self.assertEqual({r['game'] for r in originals},set(PROFILES))
        for row in originals:
            frozen=row['frozen'];game=row['game'];profile=PROFILES[game]
            self.assertEqual(frozen['executable_sha256'],profile['sha256'])
            offsets={'daybreak1':(0x70,0x90),'kyoto':(0xf8,0x128)}
            self.assertEqual((profile['translation'],profile['rotation']),offsets.get(game,(0xf0,0x120)))
            section=header.split('{"'+profile['sha256']+'",',1)[1].split('\n',1)[0]
            pins=[(int(at,16),int(size),digest) for at,size,digest in re.findall(r'\{(0x[0-9a-f]+),(\d+),"([0-9a-f]{64})"',section)]
            expected=[]
            self.assertEqual((len(frozen['fixtures']),len(frozen['leaf_sequences'])),(4,0 if game=='daybreak1' else 5 if game=='horizon' else 2))
            for fixture in frozen['fixtures']:
                fn=fixture['function'];raw=bytes.fromhex(fn['code_hex'])
                self.assertTrue(fn['walk']['complete_static_walk']);self.assertEqual(fn['walk']['unresolved'],[])
                expected.append((fixture['entry'],len(raw),hashlib.sha256(raw).hexdigest()))
            for leaf in frozen['leaf_sequences']:
                raw=bytes.fromhex(leaf['code_hex']);expected.append((leaf['entry'],len(raw),hashlib.sha256(raw).hexdigest()))
            self.assertEqual(pins,expected)
            compact=summarize(frozen)
            leaves=[r for r in compact['rows'] if r['role']=='leaf-sequence']
            self.assertEqual(len(leaves),0 if game=='daybreak1' else 5 if game=='horizon' else 2);self.assertTrue(all(r['registered_function_family'] is False for r in leaves))

    @private_evidence
    def test_own_consumers_read_stored_components_and_forward_quaternion(self):
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        layouts={
            'ysx':(0x72f70,[(0x3c0c20,0x3c114c,0x3c1154,0x3c115d,0x3c1180,0x3c11b6),
                            (0x3c1380,0x3c18a7,0x3c18af,0x3c18b8,0x3c18db,0x3c190f)]),
            'ysxpn':(0x6f380,[(0x4328c0,0x432cbc,0x432cc4,0x432ccc,0x432cf0,0x432d24),
                              (0x432ed0,0x4332db,0x4332e3,0x4332eb,0x43330f,0x433344)]),
            'daybreak2':(0x55500,[(0x4490b0,0x449451,0x44945a,0x449462,0x44946a,0x449497),
                                 (0x44fa40,0x44fec8,0x44fed0,0x44fed8,0x44fee1,0x44ff11)]),
            'daybreak1':(0x4df70,[(0x3053d0,0x3056f8,0x3056fe,0x305703,0x305708,0x305735),
                                 (0x309fe0,0x30a361,0x30a366,0x30a36b,0x30a371,0x30a39a)])}
        decoder=Cs(CS_ARCH_X86,CS_MODE_64)
        for row in profiles():
            if row['game'] in ('horizon','kyoto'):continue # Selected paths are checked separately below.
            math_entry,consumers=layouts[row['game']]
            bodies={f['entry']:f['function'] for f in row['frozen']['fixtures']}
            for entry,x,y,z,quat,call in consumers:
                fn=bodies[entry];ins={i.address:i for i in decoder.disasm(bytes.fromhex(fn['code_hex']),entry)}
                position=0x70 if row['game']=='daybreak1' else 0xf0
                rotation=0x90 if row['game']=='daybreak1' else 0x120
                for at,offset in [(x,position),(y,position+4),(z,position+8)]:
                    self.assertEqual(ins[at].mnemonic,'movss');self.assertIn('+ '+hex(offset)+']',ins[at].op_str)
                self.assertEqual(ins[quat].mnemonic,'movups');self.assertIn('+ '+hex(rotation)+']',ins[quat].op_str)
                self.assertEqual((ins[call].mnemonic,ins[call].op_str),('call',hex(math_entry)))

    @private_evidence
    def test_original_initializers_bound_writes_and_component_defaults(self):
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
        from unicorn.x86_const import UC_X86_REG_RCX,UC_X86_REG_RAX
        identity=struct.pack('<16f',1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1)
        for row in profiles():
            if row['game']=='daybreak1':continue # Separately checked conditional registered-family suffix below.
            frozen=row['frozen'];base=frozen['preferred_image_base']
            leaf=next(r for r in frozen['leaf_sequences'] if r['entry']==0x69a1e0) if row['game']=='horizon' else next(r for r in frozen['leaf_sequences'] if any(a['kind']=='direct-call' for a in r['anchors']))
            code=bytes.fromhex(leaf['code_hex']);at=base+leaf['entry']
            words=[(base+r['rva'],bytes.fromhex(r['code_hex'])) for r in frozen['pointer_words']]
            for offset in [0x100,0x103]:
                for fill in [0,0xa5,0xff]:
                    uc=machine(code,at,words);arena=0x20000000;uc.mem_map(arena,0x1000);uc.mem_write(arena,bytes([fill])*0x1000)
                    buffer=arena+offset;uc.reg_write(UC_X86_REG_RCX,buffer);stopped=[]
                    def write_hook(cpu,access,address,size,value,user):self.assertTrue(buffer<=address<address+size<=buffer+0x100)
                    def instruction_hook(cpu,address,size,user):
                        if address==at+len(code)-1:stopped.append(True);cpu.emu_stop()
                    uc.hook_add(UC_HOOK_MEM_WRITE,write_hook);uc.hook_add(UC_HOOK_CODE,instruction_hook)
                    uc.emu_start(at,at+len(code),count=64)
                    self.assertTrue(stopped);self.assertEqual(uc.reg_read(UC_X86_REG_RAX),buffer)
                    self.assertEqual(bytes(uc.mem_read(buffer,0x80)),identity*2)
                    self.assertEqual(struct.unpack('<3f',uc.mem_read(buffer+0x80,12)),(0.,0.,0.))
                    self.assertEqual(struct.unpack('<4f',uc.mem_read(buffer+0xb0,16)),(0.,0.,0.,1.))
                    self.assertEqual(bytes(uc.mem_read(arena,offset)),bytes([fill])*offset)
                    size=0x1000-offset-0x100;self.assertEqual(bytes(uc.mem_read(buffer+0x100,size)),bytes([fill])*size)

    @private_evidence
    def test_original_math_matches_independent_xyzw_without_normalization(self):
        from unicorn import UC_HOOK_MEM_WRITE,UC_HOOK_MEM_READ
        import unicorn.x86_const as regs
        randomizer=random.Random(741)
        cases=[((0,0,0,1),(1,2,3)),((0,0,math.sqrt(.5),math.sqrt(.5)),(1,0,0)),
               ((math.sqrt(.5),0,0,math.sqrt(.5)),(0,1,0)),((0,0,0,0),(1,2,3)),((1,2,3,4),(-2,5,1))]
        for index in range(35):
            q=[randomizer.uniform(-1,1) for _ in range(4)];norm=math.sqrt(sum(n*n for n in q))
            if index%2:q=[n/norm for n in q]
            cases.append((q,[randomizer.uniform(-10,10) for _ in range(3)]))
        for row in profiles():
            frozen=row['frozen'];entry={'ysx':0x72f70,'ysxpn':0x6f380,'daybreak2':0x55500,'daybreak1':0x4df70,'horizon':0xafeb0,'kyoto':0x4d380}[row['game']]
            fn=next(r['function'] for r in frozen['fixtures'] if r['entry']==entry)
            code=bytes.fromhex(fn['code_hex']);at=frozen['preferred_image_base']+entry
            for case,(q,vector) in enumerate(cases):
                q=struct.unpack('<4f',struct.pack('<4f',*q));vector=struct.unpack('<3f',struct.pack('<3f',*vector))
                expected=product(product(q,(*vector,0)),(-q[0],-q[1],-q[2],q[3]))[:3]
                uc=machine(code,at);arena=0x20000000;stack=0x30000000;uc.mem_map(arena,0x1000);uc.mem_map(stack,0x1000)
                uc.mem_write(arena,b'\xa5'*0x1000)
                # The caller owns three disjoint buffers. Include adjacent extents
                # in both orders so a wider store cannot hide in unused padding.
                output,quat,vec=((arena+0x100,arena+0x10c,arena+0x11c) if case%2 else
                                 (arena+0x11c,arena+0x10c,arena+0x100))
                rsp=stack+0xf08
                returned=at+len(code)+8
                uc.mem_write(rsp,struct.pack('<Q',returned)+b'\x5a'*32)
                uc.mem_write(quat,struct.pack('<4f',*q));uc.mem_write(vec,struct.pack('<3f',*vector));before=bytes(uc.mem_read(arena,0x1000))
                for reg,value in [(regs.UC_X86_REG_RCX,output),(regs.UC_X86_REG_RDX,quat),(regs.UC_X86_REG_R8,vec),(regs.UC_X86_REG_RSP,rsp)]:uc.reg_write(reg,value)
                saved={getattr(regs,'UC_X86_REG_XMM'+str(n)):int.from_bytes(bytes([n])*16,'little') for n in range(6,16)}
                for n,name in enumerate(('RBX','RBP','RSI','RDI','R12','R13','R14','R15'),1):
                    saved[getattr(regs,'UC_X86_REG_'+name)]=0x1020304050607000+n
                for reg,value in saved.items():uc.reg_write(reg,value)
                mxcsr=0x1f80 if case%2 else 0x9fc0
                uc.reg_write(regs.UC_X86_REG_MXCSR,mxcsr)
                def write_hook(cpu,access,address,size,value,user):
                    self.assertTrue(output<=address<address+size<=output+12 or rsp-0x78<=address<address+size<=rsp)
                def read_hook(cpu,access,address,size,value,user):
                    self.assertTrue(quat<=address<address+size<=quat+16 or vec<=address<address+size<=vec+12 or
                                    rsp-0x78<=address<address+size<=rsp or (address,size)==(rsp,8))
                uc.hook_add(UC_HOOK_MEM_WRITE,write_hook);uc.hook_add(UC_HOOK_MEM_READ,read_hook)
                # Keep the instruction bound independent of host scheduling.
                uc.emu_start(at,returned,count=256)
                self.assertEqual(uc.reg_read(regs.UC_X86_REG_RIP),returned)
                self.assertEqual(uc.reg_read(regs.UC_X86_REG_RSP),rsp+8);self.assertEqual(uc.reg_read(regs.UC_X86_REG_RAX),output)
                self.assertEqual(uc.reg_read(regs.UC_X86_REG_MXCSR)&~0x3f,mxcsr)
                self.assertEqual(bytes(uc.mem_read(rsp+8,32)),b'\x5a'*32)
                self.assertTrue(all(uc.reg_read(reg)==value for reg,value in saved.items()))
                after=bytes(uc.mem_read(arena,0x1000));offset=output-arena
                self.assertEqual(before[:offset],after[:offset]);self.assertEqual(before[offset+12:],after[offset+12:])
                actual=struct.unpack_from('<3f',after,offset)
                self.assertTrue(all(abs(a-e)<=2e-5*(1+abs(e)) for a,e in zip(actual,expected)))

    @private_evidence
    def test_horizon_constructor_getter_chain_and_copied_numeric_consumers(self):
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        from scene_inventory import PROFILES
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
        import unicorn.x86_const as regs
        frozen=next(r['frozen'] for r in profiles() if r['game']=='horizon')
        base=frozen['preferred_image_base'];bodies={r['entry']:r['function'] for r in frozen['fixtures']}
        leaves={r['entry']:bytes.fromhex(r['code_hex']) for r in frozen['leaf_sequences']}
        words={r['rva']:bytes.fromhex(r['code_hex']) for r in frozen['pointer_words']}
        tables=PROFILES['horizon']['actor_classes'];self.assertEqual(len(tables),23)
        self.assertEqual(leaves[0x67bf10],leaves[0x67c000]);self.assertEqual(leaves[0x67c000].hex(),'488d4170c3')
        self.assertEqual(leaves[0x69a470].hex(),'488d8180000000c3')
        self.assertEqual(leaves[0x69a490].hex(),'488d81b0000000c3')
        for table in tables:self.assertEqual(struct.unpack('<Q',words[int(table,16)+48])[0],base+0x67bf10)
        decoder=Cs(CS_ARCH_X86,CS_MODE_64);decoder.detail=True
        ins={i.address:i for i in decoder.disasm(bytes.fromhex(bodies[0x67b000]['code_hex']),0x67b000)}
        load=ins[0x67b01c];self.assertEqual(load.mnemonic,'lea')
        self.assertEqual(load.address+load.size+load.operands[1].mem.disp,0xb68ee8)
        self.assertEqual(tables['0xb68ee8'],'.?AVActor@fdk@@')
        for at,mnemonic,operands in [(0x67b023,'mov','qword ptr [rcx], rax'),
                (0x67b0af,'lea','rcx, [rbx + 0x70]'),(0x67b0b3,'call','0x69a1e0')]:
            self.assertEqual((ins[at].mnemonic,ins[at].op_str),(mnemonic,operands))
        # Execute original selected paths through getters/math, stopping before
        # angle conversion and other callees. This does not execute whole APIs.
        for entry,stop in [(0x28e2a0,0x28e31c),(0x29e300,0x29e37b)]:
            for q in [(0,0,0,1),(1,2,3,4),(0,0,0,0),(0,0,.5,.5)]:
                code=bytes.fromhex(bodies[entry]['code_hex']);extras=[(base+e,raw) for e,raw in leaves.items()]
                extras.append((base+0xafeb0,bytes.fromhex(bodies[0xafeb0]['code_hex'])))
                uc=machine(code,base+entry,extras);arena=0x20000000;stack=0x30000000
                uc.mem_map(arena,0x1000);uc.mem_map(stack,0x1000);uc.mem_write(arena,b'\xa5'*0x1000)
                actor=arena+0x100;target=arena+0x500;rsp=stack+0xe08
                translation=struct.pack('<3f',-0.,1.5,-2.25);uc.mem_write(actor+0xf0,translation)
                uc.mem_write(actor+0x120,struct.pack('<4f',*q));uc.mem_write(actor+0x1a8,b'\x34\x12')
                uc.mem_write(target,translation);before=bytes(uc.mem_read(arena,0x1000));stopped=[]
                for reg,value in [(regs.UC_X86_REG_RCX,actor),(regs.UC_X86_REG_RDX,target),(regs.UC_X86_REG_RSP,rsp)]:uc.reg_write(reg,value)
                def read_hook(cpu,access,address,size,value,user):
                    self.assertTrue(actor+0xf0<=address<address+size<=actor+0xfc or
                        actor+0x120<=address<address+size<=actor+0x130 or
                        actor+0x1a8<=address<address+size<=actor+0x1aa or
                        target<=address<address+size<=target+12 or stack<=address<address+size<=stack+0x1000)
                def write_hook(cpu,access,address,size,value,user):
                    self.assertTrue(stack<=address<address+size<=stack+0x1000 or
                        entry==0x29e300 and target<=address<address+size<=target+16)
                def code_hook(cpu,address,size,user):
                    if address==base+stop:stopped.append(True);cpu.emu_stop()
                uc.hook_add(UC_HOOK_MEM_READ,read_hook);uc.hook_add(UC_HOOK_MEM_WRITE,write_hook);uc.hook_add(UC_HOOK_CODE,code_hook)
                uc.emu_start(base+entry,base+stop+1,count=512)
                self.assertTrue(stopped);out=uc.reg_read(regs.UC_X86_REG_RAX)
                self.assertTrue(stack<=out<out+12<=stack+0x1000)
                actual=struct.unpack('<3f',uc.mem_read(out,12));expected=product(product(q,(0,0,1,0)),(-q[0],-q[1],-q[2],q[3]))[:3]
                self.assertTrue(all(abs(a-e)<=2e-5*(1+abs(e)) for a,e in zip(actual,expected)))
                after=bytes(uc.mem_read(arena,0x1000))
                if entry==0x29e300:
                    self.assertEqual(after[0x500:0x502],b'\x34\x12');self.assertEqual(after[0x504:0x510],translation)
                    self.assertEqual(before[:0x500],after[:0x500]);self.assertEqual(before[0x510:],after[0x510:])
                else:self.assertEqual(before,after)

    @private_evidence
    def test_kyoto_own_node_chain_and_conditional_numeric_consumers(self):
        """Stop before angle/downstream callees; virtual return is an input context."""
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        from scene_inventory import PROFILES
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
        import unicorn.x86_const as regs
        frozen=next(r['frozen'] for r in profiles() if r['game']=='kyoto')
        base=frozen['preferred_image_base'];bodies={r['entry']:r['function'] for r in frozen['fixtures']}
        words={r['rva']:bytes.fromhex(r['code_hex']) for r in frozen['pointer_words']}
        leaves={r['entry']:bytes.fromhex(r['code_hex']) for r in frozen['leaf_sequences']}
        tables=PROFILES['kyoto']['actor_classes'];self.assertEqual(len(tables),25)
        self.assertEqual(leaves[0x4d07c0].hex(),'488d4178c3')
        for table in tables:self.assertEqual(struct.unpack('<Q',words[int(table,16)+48])[0],base+0x4d07c0)
        decoder=Cs(CS_ARCH_X86,CS_MODE_64);decoder.detail=True
        ins={i.address:i for i in decoder.disasm(bytes.fromhex(bodies[0x4d04d0]['code_hex']),0x4d04d0)}
        load=ins[0x4d04da];self.assertEqual(load.mnemonic,'lea')
        self.assertEqual(load.address+load.size+load.operands[1].mem.disp,0xa39d50)
        self.assertEqual(tables['0xa39d50'],'.?AVActor@fdk@@')
        for at,mnemonic,operands in [(0x4d0502,'lea','rcx, [rbx + 0x78]'),(0x4d0515,'call','0x4d1d90')]:
            self.assertEqual((ins[at].mnemonic,ins[at].op_str),(mnemonic,operands))
        # The second path begins immediately after an unexecuted virtual call.
        # Its returned Actor pointer and preserved output/stack registers are
        # explicit synthetic assumptions, not a proved callable receiver ABI.
        for entry,start,stop in [(0xf80e0,0xf80e0,0xf8139),(0x266b80,0x266b9d,0x266bf9)]:
            for q in [(0,0,0,1),(1,2,3,4),(0,0,0,0),(0,0,.5,.5)]:
                uc=machine(bytes.fromhex(bodies[entry]['code_hex']),base+entry,
                    [(base+0x4d380,bytes.fromhex(bodies[0x4d380]['code_hex']))])
                arena=0x20000000;stack=0x30000000;uc.mem_map(arena,0x1000);uc.mem_map(stack,0x1000)
                uc.mem_write(arena,b'\xa5'*0x1000);actor=arena+0x100;target=arena+0x500;rsp=stack+0xe08
                translation=struct.pack('<3f',-0.,1.5,-2.25);uc.mem_write(actor+0xf8,translation)
                uc.mem_write(actor+0x128,struct.pack('<4f',*q));uc.mem_write(target+0xf8,struct.pack('<3f',3.,4.,5.))
                before=bytes(uc.mem_read(arena,0x1000));stopped=[]
                values=[(regs.UC_X86_REG_RCX,actor),(regs.UC_X86_REG_RDX,target),(regs.UC_X86_REG_RSP,rsp)]
                if entry==0x266b80:values += [(regs.UC_X86_REG_RAX,actor),(regs.UC_X86_REG_RBX,target-0xa6054)]
                for reg,value in values:uc.reg_write(reg,value)
                def read(cpu,access,address,size,value,user):
                    self.assertTrue(actor+0xf8<=address<address+size<=actor+0x104 or
                        actor+0x128<=address<address+size<=actor+0x138 or
                        entry==0xf80e0 and target+0xf8<=address<address+size<=target+0x104 or
                        stack<=address<address+size<=stack+0x1000)
                def write(cpu,access,address,size,value,user):
                    self.assertTrue(stack<=address<address+size<=stack+0x1000 or
                        entry==0x266b80 and target<=address<address+size<=target+12)
                allowed={base+int(i['rva'],16) for e in (entry,0x4d380) for i in bodies[e]['instructions']}
                def instruction(cpu,address,size,user):
                    self.assertIn(address,allowed)
                    if address==base+stop:stopped.append(True);cpu.emu_stop()
                uc.hook_add(UC_HOOK_MEM_READ,read);uc.hook_add(UC_HOOK_MEM_WRITE,write);uc.hook_add(UC_HOOK_CODE,instruction)
                uc.emu_start(base+start,base+stop+1,count=512)
                self.assertTrue(stopped);out=uc.reg_read(regs.UC_X86_REG_RAX)
                self.assertTrue(stack<=out<out+12<=stack+0x1000)
                actual=struct.unpack('<3f',uc.mem_read(out,12));expected=product(product(q,(0,0,1,0)),(-q[0],-q[1],-q[2],q[3]))[:3]
                self.assertTrue(all(abs(a-e)<=2e-5*(1+abs(e)) for a,e in zip(actual,expected)))
                after=bytes(uc.mem_read(arena,0x1000))
                if entry==0x266b80:
                    self.assertEqual(after[0x500:0x50c],translation)
                    self.assertEqual(before[:0x500],after[:0x500]);self.assertEqual(before[0x50c:],after[0x50c:])
                else:self.assertEqual(before,after)

    @private_evidence
    def test_daybreak2_constructor_and_all_known_table_getter_words(self):
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        from scene_inventory import PROFILES
        frozen=next(r['frozen'] for r in profiles() if r['game']=='daybreak2')
        base=frozen['preferred_image_base'];words={r['rva']:bytes.fromhex(r['code_hex']) for r in frozen['pointer_words']}
        getter=next(r for r in frozen['leaf_sequences'] if r['entry']==0x579620)
        self.assertEqual(getter['code_hex'],'488d4170c3')
        tables=PROFILES['daybreak2']['actor_classes'];self.assertEqual(len(tables),23)
        for table in tables:
            self.assertEqual(struct.unpack('<Q',words[int(table,16)+6*8])[0],base+getter['entry'])
        fn=next(r['function'] for r in frozen['fixtures'] if r['entry']==0x5793d0)
        decoder=Cs(CS_ARCH_X86,CS_MODE_64);decoder.detail=True
        ins={x.address:x for x in decoder.disasm(bytes.fromhex(fn['code_hex']),0x5793d0)}
        self.assertEqual((ins[0x5793ff].mnemonic,ins[0x5793ff].op_str),('lea','rcx, [rbx + 0x70]'))
        self.assertEqual((ins[0x57940e].mnemonic,ins[0x57940e].op_str),('call','0x5a36f0'))
        load=ins[0x5793da];self.assertEqual(load.mnemonic,'lea')
        self.assertEqual(load.address+load.size+load.operands[1].mem.disp,0x93d698)
        self.assertEqual((ins[0x5793e4].mnemonic,ins[0x5793e4].op_str),('mov','qword ptr [rcx], rax'))
        self.assertEqual(tables['0x93d698'],'.?AVActor@fdk@@')

    @private_evidence
    def test_daybreak1_conditional_registered_constructor_suffix(self):
        """Normal-return input context only; constructor/CRT calls are not executed."""
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE,UC_HOOK_MEM_READ
        import unicorn.x86_const as regs
        row=next(r for r in profiles() if r['game']=='daybreak1');frozen=row['frozen'];context=row['conditional_constructor']
        self.assertFalse(context['full_constructor_executed']);self.assertFalse(context['crt_dispatch_executed'])
        self.assertTrue(context['assumptions']);self.assertEqual(frozen['leaf_sequences'],[])
        fn=next(r['function'] for r in frozen['fixtures'] if r['entry']==0x3f1f60)
        calls=[x for x in fn['instructions'] if x['kind']=='call']
        self.assertEqual(len(calls),2);self.assertTrue(all(int(x['target_rva'],16)==0x2ccc0 for x in calls))
        start=max(int(x['rva'],16)+x['size'] for x in calls);self.assertEqual(start,context['suffix_entry'])
        selected=[x for x in fn['instructions'] if int(x['rva'],16)>=start]
        self.assertTrue(all(x['kind'] in ('ordinary','return') for x in selected));self.assertEqual(selected[-1]['code_hex'],'c3')
        base=frozen['preferred_image_base'];entry=base+0x3f1f60;code=bytes.fromhex(fn['code_hex'])
        allowed={base+int(x['rva'],16) for x in selected};words=[(base+x['rva'],bytes.fromhex(x['code_hex'])) for x in frozen['pointer_words']]
        constants={at+i for at,raw in words for i in range(len(raw))}
        identity=struct.pack('<16f',1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1)
        for offset in (0x100,0x103):
            for fill in (0,0xa5,0xff):
                uc=machine(code,entry,words);arena=0x20000000;stack=0x30000000
                uc.mem_map(arena,0x1000);uc.mem_map(stack,0x1000);uc.mem_write(arena,bytes([fill])*0x1000)
                buffer=arena+offset;entry_rsp=stack+0xf08;old_rbx=0x1122334455667788;old_rdi=0x8877665544332211
                uc.mem_write(entry_rsp+8,struct.pack('<Q',old_rbx));uc.mem_write(entry_rsp-8,struct.pack('<Q',old_rdi))
                uc.reg_write(regs.UC_X86_REG_RBX,buffer);uc.reg_write(regs.UC_X86_REG_RDI,0);uc.reg_write(regs.UC_X86_REG_RSP,entry_rsp-0x28)
                saved={getattr(regs,'UC_X86_REG_'+name):0x1234567800000000+i for i,name in enumerate(('RBP','RSI','R12','R13','R14','R15'))}
                saved.update({getattr(regs,'UC_X86_REG_XMM'+str(i)):int.from_bytes(bytes([i])*16,'little') for i in range(6,16)})
                for reg,value in saved.items():uc.reg_write(reg,value)
                stopped=[]
                def write(cpu,access,address,size,value,user):self.assertTrue(buffer+0x58<=address<address+size<=buffer+0x1ac)
                def read(cpu,access,address,size,value,user):
                    self.assertTrue(buffer+0x58<=address<address+size<=buffer+0x1ac or entry_rsp-8<=address<address+size<=entry_rsp+16 or all(at in constants for at in range(address,address+size)))
                def instruction(cpu,address,size,user):
                    self.assertIn(address,allowed)
                    if address==entry+len(code)-1:stopped.append(True);cpu.emu_stop()
                uc.hook_add(UC_HOOK_MEM_WRITE,write);uc.hook_add(UC_HOOK_MEM_READ,read);uc.hook_add(UC_HOOK_CODE,instruction)
                uc.emu_start(base+start,entry+len(code),count=256)
                self.assertTrue(stopped);self.assertEqual(uc.reg_read(regs.UC_X86_REG_RAX),buffer);self.assertEqual(uc.reg_read(regs.UC_X86_REG_RSP),entry_rsp)
                self.assertEqual(uc.reg_read(regs.UC_X86_REG_RBX),old_rbx);self.assertEqual(uc.reg_read(regs.UC_X86_REG_RDI),old_rdi)
                self.assertTrue(all(uc.reg_read(reg)==value for reg,value in saved.items()))
                self.assertEqual(bytes(uc.mem_read(buffer+0x70,12)),b'\0'*12)
                self.assertEqual(bytes(uc.mem_read(buffer+0x90,16)),struct.pack('<4f',0,0,0,1))
                self.assertEqual(bytes(uc.mem_read(buffer+0x7c,4)),bytes([fill])*4)
                self.assertEqual(bytes(uc.mem_read(buffer+0xe0,0x80)),identity*2)
                self.assertEqual(bytes(uc.mem_read(arena,offset+0x58)),bytes([fill])*(offset+0x58))
                count=0x1000-offset-0x1ac;self.assertEqual(bytes(uc.mem_read(buffer+0x1ac,count)),bytes([fill])*count)

if __name__=='__main__':unittest.main()
