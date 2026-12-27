"""Check real Scene-load history during a protected copied-field startup."""
from pathlib import PureWindowsPath
import time

from isolated_actor_details import check_restoration
from isolated_copy_search import (MOD, PROBE_CODE, candidate_module, checked_binary, command,
                                  prepare_native_stage, wait_for_owner_updates, write_json)
from isolated_scene_field import FIELDS, NORDICS
from live_actor_query_report import digest as valid_digest, fields, load, require
from passive_game_report import equal, regular
from run_sky2_integration import digest
import scene_loads
import verify_framework_restoration as framework


FORMAT = 'fdkss.isolated-scene-history'
GAMES = ('ysx','ysxpn','daybreak1','daybreak2','horizon')
CAPACITY = 32
DELIVERY_PROBE = PROBE_CODE + '''
scene_delivered={}
scene_batches,scene_missed,scene_restarts=0,0,0
scene_token=fdk.observe_scene_loads(.04,function(batch)
    scene_batches=scene_batches+1
    scene_missed=scene_missed+(batch.missed or 0)
    scene_restarts=scene_restarts+(batch.sequence_restarted and 1 or 0)
    for _,event in ipairs(batch.entries) do
        assert(#scene_delivered<32)
        scene_delivered[#scene_delivered+1]={event.sequence,event.path,tostring(event.succeeded)}
        event.path='callback-owned edit'
    end
end)
'''
READY_QUERY = 'local s=fdk.scene_load_snapshot() return s and s.succeeded and s.path or false'
QUERY = r"""
local h=fdk.scene_load_history()
local s=fdk.scene_load_snapshot()
local out={tostring(h.truncated),tostring(h.sequence_wrapped),tostring(#h.entries)}
local function row(value)
    out[#out+1]=tostring(value.sequence)
    out[#out+1]=value.path
    out[#out+1]=tostring(value.succeeded)
end
for _,v in ipairs(h.entries) do row(v) end
if s then row(s) end
return table.concat(out,'\t')
"""
DELIVERY_QUERY = r"""
local out={probe_updates,scene_batches,scene_missed,scene_restarts}
for _,event in ipairs(scene_delivered) do
    for _,value in ipairs(event) do out[#out+1]=value end
end
return table.concat(out,'\t')
"""


def number(text):
    require(isinstance(text,str) and text.isascii() and text.isdigit() and len(text)<=19,
            'Scene history response number differs')
    result = int(text)
    require(result<1<<63, 'Scene history response number exceeds the signed range')
    return result


def entries_from(parts):
    require(len(parts)%3==0, 'Scene history row arity differs')
    rows = []
    for at in range(0,len(parts),3):
        sequence,path,result = parts[at:at+3]
        require(result in ('false','true'), 'Scene history completion boolean differs')
        rows.append(dict(sequence=number(sequence),path=path,succeeded=result=='true'))
    return rows


def decode(text):
    require(isinstance(text,str) and 1<=len(text)<=10000, 'Scene history response length differs')
    parts = text.split('\t')
    require(len(parts)>=3 and parts[0] in ('false','true') and parts[1] in ('false','true') and
            parts[2].isascii() and parts[2].isdigit() and len(parts[2])<=2, 'Scene history response header differs')
    count = int(parts[2])
    require(0<=count<=CAPACITY and len(parts)==3+3*(count+bool(count)), 'Scene history response length differs')
    entries = entries_from(parts[3:])
    return dict(truncated=parts[0]=='true',sequence_wrapped=parts[1]=='true',
                entries=entries[:count],latest=entries[-1] if count else None)


def check_observation(row, contract):
    fields(row,'before after history')
    before,after,history = (row[key] for key in ('before','after','history'))
    fields(history,'truncated sequence_wrapped entries latest')
    require(history['truncated'] is False and history['sequence_wrapped'] is False and
            isinstance(history['entries'],list) and 1<=len(history['entries'])<=CAPACITY,
            'Expected a retained natural completion in the startup history')
    for sequence,entry in enumerate(history['entries'],1):
        fields(entry,'sequence path succeeded')
        path = entry['path']
        require(type(entry['sequence']) is int and entry['sequence']==sequence and type(entry['succeeded']) is bool and
                isinstance(path,str) and 1<=len(path)<=255 and all(' '<=ch<='~' for ch in path),
                'Scene history entry differs')
    latest = history['entries'][-1]
    game = contract.get('game')
    require(game in GAMES, 'Unsupported Scene history fixture')
    _,key,expected_path,_ = FIELDS[game]
    if key == 'scene_path':
        identifier = expected_path
        expected = dict(path=identifier,atomic=False)
    else:
        normalize = scene_loads.horizon_name if game == 'horizon' else scene_loads.daybreak_name
        identifier = normalize(expected_path)
        expected = dict(native_name=identifier,atomic=False)
        if game == 'horizon':
            expected['name_policy'] = 'horizon'
    require(contract.get(key)==identifier and equal(before,expected) and equal(after,expected) and
            equal(latest,history['latest']) and latest['succeeded'] is True and latest['path']==expected_path,
            'Scene history latest completion differs from the independent protected field')
    return dict(completions=len(history['entries']),scene_path=latest['path'],last_sequence=latest['sequence'],
                original_hooks_restored=True)


def decode_delivery(text):
    require(isinstance(text,str) and 1<=len(text)<=10000, 'Scene callback response length differs')
    parts = text.split('\t')
    require(4<=len(parts)<=4+3*CAPACITY, 'Scene callback response arity differs')
    updates,batches,missed,restarts = map(number,parts[:4])
    return dict(updates=updates,batches=batches,missed=missed,restarts=restarts,events=entries_from(parts[4:]))


def check_delivery(receipt, history):
    fields(receipt,'before_cancel cancel after_cancel')
    before,cancel,after = (receipt[key] for key in ('before_cancel','cancel','after_cancel'))
    for row in (before,after):
        fields(row,'updates batches missed restarts events')
        require(type(row['updates']) is int and row['updates']>0 and
                type(row['batches']) is int and 1<=row['batches']<=len(history['entries']) and
                type(row['missed']) is int and row['missed']==0 and
                type(row['restarts']) is int and row['restarts']==0 and equal(row['events'],history['entries']),
                'Scene callback deliveries differ from observed completions')
    fields(cancel,'first again updates')
    require(cancel['first'] is True and cancel['again'] is False and type(cancel['updates']) is int and
            before['updates']<=cancel['updates']<after['updates'] and before['batches']==after['batches'],
            'Scene callback cancellation or update progress differs')
    return dict(batches=before['batches'],delivered=len(before['events']),missed=0,cancelled=True)


def wait_for_completion(expected_path, query, guard):
    """A stored field name can be visible while its loader is still running."""
    until = time.monotonic()+10
    while True:
        guard()
        timeout_ms = min(1000,int((until-time.monotonic())*1000))
        if timeout_ms<=0:
            break
        try:
            completed_path = query(timeout_ms)
        except OSError as error:
            # Retry only this read-only snapshot on a timeout or busy console pipe.
            if not isinstance(error,TimeoutError) and getattr(error,'winerror',None) not in (121,231):
                raise
            completed_path = None
        remaining = until-time.monotonic()
        if remaining<=0:
            break
        if completed_path==expected_path:
            return
        time.sleep(min(.08,remaining))
    raise TimeoutError('Expected field load did not complete during protected startup')


def probe(job, profile, identity, contract, output, inputs, guard, observe):
    from console import execute

    dll,injector,lua = prepare_native_stage(output,inputs,probe_code=DELIVERY_PROBE)
    stage_sha = digest(dll)
    identity_file = output/'native-baseline-identity.json'
    baseline = output/'frame-original.json'
    write_json(identity_file,identity)
    result = dict(format=FORMAT,version=2,status='running',game=profile['id'],identity=identity,
                  stage=stage_sha,injector=digest(injector),probe_sha256=digest(lua),updates=[])

    def loaded():
        return candidate_module(job.pid,profile,identity,dll,stage_sha)

    def originals(*,verify):
        original = dict(frame=framework.capture(identity_file,baseline,verify=verify,require_owner=False),
                        loader=scene_loads.verify_original_loader(job.pid,profile))
        check_restoration(original,profile,identity,verify,require_owner=False)
        return original

    attaching = False
    attached = False
    failure = None
    try:
        guard()
        require(loaded() is None, 'Owned process already has a native stage')
        result['originals'] = originals(verify=False)
        require(loaded() is None, 'Owned process gained a native stage during preflight')
        guard()
        attaching = True
        result['attach_started_ns'] = time.monotonic_ns()
        command([injector,job.pid,dll],'attach',8,output)
        attached = True
        result['stage_module'] = loaded()
        result['attach_finished_ns'] = time.monotonic_ns()
        require(result['stage_module'] is not None, 'Early candidate stage did not load')
        observe(dict(identity,modules=[result['stage_module']]))
        require(loaded()==result['stage_module'], 'Candidate changed during protected startup')
        wait_for_completion(FIELDS[profile['id']][2],lambda ms: execute(job.pid,MOD,READY_QUERY,ms),guard)
        wait_for_owner_updates(job.pid,guard,result['updates'])
        require(loaded()==result['stage_module'], 'Candidate changed before Scene history read')
        first = scene_loads.capture(job.pid,profile)
        guard()
        history = decode(execute(job.pid,MOD,QUERY,1000))
        last = scene_loads.capture(job.pid,profile)
        guard()
        require(loaded()==result['stage_module'], 'Candidate changed during Scene history read')
        result['observation'] = dict(before=first,after=last,history=history)
        check_observation(result['observation'],contract)
        delivery = result['delivery'] = {}
        delivery['before_cancel'] = decode_delivery(execute(job.pid,MOD,DELIVERY_QUERY,1000))
        guard()
        cancel_code = "return fdk.cancel_timer(scene_token),fdk.cancel_timer(scene_token),probe_updates"
        cancelled = execute(job.pid,MOD,cancel_code,1000).split('\t')
        require(len(cancelled)==3 and cancelled[:2]==['true','false'], 'Scene callback timer cancellation differs')
        delivery['cancel'] = dict(first=cancelled[0]=='true',again=cancelled[1]=='true',updates=number(cancelled[2]))
        wait_for_owner_updates(job.pid,guard,[])
        delivery['after_cancel'] = decode_delivery(execute(job.pid,MOD,DELIVERY_QUERY,1000))
        guard()
        require(loaded()==result['stage_module'], 'Candidate changed during Scene callback verification')
        check_delivery(delivery,history)
        result['status'] = 'observed'
    except (OSError, RuntimeError, ValueError, KeyboardInterrupt) as error:
        failure = error
        result.update(status='failed',error=str(error)[:512])
        raise
    finally:
        try:
            if attaching:
                if not attached and not isinstance(failure,TimeoutError):
                    try:
                        result['restoration'] = originals(verify=True)
                    except (OSError,RuntimeError,ValueError) as error:
                        result['pre_detach_originals_error'] = str(error)[:512]
                if 'restoration' not in result and loaded() is not None:
                    command([injector,job.pid,dll,'--detach'],'detach',8,output)
                until = time.monotonic()+3
                while 'restoration' not in result:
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
            if failure is None:
                raise
        finally:
            write_json(output/'scene-history.json',result)


def audit(folder, expected_sha, profile, identity, stage_sha, contract, native_window, observed_window):
    row,sha = load(regular(folder/'scene-history.json'),limit=128*1024)
    require(sha==expected_sha and row['format']==FORMAT and type(row['version']) is int and row['version'] in (1,2) and
            row['status']=='passed' and row['game']==profile['id'] and equal(row['identity'],identity),
            'Linked Scene history receipt differs')
    require(row['version']==2 or profile['id'] in NORDICS,
            'Scene history for this profile requires callback evidence')
    module = row['stage_module']
    require(valid_digest(stage_sha) and row['stage']==module['disk_sha256']==stage_sha and
            module['name'].lower()=='fdkss.dll' and PureWindowsPath(module['path']).name.lower()=='fdkss.dll' and
            digest(checked_binary(folder/'stage/fdkss.dll'))==stage_sha and
            digest(checked_binary(folder/'stage/fdkss_inject.exe'))==row['injector'], 'Archived history stage differs')
    script = regular(folder/'stage/Mods'/MOD/'Scripts/main.lua')
    expected_code = DELIVERY_PROBE if row['version']==2 else PROBE_CODE
    require(script.stat().st_size<=1024 and script.read_text(encoding='utf8')==expected_code and digest(script)==row['probe_sha256'],
            'Archived history probe differs')
    check_restoration(row['originals'],profile,identity,False,require_owner=False)
    check_restoration(row['restoration'],profile,identity,True)
    restored = row['restoration']['frame']['fdkss_modules']
    expected_module = {key:module[key] for key in ('name','path','base','size')}
    require(restored==[] or equal(restored,[expected_module]), 'Restored history module identity differs')
    for name,phase in [('frame-original.json','originals'),('frame-original.json.verified.json','restoration')]:
        saved,_ = load(regular(folder/name),limit=16*1024)
        require(equal(saved,row[phase]['frame']), 'Linked history Framework original differs')
    began,ended = row['attach_started_ns'],row['attach_finished_ns']
    require(type(began) is int and type(ended) is int and native_window[0]<=began<ended<=observed_window[0] and
            ended-began<=8_000_000_000, 'History attachment did not precede field observation')
    updates = row['updates']
    require(isinstance(updates,list) and 2<=len(updates)<=160 and all(type(n) is int and 0<=n<(1<<63) for n in updates) and
            updates[-1]>updates[0], 'History owner updates did not advance')
    summary = check_observation(row['observation'],contract)
    require(('delivery' in row)==(row['version']==2), 'Scene history callback receipt differs')
    if row['version']==2:
        summary['callback_delivery'] = check_delivery(row['delivery'],row['observation']['history'])
    return module,summary
