"""Bounded historical summaries of owned Actor export artifacts, without raw strings.

This reads files only. It does not establish freshness, independent source
equality, native acceptance, Actor liveness or persistent instance identity.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
import struct

from owned_copy_transfer import MAX_BYTES, PAGE_BYTES

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_ROWS = 32
SCOPE = ('Saved export consistency only; no fresh game observation, independent '
         'source comparison, native acceptance, liveness or persistent identity')
FORMATS = {'fdkss.scene-actors-export': 'records',
           'fdkss.scene-actor-metadata-export': 'metadata',
           'fdkss.scene-actor-spatial-export': 'spatial',
           'fdkss.scene-actor-slots-export': 'slots'}


class ArtifactError(ValueError):
    """A bounded public diagnostic that never embeds artifact values."""


def _require(condition, message):
    if not condition:
        raise ArtifactError(message)


def _uint(value, maximum):
    return type(value) is int and 0 < value <= maximum


def _object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, 'Duplicate JSON object key')
        result[key] = value
    return result


def load(path):
    """Bound both the read and decoded format; preserve an input-content identity."""
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_FILE_BYTES + 1)
    _require(len(raw) <= MAX_FILE_BYTES, 'Export artifact exceeds 8 MiB')
    try:
        value = json.loads(raw.decode('utf8'), object_pairs_hook=_object,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite JSON number')))
    except (UnicodeError, RecursionError, ValueError) as error:
        raise ArtifactError('Invalid bounded UTF-8 JSON export') from error
    check(value)
    return value, hashlib.sha256(raw).hexdigest()


def check(value):
    """Strict saved CLI envelope and copied schema; this does not authenticate it."""
    _require(isinstance(value, dict), 'Expected complete successful CLI export')
    fields = {
        'format', 'version', 'game', 'build_sha256', 'snapshot', 'transfer',
        'scope', 'identity', 'mod'}
    name, version = value.get('format'), value.get('version')
    kind = FORMATS.get(name) if isinstance(name, str) else None
    scoped = kind == 'slots' and version in (2, 3)
    _require(kind is not None and type(version) is int and (version == 1 or scoped),
             'Unsupported Actor export format/version')
    if scoped:
        fields.add('scene_identity')
    if scoped and version == 3:
        fields.add('scene_load_sequence')
    _require(set(value) == fields, 'Expected complete successful CLI export')
    if kind == 'records':
        from scene_actors import PROFILES, validate
    elif kind == 'spatial':
        from scene_actor_spatial import PROFILES, validate
    elif kind == 'slots':
        from export_scene_actor_slots import PROFILES, validate
    else:
        from scene_actor_metadata import PROFILES, validate
    game = value['game']
    _require(isinstance(game, str) and game in PROFILES, 'Unsupported Actor export game')
    profile = PROFILES[game]
    _require(value['build_sha256'] == profile['sha256'], 'Export build differs from exact field profile')
    identity = value['identity']
    identity_fields = {'pid','creation_filetime','path','executable_sha256','image_base'}
    if kind == 'slots':
        identity_fields.add('module')
    _require(isinstance(identity, dict) and set(identity) == identity_fields, 'Invalid export process identity')
    path = identity['path']
    _require(_uint(identity['pid'], 0xffffffff) and
             _uint(identity['creation_filetime'], 0xffffffffffffffff) and
             _uint(identity['image_base'], 0xffffffffffffffff) and
             identity['executable_sha256'] == profile['sha256'] and
             isinstance(path, str) and 1 <= len(path) <= 32767 and
             not any(ord(c) < 32 for c in path) and PureWindowsPath(path).is_absolute() and
             PureWindowsPath(path).name.lower() == profile['executable'].lower(),
             'Export process/build identity differs from profile')
    if kind == 'slots':
        module = identity['module']
        _require(isinstance(module, dict) and set(module) == {'name','base','size','path','disk_sha256'} and
                 isinstance(module['name'], str) and module['name'].lower() == 'fdkss.dll' and
                 _uint(module['base'], 0xffffffffffffffff) and _uint(module['size'], 0xffffffff) and
                 isinstance(module['path'], str) and 1 <= len(module['path']) <= 32767 and
                 not any(ord(c) < 32 for c in module['path']) and PureWindowsPath(module['path']).is_absolute() and
                 PureWindowsPath(module['path']).name.lower() == 'fdkss.dll' and
                 isinstance(module['disk_sha256'], str) and re.fullmatch(r'[0-9a-f]{64}',module['disk_sha256']) is not None,
                 'Invalid direct-slot export module identity')
    _require(isinstance(value['mod'], str) and 1 <= len(value['mod'].encode('utf8')) <= 255 and
             not any(c in value['mod'] for c in '\0\r\n') and
             isinstance(value['scope'], str) and 1 <= len(value['scope']) <= 512,
             'Invalid export mod/scope envelope')
    try:
        snapshot = validate(value['snapshot'], dict(profile, id=game) if kind == 'slots' else profile)
    except ValueError as error:
        raise ArtifactError('Invalid copied Actor schema or profile layout') from error
    transfer = value['transfer']
    if kind == 'slots':
        from export_scene_actor_slots import PAGE_SIZE, page_count, validate_scene_identity, validate_scene_load_sequence
        if scoped:
            try:
                validate_scene_identity(value['scene_identity'], game)
                if version == 3:
                    validate_scene_load_sequence(value['scene_load_sequence'], game)
            except ValueError as error:
                raise ArtifactError('Invalid stored Scene identity in locator export') from error
        _require(isinstance(transfer, dict) and set(transfer) == {'mode','page_size','sweeps','pages'} and
                 transfer['mode'] == 'direct-slot-pages' and
                 all(type(transfer[key]) is int for key in ('page_size','sweeps','pages')) and
                 transfer['page_size'] == PAGE_SIZE and transfer['sweeps'] == 2 and
                 transfer['pages'] == 2 * page_count(snapshot), 'Invalid direct-slot traversal receipt')
        return kind, snapshot
    _require(isinstance(transfer, dict) and set(transfer) == {
        'key', 'bytes', 'pages', 'cleanup_confirmed', 'cleanup_state'}, 'Invalid export transfer receipt')
    _require(isinstance(transfer['key'], str) and
             re.fullmatch(r'__fdkss_owned_[0-9a-f]{32}', transfer['key']) is not None and
             transfer['cleanup_confirmed'] is True and transfer['cleanup_state'] == 'deleted',
             'Successful export requires confirmed owned-cache deletion')
    if kind == 'metadata':
        from export_scene_actor_metadata import wire_bytes
        size = wire_bytes(snapshot)
    elif kind == 'spatial':
        from export_scene_actor_spatial import wire_bytes
        size = wire_bytes(snapshot)
    else:
        wire = None if snapshot is None else dict(
            actor_count=snapshot['actor_count'], scene_count=snapshot['scene_count'], atomic=False,
            actors=[[r['class_name'], r['name_hex'], r['name_hash'], r['update_flags']]
                    for r in snapshot['actors']])
        size = len(json.dumps(wire, separators=(',', ':'), ensure_ascii=True).encode('ascii'))
    _require(4 <= size <= MAX_BYTES and type(transfer['bytes']) is int and
             transfer['bytes'] == size and type(transfer['pages']) is int and
             transfer['pages'] == (size + PAGE_BYTES - 1) // PAGE_BYTES,
             'Export wire byte/page counts differ')
    return kind, snapshot


def _limit(value):
    _require(type(value) is int and 0 <= value <= MAX_ROWS, 'Row limit must be an integer in 0..32')


def _histogram(counts, field, limit):
    rows = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return dict(rows=[{field: key, 'count': count} for key, count in rows[:limit]],
                distinct_omitted=max(0, len(rows) - limit),
                references_omitted=sum(count for _, count in rows[limit:]))


def _fields(kind, row):
    return row['strings'] if kind == 'metadata' else [dict(hex=row['name_hex'], hash=row.get('name_hash'))]


def summarize(value, *, max_rows=16):
    _limit(max_rows)
    kind, snapshot = check(value)
    result = dict(format='fdkss.actor-export-summary', version=1, status='consistent', scope=SCOPE,
                  game=value['game'], build_sha256=value['build_sha256'], export_kind=kind,
                  transfer_pages=value['transfer']['pages'], available=snapshot is not None)
    if kind == 'slots':
        result.update(traversal_passes=value['transfer']['sweeps'], cache_created=False)
        if value['version'] >= 2:
            result['has_scene_identity'] = value['scene_identity'] is not None
        if value['version'] == 3:
            result['scene_load_sequence'] = value['scene_load_sequence']
    else:
        result.update(transfer_bytes=value['transfer']['bytes'], cleanup_confirmed=True)
    if snapshot is None:
        return result
    rows = snapshot['actors']
    classes = Counter(r['class_name'] for r in rows)
    result.update(stored_references=snapshot['actor_count'], scenes=snapshot['scene_count'],
                  distinct_classes=len(classes), classes=_histogram(classes, 'class_name', max_rows))
    if kind == 'spatial':
        translations = {struct.pack('<3f', *r['translation']) for r in rows}
        rotations = {struct.pack('<4f', *r['rotation_xyzw']) for r in rows}
        components = {_spatial_bits(r) for r in rows}
        result['spatial'] = dict(distinct_translations=len(translations), distinct_rotations=len(rotations),
                               distinct_component_records=len(components),
                               duplicate_component_references=len(rows)-len(components))
        return result
    if kind == 'slots':
        from export_scene_actor_slots import MAX_SCENE_SLOTS
        scenes = snapshot['scenes']
        result.update(direct_slots=sum(scene['slot_count'] for scene in scenes),
                      skipped_slots=sum(scene['skipped_slots'] for scene in scenes),
                      truncated_scenes=sum(scene['slot_count'] > MAX_SCENE_SLOTS for scene in scenes))
    else:
        flags = Counter(r['update_flags'] for r in rows)
        result.update(distinct_flag_values=len(flags), flags=_histogram(flags, 'update_flags', max_rows))
    hashes = snapshot['string_hashes'] if kind == 'metadata' else [kind != 'slots']
    slots = []
    for index, hashed in enumerate(hashes):
        fields = [_fields(kind, row)[index] for row in rows]
        nonempty = [s['hex'] for s in fields if s['hex']]
        lengths = Counter(len(s['hex']) // 2 for s in fields)
        slots.append(dict(slot=index + 1, hash_available=hashed,
                          nonempty_references=len(nonempty), distinct_nonempty_values=len(set(nonempty)),
                          duplicate_nonempty_references=len(nonempty) - len(set(nonempty)),
                          distinct_hash_values=len({s['hash'] for s in fields}) if hashed else None,
                          byte_length_min=min(lengths, default=None), byte_length_max=max(lengths, default=None),
                          byte_lengths=[dict(bytes=n, count=count) for n, count in sorted(lengths.items())]))
    result['string_slots'] = slots
    return result


def _multiset(kind, snapshot):
    if kind == 'spatial':
        return Counter((r['class_name'], _spatial_bits(r))
                       for r in ([] if snapshot is None else snapshot['actors']))
    if kind == 'slots':
        return Counter((r['class_name'], r['name_hex']) for r in ([] if snapshot is None else snapshot['actors']))
    return Counter((r['class_name'], r['update_flags'],
                    tuple((s['hex'], s['hash']) for s in _fields(kind, r)))
                   for r in ([] if snapshot is None else snapshot['actors']))


def _spatial_bits(row):
    return struct.pack('<7f', *row['translation'], *row['rotation_xyzw'])


def compare(before, after, *, max_rows=16):
    """Compare multisets of copied values, never pair or identify Actor instances."""
    _limit(max_rows)
    kind, first = check(before)
    other, last = check(after)
    _require((kind, before['game'], before['build_sha256']) ==
             (other, after['game'], after['build_sha256']), 'Compare requires the same export kind/game/build')
    old = _multiset(kind, first)
    new = _multiset(kind, last)
    removed, added = old - new, new - old
    def changes(values):
        classes = Counter()
        for row, count in values.items():
            classes[row[0]] += count
        return dict(references=sum(values.values()),
                    classes=_histogram(classes, 'class_name', max_rows))
    return dict(format='fdkss.actor-export-comparison', version=1, status='consistent', scope=SCOPE,
                comparison='Multisets of copied values; changed instances and persistent identity are unassigned',
                game=before['game'], build_sha256=before['build_sha256'], export_kind=kind,
                same_recorded_process=before['identity'] == after['identity'],
                available_before=first is not None, available_after=last is not None,
                scenes_before=None if first is None else first['scene_count'],
                scenes_after=None if last is None else last['scene_count'],
                stored_references_before=None if first is None else first['actor_count'],
                stored_references_after=None if last is None else last['actor_count'],
                unchanged_value_references=sum((old & new).values()),
                removed_values=changes(removed), added_values=changes(added))


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact', type=Path)
    parser.add_argument('--compare', type=Path, help='Compare a second saved copy as a multiset of values')
    parser.add_argument('--max-rows', type=int, default=16, help='Class/flag display rows, 0..32')
    args = parser.parse_args()
    try:
        value, digest = load(args.artifact)
        result = summarize(value, max_rows=args.max_rows)
        result['artifact_sha256'] = digest
        if args.compare is not None:
            second, second_digest = load(args.compare)
            result['comparison'] = compare(value, second, max_rows=args.max_rows)
            result['comparison']['artifact_sha256'] = second_digest
    except (OSError, ValueError, TypeError, KeyError, UnicodeError) as error:
        # Deliberately omit parser/raw-value excerpts from untrusted artifacts.
        print(json.dumps(dict(format='fdkss.actor-export-summary', version=1,
                              status='rejected', error=type(error).__name__,
                              reason=str(error) if isinstance(error, ArtifactError) else 'Cannot read valid export artifact',
                              scope=SCOPE)))
        return 1
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
