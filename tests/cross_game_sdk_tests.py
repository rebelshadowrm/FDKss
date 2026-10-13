import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import dump_sdk


class MetadataTests(unittest.TestCase):
    def test_eight_exact_builds_and_unknown_refusal(self):
        profiles=json.loads(Path(dump_sdk.__file__).with_name('game_test_profiles.json').read_text())['profiles']
        for p in profiles:self.assertEqual(dump_sdk.metadata_profile(p['sha256'])['id'],p['id'])
        with self.assertRaises(ValueError):dump_sdk.metadata_profile('0'*64)

    def test_raw_metadata_cannot_be_promoted_to_native_declarations(self):
        profile=dump_sdk.metadata_profile('d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b')
        classes=[dict(name='SyntheticClass',vtables=[dict(methods=[dict(slot=0,signature='unknown')])])]
        with patch.object(dump_sdk,'recover',return_value=classes):
            r=dump_sdk.metadata_only_report(SimpleNamespace(OPTIONAL_HEADER=SimpleNamespace(ImageBase=0x140000000)),profile['sha256'],profile)
        self.assertEqual(r['classes'],classes);self.assertFalse(r['runtime_support_inferred'])
        for field in ('verified_properties','verified_methods','verified_native_scalar_calls','verified_native_resource_setters','verified_native_status_getters'):
            self.assertEqual(r[field],[])

    def test_output_alias_never_overwrites_original(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);exe=root/'original.exe';exe.write_bytes(b'synthetic original')
            (root/'metadata.json').hardlink_to(exe)
            for mode in (True,False):
                with self.assertRaises(ValueError):dump_sdk.protect_sdk_output(exe,root,'sky1',mode)
            self.assertEqual(exe.read_bytes(),b'synthetic original')


if __name__=='__main__':unittest.main()
