"""Synthetic stored spatial fields; no game files, calls or screenshots."""
import copy,math,struct,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from scene_inventory_tests import Memory as Tree
from scene_actor_spatial import PROFILES,capture_from,validate,compare,bits
from application_state import ObservationTransition

class Memory(Tree):
    def __init__(self,game):
        super().__init__(game)
        profile=PROFILES[game];translation=profile['translation'];rotation=profile['rotation']
        for index,at in enumerate(self.actors):
            table=self.pointer(at);self.add(at,0x300);self.put(at,table)
            self.write(at+translation,struct.pack('<3f',-0.,index+1.5,-2.25))
            self.write(at+rotation,struct.pack('<4f',2.,-3.,4.,-.5))
            self.write(at+translation+12,struct.pack('<f',math.nan));self.write(at+rotation+16,struct.pack('<f',math.inf))

class SpatialTests(unittest.TestCase):
    def test_kyoto_own_offsets_do_not_alias_earlier_node_prefix(self):
        m=Memory('kyoto')
        self.assertEqual((PROFILES['kyoto']['translation'],PROFILES['kyoto']['rotation']),(0xf8,0x128))
        for actor in m.actors:
            for offset in (0xf0,0xf4,0x120,0x124):m.write(actor+offset,struct.pack('<f',math.nan))
        value=capture_from(m,m.profile)
        self.assertEqual(value['actors'][0]['translation'],[-0.,1.5,-2.25])
        self.assertEqual(value['actors'][0]['rotation_xyzw'],[2.,-3.,4.,-.5])

    def test_daybreak1_own_offsets_do_not_alias_later_game_matrix_storage(self):
        m=Memory('daybreak1')
        self.assertEqual((PROFILES['daybreak1']['translation'],PROFILES['daybreak1']['rotation']),(0x70,0x90))
        for actor in m.actors:
            m.write(actor+0xf0,struct.pack('<3f',99.,98.,97.))
            m.write(actor+0x120,struct.pack('<4f',96.,95.,94.,93.))
        value=capture_from(m,m.profile)
        self.assertEqual(value['actors'][0]['translation'],[-0.,1.5,-2.25])
        self.assertEqual(value['actors'][0]['rotation_xyzw'],[2.,-3.,4.,-.5])

    def test_exact_layouts_copy_finite_bits_without_normalization_or_gap_reads(self):
        for game in PROFILES:
            m=Memory(game);v=capture_from(m,m.profile)
            self.assertEqual((v['actor_count'],v['scene_count']),(3,2))
            self.assertEqual(v['actors'][0]['translation'],[-0.,1.5,-2.25])
            self.assertEqual(v['actors'][0]['rotation_xyzw'],[2.,-3.,4.,-.5])
            self.assertEqual(struct.pack('<f',v['actors'][0]['translation'][0]),b'\0\0\0\x80')
            held=validate(v,m.profile);held['actors'][0]['translation'][1]=9
            self.assertEqual(v['actors'][0]['translation'][1],1.5)

    def test_each_component_nonfinite_and_unreadable_refuse(self):
        for offset in [0xf0,0xf4,0xf8,0x120,0x124,0x128,0x12c]:
            for invalid in [math.nan,math.inf,-math.inf]:
                m=Memory('ysx');m.write(m.actors[0]+offset,struct.pack('<f',invalid))
                with self.assertRaises(ValueError):capture_from(m,m.profile)
        m=Memory('ysx');original=m.read
        def unreadable(at,size):
            if at==m.actors[0]+0x120:raise OSError('synthetic unreadable source')
            return original(at,size)
        m.read=unreadable
        with self.assertRaises(OSError):capture_from(m,m.profile)

    def test_changes_to_either_block_are_observed_transitions(self):
        for offset in [0xf0,0x120]:
            m=Memory('ysx');target=m.actors[0]+offset
            def mutate(at,size,count):
                if at==target and count==2:m.write(at,struct.pack('<f',8.))
            m.mutate=mutate
            with self.assertRaises(ObservationTransition):capture_from(m,m.profile)

    def test_signed_zero_changes_and_api_mismatches_compare_bits(self):
        m=Memory('ysx');before=capture_from(m,m.profile);after=copy.deepcopy(before)
        after['actors'][0]['translation'][0]=0.
        self.assertEqual(before,after);self.assertNotEqual(bits(before),bits(after))
        with self.assertRaises(ObservationTransition):compare(before,before,after,m.profile)
        with self.assertRaises(AssertionError):compare(before,after,before,m.profile)
        self.assertEqual(bits(compare(before,before,before,m.profile)),bits(before))

    def test_strict_schema_float32_and_declared_bounds(self):
        m=Memory('ysx');good=capture_from(m,m.profile)
        for mutate in [lambda v:v.update(actor_count=True),lambda v:v.update(atomic=0),
                       lambda v:v.update(scene_count=0),lambda v:v['actors'][0].update(class_name='unknown'),
                       lambda v:v['actors'][0].update(translation=[0,0]),
                       lambda v:v['actors'][0].update(rotation_xyzw=[0]*5),
                       lambda v:v['actors'][0]['translation'].__setitem__(0,True),
                       lambda v:v['actors'][0]['translation'].__setitem__(0,0.1),
                       lambda v:v['actors'][0]['translation'].__setitem__(0,10**1000),
                       lambda v:v['actors'][0]['rotation_xyzw'].__setitem__(0,math.nan)]:
            value=copy.deepcopy(good);mutate(value)
            with self.assertRaises(ValueError):validate(value,m.profile)
        empty=dict(actor_count=0,scene_count=1,actors=[],atomic=False)
        self.assertEqual(validate(empty,m.profile),empty)

    def test_absent_empty_and_held_snapshots_remain_distinct(self):
        m=Memory('ysxpn');held=capture_from(m,m.profile)
        m.put(m.main+m.primary,0,0,0);m.put(m.main+m.children,0,0)
        self.assertEqual(capture_from(m,m.profile)['actors'],[])
        m.put(m.app+m.link,0);self.assertIsNone(capture_from(m,m.profile));self.assertEqual(held['actor_count'],3)

    def test_other_field_profiles_refuse_before_memory(self):
        from run_game_tests import select_profile
        for game in ['sky1','sky2']:
            with self.assertRaises(ValueError):capture_from(object(),select_profile(game,'core-lifecycle'))
        with self.assertRaises(ValueError):capture_from(object(),dict(Memory('ysx').profile,sha256='0'*64))

if __name__=='__main__':unittest.main()
