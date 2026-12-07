import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
from publication_fixtures import private_evidence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
from application_state import decode, compare, capture, ObservationTransition
from application_viewport import decode as decode_viewport
from game_test_saves import SaveIsolation
from run_sky2_integration import inventory


class ApplicationStateTests(unittest.TestCase):
    def test_reusable_process_copy_preserves_each_own_layout_and_identity_guard(self):
        import struct
        from application_state import capture_from,PROFILES
        from types import SimpleNamespace
        for exe,(sha,root,storage,table) in PROFILES.items():
            base=0x140000000;pointers={base+root:base+storage,base+storage:base+table}
            indexed=exe in ('kuro.exe','kuro2.exe','kyoto_xanadu.exe','kai.exe')
            count,state,kind={'kuro.exe':(0x178,0x18c,'<I'),'kuro2.exe':(0x168,0x17c,'<I'),
                              'kyoto_xanadu.exe':(0x248,0x25c,'<I'),'kai.exe':(0x1b8,0x1d4,'<I')}.get(exe,(0x470,0x478,'<Q'))
            raw={base+storage+count:struct.pack(kind,0 if indexed else 1),base+storage+state:struct.pack('<i',1)}
            process=SimpleNamespace(base=base,pointer=lambda at:pointers[at],read=lambda at,n:raw[at][:n]);profile=dict(executable=exe,sha256=sha)
            value=capture_from(process,profile);self.assertEqual(value['snapshot'],dict(state_id=1));self.assertIs(value['atomic'],False)
            pointers[base+storage]+=8
            with self.assertRaises(ValueError):capture_from(process,profile)

    def test_viewport_transition_unavailable_and_bounds(self):
        self.assertEqual(decode_viewport((1920,800),(0,140),(1920,800),(0,140)),dict(x=0,y=140,width=1920,height=800))
        self.assertIsNone(decode_viewport((0,0),(0,0),(0,0),(0,0)))
        for dimensions,offsets in (((0,1080),(0,0)),((-1,1080),(0,0)),((65536,1080),(0,0)),((1920,1080),(-1,0))):
            with self.assertRaises(ValueError):decode_viewport(dimensions,offsets,dimensions,offsets)
        with self.assertRaises(ObservationTransition):decode_viewport((1920,800),(0,140),(1920,1080),(0,0))

    @private_evidence
    def test_viewport_original_publisher_and_renderer_consumers(self):
        frozen=json.loads((ROOT/'tests/fixtures/kyoto_viewport_originals.json').read_text())
        rows={row['entry']:row['function'] for row in frozen['fixtures']}
        self.assertTrue(all(row['walk']['complete_static_walk'] for row in rows.values()))
        header=(ROOT/'src/windows/application_viewport.h').read_text()
        pins=re.findall(r'\{(0x[0-9a-f]+), (\d+), "([0-9a-f]{64})"',header)
        self.assertEqual(len(pins),3)
        for rva,size,sha in pins:
            body=bytes.fromhex(rows[int(rva,16)]['code_hex'])
            self.assertEqual(len(body),int(size));self.assertEqual(hashlib.sha256(body).hexdigest(),sha)
        instructions={int(i['rva'],16):bytes.fromhex(i['code_hex']) for row in rows.values() for i in row['instructions']}
        for address,code in {0x4eabd7:'89bbd0000000',0x4eabdd:'89b3d4000000',
                             0x4eab65:'898344010000',0x4eab7b:'898348010000',
                             0x4829f:'448b85d0000000',0x482a9:'8b95d4000000'}.items():
            self.assertEqual(instructions[address],bytes.fromhex(code))

    def test_empty_and_sentinel_are_unavailable(self):
        self.assertIsNone(decode(0, 5, 0))
        self.assertIsNone(decode(1, -1, 1))
        for value in (0, 4, 5, 11): self.assertEqual(decode(1, value, 1), dict(state_id=value))

    def test_unknown_ids_and_non_atomic_changes_refuse(self):
        for value in (-2, 12, 2147483647):
            with self.assertRaises(ValueError): decode(1, value, 1)
        with self.assertRaises(ObservationTransition): decode(1, 4, 2)
        with self.assertRaises(ObservationTransition): compare(dict(snapshot=dict(state_id=4)), dict(state_id=4), dict(snapshot=dict(state_id=5)))
        with self.assertRaises(AssertionError): compare(dict(snapshot=dict(state_id=4)), dict(state_id=5), dict(snapshot=dict(state_id=4)))

    def test_daybreak_zero_index_is_valid_and_not_ys_empty_count(self):
        self.assertEqual(decode(0, 4, 0, indexed=True), dict(state_id=4))
        self.assertEqual(decode(3, 7, 3, indexed=True), dict(state_id=7))
        self.assertIsNone(decode(0, -1, 0, indexed=True))
        for index, state in ((4, 4), (-1, 4), (0, 8)):
            with self.assertRaises(ValueError): decode(index, state, index, indexed=True)
        self.assertEqual(decode(0, 5, 0, indexed=True, slots=6), dict(state_id=5))
        with self.assertRaises(ValueError): decode(0, 6, 0, indexed=True, slots=6)
        self.assertEqual(decode(15, 5, 15, indexed=True, slots=6, positions=16), dict(state_id=5))
        with self.assertRaises(ValueError): decode(16, 5, 16, indexed=True, slots=6, positions=16)

    def test_cross_game_and_wrong_build_refuse_before_memory_access(self):
        for executable, sha in [('ysx.exe', '0'*64), ('ysx_pn.exe', '0'*64), ('kuro.exe', '0'*64)]:
            with self.assertRaises(ValueError): capture(0, dict(executable=executable, sha256=sha))

    def test_isolation_preserves_original_even_when_game_writes_copies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)/'saves'; root.mkdir(); (root/'original').write_bytes(b'known fixture')
            output = Path(directory)/'evidence'; output.mkdir(); before = inventory(root)
            isolation = SaveIsolation(root, output); isolation.activate()
            (root/'original').write_bytes(b'game system write'); (root/'autosave').write_bytes(b'generated')
            self.assertEqual(inventory(isolation.original), before)
            self.assertTrue(isolation.restore()['originals_restored'])
            self.assertEqual(inventory(root), before)
            self.assertEqual((output/'generated-saves/original').read_bytes(), b'game system write')
            self.assertFalse(isolation.original.exists())

    def test_isolation_recovers_interrupted_directory_activation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)/'saves'; root.mkdir(); (root/'save').write_bytes(b'original')
            output = Path(directory)/'evidence'; output.mkdir()
            isolation = SaveIsolation(root, output)
            root.rename(isolation.original); isolation.moved_original = True
            self.assertTrue(isolation.restore()['originals_restored'])
            self.assertEqual((root/'save').read_bytes(), b'original')

    def test_isolation_retries_windows_sharing_delay_on_staged_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()/'saves'; root.mkdir(); (root/'save').write_bytes(b'original')
            output = Path(directory)/'evidence'; output.mkdir()
            isolation = SaveIsolation(root, output)
            change = Path.rename
            attempts = []

            def rename(source, destination):
                if source == isolation.copy:
                    attempts.append(destination)
                    if len(attempts) == 1:
                        error = PermissionError('Temporary Windows sharing delay')
                        error.winerror = 5
                        raise error
                return change(source, destination)

            with patch.object(Path, 'rename', rename), patch('game_test_saves.time.sleep') as sleep:
                isolation.activate()
            self.assertEqual(attempts, [root, root])
            sleep.assert_called_once()
            self.assertTrue(isolation.restore()['originals_restored'])
            self.assertEqual((root/'save').read_bytes(), b'original')

    @private_evidence
    def test_complete_original_bodies_and_exact_copied_word(self):
        frozen = json.loads((ROOT/'tests/fixtures/ysx_application_state_originals.json').read_text())
        rows = {row['entry']: row['function'] for row in frozen['fixtures']}
        self.assertTrue(all(row['walk']['complete_static_walk'] for row in rows.values()))
        header = (ROOT/'src/windows/application_state.h').read_text()
        pn = json.loads((ROOT/'tests/fixtures/pn_application_state_originals.json').read_text())
        pn_rows = {row['entry']: row['function'] for row in pn['fixtures']}
        self.assertTrue(all(row['walk']['complete_static_walk'] for row in pn_rows.values()))
        all_rows = rows | pn_rows
        daybreak = json.loads((ROOT/'tests/fixtures/daybreak_application_state_originals.json').read_text())
        daybreak_rows = {row['entry']: row['function'] for row in daybreak['fixtures']}
        self.assertTrue(all(row['walk']['complete_static_walk'] for row in daybreak_rows.values()))
        all_rows |= daybreak_rows
        second = json.loads((ROOT/'tests/fixtures/daybreak2_application_state_originals.json').read_text())
        second_rows = {row['entry']: row['function'] for row in second['fixtures']}
        self.assertTrue(all(row['walk']['complete_static_walk'] for row in second_rows.values()))
        all_rows |= second_rows
        kyoto = json.loads((ROOT/'tests/fixtures/kyoto_application_state_originals.json').read_text())
        kyoto_rows = {row['entry']: row['function'] for row in kyoto['fixtures']}
        self.assertTrue(all(row['walk']['complete_static_walk'] for row in kyoto_rows.values()))
        all_rows |= kyoto_rows
        horizon = json.loads((ROOT/'tests/fixtures/horizon_application_state_originals.json').read_text())
        horizon_rows = {row['entry']: row['function'] for row in horizon['fixtures']}
        self.assertTrue(all(row['walk']['complete_static_walk'] for row in horizon_rows.values()))
        all_rows |= horizon_rows
        pins = re.findall(r'\{(0x[0-9a-f]+), (\d+), "([0-9a-f]{64})"', header)
        self.assertEqual(len(pins), 24)
        for rva, size, sha in pins:
            body = bytes.fromhex(all_rows[int(rva, 16)]['code_hex'])
            self.assertEqual(len(body), int(size))
            self.assertEqual(hashlib.sha256(body).hexdigest(), sha)
        instructions = {int(i['rva'], 16): bytes.fromhex(i['code_hex']) for row in rows.values() for i in row['instructions']}
        # Exact native dword publishers; manager is embedded at CApp+0x110.
        self.assertEqual(instructions[0x1d2c27], bytes.fromhex('898368030000'))
        self.assertEqual(instructions[0x1e197f], bytes.fromhex('898768030000'))
        self.assertEqual(instructions[0x1d2db6], bytes.fromhex('898368030000'))
        self.assertEqual(instructions[0x1ce297], bytes.fromhex('488d8f10010000'))
        self.assertEqual(instructions[0x1ccd48], bytes.fromhex('ba05000000'))
        self.assertEqual(instructions[0x1ccd50], bytes.fromhex('e8fb5e0000'))
        pn_instructions = {int(i['rva'], 16): bytes.fromhex(i['code_hex']) for row in pn_rows.values() for i in row['instructions']}
        self.assertEqual(pn_instructions[0x2290b7], bytes.fromhex('898368030000'))
        self.assertEqual(pn_instructions[0x22a87f], bytes.fromhex('898768030000'))
        self.assertEqual(pn_instructions[0x229270], bytes.fromhex('898368030000'))
        self.assertEqual(pn_instructions[0x21f070], bytes.fromhex('41b80c000000'))
        instructions = {int(i['rva'], 16): bytes.fromhex(i['code_hex']) for row in daybreak_rows.values() for i in row['instructions']}
        self.assertEqual(instructions[0x360dd], bytes.fromhex('89878c010000'))
        self.assertEqual(instructions[0x3607b], bytes.fromhex('48638778010000'))
        self.assertEqual(instructions[0x317a8], bytes.fromhex('c7058abf8d00ffffffff'))
        for original_rows, assertions in (
            (second_rows,{0x33ff1:'48638768010000',0x3404f:'89877c010000'}),
            (kyoto_rows,{0x434c1:'48638548020000',0x43535:'89855c020000'}),
            (horizon_rows,{0x24924:'488d0d35b3d300',0x2492b:'e8d00f0400',
                           0x62f166:'48893d43217300',0x6b762:'8987d4010000'})):
            instructions={int(i['rva'],16):bytes.fromhex(i['code_hex']) for row in original_rows.values() for i in row['instructions']}
            for address,code in assertions.items():
                self.assertEqual(instructions[address],bytes.fromhex(code))


if __name__ == '__main__': unittest.main()
