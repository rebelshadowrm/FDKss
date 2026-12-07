"""Independent pinned scene-load evidence; copied diagnostics, no public references."""
import struct
import hashlib
from datetime import datetime,timezone

SHA256 = '224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246'
DAYBREAK_SHA256 = '089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a'
DAYBREAK2_SHA256 = '2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27'
PN_SHA256 = '34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e'
HORIZON_SHA256 = 'd9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b'
KYOTO_SHA256 = '3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610'
KYOTO_STATE_BODIES = (
    (0x1a3330,2155,'c2bf325afb19989c066c1f481f63a3178b96b0bd6dd948a0fdf82f887e9aedab'),
    (0x1d27e0,845,'45fb7e28924137ab10e4be4b62bd9fd2e8297542fb7952bedba8b4d52f542d44'),
    (0x508180,1227,'7e8da2d1e26406af765bfdbac26b28e08b73bb06e59467af449688d2040c11be'),
    (0x3e650,13669,'511302b24464ae03e39d3459825a88ebc3d1e38a67edd17bb0c47153a093e04b'),
    (0x50d3c0,6035,'59f7048d584c7ec6691828d098ff315392661121c2cdc61b60b07f72731e05d3'))
LOADERS = {
    'ysx.exe': (SHA256, 0x2fe310, 241, 'ccbe9ec67cdf474d579f483c8f604ea5e3691a2b0e42ef9ef92d1f320a27f578'),
    'kuro.exe': (DAYBREAK_SHA256, 0x40f8a0, 4883, 'a6449b01da09e539818250f8f34949412cc902f7b90115080cc9dfb2f9dcb310'),
    'kuro2.exe': (DAYBREAK2_SHA256, 0x59e960, 5349, '598445c29e146625cd8107ab1b05987444d3e262b561acdf7a418754da3bd47b'),
    'ysx_pn.exe': (PN_SHA256, 0x3656a0, 257, 'f4d52f3916e69f6d2ed7836c6a3c6309a855d477a8607e42297eb92a9df0ecdd'),
    'kai.exe': (HORIZON_SHA256, 0x6a0310, 2655, '7c3056e6e5aa7ac85f0d8bc297865e8d28a90d55dc6e0ac6592bf24352fc18d0'),
    'kyoto_xanadu.exe': (KYOTO_SHA256, 0x50d3c0, 6035, '59f7048d584c7ec6691828d098ff315392661121c2cdc61b60b07f72731e05d3'),
}


def verify_original_loader(pid,profile):
    from game_live_backend import ProfileProcess
    loader=LOADERS.get(profile['executable'])
    if loader is None:return None
    if profile['sha256']!=loader[0]:raise ValueError('Unknown scene-loader build')
    with ProfileProcess(pid,profile) as p:
        actual=hashlib.sha256(p.read(p.base+loader[1],loader[2])).hexdigest()
        if actual!=loader[3]:raise RuntimeError('Scene loader original body not restored; owned process preserved for recovery')
        return dict(pid=pid,entry_rva=hex(loader[1]),bytes=loader[2],sha256=actual,
                    observed_utc=datetime.now(timezone.utc).isoformat(),verified=True)


def daybreak_name(path):
    if not isinstance(path,str) or not 0<len(path)<=255 or any(not 32<=ord(c)<=126 for c in path):
        raise ValueError('Input outside copied printable ASCII policy')
    # Pinned 0x412610: forward slash has priority, then backslash. A leading
    # dot keeps the full basename; otherwise strip the last extension, cap at31.
    name=path.rsplit('/',1)[-1] if '/' in path else path.rsplit('\\',1)[-1]
    dot=name.rfind('.')
    return (name[:dot] if dot>0 else name)[:31]


def horizon_name(path):
    if not isinstance(path,str) or not 0<len(path)<=255 or any(not 32<=ord(c)<=126 for c in path):
        raise ValueError('Nonempty printable ASCII path<=255 required')
    name=path.rsplit('/',1)[-1] if '/' in path else path.rsplit('\\',1)[-1]
    dot=name.rfind('.')
    # The original extension-prefix temporary has64 bytes. Keep comparisons in
    # that independently checked subset; the hook still forwards all native calls.
    if dot>63:raise ValueError('Extension prefix exceeds proved64-byte temporary subset')
    return (name[:dot] if dot>=0 else name)[:31]


def compare(before, value, after):
    from application_state import ObservationTransition
    if before is None or after is None:raise ObservationTransition('Scene source unavailable during observation')
    if before!=after: raise ObservationTransition('Scene changed across non-atomic observation')
    normalize=horizon_name if before.get('name_policy')=='horizon' else daybreak_name
    expected=normalize(value['path']) if 'native_name' in before else value['path']
    actual=before.get('native_name') if 'native_name' in before else before['path']
    if expected!=actual: raise AssertionError('Copied loader input differs from independent stored scene name')


def capture_daybreak(process,root_rva=0x90d4b8,scene_offset=0xe8,table_rva=0x7cec50,manager_table=None):
    from application_state import ObservationTransition
    manager=process.pointer(process.base+root_rva)
    if (manager_table is not None and process.pointer(manager)!=process.base+manager_table) or process.class_name(manager)!='.?AVManager@fieldmap@ed9@@':
        raise ValueError('Independent fieldmap Manager identity differs')
    scene=process.pointer(manager+scene_offset)
    if process.pointer(scene)!=process.base+table_rva:
        raise ValueError('Independent fieldmap Scene identity differs')
    raw=process.read(scene+8,36)
    length=struct.unpack_from('<I',raw,32)[0]
    if not 0<length<=31 or raw[length]!=0 or any(v<32 or v>126 for v in raw[:length]):
        raise ValueError('Native inline scene name outside proved bounded representation')
    if process.pointer(process.base+root_rva)!=manager or process.pointer(manager+scene_offset)!=scene or process.read(scene+8,36)!=raw:
        raise ObservationTransition('Scene source changed during non-atomic diagnostic read')
    return dict(native_name=raw[:length].decode('ascii'),atomic=False)

def capture(pid, profile):
    from game_live_backend import ProfileProcess
    if profile['executable']=='kyoto_xanadu.exe' and profile['sha256']==KYOTO_SHA256:
        # The runner separately checks the original loader before attachment and
        # after detach. During observation its entry is intentionally hooked.
        with ProfileProcess(pid,profile) as p:return capture_kyoto_from(p)
    if profile['executable']=='kai.exe' and profile['sha256']==HORIZON_SHA256:
        with ProfileProcess(pid,profile) as p:
            return dict(capture_daybreak(p,0xd600b8,0x148,0xb3e3b8,0xb3aac8),name_policy='horizon')
    if profile['executable']=='ysx_pn.exe' and profile['sha256']==PN_SHA256:
        with ProfileProcess(pid,profile) as p:return capture_proud(p)
    if profile['executable']=='kuro2.exe' and profile['sha256']==DAYBREAK2_SHA256:
        with ProfileProcess(pid,profile) as p:return capture_daybreak(p,0xa7e3f0,0x128,0x926ea0,0x9246f8)
    if profile['executable']=='kuro.exe' and profile['sha256']==DAYBREAK_SHA256:
        with ProfileProcess(pid,profile) as p: return capture_daybreak(p)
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


def capture_proud(p):
    from application_state import ObservationTransition
    app=p.base+0xd2a4f0
    if p.pointer(p.base+0xd2a280)!=app or p.pointer(app)!=p.base+0xb3ebf0:
        raise ValueError('Proud Nordics native application identity differs')
    scene=p.pointer(app+0x480)
    if p.pointer(scene)!=p.base+0xb4bcb8:
        raise ValueError('Proud Nordics main CYsXScene identity differs')
    header=p.read(scene+0x710,16)
    name=struct.unpack_from('<Q',header)[0];length=struct.unpack_from('<I',header,12)[0]
    if not name or not 0<length<256:raise ValueError('Proud Nordics stored path outside copied subset')
    raw=p.read(name,length+1)
    if raw[length]!=0 or any(not 32<=v<=126 for v in raw[:length]):
        raise ValueError('Proud Nordics native path representation differs')
    if p.pointer(p.base+0xd2a280)!=app or p.pointer(app+0x480)!=scene or p.read(scene+0x710,16)!=header or p.read(name,length+1)!=raw:
        raise ObservationTransition('Proud Nordics path changed during non-atomic diagnostic')
    return dict(path=raw[:length].decode('ascii'),atomic=False)


def capture_kyoto_from(p):
    """Copy Kyoto's own full path; Scene+8 is a resource pointer, not a name."""
    from application_state import ObservationTransition
    manager=p.pointer(p.base+0xb6dcb8)
    if not manager:return None
    if p.pointer(manager)!=p.base+0xa1bdf0:raise ValueError('Kyoto field Manager identity differs')
    scene=p.pointer(manager+0x198)
    if not scene:return None
    if p.pointer(scene)!=p.base+0xa1da58:raise ValueError('Kyoto field Scene identity differs')
    raw=p.read(scene+0x54,260)
    if p.pointer(p.base+0xb6dcb8)!=manager or p.pointer(manager+0x198)!=scene or p.read(scene+0x54,260)!=raw:
        raise ObservationTransition('Kyoto scene path changed during non-atomic diagnostic')
    length=struct.unpack_from('<I',raw,256)[0]
    if length==0:return None
    if not 0<length<=255 or raw[length]!=0 or any(not 32<=v<=126 for v in raw[:length]):
        raise ValueError('Kyoto native full path outside pinned representation')
    return dict(path=raw[:length].decode('ascii'),atomic=False)


def capture_kyoto(pid,profile):
    """Unmodified-loader diagnostic for first-fixture preparation, no public API."""
    if (profile['executable'],profile['sha256'])!=('kyoto_xanadu.exe',KYOTO_SHA256):
        raise ValueError('No Kyoto full-path diagnostic for this build')
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as p:
        for entry,size,expected in KYOTO_STATE_BODIES:
            if hashlib.sha256(p.read(p.base+entry,size)).hexdigest()!=expected:
                raise ValueError('Kyoto scene diagnostic original body differs')
        return capture_kyoto_from(p)
