"""Pinned Daybreak core evidence; original-code cases are private opt-in."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from publication_fixtures import private_evidence

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from verify_framework_restoration import PROFILES, original_body, require_original, select_profile
import verify_framework_restoration as restoration


class DaybreakCoreTests(unittest.TestCase):
    def test_wrong_build_cannot_select_core_contract(self):
        for path,sha in (('kuro.exe','0'*64),('kuro2.exe',PROFILES['kuro.exe']['sha256'])):
            with self.assertRaises(ValueError): select_profile(dict(path=path,sha256=sha))

    def test_restoration_cli_prints_summary_from_the_library_receipt(self):
        receipt = dict(utc='2026-11-20T00:00:00+00:00', pid=12, scope='framework-frame-original-only',
                       verified=True, body_bytes=17, complete_original_matches=True, original_hex='ab')
        with patch.object(restoration, 'capture', return_value=receipt) as capture, redirect_stdout(io.StringIO()) as stdout:
            restoration.main(['identity.json', 'originals.json', '--verify'])
        capture.assert_called_once_with('identity.json', 'originals.json', verify=True)
        self.assertEqual(json.loads(stdout.getvalue()), {key: value for key, value in receipt.items() if key != 'original_hex'})

    def test_capture_refuses_unpinned_executable_and_invalid_creation_before_output(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            exe, identity, manifest = root/'kuro.exe', root/'identity.json', root/'originals.json'
            exe.write_bytes(b'generated executable placeholder')
            for creation, message in ((0, 'Fresh creation'), (12, 'Unknown executable build')):
                identity.write_text(json.dumps(dict(pid=9, creation_filetime=creation, path=str(exe),
                    image_base=0x140000000, sha256=PROFILES['kuro.exe']['sha256'])), encoding='utf8')
                with self.assertRaisesRegex(ValueError, message):
                    restoration.capture(identity,manifest)
                self.assertFalse(manifest.exists())

    @private_evidence
    def test_full_original_contract_and_semantic_sites(self):
        frozen=json.loads((ROOT/'tests/fixtures/daybreak1_core_originals.json').read_text())
        profile=PROFILES['kuro.exe']; self.assertEqual(frozen['executable_sha256'],profile['sha256'])
        rows={r['entry']:r['function'] for r in frozen['fixtures']}
        self.assertTrue(all(r['walk']['complete_static_walk'] for r in rows.values()))
        body=original_body((ROOT/'src/windows/framework_profiles.h').read_text(),profile)
        self.assertEqual(body,bytes.fromhex(rows[profile['frame']]['code_hex']))
        self.assertEqual(hashlib.sha256(body).hexdigest(),profile['body_hash'])
        for offset in range(len(body)):
            changed=bytearray(body); changed[offset]^=1
            with self.assertRaises(ValueError): require_original(changed,body)
        # These bytes are independently frozen sites, not decoded from runtime arrays.
        instructions={int(i['rva'],16):bytes.fromhex(i['code_hex']) for r in rows.values() for i in r['instructions']}
        self.assertEqual(instructions[0x3ff575],bytes.fromhex('ff155dac3300'))
        self.assertEqual(frozen['imports']['0x73a1d8'],'GetCurrentThreadId')
        self.assertEqual(instructions[0x3ff57b],bytes.fromhex('8905b7f65000'))
        self.assertEqual(instructions[0x4cf227],bytes.fromhex('488bce'))
        self.assertEqual(instructions[0x4cf4df],bytes.fromhex('488bce'))
        self.assertEqual(instructions[0x4cf4e7],bytes.fromhex('e8c408f3ff'))
        self.assertEqual(instructions[0x3ffdfd],bytes.fromhex('f30f104d3c'))
        self.assertEqual(instructions[0x4002bc],bytes.fromhex('33c0'))

    @private_evidence
    def test_daybreak2_has_independent_body_owner_and_receiver(self):
        frozen=json.loads((ROOT/'tests/fixtures/daybreak2_core_originals.json').read_text())
        profile=PROFILES['kuro2.exe']; self.assertEqual(frozen['executable_sha256'],profile['sha256'])
        rows={r['entry']:r['function'] for r in frozen['fixtures']}
        self.assertTrue(all(r['walk']['complete_static_walk'] for r in rows.values()))
        body=original_body((ROOT/'src/windows/framework_profiles.h').read_text(),profile)
        self.assertEqual(body,bytes.fromhex(rows[profile['frame']]['code_hex']))
        for offset in range(len(body)):
            changed=bytearray(body); changed[offset]^=1
            with self.assertRaises(ValueError): require_original(changed,body)
        instructions={int(i['rva'],16):bytes.fromhex(i['code_hex']) for r in rows.values() for i in r['instructions']}
        self.assertEqual(frozen['imports']['0x88d258'],'GetCurrentThreadId')
        self.assertEqual(instructions[0x5864e5],bytes.fromhex('ff156d6d3000'))
        self.assertEqual(instructions[0x5864eb],bytes.fromhex('8905af854f00'))
        self.assertEqual(instructions[0x66db60],bytes.fromhex('498bcf'))
        self.assertEqual(instructions[0x5873c1],bytes.fromhex('33c0'))
        self.assertNotEqual(profile['root'],PROFILES['kuro.exe']['root'])


if __name__=='__main__': unittest.main()
