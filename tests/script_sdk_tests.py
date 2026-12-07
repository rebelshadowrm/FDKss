import hashlib
import json
import struct
import sys
from pathlib import Path
import unittest
import zlib
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from script_sdk import inspect
from publication_fixtures import private_evidence


def program():
    name = b'TestFunction'
    header = struct.pack('<4sIIIII', b'#scp', 24, 1, 56, 1, 0)
    function = struct.pack('<IBBBBIIIIII', 68, 1, 2, 3, 0, 0, 64, 0, 0,
                           zlib.crc32(name) ^ 0xffffffff, 0xc0000045)
    return header + function + struct.pack('<III', 0xc0000052, 12, 0x80000002) + b'\0' + name + b'\0GlobalThing\0'


class ScriptTests(unittest.TestCase):
    @private_evidence
    def test_original_registration_lookup_distinguishes_same_path_owners(self):
        from pn_framework_shutdown_originals_tests import bounded_run
        from pn_meshbatch_release_originals_tests import emulator, store, value
        from unicorn.x86_const import UC_X86_REG_RBP, UC_X86_REG_RDI, UC_X86_REG_R14, UC_X86_REG_RSI
        for game,entry,start,hit,miss,pin in (
            ('sky1',0x3de8b0,0x3de918,0x3dea40,0x3de98c,'bcfce4906ce9bab96ba62950bf5b552f8fd62c783b98bee68f1c3ed609a3da99'),
            ('sky2',0x4cb910,0x4cb978,0x4cbaa0,0x4cb9ec,'a273a9a96cc04d19a0b1f86658e7b3a1d7e43a2434ce8b8ccb1bba828e136b68')):
            path = Path(__file__).parent/'fixtures'/(game+'_script_registration_originals.json')
            frozen = json.loads(path.read_bytes())
            fn, = [f['function'] for f in frozen['fixtures'] if f['entry']==entry]
            self.assertEqual(hashlib.sha256(bytes.fromhex(fn['code_hex'])).hexdigest(),pin)
            base = frozen['preferred_image_base']
            uc = emulator(frozen,{entry:fn},[entry])
            manager = 0x310000000
            uc.mem_map(manager,0x2000)
            registry,requested = manager+0x100,manager+0x900
            store(uc,manager+8,registry)
            store(uc,manager+0x10,3)
            for i,(owner,name) in enumerate(((4,b'same'),(6,b'other'),(8,b'same'))):
                row=registry+i*0x48
                desc=manager+0xa00+i*0x100
                store(uc,row,owner,4)
                store(uc,row+0x10,desc)
                uc.mem_write(desc+12,name+b'\x00')
            for owner,name,index in ((4,b'same',0),(8,b'same',2),(6,b'same',None),(8,b'other',None)):
                uc.mem_write(requested,name+b'\x00')
                uc.reg_write(UC_X86_REG_RBP,manager)
                uc.reg_write(UC_X86_REG_RDI,requested)
                uc.reg_write(UC_X86_REG_R14,owner)
                uc.reg_write(UC_X86_REG_RSI,0)
                for i in range(3):
                    store(uc,registry+i*0x48+0x40,7,4)
                bounded_run(uc,base+start,base+(miss if index is None else hit))
                self.assertEqual([value(uc,registry+i*0x48+0x40,4) for i in range(3)],
                                 [7+int(i==index) for i in range(3)])
                if index is not None:
                    self.assertEqual(uc.reg_read(UC_X86_REG_RDI),manager+0xa00+index*0x100)

    def test_metadata(self):
        result = inspect(program())
        self.assertEqual(result['function_count'], 1)
        self.assertEqual(result['raw_variable_metadata'], [0xc0000052, 12])
        self.assertEqual(result['variable_records'], [dict(index=0, name='GlobalThing', raw_name=0xc0000052, raw_value=12)])
        record = result['functions'][0]
        self.assertEqual(record['name'], 'TestFunction')
        self.assertEqual(record['raw_input_metadata'], [0x80000002])
        self.assertEqual((record['input_count'], record['default_count'], record['flags0'], record['flags1']), (1, 0, 2, 3))

    def test_reject_corruption(self):
        for offset, value in ((0, 0), (8, 0xff), (24, 0xff), (52, 0), (48, 0)):
            data = bytearray(program())
            data[offset] = value
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                inspect(data)
        with self.assertRaises(ValueError):
            inspect(program()[:-1])

    def test_variable_records_are_bounded_pairs(self):
        for offset, value in [(56, 0xffffffff), (56, 0x40000000), (12, len(program()) - 4), (16, 0xffffffff)]:
            data = bytearray(program())
            struct.pack_into('<I', data, offset, value)
            with self.subTest(offset=offset, value=value), self.assertRaises(ValueError):
                inspect(data)
        data = bytearray(program())
        struct.pack_into('<I', data, 16, 0)
        struct.pack_into('<I', data, 20, 1)
        self.assertEqual(inspect(data)['variable_records'][0]['name'], 'GlobalThing')


if __name__ == '__main__':
    unittest.main()
