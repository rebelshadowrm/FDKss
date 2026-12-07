import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))

from details_effect_summary import export_effect_summary, projected_encounter
from structured_gameplay_acceptance import audit_archived_details_replay


def effect(sequence, kind, target='raw-pointer-B', source=None, action=None, before=20, after=17, **fields):
    row = dict(sequence=sequence, kind=kind, sourceId=source, targetId=target, actionId=action,
               eventStage='resource-setter-entry', resource='HP', hpBefore=before, hpAfter=after,
               effectiveAmount=abs(after-before))
    row.update(fields)
    return row


def encounter():
    return {
        'schemaVersion': 2, 'id': 'window-A', 'isComplete': False, 'outcome': 'Unknown',
        'actors': [{'id':'raw-pointer-A', 'name':'A', 'team':'Party'},
                   {'id':'raw-pointer-B', 'name':'B', 'team':'Enemy'}],
        'events': [
            effect(1,'ActionObserved',source='raw-pointer-A',action='attack',eventStage='attack-effect-call'),
            effect(2,'Damage',source='raw-pointer-A',action='attack',resolvedAmount=12),
            effect(3,'Healing',before=17,after=19),
            effect(4,'Damage',source='raw-pointer-A',action='unlinked'),
            effect(5,'HpLoss',before=19,after=16),
            effect(6,'Damage',before=16,after=14,effectiveAmount=7),
            effect(7,'Damage',source='raw-pointer-A',target='absent-target',action='attack'),
            effect(8,'Unknown'),
        ],
    }


class DetailsEffectSummaryTests(unittest.TestCase):
    def test_audit_pins_projected_export_and_keeps_missing_coverage_visible(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'replay.json'

            def save(document):
                path.write_text(json.dumps(document), encoding='utf-8')
                return hashlib.sha256(path.read_bytes()).hexdigest()

            original = encounter()
            digest = save([original])
            audit = audit_archived_details_replay(path, digest)
            self.assertEqual(audit['status'], 'passed')
            self.assertFalse(audit['fresh_live_acceptance'])
            self.assertEqual(audit['totals']['linked_damage_amount'], 3)
            self.assertEqual(audit['totals']['linked_damage_effects'], 1)
            self.assertEqual(audit['totals']['partial_encounters'], 1)
            self.assertEqual(audit['encounters'][0]['unmeasured_events'], {'damage': 1})
            self.assertTrue(all(item['status'] == 'unavailable' for item in audit['coverage'].values()))
            original['outcome'] = 'Victory'
            original['events'][0]['moveId'] = 'known-ability'
            updated = save([original])
            with self.assertRaisesRegex(ValueError, 'replay digest differs'):
                audit_archived_details_replay(path, digest)
            audit = audit_archived_details_replay(path, updated)
            self.assertEqual(audit['coverage']['linked_ability_ids']['status'], 'passed')
            self.assertEqual(audit['coverage']['outcomes']['status'], 'passed')
            self.assertEqual(audit['coverage']['registered_actions']['status'], 'unavailable')
            with self.assertRaisesRegex(ValueError, 'Duplicate archived Details encounter'):
                audit_archived_details_replay(path, save([original, original]))
            self.assertEqual(audit_archived_details_replay(path, save([]))['status'], 'unavailable')

    def test_projected_amounts_and_encounter_local_attribution(self):
        report = projected_encounter(encounter())
        self.assertFalse(report['capture_complete'])
        self.assertEqual(report['totals'], dict(damage=9, healing=2, hp_loss=3))
        self.assertEqual(report['unattributed_source'], dict(damage=6, healing=2, hp_loss=3))
        self.assertEqual(report['unattributed_target'], dict(damage=3))
        self.assertEqual(report['unmeasured_events'], dict(damage=1))
        self.assertEqual(report['other_event_counts'], dict(ActionObserved=1, Unknown=1))
        self.assertEqual(report['actors'][0]['totals'], dict(damage_dealt=3))
        self.assertEqual(report['actors'][1]['totals'], dict(damage_taken=6, healing_received=2, unattributed_hp_loss=3))
        first, healing, *other = report['effects']
        self.assertEqual(first,dict(sequence=2,kind='damage',amount=3,resolved_amount=12,source_id=1,target_id=2,action_sequence=1))
        self.assertIsNone(healing['source_id'])
        self.assertTrue(all(row['source_id'] is None for row in other))
        self.assertNotIn('raw-pointer', json.dumps(report))

    def test_refuses_reordered_events_and_duplicate_anchor_or_actor(self):
        value = encounter()
        value['events'][0]['sequence'] = 2
        with self.assertRaisesRegex(ValueError, 'out of order'):
            projected_encounter(value)
        value = encounter()
        value['events'][-1] = dict(value['events'][0], sequence=8)
        with self.assertRaisesRegex(ValueError, 'Duplicate Details action anchor'):
            projected_encounter(value)
        value = encounter()
        value['actors'].append(value['actors'][0])
        with self.assertRaisesRegex(ValueError, 'duplicate Details combatant identity'):
            projected_encounter(value)

    def test_action_rollups_use_only_verified_links_in_anchor_order(self):
        value = encounter()
        def anchor(sequence, key):
            return effect(sequence,'ActionObserved',source='raw-pointer-A',action=key,eventStage='attack-effect-call')

        value['events'] = [
            anchor(1,'first'), anchor(2,'second'), anchor(3,'no-copy'),
            effect(4,'Damage',source='raw-pointer-A',action='second',resolvedAmount=30),
            effect(5,'Damage',source='raw-pointer-A',action='first',before=17,after=15),
            effect(6,'Damage',source='raw-pointer-A',action='second',before=15,after=15,resolvedAmount=30),
            effect(7,'Damage',source='raw-pointer-A',action='second',target='raw-pointer-A'),
            effect(8,'Damage',source='raw-pointer-A',action='late'),
            anchor(9,'late'),
            effect(10,'Healing',source='raw-pointer-A',action='first',before=15,after=17),
            effect(11,'Damage',source='raw-pointer-A',action='no-copy',effectiveAmount=1),
        ]
        report = projected_encounter(value,with_actions=True)
        self.assertEqual(report.pop('actions'),[
            dict(action_sequence=1,source_id=1,target_id=2,effect_sequences=[5],effective_damage=2),
            dict(action_sequence=2,source_id=1,target_id=2,effect_sequences=[4,6],effective_damage=3),
        ])
        self.assertEqual(report.pop('unlinked_action_observations'),2)
        self.assertEqual(report,projected_encounter(value))

    def test_reuses_pinned_replay_and_publishes_only_complete_reports(self):
        value = encounter()
        def replay(source, output, peer, trace_name):
            self.assertEqual(trace_name, 'original.jsonl')
            output.write_text(json.dumps([value]), encoding='utf-8')
            return dict(game='sky2',build_sha256='a'*64,session='battle',replayed_trace_sha256='b'*64,
                        projector_lf_sha256={'source.py':'c'*64},encounters=[dict(id='window-A',events=8)])
        with TemporaryDirectory() as directory, patch('details_battle_replay.export_battles', side_effect=replay):
            path=Path(directory)
            report=path/'effects.jsonl'
            export_effect_summary(path/'sealed.jsonl', report, path/'peer', 'original.jsonl')
            header, body = map(json.loads, report.read_bytes().splitlines())
            self.assertEqual(header['version'],1)
            self.assertEqual(header['evidence'], 'details-setter-entry-projection')
            self.assertEqual(body, projected_encounter(value))
            with_actions = path/'actions.jsonl'
            export_effect_summary(path/'sealed.jsonl', with_actions, path/'peer', 'original.jsonl', with_actions=True)
            action_header, action_body = map(json.loads, with_actions.read_bytes().splitlines())
            self.assertEqual(action_header,dict(header,version=2))
            self.assertEqual(action_body,projected_encounter(value,with_actions=True))
            with self.assertRaises(FileExistsError):
                export_effect_summary(path/'sealed.jsonl', report, path/'peer', 'original.jsonl')
            value['id'] = 'unexpected'
            with self.assertRaisesRegex(ValueError, 'identity or size'):
                export_effect_summary(path/'sealed.jsonl', path/'refused.jsonl', path/'peer', 'original.jsonl')
            self.assertFalse((path/'refused.jsonl').exists())


if __name__ == '__main__':
    unittest.main()
