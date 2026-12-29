"""Synthetic table and scenario metadata tests. No game files are required."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import event_index as events


def program(name='Play'):
    symbol = name.encode('ascii')
    header = struct.pack('<4s5I', b'#scp', 24, 1, 56, 0, 0)
    descriptor = struct.pack('<IBBBB6I', 56, 1, 0, 0, 0, 0, 56, 0, 0,
                             zlib.crc32(symbol) ^ 0xffffffff, 0xc000003c)
    return header + descriptor + bytes(4) + symbol + b'\0'


def table(game, groups, *, alternate=False):
    # Each group is its own directory entry, including identical sections.
    nordics = game in ('ysx', 'ysxpn')
    section = b'EventTable' if nordics else b'EventTableData'
    width = 176 if nordics else 112 if game in ('daybreak1', 'kyoto') else 128
    first = 8 + 80 * len(groups)
    blob = bytearray(first + width * sum(map(len, groups)))
    struct.pack_into('<4sI', blob, 0, b'#TBL', len(groups))
    at = first
    for number, items in enumerate(groups):
        struct.pack_into('<64s4I', blob, 8 + 80 * number, section, 0, at, width, len(items))
        for key, script, symbol in items:
            struct.pack_into('<H', blob, at, key)
            if game == 'kyoto':
                text = {16: script, 24: symbol, 32: 'room', 40: ''}
                # Unrelated fields immediately follow the short ID.
                struct.pack_into('<H', blob, at + 2, 77)
                for offset, values in ((64, [2, 0]), (80, [65535])):
                    struct.pack_into('<QI', blob, at + offset, len(blob), len(values))
                    blob.extend(struct.pack('<' + 'H' * len(values), *values))
            elif nordics:
                text = {24: '' if alternate else script, 32: script if alternate else '', 80: symbol}
            else:
                text = {8: symbol, 56: script}
            for offset, name in text.items():
                struct.pack_into('<Q', blob, at + offset, len(blob))
                blob.extend(name.encode() + b'\0')
            at += width
    return bytes(blob)


def pin(game, data):
    # The production command has no way to override a game profile.
    return patch.dict(events.TABLES, {game: hashlib.sha256(data).hexdigest()})


class EventIndexTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.scripts = self.root / 'scena'
        self.scripts.mkdir()
        self.file = self.scripts / 'sample.dat'
        self.file.write_bytes(program())
        self.rows = [(0, 'sample', 'Play'), (0, 'sample', 'Other'), (65535, 'none', 'Wait')]

    def test_all_eight_profiles_and_outcomes(self):
        self.assertEqual(set(events.TABLES), set(events.table_inspect.PROFILES))
        self.assertEqual(len(set(events.TABLES.values())), 8)
        for game in events.TABLES:
            with self.subTest(game=game):
                data = table(game, [self.rows])
                with pin(game, data):
                    result = events.inventory(data, game=game, scripts=self.scripts)
                self.assertEqual(result['table_sha256'], hashlib.sha256(data).hexdigest())
                self.assertEqual(result['script_sha256'], {'sample': hashlib.sha256(program()).hexdigest()})
                self.assertEqual(result['outcomes'], {'matched': 1, 'missing_symbol': 1, 'missing_script': 1})
                first, second, third = result['rows']
                self.assertEqual(first['symbol'], {'index': 0, 'input_count': 1, 'code_offset': 56})
                self.assertEqual([r['id'] for r in result['rows']], [0, 0, 65535])
                self.assertIsNone(second['symbol'])
                self.assertIsNone(third['symbol'])
                if game in ('ysx', 'sky1'):
                    self.assertEqual(result['schema']['source'], 'KuroTools')
                else:
                    self.assertEqual(result['schema']['explicit_game'], game)

    def test_duplicate_sections_and_ids_keep_coordinates(self):
        data = table('daybreak1', [self.rows, self.rows])
        with pin('daybreak1', data):
            report = events.inventory(data, game='daybreak1', event_id=0)
            self.assertEqual(report['total_rows'], 6)
            self.assertEqual([(x['directory_index'], x['index']) for x in report['rows']],
                             [(0, 0), (0, 1), (1, 0), (1, 1)])
            self.assertEqual([x['name_occurrence'] for x in report['sections']], [0, 1])
            self.assertEqual(report['outcomes'], {'unchecked': 4})
            for name in ('play', 'PLAY', 'OtherName'):
                self.assertEqual(events.inventory(data, game='daybreak1', function=name)['rows'], [])
            with patch.object(events.script_sdk, 'inspect', wraps=events.script_sdk.inspect) as inspect:
                exact = events.inventory(data, game='daybreak1', scripts=self.scripts, function='Play')
            self.assertEqual(exact['outcomes'], {'matched': 2})
            self.assertIsNot(exact['rows'][0]['symbol'], exact['rows'][1]['symbol'])
            inspect.assert_called_once()

    def test_nordics_alternate_program_column_and_empty_target(self):
        for game in ('ysx', 'ysxpn'):
            data = table(game, [[self.rows[0], (1, '', '')]], alternate=True)
            with pin(game, data):
                report = events.inventory(data, game=game, scripts=self.scripts)
            self.assertEqual(report['outcomes'], {'matched': 1, 'empty': 1})
            self.assertIsNone(report['rows'][1]['symbol'])
            both = bytearray(data)
            both[88 + 24:88 + 32] = both[88 + 32:88 + 40]
            with pin(game, both), self.assertRaisesRegex(ValueError, 'Conflicting'):
                events.inventory(both, game=game)

    def test_kyoto_search_both_arrays_and_combine_filters(self):
        data = table('kyoto', [self.rows])
        with pin('kyoto', data):
            for number in (0, 2, 65535):
                report = events.inventory(data, game='kyoto', event_id=0, function='Play', value=number)
                self.assertEqual(report['selected_rows'], 1)
                row, = report['rows']
                self.assertEqual((row['scene'], row['trigger']), ('room', ''))
                self.assertEqual((row['values_a'], row['values_b']), ([2, 0], [65535]))
            self.assertEqual(events.inventory(data, game='kyoto', value=3)['rows'], [])
            self.assertEqual(events.inventory(data, game='kyoto', event_id=1, function='Play')['rows'], [])
            with self.assertRaisesRegex(ValueError, 'only for Kyoto'):
                events.inventory(data, game='sky2', value=0)
            for invalid in (-1, 65536, 1.0, True, '1'):
                for key in ('event_id', 'value'):
                    with self.assertRaises(ValueError):
                        events.inventory(data, game='kyoto', **{key: invalid})
            for invalid in ('', '../', 'a' * 128, True):
                with self.assertRaises(ValueError):
                    events.inventory(data, game='kyoto', function=invalid)

    def test_input_identity_is_checked_before_decoding(self):
        data = table('kyoto', [self.rows])
        with pin('kyoto', data), patch.object(events.table_inspect, 'decode') as decode:
            for game, payload in (('daybreak1', data), ('unknown', data), ('kyoto', data[:-1])):
                with self.assertRaisesRegex(ValueError, 'pinned'):
                    events.inventory(payload, game=game)
            decode.assert_not_called()

    def test_reject_malformed_sections_names_and_array_pointers(self):
        good = table('kyoto', [self.rows])
        for position, replacement in ((8, b'X'), (80, struct.pack('<I', 111)), (88 + 16, bytes(8)),
                                      (88 + 64, struct.pack('<Q', 88)), (88 + 88, b'\xff' * 4)):
            bad = good[:position] + replacement + good[position + len(replacement):]
            with pin('kyoto', bad), self.assertRaises(ValueError):
                events.inventory(bad, game='kyoto')
        for name in ('../sample', 'nested/sample', 'bad\\path', '', 'sample.dat'):
            bad = table('sky2', [[(0, name, 'Play')]])
            with pin('sky2', bad), self.assertRaises(ValueError):
                events.inventory(bad, game='sky2', scripts=self.scripts)

    def test_only_direct_required_files_are_read(self):
        data = table('kyoto', [self.rows])
        (self.scripts / 'unrelated.dat').write_bytes(b'not a script')
        nested = self.scripts / 'more'
        nested.mkdir()
        (nested / 'none.dat').write_bytes(program('Wait'))
        with pin('kyoto', data):
            report = events.inventory(data, game='kyoto', scripts=self.scripts)
            self.assertEqual(report['outcomes']['missing_script'], 1)
            self.file.write_bytes(b'invalid')
            self.assertEqual(events.inventory(data, game='kyoto', scripts=self.scripts,
                                              event_id=65535)['script_sha256'], {})
            with self.assertRaises(ValueError):
                events.inventory(data, game='kyoto', scripts=self.scripts)
            self.file.write_bytes(program()[:-2] + b'x\0')
            with self.assertRaisesRegex(ValueError, 'corrupt'):
                events.inventory(data, game='kyoto', scripts=self.scripts)
            with self.assertRaisesRegex(ValueError, 'directory'):
                events.inventory(data, game='kyoto', scripts=self.file)

    def test_exact_basename_and_non_regular_input(self):
        data = table('sky1', [[(1, 'Sample', 'Play'), (2, 'none', 'Wait')]])
        with pin('sky1', data):
            report = events.inventory(data, game='sky1', scripts=self.scripts)
            self.assertEqual(report['outcomes'], {'missing_script': 2})
            (self.scripts / 'none.dat').mkdir()
            with self.assertRaisesRegex(ValueError, 'regular file'):
                events.inventory(data, game='sky1', scripts=self.scripts)
            with patch.object(events, '_reparse', return_value=True), self.assertRaisesRegex(ValueError, 'directory'):
                events.inventory(data, game='sky1', scripts=self.scripts)

    def test_overlapping_metadata_is_charged_per_access(self):
        # Two descriptors refer to the same 12 bytes of structure metadata.
        record = bytearray(program()[24:56])
        struct.pack_into('<II', record, 16, 1, 88)
        raw = struct.pack('<4s5I', b'#scp', 24, 2, 88, 0, 0) + record * 2 + bytes(12)
        self.assertEqual(events._metadata_cost(raw, 2), (2, 2 * (32 + 4 + 12)))
        data = table('sky1', [[self.rows[0]]])
        with pin('sky1', data), patch.object(events, 'MAX_METADATA', 95), \
                patch.object(events.script_sdk, 'inspect') as inspect:
            for payload, message in [(raw, 'budget'), (raw[:87], 'function table'),
                                     (b'bad!' + raw[4:], 'header'), (raw[:23], 'header')]:
                self.file.write_bytes(payload)
                with self.assertRaisesRegex(ValueError, message):
                    events.inventory(data, game='sky1', scripts=self.scripts)
            inspect.assert_not_called()

    def test_aggregate_metadata_budget_across_programs(self):
        data = table('sky1', [self.rows])
        for path in (self.file, self.scripts / 'none.dat'):
            raw = bytearray(program())
            struct.pack_into('<II', raw, 24 + 16, 4, 0)
            path.write_bytes(raw)
        with pin('sky1', data), patch.object(events, 'MAX_TOTAL', len(raw) * 2), \
                self.assertRaisesRegex(ValueError, 'metadata exceeds total'):
            events.inventory(data, game='sky1', scripts=self.scripts)

    def test_bound_inputs_and_declared_metadata(self):
        data = table('sky2', [self.rows])
        (self.scripts / 'none.dat').write_bytes(program('Wait'))
        with pin('sky2', data):
            for key, limit in [('MAX_FILES', 1), ('MAX_TOTAL', len(program())), ('MAX_SCRIPT', 2),
                               ('MAX_SYMBOLS', 1), ('MAX_DECLARATIONS', 0)]:
                with patch.object(events, key, limit), self.assertRaisesRegex(ValueError, 'budget|Too many'):
                    events.inventory(data, game='sky2', scripts=self.scripts)
            for index in (8, 16, 20):
                payload = bytearray(program())
                struct.pack_into('<I', payload, index, 0xffffffff)
                self.file.write_bytes(payload)
                with self.assertRaisesRegex(ValueError, 'metadata'):
                    events.inventory(data, game='sky2', scripts=self.scripts)

    def test_create_only_output_and_changed_input(self):
        data = table('kyoto', [self.rows])
        path = self.root / 'copy.tbl'
        output = self.root / 'index.json'
        path.write_bytes(data)
        argv = ['event_index.py', str(path), '--game', 'kyoto', '--scripts', str(self.scripts),
                '--function', 'Play', '--event-id', '0', '--value', '0', '--output', str(output)]
        with pin('kyoto', data), patch.object(sys, 'argv', argv), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with patch.object(events, '_read', side_effect=[data, program(), data[:-1]]), self.assertRaises(SystemExit):
                events.main()
            self.assertFalse(output.exists())
            events.main()
            raw = output.read_bytes()
            self.assertEqual(json.loads(raw)['outcomes'], {'matched': 1})
            with self.assertRaises(SystemExit):
                events.main()
            self.assertEqual(output.read_bytes(), raw)
        self.assertEqual(path.read_bytes(), data)
        self.assertEqual(self.file.read_bytes(), program())


if __name__ == '__main__':
    unittest.main()
