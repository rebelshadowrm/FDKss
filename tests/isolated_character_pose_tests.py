"""Offline selected-character comparison and receipt boundaries."""
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import isolated_character_pose as pose
from run_game_tests import select_profile
from run_isolated_acceptance import check_live_options
from run_isolated_game_test import plan


class PoseTests(unittest.TestCase):
    def test_absent_name_hash_and_bit_exact_three_sample_audit(self):
        for game in pose.PINS:
            profile=select_profile(game,'core-lifecycle')
            copy=dict(name='ff',name_hash=None if game=='horizon' else 0,scene_count=1,
                      pose=struct.pack('<7I',0x80000000,1,0,0,0,0,0x3f800000).hex())
            rows=[dict(before=copy,observed=copy,after=copy,update=i) for i in range(3)]
            proof=dict(originals={hex(at):sha for at,_,sha in pose.pins(profile)['bodies']},samples=rows)
            rows.insert(1,dict(transition='Scene changed'))
            self.assertEqual(pose.audit(proof,profile)['matches'],3)
            rows[0]['observed']=dict(copy,pose='0'*56)
            with self.assertRaisesRegex(ValueError,'stable independent'):
                pose.audit(proof,profile)
            rows.pop(0)
            with self.assertRaisesRegex(ValueError,'Insufficient'):
                pose.audit(proof,profile)
            with self.assertRaises(ValueError):
                pose.check_copy(dict(copy,name_hash=True),profile)
            with self.assertRaises(ValueError):
                pose.pins(dict(profile,sha256='0'*64))

    def test_independent_selector_reads_the_correct_actor_in_all_profiles(self):
        for game in pose.PINS:
            with self.subTest(game=game):
                profile=select_profile(game,'core-lifecycle')
                tree=pose.TREES[game]
                base=0x140000000
                actor,scene,controller=0x25000,0x35000,0x45000
                memory={}
                def word(address,value):
                    memory[address]=struct.pack('<Q',value)
                class Process:
                    def read(self,address,size):
                        self_data=memory[address]
                        assert len(self_data)==size
                        return self_data
                    def class_name(self,address):
                        return classes[address]
                process=Process()
                process.base=base
                classes={}
                kind='.?AVActor@chara@ed9@@' if game=='horizon' else pose.PLAYER
                app=base+tree.get('storage',0x2000000)
                word(base+tree['root'],app)
                word(app,base+tree['application_table'])
                word(app+tree['scene_link'],scene)
                word(scene,base+tree['root_scene_table'])
                if game=='horizon':
                    classes.update({app:tree['root_class'],controller:'.?AVPlayer@fieldmap@ed9@@'})
                    word(app+8,app)
                    word(app+0x610,controller)
                    word(controller,base+0xb3ded0)
                    word(controller+0x88,actor)
                    word(actor,base+0xb336a0)
                else:
                    own=pose.NORDICS[game]
                    word(base+own.game_root,controller)
                    word(app+0x488,controller)
                    word(controller+own.selected,actor)
                    word(actor,base+own.player_table)
                    memory[actor+own.control_flag]=b'\1'
                meta,space=pose.profiles(profile)
                slot=meta['strings'][0]
                memory[actor+slot['offset']]=b'A'+bytes(31)+struct.pack('<I',1)+(struct.pack('<I',17) if slot['has_hash'] else b'')
                memory[actor+space['translation']]=struct.pack('<3I',0x80000000,1,0)
                memory[actor+space['rotation']]=bytes(16)
                field=dict(state_id=4,scene_name='fixture')
                def inventory(process,profile,actor_copy):
                    actor_copy(actor,kind,process.read,pose.require)
                    return dict(scene_count=1)
                with patch.object(pose,'field_from',return_value=field),patch.object(pose,'inventory_from',side_effect=inventory):
                    value=pose.independent(process,profile,field)
                    self.assertEqual(value['name_hash'],17 if slot['has_hash'] else None)
                    self.assertEqual(value['pose'],(memory[actor+space['translation']]+bytes(16)).hex())
                    word(actor,base+16)
                    with self.assertRaisesRegex(ValueError,'vtable'):
                        pose.independent(process,profile,field)

    def test_native_profile_and_audio_required_before_launch(self):
        options=dict(external_only=False,actor_methods=False,audio_sessions=True,authored_script=False,
                     read_only_station=True,character_pose=True,startup_audio=True)
        for game in pose.PINS:
            check_live_options(plan(game,'unminimized'),**options)
            for change in (dict(external_only=True),dict(startup_audio=False),dict(scene_history=True)):
                with self.assertRaises(ValueError):
                    check_live_options(plan(game,'unminimized'),**dict(options,**change))
        with self.assertRaises(ValueError):
            check_live_options(plan('daybreak2','unminimized'),**options)


if __name__=='__main__':
    unittest.main()
