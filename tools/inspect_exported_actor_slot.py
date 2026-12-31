"""Inspect saved direct-slot locators in their recorded process and Scene."""
import argparse
from functools import partial
import json
import math
from pathlib import Path
import time

from actor_export_summary import load
from export_scene_actor_slots import (
    MAX_TOTAL_SLOTS, SCENE_SEQUENCE, SKY_PROFILES, integer, path_literal, require, valid_class, validate_scene_load_sequence,
)
from export_scene_actors import live
from run_game_tests import select_profile

MAX_RECORDS = 64


INSPECT = SCENE_SEQUENCE + r'''
local function sequence_status()
    if expected_sequence~=nil then
        local ok,current=pcall(scene_load_sequence)
        if not ok or current==nil then return '["scene-unavailable",null]' end
        if current~=expected_sequence then return '["scene-changed",null]' end
    end
end
local function scene_status()
    local problem=sequence_status()
    if problem then return problem end
    local scene=fdk.scene_identity()
    if scene==nil then return '["scene-unavailable",null]' end
    if scene.atomic~=false or scene.kind~=kind or scene.value~=value then return '["scene-changed",null]' end
    return sequence_status()
end
local function guard()
    local problem=scene_status()
    if problem or expected_slots==nil then return problem end
    -- The full count includes empty slots and slots beyond the portable page range.
    local page=fdk.scene_actor_slots_by_path(path,1,1)
    problem=scene_status()
    if problem then return problem end
    if page==nil then return '["scene-unavailable",null]' end
    assert(page.atomic==false and page.first_slot==1 and math.type(page.slot_count)=='integer'
        and page.slot_count>=0 and page.slot_count<=16384,'Invalid Scene slot count')
    if page.slot_count~=expected_slots then return '["slot-count-changed",null]' end
end
local first=guard()
if first then return first end
local name=stored:gsub('..',function(c) return string.char(tonumber(c,16)) end)
local query=fdk.scene_actor_slot_query(path,slot,expected_class,name)
local props=sky and {'class','scene_class','position_x','position_y','position_z'} or {'class','scene_class','position'}
local result=query:copy_properties(props)
local last=guard()
if last then return last end
assert(result.atomic==false,'Invalid copied Actor result')
if result.values==nil then return string.format('[%q,null]',result.state) end
assert(result.state=='unique' and result.count==1,'Invalid copied Actor match')
local v=result.values
local x,y,z
if sky then x,y,z=v.position_x,v.position_y,v.position_z else x,y,z=table.unpack(v.position) end
return string.format('[%q,{"class_name":%q,"scene_class":%q,"position":[%.17g,%.17g,%.17g]}]',
    result.state,v.class,v.scene_class,x,y,z)
'''


def _unique_fields(pairs):
    fields = dict(pairs)
    require(len(fields) == len(pairs), 'Duplicate copied slot field')
    return fields


def inspect(query, profile, *, timeout, scene, path, locator, scene_load_sequence=None, expected_slot_count=None):
    if expected_slot_count is not None:
        require(integer(expected_slot_count, locator['direct_slot'], MAX_TOTAL_SLOTS), 'Invalid saved Scene slot count')
    sequence = ('nil' if scene_load_sequence is None else
                str(validate_scene_load_sequence(scene_load_sequence, profile['id'])))
    prefix = (
        'assert(fdk.call("game.build_sha256")==' + json.dumps(profile['sha256']) + ',"Slot inspection build differs"); '
        'local kind=' + json.dumps(scene['kind']) + '; local value=' + json.dumps(scene['value']) + '; '
        'local expected_sequence=' + sequence + '; '
        'local expected_slots=' + ('nil' if expected_slot_count is None else str(expected_slot_count)) + '; '
        'local path=' + path_literal(path) + '; local slot=' + str(locator['direct_slot']) + '; '
        'local expected_class=' + json.dumps(locator['class_name']) + '; local stored=' + json.dumps(locator['name_hex']) + '; '
        'local sky=' + ('true' if profile['id'] in SKY_PROFILES else 'false') + '; '
    )
    reply = query(prefix + INSPECT)
    require(isinstance(reply, str) and len(reply) <= 4096 and reply.isascii(), 'Invalid copied slot response')
    # Lua's %.17g renders negative zero as -0. Decoding it as an integer loses the sign.
    response = json.loads(reply, object_pairs_hook=_unique_fields,
                          parse_int=lambda token: -0.0 if token == '-0' else int(token))
    require(isinstance(response, list) and len(response) == 2, 'Invalid copied slot response')
    status, values = response
    if status == 'unique':
        require(isinstance(values, dict) and set(values) == {'class_name', 'scene_class', 'position'} and
                values['class_name'] == locator['class_name'] and valid_class(values['scene_class']) and
                values['scene_class'] == path[-1]['class_name'] and isinstance(values['position'], list) and
                len(values['position']) == 3 and
                all(type(part) in (int, float) and abs(part) <= 3.403e38 and math.isfinite(part) for part in values['position']),
                'Invalid copied Actor values')
    else:
        require(values is None and (status in ('missing', 'absent', 'scene-unavailable', 'scene-changed') or
                                    (expected_slot_count is not None and status == 'slot-count-changed')),
                'Invalid copied slot state')
    return dict(status=status, values=values, atomic=False)


def _inspect_records(query, profile, *, timeout, snapshot, ordinals, scene, scene_load_sequence, check_slot_count=False):
    """Keep results in request order. A lost Scene guard invalidates the entire group."""
    until = time.monotonic() + timeout
    records = []
    for number in ordinals:
        locator = snapshot['actors'][number - 1]
        index = locator['scene_index']
        owner = snapshot['scenes'][index - 1]
        remaining = until - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Slot inspection deadline expired')
        result = inspect(query, profile, timeout=remaining, scene=scene, path=owner['path'], locator=locator,
                         scene_load_sequence=scene_load_sequence,
                         expected_slot_count=owner['slot_count'] if check_slot_count else None)
        if time.monotonic() >= until:
            raise TimeoutError('Slot inspection deadline expired')
        if len(ordinals) == 1:
            return dict(source_ordinal=number, **result)
        if result['status'] in ('scene-changed', 'scene-unavailable', 'slot-count-changed'):
            return dict(status=result['status'], records=[], atomic=False)
        records.append(dict(source_ordinal=number, scene_index=index, direct_slot=locator['direct_slot'], **result))
    status = 'complete' if all(row['status'] == 'unique' for row in records) else 'incomplete'
    return dict(status=status, records=records, atomic=False)


def load_slots(path):
    """Validate the entire export once and keep its digest paired with those exact rows."""
    artifact, digest = load(path)
    require(artifact['format'] == 'fdkss.scene-actor-slots-export' and artifact['snapshot'] is not None
            and artifact.get('scene_identity') is not None,
            'Slot inspection requires an available direct-slot export with a stored Scene identity')
    return artifact, digest


def inspect_records(artifact, ordinals, *, check_slot_count):
    """Read original, one-based ordinals from a validated load_slots result."""
    snapshot = artifact['snapshot']
    require(1 <= len(ordinals) <= MAX_RECORDS, f'Select at most {MAX_RECORDS} records')
    require(len(set(ordinals)) == len(ordinals), 'Duplicate record ordinal')
    require(all(integer(number, 1, len(snapshot['actors'])) for number in ordinals),
            'Record ordinal is outside the saved direct-slot export')
    profile = select_profile(artifact['game'], 'core-lifecycle')
    operation = partial(_inspect_records, scene=artifact['scene_identity'], snapshot=snapshot, ordinals=ordinals,
                        scene_load_sequence=artifact.get('scene_load_sequence'), check_slot_count=check_slot_count)
    saved = artifact['identity']
    result = live(saved['pid'], artifact['mod'], profile, operation=operation, require_module=True, expected_identity=saved)
    if check_slot_count:
        result['slot_count_guard'] = True
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact', type=Path, help='Direct-slot export with a stored Scene identity')
    parser.add_argument('--check-slot-count', action='store_true',
                        help="Require the owning Scene's direct slot count to match the export before and after each read")
    parser.add_argument('--record', required=True, type=int, action='append',
                        help=f'One-based source_ordinal in the export. Repeat for up to {MAX_RECORDS} different rows.')
    args = parser.parse_args(argv)
    format_name = 'fdkss.actor-slot-inspection' if len(args.record) == 1 else 'fdkss.actor-slot-inspections'
    try:
        artifact, digest = load_slots(args.artifact)
        result = inspect_records(artifact, args.record, check_slot_count=args.check_slot_count)
        print(json.dumps(dict(format=format_name, version=1, artifact_sha256=digest, **result), allow_nan=False))
        return 0 if result['status'] in ('unique', 'complete') else 1
    except (OSError, RuntimeError, ValueError, TypeError, KeyError) as error:
        print(json.dumps(dict(format=format_name, version=1, status='rejected', reason=str(error)[:512])))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
