"""Compare owned Actor details against independent reads on a protected field."""
import hashlib
import json
from pathlib import PureWindowsPath
import re
import struct
import time

from application_state import ObservationTransition
from export_scene_actor_details import FORMAT as EXPORT_FORMAT, SCOPE as EXPORT_SCOPE, capture as export, wire_bytes
from isolated_copy_search import (MOD, PROBE_CODE, candidate_module, checked_binary, command,
    prepare_native_stage, wait_for_owner_updates, write_json)
from live_actor_query_report import digest as valid_digest, fields, load, require, uint
import isolated_scene_field as field
from passive_game_report import equal, regular
from run_sky2_integration import digest
import scene_actor_details
import scene_inventory
from scene_loads import LOADERS, verify_original_loader
from owned_copy_transfer import MAX_BYTES, PAGE_BYTES
import verify_framework_restoration as framework


FORMAT = 'fdkss.isolated-actor-details'
SNAPSHOT_BYTES = 5 * 1024 * 1024
ATTEMPTS = 4
READINESS_ATTEMPTS = 40
READINESS_INTERVAL = .25
COPIES = ('before','lua','after')
TERRAIN_CLASS = '.?AVTerrainActor@field@ysX@@'
ED9_TERRAIN = '.?AVTerrainActor@fieldmap@ed9@@'
FILTERED_FIELDS = {
    'daybreak1': (1970,2),
    'daybreak2': (2730,1),
    'horizon': (3721,2),
}
STORED_NAMES = {
    'stored-name-first': (1,b'FieldTerrain'.hex()),
    'stored-name-blank': (2,''),
    'stored-name-missing': (1,b'fieldTerrain'.hex()),
}
CLASS_SELECTION = dict.fromkeys(('ysx','ysxpn'),TERRAIN_CLASS) | dict.fromkeys(FILTERED_FIELDS,ED9_TERRAIN)
EMPTY_CONTROL = 'FDKss absent Actor class'
PROUD_TERRAIN_ANCESTRY = (TERRAIN_CLASS,'.?AVCBaseActor@ysX@@','.?AVBasicActor@fdk@@','.?AVActor@fdk@@')
# Original Proud class descriptors independently establish these CBaseActor families.
PROUD_BASE_ACTOR = PROUD_TERRAIN_ANCESTRY[1]
PROUD_BASE_FAMILY = frozenset(f'.?AV{name}@ysX@@' for name in (
    'CBaseActor','CBaseCameraActor','CBasicChr','CCameraActor','CDamageColliderActor','CEnemyActor',
    'CEventActor','CFollowCameraActor','CLocatorActor','CManaRailActor','CMountActor','CPathActor',
    'CPlayerActor','CSimpleCameraActor','CSpawnActor','CTideActor')) | frozenset((
    '.?AVMapObjectActor@field@ysX@@','.?AVPlantActor@field@ysX@@',TERRAIN_CLASS))
PROUD_TERRAIN_NAME = b'mp_s0001'.hex()
PROUD_MISSING_NAME = 'fdkss_absent_mesh'
ED9_NAME_COUNT_CASES = ((1,'FieldTerrain'),(1,'fieldTerrain'),(2,''))
NAME_COUNT_CASES = {
    'ysxpn': ((1,bytes.fromhex(PROUD_TERRAIN_NAME).decode('ascii')),(1,PROUD_MISSING_NAME)),
    'daybreak2': ED9_NAME_COUNT_CASES,
    'horizon': ED9_NAME_COUNT_CASES,
}
DERIVED_CASES = {'derived-classes': (None,None), 'derived-terrain-name': (1,PROUD_TERRAIN_NAME)}
OBSERVER_POLLS = 16
OBSERVER_STATE = 'return probe_updates,#class_events[1],#class_events[2],class_events[1][1],class_events[2][1]'


def check_restoration(row, profile, identity, verified, *, require_owner=True):
    fields(row, 'frame loader')
    original = row['frame']
    loader = row['loader']
    expected = framework.PROFILES[profile['executable']]
    body = original['original_hex']
    require(isinstance(body,str) and body.isascii() and len(body)==2*expected['body_bytes'] and
            hashlib.sha256(bytes.fromhex(body)).hexdigest()==expected['body_hash'], 'Archived original Framework frame differs')
    require(type(original.get('schema_version')) is int and original['schema_version']==1 and
            original.get('scope')=='framework-frame-original-only' and original['verified'] is verified and
            original['complete_original_matches'] is True and original['sha256']==profile['sha256'] and
            original['frame_rva']==expected['frame'] and original['body_bytes']==expected['body_bytes'] and
            original['original_sha256']==expected['body_hash'] and
            all(type(original[key]) is int and original[key]==identity[key] for key in ('pid','creation_filetime','image_base')) and
            PureWindowsPath(original['path'])==PureWindowsPath(identity['path']), 'Archived Framework frame identity differs')
    if not verified:
        require(original['fdkss_modules']==[], 'Original Framework baseline already has FDKss loaded')
        if require_owner:
            require(uint(original['framework'],(1<<64)-1) and uint(original['main_thread']) and
                    original['framework_table']==identity['image_base']+expected['table'], 'Original Framework owner is not ready')
    sha,rva,length,checksum = LOADERS[profile['executable']]
    require(sha==profile['sha256'] and loader['verified'] is True and type(loader['pid']) is int and loader['pid']==identity['pid'] and
            loader['entry_rva']==hex(rva) and loader['bytes']==length and loader['sha256']==checksum,
            'Archived original Scene loader differs')


def probe(job, profile, identity, contract, output, inputs, guard, *, with_class_observer=False,
          with_character_health=False,with_character_pose=False):
    from console import execute
    from game_live_backend import ProfileProcess
    from run_isolated_game_test import field_matches
    from runtime_status import opened_process_identity

    dll,injector,lua = prepare_native_stage(output, inputs)
    stage_sha = digest(dll)
    identity_file = output/'native-baseline-identity.json'
    frame_baseline = output/'frame-original.json'
    write_json(identity_file,identity)
    game = profile['id']
    scene_key = field.FIELDS[game][1]
    compared_class = CLASS_SELECTION[game]
    class_filter = compared_class if game in FILTERED_FIELDS else None
    version = 2 if class_filter is not None else 1
    result = dict(format=FORMAT,version=version,status='running',game=profile['id'],identity=identity,
                  stage=stage_sha,injector=digest(injector),probe_sha256=digest(lua),
                  compared_class=compared_class,attempts=[],updates=[],**{scene_key:contract[scene_key]})

    def loaded_stage():
        return candidate_module(job.pid,profile,identity,dll,stage_sha)

    def originals(*,verify):
        if not verify:
            guard()
        loaded_stage()
        frame = framework.capture(identity_file,frame_baseline,verify=verify)
        loader = verify_original_loader(job.pid,profile)
        loaded_stage()
        if not verify:
            guard()
        record = dict(frame=frame,loader=loader)
        check_restoration(record,profile,identity,verify)
        return record

    def query(code):
        guard()
        require(loaded_stage()==result['stage_module'], 'Native candidate changed during Actor export')
        value = execute(job.pid,MOD,code,1000)
        guard()
        return value

    def independent():
        guard()
        with ProfileProcess(job.pid,profile) as process:
            current = opened_process_identity(process,profile)
            require(equal(current,dict(identity,modules=[result['stage_module']])), 'Independent Actor process changed')
            before = field.capture_from(process,profile)
            value = scene_actor_details.capture_from(process,profile,class_name=class_filter)
            after = field.capture_from(process,profile)
            if before!=after:
                raise ObservationTransition('Protected field changed during independent Actor copy')
            require(value is not None and field_matches(after,contract), 'Independent Actor copy lost the known field')
        guard()
        return value

    def wait_for_class():
        result['class_readiness'] = []
        with ProfileProcess(job.pid,profile) as process:
            require(equal(opened_process_identity(process,profile),identity), 'Actor readiness process changed')
            for attempt in range(READINESS_ATTEMPTS):
                guard()
                try:
                    before = field.capture_from(process,profile)
                    snapshot = scene_inventory.capture_from(process,profile) if field_matches(before,contract) else None
                    after = field.capture_from(process,profile)
                    if before!=after:
                        raise ObservationTransition('Field changed around Actor readiness')
                except ObservationTransition as error:
                    result['class_readiness'].append(dict(gap=str(error)))
                else:
                    result['class_readiness'].append(dict(inventory=snapshot))
                    if ready_inventory(snapshot,game):
                        require(equal(opened_process_identity(process,profile),identity), 'Actor readiness process changed')
                        return
                if attempt+1<READINESS_ATTEMPTS:
                    time.sleep(READINESS_INTERVAL)
        raise ValueError('Known scene did not reach the recorded Actor inventory within the readiness window')

    attached = False
    try:
        if class_filter is not None:
            wait_for_class()
        result['originals'] = originals(verify=False)
        require(loaded_stage() is None,'An FDKss module is already loaded before the Actor check')
        attached = True
        command([injector,job.pid,dll],'attach',8,output)
        result['stage_module'] = loaded_stage()
        require(result['stage_module'] is not None, 'Candidate did not load for Actor check')
        wait_for_owner_updates(job.pid,guard,result['updates'])
        derived = (game=='ysxpn' and with_class_observer and query(
            f"local ok,r=pcall(fdk.scene_actor_details_snapshot,{json.dumps(EMPTY_CONTROL)},true);"
            "return ok and type(r)=='table' and r.actor_count==0")=='true')
        for _ in range(ATTEMPTS):
            try:
                first = independent()
                copied = export(query,profile,timeout=8,class_name=class_filter)
                selections = {key:export(query,profile,timeout=4,class_name=class_filter,slot=slot,stored_name=name)
                              for key,(slot,name) in STORED_NAMES.items()} if version==2 else {}
                inherited = {key:export(query,profile,timeout=4,class_name=PROUD_BASE_ACTOR,slot=slot,stored_name=name,
                                       include_derived=True) for key,(slot,name) in DERIVED_CASES.items()} if derived else {}
                last = independent()
                compared,_ = compare_copies(first,copied,last,profile)
                if version==2:
                    compare_name_queries(first,last,selections,profile)
                if derived:
                    compare_derived_queries(first,last,inherited,profile)
            except ObservationTransition as error:
                result['attempts'].append(str(error))
                continue
            result['attempts'].append('matched')
            break
        else:
            raise ValueError('Actor details never stabilized within the bounded comparison')
        if class_filter is not None:
            empty = export(query,profile,timeout=4,class_name=EMPTY_CONTROL)
            validate_export(empty,profile,EMPTY_CONTROL)
            require(empty['snapshot'] is not None and empty['snapshot']['actor_count']==0,
                    'Missing Actor class did not return an empty filter result in the loaded Scene')
            empty_path = output/'empty-class.json'
            write_json(empty_path,empty)
            result['empty_class_sha256'] = digest(empty_path)
        if with_class_observer:
            samples = result['class_observer'] = {}
            observe_class(query,compared_class,compared['actor_count'],compared['scene_count'],contract,scene_key,samples)
            if game=='ysxpn' and query("return fdk.binding_kind('engine.scene_actor_class_ancestry')")=='typed':
                base_count, scene_count = proud_ancestry_counts(first,last)
                checks = result['ancestry_observer'] = {}
                terrain, absent = map(json.dumps,(TERRAIN_CLASS,EMPTY_CONTROL))
                response = query(f"return table.concat(fdk.scene_actor_class_ancestry({terrain}),'|'),"
                                 f"fdk.scene_actor_class_ancestry({absent})").split('\t')
                require(len(response)==2,'Actor ancestry response arity differs')
                checks.update(names=response[0].split('|'),unlisted=response[1],observation={})
                observe_class(query,PROUD_TERRAIN_ANCESTRY[-1],base_count,scene_count,contract,scene_key,
                              checks['observation'],include_derived=True)
                check_proud_ancestry(checks,first,last,contract,scene_key)
            if game in NAME_COUNT_CASES and query("return fdk.binding_kind('engine.scene_actor_name_count')")=='typed':
                observation = result['name_observer'] = {}
                observe_name_counts(query,game,observation)
                last = independent()
                compare_copies(first,copied,last,profile)
                if version==2:
                    compare_name_queries(first,last,selections,profile)
                if derived:
                    compare_derived_queries(first,last,inherited,profile)
                check_name_counts(observation,game,first,last,contract,scene_key)
                if query("return type(fdk.observe_scene_actor_transform)")=='function':
                    watch = result['transform_observer'] = {}
                    observe_named_transforms(query,game,watch)
                    last = independent()
                    check_named_transforms(watch,game,first,last,contract,scene_key)
        if with_character_pose:
            from isolated_character_pose import capture as capture_pose

            pose = result['character_pose'] = {}
            capture_pose(query,job.pid,profile,dict(identity,modules=[result['stage_module']]),contract,guard,pose)
        if with_character_health:
            from isolated_character_health import capture

            health = result['character_health'] = {}
            capture(query,job.pid,profile,dict(identity,modules=[result['stage_module']]),contract,guard,health)
        if version==2:
            hashes = result['stored_name_copies'] = {}
            for label,value in selections.items():
                path = output/(label+'.json')
                write_json(path,value)
                hashes[label] = digest(path)
        if derived:
            hashes = result['derived_copies'] = {}
            for label,value in inherited.items():
                path = output/(label+'.json')
                write_json(path,value)
                hashes[label] = digest(path)
        hashes = {}
        for label,value in zip(COPIES,(first,copied,last),strict=True):
            path = output/(label+'.json')
            write_json(path,value)
            hashes[label] = digest(path)
        result['copies'] = hashes
        result['status'] = 'observed'
    except (OSError, RuntimeError, ValueError, KeyboardInterrupt) as error:
        result.update(status='failed',error=str(error)[:512])
        raise
    finally:
        try:
            if attached:
                if loaded_stage() is not None:
                    command([injector,job.pid,dll,'--detach'],'detach',8,output)
                until = time.monotonic()+3
                while True:
                    try:
                        result['restoration'] = originals(verify=True)
                        break
                    except (OSError,RuntimeError,ValueError):
                        if time.monotonic()>=until:
                            raise
                    time.sleep(.08)
                if result['status']=='observed':
                    result['status']='passed'
        except (OSError,RuntimeError,ValueError) as error:
            result.update(status='failed',detach_error=str(error)[:512])
            raise
        finally:
            write_json(output/'actor-details.json',result)


def select_class(snapshot,class_name):
    if snapshot is None:
        return None
    rows = [row for row in snapshot['actors'] if row['class_name']==class_name]
    return dict(snapshot,actor_count=len(rows),actors=rows)


def ready_inventory(inventory,game):
    minimum, count = FILTERED_FIELDS[game]
    return (inventory is not None and inventory['actor_count']>=minimum and
            any(row['class_name']==CLASS_SELECTION[game] and row['count']==count for row in inventory['classes']))


def observe_class(query,class_name,actor_count,scene_count,contract,scene_key,receipt,*,include_derived=False):
    first = json.dumps(class_name)
    absent = json.dumps(EMPTY_CONTROL)
    derived = ',true' if include_derived else ''
    sample_observers(query,receipt,f'''
        class_events={{{{}},{{}}}}
        local function observe(index,name)
            return fdk.observe_scene_actor_class(name,.06,function(current,previous,initial)
                local row=class_events[index]
                row[#row+1]=table.concat({{current.class_name,current.count,current.scene_count,
                    current.scene_kind,current.scene_value,tostring(current.atomic),tostring(previous==nil),tostring(initial)}},'|')
                current.count=-99
                current.scene_value='callback changed its copy'
            end{derived})
        end
        class_active=observe(1,{first})
        class_empty=observe(2,{absent})
        return probe_updates
    ''')
    check_class_observer(receipt,class_name,actor_count,scene_count,contract,scene_key)


def observe_name_counts(query,game,receipt):
    case_a, case_b, *extra = NAME_COUNT_CASES[game]
    name, absent, wanted_class = map(json.dumps,(case_a[1],case_b[1],CLASS_SELECTION[game]))
    more = ''
    trailing = ''
    if extra:
        slot, stored = extra[0]
        wanted_name = json.dumps(stored)
        more = f'''
            local extra=fdk.scene_actor_name_count({slot},{wanted_name},{wanted_class})
            assert(extra.slot=={slot} and extra.class_name=={wanted_class} and extra.stored_name=={wanted_name})
        '''
        trailing = ',extra.count,extra.scene_count,extra.atomic'
    receipt['direct'] = query(f'''
        local found=fdk.scene_actor_name_count({case_a[0]},{name},{wanted_class})
        local empty=fdk.scene_actor_name_count({case_b[0]},{absent},{wanted_class})
        assert(found.slot=={case_a[0]} and found.class_name=={wanted_class} and found.stored_name=={name})
        {more}
        return found.count,empty.count,found.scene_count,empty.scene_count,found.atomic,empty.atomic{trailing}
    ''').split('\t')
    info = receipt['observation'] = {}
    sample_observers(query,info,f'''
        class_events={{{{}},{{}}}}
        local function observe(index,slot,name)
            return fdk.observe_scene_actor_name_count(slot,name,.06,function(current,previous,initial)
                assert(current.slot==slot and current.class_name=={wanted_class})
                local row=class_events[index]
                row[#row+1]=table.concat({{current.stored_name,current.count,current.scene_count,
                    current.scene_kind,current.scene_value,tostring(current.atomic),tostring(previous==nil),tostring(initial)}},'|')
                current.count=-99
            end,{wanted_class})
        end
        class_active=observe(1,{case_a[0]},{name})
        class_empty=observe(2,{case_b[0]},{absent})
        return probe_updates
    ''')


def observe_named_transforms(query,game,receipt):
    left,right,*_ = NAME_COUNT_CASES[game]
    name,absent,wanted_class = map(json.dumps,(left[1],right[1],CLASS_SELECTION[game]))
    signature = f'''
        local function signature(r,slot,name)
            assert(r.slot==slot and r.stored_name==name and r.class_name=={wanted_class})
            local pose='none'
            if r.state=='unique' then
                assert(r.actor_class=={wanted_class})
                local p,q=r.translation,r.rotation_xyzw
                pose=(string.pack('<ddddddd',p[1],p[2],p[3],q[1],q[2],q[3],q[4])
                    :gsub('.',function(ch) return string.format('%02x',ch:byte()) end))
            else
                assert(r.actor_class==nil and r.translation==nil and r.rotation_xyzw==nil)
            end
            return table.concat({{name,r.state,r.count,r.scene_count,pose,tostring(r.atomic)}},'|')
        end
    '''
    receipt['encoding'] = 'widened-f64-le'
    receipt['direct'] = query(signature+f'''
        return signature(fdk.scene_actor_transform_snapshot({left[0]},{name},{wanted_class}),{left[0]},{name}),
               signature(fdk.scene_actor_transform_snapshot({right[0]},{absent},{wanted_class}),{right[0]},{absent})
    ''').split('\t')
    observation = receipt['observation'] = {}
    sample_observers(query,observation,signature+f'''
        class_events={{{{}},{{}}}}
        local function observe(index,slot,name)
            return fdk.observe_scene_actor_transform(slot,name,.06,function(current,previous,initial)
                local row=class_events[index]
                row[#row+1]=table.concat({{signature(current,slot,name),current.scene_kind,current.scene_value,
                    tostring(previous==nil),tostring(initial)}},'|')
                if current.translation then current.translation[1]=77 end
            end,{wanted_class})
        end
        class_active=observe(1,{left[0]},{name})
        class_empty=observe(2,{right[0]},{absent})
        return probe_updates
    ''')


def sample_observers(query,receipt,install):
    receipt['started'] = int(query(install))
    def collect(key, start, updates):
        rows = receipt[key] = []
        for _ in range(OBSERVER_POLLS):
            number,present,empty,found,absent_value = query(OBSERVER_STATE).split('\t')
            row = [int(number),int(present),int(empty),found,absent_value]
            rows.append(row)
            if row[0]-start>=updates:
                return
            time.sleep(.06)
        raise TimeoutError('Actor class observation owner updates did not advance')

    collect('before_cancel',receipt['started'],8)
    flag_a,flag_b,repeated,count = query('return fdk.cancel_timer(class_active),fdk.cancel_timer(class_empty),'
                                         'fdk.cancel_timer(class_active),probe_updates').split('\t')
    receipt['cancelled'] = [flag_a,flag_b,repeated,int(count)]
    collect('after_cancel',receipt['cancelled'][3],6)


def check_class_observer(receipt,class_name,actor_count,scene_count,contract,scene_key,*,absent_label=EMPTY_CONTROL):
    game_kind = 'path' if scene_key=='scene_path' else 'name'

    def signature(name,count):
        return '|'.join((name,str(count),str(scene_count),game_kind,contract[scene_key],'false','true','true'))

    check_stable_observers(receipt,signature(class_name,actor_count),signature(absent_label,0))
    return dict(present_count=actor_count,empty_count=0,callbacks_before_cancel=2,callbacks_after_cancel=0)


def check_stable_observers(receipt,present_signature,empty_signature):
    fields(receipt,'started before_cancel cancelled after_cancel')
    expected = [1,1,present_signature,empty_signature]

    def check_rows(rows,start,minimum):
        require(type(start) is int and start>=0 and isinstance(rows,list) and 1<=len(rows)<=OBSERVER_POLLS,
                'Actor observer sample bounds differ')
        previous = start
        for row in rows:
            require(isinstance(row,list) and len(row)==5 and all(type(n) is int for n in row[:3]) and
                    row[0]>=previous and row[1] in (0,1) and row[2] in (0,1) and
                    row[3]==(expected[2] if row[1]==1 else 'nil') and row[4]==(expected[3] if row[2]==1 else 'nil'),
                    'Actor observer samples differ')
            previous = row[0]
        require(rows[-1][1:]==expected and previous-start>=minimum, 'Actor observer did not prove stable callbacks')
        return previous

    last = check_rows(receipt['before_cancel'],receipt['started'],8)
    cancel = receipt['cancelled']
    require(isinstance(cancel,list) and len(cancel)==4 and cancel[:3]==['true','true','false'] and
            type(cancel[3]) is int and cancel[3]>=last, 'Actor observer cancellation differs')
    require(all(row[1:]==expected for row in receipt['after_cancel']), 'Actor class callback changed after cancellation')
    check_rows(receipt['after_cancel'],cancel[3],6)


def proud_ancestry_counts(before,after):
    count, scenes = before['actor_count'],before['scene_count']
    require(count>1 and after['actor_count']==count and after['scene_count']==scenes and
            any(row['class_name']!=PROUD_TERRAIN_ANCESTRY[-1] for row in before['actors']),
            'Proud Actor ancestry input lacked a stable derived population')
    return count,scenes


def check_proud_ancestry(receipt,before,after,contract,scene_key):
    fields(receipt,'names unlisted observation')
    require(receipt['names']==list(PROUD_TERRAIN_ANCESTRY) and receipt['unlisted']=='nil',
            'Proud Terrain ancestry or unknown class result differs')
    count,scenes = proud_ancestry_counts(before,after)
    matches = check_class_observer(receipt['observation'],PROUD_TERRAIN_ANCESTRY[-1],count,scenes,contract,scene_key)
    return dict(terrain=receipt['names'],derived_count=matches['present_count'],empty_count=matches['empty_count'],
                callbacks=matches['callbacks_before_cancel'])


def check_name_counts(receipt,game,before,after,contract,scene_key):
    fields(receipt,'direct observation')
    scenes = before['scene_count']
    cases = NAME_COUNT_CASES[game]
    present = FILTERED_FIELDS[game][1] if game in FILTERED_FIELDS else 1
    expected_counts = [present,0,present] if len(cases)==3 else [present,0]
    for snapshot in (before,after):
        require(snapshot['scene_count']==scenes,'Actor name counter Scene count changed')
        selected = [row['strings'] for row in snapshot['actors'] if row['class_name']==CLASS_SELECTION[game]]
        counts = [sum(row[slot-1]['hex']==name.encode('ascii').hex() for row in selected) for slot,name in cases]
        require(counts==expected_counts,'Independent Actor stored names differ from the count fixture')
    direct = [str(present),'0',str(scenes),str(scenes),'false','false']
    if len(cases)==3:
        direct.extend((str(present),str(scenes),'false'))
    require(receipt['direct']==direct,'Lua Actor name counts differ')
    result = check_class_observer(receipt['observation'],cases[0][1],present,scenes,contract,scene_key,absent_label=cases[1][1])
    if len(cases)==3:
        result['second_slot_empty_name_count'] = present
    return result


def check_named_transforms(receipt,game,before,after,contract,scene_key):
    widened = 'encoding' in receipt
    fields(receipt,'direct observation' + (' encoding' if widened else ''))
    require(not widened or receipt['encoding']=='widened-f64-le','Unexpected named transform component encoding')
    matches = FILTERED_FIELDS[game][1] if game in FILTERED_FIELDS else 1
    cases = NAME_COUNT_CASES[game][:2]

    def signatures(snapshot):
        scenes = snapshot['scene_count']
        result = []
        for (slot,name),count in zip(cases,(matches,0),strict=True):
            encoded = name.encode('ascii').hex()
            selected = [row for row in snapshot['actors'] if row['class_name']==CLASS_SELECTION[game] and
                        row['strings'][slot-1]['hex']==encoded]
            require(len(selected)==count,'Independent transform selection differs')
            state,pose = ('missing' if count==0 else 'ambiguous'),'none'
            if count==1:
                row = selected[0]
                state = 'unique'
                pose = struct.pack('<7d' if widened else '<7f',*row['translation'],*row['rotation_xyzw']).hex()
            result.append('|'.join((name,state,str(count),str(scenes),pose,'false')))
        return result

    expected = signatures(before)
    require(expected==signatures(after)==receipt['direct'],'Protected named transform or float32 bits differ')
    kind = 'path' if scene_key=='scene_path' else 'name'
    present,empty = [f'{value}|{kind}|{contract[scene_key]}|true|true' for value in expected]
    check_stable_observers(receipt['observation'],present,empty)
    return dict(count=matches,state='unique' if matches==1 else 'ambiguous',missing_count=0,
                callbacks_before_cancel=2,callbacks_after_cancel=0)


def validate_export(exported,profile,class_filter,*,slot=None,stored_name=None,include_derived=False):
    fields(exported,'format version game build_sha256 snapshot transfer scope' +
           (' class_name' if class_filter is not None else '') + (' slot stored_name' if slot is not None else '') +
           (' include_derived' if include_derived else ''))
    require(exported['format']==EXPORT_FORMAT and exported['scope']==EXPORT_SCOPE and
            type(exported['version']) is int and exported['version']==1 and
            (exported['game'],exported['build_sha256'])==(profile['id'],profile['sha256']) and
            exported.get('class_name')==class_filter, 'Actor export identity differs')
    require(not include_derived or exported['include_derived'] is True,'Actor derived export selection differs')
    if slot is not None:
        require(type(exported['slot']) is int and exported['slot']==slot and exported['stored_name']==stored_name,
                'Actor export stored selection differs')
    transfer = exported['transfer']
    fields(transfer,'key bytes pages cleanup_confirmed cleanup_state')
    require(transfer['cleanup_confirmed'] is True and transfer['cleanup_state']=='deleted' and
            isinstance(transfer['key'],str) and re.fullmatch(r'__fdkss_owned_[0-9a-f]{32}',transfer['key']) is not None and
            type(transfer['bytes']) is int and 4<=transfer['bytes']<=MAX_BYTES and
            type(transfer['pages']) is int and transfer['pages']==(transfer['bytes']+PAGE_BYTES-1)//PAGE_BYTES,
            'Actor export transfer did not clean up')
    full = scene_actor_details.validate(exported['snapshot'],profile)
    require(transfer['bytes']==wire_bytes(full), 'Actor export byte count differs')
    if class_filter is not None and not include_derived:
        require(full==select_class(full,class_filter), 'Filter returned an Actor from another class')
    return full


def compare_copies(before, exported, after, profile):
    game = profile['id']
    compared_class = CLASS_SELECTION[game]
    filtered = game in FILTERED_FIELDS
    full = validate_export(exported,profile,compared_class if filtered else None)
    samples = [scene_actor_details.validate(snapshot,profile) for snapshot in (before,after)]
    selected = [select_class(snapshot,compared_class) for snapshot in samples]
    if filtered:
        require(samples==selected, 'Independent copy includes Actors from another class')
    try:
        copied = scene_actor_details.compare(selected[0],select_class(full,compared_class),selected[1],profile)
    except AssertionError as error:
        raise ValueError(str(error)) from error
    require(copied is not None and copied['actor_count']>0, 'Actor details require the declared Terrain class')
    return copied,full['actor_count']


def compare_derived_queries(before,after,exports,profile):
    require(profile['id']=='ysxpn','Derived Actor proof requires the Proud fixture')
    fields(exports,' '.join(DERIVED_CASES))

    def selection(snapshot, slot, name):
        rows = [row for row in snapshot['actors'] if row['class_name'] in PROUD_BASE_FAMILY and
                (slot is None or row['strings'][slot-1]['hex']==name)]
        return dict(snapshot,actors=rows,actor_count=len(rows))

    def classes(snapshot):
        return snapshot['scene_count'],[row['class_name'] for row in snapshot['actors']]

    totals = {}
    for label,(slot,name) in DERIVED_CASES.items():
        expected = selection(before,slot,name)
        last = selection(after,slot,name)
        actual = validate_export(exports[label],profile,PROUD_BASE_ACTOR,slot=slot,stored_name=name,include_derived=True)
        require(actual is not None,'Derived Actor export lost the known field')
        if classes(expected)!=classes(last):
            raise ObservationTransition('Independent derived Actor classes changed around the export')
        require(classes(actual)==classes(expected),'Derived Actor export class sequence differs')
        if slot is None:
            require(0<actual['actor_count']<before['actor_count'] and any(
                row['class_name']!=PROUD_BASE_ACTOR for row in actual['actors']), 'Derived Actor fixture lacks a mixed population')
        else:
            require(actual['actor_count']==1 and actual['actors'][0]['class_name']==TERRAIN_CLASS,
                    'Derived stored-name filter did not return the exact Terrain row')
            try:
                scene_actor_details.compare(expected,actual,last,profile)
            except AssertionError as error:
                raise ValueError(str(error)) from error
        totals[label] = actual['actor_count']
    return totals


def compare_name_queries(before,after,selections,profile):
    counts = {}
    game = profile['id']
    _, terrain_count = FILTERED_FIELDS[game]
    for label,(slot,name) in STORED_NAMES.items():
        count = 0 if label=='stored-name-missing' else terrain_count
        api = validate_export(selections[label],profile,CLASS_SELECTION[game],slot=slot,stored_name=name)
        samples = []
        for snapshot in (before,after):
            rows = [row for row in snapshot['actors'] if row['strings'][slot-1]['hex']==name]
            samples.append(dict(snapshot,actors=rows,actor_count=len(rows)))
        try:
            verified = scene_actor_details.compare(samples[0],api,samples[1],profile)
        except AssertionError as error:
            raise ValueError(str(error)) from error
        require(verified is not None and verified['actor_count']==count, 'Fixture stored name count differs')
        counts[label] = count
    return counts


def audit(folder, expected_sha, profile, identity, stage_sha, contract, *, with_class_observer=False,
          with_character_health=False,with_character_pose=False):
    row,sha = load(regular(folder/'actor-details.json'),limit=256*1024)
    game = profile['id']
    scene_key = field.FIELDS[game][1]
    compared_class = CLASS_SELECTION[game]
    versions = (1,2) if game=='daybreak2' else (2,) if game in FILTERED_FIELDS else (1,)
    require(sha==expected_sha and row['format']==FORMAT and type(row['version']) is int and row['version'] in versions and
            row['status']=='passed' and row['game']==game and row[scene_key]==contract[scene_key] and
            row['compared_class']==compared_class and
            equal(row['identity'],identity), 'Linked Actor details receipt differs')
    module = row['stage_module']
    require(valid_digest(stage_sha) and row['stage']==module['disk_sha256']==stage_sha and
            module['name'].lower()=='fdkss.dll' and PureWindowsPath(module['path']).name.lower()=='fdkss.dll' and
            digest(checked_binary(folder/'stage/fdkss.dll'))==stage_sha and
            digest(checked_binary(folder/'stage/fdkss_inject.exe'))==row['injector'], 'Archived native stage differs')
    script = regular(folder/'stage/Mods'/MOD/'Scripts/main.lua')
    require(script.stat().st_size<=1024 and script.read_text(encoding='utf8')==PROBE_CODE and digest(script)==row['probe_sha256'],
            'Archived native probe differs')
    check_restoration(row['originals'],profile,identity,False)
    check_restoration(row['restoration'],profile,identity,True)
    restored_modules = row['restoration']['frame']['fdkss_modules']
    expected_module = {key:module[key] for key in ('name','path','base','size')}
    require(restored_modules==[] or equal(restored_modules,[expected_module]), 'Restored Framework module identity differs')
    for name, phase in [('frame-original.json','originals'),('frame-original.json.verified.json','restoration')]:
        saved,_ = load(regular(folder/name),limit=16*1024)
        require(equal(saved,row[phase]['frame']), 'Linked exact Framework frame receipt differs')
    updates, attempts = row['updates'], row['attempts']
    require(isinstance(updates,list) and 2<=len(updates)<=160 and all(type(x) is int and x>=0 for x in updates) and updates[-1]>updates[0] and
            isinstance(attempts,list) and 1<=len(attempts)<=ATTEMPTS and attempts[-1]=='matched' and
            all(type(x) is str and 1<=len(x)<=512 for x in attempts), 'Actor owner updates or comparison attempts differ')
    fields(row['copies'],' '.join(COPIES))
    snapshots=[]
    for label in COPIES:
        value,sha = load(regular(folder/(label+'.json')),limit=SNAPSHOT_BYTES)
        require(sha==row['copies'][label], 'Linked Actor details snapshot differs')
        snapshots.append(value)
    copied,total = compare_copies(*snapshots,profile)
    has_names = row['version']==2
    require(('stored_name_copies' in row) is has_names, 'Actor receipt stored name selection differs')
    result = dict(stage_sha256=stage_sha, exported_actor_count=total, compared_actor_count=copied['actor_count'],
                  compared_class=compared_class,scene_count=copied['scene_count'],
                  copy_pages=snapshots[1]['transfer']['pages'],attempts=len(attempts),originals_restored=True)
    require(('class_observer' in row) is with_class_observer, 'Linked Actor class observer selection differs')
    if with_class_observer:
        result['class_observer'] = check_class_observer(row['class_observer'],compared_class,copied['actor_count'],
                                                       copied['scene_count'],contract,scene_key)
    require(('character_pose' in row) is with_character_pose,'Linked controlled-pose selection differs')
    if with_character_pose:
        from isolated_character_pose import audit as audit_pose

        result['character_pose'] = audit_pose(row['character_pose'],profile)
    require(('character_health' in row) is with_character_health, 'Linked controlled-health selection differs')
    if with_character_health:
        from isolated_character_health import audit as audit_health

        result['character_health'] = audit_health(row['character_health'],profile,contract)
    if 'ancestry_observer' in row:
        require(game=='ysxpn' and with_class_observer,'Unexpected Proud ancestry observer')
        result['ancestry_observer'] = check_proud_ancestry(row['ancestry_observer'],snapshots[0],snapshots[2],contract,scene_key)
    if 'name_observer' in row:
        require(game in NAME_COUNT_CASES and with_class_observer,'Unexpected Actor name observer')
        result['name_observer'] = check_name_counts(row['name_observer'],game,snapshots[0],snapshots[2],contract,scene_key)
    if 'transform_observer' in row:
        require('name_observer' in row and game in NAME_COUNT_CASES and with_class_observer,
                'Unexpected named Actor transform observer')
        result['transform_observer'] = check_named_transforms(row['transform_observer'],game,snapshots[0],snapshots[2],
                                                              contract,scene_key)
    if 'derived_copies' in row:
        require(game=='ysxpn' and with_class_observer,'Unexpected Proud derived export selection')
        fields(row['derived_copies'],' '.join(DERIVED_CASES))
        copies = {}
        for label in DERIVED_CASES:
            copies[label],sha = load(regular(folder/(label+'.json')),limit=SNAPSHOT_BYTES)
            require(sha==row['derived_copies'][label],'Linked Actor derived copy differs')
        result['derived_counts'] = compare_derived_queries(snapshots[0],snapshots[2],copies,profile)
    if has_names:
        fields(row['stored_name_copies'],' '.join(STORED_NAMES))
        selections = {}
        for label in STORED_NAMES:
            selections[label],sha = load(regular(folder/(label+'.json')),limit=64*1024)
            require(sha==row['stored_name_copies'][label], 'Linked stored name observation differs')
        result['stored_name_counts'] = compare_name_queries(snapshots[0],snapshots[2],selections,profile)
    if game in FILTERED_FIELDS:
        readiness = row['class_readiness']
        require(isinstance(readiness,list) and 1<=len(readiness)<=READINESS_ATTEMPTS, 'Actor class readiness bounds differ')
        for index,sample in enumerate(readiness):
            if 'gap' in sample:
                fields(sample,'gap')
                require(index+1<len(readiness) and type(sample['gap']) is str and 1<=len(sample['gap'])<=512,
                        'Actor class readiness gap differs')
            else:
                fields(sample,'inventory')
                inventory = scene_inventory.validate(sample['inventory'],profile)
                require(ready_inventory(inventory,game) is (index+1==len(readiness)),
                        'Actor class readiness result differs')
        empty,sha = load(regular(folder/'empty-class.json'),limit=64*1024)
        require(sha==row['empty_class_sha256'], 'Linked empty class observation differs')
        control = validate_export(empty,profile,EMPTY_CONTROL)
        require(control is not None and control['actor_count']==0, 'Empty class observation differs')
        result.update(filtered=True,empty_class_checked=True,readiness_actor_count=readiness[-1]['inventory']['actor_count'])
    return result
