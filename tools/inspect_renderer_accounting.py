"""Read one or more pinned renderer accounting qwords or audit a saved receipt."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
import sys
import time

from game_process_resources import check_identity, check_selection
from inspect_job_manager import check_sample_window, series_limits
from live_actor_query_report import digest, fields, load, require
from passive_game_report import equal, regular, timestamp
from prepare_passive_game_tests import output_preflight
from run_game_tests import select_profile


FORMAT = 'fdkss.renderer-accounting'
SCOPE = 'Non-atomic raw renderer accounting qword from an explicitly selected process'
TRIPLET_SCOPE = 'Non-atomic three-qword renderer accounting copy from an explicitly selected process'
PROFILE_FILE = Path(__file__).with_name('renderer_accounting_profiles.json')
TRIPLET_PROFILE_FILE = Path(__file__).with_name('renderer_accounting_triplet_profiles.json')
MAX_ADDRESS = 0x7fffffffffff
BASE_ROLES = {'startup', 'base-constructor', 'counter-producer'}
HORIZON_ROLES = {'derived-constructor', 'counter-selector', 'counter-copy'}
SERIES_LABEL = 'renderer accounting'


def binding(profile, *, qwords=1):
    require(type(qwords) is int and qwords in (1, 3), 'Renderer accounting requires one or three qwords')
    registry, _ = load(PROFILE_FILE, limit=64 * 1024)
    fields(registry, 'version profiles')
    require(type(registry['version']) is int and registry['version'] == 1 and isinstance(registry['profiles'], dict),
            'Unsupported renderer profile registry')
    own = registry['profiles'].get(profile['id'])
    fields(own, 'executable sha256 image_bytes root_rva primary_table_rva counter_offset renderer_bytes originals')
    require(own['sha256'] == profile['sha256'] and own['executable'] == profile['executable'],
            'Unsupported renderer executable identity')
    image_size, extent = own['image_bytes'], own['renderer_bytes']
    require(type(image_size) is int and 8 <= image_size <= 128 * 1024 * 1024 and
            type(extent) is int and 8 <= extent <= 16 * 1024 * 1024, 'Invalid pinned image or renderer extent')
    root, table, offset = (int(own[key], 16) for key in ('root_rva', 'primary_table_rva', 'counter_offset'))
    require(0 < root <= image_size - 8 and 0 < table <= image_size - 8 and 0 < offset <= extent - 8 and
            not any(address % 8 for address in (root, table, offset)), 'Unaligned or out-of-range renderer field')
    expected = BASE_ROLES | HORIZON_ROLES if profile['id'] == 'horizon' else BASE_ROLES
    originals = own['originals']
    require(isinstance(originals, list) and len(originals) == len(expected), 'Invalid number of original renderer spans')
    for row in originals:
        fields(row, 'role rva bytes sha256')
        at, size = int(row['rva'], 16), row['bytes']
        require(row['role'] in expected and type(size) is int and 1 <= size <= 1024 * 1024 and
                0 < at <= image_size - size and digest(row['sha256']), 'Invalid original renderer span')
    require({row['role'] for row in originals} == expected, 'Original renderer span roles differ')
    if qwords == 1:
        return own
    return triplet_binding(profile, own, image_size, offset, extent)


def triplet_binding(profile, own, image_size, offset, extent):
    registry, _ = load(TRIPLET_PROFILE_FILE, limit=64 * 1024)
    fields(registry, 'version profiles')
    require(type(registry['version']) is int and registry['version'] == 1 and isinstance(registry['profiles'], dict),
            'Unsupported renderer triplet profile registry')
    selected = registry['profiles'].get(profile['id'])
    fields(selected, 'executable_sha256 counter_offset copy')
    require(selected['executable_sha256'] == own['sha256'] and selected['counter_offset'] == own['counter_offset']
            and offset <= extent - 24, 'Renderer triplet executable pin or extent differs')
    copy = selected['copy']
    fields(copy, 'role rva bytes sha256')
    at, size = int(copy['rva'], 16), copy['bytes']
    require(copy['role'] == 'counter-copy' and type(size) is int and 1 <= size <= 512 and
            0 < at <= image_size - size and digest(copy['sha256']), 'Invalid original renderer copy span')
    originals = own['originals']
    existing = next((row for row in originals if row['role'] == 'counter-copy'), None)
    if existing is not None:
        require(equal(existing, copy), 'Renderer copy pins disagree')
    else:
        originals = [*originals, copy]
    return dict(own, qword_count=3, originals=originals)


def verify_originals(process, own):
    base = process.base
    for pin in own['originals']:
        at, size = base + int(pin['rva'], 16), pin['bytes']
        require(process.in_executable_image(at, base) and process.in_executable_image(at + size - 1, base),
                f'Pinned renderer span is outside executable image for {pin["role"]}')
        data = process.read(at, size)
        require(len(data) == size and hashlib.sha256(data).hexdigest() == pin['sha256'],
                f'Original renderer body differs for {pin["role"]}')


@contextmanager
def checked_renderer(process, own, *, expected_root=None):
    base = process.base
    require(type(base) is int and 0 < base <= MAX_ADDRESS - own['image_bytes'], 'Invalid renderer image base')
    slot = base + int(own['root_rva'], 16)
    table = base + int(own['primary_table_rva'], 16)
    verify_originals(process, own)
    root = process.pointer(slot)
    require(type(root) is int and 0x10000 <= root <= MAX_ADDRESS - own['renderer_bytes'] and
            root % 8 == 0 and process.pointer(root) == table, 'Renderer root or primary table differs')
    require(expected_root is None or root == expected_root, 'Renderer root changed between samples')
    yield root
    require(process.pointer(slot) == root and process.pointer(root) == table, 'Renderer root or table changed during copy')
    verify_originals(process, own)


def read_accounting(process, own, *, expected_root=None):
    offset, count = int(own['counter_offset'], 16), own.get('qword_count', 1)
    require(type(count) is int and count in (1, 3) and 0 < offset <= own['renderer_bytes'] - count * 8,
            'Renderer accounting copy leaves the selected extent')
    with checked_renderer(process, own, expected_root=expected_root) as root:
        address, size = root + offset, count * 8
        first, second = process.read(address, size), process.read(address, size)
        raw_scope = 'qword' if size == 8 else '24-byte span'
        require(len(first) == size and len(second) == size and first == second,
                f'Renderer accounting {raw_scope} changed or was unreadable')
    return first.hex()


def read_qword(process, own, *, expected_root=None):
    require(own.get('qword_count', 1) == 1, 'Single-qword reader requires a single-qword profile')
    return read_accounting(process, own, expected_root=expected_root)


@contextmanager
def open_selected_process(profile, own, pid, creation_filetime):
    from game_live_backend import ProfileProcess
    from runtime_status import opened_process_identity

    check_selection(pid, creation_filetime)
    try:
        selected = ProfileProcess(pid, profile)
    except StopIteration as error:
        raise ValueError('Renderer executable module is unavailable') from error
    with selected as process:
        before = opened_process_identity(process, profile)
        check_identity(before, profile, pid, creation_filetime)
        image = PureWindowsPath(before['path'])
        images = [module for module in process.modules if PureWindowsPath(module['path']) == image]
        require(len(images) == 1 and (images[0]['base'], images[0]['size']) ==
                (process.base, own['image_bytes']), 'Renderer executable module extent differs')
        yield process, before


def recheck_identity(profile, before, *, own=None):
    if own is None:
        from runtime_status import process_identity
        after = process_identity(before['pid'], profile)
        check_identity(after, profile, before['pid'], before['creation_filetime'])
    else:
        with open_selected_process(profile, own, before['pid'], before['creation_filetime']) as (_, after):
            pass
    require(equal(before, after), 'Process image or FDKss module changed during renderer copy')
    return after


def utc():
    return datetime.now(timezone.utc).isoformat()


def capture(profile, own, pid, creation_filetime):
    triplet = own.get('qword_count') == 3
    with open_selected_process(profile, own, pid, creation_filetime) as (process, before):
        copied = read_accounting(process, own)
    after = recheck_identity(profile, before)
    return dict(format=FORMAT, version=3 if triplet else 1, scope=TRIPLET_SCOPE if triplet else SCOPE,
                game=profile['id'], identity_before=before, identity_after=after,
                observed_utc=utc(), accounting_le_hex=copied)


def capture_series(profile, own, pid, creation_filetime, limits, *, clock=time.monotonic_ns, sleep=time.sleep):
    triplet = own.get('qword_count') == 3
    result = dict(format=FORMAT, version=4 if triplet else 2, scope=TRIPLET_SCOPE if triplet else SCOPE,
                  game=profile['id'])
    return collect_series(profile, own, pid, creation_filetime, limits, result, read_accounting, 'accounting_le_hex',
                          label=SERIES_LABEL, clock=clock, sleep=sleep)


def collect_series(profile, own, pid, creation_filetime, limits, result, read, raw_field, *,
                   label, clock, sleep):
    limits = series_limits(limits['sample_count'], limits['interval_ms'], label=label)
    rows = []
    result.update(status='running', limits=limits, identity_before=None, identity_after=None,
                  started_utc=utc(), completed_utc=None, samples=rows)
    try:
        with open_selected_process(profile, own, pid, creation_filetime) as (process, before):
            result['identity_before'] = before
            origin = clock()
            expected_root = process.pointer(process.base + int(own['root_rva'], 16))
            for index in range(limits['sample_count']):
                if index:
                    sleep(limits['interval_ms'] / 1000)
                began = clock() - origin
                previous = rows[-1]['ended_ns'] if rows else None
                check_sample_window(began, began, previous, limits, label=label)
                raw = read(process, own, expected_root=expected_root)
                ended = clock() - origin
                check_sample_window(began, ended, previous, limits, label=label)
                rows.append(dict(began_ns=began, ended_ns=ended, **{raw_field: raw}))
        result['identity_after'] = recheck_identity(profile, before, own=own)
        result['status'] = 'recorded'
    except (OSError, ValueError, KeyboardInterrupt) as error:
        status = 'interrupted' if isinstance(error, KeyboardInterrupt) else 'timed-out' if isinstance(error, TimeoutError) else 'refused'
        result.update(status=status, error=dict(type=type(error).__name__, message=str(error)[:512]))
    result['completed_utc'] = utc()
    return result


def receipt_scope(receipt, version):
    triplet = version in (3, 4)
    require(receipt['format'] == FORMAT and type(receipt['version']) is int and receipt['version'] == version and
            receipt['scope'] == (TRIPLET_SCOPE if triplet else SCOPE), 'Unsupported renderer receipt format')
    profile = select_profile(receipt['game'], 'core-lifecycle')
    binding(profile, qwords=3 if triplet else 1)
    before, after = receipt['identity_before'], receipt['identity_after']
    check_identity(before, profile, before['pid'], before['creation_filetime'])
    check_identity(after, profile, before['pid'], before['creation_filetime'])
    require(equal(before, after), 'Recorded process image or FDKss module changed')
    return dict(status='passed', game=profile['id'], scope=receipt['scope'], attachment_observed=bool(before['modules']))


def qword(raw):
    require(isinstance(raw, str) and re.fullmatch('[0-9a-f]{16}', raw) is not None, 'Invalid raw renderer accounting qword')
    return int.from_bytes(bytes.fromhex(raw), 'little')


def triplet_values(raw):
    require(isinstance(raw, str) and re.fullmatch('[0-9a-f]{48}', raw) is not None,
            'Invalid raw renderer accounting triplet')
    return [qword(raw[at:at + 16]) for at in (0, 16, 32)]


def summarize_series(receipt):
    require(receipt.get('status') == 'recorded', 'Expected a complete renderer accounting series')
    fields(receipt, 'format version scope game identity_before identity_after status limits started_utc completed_utc samples')
    triplet = receipt['version'] == 4
    result = receipt_scope(receipt, 4 if triplet else 2)
    start, end = (receipt[key] for key in ('started_utc', 'completed_utc'))
    timestamp(start)
    timestamp(end)
    require(datetime.fromisoformat(start) <= datetime.fromisoformat(end), 'Recorded renderer series UTC bounds regressed')
    limits = receipt['limits']
    fields(limits, 'sample_count interval_ms maximum_elapsed_ms')
    require(equal(limits, series_limits(limits['sample_count'], limits['interval_ms'], label=SERIES_LABEL)),
            'Recorded renderer series limits differ')
    rows = receipt['samples']
    require(isinstance(rows, list) and len(rows) == limits['sample_count'], 'Recorded renderer sample count differs')
    parse = triplet_values if triplet else qword
    values = []
    previous = None
    for row in rows:
        fields(row, 'began_ns ended_ns accounting_le_hex')
        check_sample_window(row['began_ns'], row['ended_ns'], previous, limits, label=SERIES_LABEL)
        values.append(parse(row['accounting_le_hex']))
        previous = row['ended_ns']
    result.update(sample_count=len(rows), elapsed_ns=previous - rows[0]['began_ns'])
    if triplet:
        result['accounting_uint64_ranges'] = [[min(column), max(column)] for column in zip(*values)]
    else:
        result['accounting_uint64_range'] = [min(values), max(values)]
    result['accounting_uint64_endpoints'] = [values[0], values[-1]]
    return result


def summarize(receipt):
    if isinstance(receipt, dict) and receipt.get('version') in (2, 4):
        return summarize_series(receipt)
    fields(receipt, 'format version scope game identity_before identity_after observed_utc accounting_le_hex')
    triplet = receipt['version'] == 3
    result = receipt_scope(receipt, 3 if triplet else 1)
    timestamp(receipt['observed_utc'])
    raw = receipt['accounting_le_hex']
    if triplet:
        return dict(result, accounting_le_hex=raw, accounting_uint64_values=triplet_values(raw))
    return dict(result, accounting_le_hex=raw, accounting_uint64=qword(raw))


def report(path):
    receipt, sha256 = load(regular(path), limit=64 * 1024)
    return dict(receipt=str(path), sha256=sha256, **summarize(receipt))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    for mode in ('plan', 'record'):
        options = modes.add_parser(mode)
        options.add_argument('--game', required=True)
        options.add_argument('--qwords', type=int, choices=(1, 3), default=1, help='read one qword or the three verified adjacent qwords')
        options.add_argument('--samples', type=int, help='select a bounded series on one process handle')
        options.add_argument('--interval-ms', type=int, help='minimum spacing for a series, default 100 ms')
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
        else:
            profile = select_profile(args.game, 'core-lifecycle')
            own = binding(profile, qwords=args.qwords)
            require(args.samples is not None or args.interval_ms is None, '--interval-ms requires --samples')
            limits = (series_limits(args.samples, 100 if args.interval_ms is None else args.interval_ms, label=SERIES_LABEL)
                      if args.samples is not None else None)
            if args.mode == 'plan':
                result = dict(status='planned', game=profile['id'], scope=TRIPLET_SCOPE if args.qwords == 3 else SCOPE, **own)
                if limits is not None:
                    result['series_limits'] = limits
            else:
                require(sys.platform == 'win32', 'Windows is required to read a process')
                check_selection(args.pid, args.creation_filetime)
                output = output_preflight(args.output)
                if limits is None:
                    receipt = capture(profile, own, args.pid, args.creation_filetime)
                else:
                    receipt = capture_series(profile, own, args.pid, args.creation_filetime, limits)
                if receipt.get('status', 'recorded') == 'recorded':
                    result = dict(receipt=str(output), **summarize(receipt))
                    result['status'] = 'recorded'
                else:
                    result = dict(receipt=str(output), status=receipt['status'], sample_count=len(receipt['samples']),
                                  error=receipt['error'])
                    exit_code = 1
                with output.open('x', encoding='utf8') as stream:
                    stream.write(json.dumps(receipt, indent=2, allow_nan=False) + '\n')
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as error:
        print(json.dumps(dict(status='refused', error=str(error)[:512])))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
