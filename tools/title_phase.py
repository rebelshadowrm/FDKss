"""Independent Daybreak title-controller scalar reads; diagnostic, non-atomic.

No receiver is retained, invoked or exposed to mods. The hook observes a record
before native dispatch; the independently read native counter is one ahead in
the same phase, except at its saturation limit.
"""
import hashlib
import struct
from datetime import datetime, timezone

from application_state import ObservationTransition, PROFILES

SHA256=PROFILES['kuro.exe'][0]
ENTRY=0x3764c0
SIZE=166
BODY_SHA256='8d1df0a0e6a74268ac156769afe8686812676215a8d160af6b470e5f1ae73236'
FIELDS=('stack_position','state_id','requested_state_id')
HORIZON_BODIES=(
    (0x5981e0,885,'2c0c30ea1d8ae6f89ee6a41886f662c8f536cd58abe6d69d819761f106703383'),
    (0x59d2a0,207,'d5b8f9988593454b977d6581592221a1eec6cfcab382366593b08ed938679749'),
    (0x32f820,892,'c1f1c7d23d06bb417b8cd6b8803f08e4196882adf455565110f075ebe55e0a63'),
    (0x336ff0,994,'9f00641e63914416e3dbae62ab940537afb8ea03965089a2c857128e07d12330'),
    (0x599410,972,'e48c3fa5ff2e9d9cae609632f57d6b111e80bec622e57bbf0f23dd4edecc0e23'),
    (0x5992e0,297,'e5826a2431dd64afa3d1079bc6db8f3cba72d2f19e17ab947711f1d76e464df9'))
KYOTO_BODIES=(
    (0x1a3330,2155,'c2bf325afb19989c066c1f481f63a3178b96b0bd6dd948a0fdf82f887e9aedab'),
    (0x3e650,13669,'511302b24464ae03e39d3459825a88ebc3d1e38a67edd17bb0c47153a093e04b'),
    (0x1a6030,1413,'0de4463db8db5a47e2ee38528fc0b3578568889b9ce28ef05c7df9f8cad0c033'))


# Full bytes are guarded even where only a selected switch case is proved.
KYOTO_ROUTE_BODIES=(
    (0x461240,184,'5c1090066f889f7cbe2e10f7d2a6b32ad08871d807fde5d640bf2c73ae81aac0'),
    (0x472aa0,211,'4aa704dbfc521d94f5b09572e1850471594df33c17959531241de7ac847819e5'),
    (0x2cb8d0,236,'93020310b87ea5695784e73c6598b2459f25a79e7a343d5a6cddcd0d6036e0c7'),
    (0x467b60,563,'db7357443a59c08a6f844b038cb56c797d4a89e79ae8d4900b6388ede152a9be'),
    (0x46c130,195,'9934bfe7da0cc9c4c52c1a7a809a9346f099e6b610fa6a509fca3da03d151fb8'),
    (0x4716c0,923,'61beb5592b943f4c40cbec28163421d1b296f087965729734e2a79b6d5874f61'),
    (0x463bd0,807,'0d67fc0cfcd8363a09e7d32dfd83dad4dfa74037e355b52b0eca3a68f9b623b3'),
    (0x38e400,630,'1401286f9cf1a3e391e623ae75845f042b60fea175355b2d0ebbda22974f112a'),
    (0x392ad0,1419,'ea7f9600fc222a8723e556f2bd73c33ae003212942e36c46be362db8ea2fff09'),
    (0x391da0,1008,'9915183a92033592d074d5e8a167a25079bddf6de8fab6c871cf8b643417151c'),
    (0x38f050,554,'b914d565e6a102efd65ab56195a102ae7cf45582b04c97f07c8099e11ea071e2'),
    (0x390420,1296,'28aeccb635a43e46183f5d32ec78cb82d0899a54875938b3121111e2cfb7c99c'),
    (0x2f5120,481,'7393eb1feae5c59c95b37068da214af69f9f18d366435ee70f588eae8e1be8d1'),
    (0x2f5580,207,'f2bee57b272d8766c6d3615c8536915eca90c8aa3b6e463fc1943ed1c4fb4627'),
    (0x2f5650,87,'8afe38d3505ea70a1c7009ead5bc97106f14e3b6597b96076c8e6bb901f7b141'),
    (0x5038c0,878,'ea6995cb9400a82534dcc7d9eb8077a0d58a44241c1c96e80e019dc24fee2858'),
    (0x2efac0,7287,'739086efa005553456ee30bfed02e993615d01de9027c3c99dc2a5a26644d1e5'),
    (0x2cc1c0,54,'1d9076fa206f81459a02149ed275e40b96c36c972425827170890a3789a1e8aa'),
    (0x5040a0,95,'30b1ec70041d4a6d3629b82933a84ef144707babb572b1ea048eced92042de06'),
    (0x2cb2e0,405,'ac3c9b73fd5079e2f08d85efbf5374a2ea3bf7672fb4131c9938ef4146d8c20a'),
    (0x2cbb60,185,'2e62bb3ef8cb5c77ab281fa67711ffc3b1de0133b0d5c91980f5be57d1a9f66d'),
    (0x2cbc20,139,'99a1d54e17699f8ab9c0ff3ac12ec52f9467489c51775c0a35d34d643bc6b330'),
    (0x4609d0,184,'15176acdfee09a7210fd06def16f53af769933ac888923c48f692d21b5b3513a'),
    (0x38ed40,488,'be5a07300bb40cc1a2df05deb96143f4d061e2cdae1a2e4416b843831778b4cf'),
    (0x504100,5140,'5274b090dff10ad923d94648520c50c0e9ccedf910d30e4e62df11821145bd3d'),
)
KYOTO_ROUTE_SCRIPT_SIZE=389894
KYOTO_ROUTE_SCRIPT_SHA256='31e0b42bc91489abe75ccb351449fe85a5c17bfdff53aa16d8d534d6a887173e'


def selected(profile):
    return profile['executable']=='kuro.exe' and profile['sha256']==SHA256


def verify_original(pid,profile):
    if profile['executable']!='kuro.exe':return None
    if not selected(profile):raise ValueError('Unknown title-controller build')
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as p:
        actual=hashlib.sha256(p.read(p.base+ENTRY,SIZE)).hexdigest()
        if actual!=BODY_SHA256:raise RuntimeError('Title update original body not restored; owned process preserved for recovery')
        return dict(pid=pid,entry_rva=hex(ENTRY),bytes=SIZE,sha256=actual,
                    observed_utc=datetime.now(timezone.utc).isoformat(),verified=True)


def capture_from(p):
    app=p.base+0x90d5b0
    if p.pointer(p.base+0x90d6b0)!=app or p.pointer(app)!=p.base+0x7b9c30:
        raise ValueError('Independent application identity differs')
    receiver=p.pointer(app+0x198)
    if not receiver:return None
    if p.pointer(receiver)!=receiver or p.pointer(receiver+8)!=p.base+0x376570 or p.pointer(receiver+0x38)!=p.base+0x377570:
        raise ObservationTransition('Title controller is being replaced or unavailable')
    position=struct.unpack('<i',p.read(receiver+0x108,4))[0]
    if not 0<=position<4:raise ValueError('Title record index outside inline storage')
    raw=p.read(receiver+0xd8+12*position,12)
    state,requested,frames=struct.unpack('<iii',raw)
    if p.pointer(app+0x198)!=receiver or p.pointer(p.base+0x90d6b0)!=app or struct.unpack('<i',p.read(receiver+0x108,4))[0]!=position:
        raise ObservationTransition('Title controller changed during independent copy')
    if state==-1 or requested==-1:return None
    if not 0<=state<26 or not 0<=requested<26 or not 0<=frames<=0x7ffffff8:
        raise ValueError('Title record outside pinned dispatch bounds')
    return dict(stack_position=position,state_id=state,requested_state_id=requested,frame_count=frames)


def capture(pid,profile):
    if not selected(profile):raise ValueError('No independent title-phase profile')
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as p:return capture_from(p)


def capture_daybreak2_from(p):
    """Uncached diagnostic copy for the exact copied-save test route only.

    Daybreak II inlines its dispatcher into Manager; this is not a second
    native title API, a retained receiver or a cross-thread lifetime guarantee.
    """
    manager=p.pointer(p.base+0xa7e3f0)
    if not manager:return None
    if p.pointer(manager)!=p.base+0x9246f8:raise ValueError('Title Manager identity differs')
    receiver=p.pointer(manager+0x680)
    if not receiver:return None
    if p.pointer(receiver)!=receiver or p.pointer(receiver+8)!=p.base+0x4f3ab0 or p.pointer(receiver+0x38)!=p.base+0x4f45e0:
        raise ObservationTransition('Diagnostic title controller is unavailable or being replaced')
    position=struct.unpack('<i',p.read(receiver+0x168,4))[0]
    if not 0<=position<4:raise ValueError('Diagnostic title index outside four inline records')
    state,requested,frames=struct.unpack('<iii',p.read(receiver+0x138+12*position,12))
    if p.pointer(p.base+0xa7e3f0)!=manager or p.pointer(manager+0x680)!=receiver or struct.unpack('<i',p.read(receiver+0x168,4))[0]!=position:
        raise ObservationTransition('Diagnostic title controller changed during copy')
    if state==-1 or requested==-1:return None
    if not 0<=state<38 or not 0<=requested<38 or not 0<=frames<=0x7ffffff8:
        raise ValueError('Diagnostic title record outside pinned dispatch bounds')
    return dict(stack_position=position,state_id=state,requested_state_id=requested,frame_count=frames)


def capture_daybreak2(pid,profile):
    if (profile['executable'],profile['sha256'])!=('kuro2.exe',PROFILES['kuro2.exe'][0]):
        raise ValueError('No diagnostic title-memory profile for this build')
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as p:return capture_daybreak2_from(p)


def capture_horizon_from(p):
    """Pinned Horizon title records, copied without retaining their receiver.

    This diagnostic is non-atomic; identity/index rereads detect some transitions,
    not same-address reuse or a general cross-thread lifetime contract.
    """
    manager=p.pointer(p.base+0xd600b8)
    if not manager:return None
    if p.pointer(manager)!=p.base+0xb3aac8:raise ValueError('Horizon title Manager identity differs')
    receiver=p.pointer(manager+0x6c8)
    if not receiver:return None
    if p.pointer(receiver)!=receiver or p.pointer(receiver+8)!=p.base+0x59bc80 or p.pointer(receiver+0x38)!=p.base+0x59b930:
        raise ObservationTransition('Horizon diagnostic title controller unavailable or being replaced')
    position=struct.unpack('<i',p.read(receiver+0x1a0,4))[0]
    if not 0<=position<4:raise ValueError('Horizon title index outside four inline records')
    state,requested,frames=struct.unpack('<iii',p.read(receiver+0x170+12*position,12))
    if p.pointer(p.base+0xd600b8)!=manager or p.pointer(manager+0x6c8)!=receiver or struct.unpack('<i',p.read(receiver+0x1a0,4))[0]!=position:
        raise ObservationTransition('Horizon title controller changed during copy')
    if state==-1 or requested==-1:return None
    if not 0<=state<45 or not 0<=requested<45 or not 0<=frames<=0x7ffffff8:
        raise ValueError('Horizon title record outside pinned dispatch bounds')
    return dict(stack_position=position,state_id=state,requested_state_id=requested,frame_count=frames)


def capture_horizon(pid,profile):
    if (profile['executable'],profile['sha256'])!=('kai.exe',PROFILES['kai.exe'][0]):
        raise ValueError('No Horizon diagnostic title-memory profile for this build')
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as p:
        for entry,size,expected in HORIZON_BODIES:
            if hashlib.sha256(p.read(p.base+entry,size)).hexdigest()!=expected:
                raise ValueError('Horizon diagnostic title original body differs')
        return capture_horizon_from(p)


def capture_kyoto_from(p):
    """Copy Kyoto's separately pinned polymorphic title controller.

    Pending-index records are diagnostic scalars, with no menu labels or input
    permission implied. Repeated reads detect some transitions, not same-address
    reuse, lifetime or an atomic view of another thread's writes.
    """
    manager=p.pointer(p.base+0xb6dcb8)
    if not manager:return None
    if p.pointer(manager)!=p.base+0xa1bdf0:raise ValueError('Kyoto title Manager identity differs')
    receiver=p.pointer(manager+0x798)
    if not receiver:return None
    def identity():
        return (p.pointer(receiver),p.pointer(receiver+8),p.pointer(receiver+0x10),
                p.pointer(receiver+0x18),p.pointer(receiver+0x20))
    expected=(p.base+0xa2b188,receiver,p.base+0x2e400,p.base+0x38e280,p.base+0x38e400)
    if identity()!=expected:
        raise ObservationTransition('Kyoto diagnostic title controller unavailable or being replaced')
    position=struct.unpack('<i',p.read(receiver+0x150,4))[0]
    if not 0<=position<16:raise ValueError('Kyoto title index outside sixteen inline records')
    address=receiver+0x90+12*position
    before=struct.unpack('<iii',p.read(address,12))
    after=struct.unpack('<iii',p.read(address,12))
    if (p.pointer(p.base+0xb6dcb8)!=manager or p.pointer(manager)!=p.base+0xa1bdf0
            or p.pointer(manager+0x798)!=receiver or identity()!=expected
            or struct.unpack('<i',p.read(receiver+0x150,4))[0]!=position):
        raise ObservationTransition('Kyoto title controller changed during copy')
    if before[:2]!=after[:2] or after[2]<before[2]:
        raise ObservationTransition('Kyoto title record changed during copy')
    state,requested,frames=after
    # Validate all scalars before accepting the native inactive sentinel.
    if not -1<=state<16 or not -1<=requested<16 or not 0<=before[2]<=frames<=0x7ffffff8:
        raise ValueError('Kyoto title record outside pinned dispatch bounds')
    if state==-1 or requested==-1:return None
    return dict(stack_position=position,state_id=state,requested_state_id=requested,frame_count=frames)


def capture_kyoto(pid,profile):
    if (profile['executable'],profile['sha256'])!=('kyoto_xanadu.exe',PROFILES['kyoto_xanadu.exe'][0]):
        raise ValueError('No Kyoto diagnostic title-memory profile for this build')
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as p:
        for entry,size,expected in KYOTO_BODIES:
            if hashlib.sha256(p.read(p.base+entry,size)).hexdigest()!=expected:
                raise ValueError('Kyoto diagnostic title original body differs')
        return capture_kyoto_from(p)


def capture_kyoto_route_from(p):
    """Exact Kyoto Continue/confirmation route, with copied menu selections.

    The current script bytes must match the independently inspected original.
    All pointers are local diagnostics; repeated reads are not lifetime proof.
    Selection fields remain None outside their separately verified phase.
    """
    before=capture_kyoto_from(p)
    if before is None:return None
    value=dict(before,selection_index=None,main_selection_id=None)
    phase=before['state_id']
    if phase!=before['requested_state_id'] or phase not in (4,8):return value
    manager=p.pointer(p.base+0xb6dcb8)
    title=p.pointer(manager+0x798)
    checks=[]
    def pointer(address):
        result=p.pointer(address);checks.append((address,None,result));return result
    def scalar(address,kind):
        size=struct.calcsize(kind);result=struct.unpack(kind,p.read(address,size))[0]
        checks.append((address,kind,result));return result
    def input_enabled(menu,table,update):
        if pointer(table+0x20)!=p.base+update:
            raise ValueError('Kyoto menu update slot differs')
        # Original update tests disabled/debounce/active; wait tests accepted/cancel.
        flags=[scalar(menu+offset,'<B') for offset in (0xa8,0xa9,0xab,0xac,0xad)]
        if any(flag not in (0,1) for flag in flags):raise ValueError('Kyoto menu flags outside boolean storage')
        return flags==[0,0,0,0,1]
    checks.extend(((p.base+0xb6dcb8,None,manager),(manager+0x798,None,title)))
    if phase==4:
        menu=pointer(title+0x180)
        if not menu:return None
        table=pointer(menu)
        if table not in (p.base+0xa2b2a8,p.base+0xa2b3a8):
            raise ValueError('Kyoto main menu identity differs')
        if not input_enabled(menu,table,0x461240):return None
        index=scalar(menu+0x20,'<i');count=scalar(menu+0x48,'<Q')
        if count==0:return None
        if not 0<=index<count<=7:raise ValueError('Kyoto main menu selection bounds differ')
        items=pointer(menu+0x40)
        if not items:raise ValueError('Kyoto main menu items missing')
        item=pointer(items+index*8)
        if not item:raise ValueError('Kyoto main menu item missing')
        selected=scalar(item+0x28,'<i')
        if not 0<=selected<=6:raise ValueError('Kyoto main menu command outside pinned switch')
        value['main_selection_id']=selected
    else:
        proc=pointer(title+0x1a8)
        if not proc:return None
        if pointer(proc)!=p.base+0xa2b168 or pointer(proc+8)!=title or pointer(proc+0x18)!=proc:
            raise ValueError('Kyoto Continue procedure identity differs')
        vm=pointer(proc+0x118)
        if not vm:return None
        if pointer(vm)!=p.base+0xa259f0:raise ValueError('Kyoto Continue script thread differs')
        program=pointer(vm+8)
        if not program:return None
        data=pointer(program);size=scalar(program+8,'<I')
        if size!=KYOTO_ROUTE_SCRIPT_SIZE or not data:
            raise ValueError('Kyoto Continue script extent differs')
        raw=p.read(data,size)
        if hashlib.sha256(raw).hexdigest()!=KYOTO_ROUTE_SCRIPT_SHA256:
            raise ValueError('Kyoto Continue loaded script differs')
        command=tuple(scalar(vm+offset,'<I') for offset in (0x68,0x6c,0x70))
        flags=scalar(vm+0x74,'<I')
        if command!=(15,4,1) or flags&5!=5:return None
        capacity=scalar(vm+0x60,'<I');top=scalar(vm+0x64,'<i')
        if not 4<=top<=capacity<=1024*1024:raise ValueError('Kyoto waiting script stack bounds differ')
        stack=pointer(vm+0x58)
        if not stack:raise ValueError('Kyoto waiting script stack missing')
        if scalar(stack+top-4,'<I')!=0x40000005:
            raise ValueError('Kyoto script waits on a different menu slot')
        ui=pointer(p.base+0xb6dd20)
        if not ui:return None
        if pointer(ui)!=p.base+0xa35dd8:raise ValueError('Kyoto UI Manager identity differs')
        menu=pointer(ui+0x30) # slot5 of six explicitly constructed menu pointers
        if not menu:return None
        table=pointer(menu)
        if table!=p.base+0xa35ea0:raise ValueError('Kyoto confirmation menu identity differs')
        if not input_enabled(menu,table,0x472aa0) or scalar(menu+0x128,'<B')!=0:return None
        index=scalar(menu+0x20,'<i');count=scalar(menu+0x48,'<Q')
        if count==0:return None
        if count!=2 or index not in (0,1):raise ValueError('Kyoto confirmation choices differ')
        value['selection_index']=index
        if p.read(data,size)!=raw:raise ObservationTransition('Kyoto loaded script changed during route copy')
    for address,kind,expected in checks:
        actual=p.pointer(address) if kind is None else struct.unpack(kind,p.read(address,struct.calcsize(kind)))[0]
        if actual!=expected:raise ObservationTransition('Kyoto route identity or selection changed during copy')
    after=capture_kyoto_from(p)
    if after is None or any(before[k]!=after[k] for k in FIELDS) or after['frame_count']<before['frame_count']:
        raise ObservationTransition('Kyoto title phase changed during route copy')
    value['frame_count']=after['frame_count']
    return value


def capture_kyoto_route(pid,profile):
    if (profile['executable'],profile['sha256'])!=('kyoto_xanadu.exe',PROFILES['kyoto_xanadu.exe'][0]):
        raise ValueError('No Kyoto diagnostic route profile for this build')
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid,profile) as p:
        for entry,size,expected in KYOTO_BODIES+KYOTO_ROUTE_BODIES:
            if hashlib.sha256(p.read(p.base+entry,size)).hexdigest()!=expected:
                raise ValueError('Kyoto route original body differs')
        return capture_kyoto_route_from(p)


def compare(before,api,after):
    if before is None or after is None or any(before[k]!=after[k] for k in FIELDS):
        raise ObservationTransition('Title phase changed across independent observations')
    if api is None or api['state_id']!=api['requested_state_id']:
        raise ObservationTransition('Cached title observation straddles a phase transition')
    if before['state_id']!=before['requested_state_id'] or after['frame_count']<before['frame_count']:
        raise ObservationTransition('Title dispatch is transitioning')
    if any(api[k]!=before[k] for k in FIELDS):
        raise AssertionError('Copied title phase differs from stable independent native records')
    # The API query may run before this frame\'s TitleMenu update. Its cache
    # therefore records the last completed update, whose counter is now +1.
    native_count=min(api['frame_count']+1,0x7ffffff8)
    if not before['frame_count']<=native_count<=after['frame_count']:
        raise AssertionError('Copied title counter differs from independently bracketed native record')
    if type(api['samples']) is not int or api['samples']<=0 or type(api['age_milliseconds']) is not int or api['age_milliseconds']<0 or type(api['update_thread']) is not int or not 0<api['update_thread']<=0xffffffff:
        raise AssertionError('Invalid title observation metadata')
