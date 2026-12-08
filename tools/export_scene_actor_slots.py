"""Export copied Actor locators through the installed paginated Scene API."""
from collections import Counter
import json
import math
import re
import time

from known_field import PROFILES as SKY_PROFILES
from scene_inventory import PROFILES as COPIED_PROFILES


PROFILES = {**SKY_PROFILES, **COPIED_PROFILES}
FORMAT = 'fdkss.scene-actor-slots-export'
SCOPE = 'Two matching non-atomic traversals of copied Scene paths and direct Actor slots'
MAX_SCENES = 256
MAX_DEPTH = 17
MAX_SCENE_SLOTS = 4096
MAX_TOTAL_SLOTS = 16384
PAGE_SIZE = 64
MAX_REPLY_BYTES = 60 * 1024
SCENE_KINDS = {game: 'map_id' for game in SKY_PROFILES}
SCENE_KINDS.update({game: 'path' if game in ('ysx', 'ysxpn', 'kyoto') else 'name' for game in COPIED_PROFILES})

SCENE_SEQUENCE = '''
local function scene_load_sequence()
    if fdk.binding_kind('engine.scene_load')~='typed' then return nil end
    local observed=fdk.scene_load_snapshot()
    if observed==nil then return 0 end
    assert(math.type(observed.sequence)=='integer' and observed.sequence>0,'Invalid observed Scene load sequence')
    return observed.sequence
end
'''

SCENE_IDENTITY = SCENE_SEQUENCE + '''
local before=scene_load_sequence()
local scene=fdk.scene_identity()
assert(scene_load_sequence()==before,'Observed Scene load changed during identity copy')
local copied='null'
if scene~=nil then
    assert(scene.atomic==false,'Invalid copied Scene identity')
    copied=string.format('{"kind":%q,"value":%q,"atomic":false}',scene.kind,scene.value)
end
return '['..copied..','..(before==nil and 'null' or tostring(before))..']'
'''

TREE = '''
local tree=fdk.scene_paths_snapshot()
if tree==nil then return 'null' end
assert(tree.atomic==false and tree.scene_count==#tree.scenes and #tree.scenes<=256,'Scene tree shape differs')
local rows={}
for i,node in ipairs(tree.scenes) do
    local last=node.path[#node.path]
    rows[i]=string.format('[%d,%d,%q,%d]',node.parent_index or 0,node.slot_count,last.class_name,last.ordinal)
end
return '['..table.concat(rows,',')..']'
'''

PAGE = '''
local page=fdk.scene_actor_slots_by_path(path,first,limit)
assert(page and page.atomic==false,'Scene slot page unavailable or invalid')
local rows={}
for i,row in ipairs(page.slots) do
    assert(#row.path==#path,'Scene slot path length differs')
    for n,part in ipairs(path) do
        assert(row.path[n].class_name==part.class_name and row.path[n].ordinal==part.ordinal,'Scene slot path differs')
    end
    local name=row.first_name:gsub('.',function(c) return string.format('%02x',c:byte()) end)
    rows[i]=string.format('[%d,%q,%q]',row.direct_slot,row.class_name,name)
end
return string.format('[%d,%d,%d,%d,%d,%s,[%s]]',page.first_slot,page.slot_count,page.examined_slots,
    page.skipped_slots,page.next_slot or 0,tostring(page.truncated),table.concat(rows,','))
'''


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integer(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def valid_class(value):
    return isinstance(value, str) and 0 < len(value) < 128 and all(' ' <= char <= '~' for char in value)


def validate_scene_identity(value, game):
    if value is not None:
        kind = SCENE_KINDS[game]
        limit = 255 if kind == 'path' else 31
        require(isinstance(value, dict) and set(value) == {'kind', 'value', 'atomic'} and
                value['kind'] == kind and value['atomic'] is False and isinstance(value['value'], str) and
                0 < len(value['value']) <= limit and all(' ' <= char <= '~' for char in value['value']),
                'Invalid stored Scene identity for this exact build')
    return value


def validate_scene_load_sequence(value, game):
    require(game in COPIED_PROFILES and integer(value, 0, (1 << 63) - 1),
            'Invalid observed Scene load sequence for this build')
    return value


def validate_path(path):
    require(isinstance(path, list) and 1 <= len(path) <= MAX_DEPTH, 'Expected a bounded Scene path')
    for index, part in enumerate(path):
        require(isinstance(part, dict) and set(part) == {'class_name', 'ordinal'} and
                valid_class(part['class_name']) and integer(part['ordinal'], 1, 128 if index else 1),
                'Invalid Scene path segment')
    return path


def row_fields(actor):
    return (valid_class(actor['class_name']) and isinstance(actor['name_hex'], str) and
            re.fullmatch(r'(?:[0-9a-f]{2}){0,31}', actor['name_hex']) is not None and
            b'\0' not in bytes.fromhex(actor['name_hex']))


def decode_tree(value):
    if value is None:
        return None
    require(isinstance(value, list) and 1 <= len(value) <= MAX_SCENES, 'Invalid copied Scene tree bounds')
    scenes = []
    ordinals = Counter()
    previous = total_slots = 0
    for index, row in enumerate(value, 1):
        require(isinstance(row, list) and len(row) == 4, 'Invalid copied Scene tree row')
        parent, count, name, ordinal = row
        require(integer(parent, previous, index - 1) and (parent == 0) == (index == 1) and
                integer(count, 0, MAX_TOTAL_SLOTS - total_slots) and valid_class(name) and integer(ordinal, 1, 128),
                'Invalid copied Scene parent, class or slot count')
        ordinals[parent, name] += 1
        require(ordinal == ordinals[parent, name], 'Copied Scene sibling ordinal differs')
        prefix = scenes[parent - 1]['path'] if parent else []
        path = [*prefix, dict(class_name=name, ordinal=ordinal)]
        validate_path(path)
        scenes.append(dict(path=path, parent_index=parent or None, slot_count=count))
        previous = parent
        total_slots += count
    return scenes


def validate(snapshot, profile):
    pinned = PROFILES.get(profile['id'])
    require(pinned is not None and (pinned['executable'], pinned['sha256']) == (profile['executable'], profile['sha256']),
            'No direct-slot export for this exact build')
    if snapshot is None:
        return None
    require(isinstance(snapshot, dict) and set(snapshot) == {'actor_count', 'scene_count', 'scenes', 'actors', 'atomic'} and
            isinstance(snapshot['scenes'], list) and integer(snapshot['scene_count'], 1, MAX_SCENES) and
            len(snapshot['scenes']) == snapshot['scene_count'] and isinstance(snapshot['actors'], list) and
            integer(snapshot['actor_count'], 0, MAX_TOTAL_SLOTS) and len(snapshot['actors']) == snapshot['actor_count'] and
            snapshot['atomic'] is False, 'Invalid copied direct-slot snapshot')
    scenes = snapshot['scenes']
    tree = []
    for scene in scenes:
        require(isinstance(scene, dict) and set(scene) == {'path','parent_index','slot_count','skipped_slots'},
                'Invalid copied Scene envelope')
        path = validate_path(scene['path'])
        parent = scene['parent_index']
        require(parent is None or integer(parent, 1, MAX_SCENES - 1), 'Invalid copied Scene parent index')
        tree.append([parent or 0, scene['slot_count'], path[-1]['class_name'], path[-1]['ordinal']])
    checked = decode_tree(tree)
    counts = Counter()
    previous = (0, 0)
    for actor in snapshot['actors']:
        require(isinstance(actor, dict) and set(actor) == {'scene_index','direct_slot','class_name','name_hex'} and
                integer(actor['scene_index'], 1, len(scenes)) and integer(actor['direct_slot'], 1, MAX_SCENE_SLOTS) and
                row_fields(actor), 'Invalid copied Actor locator')
        index, slot = actor['scene_index'], actor['direct_slot']
        require(previous < (index, slot) and slot <= scenes[index - 1]['slot_count'], 'Invalid locator order or slot range')
        previous = (index, slot)
        counts[index] += 1
    for index, (scene, expected) in enumerate(zip(scenes, checked), 1):
        examined = min(scene['slot_count'], MAX_SCENE_SLOTS)
        require(scene['path'] == expected['path'] and integer(scene['skipped_slots'], 0, examined) and
                examined - scene['skipped_slots'] == counts[index], 'Copied Scene path or skipped slot counts differ')
    return snapshot


def page_count(snapshot):
    if snapshot is None:
        return 0
    return sum(max(1, (min(scene['slot_count'], MAX_SCENE_SLOTS) + PAGE_SIZE - 1) // PAGE_SIZE) for scene in snapshot['scenes'])


def path_literal(path):
    return '{' + ','.join('{class_name=' + json.dumps(part['class_name']) + ',ordinal=' + str(part['ordinal']) + '}'
                          for part in path) + '}'


def sweep(call):
    scenes = decode_tree(call(TREE))
    if scenes is None:
        return None
    actors = []
    for index, scene in enumerate(scenes, 1):
        prefix = f'local path={path_literal(scene["path"])}; local limit={PAGE_SIZE}; '
        bound = min(scene['slot_count'], MAX_SCENE_SLOTS)
        first = 1
        scene['skipped_slots'] = 0
        while True:
            page = call(f'{prefix}local first={first}; {PAGE}')
            require(isinstance(page, list) and len(page) == 7, 'Invalid direct-slot page envelope')
            start, count, examined, skipped, following, truncated, rows = page
            end = min(bound, first + PAGE_SIZE - 1)
            require(integer(start, first, first) and integer(count, scene['slot_count'], scene['slot_count']) and
                    integer(examined, max(0, end - first + 1), max(0, end - first + 1)) and
                    integer(skipped, 0, examined) and integer(following, 0, MAX_SCENE_SLOTS) and
                    following == (end + 1 if end < bound else 0) and truncated is (count > MAX_SCENE_SLOTS) and
                    isinstance(rows, list) and len(rows) == examined - skipped, 'Copied direct-slot page bounds or continuation differs')
            previous = first - 1
            for row in rows:
                require(isinstance(row, list) and len(row) == 3 and integer(row[0], previous + 1, end),
                        'Invalid copied direct-slot page row/order')
                slot, name, stored = row
                actor = dict(scene_index=index,direct_slot=slot,class_name=name,name_hex=stored)
                require(row_fields(actor), 'Invalid copied locator class/name')
                actors.append(actor)
                previous = slot
            scene['skipped_slots'] += skipped
            if following == 0:
                break
            first = following
    return dict(actor_count=len(actors),scene_count=len(scenes),scenes=scenes,actors=actors,atomic=False)


def capture(query, profile, *, timeout=20):
    validate(None, profile)
    require(type(timeout) in (int,float) and math.isfinite(timeout) and 0 < timeout <= 60, 'Direct-slot deadline must be in (0,60] seconds')
    until = time.monotonic() + timeout
    build_check = 'assert(fdk.call("game.build_sha256")==' + json.dumps(profile['sha256']) + ',"Slot export build differs"); '

    def call(source):
        if time.monotonic() >= until:
            raise TimeoutError('Direct-slot export deadline expired')
        result = query(build_check + source)
        require(isinstance(result, str) and len(result) <= MAX_REPLY_BYTES and result.isascii(), 'Direct-slot reply exceeds its ASCII bound')
        if time.monotonic() >= until:
            raise TimeoutError('Direct-slot export deadline expired')
        return json.loads(result)

    def scene_context():
        copied = call(SCENE_IDENTITY)
        require(isinstance(copied, list) and len(copied) == 2, 'Invalid copied Scene context')
        identity, sequence = copied
        if sequence is not None:
            validate_scene_load_sequence(sequence, profile['id'])
        return validate_scene_identity(identity, profile['id']), sequence

    def check_context(expected):
        current = scene_context()
        require(current[0] == expected[0], 'Stored Scene identity changed during direct-slot export')
        require(current[1] == expected[1], 'Observed Scene load changed during direct-slot export')

    context = scene_context()
    first = validate(sweep(call), profile)
    check_context(context)
    second = validate(sweep(call), profile)
    check_context(context)
    require(first == second, 'Scene tree or direct-slot contents changed between traversal passes')
    identity, sequence = context
    result = dict(format=FORMAT,version=2,game=profile['id'],build_sha256=profile['sha256'],snapshot=second,
                  scene_identity=identity,transfer=dict(mode='direct-slot-pages',page_size=PAGE_SIZE,sweeps=2,
                  pages=2*page_count(second)),scope=SCOPE)
    if sequence is not None:
        result.update(version=3,scene_load_sequence=sequence)
    return result


def main():
    from export_scene_actors import main as export
    return export(operation=capture,profiles=PROFILES,format_prefix=FORMAT,description=__doc__,cached_transfer=False)


if __name__ == '__main__':
    raise SystemExit(main())
