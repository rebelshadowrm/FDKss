import hashlib,json
from pathlib import Path
import struct,sys,unittest
from publication_fixtures import private_evidence
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'tools'))
from application_timing import decode

class TimingTests(unittest.TestCase):
    def test_counter_zero_wrap_and_float_boundaries(self):
        for count in (0,1,0xffffffff):self.assertEqual(decode(count,0,0)['update_counter'],count)
        for delta in (.0001,.001,1/60,.5,60):
            narrowed=struct.unpack('<f',struct.pack('<f',delta))[0]
            fps=struct.unpack('<f',struct.pack('<f',1/narrowed))[0]
            self.assertGreaterEqual(decode(1,fps,narrowed)['reported_fps'],0)
        for count,fps,delta in ((True,60,.01),(-1,60,.01),(2**32,60,.01),(1,float('nan'),.01),(1,60,float('inf')),(1,-1,0),(1,10001,0),(1,60,61)):
            with self.assertRaises(ValueError):decode(count,fps,delta)

    @private_evidence
    def test_original_initialization_publisher_and_threshold(self):
        data=json.loads((root/'tests/fixtures/ysx_application_timing_originals.json').read_text())
        rows={row['entry']:row['function'] for row in data['fixtures']}
        self.assertTrue(all(row['walk']['complete_static_walk'] for row in rows.values()))
        self.assertEqual(hashlib.sha256(bytes.fromhex(rows[0x1c8280]['code_hex'])).hexdigest(),'d736d2f88b278d53745d3bb2903f00814637c4cc2c67b33a99dec9d2b919aa06')
        instructions={int(i['rva'],16):i['code_hex'] for row in rows.values() for i in row['instructions']}
        self.assertEqual(instructions[0x1c84e4],'48891d9daba400')
        self.assertEqual(instructions[0x1c84eb],'48c7059aaba40000000000')
        self.assertEqual(instructions[0x1ce110],'ff81d8300000')
        self.assertEqual(instructions[0x1ce116],'f30f11b1e4300000')
        self.assertEqual(instructions[0x1ce108],'f30f1181e0300000')
        self.assertEqual(instructions[0x6a8e80],'488b1d316f5600')
        self.assertEqual(instructions[0x6a8e93],'488bcb')
        self.assertEqual(instructions[0x6a8e9b],'ff5038')
        words={row['rva']:bytes.fromhex(row['code_hex']) for row in data['pointer_words']}
        self.assertEqual(struct.unpack('<I',words[0xa945ec][:4])[0],0x38d1b717)
        self.assertEqual(struct.unpack('<f',words[0xa94878][:4])[0],1.0)

if __name__=='__main__':unittest.main()
