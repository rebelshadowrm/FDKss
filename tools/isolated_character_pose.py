"""Compare the selected-character Lua pose to the exact protected field."""
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import time

from actor_fields import stored_string
from application_state import ObservationTransition
from controlled_character_health import BUILDS as NORDICS, PLAYER, Reader, pointer
from copied_api_sdk import selected
from isolated_scene_field import capture_from as field_from
from live_actor_query_report import fields, require
from passive_game_report import equal
from runtime_status import controlled_character_section
from scene_actor_details import profiles, validate_stored_name
from scene_inventory import MAX_SCENES, PROFILES as TREES, capture_from as inventory_from

PINS = json.loads(Path(__file__).with_name('controlled_character_pose_profiles.json').read_bytes())


def pins(profile):
    game = selected(profile)
    own = PINS.get(game)
    require(own is not None and own['sha256']==profile['sha256'],'Unsupported selected-character pose profile')
    return own


def originals(process,profile):
    own = pins(profile)
    for slot,target in own['slots']:
        require(process.pointer(process.base+slot)==process.base+target,'Selected-character getter or setter slot changed')
    for rva,length,sha in own['bodies']:
        require(hashlib.sha256(process.read(process.base+rva,length)).hexdigest()==sha,
                f'Selected-character original differs at {rva:#x}')
    return {hex(rva):sha for rva,_,sha in own['bodies']}


def independent(process,profile,contract):
    from run_isolated_game_test import field_matches

    tree = TREES[profile['id']]
    metadata,spatial = profiles(profile)
    slot = metadata['strings'][0]
    before = field_from(process,profile)
    require(field_matches(before,contract),'Selected-character check requires the protected field')
    read = Reader(process)
    base = process.base
    app = read.value(base+tree['root'],'Q')
    read.require(pointer(app),'Missing selected-character root')
    game = NORDICS.get(profile['id'])
    if game is None:
        read.object(app,base+tree['application_table'],tree['root_class'])
        read.require(read.value(app+8,'Q')==app,'Field-map Manager self link changed')
        controller = read.value(app+0x610,'Q')
        read.require(pointer(controller),'Field-map Player controller missing')
        read.object(controller,base+0xb3ded0,'.?AVPlayer@fieldmap@ed9@@')
        actor = read.value(controller+0x88,'Q')
        kind,table = '.?AVActor@chara@ed9@@',0xb336a0
    else:
        read.require(app==base+tree['storage'] and read.value(app,'Q')==base+tree['application_table'],
                     'Unexpected Nordics Application root')
        root = read.value(base+game.game_root,'Q')
        read.require(pointer(root) and read.value(app+0x488,'Q')==root,'Nordics Game root disagrees with Application')
        actor = read.value(root+game.selected,'Q')
        kind,table = PLAYER,game.player_table
    read.require(pointer(actor),'Protected field has no selected character')
    scene = read.value(app+tree['scene_link'],'Q')
    read.require(pointer(scene) and read.value(scene,'Q')==base+tree['root_scene_table'],'Protected root Scene differs')
    matches = []

    def visit(address,name,raw,check):
        if name!=kind:
            check(address!=actor,'Selected character has the wrong type')
            return
        if game is not None:
            check(raw(address+game.control_flag,1)[0]==int(address==actor),'Nordics control flag disagrees with selection')
        if address==actor:
            check(struct.unpack('<Q',raw(address,8))[0]==base+table,'Selected character vtable differs')
            stored = stored_string(address+slot['offset'],slot['has_hash'],raw,check)
            pose = raw(address+spatial['translation'],12)+raw(address+spatial['rotation'],16)
            matches.append(dict(name=stored['hex'],name_hash=stored['hash'],pose=pose.hex()))

    inventory = inventory_from(process,profile,actor_copy=visit)
    read.unchanged()
    if not equal(before,field_from(process,profile)):
        raise ObservationTransition('Protected field changed during selected-character comparison')
    require(inventory is not None and len(matches)==1,'Selected character is outside the copied Scene inventory')
    return check_copy(dict(matches[0],scene_count=inventory['scene_count']),profile)


def check_copy(value,profile):
    fields(value,'name name_hash pose scene_count')
    validate_stored_name(value['name'])
    hash_ = value['name_hash']
    has_hash = profile['id'] in NORDICS
    require((type(hash_) is int and 0<=hash_<=0xffffffff) if has_hash else hash_ is None,
            'Unexpected selected-character name hash')
    require(type(value['scene_count']) is int and 1<=value['scene_count']<=MAX_SCENES and
            isinstance(value['pose'],str) and re.fullmatch('[0-9a-f]{56}',value['pose']) and
            all(math.isfinite(n) for n in struct.unpack('<7f',bytes.fromhex(value['pose']))),'Invalid copied pose')
    return value


def capture(query,pid,profile,identity,contract,guard,result):
    from game_live_backend import ProfileProcess
    from runtime_status import opened_process_identity

    result['samples'] = samples = []
    with ProfileProcess(pid,profile) as process:
        require(equal(opened_process_identity(process,profile),identity),'Selected-character process identity differs')
        result['originals'] = originals(process,profile)
        matches = []
        for _ in range(9):
            guard()
            row = {}
            samples.append(row)
            try:
                row['before'] = independent(process,profile,contract)
                value = controlled_character_section(query,profile)['snapshot']
                require(value is not None,'Missing selected-character API result in the protected field')
                row['observed'] = dict(name=value['stored_name_hex'],name_hash=value['stored_name_hash'],
                    scene_count=value['scene_count'],pose=struct.pack('<7f',*value['translation'],*value['rotation_xyzw']).hex())
                row['update'] = int(query('return probe_updates'))
                row['after'] = independent(process,profile,contract)
            except ObservationTransition as error:
                row['transition'] = str(error)[:256]
            else:
                if equal(row['before'],row['after']):
                    require(equal(row['observed'],row['before']),'Selected-character pose differs from stable memory')
                    matches.append(row['update'])
            guard()
            if len(matches)>=3 and matches[-1]>matches[0]:
                break
            time.sleep(.045)
        require(equal(opened_process_identity(process,profile),identity) and originals(process,profile)==result['originals'],
                'Selected-character original code or process changed')
    audit(result,profile)


def audit(result,profile):
    fields(result,'originals samples')
    require(result['originals']=={hex(rva):sha for rva,_,sha in pins(profile)['bodies']},'Archived selector originals differ')
    samples = result['samples']
    require(isinstance(samples,list) and 3<=len(samples)<=9,'Insufficient bounded pose samples')
    matches = []
    for row in samples:
        if isinstance(row,dict) and 'transition' in row:
            require(set(row) in ({'transition'},{'before','transition'},{'before','observed','update','transition'}) and
                    isinstance(row['transition'],str) and 0<len(row['transition'])<=256,'Malformed pose transition')
        else:
            fields(row,'before observed update after')
        for key in ('before','observed','after'):
            if key in row:
                check_copy(row[key],profile)
        if 'update' in row:
            require(type(row['update']) is int and 0<=row['update']<=1<<53,'Invalid pose owner update')
        if 'after' in row and equal(row['before'],row['after']):
            require(equal(row['before'],row['observed']),'Archived pose disagrees with stable independent copies')
            matches.append(row)
    updates = [row['update'] for row in matches]
    require(len(updates)>=3 and updates==sorted(updates) and updates[-1]>updates[0],'Insufficient stable progressing pose matches')
    return dict(matches=len(matches),owner_updates=updates[-1]-updates[0],copy=matches[-1]['observed'])
