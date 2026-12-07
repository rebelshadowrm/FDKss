"""Synthetic stored-prefix layouts and optional hashes; no game files/processes."""
import copy
from pathlib import Path
import struct
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from scene_inventory_tests import Memory as Tree
from scene_actor_metadata import PROFILES,capture_from,validate,compare
from scene_actors import capture_from as legacy_capture
from application_state import ObservationTransition

class Memory(Tree):
    def __init__(self,game):
        super().__init__(game);self.layout=PROFILES[game]
        for n,at in enumerate(self.actors):
            table=self.pointer(at);self.add(at,0x300);self.put(at,table)
            for i,slot in enumerate(self.layout['strings']):
                self.string(at+slot['offset'],b'\x81\xff' if i==0 else b'second',0xffffffff if slot['has_hash'] else None)
            self.write(at+self.layout['flags'],struct.pack('<I',0x80000000+n))
            if self.layout['flags']!=0x18c:self.write(at+0x18c,struct.pack('<I',0xbadcafe))
            if game in ('horizon','kyoto'):
                self.write(at+0x34,struct.pack('<I',0xbadcafe));self.write(at+0x5c,struct.pack('<I',0xfedcba98))
    def string(self,at,raw,hash_value):
        data=bytearray(b'\xcc'*40);data[:len(raw)]=raw;data[len(raw)]=0
        struct.pack_into('<I',data,32,len(raw))
        if hash_value is not None:struct.pack_into('<I',data,36,hash_value)
        self.write(at,bytes(data[:40 if hash_value is not None else 36]))

class MetadataTests(unittest.TestCase):
    def test_six_own_layouts_preserve_raw_strings_hash_absence_and_flags(self):
        for game in PROFILES:
            m=Memory(game);value=capture_from(m,m.profile);self.assertEqual((value['actor_count'],value['scene_count']),(3,2))
            self.assertEqual(value['string_hashes'],[s['has_hash'] for s in m.layout['strings']])
            first=value['actors'][0];self.assertEqual(first['update_flags'],0x80000000)
            self.assertEqual(first['strings'][0],dict(hex='81ff',hash=0xffffffff if game in ('ysx','ysxpn') else None))
            if game not in ('ysx','ysxpn'):self.assertEqual(first['strings'][1],dict(hex=b'second'.hex(),hash=None))
            else:
                legacy=legacy_capture(m,m.profile)
                self.assertEqual(first['strings'][0],dict(hex=legacy['actors'][0]['name_hex'],hash=legacy['actors'][0]['name_hash']))
            held=validate(value,m.profile);held['actors'][0]['strings'][0]['hex']='ff';self.assertEqual(value['actors'][0]['strings'][0]['hex'],'81ff')

    def test_hash_or_second_string_never_transfers_between_layouts(self):
        a=Memory('ysx');b=Memory('daybreak1')
        self.assertEqual(a.layout['strings'],[dict(offset=0x10,has_hash=True)])
        self.assertEqual(b.layout['strings'],[dict(offset=0x10,has_hash=False),dict(offset=0x34,has_hash=False)])
        self.assertIsNone(capture_from(b,b.profile)['actors'][0]['strings'][0]['hash'])
        with self.assertRaises(ValueError):legacy_capture(b,b.profile)

    def test_malformed_lengths_terminators_and_each_slot_refuse(self):
        for game in PROFILES:
            for slot in PROFILES[game]['strings']:
                for malformed in ('long','terminator','early'):
                    m=Memory(game);at=m.actors[0]+slot['offset']
                    if malformed=='long':m.write(at+32,struct.pack('<I',32))
                    elif malformed=='terminator':m.write(at+struct.unpack('<I',m.read(at+32,4))[0],b'x')
                    else:m.write(at,b'\0')
                    with self.subTest(game=game,slot=slot,malformed=malformed),self.assertRaises(ValueError):capture_from(m,m.profile)

    def test_name_or_flags_changes_are_observed_transitions(self):
        for game in PROFILES:
            for offset in [PROFILES[game]['flags'],*[s['offset'] for s in PROFILES[game]['strings']]]:
                m=Memory(game);target=m.actors[0]+offset
                def mutate(at,size,count):
                    if at==target and count==2:m.write(at,b'\x7f')
                m.mutate=mutate
                with self.assertRaises(ObservationTransition):capture_from(m,m.profile)

    def test_absence_empty_and_held_values_remain_distinct(self):
        for game in PROFILES:
            m=Memory(game);held=capture_from(m,m.profile)
            m.put(m.main+m.primary,0,0,0);m.put(m.main+m.children,0,0)
            value=capture_from(m,m.profile);self.assertEqual(value['actors'],[]);self.assertEqual(value['actor_count'],0)
            self.assertEqual(held['actor_count'],3)
            m.put(m.app+m.link,0);self.assertIsNone(capture_from(m,m.profile))

    def test_strict_schema_and_hash_availability(self):
        for game in PROFILES:
            m=Memory(game);good=capture_from(m,m.profile)
            mutations=[lambda v:v.update(actor_count=True),lambda v:v.update(atomic=0),lambda v:v.update(string_hashes=[0]),
                lambda v:v['actors'][0].update(class_name=[]),lambda v:v['actors'][0].update(update_flags=True),
                lambda v:v['actors'][0]['strings'][0].update(hex='00'),lambda v:v['actors'][0]['strings'][0].update(hex='FF'),
                lambda v:v['actors'][0]['strings'][0].update(hash=None if game in ('ysx','ysxpn') else 0)]
            for mutate in mutations:
                value=copy.deepcopy(good);mutate(value)
                with self.assertRaises(ValueError):validate(value,m.profile)
            with self.assertRaises(ObservationTransition):compare(None,good,good,m.profile)
            with self.assertRaises(AssertionError):compare(good,None,good,m.profile)

    def test_unapproved_field_profiles_refuse_before_memory(self):
        from run_game_tests import select_profile
        for game in ('sky1','sky2'):
            with self.assertRaises(ValueError):capture_from(object(),select_profile(game,'core-lifecycle'))
        with self.assertRaises(ValueError):capture_from(object(),dict(Memory('ysx').profile,sha256='0'*64))

if __name__=='__main__':unittest.main()
