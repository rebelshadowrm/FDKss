"""Inspect one saved direct-slot locator in its recorded process and Scene."""
import argparse
from functools import partial
import json
import math
from pathlib import Path

from actor_export_summary import load
from export_scene_actor_slots import path_literal, require, valid_class, SKY_PROFILES
from export_scene_actors import live
from run_game_tests import select_profile


INSPECT = r'''
local function scene_matches(scene)
    return scene and scene.atomic==false and scene.kind==kind and scene.value==value
end
local first=fdk.scene_identity()
if first==nil then return '["scene-unavailable",null]' end
if not scene_matches(first) then return '["scene-changed",null]' end
local name=stored:gsub('..',function(c) return string.char(tonumber(c,16)) end)
local query=fdk.scene_actor_slot_query(path,slot,expected_class,name)
local props=sky and {'class','scene_class','position_x','position_y','position_z'} or {'class','scene_class','position'}
local result=query:copy_properties(props)
local last=fdk.scene_identity()
if last==nil then return '["scene-unavailable",null]' end
if not scene_matches(last) then return '["scene-changed",null]' end
assert(result.atomic==false,'Invalid copied Actor result')
if result.values==nil then return string.format('[%q,null]',result.state) end
assert(result.state=='unique' and result.count==1,'Invalid copied Actor match')
local v=result.values
local x,y,z
if sky then x,y,z=v.position_x,v.position_y,v.position_z else x,y,z=table.unpack(v.position) end
return string.format('[%q,{"class_name":%q,"scene_class":%q,"position":[%.17g,%.17g,%.17g]}]',
    result.state,v.class,v.scene_class,x,y,z)
'''


def inspect(query, profile, *, timeout, scene, path, locator):
    prefix = (
        'assert(fdk.call("game.build_sha256")==' + json.dumps(profile['sha256']) + ',"Slot inspection build differs"); '
        'local kind=' + json.dumps(scene['kind']) + '; local value=' + json.dumps(scene['value']) + '; '
        'local path=' + path_literal(path) + '; local slot=' + str(locator['direct_slot']) + '; '
        'local expected_class=' + json.dumps(locator['class_name']) + '; local stored=' + json.dumps(locator['name_hex']) + '; '
        'local sky=' + ('true' if profile['id'] in SKY_PROFILES else 'false') + '; '
    )
    reply = query(prefix + INSPECT)
    require(isinstance(reply, str) and len(reply) <= 4096 and reply.isascii(), 'Invalid copied slot response')
    response = json.loads(reply)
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
        require(status in ('missing', 'absent', 'scene-unavailable', 'scene-changed') and values is None,
                'Invalid copied slot state')
    return dict(status=status, values=values, atomic=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact', type=Path, help='Direct-slot export with a stored Scene identity')
    parser.add_argument('--record', required=True, type=int, help='One-based export ordinal or saved filter source_ordinal')
    args = parser.parse_args()
    try:
        artifact, digest = load(args.artifact)
        snapshot = artifact['snapshot']
        scene = artifact.get('scene_identity')
        require(artifact['format'] == 'fdkss.scene-actor-slots-export' and snapshot is not None and scene is not None,
                'Slot inspection requires an available direct-slot export with a stored Scene identity')
        require(1 <= args.record <= len(snapshot['actors']), 'Record ordinal is outside the saved direct-slot export')
        locator = snapshot['actors'][args.record - 1]
        path = snapshot['scenes'][locator['scene_index'] - 1]['path']
        profile = select_profile(artifact['game'], 'core-lifecycle')
        operation = partial(inspect, scene=scene, path=path, locator=locator)
        saved = artifact['identity']
        result = live(saved['pid'], artifact['mod'], profile, operation=operation, require_module=True, expected_identity=saved)
        print(json.dumps(dict(format='fdkss.actor-slot-inspection', version=1, artifact_sha256=digest,
                              source_ordinal=args.record, **result), allow_nan=False))
        return 0 if result['status'] == 'unique' else 1
    except (OSError, RuntimeError, ValueError, TypeError, KeyError) as error:
        print(json.dumps(dict(format='fdkss.actor-slot-inspection', version=1, status='rejected',
                              reason=str(error)[:512])))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
