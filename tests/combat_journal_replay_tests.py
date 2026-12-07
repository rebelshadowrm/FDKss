import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))

from combat_journal_replay import verify_journal_replay
from combat_observation_log import export_journal_replay
from combat_observation_log_tests import activity, journal, party_resource, resource_change, resources, serialize, source_log
from combat_resource_summary import export_observation_summary, export_observation_window_summary


def replay(directory):
    source, result = directory/'FDKss.log', directory/'replay.jsonl'
    start = dict(kind='start', format='fdkss.combat-observation-journal', version=1,
                 sources=source_log()['sources'], build_sha256='d'*64)
    records = [activity(1,1,'active',window_id=1,boundary='initially_active'), resources(2,1,157.0),
               resources(3,2,156.5,delta=-0.5)]
    source.write_bytes(journal([start,*records,dict(kind='stop',records=3)]))
    export_journal_replay(source,result)
    return result


def sky_activity(order, sequence, state, **fields):
    row = activity(order, sequence, state, **fields)
    row['basis'] = 'battle_activity'
    if state in ('active', 'inactive'):
        row['roster_count'] = 4 if state == 'active' else 0
    if state == 'active':
        row['raw_flags'] = 1
    return row


class CombatJournalReplayTests(unittest.TestCase):
    def test_paired_members_keep_independent_scope_and_window_baselines(self):
        sources = dict(activity='turn_battle', resources='party_member', party_ids=[1, 2], action_attribution=False)
        records = [
            activity(1, 1, 'active', window_id=1, boundary='initially_active'),
            party_resource(2, 1, 1, 100, controlled=True),
            party_resource(3, 1, 2, 73),
            party_resource(4, 2, 1, 98, delta=-2),
            party_resource(5, 2, 2, 73, delta=0, controlled=True),
            party_resource(6, 3, 2),
            party_resource(7, 3, 1, 96, delta=-2),
            party_resource(8, 4, 2, 71, scope=2, controlled=True),
            activity(9, 2, 'inactive', window_id=1, boundary='observed_end'),
        ]
        start = dict(kind='start', format='fdkss.combat-observation-journal', version=4, sources=sources)
        with TemporaryDirectory() as directory:
            raw, sealed, summary, windows = (Path(directory) / name for name in ('raw','sealed','summary','windows'))
            raw.write_bytes(journal([start, *records, dict(kind='stop', records=len(records))]))
            export_journal_replay(raw, sealed)
            verified = verify_journal_replay(sealed)
            self.assertEqual(verified['streams'], {'activity':2, 'resources:1':3, 'resources:2':4})
            self.assertIsNone(verified['open_window_id'])
            export_observation_summary(sealed, summary)
            _, *scope_rows, coverage = map(json.loads, summary.read_bytes().splitlines())
            by_scope = {(row['party_id'],row['scope']):row for row in scope_rows}
            self.assertEqual(set(by_scope), {(1,1),(2,1),(2,2)})
            self.assertEqual(by_scope[1,1]['values']['hp']['decreased'], 4)
            self.assertEqual(by_scope[2,1]['values']['hp']['decreased'], 0)
            self.assertEqual(by_scope[2,2]['values']['hp']['comparisons'], 0)
            self.assertEqual(coverage['resource_gaps'], {'unavailable':1})
            self.assertEqual(coverage['stream_retention']['resources:2'], dict(retained=4, evicted=0))
            export_observation_window_summary(sealed, windows)
            _, *window_scopes, window, _ = map(json.loads, windows.read_bytes().splitlines())
            self.assertEqual({(row['party_id'],row['scope'],row['window_id']) for row in window_scopes},
                             {(1,1,1),(2,1,1),(2,2,1)})
            self.assertEqual(window['resource_scopes'], 3)

    def test_round_trip_seal_and_stream_inventory(self):
        with TemporaryDirectory() as directory:
            path=replay(Path(directory))
            content=path.read_bytes().splitlines(keepends=True)
            report=verify_journal_replay(path)
            self.assertEqual(report['build_sha256'],'d'*64)
            self.assertEqual(report['records'],3)
            self.assertEqual(report['streams'],dict(activity=1,resources=2))
            self.assertEqual(report['open_window_id'],1)
            self.assertEqual(report['sha256'],hashlib.sha256(b''.join(content[:-1])).hexdigest())

    def test_refuses_corruption_even_when_replay_shape_is_valid(self):
        with TemporaryDirectory() as directory:
            path=replay(Path(directory))
            data=path.read_bytes()
            for corrupted, message in (
                (data.replace(b'"maximum":157.0',b'"maximum":158.0',1),'seal disagrees'),
                (data.replace(b'"records":3',b'"records":4'),'seal disagrees'),
                (data.replace(b'"open_window_id":1',b'"open_window_id":true'),'seal disagrees'),
                (data+b'{}\n','final combat journal replay footer'),
                (b''.join(data.splitlines(keepends=True)[:-1]),'final combat journal replay footer'),
                (data[:-1],'Incomplete or oversized'),
            ):
                with self.subTest(message=message, checksum=hashlib.sha256(corrupted).hexdigest()):
                    self.assertNotEqual(corrupted,data)
                    path.write_bytes(corrupted)
                    with self.assertRaisesRegex(ValueError,message):
                        verify_journal_replay(path)

    def test_rejects_coherent_footer_over_invalid_order(self):
        with TemporaryDirectory() as directory:
            path=replay(Path(directory))
            *records, footer=path.read_bytes().splitlines(keepends=True)
            records[1],records[2]=records[2],records[1]
            seal=json.loads(footer)
            seal['sha256']=hashlib.sha256(b''.join(records)).hexdigest()
            path.write_bytes(b''.join(records)+json.dumps(seal).encode()+b'\n')
            with self.assertRaisesRegex(ValueError,'stream or order'):
                verify_journal_replay(path)

    def test_reports_every_scope_after_verifying_the_seal(self):
        log = source_log()
        records = log['records'] + [resources(9, 5, 125.0, scope=2, delta=5.0),
                                   resources(10, 6, 125.0, scope=2, delta=0.0)]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, sealed, result = (root / name for name in ('game.log', 'replay.jsonl', 'summary.jsonl'))
            start = dict(kind='start', format='fdkss.combat-observation-journal', version=1,
                         sources=log['sources'], build_sha256=log['build_sha256'])
            source.write_bytes(journal([start,*records,dict(kind='stop',records=len(records))]))
            export_journal_replay(source, sealed)
            export_observation_summary(sealed, result)
            header, first, second, coverage = map(json.loads, result.read_bytes().splitlines())
            self.assertEqual(header, dict(kind='header', format='fdkss.combat-observation-summary', version=1))
            self.assertEqual((first['scope'], first['party_id'], first['first_order'], first['last_order']), (1,2,2,4))
            self.assertEqual(first['values']['hp'], dict(first=dict(current=157.0,maximum=157.0),
                                                        last=dict(current=156.5,maximum=157.0), comparisons=1,
                                                        increased=0, decreased=0.5, preceding_sample_missing=False))
            self.assertEqual((second['scope'],second['samples'],second['values']['hp']['comparisons']), (2,3,2))
            self.assertEqual((second['values']['hp']['increased'],second['values']['hp']['decreased']), (5.0,0))
            self.assertEqual(coverage['resource_gaps'],dict(unavailable=1))
            self.assertEqual((coverage['resource_scopes'],coverage['records'],coverage['open_window_id']), (2,10,2))
            self.assertEqual(coverage['journal_seal_sha256'],verify_journal_replay(sealed)['sha256'])
            with self.assertRaises(FileExistsError):
                export_observation_summary(sealed, result)
            refused = root/'refused.jsonl'
            sealed.write_bytes(sealed.read_bytes().replace(b'"records":10',b'"records":11'))
            with self.assertRaisesRegex(ValueError, 'seal disagrees'):
                export_observation_summary(sealed, refused)
            self.assertFalse(refused.exists())

    def test_compact_tail_omits_a_delta_with_no_retained_predecessor(self):
        log = source_log()
        log['dropped_records'] = 3
        log['records'] = [resources(i+4, i+4, 157.0-i/2, delta=-0.5) for i in range(95)]
        log['records'].append(resources(99,99,120.0,scope=2))
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root/'compact.json', root/'summary.jsonl'
            raw = serialize(log)
            source.write_bytes(raw)
            export_observation_summary(source, output, compact=True)
            _, first, second, coverage = map(json.loads, output.read_bytes().splitlines())
            hp = first['values']['hp']
            self.assertTrue(hp['preceding_sample_missing'])
            self.assertEqual((hp['comparisons'],hp['increased'],hp['decreased']), (94,0,47.0))
            trailing = second['values']['hp']
            self.assertEqual((trailing['comparisons'],trailing['increased'],trailing['decreased']), (0,None,None))
            self.assertEqual((coverage['records'],coverage['dropped_records']), (96,3))
            self.assertEqual(coverage['log_sha256'],hashlib.sha256(raw).hexdigest())

    def test_window_summary_excludes_cross_boundary_deltas(self):
        log = source_log()
        log['records'] = [
            activity(1, 1, 'inactive'), resources(2, 1, 100),
            activity(3, 2, 'active', window_id=1, boundary='observed_start'), resources(4, 2, 95, delta=-5),
            activity(5, 3, 'active', window_id=1), resources(6, 3, 93, delta=-2), resources(7, 4, 96, delta=3),
            dict(kind='resources', basis='controlled_party_member', order=8, sequence=5, state='unavailable'),
            resources(9, 6, 90, scope=2), resources(10, 7, 90, scope=2, delta=0),
            activity(11, 4, 'interrupted', window_id=1, boundary='lost'), resources(12, 8, 88, scope=2, delta=-2),
            activity(13, 5, 'active', window_id=2, boundary='initially_active'),
            resources(14, 9, 85, scope=2, delta=-3), resources(15, 10, 84, scope=2, delta=-1),
            activity(16, 6, 'inactive', window_id=2, boundary='observed_end'), resources(17, 11, 80, scope=2, delta=-4),
            activity(18, 7, 'active', window_id=3, boundary='observed_start'), resources(19, 12, 80, scope=2, delta=0),
        ]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, sealed = root/'game.log', root/'replay.jsonl'
            start = dict(kind='start', format='fdkss.combat-observation-journal', version=1,
                         sources=log['sources'], build_sha256=log['build_sha256'])
            source.write_bytes(journal([start, *log['records'], dict(kind='stop', records=19)]))
            export_journal_replay(source, sealed)
            summary = root/'window-summary.jsonl'
            export_observation_window_summary(sealed, summary)
            rows = list(map(json.loads, summary.read_bytes().splitlines()))
            header, first, second, lost, third, closed, fourth, unfinished, coverage = rows
            self.assertEqual(header['format'], 'fdkss.combat-observation-window-summary')
            self.assertEqual((first['scope'], first['window_id'], first['first_order'], first['last_order']), (1, 1, 4, 7))
            totals = [row['values']['hp'] for row in (first, second, third, fourth)]
            self.assertEqual([(v['comparisons'], v['increased'], v['decreased'], v['preceding_comparison_excluded'])
                              for v in totals], [(2, 3, 2, True), (1, 0, 0, False), (1, 0, 1, True), (0, None, None, True)])
            self.assertEqual((lost['opening'], lost['closing'], lost['close_order'], lost['resource_scopes']),
                             ('observed_start', 'lost', 11, 2))
            self.assertEqual((lost['first_active_order'], lost['last_active_order'], lost['active_samples']), (3, 5, 2))
            self.assertEqual(lost['resource_gaps'], dict(unavailable=1))
            self.assertEqual((closed['opening'], closed['closing'], closed['close_order']), ('initially_active', 'observed_end', 16))
            self.assertEqual((unfinished['closing'], unfinished['close_order']), ('capture_stopped', None))
            self.assertEqual((coverage['activity_windows'], coverage['resource_scopes'], coverage['open_window_id']), (3, 4, 3))

            compact, compact_summary = root/'compact.json', root/'compact-summary.jsonl'
            compact.write_bytes(serialize(log))
            export_observation_window_summary(compact, compact_summary, compact=True)
            self.assertEqual(list(map(json.loads, compact_summary.read_bytes().splitlines()))[:-1], rows[:-1])

            with self.assertRaises(FileExistsError):
                export_observation_window_summary(sealed, summary)
            refused = root/'refused.jsonl'
            sealed.write_bytes(sealed.read_bytes().replace(b'"records":19', b'"records":20'))
            with self.assertRaisesRegex(ValueError, 'seal disagrees'):
                export_observation_window_summary(sealed, refused)
            self.assertFalse(refused.exists())

    def test_window_summary_uses_only_retained_activity_samples(self):
        log = source_log()
        log['dropped_records'] = 3
        trailing = [resources(i, i-3, 156.5 - (i-6)/2, scope=4, delta=-0.5) for i in range(7, 100)]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for state in ('active', 'inactive'):
                with self.subTest(state=state):
                    boundary = {} if state == 'active' else dict(boundary='observed_end')
                    log['records'] = [resources(4, 2, 157.0, scope=4, delta=0.5), activity(5, 3, state, window_id=4, **boundary),
                                      resources(6, 3, 156.5, scope=4, delta=-0.5), *trailing]
                    source, output = root/'compact.json', root/f'{state}.jsonl'
                    source.write_bytes(serialize(log))
                    export_observation_window_summary(source, output, compact=True)
                    _, *scopes, window, coverage = map(json.loads, output.read_bytes().splitlines())
                    self.assertEqual((window['opening'], window['open_order'], window['window_id']), ('evicted', None, 4))
                    self.assertEqual((coverage['dropped_records'], coverage['activity_windows']), (3, 1))
                    if state == 'active':
                        scope, = scopes
                        self.assertEqual((scope['first_order'], scope['samples'], window['first_active_order']), (6, 94, 5))
                        self.assertEqual((scope['values']['hp']['comparisons'], scope['values']['hp']['decreased']), (93, 46.5))
                        self.assertTrue(scope['values']['hp']['preceding_comparison_excluded'])
                    else:
                        self.assertEqual(scopes, [])
                        self.assertEqual((window['first_active_order'], window['active_samples'], window['close_order']), (None, 0, 5))

    def test_window_setter_effects_count_observed_changes_and_readback_failures(self):
        unavailable = resource_change(5, 3)
        for key in ('after', 'after_maximum', 'delta'):
            del unavailable[key]
        unavailable.update(resource='ep', state='unavailable', target=dict(state='unavailable'))
        records = [
            resource_change(1, 1), sky_activity(2, 1, 'inactive'),
            sky_activity(3, 2, 'active', window_id=1, boundary='observed_start'),
            resource_change(4, 2), unavailable,
            dict(resource_change(6, 4), after=8, delta=0, target=dict(state='unlisted', matches=0, roster_count=4)),
            dict(resource_change(7, 5), after=11, delta=3, target=dict(state='ambiguous', matches=2, roster_count=4)),
            sky_activity(8, 3, 'interrupted', window_id=1, boundary='lost'), resource_change(9, 6),
            sky_activity(10, 4, 'active', window_id=2, boundary='initially_active'),
            dict(resource_change(11, 7), resource='cp', after=21, delta=13, target=dict(state='absent')),
        ]
        sources = dict(activity='battle_activity', resource_change='status.resource_change', action_attribution=False)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, sealed, summary = (root / name for name in ('game.log', 'replay.jsonl', 'effects.jsonl'))
            start = dict(kind='start', format='fdkss.combat-observation-journal', version=2, sources=sources)
            source.write_bytes(journal([start, *records, dict(kind='stop', records=len(records))]))
            export_journal_replay(source, sealed)
            export_observation_window_summary(sealed, summary, setter_effects=True)
            header, lost, open_window, coverage = map(json.loads, summary.read_bytes().splitlines())
            self.assertEqual(header['version'], 2)
            self.assertEqual(lost['closing'], 'lost')
            self.assertEqual(lost['setter_effects']['hp'],
                             dict(first_order=4, last_order=7, deliveries=3, copied=3, readback_unavailable=0,
                                  unchanged=1, increased=3, decreased=8,
                                  target_states=dict(unique=1, unlisted=1, ambiguous=1)))
            self.assertEqual(lost['setter_effects']['ep'],
                             dict(first_order=5, last_order=5, deliveries=1, copied=0, readback_unavailable=1,
                                  unchanged=0, increased=None, decreased=None, target_states=dict(unavailable=1)))
            self.assertEqual(open_window['closing'], 'capture_stopped')
            self.assertEqual(open_window['setter_effects']['cp']['increased'], 13)
            outside = coverage['setter_effects_without_retained_activity']['hp']
            self.assertEqual((outside['first_order'], outside['last_order'], outside['deliveries'], outside['decreased']),
                             (1, 9, 2, 16))
            self.assertEqual(coverage['streams']['resource_change'], 7)
            self.assertEqual(coverage['stream_retention'],
                             dict(activity=dict(retained=4, evicted=0), resource_change=dict(retained=7, evicted=0)))

            compact, compact_summary = root/'compact.json', root/'compact-summary.jsonl'
            log = dict(format='fdkss.combat-observation-log', version=2, sources=sources, dropped_records=0,
                       records=records)
            compact.write_bytes(serialize(log))
            export_observation_window_summary(compact, compact_summary, compact=True, setter_effects=True)
            self.assertEqual(list(map(json.loads, compact_summary.read_bytes().splitlines()))[:3], [header, lost, open_window])

    def test_window_setter_effects_require_a_retained_active_delivery(self):
        records = [resource_change(7, 5), sky_activity(8, 3, 'inactive', window_id=3, boundary='observed_end')]
        records.extend(resource_change(order, order-2) for order in range(9, 103))
        log = dict(format='fdkss.combat-observation-log', version=2, dropped_records=6, records=records,
                   sources=dict(activity='battle_activity', resource_change='status.resource_change',
                                action_attribution=False))
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, summary = root/'compact.json', root/'effects.jsonl'
            source.write_bytes(serialize(log))
            with self.assertRaisesRegex(ValueError, 'observation sequence'):
                export_observation_window_summary(source, summary, compact=True, setter_effects=True)
            self.assertFalse(summary.exists())
            for sequence, row in enumerate(records[2:], 6):
                row['sequence'] = sequence
            source.write_bytes(serialize(log))
            export_observation_window_summary(source, summary, compact=True, setter_effects=True)
            _, evicted, coverage = map(json.loads, summary.read_bytes().splitlines())
            self.assertEqual((evicted['opening'], evicted['active_samples'], evicted['setter_effects']), ('evicted', 0, {}))
            outside = coverage['setter_effects_without_retained_activity']['hp']
            self.assertEqual((coverage['dropped_records'], outside['deliveries'], outside['decreased']), (6, 95, 760))
            self.assertEqual(coverage['stream_retention'],
                             dict(activity=dict(retained=1, evicted=2), resource_change=dict(retained=95, evicted=4)))

    def test_compact_report_preserves_ambiguous_eviction_attribution(self):
        sources = dict(activity='battle_activity', resource_change='status.resource_change', action_attribution=False)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root/'compact.json'
            for case, declared, dropped, absent in (
                ('single_missing', sources, 6, dict(activity=dict(retained=0, evicted=4))),
                ('ambiguous', dict(sources, resources='player_resources'), 6,
                 dict(activity=dict(retained=0, evicted=None), resources=dict(retained=0, evicted=None))),
                ('no_remainder', dict(sources, resources='player_resources'), 2,
                 dict(activity=dict(retained=0, evicted=0), resources=dict(retained=0, evicted=0))),
            ):
                with self.subTest(case=case):
                    output = root/f'{case}.jsonl'
                    log = dict(format='fdkss.combat-observation-log', version=2, dropped_records=dropped,
                               sources=declared, records=[resource_change(dropped+i, i+2) for i in range(1,97)])
                    source.write_bytes(serialize(log))
                    export_observation_window_summary(source, output, compact=True, setter_effects=True)
                    _, coverage = map(json.loads, output.read_bytes().splitlines())
                    self.assertEqual(coverage['stream_retention'],
                                     dict(absent, resource_change=dict(retained=96, evicted=2)))


if __name__=='__main__':
    unittest.main()
