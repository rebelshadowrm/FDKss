from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
from itertools import product
import json
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
from structured_gameplay_acceptance import evaluate, evaluate_combat_log, evaluate_trace_journal, header, read_document, read_trace_journal, seal_gameplay_journal
from combat_observation_log import export_journal_replay


def inputs(game="sky2"):
    root = Path(__file__).with_name("fixtures")
    if game in ("sky2", "horizon", "horizon-effects", "action-history", "action-outcomes", "action-triggers", "hp-continuity", "status", "combatants", "combat-phases", "combat-streams", "absorption"):
        return tuple(read_document(root / f"structured-gameplay-{game}-{role}.json")[0]
                     for role in ("expect", "trace"))
    return tuple(read_document(root / f"structured-gameplay-additional-{role}.json")[0][game]
                 for role in ("expectations", "traces"))

def pinned_games():
    document, _ = read_document(TOOLS / "game_test_profiles.json")
    return {profile["id"]: profile["sha256"] for profile in document["profiles"]}

def journal_payload(trace, events, *, separator=b"\n"):
    header = {key: value for key, value in trace.items() if key != "events"}
    header["format"] = "fdkss.structured-gameplay.trace-journal"
    return b"".join(json.dumps(row).encode("utf-8") + separator for row in (header, *events))

def journal_trailer(payload, count, *, separator=b"\n"):
    record = {"kind": "journal_end", "records": count, "payload_sha256": hashlib.sha256(payload).hexdigest()}
    return json.dumps(record).encode("utf-8") + separator

def shared_journal_inputs(game="horizon"):
    first, trace = inputs("horizon-effects")
    build = pinned_games()[game]
    first.update(game=game, build_sha256=build)
    trace.update(game=game, build_sha256=build)
    second = dict(first, outcome="escape", action_effects=[
        {"target": "training-target", "effect_kind": "damage", "count": 1, "amount": 9}])
    followup = deepcopy([*trace["events"][1:5], trace["events"][-1]])
    for seq, row in enumerate(followup, len(trace["events"])):
        row["seq"] = seq
        if "encounter" in row:
            row["encounter"] = "followup-encounter"
            at = datetime.fromisoformat(row["observed_at"]) + timedelta(minutes=1)
            row["observed_at"] = at.isoformat()
    followup[-2]["hp_after"] = 31
    followup[-1]["outcome"] = "escape"
    trace["events"].extend(followup)
    return first, second, trace

def supported_trace(expect, trace, build, mode="active_gameplay"):
    expect, trace = deepcopy(expect), deepcopy(trace)
    expect["build_sha256"] = trace["build_sha256"] = build
    trace["mode"] = mode
    process = {"pid": 411, "creation_filetime": 134407152010000000}
    event = {"kind": "game_launched", "seq": 0, "session": trace["session"],
             "process": process.copy(), "observed_at": "2026-12-02T20:00:02Z"}
    if mode == "supported_launch":
        trace["events"] = []
    for seq, row in enumerate(trace["events"], 1):
        row["seq"] = seq
    trace["events"].insert(0, event)
    receipt = {key: trace[key] for key in ("game", "build_sha256", "scenario", "producer", "session")}
    receipt.update(format="fdkss.structured-gameplay.launch-receipt", version=1,
                   process=process, launch_requested_at="2026-12-02T20:00:00Z",
                   observed_at="2026-12-02T14:00:02-06:00")
    return expect, trace, receipt

def compact_export(game, build):
    if game in {"ysx", "ysxpn"}:
        basis = "controlled_party_member"
        sources = {"resources": basis}
        rows = [dict(kind="resources", basis=basis, order=1, sequence=1,
                     state="present", subject="selected_character", party_id=1, scope=1,
                     values={"hp": {"current": 12.5, "maximum": 30.0}})]
    else:
        basis = "wave_battle" if game == "kyoto" else "battle_activity" if game in {"sky1", "sky2"} else "turn_battle"
        sources = {"activity": basis}
        rows = [dict(kind="activity", basis=basis, order=order, sequence=order, state=state)
                for order, state in enumerate(("inactive", "active", "inactive"), 1)]
        rows[1].update(window_id=1, boundary="observed_start")
        rows[2].update(window_id=1, boundary="observed_end")
        if basis == "battle_activity":
            for row, count in zip(rows, (0, 3, 0)):
                row["roster_count"] = count
            rows[1]["raw_flags"] = 1
    return dict(format="fdkss.combat-observation-log", version=1, build_sha256=build,
                sources={**sources, "action_attribution": False}, dropped_records=0, records=rows)

class GameplayAcceptanceTests(unittest.TestCase):
    def test_action_triggers_verify_exact_parent_and_never_reassign_a_hit(self):
        expect, trace = inputs("action-triggers")
        result = evaluate(expect, trace)
        self.assertEqual(result["status"], "passed")
        links = result["coverage"]["action_triggers"]["observed"]
        self.assertEqual([(row["action"], row["parent_action"], row["relation"], row["actor"], row["parent_actor"]) for row in links], [
            ("assist", "arc-first", "assist", "ally", "leader"), ("counter", "assist", "counter", "wolf", "ally"),
            ("stance", "arc-second", "follow_up", "leader", "leader"),
        ])
        for parent, relation in (("arc-second", "assist"), ("assist", "assist"), ("counter", "assist"),
                                 ("foreign-action", "assist"), ("arc-first", "counter")):
            with self.subTest(parent=parent, relation=relation):
                conflict = deepcopy(trace)
                conflict["events"][5]["trigger"] = {"action": parent, "relation": relation}
                result = evaluate(expect, conflict)["coverage"]
                self.assertEqual(result["action_triggers"]["status"], "failed")
                self.assertEqual(result["encounter_actions"]["status"], "passed")

        wrong_encounter = deepcopy(trace)
        wrong_encounter["events"][3]["encounter"] = "earlier-fight"
        self.assertEqual(evaluate(expect, wrong_encounter)["coverage"]["action_triggers"]["status"], "failed")
        regressed = deepcopy(trace)
        regressed["events"][5]["observed_at"] = "2026-12-03T00:00:02Z"
        self.assertEqual(evaluate(expect, regressed)["coverage"]["action_triggers"]["status"], "failed")
        reattributed = deepcopy(trace)
        reattributed["events"][7]["actor"] = "leader"
        self.assertEqual(evaluate(expect, reattributed)["coverage"]["encounter_actions"]["status"], "failed")

        missing = deepcopy(trace)
        del missing["events"][5]["trigger"]
        result = evaluate(expect, missing)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["coverage"]["action_triggers"]["missing_registrations"], [3])
        self.assertEqual(result["coverage"]["encounter_actions"]["status"], "passed")
        with self.assertRaisesRegex(ValueError, "independent scenario expectation"):
            evaluate({key: value for key, value in expect.items() if key != "action_triggers"}, trace)
        with self.assertRaisesRegex(ValueError, "independent encounter action history"):
            evaluate({key: value for key, value in expect.items() if key != "encounter_actions"}, trace)
        unexpected = dict(expect, action_triggers=[])
        self.assertEqual(evaluate(unexpected, trace)["coverage"]["action_triggers"]["status"], "failed")

        prefix = dict(trace, events=trace["events"][:8])
        self.assertEqual(evaluate_trace_journal(expect, prefix, {"sealed": False})["coverage"]["action_triggers"]["status"], "unavailable")
        forged_prefix = deepcopy(prefix)
        forged_prefix["events"][5]["trigger"]["action"] = "arc-second"
        self.assertEqual(evaluate_trace_journal(expect, forged_prefix, {"sealed": False})["coverage"]["action_triggers"]["status"], "failed")

    def test_sealed_journal_keeps_all_title_trace_results(self):
        for game in pinned_games():
            with self.subTest(game=game), tempfile.TemporaryDirectory() as folder:
                expect, trace = inputs(game)
                path = Path(folder) / "combat.jsonl"
                payload = journal_payload(trace, trace["events"], separator=b"\r\n")
                raw = payload + journal_trailer(payload, len(trace["events"]), separator=b"\r\n")
                path.write_bytes(raw)
                decoded, digest, capture = read_trace_journal(path)
                self.assertEqual(decoded, trace)
                self.assertEqual(digest, hashlib.sha256(raw).hexdigest())
                self.assertEqual(capture, dict(sealed=True, records=len(trace["events"]),
                                               uncommitted_tail_bytes=0, payload_sha256=hashlib.sha256(payload).hexdigest()))
                result = evaluate_trace_journal(expect, decoded, capture)
                self.assertEqual(result.pop("journal"), capture)
                self.assertEqual(result, evaluate(expect, trace))

    def test_active_journals_match_independent_launch_receipts_for_all_titles(self):
        for game, build in pinned_games().items():
            with self.subTest(game=game), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                expect, trace, receipt = supported_trace(*inputs(game), build)
                expect["gameplay_timing"] = {"max_elapsed_ms": 60000}
                launched_at = datetime.fromisoformat(trace["events"][0]["observed_at"])
                for row in trace["events"][1:]:
                    row["observed_at"] = (launched_at + timedelta(seconds=row["seq"])).isoformat()
                payload = journal_payload(trace, trace["events"], separator=b"\r\n")
                source = root / "observations.jsonl"
                source.write_bytes(payload)
                paths = {label: root / f"{label}.json" for label in ("expectation", "launch", "manifest")}
                for label, document in (("expectation", expect), ("launch", receipt)):
                    paths[label].write_bytes(json.dumps(document).encode())
                encounter = next(row["encounter"] for row in trace["events"] if row["kind"] == "combat_started")
                launch_pin = hashlib.sha256(paths["launch"].read_bytes()).hexdigest()
                manifest = {"format": "fdkss.structured-gameplay.journal-seal", "version": 1,
                            "journal": source.name, "journal_sha256": hashlib.sha256(payload).hexdigest(),
                            "encounters": {encounter: {"expectation": paths["expectation"].name,
                                                      "sha256": hashlib.sha256(paths["expectation"].read_bytes()).hexdigest()}},
                            "launch_receipt": {"path": paths["launch"].name, "sha256": launch_pin}}
                paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")
                sealed = root / "sealed.jsonl"
                result = seal_gameplay_journal(paths["manifest"], sealed)
                self.assertEqual(result["status"], "passed")
                self.assertEqual(result["launch_receipt_sha256"], launch_pin)
                self.assertTrue(sealed.read_bytes().startswith(payload))
                self.assertEqual(source.read_bytes(), payload)
                decoded, _, capture = read_trace_journal(sealed)
                self.assertEqual(decoded, trace)
                accepted = evaluate_trace_journal(expect, decoded, capture, launch_receipt=receipt)
                self.assertEqual(accepted.pop("journal"), capture)
                self.assertEqual(accepted.pop("journal_timing")["status"], "passed")
                self.assertEqual(accepted, evaluate(expect, trace, launch_receipt=receipt))
                self.assertEqual(accepted["status"], "passed")
                self.assertFalse(accepted["fresh_live_acceptance"])
                without_receipt = evaluate_trace_journal(expect, decoded, capture)
                self.assertEqual(without_receipt["status"], "unavailable")
                self.assertEqual(without_receipt["coverage"]["game_launched"]["status"], "unavailable")

    def test_seal_checks_the_entire_committed_session_and_withholds_partial_input(self):
        first, second, trace = shared_journal_inputs()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            capture, manifest_path = root / "capture.jsonl", root / "seal.json"
            entries = {}
            for name, document in (("local-encounter", first), ("followup-encounter", second)):
                path = root / f"{name}.json"
                raw = json.dumps(document).encode("utf-8")
                path.write_bytes(raw)
                entries[name] = {"expectation": path.name, "sha256": hashlib.sha256(raw).hexdigest()}
            manifest = {"format": "fdkss.structured-gameplay.journal-seal", "version": 1, "journal": capture.name,
                        "journal_sha256": "0" * 64, "encounters": entries}
            refused = root / "withheld.jsonl"

            def assess(events, *, tail=b"", output=refused):
                raw = journal_payload(trace, events) + tail
                capture.write_bytes(raw)
                manifest["journal_sha256"] = hashlib.sha256(raw).hexdigest()
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                return seal_gameplay_journal(manifest_path, output)

            complete = trace["events"]
            result = assess(complete[:-1])
            self.assertEqual(result["status"], "unavailable")
            self.assertEqual(result["encounters"]["followup-encounter"]["reason"], "encounter end has not been observed")
            self.assertEqual(result["encounters"]["local-encounter"]["status"], "passed")
            result = assess(complete[:11])
            self.assertEqual(result["encounters"]["followup-encounter"]["reason"], "encounter start has not been observed")
            result = assess(complete[:12])
            self.assertEqual(result["status"], "unavailable")
            self.assertTrue(result["waiting_for_combat_start"])
            result = assess(complete, tail=b'{"kind":')
            self.assertEqual(result["status"], "unavailable")
            self.assertEqual(result["source_journal"]["uncommitted_tail_bytes"], 8)
            self.assertTrue(all(row["status"] == "passed" for row in result["encounters"].values()))
            wrong = deepcopy(complete)
            wrong[-1]["outcome"] = "loss"
            result = assess(wrong, tail=b'{"kind":')
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["encounters"]["followup-encounter"]["coverage"]["encounter_ended"]["status"], "failed")
            unexpected = entries.pop("followup-encounter")
            result = assess(complete)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["unexpected_encounters"], ["followup-encounter"])
            entries["followup-encounter"] = unexpected
            original_expectation = (root / unexpected["expectation"]).read_bytes()
            (root / unexpected["expectation"]).write_bytes(original_expectation + b"\n")
            result = assess(complete)
            self.assertEqual(result["encounters"]["followup-encounter"]["reason"], "expectation differs from its pin")
            (root / unexpected["expectation"]).write_bytes(original_expectation)
            capture.write_bytes(capture.read_bytes() + b"\n")
            result = seal_gameplay_journal(manifest_path, refused)
            self.assertEqual(result["reason"], "journal source differs from its pin")
            self.assertFalse(refused.exists())

            output = root / "complete.jsonl"
            result = assess(complete, output=output)
            self.assertEqual(result["status"], "passed")
            decoded, _, sealed = read_trace_journal(output)
            self.assertEqual(decoded, trace)
            self.assertTrue(sealed["sealed"])
            manifest.update(journal=output.name, journal_sha256=result["sealed_journal_sha256"])
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "source is already sealed"):
                seal_gameplay_journal(manifest_path, refused)

    def test_journal_prefix_keeps_linked_evidence_and_reports_known_conflicts(self):
        expect, trace = inputs("horizon-effects")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "combat.jsonl"

            def check(events, *, tail=b""):
                path.write_bytes(journal_payload(trace, events) + tail)
                decoded, _, capture = read_trace_journal(path)
                return evaluate_trace_journal(expect, decoded, capture)

            events = trace["events"]
            tail = b'{"kind":"effect_applied"'
            prefix = check(events[:5], tail=tail)
            self.assertEqual(prefix["status"], "unavailable")
            self.assertEqual(prefix["journal"]["records"], 5)
            self.assertEqual(prefix["journal"]["uncommitted_tail_bytes"], len(tail))
            coverage = prefix["coverage"]
            self.assertEqual(coverage["action_registered"]["action"], "act-1")
            self.assertEqual(coverage["combat_started"]["status"], "passed")
            self.assertEqual(coverage["effect_applied"]["status"], "unavailable")
            self.assertEqual(coverage["effect_applied"]["totals"], [
                {"target": "training-target", "effect_kind": "damage", "count": 1, "amount": 17}])
            self.assertEqual(coverage["encounter_ended"]["status"], "unavailable")
            other_action = check([*events[:3], dict(events[5], seq=3)])
            self.assertEqual(other_action["coverage"]["action_registered"]["status"], "unavailable")
            for change in ({"actor": "other-member"}, {"hp_after": 1}):
                result = check([*events[:4], dict(events[4], **change)])
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["coverage"]["effect_applied"]["status"], "failed")
            result = check([*events[:5], dict(events[-1], seq=5)])
            self.assertEqual(result["coverage"]["effect_applied"]["status"], "failed")
            result = check(events)
            self.assertEqual(result["status"], "unavailable")
            self.assertTrue(all(check["status"] == "passed" for name, check in result["coverage"].items()
                                if name != "game_launched"))
            with self.assertRaisesRegex(ValueError, "cross-session"):
                check([*events[:4], dict(events[4], session="other")])
            with self.assertRaisesRegex(ValueError, "sequence"):
                check([*events[:4], dict(events[4], seq=1)])
            with self.assertRaisesRegex(ValueError, "sequence"):
                check([*events[:4], dict(events[4], seq=6)])

    def test_revival_order_uses_explicit_same_target_knockouts(self):
        expect, trace = inputs("horizon-effects")
        victim = {"target": "party-leader"}
        bystander = {"target": "other-member"}
        expect["knockouts"] = [bystander, victim, victim]
        expect["revivals"] = [{**victim, "after_knockouts": 1}]
        end = trace["events"].pop()
        scope = {key: end[key] for key in ("session", "encounter", "observed_at")}
        trace["events"][9]["hp_before"], trace["events"][9]["hp_after"] = 0, 4
        first = {**scope, **victim, "kind": "knockout_observed", "knockout": "ko-1"}
        last = {**first, "knockout": "ko-2"}
        revival = {**scope, **victim, "kind": "revival_observed", "revival": "rise"}

        def report(*rows):
            del trace["events"][10:]
            trace["events"].extend({**row, "seq": seq} for seq, row in enumerate((*rows, end), 10))
            return evaluate(expect, trace)

        other = {**first, **bystander, "knockout": "ko-other"}
        result = report(other, first, last)
        self.assertEqual(result["coverage"]["effect_applied"]["status"], "passed")
        self.assertEqual(result["coverage"]["revival_observed"]["status"], "failed")
        self.assertEqual(report(other, first, revival, last)["status"], "passed")
        partial = dict(trace, events=trace["events"][:-2])
        coverage = evaluate(expect, partial, partial_journal=True)["coverage"]
        self.assertEqual(coverage["knockout_observed"]["status"], "unavailable")
        self.assertEqual(coverage["revival_observed"]["observed"][0]["revival"], "rise")
        partial["events"][10] = dict(last, seq=10)
        self.assertEqual(evaluate(expect, partial, partial_journal=True)["coverage"]["knockout_observed"]["status"], "failed")
        early = report(other, revival, first, last)["coverage"]["revival_observed"]
        self.assertEqual(early["status"], "failed")
        self.assertEqual(early["observed"][0]["after_knockouts"], 0)
        late = report(other, first, last, revival)["coverage"]["revival_observed"]
        self.assertEqual(late["status"], "failed")
        self.assertEqual(late["observed"][0]["after_knockouts"], 2)
        with self.assertRaisesRegex(ValueError, "duplicate revival occurrence"):
            report(other, first, revival, revival, last)
        wrong_actor = {**revival, "action": "act-1", "actor": "other-member"}
        self.assertEqual(report(other, first, wrong_actor, last)["coverage"]["revival_observed"]["sequences"], [12])
        trace["unavailable"] = {"knockout_observed": "producer lacks knockout events"}
        result = report(revival)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["coverage"]["revival_observed"]["observed"][0]["revival"], "rise")
        trace["unavailable"] = {"revival_observed": "producer lacks revival events"}
        self.assertEqual(report(other, first, last)["status"], "unavailable")

    def test_observed_ability_name_is_separate_from_action_identity(self):
        expect, trace = inputs("horizon-effects")
        expect["ability_name"] = "Training Sweep"
        self.assertEqual(evaluate(expect)["coverage"]["ability_name"]["status"], "unavailable")
        report = evaluate(expect, trace)
        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(report["coverage"]["action_registered"]["status"], "passed")
        self.assertEqual(report["coverage"]["effect_applied"]["status"], "passed")
        trace["events"][3]["ability_name"] = "Other Sweep"
        report = evaluate(expect, trace)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["coverage"]["ability_name"]["observed"], "Other Sweep")
        trace["events"][3]["ability_name"] = "Training Sweep"
        report = evaluate(expect, trace)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["coverage"]["action_registered"]["ability_name"], "Training Sweep")
        trace["events"][5]["ability_name"] = "Unprintable\nLabel"
        with self.assertRaisesRegex(ValueError, "invalid observed ability name"):
            evaluate(expect, trace)

    def test_effect_gate_counts_multihit_healing_and_explicit_zero_for_one_action(self):
        expect, trace = inputs("horizon-effects")
        report = evaluate(expect, trace)
        self.assertEqual(report["status"], "passed")
        self.assertFalse(report["fresh_live_acceptance"])
        self.assertEqual(report["coverage"]["effect_applied"], {
            "status": "passed", "action": "act-1", "totals": [
                {"target": "party-leader", "effect_kind": "healing", "count": 1, "amount": 4},
                {"target": "secondary-target", "effect_kind": "damage", "count": 1, "amount": 0},
                {"target": "training-target", "effect_kind": "damage", "count": 2, "amount": 31},
            ],
        })

    def test_effect_gate_refuses_wrong_or_late_action_links(self):
        for field, value in (("action", "unknown-action"), ("action", "act-2"),
                             ("encounter", "another-encounter"), ("actor", "other-member")):
            with self.subTest(field=field, value=value):
                expect, trace = inputs("horizon-effects")
                trace["events"][4][field] = value
                check = evaluate(expect, trace)["coverage"]["effect_applied"]
                self.assertEqual(check["status"], "failed")
                self.assertEqual(check["sequences"], [4])
        expect, trace = inputs("horizon-effects")
        trace["events"][9], trace["events"][10] = trace["events"][10], trace["events"][9]
        trace["events"][9]["seq"], trace["events"][10]["seq"] = 9, 10
        self.assertEqual(evaluate(expect, trace)["coverage"]["effect_applied"]["sequences"], [10])

    def test_effect_gate_distinguishes_missing_zero_malformed_and_unavailable(self):
        expect, trace = inputs("horizon-effects")
        trace["events"].pop(8)
        for seq, row in enumerate(trace["events"]):
            row["seq"] = seq
        self.assertEqual(evaluate(expect, trace)["coverage"]["effect_applied"]["status"], "failed")

        expect, trace = inputs("horizon-effects")
        trace["events"][7]["effect"] = trace["events"][4]["effect"]
        with self.assertRaisesRegex(ValueError, "duplicate effect"):
            evaluate(expect, trace)
        trace["events"][7]["effect"] = "effect-3"
        trace["events"][7]["hp_after"] = 19
        with self.assertRaisesRegex(ValueError, "effect direction"):
            evaluate(expect, trace)

        trace["events"] = [row for row in trace["events"] if row["kind"] != "effect_applied"]
        for seq, row in enumerate(trace["events"]):
            row["seq"] = seq
        trace["unavailable"] = {"effect_applied": "producer exports registrations without applied effects"}
        report = evaluate(expect, trace)
        self.assertEqual(report["coverage"]["action_registered"]["status"], "passed")
        self.assertEqual(report["coverage"]["effect_applied"]["status"], "unavailable")
        self.assertEqual(report["status"], "unavailable")

    def test_compact_samples_cannot_fill_the_optional_effect_check(self):
        expect, _ = inputs("horizon-effects")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "compact.json"
            path.write_text(json.dumps(compact_export("horizon", expect["build_sha256"])), encoding="utf-8")
            report = evaluate_combat_log(expect, path)
            self.assertEqual(len(report["combat_log"]["activity_windows"]), 1)
            self.assertEqual(report["coverage"]["effect_applied"], {
                "status": "unavailable", "reason": "combat export has no attributed applied effects",
            })

    def test_compact_replay_validates_build_and_boundaries(self):
        expect, _ = inputs()
        export = compact_export("sky2", "0" * 64)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "compact.json"
            path.write_text(json.dumps(export), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "build differs"):
                evaluate_combat_log(expect, path)
            del export["build_sha256"]
            path.write_text(json.dumps(export), encoding="utf-8")
            self.assertEqual(evaluate_combat_log(expect, path)["combat_log"]["build_match"], "unavailable")
            export["records"][2]["window_id"] = 2
            path.write_text(json.dumps(export), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "sampled battle window"):
                evaluate_combat_log(expect, path)

    def test_sealed_journal_cli_preserves_boundaries_and_rejects_truncation(self):
        expect_path = Path(__file__).with_name("fixtures") / "structured-gameplay-horizon-expect.json"
        expect, _ = inputs("horizon")
        source = compact_export("horizon", expect["build_sha256"])
        rows = source.pop("records")
        del source["dropped_records"]
        source.update(format="fdkss.combat-observation-journal-replay", journal_number=1)
        payload = b"".join(json.dumps(row).encode("utf-8") + b"\n" for row in (source, *rows))
        digest = hashlib.sha256(payload).hexdigest()
        footer = json.dumps({"records": 3, "open_window_id": None, "sha256": digest}).encode() + b"\n"
        with tempfile.TemporaryDirectory() as temp:
            journal = Path(temp) / "journal.jsonl"
            journal.write_bytes(payload + footer)
            cmd = [sys.executable, str(TOOLS / "structured_gameplay_acceptance.py"), "--expect", str(expect_path),
                   "--combat-journal-replay", str(journal)]
            result = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 3, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["combat_journal"]["sealed_payload_sha256"], digest)
            self.assertEqual(report["combat_journal"]["sampled_boundaries"], {"observed_start": 1, "observed_end": 1})
            self.assertIsNone(report["encounter"])
            self.assertEqual(report["coverage"]["encounter_ended"]["status"], "unavailable")
            journal.write_bytes(payload)
            result = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("footer", result.stderr)

    def test_identity_and_duplicate_occurrence_refusals(self):
        for index, field, value, problem in (
            (4, "session", "other-run", "cross-session"),
            (4, "seq", 3, "event sequence"),
            (4, "seq", 9, "event sequence"),
            (4, "action", "turn-15", "duplicate action"),
            (4, "ability", None, "lacks encounter"),
        ):
            with self.subTest(field=field, value=value):
                expect, trace = inputs()
                trace["events"][index][field] = value
                with self.assertRaisesRegex(ValueError, problem):
                    evaluate(expect, trace)
        expect, trace = inputs()
        trace["build_sha256"] = "2" * 64
        with self.assertRaisesRegex(ValueError, "game/build/scenario"):
            evaluate(expect, trace)

    def test_unavailable_coverage_differs_from_missing_or_contradictory_observation(self):
        expect, trace = inputs("horizon")
        self.assertEqual(evaluate(expect)["status"], "unavailable")
        trace["events"] = trace["events"][:2]
        self.assertEqual(evaluate(expect, trace)["coverage"]["combat_started"]["status"], "failed")
        trace["unavailable"] = {"combat_started": "producer does not export transitions"}
        report = evaluate(expect, trace)
        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(report["coverage"]["field_ready"]["status"], "passed")
        self.assertEqual(report["coverage"]["action_registered"]["status"], "unavailable")
        trace["unavailable"]["field_ready"] = "producer does not export movement"
        with self.assertRaisesRegex(ValueError, "both an event and an unavailable declaration"):
            evaluate(expect, trace)

    def test_closed_window_and_expected_attribution(self):
        for index, field, value, step in (
            (0, "save", "wrong-slot", "scenario_loaded"),
            (3, "encounter", "other", "action_registered"),
            (3, "actor", "bystander", "action_registered"),
            (3, "ability", "wrong-ability", "action_registered"),
            (3, "target", "wrong-target", "action_registered"),
            (4, "encounter", "other", "encounter_ended"),
            (4, "outcome", "capture_stopped", "encounter_ended"),
        ):
            with self.subTest(step=step, field=field):
                expect, trace = inputs("horizon")
                trace["events"][index][field] = value
                self.assertEqual(evaluate(expect, trace)["coverage"][step]["status"], "failed")
        expect, trace = inputs("horizon")
        trace["events"][3], trace["events"][4] = trace["events"][4], trace["events"][3]
        trace["events"][3]["seq"], trace["events"][4]["seq"] = 3, 4
        self.assertEqual(evaluate(expect, trace)["coverage"]["action_registered"]["status"], "failed")

    def test_replay_launch_and_active_gameplay_claims(self):
        expect, trace = inputs("horizon")
        trace["mode"] = "replay"
        self.assertEqual(evaluate(expect, trace)["status"], "passed")
        for game, build in pinned_games().items():
            for mode in ("supported_launch", "active_gameplay"):
                with self.subTest(game=game, mode=mode):
                    expect, trace, receipt = supported_trace(*inputs(game), build, mode)
                    self.assertEqual(evaluate(expect, trace)["status"], "unavailable")
                    checked = evaluate(expect, trace, launch_receipt=receipt)
                    self.assertEqual(checked["status"], "passed")
                    self.assertFalse(checked["fresh_live_acceptance"])
                    self.assertEqual(checked["coverage"]["game_launched"]["process_binding"], {
                        **receipt["process"], "observed_at": "2026-12-02T20:00:02+00:00",
                        "launch_requested_at": "2026-12-02T20:00:00+00:00"})
                    self.assertEqual(checked["coverage"]["scenario_loaded"]["status"],
                                     "unavailable" if mode == "supported_launch" else "passed")

    def test_gameplay_timing_requires_all_observations_within_the_saved_launch_window(self):
        for game, build in pinned_games().items():
            with self.subTest(game=game):
                expect, trace, receipt = supported_trace(*inputs(game), build)
                launch = datetime.fromisoformat(receipt["observed_at"])
                events = trace["events"][1:]
                expect["gameplay_timing"] = {"max_elapsed_ms": len(events) * 1000}
                for offset, row in enumerate(events, 1):
                    observed = launch + timedelta(seconds=offset)
                    row["observed_at"] = observed.astimezone(timezone.utc if offset % 2 else launch.tzinfo).isoformat()
                result = evaluate(expect, trace, launch_receipt=receipt)
                self.assertEqual(result["status"], "passed")
                self.assertFalse(result["fresh_live_acceptance"])
                self.assertEqual(result["coverage"]["gameplay_timing"]["elapsed_us"], len(events) * 1_000_000)
                self.assertEqual(evaluate(expect, trace)["coverage"]["gameplay_timing"]["status"], "unavailable")

                missing = deepcopy(trace)
                missing["events"][1].pop("observed_at")
                result = evaluate(expect, missing, launch_receipt=receipt)
                self.assertEqual(result["status"], "unavailable")
                self.assertEqual(result["coverage"]["gameplay_timing"]["missing"], [
                    {"seq": events[0]["seq"], "kind": "scenario_loaded"}])
                self.assertEqual(result["coverage"]["scenario_loaded"]["status"], "passed")

                inconsistent = deepcopy(missing)
                inconsistent["events"][2]["observed_at"] = (launch - timedelta(microseconds=1)).isoformat()
                result = evaluate(expect, inconsistent, launch_receipt=receipt)
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["coverage"]["gameplay_timing"]["conflicts"][0]["previous_seq"], 0)

                events[-1]["observed_at"] = (launch + timedelta(seconds=len(events), microseconds=1)).isoformat()
                result = evaluate(expect, trace, launch_receipt=receipt)
                self.assertEqual(result["status"], "failed")
                self.assertIn("expected elapsed time", result["coverage"]["gameplay_timing"]["conflicts"][0]["reason"])

    def test_launch_receipt_refuses_other_sessions_and_stale_or_wrong_build_processes(self):
        build = pinned_games()["sky2"]
        expect, trace, receipt = supported_trace(*inputs("sky2"), build)
        mismatches = (
            (dict(receipt, game="sky1"), ["game"]),
            (dict(receipt, scenario="other-scenario"), ["scenario"]),
            (dict(receipt, session="another-session"), ["session"]),
            (dict(receipt, producer="different-producer"), ["producer"]),
            (dict(receipt, process=dict(receipt["process"], creation_filetime=receipt["process"]["creation_filetime"] + 1)),
             ["creation_filetime"]),
            (dict(receipt, observed_at="2026-12-02T20:00:03Z"), ["observed_at"]),
        )
        for wrong, fields in mismatches:
            with self.subTest(fields=fields):
                result = evaluate(expect, trace, launch_receipt=wrong)
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["coverage"]["game_launched"]["mismatches"], fields)
        with self.assertRaisesRegex(ValueError, "predates its request"):
            evaluate(expect, trace, launch_receipt=dict(receipt, launch_requested_at="2026-12-02T20:00:02Z"))
        with self.assertRaisesRegex(ValueError, "precedes process creation"):
            evaluate(expect, trace, launch_receipt=dict(receipt, observed_at="2026-12-02T20:00:00Z"))
        unsupported = "0" * 64
        unknown = evaluate(dict(expect, build_sha256=unsupported), dict(trace, build_sha256=unsupported),
                           launch_receipt=dict(receipt, build_sha256=unsupported))
        self.assertEqual(unknown["coverage"]["game_launched"]["status"], "failed")
        self.assertIn("unpinned", unknown["coverage"]["game_launched"]["reason"])
        no_marker = deepcopy(trace)
        no_marker["events"].pop(0)
        self.assertEqual(evaluate(expect, no_marker, launch_receipt=receipt)["status"], "failed")
        trace["events"][0], trace["events"][1] = trace["events"][1], trace["events"][0]
        trace["events"][0]["seq"], trace["events"][1]["seq"] = 0, 1
        result = evaluate(expect, trace, launch_receipt=receipt)
        self.assertEqual(result["coverage"]["scenario_loaded"]["status"], "failed")

    def test_cli_launch_receipt_records_digest_and_distinct_status_codes(self):
        expect, trace, receipt = supported_trace(*inputs("sky2"), pinned_games()["sky2"], "supported_launch")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            for name, value in (("expect", expect), ("trace", trace), ("receipt", receipt)):
                (path / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
            receipt_path = path / "receipt.json"
            base = [sys.executable, str(TOOLS / "structured_gameplay_acceptance.py"), "--expect", str(path / "expect.json"),
                    "--trace", str(path / "trace.json")]
            self.assertEqual(subprocess.run(base, capture_output=True).returncode, 3)
            cmd = [*base, "--launch-receipt", str(receipt_path)]
            result = subprocess.run(cmd, text=True, capture_output=True, check=True)
            self.assertEqual(json.loads(result.stdout)["launch_receipt_sha256"], hashlib.sha256(receipt_path.read_bytes()).hexdigest())
            receipt_path.write_text(json.dumps(dict(receipt, session="other-session")), encoding="utf-8")
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)
            receipt_path.write_text("null", encoding="utf-8")
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)

    def test_cli_hashes_and_exit_status(self):
        fixture = Path(__file__).with_name("fixtures") / "structured-gameplay-sky2-expect.json"
        cmd = [sys.executable, str(TOOLS / "structured_gameplay_acceptance.py"), "--expect", str(fixture)]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 3)
        self.assertEqual(len(json.loads(result.stdout)["expectation_sha256"]), 64)
        with tempfile.TemporaryDirectory() as temp:
            bad = Path(temp) / "bad.json"
            bad.write_text('{"mode": "replay", "mode": "active_gameplay"}', encoding="utf-8")
            result = subprocess.run([*cmd, "--trace", str(bad)], capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 2)
            self.assertIn("duplicate JSON field", result.stderr)

if __name__ == "__main__":
    unittest.main()
