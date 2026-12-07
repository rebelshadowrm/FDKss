"""Independent read-only application-state evidence for separately pinned builds.

This never follows a scene/Actor pointer or writes game memory. State IDs are
game-specific and are not a save-loading readiness predicate.
"""
import struct

YSX_SHA256 = '224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246'
PROFILES = {
    'ysx.exe': (YSX_SHA256, 0xc0fdb8, 0xc0ffb0, 0xa5a590),
    'ysx_pn.exe': ('34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e', 0xd2a280, 0xd2a4f0, 0xb3ebf0),
    'kuro.exe': ('089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a', 0x90d6b0, 0x90d5b0, 0x7b9c30),
    'kuro2.exe': ('2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27', 0xa7e630, 0xa7e530, 0x909450),
    'kyoto_xanadu.exe': ('3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610', 0xb6a340, 0xb6a1f0, 0xa08d18),
    'kai.exe': ('d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b', 0xd612b0, 0xd5fc60, 0xb18eb8),
}


class ObservationTransition(ValueError):
    pass


def decode(count, raw_id, after, indexed=False, slots=None, positions=4):
    if count != after:
        raise ObservationTransition('Application state stack changed during non-atomic copy')
    if indexed and not 0 <= count < positions:
        raise ValueError('Stack index outside verified inline records')
    if (not indexed and count == 0) or raw_id == -1:
        return None
    if not 0 <= raw_id < (slots if slots is not None else (8 if indexed else 12)):
        raise ValueError('Application state ID outside registered state slots')
    return dict(state_id=raw_id)


def profile_check(profile):
    binding = PROFILES.get(profile['executable'])
    if binding is None or profile['sha256'] != binding[0]:
        raise ValueError('No independently verified application-state profile')
    return binding


def capture_from(process, profile):
    binding = profile_check(profile)
    _, root_rva, storage_rva, table_rva = binding
    indexed = profile['executable'] in ('kuro.exe', 'kuro2.exe', 'kyoto_xanadu.exe', 'kai.exe')
    second = profile['executable'] == 'kuro2.exe'
    kyoto = profile['executable'] == 'kyoto_xanadu.exe'
    horizon = profile['executable'] == 'kai.exe'
    base = process.base
    root = process.pointer(base + root_rva)
    if root != base + storage_rva or process.pointer(root) != base + table_rva:
        raise ValueError('Independent static application identity differs')
    count_offset, state_offset, format = (0x178, 0x18c, '<I') if indexed else (0x470, 0x478, '<Q')
    if second: count_offset, state_offset = 0x168, 0x17c
    if kyoto: count_offset, state_offset = 0x248, 0x25c
    if horizon: count_offset, state_offset = 0x1b8, 0x1d4
    count = struct.unpack(format, process.read(root + count_offset, struct.calcsize(format)))[0]
    raw_id = struct.unpack('<i', process.read(root + state_offset, 4))[0]
    after = struct.unpack(format, process.read(root + count_offset, struct.calcsize(format)))[0]
    if process.pointer(base + root_rva) != root:
        raise ValueError('Independent application root changed')
    result = dict(snapshot=decode(count, raw_id, after, indexed, 6 if second or kyoto or horizon else None, 16 if kyoto else 4), raw_id=raw_id,
                  storage_kind='indexed-tracked' if indexed else 'deque', application_address=hex(root), atomic=False)
    result['stack_position' if indexed else 'stack_count'] = count
    return result


def capture(pid, profile):
    profile_check(profile)
    from game_live_backend import ProfileProcess
    with ProfileProcess(pid, profile) as process:
        return capture_from(process, profile)


def compare(before, api, after):
    # Sequential external observations bracket the owner-thread copy. Require
    # agreement in stable states; transitions must be sampled again read-only.
    if before['snapshot'] != after['snapshot']:
        raise ObservationTransition('Application state transitioned across observation')
    if api != before['snapshot']:
        raise AssertionError('Copied application state differs from independent memory')
