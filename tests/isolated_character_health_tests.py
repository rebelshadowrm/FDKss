"""Exercise bounded controlled-health evidence without a game process."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))

from application_state import ObservationTransition
from controlled_character_health import BUILDS, TREES, Reader, body_pins, calculate
from isolated_character_health import audit, check_copy
from run_isolated_acceptance import check_live_options
from run_isolated_game_test import plan


def profile(game):
    return dict(id=game,executable=TREES[game]['executable'],sha256=BUILDS[game].sha256)


CONTRACT = dict(scene_path='scene/mp_s0001.json')


def fixture(game='ysx'):
    value = dict(stored_name='41444f4c',name_hash=221,scene_count=1,current_hp='00001d43',maximum_hp='00001d43')
    wire = '|'.join(str(part) for part in (*value.values(),CONTRACT['scene_path']))
    samples = [dict(update=at,before=dict(value),observed=dict(value),after=dict(value)) for at in (10,11,13)]
    return dict(originals=body_pins(profile(game)),samples=samples,
                watch=dict(started=14,active=[dict(update=14,count=0,value=''),dict(update=20,count=1,value=wire)],
                           cancellation=['true','false'],cancelled=21,
                           after_cancel=[dict(update=27,count=1,value=wire)]))


class CharacterHealthTests(unittest.TestCase):
    def test_exact_profile_copies_and_passed_watch(self):
        for game in BUILDS:
            with self.subTest(game=game):
                report = audit(fixture(game),profile(game),CONTRACT)
                self.assertEqual(report['matches'],3)
                self.assertEqual(report['owner_updates'],3)
                self.assertEqual(report['updates_after_cancel'],6)
                self.assertEqual(report['copy']['current_hp'],'00001d43')
        with self.assertRaisesRegex(ValueError,'fingerprints'):
            audit(fixture(),profile('ysxpn'),CONTRACT)
        with self.assertRaisesRegex(ValueError,'exact build'):
            audit(fixture(),dict(profile('ysx'),sha256='0'*64),CONTRACT)

    def test_drift_does_not_count_as_match(self):
        result = fixture()
        result['samples'].insert(0,dict(transition='Controlled-health source changed during copy'))
        result['samples'].append(dict(result['samples'][-1],after=dict(result['samples'][-1]['after'],
                                                                       current_hp='00001c43')))
        self.assertEqual(audit(result,profile('ysx'),CONTRACT)['matches'],3)
        result['samples'].pop(1)
        with self.assertRaisesRegex(ValueError,'Too few'):
            audit(result,profile('ysx'),CONTRACT)

    def test_mismatch_and_cancellation_are_refused(self):
        result = fixture()
        result['samples'][0]['observed']['maximum_hp'] = '00001c43'
        with self.assertRaisesRegex(ValueError,'differs from stable'):
            audit(result,profile('ysx'),CONTRACT)
        result = fixture()
        result['watch']['after_cancel'][0]['count'] = 2
        with self.assertRaisesRegex(ValueError,'callback differs'):
            audit(result,profile('ysx'),CONTRACT)
        result = fixture()
        result['watch']['after_cancel'][0]['update'] -= 1
        with self.assertRaisesRegex(ValueError,'update progress'):
            audit(result,profile('ysx'),CONTRACT)
        result['watch']['cancellation'][1] = 'true'
        with self.assertRaisesRegex(ValueError,'cancellation differs'):
            audit(result,profile('ysx'),CONTRACT)

    def test_float_width_signed_bonus_and_build_specific_caps(self):
        inputs = (100.,20.,10.,8.,6.,-4,2.)
        self.assertEqual(calculate(*inputs),160.)
        self.assertEqual(calculate(*inputs,caps=(15.,1000.)),150.)
        self.assertEqual(calculate(*inputs,caps=(15.,137.)),137.)
        self.assertEqual(calculate(*inputs[:-2],None,2.),168.)
        self.assertEqual(calculate(16777216.,1.,0.,0.,0.,None,1.),16777216.)
        value = fixture()['samples'][0]['before']
        self.assertEqual(check_copy(dict(value,current_hp='00000080'))['current_hp'],'00000080')
        with self.assertRaisesRegex(ValueError,'Invalid copied health scalar'):
            check_copy(dict(value,current_hp='0000807f'))

    def test_reader_distinguishes_changed_words_from_unchanged_refusal(self):
        class Memory:
            word = struct.pack('<I',157)

            def read(self,address,size):
                return self.word[:size]

        memory = Memory()
        reader = Reader(memory)
        self.assertEqual(reader.value(0x10000,'I'),157)
        reader.unchanged()
        memory.word = struct.pack('<I',156)
        with self.assertRaises(ObservationTransition):
            reader.unchanged()

    def test_requires_protected_native_stage_and_startup_audio(self):
        options = dict(external_only=False,actor_methods=False,audio_sessions=True,authored_script=False,
                       read_only_station=True,character_health=True,startup_audio=True)
        for game in BUILDS:
            check_live_options(plan(game,'unminimized'),**options)
        for changes,pattern in ((dict(startup_audio=False),'startup audio'),
                                (dict(external_only=True),'native profile'),
                                (dict(scene_history=True),'sole native check')):
            with self.subTest(changes=changes),self.assertRaisesRegex(ValueError,pattern):
                check_live_options(plan('ysx','unminimized'),**dict(options,**changes))
        with self.assertRaisesRegex(ValueError,'Nordics'):
            check_live_options(plan('sky2','unminimized'),**options)


if __name__=='__main__':
    unittest.main()
