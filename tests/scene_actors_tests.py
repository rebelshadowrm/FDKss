"""Synthetic copied name bytes/metadata and opaque flag boundaries."""
import copy
import struct
import unittest
from unittest.mock import patch
from scene_inventory_tests import Memory
from scene_actors import capture_from,compare,validate
from application_state import ObservationTransition

def memory(game):
    m=Memory(game)
    for i,at in enumerate(m.actors):
        table=m.pointer(at);m.add(at,0x1a8);m.put(at,table)
        # Stale nonzero bytes after NUL must stay private.
        name=b'\x81\xff' if i==0 else b'' if i==1 else b'a'*31
        m.write(at+0x10,name+b'\0'+b'\xcc'*(31-len(name))+struct.pack('<II',len(name),0xffffffff))
        m.write(at+0x18c,struct.pack('<I',0xffffffff))
    m.calls.clear();return m

class Copies(unittest.TestCase):
    def test_both_builds_raw_names_empty_maximum_and_owned_copies(self):
        for game in ('ysx','ysxpn'):
            m=memory(game);v=capture_from(m,m.profile)
            self.assertEqual([r['name_hex'] for r in v['actors']],['81ff','','61'*31])
            self.assertEqual(v['scene_count'],2);self.assertEqual(v['actor_count'],3)
            self.assertTrue(all(r['update_flags']==0xffffffff and r['name_hash']==0xffffffff for r in v['actors']))
            self.assertEqual(compare(v,copy.deepcopy(v),v,m.profile),v)
            held=validate(v,m.profile);held['actors'][0]['name_hex']=''
            self.assertEqual(v['actors'][0]['name_hex'],'81ff')

    def test_stale_length_missing_terminator_and_read_fault_refuse(self):
        for game in ('ysx','ysxpn'):
            for mode in range(4):
                m=memory(game);at=m.actors[0]
                if mode==0:m.write(at+0x30,struct.pack('<I',32))
                if mode==1:m.write(at+0x10,b'\0')
                if mode==2:m.write(at+0x12,b'x')
                if mode==3:del m.regions[at]
                with self.assertRaises((ValueError,OSError)):capture_from(m,m.profile)

    def test_name_length_hash_and_flags_observed_changes_refuse(self):
        for offset in (0x10,0x18c):
            m=memory('ysxpn');target=m.actors[0]+offset
            def mutate(at,size,count):
                if at==target and count==2:m.write(at,b'\0'*4)
            m.mutate=mutate
            with self.assertRaises(ObservationTransition):capture_from(m,m.profile)

    def test_strict_schema_and_stable_api_disagreement(self):
        m=memory('ysxpn');v=capture_from(m,m.profile)
        for field,val in [('name_hex','0'),('name_hex','FF'),('name_hex','00'),('name_hex','01'*32),('name_hash',True),('update_flags',-1),('class_name','unknown')]:
            bad=copy.deepcopy(v);bad['actors'][0][field]=val
            with self.assertRaises(ValueError):validate(bad,m.profile)
        bad=copy.deepcopy(v);bad['actors'][0]['pointer']=123
        with self.assertRaises(ValueError):validate(bad,m.profile)
        with self.assertRaises(ObservationTransition):compare(None,v,v,m.profile)
        with self.assertRaises(AssertionError):compare(v,None,v,m.profile)

    def test_absence_and_available_empty(self):
        m=memory('ysx');m.put(m.app+0x480,0);self.assertIsNone(capture_from(m,m.profile))
        m=memory('ysx');m.put(m.main+0x30,0,0,0);m.put(m.main+m.children,0,0,0)
        self.assertEqual(capture_from(m,m.profile),dict(actor_count=0,scene_count=1,actors=[],atomic=False))

    def test_inventory_expansion_does_not_approve_other_actor_field_layouts(self):
        import scene_inventory
        own=scene_inventory.PROFILES['ysx']
        # Even if collection traversal later accepts a contrasting game/build,
        # the independently proved name/flag layout remains pinned separately.
        for future in (dict(own,id='future',executable='future.exe',sha256='0'*64),dict(own,sha256='0'*64)):
            with patch.dict(scene_inventory.PROFILES,{future['id']:future}):
                with self.assertRaisesRegex(ValueError,'stored Actor record layout'):validate(None,future)
                with self.assertRaisesRegex(ValueError,'stored Actor record layout'):capture_from(object(),future)

    def test_all_other_pinned_games_refuse_before_memory_access(self):
        from run_game_tests import select_profile
        for game in ('sky1','sky2','daybreak1','daybreak2','kyoto','horizon'):
            with self.assertRaises(ValueError):capture_from(object(),select_profile(game,'core-lifecycle'))

if __name__=='__main__':unittest.main()
