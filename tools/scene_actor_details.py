"""Independent same-walk read of pinned Actor metadata and spatial values."""
import re

from actor_fields import copy_row, stored_string
from application_state import ObservationTransition
import scene_actor_metadata as metadata
import scene_actor_spatial as spatial
from scene_inventory import MAX_ACTORS, capture_from as inventory_from


PROFILES = {game:profile for game,profile in metadata.PROFILES.items()
            if game in spatial.PROFILES and spatial.PROFILES[game]['sha256']==profile['sha256']}
BASE_FIELDS = ('actor_count','scene_count','atomic')
METADATA_FIELDS = ('class_name','update_flags','strings')
SPATIAL_FIELDS = ('class_name','translation','rotation_xyzw')
RECORD_FIELDS = set(METADATA_FIELDS+SPATIAL_FIELDS)


def profiles(profile):
    return metadata._profile(profile), spatial._profile(profile)


def validate_class(name):
    if not isinstance(name,str) or not 1<=len(name)<128 or any(not ' '<=ch<='~' for ch in name):
        raise ValueError('Expected a printable exact Actor class name')
    return name


def validate_stored_name(name):
    if not isinstance(name,str) or re.fullmatch(r'(?:[0-9a-f]{2}){0,31}',name) is None or b'\0' in bytes.fromhex(name):
        raise ValueError('Expected up to 31 stored bytes in lowercase hex without NUL')
    return name


def checked_parts(value,profile):
    if value is None:
        profiles(profile)
        return None,None
    if (not isinstance(value,dict) or set(value)!=set(BASE_FIELDS+('string_hashes','actors')) or
            not isinstance(value['actors'],list) or len(value['actors'])>MAX_ACTORS):
        raise ValueError('Invalid combined Actor snapshot shape or bounds')
    metadata_rows, spatial_rows = [],[]
    for row in value['actors']:
        if not isinstance(row,dict) or set(row)!=RECORD_FIELDS:
            raise ValueError('Invalid combined Actor record')
        metadata_rows.append({key:row[key] for key in METADATA_FIELDS})
        spatial_rows.append({key:row[key] for key in SPATIAL_FIELDS})
    base = {key:value[key] for key in BASE_FIELDS}
    return (metadata.validate(dict(base,string_hashes=value['string_hashes'],actors=metadata_rows),profile),
            spatial.validate(dict(base,actors=spatial_rows),profile))


def combine_parts(meta,space):
    if meta is None:
        return None
    return dict(meta,actors=[dict(a,**b) for a,b in zip(meta['actors'],space['actors'],strict=True)])


def validate(value,profile):
    return combine_parts(*checked_parts(value,profile))


def compare(before,api,after,profile):
    meta,space = checked_parts(before,profile)
    after_meta,after_space = checked_parts(after,profile)
    if meta!=after_meta or spatial.bits(space)!=spatial.bits(after_space):
        raise ObservationTransition('Stored Actor details changed around API copy')
    try:
        api_meta,api_space = checked_parts(api,profile)
    except ValueError as error:
        raise AssertionError(str(error)) from error
    if api_meta!=meta or spatial.bits(api_space)!=spatial.bits(space):
        raise AssertionError('Combined Actor API differs from the independent copy')
    return combine_parts(api_meta,api_space)


def capture_from(process,profile,*,class_name=None,slot=None,stored_name=None):
    metadata_profile, spatial_profile = profiles(profile)
    if class_name is not None:
        validate_class(class_name)
    if (slot is None)!=(stored_name is None):
        raise ValueError('Select both a stored Actor string slot and its exact bytes')
    selection = None
    if slot is not None:
        slots = metadata_profile['strings']
        if type(slot) is not int or not 1<=slot<=len(slots):
            raise ValueError('Actor details string slot is unavailable')
        validate_stored_name(stored_name)
        selection = slots[slot-1]
    rows = []

    def capture_actor(actor,actual_class,raw,require):
        if class_name is not None and actual_class!=class_name:
            return
        if selection is not None:
            selected = stored_string(actor+selection['offset'],selection['has_hash'],raw,require)
            if selected['hex']!=stored_name:
                return
        row = copy_row('metadata',metadata_profile,actor,actual_class,raw,require)
        row.update(copy_row('spatial',spatial_profile,actor,actual_class,raw,require))
        rows.append(row)

    tree = inventory_from(process,profile,actor_copy=capture_actor)
    if tree is None:
        return None
    if selection is not None:
        count = len(rows)
    elif class_name is None:
        count = tree['actor_count']
    else:
        count = next((item['count'] for item in tree['classes'] if item['class_name']==class_name),0)
    return validate(dict(actor_count=count,scene_count=tree['scene_count'],atomic=False,
                         string_hashes=[item['has_hash'] for item in metadata_profile['strings']],actors=rows),profile)
