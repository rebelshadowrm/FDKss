"""Independent owned copies of separately pinned base-Actor stored fields."""
import json
from pathlib import Path
import re
from actor_fields import copy_row
from application_state import ObservationTransition
from scene_inventory import PROFILES as INVENTORIES,MAX_ACTORS,MAX_SCENES,capture_from as inventory_from

BUILDS={
    'ysx':('ysx.exe','224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246'),
    'ysxpn':('ysx_pn.exe','34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e'),
    'daybreak1':('kuro.exe','089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a'),
    'daybreak2':('kuro2.exe','2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27'),
    'horizon':('kai.exe','d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b'),
    'kyoto':('kyoto_xanadu.exe','3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610')}
_data=json.loads(Path(__file__).with_name('scene_actor_metadata_profiles.json').read_text(encoding='utf8'))
if (_data['format'],_data['version'])!=('fdkss.scene-actor-metadata-profiles',1):raise ValueError('Unknown Actor metadata profile format')
PROFILES={p['id']:p for p in _data['profiles'] if p['id'] in BUILDS and (p['executable'],p['sha256'])==BUILDS[p['id']]}


def _profile(profile):
    game=profile.get('id') if isinstance(profile,dict) else None
    if game not in BUILDS or (profile.get('executable'),profile.get('sha256'))!=BUILDS[game] or game not in PROFILES:
        raise ValueError('No stored Actor metadata layout for this exact game/build')
    own=PROFILES[game];tree=INVENTORIES.get(game)
    if tree is None or (tree['executable'],tree['sha256'])!=BUILDS[game]:raise ValueError('Actor metadata inventory build differs')
    if (not isinstance(own['strings'],list) or not 1<=len(own['strings'])<=2 or
        any(not isinstance(s,dict) or set(s)!={'offset','has_hash'} or type(s['offset']) is not int or
            not 0<=s['offset']<=0x1000 or type(s['has_hash']) is not bool for s in own['strings']) or
        type(own['flags']) is not int or not 0<=own['flags']<=0x1000):raise ValueError('Invalid Actor metadata field description')
    return own


def validate(value,profile):
    own=_profile(profile)
    if value is None:return None
    if not isinstance(value,dict) or set(value)!={'actor_count','scene_count','string_hashes','actors','atomic'}:
        raise ValueError('Invalid Actor metadata copy shape')
    count=value['actor_count'];scenes=value['scene_count'];rows=value['actors'];hashes=value['string_hashes']
    if (type(count) is not int or not 0<=count<=MAX_ACTORS or type(scenes) is not int or not 1<=scenes<=MAX_SCENES or
        value['atomic'] is not False or not isinstance(rows,list) or len(rows)!=count or not isinstance(hashes,list) or
        any(type(v) is not bool for v in hashes) or hashes!=[s['has_hash'] for s in own['strings']]):
        raise ValueError('Invalid Actor metadata copy bounds/layout')
    classes=set(INVENTORIES[own['id']]['actor_classes'].values());copies=[]
    for row in rows:
        if (not isinstance(row,dict) or set(row)!={'class_name','update_flags','strings'} or not isinstance(row['class_name'],str) or row['class_name'] not in classes or
            type(row['update_flags']) is not int or not 0<=row['update_flags']<=0xffffffff or
            not isinstance(row['strings'],list) or len(row['strings'])!=len(hashes)):
            raise ValueError('Invalid Actor metadata record')
        strings=[]
        for field,hashed in zip(row['strings'],hashes):
            if not isinstance(field,dict) or set(field)!={'hex','hash'}:raise ValueError('Invalid Actor metadata string record')
            raw=field['hex'];hash_value=field['hash']
            if not isinstance(raw,str) or len(raw)>62 or re.fullmatch(r'(?:[0-9a-f]{2})*',raw) is None or b'\0' in bytes.fromhex(raw):
                raise ValueError('Invalid Actor metadata string bytes')
            if (hashed and (type(hash_value) is not int or not 0<=hash_value<=0xffffffff)) or (not hashed and hash_value is not None):
                raise ValueError('Invalid Actor metadata hash availability')
            strings.append(dict(hex=raw,hash=hash_value))
        copies.append(dict(class_name=row['class_name'],update_flags=row['update_flags'],strings=strings))
    return dict(actor_count=count,scene_count=scenes,string_hashes=list(hashes),actors=copies,atomic=False)


def compare(before,api,after,profile):
    before=validate(before,profile);after=validate(after,profile)
    if before!=after:raise ObservationTransition('Stored Actor metadata changed around API copy')
    try:api=validate(api,profile)
    except ValueError as error:raise AssertionError(str(error)) from error
    if before!=api:raise AssertionError('Actor metadata API differs from independent copy')
    return api


def capture_from(process,profile):
    own=_profile(profile);records=[]
    def actor_copy(actor,class_name,raw,require):
        records.append(copy_row('metadata',own,actor,class_name,raw,require))
    tree=inventory_from(process,profile,actor_copy=actor_copy)
    if tree is None:return None
    return validate(dict(actor_count=tree['actor_count'],scene_count=tree['scene_count'],
        string_hashes=[s['has_hash'] for s in own['strings']],actors=records,atomic=False),profile)


def capture(pid,profile):
    _profile(profile)
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as process:return capture_from(process,profile)
