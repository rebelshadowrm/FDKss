"""Independent pointer-free Scene class inventories on six pinned builds.

External bounded reads only. Stored references and names are copied, not retained
Actor identities. No native API or callable/lifetime contract is supplied here.
"""
from collections import Counter
import json
from pathlib import Path
import struct

from application_state import ObservationTransition

MAX_ACTORS=4096
MAX_TREE_ACTORS=8192
MAX_SCENES=128
MAX_DEPTH=16
MAX_CAPACITY=1<<20
MAX_ADDRESS=0x7fffffffffff
_data=json.loads(Path(__file__).with_name('scene_inventory_profiles.json').read_text(encoding='utf8'))
if (_data['format'],_data['version'])!=('fdkss.scene-inventory-profiles',1):
    raise ValueError('Unknown Scene inventory profile format')
PROFILES={p['id']:p for p in _data['profiles']}


def _profile(profile):
    own=PROFILES.get(profile.get('id')) if isinstance(profile,dict) else None
    if own is None or any(profile.get(k)!=own[k] for k in ('executable','sha256')):
        raise ValueError('No Scene inventory reader for this exact game/build')
    return own


def _pointer(value):
    return type(value) is int and 0x10000<=value<=MAX_ADDRESS and value%8==0


def validate(value,profile):
    own=_profile(profile)
    if value is None:return None
    if not isinstance(value,dict) or set(value)!={'actor_count','scene_count','classes','atomic'}:
        raise ValueError('Invalid Scene inventory copy shape')
    count=value['actor_count'];scenes=value['scene_count'];rows=value['classes']
    if (type(count) is not int or not 0<=count<=MAX_TREE_ACTORS or type(scenes) is not int or
            not 1<=scenes<=MAX_SCENES or count>scenes*MAX_ACTORS or value['atomic'] is not False or not isinstance(rows,list) or
            len(rows)>len(own['actor_classes'])):
        raise ValueError('Invalid Scene inventory copy bounds')
    names=set(own['actor_classes'].values());previous=None;total=0;copies=[]
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'class_name','count'}:
            raise ValueError('Invalid Scene inventory class record')
        name=row['class_name'];amount=row['count']
        if (not isinstance(name,str) or name not in names or type(amount) is not int or
                not 1<=amount<=count or (previous is not None and name<=previous)):
            raise ValueError('Invalid or unordered Scene inventory class/count')
        previous=name;total+=amount;copies.append(dict(class_name=name,count=amount))
    if total!=count:raise ValueError('Scene inventory class sum differs from Actor count')
    return dict(actor_count=count,scene_count=scenes,classes=copies,atomic=False)


def compare(before,api,after,profile):
    before=validate(before,profile);after=validate(after,profile)
    if before!=after:raise ObservationTransition('Scene inventory changed around API copy')
    try:api=validate(api,profile)
    except ValueError as error:raise AssertionError(str(error)) from error
    if api!=before:raise AssertionError('Scene inventory API differs from independent copy')
    return api


def capture_from(process,profile,*,actor_copy=None,include_tree=False):
    """Copy a bounded tree, then reread every consumed source in parent order.

    Absence is a checked null main Scene. Empty lists remain available inventory.
    Observed changes raise ObservationTransition; malformed/read-fault data never
    becomes empty. These checks do not exclude destruction windows or ABA reuse.
    """
    own=_profile(profile);base=process.base
    if not _pointer(base):raise ValueError('Invalid Scene inventory module base')
    observed=[]
    # RTTI names depend on the table, not the instance. Keep this query-local:
    # every instance vtable is still consumed/reread, and the first occurrence
    # of each table still contributes a metadata observation to reread().
    checked_types={}

    def fetch(kind,address,size):
        if kind=='pointer':return process.pointer(address)
        if kind=='class':return process.class_name(address)
        return process.read(address,size)

    def reread():
        for kind,address,size,old in observed:
            value=fetch(kind,address,size)
            if type(value) is not type(old) or value!=old:
                raise ObservationTransition('Scene inventory source changed during copy')

    def require(ok,message):
        if not ok:
            reread();raise ValueError(message)

    def observe(kind,address,size):
        require(type(address) is int and 0x10000<=address<=MAX_ADDRESS-max(1,size)+1,'Invalid Scene inventory extent')
        try:value=fetch(kind,address,size)
        except OSError:
            reread();raise
        observed.append((kind,address,size,value))
        return value

    def pointer(address):
        require(_pointer(address),'Invalid Scene inventory pointer location')
        value=observe('pointer',address,8)
        require(type(value) is int and (value==0 or _pointer(value)),'Invalid Scene inventory native pointer')
        return value

    def raw(address,size):
        value=observe('raw',address,size)
        require(type(value) is bytes and len(value)==size,'Incomplete Scene inventory copy')
        return value

    def identify(address,tables):
        table=pointer(address);expected=tables.get(hex(table-base))
        require(expected is not None,'Unknown Scene inventory object table '+hex(table-base))
        if table not in checked_types:
            name=observe('class',address,0)
            require(name==expected,'Scene inventory RTTI differs from pinned table')
            checked_types[table]=name
        require(checked_types[table]==expected,'Scene inventory table has conflicting class descriptions')
        return expected

    app=pointer(base+own['root'])
    if not app:
        reread();return None
    if own.get('root_kind')=='dynamic_manager':
        require(own.get('root_self_link') is True and isinstance(own.get('root_class'),str),'Invalid dynamic inventory Manager profile')
        root_class=own['root_class']
    else:
        require('root_kind' not in own and 'storage' in own,'Invalid static inventory Application profile')
        require(app==base+own['storage'],'Scene inventory Application storage differs')
        root_class='.?AVCApp@ysX@@'
    identify(app,{hex(own['application_table']):root_class})
    if own.get('root_kind')=='dynamic_manager':require(pointer(app+8)==app,'Scene inventory Manager self-link differs')
    scene=pointer(app+own['scene_link'])
    if not scene:
        reread();return None
    require(pointer(scene)==base+own['root_scene_table'],'Unexpected main Scene type')
    queue=[(scene,0,None)];visited_scenes=set();visited_actors=set();classes=Counter()
    nodes=[]
    # Callbacks build complete record arrays. Only inventory and tree counts
    # can span more than one full vector without exceeding the record budget.
    limit=MAX_TREE_ACTORS if actor_copy is None else MAX_ACTORS
    while queue:
        current,depth,parent=queue.pop(0)
        require(depth<=MAX_DEPTH and len(visited_scenes)<MAX_SCENES,'Scene inventory tree bound exceeded')
        require(current not in visited_scenes,'Duplicate or cyclic Scene inventory node')
        visited_scenes.add(current);scene_class=identify(current,own['scene_tables'])
        data,count,capacity=struct.unpack('<QQQ',raw(current+own['actor_offset'],24))
        require(count<=capacity<=MAX_CAPACITY and count<=MAX_ACTORS and count<=limit-len(visited_actors),
                'Scene inventory Actor count/capacity differs')
        require((_pointer(data) if capacity else data==0),'Scene inventory Actor storage differs')
        if include_tree:
            nodes.append(dict(class_name=scene_class,parent_index=parent,depth=depth,actor_count=count))
        if count:
            entries=struct.unpack('<'+'Q'*count,raw(data,count*8))
            for actor in entries:
                require(_pointer(actor) and actor not in visited_actors,'Invalid or duplicate Scene Actor reference')
                visited_actors.add(actor);name=identify(actor,own['actor_classes']);classes[name]+=1
                if actor_copy is not None:actor_copy(actor,name,raw,require)
        # The complete native recursion consumes these pointer/count words.
        # No unproved child capacity word or native callback is used.
        children,child_count=struct.unpack('<QQ',raw(current+own['children_offset'],16))
        require(child_count<=MAX_SCENES-len(visited_scenes)-len(queue),'Scene inventory child count exceeds bound')
        require((not child_count or _pointer(children)) and (children==0 or _pointer(children)),'Invalid child Scene storage')
        if child_count:
            values=struct.unpack('<'+'Q'*child_count,raw(children,child_count*8))
            for child in values:
                require(_pointer(child),'Invalid child Scene reference')
                queue.append((child,depth+1,len(visited_scenes)))
    reread()
    if include_tree:
        return dict(actor_count=len(visited_actors),scene_count=len(nodes),nodes=nodes,atomic=False)
    return dict(actor_count=len(visited_actors),scene_count=len(visited_scenes),
        classes=[dict(class_name=name,count=count) for name,count in sorted(classes.items())],atomic=False)


def capture(pid,profile):
    _profile(profile)
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as process:return capture_from(process,profile)
