"""Audit one reversible CP edit against independent memory in the protected Sky2 field."""
import hashlib
import json
import re
import struct
import time

from isolated_copy_search import original_body
from isolated_time_scale import FRAMEWORK
from known_field import PROFILES, capture_from, validate_copy
from live_actor_query_report import fields, require, uint
from passive_game_report import equal


SETTER = 0xf8db0
SETTER_RANGES = ((SETTER,1643),(0xf941b,98),(0xf947d,265))
SETTER_SHA = 'a2c591898ef422f51221156dc37ea4dadd00ae8a5a5c52a8b60275c6fda1dbb9'
TAIL_SHA = '4ac1cee658c94fc78ff66e791a4185c11e20e81080d2979864cad9f817993aa1'
GETTER = 0xf9590
GETTER_BYTES = 281
GETTER_SHA = '3df3b4f9068b265102bef0c06c12a00d5547742474176490de768c96bef774d8'
ACTOR_TABLE = 0xafdec8
ACTOR_STATUS_LINK = 0x1d90
MAX_SAMPLES = 16
MAX_TICK = (1<<63)-1


def original_bytes(originals):
    return original_body(originals,SETTER_RANGES,SETTER_SHA,TAIL_SHA,'CP setter')


def pointer(value,alignment):
    return uint(value,0x7fffffffffff) and value>=0x10000 and value%alignment==0


def read_member(pid,profile,identity,contract,player,original):
    from game_live_backend import ProfileProcess
    from run_isolated_game_test import field_matches
    from runtime_status import opened_process_identity

    require(profile['id']=='sky2' and profile['sha256']==PROFILES['sky2']['sha256'],'Unknown CP edit build')
    with ProfileProcess(pid,profile) as process:
        require(equal(opened_process_identity(process,profile),identity),'CP process or stage changed')
        field = capture_from(process,profile)
        require(field_matches(field,contract) and field['player_address']==player,'CP edit lost the copied field or player')
        actor = int(player,16)
        base = process.base
        table = process.pointer(actor)
        link = process.pointer(actor+ACTOR_STATUS_LINK)
        require(table==base+ACTOR_TABLE and pointer(link,8),'CP Actor table or indirect link differs')
        status = process.pointer(link)
        require(pointer(status,4),'CP status address differs')
        root,framework_table,owner_field,_ = FRAMEWORK['sky2']
        framework = process.pointer(base+root)
        require(pointer(framework,8) and process.pointer(framework)==base+framework_table,'CP Framework identity differs')
        owner = struct.unpack('<I',process.read(framework+owner_field,4))[0]
        words = process.read(status,36)
        getter = process.read(base+GETTER,GETTER_BYTES)
        setter = process.read(base+SETTER,len(original))
        require(hashlib.sha256(getter).hexdigest()==GETTER_SHA and setter[0]==0xe9 and setter[5:]==original[5:],
                'CP getter or setter body differs')
        again = capture_from(process,profile)
        require(field_matches(again,contract) and again['player_address']==player and again['scene_address']==field['scene_address'] and
                (process.pointer(actor),process.pointer(actor+ACTOR_STATUS_LINK),process.pointer(link))==(table,link,status) and
                process.pointer(base+root)==framework and process.pointer(framework)==base+framework_table and
                process.read(framework+owner_field,4)==struct.pack('<I',owner) and process.read(status,36)==words and
                process.read(base+GETTER,GETTER_BYTES)==getter and process.read(base+SETTER,len(original))==setter and
                equal(opened_process_identity(process,profile),identity),'CP path changed during the bounded read')
    return dict(field=field,table=table,link=link,status=status,framework=framework,owner=owner,raw=words.hex(),entry=setter[:5].hex())


def validate_sample(sample,identity,contract,player,baseline=None):
    from run_isolated_game_test import field_matches

    fields(sample,'field table link status framework owner raw entry')
    field = sample['field']
    validate_copy(field)
    require(field_matches(field,contract) and field['player_address']==player and sample['table']==identity['image_base']+ACTOR_TABLE and
            all(pointer(sample[key],alignment) for key,alignment in (('link',8),('status',4),('framework',8))) and
            uint(sample['owner']) and isinstance(sample['entry'],str) and re.fullmatch('e9[0-9a-f]{8}',sample['entry']) is not None,
            'CP receiver, owner or hook identity differs')
    if baseline is not None:
        require(field['scene_address']==baseline['field']['scene_address'] and all(
            sample[key]==baseline[key] for key in ('table','link','status','framework','owner','entry')),
            'CP receiver or hook changed between samples')
    raw = sample['raw']
    require(isinstance(raw,str) and re.fullmatch('[0-9a-f]{72}',raw) is not None,'CP raw status bytes differ')
    values = struct.unpack('<9I',bytes.fromhex(raw))
    require(all(values[i]<=values[i+1]<=0x7fffffff for i in (3,5,7)),'CP status field bounds differ')
    return values


def action_tick(reply,applied,old,new,maximum):
    require(isinstance(reply,list) and len(reply)==7 and isinstance(reply[0],str) and
            0<len(reply[0])<=19 and reply[0].isascii() and reply[0].isdigit() and uint(int(reply[0]),MAX_TICK) and
            reply[1:]==[str(applied).lower(),str(old),str(new),str(maximum),'false',str(new)],
            'Conditional CP Lua result differs')
    return int(reply[0])


def actions(current,maximum):
    require(maximum>0,'CP fixture requires a positive maximum')
    target = current-1 if current==maximum else current+1
    return target,(('mismatch',target,target,current,current),
                   ('edit',current,target,current,target),('restore',target,current,target,current))


def edit_code(field,expected,replacement,current):
    return f'''
local p=fdk.engine.player
assert(p.address=={json.dumps(field['player_address'])} and fdk.engine.scene.map_id=={json.dumps(field['map_id'])})
assert(p.cp=={current})
local tick=probe_updates
local r=fdk.set_player_resource_if_current('cp',{expected},{replacement})
return tick,r.applied,r.previous,r.value,r.maximum,r.atomic,p.cp
'''


def check(record,identity,contract,player):
    fields(record,'before setter_sha256 getter_sha256 target steps')
    before = record['before']
    values = validate_sample(before,identity,contract,player)
    current,maximum = values[7:]
    target,phases = actions(current,maximum)
    require(record['setter_sha256']==SETTER_SHA and record['getter_sha256']==GETTER_SHA and
            type(record['target']) is int and record['target']==target and
            isinstance(record['steps'],list) and len(record['steps'])==len(phases),'CP original or action inventory differs')
    previous = 0
    for step,(phase,expected,_,old,new) in zip(record['steps'],phases,strict=True):
        fields(step,'name reply samples')
        tick = action_tick(step['reply'],expected==old,old,new,maximum)
        samples = step['samples']
        require(step['name']==phase and previous<=tick and isinstance(samples,list) and 1<=len(samples)<=MAX_SAMPLES,
                'CP observations or action progress differ')
        previous = tick
        for row in samples:
            fields(row,'updates memory')
            require(uint(row['updates'],MAX_TICK) and row['updates']>=previous,'CP progress regressed')
            previous = row['updates']
            actual = validate_sample(row['memory'],identity,contract,player,before)
            require(actual==(*values[:7],new,maximum),'CP readback or surrounding status differs')
        require(previous>tick,'CP observation did not bracket an advancing owner update')
    return dict(original=current,temporary=target,restored=current,maximum=maximum,mismatch_left_original=True)


def probe(pid,profile,identity,contract,player,query,guard,original,receipt):
    def sample():
        guard()
        return read_member(pid,profile,identity,contract,player,original)

    before = receipt['before'] = sample()
    values = validate_sample(before,identity,contract,player)
    current,maximum = values[7:]
    target,phases = actions(current,maximum)
    hook = json.loads(query("return fdk.invoke('engine.resource_hook_info')"))
    require(hook['hooked'] is True and hook['owner_thread']==before['owner'],'CP native hook or owner differs')
    receipt.update(setter_sha256=SETTER_SHA,getter_sha256=GETTER_SHA,target=target,steps=[])
    for phase,expected,replacement,old,new in phases:
        step = dict(name=phase,samples=[])
        receipt['steps'].append(step)
        actual = validate_sample(sample(),identity,contract,player,before)
        require(actual==(*values[:7],old,maximum),'CP changed before the next guarded action')
        step['pending'] = True
        reply = step['reply'] = query(edit_code(before['field'],expected,replacement,old)).split('\t')
        tick = action_tick(reply,expected==old,old,new,maximum)
        del step['pending']
        deadline = time.monotonic()+2
        while len(step['samples'])<MAX_SAMPLES and time.monotonic()<deadline:
            updates = int(query('return probe_updates'))
            observed = sample()
            step['samples'].append(dict(updates=updates,memory=observed))
            actual = validate_sample(observed,identity,contract,player,before)
            require(actual==(*values[:7],new,maximum),'CP readback or surrounding status differs')
            if updates>tick:
                break
            time.sleep(.045)
        else:
            raise ValueError('CP owner advance did not complete within the bounded observation')
    check(receipt,identity,contract,player)
