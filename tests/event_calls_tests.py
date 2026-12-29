"""Synthetic joins between pinned example tables and assembled local calls."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from event_index_tests import pin, table
from script_calls_tests import assembled, sample
import event_calls
import event_index
import script_calls


class EventCallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.scripts = self.root / 'scena'
        self.scripts.mkdir()
        self.raw = assembled([None, -2, 0])
        self.file = self.scripts / 'play.dat'
        self.file.write_bytes(self.raw)
        self.rows = [(42, 'play', 'Play'), (42, 'play', 'Absent'),
                     (43, 'gone', 'Play'), (44, 'play', 'Leave')]

    def search(self, groups=None, *, game='kyoto', callee='Leave', **filters):
        data = table(game, groups if groups is not None else [self.rows])
        with pin(game, data):
            return event_calls.inventory(data, game=game, scripts=self.scripts, callee=callee, **filters)

    def test_each_profile_keeps_unresolved_rows_and_separates_helpers(self):
        for game in event_index.TABLES:
            with self.subTest(game=game):
                result = self.search(game=game)
                self.assertEqual((result['format'], result['version'], result['game']),
                                 ('fdkss.event-calls', 1, game))
                self.assertEqual(result['script_sha256'], {'play': hashlib.sha256(self.raw).hexdigest()})
                self.assertEqual(result['selected_rows'], 4)
                self.assertEqual(result['outcomes'], {'matched': 2, 'missing_symbol': 1, 'missing_script': 1})
                self.assertEqual([r['status'] for r in result['rows_without_calls']],
                                 ['missing_symbol', 'missing_script', 'matched'])
                self.assertEqual((result['total_sites'], result['selected_sites'], result['linked_sites'],
                                  result['linked_rows']), (3, 3, 2, 1))
                main, = result['matches']
                helper, = result['other_callers']
                self.assertEqual((main['caller'], main['rows'][0]['id']), ('Play', 42))
                self.assertEqual((helper['caller'], helper['rows']), ('Play_END', []))
                self.assertEqual(main['sites'] + helper['sites'], script_calls.inventory(self.raw)['sites'])

    def test_repeated_rows_share_sites_once_without_combining_programs(self):
        (self.scripts / 'other.dat').write_bytes(self.raw)
        same = self.rows[0]
        with patch.object(script_calls, 'inventory', wraps=script_calls.inventory) as scan:
            result = self.search([[same, same], [same, (42, 'other', 'Play')]], event_id=42)
        self.assertEqual(scan.call_count, 2)
        self.assertEqual(result['total_sites'], 6)
        self.assertEqual((result['linked_rows'], result['linked_sites']), (4, 4))
        other, play = result['matches']
        self.assertEqual([other['script'], play['script']], ['other', 'play'])
        self.assertEqual(other['sites'], play['sites'])
        self.assertEqual([(r['directory_index'], r['index']) for r in play['rows']], [(0, 0), (0, 1), (1, 0)])
        self.assertEqual(result['rows_without_calls'], [])

    def test_intersection_before_search_and_exact_declaration(self):
        groups = [[(10, 'play', 'Play_END'), (11, 'play', 'Play'), (11, 'bad', 'Play_END')]]
        (self.scripts / 'bad.dat').write_bytes(b'broken')
        result = self.search(groups, event_id=10, function='Play_END', value=65535, integer=-2)
        self.assertEqual(result['filters'], dict(event_id=10, function='Play_END', value=65535,
                                                 callee='Leave', integer=-2))
        self.assertEqual(result['selected_rows'], 1)
        self.assertEqual(result['linked_sites'], 1)
        self.assertEqual(result['matches'][0]['caller'], 'Play_END')
        self.assertEqual(result['other_callers'][0]['caller'], 'Play')
        for filters in (dict(function='play'), dict(event_id=12), dict(value=1)):
            with patch.object(script_calls, 'inventory') as scan:
                empty = self.search(groups, **filters)
                scan.assert_not_called()
            self.assertEqual((empty['matches'], empty['other_callers'], empty['rows_without_calls']), ([], [], []))
        with self.assertRaises(ValueError):
            self.search(groups, event_id=11)

    def test_declaration_index_is_not_body_order(self):
        self.file.write_bytes(sample())
        result = self.search([[(7, 'play', 'Play_END')]], integer=-2)
        group, = result['matches']
        self.assertEqual(group['caller_index'], 1)
        self.assertEqual(group['rows'][0]['symbol']['code_offset'], 96)
        site, = group['sites']
        self.assertEqual((site['packet_offset'], site['call_offset'], site['return_offset']), (96, 120, 123))
        self.assertEqual(site['argument_words'], [0x40000001, 0x7ffffffe])
        self.assertEqual(site['integer_arguments'], [1, -2])

    def test_unlinked_caller_is_not_guessed_from_name_or_numeric_id(self):
        self.file.write_bytes(sample())
        result = self.search([[(1, 'play', 'Play'), (1, 'missing', 'Play_END')]])
        self.assertEqual(result['matches'], [])
        self.assertEqual(result['linked_sites'], 0)
        self.assertEqual(result['other_callers'][0]['caller'], 'Play_END')
        self.assertEqual(len(result['rows_without_calls']), 2)

    def test_blank_target_and_program_name_case(self):
        result = self.search([[(0, '', ''), (1, 'Play', 'Play')]], game='ysx')
        self.assertEqual(result['outcomes'], {'empty': 1, 'missing_script': 1})
        self.assertEqual(result['script_sha256'], {})
        self.assertEqual(result['selected_sites'], 0)

    def test_callee_and_signed_arguments_are_exact(self):
        self.assertEqual(self.search(integer=0)['linked_sites'], 2)
        self.assertEqual(self.search(callee='leave')['selected_sites'], 0)
        self.assertEqual(self.search(integer=2)['selected_sites'], 0)
        self.file.write_bytes(assembled([None, 0.0, 'zero']))
        result = self.search(integer=0)
        self.assertEqual(result['total_sites'], 3)
        self.assertEqual(result['selected_sites'], 0)
        self.assertEqual(result['rows_without_calls'][0]['symbol']['index'], 0)

    def test_typed_arguments_in_linked_and_unlinked_sites_across_profiles(self):
        data = assembled([None, 1.5, -2, 'text'])
        self.file.write_bytes(data)
        expected = script_calls.inventory(data, float_argument=1.5, integer=-2)
        for game in event_index.TABLES:
            with self.subTest(game=game):
                report = self.search(game=game, float_argument=1.5, integer=-2)
                self.assertEqual(report['version'], 2)
                self.assertEqual(report['filters']['float_word'], 0x8ff00000)
                linked, = report['matches']
                other, = report['other_callers']
                self.assertEqual(linked['sites'] + other['sites'], expected['sites'])
                self.assertEqual((report['linked_sites'], report['linked_rows']), (2, 1))
                missing = self.search(game=game, float_argument=1.5, integer=1)
                self.assertEqual(missing['selected_sites'], 0)
                self.assertEqual(len(missing['rows_without_calls']), len(self.rows))
                self.assertEqual(self.search(game=game, float_argument=-2.0)['linked_rows'], 0)
        with patch.object(event_calls, 'MAX_WORDS', 11), self.assertRaisesRegex(ValueError, 'budget'):
            self.search(float_argument=1.5)

    def test_typed_empty_search_and_invalid_filters(self):
        for options in (dict(float_argument=0.0), dict(typed_arguments=True)):
            report = self.search(event_id=43, **options)
            self.assertEqual(report['version'], 2)
            self.assertEqual(report['filters']['float_word'], 0x80000000 if 'float_argument' in options else None)
            self.assertEqual(report['total_sites'], 0)
            self.assertEqual(report['rows_without_calls'][0]['status'], 'missing_script')
        for options in (dict(float_argument=False), dict(float_argument=float('nan')), dict(typed_arguments=1)):
            with self.assertRaises(ValueError):
                self.search(event_id=43, **options)

    def test_invalid_filters_even_when_no_files_match(self):
        for options in (dict(callee=None), dict(callee=''), dict(callee='a\0b'), dict(callee='木' * 86),
                        dict(integer=True), dict(integer=1 << 29), dict(integer=-(1 << 29) - 1),
                        dict(value=2, game='sky1'), dict(event_id=-1)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.search([[(7, 'none', 'Missing')]], **options)
        with self.assertRaises(ValueError):
            event_calls.inventory(b'', game='kyoto', scripts=None, callee='Leave')

    def test_aggregate_budgets_include_other_callers_before_grouping(self):
        (self.scripts / 'other.dat').write_bytes(self.raw)
        groups = [[(1, 'play', 'Play'), (2, 'other', 'Play')]]
        for key, cap in [('MAX_SITES', 6), ('MAX_WORDS', 18)]:
            with patch.object(event_calls, key, cap):
                self.assertEqual(self.search(groups)['selected_sites'], 6)
            with patch.object(event_calls, key, cap - 1), self.assertRaisesRegex(ValueError, 'budget'):
                self.search(groups)
        with patch.object(script_calls, 'MAX_SITES', 2), self.assertRaisesRegex(ValueError, 'budget'):
            self.search(groups, callee='None')
        with patch.object(event_index, 'MAX_TOTAL', len(self.raw)), self.assertRaisesRegex(ValueError, 'budget'):
            self.search(groups)

    def test_missing_declaration_keeps_unlinked_calls_and_ignores_unlisted_files(self):
        (self.scripts / 'unused.dat').write_bytes(b'invalid')
        result = self.search([[self.rows[1]]])
        self.assertEqual(result['linked_sites'], 0)
        self.assertEqual(result['rows_without_calls'][0]['status'], 'missing_symbol')
        self.assertEqual([group['caller'] for group in result['other_callers']], ['Play', 'Play_END'])
        self.assertEqual(result['selected_sites'], 3)

    def test_calls_never_link_to_a_different_program_with_the_same_index(self):
        (self.scripts / 'other.dat').write_bytes(assembled([2, 3, 4]))
        result = self.search([[(1, 'play', 'Play'), (1, 'other', 'Play')]], integer=-2)
        self.assertEqual([g['script'] for g in result['matches']], ['play'])
        self.assertEqual([g['script'] for g in result['other_callers']], ['play'])
        self.assertEqual([r['script'] for r in result['rows_without_calls']], ['other'])
        self.assertEqual((result['linked_sites'], result['linked_rows']), (2, 1))

    def test_changed_directory_membership_is_refused(self):
        original = event_index.inventory

        def change(*args, **kwargs):
            result = original(*args, **kwargs)
            (self.scripts / 'gone.dat').write_bytes(self.raw)
            return result

        with patch.object(event_index, 'inventory', side_effect=change), self.assertRaisesRegex(ValueError, 'selection'):
            self.search()

    def test_typed_command_with_event_and_argument_filters(self):
        data = table('kyoto', [self.rows])
        source = self.root / 'copy.tbl'
        source.write_bytes(data)
        self.file.write_bytes(assembled([1.5, -2]))
        for extra, options in ((['--typed-arguments'], dict(typed_arguments=True)),
                               (['--float', '1.5'], dict(float_argument=1.5))):
            out = self.root / (extra[0] + '.json')
            args = ['event_calls.py', str(source), '--game', 'kyoto', '--scripts', str(self.scripts),
                    '--event-id', '42', '--callee', 'Leave', '--integer', '-2', *extra, '--output', str(out)]
            with pin('kyoto', data), patch.object(sys, 'argv', args), contextlib.redirect_stdout(io.StringIO()):
                event_calls.main()
            self.assertEqual(json.loads(out.read_bytes()), self.search(event_id=42, integer=-2, **options))

    def test_command_checks_changed_inputs_and_preserves_existing_output(self):
        data = table('kyoto', [self.rows])
        source = self.root / 'copy.tbl'
        source.write_bytes(data)
        out = self.root / 'new' / 'calls.json'
        args = ['event_calls.py', str(source), '--game', 'kyoto', '--scripts', str(self.scripts),
                '--value', '0', '--callee', 'Leave', '--integer', '-2', '--output', str(out)]
        with patch.object(sys, 'argv', args), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                event_calls.main()
            self.assertFalse(out.exists())
            with pin('kyoto', data):
                for reads in ([data, self.raw, assembled([None, -3, 0])],
                              [data, self.raw, self.raw, data[:-1]]):
                    with patch.object(event_index, '_read', side_effect=reads), self.assertRaises(SystemExit):
                        event_calls.main()
                    self.assertFalse(out.exists())
                event_calls.main()
                report = out.read_bytes()
                self.assertEqual(json.loads(report), self.search(value=0, integer=-2))
                with self.assertRaises(SystemExit):
                    event_calls.main()
                self.assertEqual(out.read_bytes(), report)
        self.assertEqual(self.file.read_bytes(), self.raw)
        self.assertEqual(source.read_bytes(), data)


if __name__ == '__main__':
    unittest.main()
