"""Protected typed health comparison and owned callback acceptance."""
import re
import struct
import time

from application_state import ObservationTransition
from controlled_character_health import body_pins, capture_from, select, verify_bodies
from isolated_scene_field import capture_from as field_from
from live_actor_query_report import fields, number, require, uint
from passive_game_report import equal
from scene_actor_details import validate_stored_name


WIRE = r"""
    local function encoded(bytes)
        return (bytes:gsub('.',function(byte) return string.format('%02x',byte:byte()) end))
    end
    local function checked_health(result)
        assert(result and result.atomic==false)
        return table.concat({encoded(result.stored_name),result.stored_name_hash,result.scene_count,
             encoded(string.pack('<f',result.current_hp)),encoded(string.pack('<f',result.maximum_hp))},'|')
    end
"""
SNAPSHOT = WIRE + r"""
    assert(fdk.binding_kind('engine.controlled_character_health')=='typed')
    local current=fdk.controlled_character_health_snapshot(true)
    local simple=fdk.controlled_character_health_snapshot()
    assert(simple and simple.current_hp==current.current_hp and simple.maximum_hp==nil and
           simple.stored_name==current.stored_name and simple.stored_name_hash==current.stored_name_hash)
    return probe_updates,checked_health(current)
"""
INSTALL = WIRE + r"""
    health_probe_events={}
    health_probe_timer=fdk.observe_controlled_character_health(.04,function(current,previous,initial)
        local events=health_probe_events
        assert(#events<8 and current and initial and previous==nil and current.scene_kind=='path')
        events[#events+1]=checked_health(current)..'|'..current.scene_value
        current.current_hp=-1
        current.maximum_hp=-1
    end,true)
    return probe_updates
"""
POLL = "return probe_updates,#health_probe_events,table.concat(health_probe_events,';')"
CANCEL = "return fdk.cancel_timer(health_probe_timer),fdk.cancel_timer(health_probe_timer),probe_updates"


def check_copy(value):
    fields(value,'stored_name name_hash scene_count current_hp maximum_hp')
    validate_stored_name(value['stored_name'])
    require(type(value['name_hash']) is int and 0<=value['name_hash']<=0xffffffff and uint(value['scene_count'],128),
            'Invalid controlled-health copied metadata')
    for key in ('current_hp','maximum_hp'):
        bits = value[key]
        require(isinstance(bits,str) and re.fullmatch('[0-9a-f]{8}',bits) is not None,'Invalid copied health bits')
        require(number(struct.unpack('<f',bytes.fromhex(bits))[0]),'Invalid copied health scalar')
    return value


def parse_copy(wire):
    name,name_hash,scenes,current,maximum = wire.split('|')
    return check_copy(dict(stored_name=name,name_hash=int(name_hash),scene_count=int(scenes),
                           current_hp=current,maximum_hp=maximum))


def capture(query,pid,profile,identity,contract,guard,result):
    from game_live_backend import ProfileProcess
    from run_isolated_game_test import field_matches
    from runtime_status import opened_process_identity

    select(profile)
    samples = result['samples'] = []
    with ProfileProcess(pid,profile) as process:
        require(equal(opened_process_identity(process,profile),identity),'Health comparison process changed')
        result['originals'] = verify_bodies(process,profile)

        def independent():
            guard()
            before = field_from(process,profile)
            value = capture_from(process,profile)
            after = field_from(process,profile)
            if not equal(before,after):
                raise ObservationTransition('Field changed during controlled-health copy')
            require(field_matches(after,contract),'Controlled-health copy left the protected field')
            guard()
            return value

        matched = []
        for _ in range(9):
            sample = {}
            samples.append(sample)
            try:
                sample['before'] = independent()
                update,wire = query(SNAPSHOT).split('\t')
                sample.update(update=int(update),observed=parse_copy(wire))
                sample['after'] = independent()
            except ObservationTransition as error:
                sample['transition'] = str(error)[:256]
            else:
                if equal(sample['before'],sample['after']):
                    require(equal(sample['observed'],sample['before']),'Native controlled health differs from stable memory')
                    matched.append(sample)
            if len(matched)>=3 and matched[-1]['update']>matched[0]['update']:
                break
            time.sleep(.045)
        require(len(matched)>=3,'Insufficient stable controlled-health comparisons')
        value = matched[-1]['observed']
        watch = result['watch'] = dict(started=int(query(INSTALL)),active=[],after_cancel=[])
        expected = '|'.join(str(value[key]) for key in ('stored_name','name_hash','scene_count','current_hp','maximum_hp'))
        expected += '|'+contract['scene_path']

        def wait_rows(rows,start,initial):
            for _ in range(15):
                update,count,wire = query(POLL).split('\t')
                update,count = int(update),int(count)
                require((count==1 and wire==expected) or (initial and not count and not wire),
                        'Unexpected fixed-field health callback')
                rows.append(dict(update=update,count=count,value=wire))
                if count==1 and update>=start+6:
                    return
                time.sleep(.045)
            raise ValueError('Health callback did not reach the owner-update bound')

        wait_rows(watch['active'],watch['started'],True)
        once,twice,stopped = query(CANCEL).split('\t')
        watch['cancellation'] = [once,twice]
        require(watch['cancellation']==['true','false'],'Health callback did not cancel exactly once')
        watch['cancelled'] = int(stopped)
        wait_rows(watch['after_cancel'],watch['cancelled'],False)
        require(equal(opened_process_identity(process,profile),identity) and verify_bodies(process,profile)==result['originals'],
                'Health comparison process or originals changed')
    audit(result,profile,contract)


def audit(result,profile,contract):
    fields(result,'originals samples watch')
    require(equal(result['originals'],body_pins(profile)),'Archived health original fingerprints differ')
    samples = result['samples']
    require(isinstance(samples,list) and 3<=len(samples)<=9,'Invalid bounded health comparison samples')
    matched = []
    for row in samples:
        if isinstance(row,dict) and 'transition' in row:
            require(set(row) in ({'transition'},{'before','transition'},{'before','update','observed','transition'}) and
                    isinstance(row['transition'],str) and 0<len(row['transition'])<=256,'Invalid health transition record')
            if 'before' in row:
                check_copy(row['before'])
            if 'observed' in row:
                require(type(row['update']) is int and row['update']>=0,'Invalid health owner update')
                check_copy(row['observed'])
            continue
        fields(row,'before update observed after')
        require(type(row['update']) is int and row['update']>=0,'Invalid health owner update')
        before,observed,after = (check_copy(row[key]) for key in ('before','observed','after'))
        if equal(before,after):
            require(equal(observed,before),'Archived Lua health differs from stable memory')
            matched.append(row)
    require(len(matched)>=3,'Too few independent health comparison matches')
    updates = [row['update'] for row in matched]
    require(updates==sorted(updates) and updates[-1]>updates[0],'Health comparison lacked owner progress')
    watch = result['watch']
    fields(watch,'started active cancellation cancelled after_cancel')
    require(watch['cancellation']==['true','false'],'Archived health cancellation differs')
    require(uint(watch['started'],1<<53) and uint(watch['cancelled'],1<<53) and watch['started']>=updates[-1],
            'Health observer owner timeline differs')
    value = matched[-1]['observed']
    expected = '|'.join(str(value[key]) for key in ('stored_name','name_hash','scene_count','current_hp','maximum_hp'))
    expected += '|'+contract['scene_path']
    for label,start,initial in (('active',watch['started'],True),('after_cancel',watch['cancelled'],False)):
        rows = watch[label]
        require(isinstance(rows,list) and 1<=len(rows)<=15,'Invalid bounded health callback samples')
        previous = start
        delivered = not initial
        for row in rows:
            fields(row,'update count value')
            require(type(row['update']) is int and row['update']>=previous and type(row['count']) is int and
                    ((row['count']==1 and row['value']==expected) or
                     (not delivered and row['count']==0 and row['value']=='')), 'Archived health callback differs')
            previous = row['update']
            delivered = delivered or row['count']==1
        require(delivered and previous>=start+6,'No bounded health callback update progress')
    require(watch['cancelled']>=watch['active'][-1]['update'],'Health callback was cancelled before its last active sample')
    return dict(copy=value,matches=len(matched),owner_updates=updates[-1]-updates[0],callback_samples=1,
                updates_after_cancel=watch['after_cancel'][-1]['update']-watch['cancelled'])
