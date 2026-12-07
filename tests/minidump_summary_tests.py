"""Generated minidumps exercise file bounds and recorded-only crash reporting."""

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import minidump_summary as dump


BASE = 0x140000000
GAME = (r'C:\private-account\ゲーム\example.exe', BASE, 0x1000)
FDKSS = (r'\\invalid.example\shared\FDKSS.DLL', BASE + 0x2000, 0x2000)


def fixture(modules=(GAME, FDKSS), exception=(0xc0000005, BASE + 0x123, [0, 8])):
    # Keep fixed offsets separate from the parser's structs so a layout mistake
    # in the reader cannot silently change the fixture in the same way.
    data = bytearray(32 + 12 * (int(modules is not None) + int(exception is not None)))
    entries = []
    if modules is not None:
        start = len(data)
        data.extend(struct.pack('<I', len(modules)) + b'\0' * (108 * len(modules)))
        entries.append((4, len(data) - start, start))
        for index, (name, base, size) in enumerate(modules):
            encoded = name.encode('utf-16-le')
            row = start + 4 + 108 * index
            struct.pack_into('<QIIII', data, row, base, size, 0x123, 10, len(data))
            data.extend(struct.pack('<I', len(encoded)) + encoded + b'\0\0')
    if exception is not None:
        code, address, parameters = exception
        start = len(data)
        data.extend(b'\0' * 168)
        entries.append((6, 168, start))
        struct.pack_into('<I', data, start, 73)
        struct.pack_into('<I', data, start + 8, code)
        struct.pack_into('<Q', data, start + 24, address)
        struct.pack_into('<I', data, start + 32, len(parameters))
        for index, parameter in enumerate(parameters):
            struct.pack_into('<Q', data, start + 40 + 8 * index, parameter)
        struct.pack_into('<II', data, start + 160, 4, len(data))
        data.extend(b'\x01\x02\x03\x04')
    struct.pack_into('<4sIIIIIQ', data, 0, b'MDMP', 0x1234a793, len(entries), 32, 0, 17, 1)
    for index, entry in enumerate(entries):
        struct.pack_into('<III', data, 32 + 12 * index, *entry)
    return data


class MinidumpSummaryTests(unittest.TestCase):
    def test_saved_exception_maps_half_open_image_range_and_redacts_paths(self):
        data = fixture()
        value = dump.summarize(data)
        self.assertEqual(value['sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(value['exception']['thread_id'], 73)
        self.assertEqual(value['exception']['code'], '0xc0000005')
        self.assertEqual(value['exception']['parameters'], ['0x0', '0x8'])
        self.assertEqual(value['exception']['access']['operation'], 'read')
        self.assertEqual(value['exception']['access']['target_address'], '0x8')
        self.assertEqual(value['fault_location']['rva'], '0x123')
        self.assertEqual(value['fault_location']['module']['name'], 'example.exe')
        self.assertEqual(value['recorded_fdkss']['modules'][0]['name'], 'FDKSS.DLL')
        self.assertEqual(value['recorded_module_count'], 2)
        self.assertNotIn('private-account', json.dumps(value))
        self.assertNotIn('invalid.example', json.dumps(value))
        endpoint = dump.summarize(fixture(exception=(0xc0000005, BASE + 0x1000, [8, 0])))
        self.assertEqual(endpoint['fault_location']['status'], 'unmapped')
        self.assertEqual(endpoint['exception']['access']['operation'], 'execute')

    def test_absence_and_ambiguous_ranges_are_explicit(self):
        missing = dump.summarize(fixture(modules=None))
        self.assertIsNone(missing['recorded_fdkss'])
        self.assertEqual(missing['fault_location']['status'], 'unavailable')
        empty = dump.summarize(fixture(modules=()))
        self.assertEqual(empty['fault_location']['status'], 'unmapped')
        self.assertEqual(empty['recorded_fdkss']['count'], 0)
        absent_exception = dump.summarize(fixture(exception=None))
        self.assertIsNone(absent_exception['exception'])
        self.assertEqual(absent_exception['recorded_fdkss']['count'], 1)
        overlap = dump.summarize(fixture(modules=(GAME, ('other.dll', BASE + 1, 0x1000))))
        self.assertEqual(overlap['fault_location'], dict(status='ambiguous', module=None, rva=None, matches=2))

    def test_access_parameters_and_module_output_are_bounded(self):
        modules = tuple((FDKSS[0], BASE + index * 0x2000, 0x1000) for index in range(18))
        result = dump.summarize(fixture(modules, (0xc0000006, BASE, [1, 0x456, 0xffffffffc0000013])))
        self.assertEqual(result['exception']['access']['operation'], 'write')
        self.assertEqual(result['exception']['access']['underlying_status'], '0xc0000013')
        self.assertEqual(result['recorded_fdkss']['count'], 18)
        self.assertEqual(result['recorded_fdkss']['omitted'], 2)
        self.assertEqual(len(result['recorded_fdkss']['modules']), 16)
        generic = dump.summarize(fixture(exception=(0xe0000001, BASE, [12])))
        self.assertIsNone(generic['exception']['access'])
        with self.assertRaises(dump.DumpError):
            dump.summarize(fixture(exception=(0xc0000005, BASE, [0])))

    def test_invalid_referenced_extents_counts_names_and_versions_refuse(self):
        valid = fixture()
        module_rva = struct.unpack_from('<I', valid, 40)[0]
        exception_rva = struct.unpack_from('<I', valid, 52)[0]
        name_rva = struct.unpack_from('<I', valid, module_rva + 24)[0]
        cases = [
            ('signature', 0, '<4s', b'PE\0\0'), ('version', 4, '<I', 2),
            ('directory count', 8, '<I', 5000), ('directory location', 12, '<I', len(valid)),
            ('duplicate selected stream', 44, '<I', 4), ('overlap', 52, '<I', module_rva),
            ('stream end', 48, '<I', len(valid)), ('module count', module_rva, '<I', 5000),
            ('image overflow', module_rva + 4, '<Q', (1 << 64) - 1),
            ('name pointer', module_rva + 24, '<I', module_rva),
            ('name odd length', name_rva, '<I', 3), ('name overflow', name_rva, '<I', 4098),
            ('name invalid UTF-16', name_rva + 4, '<H', 0xd800),
            ('name embedded NUL', name_rva + 4, '<H', 0),
            ('exception count', exception_rva + 32, '<I', 16),
            ('context out of file', exception_rva + 164, '<I', len(valid)),
        ]
        for label, offset, fmt, value in cases:
            with self.subTest(case=label), self.assertRaises(dump.DumpError):
                data = valid.copy()
                struct.pack_into(fmt, data, offset, value)
                dump.summarize(data)
        for size in (0, 31, 33, len(valid) - 1):
            with self.subTest(size=size), self.assertRaises(dump.DumpError):
                dump.summarize(valid[:size])

    def test_cli_reads_only_explicit_file_and_refuses_bad_input(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'generated.dmp'
            data = fixture()
            path.write_bytes(data)
            with patch.object(Path, 'open', autospec=True, side_effect=Path.open) as opened:
                self.assertEqual(dump.summarize(dump.read_file(path))['status'], 'summarized')
                opened.assert_called_once_with(path, 'rb')
            for content, code in ((data, 0), (b'bad data', 2)):
                path.write_bytes(content)
                process = subprocess.run([sys.executable, str(ROOT / 'tools/minidump_summary.py'), str(path)],
                                         capture_output=True, text=True, timeout=10)
                self.assertEqual(process.returncode, code, process.stderr)
                self.assertEqual(json.loads(process.stdout)['status'], 'summarized' if code == 0 else 'refused')
                self.assertEqual(path.read_bytes(), content)


if __name__ == '__main__':
    unittest.main()
