"""Independent copies of pinned current Scene identifiers.

Kyoto stores a full path; Horizon stores a normalized name. This reads the
current root's descriptor, never the historical loader-completion cache. No
native method is invoked and no receiver/reference survives a capture. Rereads
detect observed changes, not atomicity, lifetime or same-address reuse.
"""
import struct

from application_state import ObservationTransition


PROFILES = {
    'ysx':dict(executable='ysx.exe',
        sha256='224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246',
        root=0xc0fdb8,manager_table=0xa5a590,scene_offset=0x480,scene_table=0xa65be8,
        data_offset=0x718,length_offset=0x724,representation='indirect_small',
        manager_class='.?AVCApp@ysX@@',scene_class='.?AVCYsXScene@ysX@@',kind='path',maximum=255),
    'ysxpn':dict(executable='ysx_pn.exe',
        sha256='34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e',
        root=0xd2a280,manager_table=0xb3ebf0,scene_offset=0x480,scene_table=0xb4bcb8,
        data_offset=0x710,length_offset=0x71c,representation='indirect_small',
        manager_class='.?AVCApp@ysX@@',scene_class='.?AVCYsXScene@ysX@@',kind='path',maximum=255),
    'daybreak1': dict(executable='kuro.exe',
        sha256='089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a',
        root=0x90d4b8,manager_table=0x7cca48,scene_offset=0xe8,
        scene_table=0x7cec50,data_offset=8,length_offset=0x28,
        manager_class='.?AVManager@fieldmap@ed9@@',scene_class='.?AVScene@fieldmap@ed9@@',
        kind='name',maximum=31),
    'daybreak2': dict(executable='kuro2.exe',
        sha256='2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27',
        root=0xa7e3f0,manager_table=0x9246f8,scene_offset=0x128,
        scene_table=0x926ea0,data_offset=8,length_offset=0x28,
        manager_class='.?AVManager@fieldmap@ed9@@',scene_class='.?AVScene@fieldmap@ed9@@',
        kind='name',maximum=31),
    'kyoto': dict(executable='kyoto_xanadu.exe',
        sha256='3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610',
        root=0xb6dcb8, manager_table=0xa1bdf0, scene_offset=0x198,
        scene_table=0xa1da58, data_offset=0x54, length_offset=0x154,
        manager_class='.?AVManager@fieldmap@tx2@@', scene_class='.?AVScene@fieldmap@tx2@@',
        kind='path', maximum=255),
    'horizon': dict(executable='kai.exe',
        sha256='d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b',
        root=0xd600b8, manager_table=0xb3aac8, scene_offset=0x148,
        scene_table=0xb3e3b8, data_offset=8, length_offset=0x28,
        manager_class='.?AVManager@fieldmap@ed9@@', scene_class='.?AVScene@fieldmap@ed9@@',
        kind='name', maximum=31),
}
KEYS = {'kind','value','atomic'}
MAX_ADDRESS = (1 << 64)-1


def _profile(profile):
    if not isinstance(profile,dict) or not isinstance(profile.get('id'),str):
        raise ValueError('Exact current-scene profile required')
    own=PROFILES.get(profile['id'])
    if own is None or any(profile.get(k)!=own[k] for k in ('executable','sha256')):
        raise ValueError('No current-scene reader for this game/build')
    if not own['manager_class'] or not own['scene_class']:
        raise ValueError('Current-scene RTTI identity is not verified')
    return own


def _address(value):
    return type(value) is int and 0<value<=MAX_ADDRESS and value%8==0


def validate(value,profile):
    """Validate the exact public copy shape, including both representation bounds."""
    own=_profile(profile)
    if value is None:return None
    if (not isinstance(value,dict) or set(value)!=KEYS or value['kind']!=own['kind'] or
            value['atomic'] is not False or not isinstance(value['value'],str) or
            not 0<len(value['value'])<=own['maximum'] or
            any(not 32<=ord(c)<=126 for c in value['value'])):
        raise ValueError('Invalid current-scene copy or game-specific representation')
    return dict(value)


def observer_matches(observer, snapshot, profile, *, legacy=False):
    """Check a delivered copy. Waiting, an interruption and observed absence are distinct."""
    fields = {'observations', 'snapshot'}
    if not legacy:
        fields.update(('interrupted', 'interruptions'))
    if not isinstance(observer, dict) or set(observer) != fields:
        raise ValueError('Invalid current-scene observer fields')
    count = observer['observations']
    if type(count) is not int or count < 0:
        raise ValueError('Invalid current-scene observation count')
    current = validate(observer['snapshot'], profile)
    interrupted = False
    if not legacy:
        interrupted, gaps = observer['interrupted'], observer['interruptions']
        # Each completed gap delivered a new baseline. One gap can still be open.
        if (type(interrupted) is not bool or type(gaps) is not int or
                gaps < int(interrupted) or gaps > count + int(interrupted)):
            raise ValueError('Invalid current-scene interruption counters')
    if interrupted or not count:
        if current is not None:
            raise ValueError('Undelivered current-scene observer copy')
        return False
    return current == snapshot


def compare(before,api,after,profile):
    """Compare both validated native copies and one API result.

    Stable absence agrees only with API absence. Valid source changes raise
    ObservationTransition; stable API disagreement raises AssertionError.
    Invalid independent schemas raise ValueError, even when the other side changed.
    """
    before=validate(before,profile);after=validate(after,profile)
    if before!=after:raise ObservationTransition('Current scene changed around API observation')
    try:api=validate(api,profile)
    except ValueError as error:raise AssertionError(str(error)) from error
    if api!=before:raise AssertionError('Current-scene API differs from independent copy')
    return api


def expected_from_path(path,profile):
    """Map a known loader path to this exact build's stored representation."""
    own=_profile(profile)
    if own['kind']=='path':value=path
    else:
        from scene_loads import horizon_name,daybreak_name
        value=horizon_name(path) if profile['id']=='horizon' else daybreak_name(path)
    return validate(dict(kind=own['kind'],value=value,atomic=False),profile)


def capture_from(process,profile):
    """Read a bound process; return None only for stable roots/empty descriptor.

    Every consumed pointer, vtable, class name, length and string is reread,
    including absence/refusal paths. Stable malformed data raises ValueError;
    read failures propagate unless a reread establishes a source transition.
    """
    own=_profile(profile);base=process.base
    if not _address(base):raise ValueError('Invalid current-scene image base')
    observed=[]

    def fetch(kind,address,size):
        if kind=='pointer':return process.pointer(address)
        if kind=='class':return process.class_name(address)
        return process.read(address,size)

    def reread():
        # Check outer roots first so a replaced/removed owner is recognized before
        # reading its formerly reachable leaf. This still cannot detect ABA.
        for kind,address,size,old in observed:
            current=fetch(kind,address,size)
            if type(current) is not type(old) or current!=old:
                raise ObservationTransition('Current-scene source changed during copied observation')

    def require(condition,message):
        if not condition:
            reread()
            raise ValueError(message)

    def observe(kind,address,size):
        try:value=fetch(kind,address,size)
        except OSError:
            reread()
            raise
        observed.append((kind,address,size,value))
        return value

    def pointer(address):
        require(_address(address) and address<=MAX_ADDRESS-7,'Invalid current-scene pointer location')
        value=observe('pointer',address,8)
        require(type(value) is int and (value==0 or _address(value)),'Invalid current-scene native pointer')
        return value

    def read(address,size):
        require(type(address) is int and 0<address<=MAX_ADDRESS-size+1,'Invalid current-scene read extent')
        value=observe('raw',address,size)
        require(isinstance(value,bytes) and len(value)==size,'Incomplete current-scene descriptor copy')
        return value

    def identify(address,table,name):
        actual=pointer(address)
        require(actual==base+table,'Current-scene vtable identity differs')
        actual_class=observe('class',address,0)
        require(actual_class==name,'Current-scene RTTI identity differs')

    def unavailable():
        reread()
        return None

    manager=pointer(base+own['root'])
    if not manager:return unavailable()
    identify(manager,own['manager_table'],own['manager_class'])
    scene=pointer(manager+own['scene_offset'])
    if not scene:return unavailable()
    identify(scene,own['scene_table'],own['scene_class'])
    if own.get('representation')=='indirect_small':
        record=scene+own['data_offset'];descriptor=read(record,20)
        buffer=struct.unpack_from('<Q',descriptor)[0]
        length,allocation=struct.unpack_from('<II',descriptor,12)
        require(length<=own['maximum'] and allocation>=length+1,'Current-scene string length/capacity differs')
        require((buffer==record+8 if allocation<=4 else buffer!=record+8) and
                0x10000<=buffer<=0x7fffffffffff-length,'Current-scene string pointer/inline representation differs')
        raw=read(buffer,length+1)
    else:
        length=struct.unpack('<I',read(scene+own['length_offset'],4))[0]
        require(length<=own['maximum'],'Current-scene stored length exceeds representation')
        raw=read(scene+own['data_offset'],length+1)
    reread()
    if raw[-1]!=0 or any(not 32<=c<=126 for c in raw[:-1]):
        raise ValueError('Current-scene stored identifier/NUL differs from representation')
    if not length:return None
    return dict(kind=own['kind'],value=raw[:-1].decode('ascii'),atomic=False)


def capture(pid,profile):
    _profile(profile)  # Unknown games/builds refuse before opening a process.
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as process:return capture_from(process,profile)
