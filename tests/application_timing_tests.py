import hashlib,json
from pathlib import Path
import struct,sys,unittest
from types import SimpleNamespace
from unittest.mock import patch
from publication_fixtures import private_evidence
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'tools'))
from application_timing import EXTERNAL_ORIGINALS,decode,read,read_external,bracket,validate,validate_packet,TimingSamplingGap
from application_state import ObservationTransition
from run_game_tests import select_profile

class TimingTests(unittest.TestCase):
    def test_external_read_checks_typed_root_and_reports_absence(self):
        for game in ('ysx','ysxpn'):
            profile = select_profile(game,'core-lifecycle')
            process,pointers,_ = self.memory(game)
            process.class_name = lambda _:'.?AVCApp@ysX@@'
            self.assertEqual(read_external(process,profile),decode(0xffffffff,60.,.125))
            process.class_name = lambda _:'.?AVOther@@'
            with self.assertRaisesRegex(ValueError,'root or type'):
                read_external(process,profile)
            pointers[next(iter(pointers))] = 0
            with self.assertRaises(ObservationTransition):
                read_external(process,profile)

    @private_evidence
    def test_external_constructor_publisher_and_constants_match_selected_originals(self):
        for game,name in (('ysx','ysx_application_timing_originals.json'),('ysxpn','pn_application_timing_originals.json')):
            profile = select_profile(game,'core-lifecycle')
            value = json.loads((root/'tests/fixtures'/name).read_bytes())
            self.assertEqual(value['executable_sha256'],profile['sha256'])
            bodies = {row['entry']:row['function'] for row in value['fixtures']}
            words = {row['rva']:bytes.fromhex(row['code_hex']) for row in value['pointer_words']}
            for at,size,digest in EXTERNAL_ORIGINALS[game][0]:
                function = bodies[at]
                raw = bytes.fromhex(function['code_hex'])
                self.assertTrue(function['walk']['complete_static_walk'])
                self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(size,digest))
            for at,bits in EXTERNAL_ORIGINALS[game][1]:
                self.assertEqual(struct.unpack_from('<I',words[at])[0],bits)

    def test_sampling_gap_keeps_bounded_distinct_native_copies_across_wrap(self):
        api=decode(0,60,.125);values=[decode(n,60,.125) for n in (0xffffffff,1,2,3,4,5,6,7,8,9)]
        gap=TimingSamplingGap(api,values*2)
        self.assertEqual(gap.evidence['api'],api);self.assertEqual(gap.evidence['independent_samples'],20)
        self.assertEqual(len(gap.evidence['nearest_native']),8)
        self.assertEqual({v['update_counter'] for v in gap.evidence['nearest_native'][:2]},{0xffffffff,1})

    def test_counter_zero_wrap_and_float_boundaries(self):
        for count in (0,1,0xffffffff):self.assertEqual(decode(count,0,0)['update_counter'],count)
        for delta in (.0001,.001,1/60,.5,60):
            narrowed=struct.unpack('<f',struct.pack('<f',delta))[0]
            fps=struct.unpack('<f',struct.pack('<f',1/narrowed))[0]
            self.assertGreaterEqual(decode(1,fps,narrowed)['reported_fps'],0)
        for count,fps,delta in ((True,60,.01),(-1,60,.01),(2**32,60,.01),(1,float('nan'),.01),(1,60,float('inf')),(1,-1,0),(1,10001,0),(1,60,61)):
            with self.assertRaises(ValueError):decode(count,fps,delta)

    def test_strict_copy_and_evidence_shapes(self):
        good=decode(0,0,0)
        for key in ('delta_seconds','reported_fps'):
            for bad in (False,'1',10**1000):
                value=dict(good);value[key]=bad
                with self.assertRaises(ValueError):validate(value)
        for value in (None,[],dict(good,pointer=123)):
            with self.assertRaises(ValueError):validate(value)
        packet=dict(api=good,matching_native=good,matching_index=0,independent_samples=1,atomic=False)
        self.assertEqual(validate_packet(packet),good)
        for change in (dict(atomic=0),dict(matching_index=True),dict(matching_index=1),dict(independent_samples=False),dict(independent_samples=4097),dict(matching_native=decode(1,0,0))):
            with self.assertRaises(ValueError):validate_packet(dict(packet,**change))

    def memory(self,game):
        base=0x140000000
        root_rva,storage,table,counter,rates=(0xc0fdb8,0xc0ffb0,0xa5a590,0x30d8,0x30e0) if game=='ysx' else (0xd2a280,0xd2a4f0,0xb3ebf0,0x3798,0x37a0)
        pointers={base+root_rva:base+storage,base+storage:base+table}
        data={base+storage+counter:struct.pack('<I',0xffffffff),base+storage+rates:struct.pack('<ff',60,.125)}
        return SimpleNamespace(base=base,pointer=lambda at:pointers[at],read=lambda at,n:data[at][:n]),pointers,data

    def test_both_own_layouts_and_counter_zero_wrap(self):
        for game in ('ysx','ysxpn'):
            process,pointers,data=self.memory(game);profile=select_profile(game,'core-lifecycle')
            self.assertEqual(read(process,profile),decode(0xffffffff,60,.125))
            for at in data:
                if len(data[at])==4:data[at]=b'\0'*4
            self.assertEqual(read(process,profile)['update_counter'],0)
            if game=='ysx':self.assertEqual(read(process),read(process,profile))
            pointers[process.base+(0xc0fdb8 if game=='ysx' else 0xd2a280)]=0
            with self.assertRaises(ValueError):read(process,profile)

    def test_observed_counter_root_and_table_changes_refuse(self):
        for game in ('ysx','ysxpn'):
            for target in ('counter','root','table'):
                process,pointers,data=self.memory(game);profile=select_profile(game,'core-lifecycle')
                if target=='counter':
                    counter=next(at for at,v in data.items() if len(v)==4);calls=[];old=process.read
                    def changing(at,n):
                        if at==counter:
                            calls.append(at)
                            return struct.pack('<I',len(calls))
                        return old(at,n)
                    process.read=changing
                else:
                    address=next(iter(pointers)) if target=='root' else list(pointers)[1];calls=[];old=process.pointer
                    def changing(at):
                        if at==address:
                            calls.append(at)
                            if len(calls)>1:return 0
                        return old(at)
                    process.pointer=changing
                with self.assertRaises(ObservationTransition):read(process,profile)

    def test_sampler_matches_actual_native_copy_and_always_joins(self):
        value=decode(1,60,.125)
        for game in ('ysx','ysxpn'):
            for mode in ('match','mismatch','query-error','read-error'):
                closed=[]
                class Process:
                    def __init__(self,*args):pass
                    def __enter__(self):return self
                    def __exit__(self,*args):closed.append(True)
                def query():
                    if mode=='read-error':self.fail('failed native reader queried API')
                    if mode=='query-error':raise RuntimeError('query failed')
                    return value if mode=='match' else decode(2,60,.125)
                with patch.dict(sys.modules,{'game_live_backend':SimpleNamespace(ProfileProcess=Process)}),patch('application_timing.read',side_effect=ValueError('read failed') if mode=='read-error' else None,return_value=value):
                    if mode=='match':self.assertEqual(validate_packet(bracket(123,select_profile(game,'core-lifecycle'),query)),value)
                    else:
                        with self.assertRaises((ObservationTransition,RuntimeError,ValueError)):bracket(123,select_profile(game,'core-lifecycle'),query)
                self.assertEqual(closed,[True])

    def test_unknown_profile_refuses_without_any_query(self):
        for game in ('sky1','sky2','daybreak1','daybreak2','kyoto','horizon'):
            profile=select_profile(game,'core-lifecycle')
            with self.assertRaises(ValueError):read(SimpleNamespace(),profile)
            with self.assertRaises(ValueError):bracket(123,profile,lambda:self.fail('queried'))
        profile=dict(select_profile('ysxpn','core-lifecycle'),sha256='0'*64)
        with self.assertRaises(ValueError):bracket(123,profile,lambda:self.fail('queried'))

    @private_evidence
    def test_original_initialization_publisher_and_threshold(self):
        data=json.loads((root/'tests/fixtures/ysx_application_timing_originals.json').read_text())
        rows={row['entry']:row['function'] for row in data['fixtures']}
        self.assertTrue(all(row['walk']['complete_static_walk'] for row in rows.values()))
        self.assertEqual(hashlib.sha256(bytes.fromhex(rows[0x1c8280]['code_hex'])).hexdigest(),'d736d2f88b278d53745d3bb2903f00814637c4cc2c67b33a99dec9d2b919aa06')
        instructions={int(i['rva'],16):i['code_hex'] for row in rows.values() for i in row['instructions']}
        self.assertEqual(instructions[0x1c84e4],'48891d9daba400')
        self.assertEqual(instructions[0x1c84eb],'48c7059aaba40000000000')
        self.assertEqual(instructions[0x1ce110],'ff81d8300000')
        self.assertEqual(instructions[0x1ce116],'f30f11b1e4300000')
        self.assertEqual(instructions[0x1ce108],'f30f1181e0300000')
        self.assertEqual(instructions[0x6a8e80],'488b1d316f5600')
        self.assertEqual(instructions[0x6a8e93],'488bcb')
        self.assertEqual(instructions[0x6a8e9b],'ff5038')
        words={row['rva']:bytes.fromhex(row['code_hex']) for row in data['pointer_words']}
        self.assertEqual(struct.unpack('<I',words[0xa945ec][:4])[0],0x38d1b717)
        self.assertEqual(struct.unpack('<f',words[0xa94878][:4])[0],1.0)

    @private_evidence
    def test_pn_own_initialization_publisher_and_forwarding(self):
        from capstone import Cs,CS_ARCH_X86,CS_MODE_64
        data=json.loads((root/'tests/fixtures/pn_application_timing_originals.json').read_text());decoded={}
        for row in data['fixtures']:
            f=row['function'];raw=bytes.fromhex(f['code_hex']);self.assertTrue(f['walk']['complete_static_walk'])
            self.assertEqual(f['walk']['unresolved'],[]);self.assertEqual(hashlib.sha256(raw).hexdigest(),f['walk']['body_sha256'])
            items=list(Cs(CS_ARCH_X86,CS_MODE_64).disasm(raw,row['entry']));self.assertEqual(sum(i.size for i in items),len(raw));decoded.update({i.address:i for i in items})
        for at,mnemonic,op in [(0x21f043,'xor','ebx, ebx'),(0x224b54,'movaps','xmm6, xmm1'),
                (0x224b90,'divss','xmm0, xmm6'),(0x224b94,'movss','dword ptr [rcx + 0x37a0], xmm0'),
                (0x224b9c,'inc','dword ptr [rcx + 0x3798]'),(0x224ba2,'movss','dword ptr [rcx + 0x37a4], xmm6'),
                (0x224b86,'jbe','0x224b9c'),(0x7616c3,'mov','rcx, r14'),(0x7616c6,'movss','xmm1, dword ptr [rsi + 0x3c]'),(0x7616cb,'call','qword ptr [rax + 0x38]')]:
            self.assertEqual((decoded[at].mnemonic,decoded[at].op_str),(mnemonic,op),hex(at))
        from capstone.x86_const import X86_OP_MEM,X86_REG_RIP
        decoder=Cs(CS_ARCH_X86,CS_MODE_64);decoder.detail=True
        for at,target in [(0x21f265,0xd2dc88),(0x21f26c,0xd2dc90),(0x224b7f,0xb7e758),(0x224b88,0xb7ea94),(0x7616b0,0xd2a280)]:
            i=next(decoder.disasm(decoded[at].bytes,at));self.assertEqual([i.address+i.size+o.mem.disp for o in i.operands if o.type==X86_OP_MEM and o.mem.base==X86_REG_RIP],[target])
        words={row['rva']:bytes.fromhex(row['code_hex']) for row in data['pointer_words']}
        self.assertEqual(struct.unpack_from('<I',words[0xb7e758])[0],0x38d1b717)
        self.assertEqual(struct.unpack_from('<f',words[0xb7ea94])[0],1.0)
        self.assertEqual(struct.unpack('<Q',words[0xb3ec28])[0]-data['preferred_image_base'],0x224b30)

if __name__=='__main__':unittest.main()
