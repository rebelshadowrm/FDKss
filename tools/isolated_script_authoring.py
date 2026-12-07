"""Compile and verify one original private VM job on a protected copied field."""
import hashlib
import json
from pathlib import Path
import subprocess
import time

from compile_script import compile_source
from live_actor_query_report import fields, load, require
from passive_game_report import regular
from run_sky2_integration import digest


INPUT = 'wait-and-scale.fdk-asm.json'
OUTPUT = 'wait-and-scale.scp'
PREVIEW_OUTPUT = 'job-preview-vectors.scp'
JOB_RELOAD = 'authored-job-reload.json'
INSTRUMENT = 'fdkss_vm_instrument.exe'
PREFLIGHT_DIR = 'authored-preflight'
FUNCTION = 'WaitAndScale'
QUANTUM = 5
EXPECTED = 47
ROOT = Path(__file__).resolve().parents[1]
PREVIEW_EXPECTED = ['47','private-wait','nil','pure','true','private-timer-read','true','true','true','0','0','0']


def compile_fixture(path):
    path = regular(path)
    document, source_sha = load(path,limit=16*1024)
    data = compile_source(document)
    function = document['functions'][0]
    require(len(data)<=4096 and len(document['functions'])==1 and function['name']==FUNCTION and
            function.get('inputs')==1 and function.get('defaults')==[14] and
            ['wait',.15] in function['code'] and ['multiply'] in function['code'] and ['add'] in function['code'],
            'Authored fixture program differs')
    return source_sha, data


def prepare(source=None):
    if source is None:
        source = ROOT/'examples/scripts'/INPUT
    source_sha, data = compile_fixture(source)
    return source, source_sha, data


def check_structure(value):
    fields(value,'format version root_index mode function_count instruction_count runtime_verified')
    require(value['format']=='fdkss.vm.job.structure' and type(value['version']) is int and value['version']==1 and
            type(value['root_index']) is int and value['root_index']==0 and value['mode']=='private-wait' and
            type(value['function_count']) is int and value['function_count']==1 and
            type(value['instruction_count']) is int and 1<=value['instruction_count']<=65536 and
            value['runtime_verified'] is False, 'Authored fixture structure differs')
    return value


def preflight(stage, compiled_dir):
    from isolated_copy_search import checked_binary

    tool = checked_binary(stage/'bin'/INSTRUMENT)
    tool_sha = digest(checked_binary(compiled_dir/INSTRUMENT))
    require(digest(tool)==tool_sha,'Staged VM structure checker differs from the Release build')
    source = stage/'examples/scripts'/INPUT
    _, source_sha, code = prepare(source)
    folder = stage/PREFLIGHT_DIR
    folder.mkdir()
    with source.open('rb') as stream:
        raw = stream.read(16*1024+1)
    require(len(raw)<=16*1024 and hashlib.sha256(raw).hexdigest()==source_sha,'Staged authored source changed')
    with (folder/INPUT).open('xb') as stream:
        stream.write(raw)
    program = folder/OUTPUT
    with program.open('xb') as stream:
        stream.write(code)
    try:
        completed = subprocess.run([str(tool),str(program),'0','--check-job'],cwd=folder,capture_output=True,
                                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=5)
    except subprocess.TimeoutExpired as error:
        raise ValueError('Authored job structure checker timed out before launch') from error
    require(completed.returncode==0 and not completed.stderr and 1<=len(completed.stdout)<=4096,
            'Authored job structure checker refused before launch: '+completed.stderr[:384].decode('utf8','replace').strip())
    structure = check_structure(json.loads(completed.stdout))
    compiled_sha = hashlib.sha256(code).hexdigest()
    require(digest(tool)==tool_sha and digest(program)==compiled_sha,'Authored preflight input or tool changed')
    receipt = folder/'result.json'
    with receipt.open('x',encoding='utf8') as stream:
        json.dump(dict(version=1,source_sha256=source_sha,compiled_sha256=compiled_sha,tool_sha256=tool_sha,
                       structure=structure),stream,indent=2)
        stream.write('\n')
    return digest(receipt)


def verify_preflight(stage, expected_sha):
    from isolated_copy_search import checked_binary

    folder = stage/PREFLIGHT_DIR
    require(not any(path.is_symlink() or path.is_junction() for path in
                    (folder,stage/'examples',stage/'examples/scripts')), 'Linked authored preflight artifact refused')
    row,sha = load(regular(folder/'result.json'),limit=4096)
    fields(row,'version source_sha256 compiled_sha256 tool_sha256 structure')
    require(sha==expected_sha and type(row['version']) is int and row['version']==1,
            'Authored preflight receipt differs')
    check_structure(row['structure'])
    prepared = prepare(folder/INPUT)
    _, source_sha, code = prepared
    program = regular(folder/OUTPUT)
    with program.open('rb') as stream:
        saved_code = stream.read(len(code)+1)
    tool = checked_binary(stage/'bin'/INSTRUMENT)
    require(source_sha==row['source_sha256']==digest(regular(stage/'examples/scripts'/INPUT)) and
            saved_code==code and hashlib.sha256(saved_code).hexdigest()==row['compiled_sha256'] and
            digest(tool)==row['tool_sha256'], 'Authored preflight source, compiled input or checker differs')
    return row,prepared


def verify_live_preflight(folder, row):
    require(digest(regular(folder/INPUT))==row['source_sha256'] and
            digest(regular(folder/OUTPUT))==row['compiled_sha256'], 'Live authored program differs from its offline preflight')


def preview_vectors():
    return compile_source(dict(format='fdk-asm-1',functions=[
        dict(name='Empty',code=[['return']]),
        dict(name='ReadTimer',code=[['read_timer'],['return']]),
        dict(name='Mixed',code=[['wait',.01],['read_timer'],['return']]),
        dict(name='SyncNative',code=[['push',-2],['native_abs'],['return']]),
    ]))


def lua_bytes(value):
    return ''.join('\\%03d' % byte for byte in value)


def integer_cell(value, maximum):
    require(isinstance(value,str) and value.isascii() and value.isdigit() and len(value)<=19,
            'Invalid authored job receipt integer')
    number = int(value)
    require(number<=maximum,'Authored job receipt integer exceeds its bound')
    return number


def check_job_discard(receipt):
    fields(receipt,'queued before after')
    queued = receipt['queued']
    require(isinstance(queued,list) and len(queued)==5 and queued[2:]==['queued','0','false'],
            'Queued authored job did not refuse result discard')
    first, selected = [integer_cell(cell,(1<<63)-1) for cell in queued[:2]]
    require(0<first<selected,'Selected authored discard job ID differs')
    before = receipt['before']
    require(isinstance(before,list) and len(before)==7 and before[:2]==['complete',str(EXPECTED)] and
            integer_cell(before[2],2048)>0 and before[3:]==[f'{first},{selected}','0','2','0'],
            'Authored job discard did not establish two retained results')
    require(receipt['after']==['true','false','true',str(EXPECTED),str(first),'0','1','0','complete'],
            'Authored result discard, held copy or sibling job differs')
    return dict(discarded_id=selected, retained_before=2, retained_after=1, held_result=EXPECTED)


def observe_job_discard(compiled,query,guard):
    queued = query(f'''
authored_discard_id = fdk.call_compiled_async("{lua_bytes(compiled)}", "{FUNCTION}", {QUANTUM})
local job = assert(fdk.script_job_result(authored_discard_id))
return authored_id,authored_discard_id,job.status,job.slices,fdk.discard_script_job_result(authored_discard_id)
''').split('\t')
    until = time.monotonic()+3
    for _ in range(20):
        guard()
        before = query('''
local job = assert(fdk.script_job_result(authored_discard_id))
local active,retained,bytes = fdk.invoke('engine.vm_job_counts')
return job.status,job.result,job.slices,table.concat(fdk.script_job_ids(),','),active,retained,bytes
''').split('\t')
        if before[0]=='complete':
            break
        if before[0] not in ('queued','running') or time.monotonic()>=until:
            raise ValueError('Selected authored discard job did not complete')
        time.sleep(.05)
    else:
        raise ValueError('Selected authored discard job exceeded its sample bound')
    guard()
    after = query('''
local held = assert(fdk.script_job_result(authored_discard_id))
assert(held.status=='complete')
local first = fdk.discard_script_job_result(authored_discard_id)
local again = fdk.discard_script_job_result(authored_discard_id)
local active,retained,bytes = fdk.invoke('engine.vm_job_counts')
return first,again,fdk.script_job_result(authored_discard_id)==nil,held.result,
    table.concat(fdk.script_job_ids(),','),active,retained,bytes,fdk.script_job_result(authored_id).status
''').split('\t')
    receipt = dict(queued=queued,before=before,after=after)
    check_job_discard(receipt)
    return receipt


def check_job_reload(receipt):
    fields(receipt,'version status before queued running request after')
    require(type(receipt['version']) is int and receipt['version']==1 and receipt['status']=='passed',
            'Authored job reload did not pass')
    before, queued = receipt['before'], receipt['queued']
    require(isinstance(before,list) and len(before)==3 and before[0]==before[1] and before[2]=='complete',
            'Completed authored job was absent from its owner list')
    complete_id = integer_cell(before[0],(1<<63)-1)
    require(complete_id>0 and isinstance(queued,list) and len(queued)==7,
            'Authored job enqueue receipt differs')
    pending_id = integer_cell(queued[0],(1<<63)-1)
    require(pending_id>complete_id and queued[1]==f'{complete_id},{pending_id}' and
            queued[2:6]==['queued','0','1','1'] and integer_cell(queued[6],32*1024*1024)>0,
            'Queued and retained authored job IDs differ')
    running = receipt['running']
    require(isinstance(running,list) and 1<=len(running)<=20,'Invalid running job sample count')
    for index,row in enumerate(running):
        require(isinstance(row,list) and len(row)==3 and row[2]==queued[1], 'Owned job IDs changed before reload')
        if index==len(running)-1:
            require(row[0]=='running' and integer_cell(row[1],2048)>0,'Expected an active authored wait before reload')
        else:
            require(row[:2]==['queued','0'],'Unexpected wait state before reload')
    require(receipt['request']=='queued','Mod reload request refused')
    after = receipt['after']
    require(isinstance(after,list) and 1<=len(after)<=20,'Invalid reload sample count')
    for row in after:
        require(isinstance(row,list) and len(row)==8 and all(row[i] in ('true','false') for i in (0,2,3)),
                'Authored job reload sample shape differs')
        for i,maximum in ((1,24),(4,8),(5,16),(6,32*1024*1024),(7,(1<<63)-1)):
            integer_cell(row[i],maximum)
    final = after[-1]
    require(isinstance(final,list) and len(final)==8 and final[:7]==['true','0','true','true','0','0','0'] and
            integer_cell(final[7],(1<<63)-1)>0,'Old jobs, storage or state survived mod reload')
    return dict(ids=[complete_id,pending_id],queued_and_retained=2,old_ids_unavailable=True,active_bytes_after_reload=0)


def observe_job_reload(folder,query,guard):
    receipt = dict(version=1,status='running')
    path = folder/JOB_RELOAD
    try:
        receipt['before'] = query("return authored_id,table.concat(fdk.script_job_ids(),','),"
                                  'fdk.script_job_result(authored_id).status').split('\t')
        receipt['queued'] = query('''
authored_reload_pending=fdk.script_wait(10,4)
local job=fdk.script_job_result(authored_reload_pending)
local ids=fdk.script_job_ids()
ids[1]=-1
local active,retained,bytes=fdk.invoke('engine.vm_job_counts')
return authored_reload_pending,table.concat(fdk.script_job_ids(),','),job.status,job.slices,active,retained,bytes
''').split('\t')
        complete_id = integer_cell(receipt['before'][0],(1<<63)-1)
        pending_id = integer_cell(receipt['queued'][0],(1<<63)-1)
        require(0<complete_id<pending_id,'Authored job IDs are out of order')
        samples = receipt['running'] = []
        until = time.monotonic()+3
        while len(samples)<20 and time.monotonic()<until:
            guard()
            row = query('local job=fdk.script_job_result(authored_reload_pending);'
                        "return job.status,job.slices,table.concat(fdk.script_job_ids(),',')").split('\t')
            samples.append(row)
            if row[0]=='running':
                break
            time.sleep(.05)
        else:
            raise ValueError('Authored wait did not reach an active owner slice')
        receipt['request'] = query("return fdk.call('game.request_reload')")
        require(receipt['request']=='queued','Mod reload request refused')
        samples = receipt['after'] = []
        until = time.monotonic()+3
        while len(samples)<20 and time.monotonic()<until:
            guard()
            row = query(f'''
local active,retained,bytes=fdk.invoke('engine.vm_job_counts')
return authored_reload_pending==nil,#fdk.script_job_ids(),fdk.script_job_result({complete_id})==nil,
    fdk.script_job_result({pending_id})==nil,active,retained,bytes,probe_updates
''').split('\t')
            samples.append(row)
            if len(row)==8 and row[:7]==['true','0','true','true','0','0','0'] and row[7]!='0':
                break
            time.sleep(.05)
        else:
            raise ValueError('Authored job ownership or storage did not clear after reload')
        receipt['status']='passed'
        check_job_reload(receipt)
    except (OSError,ValueError,RuntimeError,KeyError,KeyboardInterrupt) as error:
        receipt.update(status='failed',error=dict(type=type(error).__name__,message=str(error)[:512]))
        raise
    finally:
        with path.open('x',encoding='utf8') as stream:
            json.dump(receipt,stream,indent=2)
            stream.write('\n')
    return digest(path)


def probe(folder, prepared, query, guard):
    source, source_sha, compiled = prepared
    with source.open('rb') as stream:
        raw = stream.read(16*1024+1)
    require(len(raw)<=16*1024 and hashlib.sha256(raw).hexdigest()==source_sha, 'Authored source changed before its trial copy')
    with (folder/INPUT).open('xb') as stream:
        stream.write(raw)
    require(digest(folder/INPUT)==source_sha, 'Authored fixture source copy differs')
    with (folder/OUTPUT).open('xb') as stream:
        stream.write(compiled)
    vectors = preview_vectors()
    guard()
    initial = query(f'''
local program = "{lua_bytes(compiled)}"
local active, retained, used = fdk.invoke('engine.vm_job_counts')
assert(active == 0 and retained == 0 and used == 0)
local preview = 'legacy'
if fdk.binding_kind('engine.script_compiled_job_preview') == 'typed' then
    local vectors = "{lua_bytes(vectors)}"
    local wait = fdk.preview_compiled_job(program, "{FUNCTION}")
    local pure = fdk.preview_compiled_job(vectors, 'Empty')
    local timer = fdk.preview_compiled_job(vectors, 'ReadTimer')
    local malformed = not pcall(fdk.preview_compiled_job, program:sub(1,17), "{FUNCTION}")
    local mixed = not pcall(fdk.preview_compiled_job, vectors, 'Mixed')
    local sync_native = not pcall(fdk.preview_compiled_job, vectors, 'SyncNative')
    local active, retained, used = fdk.invoke('engine.vm_job_counts')
    preview = table.concat({{tostring(wait.result),wait.mode,tostring(pure.result),pure.mode,
        tostring(timer.result==0.0 and math.type(timer.result)=='float'),timer.mode,
        tostring(malformed),tostring(mixed),tostring(sync_native),active,retained,used}},'|')
end
local refused = not pcall(fdk.call_compiled_async, program:sub(1,17), "{FUNCTION}", {QUANTUM})
authored_id = fdk.call_compiled_async(program, "{FUNCTION}", {QUANTUM})
program = nil
collectgarbage()
local initial = fdk.script_job_result(authored_id)
authored_callbacks = 0
authored_result = nil
authored_timer = fdk.on_script_job_complete(authored_id, .02, function(record)
    authored_result = record
    authored_callbacks = authored_callbacks + 1
end)
return initial.status, initial.slices, refused, probe_updates, preview
''').split('\t')
    require(len(initial)==5 and initial[:3]==['queued','0','true'], 'Authored job did not start with the expected preflight and queue')
    preview = initial[4].split('|')
    if preview!=['legacy']:
        require(preview==PREVIEW_EXPECTED, 'Authored job preview results or queue counts differ')
        with (folder/PREVIEW_OUTPUT).open('xb') as stream:
            stream.write(vectors)
    until = time.monotonic()+3
    complete = []
    while time.monotonic()<until:
        guard()
        complete = query('''
if authored_callbacks == 0 then return nil end
local job = assert(authored_result)
local active, retained, used = fdk.invoke('engine.vm_job_counts')
return job.status, job.result, math.type(job.result), job.slices, job.failure, authored_callbacks, active, retained, used, probe_updates
''').split('\t')
        if complete!=['nil']:
            break
        time.sleep(.05)
    require(len(complete)==10 and complete[:3]==['complete',str(EXPECTED),'integer'] and
            complete[4:9]==['','1','0','1','0'], 'Authored wait and arithmetic job did not complete as declared')
    guard()
    require(query('return fdk.cancel_timer(authored_timer), authored_callbacks')=='false\t1',
            'Authored job completion timer survived delivery')
    result = dict(source_sha256=source_sha,compiled_sha256=digest(folder/OUTPUT),function=FUNCTION,
                  quantum=QUANTUM,queued=initial[:3],completed=complete[:9],updates=[int(initial[3]),int(complete[9])])
    if preview!=['legacy']:
        result['preview'] = dict(values=preview,vectors_sha256=digest(folder/PREVIEW_OUTPUT))
    if query("return fdk.binding_kind('engine.vm_job_discard')")=='typed':
        result['job_discard'] = observe_job_discard(compiled,query,guard)
    if query("return fdk.binding_kind('engine.vm_job_ids')")=='typed':
        result['job_reload_sha256'] = observe_job_reload(folder,query,guard)
    check(result,folder)
    return result


def check(value, folder):
    previewed = isinstance(value,dict) and 'preview' in value
    reloaded = isinstance(value,dict) and 'job_reload_sha256' in value
    discarded = isinstance(value,dict) and 'job_discard' in value
    fields(value,'source_sha256 compiled_sha256 function quantum queued completed updates' +
           (' preview' if previewed else '') + (' job_reload_sha256' if reloaded else '') +
           (' job_discard' if discarded else ''))
    source_sha, compiled = compile_fixture(folder/INPUT)
    code = regular(folder/OUTPUT)
    require(source_sha==value['source_sha256'] and code.stat().st_size==len(compiled) and code.read_bytes()==compiled and
            digest(code)==value['compiled_sha256'] and value['function']==FUNCTION and
            type(value['quantum']) is int and value['quantum']==QUANTUM, 'Archived authored program differs')
    done = value['completed']
    require(value['queued']==['queued','0','true'] and isinstance(done,list) and len(done)==9 and
            done[:3]==['complete',str(EXPECTED),'integer'] and type(done[3]) is str and
            done[3].isascii() and done[3].isdigit() and len(done[3])<=4 and 1<=int(done[3])<=2048 and
            done[4:]==['','1','0','1','0'], 'Authored job result, preflight or scheduler counts differ')
    updates = value['updates']
    require(isinstance(updates,list) and len(updates)==2 and all(type(n) is int and n>=0 for n in updates) and
            updates[1]>updates[0], 'Authored job has no observed owner progress')
    result = dict(function=FUNCTION,result=EXPECTED,slices=int(done[3]),compiled_bytes=len(compiled),callbacks=1)
    if previewed:
        preview = value['preview']
        fields(preview,'values vectors_sha256')
        vectors = preview_vectors()
        stored = regular(folder/PREVIEW_OUTPUT)
        require(stored.stat().st_size==len(vectors) and stored.read_bytes()==vectors and
                digest(stored)==preview['vectors_sha256'] and preview['values']==PREVIEW_EXPECTED and
                preview['values'][0]==done[1], 'Archived preview vectors or results differ')
        result['preview'] = dict(modes=['private-wait','pure','private-timer-read'],refusals=3,queued_jobs=0)
    if reloaded:
        receipt,sha = load(regular(folder/JOB_RELOAD),limit=16*1024)
        require(sha==value['job_reload_sha256'], 'Authored job reload receipt digest differs')
        result['job_reload'] = check_job_reload(receipt)
    if discarded:
        result['job_discard'] = check_job_discard(value['job_discard'])
        if reloaded:
            completed_id, wait_id = result['job_reload']['ids']
            require(value['job_discard']['queued'][0]==str(completed_id) and
                    completed_id<result['job_discard']['discarded_id']<wait_id,
                    'Authored discard and reload job identities differ')
    return result
