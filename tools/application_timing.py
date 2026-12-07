"""Independent pinned Nordics timing words; no engine objects retained."""
import hashlib
import math
import struct
import threading
import time
from application_state import PROFILES as APPLICATION_PROFILES, ObservationTransition

PROFILES={
    'ysx':dict(executable='ysx.exe',sha256=APPLICATION_PROFILES['ysx.exe'][0],counter=0x30d8,rates=0x30e0),
    'ysxpn':dict(executable='ysx_pn.exe',sha256=APPLICATION_PROFILES['ysx_pn.exe'][0],counter=0x3798,rates=0x37a0),
}
EXTERNAL_ORIGINALS = {
    'ysx': (
        ((0x1c8280,1612,'d736d2f88b278d53745d3bb2903f00814637c4cc2c67b33a99dec9d2b919aa06'),
         (0x1ce0e0,720,'2d0f0f81b3baa7860e8316af488c83b39a476a024b3c8dab1c575eff5246a721')),
        ((0xa945ec,0x38d1b717),(0xa94878,0x3f800000))),
    'ysxpn': (
        ((0x21eff0,1651,'269322d4b0a981e52b18f1c45cc254a67ac0471427f7a4f0abe6caad356183d7'),
         (0x224b30,740,'f652323efda2141be2a038a65342c5d031e96b7f7dfa6fdd010127b769b3c8d2')),
        ((0xb7e758,0x38d1b717),(0xb7ea94,0x3f800000))),
}
MAX_SAMPLES=4096


def counter_distance(actual, expected):
    delta = (actual-expected)&0xffffffff
    return min(delta,(-delta)&0xffffffff)


class TimingSamplingGap(ObservationTransition):
    """Bounded diagnostic copies for an unmatched non-atomic sampling window."""
    def __init__(self,api,observations):
        super().__init__('API timing tuple not captured in bounded independent sampling')
        unique = {_words(v):v for v in observations}
        nearest = sorted(unique.values(),key=lambda row:counter_distance(row['update_counter'],api['update_counter']))
        self.evidence=dict(format='fdkss.timing-sampling-gap',version=1,api=dict(api),
            independent_samples=len(observations),nearest_native=[dict(v) for v in nearest[:8]])


SamplingGap = TimingSamplingGap


def profile_check(profile):
    own=PROFILES.get(profile.get('id')) if isinstance(profile,dict) else None
    if own is None or any(profile.get(k)!=own[k] for k in ('executable','sha256')):
        raise ValueError('No accepted timing reader for this exact game/build')
    return own


def decode(counter,fps,delta):
    if (type(counter) is not int or not 0<=counter<=0xffffffff or
            type(fps) not in (int,float) or not 0<=fps<=10000 or not math.isfinite(fps) or
            type(delta) not in (int,float) or not 0<=delta<=60 or not math.isfinite(delta)):
        raise ValueError('Invalid bounded native application timing')
    return dict(update_counter=counter,delta_seconds=delta,reported_fps=fps)


def validate(value):
    if not isinstance(value,dict) or set(value)!={'update_counter','delta_seconds','reported_fps'}:
        raise ValueError('Invalid copied application-timing shape')
    return decode(value['update_counter'],value['reported_fps'],value['delta_seconds'])


def validate_external(value,profile):
    profile_check(profile)
    result = validate(value)
    for key in ('delta_seconds','reported_fps'):
        original = result[key]
        copied = struct.unpack('<f',struct.pack('<f',original))[0]
        if copied!=original:
            raise ValueError('External Application timing word is not exact float32')
        result[key] = copied
    return result


def _words(value):
    return struct.pack('<Iff',value['update_counter'],value['delta_seconds'],value['reported_fps'])


def bits(value,profile):
    return _words(validate_external(value,profile))


def validate_packet(value,profile=None):
    if not isinstance(value,dict) or set(value)!={'api','matching_native','independent_samples','matching_index','atomic'}:
        raise ValueError('Invalid independent timing comparison packet')
    api=validate(value['api']);native=validate(value['matching_native'])
    count=value['independent_samples'];index=value['matching_index']
    matches = api==native if profile is None else bits(api,profile)==bits(native,profile)
    if (type(count) is not int or not 1<=count<=MAX_SAMPLES or type(index) is not int or
            not 0<=index<count or value['atomic'] is not False or not matches):
        raise ValueError('Independent timing sample does not match API copy')
    return api


def validate_gap(value,profile):
    if (not isinstance(value,dict) or set(value)!={'format','version','api','independent_samples','nearest_native'} or
            value['format']!='fdkss.timing-sampling-gap' or type(value['version']) is not int or value['version']!=1):
        raise ValueError('Invalid Application timing sampling gap')
    count, nearest = value['independent_samples'],value['nearest_native']
    if (type(count) is not int or not 1<=count<=MAX_SAMPLES or not isinstance(nearest,list) or
            not 1<=len(nearest)<=min(8,count)):
        raise ValueError('Invalid Application timing sampling gap bounds')
    api = bits(value['api'],profile)
    words = [bits(row,profile) for row in nearest]
    order = [counter_distance(row['update_counter'],value['api']['update_counter']) for row in nearest]
    if api in words or len(words)!=len(set(words)) or order!=sorted(order):
        raise ValueError('Application timing sampling gap copies disagree')


def read(process,profile=None):
    # Keep the earlier original-Nordics-only read(process) entry point.
    if profile is None:profile=dict(id='ysx',**PROFILES['ysx'])
    own=profile_check(profile)
    _,root_rva,storage,table=APPLICATION_PROFILES[own['executable']];base=process.base
    root=process.pointer(base+root_rva)
    if root!=base+storage or process.pointer(root)!=base+table:raise ValueError('Application identity differs')
    counter=struct.unpack('<I',process.read(root+own['counter'],4))[0]
    fps,delta=struct.unpack('<ff',process.read(root+own['rates'],8))
    after=struct.unpack('<I',process.read(root+own['counter'],4))[0]
    if counter!=after:raise ObservationTransition('Application counter advanced during copy')
    if process.pointer(base+root_rva)!=root or process.pointer(root)!=base+table:
        raise ObservationTransition('Application root/table changed during copy')
    return decode(counter,fps,delta)


def verify_external_originals(process,profile):
    profile_check(profile)
    bodies,words = EXTERNAL_ORIGINALS[profile['id']]
    for rva,size,digest in bodies:
        start = process.base+rva
        if (not process.in_executable_image(start,process.base) or
                not process.in_executable_image(start+size-1,process.base) or
                hashlib.sha256(process.read(start,size)).hexdigest()!=digest):
            raise ValueError('External Application timing original constructor/publisher differs')
    for rva,bits in words:
        if struct.unpack('<I',process.read(process.base+rva,4))[0]!=bits:
            raise ValueError('External Application timing original constant differs')


def read_external(process,profile):
    own = profile_check(profile)
    _,rva,storage,table = APPLICATION_PROFILES[own['executable']]
    base = process.base
    root = process.pointer(base+rva)
    if root==0:
        raise ObservationTransition('External Application timing root is absent')
    if root!=base+storage or process.pointer(root)!=base+table or process.class_name(root)!='.?AVCApp@ysX@@':
        raise ValueError('External Application timing root or type differs')
    return validate_external(read(process,profile),profile)


def bracket(pid,profile,query):
    profile_check(profile)
    from game_live_backend import ProfileProcess
    started=threading.Event();stop=threading.Event();observations=[];errors=[]
    def sample():
        try:
            with ProfileProcess(pid,profile) as process:
                deadline=time.monotonic()+6
                while not stop.is_set() and time.monotonic()<deadline and len(observations)<MAX_SAMPLES:
                    try: observations.append(read(process,profile));started.set()
                    except ObservationTransition:pass
                    # Event.wait uses a coarser Windows wait in this toolchain.
                    # sleep measured ~1ms here versus ~16ms for the event wait;
                    # stop remains checked every iteration with a bounded delay.
                    time.sleep(.0005)
        except BaseException as error:errors.append(error);started.set()
    worker=threading.Thread(target=sample);worker.start()
    try:
        if not started.wait(2):raise TimeoutError('Independent timing reader not ready')
        if errors:raise errors[0]
        value=validate_external(query(),profile)
    finally:
        stop.set();worker.join(7)
        if worker.is_alive():raise TimeoutError('Independent timing reader did not stop')
    if errors:raise errors[0]
    values = [_words(row) for row in observations]
    words = _words(value)
    if words not in values:raise TimingSamplingGap(value,observations)
    index=values.index(words)
    return dict(api=value,matching_native=dict(observations[index]),independent_samples=len(observations),matching_index=index,atomic=False)
