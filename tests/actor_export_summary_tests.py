"""Synthetic saved-export validation, bounded display and value comparisons."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from actor_export_summary import check, compare, load, summarize, MAX_FILE_BYTES
from scene_actors import PROFILES as RECORDS
from scene_actor_metadata import PROFILES as METADATA
from scene_actor_spatial import PROFILES as SPATIAL
from scene_inventory import PROFILES as INVENTORIES
from export_scene_actor_metadata import wire_bytes
from export_scene_actor_spatial import wire_bytes as spatial_wire_bytes


def artifact(game='ysx', kind='metadata', count=3):
    profile = (METADATA if kind == 'metadata' else RECORDS)[game]
    name = sorted(INVENTORIES[game]['actor_classes'].values())[0]
    hashes = [s['has_hash'] for s in profile['strings']] if kind == 'metadata' else [True]
    rows = []
    for i in range(count):
        fields = [dict(hex='' if i == 0 else '707269766174655f76616c7565',
                       hash=(9 if i else 0) if hashed else None) for hashed in hashes]
        rows.append(dict(class_name=name, update_flags=7 if i else 0,
                         **(dict(strings=fields) if kind == 'metadata' else
                            dict(name_hex=fields[0]['hex'], name_hash=fields[0]['hash']))))
    snapshot = dict(actor_count=count, scene_count=1, actors=rows, atomic=False)
    if kind == 'metadata':
        snapshot['string_hashes'] = hashes
        size = wire_bytes(snapshot)
    else:
        wire = dict(actor_count=count, scene_count=1, atomic=False,
                    actors=[[r['class_name'], r['name_hex'], r['name_hash'], r['update_flags']] for r in rows])
        size = len(json.dumps(wire, separators=(',', ':'), ensure_ascii=True).encode('ascii'))
    return dict(format='fdkss.scene-actor-metadata-export' if kind == 'metadata' else 'fdkss.scene-actors-export',
                version=1, game=game, build_sha256=profile['sha256'], snapshot=snapshot,
                identity=dict(pid=123, creation_filetime=456, image_base=0x140000000,
                              path='C:\\Synthetic\\' + profile['executable'], executable_sha256=profile['sha256']),
                mod='Synthetic', scope='Synthetic copied-value test',
                transfer=dict(key='__fdkss_owned_' + 'a' * 32, bytes=size, pages=(size + 8191) // 8192,
                              cleanup_confirmed=True, cleanup_state='deleted'))


def spatial_artifact(game='ysx', count=3):
    value = artifact(game, 'metadata', count)
    value['format'] = 'fdkss.scene-actor-spatial-export'
    value['snapshot'].pop('string_hashes')
    for row in value['snapshot']['actors']:
        name = row['class_name']
        row.clear()
        row.update(class_name=name, translation=[0.0, -0.0, 2.5], rotation_xyzw=[0.0, 0.0, 0.0, 2.0])
    size = spatial_wire_bytes(value['snapshot'])
    value['transfer'].update(bytes=size, pages=(size+8191)//8192)
    return value


class SummaryTests(unittest.TestCase):
    def test_spatial_exact_profiles_bounded_counts_without_component_values(self):
        for game in SPATIAL:
            value = spatial_artifact(game)
            before = copy.deepcopy(value)
            result = summarize(value)
            self.assertEqual(value, before)
            self.assertEqual(result['export_kind'], 'spatial')
            self.assertEqual(result['stored_references'], 3)
            self.assertEqual(result['spatial'], dict(distinct_translations=1, distinct_rotations=1,
                distinct_component_records=1, duplicate_component_references=2))
            self.assertNotIn('string_slots', result)
            self.assertNotIn('flags', result)
            self.assertNotIn('translation', json.dumps(result).replace('distinct_translations', ''))
            self.assertNotIn('rotation_xyzw', json.dumps(result))
            self.assertNotIn('Synthetic', json.dumps(result))
            self.assertEqual(summarize(value, max_rows=0)['classes']['references_omitted'], 3)

    def test_spatial_float_bit_multisets_preserve_signed_zero_and_duplicates(self):
        first = spatial_artifact()
        last = copy.deepcopy(first)
        last['snapshot']['actors'][0]['translation'][1] = 0.0
        result = compare(first, last)
        self.assertEqual(result['unchanged_value_references'], 2)
        self.assertEqual(result['removed_values']['references'], 1)
        self.assertEqual(result['added_values']['references'], 1)
        last['snapshot']['actors'].reverse()
        self.assertEqual(compare(first, last), result)
        summary = summarize(last)
        self.assertEqual(summary['spatial']['distinct_translations'], 2)
        self.assertEqual(summary['spatial']['distinct_component_records'], 2)
        last['snapshot']['actors'][0]['rotation_xyzw'][0] = -0.0
        summary = summarize(last)
        self.assertEqual(summary['spatial']['distinct_rotations'], 2)
        self.assertEqual(summary['spatial']['duplicate_component_references'], 0)

    def test_spatial_nil_empty_maximum_and_refusals(self):
        empty = spatial_artifact(count=0)
        self.assertTrue(summarize(empty)['available'])
        self.assertEqual(summarize(empty)['spatial']['distinct_component_records'], 0)
        missing = copy.deepcopy(empty)
        missing['snapshot'] = None
        missing['transfer'].update(bytes=4, pages=1)
        self.assertFalse(summarize(missing)['available'])
        self.assertFalse(compare(missing, empty)['available_before'])
        large = summarize(spatial_artifact(count=4096))
        self.assertEqual(large['spatial']['duplicate_component_references'], 4095)
        self.assertLess(len(json.dumps(large)), 2400)
        mutations = [
            lambda v: v.update(game='daybreak1'),
            lambda v: v.update(build_sha256='0'*64),
            lambda v: v['snapshot']['actors'][0]['translation'].append(1),
            lambda v: v['snapshot']['actors'][0]['translation'].__setitem__(0, True),
            lambda v: v['snapshot']['actors'][0]['translation'].__setitem__(0, 0.1),
            lambda v: v['snapshot']['actors'][0]['rotation_xyzw'].__setitem__(0, float('inf')),
            lambda v: v['snapshot']['actors'][0].update(update_flags=0),
            lambda v: v['transfer'].update(bytes=v['transfer']['bytes']+1),
            lambda v: v['transfer'].update(pages=100),
            lambda v: v['transfer'].update(cleanup_confirmed=False),
        ]
        for mutate in mutations:
            value = spatial_artifact()
            mutate(value)
            with self.assertRaises(ValueError):check(value)
        with self.assertRaises(ValueError):compare(spatial_artifact(), artifact())
        with self.assertRaises(ValueError):compare(spatial_artifact(), spatial_artifact('ysxpn'))

    def test_spatial_cli_load_and_comparison(self):
        with tempfile.TemporaryDirectory() as folder:
            first, last = Path(folder)/'first.json', Path(folder)/'last.json'
            value = spatial_artifact()
            first.write_text(json.dumps(value), encoding='utf8')
            value['snapshot']['actors'][0]['rotation_xyzw'][3] = 0.0
            last.write_text(json.dumps(value), encoding='utf8')
            loaded, digest = load(first)
            self.assertEqual(check(loaded)[0], 'spatial')
            reply = subprocess.run([sys.executable, str(ROOT/'tools/actor_export_summary.py'),
                str(first), '--compare', str(last), '--max-rows', '0'], capture_output=True, text=True)
            self.assertEqual(reply.returncode, 0, reply.stderr)
            result = json.loads(reply.stdout)
            self.assertEqual(result['artifact_sha256'], digest)
            self.assertEqual(result['comparison']['unchanged_value_references'], 2)
            self.assertEqual(result['comparison']['added_values']['references'], 1)
            self.assertNotIn('rotation_xyzw', reply.stdout)

    def test_all_exact_profiles_and_legacy_format_without_raw_values(self):
        for kind, profiles in [('metadata', METADATA), ('records', RECORDS)]:
            for game in profiles:
                with self.subTest(kind=kind, game=game):
                    value = artifact(game, kind)
                    before = copy.deepcopy(value)
                    result = summarize(value)
                    self.assertEqual(value, before)
                    self.assertEqual(result['stored_references'], 3)
                    self.assertEqual(result['classes']['rows'][0]['count'], 3)
                    for slot in result['string_slots']:
                        self.assertEqual((slot['nonempty_references'], slot['distinct_nonempty_values'],
                                          slot['duplicate_nonempty_references']), (2, 1, 1))
                    text = json.dumps(result)
                    for private in ['707269766174655f76616c7565', 'private_value', 'Synthetic', '__fdkss_owned_']:
                        self.assertNotIn(private, text)

    def test_nil_and_available_empty_are_distinct(self):
        value = artifact(count=0)
        empty = summarize(value)
        self.assertTrue(empty['available'])
        self.assertEqual(empty['stored_references'], 0)
        self.assertIsNone(empty['string_slots'][0]['byte_length_min'])
        value['snapshot'] = None
        value['transfer'].update(bytes=4, pages=1)
        missing = summarize(value)
        self.assertFalse(missing['available'])
        self.assertNotIn('stored_references', missing)

    def test_identity_schema_cleanup_and_wire_tampering_refuse(self):
        mutations = [
            lambda v: v.update(format=v['format'] + '-failure'),
            lambda v: v.update(version=True), lambda v: v.update(game='sky1'),
            lambda v: v.update(build_sha256='0' * 64),
            lambda v: v['identity'].update(pid=True), lambda v: v['identity'].update(creation_filetime=0),
            lambda v: v['identity'].update(image_base=-1), lambda v: v['identity'].update(path='ysx.exe'),
            lambda v: v['identity'].update(path='C:\\Other\\wrong.exe'),
            lambda v: v['identity'].update(executable_sha256='0' * 64),
            lambda v: v.pop('identity'), lambda v: v.update(extra='ignored'),
            lambda v: v.update(mod='bad\nmod'), lambda v: v.update(scope=''),
            lambda v: v['transfer'].update(cleanup_confirmed=False),
            lambda v: v['transfer'].update(cleanup_state='absent'),
            lambda v: v['transfer'].update(cleanup_state='foreign-preserved'),
            lambda v: v['transfer'].update(key='unowned'),
            lambda v: v['transfer'].update(bytes=True),
            lambda v: v['transfer'].update(bytes=v['transfer']['bytes'] + 1),
            lambda v: v['transfer'].update(pages=v['transfer']['pages'] + 1),
            lambda v: v['snapshot'].update(atomic=True),
            lambda v: v['snapshot'].update(actor_count=1),
            lambda v: v['snapshot']['actors'][0]['strings'][0].update(hash=None),
            lambda v: v['snapshot']['actors'][0]['strings'][0].update(hex='00'),
        ]
        for mutate in mutations:
            value = artifact()
            mutate(value)
            with self.subTest(value=str(mutate)), self.assertRaises(ValueError):
                check(value)

    def test_histogram_omissions_keep_totals_and_deterministic_order(self):
        value = artifact(count=0)
        # Recompute wire length after adding independently distinct flag values.
        for flag in range(40):
            row = artifact(count=1)['snapshot']['actors'][0]
            row['update_flags'] = flag
            value['snapshot']['actors'].extend([row] * (2 if flag == 39 else 1))
        value['snapshot']['actor_count'] = 41
        size = wire_bytes(value['snapshot'])
        value['transfer'].update(bytes=size, pages=(size + 8191) // 8192)
        result = summarize(value, max_rows=2)
        self.assertEqual(result['flags']['rows'], [dict(update_flags=39, count=2), dict(update_flags=0, count=1)])
        self.assertEqual((result['flags']['distinct_omitted'], result['flags']['references_omitted']), (38, 38))
        hidden = summarize(value, max_rows=0)
        self.assertEqual(hidden['flags']['references_omitted'], 41)
        for bad in [True, -1, 33, 1.5]:
            with self.assertRaises(ValueError):
                summarize(value, max_rows=bad)

    def test_comparison_is_order_independent_and_counts_duplicate_values(self):
        before = artifact()
        after = copy.deepcopy(before)
        after['snapshot']['actors'].reverse()
        self.assertEqual(compare(before, after)['unchanged_value_references'], 3)
        after['snapshot']['actors'][0]['strings'][0]['hex'] = '6368616e676564'
        size = wire_bytes(after['snapshot'])
        after['transfer'].update(bytes=size, pages=(size + 8191) // 8192)
        result = compare(before, after)
        self.assertEqual(result['unchanged_value_references'], 2)
        self.assertEqual((result['removed_values']['references'], result['added_values']['references']), (1, 1))
        self.assertNotIn('6368616e676564', json.dumps(result))
        after['identity']['pid'] += 1
        self.assertFalse(compare(before, after)['same_recorded_process'])
        for other in [artifact('ysxpn'), artifact(kind='records')]:
            with self.assertRaises(ValueError):
                compare(before, other)

    def test_maximum_records_and_two_strings_remain_bounded(self):
        value = artifact('horizon', count=4096)
        result = summarize(value, max_rows=1)
        self.assertEqual(result['stored_references'], 4096)
        self.assertEqual(len(result['string_slots']), 2)
        self.assertLess(len(json.dumps(result)), 4096)

    def test_absence_empty_and_hash_changes_in_value_comparisons(self):
        empty = artifact(count=0)
        missing = copy.deepcopy(empty)
        missing['snapshot'] = None
        missing['transfer'].update(bytes=4, pages=1)
        result = compare(missing, empty)
        self.assertFalse(result['available_before'])
        self.assertTrue(result['available_after'])
        self.assertIsNone(result['scenes_before'])
        self.assertEqual(result['scenes_after'], 1)
        self.assertEqual(result['added_values']['references'], 0)
        before = artifact(count=1)
        after = copy.deepcopy(before)
        after['snapshot']['actors'][0]['strings'][0]['hash'] = 1
        # Both decimal values occupy one byte on the wire.
        result = compare(before, after)
        self.assertEqual(result['unchanged_value_references'], 0)
        self.assertEqual(result['removed_values']['references'], 1)
        self.assertEqual(result['added_values']['references'], 1)
        with self.assertRaises(ValueError):
            compare(before, after, max_rows=33)

    def test_file_bounds_duplicate_keys_nonfinite_and_cli_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'input.json'
            raw = json.dumps(artifact()).encode('utf8')
            path.write_bytes(raw)
            value, digest = load(path)
            self.assertEqual(digest, hashlib.sha256(raw).hexdigest())
            result = subprocess.run([sys.executable, str(ROOT / 'tools/actor_export_summary.py'), str(path), '--max-rows', '0'],
                                    capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout)['status'], 'consistent')
            for raw in [b'{"format":1,"format":2}', b'{"x":NaN}', b'\xff', b'[' * 2000,
                        b' ' * (MAX_FILE_BYTES + 1)]:
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    load(path)
            path.write_text('{"error":"private_value"}', encoding='utf8')
            result = subprocess.run([sys.executable, str(ROOT / 'tools/actor_export_summary.py'), str(path)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stdout)['status'], 'rejected')
            self.assertNotIn('private_value', result.stdout)


if __name__ == '__main__':
    unittest.main()
