"""Pinned stored-Scene contracts for protected copied-save observations."""
import re

import application_state
import current_scene
from known_field import fixture_inventory, read_contract_document
from live_actor_query_report import digest, fields, require
from run_sky2_integration import tree_digest


NORDICS = ('ysx','ysxpn')
FIELDS = {
    'ysx': ('fdkss.nordics-known-field', 'scene_path', 'scene/mp_s0001.json', 4),
    'ysxpn': ('fdkss.nordics-known-field', 'scene_path', 'scene/mp_s0001.json', 4),
    'daybreak1': ('fdkss.daybreak1-known-field', 'scene_name', 'scene/c0000.json', 4),
    'daybreak2': ('fdkss.daybreak2-known-field', 'scene_name', 'scene/c0000.json', 4),
    'horizon': ('fdkss.horizon-known-field', 'scene_name', 'scene/d6010.json', 4),
}


def selection(profile):
    selected = FIELDS.get(profile['id'])
    require(selected is not None, 'No protected scene contract for this game')
    format_name, key, path, state = selected
    application_state.profile_check(profile)
    scene = current_scene.expected_from_path(path,profile)
    return format_name, key, scene, state


def read_contract(path,profile,fixture):
    format_name, key, scene, state = selection(profile)
    value = read_contract_document(path)
    fields(value,f'format version game build_sha256 {key} state_id fixture_tree_sha256 save_slot')
    require(value['format']==format_name and type(value['version']) is int and value['version']==1 and
            (value['game'],value['build_sha256'])==(profile['id'],profile['sha256']), 'Unknown protected scene contract/build')
    require(value[key]==scene['value'] and type(value['state_id']) is int and value['state_id']==state and
            isinstance(value['save_slot'],str) and re.fullmatch(r'save[0-9]{3}',value['save_slot']) is not None and
            digest(value['fixture_tree_sha256']), 'Protected fixture requires the observed scene, state and one save slot')
    paired_system = profile['id'] not in NORDICS
    require(not paired_system or value['save_slot']=='save000', 'This fixture requires saved slot zero and its system data')
    copies = fixture_inventory(fixture,value['save_slot'])
    slot = value['save_slot']
    save = {f'{slot}/{name}' for name in ('detail.json','icon0.png','user.dat')}
    system = {f'sdmem000/{name}' for name in ('detail.json','icon0.png','user.dat')}
    inventories = (save|system,) if paired_system else (save,save|system)
    require(set(copies) in inventories and tree_digest(copies)==value['fixture_tree_sha256'],
            'Protected fixture files or digest differ from the selected copied save')
    return value


def capture_from(process,profile):
    _, key, _, _ = selection(profile)
    first = current_scene.capture_from(process,profile)
    if first is None:
        return None
    before = application_state.capture_from(process,profile)['snapshot']
    second = current_scene.capture_from(process,profile)
    after = application_state.capture_from(process,profile)['snapshot']
    if first!=second or before!=after:
        raise application_state.ObservationTransition('Stored scene or application state changed around field observation')
    if after is None:
        return None
    return {key: first['value'], 'state_id': after['state_id'], 'atomic': False}


def validate_copy(value,profile):
    if value is None:
        return
    _, key, scene, _ = selection(profile)
    fields(value,f'{key} state_id atomic')
    limit = 12 if profile['id'] in NORDICS else 8 if profile['id']=='daybreak1' else 6
    require(type(value['state_id']) is int and 0<=value['state_id']<limit and value['atomic'] is False,
            'Invalid protected field observation state')
    current_scene.validate(dict(kind=scene['kind'],value=value[key],atomic=False),profile)
