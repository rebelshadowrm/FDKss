"""Audit bounded saved query projections without opening games or printing rows."""
import argparse
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import re

import live_actor_query as query
from actor_export_query import compile_predicate, count_matches, load_query
from game_state_trace import check_core
from run_game_tests import select_profile
from runtime_status import validate as validate_status
from verify_framework_restoration import PROFILES as FRAMEWORKS

MAX_BYTES = 8 * 1024 * 1024
MAX_PARENT_BYTES = 64 * 1024 * 1024
SCOPE = ('Saved projection consistency only; no fresh observation, authentication, '
         'whole-snapshot stability, native acceptance or receiver lifetime')


class AuditError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise AuditError(message)


def fields(value, keys):
    require(isinstance(value, dict) and set(value) == set(keys.split()), 'Unexpected receipt fields')


def uint(value, maximum=0xffffffff):
    return type(value) is int and 0 < value <= maximum


def number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def text(value, maximum):
    return isinstance(value, str) and 0 < len(value) <= maximum and not any(ord(c) < 32 for c in value)


def digest(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def load(path, *, limit=MAX_BYTES):
    with Path(path).open('rb') as stream:
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, 'Receipt exceeds '+str(limit)+' byte limit')
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'Duplicate JSON field')
            result[key] = value
        return result
    try:
        value = json.loads(raw.decode('utf8'), object_pairs_hook=pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(AuditError('Nonfinite JSON number')))
    except (ValueError, UnicodeError, RecursionError) as error:
        raise AuditError('Invalid bounded UTF-8 JSON receipt') from error
    return value, hashlib.sha256(raw).hexdigest()


def identity_check(value, profile, *, require_attachment=True):
    require(type(require_attachment) is bool,'Attachment requirement must be boolean')
    fields(value, 'pid creation_filetime path sha256 image_base modules')
    require(uint(value['pid']) and uint(value['creation_filetime'], 0xffffffffffffffff) and
            uint(value['image_base'], 0x7fffffffffff) and value['sha256'] == profile['sha256'],
            'Invalid pinned process identity')
    path = value['path']
    require(text(path, 32767) and PureWindowsPath(path).is_absolute() and
            PureWindowsPath(path).name.lower() == profile['executable'], 'Invalid process path')
    modules = value['modules']
    require(isinstance(modules, list) and (1 if require_attachment else 0) <= len(modules) <= 32, 'Missing/bounded attachment identity required')
    names = set()
    for module in modules:
        fields(module, 'name path base size disk_sha256')
        require(isinstance(module['name'], str) and module['name'].lower() == 'fdkss.dll' and
                text(module['path'], 32767) and PureWindowsPath(module['path']).is_absolute() and
                PureWindowsPath(module['path']).name.lower() == 'fdkss.dll' and
                uint(module['base'], 0x7fffffffffff) and uint(module['size']) and
                module['base'] + module['size'] <= 0x800000000000 and digest(module['disk_sha256']),
                'Invalid recorded FDKss module identity')
        key = (str(PureWindowsPath(module['path'])).lower(), module['base'])
        require(key not in names, 'Duplicate recorded module'); names.add(key)


def projection_check(value, profile, kind, spec, maximum):
    fields(value, 'available stored_references scene_count matched_references records omitted_records')
    require(value['omitted_records'] is None or type(value['omitted_records']) is int,
            'Invalid omitted count')
    packed = query.wire(kind, value)
    decoded = query.decode_projection(packed, profile, kind, maximum)
    require(decoded == value and query.wire(kind, decoded) == packed, 'Projection schema/counts differ')
    predicate, _ = compile_predicate(spec, kind, profile['id'])
    require(all(predicate(row['value']) for row in value['records']), 'Selected row fails declared predicate')
    return packed


def check(value):
    require(isinstance(value, dict) and type(value.get('version')) is int and value['version'] in (1, 2),
            'Unsupported query receipt version')
    version = value['version']
    keys = 'format version game kind scope status started_utc criteria max_records observations gaps condition identity completed_utc seconds summary query_sha256 mod'
    fields(value, keys + (' limits' if version == 2 else ''))
    require(value['format'] == 'fdkss.live-actor-query' and value['scope'] == query.SCOPE,
            'Unsupported query receipt format/scope')
    require(value['status'] in ('observed', 'condition-met', 'unavailable'),
            'Incomplete or unsuccessful query is not accepted evidence')
    profile = select_profile(value['game'], 'core-lifecycle')
    spec, kind, maximum = value['criteria'], value['kind'], value['max_records']
    fields(value['condition'], 'consecutive_samples expected_count')
    samples = value['condition']['consecutive_samples']
    timeout, interval = 60, .2
    if version == 2:
        fields(value['limits'], 'timeout_seconds interval_seconds maximum_attempts')
        timeout, interval = (value['limits'][k] for k in ('timeout_seconds', 'interval_seconds'))
        require(type(value['limits']['maximum_attempts']) is int and value['limits']['maximum_attempts'] == 240,
                'Unexpected attempt limit')
    query.validate_options(profile, kind, spec, samples, timeout, interval, maximum)
    require(value['condition']['expected_count'] == spec.get('expect_count'), 'Count condition differs from criteria')
    require(text(value['mod'], 255) and len(value['mod'].encode('utf8')) <= 255 and digest(value['query_sha256']),
            'Invalid mod/query identity')
    identity_check(value['identity'], profile)
    start, finish = (datetime.fromisoformat(value[k]) for k in ('started_utc', 'completed_utc'))
    require(start.utcoffset() is not None and finish.utcoffset() is not None and finish >= start,
            'Invalid receipt timestamps')
    require(number(value['seconds']), 'Invalid elapsed time')
    observations, gaps = value['observations'], value['gaps']
    require(isinstance(observations, list) and isinstance(gaps, list) and
            1 <= len(observations) + len(gaps) <= 240, 'Observation count bound differs')
    events = []
    for name, rows in (('observation', observations), ('gap', gaps)):
        previous = -1
        for row in rows:
            fields(row, 'elapsed_seconds ' + ('evidence' if name == 'observation' else 'reason') + (' sequence' if version == 2 else ''))
            elapsed = row['elapsed_seconds']
            require(number(elapsed) and previous <= elapsed <= value['seconds'], 'Invalid event timing/order')
            previous = elapsed
            if name == 'gap':
                require(text(row['reason'], 4096), 'Invalid transition reason')
            order = row['sequence'] if version == 2 else elapsed
            require(version == 1 or uint(order, 240), 'Invalid event sequence')
            events.append((order, name, row))
    require(len({row[0] for row in events}) == len(events), 'Ambiguous or duplicate event order')
    events.sort(key=lambda row: row[0])
    if version == 2:
        require([row[0] for row in events] == list(range(1, len(events)+1)), 'Event sequence is incomplete')
    source_hash = hashlib.sha256(query.build_source(profile, kind, spec, maximum).encode('ascii')).hexdigest()
    previous_updates = None; previous_time = -1; streak = 0; byte_count = 0; last = None
    framework = FRAMEWORKS[profile['executable']]
    for index, (_, name, row) in enumerate(events):
        require(row['elapsed_seconds'] >= previous_time, 'Event time regressed'); previous_time = row['elapsed_seconds']
        if name == 'gap':
            streak = 0; continue
        e = row['evidence']
        fields(e, 'before api after status independent_before independent_after lua_source_sha256 reply_bytes atomic')
        require(e['atomic'] is False and e['lua_source_sha256'] == source_hash and uint(e['reply_bytes'], query.MAX_REPLY_BYTES),
                'Query source/reply identity differs')
        byte_count += e['reply_bytes']
        projections = [projection_check(e[key], profile, kind, spec, maximum) for key in ('before', 'api', 'after')]
        require(projections[0] == projections[1] == projections[2], 'Recorded independent/API projections differ')
        status = e['status']
        fields(status, 'format version game observed_utc ready observation scope')
        fields(status['observation'], 'build_sha256 capabilities updates mods')
        fields(status['observation']['updates'], 'source thread count delta_seconds')
        require(type(status['version']) is int and type(status['ready']) is bool and
                datetime.fromisoformat(status['observed_utc']).utcoffset() is not None,
                'Invalid core status version/time')
        canonical = validate_status(status['observation'], profile)
        require(all(status[key] == canonical[key] for key in ('format', 'version', 'game', 'ready', 'scope')),
                'Core status envelope differs')
        require(status['observation']['capabilities'].get(query.KINDS[kind][0]) is True and
                value['mod'] in status['observation']['mods'], 'Query capability/mod is missing')
        for key in ('independent_before', 'independent_after'):
            core = e[key]
            fields(core, 'root table owner_thread atomic frame_body_sha256 entry_jump original_tail_matches body_bytes')
            require(core['atomic'] is False and text(core['root'], 16) and re.fullmatch('0x[0-9a-f]+', core['root']) is not None and
                    uint(int(core['root'], 16), 0x7fffffffffff) and core['table'] == hex(value['identity']['image_base'] + framework['table']) and
                    digest(core['frame_body_sha256']) and type(core['body_bytes']) is int and core['body_bytes'] == framework['body_bytes'],
                    'Recorded Framework contract differs')
        check_core(status, e['independent_before'], e['independent_after'], profile)
        updates = status['observation']['updates']
        require(previous_updates is None or updates['thread'] == previous_updates['thread'] and updates['count'] >= previous_updates['count'],
                'Owner changed or update count regressed')
        advancing = previous_updates is None or updates['count'] > previous_updates['count']
        matches = count_matches(e['api'], spec['expect_count']) if 'expect_count' in spec else True
        streak = streak + 1 if advancing and matches else 0
        previous_updates = updates; last = e['api']
        # Four-decimal stored times can round an in-budget completion to the endpoint.
        if version == 2:
            require(row['elapsed_seconds'] <= round(timeout, 4) and value['seconds'] <= round(timeout, 4), 'Successful receipt exceeded recorded deadline')
        require(streak < samples or index == len(events)-1, 'Recording continued after its successful condition')
    expected_status = ('condition-met' if 'expect_count' in spec else 'observed') if last and last['available'] else 'unavailable'
    require(streak >= samples and value['status'] == expected_status, 'Claimed condition/streak differs from events')
    summary = value['summary']
    fields(summary, 'verified_observations transition_gaps consecutive_matches last reply_bytes')
    projection_check(summary['last'], profile, kind, spec, maximum)
    require(type(summary['verified_observations']) is int and summary['verified_observations'] == len(observations) and
            type(summary['transition_gaps']) is int and summary['transition_gaps'] == len(gaps) and
            type(summary['consecutive_matches']) is int and summary['consecutive_matches'] == streak and
            type(summary['reply_bytes']) is int and summary['reply_bytes'] == byte_count and
            query.wire(kind, summary['last']) == query.wire(kind, last) and summary['last'] == last, 'Recorded summary differs from replay')
    return dict(game=profile['id'], kind=kind, query_status=value['status'], observations=len(observations),
                transition_gaps=len(gaps), consecutive_matches=streak, reply_bytes=byte_count,
                available=last['available'], matched_references=last['matched_references'],
                deadline_limits_recorded=version == 2, lua_source_verified=True)


def audit(path, *, query_path=None, parent_path=None, require_clean_parent=False):
    result = dict(receipt=str(path), status='failed', scope=SCOPE)
    try:
        value, artifact_hash = load(path)
        result.update(check(value), sha256=artifact_hash, query_file_verified=False, parent='unlinked')
        if query_path is not None:
            spec, query_hash = load_query(query_path)
            require(spec == value['criteria'] and query_hash == value['query_sha256'], 'Linked query file differs')
            result['query_file_verified'] = True
        if parent_path is not None:
            parent, parent_hash = load(parent_path, limit=MAX_PARENT_BYTES)
            require(Path(path).resolve().parent == Path(parent_path).resolve().parent, 'Query is outside the parent trial')
            identity = value['identity']; module = parent['module']
            require(parent['format'] == 'fdkss.live-integration' and type(parent['version']) is int and parent['version'] == 1 and
                    parent['scenario'] == 'core-lifecycle' and parent['game'] == value['game'] and
                    parent['launch_pid'] == identity['pid'],
                    'Parent process/profile link differs')
            original, _ = load(Path(parent_path).parent/'identity.json')
            require(all(original[k] == identity[k] for k in ('pid','creation_filetime','path','sha256','image_base')), 'Parent creation/image identity differs')
            require(any(m['base'] == module['base'] and m['path'] == module['path'] and m['disk_sha256'] == module['sha256'] for m in identity['modules']),
                    'Parent attachment link differs')
            declarations = parent['live_actor_query_trials']
            require(isinstance(declarations, list) and 1 <= len(declarations) <= 240, 'Parent query declaration count differs')
            links = [r for r in declarations if r['artifact'] == Path(path).name]
            require(len(links) == 1 and links[0]['kind'] == value['kind'] and links[0]['summary'] == value['summary'], 'Parent query declaration differs')
            from game_test_report import audit as audit_parent
            parent_audit = audit_parent(parent_path)
            result.update(parent='clean' if parent_audit['status'] == 'passed' else 'diagnostic-only', parent_sha256=parent_hash)
        require(not require_clean_parent or result['parent'] == 'clean', 'Clean linked parent receipt required')
        result['status'] = 'passed'
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError, RecursionError, AssertionError) as error:
        result['error'] = str(error) if isinstance(error, AuditError) else 'Malformed receipt or inconsistent profile evidence'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('receipt', type=Path)
    parser.add_argument('--query', type=Path, help='Optional original query file; exact recorded bytes/hash required')
    parser.add_argument('--parent', type=Path, help='Optional same-directory runner result.json; checks its saved cleanup too')
    parser.add_argument('--require-clean-parent', action='store_true')
    args = parser.parse_args()
    value = audit(args.receipt, query_path=args.query, parent_path=args.parent, require_clean_parent=args.require_clean_parent)
    print(json.dumps(value, indent=2, allow_nan=False))
    return 0 if value['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
