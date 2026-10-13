import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from runtime_status import capture, validate
from run_game_tests import select_profile


class StatusTests(unittest.TestCase):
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

    def test_nonfinite_delta_and_malformed_owner_values_refuse(self):
        for key,value in (('delta_seconds',float('nan')),('delta_seconds',-1),('thread',True),('thread',2**32),('count',-1),('count',1.5)):
            p,v=self.status('ysx');v['updates'][key]=value
            with self.assertRaises(ValueError):validate(v,p)


if __name__=='__main__':unittest.main()
