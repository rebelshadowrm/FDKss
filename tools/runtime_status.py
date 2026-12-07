"""Copied core runtime status for pinned game profiles; no engine objects retained."""
import argparse
import ctypes as C
from datetime import datetime, timezone
import json
import hashlib
import math
from pathlib import Path
import sys

STATUS_LUA = """return '{"build_sha256":"'..fdk.call('game.build_sha256')..
'","capabilities":'..fdk.call('game.capabilities')..',"updates":'..
fdk.call('game.update_info')..',"mods":'..fdk.call('game.mod_names')..'}'"""


def validate(value, profile):
    if value.get('build_sha256') != profile['sha256']: raise ValueError('Console build mismatch')
    caps, updates = value['capabilities'], value['updates']
    source='fdk.application.update' if profile['family']=='sky' else 'fdk.framework.frame'
    if updates.get('source') != source or caps.get('update_source') != source:
        raise ValueError('Update source differs from accepted profile')
    if any(caps.get(k) is not profile['actor_api'] for k in ('engine_properties','actor_api','vm_api')):
        raise ValueError('Capability boundary differs from accepted profile')
    if type(updates.get('count')) is not int or not 0 <= updates['count'] <= 0xffffffffffffffff or type(updates.get('thread')) is not int or not 0 <= updates['thread'] <= 0xffffffff:
        raise ValueError('Invalid owner/count')
    delta=updates.get('delta_seconds')
    if type(delta) not in (int,float) or delta < 0 or delta>sys.float_info.max or not math.isfinite(delta):
        raise ValueError('Invalid copied engine delta')
    if not isinstance(value.get('mods'),list) or any(not isinstance(v,str) for v in value['mods']):
        raise ValueError('Invalid mod names')
    return dict(format='fdkss.runtime-status',version=1,game=profile['id'],
        observed_utc=datetime.now(timezone.utc).isoformat(),ready=updates['count']>0 and updates['thread']>0,
        observation=value,scope='Copied core API values; no Actor lifetime, gameplay or save-menu readiness inferred')


STATE_LUA = """local s=fdk.application_state_snapshot(); if not s then return 'null' end; return '{"state_id":'..s.state_id..'}'"""


VIEWPORT_LUA = """local s=fdk.application_viewport_snapshot(); if not s then return 'null' end; return '{"x":'..s.x..',"y":'..s.y..',"width":'..s.width..',"height":'..s.height..'}'"""


CURRENT_SCENE_LUA = """local s=fdk.current_scene_snapshot(); if not s then return 'null' end; return string.format('{"kind":%q,"value":%q,"atomic":false}',s.kind,s.value)"""

TIMING_LUA = """local s=fdk.application_timing_snapshot(); local function n(v) local t=string.format('%.17g',v); if not t:find('[.eE]') then t=t..'.0' end; return t end; return string.format('{"update_counter":%d,"delta_seconds":%s,"reported_fps":%s}',s.update_counter,n(s.delta_seconds),n(s.reported_fps))"""

FRAMEWORK_TIMING_LUA = """local s=fdk.framework_timing_snapshot(); local function n(v) local t=string.format('%.17g',v); if not t:find('[.eE]') then t=t..'.0' end; return t end; return string.format('{"clamped_step_seconds":%s,"scaled_step_seconds":%s,"smoothed_step_seconds":%s,"time_scale":%s,"history_next":%d,"history_count":%d,"atomic":false}',n(s.clamped_step_seconds),n(s.scaled_step_seconds),n(s.smoothed_step_seconds),n(s.time_scale),s.history_next,s.history_count)"""

INVENTORY_LUA = """local s=fdk.scene_inventory_snapshot(); if not s then return 'null' end; local rows={}; for _,r in ipairs(s.classes) do rows[#rows+1]=string.format('{"class_name":%q,"count":%d}',r.class_name,r.count) end; return string.format('{"actor_count":%d,"scene_count":%d,"classes":[%s],"atomic":false}',s.actor_count,s.scene_count,table.concat(rows,','))"""

ACTORS_LUA = """local s=fdk.scene_actors_snapshot(); if not s then return 'null' end; local rows={}; for _,r in ipairs(s.actors) do rows[#rows+1]=string.format('[%q,%q,%d,%d]',r.class_name,r.name_hex,r.name_hash,r.update_flags) end; return string.format('{"actor_count":%d,"scene_count":%d,"actors":[%s],"atomic":false}',s.actor_count,s.scene_count,table.concat(rows,','))"""

CHARACTER_LUA = """
if not fdk.binding_kind or fdk.binding_kind('engine.controlled_character')~='typed' then return 'unavailable' end
local s=fdk.controlled_character_snapshot()
if not s then return 'null' end
assert(s.atomic==false)
local function hex(bytes)
    return (bytes:gsub('.',function(byte) return string.format('%02x',byte:byte()) end))
end
local pose=string.pack('<ddd',table.unpack(s.translation))..string.pack('<dddd',table.unpack(s.rotation_xyzw))
return string.format('[%q,%s,%d,%q]',hex(s.stored_name),tostring(s.stored_name_hash or 'null'),s.scene_count,hex(pose))
"""


def controlled_character_section(query,profile):
    import re
    import struct
    from copied_api_sdk import selected
    from scene_actor_details import validate_stored_name
    from scene_actor_spatial import _floats
    from scene_inventory import MAX_SCENES

    game = selected(profile)
    raw = query(CHARACTER_LUA) if game in ('daybreak1','horizon','ysx','ysxpn') else 'unavailable'
    snapshot = None
    if raw not in ('unavailable','null'):
        if not isinstance(raw,str) or len(raw)>256:
            raise ValueError('Controlled-character reply exceeds bounds')
        wire = json.loads(raw)
        if not isinstance(wire,list) or len(wire)!=4:
            raise ValueError('Invalid controlled-character reply')
        name,name_hash,scenes,pose = wire
        validate_stored_name(name)
        if not (type(name_hash) is int and 0<=name_hash<=0xffffffff if game in ('ysx','ysxpn') else name_hash is None):
            raise ValueError('Controlled-character stored hash differs from the profile')
        if (type(scenes) is not int or not 1<=scenes<=MAX_SCENES or
                not isinstance(pose,str) or not re.fullmatch('[0-9a-f]{112}',pose)):
            raise ValueError('Invalid controlled-character Scene count or pose')
        # Send widened Lua numbers unchanged across game floating-point modes.
        values = _floats(list(struct.unpack('<7d',bytes.fromhex(pose))),7)
        snapshot = dict(stored_name_hex=name,stored_name_hash=name_hash,scene_count=scenes,
                        translation=values[:3],rotation_xyzw=values[3:],atomic=False)
    return dict(supported=raw!='unavailable',available=snapshot is not None,snapshot=snapshot,
                scope='Copied current selection and stored pose in the verified Scene inventory')

def bindings_section(query, prefix):
    """Keep arbitrary native name bytes intact across the text console."""
    if not isinstance(prefix,str) or '\0' in prefix:
        raise ValueError('Binding prefix must be text without NUL')
    encoded = prefix.encode('utf8')
    source = """
        if type(fdk.bindings)~='function' then return 'unavailable' end
        local prefix=(('%s'):gsub('..',function(h)return string.char(tonumber(h,16))end))
        local rows={'v1'}
        local total=6
        for name,kind in pairs(fdk.bindings(prefix)) do
            assert(kind=='typed' or kind=='string','unknown binding kind')
            total=total+2+#name*2
            assert(total<=16383,'binding catalog exceeds the console limit; use a narrower prefix')
            local hex=(name:gsub('.',function(c)return string.format('%%02x',c:byte())end))
            rows[#rows+1]=(kind=='typed' and 't' or 's')..hex
        end
        rows[#rows+1]='end'
        return table.concat(rows,'|')
    """ % encoded.hex()
    raw = query(source)
    if raw=='unavailable':
        return dict(supported=False,prefix=prefix,bindings=None)
    import re
    parts=raw.split('|')
    if len(raw)>16383 or parts[0]!='v1' or parts[-1]!='end':
        raise ValueError('Incomplete binding catalog')
    entries={}
    for row in parts[1:-1]:
        if not re.fullmatch('[st](?:[0-9a-f]{2})+',row):
            raise ValueError('Malformed binding catalog entry')
        name=bytes.fromhex(row[1:])
        if b'\0' in name or not name.startswith(encoded) or name in entries:
            raise ValueError('Duplicate or unexpected binding name')
        try:
            label=name.decode('utf8')
        except UnicodeDecodeError:
            label=None
        entries[name]=dict(name=label,name_hex=row[1:],kind='typed' if row[0]=='t' else 'string')
    return dict(supported=True,prefix=prefix,bindings=[entries[n] for n in sorted(entries)])


def application_timing_section(query,profile,observation):
    from application_timing import PROFILES,validate_external
    binding = PROFILES.get(profile['id'])
    supported = binding is not None and all(profile[k]==binding[k] for k in ('executable','sha256'))
    if observation['capabilities'].get('application_timing') is not supported:
        raise ValueError('Application-timing capability differs from accepted build')
    snapshot = validate_external(json.loads(query(TIMING_LUA)),profile) if supported else None
    return dict(supported=supported,available=supported,snapshot=snapshot,
        scope='Non-atomic application update words; counter wraps, reported FPS may be historical; no wall-clock measurement')


def framework_timing_section(query,profile,observation):
    from framework_timing import PROFILES,validate as validate_framework_timing
    own=PROFILES.get(profile.get('id'))
    supported=own is not None and all(profile.get(k)==own[k] for k in ('id','executable','sha256'))
    if observation['capabilities'].get('framework_timing') is not supported:
        raise ValueError('Framework-timing capability differs from accepted build')
    snapshot=validate_framework_timing(json.loads(query(FRAMEWORK_TIMING_LUA)),profile) if supported else None
    return dict(supported=supported,available=supported,snapshot=snapshot,
        scope='Non-atomic stored steps/scale/ring words; no update counter, FPS, wall-clock accuracy or gameplay clock')


def capture(query, profile, with_application_state=False, with_application_viewport=False, with_current_scene=False, with_application_timing=False, with_scene_inventory=False, with_scene_actors=False, with_scene_actor_metadata=False, with_scene_actor_spatial=False, with_framework_timing=False, with_controlled_character=False, binding_prefix=None):
    result = validate(json.loads(query(STATUS_LUA)),profile)
    if binding_prefix is not None:
        result['bindings']=bindings_section(query,binding_prefix)
    if with_controlled_character:
        result['controlled_character']=controlled_character_section(query,profile)
    if with_application_state:
        from application_state import PROFILES
        binding = PROFILES.get(profile['executable'])
        supported = binding is not None and binding[0] == profile['sha256']
        if result['observation']['capabilities'].get('application_state') is not supported:
            raise ValueError('Application-state capability differs from accepted build')
        snapshot = json.loads(query(STATE_LUA)) if supported else None
        slots = 12 if profile['id'] in ('ysx','ysxpn') else 8 if profile['id']=='daybreak1' else 6
        if snapshot is not None and (not isinstance(snapshot,dict) or set(snapshot)!={'state_id'} or
                type(snapshot['state_id']) is not int or not 0<=snapshot['state_id']<slots):
            raise ValueError('Invalid copied application-state result')
        result['application_state'] = dict(supported=supported,available=snapshot is not None,snapshot=snapshot,
            scope='Game-specific non-atomic copied ID; no gameplay or save-loading readiness inferred')
    if with_application_viewport:
        from application_state import PROFILES
        from application_viewport import decode
        supported=profile['executable']=='kyoto_xanadu.exe' and profile['sha256']==PROFILES['kyoto_xanadu.exe'][0]
        if result['observation']['capabilities'].get('application_viewport') is not supported:
            raise ValueError('Viewport capability differs from accepted build')
        snapshot=json.loads(query(VIEWPORT_LUA)) if supported else None
        if snapshot is not None:
            if not isinstance(snapshot,dict) or set(snapshot)!={'x','y','width','height'}:
                raise ValueError('Invalid copied viewport shape')
            dimensions=(snapshot['width'],snapshot['height']);offsets=(snapshot['x'],snapshot['y'])
            if decode(dimensions,offsets,dimensions,offsets)!=snapshot:raise ValueError('Invalid available viewport')
        result['application_viewport']=dict(supported=supported,available=snapshot is not None,snapshot=snapshot,
            scope='Non-atomic presentation rectangle before renderer scaling; dynamic resize/device-loss unverified')
    if with_current_scene:
        from current_scene import PROFILES,validate as validate_scene
        binding=PROFILES.get(profile['id'])
        supported=binding is not None and all(profile[k]==binding[k] for k in ('executable','sha256'))
        if result['observation']['capabilities'].get('current_scene') is not supported:
            raise ValueError('Current-scene capability differs from accepted build')
        snapshot=validate_scene(json.loads(query(CURRENT_SCENE_LUA)),profile) if supported else None
        result['current_scene']=dict(supported=supported,available=snapshot is not None,snapshot=snapshot,
            scope='Non-atomic stored scene identifier; no load-success, gameplay or object-lifetime guarantee')
    if with_application_timing:
        result['application_timing']=application_timing_section(query,profile,result['observation'])
    if with_framework_timing:
        result['framework_timing']=framework_timing_section(query,profile,result['observation'])
    if with_scene_inventory:
        from scene_inventory import PROFILES,validate as validate_inventory
        binding=PROFILES.get(profile['id'])
        supported=binding is not None and all(profile[k]==binding[k] for k in ('executable','sha256'))
        if result['observation']['capabilities'].get('scene_inventory') is not supported:
            raise ValueError('Scene-inventory capability differs from accepted build')
        snapshot=validate_inventory(json.loads(query(INVENTORY_LUA)),profile) if supported else None
        result['scene_inventory']=dict(supported=supported,available=snapshot is not None,snapshot=snapshot,
            scope='Non-atomic stored Actor class counts, including pools; no handles, liveness or gameplay readiness')
    if with_scene_actors:
        from scene_actors import PROFILES,validate as validate_actors
        binding=PROFILES.get(profile['id'])
        supported=binding is not None and all(profile[k]==binding[k] for k in ('executable','sha256'))
        if result['observation']['capabilities'].get('scene_actors') is not supported:
            raise ValueError('Scene-actors capability differs from accepted build')
        snapshot=json.loads(query(ACTORS_LUA)) if supported else None
        if snapshot is not None:
            if not isinstance(snapshot,dict) or not isinstance(snapshot.get('actors'),list):raise ValueError('Invalid Scene actors wire shape')
            rows=[]
            for row in snapshot['actors']:
                if not isinstance(row,list) or len(row)!=4:raise ValueError('Invalid Scene actor wire row')
                rows.append(dict(zip(('class_name','name_hex','name_hash','update_flags'),row)))
            snapshot=dict(snapshot,actors=rows)
        snapshot=validate_actors(snapshot,profile) if supported else None
        result['scene_actors']=dict(supported=supported,available=snapshot is not None,snapshot=snapshot,
            scope='Non-atomic stored Actor name bytes/hash/raw flags; copy order is not persistent identity')
    if with_scene_actor_metadata:
        from scene_actor_metadata import PROFILES,validate as validate_metadata
        from export_scene_actor_metadata import capture as export_metadata
        binding=PROFILES.get(profile['id'])
        supported=binding is not None and all(profile[k]==binding[k] for k in ('executable','sha256'))
        if result['observation']['capabilities'].get('scene_actor_metadata') is not supported:
            raise ValueError('Scene-actor-metadata capability differs from accepted build')
        exported=export_metadata(query,profile) if supported else None
        snapshot=validate_metadata(exported['snapshot'],profile) if supported else None
        result['scene_actor_metadata']=dict(supported=supported,available=snapshot is not None,snapshot=snapshot,
            transfer=exported['transfer'] if exported else None,
            scope='Non-atomic stored string slots, optional hashes and opaque flags; roles and persistent identity unassigned')
    if with_scene_actor_spatial:
        from scene_actor_spatial import PROFILES,validate as validate_spatial
        from export_scene_actor_spatial import capture as export_spatial
        binding=PROFILES.get(profile['id'])
        supported=binding is not None and all(profile[k]==binding[k] for k in ('executable','sha256'))
        if result['observation']['capabilities'].get('scene_actor_spatial') is not supported:
            raise ValueError('Scene-actor-spatial capability differs from accepted build')
        exported=export_spatial(query,profile) if supported else None
        snapshot=validate_spatial(exported['snapshot'],profile) if supported else None
        result['scene_actor_spatial']=dict(supported=supported,available=snapshot is not None,snapshot=snapshot,
            transfer=exported['transfer'] if exported else None,
            scope='Non-atomic stored translation/raw quaternion; basis, liveness and persistent identity unassigned')
    return result


def opened_process_identity(process, profile):
    from windows_process import kernel
    kernel.GetProcessTimes.argtypes = [C.c_void_p] + [C.POINTER(C.c_uint64)] * 4
    times = [C.c_uint64() for _ in range(4)]
    if not kernel.GetProcessTimes(process.handle, *[C.byref(value) for value in times]):
        raise C.WinError(C.get_last_error())
    modules = [dict(module, disk_sha256=hashlib.sha256(Path(module['path']).read_bytes()).hexdigest())
               for module in process.modules if Path(module['path']).name.lower() == 'fdkss.dll']
    return dict(pid=process.pid, creation_filetime=times[0].value, path=str(process.path),
                sha256=profile['sha256'], image_base=process.base, modules=modules)


def process_identity(pid,profile):
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as process:
        return opened_process_identity(process, profile)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game',required=True)
    parser.add_argument('--pid',required=True,type=int)
    parser.add_argument('--mod',default='RuntimeDiagnostics',help='An already loaded Lua mod; this tool does not attach or start one')
    parser.add_argument('--timeout',type=float,default=3)
    parser.add_argument('--application-state',action='store_true',help='Include a copied state ID where independently supported')
    parser.add_argument('--application-viewport',action='store_true',help='Include the Kyoto presentation rectangle where independently supported')
    parser.add_argument('--current-scene',action='store_true',help='Include a copied stored scene identifier where independently supported')
    parser.add_argument('--application-timing',action='store_true',help='Include independently supported application counter/step/reported FPS')
    parser.add_argument('--framework-timing',action='store_true',help='Include separately supported stored Framework steps/scale/ring words')
    parser.add_argument('--scene-inventory',action='store_true',help='Include supported copied Scene Actor class counts')
    parser.add_argument('--scene-actors',action='store_true',help='Include copied Nordics stored name bytes and opaque flags')
    parser.add_argument('--scene-actor-metadata',action='store_true',help='Include independently supported stored strings/optional hashes/raw flags through bounded pages')
    parser.add_argument('--scene-actor-spatial',action='store_true',help='Include supported stored translation/raw quaternion through bounded pages')
    parser.add_argument('--bindings',nargs='?',const='',metavar='PREFIX',help='List bindings visible to this mod, optionally by literal name prefix')
    parser.add_argument('--controlled-character',action='store_true',help='Include the selected character name and pose where supported')
    args=parser.parse_args()
    if sys.platform!='win32' or not 0<args.pid<=0xffffffff or not .1<=args.timeout<=10:
        parser.error('Windows, positive bounded PID and timeout .1..10 required')
    from run_game_tests import select_profile
    profile=select_profile(args.game,'core-lifecycle')
    def identity():return process_identity(args.pid,profile)
    before=identity()
    if not before['modules']:raise ValueError('No loaded FDKss module')
    def query(source):
        # Reuse the bounded pipe client for single copies and paged exports;
        # no helper process/window is needed. Identity still brackets capture.
        from console import execute
        return execute(args.pid,args.mod,source,timeout=max(1,int(args.timeout*1000)))
    result=capture(query,profile,args.application_state,args.application_viewport,args.current_scene,args.application_timing,args.scene_inventory,args.scene_actors,args.scene_actor_metadata,args.scene_actor_spatial,args.framework_timing,args.controlled_character,args.bindings)
    if identity()!=before:raise ValueError('Process/module identity changed during observation')
    result['identity']=before
    print(json.dumps(result,indent=2,allow_nan=False))
    return 0


if __name__=='__main__':raise SystemExit(main())
