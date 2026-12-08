"""Bounded predicates over validated saved owned Actor copies; no game access."""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import struct

from actor_export_summary import ArtifactError,check,load,SCOPE,MAX_ROWS

MAX_QUERY_BYTES=8192


class QueryError(ValueError):pass


def require(condition,message):
    if not condition:raise QueryError(message)


def uint(value,maximum=0xffffffff):return type(value) is int and 0<=value<=maximum


def finite(value):
    if type(value) not in (int,float):return False
    try:return math.isfinite(value)
    except OverflowError:return False


def hex_bytes(value,*,empty=True):
    require(isinstance(value,str) and len(value)<=62 and len(value)%2==0 and
            re.fullmatch('[0-9a-f]*',value) is not None and (empty or bool(value)),
            'Stored string predicate requires bounded lowercase whole-byte hex')
    return bytes.fromhex(value)


def load_query(path):
    with Path(path).open('rb') as stream:raw=stream.read(MAX_QUERY_BYTES+1)
    return parse_query(raw)


def parse_query(raw):
    require(len(raw)<=MAX_QUERY_BYTES,'Query exceeds 8 KiB')
    def object_pairs(pairs):
        value={}
        for k,v in pairs:
            require(k not in value,'Duplicate query object key');value[k]=v
        return value
    try:
        value=json.loads(raw.decode('utf8'),object_pairs_hook=object_pairs,
            parse_constant=lambda _:(_ for _ in ()).throw(QueryError('Nonfinite query number')))
    except (ValueError,UnicodeError,RecursionError) as error:raise QueryError('Invalid bounded UTF-8 JSON query') from error
    return value,hashlib.sha256(raw).hexdigest()


def compile_predicate(spec,kind,game,*,scenes=()):
    require(isinstance(spec,dict) and {'format','version','where'}<=set(spec)<= {'format','version','where','expect_count'},'Invalid query envelope')
    require(spec['format']=='fdkss.actor-export-query' and type(spec['version']) is int and spec['version']==1,'Unknown query format/version')
    allowed = {'class_name','stored_string','scene_path'} if kind == 'slots' else {'class_name','flags','stored_string','translation','rotation_xyzw'}
    where=spec['where'];require(isinstance(where,dict) and set(where)<=allowed,'Unknown query predicate for this export')
    predicates=[]
    if 'class_name' in where:
        name=where['class_name']
        if kind == 'slots':
            from export_scene_actor_slots import valid_class
            require(valid_class(name), 'Expected a bounded printable locator class')
        else:
            from scene_inventory import PROFILES
            require(isinstance(name,str) and name in PROFILES[game]['actor_classes'].values(),'Class predicate is outside this pinned inventory')
        predicates.append(lambda row:row['class_name']==name)
    if 'scene_path' in where:
        from export_scene_actor_slots import validate_path
        try:
            path = validate_path(where['scene_path'])
        except ValueError as error:
            raise QueryError(str(error)) from error
        index = next((i for i, scene in enumerate(scenes, 1) if scene['path'] == path), 0)
        predicates.append(lambda row:row['scene_index']==index)
    if 'flags' in where:
        require(kind!='spatial','Flag predicate is unsupported by spatial exports')
        flags=where['flags'];require(isinstance(flags,dict) and set(flags)=={'mask','value'},'Invalid flag mask predicate')
        mask=flags['mask'];value=flags['value'];require(uint(mask) and uint(value) and value&~mask==0,'Flag predicate requires uint32 value contained by mask')
        predicates.append(lambda row:(row['update_flags']&mask)==value)
    if 'stored_string' in where:
        require(kind!='spatial','Stored string predicate is unsupported by spatial exports')
        term=where['stored_string'];require(isinstance(term,dict) and 'slot' in term and set(term)<={'slot','hex_equals','hex_contains','hash_equals'} and len(term)>1,'Invalid stored string predicate')
        require(not {'hex_equals','hex_contains'}<=set(term),'Choose one stored-byte comparison')
        if kind=='metadata':
            from scene_actor_metadata import PROFILES
            hashes=[s['has_hash'] for s in PROFILES[game]['strings']]
        else:hashes=[kind!='slots']
        slot=term['slot'];require(type(slot) is int and 1<=slot<=len(hashes),'String slot is outside this field profile')
        if 'hash_equals' in term:require(hashes[slot-1] and uint(term['hash_equals']),'Hash predicate is unavailable or outside uint32')
        needle=hex_bytes(term['hex_equals']) if 'hex_equals' in term else hex_bytes(term['hex_contains'],empty=False) if 'hex_contains' in term else None
        def string_matches(row):
            field=row['strings'][slot-1] if kind=='metadata' else dict(hex=row['name_hex'],hash=row.get('name_hash'))
            raw=bytes.fromhex(field['hex'])
            return (('hex_equals' not in term or raw==needle) and ('hex_contains' not in term or needle in raw) and
                    ('hash_equals' not in term or field['hash']==term['hash_equals']))
        predicates.append(string_matches)
    for field,count in [('translation',3),('rotation_xyzw',4)]:
        if field not in where:continue
        require(kind=='spatial','Spatial component predicate is unsupported by this export')
        term=where[field];require(isinstance(term,dict) and 'component' in term and set(term)<={'component','min','max','bits_le'} and len(term)>1,'Invalid component predicate')
        component=term['component'];require(type(component) is int and 1<=component<=count,'Component is outside stored vector bounds')
        bits=None
        if 'bits_le' in term:
            require(set(term)=={'component','bits_le'} and isinstance(term['bits_le'],str) and re.fullmatch('[0-9a-f]{8}',term['bits_le']) is not None,'Exact component bits require eight lowercase hex digits without range bounds')
            bits=bytes.fromhex(term['bits_le']);require(math.isfinite(struct.unpack('<f',bits)[0]),'Nonfinite component bit predicate')
        else:
            require(all(finite(term[k]) for k in ('min','max') if k in term),'Component range must contain finite numbers')
            require(not {'min','max'}<=set(term) or term['min']<=term['max'],'Component range is reversed')
        def component_matches(row,field=field,component=component,term=term,bits=bits):
            value=row[field][component-1]
            return struct.pack('<f',value)==bits if bits is not None else (('min' not in term or value>=term['min']) and ('max' not in term or value<=term['max']))
        predicates.append(component_matches)
    expected=spec.get('expect_count')
    if 'expect_count' in spec:
        if kind == 'slots':
            from export_scene_actor_slots import MAX_TOTAL_SLOTS
            max_count = MAX_TOTAL_SLOTS
        else:
            max_count = 4096
        require(isinstance(expected,dict) and bool(expected) and set(expected)<={'min','max'} and all(uint(v,max_count) for v in expected.values()),'Expected count requires bounded integer min/max')
        require(not {'min','max'}<=set(expected) or expected['min']<=expected['max'],'Expected count range is reversed')
    return lambda row:all(predicate(row) for predicate in predicates),expected


def select_rows(snapshot,predicate,*,max_records=0,record_limit=MAX_ROWS):
    """Project an already validated owned snapshot; preserve copy-local order."""
    require(type(max_records) is int and 0<=max_records<=record_limit,'Requested rows exceed the query bound')
    if snapshot is None:return dict(available=False,stored_references=None,scene_count=None,matched_references=None,records=[],omitted_records=None)
    records=[];matches=0
    for index,row in enumerate(snapshot['actors'],1):
        if not predicate(row):continue
        matches+=1
        if len(records)<max_records:records.append(dict(source_ordinal=index,value=copy.deepcopy(row)))
    return dict(available=True,stored_references=snapshot['actor_count'],scene_count=snapshot['scene_count'],
        matched_references=matches,records=records,omitted_records=matches-len(records))


def count_matches(projection,expected):
    if not projection['available']:return False
    if expected is None:return True
    matches=projection['matched_references']
    return ('min' not in expected or matches>=expected['min']) and ('max' not in expected or matches<=expected['max'])


def query(value,spec,*,max_records=0,all_records=False):
    require(type(max_records) is int and 0<=max_records<=MAX_ROWS,'max-records must be 0..32')
    kind,snapshot=check(value)
    require(type(all_records) is bool and (not all_records or (kind=='slots' and max_records==0)),
            'All-record output requires a direct-slot export')
    scenes = snapshot['scenes'] if kind == 'slots' and snapshot is not None else ()
    predicate,expected=compile_predicate(spec,kind,value['game'],scenes=scenes)
    if all_records:
        from export_scene_actor_slots import MAX_TOTAL_SLOTS
        projection=select_rows(snapshot,predicate,max_records=MAX_TOTAL_SLOTS,record_limit=MAX_TOTAL_SLOTS)
    else:
        projection=select_rows(snapshot,predicate,max_records=max_records)
    result=dict(format='fdkss.actor-export-query-result',version=1,scope=SCOPE,
        game=value['game'],build_sha256=value['build_sha256'],export_kind=kind,criteria=copy.deepcopy(spec),
        available=snapshot is not None,stored_references=None,matched_references=None,records=[],omitted_records=None,condition_met=None)
    if kind == 'slots':
        result['scenes'] = copy.deepcopy(scenes) if snapshot is not None else None
        if value['version'] >= 2:
            result['scene_identity'] = copy.deepcopy(value['scene_identity'])
        if value['version'] == 3:
            result['scene_load_sequence'] = value['scene_load_sequence']
    if not projection['available']:
        result.update(status='unavailable',condition_met=False if expected is not None else None);return result
    matches=projection['matched_references'];result['records']=projection['records']
    met=None if expected is None else count_matches(projection,expected)
    result.update(status='queried' if met is None else 'condition-met' if met else 'condition-not-met',condition_met=met,
        stored_references=snapshot['actor_count'],matched_references=matches,omitted_records=matches-len(result['records']))
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact',type=Path)
    parser.add_argument('--query',required=True,type=Path,help='Bounded version-1 query specification')
    records=parser.add_mutually_exclusive_group()
    records.add_argument('--max-records',type=int,default=0,help='0..32 copied rows; default prints counts without raw fields')
    records.add_argument('--all-records',action='store_true',help='write every matching direct-slot locator to --output')
    parser.add_argument('--output',type=Path,help='Optional new private receipt; never overwritten')
    args=parser.parse_args()
    if args.all_records and args.output is None:
        parser.error('--all-records requires a new private --output file')
    try:
        value,digest=load(args.artifact);spec,spec_digest=load_query(args.query)
        result=query(value,spec,max_records=args.max_records,all_records=args.all_records);result.update(artifact_sha256=digest,query_sha256=spec_digest)
        if args.output is not None:
            from export_scene_actors import write_artifact
            if args.output.exists():
                raise ValueError('Output exists')
            write_artifact(args.output,result)
    except (OSError,ValueError,TypeError,KeyError,UnicodeError) as error:
        result=dict(format='fdkss.actor-export-query-result',version=1,status='rejected',scope=SCOPE,
            reason=str(error) if isinstance(error,(QueryError,ArtifactError)) else 'Cannot read valid bounded artifact/query')
        print(json.dumps(result));return 1
    if args.all_records:
        print(json.dumps(dict(status=result['status'],matched_references=result['matched_references'],output=str(args.output))))
    else:
        print(json.dumps(result,indent=2,allow_nan=False))
    return 0 if result['status'] in ('queried','condition-met') else 1


if __name__=='__main__':raise SystemExit(main())
