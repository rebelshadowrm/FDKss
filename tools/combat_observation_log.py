"""Validate and replay bounded JSON sessions exported by CombatObservation."""
from collections import Counter, deque
import hashlib
import json
import math
import re

from combat_observations import encode, log_rows, output_file


LOG_FORMAT = 'fdkss.combat-observation-log'
JOURNAL_FORMAT = 'fdkss.combat-observation-journal'
JOURNAL_REPLAY_FORMAT = 'fdkss.combat-observation-journal-replay'
CAPACITY = 96
MAX_BYTES = 65536
SOURCES = {'activity': ('battle_activity', 'turn_battle', 'wave_battle'),
           'resources': ('player_resources', 'player_health', 'controlled_party_member', 'party_member'),
           'resource_change': ('status.resource_change',)}
COMMON = {'kind', 'basis', 'sequence', 'state', 'order'}


def object_fields(value, required, optional=()):
    return isinstance(value, dict) and required <= value.keys() <= required.union(optional)


def integer(value, minimum=1, maximum=2**63 - 1):
    return type(value) is int and minimum <= value <= maximum


def unique_fields(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('Duplicate JSON field in combat log')
    return value


def finite(value):
    return ((type(value) is int and -(2**63) <= value < 2**63) or
            (type(value) is float and math.isfinite(value)))


def validate_activity(row, previous, truncated, windows):
    state, basis = row['state'], row['basis']
    window_id, boundary = row.get('window_id'), row.get('boundary')
    active = state == 'active'
    sky = basis == 'battle_activity'
    present = state in ('active', 'inactive')
    required = COMMON | ({'roster_count'} if sky and present else set())
    if sky and active:
        required.add('raw_flags')
    if (state not in ('active', 'inactive', 'unavailable', 'interrupted') or
            not object_fields(row, required, {'window_id', 'boundary'}) or
            ('roster_count' in row and not integer(row['roster_count'], 0, 70)) or
            ('raw_flags' in row and not integer(row['raw_flags'], 0, 0xffffffff)) or
            ('window_id' in row and not integer(window_id)) or
            ('boundary' in row and boundary not in ('observed_start', 'initially_active', 'observed_end', 'lost'))):
        raise ValueError('Invalid battle activity record')

    initially_truncated = previous is None and truncated
    if not initially_truncated:
        prior_state = previous and previous['state']
        if prior_state == 'active':
            expected = None if active else 'observed_end' if state == 'inactive' else 'lost'
            valid = window_id == previous['window_id'] and boundary == expected
        elif active:
            expected = 'observed_start' if prior_state == 'inactive' else 'initially_active'
            valid = boundary == expected
        else:
            valid = window_id is None and boundary is None
    elif active:
        valid = boundary in (None, 'observed_start', 'initially_active')
    else:
        valid = boundary is None if window_id is None else boundary == ('observed_end' if state == 'inactive' else 'lost')
    if not valid or ((active or boundary) and window_id is None):
        raise ValueError('Inconsistent sampled battle window boundary')

    opening = boundary in ('observed_start', 'initially_active')
    if window_id is None:
        return
    if opening or initially_truncated:
        if ((windows and window_id != windows[-1]['window_id'] + 1) or
                (not windows and not truncated and window_id != 1)):
            raise ValueError('Nonconsecutive sampled battle window')
        windows.append(dict(window_id=window_id, opening=boundary if opening else 'evicted',
                            open_order=row['order'] if opening else None, closing='capture_stopped', close_order=None))
    if boundary in ('observed_end', 'lost'):
        windows[-1].update(closing=boundary, close_order=row['order'])


def validate_resources(row, previous, last_scope, truncated, party_id):
    state = row['state']
    fixed_party = row['basis'] == 'party_member'
    party = fixed_party or row['basis'] == 'controlled_party_member'
    if fixed_party and (not integer(row.get('party_id'), 1, 2) or row['party_id'] != party_id):
        raise ValueError('Resource record differs from the fixed party ID')
    if state != 'present':
        allowed = ('unavailable', 'interrupted') if party else ('unavailable', 'transition', 'read_failed')
        required = COMMON | ({'party_id'} if fixed_party else set())
        if state not in allowed or not object_fields(row, required):
            raise ValueError('Invalid unavailable resource record')
        return last_scope

    required = COMMON | {'scope', 'subject', 'values'} | ({'party_id'} if party else set())
    if fixed_party:
        required.add('controlled')
    keys = {'hp', 'ep', 'cp'} if row['basis'] == 'player_resources' else {'hp'}
    subject = 'party_member' if fixed_party else 'selected_character'
    if (not object_fields(row, required) or not integer(row['scope']) or row['subject'] != subject or
            fixed_party and type(row['controlled']) is not bool or
            party and not integer(row['party_id'], 1, 2) or not object_fields(row['values'], keys)):
        raise ValueError('Invalid sampled resource record')
    scope = row['scope']
    comparable = previous is not None and previous.get('scope') == scope
    missing_prefix = previous is None and truncated
    if last_scope is not None:
        expected = last_scope if comparable else last_scope + 1
        if scope != expected or (comparable and row.get('party_id') != previous.get('party_id')):
            raise ValueError('Inconsistent resource scope')
    if last_scope is None and not truncated and scope != 1:
        raise ValueError('Missing resource baseline')
    for name, value in row['values'].items():
        if not object_fields(value, {'current', 'maximum'}, {'delta'}):
            raise ValueError('Invalid resource values')
        if any(not finite(n) or not party and type(n) is not int for n in value.values()):
            raise ValueError('Invalid sampled resource number')
        if value['current'] < 0 or value['maximum'] < 0:
            raise ValueError('Negative sampled resource amount')
        if row['basis'] == 'player_health' and not value['current'] <= value['maximum'] <= 0x7fffffff:
            raise ValueError('Selected integer HP exceeds its verified range')
        if comparable and value.get('delta') != value['current'] - previous['values'][name]['current']:
            raise ValueError('Delta differs from retained samples')
        if not comparable and not missing_prefix and 'delta' in value:
            raise ValueError('Delta crosses an unavailable resource scope')
    return scope


def validate_resource_target(target, *, with_status=False):
    if not isinstance(target, dict):
        return False
    state = target.get('state')
    if state in ('absent', 'unavailable'):
        return object_fields(target, {'state'})
    required = {'state', 'matches', 'roster_count'}
    if state == 'unique':
        required.add('index')
        if with_status:
            required.add('status_word')
    if not object_fields(target, required):
        return False
    count, matches = target['roster_count'], target['matches']
    if not integer(count, 0, 70) or not integer(matches, 0, count):
        return False
    if state == 'unique':
        return (matches == 1 and integer(target['index'], 0, count - 1) and
                (not with_status or integer(target['status_word'], 0, 0xffffffff)))
    return state == 'unlisted' and matches == 0 or state == 'ambiguous' and matches > 1


def validate_resource_change(row, *, with_target_status=False):
    required = COMMON | {'resource', 'operation', 'request', 'before', 'maximum', 'target'}
    copied = row['state'] == 'copied'
    if copied:
        required |= {'after', 'after_maximum', 'delta'}
    optional = set() if copied else {'copy_error'}
    if (row['state'] not in ('copied', 'unavailable') or not object_fields(row, required, optional) or
            row['resource'] not in ('hp', 'ep', 'cp') or row['operation'] not in ('set', 'add') or
            not integer(row['request'], -0x80000000, 0x7fffffff) or
            not integer(row['maximum'], 0, 0x7fffffff) or not integer(row['before'], 0, row['maximum']) or
            not validate_resource_target(row['target'], with_status=with_target_status)):
        raise ValueError('Invalid resource setter observation')
    if copied:
        if (not integer(row['after_maximum'], 0, 0x7fffffff) or not integer(row['after'], 0, row['after_maximum']) or
                type(row['delta']) is not int or row['delta'] != row['after'] - row['before']):
            raise ValueError('Invalid resource setter readback')
    elif (row['target']['state'] != 'unavailable' or 'copy_error' in row and
          (not isinstance(row['copy_error'], str) or not 0 < len(row['copy_error']) <= 512)):
        raise ValueError('Invalid unavailable resource setter observation')


def decode_log_json(raw):
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
    except RecursionError as error:
        raise ValueError('Invalid combat log nesting') from error


def validate_header(log, format_name, extra):
    required = {'format', 'version', 'sources'} | extra
    if (not object_fields(log, required, {'build_sha256'}) or log['format'] != format_name or
            not integer(log['version'], 1, 5) or
            'build_sha256' in log and (not isinstance(log['build_sha256'], str) or
                                      not re.fullmatch('[0-9a-f]{64}', log['build_sha256']))):
        raise ValueError('Invalid combat log header')
    sources = log['sources']
    if (not object_fields(sources, {'action_attribution'}, {*SOURCES, 'party_id', 'party_ids', 'resource_target_status'}) or
            sources['action_attribution'] is not False or
            not any(key in sources for key in SOURCES) or ('resource_change' in sources) != (log['version'] in (2, 5)) or
            ('resource_target_status' in sources) != (log['version'] == 5) or
            ('resource_target_status' in sources and sources['resource_target_status'] != 'roster_status_word') or
            any(sources[key] not in SOURCES[key] for key in SOURCES if key in sources)):
        raise ValueError('Invalid combat log sources')
    fixed_party = sources.get('resources') == 'party_member'
    single, paired = log['version'] == 3, log['version'] == 4
    if (fixed_party != (single or paired) or single != ('party_id' in sources) or
            paired != ('party_ids' in sources) or single and not integer(sources['party_id'], 1, 2)):
        raise ValueError('Invalid fixed party resource source')
    if paired:
        ids = sources['party_ids']
        if ids != [1, 2] or not all(type(party_id) is int for party_id in ids):
            raise ValueError('Invalid paired party resource source')


def stream_name(row, sources):
    kind = row['kind']
    if kind == 'resources' and 'party_ids' in sources:
        return f"resources:{row['party_id']}"
    return kind


def source_streams(sources):
    for kind in SOURCES:
        if kind == 'resources' and 'party_ids' in sources:
            yield from (f'resources:{party_id}' for party_id in sources['party_ids'])
        elif kind in sources:
            yield kind


def checked_records(rows, dropped, sources, windows):
    previous, truncated, scopes = {}, {}, {}
    with_target_status = 'resource_target_status' in sources
    for order, row in enumerate(rows, dropped + 1):
        if not isinstance(row, dict) or not COMMON <= row.keys():
            raise ValueError('Missing combat observation fields')
        kind, sequence = row['kind'], row['sequence']
        if (not isinstance(kind, str) or kind not in SOURCES or kind not in sources or row['basis'] != sources[kind] or
                not integer(row['order'], order, order) or not integer(sequence, 1, order)):
            raise ValueError('Invalid combat observation stream or order')
        party_id = sources.get('party_id')
        if kind == 'resources' and 'party_ids' in sources:
            party_id = row.get('party_id')
            if not integer(party_id, 1, 2):
                raise ValueError('Resource record differs from the paired party IDs')
        name = stream_name(row, sources)
        prior = previous.get(name)
        if ((prior is not None and sequence != prior['sequence'] + 1) or
                (prior is None and sequence > dropped + 1)):
            raise ValueError('Nonconsecutive combat observation sequence')
        if prior is None:
            truncated[name] = sequence > 1
        if kind == 'activity':
            validate_activity(row, prior, truncated[name], windows)
        elif kind == 'resources':
            scopes[name] = validate_resources(row, prior, scopes.get(name), truncated[name], party_id)
        else:
            validate_resource_change(row, with_target_status=with_target_status)
        previous[name] = row
        yield row


def compact_stream_retention(records, dropped, sources):
    retained = Counter()
    evicted = {}
    for row in records:
        stream = stream_name(row, sources)
        retained[stream] += 1
        evicted.setdefault(stream, row['sequence'] - 1)
    unassigned = dropped - sum(evicted.values())
    streams = tuple(source_streams(sources))
    absent = [stream for stream in streams if stream not in retained]
    if unassigned < 0 or (unassigned and not absent):
        raise ValueError('Compact combat log eviction count disagrees with stream sequences')
    absent_evicted = unassigned if len(absent) == 1 or unassigned == 0 else None
    return {stream: dict(retained=retained[stream], evicted=evicted.get(stream, absent_evicted))
            for stream in streams}


def read_log(raw, *, stream_retention=None):
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError('Invalid combat log size')
    log = decode_log_json(raw)
    validate_header(log, LOG_FORMAT, {'dropped_records', 'records'})
    rows, dropped = log['records'], log['dropped_records']
    if (not integer(dropped, 0) or not isinstance(rows, list) or len(rows) > CAPACITY or
            (dropped > 0 and len(rows) != CAPACITY)):
        raise ValueError('Invalid combat log retention bounds')
    windows = []
    log['records'] = list(checked_records(rows, dropped, log['sources'], windows))
    retention = compact_stream_retention(log['records'], dropped, log['sources'])
    if stream_retention is not None:
        stream_retention.update(retention)
    return log, windows


def export_log_replay(source, output):
    with source.open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    log, windows = read_log(raw)
    header = {key: value for key, value in log.items() if key != 'records'}
    header.update(format='fdkss.combat-observation-replay', log_sha256=hashlib.sha256(raw).hexdigest(),
                  activity_windows=windows, retained_records=len(log['records']))
    with output_file(output) as stream:
        stream.write(encode(header))
        for row in log['records']:
            stream.write(encode(row))


def export_journal_replay(source, output, number=1):
    if not integer(number):
        raise ValueError('Journal number must be positive')
    with source.open('rb') as stream:
        entries = log_rows(stream, number, b'[CombatObservation] {', decode=decode_log_json)
        start = next(entries, None)
        validate_header(start, JOURNAL_FORMAT, {'kind'})
        if start['kind'] != 'start':
            raise ValueError('Missing combat journal start')
        stop_count = None

        def records():
            nonlocal stop_count
            for row in entries:
                if row.get('kind') == 'stop':
                    if not object_fields(row, {'kind', 'records'}) or not integer(row['records'], 0):
                        raise ValueError('Invalid combat journal stop')
                    stop_count = row['records']
                    return
                yield row

        header = {key: value for key, value in start.items() if key != 'kind'}
        header.update(format=JOURNAL_REPLAY_FORMAT, journal_number=number)
        encoded = encode(header)
        digest = hashlib.sha256(encoded)
        windows = deque(maxlen=1)
        count = 0
        with output_file(output) as dest:
            dest.write(encoded)
            for count, row in enumerate(checked_records(records(), 0, start['sources'], windows), 1):
                encoded = encode(row)
                digest.update(encoded)
                dest.write(encoded)
            if count != stop_count:
                raise ValueError('Combat journal is missing its stop or the record count disagrees')
            open_window = windows[-1]['window_id'] if windows and windows[-1]['closing'] == 'capture_stopped' else None
            dest.write(encode(dict(records=count, sha256=digest.hexdigest(), open_window_id=open_window)))
