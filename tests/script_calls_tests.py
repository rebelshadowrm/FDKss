"""Synthetic #scp call packets, independent of copyrighted programs."""
import contextlib
import hashlib
import io
import json
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import compile_script
import script_calls as calls


def replace(data, offset, fmt, value):
    edited = bytearray(data)
    struct.pack_into('<' + fmt, edited, offset, value)
    return bytes(edited)


# This fixture puts index 1 first in code, with both names after the bodies.
# The target takes two inputs. The two pushes encode the arguments (1, -2).
START = 96
RESUME = START + 27


def sample():
    data = bytearray(START)
    struct.pack_into('<4s5I', data, 0, b'#scp', 24, 2, 88, 0, 0)
    data.extend(struct.pack('<BBIBBI', 0, 4, 1, 0, 4, RESUME))
    data.extend(bytes.fromhex('00 04 fe ff ff 7f 00 04 01 00 00 40 0c 00 00 0d 0d'))
    for address, code, inputs, name in ((24, RESUME + 1, 2, b'Leave'), (56, START, 0, b'Play_END')):
        struct.pack_into('<IBBBB6I', data, address, code, inputs, 0, 0, 0, 0, 88, 0, 0,
                         zlib.crc32(name) ^ 0xffffffff, 0xc0000000 | len(data))
        data.extend(name + b'\0')
    return bytes(data)


def assembled(args, defaults=()):
    size = len(args) + len(defaults)
    return compile_script.compile_source({
        'format': 'fdk-asm-1',
        'functions': [
            dict(name='Play', code=[['call', 'Leave', args], ['call', 'Leave', args], ['return']]),
            dict(name='Play_END', code=[['call', 'Leave', args], ['return']]),
            dict(name='Leave', inputs=size, defaults=list(defaults),
                 code=[['save', 0] for _ in range(size)] + [['return']]),
        ]
    })


class InventoryTests(unittest.TestCase):
    def test_unsorted_entries_and_absolute_offsets(self):
        data = sample()
        result = calls.inventory(data)
        self.assertEqual(result['format'], 'fdkss.script-calls')
        self.assertEqual(result['version'], 1)
        self.assertEqual(result['sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(result['size_bytes'], len(data))
        self.assertEqual(result['function_count'], 2)
        self.assertEqual(result['filters'], dict(caller=None, callee=None, integer=None))
        self.assertEqual(result['total_sites'], 1)
        self.assertEqual(result['selected_sites'], 1)
        self.assertEqual(result['sites'], [
            dict(caller='Play_END', caller_index=1, callee='Leave', callee_index=0,
                 packet_offset=96, call_offset=120, return_offset=123,
                 argument_words=[0x40000001, 0x7ffffffe], integer_arguments=[1, -2])
        ])

    def test_compiler_repeated_sites_and_trailing_defaults(self):
        data = assembled([-(1 << 29), 0, (1 << 29) - 1], [-1, 17])
        result = calls.inventory(data, caller='Play', callee='Leave', integer=-1)
        self.assertEqual(result['total_sites'], 3)
        self.assertEqual(result['selected_sites'], 2)
        first, second = result['sites']
        self.assertEqual(first['return_offset'], second['packet_offset'])
        for site in (first, second):
            self.assertEqual(site['argument_words'], [0x60000000, 0x40000000, 0x5fffffff,
                                                      0x7fffffff, 0x40000011])
            self.assertEqual(site['integer_arguments'], [-536870912, 0, 536870911, -1, 17])
        for value in first['integer_arguments']:
            self.assertEqual(calls.inventory(data, integer=value)['selected_sites'], 3)

    def test_exact_intersection_without_fallback(self):
        for filters in (dict(caller='Play'), dict(callee='leave'), dict(integer=2),
                        dict(caller='Play_END', callee='Leave', integer=-1)):
            result = calls.inventory(sample(), **filters)
            self.assertEqual(result['total_sites'], 1)
            self.assertEqual(result['selected_sites'], 0)
            self.assertEqual(result['sites'], [])

    def test_only_integer_tags_match(self):
        data = assembled([None, 1.0, 'example'])
        result = calls.inventory(data)
        for site in result['sites']:
            self.assertEqual(site['argument_words'], [0, 0x8fe00000, 0xc0000000 | data.index(b'example\0')])
            self.assertEqual(site['integer_arguments'], [None, None, None])
        self.assertEqual(calls.inventory(data, integer=0)['selected_sites'], 0)
        self.assertEqual(calls.inventory(data, integer=1)['selected_sites'], 0)

    def test_typed_view_preserves_raw_words_order_and_defaults(self):
        data = assembled([None, -(1 << 29), 'text', 1.5], [0, -0.5])
        legacy = calls.inventory(data)
        result = calls.inventory(data, typed_arguments=True)
        self.assertEqual(result['version'], 2)
        self.assertEqual(result['filters'], dict(legacy['filters'], float_argument=None, float_word=None))
        for site, original in zip(result['sites'], legacy['sites'], strict=True):
            arguments = site.pop('arguments')
            self.assertEqual(site, original)
            self.assertEqual(arguments, [
                dict(kind='nil'), dict(kind='integer', value=-536870912),
                dict(kind='string', offset=data.index(b'text\0')), dict(kind='float', value=1.5),
                dict(kind='integer', value=0), dict(kind='float', value=-0.5),
            ])
        self.assertEqual(calls.inventory(assembled([]), typed_arguments=True)['sites'][0]['arguments'], [])

    def test_string_tag_reports_only_the_checked_offset(self):
        # The final byte is in range but cannot start a terminated string.
        raw = sample() + b'\xff'
        for offset in (0, len(raw) - 1, len(raw)):
            data = replace(raw, START + 20, 'I', 0xc0000000 | offset)
            sites = calls.inventory(data, typed_arguments=True)['sites']
            if offset == len(raw):
                self.assertEqual(sites, [])
            else:
                self.assertEqual(sites[0]['arguments'][0], dict(kind='string', offset=offset))

    def test_packed_equality_and_integer_intersection(self):
        # Three low-bit increments round to the same stored immediate.
        data = assembled([1.0, -2])
        for delta in range(5):
            value = 1.0 + delta * 2**-23
            report = calls.inventory(data, float_argument=value, integer=-2, caller='Play')
            self.assertEqual(report['version'], 2)
            self.assertEqual(report['filters']['float_argument'], value)
            self.assertEqual(report['filters']['float_word'], 0x8fe00000 + delta // 4)
            self.assertEqual(report['selected_sites'], 2 if delta < 4 else 0)
            for site in report['sites']:
                self.assertEqual(site['arguments'][0], dict(kind='float', value=1.0))
        for options in (dict(float_argument=-2.0), dict(float_argument=1.0, integer=1),
                        dict(float_argument=1.0, callee='leave')):
            self.assertEqual(calls.inventory(data, **options)['selected_sites'], 0)

    def test_float_words_across_signs_exponents_and_payloads(self):
        # Independently evaluate the 21 stored fractional bits for every exponent.
        for sign in (0, 1):
            for exponent in range(256):
                for fraction in (0, 1, 255, 1 << 19, 1 << 20, (1 << 21) - 1):
                    raw = 0x80000000 | sign << 29 | exponent << 21 | fraction
                    actual = calls._argument(raw)
                    if exponent == 255:
                        label = 'nan' if fraction else ('-infinity' if sign else 'infinity')
                        self.assertEqual(actual, dict(kind='float', value=None, nonfinite=label))
                    else:
                        mantissa = fraction + (1 << 21 if exponent else 0)
                        value = math.ldexp(mantissa, max(1, exponent) - 148)
                        self.assertEqual(actual, dict(kind='float', value=-value if sign else value))
                        self.assertEqual(math.copysign(1, actual['value']), -1 if sign else 1)

    def test_subnormal_and_nonfinite_words_are_strict_json(self):
        for word, argument in ((0x80000001, dict(kind='float', value=2**-147)),
                               (0x9fe00000, dict(kind='float', value=None, nonfinite='infinity')),
                               (0xbfe00000, dict(kind='float', value=None, nonfinite='-infinity')),
                               (0xbfffffff, dict(kind='float', value=None, nonfinite='nan'))):
            data = replace(sample(), START + 20, 'I', word)
            report = calls.inventory(data, typed_arguments=True)
            site, = json.loads(json.dumps(report, allow_nan=False))['sites']
            self.assertEqual(site['arguments'][0], argument)
            self.assertEqual(site['argument_words'][0], word)
            self.assertIsNone(site['integer_arguments'][0])
            self.assertEqual(calls.inventory(data, float_argument=0.0)['sites'], [])

    def test_invalid_typed_filters_and_unchanged_work_limits(self):
        for value in (True, 1, '1', math.inf, -math.inf, math.nan, 1e40, 2**-127, -1e-300):
            with self.subTest(value=value), self.assertRaises(ValueError):
                calls.inventory(sample(), float_argument=value)
        for value in (None, 1, 'yes'):
            with self.assertRaises(ValueError):
                calls.inventory(sample(), typed_arguments=value, float_argument=1.0)
        with patch.object(calls, 'MAX_WORDS', 1), self.assertRaisesRegex(ValueError, 'budget'):
            calls.inventory(sample(), float_argument=1.0)

    def test_empty_program_and_no_arguments(self):
        empty = struct.pack('<4s5I', b'#scp', 24, 0, 24, 0, 0)
        self.assertEqual(calls.inventory(empty)['sites'], [])
        sites = calls.inventory(assembled([]))['sites']
        self.assertEqual([s['caller'] for s in sites], ['Play', 'Play', 'Play_END'])
        for site in sites:
            self.assertEqual(site['argument_words'], [])
            self.assertEqual(site['return_offset'] - site['packet_offset'], 15)

    def test_register_arguments_are_out_of_scope(self):
        for args in ([{'register': 2}], [0, {'register': 0}], [{'register': 0}, 1, 2]):
            self.assertEqual(calls.inventory(assembled(args))['total_sites'], 0)

    def test_discard_partial_or_inconsistent_packets(self):
        for index, value in ((0, 2), (1, 1), (2, 0), (6, 9), (7, 8), (8, RESUME - 1),
                             (8, RESUME + 1), (8, 0), (12, 9), (19, 8), (24, 13), (25, 1), (26, 1)):
            with self.subTest(index=index, value=value):
                data = replace(sample(), START + index, 'B', value)
                self.assertEqual(calls.inventory(data)['sites'], [])
        for raw in (1, 0x3fffffff, 0xffffffff, 0xc0000000 | len(sample())):
            self.assertEqual(calls.inventory(replace(sample(), START + 20, 'I', raw))['sites'], [])
        self.assertEqual(calls.inventory(replace(sample(), 28, 'B', 1))['sites'], [])

    def test_return_must_stay_in_caller(self):
        for offset in (START + 3, RESUME - 3, RESUME - 1, RESUME):
            self.assertEqual(calls.inventory(replace(sample(), 24, 'I', offset))['sites'], [])

    def test_ignore_packets_after_name_pool_begins(self):
        data = sample()
        copy = replace(data[START:RESUME + 1], 2, 'I', 0)
        extra = replace(copy, 8, 'I', len(data) + 27)
        self.assertEqual(calls.inventory(data + extra)['sites'], calls.inventory(data)['sites'])

    def test_refuse_bad_metadata_and_ambiguous_body_ranges(self):
        for offset, value in ((0, 0), (4, 0), (8, 8193), (16, 8193), (24, START),
                              (24, len(sample()) - 1), (36, START - 4), (40, 200000),
                              (48, 0), (52, 0), (56, START - 1), (56, 24)):
            with self.subTest(offset=offset, value=value), self.assertRaises(ValueError):
                calls.inventory(replace(sample(), offset, 'I', value))
        for data in (b'', sample()[:32], sample()[:-1], bytearray(sample())):
            with self.assertRaises(ValueError):
                calls.inventory(data)

    def test_limits_apply_before_selection(self):
        data = assembled([1, -1])
        for module, key, bound in ((calls, 'MAX_SITES', 2), (calls, 'MAX_WORDS', 5),
                                   (calls, 'MAX_PREFIXES', 2),
                                   (calls.event_index, 'MAX_SCRIPT', len(data) - 1),
                                   (calls.event_index, 'MAX_METADATA', 96)):
            with self.subTest(key=key), patch.object(module, key, bound), self.assertRaises(ValueError):
                calls.inventory(data, caller='NoMatch')
        with patch.object(calls, 'MAX_WORDS', 1), self.assertRaisesRegex(ValueError, 'argument budget'):
            calls.inventory(replace(sample(), START + 18, 'B', 9))

    def test_invalid_filters(self):
        for value in (True, 0.5, '1', 1 << 29, -(1 << 29) - 1):
            with self.assertRaises(ValueError):
                calls.inventory(sample(), integer=value)
        for name in (False, '', 'A\0B', '\u00e9' * 128):
            for field in ('caller', 'callee'):
                with self.assertRaises(ValueError):
                    calls.inventory(sample(), **{field: name})


class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / 'test.dat'
        self.source.write_bytes(sample())
        self.output = self.root / 'new' / 'result.json'

    def invoke(self, *options):
        argv = ['script_calls.py', str(self.source), *options, '--output', str(self.output)]
        with patch.object(sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            calls.main()

    def test_new_report_and_no_clobber(self):
        self.invoke('--caller', 'Play_END', '--callee', 'Leave', '--integer', '-2')
        result = json.loads(self.output.read_text(encoding='utf-8'))
        self.assertEqual(result['filters'], dict(caller='Play_END', callee='Leave', integer=-2))
        self.assertEqual(result['selected_sites'], 1)
        previous = self.output.read_bytes()
        with self.assertRaises(SystemExit):
            self.invoke('--integer', '5')
        self.assertEqual(self.output.read_bytes(), previous)
        self.output = self.source
        with self.assertRaises(SystemExit):
            self.invoke()
        self.assertEqual(self.source.read_bytes(), sample())

    def test_signed_zero_cli_and_text_underflow(self):
        self.source.write_bytes(assembled([-0.0, 0, None]))
        for text in ('nan', '-inf', '1e40', '1e-44', '-1e-999', 'not-a-float'):
            with self.subTest(text=text), self.assertRaises(SystemExit):
                self.invoke('--float=' + text)
            self.assertFalse(self.output.parent.exists())
        self.invoke('--float', '-0.0', '--integer', '0')
        report = json.loads(self.output.read_bytes())
        self.assertEqual(report['filters']['float_word'], 0xa0000000)
        self.assertEqual(report['selected_sites'], 3)
        self.assertEqual(math.copysign(1, report['sites'][0]['arguments'][0]['value']), -1)
        self.output = self.root / 'positive.json'
        self.invoke('--typed-arguments', '--float=0')
        self.assertEqual(json.loads(self.output.read_bytes())['selected_sites'], 0)

    def test_invalid_or_changed_inputs_leave_no_report(self):
        with patch.object(calls.event_index, '_read', side_effect=[sample(), sample() + b'\0']), \
                self.assertRaises(SystemExit):
            self.invoke()
        with self.assertRaises(SystemExit):
            self.invoke('--integer', '536870912')
        self.source.write_bytes(b'broken')
        with self.assertRaises(SystemExit):
            self.invoke()
        self.source = self.root
        with self.assertRaises(SystemExit):
            self.invoke()
        self.assertFalse(self.output.parent.exists())

    def test_refuse_reparse_point(self):
        with patch.object(calls.event_index, '_reparse', return_value=True), self.assertRaises(SystemExit):
            self.invoke()
        self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main()
