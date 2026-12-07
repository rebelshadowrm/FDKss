"""Pinned Sky field-fixture comparisons using copied, non-atomic observations.

Field layouts reuse the accepted sky1.cpp/sky2.cpp adapters and the separate
sky2_live_backend reader; table identities were checked against each exact PE's
RTTI. Battle layout/limits are backed by battle_root_originals.json and
battle_collection_originals.json (opt-in private evidence), and battle_snapshot.h.
No native functions are called and no receiver is retained between captures.
Repeated reads detect some changes, never lifetime or same-address reuse.
"""
import hashlib
import json
import math
import re
import stat
import struct
from pathlib import Path

from application_state import ObservationTransition

PROFILES = {
    'sky1': dict(executable='sora_1st.exe',
        sha256='4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf',
        manager=0x8fef78, manager_table=0x7f1398, scene_table=0x7f39d8,
        controller_offset=0x640, controller_table=0x7f3478,
        actor_offset=0x40, actor_table=0x7eb7d0,
        battle=0x8fba18, battle_table=0x7dde58, save_name='user.dat'),
    'sky2': dict(executable='sora_2nd.exe',
        sha256='d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf',
        manager=0xc60e08, manager_table=0xb03a98, scene_table=0xb06730,
        controller_offset=0x660, controller_table=0xb05cb8,
        actor_offset=0x60, actor_table=0xafdec8,
        battle=0xc5d768, battle_table=0xaeb7c0, save_name='savedata'),
}
CONTRACT_KEYS = {'format','version','game','build_sha256','fixture_tree_sha256',
                 'save_file','save_sha256','map_id','position','empty_battle'}
COPY_KEYS = {'map_id','position','player_address','scene_address','battle_count','atomic'}
MAX_FILE_BYTES = 64*1024*1024
MAX_TOTAL_BYTES = 128*1024*1024
MAX_FILES = 128


def _profile(profile):
    if not isinstance(profile,dict) or not isinstance(profile.get('id'),str):
        raise ValueError('Exact Sky field profile required')
    own=PROFILES.get(profile.get('id'))
    if own is None or any(profile.get(k)!=own[k] for k in ('executable','sha256')):
        raise ValueError('No known-field reader for this game/build')
    return own


def _position(value):
    try:
        return (isinstance(value,list) and len(value)==3 and
                all(type(n) in (int,float) and math.isfinite(n) for n in value))
    except OverflowError:return False


def _map(value):
    return isinstance(value,str) and 0<len(value)<=31 and all(32<=ord(c)<=126 for c in value)


def _address(value):
    return type(value) is int and 0<value<=(1<<64)-1 and value%8==0


def capture_from(p,profile):
    """Return an owned copy, or None for stable missing roots/empty loading map.

    Stable malformed layouts raise ValueError. Changes seen in a reread raise
    ObservationTransition. Read failures propagate; they are never an empty field.
    The caller supplies an already bound process; capture() adds exact-build guard.
    """
    own=_profile(profile)
    if not _address(p.base):raise ValueError('Invalid process image base')
    observed=[]

    def reread():
        for kind,address,size,old in reversed(observed):
            value=(p.pointer(address) if kind=='pointer' else p.class_name(address)
                   if kind=='class' else p.read(address,size))
            if value!=old:raise ObservationTransition('Known-field source changed during copied observation')

    def require(condition,message):
        if not condition:reread();raise ValueError(message)

    def pointer(address):
        require(_address(address) and address<=(1<<64)-8,'Invalid pointer location')
        value=p.pointer(address);observed.append(('pointer',address,8,value))
        require(value==0 and type(value) is int or _address(value),'Invalid native pointer')
        return value

    def read(address,size):
        require(type(address) is int and 0<address<=(1<<64)-size,'Invalid native read extent')
        value=p.read(address,size);observed.append(('raw',address,size,value))
        require(isinstance(value,bytes) and len(value)==size,'Incomplete native field copy')
        return value

    def identify(address,table,name):
        actual=pointer(address)
        kind=p.class_name(address);observed.append(('class',address,0,kind))
        require(actual==p.base+table and kind==name,'Known-field object identity differs: '+name)

    def unavailable():
        reread();return None

    manager=pointer(p.base+own['manager'])
    if not manager:return unavailable()
    identify(manager,own['manager_table'],'.?AVManager@fieldmap@sora@@')
    scene=pointer(manager+0x108)
    controller=pointer(manager+own['controller_offset'])
    if not scene or not controller:return unavailable()
    identify(scene,own['scene_table'],'.?AVScene@fieldmap@sora@@')
    identify(controller,own['controller_table'],'.?AVPlayer@fieldmap@sora@@')
    actor=pointer(controller+own['actor_offset'])
    if not actor:return unavailable()
    identify(actor,own['actor_table'],'.?AVActor@chara@sora@@')
    map_bytes=read(scene+0x30,32)
    position_bytes=read(actor+0xd8,12)
    battle=pointer(p.base+own['battle'])
    if not battle:return unavailable()
    identify(battle,own['battle_table'],'.?AVManager@battle@sora@@')
    self_pointer=pointer(battle+8)
    storage=pointer(battle+0x2448)
    count_bytes=read(battle+0x2450,4)
    # Validate only after checking every sampled source for a transition.
    reread()
    count=struct.unpack('<i',count_bytes)[0]
    if self_pointer!=battle or storage!=battle+0x2218 or not 0<=count<=70:
        raise ValueError('Known-field battle header differs from inline roster contract')
    if b'\0' not in map_bytes:raise ValueError('Known-field map is not NUL terminated')
    map_raw=map_bytes.split(b'\0',1)[0]
    if any(not 32<=c<=126 for c in map_raw):raise ValueError('Known-field map is not printable ASCII')
    position=list(struct.unpack('<3f',position_bytes))
    if not _position(position):raise ValueError('Known-field position is not finite')
    if not map_raw:return None
    return dict(map_id=map_raw.decode('ascii'),position=position,player_address=hex(actor),
                scene_address=hex(scene),battle_count=count,atomic=False)


def capture(pid,profile):
    _profile(profile)  # Refuse before opening an unsupported process.
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as process:return capture_from(process,profile)


def _contract(value,profile):
    own=_profile(profile)
    if not isinstance(value,dict) or set(value)!=CONTRACT_KEYS:
        raise ValueError('Known-field contract requires exactly its declared fields')
    if (value['format']!='fdkss.known-field' or type(value['version']) is not int or value['version']!=1
            or value['game']!=profile['id'] or value['build_sha256']!=own['sha256']):
        raise ValueError('Unknown known-field contract version/game/build')
    for key in ('fixture_tree_sha256','save_sha256'):
        if not isinstance(value[key],str) or re.fullmatch('[0-9a-f]{64}',value[key]) is None:
            raise ValueError('Known-field contract requires pinned '+key)
    match=re.fullmatch(r'save([0-9]{3})/'+re.escape(own['save_name']),value['save_file']) if isinstance(value['save_file'],str) else None
    if match is None or int(match[1])>179:raise ValueError('One explicit save000..save179 file required')
    if not _map(value['map_id']) or not _position(value['position']) or value['empty_battle'] is not True:
        raise ValueError('Known-field map/position/empty-roster expectation is invalid')
    return own


def _linked(path):
    info=path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info,'st_file_attributes',0)&0x400)


def validate_contract_inventory(value,profile,files):
    """Check a recorded relative-path/hash inventory, without opening old paths.

    This proves persisted contract/inventory consistency only. Launches must use
    validate_contract to inspect current bounded regular files and links.
    """
    _contract(value,profile)
    if not isinstance(files,dict) or not 1<=len(files)<=MAX_FILES:
        raise ValueError('Known-field fixture requires a bounded file inventory')
    selected=value['save_file'].split('/')[0]
    for name,digest in files.items():
        if (not isinstance(name,str) or '\\' in name or ':' in name or
                len(name)>1024 or len(name.split('/'))<2 or
                any(part in ('','.','..') or part.endswith((' ','.')) for part in name.split('/')) or
                any(ord(c)<32 or c in '<>"|?*' for c in name) or
                name.split('/')[0] not in (selected,'sdmem000') or
                not isinstance(digest,str) or re.fullmatch('[0-9a-f]{64}',digest) is None):
            raise ValueError('Known-field inventory path/hash or single-slot scope differs')
    if files.get(value['save_file'])!=value['save_sha256']:
        raise ValueError('Known-field selected save differs from contract')
    digest=hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if digest!=value['fixture_tree_sha256']:raise ValueError('Known-field fixture tree differs from contract')
    return value


def validate_contract(value,profile,fixture):
    """Validate strict schema and selected fixture bytes; return the contract.

    Tree digest matches run_sky2_integration.inventory/tree_digest. Only one save
    directory and optional sdmem000 may exist; linked/reparse paths are refused.
    File/entry limits bound malformed fixtures. No save contents are interpreted.
    """
    _contract(value,profile)
    files=fixture_inventory(fixture,value['save_file'].split('/')[0])
    return validate_contract_inventory(value,profile,files)


def fixture_inventory(fixture, selected):
    """Hash one selected save slot and optional system data under bounded reads."""
    if fixture is None:raise ValueError('Known-field copied save fixture required')
    root=Path(fixture).absolute()
    if not root.is_dir() or any(_linked(p) for p in (root,*root.parents)):
        raise ValueError('Known-field fixture must be an unlinked directory')
    children=[]
    for child in root.iterdir():
        if len(children)==2:raise ValueError('Known-field fixture has extra top-level entries')
        children.append(child)
    if {p.name for p in children} not in ({selected},{selected,'sdmem000'}):
        raise ValueError('Known-field fixture must contain one selected save and optional system data')
    files={};total=0;entries=0;pending=list(children)
    while pending:
        path=pending.pop();entries+=1
        if entries>MAX_FILES*4 or _linked(path):raise ValueError('Known-field fixture links/entry bound refused')
        if path.is_dir():
            for child in path.iterdir():
                if entries+len(pending)>=MAX_FILES*4:raise ValueError('Known-field fixture entry bound exceeded')
                pending.append(child)
            continue
        if not path.is_file() or len(files)>=MAX_FILES or path.stat().st_size>MAX_FILE_BYTES:
            raise ValueError('Known-field fixture requires bounded regular files')
        with path.open('rb') as stream:raw=stream.read(MAX_FILE_BYTES+1)
        total+=len(raw)
        if len(raw)>MAX_FILE_BYTES or total>MAX_TOTAL_BYTES:raise ValueError('Known-field fixture size bound exceeded')
        files[path.relative_to(root).as_posix()]=hashlib.sha256(raw).hexdigest()
    return files


def read_contract(path,profile,fixture):
    """Read one unlinked <=64KiB UTF-8 JSON contract and check current fixture."""
    return validate_contract(read_contract_document(path),profile,fixture)


def read_contract_document(path):
    path=Path(path).absolute()
    if not path.is_file() or any(_linked(p) for p in (path,*path.parents)) or path.stat().st_size>65536:
        raise ValueError('Known-field contract must be a bounded regular unlinked file')
    with path.open('rb') as stream:raw=stream.read(65537)
    if len(raw)>65536:raise ValueError('Known-field contract grew beyond size bound')
    def pairs(rows):
        value={}
        for key,item in rows:
            if key in value:raise ValueError('Duplicate known-field JSON field')
            value[key]=item
        return value
    def constant(_):raise ValueError('Non-finite known-field JSON constant')
    try:value=json.loads(raw.decode('utf8'),object_pairs_hook=pairs,parse_constant=constant)
    except RecursionError as error:raise ValueError('Known-field JSON nesting exceeds parser bound') from error
    return value


def validate_copy(value):
    if value is None:return
    if (not isinstance(value,dict) or set(value)!=COPY_KEYS or value['atomic'] is not False or
            not _map(value['map_id']) or not _position(value['position']) or
            type(value['battle_count']) is not int or not 0<=value['battle_count']<=70):
        raise ValueError('Invalid independent field copy')
    for field in ('player_address','scene_address'):
        address=value[field]
        if (not isinstance(address,str) or re.fullmatch(r'0[xX][0-9a-fA-F]{1,16}',address) is None or
                not _address(int(address,16))):
            raise ValueError('Invalid independent field address')


def compare(before,api,battle,after,contract):
    """Compare a STATE_LUA observation and export_battle.capture with two copies.

    Return a compact match receipt on success, None while both native copies are
    unavailable and the APIs are not all available. Changed copies raise
    ObservationTransition; stable mismatches raise AssertionError. This validates
    contract shape but assumes validate_contract already checked fixture bytes.
    """
    try:
        game=contract['game'];own=PROFILES[game]
        _contract(contract,dict(id=game,executable=own['executable'],sha256=own['sha256']))
    except (KeyError,TypeError,ValueError) as error:
        raise AssertionError('Invalid known-field comparison contract') from error
    # Validate both shapes before equality: Python equates False with0 and True
    # with1, which must not disguise malformed persisted independent evidence.
    try:validate_copy(before);validate_copy(after)
    except ValueError as error:raise AssertionError(str(error)) from error
    if before!=after:raise ObservationTransition('Known field changed around owner-thread observation')
    try:
        from export_battle import validate as validate_battle
        validate_battle(battle)
        if not isinstance(api,dict) or api['build_sha256']!=own['sha256'] or battle['build_sha256']!=own['sha256']:
            raise ValueError('Known-field API build differs')
        scene,player=api['scene'],api['player']
        if type(scene.get('available')) is not bool or type(player.get('available')) is not bool:
            raise ValueError('Invalid field API availability')
        available=scene.get('available') is True and player.get('available') is True and battle['available'] is True
        if before is None:
            if available:raise ValueError('APIs claim an available field while native roots are absent')
            return None
        if not available:raise ValueError('Available native field differs from unavailable API')
        position=[player['position'][axis] for axis in ('x','y','z')]
        if not _position(position) or not _position(before['position']):raise ValueError('Invalid copied field position')
        if not _map(before['map_id']) or scene['map_id']!=contract['map_id'] or before['map_id']!=contract['map_id']:
            raise ValueError('Known-field map differs from selected fixture')
        for actual,expected in ((player['actor']['address'],before['player_address']),
                                (scene['object']['address'],before['scene_address'])):
            if (not isinstance(actual,str) or not isinstance(expected,str) or
                    not re.fullmatch(r'0[xX][0-9a-fA-F]+',actual) or
                    not re.fullmatch(r'0[xX][0-9a-fA-F]+',expected) or
                    not _address(int(expected,16)) or int(actual,16)!=int(expected,16)):
                raise ValueError('Known-field object address differs')
        if math.dist(position,before['position'])>.002:raise ValueError('Independent field coordinates differ from API')
        if max(math.dist(p,contract['position']) for p in (position,before['position']))>.05:
            raise ValueError('Known-field position differs from selected save')
        if type(before['battle_count']) is not int or before['battle_count']!=0 or battle['count']!=0:
            raise ValueError('Known-field fixture requires independently available empty battle roster')
        updates=api['updates']
        if (updates['source']!='fdk.application.update' or type(updates['thread']) is not int or updates['thread']<=0
                or type(updates['count']) is not int or updates['count']<=0):
            raise ValueError('Invalid owner update evidence')
        return dict(format='fdkss.known-field-match',version=1,game=game,map_id=before['map_id'],
                    position=list(position),player_address=before['player_address'],scene_address=before['scene_address'],
                    battle_count=0,atomic=False,owner_thread=updates['thread'],update_count=updates['count'])
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError) as error:
        raise AssertionError(str(error)) from error
