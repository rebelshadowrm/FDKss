"""Record the pinned renderer's CPU-side Present return counter or audit a saved series."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys
import time

from game_process_resources import check_identity, check_selection
from inspect_job_manager import check_sample_window, series_limits
import inspect_renderer_accounting as renderer
from live_actor_query_report import digest, fields, load, require
from passive_game_report import equal, regular, timestamp
from prepare_passive_game_tests import output_preflight
from run_game_tests import select_profile


FORMAT = 'fdkss.renderer-present'
SCOPE = 'Raw uint32 counter of the selected renderer Present return path'
PROFILE_FILE = Path(__file__).with_name('renderer_present_profiles.json')
LABEL = 'renderer Present'
COUNTER_BYTES = 4
COUNTER_MODULUS = 1 << (8 * COUNTER_BYTES)
PARTIAL = ('refused', 'timed-out', 'interrupted')


def binding(profile):
    base = renderer.binding(profile)
    registry, _ = load(PROFILE_FILE, limit=64 * 1024)
    fields(registry, 'version profiles')
    require(type(registry['version']) is int and registry['version'] == 1 and
            isinstance(registry['profiles'], dict), 'Unsupported renderer Present profile registry')
    selected = registry['profiles'].get(profile['id'])
    fields(selected, 'executable_sha256 counter_offset present_slot originals')
    require(selected['executable_sha256'] == base['sha256'], 'Renderer Present executable pin differs')
    image_size = base['image_bytes']
    offset = int(selected['counter_offset'], 16)
    slot = selected['present_slot']
    require(0 < offset <= base['renderer_bytes'] - COUNTER_BYTES and offset % COUNTER_BYTES == 0,
            'Invalid renderer Present counter field')
    require(type(slot) is int and 1 <= slot <= 63 and
            int(base['primary_table_rva'], 16) + 8 * slot <= image_size - 8,
            'Invalid renderer Present slot')
    spans = selected['originals']
    roles = ['present']
    if profile['id'] == 'horizon':
        roles.extend(('present-helper-1', 'present-helper-2'))
    require(isinstance(spans, list) and len(spans) == len(roles), 'Invalid number of original Present spans')
    for pin, role in zip(spans, roles):
        fields(pin, 'role rva bytes sha256')
        at, size = int(pin['rva'], 16), pin['bytes']
        require(pin['role'] == role and type(size) is int and 1 <= size <= 512 and
                0 < at <= image_size - size and digest(pin['sha256']), 'Invalid original Present span')
    return dict(base, present_slot=slot, present_rva=spans[0]['rva'], present_counter_offset=selected['counter_offset'],
                counter_bytes=COUNTER_BYTES, originals=[*base['originals'], *spans])


def read_counter(process, own, *, expected_root=None):
    with renderer.checked_renderer(process, own, expected_root=expected_root) as root:
        slot = process.base + int(own['primary_table_rva'], 16) + 8 * own['present_slot']
        entry = process.base + int(own['present_rva'], 16)
        require(process.pointer(slot) == entry, 'Renderer Present slot differs')
        address = root + int(own['present_counter_offset'], 16)
        first = process.read(address, COUNTER_BYTES)
        second = process.read(address, COUNTER_BYTES)
        require(len(first) == COUNTER_BYTES and first == second, 'Renderer Present counter changed or was unreadable')
        require(process.pointer(slot) == entry, 'Renderer Present slot changed during copy')
    return first.hex()


def capture_series(profile, own, pid, creation_filetime, limits, *, clock=time.monotonic_ns, sleep=time.sleep):
    result = dict(format=FORMAT, version=1, scope=SCOPE, game=profile['id'])
    return renderer.collect_series(profile, own, pid, creation_filetime, limits, result, read_counter, 'present_le_hex',
                                   label=LABEL, clock=clock, sleep=sleep)


def summarize(receipt):
    require(isinstance(receipt, dict), 'Expected a renderer Present receipt')
    status = receipt.get('status')
    require(status == 'recorded' or status in PARTIAL, 'Invalid renderer Present receipt status')
    keys = 'format version scope game status limits identity_before identity_after started_utc completed_utc samples'
    fields(receipt, keys if status == 'recorded' else keys + ' error')
    require(receipt['format'] == FORMAT and type(receipt['version']) is int and
            receipt['version'] == 1 and receipt['scope'] == SCOPE, 'Unsupported renderer Present receipt format')
    profile = select_profile(receipt['game'], 'core-lifecycle')
    binding(profile)
    start, end = receipt['started_utc'], receipt['completed_utc']
    timestamp(start)
    timestamp(end)
    require(datetime.fromisoformat(start) <= datetime.fromisoformat(end), 'Recorded Present series UTC bounds regressed')
    limits = receipt['limits']
    fields(limits, 'sample_count interval_ms maximum_elapsed_ms')
    require(equal(limits, series_limits(limits['sample_count'], limits['interval_ms'], label=LABEL)),
            'Recorded Present series limits differ')
    rows = receipt['samples']
    require(isinstance(rows, list) and len(rows) <= limits['sample_count'], 'Invalid recorded Present sample count')
    before, after = receipt['identity_before'], receipt['identity_after']
    if before is not None:
        require(isinstance(before, dict), 'Invalid recorded process identity')
        check_identity(before, profile, before['pid'], before['creation_filetime'])
    require(not rows or before is not None, 'Present series samples require a process identity')
    if status == 'recorded':
        require(before is not None and equal(before, after), 'Recorded process image or FDKss module changed')
        require(len(rows) == limits['sample_count'], 'Recorded Present sample count differs')
    else:
        require(after is None, 'Incomplete Present series has a final identity')
        error = receipt['error']
        fields(error, 'type message')
        require(isinstance(error['type'], str) and 0 < len(error['type']) <= 128 and
                isinstance(error['message'], str) and len(error['message']) <= 512, 'Invalid Present series failure')
        expected_status = {'KeyboardInterrupt': 'interrupted', 'TimeoutError': 'timed-out'}.get(error['type'], 'refused')
        require(status == expected_status, 'Present series failure status differs')
    values = []
    previous = None
    for row in rows:
        fields(row, 'began_ns ended_ns present_le_hex')
        check_sample_window(row['began_ns'], row['ended_ns'], previous, limits, label=LABEL)
        raw = row['present_le_hex']
        require(isinstance(raw, str) and re.fullmatch('[0-9a-f]{8}', raw) is not None,
                'Invalid raw renderer Present dword')
        values.append(int.from_bytes(bytes.fromhex(raw), 'little'))
        previous = row['ended_ns']
    result = dict(status='passed' if status == 'recorded' else status, game=profile['id'], scope=SCOPE,
                  attachment_observed=bool(before['modules']) if before else None, sample_count=len(rows),
                  present_uint32_samples=values)
    if status != 'recorded':
        return dict(result, error=receipt['error'])
    deltas = [(current - prior) % COUNTER_MODULUS for prior, current in zip(values, values[1:])]
    return dict(result, elapsed_ns=previous - rows[0]['began_ns'], present_uint32_deltas=deltas,
                observed_modulo_advance=sum(deltas), counter_changed=any(deltas))


def report(path):
    receipt, sha256 = load(regular(path), limit=64 * 1024)
    return dict(receipt=str(path), sha256=sha256, **summarize(receipt))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    for mode in ('plan', 'record'):
        options = modes.add_parser(mode)
        options.add_argument('--game', required=True)
        options.add_argument('--samples', type=int, default=4, help='samples per series, default 4')
        options.add_argument('--interval-ms', type=int, default=100, help='minimum spacing, default 100 ms')
        if mode == 'record':
            options.add_argument('--pid', required=True, type=int)
            options.add_argument('--creation-filetime', required=True, type=int)
            options.add_argument('--output', required=True, type=Path)
    modes.add_parser('report').add_argument('receipt', type=Path)
    args = parser.parse_args()
    exit_code = 0
    try:
        if args.mode == 'report':
            result = report(args.receipt)
            exit_code = 0 if result['status'] == 'passed' else 1
        else:
            profile = select_profile(args.game, 'core-lifecycle')
            own = binding(profile)
            limits = series_limits(args.samples, args.interval_ms, label=LABEL)
            if args.mode == 'plan':
                result = dict(status='planned', game=profile['id'], scope=SCOPE, series_limits=limits, **own)
            else:
                require(sys.platform == 'win32', 'Windows is required to read a process')
                check_selection(args.pid, args.creation_filetime)
                output = output_preflight(args.output)
                receipt = capture_series(profile, own, args.pid, args.creation_filetime, limits)
                result = dict(receipt=str(output), **summarize(receipt))
                result['status'] = receipt['status']
                exit_code = 0 if result['status'] == 'recorded' else 1
                with output.open('x', encoding='utf8') as stream:
                    stream.write(json.dumps(receipt, indent=2, allow_nan=False) + '\n')
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as error:
        print(json.dumps(dict(status='refused', error=str(error)[:512])))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
