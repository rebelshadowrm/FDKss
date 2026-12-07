"""Export one owned Actor details snapshot through bounded console pages."""
import json
import re
import struct

from owned_copy_transfer import capture as transfer_owned
from export_scene_actor_spatial import FLOAT32_WIRE
from scene_actor_details import PROFILES, profiles, validate, validate_class, validate_stored_name
from scene_inventory import MAX_ACTORS


FORMAT = 'fdkss.scene-actor-details-export'
SCOPE = 'One non-atomic copy of stored strings, flags, translation and XYZW rotation for each source row'
PRODUCER = FLOAT32_WIRE + '''local snapshot=fdk.scene_actor_details_snapshot()
local body='null'
if snapshot then
    local rows,hashes={},{}
    for i,hashed in ipairs(snapshot.string_hashes) do hashes[i]=hashed and 'true' or 'false' end
    for i,row in ipairs(snapshot.actors) do
        local strings={}
        for n,field in ipairs(row.strings) do
            strings[n]=string.format('[%q,%s]',field.hex,field.hash==nil and 'null' or string.format('%d',field.hash))
        end
        local t,q=row.translation,row.rotation_xyzw
        local bytes=pack_pose(t,q)
        local hex={}
        for n=1,#bytes do hex[n]=string.format('%02x',bytes:byte(n)) end
        rows[i]=string.format('[%q,%d,[%s],%q]',row.class_name,row.update_flags,table.concat(strings,','),table.concat(hex))
    end
    body=string.format('{"actor_count":%d,"scene_count":%d,"string_hashes":[%s],"atomic":false,"actors":[%s]}',
        snapshot.actor_count,snapshot.scene_count,table.concat(hashes,','),table.concat(rows,','))
end'''


def decode(text,profile,*,class_name=None,slot=None,stored_name=None):
    value = json.loads(text)
    if value is None:
        return validate(None,profile)
    if not isinstance(value,dict) or not isinstance(value.get('actors'),list) or len(value['actors'])>MAX_ACTORS:
        raise ValueError('Invalid Actor details wire copy')
    if slot is not None and (not isinstance(value.get('string_hashes'),list) or slot>len(value['string_hashes'])):
        raise ValueError('Actor details wire string slot is unavailable')
    rows = []
    for row in value['actors']:
        if (not isinstance(row,list) or len(row)!=4 or not isinstance(row[2],list) or not 1<=len(row[2])<=2 or
                not isinstance(row[3],str) or re.fullmatch(r'[0-9a-f]{56}',row[3]) is None):
            raise ValueError('Invalid Actor details wire row')
        if class_name is not None and row[0]!=class_name:
            raise ValueError('Actor details wire row differs from selected class')
        strings = []
        for field in row[2]:
            if not isinstance(field,list) or len(field)!=2:
                raise ValueError('Invalid Actor details wire string')
            strings.append(dict(hex=field[0],hash=field[1]))
        if slot is not None and (slot>len(strings) or strings[slot-1]['hex']!=stored_name):
            raise ValueError('Actor details wire row differs from selected stored name')
        components = struct.unpack('<7f',bytes.fromhex(row[3]))
        rows.append(dict(class_name=row[0],update_flags=row[1],strings=strings,
                         translation=list(components[:3]),rotation_xyzw=list(components[3:])))
    return validate(dict(value,actors=rows),profile)


def capture(query,profile,*,timeout=20,class_name=None,slot=None,stored_name=None,include_derived=False):
    metadata,_ = profiles(profile)
    script = PRODUCER
    literal = 'nil' if class_name is None else json.dumps(validate_class(class_name))
    if type(include_derived) is not bool or (include_derived and class_name is None):
        raise ValueError('A derived Actor selection requires a class name')
    derived = ',true' if include_derived else ''
    if slot is not None or stored_name is not None:
        if type(slot) is not int or not 1<=slot<=len(metadata['strings']):
            raise ValueError('Requested stored Actor string slot is unavailable')
        name = bytes.fromhex(validate_stored_name(stored_name))
        byte_list = ','.join(str(value) for value in name)
        script = script.replace('snapshot()',f'snapshot({literal},{slot},string.char({byte_list}){derived})',1)
    elif class_name is not None:
        script = script.replace('snapshot()',f'snapshot({literal}{derived})',1)
    result = transfer_owned(query,metadata['sha256'],script,
        lambda text:decode(text,profile,class_name=None if include_derived else class_name,slot=slot,stored_name=stored_name),
        timeout=timeout)
    exported = dict(format=FORMAT,version=1,game=metadata['id'],build_sha256=metadata['sha256'],**result,scope=SCOPE)
    if class_name is not None:
        exported['class_name'] = class_name
    if slot is not None:
        exported.update(slot=slot,stored_name=stored_name)
    if include_derived:
        exported['include_derived'] = True
    return exported


def wire_bytes(snapshot):
    if snapshot is None:
        return 4
    rows = [[row['class_name'],row['update_flags'],[[item['hex'],item['hash']] for item in row['strings']],
             struct.pack('<7f',*row['translation'],*row['rotation_xyzw']).hex()] for row in snapshot['actors']]
    wire = dict(snapshot,actors=rows)
    return len(json.dumps(wire,separators=(',',':'),ensure_ascii=True).encode('ascii'))


if __name__=='__main__':
    from export_scene_actors import main

    raise SystemExit(main(operation=capture,profiles=PROFILES,format_prefix=FORMAT,description=__doc__,
                          class_validator=validate_class,stored_name_validator=validate_stored_name,derived_selection=True))
