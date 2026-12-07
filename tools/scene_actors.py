"""Independent copies of Nordics stored Actor names and opaque update flags.

Order belongs to this copy only. Names are raw hex bytes; the hash can describe
the setter's untruncated input. No address, handle or persistent ID is exposed.
"""
import re
from actor_fields import copy_row
from scene_inventory import PROFILES as INVENTORY_PROFILES,MAX_ACTORS,MAX_SCENES,_profile as inventory_profile,capture_from as inventory_from
from application_state import ObservationTransition


BUILDS={'ysx': ('ysx.exe', '224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246'), 'ysxpn': ('ysx_pn.exe', '34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e')}
PROFILES={key:dict(value) for key,value in INVENTORY_PROFILES.items()
          if key in BUILDS and (value['executable'],value['sha256'])==BUILDS[key]}

def _profile(profile):
    game=profile.get('id') if isinstance(profile,dict) else None
    if game not in BUILDS or (profile.get('executable'),profile.get('sha256'))!=BUILDS[game]:
        raise ValueError('No stored Actor record layout for this exact game/build')
    return inventory_profile(profile)


def validate(value,profile):
    own=_profile(profile)
    if value is None:return None
    if not isinstance(value,dict) or set(value)!={'actor_count','scene_count','actors','atomic'}:
        raise ValueError('Invalid Scene Actor copy shape')
    count=value['actor_count'];scenes=value['scene_count'];rows=value['actors']
    if (type(count) is not int or not 0<=count<=MAX_ACTORS or type(scenes) is not int or
            not 1<=scenes<=MAX_SCENES or value['atomic'] is not False or
            not isinstance(rows,list) or len(rows)!=count):
        raise ValueError('Invalid Scene Actor copy bounds')
    names=set(own['actor_classes'].values());copies=[]
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'class_name','name_hex','name_hash','update_flags'}:
            raise ValueError('Invalid copied Actor record')
        raw=row['name_hex']
        if (not isinstance(row['class_name'],str) or row['class_name'] not in names or
                not isinstance(raw,str) or len(raw)>62 or re.fullmatch(r'(?:[0-9a-f]{2})*',raw) is None or
                b'\0' in bytes.fromhex(raw) or any(type(row[k]) is not int or not 0<=row[k]<=0xffffffff for k in ('name_hash','update_flags'))):
            raise ValueError('Invalid copied Actor name/hash/flags')
        copies.append(dict(row))
    return dict(actor_count=count,scene_count=scenes,actors=copies,atomic=False)


def compare(before,api,after,profile):
    before=validate(before,profile);after=validate(after,profile)
    if before!=after:raise ObservationTransition('Scene Actors changed around API copy')
    try:api=validate(api,profile)
    except ValueError as error:raise AssertionError(str(error)) from error
    if api!=before:raise AssertionError('Scene Actors API differs from independent copy')
    return api


def capture_from(process,profile):
    own=_profile(profile)
    records=[]
    def actor_copy(actor,class_name,raw,require):
        records.append(copy_row('records',own,actor,class_name,raw,require))
    inventory=inventory_from(process,profile,actor_copy=actor_copy)
    if inventory is None:return None
    return validate(dict(actor_count=inventory['actor_count'],scene_count=inventory['scene_count'],actors=records,atomic=False),profile)


def capture(pid,profile):
    _profile(profile)
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as process:return capture_from(process,profile)
