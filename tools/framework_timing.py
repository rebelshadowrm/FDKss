"""Independent pinned Framework steps; no clock accuracy inference."""
import copy
import hashlib
import math
import struct
import threading
import time
from application_state import ObservationTransition

PROFILE = dict(id='daybreak2', executable='kuro2.exe',
               sha256='2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27')
ROOT, TABLE = 0xa7ebf0, 0x93e978
PINS = [(0x57b1d0,2919,'a2365339692a61fd0e4111682471cf85ed8ecb32266e138b09c6ab25947a0bcb'),
        (0x66c3b0,6457,'b24f941435260239322765bdf338769e02fa01eb8bf7704733ba1c5b337bf5b9')]
PROFILES = {'daybreak2':PROFILE,
            'daybreak1':dict(id='daybreak1',executable='kuro.exe',
                sha256='089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a',
                root=0x90edf0,table=0x7dd8a8,one=0x7ea4b4,
                pins=[(0x3f3df0,2847,'484df163544be134c4b7c0d44224ea247af2e9ae64a5071d27356c70882c8650'),
                      (0x4cddb0,6247,'8b1f6528e035f922f2c17f9d38a695e2a6af928d3f93a77d423c82bfe08ba280')]),
            'horizon':dict(id='horizon',executable='kai.exe',
                sha256='d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b',
                root=0xd61418,table=0xb67c50,one=0xb18a30,half=0xb19720,
                fields=(0x104,0x3c,0xc4,30),
                pins=[(0x670b20,415,'b3b168c6b9bc87a1b54a451948115b300a57f90c5f35d250de3ed3657b703e78'),
                      (0x671cf0,176,'7d4e9bc84767f9b4c6a6b6c7efad6312ab14eaf0060fac69da3c538379b917ec'),
                      (0x671ab0,573,'d19ae1e486b0dbe023aa739a71f10e271cc463954ef35af5dccd2b7adb7fca68'),
                      (0xacfdb0,7013,'4e51a2d77cec4e812b1de43ab5ba9ba6c3b9b45ed0fabd87cd10c349cf750dfe')]),
    'kyoto':dict(id='kyoto',executable='kyoto_xanadu.exe',
    sha256='3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610',
    root=0xb6dd80,table=0xa3bd38,one=0xa4e18c,double_one=0xa4e318,
    fields=(None,0x34,0x84,16),ring=0x40,owned_frame=0x4f7f10,
    pins=[(0x4e9a00,3508,'1b7ae238d3b2997363b4116d27a54109aa2487d1867335112389a6dd161c37e1'),
          (0x4f7f10,1075,'a46da0cb4a54cf7f2a73ef6d64e55262d9e27e3274b2ad8233f45d3d03db1dee'),
          (0x6e6dd0,2411,'59b6f32750a741b5811316d11deafc26f8ba5b0083564adcf0b014c3cae4125c')])}
# These layouts are selected only by callers of the external memory reader.
EXTERNAL_SKY_PROFILES = {
    'sky1': dict(id='sky1', executable='sora_1st.exe',
                 sha256='4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf',
                 root=0x8ff030, table=0x802d80, one=0x814bb0, double_one=0x814d90,
                 fields=(None, 0x34, 0x4c, 2), ring=0x40,
                 pins=[(0x480f30, 4257, '46a26947d3591c0100fa4e23352444225c918bbc4a90f89b7fa6757ed9435fe9'),
                       (0x698870, 2395, 'fc5391e0078e4388fbe1b36a43628fa569f53c619c0e8e9be7c066e259534005'),
                       (0x490230, 1079, 'f03cfbb197cbf8db44399c3e752a4ba08d6f4612a3e6bc24bf70760590834bbe'),
                       (0x480c10, 208, 'db63c0662e1bd9930cc1fc0f11a5fc1dd4bbe1df22eb1500f3da72c5c0ce1099')]),
    'sky2': dict(id='sky2', executable='sora_2nd.exe',
                 sha256='d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf',
                 root=0xc60ec0, table=0xb1ad08, one=0xb2db44, double_one=0xb2dd40,
                 fields=(None, 0x34, 0x84, 15), ring=0x44, scale=0x40, has_capacity_word=True,
                 extra_float_words=((0xb2da84, .8), (0xb2d868, .2)),
                 pins=[(0x5ab8e0, 3611, 'c575934454eb5cf43739c3a88a1aea25639fc835125e9cac26a7bcd9ec7e26ab'),
                       (0x7c8130, 2205, 'a747c92e1e97673d00ee174575777cbba713dbadd58dbaa724ce54fb022b2f20'),
                       (0x5bc5f0, 1122, '49400f1289f3fc3244415aa492a9c04ad5ff2cbf8af6ad6e4235816a4d1f62e8'),
                       (0x5ab350, 208, 'e31cfafad94030864edc4bffaceec03a82f9bfb203fa4cd0724000f96f4dc40f')]),
}
FLOATS = ('clamped_step_seconds','scaled_step_seconds','smoothed_step_seconds','time_scale')
WORDS = ('history_next','history_count')
MAX_SAMPLES = 4096


def profile_check(profile, *, external=False):
    game=profile.get('id') if isinstance(profile,dict) else None
    own=PROFILES.get(game)
    if own is None and external:
        own = EXTERNAL_SKY_PROFILES.get(game)
    if own is None or any(profile.get(k)!=own[k] for k in ('id','executable','sha256')):
        raise ValueError('No Framework timing reader for this exact game/build')
    return own


def layout(profile, *, external=False):
    own=profile_check(profile, external=external)
    # Keep the earlier Daybreak II constants/entry point compatible.
    return (ROOT,TABLE,0x94de00,PINS) if own['id']=='daybreak2' else (own['root'],own['table'],own['one'],own['pins'])


def field_layout(profile, *, external=False):
    return profile_check(profile, external=external).get('fields',(0x34,0x38,0x88,16))


def validate(value,profile=None, *, external=False):
    if not isinstance(value,dict) or set(value)!=set(FLOATS+WORDS+('atomic',)) or value['atomic'] is not False:
        raise ValueError('Invalid copied Framework timing shape')
    for key in FLOATS:
        n=value[key]
        try:valid=type(n) is float and math.isfinite(n) and struct.unpack('<f',struct.pack('<f',n))[0]==n
        except (OverflowError,struct.error):valid=False
        if not valid:raise ValueError('Framework timing requires finite exact float32 words')
    capacity=16 if profile is None else field_layout(profile, external=external)[3]
    for key,maximum in [('history_next',capacity-1),('history_count',capacity)]:
        if type(value[key]) is not int or not 0<=value[key]<=maximum:
            raise ValueError('Framework timing history word exceeds bounds')
    if profile is not None and 'ring' in profile_check(profile, external=external):
        count,next_slot=value['history_count'],value['history_next']
        if not count or (count<capacity and next_slot!=count):
            raise ValueError('Framework timing history does not identify a populated slot')
    return copy.deepcopy(value)


def bits(value,profile=None, *, external=False):
    value=validate(value,profile, external=external)
    return struct.pack('<4f2I',*[value[k] for k in FLOATS+WORDS])


def reconstruct_frame(process,entry,body):
    """Restore the pinned linear prologue in a local copy for comparison."""
    if len(body)<5 or body[0]!=0xe9:
        raise ValueError('No active Kyoto Framework frame detour')
    continuation=entry+5
    relay=continuation+struct.unpack_from('<i',body,1)[0]
    trampoline=relay-19
    if not 0x10000<=trampoline<=0x7fffffffffff-33:
        raise ValueError('Invalid Kyoto Framework trampoline address')
    copied=process.read(trampoline,33)
    absolute_jump=b'\xff\x25\0\0\0\0'
    if copied[5:11]!=absolute_jump or struct.unpack_from('<Q',copied,11)[0]!=continuation or copied[19:25]!=absolute_jump:
        raise ValueError('Kyoto Framework trampoline or continuation differs')
    destination=struct.unpack_from('<Q',copied,25)[0]
    modules=[m for m in process.modules if m['name'].lower()=='fdkss.dll']
    if (len(modules)!=1 or not modules[0]['base']<=destination<modules[0]['base']+modules[0]['size'] or
            not process.in_executable_image(destination,modules[0]['base'])):
        raise ValueError('Kyoto Framework relay did not target the loaded FDKss code image')
    return copied[:5]+body[5:], (relay,copied)


def verify_originals(process,profile,attached=False, *, external=False):
    own=profile_check(profile, external=external)
    _,_,one,pins=layout(profile, external=external)
    bridge=None
    for rva,size,digest in pins:
        entry=process.base+rva
        body=process.read(entry,size)
        if attached and rva==own.get('owned_frame'):
            body,bridge=reconstruct_frame(process,entry,body)
        if hashlib.sha256(body).hexdigest()!=digest:
            raise ValueError('Framework timing original constructor/producer differs')
    if process.read(process.base+one,4)!=struct.pack('<f',1.):
        raise ValueError('Framework timing reciprocal constant differs')
    half=own.get('half')
    if half is not None and process.read(process.base+half,4)!=struct.pack('<f',.5):
        raise ValueError('Framework timing median constant differs')
    double_one=own.get('double_one')
    if double_one is not None and process.read(process.base+double_one,8)!=struct.pack('<d',1.):
        raise ValueError('Framework timing double reciprocal constant differs')
    for rva, expected in own.get('extra_float_words', ()):
        if process.read(process.base + rva, 4) != struct.pack('<f', expected):
            raise ValueError('Framework timing smoothing constant differs')
    return bridge


def read(process,profile, *, external=False):
    own = profile_check(profile, external=external)
    root_rva,table_rva,_,_=layout(profile, external=external);base=process.base;root=process.pointer(base+root_rva)
    clamped,scaled,history,capacity=field_layout(profile, external=external)
    ring=own.get('ring')
    scale = own.get('scale', scaled + 8)
    history_bytes = 12 if own.get('has_capacity_word') else 8
    extent=max((ring+4*capacity) if ring is not None else clamped+4, scaled+8, scale+4, history+history_bytes)
    if type(root) is not int or not 0x10000<=root<=0x7fffffffffff-extent or root%8 or process.pointer(root)!=base+table_rva:
        raise ValueError('Framework timing root/table differs')
    def history_words():
        data = process.read(root + history, history_bytes)
        if history_bytes == 12 and struct.unpack_from('<I', data, 8)[0] != capacity:
            raise ValueError('Framework timing ring capacity differs')
        return data[:8]
    before=history_words()
    if ring is not None:
        next_slot,count=struct.unpack('<2I',before)
        if next_slot>=capacity or count>capacity:
            raise ValueError('Framework timing history word exceeds bounds')
        if not count or (count<capacity and next_slot!=count):
            raise ObservationTransition('Framework timing history does not identify a populated slot')
        clamped=ring+4*((next_slot-1)%capacity)
    def steps():
        if scale != scaled + 8:
            return process.read(root+clamped,4) + process.read(root+scaled,8) + process.read(root+scale,4)
        if clamped+4==scaled:return process.read(root+clamped,16)
        return process.read(root+clamped,4)+process.read(root+scaled,12)
    first=steps();second=steps()
    after=history_words()
    if before!=after or first!=second or process.pointer(base+root_rva)!=root or process.pointer(root)!=base+table_rva:
        raise ObservationTransition('Framework timing sources changed during copy')
    values=struct.unpack('<4f',first)+struct.unpack('<2I',after)
    return validate(dict(zip(FLOATS+WORDS,values),atomic=False),profile, external=external)


def capture(pid,profile):
    """Read stored words without an attachment, native query or owner claim."""
    profile_check(profile)
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as process:
        verify_originals(process,profile)
        value=read(process,profile)
        verify_originals(process,profile)
        return value


class SamplingGap(ObservationTransition):
    def __init__(self,api,observations,profile=None):
        super().__init__('Framework timing tuple not captured in bounded independent sampling')
        distinct={}
        for value in observations:
            key=bits(value,profile);distinct.pop(key,None);distinct[key]=value
        self.evidence=dict(format='fdkss.framework-timing-gap',version=1,api=api,
                           independent_samples=len(observations),last_distinct=list(distinct.values())[-8:])


def validate_gap(value,profile):
    if (not isinstance(value,dict) or set(value)!={'format','version','api','independent_samples','last_distinct'}
            or value['format']!='fdkss.framework-timing-gap' or type(value['version']) is not int or value['version']!=1):
        raise ValueError('Invalid Framework timing gap')
    count=value['independent_samples'];observed=value['last_distinct']
    if type(count) is not int or not 1<=count<=MAX_SAMPLES or not isinstance(observed,list) or not 1<=len(observed)<=min(count,8):
        raise ValueError('Invalid Framework timing gap bounds')
    expected=bits(value['api'],profile);last=[bits(row,profile) for row in observed]
    if expected in last or len(set(last))!=len(last):
        raise ValueError('Framework timing gap has a match or duplicate')


def bracket(pid,profile,query):
    own=profile_check(profile)
    attached='owned_frame' in own
    from game_live_backend import ProfileProcess
    started=threading.Event();stop=threading.Event();observations=[];errors=[]
    query_returned=False

    def collect(process):
        try:
            observations.append(read(process,profile))
        except ObservationTransition:
            return
        started.set()

    def sample():
        try:
            with ProfileProcess(pid,profile) as process:
                bridge=verify_originals(process,profile,attached);deadline=time.monotonic()+6
                while not stop.is_set() and time.monotonic()<deadline and len(observations)<MAX_SAMPLES:
                    collect(process)
                    time.sleep(.0005)
                # A publication can occur after the last polling read while
                # the pipe reply is in flight. Bracket its completion too.
                if stop.is_set() and query_returned and time.monotonic()<deadline and len(observations)<MAX_SAMPLES:
                    collect(process)
                if verify_originals(process,profile,attached)!=bridge:
                    raise ValueError('Kyoto Framework bridge changed across sampling')
        except BaseException as error:errors.append(error);started.set()
    worker=threading.Thread(target=sample);worker.start()
    try:
        if not started.wait(2):raise TimeoutError('Independent Framework timing reader not ready')
        if errors:raise errors[0]
        api=validate(query(),profile)
        query_returned=True
        stop.set();worker.join(3)
        if worker.is_alive():raise RuntimeError('Framework timing reader did not join')
        if errors:raise errors[0]
        expected=bits(api,profile)
        matches=[i for i,v in enumerate(observations) if bits(v,profile)==expected]
        if not matches:raise SamplingGap(api,observations,profile)
        index=matches[0]
        return dict(api=api,matching_native=observations[index],independent_samples=len(observations),matching_index=index,atomic=False)
    finally:
        stop.set();worker.join(3)
        if worker.is_alive():raise RuntimeError('Framework timing reader remains active')


def validate_packet(value,profile=None):
    if not isinstance(value,dict) or set(value)!={'api','matching_native','independent_samples','matching_index','atomic'}:
        raise ValueError('Invalid Framework timing packet')
    api=validate(value['api'],profile);count=value['independent_samples'];index=value['matching_index']
    if (value['atomic'] is not False or type(count) is not int or not 1<=count<=MAX_SAMPLES or
            type(index) is not int or not 0<=index<count or bits(api,profile)!=bits(value['matching_native'],profile)):
        raise ValueError('Invalid independent Framework timing comparison')
    return api
