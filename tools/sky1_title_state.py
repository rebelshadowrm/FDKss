"""Copy the pinned Sky 1 title record from one existing Windows process."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from live_actor_query_report import uint
from sky2_title_state import scalar, typed, user_pointer


FORMAT = 'fdkss.sky1-title-state'
EXE = 'sora_1st.exe'
BUILD = '4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf'
ROOT = 0x8fef78
MANAGER = (0x7f1398, '.?AVManager@fieldmap@sora@@')
CONTROLLER_SLOT = 0x6e8
CALLBACKS = (0x410a60, 0x410f00, 0x4117e0)
RECORDS, RECORD_SIZE, RECORD_COUNT, ACTIVE = 0xe8, 12, 4, 0x11c
STATE_COUNT, MAX_FRAME = 28, 0x7ffffff8
MENU_SLOT = 0x148
TOP_MENU = (0x7fdce0, '.?AVTopMenu@title@sora@@')
ORIGINALS = (
    (0x23ca00, 0x700, '4fb6d6c599164350c1038f792dc2fed3075e54b725489cd013230535a0ebfe60'),
    (0x238200, 0x56a, '21ec7f4efbf9707f865e1178c4c0bc901555ce6716046d846b5dc8dd1eead6fa'),
    (0x410200, 0x258, '56c4b43103ea98a159622bdcb091f62a0db461c1d8fa7bffb264b86b4cd94012'),
    (0x410a60, 0x498, '79bcf6108b5d5599e81565b7c5b3bcdc67906ead8b614fb66f769bd66c5474eb'),
)


def valid_record(index, state_id, requested, frames):
    return (all(type(value) is int for value in (index, state_id, requested, frames)) and
            0 <= index < RECORD_COUNT and -1 <= state_id < STATE_COUNT and
            -1 <= requested < STATE_COUNT and 0 <= frames <= MAX_FRAME)


def advances(previous, current):
    return (all(previous[key] == current[key] for key in ('record_index', 'state_id', 'requested_state_id'))
            and previous['frame_count'] < current['frame_count'])


def capture_from(process):
    manager = process.pointer(process.base + ROOT)
    if not manager:
        return (manager,), 'manager-absent', None
    if not typed(process, manager, MANAGER):
        return (manager,), 'manager-type-unavailable', None
    controller = process.pointer(manager + CONTROLLER_SLOT)
    anchors = manager, controller
    if not controller:
        return anchors, 'controller-absent', None
    if not user_pointer(controller) or process.pointer(controller) != controller:
        return anchors, 'controller-contract-unavailable', None
    callbacks = struct.unpack('<3Q', process.read(controller + 0x20, 24))
    if callbacks != tuple(process.base + entry for entry in CALLBACKS):
        return anchors, 'controller-contract-unavailable', None
    index = scalar(process, controller + ACTIVE, '<i')
    if not 0 <= index < RECORD_COUNT:
        return anchors, 'record-index-out-of-range', None
    state_id, requested, frames = struct.unpack('<3i', process.read(controller + RECORDS + index * RECORD_SIZE, RECORD_SIZE))
    if not valid_record(index, state_id, requested, frames):
        return anchors, 'record-values-out-of-range', None
    menu = process.pointer(controller + MENU_SLOT)
    if menu and not typed(process, menu, TOP_MENU):
        return (*anchors, menu), 'menu-type-unavailable', None
    return (*anchors, menu), 'observed', dict(record_index=index, state_id=state_id, requested_state_id=requested,
                                             frame_count=frames, top_menu=bool(menu), atomic=False)


def capture_pair(process):
    try:
        before = capture_from(process)
        after = capture_from(process)
    except OSError:
        return dict(state='unreadable', snapshot=None)
    if before != after:
        return dict(state='transition', snapshot=None)
    _, state, snapshot = after
    return dict(state=state, snapshot=snapshot)


def verify_originals(process):
    for rva, size, expected in ORIGINALS:
        start = process.base + rva
        if (not process.in_executable_image(start, process.base)
                or not process.in_executable_image(start + size - 1, process.base)
                or hashlib.sha256(process.read(start, size)).hexdigest() != expected):
            raise ValueError(f'Original Sky 1 title range differs at {rva:#x}')


def live_identity(process):
    import ctypes as C
    from windows_process import kernel

    kernel.GetProcessTimes.argtypes = [C.c_void_p] + [C.POINTER(C.c_uint64)] * 4
    times = [C.c_uint64() for _ in range(4)]
    if not kernel.GetProcessTimes(process.handle, *[C.byref(value) for value in times]):
        raise C.WinError(C.get_last_error())
    modules = process._modules()
    path = process.path.resolve()
    images = [module for module in modules if Path(module['path']).resolve() == path]
    if (not times[0].value or times[1].value or len(images) != 1 or images[0]['base'] != process.base
            or any(module['name'].lower() == 'fdkss.dll' for module in modules)):
        raise ValueError('Process, executable mapping or unmodified observation scope changed')
    return dict(pid=process.pid, creation_filetime=times[0].value, sha256=BUILD)


def inspect_process(pid, expected_creation=None):
    from windows_process import Process

    with Process(pid) as process:
        if process.path.name.lower() != EXE or hashlib.sha256(process.path.read_bytes()).hexdigest() != BUILD:
            raise ValueError('Unrecognized Sky 1 executable')
        identity = live_identity(process)
        if expected_creation is not None and identity['creation_filetime'] != expected_creation:
            raise ValueError('Process creation identity changed')
        verify_originals(process)
        observation = capture_pair(process)
        verify_originals(process)
        if live_identity(process) != identity:
            raise ValueError('Process identity changed during observation')
    return dict(format=FORMAT, version=1, game='sky1', identity=identity, **observation)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True, help='ID of an existing, unattached Sky 1 process')
    parser.add_argument('--creation-filetime', type=int, help='Expected Windows creation identity')
    args = parser.parse_args()
    if sys.platform != 'win32' or not uint(args.pid):
        parser.error('Windows and a positive bounded process ID are required')
    if args.creation_filetime is not None and not uint(args.creation_filetime, 0xffffffffffffffff):
        parser.error('Invalid process creation identity')
    try:
        print(json.dumps(inspect_process(args.pid, args.creation_filetime)))
        return 0
    except (OSError, ValueError) as error:
        print(json.dumps(dict(status='refused', error=str(error))), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
