import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))

from combat_observation_log import export_journal_replay, export_log_replay, read_log


def activity(order, sequence, state, **fields):
    return dict(kind='activity', basis='turn_battle', order=order, sequence=sequence, state=state, **fields)


def resources(order, sequence, hp, scope=1, delta=None):
    values = dict(hp=dict(current=hp, maximum=157.0))
    if delta is not None:
        values['hp']['delta'] = delta
    return dict(kind='resources', basis='controlled_party_member', order=order, sequence=sequence,
                state='present', subject='selected_character', party_id=2, scope=scope, values=values)


def party_resource(order, sequence, party_id, hp=None, *, scope=1, delta=None, controlled=False):
    if hp is None:
        return dict(kind='resources', basis='party_member', order=order, sequence=sequence,
                    state='unavailable', party_id=party_id)
    return dict(resources(order, sequence, hp, scope, delta), basis='party_member', subject='party_member',
                party_id=party_id, controlled=controlled)


def resource_change(order, sequence):
    return dict(kind='resource_change', basis='status.resource_change', state='copied', order=order, sequence=sequence,
                resource='hp', operation='add', request=-10, before=8, maximum=30, after=0, after_maximum=30,
                delta=-8, target=dict(state='unique', roster_count=4, matches=1, index=2))


def source_log():
    return dict(format='fdkss.combat-observation-log', version=1, build_sha256='d' * 64,
                sources=dict(activity='turn_battle', resources='controlled_party_member', action_attribution=False),
                dropped_records=0, records=[
                    activity(1, 1, 'inactive'),
                    resources(2, 1, 157.0),
                    activity(3, 2, 'active', window_id=1, boundary='observed_start'),
                    resources(4, 2, 156.5, delta=-0.5),
                    activity(5, 3, 'interrupted', window_id=1, boundary='lost'),
                    dict(kind='resources', basis='controlled_party_member', order=6, sequence=3, state='unavailable'),
                    activity(7, 4, 'active', window_id=2, boundary='initially_active'),
                    resources(8, 4, 120.0, scope=2),
                ])


def serialize(log):
    return json.dumps(log, separators=(',', ':')).encode('utf-8')


def journal(entries):
    return b''.join(b'[CombatObservation] ' + serialize(row) + b'\n' for row in entries)


class CombatObservationLogTests(unittest.TestCase):
    def test_replay_keeps_delivery_order_and_explicit_boundaries(self):
        original = source_log()
        raw = serialize(original)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, first, second = (root / name for name in ('source.json', 'first.jsonl', 'second.jsonl'))
            source.write_bytes(raw)
            export_log_replay(source, first)
            export_log_replay(source, second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with self.assertRaises(FileExistsError):
                export_log_replay(source, first)
            header, *rows = map(json.loads, first.read_bytes().splitlines())
            self.assertEqual(header['log_sha256'], hashlib.sha256(raw).hexdigest())
            self.assertEqual(rows, original['records'])
            self.assertEqual(header['activity_windows'], [
                dict(window_id=1, opening='observed_start', open_order=3, closing='lost', close_order=5),
                dict(window_id=2, opening='initially_active', open_order=7, closing='capture_stopped', close_order=None),
            ])

    def test_evicted_opening_has_no_fabricated_order(self):
        log = source_log()
        log['dropped_records'] = 3
        log['records'] = [activity(4, 4, 'inactive', window_id=2, boundary='observed_end'), resources(5, 1, 150.0)]
        for sequence in range(2, 96):
            hp = 150.0 - sequence + 1
            log['records'].append(resources(sequence + 4, sequence, hp, delta=-1.0))
        _, windows = read_log(serialize(log))
        self.assertEqual(windows, [dict(window_id=2, opening='evicted', open_order=None,
                                        closing='observed_end', close_order=4)])
        log['records'][1]['values']['hp']['delta'] = -2.0
        with self.assertRaisesRegex(ValueError, 'Delta crosses'):
            read_log(serialize(log))
        log['dropped_records'] = 4
        for row in log['records']:
            row['order'] += 1
        for row in log['records'][1:]:
            row['sequence'] += 1
        read_log(serialize(log))

    def test_compact_eviction_count_must_match_stream_sequences(self):
        log = source_log()
        log['dropped_records'] = 3
        for first_sequence in (1, 3):
            with self.subTest(first_resource_sequence=first_sequence):
                log['records'] = [
                    activity(4, 3, 'inactive'),
                    resources(5, first_sequence, 150.0),
                    *(resources(order, first_sequence + order - 5, 150.0, delta=0.0)
                      for order in range(6, 100)),
                ]
                with self.assertRaisesRegex(ValueError, 'eviction count disagrees'):
                    read_log(serialize(log))

    def test_rejects_invalid_order_scope_attribution_and_amount(self):
        for index, path, value in (
            (2, ('order',), 99), (2, ('sequence',), 1), (4, ('boundary',), 'observed_end'),
            (6, ('window_id',), 1), (3, ('target',), 'another actor'),
            (3, ('values', 'hp', 'delta'), -2), (3, ('values', 'hp', 'current'), float('nan')),
            (7, ('scope',), 1), (7, ('values', 'hp', 'delta'), 0),
        ):
            with self.subTest(index=index, path=path, value=value):
                log = source_log()
                row = log['records'][index]
                for key in path[:-1]:
                    row = row[key]
                row[path[-1]] = value
                with self.assertRaises(ValueError):
                    read_log(serialize(log))
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            read_log(b'{"version":1,"version":1}')
        with self.assertRaisesRegex(ValueError, 'Invalid combat log size'):
            read_log(b' ' * 65537)

    def test_version_two_orders_setters_and_preserves_callback_targets(self):
        log = source_log()
        log.update(version=2)
        log['sources']['resource_change'] = 'status.resource_change'
        event = resource_change(9,1)
        unavailable = {key: value for key,value in event.items() if key not in ('after','after_maximum','delta')}
        unavailable.update(state='unavailable',order=10,sequence=2,target=dict(state='unavailable'),copy_error='failed')
        log['records'].extend((event, unavailable))
        from combat_journal_replay import verify_journal_replay
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            compact, saved, source, sealed = (root/name for name in ('source.json','compact.jsonl','game.log','sealed.jsonl'))
            compact.write_bytes(serialize(log))
            export_log_replay(compact,saved)
            header,*rows = map(json.loads,saved.read_bytes().splitlines())
            self.assertEqual(header['version'],2)
            self.assertEqual(rows,log['records'])
            start = dict(kind='start',format='fdkss.combat-observation-journal',version=2,sources=log['sources'])
            source.write_bytes(journal([start,*log['records'],dict(kind='stop',records=10)]))
            export_journal_replay(source,sealed)
            self.assertEqual(verify_journal_replay(sealed)['streams'],dict(activity=4,resources=4,resource_change=2))
            self.assertEqual(list(map(json.loads,sealed.read_bytes().splitlines()))[1:-1],log['records'])

    def test_setter_shape_and_version_refusals(self):
        log = source_log()
        event = resource_change(9,1)
        log['records'].append(event)
        with self.assertRaisesRegex(ValueError,'stream or order'):
            read_log(serialize(log))
        log['sources']['resource_change'] = 'status.resource_change'
        with self.assertRaisesRegex(ValueError,'Invalid combat log sources'):
            read_log(serialize(log))

        log['version'] = 2
        for key,value in (
            ('address','0x1234'), ('action','attack'), ('after',99), ('delta',-10), ('delta',-8.0),
            ('request',True), ('state','unavailable'), ('target',dict(state='unique',roster_count=3,matches=1,index=3)),
            ('target',dict(state='ambiguous',roster_count=4,matches=2,index=1)),
            ('target',dict(state='unlisted',roster_count=4,matches=1)), ('target',dict(state='absent',index=1)),
        ):
            with self.subTest(field=key,value=value):
                log['records'][-1] = dict(event, **{key:value})
                with self.assertRaisesRegex(ValueError,'resource setter'):
                    read_log(serialize(log))
        log['records'][-1]=event
        log['sources'].pop('resource_change')
        with self.assertRaisesRegex(ValueError,'Invalid combat log sources'):
            read_log(serialize(log))

    def test_opt_in_target_words_survive_compact_and_sealed_replays(self):
        from combat_journal_replay import verify_journal_replay

        sources = dict(resource_change='status.resource_change', resource_target_status='roster_status_word',
                       action_attribution=False)
        rows = [resource_change(i, i) for i in range(1, 6)]
        rows[0]['target']['status_word'] = 0
        rows[1]['target']['status_word'] = 0xffffffff
        rows[2]['target']['status_word'] = 193
        rows[3]['target'] = dict(state='ambiguous', roster_count=4, matches=2)
        rows[4]['target'] = dict(state='unavailable')
        log = dict(format='fdkss.combat-observation-log', version=5, sources=sources, dropped_records=0, records=rows)
        start = dict(kind='start', format='fdkss.combat-observation-journal', version=5, sources=sources)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            compact, saved, source, sealed = (root / name for name in ('source.json', 'compact.jsonl', 'game.log', 'sealed.jsonl'))
            compact.write_bytes(serialize(log))
            export_log_replay(compact, saved)
            header, *replayed = map(json.loads, saved.read_bytes().splitlines())
            self.assertEqual((header['version'], header['sources'], replayed), (5, sources, rows))
            source.write_bytes(journal([start, *rows, dict(kind='stop', records=len(rows))]))
            export_journal_replay(source, sealed)
            verified = []
            self.assertEqual(verify_journal_replay(sealed, observe=verified.append)['streams'], {'resource_change': len(rows)})
            self.assertEqual(verified, rows)
            values = list(map(json.loads, sealed.read_bytes().splitlines()))
            del values[1]['target']['status_word']
            prefix = b''.join(serialize(row) + b'\n' for row in values[:-1])
            values[-1]['sha256'] = hashlib.sha256(prefix).hexdigest()
            sealed.write_bytes(prefix + serialize(values[-1]) + b'\n')
            with self.assertRaisesRegex(ValueError, 'resource setter'):
                verify_journal_replay(sealed)

        unique = resource_change(1, 1)['target']
        for invalid in (unique, *(dict(unique, status_word=n) for n in (-1, 2**32, 1.0, True, None)),
                        dict(state='ambiguous', roster_count=4, matches=2, status_word=193),
                        dict(state='unavailable', status_word=193)):
            with self.subTest(target=invalid), self.assertRaisesRegex(ValueError, 'resource setter'):
                read_log(serialize(dict(log, records=[dict(rows[0], target=invalid)])))
        for version, changed in ((2, sources), (5, dict(sources, resource_target_status='character_id')),
                                 (5, {k: v for k, v in sources.items() if k != 'resource_target_status'})):
            with self.subTest(version=version, sources=changed), self.assertRaisesRegex(ValueError, 'Invalid combat log sources'):
                read_log(serialize(dict(log, version=version, sources=changed)))
        with self.assertRaisesRegex(ValueError, 'resource setter'):
            legacy = {k: v for k, v in sources.items() if k != 'resource_target_status'}
            read_log(serialize(dict(log, version=2, sources=legacy)))

    def test_target_report_keeps_one_row_per_setter_and_uses_only_pinned_labels(self):
        from combat_observations import SKY1, SKY2, PARTY_LABEL_EVIDENCE
        from combat_resource_summary import export_observation_target_report

        sources = dict(resource_change='status.resource_change', resource_target_status='roster_status_word',
                       activity='battle_activity', action_attribution=False)
        first = dict(activity(1, 1, 'inactive', roster_count=0), basis='battle_activity')
        rows = [first]
        for i, word in enumerate((0, 2, 5, 6, 119, 60014), 1):
            row = resource_change(i + 1, i)
            row['target']['status_word'] = word
            rows.append(row)
        rows.append(dict(resource_change(8, 7), target=dict(state='ambiguous', roster_count=4, matches=2)))
        rows.append(dict(resource_change(9, 8), target=dict(state='absent')))
        unreadable = {key: value for key, value in resource_change(10, 9).items()
                      if key not in ('after', 'after_maximum', 'delta')}
        rows.append(dict(unreadable, state='unavailable', target=dict(state='unavailable'), copy_error='fixture'))
        log = dict(format='fdkss.combat-observation-log', version=5, build_sha256=SKY2, sources=sources,
                   dropped_records=0, records=rows)
        expected_names = ['Estelle', 'Scherazard', 'Agate', 'Tita'] + [None] * 5
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            compact, runtime, sealed, public, full = (root / name for name in (
                'compact.json', 'game.log', 'sealed.jsonl', 'compact-targets.jsonl', 'full-targets.jsonl'))
            compact.write_bytes(serialize(log))
            start = dict(kind='start', format='fdkss.combat-observation-journal', version=5, sources=sources, build_sha256=SKY2)
            runtime.write_bytes(journal([start, *rows, dict(kind='stop', records=len(rows))]))
            export_journal_replay(runtime, sealed)
            for source, dest, is_compact in ((compact, public, True), (sealed, full, False)):
                export_observation_target_report(source, dest, compact=is_compact)
                header, *results, coverage = map(json.loads, dest.read_bytes().splitlines())
                self.assertEqual(header['party_label_evidence'], PARTY_LABEL_EVIDENCE)
                self.assertEqual((header['build_sha256'], header['target_scope']), (SKY2, 'setter_callback'))
                labels = [r.pop('party_label') for r in results]
                self.assertEqual([label['name'] if label else None for label in labels], expected_names)
                self.assertEqual(results, rows[1:])
                self.assertEqual(coverage['setter_deliveries'], 9)
                self.assertEqual(coverage['labelled_deliveries'], 4)
                self.assertEqual(coverage['target_states'], dict(unique=6, ambiguous=1, absent=1, unavailable=1))
                self.assertEqual(coverage['stream_retention']['resource_change'], dict(retained=9, evicted=0))
                self.assertIn('log_sha256' if is_compact else 'journal_seal_sha256', coverage)

            for i, build in enumerate((SKY1, 'a' * 64, None)):
                unpinned = dict(log, build_sha256=build) if build else {k: v for k, v in log.items() if k != 'build_sha256'}
                compact.write_bytes(serialize(unpinned))
                other = root / f'other-{i}.jsonl'
                export_observation_target_report(compact, other, compact=True)
                header, *results, coverage = map(json.loads, other.read_bytes().splitlines())
                self.assertNotIn('party_label_evidence', header)
                self.assertTrue(all(row['party_label'] is None for row in results))
                self.assertEqual(results[0]['target']['status_word'], 0)
                self.assertEqual(coverage['labelled_deliveries'], 0)

            legacy = dict(sources)
            del legacy['resource_target_status']
            compact.write_bytes(serialize(dict(log, version=2, sources=legacy, records=[first])))
            refused = root / 'refused.jsonl'
            with self.assertRaisesRegex(ValueError, 'requires an opt-in target status capture'):
                export_observation_target_report(compact, refused, compact=True)
            self.assertFalse(refused.exists())
            sealed.write_bytes(sealed.read_bytes().replace(b'"status_word":119', b'"status_word":118'))
            original = full.read_bytes()
            with self.assertRaisesRegex(ValueError, 'seal disagrees'):
                export_observation_target_report(sealed, full)
            self.assertEqual(full.read_bytes(), original)

    def test_fixed_party_capture_preserves_gaps_and_control_state(self):
        from combat_journal_replay import verify_journal_replay
        from combat_resource_summary import export_observation_summary

        sources = dict(resources='party_member', party_id=2, action_attribution=False)
        rows = [dict(resources(i, i, hp, scope, delta),basis='party_member',subject='party_member',controlled=controlled)
                for i,hp,scope,delta,controlled in ((1,73.0,1,None,False),(2,72.5,1,-0.5,True),(5,65.0,2,None,False))]
        rows[2:2] = [dict(kind='resources',basis='party_member',party_id=2,order=i,sequence=i,state=state)
                     for i,state in ((3,'unavailable'),(4,'interrupted'))]
        log = dict(format='fdkss.combat-observation-log',version=3,sources=sources,dropped_records=0,records=rows)
        start = dict(kind='start',format='fdkss.combat-observation-journal',version=3,sources=sources)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            compact, replay, journal_file, sealed, summary = (root/name for name in (
                'source.json','compact.jsonl','game.log','sealed.jsonl','summary.jsonl'))
            compact.write_bytes(serialize(log))
            export_log_replay(compact,replay)
            replay_header,*replay_rows = map(json.loads,replay.read_bytes().splitlines())
            self.assertEqual(replay_header['version'],3)
            self.assertEqual(replay_header['sources'],sources)
            self.assertEqual(replay_rows,rows)
            journal_file.write_bytes(journal([start,*rows,dict(kind='stop',records=len(rows))]))
            export_journal_replay(journal_file,sealed)
            verified = verify_journal_replay(sealed)
            self.assertEqual(verified['sources'],sources)
            self.assertEqual(verified['streams'], {'resources':5})
            export_observation_summary(sealed,summary)
            _,first,second,_ = map(json.loads,summary.read_bytes().splitlines())
            self.assertEqual((first['party_id'],first['subject'],first['values']['hp']['decreased']),(2,'party_member',0.5))
            self.assertEqual((second['party_id'],second['scope'],second['values']['hp']['comparisons']),(2,2,0))

        for version, fields in ((1,sources),(2,sources),(3,dict(sources,party_id=True)),
                                (3,dict(sources,party_id=0)),(3,dict(sources,resources='controlled_party_member'))):
            with self.assertRaises(ValueError):
                read_log(serialize(dict(log,version=version,sources=fields)))
        for index,fields in ((0,dict(party_id=1)),(0,dict(controlled=0)),(1,dict(subject='selected_character')),
                             (2,dict(party_id=1)),(3,dict(controlled=False)),(4,dict(scope=1))):
            exchanged = [dict(row,**fields) if i==index else row for i,row in enumerate(rows)]
            with self.assertRaises(ValueError):
                read_log(serialize(dict(log,records=exchanged)))

    def test_integer_hp_only_source_uses_the_same_scope_validation(self):
        rows = [dict(kind='resources',basis='player_health',state='present',subject='selected_character',
                     order=i,sequence=i,scope=1,values=dict(hp=dict(current=hp,maximum=500)))
                for i,hp in enumerate((500,490),1)]
        rows[1]['values']['hp']['delta'] = -10
        log = source_log()
        log['sources'] = dict(resources='player_health',action_attribution=False)
        log['records'] = rows
        self.assertEqual(read_log(serialize(log))[0]['records'],rows)
        rows[1]['values']['hp']['current'] = 490.0
        with self.assertRaisesRegex(ValueError,'sampled resource number'):
            read_log(serialize(log))
        rows[1]['values']['hp'].update(current=510,delta=10)
        with self.assertRaisesRegex(ValueError,'exceeds its verified range'):
            read_log(serialize(log))

    def test_paired_party_compact_retention_proves_both_streams(self):
        sources = dict(resources='party_member', party_ids=[1, 2], action_attribution=False)
        all_rows = [party_resource(order, (order + 1) // 2, 1 if order % 2 else 2,
                                   100 - order // 2, delta=None if order <= 2 else -1)
                    for order in range(1, 111)]
        capture = dict(format='fdkss.combat-observation-log', version=4, sources=sources,
                       dropped_records=14, records=all_rows[14:])
        retention = {}
        decoded, windows = read_log(serialize(capture), stream_retention=retention)
        self.assertEqual(decoded['records'], all_rows[14:])
        self.assertEqual(windows, [])
        self.assertEqual(retention, {'resources:1':dict(retained=48, evicted=7),
                                     'resources:2':dict(retained=48, evicted=7)})
        for party_ids in ([True, 2], [1, 2.0], [2, 1], [1, 1], [1], [], {'1':1, '2':2}):
            with self.subTest(party_ids=party_ids), self.assertRaisesRegex(ValueError, 'Invalid paired party'):
                read_log(serialize(dict(capture, sources=dict(sources, party_ids=party_ids))))
        for index, changes, error in (
            (0, dict(party_id=0), 'paired party IDs'),
            (0, dict(party_id=True), 'paired party IDs'),
            (0, dict(party_id=2), 'Nonconsecutive'),
            (2, dict(sequence=14), 'Nonconsecutive'),
            (3, dict(values=dict(hp=dict(current=91, maximum=157.0, delta=25))), 'Delta differs'),
        ):
            rows = [dict(row, **changes) if i == index else row for i, row in enumerate(capture['records'])]
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, error):
                read_log(serialize(dict(capture, records=rows)))
        with self.assertRaisesRegex(ValueError, 'Invalid fixed party'):
            read_log(serialize(dict(capture, sources=dict(sources, party_id=2))))

        retained = [party_resource(order, order - 3, 1, 130, delta=None if order == 4 else 0)
                    for order in range(4, 100)]
        read_log(serialize(dict(capture, records=retained, dropped_records=3)), stream_retention=retention)
        self.assertEqual(retention, {'resources:1':dict(retained=96, evicted=0),
                                     'resources:2':dict(retained=0, evicted=3)})

    def test_full_journal_replays_beyond_example_retention(self):
        meta = source_log()
        start = dict(kind='start', format='fdkss.combat-observation-journal', version=1, sources=meta['sources'])
        active = activity(1, 1, 'active', window_id=1, boundary='initially_active')
        rows = [active, resources(2, 1, 157.0)]
        for sequence in range(2, 121):
            rows.append(resources(sequence+1, sequence, 158.0-sequence, delta=-1.0))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, first, repeat = (root / name for name in ('FDKss.log','output.jsonl','repeat.jsonl'))
            source.write_bytes(journal([start,dict(kind='stop',records=0)]) + b'[FDKss] Attached; fixture\n' +
                               journal([start,*rows,dict(kind='stop',records=len(rows))]))
            export_journal_replay(source, first, 2)
            export_journal_replay(source, repeat, 2)
            self.assertEqual(first.read_bytes(), repeat.read_bytes())
            contents = first.read_bytes().splitlines(keepends=True)
            header, *output_rows, footer = map(json.loads, contents)
            self.assertEqual(header['journal_number'], 2)
            self.assertEqual(output_rows, rows)
            self.assertEqual(footer, dict(records=121, open_window_id=1,
                                          sha256=hashlib.sha256(b''.join(contents[:-1])).hexdigest()))

    def test_refuses_truncated_and_cross_attachment_journals(self):
        start = dict(kind='start', format='fdkss.combat-observation-journal', version=1,
                     sources=source_log()['sources'])
        row = resources(1, 1, 157.0)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root/'FDKss.log', root/'refused.jsonl'
            for ending, message in ((b'', 'missing its stop'),
                                    (journal([dict(kind='stop',records=2)]), 'count disagrees'),
                                    (journal([start]), 'restarted before stop'),
                                    (b'[FDKss] Attached; replacement\n'+journal([dict(kind='stop',records=1)]),
                                     'crosses an FDKss attachment')):
                with self.subTest(ending=ending):
                    source.write_bytes(journal([start,row])+ending)
                    with self.assertRaisesRegex(ValueError, message):
                        export_journal_replay(source, output)
                    self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
