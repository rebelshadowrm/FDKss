"""Independent Kyoto/Horizon original contracts; no live process launched here."""
import json
from pathlib import Path
import sys
import unittest
from publication_fixtures import private_evidence

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from verify_framework_restoration import PROFILES, original_body, require_original, select_profile


class CoreContracts(unittest.TestCase):
    def test_new_families_cannot_cross_match_builds(self):
        for exe in ('kai.exe','kyoto_xanadu.exe'):
            other='kai.exe' if exe=='kyoto_xanadu.exe' else 'kyoto_xanadu.exe'
            with self.assertRaises(ValueError):select_profile(dict(path=exe,sha256=PROFILES[other]['sha256']))

    @private_evidence
    def test_independent_complete_bodies_and_owner_sites(self):
        for game,exe in (('kyoto','kyoto_xanadu.exe'),('horizon','kai.exe')):
            frozen=json.loads((ROOT/'tests/fixtures'/ (game+'_core_originals.json')).read_text())
            p=PROFILES[exe]; rows={r['entry']:r['function'] for r in frozen['fixtures']}
            self.assertEqual(frozen['executable_sha256'],p['sha256'])
            self.assertTrue(all(r['walk']['complete_static_walk'] for r in rows.values()))
            body=original_body((ROOT/'src/windows/framework_profiles.h').read_text(),p)
            self.assertEqual(body,bytes.fromhex(rows[p['frame']]['code_hex']))
            for at in range(len(body)):
                changed=bytearray(body); changed[at]^=1
                with self.assertRaises(ValueError):require_original(changed,body)
            instructions={int(i['rva'],16):bytes.fromhex(i['code_hex']) for r in rows.values() for i in r['instructions']}
            if game=='kyoto':
                self.assertEqual(frozen['imports']['0x7d6078'],'GetCurrentThreadId')
                self.assertEqual(instructions[0x4f7628],bytes.fromhex('ff154aea2d00'))
                self.assertEqual(instructions[0x4f762e],bytes.fromhex('8905143a6700'))
                self.assertEqual(instructions[0x6e75cf],bytes.fromhex('488bce'))
                self.assertEqual(instructions[0x4f80b2],bytes.fromhex('f30f104b38'))
                self.assertEqual(p['delta'],0x38)
            else:
                self.assertEqual(frozen['imports']['0xb17270'],'GetCurrentThreadId')
                self.assertEqual(instructions[0x66e1f4],bytes.fromhex('ff1576904a00'))
                self.assertEqual(instructions[0x66e1fa],bytes.fromhex('89055c316f00'))
                self.assertEqual(instructions[0xad17b1],bytes.fromhex('488bce'))
                self.assertEqual(instructions[0x6717e8],bytes.fromhex('f30f104e40'))
                self.assertEqual(p['delta'],0x40)


if __name__=='__main__': unittest.main()
