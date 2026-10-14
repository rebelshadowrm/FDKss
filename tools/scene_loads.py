"""Independent, read-only original Nordics loader-path evidence; no public references."""
import struct
from game_live_backend import ProfileProcess

SHA256 = '224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246'

def capture(pid, profile):
    if profile['executable'] != 'ysx.exe' or profile['sha256'] != SHA256:
        raise ValueError('No independently verified scene-load evidence profile')
    with ProfileProcess(pid, profile) as p:
        app=p.base+0xc0ffb0
        if p.pointer(p.base+0xc0fdb8)!=app or p.pointer(app)!=p.base+0xa5a590:
            raise ValueError('Native application identity changed')
        controller=p.pointer(app+0x488)
        scene=p.pointer(controller)
        if p.pointer(scene)!=p.base+0xa65be8:
            raise ValueError('Root scene identity differs from pinned CYsXScene')
        name=p.pointer(scene+0x718)
        raw=p.read(name,256).split(b'\0',1)[0]
        if not 0<len(raw)<256 or any(v<32 or v>126 for v in raw):
            raise ValueError('Native stored scene path unavailable or outside copy policy')
        if p.pointer(app+0x488)!=controller or p.pointer(controller)!=scene or p.pointer(scene+0x718)!=name:
            raise ValueError('Scene source changed during non-atomic observation')
        return dict(path=raw.decode('ascii'), atomic=False)
