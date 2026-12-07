"""Bounded tests on existing attachments, with no launch, focus or game input."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import ntpath
from pathlib import Path, PureWindowsPath
import re
import sys
import time

import game_state_trace
import live_actor_query
from live_actor_query_report import identity_check
from run_game_tests import select_profile

MAX_MANIFEST = 65536
MAX_CHECKS = 32
SCOPE = ('Passive existing-session observations only; no focus/input/launch/attachment '
         'or game lifecycle cleanup, no native acceptance or receiver lifetime')


class PassiveError(ValueError):
    pass


def require(value, message):
    if not value:raise PassiveError(message)


def keys(value, required, optional=''):
    require(isinstance(value, dict) and set(required.split()) <= set(value) <= set((required+' '+optional).split()),
            'Unexpected passive manifest fields')


def name(value):
    return isinstance(value, str) and re.fullmatch('[a-z][a-z0-9-]{0,47}', value) is not None and not ntpath.isreserved(value)


def validate(value):
    keys(value, 'format version budget_seconds sessions checks')
    require(value['format'] == 'fdkss.passive-game-tests' and type(value['version']) is int and value['version'] == 1,
            'Unsupported passive manifest')
    require(type(value['budget_seconds']) in (int, float) and .1 <= value['budget_seconds'] <= 60, 'Budget must be .1..60 seconds')
    sessions, checks = value['sessions'], value['checks']
    require(isinstance(sessions, list) and 1 <= len(sessions) <= 8 and isinstance(checks, list) and 1 <= len(checks) <= MAX_CHECKS,
            'Expected 1..8 sessions and1..32 checks')
    selected = {}; pids = set()
    for session in sessions:
        keys(session, 'id game pid creation_filetime mod module_path module_sha256')
        require(name(session['id']) and session['id'] not in selected, 'Unique safe session IDs required')
        profile = select_profile(session['game'], 'core-lifecycle')
        require(type(session['pid']) is int and 0 < session['pid'] <= 0xffffffff and session['pid'] not in pids and
                type(session['creation_filetime']) is int and 0 < session['creation_filetime'] <= 0xffffffffffffffff,
                'Unique bounded PID and fresh creation identity required')
        pids.add(session['pid'])
        mod = session['mod']; module = session['module_path']
        require(isinstance(mod, str) and 0 < len(mod.encode('utf8')) <= 255 and not any(ord(c)<32 for c in mod), 'Invalid existing mod name')
        require(isinstance(module, str) and len(module) <= 32767 and not any(ord(c)<32 for c in module) and
                PureWindowsPath(module).is_absolute() and PureWindowsPath(module).name.lower() == 'fdkss.dll' and
                isinstance(session['module_sha256'], str) and re.fullmatch('[0-9a-f]{64}', session['module_sha256']) is not None,
                'Explicit absolute FDKss module path/hash required')
        selected[session['id']] = (session, profile)
    ids = set()
    for check in checks:
        base = 'id session kind samples timeout interval'
        kind = check.get('kind') if isinstance(check, dict) else None
        require(kind in ('core', *live_actor_query.KINDS), 'Unsupported passive check kind')
        keys(check, base + (' criteria max_records' if kind != 'core' else ''),
             'state_id current_scene scene_identifier framework_timing application_timing' if kind == 'core' else '')
        require(name(check['id']) and check['id'] not in ('manifest', 'result') and check['id'] not in ids and isinstance(check['session'], str) and check['session'] in selected,
                'Unique safe check IDs and a declared session required')
        ids.add(check['id']); profile = selected[check['session']][1]
        if kind == 'core':
            require('framework_timing' not in check or check['framework_timing'] is True,
                    'Framework timing selection must be true or omitted')
            require('application_timing' not in check or check['application_timing'] is True,
                    'Application timing selection must be true or omitted')
            game_state_trace.validate_options(check['samples'], check['timeout'], check['interval'], check.get('state_id'), profile,
                                               check.get('current_scene', False), check.get('scene_identifier'),
                                               check.get('framework_timing', False), check.get('application_timing', False))
        else:
            live_actor_query.validate_options(profile, kind, check['criteria'], check['samples'], check['timeout'], check['interval'], check['max_records'])
    require(set(selected) == {row['session'] for row in checks}, 'Unused passive session declaration')
    return selected


def load_manifest(path):
    with Path(path).open('rb') as stream:raw = stream.read(MAX_MANIFEST+1)
    require(len(raw) <= MAX_MANIFEST, 'Passive manifest exceeds64KiB')
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'Duplicate manifest field'); result[key] = value
        return result
    try:
        value = json.loads(raw.decode('utf8'), object_pairs_hook=pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite manifest number')))
    except (UnicodeError, RecursionError, ValueError) as error:
        raise ValueError('Invalid bounded JSON passive manifest') from error
    validate(value)
    return value, raw


def pinned_identity(session, profile, identify):
    value = copy.deepcopy(identify(session, profile)); identity_check(value, profile)
    require(value['pid'] == session['pid'] and value['creation_filetime'] == session['creation_filetime'], 'Requested process identity changed')
    # Refuse ambiguity from retired/other attachments rather than choosing one.
    require(len(value['modules']) == 1 and
            PureWindowsPath(value['modules'][0]['path']) == PureWindowsPath(session['module_path']) and
            value['modules'][0]['disk_sha256'] == session['module_sha256'], 'Requested sole FDKss attachment differs')
    return value


def identify_live(session, profile):
    from runtime_status import process_identity
    return process_identity(session['pid'], profile)


def sample_live(check, session, profile, timeout):
    options = dict(samples=check['samples'], timeout=timeout, interval=check['interval'], expected_creation=session['creation_filetime'])
    if check['kind'] == 'core':
        return game_state_trace.live_record(session['pid'], profile, session['mod'], Path(__file__).resolve().parents[1],
            state_id=check.get('state_id'), with_current_scene=check.get('current_scene', False),
            scene_identifier=check.get('scene_identifier'), with_framework_timing=check.get('framework_timing', False),
            with_application_timing=check.get('application_timing', False), **options)
    return live_actor_query.live_record(session['pid'], profile, check['kind'], check['criteria'], session['mod'],
        Path(__file__).resolve().parents[1], maximum=check['max_records'], **options)


def run(value, output, *, raw=None, identify=identify_live, sample=sample_live, clock=time.monotonic):
    sessions = validate(value) # Complete offline validation precedes any process access or output.
    encoded = json.dumps(value, separators=(',', ':'), allow_nan=False).encode('utf8') if raw is None else raw
    require(len(encoded) <= MAX_MANIFEST and json.loads(encoded) == value, 'Manifest bytes differ from validated plan')
    output = Path(output); output.mkdir(parents=True, exist_ok=False)
    (output/'manifest.json').write_bytes(encoded)
    started = clock(); deadline = started + value['budget_seconds']; identities = {}
    result = dict(format='fdkss.passive-game-test-result', version=1, scope=SCOPE, status='running',
        started_utc=datetime.now(timezone.utc).isoformat(), manifest_sha256=hashlib.sha256(encoded).hexdigest(),
        checks=[], identities={}, budget_seconds=value['budget_seconds'], lifecycle='Existing sessions are preserved; no detach/exit/save restoration is performed')
    def guard(session, profile):
        current = pinned_identity(session, profile, identify)
        if session['id'] in identities:require(current == identities[session['id']], 'Process/module identity changed during passive tests')
        return current
    try:
        for key, (session, profile) in sessions.items():
            require(clock() < deadline, 'Passive budget exhausted before identity preflight')
            identities[key] = guard(session, profile)
            result['identities'][key] = copy.deepcopy(identities[key])
        result['identities'] = copy.deepcopy(identities)
        for check in value['checks']:
            if (output/'STOP').exists():
                result.update(status='stopped', reason='STOP requested between read-only checks'); break
            remaining = deadline-clock()
            if remaining < .1:
                result.update(status='budget-exhausted', reason='No budget for another read-only check'); break
            session, profile = sessions[check['session']]
            before = guard(session, profile)
            remaining = deadline-clock()
            if remaining < .1:
                result.update(status='budget-exhausted', reason='Identity check consumed remaining budget'); break
            limit = min(check['timeout'], remaining)
            receipt = sample(check, session, profile, limit)
            if check['kind'] != 'core':
                query_bytes = json.dumps(check['criteria'], separators=(',', ':'), allow_nan=False).encode('utf8')
                query_path = check['id']+'.query.json'; (output/query_path).write_bytes(query_bytes)
                receipt.update(mod=session['mod'], query_sha256=hashlib.sha256(query_bytes).hexdigest())
            receipt_path = check['id']+'.json'
            data = (json.dumps(receipt, indent=2, allow_nan=False)+'\n').encode('utf8'); (output/receipt_path).write_bytes(data)
            row = dict(id=check['id'], session=check['session'], kind=check['kind'], receipt=receipt_path, sha256=hashlib.sha256(data).hexdigest(),
                       outcome=receipt['status'], timeout_seconds=limit, status='failed')
            result['checks'].append(row)
            # Preserve a returned receipt even when the outer identity recheck fails.
            after = guard(session, profile)
            require(receipt.get('identity') == before == after, 'Sampler receipt identity differs from session')
            successful = receipt['status'] == 'passed' if check['kind'] == 'core' else receipt['status'] in ('observed', 'condition-met')
            if not successful:
                result.update(status='stopped', reason='Read-only condition failed or timed out; no further requests issued'); break
            observations = receipt.get('observations', [])
            require(observations and all(session['mod'] in observation['evidence']['api']['observation']['mods']
                    if check['kind'] == 'core' else session['mod'] in observation['evidence']['status']['observation']['mods']
                    for observation in observations), 'Requested mod absent from sampler evidence')
            row['status'] = 'passed' if successful and clock() < deadline else 'failed'
            if row['status'] != 'passed':
                result.update(status='stopped', reason='Read-only condition failed or timed out; no further requests issued'); break
        else:result['status'] = 'passed'
    except KeyboardInterrupt:
        result.update(status='interrupted', reason='Interrupted; no further requests issued')
    except Exception as error:
        result.update(status='refused', error=dict(type=type(error).__name__, message=str(error) if isinstance(error, PassiveError) else 'Passive sampler or output validation failed'))
    result.update(completed_utc=datetime.now(timezone.utc).isoformat(), seconds=round(clock()-started, 4),
        planned_checks=len(value['checks']), remaining_checks=len(value['checks'])-len(result['checks']))
    (output/'result.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n', encoding='utf8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--plan', action='store_true', help='Offline validation only; no process queries or output directory')
    parser.add_argument('--output', type=Path, help='New private evidence directory; existing directories refuse')
    args = parser.parse_args()
    try:
        value, raw = load_manifest(args.manifest)
        if args.plan:
            print(json.dumps(dict(status='planned', scope=SCOPE, sessions=len(value['sessions']), checks=len(value['checks']), budget_seconds=value['budget_seconds']))); return 0
        require(args.output is not None and sys.platform == 'win32', 'Windows and a new output directory required for passive execution')
        result = run(value, args.output, raw=raw)
        print(json.dumps({key:result[key] for key in ('status','planned_checks','remaining_checks','seconds')}, allow_nan=False))
        return 0 if result['status'] == 'passed' else 1
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(json.dumps(dict(status='refused', reason='Invalid manifest, platform or output destination'))); return 2


if __name__ == '__main__':raise SystemExit(main())
