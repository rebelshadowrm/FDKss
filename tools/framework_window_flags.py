"""Copy pinned Framework window bytes from an existing game without window operations."""
import argparse
import hashlib
import json
from pathlib import Path

from application_state import ObservationTransition
from verify_framework_restoration import PROFILES as FRAME_PROFILES


EXECUTABLES = {
    'sky1': 'sora_1st.exe', 'sky2': 'sora_2nd.exe', 'ysx': 'ysx.exe', 'ysxpn': 'ysx_pn.exe',
    'daybreak1': 'kuro.exe', 'daybreak2': 'kuro2.exe', 'kyoto': 'kyoto_xanadu.exe', 'horizon': 'kai.exe',
}
SKY = {
    'sky1': ('4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf', 0x8ff030, 0x802d80),
    'sky2': ('d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf', 0xc60ec0, 0xb1ad08),
}
CALLBACKS = {
    'sky1': (0x6975a0, 2523, '126a265e6035959414bd59125d352410f8b7f97abfa2d0970f484dcd4da22cd8'),
    'sky2': (0x7c6de0, 2611, 'c98b61ed3b96be1eb60863c60418bd9a95c499d307a66ebf034e9652c2333ba3'),
    'kyoto': (0x6e5ad0, 2539, '40b3d9c77a384dcbd065528cf23438da6a5e189df6d07ff0347b9d5f548105b9'),
}
SCOPE = 'Non-atomic stored Framework bytes. OS window state, frame completion and rendering require separate evidence.'


def binding(profile):
    game = profile.get('id')
    executable = EXECUTABLES.get(game)
    if not executable or profile.get('executable') != executable or profile.get('verified_core_adapter') is not True:
        raise ValueError('No exact Framework window-byte profile')
    fields, proofs = {}, []
    if game in SKY:
        digest, root, table = SKY[game]
    else:
        frame = FRAME_PROFILES[executable]
        digest, root, table = (frame[key] for key in ('sha256', 'root', 'table'))
        fields.update(frame_gate_09=9, frame_gate_0c=0xc)
        proofs.append(('frame', frame['frame'], frame['body_bytes'], frame['body_hash']))
    if profile.get('sha256') != digest:
        raise ValueError('Unknown executable for Framework window-byte profile')
    if game in CALLBACKS:
        fields['wm_size_cache_0b'] = 0xb
        proofs.append(('window_callback', *CALLBACKS[game]))
    return dict(game=game, executable=executable, sha256=digest, root=root, table=table, fields=fields, proofs=proofs)


def plan(profile):
    own = binding(profile)
    return dict(format='fdkss.framework-window-flags-plan', version=1, game=own['game'], executable=own['executable'],
                executable_sha256=own['sha256'], framework_root_rva=hex(own['root']),
                framework_table_rva=hex(own['table']), fields={name: hex(at) for name, at in own['fields'].items()},
                originals=[dict(role=role, rva=hex(rva), bytes=size, sha256=digest) for role, rva, size, digest in own['proofs']],
                scope=SCOPE)


def read(process, own):
    base = process.base
    slot, table = base + own['root'], base + own['table']

    def verify_originals():
        for role, address, size, digest in own['proofs']:
            code = process.read(base + address, size)
            if len(code) != size or hashlib.sha256(code).hexdigest() != digest:
                raise ValueError(f'Exact original {role} body differs')

    def values(root):
        result = {}
        for name, address in own['fields'].items():
            raw = process.read(root + address, 1)
            if len(raw) != 1:
                raise ValueError('Incomplete Framework window-byte read')
            result[name] = raw[0]
        return result

    verify_originals()
    root = process.pointer(slot)
    if not root or process.pointer(root) != table:
        raise ValueError('Framework root or table differs from the pinned layout')
    first, second = values(root), values(root)
    if first != second or process.pointer(slot) != root or process.pointer(root) != table:
        raise ObservationTransition('Framework window bytes or receiver changed during copy')
    verify_originals()
    return dict(values=first, atomic=False)


def capture(pid, profile):
    own = binding(profile)
    if type(pid) is not int or not 0 < pid <= 0xffffffff:
        raise ValueError('A positive bounded PID is required')
    from game_live_backend import ProfileProcess
    from runtime_status import opened_process_identity, process_identity

    with ProfileProcess(pid, profile) as process:
        before = opened_process_identity(process, profile)
        sample = read(process, own)
    if process_identity(pid, profile) != before:
        raise ObservationTransition('Process or FDKss module identity changed during copy')
    return dict(format='fdkss.framework-window-flags', version=1, game=own['game'], identity=before, **sample, scope=SCOPE)


def main():
    from run_game_tests import select_profile

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', required=True, choices=EXECUTABLES)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--plan', action='store_true', help='show the pinned read plan without opening a process')
    mode.add_argument('--pid', type=int, help='read an explicitly selected existing game process')
    parser.add_argument('--output', type=Path, help='write a new JSON file')
    args = parser.parse_args()
    try:
        if args.output and args.output.exists():
            raise ValueError('Output already exists')
        profile = select_profile(args.game, 'core-lifecycle')
        result = plan(profile) if args.plan else capture(args.pid, profile)
        output = json.dumps(result, indent=2) + '\n'
        if args.output:
            with args.output.open('x', encoding='utf-8') as stream:
                stream.write(output)
        else:
            print(output, end='')
    except (OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
