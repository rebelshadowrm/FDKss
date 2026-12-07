import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from sky2_encounter_evidence import SKY2, report


def sample(active, count, roster=0, thread=1):
    return dict(activity=dict(active=active, roster_count=roster), owner=dict(count=count, thread=thread))


class EncounterEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.map = dict(format='fdkss.table_inspection', game='sky2', headers=[dict(
            name='MonsterSettingParam', status='decoded', schema=dict(variant='FALCOM_PC_SORA2'),
            records=[dict(fields=dict(string1='mon5041', battle='BT_AREA_2050_01'))])])
        self.approach = dict(format='fdkss.private-sky2-encount-approach', identity=dict(sha256=SKY2, pid=1),
            target_monster=dict(table_index=0, template='mon5041', area='BT_AREA_2050_01'),
            initial_field=dict(map_id='mp2000'))
        self.trial = dict(format='fdkss.private-sky2-encount-input', identity=dict(sha256=SKY2, pid=2),
            field=dict(map_id='mp2000'), gameplay_request_sent=True, gameplay_edge_observed=True,
            encounter_verified=False, baseline=sample(False, 10), terminal_samples=[sample(False, 20)])

    def write(self, name, data):
        path = self.root / name
        path.write_text(json.dumps(data), encoding='utf-8')
        return path

    def run_report(self, **kwargs):
        return report(self.write('map.json', self.map), self.write('approach.json', self.approach),
                      self.write('trial.json', self.trial), root=self.root, **kwargs)

    def test_missing_visuals_input_edge_and_negative_battle_stay_separate(self):
        attachment = self.write('result.json', dict(artifacts=dict(resources='hash')))
        manifest = self.write('manifest.json', dict(artifacts=[dict(path=attachment.name)]))
        result = self.run_report(manifests=[manifest])
        self.assertEqual(result['visual']['subject'], 'not_captured')
        self.assertEqual(result['manifest_audit'][0]['image_references'], [])
        self.assertEqual(result['expected_from_map']['actor_template'], 'mon5041')
        self.assertEqual(result['expected_from_map']['disposition'], 'unknown')
        self.assertTrue(result['delivered_input']['edge_observed'])
        self.assertFalse(result['delivered_input']['means_combat'])
        self.assertEqual(result['battle_transition']['status'], 'not_observed_in_saved_samples')

    def test_operator_indoor_friendly_and_optional_screenshot_are_claims(self):
        image = self.root / 'game.png'
        image.write_bytes(b'generated image attachment fixture')
        observation = self.write('observation.json', dict(setting='indoors', subject='friendly_visible',
            notes='Operator description of the game-only frame; target identity uncertain', screenshot=image.name))
        result = self.run_report(observation=observation)
        self.assertEqual(result['visual']['setting'], 'indoors')
        self.assertEqual(result['visual']['subject'], 'friendly_visible')
        self.assertFalse(result['visual']['verified_by_reporter'])
        self.assertIn('sha256', result['visual']['screenshot'])
        self.assertEqual(result['expected_from_map']['disposition'], 'unknown')
        image.unlink()
        with self.assertRaises(OSError): self.run_report(observation=observation)

    def test_hostile_visible_does_not_require_or_imply_battle(self):
        observation = self.write('observation.json', dict(setting='outdoors', subject='hostile_visible',
            notes='Operator saw a hostile-looking creature; no turn battle UI appeared'))
        result = self.run_report(observation=observation)
        self.assertEqual(result['visual']['subject'], 'hostile_visible')
        self.assertEqual(result['battle_transition']['status'], 'not_observed_in_saved_samples')
        self.assertIsNone(result['visual']['screenshot'])

    def test_positive_transition_does_not_depend_on_input_or_prove_visuals(self):
        self.trial.update(gameplay_request_sent=False, gameplay_edge_observed=False, encounter_verified=True,
                          terminal_samples=[sample(True, 20, 3)])
        result = self.run_report()
        self.assertEqual(result['battle_transition']['status'], 'inactive_to_active_with_roster_observed')
        self.assertEqual(result['battle_transition']['caused_by_input'], 'unknown')
        self.assertEqual(result['visual']['subject'], 'not_captured')

    def test_request_and_verified_claim_cannot_replace_observed_edge_or_transition(self):
        self.trial.update(gameplay_request_sent=True, gameplay_edge_observed=False, encounter_verified=True)
        result = self.run_report()
        self.assertFalse(result['delivered_input']['edge_observed'])
        self.assertTrue(result['saved_encounter_verified_claim'])
        self.assertEqual(result['battle_transition']['status'], 'not_observed_in_saved_samples')

    def test_initial_active_empty_roster_gaps_and_regressed_updates_are_not_entry(self):
        for baseline, terminal in ((sample(True, 10, 3), [sample(True, 20, 3)]),
                                  (sample(False, 10), [sample(True, 20, 0)]),
                                  (sample(False, 10), [{}, sample(True, 20, 3)]),
                                  (sample(False, 10), [sample(True, 9, 3)]),
                                  (sample(False, 10), [sample(True, 20, 3, thread=2)])):
            with self.subTest(terminal=terminal):
                self.trial.update(baseline=baseline, terminal_samples=terminal)
                self.assertEqual(self.run_report()['battle_transition']['status'], 'not_observed_in_saved_samples')
        self.trial.update(baseline={}, terminal_samples=[])
        self.assertEqual(self.run_report()['battle_transition']['status'], 'unknown')

    def test_listed_json_image_reference_is_found_but_not_interpreted(self):
        attachment = self.write('result.json', dict(attachments=[dict(path='missing.png')]))
        manifest = self.write('manifest.json', dict(artifacts=[dict(path=attachment.name)]))
        result = self.run_report(manifests=[manifest])
        self.assertEqual(result['visual']['subject'], 'inconclusive')
        self.assertFalse(result['manifest_audit'][0]['image_references'][0]['exists'])
        self.assertFalse(result['manifest_audit'][0]['image_references'][0]['game_only_content_verified'])

    def test_inconclusive_manual_notes_and_invalid_build_or_hash(self):
        observation = self.write('observation.json', dict(setting='inconclusive', subject='inconclusive', notes='Occluded'))
        self.assertEqual(self.run_report(observation=observation)['visual']['subject'], 'inconclusive')
        attachment = self.write('result.json', {})
        manifest = self.write('manifest.json', dict(artifacts=[dict(path=attachment.name, sha256='wrong')]))
        with self.assertRaisesRegex(ValueError, 'hash mismatch'): self.run_report(manifests=[manifest])
        self.trial['identity']['sha256'] = 'other'
        with self.assertRaisesRegex(ValueError, 'pinned Sky2 build'): self.run_report()

    def test_listed_jsonl_and_unreadable_json_do_not_hide_visual_gaps(self):
        attachment = self.root / 'timeline.json'
        attachment.write_text('{}\n{"screenshot":"frame.png"}\n', encoding='utf-8')
        manifest = self.write('manifest.json', dict(artifacts=[dict(path=attachment.name)]))
        result = self.run_report(manifests=[manifest])
        self.assertEqual(result['manifest_audit'][0]['image_references'][0]['path'], 'frame.png')
        attachment.write_text('{broken', encoding='utf-8')
        result = self.run_report(manifests=[manifest])
        self.assertEqual(result['visual']['subject'], 'inconclusive')
        self.assertIn('inspection_error', result['manifest_audit'][0]['attachments'][0])

    def test_cli_create_only_and_source_retention(self):
        self.run_report()
        paths = [self.root / name for name in ('map.json', 'approach.json', 'trial.json')]
        before = [p.read_bytes() for p in paths]
        output = self.root / 'output.json'
        command = [sys.executable, str(Path(__file__).resolve().parents[1] / 'tools/sky2_encounter_evidence.py'),
            '--monster-map', str(paths[0]), '--approach', str(paths[1]), '--input-trial', str(paths[2]), '--output', str(output)]
        subprocess.run(command, check=True, capture_output=True)
        saved = output.read_bytes()
        self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
        self.assertEqual(output.read_bytes(), saved)
        self.assertEqual([p.read_bytes() for p in paths], before)


if __name__ == '__main__': unittest.main()
