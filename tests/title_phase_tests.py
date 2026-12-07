"""Title observation independent-copy and original-byte contracts."""
import hashlib,json,re,struct,sys,unittest
from unittest.mock import patch
from pathlib import Path
from publication_fixtures import private_evidence
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from title_phase import capture_from,capture_daybreak2_from,capture_horizon_from,capture_kyoto_from,compare
from application_state import ObservationTransition


class TitlePhaseTests(unittest.TestCase):
    def test_kyoto_route_selection_identity_and_loaded_script(self):
        import title_phase as route
        class Memory:
            base=0x10000000
            def __init__(self):
                self.phase=8;self.index=1;self.count=2;self.changed=False;self.reads=0
                self.command_group=15;self.waiting=5;self.menu_slot=0x40000005
                self.flags={offset:0 for offset in (0xa8,0xa9,0xab,0xac)};self.flags[0xad]=1
                self.pointers={self.base+0xb6dcb8:0x20000,0x20798:0x30000,
                    0x301a8:0x40000,0x40000:self.base+0xa2b168,0x40008:0x30000,
                    0x40018:0x40000,0x40118:0x50000,0x50000:self.base+0xa259f0,
                    0x50008:0x60000,0x60000:0x70000,self.base+0xb6dd20:0x80000,
                    0x80000:self.base+0xa35dd8,0x80030:0x90000,0x90000:self.base+0xa35ea0,
                    0x30180:0xa0000,0xa0000:self.base+0xa2b2a8,0xa0040:0xb0000,
                    0xb0000:0xc0000,0x50058:0xd0000,
                    self.base+0xa2b2c8:self.base+0x461240,self.base+0xa35ec0:self.base+0x472aa0}
                self.script=b'original synthetic script';self.command=0
            def pointer(self,address):
                if self.changed and self.reads>=2 and address==0x80030:return 0xa0000
                return self.pointers[address]
            def read(self,address,size):
                if address==0x70000:self.reads+=1;return self.script
                if address==0x60008:return struct.pack('<I',len(self.script))
                fields={0x50060:0x200,0x50064:4,0x50068:self.command_group,
                    0x5006c:4,0x50070:1,0x50074:self.waiting,0xd0000:self.menu_slot}
                if address in fields:return struct.pack('<I',fields[address])
                for menu in (0x90000,0xa0000):
                    if address-menu in self.flags:return bytes([self.flags[address-menu]])
                if address==0x90128:return b'\0'
                if address==0x90020:return struct.pack('<i',self.index)
                if address==0x90048:return struct.pack('<Q',self.count)
                if address==0xa0020:return struct.pack('<i',0)
                if address==0xa0048:return struct.pack('<Q',5)
                if address==0xc0028:return struct.pack('<i',self.command)
                raise AssertionError('Unbounded route read '+hex(address))
        p=Memory()
        def title(_):return self.value(10,state_id=p.phase,requested_state_id=p.phase)
        with patch.object(route,'capture_kyoto_from',title),patch.object(route,'KYOTO_ROUTE_SCRIPT_SIZE',len(p.script)),patch.object(route,'KYOTO_ROUTE_SCRIPT_SHA256',hashlib.sha256(p.script).hexdigest()):
            self.assertEqual(route.capture_kyoto_route_from(p)['selection_index'],1)
            p.command_group=1;self.assertIsNone(route.capture_kyoto_route_from(p));p.command_group=15
            p.waiting=1;self.assertIsNone(route.capture_kyoto_route_from(p));p.waiting=5
            for offset,new,old in ((0xa8,1,0),(0xa9,1,0),(0xab,1,0),(0xac,1,0),(0xad,0,1)):
                p.flags[offset]=new;self.assertIsNone(route.capture_kyoto_route_from(p));p.flags[offset]=old
            p.menu_slot=0x40000004
            with self.assertRaises(ValueError):route.capture_kyoto_route_from(p)
            p.menu_slot=0x40000005
            p.index=0;self.assertEqual(route.capture_kyoto_route_from(p)['selection_index'],0)
            p.index=2
            with self.assertRaises(ValueError):route.capture_kyoto_route_from(p)
            p.index=0;p.count=3
            with self.assertRaises(ValueError):route.capture_kyoto_route_from(p)
            p.count=2;p.changed=True;p.reads=0
            with self.assertRaises(ObservationTransition):route.capture_kyoto_route_from(p)
            p.changed=False;p.script=b'changed! synthetic script'
            with self.assertRaises(ValueError):route.capture_kyoto_route_from(p)
            p.phase=4
            self.assertEqual(route.capture_kyoto_route_from(p)['main_selection_id'],0)
            p.flags[0xad]=0;self.assertIsNone(route.capture_kyoto_route_from(p));p.flags[0xad]=1
            p.command=3;self.assertEqual(route.capture_kyoto_route_from(p)['main_selection_id'],3)
            p.command=7
            with self.assertRaises(ValueError):route.capture_kyoto_route_from(p)
            p.phase=3;v=route.capture_kyoto_route_from(p)
            self.assertIsNone(v['main_selection_id']);self.assertIsNone(v['selection_index'])
        profile=dict(executable='kyoto_xanadu.exe',sha256='0'*64)
        with self.assertRaises(ValueError):route.capture_kyoto_route(0,profile)

    @private_evidence
    def test_kyoto_route_original_menu_cursor_and_script_choices(self):
        from title_phase import KYOTO_ROUTE_BODIES,KYOTO_ROUTE_SCRIPT_SHA256,KYOTO_ROUTE_SCRIPT_SIZE
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        root=Path(__file__).resolve().parents[1]
        v=json.loads((root/'tests/fixtures/kyoto_title_route_originals.json').read_text(encoding='utf8'))
        rows={r['entry']:r['function'] for r in v['fixtures']}
        self.assertTrue(all(r['walk']['complete_static_walk'] for r in rows.values()))
        bodies={a:bytes.fromhex(r['code_hex']) for a,r in rows.items()}
        bodies.update({r['entry']:bytes.fromhex(r['code_hex']) for r in v['selected_additional_bodies']})
        for entry,size,sha in KYOTO_ROUTE_BODIES:
            self.assertEqual(len(bodies[entry]),size);self.assertEqual(hashlib.sha256(bodies[entry]).hexdigest(),sha)
        # Both getter/setter are pointer-anchored leaves, not invented unwind families.
        md=Cs(CS_ARCH_X86,CS_MODE_64)
        for a in (0x2cbb60,0x2cbc20,0x4609d0,0x2cb8d0):
            ins=list(md.disasm(bodies[a],a));self.assertEqual(sum(i.size for i in ins),len(bodies[a]))
            self.assertEqual(ins[-1].mnemonic,'ret')
            for i in ins:
                if i.mnemonic.startswith('j'):
                    self.assertTrue(i.op_str.startswith('0x'));self.assertIn(int(i.op_str,16),{j.address for j in ins})
        self.assertIn(bytes.fromhex('458b4120'),bodies[0x2cbc20]) # actual menu cursor, not deferred request
        self.assertIn(bytes.fromhex('4489448138'),bodies[0x2cbb60]) # deferred request array
        self.assertIn(bytes.fromhex('834a7404'),bodies[0x2cb8d0]) # pending menu sets wait flag
        self.assertEqual([row['target_rva'] for row in v['menu_update_words']],[0x461240,0x461240,0x472aa0])
        for row in v['menu_update_words']:
            self.assertEqual(struct.unpack('<Q',bytes.fromhex(row['code_hex']))[0]-0x140000000,row['target_rva'])
        # Only the selected computed targets are proved; their full dispatchers
        # remain marked incomplete in the evidence instead of inventing coverage.
        main=bodies[0x38ed40]
        self.assertEqual(struct.unpack_from('<I',main,0x38ef0c-0x38ed40)[0],0x38ee24)
        self.assertIn(bytes.fromhex('c7848b9400000008000000'),main) # Continue requests title phase8
        interpreter=bodies[0x504100]
        self.assertEqual(struct.unpack_from('<I',interpreter,0x505470-0x504100+0x24*4)[0],0x50534c)
        script=v['script'];self.assertEqual(script['sha256'],KYOTO_ROUTE_SCRIPT_SHA256)
        self.assertEqual(script['size'],KYOTO_ROUTE_SCRIPT_SIZE)
        functions={r['name']:bytes.fromhex(r['code_hex']) for r in script['functions']}
        self.assertIn(bytes.fromhex('240f0801'),functions['menu_get_cursor_pos'])
        self.assertIn(bytes.fromhex('240f0702'),functions['menu_set_cursor_pos'])
        code=functions['GameContinueCheck']
        # Explicit label IDs differ from cursor positions: Yes item1 first, No item0 second.
        yes=bytes.fromhex('00040100004000040ab805c00004050000400ca401')
        no=bytes.fromhex('000400000040000411b805c00004050000400ca401')
        default=bytes.fromhex('0004010000400004050000400cae01')
        self.assertLess(code.index(yes),code.index(no));self.assertLess(code.index(no),code.index(default))
        self.assertEqual(bytes.fromhex(script['yes_utf8_hex']).decode('utf8'),'はい\0')
        self.assertEqual(bytes.fromhex(script['no_utf8_hex']).decode('utf8'),'いいえ\0')

    def value(self,count=10,**changes):
        value=dict(stack_position=0,state_id=6,requested_state_id=6,frame_count=count)
        value.update(changes);return value

    def test_predispatch_counter_and_transitions(self):
        api=dict(self.value(9),samples=1,age_milliseconds=0,update_thread=123)
        compare(self.value(),api,self.value(11))
        with self.assertRaises(AssertionError):compare(self.value(11),api,self.value(12))
        with self.assertRaises(ObservationTransition):compare(self.value(),api,self.value(state_id=13))
        with self.assertRaises(ObservationTransition):compare(self.value(),None,self.value())
        with self.assertRaises(AssertionError):compare(self.value(),dict(api,state_id=13,requested_state_id=13),self.value())
        with self.assertRaises(ObservationTransition):compare(self.value(requested_state_id=12),api,self.value(requested_state_id=12))
        api=dict(self.value(0x7ffffff8),samples=10,age_milliseconds=1,update_thread=123)
        compare(self.value(0x7ffffff8),api,self.value(0x7ffffff8))

    def test_independent_inline_index_and_receiver_replacement(self):
        class Memory:
            base=0x100000
            def __init__(self):
                self.pointers={self.base+0x90d6b0:self.base+0x90d5b0,self.base+0x90d5b0:self.base+0x7b9c30,
                    self.base+0x90d5b0+0x198:0x20000,0x20000:0x20000,0x20008:self.base+0x376570,0x20038:self.base+0x377570}
                self.index=3;self.record=(13,13,42);self.reads=0;self.replace=False
            def pointer(self,address):
                if self.replace and self.reads and address==self.base+0x90d5b0+0x198:return 0x30000
                return self.pointers[address]
            def read(self,address,size):
                self.reads+=1
                if address==0x20108:return struct.pack('<i',self.index)
                if address==0x200d8+12*self.index and size==12:return struct.pack('<iii',*self.record)
                raise AssertionError('Read outside bounded title storage')
        p=Memory();self.assertEqual(capture_from(p),self.value(42,stack_position=3,state_id=13,requested_state_id=13))
        p.index=4
        with self.assertRaises(ValueError):capture_from(p)
        p.index=0;p.replace=True;p.reads=0
        with self.assertRaises(ObservationTransition):capture_from(p)
        p.replace=False;p.record=(-1,6,0);self.assertIsNone(capture_from(p))
        p.record=(26,26,0)
        with self.assertRaises(ValueError):capture_from(p)

    @private_evidence
    def test_daybreak2_inlined_dispatch_and_constructor_originals(self):
        root=Path(__file__).resolve().parents[1]
        value=json.loads((root/'tests/fixtures/daybreak2_title_memory_originals.json').read_text())
        rows={r['entry']:r['function'] for r in value['fixtures']}
        self.assertTrue(all(r['walk']['complete_static_walk'] for r in rows.values()))
        constructor={i['rva']:i['code_hex'] for i in rows[0x294e20]['instructions']}
        self.assertEqual(constructor['0x294ef5'],'41b830010000') #38 callback pointers
        self.assertEqual(constructor['0x295165'],'4889b780060000') #Manager title member
        update={i['rva']:i['code_hex'] for i in rows[0x28fc40]['instructions']}
        self.assertEqual(update['0x28fc95'],'48638368010000') #pending inline index
        self.assertEqual(update['0x28fc9c'],'89836c010000') #active index publication
        self.assertEqual(update['0x28fca2'],'488d481a') #record offset: (index+26)*12 =138h

    def test_daybreak2_diagnostic_record_bounds_and_replacement(self):
        class Memory:
            base=0x100000
            def __init__(self):
                self.index=0;self.record=(6,6,5);self.changed=False;self.reads=0
                self.pointers={self.base+0xa7e3f0:0x20000,0x20000:self.base+0x9246f8,0x20680:0x30000,
                    0x30000:0x30000,0x30008:self.base+0x4f3ab0,0x30038:self.base+0x4f45e0}
            def pointer(self,address):
                if self.changed and self.reads and address==0x20680:return 0x40000
                return self.pointers[address]
            def read(self,address,size):
                self.reads+=1
                if address==0x30168:return struct.pack('<i',self.index)
                if address==0x30138+12*self.index:return struct.pack('<iii',*self.record)
                raise AssertionError('Read outside proved diagnostic title storage')
        p=Memory();self.assertEqual(capture_daybreak2_from(p),self.value(5))
        p.index=3;p.record=(37,37,0x7ffffff8)
        self.assertEqual(capture_daybreak2_from(p)['state_id'],37)
        p.record=(38,38,1)
        with self.assertRaises(ValueError):capture_daybreak2_from(p)
        p.record=(-1,0,0);self.assertIsNone(capture_daybreak2_from(p))
        p.record=(6,6,10);p.changed=True;p.reads=0
        with self.assertRaises(ObservationTransition):capture_daybreak2_from(p)

    def test_horizon_own_record_extent_and_replacement(self):
        class Memory:
            base=0x100000
            def __init__(self):
                self.index=0;self.record=(7,7,5);self.changed=False;self.reads=0
                self.pointers={self.base+0xd600b8:0x20000,0x20000:self.base+0xb3aac8,0x206c8:0x30000,
                    0x30000:0x30000,0x30008:self.base+0x59bc80,0x30038:self.base+0x59b930}
            def pointer(self,address):
                if self.changed and self.reads and address==0x206c8:return 0x40000
                return self.pointers[address]
            def read(self,address,size):
                self.reads+=1
                if address==0x301a0:return struct.pack('<i',self.index)
                if address==0x30170+12*self.index and size==12:return struct.pack('<iii',*self.record)
                raise AssertionError('Read outside Horizon title storage')
        p=Memory();self.assertEqual(capture_horizon_from(p),self.value(5,state_id=7,requested_state_id=7))
        p.index=3;p.record=(44,44,0x7ffffff8)
        self.assertEqual(capture_horizon_from(p)['state_id'],44)
        for bad in ((45,45,1),(7,7,-1),(7,7,0x7ffffff9)):
            p.record=bad
            with self.assertRaises(ValueError):capture_horizon_from(p)
        p.record=(-1,0,0);self.assertIsNone(capture_horizon_from(p))
        p.index=4
        with self.assertRaises(ValueError):capture_horizon_from(p)
        p.index=0;p.record=(14,14,10);p.changed=True;p.reads=0
        with self.assertRaises(ObservationTransition):capture_horizon_from(p)

    @private_evidence
    def test_horizon_original_title_records_and_selected_continue_route(self):
        from title_phase import HORIZON_BODIES
        root=Path(__file__).resolve().parents[1]
        value=json.loads((root/'tests/fixtures/horizon_title_memory_originals.json').read_text())
        rows={r['entry']:r['function'] for r in value['fixtures']}
        for entry,size,digest in HORIZON_BODIES:
            row=rows[entry];raw=bytes.fromhex(row['code_hex'])
            self.assertTrue(row['walk']['complete_static_walk'])
            self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(size,digest))
        constructor={i['rva']:i['code_hex'] for i in rows[0x5981e0]['instructions']}
        self.assertEqual(constructor['0x598226'],'41b868010000') #45 callback pointers
        self.assertEqual(constructor['0x598238'],'0f118370010000') #record start170
        owner={i['rva']:i['code_hex'] for i in rows[0x32f820]['instructions']}
        self.assertEqual(owner['0x32f8b2'],'488987c8060000') #own Manager title publication
        update={i['rva']:i['code_hex'] for i in rows[0x59d2a0]['instructions']}
        self.assertEqual(update['0x59d2af'],'486381a0010000') #pending index1A0
        self.assertEqual(update['0x59d2b9'],'8981a4010000') #active index1A4
        self.assertEqual(update['0x59d2cb'],'448b84b970010000') #inline state record
        route=value['title_route_evidence'];main=route['main']
        self.assertFalse(main['walk']['complete_static_walk']) #computed switch remains unresolved
        raw=bytes.fromhex(main['code_hex']);self.assertEqual(hashlib.sha256(raw).hexdigest(),main['walk']['body_sha256'])
        self.assertEqual(struct.unpack('<7I',bytes.fromhex(route['code_hex']))[1],0x59cb57)
        self.assertEqual(raw[0x59cb8b-0x59ca60:0x59cb93-0x59ca60].hex(),'41c704860d000000') #Continue requests13
        init={i['rva']:i['code_hex'] for i in rows[0x599410]['instructions']}
        self.assertEqual(init['0x599793'],'c704870e000000') #dialog construction requests14
        wait={i['rva']:i['code_hex'] for i in rows[0x5992e0]['instructions']}
        self.assertEqual(wait['0x599381'],'c704830f000000') #Yes requests15

    def test_kyoto_polymorphic_controller_extent_and_transitions(self):
        class Memory:
            base=0x100000
            def __init__(self):
                self.index=15;self.record=(15,15,42);self.next_record=None;self.records=0
                self.replace=None;self.next_index=None
                self.pointers={self.base+0xb6dcb8:0x20000,0x20000:self.base+0xa1bdf0,0x20798:0x30000,
                    0x30000:self.base+0xa2b188,0x30008:0x30000,0x30010:self.base+0x2e400,
                    0x30018:self.base+0x38e280,0x30020:self.base+0x38e400}
            def pointer(self,address):
                if self.records and address==self.replace:return 0x40000
                return self.pointers[address]
            def read(self,address,size):
                if address==0x30150 and size==4:
                    return struct.pack('<i',self.next_index if self.records and self.next_index is not None else self.index)
                if address==0x30090+12*self.index and size==12:
                    self.records+=1
                    return struct.pack('<iii',*(self.next_record if self.records==2 and self.next_record is not None else self.record))
                raise AssertionError('Read outside Kyoto title storage')
        p=Memory();self.assertEqual(capture_kyoto_from(p),self.value(42,stack_position=15,state_id=15,requested_state_id=15))
        for index in (-1,16):
            p=Memory();p.index=index
            with self.assertRaises(ValueError):capture_kyoto_from(p)
        for record in ((-2,0,0),(0,16,0),(16,0,0),(0,0,-1),(0,0,0x7ffffff9),(-1,16,0)):
            p=Memory();p.record=record
            with self.assertRaises(ValueError):capture_kyoto_from(p)
        for record in ((-1,0,0),(0,-1,0)):
            p=Memory();p.record=record;self.assertIsNone(capture_kyoto_from(p))
        p=Memory();p.record=(1,1,0x7ffffff8);self.assertEqual(capture_kyoto_from(p)['frame_count'],0x7ffffff8)
        p=Memory();p.next_record=(15,15,43);self.assertEqual(capture_kyoto_from(p)['frame_count'],43)
        for next_record in ((1,1,43),(15,14,43),(15,15,41)):
            p=Memory();p.next_record=next_record
            with self.assertRaises(ObservationTransition):capture_kyoto_from(p)
        for address in (0x100000+0xb6dcb8,0x20000,0x20798,0x30000,0x30008,0x30018):
            p=Memory();p.replace=address
            with self.assertRaises(ObservationTransition):capture_kyoto_from(p)
        p=Memory();p.next_index=0
        with self.assertRaises(ObservationTransition):capture_kyoto_from(p)
        p=Memory();p.pointers[p.base+0xb6dcb8]=0;self.assertIsNone(capture_kyoto_from(p))
        p=Memory();p.pointers[0x20798]=0;self.assertIsNone(capture_kyoto_from(p))
        p=Memory();p.pointers[0x30008]=0x50000
        with self.assertRaises(ObservationTransition):capture_kyoto_from(p)
        p=Memory();p.pointers[0x20000]=p.base+0xb3aac8
        with self.assertRaises(ValueError):capture_kyoto_from(p)

    def test_kyoto_build_and_original_body_refusal_before_pointer_read(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        import title_phase
        profile=dict(executable='kyoto_xanadu.exe',sha256=title_phase.PROFILES['kyoto_xanadu.exe'][0])
        with self.assertRaises(ValueError):title_phase.capture_kyoto(1,dict(profile,sha256='0'*64))
        with self.assertRaises(ValueError):title_phase.capture_kyoto(1,dict(profile,executable='kai.exe'))
        class Memory:
            base=0x100000
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,address,size):
                if (address,size)!=(self.base+0x123,3):raise AssertionError('Unexpected original-body read')
                return b'abc'
            def pointer(self,address):
                if address!=self.base+0xb6dcb8:raise AssertionError('Unexpected pointer read')
                return 0
        memory=Memory()
        with patch.dict(sys.modules,{'game_live_backend':SimpleNamespace(ProfileProcess=lambda *_:memory)}):
            with patch.object(title_phase,'KYOTO_BODIES',((0x123,3,hashlib.sha256(b'abc').hexdigest()),)):
                self.assertIsNone(title_phase.capture_kyoto(1,profile))
            with patch.object(title_phase,'KYOTO_BODIES',((0x123,3,hashlib.sha256(b'abd').hexdigest()),)):
                with self.assertRaisesRegex(ValueError,'original body differs'):title_phase.capture_kyoto(1,profile)

    @private_evidence
    def test_kyoto_complete_root_constructor_and_inline_dispatch_originals(self):
        from title_phase import KYOTO_BODIES,PROFILES
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'tests/fixtures/kyoto_title_memory_originals.json').read_text(encoding='utf8'))
        self.assertEqual(data['executable_sha256'],PROFILES['kyoto_xanadu.exe'][0])
        rows={r['entry']:r['function'] for r in data['fixtures']}
        for entry,size,digest in KYOTO_BODIES:
            row=rows[entry];raw=bytes.fromhex(row['code_hex'])
            self.assertTrue(row['walk']['complete_static_walk'])
            self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(size,digest))
        root_code={i['rva']:i['code_hex'] for i in rows[0x3e650]['instructions']}
        self.assertEqual(root_code['0x4194b'],'e8e0191600') #Manager constructor
        self.assertEqual(root_code['0x41955'],'4889055cc3b200') #global B6DCB8
        manager={i['rva']:i['code_hex'] for i in rows[0x1a3330]['instructions']}
        self.assertEqual(manager['0x1a334e'],'488d059b8a8700') #table A1BDF0
        code={i['rva']:i['code_hex'] for i in rows[0x1a6030]['instructions']}
        expected={
            '0x1a60df':'488d8b90000000', #sixteen records at90, memset sizeC0
            '0x1a60f0':'41b8c0000000',
            '0x1a60f6':'488d058b508800', #polymorphic table A2B188
            '0x1a6100':'48895b08', #self at8
            '0x1a61bf':'48894310', #callback0, 2E400
            '0x1a61c3':'488d05b6801e00', #callback1, 38E280
            '0x1a61ce':'488d052b821e00', #callback2, 38E400
            '0x1a6267':'48898388000000', #last callback at88
            '0x1a6286':'48899f98070000', #Manager publication
            '0x1a62c1':'48638350010000', #pending index
            '0x1a62c8':'898354010000', #active index
            '0x1a62d2':'448b84b390000000', #state
            '0x1a62da':'443984b394000000', #requested state
            '0x1a6302':'4489bcb398000000', #reset counter on transition
            '0x1a6350':'ff54c310', #16 registered callbacks
            '0x1a635b':'b9f8ffff7f', #saturation bound
            '0x1a6367':'8984b398000000', #counter publication
        }
        for address,raw in expected.items():self.assertEqual(code[address],raw,address)

    @private_evidence
    def test_complete_originals_pins_and_borrowed_call(self):
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'tests/fixtures/daybreak_title_phase_originals.json').read_text())
        rows={r['entry']:r['function'] for r in data['fixtures']}
        header=(root/'src/windows/title_phase.h').read_text()
        for address,size,digest in re.findall(r'\{(0x[0-9a-f]+),(\d+),"([0-9a-f]{64})"',header):
            row=rows[int(address,16)];code=bytes.fromhex(row['code_hex'])
            self.assertTrue(row['walk']['complete_static_walk'])
            self.assertEqual(len(code),int(size));self.assertEqual(hashlib.sha256(code).hexdigest(),digest)
        update=rows[0x3764c0]
        self.assertIn(hashlib.sha256(bytes.fromhex(update['code_hex'])[5:]).hexdigest(),header)
        instructions={i['rva']:i for i in rows[0x34e00]['instructions']}
        self.assertEqual(instructions['0x350f4']['code_hex'],'e8c7133400')
        # The caller uses its original receiver after return and owns cleanup.
        self.assertTrue(any('98010000' in i['code_hex'] for i in instructions.values()))
        for entry in (0x3777d0,0x377b90):self.assertTrue(rows[entry]['walk']['complete_static_walk'])
        route=data['title_route_evidence'];main=route['main_handler']
        self.assertFalse(main['walk']['complete_static_walk']) # computed switch remains explicit
        self.assertEqual(main['walk']['function_rva'],'0x377570')
        code={i['rva']:i['code_hex'] for i in main['instructions']}
        self.assertEqual(code['0x3775ac'],'66c740510001') # enable TopMenu input
        self.assertEqual(code['0x3775c6'],'ff5018') # actual TopMenu update
        self.assertEqual(struct.unpack('<6I',bytes.fromhex(route['switch_code_hex']))[0],0x37760d)
        raw=bytes.fromhex(main['code_hex']);offset=0x377618-0x377570
        self.assertEqual(raw[offset:offset+11].hex(),'c7848bdc0000000c000000') # bounded Continue case requests12
        confirm={i['rva']:i['code_hex'] for i in rows[0x3777d0]['instructions']}
        self.assertEqual(confirm['0x377b3e'],'c7848edc0000000d000000') # constructed dialog advances13
        wait={i['rva']:i['code_hex'] for i in rows[0x377b90]['instructions']}
        self.assertEqual(wait['0x377be9'],'c7848edc0000000e000000') # Yes advances14


if __name__=='__main__':unittest.main()
