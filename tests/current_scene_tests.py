"""Synthetic current-root copies, transition handling and strict API comparison."""
import copy
import json
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from application_state import ObservationTransition
from current_scene import capture,capture_from,compare,observer_matches,validate

PROFILES={
    'daybreak1':dict(id='daybreak1',executable='kuro.exe',
        sha256='089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a'),
    'daybreak2':dict(id='daybreak2',executable='kuro2.exe',
        sha256='2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27'),
    'kyoto':dict(id='kyoto',executable='kyoto_xanadu.exe',
        sha256='3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610'),
    'horizon':dict(id='horizon',executable='kai.exe',
        sha256='d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b')}


class Memory:
    base=0x10000000;manager=0x20000000;scene=0x30000000

    def __init__(self,game):
        self.calls={};self.changes={};self.fault=None
        if game=='kyoto':
            root,manager_table,scene_offset,scene_table,data,length=(0xb6dcb8,0xa1bdf0,0x198,0xa1da58,0x54,0x154)
            namespace='tx2';self.kind='path';value='scene/d0052.json'
        elif game in ('daybreak1','daybreak2'):
            root,manager_table,scene_offset,scene_table=(0x90d4b8,0x7cca48,0xe8,0x7cec50) if game=='daybreak1' else (0xa7e3f0,0x9246f8,0x128,0x926ea0)
            data,length=8,0x28;namespace='ed9';self.kind='name';value='c0000'
        else:
            root,manager_table,scene_offset,scene_table,data,length=(0xd600b8,0xb3aac8,0x148,0xb3e3b8,8,0x28)
            namespace='ed9';self.kind='name';value='d6010'
        self.root=self.base+root;self.member=self.manager+scene_offset
        self.data=self.scene+data;self.length=self.scene+length
        self.pointers={self.root:self.manager,self.manager:self.base+manager_table,
                       self.member:self.scene,self.scene:self.base+scene_table}
        self.classes={self.manager:'.?AVManager@fieldmap@'+namespace+'@@',
                      self.scene:'.?AVScene@fieldmap@'+namespace+'@@'}
        self.raw={};self.set_text(value)

    def set_text(self,value):
        self.raw[self.length]=struct.pack('<I',len(value))
        self.raw[self.data]=value.encode('ascii')+b'\0'

    def access(self,kind,address,value):
        key=kind,address;self.calls[key]=self.calls.get(key,0)+1
        if self.fault==key:raise OSError('Synthetic unreadable source')
        return self.changes[key] if key in self.changes and self.calls[key]>1 else value

    def pointer(self,address):return self.access('pointer',address,self.pointers[address])
    def class_name(self,address):return self.access('class',address,self.classes[address])
    def read(self,address,size):
        value=self.access('raw',address,self.raw[address])
        # The selected descriptor length controls the only permitted string read.
        if size not in (4,len(self.raw[address])):raise AssertionError('Unexpected synthetic read extent')
        return value


class IndirectMemory:
    base=0x10000000;manager=0x20000000;scene=0x30000000;heap=0x40000001
    def __init__(self,game):
        from run_game_tests import select_profile
        self.profile=select_profile(game,'core-lifecycle');self.calls={};self.after=None;self.fault=None
        root,table,scene_table,offset=(0xc0fdb8,0xa5a590,0xa65be8,0x718) if game=='ysx' else (0xd2a280,0xb3ebf0,0xb4bcb8,0x710)
        self.root=self.base+root;self.member=self.manager+0x480;self.record=self.scene+offset
        self.pointers={self.root:self.manager,self.manager:self.base+table,self.member:self.scene,self.scene:self.base+scene_table}
        self.classes={self.manager:'.?AVCApp@ysX@@',self.scene:'.?AVCYsXScene@ysX@@'}
        self.regions={self.record:bytearray(20),self.heap:bytearray(256)}
        self.set_text('scene/mp_s0001.json',False)
    def set_text(self,text,small):
        raw=text.encode('ascii')+b'\0';assert not small or len(raw)<=4
        record=self.regions[self.record];record[:]=bytes(20)
        struct.pack_into('<Q',record,0,self.record+8 if small else self.heap)
        struct.pack_into('<II',record,12,len(raw)-1,4 if small else max(5,len(raw)))
        if small:record[8:8+len(raw)]=raw
        else:self.regions[self.heap][:len(raw)]=raw
    def access(self,kind,address,value):
        if self.fault==address:raise OSError('Synthetic unreadable indirect string')
        key=kind,address;self.calls[key]=self.calls.get(key,0)+1
        if self.after:self.after(kind,address,self.calls[key])
        return value
    def pointer(self,address):return self.access('pointer',address,self.pointers[address])
    def class_name(self,address):return self.access('class',address,self.classes[address])
    def read(self,address,size):
        for start,region in self.regions.items():
            if start<=address and address+size<=start+len(region):
                return self.access('raw',address,bytes(region[address-start:address-start+size]))
        raise OSError('Synthetic unmapped indirect string')


class CurrentSceneTests(unittest.TestCase):
    def test_nordics_indirect_inline_boundaries_and_refusals(self):
        for game in ('ysx','ysxpn'):
            p=IndirectMemory(game);profile=p.profile
            self.assertEqual(capture_from(p,profile),dict(kind='path',value='scene/mp_s0001.json',atomic=False))
            for text,small in (('',True),('abc',True),('',False),('x'*255,False)):
                p.set_text(text,small)
                self.assertEqual(capture_from(p,profile),dict(kind='path',value=text,atomic=False) if text else None)
            for field,value in ((12,256),(12,0xffffffff),(16,0),(16,4)):
                p=IndirectMemory(game);struct.pack_into('<I',p.regions[p.record],field,value)
                with self.assertRaises(ValueError):capture_from(p,profile)
            for pointer in (0,1,0x800000000000,0x7ffffffffffe):
                p=IndirectMemory(game);struct.pack_into('<Q',p.regions[p.record],0,pointer)
                with self.assertRaises(ValueError):capture_from(p,profile)
            p=IndirectMemory(game);p.set_text('abc',True);struct.pack_into('<Q',p.regions[p.record],0,p.heap)
            with self.assertRaises(ValueError):capture_from(p,profile)
            for byte in (0,31,127,255):
                p=IndirectMemory(game);p.regions[p.heap][2]=byte
                with self.assertRaises(ValueError):capture_from(p,profile)
            p=IndirectMemory(game);p.regions[p.heap][len('scene/mp_s0001.json')]=ord('x')
            with self.assertRaises(ValueError):capture_from(p,profile)

    def test_nordics_string_rereads_changes_absence_and_read_failures(self):
        for game in ('ysx','ysxpn'):
            for address_kind in ('root','record','heap'):
                p=IndirectMemory(game)
                address=p.root if address_kind=='root' else getattr(p,address_kind)
                def mutate(kind,at,n):
                    if at==address and n==1:
                        if address_kind=='root':p.pointers[p.root]=0
                        else:p.regions[address][0]^=1
                p.after=mutate
                with self.assertRaises(ObservationTransition):capture_from(p,p.profile)
            p=IndirectMemory(game);p.fault=p.heap
            with self.assertRaises(OSError):capture_from(p,p.profile)
            p=IndirectMemory(game);p.pointers[p.root]=0
            self.assertIsNone(capture_from(p,p.profile));self.assertEqual(p.calls[('pointer',p.root)],2)

    def test_two_distinct_layouts_and_owned_values(self):
        for game,expected in (('kyoto','scene/d0052.json'),('horizon','d6010'),('daybreak1','c0000'),('daybreak2','c0000')):
            p=Memory(game);value=capture_from(p,PROFILES[game])
            self.assertEqual(value,dict(kind=p.kind,value=expected,atomic=False))
            p.set_text('replacement')
            self.assertEqual(value['value'],expected)
            self.assertEqual(capture_from(p,PROFILES[game])['value'],'replacement')
            value['value']='edited Lua-side copy'
            self.assertEqual(capture_from(p,PROFILES[game])['value'],'replacement')

    def test_unknown_game_build_and_profile_refuse_before_read_or_open(self):
        for change in (dict(id='sky1'),dict(executable='kai.exe'),dict(sha256='0'*64),dict(id=[])):
            profile=dict(PROFILES['kyoto'],**change);p=Memory('kyoto')
            with self.assertRaises(ValueError):capture_from(p,profile)
            self.assertFalse(p.calls)
            with self.assertRaises(ValueError):capture(0,profile)
        for malformed in (None,[],{},True):
            with self.assertRaises(ValueError):validate(None,malformed)

    def test_capture_uses_profile_bound_process(self):
        p=Memory('kyoto');opened=[]
        class Bound:
            def __init__(self,pid,profile):opened.append((pid,profile))
            def __enter__(self):return p
            def __exit__(self,*args):opened.append('closed')
        with patch.dict(sys.modules,{'game_live_backend':SimpleNamespace(ProfileProcess=Bound)}):
            self.assertEqual(capture(123,PROFILES['kyoto'])['value'],'scene/d0052.json')
        self.assertEqual(opened,[(123,PROFILES['kyoto']),'closed'])

    def test_stable_null_roots_and_zero_length_are_unavailable(self):
        for game,profile in PROFILES.items():
            for target in ('root','member'):
                p=Memory(game);address=getattr(p,target);p.pointers[address]=0
                self.assertIsNone(capture_from(p,profile))
                self.assertEqual(p.calls['pointer',address],2)
                self.assertTrue(all(count>=2 for count in p.calls.values()))
            p=Memory(game);p.set_text('')
            self.assertIsNone(capture_from(p,profile))
            self.assertTrue(all(count==2 for count in p.calls.values()))
            p.raw[p.data]=b'x'
            with self.assertRaises(ValueError):capture_from(p,profile)

    def test_absence_must_remain_stable_through_reread(self):
        for game,profile in PROFILES.items():
            for target in ('root','member'):
                p=Memory(game);address=getattr(p,target);original=p.pointers[address]
                p.pointers[address]=0;p.changes['pointer',address]=original
                with self.assertRaises(ObservationTransition):capture_from(p,profile)
            for changed in ('length','data'):
                p=Memory(game);p.set_text('')
                p.changes['raw',getattr(p,changed)]=struct.pack('<I',1) if changed=='length' else b'x'
                with self.assertRaises(ObservationTransition):capture_from(p,profile)

    def test_every_consumed_root_table_class_length_and_byte_is_reread(self):
        for game,profile in PROFILES.items():
            initial=Memory(game)
            candidates=[(('pointer',at),value+8) for at,value in initial.pointers.items()]
            candidates += [(('class',at),'changed') for at in initial.classes]
            candidates += [(('raw',at),b'X'+value[1:]) for at,value in initial.raw.items()]
            for key,changed in candidates:
                with self.subTest(game=game,source=key):
                    p=Memory(game);p.changes[key]=changed
                    with self.assertRaises(ObservationTransition):capture_from(p,profile)

    def test_stable_wrong_tables_classes_and_native_pointers_refuse(self):
        for game,profile in PROFILES.items():
            for target in ('manager','scene'):
                p=Memory(game);p.pointers[getattr(p,target)]+=8
                with self.assertRaises(ValueError):capture_from(p,profile)
                self.assertNotIn(('class',getattr(p,target)),p.calls)
                p=Memory(game);p.classes[getattr(p,target)]='.?AVScene@foreign@@'
                with self.assertRaises(ValueError):capture_from(p,profile)
            for malformed in (True,False,-8,1,2**64):
                p=Memory(game);p.pointers[p.root]=malformed
                with self.assertRaises(ValueError):capture_from(p,profile)

    def test_invalid_candidate_that_changes_is_transition_not_stable_error(self):
        for game,profile in PROFILES.items():
            for kind,target in (('pointer','manager'),('class','scene'),('raw','length')):
                p=Memory(game);address=getattr(p,target)
                source=p.pointers if kind=='pointer' else p.classes if kind=='class' else p.raw
                p.changes[kind,address]=source[address]
                source[address]=source[address]+8 if kind=='pointer' else 'invalid' if kind=='class' else b'\xff'*4
                with self.assertRaises(ObservationTransition):capture_from(p,profile)

    def test_string_bounds_exact_nul_printability_and_short_reads(self):
        for game,maximum in (('kyoto',255),('horizon',31)):
            profile=PROFILES[game];p=Memory(game);p.set_text('x'*maximum)
            self.assertEqual(len(capture_from(p,profile)['value']),maximum)
            for length in (maximum+1,0xffffffff):
                p=Memory(game);p.raw[p.length]=struct.pack('<I',length)
                with self.assertRaises(ValueError):capture_from(p,profile)
                self.assertNotIn(('raw',p.data),p.calls)
            for raw in (b'bad\0name\0',b'bad\xff\0',b'bad\n\0',b'bad\x7f\0',b'no-nul'):
                p=Memory(game);p.raw[p.length]=struct.pack('<I',len(raw)-1);p.raw[p.data]=raw
                with self.assertRaises(ValueError):capture_from(p,profile)
            p=Memory(game);p.raw[p.length]=b'\0'
            with self.assertRaises(ValueError):capture_from(p,profile)

    def test_overflow_and_invalid_image_base_refuse_before_memory_access(self):
        for base in (0,True,1,-8,2**64,2**64-8):
            p=Memory('kyoto');p.base=base
            with self.assertRaises(ValueError):capture_from(p,PROFILES['kyoto'])
            self.assertFalse(p.calls)
        p=Memory('horizon');p.pointers[p.root]=2**64-8
        p.pointers[2**64-8]=p.pointers[p.manager];p.classes[2**64-8]=p.classes[p.manager]
        with self.assertRaises(ValueError):capture_from(p,PROFILES['horizon'])

    def test_unreadable_source_is_not_absence_and_changed_parent_is_transition(self):
        for game,profile in PROFILES.items():
            for target in ('length','data'):
                p=Memory(game);p.fault='raw',getattr(p,target)
                with self.assertRaises(OSError):capture_from(p,profile)
                p=Memory(game);p.fault='raw',getattr(p,target);p.changes['pointer',p.root]=0
                with self.assertRaises(ObservationTransition):capture_from(p,profile)

    def test_observer_distinguishes_waiting_gaps_and_verified_absence(self):
        profile = PROFILES['kyoto']
        path = dict(kind='path', value='scene/d0052.json', atomic=False)
        waiting = dict(observations=0, interruptions=0, interrupted=False, snapshot=None)
        gap = dict(waiting, interrupted=True, interruptions=1)
        absent = dict(gap, observations=1, interrupted=False)
        present = dict(absent, snapshot=path, observations=2)
        for row in (waiting, gap, dict(gap, observations=2)):
            self.assertFalse(observer_matches(row, None, profile))
        self.assertTrue(observer_matches(absent, None, profile))
        self.assertFalse(observer_matches(absent, path, profile))
        self.assertTrue(observer_matches(present, path, profile))
        legacy = dict(observations=1, snapshot=None)
        self.assertTrue(observer_matches(legacy, None, profile, legacy=True))
        for row in (legacy, None, dict(gap, snapshot=path), dict(waiting, snapshot=path),
                    dict(waiting, interruptions=1), dict(gap, interruptions=0),
                    dict(absent, interruptions=-1), dict(absent, observations=True),
                    dict(present, interruptions=False), dict(present, interrupted=0),
                    dict(present, observations=1.0), dict(gap, interruptions=2),
                    dict(legacy, interrupted=False), dict(legacy, interruptions=0),
                    dict(absent, extra=False), dict(present, snapshot=dict(path, kind='name'))):
            with self.subTest(row=row), self.assertRaises(ValueError):
                observer_matches(row, None, profile)

    def test_compare_validates_both_copies_and_api_schema(self):
        for game,profile in PROFILES.items():
            value=capture_from(Memory(game),profile)
            self.assertEqual(compare(value,copy.deepcopy(value),copy.deepcopy(value),profile),value)
            for invalid in (dict(value,atomic=0),dict(value,atomic=True),dict(value,value=True),
                            dict(value,value=''),dict(value,value='x'*256),dict(value,value='x\0'),
                            dict(value,value='\u00e9'),dict(value,kind='unknown'),dict(value,extra=1),{},[]):
                with self.assertRaises(ValueError):compare(invalid,value,value,profile)
                with self.assertRaises(ValueError):compare(value,value,invalid,profile)
                with self.assertRaises(ValueError):compare(invalid,value,invalid,profile)
                with self.assertRaises(AssertionError):compare(value,invalid,value,profile)

    def test_compare_absence_transitions_and_stable_disagreement(self):
        for game,profile in PROFILES.items():
            value=capture_from(Memory(game),profile);changed=dict(value,value='different')
            self.assertIsNone(compare(None,None,None,profile))
            for before,after in ((None,value),(value,None),(value,changed)):
                with self.assertRaises(ObservationTransition):compare(before,value,after,profile)
            for before,api,after in ((None,value,None),(value,None,value),(value,changed,value)):
                with self.assertRaises(AssertionError):compare(before,api,after,profile)

    def test_representation_is_game_specific_and_quotes_backslashes_roundtrip(self):
        for game,profile in PROFILES.items():
            p=Memory(game);p.set_text('scene/quote"back\\slash')
            value=capture_from(p,profile)
            encoded=json.dumps(value,ensure_ascii=True,allow_nan=False)
            self.assertEqual(compare(value,json.loads(encoded),value,profile),value)
            other=PROFILES['horizon' if game=='kyoto' else 'kyoto']
            with self.assertRaises(ValueError):validate(value,other)
        with self.assertRaises(ValueError):validate(dict(kind='name',value='x'*32,atomic=False),PROFILES['horizon'])


class FixtureIdentifierTests(unittest.TestCase):
    def test_each_build_uses_own_stored_representation(self):
        from current_scene import expected_from_path
        from run_game_tests import select_profile
        for game in ('kyoto','ysx','ysxpn','horizon','daybreak1','daybreak2'):
            profile=select_profile(game,'core-lifecycle')
            path='scene/d0052.json'
            expected=dict(kind='path',value=path,atomic=False) if game in ('kyoto','ysx','ysxpn') else dict(kind='name',value='d0052',atomic=False)
            self.assertEqual(expected_from_path(path,profile),expected)
        for game in ('sky1','sky2'):
            with self.assertRaises(ValueError):expected_from_path('scene/d0052.json',select_profile(game,'core-lifecycle'))


if __name__=='__main__':unittest.main()
