"""Pinned Daybreak core evidence; original-code cases are private opt-in."""
import hashlib
import json
from pathlib import Path
import sys
import unittest
from publication_fixtures import private_evidence

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from verify_framework_restoration import PROFILES, original_body, require_original, select_profile


class DaybreakCoreTests(unittest.TestCase):
    def test_wrong_build_cannot_select_core_contract(self):
        for path,sha in (('kuro.exe','0'*64),('kuro2.exe',PROFILES['kuro.exe']['sha256'])):
            with self.assertRaises(ValueError): select_profile(dict(path=path,sha256=sha))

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
