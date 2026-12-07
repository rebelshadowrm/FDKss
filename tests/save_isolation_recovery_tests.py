"""Exercise crash recovery from real directory renames with synthetic game data."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from game_test_saves import SaveIsolation, write_journal
from run_game_tests import select_profile
from run_sky2_integration import inventory
from isolated_yaml_preferences import SETTINGS, prepare_copy, quiet_settings, quiet_template
from save_isolation_recovery import AREAS, OWNER_FORMAT, RECOVERY_RECEIPT, record_recovery, report_recovery, restore, restore_pair


NORDICS_SETTINGS = b'''General:
  keep_cursor_in_window: true
Display:
  window_mode: Borderless # preserve this note
  display_mode:
    width: 1920
    height: 1080
  fps_limit: 120
  hdr: true
Audio:
  bgm_volume: 10
  se_volume: 9
  voice_volume: 8
  movie_volume: 7
  mute_while_inactive: false
'''.replace(b'\n',b'\r\n')
OBSERVED_UTC = '2026-11-21T00:00:00+00:00'


class SaveIsolationRecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        work = Path(directory).resolve()
        self.root = work/'Game'
        self.root.mkdir()
        (self.root/'original-save').write_bytes(b'original bytes')
        self.before = inventory(self.root)
        self.output = work/'test-evidence'
        self.storage = self.output/'storage'
        self.storage.mkdir(parents=True)
        fixture = self.output/'fixture'
        fixture.mkdir()
        (fixture/'copy-save').write_bytes(b'copied input')
        self.game = select_profile('sky2', 'core-lifecycle')
        self.owner = dict(pid=100, creation_filetime=132000000000000000)
        write_journal(self.output/'runner-owner.json',
                      dict(format=OWNER_FORMAT, version=1, game=self.game['id'],
                           executable_sha256=self.game['sha256'], controller=self.owner))
        self.isolation = SaveIsolation(self.root, self.storage, fixture)

    def recover(self, active=False, running=False):
        def owner_is_active(identity):
            self.assertEqual(identity, self.owner)
            return active
        return restore(self.output, self.root, self.game, owner_is_active=owner_is_active,
                       game_is_running=lambda: running)

    def test_lagging_journal_restores_active_copied_directory_and_preserves_generated_data(self):
        self.isolation.activate()
        (self.root/'created-by-test').write_bytes(b'generated')
        row = json.loads(self.isolation.journal.read_bytes())
        row['state'] = 'prepared-copy'
        write_journal(self.isolation.journal, row)
        result = self.recover()
        self.assertTrue(result['originals_restored'])
        self.assertEqual(inventory(self.root), self.before)
        self.assertEqual((self.storage/'generated-saves/created-by-test').read_bytes(), b'generated')
        self.assertFalse(self.isolation.original.exists())
        self.assertTrue(self.recover()['originals_restored'])

    def test_single_recovery_report_accepts_old_receipt_without_reopening_originals(self):
        self.isolation.activate()
        recovered = self.recover()
        self.root.rename(self.root.with_name('restored-but-moved'))
        path = self.storage/RECOVERY_RECEIPT
        write_journal(path,dict(recovered,observed_utc=OBSERVED_UTC))
        replay = report_recovery(path)
        self.assertEqual(replay['status'],'recovered')
        self.assertFalse(replay['final_journal_links_recorded'])
        self.assertEqual(replay['areas']['saves']['original_data_sha256'],recovered['original_data_sha256'])

    def test_restores_original_between_activation_renames(self):
        rename = Path.rename

        def fail_copy(source, dest):
            if source == self.isolation.copy:
                raise OSError('Simulated interruption')
            return rename(source, dest)

        with patch.object(Path, 'rename', fail_copy), self.assertRaisesRegex(OSError, 'Simulated'):
            self.isolation.activate()
        self.assertFalse(self.root.exists())
        self.assertTrue(self.recover()['originals_restored'])
        self.assertEqual(inventory(self.root), self.before)
        self.assertTrue((self.storage/'unused-copy/copy-save').is_file())

    def test_restores_original_between_cleanup_renames(self):
        self.isolation.activate()
        self.root.rename(self.isolation.generated)
        self.assertTrue(self.recover()['originals_restored'])
        self.assertEqual(inventory(self.root), self.before)
        self.assertTrue((self.storage/'generated-saves/copy-save').is_file())

    def test_active_runner_and_active_game_refuse_before_any_restore(self):
        self.isolation.activate()
        for active, running in ((True, False), (False, True)):
            with self.subTest(active=active, running=running):
                with self.assertRaisesRegex(ValueError, 'still running'):
                    self.recover(active, running)
                self.assertTrue(self.isolation.original.is_dir())
                self.assertTrue((self.root/'copy-save').is_file())
                self.assertFalse(self.isolation.generated.exists())

    def test_foreign_replacement_and_out_of_scope_journal_refuse(self):
        self.isolation.activate()
        displaced = self.root.with_name('displaced')
        self.root.rename(displaced)
        self.root.mkdir()
        (self.root/'unrelated-save').write_bytes(b'preserve unrelated bytes')
        with self.assertRaisesRegex(ValueError, 'unrelated directory'):
            self.recover()
        self.assertEqual((self.root/'unrelated-save').read_bytes(), b'preserve unrelated bytes')
        self.assertEqual(inventory(self.isolation.original), self.before)
        value = json.loads(self.isolation.journal.read_bytes())
        value['generated'] = str(displaced)
        write_journal(self.isolation.journal, value)
        with self.assertRaisesRegex(ValueError, 'sibling paths differ'):
            self.recover()

    def paired_storage(self, game):
        self.game = select_profile(game,'core-lifecycle')
        path = self.root.parent/'Prefs'
        path.mkdir()
        (path/SETTINGS).write_bytes(NORDICS_SETTINGS)
        (path/'untouched').write_bytes(b'other preference data')
        preference_storage = self.output/'preferences-storage'
        preference_fixture = self.output/'preferences-fixture'
        preference_storage.mkdir()
        result = prepare_copy(path,preference_fixture)
        self.assertNotEqual(result['settings_sha256_before'],result['copied_settings_sha256'])
        self.assertEqual((preference_fixture/'untouched').read_bytes(),b'other preference data')
        self.assertEqual((path/SETTINGS).read_bytes(),NORDICS_SETTINGS)
        write_journal(self.output/'runner-owner.json',dict(format=OWNER_FORMAT,version=2,game=self.game['id'],
                      executable_sha256=self.game['sha256'],controller=self.owner,protected_areas=list(AREAS)))
        preferences = SaveIsolation(path,preference_storage,preference_fixture)
        for isolation in (self.isolation, preferences):
            isolation.record('preparing')
        return preferences

    def check_pair(self, preferences, *, active=False):
        return restore_pair(self.output,dict(saves=self.root,preferences=preferences.root),self.game,
                            owner_is_active=lambda identity: active, game_is_running=lambda: False)

    def test_quiet_preset_changes_only_selected_image_and_audio_settings(self):
        staged = quiet_settings(NORDICS_SETTINGS)
        self.assertEqual(staged.count(b'\r\n'),NORDICS_SETTINGS.count(b'\r\n'))
        self.assertEqual(quiet_settings(staged),staged)
        environmental = NORDICS_SETTINGS.replace(b'  voice_volume:',b'  env_volume: 7 # ambient\r\n  voice_volume:')
        self.assertIn(b'  env_volume: 0 # ambient\r\n',quiet_settings(environmental,environment_volume=True))
        self.assertIn(b'Audio:\r\n  env_volume: 0\r\n',quiet_settings(NORDICS_SETTINGS,environment_volume=True))
        self.assertEqual(quiet_template(environment_volume=True),quiet_settings(quiet_template(),environment_volume=True))
        for line in (b'  window_mode: Windowed # preserve this note',b'    width: 1920',b'    height: 1080',
                     b'  fps_limit: 30',b'  hdr: false',b'  keep_cursor_in_window: false',b'  bgm_volume: 0',
                     b'  se_volume: 0',b'  voice_volume: 0',b'  movie_volume: 0',b'  mute_while_inactive: true'):
            self.assertIn(line+b'\r\n',staged)
        for bad in (NORDICS_SETTINGS.replace(b'  fps_limit: 120\r\n',b''),
                    NORDICS_SETTINGS+b'Display: {}\r\n',
                    NORDICS_SETTINGS.replace(b'  hdr: true\r\n',b'  hdr: true\r\n  "hdr": true\r\n'),
                    NORDICS_SETTINGS.replace(b'  movie_volume: 7',b'  movie_volume: 7\r\n  movie_volume: 8')):
            with self.subTest(bad=bad[-60:]), self.assertRaises(ValueError):
                quiet_settings(bad)
        coop = NORDICS_SETTINGS+b'Coop:\r\n  coop_enable: true\r\n'
        self.assertTrue(quiet_settings(coop,coop_off=True).endswith(b'Coop:\r\n  coop_enable: false\r\n'))
        with self.assertRaisesRegex(ValueError,'every selected scalar'):
            quiet_settings(NORDICS_SETTINGS,coop_off=True)

    def test_missing_preferences_generate_only_in_the_copy(self):
        destination = self.output/'seeded-preferences'
        with self.assertRaises(FileNotFoundError):
            prepare_copy(self.root,destination)
        prepared = prepare_copy(self.root,destination,allow_missing=True)
        self.assertIsNone(prepared['settings_sha256_before'])
        self.assertEqual((destination/SETTINGS).read_bytes(),quiet_template())
        self.assertEqual(quiet_settings(quiet_template()),quiet_template())
        self.assertEqual(inventory(self.root),self.before)
        self.assertFalse((self.root/SETTINGS).exists())

    def test_paired_recovery_restores_copy_and_interrupted_preference_rename(self):
        preferences = self.paired_storage('daybreak2')
        self.isolation.activate()
        rename = Path.rename

        def interrupted(source,destination):
            if source==preferences.copy:
                raise OSError('interrupted preference activation')
            return rename(source,destination)

        with patch.object(Path,'rename',interrupted), self.assertRaisesRegex(OSError,'interrupted preference'):
            preferences.activate()
        self.assertEqual(self.check_pair(preferences,active=True)['status'],'failed')
        self.assertFalse(preferences.root.exists())
        recovered = self.check_pair(preferences)
        self.assertTrue(recovered['originals_restored'])
        self.assertEqual(inventory(self.root),self.before)
        self.assertEqual(inventory(preferences.root),preferences.before)
        self.assertTrue((preferences.output/'unused-copy'/SETTINGS).is_file())
        self.assertEqual(self.check_pair(preferences)['status'],'recovered')
        record_recovery(self.output,self.game,recovered,OBSERVED_UTC)
        moved = self.output.with_name('relocated-evidence')
        shutil.copytree(self.output,moved)
        path = moved/'storage'/RECOVERY_RECEIPT
        replay = report_recovery(path)
        self.assertTrue(replay['final_journal_links_recorded'])
        self.assertEqual({area:result['status'] for area,result in replay['areas'].items()},
                         {'saves':'recovered','preferences':'recovered'})
        changed = moved/'preferences-storage/save-isolation.json'
        journal = json.loads(changed.read_bytes())
        journal['fixture_inventory']['synthetic'] = 'c'*64
        write_journal(changed,journal)
        with self.assertRaisesRegex(ValueError,'Linked completed recovery journal differs'):
            report_recovery(path)

    def test_paired_recovery_preserves_unrelated_preferences_and_restores_saves(self):
        preferences = self.paired_storage('ysxpn')
        self.isolation.activate()
        preferences.activate()
        preferences.root.rename(preferences.root.with_name('displaced-generated'))
        preferences.root.mkdir()
        (preferences.root/'foreign').write_bytes(b'unrelated')
        result = self.check_pair(preferences)
        self.assertEqual(result['status'],'failed')
        self.assertTrue(result['areas']['saves']['originals_restored'])
        self.assertIn('unrelated directory',result['areas']['preferences']['error']['message'])
        self.assertEqual(inventory(preferences.original),preferences.before)
        self.assertEqual((preferences.root/'foreign').read_bytes(),b'unrelated')
        receipt = record_recovery(self.output,self.game,result,OBSERVED_UTC)
        self.assertEqual(list(receipt['completed_journals']),['saves'])
        replay = report_recovery(self.storage/RECOVERY_RECEIPT)
        self.assertEqual(replay['status'],'failed')
        self.assertEqual(replay['areas']['saves']['status'],'recovered')
        self.assertEqual(replay['areas']['preferences'],result['areas']['preferences'])
        path = self.output/'runner-owner.json'
        owner = json.loads(path.read_bytes())
        owner['controller']['creation_filetime'] += 1
        write_journal(path,owner)
        with self.assertRaisesRegex(ValueError,'Linked recovery owner'):
            report_recovery(self.storage/RECOVERY_RECEIPT)


if __name__ == '__main__':
    unittest.main()
