"""Sample Windows process CPU time and memory for one pinned FDKss game."""
import argparse
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from functools import partial
import json
from pathlib import Path
import sys
import time

from live_actor_query_report import AuditError, fields, identity_check, load, require, uint
from passive_game_report import equal, regular, timestamp
from prepare_passive_game_tests import output_preflight
from run_game_tests import select_profile


FORMAT = 'fdkss.game-process-resources'
SCOPE = 'CPU time and sampled memory for one selected Windows process'
CPU_COUNTERS = ('kernel_100ns', 'user_100ns')
COUNTERS = (*CPU_COUNTERS, 'working_set_bytes', 'private_commit_bytes')
UINT64_MAX = (1 << 64) - 1
NS_PER_MS = 1_000_000
WINDOW_PERIOD_MS = 100
WINDOW_CONDITIONS = ('foreground', 'minimized-background')
DEFAULT_MAX_WINDOW_GAP_MS = 250
MAX_RECEIPT_BYTES = 2 * 1024 * 1024
RECEIPT_ERRORS = (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError)


def utc():
    return datetime.now(timezone.utc).isoformat()


def limits(duration_ms):
    require(type(duration_ms) is int and 250 <= duration_ms <= 10_000, 'Duration must be 250..10000 milliseconds')
    return dict(minimum_interval_ms=duration_ms, maximum_interval_ms=duration_ms + 1000)


def check_selection(pid, creation_filetime):
    require(uint(pid) and uint(creation_filetime, UINT64_MAX), 'Bounded PID and creation FILETIME required')


def check_identity(identity, profile, pid, creation_filetime):
    identity_check(identity, profile, require_attachment=False)
    require(identity['pid'] == pid and identity['creation_filetime'] == creation_filetime, 'Selected process identity differs')
    require(len(identity['modules']) <= 1, 'Ambiguous loaded FDKss modules')


def check_sample(sample, creation_filetime):
    fields(sample, 'began_ns ended_ns creation_filetime ' + ' '.join(COUNTERS))
    require(all(type(value) is int and 0 <= value <= UINT64_MAX for value in sample.values()), 'Invalid resource sample integer')
    require(sample['began_ns'] <= sample['ended_ns'], 'Resource sample time regressed')
    require(sample['creation_filetime'] == creation_filetime, 'Counter handle creation time differs')


def check_window_sample(row, profile, identity):
    from framework_window_flags import SCOPE as WINDOW_SCOPE, binding

    fields(row, 'began_ns ended_ns observation')
    begin, end = row['began_ns'], row['ended_ns']
    require(type(begin) is int and type(end) is int and 0 <= begin <= end <= UINT64_MAX,
            'Invalid Framework window observation time')
    probe = row['observation']
    fields(probe, 'format version game identity values atomic scope')
    require(probe['format'] == 'fdkss.framework-window-flags' and type(probe['version']) is int and probe['version'] == 1
            and probe['game'] == profile['id'] and probe['atomic'] is False and probe['scope'] == WINDOW_SCOPE,
            'Invalid Framework window observation')
    require(equal(probe['identity'], identity), 'Framework window observation identity differs')
    fields(probe['values'], ' '.join(binding(profile)['fields']))
    require(all(type(value) is int and 0 <= value <= 255 for value in probe['values'].values()),
            'Invalid raw Framework window byte')


def check_window_bracket(window, samples, profile, identity):
    fields(window, 'before after')
    for row in window.values():
        check_window_sample(row, profile, identity)
    require(window['before']['ended_ns'] <= samples[0]['began_ns'] and
            samples[1]['ended_ns'] <= window['after']['began_ns'],
            'Framework window reads must bracket the timed counter interval')


def window_context(window):
    return {phase: dict(began_ns=row['began_ns'], ended_ns=row['ended_ns'], values=row['observation']['values'])
            for phase, row in window.items()}


def timing_binding(profile):
    import application_timing
    import framework_timing

    if profile['id'] in application_timing.PROFILES:
        application_timing.profile_check(profile)
        return ('application', application_timing.read_external, application_timing.verify_external_originals,
                application_timing.validate_external, application_timing.bits)
    framework_timing.profile_check(profile, external=True)
    readers = (framework_timing.read, framework_timing.verify_originals, framework_timing.validate, framework_timing.bits)
    return 'framework', *(partial(reader, external=True) for reader in readers)


def check_inner_brackets(before, after, samples, duration_ms, label):
    for row in (before, after):
        begin, end = row['began_ns'], row['ended_ns']
        require(type(begin) is int and type(end) is int and 0 <= begin <= end <= UINT64_MAX,
                f'Invalid {label} observation bracket')
    deadline = samples[0]['ended_ns'] + duration_ms * NS_PER_MS
    require(samples[0]['ended_ns'] <= before['began_ns'] <= before['ended_ns'] <= deadline <= after['began_ns'] <=
            after['ended_ns'] <= samples[1]['began_ns'], f'{label.capitalize()} samples must be ordered inside the counter interval')


def game_timing_context(timing, samples, duration_ms, profile):
    fields(timing, 'kind before_wait after_wait')
    kind, _, _, validate, bits = timing_binding(profile)
    require(timing['kind'] == kind, 'Stored game timing kind differs from the pinned profile')
    before, after = timing['before_wait'], timing['after_wait']
    captures = []
    for row in (before, after):
        fields(row, 'began_ns ended_ns values')
        captures.append(validate(row['values'], profile))
    check_inner_brackets(before, after, samples, duration_ms, 'stored timing')
    result = dict(timing, values_changed=bits(captures[0], profile) != bits(captures[1], profile))
    if kind == 'application':
        result['update_counter_changed'] = captures[0]['update_counter'] != captures[1]['update_counter']
    else:
        result['history_cursor_changed'] = any(captures[0][key] != captures[1][key] for key in ('history_next', 'history_count'))
    return result


def read_game_timing(read, elapsed):
    from application_state import ObservationTransition

    for attempt in range(4):
        begin = elapsed()
        try:
            values = read()
        except ObservationTransition:
            if attempt == 3:
                raise
        else:
            return dict(began_ns=begin, ended_ns=elapsed(), values=values)


def renderer_accounting_context(renderer, samples, duration_ms, profile, *, qwords=1):
    from inspect_renderer_accounting import binding, qword, triplet_values

    binding(profile, qwords=qwords)
    fields(renderer, 'before_wait after_wait')
    before, after = renderer['before_wait'], renderer['after_wait']
    parse = triplet_values if qwords == 3 else qword
    endpoints = []
    for row in (before, after):
        fields(row, 'began_ns ended_ns accounting_le_hex')
        endpoints.append(parse(row['accounting_le_hex']))
    check_inner_brackets(before, after, samples, duration_ms, 'renderer accounting')
    result = dict(renderer, accounting_uint64_endpoints=endpoints, accounting_changed=endpoints[0] != endpoints[1])
    if qwords == 3:
        result.update(qword_count=3, accounting_fields_changed=[a != b for a, b in zip(*endpoints)])
    return result


def read_renderer_accounting(read, elapsed):
    began = elapsed()
    raw = read()
    return dict(began_ns=began, ended_ns=elapsed(), accounting_le_hex=raw)


def check_os_sample(row, pid, previous):
    fields(row, 'began_ns ended_ns pid thread_id minimized visible foreground')
    require(type(row['began_ns']) is int and type(row['ended_ns']) is int and
            0 <= row['began_ns'] <= row['ended_ns'] <= UINT64_MAX, 'Invalid OS window observation time')
    require(uint(row['pid']) and row['pid'] == pid and uint(row['thread_id']), 'OS window owner differs')
    require(type(row['minimized']) is bool and type(row['visible']) is bool and
            type(row['foreground']) is int and 0 <= row['foreground'] <= UINT64_MAX, 'Invalid OS window state')
    if previous is not None:
        require(row['thread_id'] == previous['thread_id'], 'OS window owning thread changed')
        require(row['began_ns'] >= previous['ended_ns'] and
                row['began_ns'] - previous['began_ns'] >= WINDOW_PERIOD_MS * NS_PER_MS,
                'OS window observation times overlap or exceed sampling rate')


def os_window_context(window, samples, duration_ms, pid):
    fields(window, 'hwnd period_ms samples')
    hwnd, rows = window['hwnd'], window['samples']
    require(uint(hwnd, UINT64_MAX) and type(window['period_ms']) is int and window['period_ms'] == WINDOW_PERIOD_MS,
            'Invalid OS window selection or period')
    max_rows = (duration_ms + WINDOW_PERIOD_MS - 1) // WINDOW_PERIOD_MS
    require(type(rows) is list and 1 <= len(rows) <= max_rows, 'Invalid bounded OS window sample count')
    first, last = samples
    previous, end, gaps = None, first['ended_ns'], []
    for row in rows:
        check_os_sample(row, pid, previous)
        require(end <= row['began_ns'] < first['ended_ns'] + duration_ms * NS_PER_MS and
                row['ended_ns'] <= last['began_ns'], 'OS window sample leaves the timed counter interval')
        gaps.append(row['began_ns'] - end)
        previous, end = row, row['ended_ns']
    gaps.append(last['began_ns'] - end)
    return dict(hwnd=hwnd, thread_id=rows[0]['thread_id'], period_ms=WINDOW_PERIOD_MS, sample_count=len(rows),
                minimized_samples=sum(r['minimized'] for r in rows), visible_samples=sum(r['visible'] for r in rows),
                foreground_samples=sum(r['foreground'] == hwnd for r in rows),
                no_foreground_samples=sum(r['foreground'] == 0 for r in rows),
                minimized_background_samples=sum(r['minimized'] and r['foreground'] not in (0, hwnd) for r in rows),
                maximum_between_sample_brackets_ns=max(gaps))


def wait_with_os_samples(rows, first, pid, duration_ms, elapsed, sleep, read):
    deadline = first['ended_ns'] + duration_ms * NS_PER_MS
    period = WINDOW_PERIOD_MS * NS_PER_MS
    next_sample = first['ended_ns']
    while next_sample < deadline:
        delay = next_sample - elapsed()
        if delay > 0:
            sleep(delay / 1_000_000_000)
        begin = elapsed()
        if begin >= deadline:
            return
        require(begin >= next_sample, 'OS window observation wait ended early')
        raw = read()
        fields(raw, 'pid thread_id minimized visible foreground')
        row = dict(began_ns=begin, ended_ns=elapsed(), **raw)
        check_os_sample(row, pid, rows[-1] if rows else None)
        rows.append(row)
        next_sample = max(begin + period, row['ended_ns'])
    delay = deadline - elapsed()
    if delay > 0:
        sleep(delay / 1_000_000_000)


def cpu_rate(deltas, interval_ns):
    return sum(deltas.values()) * 100 / interval_ns


def summarize(samples, allocation, creation_filetime):
    require(type(samples) is list and len(samples) == 2, 'Exactly two resource samples required')
    first, second = samples
    for sample in samples:
        check_sample(sample, creation_filetime)
    require(second['began_ns'] - first['ended_ns'] >= allocation['minimum_interval_ms'] * NS_PER_MS,
            'Resource measurement separation is shorter than requested')
    if second['ended_ns'] - first['began_ns'] > allocation['maximum_interval_ms'] * NS_PER_MS:
        raise TimeoutError('Resource measurement exceeded its deadline')
    duration_ns = second['ended_ns'] - first['ended_ns']
    deltas = {key: second[key] - first[key] for key in CPU_COUNTERS}
    require(all(delta >= 0 for delta in deltas.values()), 'Cumulative CPU time regressed')
    return dict(interval_ns=duration_ns,
                sample_uncertainty_ns=sum(sample['ended_ns'] - sample['began_ns'] for sample in samples),
                cpu_delta_100ns=deltas, cpu_core_equivalents=round(cpu_rate(deltas, duration_ns), 6),
                working_set_bytes=[sample['working_set_bytes'] for sample in samples],
                private_commit_bytes=[sample['private_commit_bytes'] for sample in samples])


def record(profile, pid, creation_filetime, duration_ms, identify, open_counters, *,
           clock=time.monotonic_ns, sleep=time.sleep, read_window=None, hwnd=None, read_os_window=None,
           open_timing=None, open_renderer=None, renderer_qwords=1):
    allocation = limits(duration_ms)
    check_selection(pid, creation_filetime)
    require((hwnd is None and read_os_window is None) or (uint(hwnd, UINT64_MAX) and callable(read_os_window)),
            'A bounded HWND and OS reader are required together')
    require(type(renderer_qwords) is int and renderer_qwords in (1, 3) and (renderer_qwords == 1 or open_renderer is not None),
            'Renderer accounting is required for a three-qword resource capture')
    result = dict(format=FORMAT, version=1, scope=SCOPE, game=profile['id'], status='running',
                  started_utc=utc(), selection=dict(pid=pid, creation_filetime=creation_filetime), limits=allocation,
                  identity_before=None, identity_after=None, samples=[], summary=None)
    window = None
    if read_window is not None:
        window = dict(before=None, after=None)
        result.update(version=2, framework_window=window)
    os_window = None
    if read_os_window is not None:
        os_window = dict(hwnd=hwnd, period_ms=WINDOW_PERIOD_MS, samples=[])
        result.update(version=3, os_window=os_window)
    game_timing = None
    if open_timing is not None:
        kind, *_ = timing_binding(profile)
        game_timing = dict(kind=kind, before_wait=None, after_wait=None)
        result.update(version=4, game_timing=game_timing)
    renderer = None
    if open_renderer is not None:
        renderer = dict(before_wait=None, after_wait=None)
        result.update(version=6 if renderer_qwords == 3 else 5, renderer_accounting=renderer)
    try:
        before = identify()
        check_identity(before, profile, pid, creation_filetime)
        result['identity_before'] = before
        origin = None
        if window is not None:
            origin = clock()

            def window_sample(phase):
                begin = clock() - origin
                probe = read_window()
                row = dict(began_ns=begin, ended_ns=clock() - origin, observation=probe)
                check_window_sample(row, profile, before)
                window[phase] = row

            window_sample('before')
        with (
            (open_timing(before) if game_timing is not None else nullcontext()) as read_timing,
            (open_renderer(before) if renderer is not None else nullcontext()) as read_renderer,
            open_counters() as counters,
        ):
            if origin is None:
                origin = clock()

            def elapsed():
                return clock() - origin

            def sample():
                begin = elapsed()
                raw = counters()
                row = dict(began_ns=begin, ended_ns=elapsed(), **raw)
                check_sample(row, creation_filetime)
                result['samples'].append(row)

            sample()
            if game_timing is not None:
                game_timing['before_wait'] = read_game_timing(read_timing, elapsed)
            if renderer is not None:
                renderer['before_wait'] = read_renderer_accounting(read_renderer, elapsed)
            first = result['samples'][0]
            if os_window is not None:
                wait_with_os_samples(os_window['samples'], first, pid, duration_ms, elapsed, sleep, read_os_window)
            elif game_timing is None and renderer is None:
                sleep(duration_ms / 1000)
            else:
                delay = first['ended_ns'] + duration_ms * NS_PER_MS - elapsed()
                if delay > 0:
                    sleep(delay / 1_000_000_000)
            if game_timing is not None:
                game_timing['after_wait'] = read_game_timing(read_timing, elapsed)
            if renderer is not None:
                renderer['after_wait'] = read_renderer_accounting(read_renderer, elapsed)
            sample()
        if os_window is not None:
            os_window_context(os_window, result['samples'], duration_ms, pid)
        if window is not None:
            window_sample('after')
            check_window_bracket(window, result['samples'], profile, before)
        after = identify()
        check_identity(after, profile, pid, creation_filetime)
        result['identity_after'] = after
        require(equal(before, after), 'Process/image/observed module identity changed during capture')
        result['summary'] = summarize(result['samples'], allocation, creation_filetime)
        if game_timing is not None:
            game_timing_context(game_timing, result['samples'], duration_ms, profile)
        if renderer is not None:
            renderer_accounting_context(renderer, result['samples'], duration_ms, profile, qwords=renderer_qwords)
        result['status'] = 'recorded'
    except (OSError, ValueError, KeyboardInterrupt) as error:
        status = 'interrupted' if isinstance(error, KeyboardInterrupt) else 'timed-out' if isinstance(error, TimeoutError) else 'refused'
        result.update(status=status, error=dict(type=type(error).__name__, message=str(error)[:512]))
    result['completed_utc'] = utc()
    return result


@contextmanager
def windows_counters(pid):
    import ctypes as C
    from ctypes import wintypes as W

    class MemoryCounters(C.Structure):
        _fields_ = [('size', W.DWORD), ('page_fault_count', W.DWORD)] + [(name, C.c_size_t) for name in (
            'peak_working_set', 'working_set', 'peak_paged_pool', 'paged_pool',
            'peak_nonpaged_pool', 'nonpaged_pool', 'pagefile', 'peak_pagefile', 'private_commit')]

    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    kernel.OpenProcess.restype = W.HANDLE
    kernel.CloseHandle.argtypes = [W.HANDLE]
    kernel.GetProcessTimes.argtypes = [W.HANDLE] + [C.POINTER(W.FILETIME)] * 4
    kernel.K32GetProcessMemoryInfo.argtypes = [W.HANDLE, C.POINTER(MemoryCounters), W.DWORD]
    kernel.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
    kernel.WaitForSingleObject.restype = W.DWORD
    query_limited_information = 0x1000
    synchronize = 0x100000
    handle = kernel.OpenProcess(query_limited_information | synchronize, False, pid)
    if not handle:
        raise C.WinError(C.get_last_error())

    def ensure_running():
        state = kernel.WaitForSingleObject(handle, 0)
        if state == 0xffffffff:
            raise C.WinError(C.get_last_error())
        if state != 258:  # WAIT_TIMEOUT; a process handle signals on exit.
            raise ValueError('Selected process exited during measurement')

    def ticks(value):
        return (value.dwHighDateTime << 32) | value.dwLowDateTime

    def counters():
        ensure_running()
        creation, exit_time, kernel_time, user_time = [W.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, C.byref(creation), C.byref(exit_time), C.byref(kernel_time), C.byref(user_time)):
            raise C.WinError(C.get_last_error())
        memory = MemoryCounters()
        memory.size = C.sizeof(memory)
        if not kernel.K32GetProcessMemoryInfo(handle, C.byref(memory), memory.size):
            raise C.WinError(C.get_last_error())
        ensure_running()
        return dict(creation_filetime=ticks(creation), kernel_100ns=ticks(kernel_time), user_100ns=ticks(user_time),
                    working_set_bytes=memory.working_set, private_commit_bytes=memory.private_commit)

    try:
        yield counters
    finally:
        kernel.CloseHandle(handle)


@contextmanager
def open_game_timing(profile, pid, identity):
    from game_live_backend import ProfileProcess
    from runtime_status import opened_process_identity

    _, read, verify, _, _ = timing_binding(profile)
    with ProfileProcess(pid, profile) as process:
        require(equal(opened_process_identity(process, profile), identity), 'Stored timing handle identity differs')
        verify(process, profile)
        yield lambda: read(process, profile)
        verify(process, profile)


@contextmanager
def open_renderer_accounting(profile, pid, identity, *, qwords=1):
    from inspect_renderer_accounting import binding, open_selected_process, read_accounting

    own = binding(profile, qwords=qwords)
    with open_selected_process(profile, own, pid, identity['creation_filetime']) as (process, observed):
        require(equal(observed, identity), 'Renderer accounting handle identity differs')
        root = process.pointer(process.base + int(own['root_rva'], 16))
        yield lambda: read_accounting(process, own, expected_root=root)


def live_record(profile, pid, creation_filetime, duration_ms, *, framework_window=False, hwnd=None,
                game_timing=False, renderer_accounting=False, renderer_qwords=1):
    from runtime_status import process_identity
    read_window = None
    if framework_window:
        from framework_window_flags import capture
        read_window = lambda: capture(pid, profile)
    read_os_window = None
    if hwnd is not None:
        from game_window_state import WindowsAPI
        api = WindowsAPI(pid)
        read_os_window = lambda: api.read_owned(hwnd)
    open_timing = (lambda identity: open_game_timing(profile, pid, identity)) if game_timing else None
    open_renderer = partial(open_renderer_accounting, profile, pid, qwords=renderer_qwords) if renderer_accounting else None
    return record(profile, pid, creation_filetime, duration_ms, lambda: process_identity(pid, profile),
                  lambda: windows_counters(pid), read_window=read_window, hwnd=hwnd, read_os_window=read_os_window,
                  open_timing=open_timing, open_renderer=open_renderer, renderer_qwords=renderer_qwords)


def observation_context(value):
    result = {}
    if 'framework_window' in value:
        result['framework_window'] = window_context(value['framework_window'])
    if 'os_window' in value:
        result['os_window'] = os_window_context(value['os_window'], value['samples'],
                                               value['limits']['minimum_interval_ms'], value['selection']['pid'])
    if 'game_timing' in value or 'renderer_accounting' in value:
        profile = select_profile(value['game'], 'core-lifecycle')
    if 'game_timing' in value:
        result['game_timing'] = game_timing_context(value['game_timing'], value['samples'],
                                                    value['limits']['minimum_interval_ms'], profile)
    if 'renderer_accounting' in value:
        result['renderer_accounting'] = renderer_accounting_context(
            value['renderer_accounting'], value['samples'], value['limits']['minimum_interval_ms'], profile,
            qwords=3 if value['version'] == 6 else 1)
    return result


def validated_receipt(path):
    value, digest = load(regular(path), limit=MAX_RECEIPT_BYTES)
    require(type(value) is dict and value.get('status') == 'recorded', 'Resource receipt did not complete')
    version = value.get('version')
    require(value.get('format') == FORMAT and type(version) is int and 1 <= version <= 6 and
            value.get('scope') == SCOPE,
            'Unsupported resource receipt format')
    keys = 'format version scope game status started_utc completed_utc selection limits identity_before identity_after samples summary'
    for introduced, key in enumerate(('framework_window', 'os_window', 'game_timing'), start=2):
        if version == introduced or version > introduced and key in value:
            keys += ' ' + key
    if version >= 5:
        keys += ' renderer_accounting'
    fields(value, keys)
    profile = select_profile(value['game'], 'core-lifecycle')
    timestamp(value['started_utc'])
    timestamp(value['completed_utc'])
    selection = value['selection']
    fields(selection, 'pid creation_filetime')
    check_selection(**selection)
    check_identity(value['identity_before'], profile, **selection)
    check_identity(value['identity_after'], profile, **selection)
    require(equal(value['identity_before'], value['identity_after']), 'Recorded process identity differs between endpoints')
    allocation = value['limits']
    fields(allocation, 'minimum_interval_ms maximum_interval_ms')
    require(equal(allocation, limits(allocation['minimum_interval_ms'])), 'Recorded interval limits differ')
    summary = summarize(value['samples'], allocation, selection['creation_filetime'])
    require(equal(summary, value['summary']), 'Resource summary differs from recorded counters')
    if 'framework_window' in value:
        check_window_bracket(value['framework_window'], value['samples'], profile, value['identity_before'])
    return value, digest, summary, observation_context(value)


def receipt_error(error):
    return str(error) if isinstance(error, (AuditError, TimeoutError)) else 'Malformed or inaccessible resource receipt'


def audit(path):
    try:
        value, digest, summary, context = validated_receipt(path)
    except RECEIPT_ERRORS as error:
        return dict(receipt=str(path), status='failed', error=receipt_error(error))
    return dict(receipt=str(path), status='passed', game=value['game'], sha256=digest, summary=summary, **context)


def aggregate(captures):
    summaries = [capture['summary'] for capture in captures]
    interval = sum(summary['interval_ns'] for summary in summaries)
    deltas = {key: sum(summary['cpu_delta_100ns'][key] for summary in summaries) for key in CPU_COUNTERS}
    return dict(capture_count=len(captures), captures=captures, interval_ns=interval, cpu_delta_100ns=deltas,
                cpu_core_equivalents=round(cpu_rate(deltas, interval), 6))


def check_window_condition(value, observed, condition, gap_ms):
    require(observed is not None, 'Window condition requires timed OS window samples')
    count = observed['sample_count']
    require(count >= 2, 'Window condition requires at least two OS window samples')
    if condition == 'foreground':
        matches = observed['foreground_samples'] == observed['visible_samples'] == count and observed['minimized_samples'] == 0
    else:
        matches = observed['minimized_background_samples'] == count
    require(matches, f'OS samples do not all match the required {condition} window condition')
    rows = value['os_window']['samples']
    first, last = value['samples']
    earliest = [first['ended_ns'], *(row['began_ns'] for row in rows)]
    latest = [*(row['ended_ns'] for row in rows), last['began_ns']]
    spacing = max(end - start for start, end in zip(earliest, latest))
    require(spacing <= gap_ms * NS_PER_MS, 'OS window observation spacing exceeds the configured bound')
    return dict(condition=condition, maximum_possible_spacing_ns=spacing)


def check_clock_change(observed):
    require(observed is not None, 'Clock change requires paired game timing')
    field = 'update_counter' if observed['kind'] == 'application' else 'history_cursor'
    require(observed[field + '_changed'], 'Selected game clock counter or history cursor did not change')
    return dict(kind=observed['kind'], field=field)


def compare(baseline, candidate, *, baseline_window=None, candidate_window=None, max_window_gap_ms=None,
            baseline_clock_change=False, candidate_clock_change=False):
    require(baseline and candidate and len(baseline) + len(candidate) <= 64,
            'Comparison requires two nonempty groups with at most 64 total receipts')
    required_windows = {label: mode for label, mode in (('baseline', baseline_window), ('candidate', candidate_window))
                        if mode is not None}
    require(type(baseline_clock_change) is bool and type(candidate_clock_change) is bool, 'Clock change selection must be boolean')
    required_clocks = [label for label, enabled in (('baseline', baseline_clock_change), ('candidate', candidate_clock_change))
                       if enabled]
    require(all(mode in WINDOW_CONDITIONS for mode in required_windows.values()), 'Unsupported required window condition')
    require(required_windows or max_window_gap_ms is None, 'Maximum window gap requires a window condition')
    gap_ms = DEFAULT_MAX_WINDOW_GAP_MS if max_window_gap_ms is None else max_window_gap_ms
    require(type(gap_ms) is int and 1 <= gap_ms <= 10_000, 'Maximum window gap must be 1..10000 milliseconds')
    groups, hashes, windows = {}, set(), []
    pin = None
    window_pin = None
    os_samples_observed = False
    for label, paths in (('baseline', baseline), ('candidate', candidate)):
        captures = []
        for path in paths:
            try:
                value, digest, summary, context = validated_receipt(path)
                if label in required_clocks:
                    context['checked_clock_change'] = check_clock_change(context.get('game_timing'))
                if label in required_windows:
                    observed = context.get('os_window')
                    context['checked_window_condition'] = check_window_condition(value, observed, required_windows[label], gap_ms)
                    current_pin = (observed['hwnd'], observed['thread_id'])
                    if window_pin is None:
                        window_pin = current_pin
                    require(current_pin == window_pin, 'Window conditions require the same selected HWND and thread')
            except RECEIPT_ERRORS as error:
                raise AuditError(f'Cannot compare {label} receipt {str(path)[:512]}: {receipt_error(error)}') from error
            require(digest not in hashes, 'Duplicate resource receipt in comparison')
            hashes.add(digest)
            identity = value['identity_before']
            expected = dict(game=value['game'], identity=identity, limits=value['limits'])
            if pin is None:
                pin = expected
            require(equal(pin, expected), 'Comparison requires the same game process, attachment and requested duration')
            started, completed = (datetime.fromisoformat(value[key]) for key in ('started_utc', 'completed_utc'))
            require(started < completed, 'Resource receipt UTC bounds are not increasing')
            first, last = value['samples']
            windows.append((started, completed, first, last))
            os_samples_observed = os_samples_observed or 'os_window' in context
            captures.append(dict(receipt=str(path), sha256=digest, started_utc=value['started_utc'],
                                 completed_utc=value['completed_utc'], summary=summary, **context))
        groups[label] = aggregate(captures)
    windows.sort(key=lambda window: window[0])
    for previous, current in zip(windows, windows[1:]):
        require(previous[1] <= current[0], 'Comparison contains overlapping resource receipt UTC ranges')
        require(all(previous[3][key] <= current[2][key] for key in CPU_COUNTERS),
                'Cumulative CPU counters regressed between resource receipts')
    baseline_rate, candidate_rate = (cpu_rate(groups[label]['cpu_delta_100ns'], groups[label]['interval_ns'])
                                     for label in ('baseline', 'candidate'))
    scope = ('Saved process counters with caller-supplied groups and optional sampled OS window context.'
             if os_samples_observed else 'Saved process counters with caller-supplied groups. Window and game state require separate evidence.')
    comparison = dict(format=FORMAT + '-comparison', version=1, status='passed', scope=scope,
                      game=pin['game'], executable_sha256=pin['identity']['sha256'], attachment_observed=bool(pin['identity']['modules']),
                      requested_duration_ms=pin['limits']['minimum_interval_ms'], groups=groups,
                      candidate_minus_baseline_cpu_core_equivalents=round(candidate_rate - baseline_rate, 6))
    if required_windows:
        comparison['window_requirements'] = dict(groups=required_windows, maximum_gap_ms=gap_ms)
    if required_clocks:
        comparison['clock_change_requirements'] = required_clocks
    return comparison


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('plan', 'record'):
        options = sub.add_parser(command)
        options.add_argument('--game', required=True)
        options.add_argument('--duration-ms', type=int, default=2000)
        options.add_argument('--with-framework-window-flags', action='store_true',
                             help='read Framework window bytes before and after the timed interval')
        options.add_argument('--window-hwnd', type=lambda value: int(value, 0),
                             help='read OS window state during the timed interval for an explicit HWND')
        options.add_argument('--with-game-timing', action='store_true',
                             help='read two pinned external timing snapshots inside the timed interval')
        options.add_argument('--with-renderer-accounting', action='store_true',
                             help='copy renderer accounting before and after the timed wait')
        options.add_argument('--renderer-qwords', type=int, choices=(1, 3),
                             help='number of adjacent qwords per renderer endpoint, default 1')
        if command == 'record':
            options.add_argument('--pid', type=int, required=True)
            options.add_argument('--creation-filetime', type=int, required=True)
            options.add_argument('--output', type=Path, required=True)
    report = sub.add_parser('report')
    report.add_argument('receipt', type=Path)
    comparison = sub.add_parser('compare', help='Compare two groups of saved observations from one process and attachment')
    comparison.add_argument('--baseline', type=Path, nargs='+', required=True)
    comparison.add_argument('--candidate', type=Path, nargs='+', required=True)
    comparison.add_argument('--baseline-window', choices=WINDOW_CONDITIONS)
    comparison.add_argument('--candidate-window', choices=WINDOW_CONDITIONS)
    comparison.add_argument('--max-window-gap-ms', type=int, help='bound OS observation spacing for required window conditions')
    comparison.add_argument('--baseline-clock-change', action='store_true',
                            help='require observed counter or history cursor change in every baseline receipt')
    comparison.add_argument('--candidate-clock-change', action='store_true',
                            help='require observed counter or history cursor change in every candidate receipt')
    args = parser.parse_args()
    try:
        if args.command == 'report':
            result = audit(args.receipt)
        elif args.command == 'compare':
            result = compare(args.baseline, args.candidate, baseline_window=args.baseline_window,
                             candidate_window=args.candidate_window, max_window_gap_ms=args.max_window_gap_ms,
                             baseline_clock_change=args.baseline_clock_change, candidate_clock_change=args.candidate_clock_change)
        else:
            profile = select_profile(args.game, 'core-lifecycle')
            allocation = limits(args.duration_ms)
            hwnd = args.window_hwnd
            if hwnd is not None:
                require(uint(hwnd, UINT64_MAX), 'A bounded nonzero window HWND is required')
            window_plan = None
            if args.with_framework_window_flags:
                from framework_window_flags import plan
                window_plan = plan(profile)
            timing_kind = timing_binding(profile)[0] if args.with_game_timing else None
            renderer_plan = None
            require(args.renderer_qwords is None or args.with_renderer_accounting,
                    '--renderer-qwords requires --with-renderer-accounting')
            renderer_qwords = args.renderer_qwords or 1
            if args.with_renderer_accounting:
                from inspect_renderer_accounting import binding
                own = binding(profile, qwords=renderer_qwords)
                renderer_plan = dict(sample_count=2, counter_offset=own['counter_offset'], atomic=False)
                if renderer_qwords == 3:
                    renderer_plan['qword_count'] = 3
            if args.command == 'plan':
                result = dict(status='planned', scope=SCOPE, game=profile['id'], executable=profile['executable'],
                              executable_sha256=profile['sha256'], limits=allocation)
                if window_plan is not None:
                    result['framework_window'] = window_plan
                if hwnd is not None:
                    result['os_window'] = dict(hwnd=hwnd, period_ms=WINDOW_PERIOD_MS)
                if timing_kind is not None:
                    result['game_timing'] = dict(kind=timing_kind, sample_count=2)
                if renderer_plan is not None:
                    result['renderer_accounting'] = renderer_plan
            else:
                require(sys.platform == 'win32', 'Windows required for live resource capture')
                check_selection(args.pid, args.creation_filetime)
                path = output_preflight(args.output)
                with path.open('x', encoding='utf8') as output:
                    value = live_record(profile, args.pid, args.creation_filetime, args.duration_ms,
                                        framework_window=args.with_framework_window_flags, hwnd=hwnd,
                                        game_timing=args.with_game_timing, renderer_accounting=args.with_renderer_accounting,
                                        renderer_qwords=renderer_qwords)
                    output.write(json.dumps(value, indent=2, allow_nan=False) + '\n')
                result = dict(receipt=str(path), **{key: value[key] for key in ('status', 'game', 'scope', 'summary', 'error') if key in value})
                if value['status'] == 'recorded':
                    result.update(observation_context(value))
    except (OSError, ValueError) as error:
        print(json.dumps(dict(status='refused', error=str(error))))
        return 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result['status'] in ('planned', 'recorded', 'passed') else 1


if __name__ == '__main__':
    raise SystemExit(main())
