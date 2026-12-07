"""Check one reversible Sky2 coordinate edit through independent owned reads."""
import json
import math
import re
import struct
import time

from known_field import PROFILES, capture_from, validate_copy
from isolated_copy_search import original_body
from live_actor_query_report import fields, require, uint
from passive_game_report import equal


RVA = 0x20c150
RANGES = ((RVA, 40), (RVA+40, 195), (RVA+235, 6))
BODY_SHA = 'aac94ced5cf3f122bac0f249324a546c58185248dba89e1e5cf43b1e7e6f58e8'
TAIL_SHA = '005b82eb8959b7f09892baffbf8624b32696bd96f104622a6da388063b355d36'
HEIGHT_TOLERANCE = .01
MAX_SAMPLES = 20


def original_bytes(originals):
    return original_body(originals,RANGES,BODY_SHA,TAIL_SHA,'Placement')


def float32(value):
    return struct.unpack('<f',struct.pack('<f',value))[0]


def pose_values(words):
    require(isinstance(words,list) and len(words)==3, 'Placement field widths differ')
    values = []
    for raw,count in zip(words,(3,4,16),strict=True):
        require(isinstance(raw,str) and re.fullmatch(f'[0-9a-f]{{{count*8}}}',raw) is not None,
                'Placement field bytes differ')
        decoded = struct.unpack(f'<{count}f',bytes.fromhex(raw))
        require(all(map(math.isfinite,decoded)), 'Nonfinite placement field')
        values.append(decoded)
    position,rotation,transform = values
    x,y,z,w = rotation
    require(max(abs(x),abs(z))<=1e-5 and .5<=y*y+w*w<=1.5, 'Placement requires an upright character')
    yaw = math.remainder(2*math.atan2(y,w),2*math.pi)
    return position,yaw,transform[12:15]


def read_pose(pid,profile,identity,contract,player,body):
    from game_live_backend import ProfileProcess
    from run_isolated_game_test import field_matches
    from runtime_status import opened_process_identity

    require(profile['id']=='sky2' and profile['sha256']==PROFILES['sky2']['sha256'],'Unknown placement build')
    with ProfileProcess(pid,profile) as process:
        require(equal(opened_process_identity(process,profile),identity),'Placement process or stage changed')
        field = capture_from(process,profile)
        require(field_matches(field,contract) and field['player_address']==player,'Placement lost the copied field or player')
        actor = int(player,16)
        addresses = [(actor+offset,size) for offset,size in ((0xd8,12),(0x108,16),(0x58,64))]
        raw = [process.read(at,size) for at,size in addresses]
        observed = process.read(process.base+RVA,len(body))
        require(observed[0]==0xe9 and observed[5:]==body[5:],'Placement hook entry or original tail differs')
        require(raw==[process.read(at,size) for at,size in addresses] and equal(capture_from(process,profile),field) and
                process.read(process.base+RVA,len(body))==observed and equal(opened_process_identity(process,profile),identity),
                'Placement memory changed during the independent copy')
    return dict(field=field,words=[data.hex() for data in raw],entry=observed[:5].hex(),tail_sha256=TAIL_SHA)


def pose(sample,contract,player,baseline=None):
    from run_isolated_game_test import field_matches

    fields(sample,'field words entry tail_sha256')
    field = sample['field']
    validate_copy(field)
    require(field_matches(field,contract) and field['player_address']==player and
            isinstance(sample['entry'],str) and re.fullmatch(r'e9[0-9a-f]{8}',sample['entry']) is not None and
            sample['tail_sha256']==TAIL_SHA,'Placement field, player or native body differs')
    if baseline is not None:
        require(field['scene_address']==baseline['field']['scene_address'] and sample['entry']==baseline['entry'],
                'Placement Scene or hook identity changed')
    position,yaw,translation = pose_values(sample['words'])
    require(equal(list(position),field['position']),'Placement field and pose position differ')
    return position,yaw,translation


def edit_code(field,expected,replacement,position,yaw,*,stale=False):
    _,y,z = position
    compare = replacement if stale else expected
    return f'''
local p=fdk.engine.player
assert(p.address=={json.dumps(field['player_address'])} and fdk.engine.scene.map_id=={json.dumps(field['map_id'])})
assert(string.pack('<f',p.position_x)==string.pack('<f',{expected!r}))
local y,z,angle=p.position_y,p.position_z,p.yaw_radians
assert(math.abs(y-({y!r}))<={HEIGHT_TOLERANCE!r} and math.abs(z-({z!r}))<=.003 and math.abs(angle-({yaw!r}))<=.000002)
local tick=probe_updates
local r=fdk.set_player_coordinate_if_current('x',{compare!r},{replacement!r})
return tick,r.applied,r.previous,r.value,r.atomic,p.position_x,p.position_y,p.position_z,y,z
'''


def action_tick(reply,target):
    require(isinstance(reply,list) and len(reply)==6 and all(isinstance(cell,str) and 0<len(cell)<=32 for cell in reply) and
            reply[0].isascii() and reply[0].isdigit(),'Placement Lua reply differs')
    tick = int(reply[0])
    values = [float(cell) for cell in reply[1:]]
    require(uint(tick,(1<<63)-1) and all(map(math.isfinite,values)) and abs(values[0])<=1e6 and float32(values[0])==target and
            values[1:3]==values[3:5], 'Placement Lua edit or preserved axes differ')
    return tick


def conditional_tick(reply,previous,target,applied):
    require(isinstance(reply,list) and len(reply)==10 and all(isinstance(cell,str) and 0<len(cell)<=32 for cell in reply) and
            reply[1]==str(applied).lower() and reply[4]=='false','Conditional placement reply differs')
    values = [float(cell) for cell in reply[2:4]]
    require(all(math.isfinite(value) and abs(value)<=1e6 for value in values) and
            [float32(value) for value in values]==[previous,target],'Conditional placement values differ')
    return action_tick(reply[:1]+reply[5:],target)


def target_reached(values,original,x):
    position,yaw,translation = values
    baseline,initial_yaw,_ = original
    return (position[0]==x and abs(position[1]-baseline[1])<=HEIGHT_TOLERANCE and
            abs(position[2]-baseline[2])<=.003 and abs(math.remainder(yaw-initial_yaw,2*math.pi))<=2e-6 and
            abs(translation[0]-x)<=.001)


def check(record,contract,player):
    conditional = isinstance(record,dict) and 'version' in record
    fields(record,'before owner original_sha256 target_x moved_reply moved restored_reply restored'+
           (' version unchanged_reply unchanged' if conditional else ''))
    require(not conditional or type(record['version']) is int and record['version']==2,'Unsupported placement evidence version')
    before = record['before']
    initial = pose(before,contract,player)
    original_x = initial[0][0]
    target = float32(original_x+.01)
    require(.009<=target-original_x<=.011 and record['target_x']==target and uint(record['owner']) and
            record['original_sha256']==BODY_SHA and target_reached(initial,initial,original_x), 'Placement baseline differs')
    phases = (('moved',original_x,target),('restored',target,original_x))
    if conditional:
        phases = (('unchanged',original_x,original_x),)+phases
    previous = total = 0
    for key,expected,x in phases:
        reply = record[key+'_reply']
        tick = conditional_tick(reply,expected,x,key!='unchanged') if conditional else action_tick(reply,x)
        samples = record[key]
        require(previous<=tick and isinstance(samples,list) and 1<=len(samples)<=MAX_SAMPLES,'Invalid placement sample bound')
        previous = tick
        for sample in samples:
            fields(sample,'updates pose')
            require(uint(sample['updates'],(1<<63)-1) and sample['updates']>=previous,'Placement owner progress regressed')
            previous = sample['updates']
            values = pose(sample['pose'],contract,player,before)
        require(previous>tick and target_reached(values,initial,x),'Placement transform or owner progress differs')
        total += len(samples)
    result = dict(delta_x=target-original_x,original_x=original_x,restored_x=original_x,samples=total)
    if conditional:
        result['mismatch_left_original'] = True
    return result


def probe(pid,profile,identity,contract,player,query,guard,body,receipt):
    def sample():
        guard()
        return read_pose(pid,profile,identity,contract,player,body)

    receipt['version'] = 2
    before = receipt['before'] = sample()
    initial = pose(before,contract,player)
    position,yaw,_ = initial
    require(target_reached(initial,initial,position[0]),'Initial player transform differs from position')
    hook = json.loads(query("return fdk.invoke('engine.placement_hook_info')"))
    require(hook['hooked'] is True and uint(hook['owner_thread']),'Native placement hook unavailable')
    receipt.update(owner=hook['owner_thread'],original_sha256=BODY_SHA,target_x=float32(position[0]+.01))
    target = receipt['target_x']
    require(.009<=target-position[0]<=.011 and math.dist((target,*position[1:]),contract['position'])<=.05,
            'Placement target is outside the protected field')
    for key,expected,x in (('unchanged',position[0],position[0]),('moved',position[0],target),('restored',target,position[0])):
        stale = key=='unchanged'
        receipt['pending'] = key
        reply = receipt[key+'_reply'] = query(edit_code(before['field'],expected,target if stale else x,position,yaw,stale=stale)).split('\t')
        tick = conditional_tick(reply,expected,x,not stale)
        del receipt['pending']
        samples = receipt[key] = []
        deadline = time.monotonic()+2
        while len(samples)<MAX_SAMPLES and time.monotonic()<deadline:
            guard()
            updates = int(query('return probe_updates'))
            observed = sample()
            samples.append(dict(updates=updates,pose=observed))
            if updates>tick and target_reached(pose(observed,contract,player,before),initial,x):
                break
            time.sleep(.055)
        else:
            raise ValueError('Placement did not reach the independently sampled transform')
    check(receipt,contract,player)
