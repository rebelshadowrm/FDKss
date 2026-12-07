"""Prepare, run and replay external stored-state checks on explicit existing PIDs."""
import argparse
import copy
import hashlib
import json
import math
import re
import sys
import time
from pathlib import Path

from live_actor_query_report import fields, identity_check, load, number
from memory_state_trace import MAX_BYTES, SCOPE, options, validate_limits, record, utc
from memory_state_report import check as check_trace
from passive_game_report import equal, regular, timestamp
from prepare_passive_game_tests import output_preflight
from run_game_tests import select_profile

PLAN_BYTES = 256 * 1024
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
HASH = re.compile(r'[0-9a-f]{64}')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def budget_check(value):
    require(type(value) in (int, float) and math.isfinite(value) and .1 <= value <= 600,
            'External batch budget must be .1..600 seconds')


def limits_check(value, profile):
    expected = validate_limits(value,profile)
    require(equal(value, expected), 'Stored batch limits differ')


def validate_checks(checks, profile):
    check_names = set()
    require(isinstance(checks, list) and 1 <= len(checks) <= 16, 'Expected1..16 checks per session')
    for check in checks:
        fields(check, 'name limits source_trace_sha256')
        require(isinstance(check['name'], str) and NAME.fullmatch(check['name']) and check['name'] not in check_names,
                'Invalid or duplicate check name')
        check_names.add(check['name'])
        require(check['source_trace_sha256'] is None or isinstance(check['source_trace_sha256'], str)
                and HASH.fullmatch(check['source_trace_sha256']), 'Invalid source trace hash')
        limits_check(check['limits'], profile)


def validate(value):
    fields(value, 'format version budget_seconds sessions')
    require(value['format'] == 'fdkss.memory-state-batch-plan' and type(value['version']) is int and value['version'] == 1,
            'Unknown external batch plan')
    budget_check(value['budget_seconds'])
    sessions = value['sessions']
    require(isinstance(sessions, list) and 1 <= len(sessions) <= 8, 'Expected1..8 explicit sessions')
    names = set(); pids = set(); count = 0
    for session in sessions:
        fields(session, 'name game identity checks')
        require(isinstance(session['name'], str) and NAME.fullmatch(session['name']) and session['name'] not in names,
                'Invalid or duplicate session name')
        names.add(session['name'])
        profile = select_profile(session['game'], 'core-lifecycle')
        identity_check(session['identity'], profile, require_attachment=False)
        pid = session['identity']['pid']
        require(pid not in pids, 'A process may occur only once in a batch')
        pids.add(pid)
        checks = session['checks']; validate_checks(checks, profile)
        count += len(checks)
    require(count <= 64, 'External batch exceeds64 checks')
    return count


def checked_inputs(game, sources, *, samples=None, timeout=None, interval=None, state_id=None, scene_identifier=None,
                   map_id=None, framework_timing=None, application_timing=None):
    """Copy definitions only. Saved identities are never opened or retained."""
    profile = select_profile(game, 'core-lifecycle')
    require(len(sources) <= 16, 'At most16 source traces')
    checks = []; pins = []; seen = set()
    if sources:
        require(all(x is None for x in (samples, timeout, interval, state_id, scene_identifier, map_id,
                                        framework_timing, application_timing)),
                'Saved check definitions cannot be combined with overrides')
        for path in sources:
            value, digest = load(regular(Path(path)), limit=MAX_BYTES)
            checked = check_trace(value)
            require(checked['status'] == 'passed' and value['game'] == game, 'Source trace must be a complete exact-game stored success')
            require(digest not in seen, 'Duplicate source stored trace')
            seen.add(digest); pins.append((Path(path), digest))
            checks.append(dict(name=f'check-{len(checks)+1:02d}', limits=copy.deepcopy(value['limits']), source_trace_sha256=digest))
    else:
        limits = options(profile, 2 if samples is None else samples, 10 if timeout is None else timeout,
                         .2 if interval is None else interval, state_id, scene_identifier, map_id,
                         False if framework_timing is None else framework_timing,
                         False if application_timing is None else application_timing)
        checks.append(dict(name='check-01', limits=limits, source_trace_sha256=None))
    return profile, checks, pins


def prepare(profile, checks, identify, *, budget=30, expected_pid=None, expected_creation=None):
    budget_check(budget)
    # Validate definitions before calling any process provider.
    probe = dict(format='fdkss.memory-state-batch-plan', version=1, budget_seconds=budget, sessions=[])
    validate_checks(checks, profile)
    first = copy.deepcopy(identify()); identity_check(first, profile, require_attachment=False)
    require(expected_pid is None or first['pid'] == expected_pid, 'Selected PID differs')
    require(expected_creation is None or first['creation_filetime'] == expected_creation, 'Selected creation identity differs')
    second = copy.deepcopy(identify()); identity_check(second, profile, require_attachment=False)
    require(first == second, 'Process/image/observed modules changed during preparation')
    probe['sessions'] = [dict(name=profile['id'], game=profile['id'], identity=first, checks=copy.deepcopy(checks))]
    validate(probe)
    return probe


def encoded(value, limit=PLAN_BYTES):
    raw = (json.dumps(value, indent=2, allow_nan=False) + '\n').encode('utf8')
    require(len(raw) <= limit, 'External batch file exceeds its bound')
    return raw


def exclusive(path, raw):
    with path.open('xb') as stream:
        stream.write(raw)


def run(value, output, identify, read, *, read_check=None, read_pair_check=None, clock=time.monotonic, sleep=time.sleep):
    """Legacy reader takes a session; read_check also takes its selected limits.

    Neither orchestration nor recorder controls UI. The per-check provider keeps
    mixed legacy/clock batches from reading undeclared fields.
    """
    value = copy.deepcopy(value); planned = validate(value); raw_plan = encoded(value)
    output = Path(output); output_preflight(output)
    output.mkdir()  # Exclusive, including an existing empty directory.
    exclusive(output/'manifest.json', raw_plan)
    started = clock()
    result = dict(format='fdkss.memory-state-batch', version=1, status='running', scope=SCOPE,
                  owner_progress_tested=False, native_api_tested=False, started_utc=utc(),
                  manifest_sha256=hashlib.sha256(raw_plan).hexdigest(), planned_checks=planned, checks=[])
    try:
        for session in value['sessions']:
            profile = select_profile(session['game'], 'core-lifecycle')
            def identity():
                observed = copy.deepcopy(identify(session))
                identity_check(observed, profile, require_attachment=False)
                require(observed == session['identity'], 'Fresh process/image/observed modules differ from batch pins')
                return observed
            for check in session['checks']:
                remaining = value['budget_seconds'] - (clock()-started)
                if remaining < .1:
                    raise TimeoutError('External batch budget cannot start another bounded check')
                limits = check['limits']; timeout = min(limits['timeout_seconds'], remaining)
                framework = limits.get('framework_timing',False)
                application = limits.get('application_timing',False)
                pair = (lambda:read_pair_check(session,limits)) if read_pair_check is not None and (framework or application) else None
                trace = record(profile, identity, lambda: read_check(session,limits) if read_check is not None else read(session), samples=limits['samples'], timeout=timeout,
                               interval=limits['interval_seconds'], state_id=limits['state_id'],
                               scene_identifier=limits['scene_identifier'], map_id=limits['map_id'],
                               framework_timing=framework,application_timing=application,read_pair=pair,
                               expected_pid=session['identity']['pid'], expected_creation=session['identity']['creation_filetime'],
                               clock=clock, sleep=sleep)
                raw = encoded(trace, MAX_BYTES); name = f'trace-{len(result["checks"])+1:03d}.json'
                exclusive(output/name, raw)
                result['checks'].append(dict(session=session['name'], check=check['name'], receipt=name,
                                             sha256=hashlib.sha256(raw).hexdigest(), timeout_seconds=timeout))
                if trace['status'] not in ('stored-recorded', 'stored-condition-met'):
                    result['status'] = 'interrupted' if trace['status'] == 'interrupted' else 'failed'
                    break
            if result['status'] != 'running':
                break
        if result['status'] == 'running':
            result['status'] = 'passed'
    except (Exception, KeyboardInterrupt) as error:
        result.update(status='interrupted' if isinstance(error, KeyboardInterrupt) else 'timed-out' if isinstance(error, TimeoutError) else 'failed',
                      error=dict(type=type(error).__name__, message=str(error)[:512]))
    elapsed = clock()-started
    if elapsed >= value['budget_seconds']:
        result['status'] = 'timed-out'
    result.update(completed_utc=utc(), seconds=round(elapsed, 4))
    exclusive(output/'result.json', encoded(result))
    return result


def audit(path):
    path = Path(path); path = path/'result.json' if path.is_dir() else path
    result = dict(format='fdkss.memory-state-batch-report', version=1, status='failed', scope=SCOPE,
                  owner_progress_tested=False, native_api_tested=False)
    try:
        value, result_hash = load(regular(path), limit=PLAN_BYTES)
        require(isinstance(value, dict) and value.get('status') == 'passed', 'Batch is not a complete success; no subset promotion')
        fields(value, 'format version status scope owner_progress_tested native_api_tested started_utc completed_utc manifest_sha256 planned_checks checks seconds')
        require(value['format'] == 'fdkss.memory-state-batch' and type(value['version']) is int and value['version'] == 1
                and value['scope'] == SCOPE and value['owner_progress_tested'] is False and value['native_api_tested'] is False,
                'Invalid external batch format/scope')
        plan_path = path.parent/'manifest.json'; plan, plan_hash = load(regular(plan_path), limit=PLAN_BYTES)
        planned = validate(plan)
        require(value['manifest_sha256'] == plan_hash and type(value['planned_checks']) is int and value['planned_checks'] == planned,
                'Stored batch manifest/count differs')
        require(number(value['seconds']) and value['seconds'] <= round(plan['budget_seconds'], 4), 'Stored batch exceeds deadline')
        timestamp(value['started_utc']); timestamp(value['completed_utc'])
        rows = value['checks']; require(isinstance(rows, list) and len(rows) == planned, 'Missing or continued stored checks')
        sequence = [(s, c) for s in plan['sessions'] for c in s['checks']]
        receipts = []; seen = set(); pins = []; seconds = 0
        for index, (row, (session, check)) in enumerate(zip(rows, sequence), 1):
            fields(row, 'session check receipt sha256 timeout_seconds')
            require(row['session'] == session['name'] and row['check'] == check['name'] and row['receipt'] == f'trace-{index:03d}.json',
                    'Stored check order/path differs')
            require(number(row['timeout_seconds']) and .1 <= row['timeout_seconds'] <= check['limits']['timeout_seconds'],
                    'Stored effective timeout differs')
            child = path.parent/row['receipt']; trace, digest = load(regular(child), limit=MAX_BYTES)
            require(digest == row['sha256'] and digest not in seen, 'Changed or duplicate stored child')
            seen.add(digest)
            checked = check_trace(trace); require(checked['status'] == 'passed', 'Failed stored child')
            require(trace['game'] == session['game'] and equal(trace['identity'], session['identity']), 'Stored child identity differs from batch')
            expected = dict(check['limits'], timeout_seconds=row['timeout_seconds'])
            require(equal(trace['limits'], expected), 'Stored child definition differs')
            seconds += trace['seconds']
            pins.append((child, digest))
            receipts.append(dict(session=session['name'], check=check['name'], sha256=digest,
                                 stored_observations=checked['stored_observations'], transition_gaps=checked['transition_gaps'],
                                 attachment_observed=checked['attachment_observed'], last=checked['last']))
        require(seconds <= value['seconds'] + planned*.0001, 'Stored child durations exceed batch duration')
        for child, digest in pins:
            require(load(regular(child), limit=MAX_BYTES)[1] == digest, 'Stored child changed during replay')
        require(load(regular(plan_path), limit=PLAN_BYTES)[1] == plan_hash and load(regular(path), limit=PLAN_BYTES)[1] == result_hash,
                'Stored batch inputs changed during replay')
        result.update(status='passed', sessions=len(plan['sessions']), checks=receipts,
                      stored_observations=sum(r['stored_observations'] for r in receipts),
                      timing='Rounded recorded budgets only; no fresh identity, authentication or native progress proof')
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError, RecursionError):
        result['error'] = 'Incomplete, malformed or inconsistent external stored-state batch'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__); commands = parser.add_subparsers(dest='command', required=True)
    prep = commands.add_parser('prepare'); prep.add_argument('--game', required=True); prep.add_argument('--pid', type=int)
    prep.add_argument('--creation-filetime', type=int); prep.add_argument('--checks-from', nargs='+', type=Path, default=[])
    prep.add_argument('--samples', type=int); prep.add_argument('--timeout', type=float); prep.add_argument('--interval', type=float)
    prep.add_argument('--state-id', type=int); prep.add_argument('--scene-identifier'); prep.add_argument('--map-id')
    prep.add_argument('--framework-timing',action='store_true',default=None,help='Include pinned Daybreak I/II, Horizon or original-frame Kyoto clock words')
    prep.add_argument('--application-timing',action='store_true',default=None,help='Include pinned original and Proud Nordics Application timing words')
    prep.add_argument('--budget', type=float, default=30); prep.add_argument('--output', type=Path); prep.add_argument('--plan', action='store_true')
    execute = commands.add_parser('run'); execute.add_argument('manifest', type=Path); execute.add_argument('--output', type=Path)
    execute.add_argument('--plan', action='store_true')
    replay = commands.add_parser('report'); replay.add_argument('receipt', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'report':
            result = audit(args.receipt); print(json.dumps(result, indent=2)); return 0 if result['status'] == 'passed' else 1
        if args.output is not None:
            output_preflight(args.output)
        if args.command == 'prepare':
            profile, checks, pins = checked_inputs(args.game, args.checks_from, samples=args.samples, timeout=args.timeout,
                interval=args.interval, state_id=args.state_id, scene_identifier=args.scene_identifier, map_id=args.map_id,
                framework_timing=args.framework_timing, application_timing=args.application_timing)
            budget_check(args.budget)
            require(args.pid is None or 0 < args.pid <= 0xffffffff, 'Invalid selected PID')
            require(args.creation_filetime is None or 0 < args.creation_filetime <= 0xffffffffffffffff, 'Invalid selected creation identity')
            if args.plan:
                print(json.dumps(dict(status='planned', game=args.game, checks=checks, budget_seconds=args.budget, scope=SCOPE))); return 0
            require(sys.platform == 'win32' and args.pid is not None and args.output is not None, 'Windows, explicit existing PID and new manifest required')
            from runtime_status import process_identity
            value = prepare(profile, checks, lambda: process_identity(args.pid, profile), budget=args.budget,
                            expected_pid=args.pid, expected_creation=args.creation_filetime)
            for path, digest in pins:
                require(load(regular(path), limit=MAX_BYTES)[1] == digest, 'Source trace changed during preparation')
            exclusive(args.output, encoded(value)); print(json.dumps(dict(status='prepared', checks=len(checks), scope=SCOPE))); return 0
        value, _ = load(regular(args.manifest), limit=PLAN_BYTES); count = validate(value)
        if args.plan:
            print(json.dumps(dict(status='planned', sessions=len(value['sessions']), checks=count, scope=SCOPE))); return 0
        require(sys.platform == 'win32' and args.output is not None, 'Windows and new output directory required')
        from runtime_status import process_identity
        from memory_state_trace import capture,capture_pair
        result = run(value, args.output, lambda s: process_identity(s['identity']['pid'], select_profile(s['game'], 'core-lifecycle')),
                     None,read_check=lambda s,limits: capture(s['identity']['pid'], select_profile(s['game'], 'core-lifecycle'),
                                                           framework_timing=limits.get('framework_timing',False),
                                                           application_timing=limits.get('application_timing',False)),
                     read_pair_check=lambda s,limits:capture_pair(s['identity']['pid'],select_profile(s['game'],'core-lifecycle'),
                                                                  application_timing=limits.get('application_timing',False)))
        print(json.dumps(dict(status=result['status'], completed_checks=len(result['checks']), scope=SCOPE)))
        return 0 if result['status'] == 'passed' else 1
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as error:
        print(json.dumps(dict(status='refused', reason=str(error)[:512], scope=SCOPE))); return 2


if __name__ == '__main__':
    raise SystemExit(main())
