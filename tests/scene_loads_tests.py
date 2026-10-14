import hashlib,json
from pathlib import Path
import unittest
from publication_fixtures import private_evidence

class SceneLoadEvidence(unittest.TestCase):
    @private_evidence
    def test_original_loader_contract(self):
        root=Path(__file__).resolve().parents[1]
        data=json.loads((root/'tests/fixtures/ysx_scene_load_originals.json').read_text())
        row=data['functions'][0]
        self.assertTrue(row['walk']['complete_static_walk'])
        self.assertEqual(hashlib.sha256(bytes.fromhex(row['code_hex'])).hexdigest(),
            'ccbe9ec67cdf474d579f483c8f604ea5e3691a2b0e42ef9ef92d1f320a27f578')
        code={i['rva']:i['code_hex'] for i in row['instructions']}
        self.assertEqual(code['0x2fe330'],'e80b073a00') # native file reader
        self.assertEqual(code['0x2fe335'],'440fb6f0') # preserve native AL
        self.assertEqual(code['0x2fe340'],'84c0') # result selects stored path
        self.assertEqual(code['0x2fe34b'],'488d357e417400') # failed read uses empty string
        self.assertEqual(code['0x2fe3e2'],'410fb6c6') # return preserved native result
        caller=data['caller_evidence'][0]
        self.assertTrue(caller['walk']['complete_static_walk'])
        self.assertEqual(hashlib.sha256(bytes.fromhex(caller['code_hex'])).hexdigest(),
            '266e774e43a455b5a263d59996a4afe7b371f50413593f135efba7d5ee1fe710')

if __name__=='__main__': unittest.main()
