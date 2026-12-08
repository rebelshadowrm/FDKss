"""Compare a pinned Sky Lua copy against independent field and Actor reads."""
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
import shutil
import struct
import subprocess
import sys
import time

from game_process_resources import check_identity
from known_field import PROFILES as SKY_FIELDS, capture_from
from live_actor_query_report import digest as valid_digest, fields, load, require
from passive_game_report import equal, regular
from run_sky2_integration import digest


MOD = 'SceneObjectCopyProbe'
PROBE_CODE = 'probe_updates = 0\nfdk.on("update", function() probe_updates = probe_updates+1 end)\n'
ROOT = Path(__file__).resolve().parents[1]
ACTOR_CLASS = '.?AVActor@chara@sora@@'
MAX_BINARY_BYTES = 32 * 1024 * 1024
RESOURCE_SCOPE = 'Copied class/name occurrences through the pinned Sky owner and external table'


def checked_binary(path):
    path = regular(path)
    if path.stat().st_size > MAX_BINARY_BYTES or path.is_junction():
        raise ValueError('Expected bounded regular native stage file')
    return path


def stage_inputs(directory, expected_sha256, *, game=None):
    from isolated_scene_field import FIELDS as PROTECTED_SCENES

    require(valid_digest(expected_sha256), 'Explicit lowercase candidate DLL SHA-256 required')
    directory = directory.absolute()
    require(not any(path.is_symlink() or path.is_junction() for path in (directory, *directory.parents)),
            'Native stage must be outside any linked directory')
    dll = checked_binary(directory/'fdkss.dll')
    injector = checked_binary(directory/'fdkss_inject.exe')
    require(digest(dll) == expected_sha256, 'Candidate DLL hash differs')
    if game in PROTECTED_SCENES:
        regular(ROOT/'tools/verify_framework_restoration.py')
        header = ROOT/'tools/framework_profiles.h'
        regular(header if header.exists() else ROOT/'src/windows/framework_profiles.h')
    else:
        for relative in ('tools/verify_sky_restoration.py', 'src/windows/sky1.cpp', 'src/windows/sky2_lifetimes.inc',
                         'include/fdkss/sky1_actor_types.inc', 'include/fdkss/sky2_actor_types.inc'):
            regular(ROOT/relative)
    return {dll: expected_sha256, injector: digest(injector)}


def write_json(path, data):
    with path.open('x', encoding='utf8') as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write('\n')


def original_body(originals,ranges,body_sha,tail_sha,label):
    start = ranges[0][0]
    end = ranges[-1][0]+ranges[-1][1]
    rows = sorted((row for row in originals['bodies'] if start<=row['rva']<end),key=lambda row:row['rva'])
    require(tuple((row['rva'],row['size']) for row in rows)==ranges, f'{label} original unwind ranges differ')
    parts = []
    for row in rows:
        raw = row['hex']
        require(isinstance(raw,str) and re.fullmatch(f"[0-9a-f]{{{row['size']*2}}}",raw) is not None,
                f'{label} original range bytes differ')
        part = bytes.fromhex(raw)
        require(hashlib.sha256(part).hexdigest()==row['observed_before_sha256']==row['expected_sha256'],
                f'{label} original range fingerprint differs')
        parts.append(part)
    code = b''.join(parts)
    require(hashlib.sha256(code).hexdigest()==body_sha and hashlib.sha256(code[5:]).hexdigest()==tail_sha,
            f'{label} original bytes differ')
    return code


def field_array(process, address):
    storage, count, capacity = struct.unpack('<3Q', process.read(address, 24))
    if count > capacity or capacity > 16384 or count and (storage < 0x10000 or storage % 8):
        raise ValueError('Independent field array failed bounds')
    return struct.unpack(f'<{count}Q', process.read(storage, 8*count)) if count else ()


def copied_name(process, address):
    raw = process.read(address + 0x10, 32)
    if b'\0' not in raw:
        raise ValueError('Independent stored Actor name lacks its terminator')
    return raw.split(b'\0', 1)[0]


def independent_matches(process, game, scene, target):
    bindings = SKY_FIELDS[game]
    pending = [scene]
    scenes, seen = set(), set()
    matches = []
    occurrences = 0
    while pending:
        current = pending.pop()
        if (current in scenes or len(scenes) >= 256 or
                process.pointer(current) != process.base + bindings['scene_table']):
            raise ValueError('Independent scene tree has an unknown or repeated receiver')
        scenes.add(current)
        for actor in field_array(process, current + 0x158):
            if not actor or process.pointer(actor) != process.base + bindings['actor_table']:
                continue
            if game == 'sky2' and actor in seen:
                continue
            seen.add(actor)
            occurrences += 1
            if occurrences > 16384:
                raise ValueError('Independent Actor set exceeds the bounded contract')
            name = copied_name(process, actor)
            if target in name:
                matches.append(name)
        if game == 'sky2':
            pending.extend(field_array(process, current + 0x170))
        if len(scenes) + len(pending) > 256:
            raise ValueError('Independent scene set exceeds the bounded contract')
    return dict(count=min(256, len(matches)), truncated=len(matches)>256,
                exact_name_matches=sum(name == target for name in matches[:256]))


def independent_player(job, profile, before, contract):
    from game_live_backend import ProfileProcess
    from run_isolated_game_test import field_matches
    from runtime_status import opened_process_identity

    with ProfileProcess(job.pid, profile) as process:
        identity = opened_process_identity(process, profile)
        check_identity(identity, profile, before['pid'], before['creation_filetime'])
        if identity['path'] != before['path'] or identity['image_base'] != before['image_base']:
            raise ValueError('Independent check opened the wrong executable identity')
        value = capture_from(process, profile)
        if not field_matches(value, contract):
            raise ValueError('Current field differs from the safe saved fixture')
        player = int(value['player_address'], 16)
        names = [copied_name(process, player), copied_name(process, player)]
        classes = [process.class_name(player), process.class_name(player)]
        if names[0] != names[1] or classes != [ACTOR_CLASS] * 2:
            raise ValueError('Independent player name or class disagreed')
        matches = independent_matches(process, profile['id'], int(value['scene_address'],16), names[0])
        final = capture_from(process, profile)
        if not field_matches(final, contract) or final['player_address'] != value['player_address']:
            raise ValueError('Player receiver changed during name copy')
        return dict(map_id=value['map_id'], address=value['player_address'], class_name=classes[0],
                    name_hex=names[0].hex(), matches=matches)


def command(args, label, limit, out):
    try:
        child = subprocess.run([str(arg) for arg in args], cwd=ROOT, capture_output=True, text=True, encoding='utf8',
                               creationflags=subprocess.CREATE_NO_WINDOW, timeout=limit)
    except subprocess.TimeoutExpired as error:
        write_json(out/(label+'.json'), dict(status='timed-out'))
        raise TimeoutError(f'{label} timed out; process state requires independent verification') from error
    write_json(out/(label+'.json'), dict(exit_code=child.returncode, stdout=child.stdout, stderr=child.stderr))
    if child.returncode != 0:
        raise RuntimeError((child.stderr or child.stdout).strip()[-512:])
    return child.stdout


def prepare_native_stage(output, stage_input, *, probe_code=PROBE_CODE):
    stage = output/'stage'
    stage.mkdir(parents=True)
    dll = stage/'fdkss.dll'
    injector = stage/'fdkss_inject.exe'
    for source, sha in stage_input.items():
        path = stage/source.name
        shutil.copy2(checked_binary(source), path)
        if digest(path) != sha:
            raise ValueError('Private stage copy differs from its exact build')
    mod = stage/'Mods'/MOD
    (mod/'Scripts').mkdir(parents=True)
    (mod/'enabled.txt').touch()
    lua = mod/'Scripts/main.lua'
    lua.write_text(probe_code, encoding='utf8')
    return dll,injector,lua


def candidate_module(pid, profile, before, dll, stage_sha):
    from runtime_status import process_identity

    current = process_identity(pid, profile)
    check_identity(current, profile, before['pid'], before['creation_filetime'])
    if current['path'] != before['path'] or current['image_base'] != before['image_base']:
        raise ValueError('Owned process changed around native stage')
    if not current['modules']:
        return None
    module, = current['modules']
    if Path(module['path']).resolve() != dll.resolve() or module['disk_sha256'] != stage_sha:
        raise ValueError('Loaded stage is not the private candidate')
    return module


def wait_for_owner_updates(pid, guard, updates):
    from console import execute

    until = time.monotonic()+6
    while time.monotonic()<until and (len(updates)<2 or updates[-1] <= updates[0]):
        guard()
        try:
            result = execute(pid, MOD, 'return probe_updates', 750)
            updates.append(int(result))
        except (OSError, RuntimeError):
            pass
        time.sleep(.04)
    if len(updates)<2 or updates[-1] <= updates[0]:
        raise RuntimeError('No live Lua owner advancement on the separate desktop')


def probe(job, profile, before, contract, output, stage_input, guard, *, actor_methods=False, authored=None,
          time_scale=False,placement=False,resource_edit=False,startup_field=None):
    from console import execute

    dll,injector,lua = prepare_native_stage(output, stage_input)
    if startup_field is not None:
        from isolated_resource_startup import stage_journals
        candidate = next(path.parent for path in stage_input if path.name == dll.name)
        journals = stage_journals(candidate, dll.parent)
    identity = output/'native-baseline-identity.json'
    originals = output/'originals.json'
    write_json(identity, before)
    restoration = [sys.executable, ROOT/'tools/verify_sky_restoration.py', identity, originals]
    guard()
    command(restoration+['--before-attach','--with-resources'], 'capture-originals', 8, output)
    copied = dict(format='fdkss.isolated-copy-search', version=1, scope=RESOURCE_SCOPE, status='running',
                  stage=digest(dll), injector=digest(injector), probe_sha256=digest(lua), originals_sha256=digest(originals),
                  game=profile['id'], identity=before)

    def loaded_stage():
        return candidate_module(job.pid, profile, before, dll, copied['stage'])

    attach_requested = False
    try:
        guard()
        attach_requested = True
        command([injector, job.pid, dll], 'attach', 8, output)
        copied['stage_module'] = loaded_stage()
        if copied['stage_module'] is None:
            raise ValueError('The selected stage did not load')
        if startup_field is not None:
            copied['resource_startup'] = dict(scripts=journals, loaded_ns=time.monotonic_ns())
            startup_field(dict(before,modules=[copied['stage_module']]))
            guard()
            require(loaded_stage()==copied['stage_module'],'Journal candidate changed during field resume')
        copied['updates'] = []
        wait_for_owner_updates(job.pid, guard, copied['updates'])
        before_copy = independent_player(job, profile, before, contract)
        name = ''.join('\\%03d' % word for word in bytes.fromhex(before_copy['name_hex']))
        query = f'''
local found = fdk.copy_scene_objects(256,{json.dumps(before_copy['class_name'])},"{name}",false)
local needle = "{before_copy['name_hex']}"
local matches = 0
for _, row in ipairs(found.records) do
    local encoded = row.name:gsub(".", function(ch) return string.format("%02x",ch:byte()) end)
    if row.class_name == {json.dumps(before_copy['class_name'])} and encoded == needle then matches = matches + 1 end
    assert(getmetatable(row) == nil and row.address == nil and row.token == nil)
end
return matches,#found.records,found.truncated,probe_updates
'''
        copied['api'] = execute(job.pid, MOD, query, 1500).split('\t')
        copied['memory_before'] = before_copy
        copied['memory_after'] = independent_player(job, profile, before, contract)
        check_comparison(copied)
        if startup_field is not None:
            identity_with_stage = dict(before,modules=[copied['stage_module']])
            if profile['id'] == 'sky1':
                from isolated_resource_startup import read_sky1_member
                member = read_sky1_member(job.pid,profile,identity_with_stage,contract,before_copy['address'])
            else:
                from isolated_player_resource import original_bytes, read_member
                original,_ = load(regular(originals),limit=1024*1024)
                member = read_member(job.pid,profile,identity_with_stage,contract,before_copy['address'],original_bytes(original))
            copied['resource_startup']['member'] = member
        if actor_methods:
            from isolated_actor_methods import probe as probe_methods

            copied['actor_methods'] = probe_methods(job.pid, profile, before, copied['stage_module'], contract,
                before_copy['address'], lambda code: execute(job.pid, MOD, code, 1200), guard)
        if placement or resource_edit:
            def edit_query(code):
                guard()
                require(loaded_stage()==copied['stage_module'],'Native edit candidate changed before Lua execution')
                return execute(job.pid,MOD,code,1200)

            original,_ = load(regular(originals),limit=1024*1024)
            identity_with_stage = dict(before,modules=[copied['stage_module']])
        if placement:
            from isolated_actor_placement import original_bytes, probe as probe_placement

            copied['placement'] = {}
            probe_placement(job.pid,profile,identity_with_stage,contract,before_copy['address'],
                            edit_query,guard,original_bytes(original),copied['placement'])
        if resource_edit:
            from isolated_player_resource import original_bytes, probe as probe_resource

            copied['resource_edit'] = {}
            probe_resource(job.pid,profile,identity_with_stage,contract,before_copy['address'],
                           edit_query,guard,original_bytes(original),copied['resource_edit'])
        if authored is not None:
            from isolated_script_authoring import probe as probe_script

            copied['authored_script'] = probe_script(output, authored, lambda code: execute(job.pid, MOD, code, 1200), guard)
        if time_scale:
            from isolated_time_scale import probe as probe_scale

            copied['time_scale'] = {}
            probe_scale(job.pid,profile,before,copied['stage_module'],lambda code: execute(job.pid,MOD,code,1200),
                        guard,copied['time_scale'])
        copied['status'] = 'observed'
    except (OSError, RuntimeError, ValueError, KeyboardInterrupt) as error:
        copied.update(status='failed', error=str(error))
        raise
    finally:
        try:
            if attach_requested:
                if loaded_stage() is None:
                    raise ValueError('No candidate stage identity for verified detach')
                command([injector, job.pid, dll, '--detach'], 'detach', 8, output)
                until = time.monotonic()+3
                while True:
                    completed = subprocess.run([str(arg) for arg in restoration+['--verify']], cwd=ROOT,
                                               capture_output=True, text=True, encoding='utf8',
                                               creationflags=subprocess.CREATE_NO_WINDOW, timeout=3)
                    if completed.returncode == 0:
                        copied['restoration'] = json.loads(completed.stdout)
                        if time_scale and 'before' in copied.get('time_scale',{}):
                            from isolated_time_scale import check, read_scale

                            copied['time_scale']['restored'] = read_scale(job.pid,profile,before,copied['stage_module'],restored=True)
                            if copied['status']=='observed':
                                check(copied['time_scale'],profile,before)
                        if copied['status'] == 'observed':
                            if startup_field is not None:
                                copied['resource_startup']['log_sha256'] = digest(regular(dll.parent/'FDKss.log'))
                            copied['status'] = 'passed'
                        break
                    if time.monotonic() >= until or 'Restoration incomplete:' not in completed.stderr:
                        raise ValueError(completed.stderr.strip()[-512:])
                    time.sleep(.1)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            copied.update(status='failed', detach_error=str(error))
        finally:
            write_json(output/'lua-copy.json', copied)
        if copied.get('detach_error'):
            raise RuntimeError(copied['detach_error'])
    if startup_field is not None:
        module = loaded_stage()
        return dict(before,modules=[module] if module is not None else [])


def check_comparison(value):
    updates = value['updates']
    require(isinstance(updates, list) and 2 <= len(updates) <= 160 and all(type(n) is int and n >= 0 for n in updates) and
            updates[-1] > updates[0], 'Native owner did not advance')
    before = value['memory_before']
    require(equal(before, value['memory_after']) and before['class_name'] == ACTOR_CLASS,
            'Independent stored Actor evidence changed around Lua query')
    expected = before['matches']
    fields(expected, 'count truncated exact_name_matches')
    require(type(expected['count']) is int and type(expected['exact_name_matches']) is int and
            1 <= expected['exact_name_matches'] <= expected['count'] <= 256 and type(expected['truncated']) is bool,
            'Invalid independent Actor match counts')
    api = value['api']
    require(isinstance(api, list) and len(api) == 4 and
            api[:3] == [str(expected['exact_name_matches']), str(expected['count']), str(expected['truncated']).lower()] and
            type(api[3]) is str and api[3].isascii() and api[3].isdigit() and len(api[3]) <= 16 and int(api[3]) >= updates[-1],
            'Independent stored Actor matches differ from the new Lua copy')
    return expected


def audit(folder, expected_hash, profile, identity, stage_sha256, contract, *, actor_methods=False, authored_script=False,
          time_scale=False,placement=False,resource_edit=False,resource_startup=False):
    path = regular(folder/'lua-copy.json')
    value, sha = load(path, limit=64 * 1024)
    require(sha == expected_hash and value['format'] == 'fdkss.isolated-copy-search' and
            type(value['version']) is int and value['version'] == 1 and value['scope'] == RESOURCE_SCOPE and
            value['status'] == 'passed' and value['game'] == profile['id'] and equal(value['identity'], identity),
            'Linked native copy-search receipt differs')
    stage = value['stage_module']
    require(valid_digest(stage_sha256) and value['stage'] == stage_sha256 == stage['disk_sha256'] and
            stage['name'].lower() == 'fdkss.dll' and PureWindowsPath(stage['path']).name.lower() == 'fdkss.dll',
            'Native copy-search stage identity differs')
    dll = checked_binary(folder/'stage/fdkss.dll')
    injector = checked_binary(folder/'stage/fdkss_inject.exe')
    source = regular(folder/'stage/Mods'/MOD/'Scripts/main.lua')
    require(digest(dll) == stage_sha256 and digest(injector) == value['injector'],
            'Archived native binaries differ')
    require(source.stat().st_size < 1024 and source.read_text(encoding='utf8') == PROBE_CODE and
            digest(source) == value['probe_sha256'], 'Archived native probe differs')
    originals, originals_sha = load(regular(folder/'originals.json'), limit=1024 * 1024)
    verified, _ = load(regular(folder/'originals.json.verified.json'), limit=64 * 1024)
    require(originals_sha == value['originals_sha256'] and equal(value['restoration'], verified),
            'Linked independent restoration evidence differs')
    for field in ('pid', 'creation_filetime'):
        require(verified[field] == originals[field] == identity[field], 'Restoration identity differs from the owned game')
    require(verified['verified'] is True and verified['slots'] == len(originals['slots']) > 0 and
            verified['complete_bodies'] == len(originals['bodies']) > 0 and
            verified['input_imports'] == len(originals['imports']) > 0,
            'Owned native originals are missing or unresolved')
    expected = check_comparison(value)
    map_id = contract['map_id']
    require(value['memory_before']['map_id'] == map_id, 'Native probe loaded a different known field')
    require(('actor_methods' in value) == actor_methods, 'Actor method check does not match the request')
    require(('authored_script' in value) == authored_script, 'Authored script check does not match the request')
    require(('time_scale' in value)==time_scale, 'Conditional time-scale check does not match the request')
    require(('placement' in value)==placement, 'Placement check does not match the request')
    require(('resource_edit' in value)==resource_edit, 'CP edit check does not match the request')
    require(('resource_startup' in value)==resource_startup, 'Resource startup evidence differs from the selection')
    result = dict(stage_sha256=stage_sha256, matched_records=expected['count'],
                  truncated=expected['truncated'], originals_restored=True)
    if actor_methods:
        from isolated_actor_methods import matches

        result['actor_methods'] = matches(value['actor_methods'], map_id, value['memory_before']['address'])
    if authored_script:
        from isolated_script_authoring import check

        result['authored_script'] = check(value['authored_script'], folder)
    if time_scale:
        from isolated_time_scale import check

        result['time_scale'] = check(value['time_scale'],profile,identity)
    if placement:
        from isolated_actor_placement import check, original_bytes

        original_bytes(originals)
        result['placement'] = check(value['placement'],contract,value['memory_before']['address'])
    if resource_edit:
        from isolated_player_resource import check, original_bytes

        original_bytes(originals)
        result['resource_edit'] = check(value['resource_edit'],identity,contract,value['memory_before']['address'])
    return result
