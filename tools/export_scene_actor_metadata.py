"""Export one owned stored-Actor-metadata copy through bounded console pages."""
import json
from scene_actor_metadata import _profile,validate,PROFILES
from owned_copy_transfer import capture as transfer_owned

PRODUCER='''local s=fdk.scene_actor_metadata_snapshot()
local body='null'
if s then
    local rows,hashes={},{}
    for i,v in ipairs(s.string_hashes) do hashes[i]=v and 'true' or 'false' end
    for i,r in ipairs(s.actors) do
        local strings={}
        for n,v in ipairs(r.strings) do
            strings[n]=string.format('[%q,%s]',v.hex,v.hash==nil and 'null' or string.format('%d',v.hash))
        end
        rows[i]=string.format('[%q,%d,[%s]]',r.class_name,r.update_flags,table.concat(strings,','))
    end
    body=string.format('{"actor_count":%d,"scene_count":%d,"string_hashes":[%s],"atomic":false,"actors":[%s]}',
        s.actor_count,s.scene_count,table.concat(hashes,','),table.concat(rows,','))
end'''


def decode(text,profile):
    value=json.loads(text)
    if value is not None:
        if not isinstance(value,dict) or not isinstance(value.get('actors'),list):raise ValueError('Invalid Actor metadata wire copy')
        rows=[]
        for row in value['actors']:
            if not isinstance(row,list) or len(row)!=3 or not isinstance(row[2],list):raise ValueError('Invalid Actor metadata wire row')
            strings=[]
            for field in row[2]:
                if not isinstance(field,list) or len(field)!=2:raise ValueError('Invalid Actor metadata wire string')
                strings.append(dict(hex=field[0],hash=field[1]))
            rows.append(dict(class_name=row[0],update_flags=row[1],strings=strings))
        value=dict(value,actors=rows)
    return validate(value,profile)


def wire_bytes(snapshot):
    """Canonical ASCII wire length for saved receipt consistency, not freshness."""
    if snapshot is None:return 4
    wire=dict(actor_count=snapshot['actor_count'],scene_count=snapshot['scene_count'],
        string_hashes=snapshot['string_hashes'],atomic=False,
        actors=[[r['class_name'],r['update_flags'],[[s['hex'],s['hash']] for s in r['strings']]] for r in snapshot['actors']])
    return len(json.dumps(wire,separators=(',',':'),ensure_ascii=True).encode('ascii'))


def capture(query,profile,*,timeout=20):
    own=_profile(profile)
    value=transfer_owned(query,own['sha256'],PRODUCER,lambda text:decode(text,profile),timeout=timeout)
    return dict(format='fdkss.scene-actor-metadata-export',version=1,game=own['id'],build_sha256=own['sha256'],**value,
        scope='Non-atomic stored string slots/optional hashes/raw flags; roles, liveness and persistent identity unassigned')


def main():
    from export_scene_actors import main as export
    return export(operation=capture,profiles=PROFILES,format_prefix='fdkss.scene-actor-metadata-export',description=__doc__)


if __name__=='__main__':raise SystemExit(main())
