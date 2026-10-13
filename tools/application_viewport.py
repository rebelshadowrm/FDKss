"""Independent Kyoto presentation-rectangle reader; no renderer pointer followed."""
import struct
from application_state import PROFILES, ObservationTransition


def decode(dimensions, offsets, dimensions_after, offsets_after):
    if dimensions!=dimensions_after or offsets!=offsets_after:
        raise ObservationTransition('Non-atomic presentation rectangle changed')
    if dimensions==(0,0): return None
    if any(type(v) is not int or not 0<v<=65535 for v in dimensions) or any(type(v) is not int or not 0<=v<=65535 for v in offsets):
        raise ValueError('Invalid bounded presentation rectangle')
    return dict(x=offsets[0],y=offsets[1],width=dimensions[0],height=dimensions[1])


def capture(pid,profile):
    binding=PROFILES['kyoto_xanadu.exe']
    if profile['executable']!='kyoto_xanadu.exe' or profile['sha256']!=binding[0]:
        raise ValueError('No independently verified viewport profile')
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as process:
        base=process.base;root=process.pointer(base+binding[1])
        if root!=base+binding[2] or process.pointer(root)!=base+binding[3]:
            raise ValueError('Independent static application identity differs')
        def words(offset):return struct.unpack('<ii',process.read(root+offset,8))
        dimensions,offsets=words(0xd0),words(0x144)
        after,offsets_after=words(0xd0),words(0x144)
        if process.pointer(base+binding[1])!=root:raise ValueError('Application root changed')
        return dict(snapshot=decode(dimensions,offsets,after,offsets_after),dimensions=dimensions,offsets=offsets,atomic=False)
