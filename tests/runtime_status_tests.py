import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from runtime_status import capture, validate
from run_game_tests import select_profile


class StatusTests(unittest.TestCase):
    def test_binding_catalog_preserves_native_name_bytes_and_calling_convention(self):
        from runtime_status import bindings_section
        wire='v1|t61ff|s61227c|end'
        section=bindings_section(lambda _:wire,'a')
        self.assertEqual(section['bindings'],[
            dict(name='a"|',name_hex='61227c',kind='string'),
            dict(name=None,name_hex='61ff',kind='typed')])
        prefix="'\n%"
        def query(source):
            self.assertIn(prefix.encode().hex(),source)
            self.assertNotIn(prefix,source)
            return 'v1|end'
        self.assertEqual(bindings_section(query,prefix)['bindings'],[])
        self.assertEqual(bindings_section(lambda _:'unavailable','')['bindings'],None)
        for bad in ('v1|t61','v1|t61|s61|end','v1|t6100|end','v1|t62|end',
                    'v1|s|end','v1|t6g|end','v1|x61|end','v1|t'+'61'*8192+'|end'):
            with self.subTest(bad=bad[:20]),self.assertRaises(ValueError):
                bindings_section(lambda _:bad,'a')
        with self.assertRaises(ValueError):
            bindings_section(lambda _:self.fail('nul prefix reached the console'),'a\0b')

    def test_character_pose_preserves_binary_names_signed_zero_and_subnormal_components(self):
        import struct
        from runtime_status import CHARACTER_LUA,STATUS_LUA
        bits=bytes.fromhex('00000080010000000000803f0000000000000000000000000000803f')
        wire=struct.pack('<7d',*struct.unpack('<7f',bits)).hex()
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto'):
            profile,status=self.status(game)
            name_hash=0xffffffff if game in ('ysx','ysxpn') else None
            queries=[]
            def query(source):
                queries.append(source)
                return json.dumps(status if source==STATUS_LUA else ['ff',name_hash,2,wire])
            section=capture(query,profile,with_controlled_character=True)['controlled_character']
            if game in ('ysx','ysxpn','daybreak1','horizon'):
                self.assertEqual(queries,[STATUS_LUA,CHARACTER_LUA])
                self.assertTrue(section['available'])
                value=section['snapshot']
                self.assertEqual((value['stored_name_hex'],value['stored_name_hash']),('ff',name_hash))
                self.assertEqual(struct.pack('<7f',*value['translation'],*value['rotation_xyzw']),bits)
            else:
                self.assertEqual(queries,[STATUS_LUA])
                self.assertFalse(section['supported'])

    def test_character_pose_distinguishes_absence_binding_and_bad_copies(self):
        import struct
        from runtime_status import controlled_character_section
        profile,_=self.status('horizon')
        for wire,supported in [('null',True),('unavailable',False)]:
            section=controlled_character_section(lambda _:wire,profile)
            self.assertIs(section['supported'],supported)
            self.assertFalse(section['available'])
        zero='0'*112
        for wire in [['a',None,2,zero],['00',None,2,zero],['ff',1,2,zero],['',None,0,zero],
                     ['',None,True,zero],['',None,1,zero[:-2]],['',None,1,struct.pack('<7d',0,0,0,0,0,0,1e-160).hex()]]:
            with self.subTest(wire=wire),self.assertRaises(ValueError):
                controlled_character_section(lambda _:json.dumps(wire),profile)
        with self.assertRaises(ValueError):
            controlled_character_section(lambda _:self.fail('Wrong build queried'),dict(profile,sha256='0'*64))

    def test_default_status_uses_direct_pipe_without_a_console_helper(self):
        import io
        from types import SimpleNamespace
        import runtime_status
        execute=unittest.mock.Mock(return_value='copied')
        def capture(query,*args):return dict(copied=query('fixed-read-only-source'))
        args=['status','--game','ysx','--pid','10','--mod','Probe','--timeout','.25']
        with patch.dict('sys.modules',{'console':SimpleNamespace(execute=execute)}),patch('sys.argv',args),patch('runtime_status.process_identity',return_value=dict(modules=[1])),patch('runtime_status.capture',side_effect=capture),patch('sys.stdout',new=io.StringIO()) as out:
            self.assertEqual(runtime_status.main(),0);self.assertEqual(json.loads(out.getvalue())['copied'],'copied')
        execute.assert_called_once_with(10,'Probe','fixed-read-only-source',timeout=250)

    def test_spatial_scope_preserves_copied_components_and_cleanup_receipt(self):
        from scene_actor_spatial_tests import Memory
        from scene_actor_spatial import capture_from
        from export_scene_actor_spatial import wire_bytes
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            p,v=self.status(game);supported=game in ('ysx','ysxpn','daybreak2','daybreak1','horizon','kyoto')
            v['capabilities']['scene_actor_spatial']=supported
            snapshot=capture_from(Memory(game),p) if supported else None
            transfer=dict(key='__fdkss_owned_'+'a'*32,bytes=wire_bytes(snapshot),pages=1,cleanup_confirmed=True,cleanup_state='deleted')
            with patch('export_scene_actor_spatial.capture',return_value=dict(snapshot=snapshot,transfer=transfer)) as exported:
                section=capture(lambda _:json.dumps(v),p,with_scene_actor_spatial=True)['scene_actor_spatial']
            self.assertIs(section['supported'],supported);self.assertEqual(section['snapshot'],snapshot)
            self.assertEqual(exported.call_count,int(supported));self.assertEqual(section['transfer'],transfer if supported else None)

    def test_metadata_scope_copies_optional_hashes_and_cleanup_receipt(self):
        from scene_actor_metadata_tests import Memory
        from scene_actor_metadata import capture_from
        from export_scene_actor_metadata import wire_bytes
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            p,v=self.status(game);supported=game in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto')
            v['capabilities']['scene_actor_metadata']=supported
            snapshot=capture_from(Memory(game),p) if supported else None
            transfer=dict(key='__fdkss_owned_'+'a'*32,bytes=wire_bytes(snapshot),pages=1,cleanup_confirmed=True,cleanup_state='deleted')
            with patch('export_scene_actor_metadata.capture',return_value=dict(snapshot=snapshot,transfer=transfer)) as exported:
                section=capture(lambda _:json.dumps(v),p,with_scene_actor_metadata=True)['scene_actor_metadata']
            self.assertIs(section['supported'],supported);self.assertEqual(section['snapshot'],snapshot)
            self.assertEqual(exported.call_count,int(supported));self.assertEqual(section['transfer'],transfer if supported else None)
    def test_inventory_supported_nil_empty_and_unsupported_without_query(self):
        from runtime_status import STATUS_LUA
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            p,v=self.status(game);supported=game in ('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto');v['capabilities']['scene_inventory']=supported
            for snapshot in (None,dict(actor_count=0,scene_count=1,classes=[],atomic=False)):
                calls=[]
                def query(source):calls.append(source);return json.dumps(v if source==STATUS_LUA else snapshot)
                section=capture(query,p,with_scene_inventory=True)['scene_inventory']
                self.assertEqual(section['supported'],supported);self.assertEqual(section['available'],supported and snapshot is not None)
                self.assertEqual(len(calls),2 if supported else 1)
        p,v=self.status('ysxpn');v['capabilities']['scene_inventory']=False
        with self.assertRaises(ValueError):capture(lambda _:json.dumps(v),p,with_scene_inventory=True)

    def test_actors_supported_nil_empty_and_unsupported_without_query(self):
        from runtime_status import STATUS_LUA
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            p,v=self.status(game);supported=game in ('ysx','ysxpn');v['capabilities']['scene_actors']=supported
            for snapshot in (None,dict(actor_count=0,scene_count=1,actors=[],atomic=False)):
                calls=[]
                def query(source):calls.append(source);return json.dumps(v if source==STATUS_LUA else snapshot)
                section=capture(query,p,with_scene_actors=True)['scene_actors']
                self.assertEqual(section['supported'],supported);self.assertEqual(section['available'],supported and snapshot is not None)
                self.assertEqual(len(calls),2 if supported else 1)
        p,v=self.status('ysxpn');v['capabilities']['scene_actors']=False
        with self.assertRaises(ValueError):capture(lambda _:json.dumps(v),p,with_scene_actors=True)

    def test_timing_profiles_are_explicit_and_unsupported_never_queries_binding(self):
        from runtime_status import STATUS_LUA
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            p,v=self.status(game);supported=game in ('ysx','ysxpn');v['capabilities']['application_timing']=supported
            calls=[];value=dict(update_counter=0,delta_seconds=0,reported_fps=0)
            def query(source):calls.append(source);return json.dumps(v if source==STATUS_LUA else value)
            result=capture(query,p,with_application_timing=True)['application_timing']
            self.assertEqual((result['supported'],result['available']),(supported,supported))
            self.assertEqual(result['snapshot'],value if supported else None);self.assertEqual(len(calls),2 if supported else 1)

    def test_timing_refuses_malformed_copies_and_capability_disagreement(self):
        from runtime_status import STATUS_LUA
        p,v=self.status('ysxpn');v['capabilities']['application_timing']=True
        good=dict(update_counter=0xffffffff,delta_seconds=.125,reported_fps=8)
        for value in (None,dict(good,update_counter=True),dict(good,delta_seconds=False),dict(good,pointer=123),dict(good,reported_fps=10001)):
            with self.assertRaises(ValueError):capture(lambda source:json.dumps(v if source==STATUS_LUA else value),p,with_application_timing=True)
        v['capabilities']['application_timing']=False
        with self.assertRaises(ValueError):capture(lambda _:json.dumps(v),p,with_application_timing=True)

    def status(self,game):
        p=select_profile(game,'core-lifecycle'); source='fdk.application.update' if p['family']=='sky' else 'fdk.framework.frame'
        v=dict(build_sha256=p['sha256'],capabilities=dict(update_source=source,engine_properties=p['actor_api'],actor_api=p['actor_api'],vm_api=p['actor_api']),
               updates=dict(source=source,count=2,thread=123,delta_seconds=.016),mods=['RuntimeDiagnostics'])
        return p,v

    def test_all_eight_copied_core_profiles(self):
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            p,v=self.status(game); result=capture(lambda source:json.dumps(v),p)
            self.assertTrue(result['ready']); self.assertEqual(result['game'],game)

    def test_attached_without_owner_progress_is_not_ready(self):
        p,v=self.status('horizon');v['updates'].update(count=0,thread=0)
        self.assertFalse(validate(v,p)['ready'])

    def test_application_state_supported_nil_and_unsupported(self):
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            p,v=self.status(game); supported=game not in ('sky1','sky2')
            v['capabilities']['application_state']=supported
            for snapshot in (None,{'state_id':2}):
                calls=[]
                def query(source):
                    calls.append(source)
                    return json.dumps(v if len(calls)==1 else snapshot)
                result=capture(query,p,True)['application_state']
                self.assertEqual(result['supported'],supported)
                self.assertEqual(result['snapshot'],snapshot if supported else None)
                self.assertEqual(len(calls),2 if supported else 1)

    def test_application_state_contract_refusals(self):
        p,v=self.status('horizon');v['capabilities']['application_state']=True
        for snapshot in ({'state_id':True},{'state_id':6},{'state_id':-1},{'state_id':1,'pointer':123},[]):
            with self.assertRaises(ValueError):
                capture(lambda source:json.dumps(v if source==__import__('runtime_status').STATUS_LUA else snapshot),p,True)
        v['capabilities']['application_state']=False
        with self.assertRaises(ValueError):capture(lambda source:json.dumps(v),p,True)

    def test_viewport_profile_shape_bounds_and_unavailable(self):
        from runtime_status import STATUS_LUA
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            p,v=self.status(game);supported=game=='kyoto';v['capabilities']['application_viewport']=supported
            calls=[]
            def query(source):
                calls.append(source)
                return json.dumps(v if source==STATUS_LUA else dict(x=0,y=0,width=2560,height=1440))
            result=capture(query,p,with_application_viewport=True)['application_viewport']
            self.assertEqual(result['supported'],supported);self.assertEqual(len(calls),2 if supported else 1)
        for value in (None,dict(x=0,y=0,width=2560,height=1440)):
            p,v=self.status('kyoto');v['capabilities']['application_viewport']=True
            self.assertEqual(capture(lambda source:json.dumps(v if source==STATUS_LUA else value),p,with_application_viewport=True)['application_viewport']['snapshot'],value)
        for value in ({'x':0},{'x':-1,'y':0,'width':10,'height':10},{'x':0,'y':0,'width':True,'height':10}):
            with self.assertRaises(ValueError):capture(lambda source:json.dumps(v if source==STATUS_LUA else value),p,with_application_viewport=True)
        p,v=self.status('sky2');v['capabilities']['application_state']=True
        with self.assertRaises(ValueError):capture(lambda source:json.dumps(v),p,True)

    def test_wrong_build_source_and_capability_are_refused(self):
        for mutate in (lambda v:v.update(build_sha256='0'*64),lambda v:v['updates'].update(source='steam.callbacks'),lambda v:v['capabilities'].update(actor_api=True)):
            p,v=self.status('horizon'); mutate(v)
            with self.assertRaises(ValueError):validate(v,p)

    def test_current_scene_profiles_copies_and_unsupported_no_query(self):
        from runtime_status import STATUS_LUA
        for game in ('sky1','sky2','ysx','ysxpn','daybreak1','daybreak2','kyoto','horizon'):
            p,v=self.status(game);supported=game in ('kyoto','horizon','daybreak1','daybreak2','ysx','ysxpn')
            v['capabilities']['current_scene']=supported
            for value in (None,dict(kind='path' if game in ('kyoto','ysx','ysxpn') else 'name',value='scene/quoted"path\\x',atomic=False)):
                calls=[]
                def query(source):
                    calls.append(source)
                    return json.dumps(v if source==STATUS_LUA else value)
                result=capture(query,p,with_current_scene=True)['current_scene']
                self.assertEqual(result['supported'],supported)
                self.assertEqual(result['snapshot'],value if supported else None)
                self.assertEqual(len(calls),2 if supported else 1)
        p,v=self.status('kyoto');v['capabilities']['current_scene']=False
        with self.assertRaises(ValueError):capture(lambda _:json.dumps(v),p,with_current_scene=True)

    def test_current_scene_rejects_malformed_or_other_profile_representation(self):
        from runtime_status import STATUS_LUA
        p,v=self.status('horizon');v['capabilities']['current_scene']=True
        for value in ({'kind':'path','value':'scene/d6010.json','atomic':False},
                      {'kind':'name','value':'d6010','atomic':0},
                      {'kind':'name','value':'x'*32,'atomic':False},
                      {'kind':'name','value':'x\n','atomic':False},
                      {'kind':'name','value':'d6010','atomic':False,'address':123}):
            with self.assertRaises(ValueError):
                capture(lambda source:json.dumps(v if source==STATUS_LUA else value),p,with_current_scene=True)

    def test_nonfinite_delta_and_malformed_owner_values_refuse(self):
        p,v=self.status('ysx');v['updates']['count']=2**64-1
        self.assertTrue(validate(v,p)['ready'])
        for key,value in (('delta_seconds',float('nan')),('delta_seconds',-1),('thread',True),('thread',2**32),('count',-1),('count',1.5),('count',2**64)):
            p,v=self.status('ysx');v['updates'][key]=value
            with self.assertRaises(ValueError):validate(v,p)


if __name__=='__main__':unittest.main()
