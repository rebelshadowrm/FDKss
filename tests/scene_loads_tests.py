import hashlib,json
from pathlib import Path
import unittest
import sys,re,struct
from publication_fixtures import private_evidence
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from scene_loads import daybreak_name, horizon_name, compare, capture_proud, capture_kyoto_from, capture_kyoto
from application_state import ObservationTransition

class SceneLoadEvidence(unittest.TestCase):
    @private_evidence
    def test_kyoto_complete_two_register_loader_and_child_forwarding(self):
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64, CS_GRP_CALL
        from capstone.x86_const import X86_OP_MEM, X86_REG_RSP, X86_REG_RBP
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'tests/fixtures/kyoto_scene_load_originals.json').read_text(encoding='utf8'))
        self.assertEqual(data['executable_sha256'],
                         '3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610')
        rows={r['entry']:r['function'] for r in data['fixtures']}
        self.assertEqual(len(rows),16)
        self.assertTrue(all(r['walk']['complete_static_walk'] and not r['walk']['unresolved']
                            for r in rows.values()))
        header=(root/'src/windows/scene_loads.h').read_text();checked=0
        for address,size,digest in re.findall(r'\{(0x[0-9a-f]+),(\d+),"([0-9a-f]{64})"',header):
            if int(address,16) not in rows:continue
            code=bytes.fromhex(rows[int(address,16)]['code_hex'])
            self.assertEqual((len(code),hashlib.sha256(code).hexdigest()),(int(size),digest));checked+=1
        self.assertEqual(checked,16)
        self.assertIn(hashlib.sha256(bytes.fromhex(rows[0x50d3c0]['code_hex'])[5:]).hexdigest(),header)
        instructions={i['rva']:i['code_hex'] for r in rows.values() for i in r['instructions']}
        # Native receiver/path saves, full-path copy and normal AL results.
        # ChildSceneNode construction publishes its factory-created Scene before
        # its init callback reaches the other loader call. This call must forward
        # normally, while only the separate Manager return publishes observations.
        sites={'0x50d3fe':'4c8bfa','0x50d406':'4c8be9',
               '0x50d413':'ff5018','0x50d41d':'ff5008',
               '0x50d73c':'498d5d54','0x50d745':'baff000000',
               '0x50d752':'898300010000','0x50d775':'c6041800',
               '0x50d7c6':'32db','0x50eb05':'b301','0x50eb13':'0fb6c3','0x50eb18':'32c0',
               '0x1ac6de':'4533c9','0x1ac6e1':'4533c0','0x1ac6e4':'488d9580000000',
               '0x1ac6eb':'488b8f98010000','0x1ac6f2':'e8c90c3600','0x1ac6f7':'84c0',
               '0x1d3189':'e8325a3300','0x1d368c':'e84ff1ffff','0x510d2c':'e84f74ffff',
               '0x510d58':'ff5058','0x510d64':'48899840030000','0x510d6b':'ff5208',
               '0x510e34':'488bc6','0x54f7f9':'4c8d2578ec4e00','0x54f914':'4c8923',
               '0x54f934':'4c89b398010000','0x54f9af':'e88c13fcff',
               '0x54f9bd':'48898398010000','0x54f9ce':'ff5018','0x5509fe':'e86df8ffff',
               '0x5503fe':'4533c9','0x550401':'4533c0','0x550404':'488d542430',
               '0x550409':'488b8e98010000','0x550410':'e8abcffbff'}
        for at,expected in sites.items():self.assertEqual(instructions[at],expected,at)
        words={r['rva']:int.from_bytes(bytes.fromhex(r['code_hex']),'little')-
               data['preferred_image_base'] for r in data['pointer_words']}
        self.assertEqual(words,{0xa1da60:0x1d2f00,0xa1da70:0x1d3180,0xa1dab0:0x1d3640,
                                0xa3d0c0:0x5089f0,0xa3d0d0:0x508bc0,0xa3d110:0x510ce0,
                                0xa3e490:0x550440})
        decoder=Cs(CS_ARCH_X86,CS_MODE_64);decoder.detail=True
        # Every actual base/root clear or init entry kills inherited extra GPRs
        # before its first call. Root clear delegates immediately to base clear;
        # the exact forwarding call is pinned above. This covers both factories,
        # not arbitrary foreign vtables or runtime receiver lifetime.
        aliases={'rdx':'rdx','edx':'rdx','dx':'rdx','dl':'rdx','dh':'rdx',
                 'r8':'r8','r8d':'r8','r8w':'r8','r8b':'r8',
                 'r9':'r9','r9d':'r9','r9w':'r9','r9b':'r9'}
        for entry in (0x508bc0,0x5089f0,0x1d2f00):
            killed=set()
            for ins in decoder.disasm(bytes.fromhex(rows[entry]['code_hex']),entry):
                if ins.group(CS_GRP_CALL):
                    self.assertEqual(killed,{'rdx','r8','r9'},hex(entry));break
                read,written=ins.regs_access()
                inherited={aliases.get(ins.reg_name(reg)) for reg in read}-killed-{None}
                self.assertFalse(inherited,(hex(entry),hex(ins.address),ins.op_str))
                killed.update(aliases[ins.reg_name(reg)] for reg in written
                              if ins.reg_name(reg) in aliases)
            else:self.fail('No first call in checked early virtual body')
        # Complete loader's RSP/RBP operands stay below incoming stack arguments.
        # Entry saves RCX/RDX only; its original-stack alias saves/restores RBX.
        # This is a bounded original-body check, not a generic ABI inference tool.
        loader=list(decoder.disasm(bytes.fromhex(rows[0x50d3c0]['code_hex']),0x50d3c0))
        self.assertEqual([(i.mnemonic,i.op_str) for i in loader[:3]],
                         [('mov','rax, rsp'),('mov','qword ptr [rax + 0x18], rbx'),('push','rbp')])
        for ins in loader:
            for operand in ins.operands:
                if operand.type!=X86_OP_MEM:continue
                if operand.mem.base==X86_REG_RSP:self.assertLess(operand.mem.disp,0x7d8)
                if operand.mem.base==X86_REG_RBP:self.assertLess(operand.mem.disp,0x6d8)

    def test_kyoto_full_path_has_own_root_member_and_bounds(self):
        class Memory:
            base=0x1000000
            def __init__(self,length=18,changed=None):
                self.length=length;self.changed=changed;self.reads={}
                name=b'scene/mp_s001.json\0'
                self.raw=bytearray(260);self.raw[:len(name)]=name
                struct.pack_into('<I',self.raw,256,length)
            def pointer(self,address):
                self.reads[address]=self.reads.get(address,0)+1
                value={self.base+0xb6dcb8:0x20000,0x20000:self.base+0xa1bdf0,0x20198:0x30000,0x30000:self.base+0xa1da58}[address]
                return value+8 if self.changed==address and self.reads[address]>1 else value
            def read(self,address,size):
                self.assert_read=(address,size)
                if (address,size)!=(0x30054,260):raise AssertionError('Outside Kyoto inline full-path extent')
                self.reads[address]=self.reads.get(address,0)+1
                value=bytes(self.raw)
                return b'X'+value[1:] if self.changed==address and self.reads[address]>1 else value
        self.assertEqual(capture_kyoto_from(Memory(length=18)),dict(path='scene/mp_s001.json',atomic=False))
        self.assertIsNone(capture_kyoto_from(Memory(length=0)))
        for length in (19,256):
            with self.assertRaises(ValueError):capture_kyoto_from(Memory(length=length))
        for at in (Memory.base+0xb6dcb8,0x20198,0x30054):
            with self.assertRaises(ObservationTransition):capture_kyoto_from(Memory(length=18,changed=at))
        with self.assertRaises(ValueError):capture_kyoto(1,dict(executable='kyoto_xanadu.exe',sha256='0'*64))

    @private_evidence
    def test_kyoto_full_path_diagnostic_original_fields(self):
        from scene_loads import KYOTO_STATE_BODIES
        root=Path(__file__).resolve().parents[1]
        value=json.loads((root/'tests/fixtures/kyoto_scene_state_originals.json').read_text(encoding='utf8'))
        rows={r['entry']:r['function'] for r in value['fixtures']}
        for entry,size,digest in KYOTO_STATE_BODIES:
            row=rows[entry];raw=bytes.fromhex(row['code_hex'])
            self.assertTrue(row['walk']['complete_static_walk'])
            self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(size,digest))
        instructions={i['rva']:i['code_hex'] for row in rows.values() for i in row['instructions']}
        for at,code in {'0x41955':'4889055cc3b200','0x1a3a24':'48898e98010000',
                        '0x50d73c':'498d5d54','0x50d745':'baff000000',
                        '0x50d752':'898300010000','0x50d775':'c6041800'}.items():
            self.assertEqual(instructions[at],code)

    def test_horizon_name_has_distinct_leading_dot_and_bounded_prefix_policy(self):
        for path,expected in [('scene/d6010.json','d6010'),('dir\\d6010.json','d6010'),
                              ('a/b\\c.json','b\\c'),('.hidden',''),('..','.'),
                              ('trailing/',''),('a'*63+'.json','a'*31),('b'*255,'b'*31)]:
            self.assertEqual(horizon_name(path),expected)
            native=dict(native_name=expected,name_policy='horizon',atomic=False)
            compare(native,dict(path=path),native)
        self.assertEqual(daybreak_name('.hidden'),'.hidden')
        for path in ('','a'*256,'a'*64+'.json','non\nascii'):
            with self.assertRaises(ValueError):horizon_name(path)
        import tempfile
        from validate_scene_names import NameOracle
        with tempfile.TemporaryDirectory() as directory:
            executable=Path(directory)/'synthetic.exe';executable.write_bytes(b'unknown')
            with self.assertRaisesRegex(ValueError,'Unknown Horizon'):NameOracle(executable,{})

    @private_evidence
    def test_horizon_complete_four_register_loader_and_original_name_oracle(self):
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'tests/fixtures/horizon_scene_load_originals.json').read_text(encoding='utf8'))
        rows={r['entry']:r['function'] for r in data['fixtures']}
        self.assertTrue(all(r['walk']['complete_static_walk'] for r in rows.values()))
        header=(root/'src/windows/scene_loads.h').read_text();checked=0
        for address,size,digest in re.findall(r'\{(0x[0-9a-f]+),(\d+),"([0-9a-f]{64})"',header):
            if int(address,16) not in rows:continue
            code=bytes.fromhex(rows[int(address,16)]['code_hex'])
            self.assertEqual(len(code),int(size));self.assertEqual(hashlib.sha256(code).hexdigest(),digest);checked+=1
        self.assertEqual(checked,7)
        self.assertIn(hashlib.sha256(bytes.fromhex(rows[0x6a0310]['code_hex'])[5:]).hexdigest(),header)
        instructions={i['rva']:i['code_hex'] for r in rows.values() for i in r['instructions']}
        for at,expected in {'0x6a033d':'498bf9','0x6a0340':'4d8bf8','0x6a0343':'4c8bea',
                            '0x6a034a':'488bd9','0x6a0652':'488d4b08','0x6a0656':'498bd5',
                            '0x6a0659':'e8d2b2ffff','0x6a066d':'32db','0x6a0d29':'b301',
                            '0x6a0d49':'0fb6c3','0x32e457':'488d9580000000',
                            '0x32e45e':'488b8e48010000','0x32e465':'e8a61e3700'}.items():
            self.assertEqual(instructions[at],expected)
        from validate_scene_names import verify
        result=verify(Path(data['executable']),data)
        self.assertEqual(result['status'],'passed');self.assertEqual(len(result['cases']),143)
        self.assertTrue(all(row['modeled_calls']['modeled_cookie_return']==1 for row in result['cases']))

    def test_proud_independent_path_rejects_replacement_and_invalid_strings(self):
        class Memory:
            base=0x10000000
            def __init__(self,change=None,length=18,terminator=b'\0'):
                self.scene=0x20000000;self.name=0x30000000;self.change=change;self.reads={}
                self.header=struct.pack('<QII',self.name,32,length)
                self.raw=b'scene/mp_s001.json'+terminator
            def pointer(self,address):
                self.reads[address]=self.reads.get(address,0)+1
                value={self.base+0xd2a280:self.base+0xd2a4f0,
                       self.base+0xd2a4f0:self.base+0xb3ebf0,
                       self.base+0xd2a4f0+0x480:self.scene,
                       self.scene:self.base+0xb4bcb8}[address]
                return value+8 if self.change==address and self.reads[address]>1 else value
            def read(self,address,size):
                self.reads[address]=self.reads.get(address,0)+1
                value={self.scene+0x710:self.header,self.name:self.raw}[address]
                if self.change==address and self.reads[address]>1:value=b'X'+value[1:]
                return value[:size]
        # Exact PN direct root, descriptor length and NUL; original Ys offsets differ.
        self.assertEqual(capture_proud(Memory()),dict(path='scene/mp_s001.json',atomic=False))
        for address in (Memory.base+0xd2a280,Memory.base+0xd2a4f0+0x480,0x20000710,0x30000000):
            with self.subTest(address=hex(address)),self.assertRaises(ObservationTransition):
                capture_proud(Memory(change=address))
        for length,terminator in ((0,b'\0'),(256,b'\0'),(18,b'!')):
            with self.subTest(length=length,terminator=terminator),self.assertRaises(ValueError):
                capture_proud(Memory(length=length,terminator=terminator))

    @private_evidence
    def test_proud_complete_contract_pins_and_parameter_shape(self):
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'tests/fixtures/ysxpn_scene_load_originals.json').read_text())
        rows={r['entry']:r['function'] for r in data['fixtures']}
        self.assertTrue(all(r['walk']['complete_static_walk'] for r in rows.values()))
        header=(root/'src/windows/scene_loads.h').read_text();checked=0
        for address,size,digest in re.findall(r'\{(0x[0-9a-f]+),(\d+),"([0-9a-f]{64})"',header):
            if int(address,16) not in rows:continue
            code=bytes.fromhex(rows[int(address,16)]['code_hex'])
            self.assertEqual(len(code),int(size));self.assertEqual(hashlib.sha256(code).hexdigest(),digest);checked+=1
        self.assertEqual(checked,6)
        self.assertEqual(len(bytes.fromhex(rows[0x21f980]['code_hex'])),17594)
        self.assertIn(hashlib.sha256(bytes.fromhex(rows[0x3656a0]['code_hex'])[5:]).hexdigest(),header)
        instructions={i['rva']:i['code_hex'] for r in rows.values() for i in r['instructions']}
        for at,expected in {'0x3656ba':'488bea','0x3656bd':'488bf1','0x3656c0':'e8fbec3e00',
                            '0x3656c5':'440fb6f0','0x3656c9':'488dbe10070000',
                            '0x365706':'895f0c','0x36571f':'c6040300','0x365782':'410fb6c6',
                            '0x300c55':'488d95f0000000','0x300c5c':'488b0f','0x300c5f':'e83c4a0600'}.items():
            self.assertEqual(instructions[at],expected)

    @private_evidence
    def test_daybreak2_complete_contract_pins_and_parameter_shape(self):
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'tests/fixtures/daybreak2_scene_load_originals.json').read_text())
        rows={r['entry']:r['function'] for r in data['fixtures']}
        self.assertTrue(all(r['walk']['complete_static_walk'] for r in rows.values()))
        header=(root/'src/windows/scene_loads.h').read_text();checked=0
        for address,size,digest in re.findall(r'\{(0x[0-9a-f]+),(\d+),"([0-9a-f]{64})"',header):
            if int(address,16) not in rows:continue
            code=bytes.fromhex(rows[int(address,16)]['code_hex'])
            self.assertEqual(len(code),int(size));self.assertEqual(hashlib.sha256(code).hexdigest(),digest);checked+=1
        self.assertEqual(checked,8)
        self.assertEqual(len(bytes.fromhex(rows[0x295a30]['code_hex'])),8837) # complete, beyond8KiB
        self.assertIn(hashlib.sha256(bytes.fromhex(rows[0x59e960]['code_hex'])[5:]).hexdigest(),header)
        instructions={i['rva']:i['code_hex'] for r in rows.values() for i in r['instructions']}
        for at,expected in {'0x59e990':'488bda','0x59e993':'4c8be9','0x59e9b8':'baff010000',
                            '0x59fe17':'410fb6c7','0x29621d':'488d95b0000000',
                            '0x296224':'498b8e28010000','0x29622b':'e830873000'}.items():
            self.assertEqual(instructions[at],expected)

    def test_daybreak_stored_name_normalization_and_comparison(self):
        for path,expected in [('c0000.json','c0000'),('field/c0000.json','c0000'),
                              ('dir\\c0000.json','c0000'),('.hidden','.hidden'),
                              ('a.b.c','a.b'),('x'*40+'.json','x'*31),
                              ('a/b\\c.json','b\\c'),('trailing/','')]:
            self.assertEqual(daybreak_name(path),expected)
            copy=dict(native_name=expected,atomic=False)
            compare(copy,dict(path=path),copy)
        for path in ('', 'x'*256, 'bad\npath','\u0080'):
            with self.assertRaises(ValueError):daybreak_name(path)
        with self.assertRaises(ObservationTransition):compare(dict(native_name='a'),dict(path='a.json'),dict(native_name='b'))
        with self.assertRaises(AssertionError):compare(dict(native_name='b'),dict(path='a.json'),dict(native_name='b'))
        compare(dict(path='scene/map.json'),dict(path='scene/map.json'),dict(path='scene/map.json'))

    @private_evidence
    def test_daybreak_complete_original_contract_and_runtime_pins(self):
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'tests/fixtures/daybreak_scene_load_originals.json').read_text())
        rows={r['entry']:r['function'] for r in data['fixtures']}
        self.assertTrue(all(r['walk']['complete_static_walk'] for r in rows.values()))
        header=(root/'src/windows/scene_loads.h').read_text()
        pins=re.findall(r'\{(0x[0-9a-f]+),(\d+),"([0-9a-f]{64})"',header)
        checked=0
        for address,size,digest in pins:
            if int(address,16) not in rows:continue
            code=bytes.fromhex(rows[int(address,16)]['code_hex'])
            self.assertEqual(len(code),int(size));self.assertEqual(hashlib.sha256(code).hexdigest(),digest)
            checked+=1
        self.assertEqual(checked,8)
        loader=bytes.fromhex(rows[0x40f8a0]['code_hex'])
        self.assertIn(hashlib.sha256(loader[5:]).hexdigest(),header)
        # Native loader forwards incoming name into the basename copier and
        # returns its real completion boolean through AL. Caller passes RCX/RDX.
        instructions={i['rva']:i['code_hex'] for r in rows.values() for i in r['instructions']}
        for address,expected in {'0x40f8d0':'488bf2','0x40f8d7':'4c8be1',
            '0x40fc78':'498d4c2408','0x40fc7d':'488bd6','0x40fc80':'e88b290000',
            '0x410a69':'41b701','0x410b3b':'4532ff','0x410b85':'410fb6c7',
            '0x20cecb':'488d5540','0x20cecf':'498b8fe8000000','0x20ced6':'e8c5292000'}.items():
            self.assertEqual(instructions[address],expected)

    @private_evidence
    def test_original_loader_contract(self):
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'tests/fixtures/ysx_scene_load_originals.json').read_text())
        row=data['functions'][0]
        self.assertTrue(row['walk']['complete_static_walk'])
        self.assertEqual(hashlib.sha256(bytes.fromhex(row['code_hex'])).hexdigest(),
            'ccbe9ec67cdf474d579f483c8f604ea5e3691a2b0e42ef9ef92d1f320a27f578')
        code={i['rva']:i['code_hex'] for i in row['instructions']}
        self.assertEqual(code['0x2fe330'],'e80b073a00') # native file reader
        self.assertEqual(code['0x2fe335'],'440fb6f0') # preserve native AL
        self.assertEqual(code['0x2fe340'],'84c0') # result selects stored path
        self.assertEqual(code['0x2fe34b'],'488d357e417400') # failed read uses empty string
        self.assertEqual(code['0x2fe3e2'],'410fb6c6') # return preserved native result
        caller=data['caller_evidence'][0]
        self.assertTrue(caller['walk']['complete_static_walk'])
        self.assertEqual(hashlib.sha256(bytes.fromhex(caller['code_hex'])).hexdigest(),
            '266e774e43a455b5a263d59996a4afe7b371f50413593f135efba7d5ee1fe710')

if __name__=='__main__': unittest.main()
