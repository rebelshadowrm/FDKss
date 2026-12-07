"""Read-only, fingerprinted global JobManager diagnostics for supported builds.

Copies scalar members only; never locks/calls the manager or follows job/Actor
pointers. Samples are non-atomic and do not approve ownership or safe handles.
"""
import argparse
import ctypes as C
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PureWindowsPath
import struct
import time

PROFILES = {
    'sora_1st.exe': dict(game='sky1', sha256='4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf',
                         image_size=0x981000, root=0x8ff020, table=0x8025d8, extent=0x150,
                         worker=0x487ca0, worker_mask=0x90, fixture='engine_global_jobs_sky1.json', worker_bytes=878,
                         worker_sha256='c8f951bc2a4b307c939c244fcda59996198acd534f95767741c25c99fd0d53de'),
    'sora_2nd.exe': dict(game='sky2', sha256='d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf',
                         image_size=0xcf0000, root=0xc60eb0, table=0xb1a550, extent=0x150,
                         worker=0x5b3040, worker_mask=0x90, fixture='engine_global_jobs_sky2.json', worker_bytes=878,
                         worker_sha256='23f3ab96c0f18b2fadaf3440b6fa0a063f2ce6239e0006f90ceaea97445fbdcb'),
    'ysx_pn.exe': dict(game='ysxpn', sha256='34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e',
                       image_size=0xf06000, root=0xe26968, table=0xb72508, extent=0x150,
                       worker=0x7a4c30, worker_mask=0x90, fixture='engine_global_jobs_pn.json', worker_bytes=953,
                       worker_sha256='494a3f78ec6ba971aa6b7a8b2bff2acafbf4e686b2aa5113ddc8a4b4b5cf1625'),
    'ysx.exe': dict(game='ysx', sha256='224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246',
                    image_size=0xdb0000, root=0xd0bbf8, table=0xa89240, extent=0x150,
                    worker=0x6f2e40, worker_mask=0x90, fixture='engine_global_jobs_ysx.json', worker_bytes=869,
                    worker_sha256='5d60edcd5522a52cc2e290807e1e19d69820960387ff1cdf337dab3fa7812834'),
    'kuro.exe': dict(game='daybreak1', sha256='089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a',
                     image_size=0x98e000, root=0x90edd8, table=0x7dd158, extent=0x150,
                     worker=0x3f7d60, worker_mask=0x90, fixture='engine_global_jobs_daybreak1.json', worker_bytes=864,
                     worker_sha256='6db733779c86c7679446be97154d605e08d825f055b40b7b8cafe58cebe413d5'),
    'kuro2.exe': dict(game='daybreak2', sha256='2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27',
                      image_size=0xb0e000, root=0xa7ebd0, table=0x93d9e0, extent=0x150,
                      worker=0x57d6b0, worker_mask=0x90, fixture='engine_global_jobs_daybreak2.json', worker_bytes=869,
                      worker_sha256='21e91028d70141f7b5675e7b23878bcbf03bfe3f63c8300bb68477f3ac44d14b'),
    'kyoto_xanadu.exe': dict(game='kyoto', sha256='3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610',
                             image_size=0xc01000, root=0xb6dd68, table=0xa3b4a8, extent=0x150,
                             worker=0x4ef610, worker_mask=0x90, fixture='engine_global_jobs_kyoto.json', worker_bytes=878,
                             worker_sha256='2bd919b3b59f325245c776f93ad651c264ffe326b0de38a8e34e7fb2a2a7b86a'),
    'kai.exe': dict(game='horizon', sha256='d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b',
                    image_size=0xe71000, root=0xd61430, table=0xb68a88, extent=0x190,
                    worker=0x67a850, worker_mask=0xd0, fixture='engine_global_jobs_horizon.json', worker_bytes=930,
                    worker_sha256='7b559bf70529860db48bab9afaadd9fd045dff70b16bccffcc847738b4c5c8d1'),
}
COMMON_MEMBERS = (('stop_byte_08', 0x8, '<B'), ('worker_count_18', 0x18, '<Q'),
                  ('free_item_count_48', 0x48, '<Q'), ('pending_group_count_60', 0x60, '<Q'))
SERIES_FORMAT = 'fdkss.job-manager-series'
SERIES_SCOPE = 'Non-atomic scalar JobManager samples on one pinned process'
NS_PER_MS = 1_000_000


def scalar_members(profile):
    mask = profile['worker_mask']
    return (*COMMON_MEMBERS, (f'worker_mask_{mask:02x}', mask, '<I'))


def plan(game):
    for executable, profile in PROFILES.items():
        if profile['game'] == game:
            return dict(status='planned', game=game, executable=executable, executable_sha256=profile['sha256'],
                        image_size=profile['image_size'], root_rva=hex(profile['root']), table_rva=hex(profile['table']),
                        manager_extent=profile['extent'], worker_rva=hex(profile['worker']), fixture=profile['fixture'],
                        worker_body=dict(bytes=profile['worker_bytes'], sha256=profile['worker_sha256']), fixture_required=False,
                        members={name: dict(offset=hex(at), bytes=struct.calcsize(fmt))
                                 for name, at, fmt in scalar_members(profile)},
                        scope='Read-only scalar diagnostic plan. Phase, receiver lifetime and safe handles are unverified.')
    raise ValueError('no pinned global-manager diagnostic profile')


def select_profile(identity):
    profile = PROFILES.get(PureWindowsPath(identity['path']).name.lower())
    if profile is None or identity.get('sha256') != profile['sha256']:
        raise ValueError('no pinned global-manager diagnostic profile')
    for key, limit in [('pid',0xffffffff), ('creation_filetime',0xffffffffffffffff),
                       ('image_base',0x7fffffffffff-profile['image_size'])]:
        if type(identity.get(key)) is not int or not 0 < identity[key] <= limit:
            raise ValueError('fresh bounded process identity required')
    return profile


def worker_original(fixture, profile):
    if fixture.get('executable_sha256') != profile['sha256']:
        raise ValueError('worker fixture build differs from diagnostic profile')
    rows = [r for r in fixture['fixtures'] if r['entry']==profile['worker']]
    if len(rows)!=1 or rows[0]['function']['walk']['complete_static_walk'] is not True:
        raise ValueError('complete original worker evidence required')
    fn = rows[0]['function']
    code = bytes.fromhex(fn['code_hex'])
    walk = fn['walk']
    if (int(walk['function_rva'],16)!=profile['worker'] or int(walk['end_rva'],16)!=profile['worker']+len(code) or
            len(code)!=profile['worker_bytes'] or walk['body_sha256']!=profile['worker_sha256'] or
            hashlib.sha256(code).hexdigest()!=profile['worker_sha256']):
        raise ValueError('original worker bytes disagree with identity')
    return code


def executable_worker(executable, profile):
    import pefile

    data = executable.read_bytes()
    if hashlib.sha256(data).hexdigest() != profile['sha256']:
        raise ValueError('executable changed since identity observation')
    pe = pefile.PE(data=data, fast_load=True)
    if (pe.FILE_HEADER.Machine, pe.OPTIONAL_HEADER.Magic, pe.OPTIONAL_HEADER.SizeOfImage) != (0x8664, 0x20b, profile['image_size']):
        raise ValueError('PE image layout changed')
    start = profile['worker']
    size = profile['worker_bytes']
    section = pe.get_section_by_rva(start)
    if (not 1 <= size <= 4096 or section is None or not section.Characteristics & 0x20000000 or
            not section.VirtualAddress <= start < start + size <=
            section.VirtualAddress + min(section.Misc_VirtualSize, section.SizeOfRawData)):
        raise ValueError('Pinned worker span leaves the file-backed executable section')
    code = pe.get_data(start, size)
    if len(code) != size or hashlib.sha256(code).hexdigest() != profile['worker_sha256']:
        raise ValueError('Pinned worker bytes differ from the executable')
    return code


def sample_manager(read, base, profile):
    root = base+profile['root']
    manager = struct.unpack('<Q',read(root,8))[0]
    if not 0 < manager <= 0x7fffffffffff-profile['extent']:
        raise ValueError('global manager absent or outside user address range')
    raw = read(manager,profile['extent'])
    if len(raw)!=profile['extent'] or struct.unpack_from('<Q',raw)[0]!=base+profile['table']:
        raise ValueError('global manager table/extent does not match profile')
    if struct.unpack('<Q',read(root,8))[0]!=manager or struct.unpack('<Q',read(manager,8))[0]!=base+profile['table']:
        raise ValueError('global manager changed across non-atomic sample')
    return dict(manager=manager, table=base+profile['table'],
                raw_members={name: struct.unpack_from(fmt, raw, at)[0] for name, at, fmt in scalar_members(profile)},
                non_atomic=True, root_and_table_rechecked=True,
                lifetime_verified=False, same_address_reuse_excluded=False,
                phase_synchronization_verified=False, runtime_profile_accepted=False)


def sample_with_original_worker(read, base, profile, original):
    address = base + profile['worker']
    if read(address, len(original)) != original:
        raise ValueError('Complete original worker body differs in the process')
    result = sample_manager(read, base, profile)
    if read(address, len(original)) != original:
        raise ValueError('Complete original worker body changed during sampling')
    return result


def series_limits(samples, interval_ms, *, label='JobManager'):
    if type(samples) is not int or not 2 <= samples <= 32:
        raise ValueError(f'A {label} series needs 2..32 samples')
    if type(interval_ms) is not int or not 25 <= interval_ms <= 1000 or (samples - 1) * interval_ms > 10_000:
        raise ValueError('Sample spacing must be 25..1000 ms and the requested series at most 10 seconds')
    return dict(sample_count=samples, interval_ms=interval_ms, maximum_elapsed_ms=(samples - 1) * interval_ms + 1000)


def attachment_pin(modules):
    if not isinstance(modules, list) or len(modules) > 16:
        raise ValueError('Invalid bounded attachment observations')
    for module in modules:
        if (not isinstance(module, dict) or set(module) != {'name', 'path', 'base', 'size', 'sha256'} or
                type(module['name']) is not str or module['name'].lower() != 'fdkss.dll' or
                type(module['path']) is not str or not module['path'] or
                type(module['base']) is not int or type(module['size']) is not int or
                not 0 < module['base'] < module['base'] + module['size'] <= 0x7fffffffffff or
                type(module['sha256']) is not str or len(module['sha256']) != 64 or
                any(char not in '0123456789abcdef' for char in module['sha256'])):
            raise ValueError('Invalid observed FDKss module pin')
    if len({module['base'] for module in modules}) != len(modules):
        raise ValueError('Duplicate observed FDKss module base')
    return sorted(modules, key=lambda module: module['base'])


def check_sample_window(began, ended, previous, limits, *, label='JobManager'):
    if type(began) is not int or type(ended) is not int or not 0 <= began <= ended:
        raise ValueError(f'Invalid {label} sample clock')
    if ended > limits['maximum_elapsed_ms'] * NS_PER_MS:
        raise TimeoutError(f'{label} series exceeded its deadline')
    if previous is not None and began - previous < limits['interval_ms'] * NS_PER_MS:
        raise ValueError(f'{label} sample spacing is shorter than requested')


def record_series(read, identity, profile, original, limits, modules, recheck, *, clock=time.monotonic_ns, sleep=time.sleep):
    limits = series_limits(limits['sample_count'], limits['interval_ms'])
    base = identity['image_base']
    attachments = attachment_pin(modules)
    rows = []
    result = dict(format=SERIES_FORMAT, version=1, scope=SERIES_SCOPE, game=profile['game'], status='running',
                  identity={key: identity[key] for key in ('pid', 'creation_filetime', 'path', 'sha256', 'image_base')},
                  worker_body=dict(rva=hex(profile['worker']), bytes=profile['worker_bytes'], sha256=profile['worker_sha256']),
                  started_utc=datetime.now(timezone.utc).isoformat(), completed_utc=None, limits=limits,
                  manager=None, table=base + profile['table'], attachments_before=attachments,
                  attachments_after=None, samples=rows)
    origin = clock()
    try:
        for index in range(limits['sample_count']):
            if index:
                sleep(limits['interval_ms'] / 1000)
            began = clock() - origin
            previous = rows[-1]['ended_ns'] if rows else None
            check_sample_window(began, began, previous, limits)
            snapshot = sample_with_original_worker(read, base, profile, original)
            ended = clock() - origin
            check_sample_window(began, ended, previous, limits)
            if rows and snapshot['manager'] != result['manager']:
                raise ValueError('Global manager changed between samples')
            result['manager'] = snapshot['manager']
            rows.append(dict(began_ns=began, ended_ns=ended, raw_members=snapshot['raw_members']))
        result['attachments_after'] = attachment_pin(recheck())
        if result['attachments_after'] != attachments:
            raise ValueError('Observed FDKss modules changed during the series')
        result['status'] = 'recorded'
    except (OSError, ValueError, struct.error, KeyboardInterrupt) as error:
        status = 'interrupted' if isinstance(error, KeyboardInterrupt) else 'timed-out' if isinstance(error, TimeoutError) else 'refused'
        result.update(status=status, error=dict(type=type(error).__name__, message=str(error)[:512]))
    result['completed_utc'] = datetime.now(timezone.utc).isoformat()
    return result


def summarize_series(value):
    keys = ('format version scope game status identity worker_body started_utc completed_utc limits manager table '
            'attachments_before attachments_after samples').split()
    if (not isinstance(value, dict) or value.get('status') != 'recorded' or set(value) != set(keys) or
            (value['format'], value['version'], value['scope']) != (SERIES_FORMAT, 1, SERIES_SCOPE) or type(value['version']) is not int):
        raise ValueError('Expected a complete JobManager series receipt')
    identity = value['identity']
    if not isinstance(identity, dict) or set(identity) != {'pid', 'creation_filetime', 'path', 'sha256', 'image_base'}:
        raise ValueError('Invalid recorded process identity fields')
    profile = select_profile(identity)
    expected_worker = dict(rva=hex(profile['worker']), bytes=profile['worker_bytes'], sha256=profile['worker_sha256'])
    if value['game'] != profile['game'] or value['worker_body'] != expected_worker:
        raise ValueError('Recorded worker pin differs from the selected profile')
    start, end = (datetime.fromisoformat(value[key]) for key in ('started_utc', 'completed_utc'))
    if start.utcoffset() is None or end.utcoffset() is None or end < start:
        raise ValueError('Invalid JobManager series UTC bounds')
    manager, table = value['manager'], value['table']
    if (type(manager) is not int or not 0 < manager <= 0x7fffffffffff - profile['extent'] or
            type(table) is not int or table != identity['image_base'] + profile['table']):
        raise ValueError('Invalid recorded manager pointer or table')
    if attachment_pin(value['attachments_before']) != attachment_pin(value['attachments_after']):
        raise ValueError('Recorded FDKss module pins differ')
    limits = value['limits']
    expected_limits = series_limits(limits['sample_count'], limits['interval_ms'])
    if limits != expected_limits or type(limits['maximum_elapsed_ms']) is not int:
        raise ValueError('Recorded JobManager series limits differ')
    rows = value['samples']
    if not isinstance(rows, list) or len(rows) != limits['sample_count']:
        raise ValueError('Recorded JobManager sample count differs')
    widths = {name: struct.calcsize(fmt) for name, _, fmt in scalar_members(profile)}
    previous = None
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'began_ns', 'ended_ns', 'raw_members'}:
            raise ValueError('Invalid JobManager sample fields')
        check_sample_window(row['began_ns'], row['ended_ns'], previous, limits)
        members = row['raw_members']
        if (not isinstance(members, dict) or set(members) != widths.keys() or
                any(type(number) is not int or not 0 <= number < 1 << (8 * widths[name]) for name, number in members.items())):
            raise ValueError('Recorded JobManager member width or value differs')
        previous = row['ended_ns']
    pending = [row['raw_members']['pending_group_count_60'] for row in rows]
    return dict(game=profile['game'], status='passed', sample_count=len(rows), elapsed_ns=previous - rows[0]['began_ns'],
                pending_group_count_range=[min(pending), max(pending)], scope=SERIES_SCOPE)


def report_series(path):
    with path.open('rb') as stream:
        data = stream.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError('JobManager series receipt exceeds 1 MiB')

    def unique_fields(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError('Duplicate JobManager receipt field')
        return result

    result = summarize_series(json.loads(data, object_pairs_hook=unique_fields))
    return dict(receipt=str(path), sha256=hashlib.sha256(data).hexdigest(), **result)


def process_observation(kernel, handle, identity, profile, executable):
    from ctypes import wintypes as W
    from windows_process import Module

    path = C.create_unicode_buffer(32768)
    length = W.DWORD(len(path))
    if not kernel.QueryFullProcessImageNameW(handle,0,path,C.byref(length)) or Path(path.value).resolve()!=executable:
        raise ValueError('process executable identity changed')
    kernel.GetProcessTimes.argtypes = [W.HANDLE]+[C.POINTER(C.c_uint64)]*4
    times = [C.c_uint64() for _ in range(4)]
    if not kernel.GetProcessTimes(handle,*[C.byref(v) for v in times]) or times[0].value!=identity['creation_filetime']:
        raise ValueError('process creation changed')
    snap = kernel.CreateToolhelp32Snapshot(0x18,identity['pid'])
    if snap == C.c_void_p(-1).value:
        raise C.WinError(C.get_last_error())
    modules = []
    try:
        item = Module()
        item.size = C.sizeof(item)
        valid = kernel.Module32FirstW(snap,C.byref(item))
        while valid:
            modules.append(dict(name=item.name,path=item.path,base=item.base,size=item.image_size))
            valid = kernel.Module32NextW(snap,C.byref(item))
    finally:
        kernel.CloseHandle(snap)
    images = [m for m in modules if Path(m['path']).resolve()==executable]
    if len(images)!=1 or (images[0]['base'],images[0]['size'])!=(identity['image_base'],profile['image_size']):
        raise ValueError('process image changed')
    attachments = [m | dict(sha256=hashlib.sha256(Path(m['path']).read_bytes()).hexdigest())
                   for m in modules if m['name'].lower()=='fdkss.dll']
    return modules, attachments


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('identity',type=Path,nargs='?',help='fresh PID/creation_filetime/path/hash/image_base JSON')
    parser.add_argument('--plan', choices=[profile['game'] for profile in PROFILES.values()],
                        help='show the exact build and scalar layout offline')
    parser.add_argument('--fixture',type=Path,help='optional cross-check against saved original worker evidence')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--samples',type=int,help='record a bounded series on one process handle')
    parser.add_argument('--interval-ms',type=int,help='requested spacing between series samples, default 100 ms')
    parser.add_argument('--report',type=Path,help='audit a saved series offline')
    args = parser.parse_args()
    if args.report is not None:
        if any(option is not None for option in (args.identity, args.plan, args.fixture, args.output, args.samples, args.interval_ms)):
            parser.error('--report takes only a saved series path')
        try:
            print(json.dumps(report_series(args.report), indent=2))
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
            print(json.dumps(dict(status='refused', error=str(error))))
            return 1
        return 0
    limits = None
    if args.samples is not None:
        try:
            limits = series_limits(args.samples, 100 if args.interval_ms is None else args.interval_ms)
        except ValueError as error:
            parser.error(str(error))
    elif args.interval_ms is not None:
        parser.error('--interval-ms requires --samples')
    if args.plan:
        if args.identity is not None or args.fixture is not None or args.output is not None:
            parser.error('--plan is separate from live identity, fixture and output arguments')
        result = plan(args.plan)
        if limits is not None:
            result['series_limits'] = limits
        print(json.dumps(result, indent=2))
        return
    if args.identity is None or args.output is None:
        parser.error('live diagnostics require an identity and --output')
    identity = json.loads(args.identity.read_text(encoding='utf-8-sig'))
    profile = select_profile(identity)
    executable = Path(identity['path']).resolve()
    destination = args.output.resolve()
    if destination.is_relative_to(executable.parent):
        raise ValueError('diagnostic output must stay outside the game installation')
    from verify_framework_restoration import protect_output
    protected = [args.identity, executable]
    if args.fixture is not None:
        protected.append(args.fixture)
    protect_output(destination, protected)
    if destination.exists():
        raise FileExistsError('Diagnostic output already exists')
    original = executable_worker(executable, profile)
    if args.fixture is not None:
        comparison = worker_original(json.loads(args.fixture.read_text(encoding='utf-8')), profile)
        if comparison != original:
            raise ValueError('Supplied worker fixture differs from the pinned executable')
    # Raw kernel primitives only; the existing Sky Process guard is untouched.
    from windows_process import kernel
    handle = kernel.OpenProcess(0x410,False,identity['pid'])
    if not handle:
        raise C.WinError(C.get_last_error())
    try:
        def observe():
            modules, attachments = process_observation(kernel, handle, identity, profile, executable)
            protect_output(destination,[m['path'] for m in modules])
            return modules, attachments

        modules, attachments = observe()

        def read(address,size):
            if not 0 < size <= 4096 or not 0 < address <= 0x7fffffffffff-size:
                raise ValueError('bounded diagnostic read required')
            value = C.create_string_buffer(size); copied = C.c_size_t()
            if not kernel.ReadProcessMemory(handle,address,value,size,C.byref(copied)) or copied.value!=size:
                raise OSError('diagnostic memory unreadable')
            return value.raw
        if limits is None:
            result = sample_with_original_worker(read, identity['image_base'], profile, original)
            result.update(identity=identity, observed_utc=datetime.now(timezone.utc).isoformat(),
                          original_worker_matches=True, modules=modules, fdkss_modules=attachments,
                          limitations='Scalar diagnostic only; no locks, native calls, phase synchronization, job-pointer traversal or Actor access. Non-atomic reads do not prove lifetime or ABA safety.')
        else:
            result = record_series(read, identity, profile, original, limits, attachments, lambda: observe()[1])
        with destination.open('x', encoding='utf-8') as output:
            output.write(json.dumps(result,indent=2)+'\n')
        if limits is None:
            print(json.dumps(result['raw_members']))
        elif result['status'] == 'recorded':
            print(json.dumps(summarize_series(result)))
        else:
            print(json.dumps(dict(status=result['status'], error=result['error'], sample_count=len(result['samples']))))
            return 1
    finally:
        kernel.CloseHandle(handle)


if __name__=='__main__':
    raise SystemExit(main())
