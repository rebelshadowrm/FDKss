"""Independent pinned translation/quaternion copies; no retained objects."""
import json
import math
from pathlib import Path
import struct
from actor_fields import copy_row
from application_state import ObservationTransition
from scene_inventory import PROFILES as TREES,MAX_ACTORS,MAX_SCENES,capture_from as inventory_from

BUILDS={
    'ysx':('ysx.exe','224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246'),
    'ysxpn':('ysx_pn.exe','34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e'),
    'daybreak2':('kuro2.exe','2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27'),
    'daybreak1':('kuro.exe','089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a'),
    'horizon':('kai.exe','d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b'),
    'kyoto':('kyoto_xanadu.exe','3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610')}
_data=json.loads(Path(__file__).with_name('scene_actor_spatial_profiles.json').read_text(encoding='utf8'))
if (_data['format'],_data['version'])!=('fdkss.scene-actor-spatial-profiles',1):raise ValueError('Unknown spatial field profile format')
PROFILES={p['id']:p for p in _data['profiles'] if p['id'] in BUILDS and (p['executable'],p['sha256'])==BUILDS[p['id']]}


def _profile(profile):
    game=profile.get('id') if isinstance(profile,dict) else None
    if game not in BUILDS or (profile.get('executable'),profile.get('sha256'))!=BUILDS[game] or game not in PROFILES:
        raise ValueError('No spatial fields for this exact game/build')
    own=PROFILES[game];tree=TREES.get(game)
    if tree is None or (tree['executable'],tree['sha256'])!=BUILDS[game]:raise ValueError('Spatial inventory build differs')
    if any(type(own[k]) is not int or not 0<=own[k]<=0x1000 for k in ('translation','rotation')):
        raise ValueError('Invalid stored spatial field offsets')
    return own


def _floats(value,count):
    if not isinstance(value,list) or len(value)!=count:raise ValueError('Invalid spatial component count')
    result=[]
    for number in value:
        if type(number) not in (int,float):raise ValueError('Invalid spatial component type')
        try:
            if not math.isfinite(number):raise ValueError('Nonfinite spatial component')
            copied=struct.unpack('<f',struct.pack('<f',number))[0]
        except (OverflowError,struct.error) as error:raise ValueError('Spatial component exceeds float32') from error
        if copied!=number:raise ValueError('Spatial component is not an exact float32 copy')
        result.append(copied)
    return result


def validate(value,profile):
    own=_profile(profile)
    if value is None:return None
    if not isinstance(value,dict) or set(value)!={'actor_count','scene_count','actors','atomic'}:
        raise ValueError('Invalid spatial snapshot shape')
    count=value['actor_count'];scenes=value['scene_count'];rows=value['actors']
    if (type(count) is not int or not 0<=count<=MAX_ACTORS or type(scenes) is not int or not 1<=scenes<=MAX_SCENES or
            value['atomic'] is not False or not isinstance(rows,list) or len(rows)!=count):raise ValueError('Invalid spatial copy bounds')
    classes=set(TREES[own['id']]['actor_classes'].values());copied=[]
    for row in rows:
        if (not isinstance(row,dict) or set(row)!={'class_name','translation','rotation_xyzw'} or
                not isinstance(row['class_name'],str) or row['class_name'] not in classes):raise ValueError('Invalid spatial Actor record')
        copied.append(dict(class_name=row['class_name'],translation=_floats(row['translation'],3),rotation_xyzw=_floats(row['rotation_xyzw'],4)))
    return dict(actor_count=count,scene_count=scenes,actors=copied,atomic=False)


def bits(value):
    """Preserve signed zero and all copied float32 bits across comparisons."""
    if value is None:return None
    return (value['scene_count'],tuple((r['class_name'],struct.pack('<7f',*r['translation'],*r['rotation_xyzw'])) for r in value['actors']))


def compare(before,api,after,profile):
    before=validate(before,profile);after=validate(after,profile)
    if bits(before)!=bits(after):raise ObservationTransition('Stored spatial components changed around API copy')
    try:api=validate(api,profile)
    except ValueError as error:raise AssertionError(str(error)) from error
    if bits(api)!=bits(before):raise AssertionError('Spatial API differs from independent copied bits')
    return api


def capture_from(process,profile):
    own=_profile(profile);actors=[]
    def actor_copy(actor,class_name,raw,require):
        actors.append(copy_row('spatial',own,actor,class_name,raw,require))
    tree=inventory_from(process,profile,actor_copy=actor_copy)
    if tree is None:return None
    return validate(dict(actor_count=tree['actor_count'],scene_count=tree['scene_count'],actors=actors,atomic=False),profile)


def capture(pid,profile):
    _profile(profile)
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as process:return capture_from(process,profile)
