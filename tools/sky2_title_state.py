"""Read the pinned Sky2 title record without an FDKss attachment or input."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import time

from live_actor_query_report import digest, fields, identity_check, load, number, require, uint


FORMAT = 'fdkss.sky2-title-state-trace'
EXE_SHA256 = 'd8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf'
IMAGE_SIZE = 0xcf0000
SCOPE = 'Pinned non-atomic title storage and numeric condition history.'
CONFIRMATION_SCOPE = 'Pinned non-atomic Continue confirmation storage and numeric condition history.'
MAX_EVENTS = 240
MAX_BYTES = 1024 * 1024

MANAGER = (0xb03a98, '.?AVManager@fieldmap@sora@@')
TOP_MENU = (0xb14ce8, '.?AVTopMenu@title@sora@@')
MENU_ITEM = (0xb14d48, '.?AVItem@TopMenu@title@sora@@')
CALLBACKS = ((0x20, 0x5066b0), (0x28, 0x506cd0), (0x30, 0x507630))
MENU_BYTES = (0xbc, 0xbd, 0xbf, 0xc1)
CONFIRMATION_BYTES = (0xbc, 0xbd, 0xbf, 0xc0, 0xc1)
CONFIRMATION_CALLBACKS = ((0x90, 0x507b20), (0x98, 0x508180))
CONFIRMATION_MANAGER = (0xb15f38, '.?AVManager@ui@sora@@')
CONFIRMATION_MENU = (0xb16190, '.?AVMenu@ui@sora@@')
CONFIRMATION_PHASES = {(17,17), (17,18), (18,18)}
CONFIRMATION_WITHOUT_MENU = frozenset((
    'outside-confirmation-phases', 'ui-manager-absent', 'ui-manager-type-unavailable',
    'confirmation-absent', 'confirmation-type-unavailable',
))
CONFIRMATION_WITH_MENU = frozenset(('selection-unavailable', 'confirmation-selection', 'confirmation-enabled'))
STATES_WITHOUT_CONTROLLER = frozenset((
    'manager-absent', 'manager-type-unavailable', 'controller-absent', 'controller-contract-unavailable',
))
STATES_WITHOUT_MENU = frozenset(('menu-absent', 'menu-type-unavailable'))
STATES_WITH_MENU = frozenset(('selection-unavailable', 'command-outside-contract', 'selection'))
GAPS = frozenset(('transition', 'unreadable'))

ORIGINAL_RANGES = (
    (0x1f99f0, 798, '7a5108512a2b41af75efffc13416e0a63c3de9ed87c4f1dc4846f9e88c901807'),
    (0x295540, 1961, 'd7e70760e9094a2f8af7ff83d0c0128b72f28a8b095e1199274e91187ba5b101'),
    (0x296ca0, 1207, 'c7a0211c6f1f0326392781a486202b285e552df3af6d244e14cdc692ebbf604b'),
    (0x299fe0, 5752, '227bfa9d4a1e733fa12de0f3671f5becda0f0af422dd1bfcd2fd89286621dcac'),
    (0x29cf90, 1829, '325fb2abd71c82cd418cb6a5601911d4d744d4fae413cd2830d4e3cc5f4e23c5'),
    (0x505eb0, 600, '5d1aa85b025084f5e96ec11ee3289089652a875303db4ab12a070a8b6768b0f2'),
    (0x5066b0, 1568, 'c3253a0ae4c5ed28eb5e232d25e90494f5704a37b21436e34fdc909f689aef6a'),
    (0x506cd0, 2399, '578ae6295020867571705a1d53b201409a1ace319717d1afd0d87f40c478d550'),
    (0x507630, 1256, 'c70631db60d4318cbde815f1a61bd043854fbdeda5703d015c9c83311520b49e'),
    (0x50cd80, 374, 'c9861b1a4f48a31afd8770e7f9e7c17ff53479e9e935b394e016f8bd7eaaeb7a'),
    (0x50d040, 1133, '2c2fd953ee11d180590c5bf3da56985bcb406f0d4e2279c67f304a1530687100'),
    (0x50d4b0, 128, 'c76bb3fafd7b762b94ea705e0c558f3e4539b109eab9b37cf51e7e6e3b8327b4'),
    (0x50d530, 214, 'a15ba23734d18cb52081e8c2514ebd2badc7f97bce37066b42eb1dcc67b0331d'),
    (0x50d610, 241, 'd4f8e4cf0754ab5e4b0dfb24152eb9757de00dcf8d023dfbc07680a758a9517b'),
    (0x13ad50, 5, '7a0a01925535534ef49a737b58b31636c527213c0f83446fd4e7e3b9dd4d1d11'),
    (0x524410, 566, '8d180b8ec421ac4e01275ba9df63f522b773134c4e99842a64b47686403d3597'),
    (0x527f40, 35, '0f2bb26c5153ccb6fdf9749ea0c2bb4eb82d8424926fa148a396c97d864bb7ed'),
)
DISPATCH_WORDS = (0x507b00, 24, 'ce5283f72b34486d79cc0d49d1b37e180eef29ae3cd9f672210f5c1e1c64f87a')
CONFIRMATION_RANGES = (
    (0x507b20, 1621, 'd98e378dda40a8de7f3ffa1710fdb1fd18e95f8055a3a8fd511fe29ca6bd9e6b'),
    (0x508180, 393, 'a7da1d413205c6b995a186b9ecb03898f8bf1d124fba1edbe8bebef2ed4e533b'),
    (0x37270, 456, '9245c0c5778d85b02c960ef2f63ede7161dc5134c604363f755794efba9015d0'),
    (0x2eb10, 1297, 'a17a23845ab8b4c791544ea5987c78fd6a20e21159c895abaee0e89646603962'),
    (0x52dc40, 147, '3375d65c5a39116951ea68352545d08b5c108affa19628230b74998af5d4fef7'),
    (0x534520, 359, '5c396af795951cebc7d6d35741a74f5196636f8d3cff11c4f490b985e9dd1508'),
    (0x52dba0, 151, '50faca1a62df03a5c78a12778a640f262c0e5114f94091a0c7c5109a71d2d3fa'),
    (0x52dad0, 195, '49301a6e2ddc33c5e05566faca232de040a96936cfdd9b07d77dac4852ff74a5'),
    (0x531800, 1103, 'a27cb600f2cc4439ed3659faafada5f2075b435c5ccd8e971d2884786e767295'),
    (0x531d00, 301, '804b611c24d16e67a02daa5782a4792648cfb1e473f7c0f5863865c87d82a7d9'),
    (0x531e30, 679, 'd6e68e1699188dfb7ed94a44ac009a8ebfeab34408e93df99d60ae5bb8ea2dfb'),
    (0x532ac0, 249, '84481fd3349414ee74b6c930337d1583658b691d9cc6728681909286fbc1f6eb'),
    (0x524d90, 1718, 'fef9f332c59b836dfbf69e63dd357205f980544604ba1637c41fa96e90ebc5fc'),
    (0x532f00, 340, '75424f84d7830d2cc0d05a6d4b2671d846ea099a58810550120f09dbb99f8afc'),
)
CONFIRMATION_SLOTS = ((2,0x532bc0), (3,0x532ac0), (7,0x527f40), (8,0x524d90))
CONFIRMATION_THRESHOLD = (0xb2db44, 0x3f800000)


def profile():
    from run_game_tests import select_profile
    value = select_profile('sky2', 'core-lifecycle')
    require((value['executable'], value['sha256']) == ('sora_2nd.exe', EXE_SHA256), 'Sky2 title profile changed')
    return value


def options(samples, timeout, interval, enabled, confirmation=False):
    require(type(samples) is int and 2 <= samples <= 120, 'Samples must be 2 to 120')
    require(number(timeout) and .1 <= timeout <= 60, 'Timeout must be 0.1 to 60 seconds')
    require(number(interval) and .05 <= interval <= 5, 'Interval must be 0.05 to 5 seconds')
    require(type(enabled) is bool, 'Enabled condition must be boolean')
    require(type(confirmation) is bool, 'Confirmation selection must be boolean')
    limits = dict(samples=samples, timeout=timeout, interval=interval, enabled=enabled)
    if confirmation:
        limits['confirmation'] = True
    return limits


def user_pointer(address):
    return 0 < address < 0x7ffffffff000 and address % 8 == 0


def typed(process, address, contract):
    return (user_pointer(address) and process.pointer(address) == process.base+contract[0]
            and process.class_name(address) == contract[1])


def scalar(process, address, layout):
    return struct.unpack(layout, process.read(address, struct.calcsize(layout)))[0]


def menu_copy(process, menu):
    flag_start = MENU_BYTES[0]
    flag_bytes = process.read(menu+flag_start, MENU_BYTES[-1]-flag_start+1)
    count = scalar(process, menu+0x40, '<Q')
    index = scalar(process, menu+0x70, '<i')
    value = dict(flags=[flag_bytes[offset-flag_start] for offset in MENU_BYTES],
                 item_count=count, selected_index=index, command=None)
    if not 0 < count <= 6 or not 0 <= index < count:
        return 'selection-unavailable', (), value
    array = process.pointer(menu+0x38)
    if not user_pointer(array):
        return 'selection-unavailable', (array,), value
    item = process.pointer(array+index*8)
    if not typed(process, item, MENU_ITEM):
        return 'selection-unavailable', (array,item), value
    command = scalar(process, item+0x28, '<I')
    if command >= 6:
        return 'command-outside-contract', (array,item), value
    value['command'] = command
    return 'selection', (array,item), value


def confirmation_state(phase_words, menu):
    if menu['item_count'] != 2 or not 0 <= menu['selected_index'] < 2:
        return 'selection-unavailable'
    if (phase_words[:2] == [18,18] and menu['flags'] == [0,0,0,0,1] and
            (menu['active'],menu['enable_latch']) == (1,1)):
        return 'confirmation-enabled'
    return 'confirmation-selection'


def confirmation_copy(process, source, value):
    words = value['phase_words']
    if words is None or tuple(words[:2]) not in CONFIRMATION_PHASES:
        return 'outside-confirmation-phases', source, value
    manager = process.pointer(process.base+0xc60e68)
    source += (manager,)
    if not manager:
        return 'ui-manager-absent', source, value
    if not typed(process,manager,CONFIRMATION_MANAGER):
        return 'ui-manager-type-unavailable', source, value
    menu = process.pointer(manager+0x20)
    source += (menu,)
    if not menu:
        return 'confirmation-absent', source, value
    if not typed(process,menu,CONFIRMATION_MENU):
        return 'confirmation-type-unavailable', source, value

    flag_start = CONFIRMATION_BYTES[0]
    flag_bytes = process.read(menu+flag_start,CONFIRMATION_BYTES[-1]-flag_start+1)
    active,latch = process.read(menu+0x139,2)
    value['menu'] = dict(flags=[flag_bytes[offset-flag_start] for offset in CONFIRMATION_BYTES],
                         item_count=scalar(process,menu+0x40,'<Q'), selected_index=scalar(process,menu+0x70,'<i'),
                         active=active, enable_latch=latch)
    return confirmation_state(words,value['menu']), source, value


def capture_from(process, *, confirmation=False):
    manager = process.pointer(process.base+0xc60e08)
    if not manager:
        return 'manager-absent', (manager,), None
    if not typed(process, manager, MANAGER):
        return 'manager-type-unavailable', (manager,), None
    controller = process.pointer(manager+0x708)
    source = (manager,controller)
    if not controller:
        return 'controller-absent', source, None
    callbacks = CALLBACKS+CONFIRMATION_CALLBACKS if confirmation else CALLBACKS
    if (not user_pointer(controller) or process.pointer(controller) != controller or
            any(process.pointer(controller+offset) != process.base+entry for offset,entry in callbacks)):
        return 'controller-contract-unavailable', source, None

    phase = scalar(process, controller+0x174, '<i')
    words = None
    # The original initializer clears a fixed area containing these four rows.
    if 0 <= phase < 4:
        words = list(struct.unpack('<III', process.read(controller+0x140+phase*12, 12)))
    value = dict(phase_index=phase, phase_words=words, menu=None, atomic=False)
    if confirmation:
        return confirmation_copy(process,source,value)
    menu = process.pointer(controller+0x1a0)
    source += (menu,)
    if not menu:
        return 'menu-absent', source, value
    if not typed(process, menu, TOP_MENU):
        return 'menu-type-unavailable', source, value
    state, selection, value['menu'] = menu_copy(process, menu)
    return state, source+selection, value


def capture_pair(process, *, confirmation=False):
    try:
        before = capture_from(process,confirmation=confirmation)
        after = capture_from(process,confirmation=confirmation)
    except OSError:
        return dict(state='unreadable', source=None, snapshot=None)
    if before != after:
        return dict(state='transition', source=None, snapshot=None)
    state, source, snapshot = after
    # Preserve source changes across samples without returning object addresses.
    source_hash = hashlib.sha256(struct.pack(f'<{len(source)}Q', *source)).hexdigest()
    return dict(state=state, source=source_hash, snapshot=snapshot)


def bounded_int(value, low, high):
    return type(value) is int and low <= value <= high


def validate_confirmation(state, words, menu):
    in_phase = words is not None and tuple(words[:2]) in CONFIRMATION_PHASES
    if state in CONFIRMATION_WITHOUT_MENU:
        require(menu is None and in_phase == (state != 'outside-confirmation-phases'),
                'Unavailable confirmation does not match the phase or contains copied menu data')
        return
    require(state in CONFIRMATION_WITH_MENU and in_phase, 'Unknown confirmation state or phase mismatch')
    fields(menu, 'flags item_count selected_index active enable_latch')
    require(isinstance(menu['flags'],list) and len(menu['flags'])==len(CONFIRMATION_BYTES) and
            all(bounded_int(flag,0,255) for flag in menu['flags']) and bounded_int(menu['item_count'],0,0xffffffffffffffff) and
            bounded_int(menu['selected_index'],-0x80000000,0x7fffffff) and
            all(bounded_int(menu[key],0,255) for key in ('active','enable_latch')), 'Invalid confirmation menu fields')
    require(state == confirmation_state(words,menu), 'Confirmation state differs from copied fields')


def validate_event(value, confirmation=False):
    fields(value, 'elapsed_seconds state source snapshot')
    require(number(value['elapsed_seconds']), 'Invalid observation elapsed time')
    state, source, snapshot = value['state'], value['source'], value['snapshot']
    if state in GAPS:
        require(source is None and snapshot is None, 'Gap contains copied values')
        return
    require(digest(source), 'Missing source identity digest')
    if state in STATES_WITHOUT_CONTROLLER:
        require(snapshot is None, 'Absent or untyped controller contains a snapshot')
        return
    fields(snapshot, 'phase_index phase_words menu atomic')
    phase, words, menu = snapshot['phase_index'], snapshot['phase_words'], snapshot['menu']
    require(snapshot['atomic'] is False and bounded_int(phase,-0x80000000,0x7fffffff), 'Invalid copied phase index')
    if 0 <= phase < 4:
        require(isinstance(words,list) and len(words)==3 and all(bounded_int(word,0,0xffffffff) for word in words),
                'Invalid phase word copy')
    else:
        require(words is None, 'Out-of-range phase index contains a selected row')
    if confirmation:
        validate_confirmation(state,words,menu)
        return
    require(state in STATES_WITHOUT_MENU | STATES_WITH_MENU, 'Unknown title observation state')
    if state in STATES_WITHOUT_MENU:
        require(menu is None, 'Absent or untyped TopMenu contains a selection')
        return
    fields(menu, 'flags item_count selected_index command')
    require(isinstance(menu['flags'],list) and len(menu['flags'])==len(MENU_BYTES) and
            all(bounded_int(flag,0,255) for flag in menu['flags']) and bounded_int(menu['item_count'],0,0xffffffffffffffff) and
            bounded_int(menu['selected_index'],-0x80000000,0x7fffffff), 'Invalid menu bytes or selection bounds')
    if state == 'selection':
        require(0 < menu['item_count'] <= 6 and 0 <= menu['selected_index'] < menu['item_count'] and
                bounded_int(menu['command'],0,5), 'Selected command is outside the observed contract')
    else:
        require(menu['command'] is None, 'Unavailable selected item contains a command')


def advance(previous, streak, event, enabled, confirmation=False):
    if event['state'] in GAPS:
        return None, 0
    if not enabled:
        return previous, streak+1
    snapshot = event['snapshot']
    if confirmation:
        if event['state'] != 'confirmation-enabled' or snapshot['phase_words'][2] == 0:
            return None, 0
        current = (event['source'], snapshot['menu']['selected_index'], snapshot['phase_index'], snapshot['phase_words'][2])
    else:
        if (event['state'] != 'selection' or snapshot['phase_index'] != 0 or
                snapshot['phase_words'][:2] != [5,5] or snapshot['phase_words'][2] == 0 or
                snapshot['menu']['flags'] != [0,0,0,1] or snapshot['menu']['item_count'] != 6):
            return None, 0
        menu = snapshot['menu']
        current = (event['source'], menu['selected_index'], menu['command'], snapshot['phase_words'][2])
    if previous is None or current[:3] != previous[:3]:
        return current, 1
    return current, streak+1 if current[3] > previous[3] else 0


def compact(events, streak):
    last = next((row for row in reversed(events) if row['state'] not in GAPS), None)
    gaps = sum(row['state'] in GAPS for row in events)
    return dict(observations=len(events)-gaps, gaps=gaps, consecutive_matches=streak,
                last=None if last is None else dict(state=last['state'], snapshot=last['snapshot']))


def check_identity(value, own):
    identity_check(value, own, require_attachment=False)
    require(value['modules'] == [], 'This Sky2 recorder requires no observed FDKss module')


def record(own, limits, identify, sample, verify, *, expected_creation=None, clock=time.monotonic, sleep=time.sleep):
    limits = options(**limits)
    confirmation = limits.get('confirmation',False)
    started = clock()
    events = []
    previous, streak = None, 0
    value = dict(format=FORMAT, version=2 if confirmation else 1, game='sky2', status='timed-out', options=limits,
                 identity=None, events=events, scope=CONFIRMATION_SCOPE if confirmation else SCOPE)
    try:
        original = identify()
        check_identity(original,own)
        require(expected_creation is None or original['creation_filetime'] == expected_creation, 'Process creation identity changed')
        value['identity'] = original
        verify()
        while len(events) < MAX_EVENTS and clock()-started < limits['timeout']:
            require(identify() == original, 'Process/image/module identity changed before observation')
            evidence = sample()
            require(identify() == original, 'Process/image/module identity changed during observation')
            event = dict(**evidence,elapsed_seconds=round(clock()-started,6))
            validate_event(event,confirmation)
            events.append(event)
            previous,streak = advance(previous,streak,event,limits['enabled'],confirmation)
            if streak == limits['samples']:
                value['status'] = 'condition-met' if limits['enabled'] else 'recorded'
                break
            sleep(min(limits['interval'],max(0,limits['timeout']-(clock()-started))))
        verify()
        require(identify() == original, 'Process/image/module identity changed after observation')
    except (OSError,ValueError,KeyboardInterrupt) as error:
        value.update(status='interrupted' if isinstance(error,KeyboardInterrupt) else 'refused', error=str(error)[:256])
    value['seconds'] = round(clock()-started,6)
    if value['seconds'] >= limits['timeout'] and value['status'] in ('recorded','condition-met'):
        value['status'] = 'timed-out'
    value['summary'] = compact(events,streak)
    return value


def audit(value, own):
    fields(value, 'format version game status options identity events scope seconds summary')
    version = value['version']
    require(type(version) is int and version in (1,2) and (value['format'],value['game']) == (FORMAT,'sky2'),
            'Unknown Sky2 title observation receipt')
    confirmation = version == 2
    require(value['scope'] == (CONFIRMATION_SCOPE if confirmation else SCOPE), 'Sky2 stored observation scope differs')
    limits = value['options']
    fields(limits,'samples timeout interval enabled confirmation' if confirmation else 'samples timeout interval enabled')
    require(not confirmation or limits['confirmation'] is True, 'Confirmation receipt requires explicit selection')
    options(**limits)
    check_identity(value['identity'],own)
    status = 'condition-met' if limits['enabled'] else 'recorded'
    require(value['status'] == status and number(value['seconds']) and value['seconds'] < limits['timeout'],
            'Incomplete, failed or late title observation')
    events = value['events']
    require(isinstance(events,list) and 1 <= len(events) <= MAX_EVENTS, 'Invalid bounded event count')
    previous, streak, elapsed = None, 0, 0
    for event in events:
        validate_event(event,confirmation)
        require(elapsed <= event['elapsed_seconds'] <= value['seconds'] and streak < limits['samples'],
                'Title event order, elapsed time or terminal boundary differs')
        elapsed = event['elapsed_seconds']
        previous,streak = advance(previous,streak,event,limits['enabled'],confirmation)
    summary = compact(events,streak)
    require(streak == limits['samples'] and value['summary'] == summary, 'Title observation streak or summary differs')
    return summary


def verify_originals(process, *, confirmation=False):
    require(hashlib.sha256(process.path.read_bytes()).hexdigest() == EXE_SHA256, 'Unknown Sky2 executable on disk')
    ranges = ORIGINAL_RANGES+CONFIRMATION_RANGES if confirmation else ORIGINAL_RANGES
    for rva, size, expected in ranges:
        start = process.base+rva
        require(process.in_executable_image(start,process.base) and process.in_executable_image(start+size-1,process.base),
                'Sky2 title original lies outside the executable image')
        require(hashlib.sha256(process.read(start,size)).hexdigest() == expected, f'Original Sky2 title range differs at {rva:#x}')
    rva, size, expected = DISPATCH_WORDS
    require(hashlib.sha256(process.read(process.base+rva,size)).hexdigest() == expected, 'Sky2 title command table differs')
    if confirmation:
        rva, bits = CONFIRMATION_THRESHOLD
        require(scalar(process,process.base+rva,'<I') == bits, 'Sky2 confirmation enable threshold differs')
        table = process.base+CONFIRMATION_MENU[0]
        for slot, entry in CONFIRMATION_SLOTS:
            require(process.pointer(table+slot*8) == process.base+entry, 'Sky2 confirmation method differs')


def live_identity(process):
    import ctypes
    from windows_process import kernel

    times = [ctypes.c_uint64() for _ in range(4)]
    if not kernel.GetProcessTimes(process.handle,*[ctypes.byref(value) for value in times]):
        raise ctypes.WinError(ctypes.get_last_error())
    require(times[0].value and not times[1].value, 'Selected Sky2 process exited or changed')
    modules = process._modules()
    require(not any(Path(module['path']).name.lower() == 'fdkss.dll' for module in modules),
            'This Sky2 recorder requires no observed FDKss module')
    image_path = process.path.resolve()
    images = [module for module in modules if Path(module['path']).resolve() == image_path]
    require(len(images) == 1 and (images[0]['base'],images[0]['size']) == (process.base,IMAGE_SIZE),
            'Selected Sky2 image layout changed')
    return dict(pid=process.pid, creation_filetime=times[0].value, path=str(image_path), sha256=EXE_SHA256,
                image_base=process.base, modules=[])


def live_record(pid, own, limits, *, expected_creation=None):
    from game_live_backend import ProfileProcess

    confirmation = limits.get('confirmation',False)
    with ProfileProcess(pid,own) as process:
        return record(own,limits,lambda:live_identity(process),lambda:capture_pair(process,confirmation=confirmation),
                      lambda:verify_originals(process,confirmation=confirmation),
                      expected_creation=expected_creation)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='operation', required=True)
    plan = commands.add_parser('plan', help='Validate options without process access or output')
    capture = commands.add_parser('record', help='Read one explicit existing Windows process')
    saved = commands.add_parser('report', help='Replay one saved trace without opening a game')
    for command in (plan,capture):
        command.add_argument('--samples', type=int, default=2)
        command.add_argument('--timeout', type=float, default=30)
        command.add_argument('--interval', type=float, default=.25)
        command.add_argument('--enabled', action='store_true', help='Require the observed enabled phase and advancing stored count')
        command.add_argument('--confirmation', action='store_true', help='Select the separate Sky2 Continue confirmation storage')
    capture.add_argument('--pid', type=int, required=True)
    capture.add_argument('--creation-filetime', type=int)
    capture.add_argument('--output', type=Path, required=True)
    saved.add_argument('receipt', type=Path)
    args = parser.parse_args()
    try:
        own = profile()
        if args.operation == 'report':
            require(args.receipt.is_file(), 'A regular saved title observation receipt is required')
            data, sha = load(args.receipt,limit=MAX_BYTES)
            print(json.dumps(dict(status='passed', game='sky2', receipt_sha256=sha, summary=audit(data,own))))
            return 0
        limits = options(args.samples,args.timeout,args.interval,args.enabled,args.confirmation)
        if args.operation == 'plan':
            print(json.dumps(dict(status='planned', game='sky2', options=limits, executable_sha256=EXE_SHA256,
                                  requires_no_fdkss_module=True, scope=CONFIRMATION_SCOPE if args.confirmation else SCOPE)))
            return 0
        require(sys.platform == 'win32' and uint(args.pid), 'Windows and positive bounded PID required')
        require(args.creation_filetime is None or uint(args.creation_filetime,0xffffffffffffffff), 'Invalid expected creation identity')
        from prepare_passive_game_tests import output_preflight

        output_preflight(args.output)
        data = live_record(args.pid,own,limits,expected_creation=args.creation_filetime)
        raw = (json.dumps(data,indent=2,allow_nan=False)+'\n').encode('utf8')
        require(len(raw) <= MAX_BYTES, 'Title observation exceeds receipt limit')
        with args.output.open('xb') as stream:
            stream.write(raw)
        print(json.dumps({key:data[key] for key in ('status','game','seconds','summary','error') if key in data}))
        return 0 if data['status'] in ('recorded','condition-met') else 1
    except (OSError,ValueError,TypeError,KeyError,OverflowError,IndexError) as error:
        print(json.dumps(dict(status='refused', reason=str(error)[:256])))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
