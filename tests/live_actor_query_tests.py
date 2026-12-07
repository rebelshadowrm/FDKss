"""Actual Lua/C ABI query projections; generated data, no game attachment."""
import copy
import json
import math
from pathlib import Path
import struct
import sys
import unittest
import tempfile
import io
from contextlib import redirect_stdout
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import scene_actor_export_tests as transport_fixture
from actor_export_summary_tests import artifact,spatial_artifact
from actor_export_query_tests import spec
from live_actor_query import build_source,capture,project,wire,checked_sample,KINDS,decode_projection,record,live_record
from run_game_tests import select_profile
from application_state import ObservationTransition


def lua(value):
    if value is None:return 'nil'
    if type(value) is bool:return 'true' if value else 'false'
    if type(value) in (int,float):
        if math.isnan(value):return '(0/0)'
        if math.isinf(value):return 'math.huge' if value>0 else '-math.huge'
        return repr(value)
    if isinstance(value,str):return json.dumps(value)
    if isinstance(value,list):return '{'+','.join(lua(v) for v in value)+'}'
    return '{'+','.join('['+lua(k)+']='+lua(v) for k,v in value.items())+'}'


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):transport_fixture.ExportTests.setUpClass()

    def setUp(self):
        self.vm=transport_fixture.ExportTests();self.addCleanup(self.vm.doCleanups);self.vm.setUp()

    def producer(self,profile,kind,snapshot,*,capability=True,build=None):
        caps=dict(update_source='fdk.framework.frame',engine_properties=False,actor_api=False,vm_api=False,**{KINDS[kind][0]:capability})
        self.vm.query('''query_calls=0;query_updates=0
            fdk.call=function(name)
              if name=='game.build_sha256' then return BUILD end
              if name=='game.capabilities' then return CAPS end
              if name=='game.mod_names' then return '["Export"]' end
              assert(name=='game.update_info');query_updates=query_updates+1
              return string.format('{"source":"fdk.framework.frame","thread":10,"count":%d,"delta_seconds":0.01}',query_updates)
            end
            fdk.METHOD=function() query_calls=query_calls+1;return SNAPSHOT end
        '''.replace('BUILD',lua(build or profile['sha256'])).replace('CAPS',lua(json.dumps(caps,indent=1))).replace('METHOD',KINDS[kind][1]).replace('SNAPSHOT',lua(snapshot)))

    def assert_model(self,profile,kind,snapshot,request,maximum=2):
        actual=capture(self.vm.query,profile,kind,request,maximum)
        self.assertEqual(wire(kind,actual['projection']),wire(kind,project(snapshot,profile,kind,request,maximum)))
        self.assertLessEqual(actual['reply_bytes'],12288)
        return actual

    def test_all_own_profiles_query_once_without_export_cache_and_match_python(self):
        import importlib
        for kind,(module,_) in KINDS.items():
            for game in importlib.import_module(module).PROFILES:
                p=select_profile(game,'core-lifecycle');snapshot=(spatial_artifact(game) if kind=='spatial' else artifact(game,kind))['snapshot']
                self.producer(p,kind,snapshot)
                name=snapshot['actors'][0]['class_name'];request=spec({'class_name':name})
                self.assert_model(p,kind,snapshot,request)
                self.assertEqual(self.vm.query('return query_calls'),'1');self.assertEqual(self.vm.caches(),0)

    def test_spatial_bit_filter_preserves_subnormals_under_owner_flush_mode(self):
        p=select_profile('horizon','core-lifecycle')
        snapshot=spatial_artifact('horizon')['snapshot']
        snapshot['actors'][0]['translation'][0]=-2.0**-149
        self.producer(p,'spatial',snapshot)
        request=spec({'translation':{'component':1,'bits_le':'01000080'}})
        actual=capture(self.vm.query_with_flush,p,'spatial',request,2)['projection']
        expected=project(snapshot,p,'spatial',request,2)
        self.assertEqual(wire('spatial',actual),wire('spatial',expected))
        self.assertGreater(actual['matched_references'],0)

    def test_opaque_flag_masks_stored_bytes_hashes_and_half_byte_controls(self):
        for kind in ('metadata','records'):
            p=select_profile('ysx','core-lifecycle');snapshot=artifact('ysx',kind)['snapshot']
            for row in snapshot['actors'][1:]:
                if kind=='metadata':row['strings'][0]['hex']='aabb1002'
                else:row['name_hex']='aabb1002'
            self.producer(p,kind,snapshot)
            for needle in ('ab','bb','1002'):
                request=spec(dict(flags=dict(mask=3,value=3),stored_string=dict(slot=1,hex_contains=needle,hash_equals=9)))
                self.assert_model(p,kind,snapshot,request)

    def test_float_bits_preserve_negative_zero_and_nonunit_quaternions(self):
        p=select_profile('ysx','core-lifecycle');snapshot=spatial_artifact()['snapshot'];self.producer(p,'spatial',snapshot)
        for request in [spec({'translation':{'component':2,'bits_le':'00000080'}}),spec({'translation':{'component':2,'bits_le':'00000000'}}),
                        spec({'rotation_xyzw':{'component':4,'min':2,'max':2}})]:
            result=self.assert_model(p,'spatial',snapshot,request)
            if result['projection']['records']:
                self.assertEqual(struct.pack('<f',result['projection']['records'][0]['value']['translation'][1]),b'\0\0\0\x80')

    def test_integer_edges_on_float32_grid_preserve_inclusive_python_semantics(self):
        p=select_profile('ysx','core-lifecycle')
        for power in (24,53,63,100,127):
            for sign in (-1,1):
                value=float(sign*2**power);bits=struct.unpack('<I',struct.pack('<f',value))[0]
                snapshot=spatial_artifact()['snapshot']
                for row,raw in zip(snapshot['actors'],(bits-1,bits,bits+1)):row['translation'][0]=struct.unpack('<f',struct.pack('<I',raw))[0]
                self.producer(p,'spatial',snapshot)
                for offset in (-1,0,1):
                    for bound in ('min','max'):
                        request=spec({'translation':{'component':1,bound:int(value)+offset}})
                        self.assert_model(p,'spatial',snapshot,request,3)

    def test_absence_empty_and_maximum_snapshot_remain_bounded(self):
        p=select_profile('ysx','core-lifecycle')
        for snapshot in (None,artifact(count=0)['snapshot'],artifact(count=4096)['snapshot']):
            self.producer(p,'metadata',snapshot);result=self.assert_model(p,'metadata',snapshot,spec(),16)
            self.assertEqual(len(result['projection']['records']),0 if snapshot is None else min(16,snapshot['actor_count']))

    def test_bad_build_or_capability_refuses_before_snapshot(self):
        p=select_profile('ysx','core-lifecycle');snapshot=artifact()['snapshot']
        for kw in [dict(build='0'*64),dict(capability=False)]:
            self.producer(p,'metadata',snapshot,**kw)
            with self.assertRaises(RuntimeError):capture(self.vm.query,p,'metadata',spec())
            self.assertEqual(self.vm.query('return query_calls'),'0')
        sent=[]
        for p,request in [(dict(p,sha256='0'*64),spec()),(p,spec({'class_name':'Unknown'}))]:
            with self.assertRaises(ValueError):capture(lambda source:sent.append(source),p,'metadata',request)
        self.assertEqual(sent,[])

    def test_malformed_unselected_producer_rows_are_not_hidden_by_filter(self):
        p=select_profile('ysx','core-lifecycle')
        mutations=[lambda s:s.update(actor_count=4097),lambda s:s.update(atomic=True),lambda s:s['actors'][0].update(class_name='Unknown'),
                   lambda s:s['actors'][0]['strings'][0].update(hex='aa00'),lambda s:s['actors'][0].update(update_flags=-1),
                   lambda s:s['actors'][0].update(extra=1)]
        for mutate in mutations:
            snapshot=artifact()['snapshot'];mutate(snapshot);self.producer(p,'metadata',snapshot)
            with self.assertRaises(RuntimeError):capture(self.vm.query,p,'metadata',spec({'flags':{'mask':1,'value':1}}))

    def test_wire_decoding_refuses_foreign_ordinals_counts_and_nonfinite_bits(self):
        p=select_profile('ysx','core-lifecycle');request=spec();base=wire('spatial',project(spatial_artifact()['snapshot'],p,'spatial',request,2))
        for mutate in [lambda v:v.update(matched_count=True),lambda v:v['records'][1].__setitem__(0,1),
                       lambda v:v['records'][0].__setitem__(0,4097),lambda v:v['records'][0].__setitem__(2,'0000807f'+'00'*24)]:
            value=copy.deepcopy(base);mutate(value)
            with self.assertRaises(ValueError):decode_projection(value,p,'spatial',2)

    def test_spatial_count_projection_keeps_full_producer_validation(self):
        p=select_profile('daybreak1','core-lifecycle')
        for bad in (math.nan,math.inf,-math.inf):
            snapshot=spatial_artifact('daybreak1')['snapshot']
            snapshot['actors'][-1]['rotation_xyzw'][3]=bad
            self.producer(p,'spatial',snapshot)
            with self.assertRaises(RuntimeError):capture(self.vm.query,p,'spatial',spec(),0)

    def test_independent_comparison_only_claims_declared_projection(self):
        p=select_profile('ysx','core-lifecycle');before=spatial_artifact()['snapshot'];after=copy.deepcopy(before);after['actors'][-1]['translation'][0]=7.
        self.producer(p,'spatial',before);sequence=iter([before,after]);core=dict(owner_thread=10,entry_jump=True,original_tail_matches=True)
        value=checked_sample(self.vm.query,lambda:next(sequence),lambda:core,p,'spatial',spec(),0)
        self.assertEqual(value['api']['matched_references'],3)
        sequence=iter([before,after])
        with self.assertRaises(ObservationTransition):checked_sample(self.vm.query,lambda:next(sequence),lambda:core,p,'spatial',spec(),3)
        wrong=copy.deepcopy(before);wrong['actors'][0]['translation'][0]=9.;self.producer(p,'spatial',wrong)
        with self.assertRaises(AssertionError):checked_sample(self.vm.query,lambda:before,lambda:core,p,'spatial',spec(),3)


class Clock:
    def __init__(self):self.now=0
    def time(self):return self.now
    def sleep(self,n):self.now+=n


class RecordTests(unittest.TestCase):
    def evidence(self,count=1,thread=10,snapshot='default'):
        p=select_profile('ysx','core-lifecycle');snapshot=artifact()['snapshot'] if snapshot=='default' else snapshot
        status=dict(build_sha256=p['sha256'],capabilities=dict(update_source='fdk.framework.frame',engine_properties=False,actor_api=False,vm_api=False,scene_actor_metadata=True),
            updates=dict(source='fdk.framework.frame',thread=thread,count=count,delta_seconds=.01),mods=['Export'])
        projection=project(snapshot,p,'metadata',spec(),0);reply=json.dumps(dict(status=status,projection=wire('metadata',projection)))
        core=dict(owner_thread=thread,entry_jump=True,original_tail_matches=True)
        return checked_sample(lambda _:reply,lambda:snapshot,lambda:core,p,'metadata',spec(),0)

    def run_record(self,values,request=None,**options):
        clock=Clock();it=iter(values);last=[self.evidence()]
        def attempt():
            try:last[0]=next(it)
            except StopIteration:pass
            if isinstance(last[0],Exception):raise last[0]
            return last[0]
        identity=lambda:dict(creation_filetime=9,modules=[dict(path='synthetic-fdkss')])
        return record(select_profile('ysx','core-lifecycle'),'metadata',request or spec(),identity,attempt,
            clock=clock.time,sleep=clock.sleep,**options)

    def test_progress_conditions_missing_and_available_empty_remain_distinct(self):
        r=self.run_record([self.evidence(1),self.evidence(1),self.evidence(2),self.evidence(3)])
        self.assertEqual(r['version'],2)
        self.assertEqual(r['limits'],dict(timeout_seconds=10,interval_seconds=.2,maximum_attempts=240))
        self.assertEqual([row['sequence'] for row in r['observations']],[1,2,3,4])
        self.assertEqual(r['status'],'observed');self.assertEqual(r['summary']['verified_observations'],4)
        r=self.run_record([self.evidence(1,snapshot=None),self.evidence(2,snapshot=None)])
        self.assertEqual(r['status'],'unavailable');self.assertIsNone(r['summary']['last']['matched_references'])
        r=self.run_record([self.evidence(1,snapshot=None),self.evidence(2,snapshot=None)],spec(expected={'max':0}),timeout=.5)
        self.assertEqual(r['status'],'timed-out')
        empty=artifact(count=0)['snapshot'];r=self.run_record([self.evidence(1,snapshot=empty),self.evidence(2,snapshot=empty)],spec(expected={'max':0}))
        self.assertEqual(r['status'],'condition-met')

    def test_transition_resets_owner_change_regression_and_source_mismatch_refuse(self):
        r=self.run_record([self.evidence(1),ObservationTransition('moving'),self.evidence(2),self.evidence(3)])
        self.assertEqual(r['status'],'observed');self.assertEqual(r['summary']['transition_gaps'],1)
        self.assertEqual(r['gaps'][0]['sequence'],2)
        self.assertEqual([row['sequence'] for row in r['observations']],[1,3,4])
        for values in [[self.evidence(2),self.evidence(1)],[self.evidence(1),self.evidence(2,thread=11)],[AssertionError('stable mismatch')]]:
            self.assertEqual(self.run_record(values)['status'],'refused')

    def test_identity_no_attachment_mod_and_creation_refusals(self):
        p=select_profile('ysx','core-lifecycle')
        r=record(p,'metadata',spec(),lambda:dict(creation_filetime=9,modules=[]),lambda:self.fail('query without attachment'))
        self.assertEqual(r['status'],'refused')
        self.assertEqual(self.run_record([self.evidence()],expected_creation=10)['status'],'refused')
        self.assertEqual(self.run_record([self.evidence()],expected_mod='Missing')['status'],'refused')
        ids=iter([dict(modules=[1]),dict(modules=[1]),dict(modules=[2])])
        r=record(p,'metadata',spec(),lambda:next(ids),lambda:(_ for _ in ()).throw(ObservationTransition('moving')))
        self.assertEqual(r['status'],'refused')

    def test_late_final_and_zero_time_gap_loop_are_bounded(self):
        clock=Clock();counts=[0]
        def attempt():counts[0]+=1;clock.now+=.6;return self.evidence(counts[0])
        r=record(select_profile('ysx','core-lifecycle'),'metadata',spec(),lambda:dict(modules=[1]),attempt,
            timeout=1,clock=clock.time,sleep=clock.sleep)
        self.assertEqual(r['status'],'timed-out');self.assertGreaterEqual(r['seconds'],1)
        r=record(select_profile('ysx','core-lifecycle'),'metadata',spec(),lambda:dict(modules=[1]),
            lambda:(_ for _ in ()).throw(ObservationTransition('moving')),clock=lambda:0,sleep=lambda _:None)
        self.assertEqual(r['status'],'timed-out');self.assertEqual(len(r['gaps']),240)

    def test_invalid_options_unknown_build_and_existing_output_stop_before_live_read(self):
        p=select_profile('ysx','core-lifecycle')
        for options in [dict(samples=True),dict(timeout=math.inf),dict(interval=0),dict(maximum=17)]:
            with self.assertRaises(ValueError):record(p,'metadata',spec(),lambda:self.fail('identity on invalid options'),lambda:None,**options)
        with self.assertRaises(ValueError):live_record(10,dict(p,sha256='0'*64),'metadata',spec(),'Export',ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);request=root/'query.json';request.write_text(json.dumps(spec()),encoding='utf8');out=root/'existing.json';out.write_text('keep')
            import live_actor_query
            args=['live','--game','ysx','--pid','10','--mod','Export','--kind','metadata','--query',str(request),'--output',str(out)]
            with patch('sys.argv',args),patch('sys.platform','win32'),patch('live_actor_query.live_record',side_effect=AssertionError('live read before output refusal')),redirect_stdout(io.StringIO()):
                self.assertEqual(live_actor_query.main(),1)
            self.assertEqual(out.read_text(),'keep')


if __name__=='__main__':unittest.main(argv=[sys.argv[0],*transport_fixture.remaining])
