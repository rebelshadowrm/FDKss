"""Independent bounded health reads for the protected Nordics field checks."""
from dataclasses import dataclass
import hashlib
import math
import struct

from actor_fields import stored_string
from application_state import ObservationTransition
from scene_actor_details import profiles
from scene_inventory import PROFILES as TREES, capture_from as inventory_from


PLAYER = '.?AVCPlayerActor@ysX@@'
STATUS = '.?AVCStatus@ysX@@'
MANAGER = '.?AVCConstantValueMgr@ysX@@'
CONSTANT = '.?AVCConstantValueF@CConstantValueMgr@ysX@@'
FLAG = '.?AV?$CFlagObject@$0A@@ysX@@'
MAX_ADDRESS = 0x7fffffffffff
MAX_CHAIN = 64


@dataclass(frozen=True)
class Profile:
    sha256: str
    game_root: int
    selected: int
    player_table: int
    control_flag: int
    status_link: int
    status_owner: int
    status_table: int
    party_rows: int
    actor_getters: tuple
    mode_byte: int
    flag_context: int
    flag_table: int
    flag_getter: int
    records: int
    config_root: int
    config_alias: int
    config_table: int
    float_table: int
    float_getter: int
    capped: bool
    bodies: tuple


BUILDS = {
    'ysx': Profile(
        sha256='224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246',
        game_root=0xc0fc28,selected=0x20360,player_table=0xa52fc0,control_flag=0xb70,
        status_link=0x1428,status_owner=0x1430,status_table=0xa5b868,party_rows=0x25a38,
        actor_getters=((143,0x12f9f0),(215,0x1f8e20)),mode_byte=0x1b6df,records=0x272a8,
        flag_context=0x243b8,flag_table=0xa63b00,flag_getter=0x210b80,
        config_root=0xc0fda8,config_alias=0xd0bb50,config_table=0xa5a1d0,
        float_table=0xa6f3b8,float_getter=0x465a90,capped=False,
        bodies=((0x1c8c20,17308,'99b3875d22f12ffa749846e2d75713f6a90d8380663cc07911024e578772c5ff'),
         (0x292fe0,10724,'fa5a76d8f27b211b1ac9ff9566f11b1d90d950f27a20648b18288a1d2e2ab555'),
         (0x12f9f0,8,'04d61392366a8068c349b541ab96ca0e78685a9da55d7ebe8747fbc1c0ccaacf'),
         (0x208290,3371,'1883fcaa5658ba3f3f5d085caa3ac50f15939b7dab8040e7dfafdccf40ffba8f'),
         (0x300220,589,'2f364c54b8d669a3b43cc040436143b48a1e885b34300bf121c71fe0c9893034'),
         (0x1f8e20,8,'7ccb28d14d34dd98bcdac76a2ecc990b0cd8ffb18b5b281b8add37e501805944'),
         (0x31a910,224,'38b843b814ba980e595c147466b3712af6c90a63e426764dd630ff83cb4984dd'),
         (0x31adb0,289,'9f583f395a19371e9fe37b960341e44976ea3f9dd31b7328f3ac890568e258be'),
         (0x317fd0,141,'92243d3154e9bbb59349ba6ff193646d765832d8fec8f5f83deb7baf392d94ca'),
         (0x210b80,100,'1347e5ad94c31ccc520a203f6e06420e7aa622bfb5a2250b42130533e6e6a56a'),
         (0x464620,173,'7568b14769bc8306059ad1a4d1edb18ee73e82616c0b468a7e7906c2b3d01786'),
         (0x465a90,6,'090853f75ad08b81a346b6fce3ce2bb05be8a21603f21bf1bee92f1c46f25293'))),
    'ysxpn': Profile(
        sha256='34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e',
        game_root=0xd2a0e8,selected=0x20140,player_table=0xb36950,control_flag=0xc50,
        status_link=0x15f0,status_owner=0x15f8,status_table=0xb3fec8,party_rows=0x25bd8,
        actor_getters=((151,0x174c30),(227,0x243200)),mode_byte=0x1ba67,records=0x274f8,
        flag_context=0x24558,flag_table=0xb49748,flag_getter=0x25bc20,
        config_root=0xd2a270,config_alias=0xe26890,config_table=0xb3e800,
        float_table=0xb55ef8,float_getter=0x4dbe90,capped=True,
        bodies=((0x21f980,17594,'90cfbd500f21c4138cb9baebc5d684da5fddf8326e95d1a92e2a9bf4a96fe54f'),
         (0x2ee7a0,10630,'cf26ebc93ad0b43fffed4ec2a14abd1bd356a1abd1ec77185b137288556ced13'),
         (0x174c30,8,'502a2588efe76627f8eaef1ff361cbc48be14638e6c517269567a98cfb0e694c'),
         (0x2538b0,3102,'6249fce8053ee020960b5788d7bdfde275bcd8d8407e1158f0326fb9f031af17'),
         (0x367b50,588,'e76e399c21f4623dee83c5ad8888d86b7c3bb7ef66023c6ea5d13cfd22e8b596'),
         (0x243200,8,'717e01c11942e46acf2c5b7766ca60084c4ddd23e1204d2d4bd21c55832e2287'),
         (0x381860,235,'fe191a8eeb569f9599c3702e759936509ef139eb2864fa2505a0ee913811c688'),
         (0x381da0,355,'8c6f40570504af99222f040c15edda663064cd500ac6f0694316d71dced4000e'),
         (0x37ef60,148,'a3bf79da02e15e4b186e9254bed9a7b5e86cfbed23b6aa83dc5b1aa40772811c'),
         (0x25bc20,100,'955a5c079cb8ec329797d6f4fc54d77045c43abc4eb4e4af88823767f24d2b4d'),
         (0x4daa20,160,'1ac91efc2c2cad6ba095dc6391d61e606a5e5034186ec1245a3c6358583ed516'),
         (0x4dbe90,6,'090853f75ad08b81a346b6fce3ce2bb05be8a21603f21bf1bee92f1c46f25293'))),
}


def select(profile):
    game = profile.get('id') if isinstance(profile,dict) else None
    own = BUILDS.get(game)
    if own is None or profile.get('sha256')!=own.sha256 or profile.get('executable')!=TREES[game]['executable']:
        raise ValueError('No independent controlled-health profile for this exact build')
    return own


def verify_bodies(process,profile):
    result = {}
    for rva,length,expected in select(profile).bodies:
        checksum = hashlib.sha256(process.read(process.base+rva,length)).hexdigest()
        if checksum!=expected:
            raise ValueError(f'Controlled-health original function differs at {rva:#x}')
        result[hex(rva)] = checksum
    return result


def body_pins(profile):
    return {hex(rva):sha for rva,_,sha in select(profile).bodies}


def pointer(value):
    return type(value) is int and 0x10000<=value<=MAX_ADDRESS and value%8==0


class Reader:
    def __init__(self,process):
        self.process = process
        self.observed = []
        self.types = []

    def unchanged(self):
        for address,raw in self.observed:
            if self.process.read(address,len(raw))!=raw:
                raise ObservationTransition('Controlled-health source changed during copy')
        for address,kind in self.types:
            if self.process.class_name(address)!=kind:
                raise ObservationTransition('Controlled-health type changed during copy')

    def require(self,condition,message):
        if not condition:
            self.unchanged()
            raise ValueError(message)

    def raw(self,address,size):
        self.require(1<=size<=64 and 0x10000<=address<=MAX_ADDRESS-size+1,'Invalid controlled-health copy extent')
        raw = self.process.read(address,size)
        self.require(type(raw) is bytes and len(raw)==size,'Incomplete controlled-health read')
        self.observed.append((address,raw))
        return raw

    def value(self,address,kind):
        decoder = struct.Struct('<'+kind)
        return decoder.unpack(self.raw(address,decoder.size))[0]

    def object(self,address,table,kind):
        self.require(pointer(address) and self.value(address,'Q')==table,'Controlled-health object table differs')
        self.require(self.process.class_name(address)==kind,'Controlled-health original type differs')
        self.types.append((address,kind))


def alternate_mode(read,base,game,own):
    if read.value(game+own.mode_byte,'B')&1:
        return True
    context = game+own.flag_context
    table = base+own.flag_table
    read.object(context,table,FLAG)
    read.require(read.value(table+8,'Q')==base+own.flag_getter,'Unexpected health mode flag slot')
    head = read.value(context+8,'Q')
    read.require(pointer(head) and read.value(head+0x19,'B')==1,'Invalid health mode flag tree head')
    node = read.value(head+8,'Q')
    selected = head
    visited = set()
    while node!=head:
        read.require(pointer(node) and node not in visited and len(visited)<MAX_CHAIN and read.value(node+0x19,'B')==0,
                     'Invalid health mode flag tree path')
        visited.add(node)
        lower = read.value(node+0x1c,'I')<4
        if not lower:
            selected = node
        node = read.value(node+(0x10 if lower else 0),'Q')
    return selected!=head and read.value(selected+0x1c,'I')==4 and bool(read.value(selected+0x20,'B')&0x40)


def config_float(read,base,manager,key,own):
    header = read.value(manager+0x58,'Q')
    buckets = read.value(manager+0x68,'Q')
    mask = read.value(manager+0x80,'Q')
    read.require(pointer(header) and pointer(buckets) and mask<=0xfffff and not (mask&(mask+1)),
                 'Invalid health constants dictionary')
    digest = 0xcbf29ce484222325
    for byte in key.to_bytes(4,'little'):
        digest = ((digest^byte)*0x100000001b3)&0xffffffffffffffff
    stop,node = struct.unpack('<QQ',read.raw(buckets+(digest&mask)*16,16))
    read.require(pointer(stop) and pointer(node),'Invalid health constant bucket words')
    visited = set()
    while node!=header:
        read.require(pointer(node) and node not in visited and len(visited)<MAX_CHAIN,'Invalid health constant bucket path')
        visited.add(node)
        if read.value(node+0x10,'I')==key:
            value = read.value(node+0x18,'Q')
            table = base+own.float_table
            read.object(value,table,CONSTANT)
            read.require(read.value(table+8,'Q')==base+own.float_getter,'Unexpected health constant getter slot')
            result = read.value(value+8,'f')
            read.require(math.isfinite(result),'Nonfinite health constant')
            return result
        if node==stop:
            return 0.0
        node = read.value(node+8,'Q')
        read.require(node!=header,'Invalid end of health constant bucket')
    read.require(stop==header,'Invalid empty health constant bucket')
    return 0.0


def f32(value):
    try:
        return struct.unpack('<f',struct.pack('<f',value))[0]
    except OverflowError as error:
        raise ValueError('Health calculation is outside the float32 comparison range') from error


def calculate(stored,party_base,status_bonus,party_bonus,extra_bonus,record,scale,caps=None):
    # Keep each addition and multiplication at the original float32 boundary.
    maximum = f32(f32(stored+0.0)+f32(party_base+0.0))
    contribution = f32(party_bonus+0.0)
    if record is not None:
        contribution = f32(contribution+f32(record))
    contribution = f32(contribution+extra_bonus)
    bonus = f32(f32(status_bonus+0.0)+contribution) if caps else f32(contribution+f32(status_bonus+0.0))
    if caps and bonus>=caps[0]:
        bonus = caps[0]
    if bonus>0:
        maximum = f32(maximum+f32(bonus*scale))
    if caps and maximum>=caps[1]:
        maximum = caps[1]
    return maximum


def read_maximum(read,base,game,status,party,character,own):
    read.require(not own.capped or read.value(status+0xc,'I')==1,'Unverified Proud Nordics status kind')
    slots = struct.unpack('<QQQQ',read.raw(game+own.records,32))
    occupied = [address for address in slots if address]
    read.require(all(pointer(address) for address in occupied) and len(set(occupied))==len(occupied),
                 'Invalid health bonus record references')
    record = slots[character-1+2*alternate_mode(read,base,game,own)]
    extra = read.value(record+0x6c,'i') if record else None
    manager = read.value(base+own.config_root,'Q')
    read.require(read.value(base+own.config_alias,'Q')==manager,'Health constant manager aliases differ')
    read.object(manager,base+own.config_table,MANAGER)
    scale = config_float(read,base,manager,0xfdcfd0e2,own)
    caps = tuple(config_float(read,base,manager,key,own) for key in (0x9f8d381e,0xa5953853)) if own.capped else None
    values = [read.value(at,'f') for at in (status+0x18,party+0xc4,status+0x34,party+0xbc,party+0x16c)]
    read.require(all(math.isfinite(value) for value in values),'Nonfinite health calculation input')
    return struct.pack('<f',calculate(*values,extra,scale,caps))


def capture_from(process,profile,*,include_party=False):
    own = select(profile)
    tree = TREES[profile['id']]
    meta,_ = profiles(profile)
    name_slot = meta['strings'][0]
    base = process.base
    read = Reader(process)
    app = read.value(base+tree['root'],'Q')
    game = read.value(base+own.game_root,'Q')
    read.require(app==base+tree['storage'] and read.value(app,'Q')==base+tree['application_table'] and
                 pointer(game) and read.value(app+0x488,'Q')==game,'Unexpected controlled-health Application or Game root')
    selected = read.value(game+own.selected,'Q')
    read.require(pointer(selected),'Missing selected PartyActor in the protected field')
    for slot,entry in own.actor_getters:
        read.require(read.value(base+own.player_table+slot*8,'Q')==base+entry,'Unexpected PartyActor getter slot')
    names = []

    def visit(actor,kind,raw,require):
        if kind!=PLAYER:
            require(actor!=selected,'Selected PartyActor class differs')
            return
        require(struct.unpack('<Q',raw(actor,8))[0]==base+own.player_table,'Selected PartyActor table differs')
        require(raw(actor+own.control_flag,1)[0]==int(actor==selected),'Conflicting PartyActor control flag')
        if actor==selected:
            names.append(stored_string(actor+name_slot['offset'],name_slot['has_hash'],raw,require))

    available = inventory_from(process,profile,actor_copy=visit)
    read.require(available is not None and len(names)==1,'Selected PartyActor is outside the copied Scene')
    status = read.value(selected+own.status_link,'Q')
    read.require(pointer(status) and read.value(selected+own.status_owner,'B')==0,'Expected borrowed party status')
    rows = []
    for index in range(3):
        addr = game+own.party_rows+index*0x178
        id_,actor,linked = struct.unpack('<I4xQQ',read.raw(addr,24))
        rows.append((addr,id_,actor,linked))
    matches = [row for row in rows if row[2]==selected or row[3]==status]
    read.require(len(matches)==1 and matches[0][2:]==(selected,status),'Party status alias differs')
    party,character,_,_ = matches[0]
    read.require(character in (1,2) and sum(id_==character for _,id_,_,_ in rows)==1,'Conflicting party status ID')
    read.object(status,base+own.status_table,STATUS)
    read.require(read.value(status+8,'I')==character,'Party and status IDs disagree')
    current = read.raw(status+0x14,4)
    maximum = read_maximum(read,base,game,status,party,character,own)
    for raw in (current,maximum):
        value, = struct.unpack('<f',raw)
        read.require(math.isfinite(value) and value>=0,'Invalid original health value')
    read.unchanged()
    result = dict(stored_name=names[0]['hex'],name_hash=names[0]['hash'],scene_count=available['scene_count'],
                  current_hp=current.hex(),maximum_hp=maximum.hex())
    if include_party:
        result.update(character_id=character,party_row=rows.index(matches[0]))
    return result
