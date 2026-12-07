"""Saved copied-value predicates: positive, absent, byte/bit and refusal cases."""
import copy
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from actor_export_query import query,load_query,QueryError
from actor_export_summary_tests import artifact,spatial_artifact,METADATA,SPATIAL,RECORDS
from export_scene_actor_metadata import wire_bytes


def spec(where=None,expected=None):
    result=dict(format='fdkss.actor-export-query',version=1,where=where or {})
    if expected is not None:result['expect_count']=expected
    return result


class QueryTests(unittest.TestCase):
    def test_conjunctive_known_class_flags_and_count_preserve_duplicates(self):
        for game in METADATA:
            value=artifact(game);name=value['snapshot']['actors'][0]['class_name']
            r=query(value,spec(dict(class_name=name,flags=dict(mask=3,value=3)),dict(min=2,max=2)),max_records=1)
            self.assertEqual(r['status'],'condition-met');self.assertEqual(r['matched_references'],2)
            self.assertEqual(r['records'][0]['source_ordinal'],2);self.assertEqual(r['omitted_records'],1)
            r['records'][0]['value']['strings'][0]['hex']='00'
            self.assertNotEqual(value['snapshot']['actors'][1]['strings'][0]['hex'],'00')
            self.assertEqual(query(value,spec())['records'],[])
            self.assertEqual(query(value,spec(expected={'max':1}))['status'],'condition-not-met')

    def test_strings_use_whole_bytes_empty_equals_and_optional_hashes(self):
        for game,p in METADATA.items():
            for slot,field in enumerate(p['strings'],1):
                self.assertEqual(query(artifact(game),spec({'stored_string':{'slot':slot,'hex_contains':'7072'}}))['matched_references'],2)
                if field['has_hash']:
                    self.assertEqual(query(artifact(game),spec({'stored_string':{'slot':slot,'hash_equals':9}}))['matched_references'],2)
                else:
                    with self.assertRaises(QueryError):query(artifact(game),spec({'stored_string':{'slot':slot,'hash_equals':9}}))
        value=artifact();r=query(value,spec({'stored_string':{'slot':1,'hex_contains':'7072','hash_equals':9}}))
        self.assertEqual(r['matched_references'],2)
        self.assertEqual(query(value,spec({'stored_string':{'slot':1,'hex_equals':''}}))['matched_references'],1)
        value=artifact();value['snapshot']['actors'][1]['strings'][0]['hex']='aabb';value['snapshot']['actors'][2]['strings'][0]['hex']='aabb'
        size=wire_bytes(value['snapshot']);value['transfer'].update(bytes=size,pages=(size+8191)//8192)
        self.assertEqual(query(value,spec({'stored_string':{'slot':1,'hex_contains':'ab'}}))['matched_references'],0)
        self.assertEqual(query(value,spec({'stored_string':{'slot':1,'hex_contains':'bb'}}))['matched_references'],2)
        for game in RECORDS:
            legacy=artifact(game,kind='records');self.assertEqual(query(legacy,spec({'stored_string':{'slot':1,'hash_equals':9}}))['matched_references'],2)
        game=next(g for g,p in METADATA.items() if any(not s['has_hash'] for s in p['strings']))
        slot=next(i for i,s in enumerate(METADATA[game]['strings'],1) if not s['has_hash'])
        with self.assertRaises(QueryError):query(artifact(game),spec({'stored_string':{'slot':slot,'hash_equals':0}}))

    def test_spatial_ranges_and_bits_distinguish_signed_zero_without_normalization(self):
        for game in SPATIAL:
            self.assertEqual(query(spatial_artifact(game),spec(dict(translation=dict(component=3,min=2.5,max=2.5),rotation_xyzw=dict(component=4,min=2,max=2))))['matched_references'],3)
        value=spatial_artifact()
        for where in [dict(translation=dict(component=3,min=2.5,max=2.5)),dict(rotation_xyzw=dict(component=4,min=2,max=2))]:
            self.assertEqual(query(value,spec(where))['matched_references'],3)
        r=query(value,spec({'translation':{'component':2,'bits_le':'00000080'}}),max_records=1)
        self.assertEqual(r['matched_references'],3);self.assertEqual(math.copysign(1,r['records'][0]['value']['translation'][1]),-1)
        self.assertEqual(query(value,spec({'translation':{'component':2,'bits_le':'00000000'}}))['matched_references'],0)
        self.assertEqual(query(value,spec({'translation':{'component':2,'min':0,'max':0}}))['matched_references'],3)

    def test_available_empty_can_match_zero_while_absence_remains_unavailable(self):
        value=artifact(count=0);r=query(value,spec(expected={'max':0}));self.assertEqual(r['status'],'condition-met');self.assertEqual(r['matched_references'],0)
        value['snapshot']=None;value['transfer'].update(bytes=4,pages=1)
        r=query(value,spec(expected={'max':0}));self.assertEqual(r['status'],'unavailable');self.assertIsNone(r['matched_references']);self.assertFalse(r['condition_met'])

    def test_unsupported_and_unknown_fields_refuse_before_empty_or_absent_match(self):
        for value in [artifact(count=0),spatial_artifact(count=0)]:
            terms=[{'class_name':'UnknownClass'},{'unknown':1}]
            terms.append({'flags':{'mask':1,'value':0}} if value['format'].endswith('spatial-export') else {'translation':{'component':1,'min':0}})
            for where in terms:
                with self.assertRaises(QueryError):query(value,spec(where,{'max':0}))
        for term in [{'slot':0,'hash_equals':1},{'slot':True,'hash_equals':1},{'slot':99,'hex_equals':''},
                     {'slot':1,'hex_contains':''},{'slot':1,'hex_contains':'a'},{'slot':1,'hex_equals':'AA'},
                     {'slot':1,'hex_equals':'00','hex_contains':'00'},{'slot':1,'hash_equals':True}]:
            with self.assertRaises(QueryError):query(artifact(),spec({'stored_string':term}))

    def test_numeric_masks_ranges_bits_and_limits_refuse_bad_conditions(self):
        for flags in [{'mask':1,'value':2},{'mask':-1,'value':0},{'mask':True,'value':0},{'mask':1,'value':2**32}]:
            with self.assertRaises(QueryError):query(artifact(),spec({'flags':flags}))
        for term in [dict(component=True,min=0),dict(component=4,min=0),dict(component=1,min=math.inf),
                     dict(component=1,min=10**1000),dict(component=1,min=True),dict(component=1,min=2,max=1),
                     dict(component=1,bits_le='0000807f'),dict(component=1,bits_le='00000000',min=0)]:
            with self.assertRaises(QueryError):query(spatial_artifact(),spec({'translation':term}))
        for expected in [{},{'min':True},{'max':4097},{'min':2,'max':1}]:
            with self.assertRaises(QueryError):query(artifact(),spec(expected=expected))
        for maximum in [True,-1,33]:
            with self.assertRaises(QueryError):query(artifact(),spec(),max_records=maximum)

    def test_artifact_identity_cleanup_and_wire_refusals_are_preserved(self):
        for mutate in [lambda v:v.update(build_sha256='0'*64),lambda v:v['transfer'].update(cleanup_confirmed=False),
                       lambda v:v['transfer'].update(bytes=4),lambda v:v.pop('identity')]:
            value=artifact();mutate(value)
            with self.assertRaises(ValueError):query(value,spec(expected={'max':0}))

    def test_query_files_preserve_exact_hash_and_refuse_duplicate_nonfinite_oversize(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'query.json';raw=json.dumps(spec()).encode();path.write_bytes(raw)
            value,digest=load_query(path);self.assertEqual(value,spec());self.assertEqual(digest,hashlib.sha256(raw).hexdigest())
            for raw in [b'{"where":{},"where":{}}',b'{"x":NaN}',b' '*8193,b'\xff']:
                path.write_bytes(raw)
                with self.assertRaises(QueryError):load_query(path)

    def test_cli_bounds_rows_records_receipts_and_never_overwrites_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);data=root/'artifact.json';request=root/'query.json';out=root/'result.json'
            data.write_text(json.dumps(artifact()),encoding='utf8');request.write_text(json.dumps(spec(expected={'min':3,'max':3})),encoding='utf8')
            command=[sys.executable,str(ROOT/'tools/actor_export_query.py'),str(data),'--query',str(request),'--output',str(out)]
            r=subprocess.run(command,capture_output=True,text=True);self.assertEqual(r.returncode,0,r.stderr)
            v=json.loads(r.stdout);self.assertEqual(v['status'],'condition-met');self.assertEqual(v['records'],[])
            self.assertEqual(v,json.loads(out.read_text(encoding='utf8')));self.assertEqual(v['artifact_sha256'],hashlib.sha256(data.read_bytes()).hexdigest())
            before=out.read_bytes();r=subprocess.run(command,capture_output=True,text=True);self.assertNotEqual(r.returncode,0);self.assertEqual(out.read_bytes(),before)
            self.assertEqual(json.loads(r.stdout)['status'],'rejected')


if __name__=='__main__':unittest.main()
