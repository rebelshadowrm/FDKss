import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from table_effect_slots import inventory


def table(rows, width=176, name=b'ItemParam'):
    return b'#TBL'+struct.pack('<I',1)+name.ljust(64,b'\0')+struct.pack('<4I',0,88,width,len(rows))+b''.join(rows)


def item(identity, effects):
    raw=bytearray(176)
    struct.pack_into('<I',raw,0,identity)
    for slot,effect in enumerate(effects):
        struct.pack_into('<Ifff',raw,0x20+slot*16,*effect)
    return bytes(raw)


class EffectSlotTests(unittest.TestCase):
    def test_repeated_item_sections_preserve_directory_occurrence(self):
        record=item(1,[(120,5,0,0)])
        raw=b'#TBL'+struct.pack('<I',2)
        raw+=b'ItemParam'.ljust(64,b'\0')+struct.pack('<4I',0,168,176,1)
        raw+=b'ItemParam'.ljust(64,b'\0')+struct.pack('<4I',0,344,176,1)
        raw+=record*2
        report=inventory(raw,game='kyoto',effect_id=120)
        self.assertEqual([(r['directory_index'],r['name_occurrence'],r['record_index']) for r in report['rows']],
                         [(0,0,0),(1,1,0)])
        self.assertEqual(report['total_slots'],10)

    def test_all_slots_filtered_and_repeated_item_ids_keep_locations(self):
        raw=table([item(7,[(120,500,0,0),(120,-25,1,2),(0,0,0,0),(9,1.5,-2,3),(0xffffffff,3,4,5)]),
                   item(7,[(0,0,0,0)]*4+[(120,1400,0,0)])])
        all_rows=inventory(raw,game='kyoto')
        selected=inventory(raw,game='kyoto',effect_id=120)
        self.assertEqual((all_rows['records'],all_rows['total_slots'],all_rows['selected_slots']),(2,10,10))
        self.assertEqual([(r['record_index'],r['item_id'],r['slot']) for r in selected['rows']],
                         [(0,7,1),(0,7,2),(1,7,5)])
        self.assertEqual([r['effect']['value1'] for r in selected['rows']],[500,-25,1400])
        self.assertEqual(selected['raw_id_counts'],all_rows['raw_id_counts'])
        self.assertEqual(inventory(raw,game='kyoto',effect_id=0)['selected_slots'],5)
        self.assertEqual(inventory(raw,game='kyoto',effect_id=88)['rows'],[])
        self.assertFalse(selected['runtime_semantics_verified'])
        self.assertEqual(selected['schemas'][0]['schema']['explicit_game'],'Kyoto')

    def test_unknown_mismatched_and_malformed_inputs_refuse(self):
        raw=table([item(1,[(120,1,0,0)])])
        for game in ('ysx','sky2','daybreak1'):
            with self.assertRaisesRegex(ValueError,'kyoto profile'):inventory(raw,game=game)
        for effect_id in (-1,0x100000000,True):
            with self.assertRaises(ValueError):inventory(raw,game='kyoto',effect_id=effect_id)
        for invalid in (table([bytes(136)],136),table([bytes(176)],name=b'SkillParam'),raw[:-1]):
            with self.assertRaises(ValueError):inventory(invalid,game='kyoto')
        nonfinite=bytearray(raw)
        struct.pack_into('<f',nonfinite,88+0x24,float('nan'))
        with self.assertRaises(ValueError):inventory(nonfinite,game='kyoto')

    def test_cli_preserves_source_and_existing_output(self):
        tool=Path(__file__).resolve().parents[1]/'tools/table_effect_slots.py'
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            raw=table([item(1,[(120,500,0,0)])])
            source=root/'item.tbl';source.write_bytes(raw)
            output=root/'report.json'
            command=[sys.executable,str(tool),str(source),'--game','kyoto','--effect-id','120','--output',str(output)]
            subprocess.run(command,check=True,capture_output=True)
            saved=output.read_bytes()
            self.assertEqual(json.loads(saved)['selected_slots'],1)
            refused=subprocess.run(command,capture_output=True)
            self.assertNotEqual(refused.returncode,0)
            self.assertEqual(output.read_bytes(),saved)
            self.assertEqual(source.read_bytes(),raw)


if __name__=='__main__':unittest.main()
