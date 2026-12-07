"""Projected independent reads over synthetic memory, without a game."""
import importlib
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from application_state import ObservationTransition
from actor_export_query_tests import spec
from scene_actor_metadata_tests import Memory as MetadataMemory
from scene_actor_spatial_tests import Memory as SpatialMemory
from scene_actors_tests import memory as records_memory
from live_actor_query import KINDS,binding,project,wire,independent_projection_from,independent_projection


def memory(kind,game):
    return SpatialMemory(game) if kind=='spatial' else MetadataMemory(game) if kind=='metadata' else records_memory(game)


class ProjectionTests(unittest.TestCase):
    def test_each_profile_matches_full_model_with_predicates_and_bounded_selection(self):
        for kind,(name,_) in KINDS.items():
            module=importlib.import_module(name)
            for game in module.PROFILES:
                m=memory(kind,game);snapshot=module.capture_from(m,m.profile)
                first=snapshot['actors'][0];requests=[spec(),spec({'class_name':first['class_name']})]
                if kind=='spatial':
                    requests += [spec({'translation':{'component':1,'bits_le':'00000080'}}),
                                 spec({'rotation_xyzw':{'component':2,'min':-4,'max':-2}}),
                                 spec({'translation':{'component':2,'min':2},'rotation_xyzw':{'component':4,'max':0}})]
                else:
                    requests += [spec({'flags':{'mask':1,'value':1}}),spec({'stored_string':{'slot':1,'hex_equals':'81ff'}}),
                                 spec({'stored_string':{'slot':1,'hex_contains':'ff'}})]
                    slots=module.PROFILES[game].get('strings',[dict(has_hash=True)])
                    for slot,shape in enumerate(slots,1):
                        requests.append(spec({'stored_string':dict(slot=slot,**({'hash_equals':0xffffffff} if shape['has_hash'] else {'hex_contains':'65'}))}))
                for request in requests:
                    for maximum in (0,1,2,16):
                        with self.subTest(kind=kind,game=game,request=request,maximum=maximum):
                            expected=project(snapshot,m.profile,kind,request,maximum)
                            actual=independent_projection_from(m,m.profile,kind,request,maximum)
                            self.assertEqual(wire(kind,actual),wire(kind,expected))

    def test_count_only_reads_no_actor_value_bytes_even_if_unreadable(self):
        for kind in KINDS:
            m=memory(kind,'ysx');original=m.read
            def guarded(at,size):
                if any(actor+8<=at<actor+0x300 for actor in m.actors):raise AssertionError('Unrequested Actor field was read')
                return original(at,size)
            m.read=guarded
            value=independent_projection_from(m,m.profile,kind,spec(),0)
            self.assertEqual((value['stored_references'],value['matched_references'],value['omitted_records']),(3,3,3))

    def test_class_filter_skips_unmatched_and_post_limit_transform_bytes(self):
        m=SpatialMemory('daybreak1');target=m.actors[0];original=m.read;own=binding(m.profile,'spatial').PROFILES['daybreak1']
        first=binding(m.profile,'spatial').capture_from(m,m.profile)['actors'][0]
        def guarded(at,size):
            for actor in m.actors[1:]:
                if actor+own['translation']<=at<actor+own['rotation']+16:raise AssertionError('Unselected transform was read')
            return original(at,size)
        m.read=guarded
        value=independent_projection_from(m,m.profile,'spatial',spec({'class_name':first['class_name']}),1)
        self.assertEqual(value['matched_references'],2)
        self.assertEqual([r['source_ordinal'] for r in value['records']],[1])

    def test_component_predicate_reads_only_declared_component_without_selection(self):
        m=SpatialMemory('ysxpn');own=binding(m.profile,'spatial').PROFILES['ysxpn'];original=m.read
        def guarded(at,size):
            for actor in m.actors:
                if actor+8<=at<actor+0x300:
                    self.assertEqual((at,size),(actor+own['translation'],4))
            return original(at,size)
        m.read=guarded
        v=independent_projection_from(m,m.profile,'spatial',spec({'translation':{'component':1,'bits_le':'00000080'}}),0)
        self.assertEqual(v['matched_references'],3)

    def test_string_predicate_reads_only_its_slot_and_no_flags(self):
        m=MetadataMemory('daybreak1');original=m.read;offset=m.layout['strings'][1]['offset']
        def guarded(at,size):
            for actor in m.actors:
                if actor+8<=at<actor+0x300:self.assertEqual((at,size),(actor+offset,36))
            return original(at,size)
        m.read=guarded
        self.assertEqual(independent_projection_from(m,m.profile,'metadata',spec({'stored_string':{'slot':2,'hex_contains':'65'}}),0)['matched_references'],3)

    def test_selected_and_predicate_fields_retain_transition_and_nonfinite_refusal(self):
        for maximum,request in [(1,spec()),(0,spec({'translation':{'component':1,'min':-1}}))]:
            m=SpatialMemory('ysx');at=m.actors[0]+0xf0;m.calls.clear()
            def mutate(address,size,count):
                if address==at and count==2:m.write(at,struct.pack('<f',8.))
            m.mutate=mutate
            with self.assertRaises(ObservationTransition):independent_projection_from(m,m.profile,'spatial',request,maximum)
        m=SpatialMemory('daybreak1');m.write(m.actors[0]+0x70,bytes.fromhex('0000807f'))
        with self.assertRaises(ValueError):independent_projection_from(m,m.profile,'spatial',spec({'translation':{'component':1,'min':0}}),0)
        # Unconsumed corrupt fields remain outside this independent count claim.
        self.assertEqual(independent_projection_from(m,m.profile,'spatial',spec(),0)['matched_references'],3)

    def test_tree_and_type_guards_remain_for_unselected_rows(self):
        for mode in ('unknown-type','duplicate-reference','changed-vtable','changed-descriptor'):
            m=SpatialMemory('daybreak1');m.calls.clear()
            if mode=='unknown-type':m.put(m.actors[-1],m.base+0x1234)
            if mode=='duplicate-reference':m.put(0x40000000,m.actors[0],m.actors[0])
            if mode=='changed-vtable':
                def mutate(at,size,count):
                    if at==m.actors[-1] and count==2:m.put(at,0)
                m.mutate=mutate
            if mode=='changed-descriptor':
                def mutate(at,size,count):
                    if at==m.main+m.primary and count==2:m.put(at,0,0,0)
                m.mutate=mutate
            with self.assertRaises((ValueError,ObservationTransition)):
                independent_projection_from(m,m.profile,'spatial',spec(),0)

    def test_flag_and_string_predicate_sources_are_reread(self):
        for kind,game,request,offset in [
                ('metadata','daybreak1',spec({'flags':{'mask':1,'value':0}}),None),
                ('metadata','daybreak1',spec({'stored_string':{'slot':2,'hex_contains':'65'}}),'string'),
                ('records','ysx',spec({'stored_string':{'slot':1,'hash_equals':0xffffffff}}),0x10)]:
            m=memory(kind,game);own=binding(m.profile,kind)._profile(m.profile)
            offset=own['flags'] if offset is None else own['strings'][1]['offset'] if offset=='string' else offset
            target=m.actors[0]+offset;m.calls.clear()
            def mutate(at,size,count):
                if at==target and count==2:m.write(at,b'\x01')
            m.mutate=mutate
            with self.assertRaises(ObservationTransition):independent_projection_from(m,m.profile,kind,request,0)

    def test_absent_empty_and_held_owned_rows_preserve_meaning(self):
        m=SpatialMemory('ysx');a=independent_projection_from(m,m.profile,'spatial',spec(),2)
        a['records'][0]['value']['translation'][0]=99
        self.assertEqual(struct.pack('<f',independent_projection_from(m,m.profile,'spatial',spec(),2)['records'][0]['value']['translation'][0]),bytes.fromhex('00000080'))
        m.put(m.main+m.primary,0,0,0);m.put(m.child+m.primary,0,0,0)
        self.assertEqual(independent_projection_from(m,m.profile,'spatial',spec(),0)['matched_references'],0)
        from scene_inventory import PROFILES
        m.put(m.app+PROFILES['ysx']['scene_link'],0)
        v=independent_projection_from(m,m.profile,'spatial',spec(),0)
        self.assertFalse(v['available']);self.assertIsNone(v['matched_references'])

    def test_invalid_query_or_build_refuses_before_process_open(self):
        m=SpatialMemory('ysx')
        with patch('game_live_backend.ProfileProcess',side_effect=AssertionError('opened before preflight')):
            for p,request,limit in [(dict(m.profile,sha256='0'*64),spec(),0),(m.profile,spec({'flags':{'mask':1,'value':1}}),0),(m.profile,spec(),17)]:
                with self.assertRaises(ValueError):independent_projection(10,p,'spatial',request,limit)


if __name__=='__main__':unittest.main()
