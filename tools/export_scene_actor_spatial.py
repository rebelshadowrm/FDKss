"""Export one owned pinned spatial copy using bounded pages and exact float bits."""
import json
import re
import struct
from scene_actor_spatial import _profile,validate,PROFILES
from owned_copy_transfer import capture as transfer_owned

# Preserve the binary32 wire format even when the owner thread flushes
# subnormals during floating-point conversions. The input is a widened copy.
FLOAT32_WIRE = """
local function float32_word(value)
    assert(type(value)=='number' and value==value+0.0,'Expected an exact numeric component')
    local bits=string.unpack('<I8',string.pack('<d',value))
    local sign=(bits>>32)&0x80000000
    local exponent=(bits>>52)&0x7ff
    local fraction=bits&0x000fffffffffffff
    if exponent==0 and fraction==0 then return sign end
    if exponent>=897 and exponent<=1150 and (fraction&0x1fffffff)==0 then
        return sign | ((exponent-896)<<23) | (fraction>>29)
    end
    if exponent>=874 and exponent<=896 then
        local shift=926-exponent
        local significand=(1<<52)|fraction
        if (significand&((1<<shift)-1))==0 then return sign | (significand>>shift) end
    end
    error('Component is not an exact finite float32')
end
local function pack_pose(t,q)
    return string.pack('<I4I4I4I4I4I4I4',float32_word(t[1]),float32_word(t[2]),float32_word(t[3]),
        float32_word(q[1]),float32_word(q[2]),float32_word(q[3]),float32_word(q[4]))
end
"""

PRODUCER=FLOAT32_WIRE+'''local s=fdk.scene_actor_spatial_snapshot()
local body='null'
if s then
    local rows={}
    for i,r in ipairs(s.actors) do
        local t,q=r.translation,r.rotation_xyzw
        local raw=pack_pose(t,q)
        local hex={}
        for n=1,#raw do hex[n]=string.format('%02x',raw:byte(n)) end
        rows[i]=string.format('[%q,%q]',r.class_name,table.concat(hex))
    end
    body=string.format('{"actor_count":%d,"scene_count":%d,"atomic":false,"actors":[%s]}',
        s.actor_count,s.scene_count,table.concat(rows,','))
end'''


def decode(text,profile):
    value=json.loads(text)
    if value is not None:
        if not isinstance(value,dict) or not isinstance(value.get('actors'),list):raise ValueError('Invalid spatial wire copy')
        actors=[]
        for row in value['actors']:
            if (not isinstance(row,list) or len(row)!=2 or not isinstance(row[1],str) or
                re.fullmatch(r'[0-9a-f]{56}',row[1]) is None):raise ValueError('Invalid spatial wire row/bits')
            numbers=struct.unpack('<7f',bytes.fromhex(row[1]))
            actors.append(dict(class_name=row[0],translation=list(numbers[:3]),rotation_xyzw=list(numbers[3:])))
        value=dict(value,actors=actors)
    return validate(value,profile)


def wire_bytes(snapshot):
    if snapshot is None:return 4
    wire=dict(actor_count=snapshot['actor_count'],scene_count=snapshot['scene_count'],atomic=False,
        actors=[[r['class_name'],struct.pack('<7f',*r['translation'],*r['rotation_xyzw']).hex()] for r in snapshot['actors']])
    return len(json.dumps(wire,separators=(',',':'),ensure_ascii=True).encode('ascii'))


def capture(query,profile,*,timeout=20):
    own=_profile(profile)
    copied=transfer_owned(query,own['sha256'],PRODUCER,lambda text:decode(text,profile),timeout=timeout)
    return dict(format='fdkss.scene-actor-spatial-export',version=1,game=own['id'],build_sha256=own['sha256'],**copied,
        scope='Non-atomic stored translation/raw XYZW quaternion; coordinate basis, liveness and persistent identity unassigned')


def main():
    from export_scene_actors import main as export
    return export(operation=capture,profiles=PROFILES,format_prefix='fdkss.scene-actor-spatial-export',description=__doc__)


if __name__=='__main__':raise SystemExit(main())
