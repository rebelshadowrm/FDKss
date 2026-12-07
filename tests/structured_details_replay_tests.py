"""Opt-in normalized gameplay replay through the pinned Details meter."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from structured_gameplay_acceptance_tests import (
    inputs, journal_payload, journal_trailer, kyoto_hp_recording, pinned_games, shared_journal_inputs, supported_trace,
)
from combat_observations import NORDICS_PARTY_JOURNAL, PLAYER_JOURNAL, encode, record_trace


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"


class StructuredDetailsReplayTests(unittest.TestCase):
    def test_horizon_damage_healing_and_incoming_totals_through_details(self):
        peer = os.environ.get("FDKSS_DETAILS_ROOT")
        if not peer:
            self.skipTest("Explicit FDKSS_DETAILS_ROOT required for the pinned Details consumer")
        dest = os.environ.get("FDKSS_STRUCTURED_DETAILS_WORKSPACE")
        if dest:
            work = Path(dest)
            work.mkdir(parents=True, exist_ok=False)
        else:
            temporary = tempfile.TemporaryDirectory()
            self.addCleanup(temporary.cleanup)
            work = Path(temporary.name)
        pins = json.loads((ROOT / "tools/peer_resources.json").read_bytes())[
            "Sora2-Details"]["structured_gameplay_replay"]["consumer_sha256"]
        for relative, expected in pins.items():
            path = Path(relative)
            raw = (Path(peer) / path).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), expected, relative)
            (work / path.name).write_bytes(raw)
        shutil.copyfile(ROOT / "tests/details_meter_reset/Program.cs", work / "Program.cs")
        (work / "MeterChecks.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            '<OutputType>Exe</OutputType><TargetFramework>net9.0</TargetFramework>'
            '<ImplicitUsings>enable</ImplicitUsings><Nullable>enable</Nullable>'
            '</PropertyGroup></Project>\n', encoding="utf-8")
        compile_result = subprocess.run(["dotnet", "build", str(work / "MeterChecks.csproj"), "-c", "Release",
                                         "--nologo", "--ignore-failed-sources", "-v:q"],
                                        capture_output=True, text=True, timeout=120)
        (work / "build.log").write_text(compile_result.stdout + compile_result.stderr, encoding="utf-8")
        self.assertEqual(compile_result.returncode, 0, compile_result.stdout + compile_result.stderr)

        trace = json.loads((FIXTURES / "structured-gameplay-horizon-effects-trace.json").read_bytes())
        end = trace["events"].pop()
        identity = {"session": trace["session"], "encounter": end["encounter"], "action": "counter",
                    "actor": "training-target", "target": "party-leader"}
        trace["events"].extend([
            {**identity, "seq": 10, "kind": "action_registered", "ability": "counterattack",
             "observed_at": "2026-12-02T00:00:08Z"},
            {**identity, "seq": 11, "kind": "effect_applied", "effect": "effect-counter", "effect_kind": "damage",
             "hp_before": 49, "hp_after": 42, "observed_at": "2026-12-02T00:00:09Z"},
            {**end, "seq": 12, "observed_at": "2026-12-02T00:00:10Z"},
        ])
        trace_path, replay_path = work / "horizon-trace.json", work / "replay.json"
        trace_path.write_text(json.dumps(trace), encoding="utf-8")
        run = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                              "--expect", str(FIXTURES / "structured-gameplay-horizon-effects-expect.json"),
                              "--trace", str(trace_path), "--details-output", str(replay_path)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        (work / "harness-report.json").write_text(run.stdout, encoding="utf-8")
        self.assertFalse(report["fresh_live_acceptance"])
        replay = json.loads(replay_path.read_bytes())[0]
        self.assertFalse(replay["isComplete"])
        self.assertEqual(replay["outcome"], "Victory")
        self.assertEqual(replay["observationIdentity"]["pipeOrigin"], "Fixture")
        row, = json.loads(subprocess.check_output(
            ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(replay_path)], timeout=30))
        (work / "meter-totals.json").write_text(json.dumps(row, indent=2) + "\n", encoding="utf-8")
        self.assertEqual(row["id"], report["details_replay"]["encounter"])
        actual = {mode: {entry["Key"]: entry["Value"] for entry in items}
                  for mode, items in row["meters"].items()}
        self.assertEqual(actual, {
            "PlayerDamage": {"party-leader": 31, "other-member": 5},
            "EnemyDamage": {"training-target": 7},
            "PlayerTaken": {"party-leader": 7},
            "EnemyTaken": {"training-target": 36, "secondary-target": 0},
            "Healing": {"party-leader": 4},
            "Deaths": {},
        })

        entries = []
        history_expect, history_trace = inputs("action-history")
        for game, build in pinned_games().items():
            session = f"fixture-{game}-action-history"
            identity = {"game": game, "build_sha256": build}
            expectation, trace_name = f"{game}-history-expect.json", f"{game}-history-trace.json"
            (work / expectation).write_bytes(encode(dict(history_expect, **identity)))
            (work / trace_name).write_bytes(encode(dict(history_trace, **identity, session=session,
                                                        events=[dict(event, session=session) for event in history_trace["events"]])))
            entries.append({"expectation": expectation, "trace": trace_name})
        history_batch = work / "action-history-batch.json"
        history_batch.write_bytes(encode({"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": entries}))
        history_replay = work / "action-history-replay.json"
        exported = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                                   "--details-batch", str(history_batch), "--details-output", str(history_replay)],
                                  capture_output=True, text=True, timeout=30)
        self.assertEqual(exported.returncode, 0, exported.stderr)
        (work / "action-history-report.json").write_text(exported.stdout, encoding="utf-8")
        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(history_replay)]
        meters = json.loads(subprocess.check_output(meter, timeout=30))
        hits = json.loads(subprocess.check_output([*meter, "--damage-amounts"], timeout=30))
        self.assertEqual([entry["id"] for entry in meters], json.loads(exported.stdout)["details_replay"]["encounters"])
        self.assertEqual([entry["id"] for entry in hits], [entry["id"] for entry in meters])
        (work / "action-history-meters.json").write_bytes(encode(meters))
        (work / "action-history-hits.json").write_bytes(encode(hits))
        for meter_result, hit_result in zip(meters, hits, strict=True):
            totals = {mode: {row["Key"]: row["Value"] for row in rows}
                      for mode, rows in meter_result["meters"].items()}
            self.assertEqual(totals, {"PlayerDamage": {"leader": 30}, "EnemyDamage": {"primary": 6},
                                      "PlayerTaken": {"leader": 9}, "EnemyTaken": {"primary": 23, "secondary": 7},
                                      "Healing": {"leader": 3, "unknown": 2}, "Deaths": {}})
            self.assertEqual([(hit["Sequence"], hit["ActionId"], hit["SourceId"], hit["TargetId"]) for hit in hit_result["hits"]],
                             [(4, "cast-one", "leader", "primary"), (7, "counter", "primary", "leader"),
                              (8, "cast-two", "leader", "primary"), (9, "cast-one", "leader", "secondary"),
                              (12, None, None, "leader"), (13, None, "leader", "primary")])
            self.assertEqual([(hit["Sequence"], hit["IsCritical"]) for hit in hit_result["hits"]],
                             [(4, True), (7, None), (8, False), (9, None), (12, None), (13, False)])

        # A separate title reuses the same local encounter and actor IDs.
        # Neither shared labels nor a repeated local action ID may carry meter totals over.
        expect_path = FIXTURES / "structured-gameplay-horizon-effects-expect.json"
        second_expect = json.loads(expect_path.read_bytes())
        second_expect.update(game="sky2", build_sha256="1" * 64, outcome="escape",
                             action_effects=[{"target": "training-target", "effect_kind": "damage",
                                              "count": 1, "amount": 9}])
        second_trace = {**trace, "game": "sky2", "build_sha256": "1" * 64, "session": "second-meter-fixture"}
        second_trace["events"] = [
            {**event, "seq": index, "session": second_trace["session"]}
            for index, event in enumerate([*trace["events"][:5], trace["events"][-1]])
        ]
        second_trace["events"][4]["hp_after"] = 31
        second_trace["events"][-1]["outcome"] = "escape"
        (work / "second-expect.json").write_text(json.dumps(second_expect), encoding="utf-8")
        (work / "second-trace.json").write_text(json.dumps(second_trace), encoding="utf-8")
        journal_path = work / "horizon.jsonl"
        payload = journal_payload(trace, trace["events"])
        journal_path.write_bytes(payload + journal_trailer(payload, len(trace["events"])))
        manifest_path, batch_path = work / "batch.json", work / "batch-replay.json"
        manifest_path.write_text(json.dumps({
            "format": "fdkss.structured-gameplay.details-batch", "version": 1,
            "entries": [{"expectation": str(expect_path), "journal": journal_path.name},
                        {"expectation": "second-expect.json", "trace": "second-trace.json"}],
        }), encoding="utf-8")
        batch = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                                "--details-batch", str(manifest_path), "--details-output", str(batch_path)],
                               capture_output=True, text=True, timeout=30)
        self.assertEqual(batch.returncode, 0, batch.stderr)
        (work / "batch-report.json").write_text(batch.stdout, encoding="utf-8")
        batch_receipt = json.loads(batch.stdout)
        self.assertFalse(batch_receipt["fresh_live_acceptance"])
        self.assertTrue(batch_receipt["entries"][0]["journal"]["sealed"])
        batch_replay = json.loads(batch_path.read_bytes())
        self.assertEqual(batch_replay[0], replay)
        self.assertEqual(batch_replay[1]["outcome"], "Escape")
        self.assertFalse(batch_replay[1]["isComplete"])
        self.assertEqual(batch_replay[1]["observationIdentity"]["game"], "sky2")
        meters = json.loads(subprocess.check_output(
            ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(batch_path)], timeout=30))
        (work / "batch-meter-totals.json").write_text(json.dumps(meters, indent=2) + "\n", encoding="utf-8")
        self.assertEqual(meters[0], row)
        self.assertNotEqual(meters[1]["id"], row["id"])
        self.assertEqual([meter["id"] for meter in meters], batch_receipt["details_replay"]["encounters"])
        self.assertEqual({mode: {item["Key"]: item["Value"] for item in items}
                          for mode, items in meters[1]["meters"].items()}, {
                              "PlayerDamage": {"party-leader": 9}, "EnemyDamage": {}, "PlayerTaken": {},
                              "EnemyTaken": {"training-target": 9}, "Healing": {}, "Deaths": {},
                          })
        self.check_receipt_bound_replays(work, ((json.loads(expect_path.read_bytes()), trace),
                                                (second_expect, second_trace)), meters)
        self.check_shared_journal_session(work)
        self.check_all_pinned_titles(work)
        self.check_action_outcome_replays(work)
        self.check_action_trigger_replays(work)
        self.check_combatant_replays(work)
        self.check_combat_phase_replays(work)
        self.check_barrier_absorption_replays(work)
        self.check_status_replays(work)
        self.check_move_projection(work, trace)
        self.check_death_recap(work)
        self.check_resource_projection(work, trace, row)
        self.check_sampled_daybreak_resources(work)
        self.check_sampled_nordics_hp(work)
        self.check_timed_kyoto_hp(work)
        self.check_resolved_damage(work, trace, row)
        self.check_unattributed_hp_loss(work, trace, row)

    def check_shared_journal_session(self, work):
        first, second, trace = shared_journal_inputs("sky2")
        journal = work / "shared-sky2-journal.jsonl"
        payload = journal_payload(trace, trace["events"])
        journal.write_bytes(payload + journal_trailer(payload, len(trace["events"])))
        manifest = work / "shared-sky2-manifest.json"
        entries = []
        for expectation, encounter in ((first, "local-encounter"), (second, "followup-encounter")):
            path = work / f"shared-{encounter}-expectation.json"
            path.write_text(json.dumps(expectation), encoding="utf-8")
            entries.append({"expectation": path.name, "journal": journal.name, "journal_encounter": encounter,
                            "input_sha256": {"journal": hashlib.sha256(journal.read_bytes()).hexdigest()}})
        manifest.write_text(json.dumps({"format": "fdkss.structured-gameplay.details-batch", "version": 1,
                                        "entries": entries}), encoding="utf-8")
        replay = work / "shared-sky2-replay.json"
        result = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                                 "--details-batch", str(manifest), "--details-output", str(replay)],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        (work / "shared-sky2-report.json").write_text(result.stdout, encoding="utf-8")
        report = json.loads(result.stdout)
        self.assertFalse(report["fresh_live_acceptance"])
        self.assertEqual(report["session_checks"][0]["status"], "passed")
        meters = json.loads(subprocess.check_output(
            ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(replay)], timeout=30))
        (work / "shared-sky2-meter-totals.json").write_text(json.dumps(meters, indent=2) + "\n", encoding="utf-8")
        self.assertEqual([row["id"] for row in meters], report["details_replay"]["encounters"])
        self.assertEqual([{r["Key"]: r["Value"] for r in encounter["meters"]["PlayerDamage"]} for encounter in meters],
                         [{"party-leader": 31, "other-member": 5}, {"party-leader": 9}])
        self.assertEqual([row["Value"] for row in meters[0]["meters"]["Healing"]], [4])
        self.assertEqual(meters[1]["meters"]["Healing"], [])
        self.assertEqual(meters[1]["enemies"], ["Primary Target"])

    def check_receipt_bound_replays(self, work, cases, baseline):
        builds = pinned_games()
        entries = []
        for index, (expect, trace) in enumerate(cases, 1):
            expect, trace, receipt = supported_trace(expect, trace, builds[expect["game"]])
            process = dict(receipt["process"], pid=410 + index, creation_filetime=134406431990000000)
            trace["events"][0].update(process=process, observed_at="2026-12-02T00:00:00Z")
            receipt.update(process=process, launch_requested_at="2026-12-01T23:59:58Z", observed_at="2026-12-02T00:00:00Z")
            entry = {}
            for role, value in (("expectation", expect), ("trace", trace), ("launch_receipt", receipt)):
                path = work / f"saved-{expect['game']}-{role}.json"
                path.write_text(json.dumps(value), encoding="utf-8")
                entry[role] = path.name
            entries.append(entry)

        cli = [sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py")]
        first = entries[0]
        single = [*cli, "--expect", str(work / first["expectation"]), "--trace", str(work / first["trace"]),
                  "--launch-receipt", str(work / first["launch_receipt"])]
        single_replay = work / "saved-horizon-replay.json"
        run = subprocess.run([*single, "--details-output", str(single_replay)], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertFalse(json.loads(run.stdout)["fresh_live_acceptance"])

        manifest_path = work / "saved-gameplay-batch.json"
        manifest = {"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": entries}
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        batch_replay = work / "saved-gameplay-replay.json"
        command = [*cli, "--details-batch", str(manifest_path), "--details-output"]
        run = subprocess.run([*command, str(batch_replay)], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        (work / "saved-gameplay-report.json").write_text(run.stdout, encoding="utf-8")
        self.assertFalse(report["fresh_live_acceptance"])
        replays = json.loads(batch_replay.read_bytes())
        self.assertEqual(replays[0], json.loads(single_replay.read_bytes())[0])
        meter_cli = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll")]
        meters = json.loads(subprocess.check_output([*meter_cli, str(batch_replay)], timeout=30))
        (work / "saved-gameplay-meter-totals.json").write_text(json.dumps(meters, indent=2) + "\n", encoding="utf-8")
        self.assertNotEqual(meters[0]["id"], meters[1]["id"])
        for entry, checked, replay, meter, known in zip(entries, report["entries"], replays, meters, baseline, strict=True):
            self.assertEqual(checked["launch_receipt_sha256"], hashlib.sha256((work / entry["launch_receipt"]).read_bytes()).hexdigest())
            self.assertEqual(checked["coverage"]["game_launched"]["status"], "passed")
            self.assertEqual(replay["observationIdentity"]["executableSha256"], builds[checked["game"]])
            self.assertFalse(replay["isComplete"])
            self.assertEqual(meter["meters"], known["meters"])

        # A valid receipt from the other title must never authorize a partial batch.
        crossed = deepcopy(manifest)
        crossed["entries"][0]["launch_receipt"] = entries[1]["launch_receipt"]
        invalid_manifest = work / "saved-gameplay-crossed-batch.json"
        invalid_manifest.write_text(json.dumps(crossed), encoding="utf-8")
        refused = work / "saved-gameplay-refused.json"
        rejected = subprocess.run([*cli, "--details-batch", str(invalid_manifest), "--details-output", str(refused)],
                                  capture_output=True, text=True, timeout=30)
        self.assertEqual(rejected.returncode, 1, rejected.stderr)
        self.assertFalse(refused.exists())

        # Even a matching launch receipt cannot authorize combat that predates it.
        trace_path, receipt_path = work / first["trace"], work / first["launch_receipt"]
        trace, receipt = (json.loads(path.read_bytes()) for path in (trace_path, receipt_path))
        trace["events"][0]["observed_at"] = receipt["observed_at"] = "2026-12-02T00:00:01Z"
        late_trace, late_receipt = work / "saved-late-trace.json", work / "saved-late-receipt.json"
        late_trace.write_text(json.dumps(trace), encoding="utf-8")
        late_receipt.write_text(json.dumps(receipt), encoding="utf-8")
        result = subprocess.run([*cli, "--expect", str(work / first["expectation"]), "--trace", str(late_trace),
                                 "--launch-receipt", str(late_receipt), "--details-output", str(refused)],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("timestamp regressed", result.stderr)
        self.assertFalse(refused.exists())

    def check_action_outcome_replays(self, work):
        expect, trace = inputs("action-outcomes")
        entries = []
        profiles = pinned_games()

        def add_case(game, label, expectation, events):
            identity = {"game": game, "build_sha256": profiles[game]}
            session = f"fixture-{label}"
            expectation_path = work / f"{label}-expect.json"
            expectation_path.write_bytes(encode(dict(expectation, **identity)))
            journal = work / f"{label}.jsonl"
            rows = [dict(row, seq=index, session=session) for index, row in enumerate(events)]
            payload = journal_payload(dict(trace, **identity, session=session), rows)
            journal.write_bytes(payload + journal_trailer(payload, len(rows)))
            entries.append({"expectation": expectation_path.name, "journal": journal.name})

        for game in profiles:
            add_case(game, f"{game}-outcomes", expect, trace["events"])
        outcomes_only = {key: value for key, value in expect.items() if key != "encounter_actions"}
        add_case("sky2", "sky2-outcomes-only", outcomes_only,
                 [row for row in trace["events"] if row["kind"] != "effect_applied"])
        manifest = work / "action-outcomes-batch.json"
        manifest.write_bytes(encode({"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": entries}))
        output = work / "action-outcomes-replay.json"
        exported = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                                   "--details-batch", str(manifest), "--details-output", str(output)],
                                  capture_output=True, text=True, timeout=30)
        self.assertEqual(exported.returncode, 0, exported.stderr)
        (work / "action-outcomes-report.json").write_text(exported.stdout, encoding="utf-8")
        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(output)]
        meters = json.loads(subprocess.check_output(meter, timeout=30))
        outcomes = json.loads(subprocess.check_output([*meter, "--action-outcomes"], timeout=30))
        (work / "action-outcomes-meters.json").write_bytes(encode(meters))
        (work / "action-outcomes-timeline.json").write_bytes(encode(outcomes))
        self.assertEqual(len(meters), len(profiles) + 1)
        self.assertEqual([row["id"] for row in meters], [row["id"] for row in outcomes])
        self.assertEqual([row["id"] for row in meters], json.loads(exported.stdout)["details_replay"]["encounters"])
        for index, (meter_result, outcome_result) in enumerate(zip(meters, outcomes, strict=True)):
            has_hit = index < len(profiles)
            totals = {mode: {row["Key"]: row["Value"] for row in rows}
                      for mode, rows in meter_result["meters"].items()}
            self.assertEqual(totals, {"PlayerDamage": {"hero": 7} if has_hit else {}, "EnemyDamage": {},
                                      "PlayerTaken": {}, "EnemyTaken": {"wolf": 7} if has_hit else {},
                                      "Healing": {}, "Deaths": {}})
            observed = outcome_result["outcomes"]
            expected = [(4, "arc-one", "hero", "wolf", "arc", "arc-one-first", "action-outcome-miss"),
                        (6, "counter", "wolf", "hero", "lunge", "counter-first", "action-outcome-evaded"),
                        (8 if has_hit else 7, "arc-one", "hero", "boar", "arc", "arc-one-third", "action-outcome-fully-blocked"),
                        (10 if has_hit else 9, "arc-two", "hero", "wolf", "arc", "arc-two-first", "action-outcome-immune")]
            self.assertEqual([(row["Sequence"], row["ActionId"], row["SourceId"], row["TargetId"],
                               row["MoveId"], row["RawEffectId"], row["EventStage"]) for row in observed], expected)
            self.assertTrue(all(row[field] is None for row in observed
                                for field in ("HpBefore", "HpAfter", "EffectiveAmount", "ResolvedAmount")))

    def check_action_trigger_replays(self, work):
        expect, trace = inputs("action-triggers")
        entries = []
        profiles = pinned_games()
        cases = [*((game, True) for game in profiles), ("sky2", False)]
        for game, has_damage in cases:
            identity = {"game": game, "build_sha256": profiles[game]}
            session = f"fixture-{game}-{'mixed' if has_damage else 'links-only'}-triggers"
            wanted = dict(expect, **identity)
            if not has_damage:
                wanted["encounter_actions"] = [dict(row, effects=[]) for row in expect["encounter_actions"]]
            rows = [row for row in trace["events"] if has_damage or row["kind"] != "effect_applied"]
            rows = [dict(row, seq=index, session=session) for index, row in enumerate(rows)]
            expectation = work / f"{session}-expect.json"
            expectation.write_bytes(encode(wanted))
            journal = work / f"{session}.jsonl"
            payload = journal_payload(dict(trace, **identity, session=session), rows)
            journal.write_bytes(payload + journal_trailer(payload, len(rows)))
            entries.append({"expectation": expectation.name, "journal": journal.name})
        manifest = work / "action-triggers-batch.json"
        manifest.write_bytes(encode({"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": entries}))
        output = work / "action-triggers-replay.json"
        exported = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                                   "--details-batch", str(manifest), "--details-output", str(output)],
                                  capture_output=True, text=True, timeout=30)
        self.assertEqual(exported.returncode, 0, exported.stderr)
        (work / "action-triggers-report.json").write_text(exported.stdout, encoding="utf-8")
        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(output)]
        meters = json.loads(subprocess.check_output(meter, timeout=30))
        triggers = json.loads(subprocess.check_output([*meter, "--action-triggers"], timeout=30))
        moves = json.loads(subprocess.check_output([*meter, "--moves"], timeout=30))
        for label, data in (("meters", meters), ("timeline", triggers), ("moves", moves)):
            (work / f"action-triggers-{label}.json").write_bytes(encode(data))
            self.assertEqual([row["id"] for row in data], json.loads(exported.stdout)["details_replay"]["encounters"])
        self.assertEqual(len(triggers), len(cases))
        fields = ("ActionId", "SourceId", "TargetId", "MoveId", "MoveName", "RawEffectId", "EventStage", "EffectiveAmount")
        for (_, has_damage), meter_result, timeline, groups in zip(cases, meters, triggers, moves, strict=True):
            totals = {mode: {row["Key"]: row["Value"] for row in rows} for mode, rows in meter_result["meters"].items()}
            expected = {"PlayerDamage": {"leader": 13, "ally": 5}, "EnemyDamage": {"wolf": 3},
                        "PlayerTaken": {"leader": 3}, "EnemyTaken": {"wolf": 18}, "Healing": {}, "Deaths": {}}
            self.assertEqual(totals, expected if has_damage else dict.fromkeys(expected, {}))
            self.assertEqual([tuple(row[field] for field in fields) for row in timeline["triggers"]], [
                ("assist", "ally", "wolf", "assist-strike", "Assist Strike", "arc-first", "action-trigger-assist", None),
                ("counter", "wolf", "leader", "counter-bite", "Counter Bite", "assist", "action-trigger-counter", None),
                ("stance", "leader", "leader", "follow-up-stance", None, "arc-second", "action-trigger-follow-up", None),
            ])
            if has_damage:
                for actor, name, value, actions in (("leader", "Training Arc", 13, ["arc-first", "arc-second"]),
                                                     ("ally", "Assist Strike", 5, ["assist"])):
                    row, = groups["moves"]["PlayerDamage"][actor]
                    self.assertEqual((row["Name"], row["Value"], [hit["ActionId"] for hit in row["hits"]]), (name, value, actions))

    def check_combatant_replays(self, work):
        expect, trace = inputs("combatants")
        cases = [*((game, True) for game in pinned_games()), ("sky2", False)]
        entries = []
        for game, include_hits in cases:
            identity = {"game": game, "build_sha256": pinned_games()[game]}
            session = f"fixture-{game}-{'mixed' if include_hits else 'lifecycle-only'}-combatants"
            wanted = dict(expect, **identity)
            rows = trace["events"]
            if not include_hits:
                del wanted["knockouts"]
                wanted["encounter_actions"] = [dict(row, effects=[]) for row in expect["encounter_actions"]]
                rows = [row for row in rows if row["kind"] not in ("effect_applied", "knockout_observed")]
            rows = [dict(row, seq=index, session=session) for index, row in enumerate(rows)]
            expectation = work / f"{session}-expect.json"
            expectation.write_bytes(encode(wanted))
            journal = work / f"{session}.jsonl"
            payload = journal_payload(dict(trace, **identity, session=session), rows)
            journal.write_bytes(payload + journal_trailer(payload, len(rows)))
            entries.append({"expectation": expectation.name, "journal": journal.name})
        manifest = work / "combatants-batch.json"
        manifest.write_bytes(encode({"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": entries}))
        output = work / "combatants-replay.json"
        exported = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                                  "--details-batch", str(manifest), "--details-output", str(output)],
                                  capture_output=True, text=True, timeout=30)
        self.assertEqual(exported.returncode, 0, exported.stderr)
        (work / "combatants-report.json").write_text(exported.stdout, encoding="utf-8")
        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(output)]
        meters = json.loads(subprocess.check_output(meter, timeout=30))
        teams = json.loads(subprocess.check_output([*meter, "--combatants"], timeout=30))
        (work / "combatants-meters.json").write_bytes(encode(meters))
        (work / "combatants-timeline.json").write_bytes(encode(teams))
        self.assertEqual(len(meters), len(cases))
        self.assertEqual([row["id"] for row in teams], json.loads(exported.stdout)["details_replay"]["encounters"])
        for (_, has_hits), meter_result, timeline in zip(cases, meters, teams, strict=True):
            self.assertEqual(meter_result["id"], timeline["id"])
            self.assertEqual({row["Id"]: row["Name"] for row in timeline["actors"] if row["team"] == "Enemy"},
                             dict.fromkeys(("wolf-a", "wolf-b", "wolf-c"), "Training Wolf"))
            totals = {mode: {row["Key"]: row["Value"] for row in rows} for mode, rows in meter_result["meters"].items()}
            expected = {"PlayerDamage": {"leader": 22}, "EnemyDamage": {"wolf-a": 4}, "PlayerTaken": {"leader": 4},
                        "EnemyTaken": {"wolf-a": 10, "wolf-b": 7, "wolf-c": 5}, "Healing": {}, "Deaths": {}}
            self.assertEqual(totals, expected if has_hits else dict.fromkeys(expected, {}))
            self.assertEqual([(row["Sequence"], row["TargetId"], row["EventStage"], row["SourceId"], row["EffectiveAmount"])
                              for row in timeline["transitions"]], [(7 if has_hits else 5, "wolf-a", "combatant-retired", None, None),
                                                                    (8 if has_hits else 6, "wolf-c", "combatant-joined", None, None)])

    def check_combat_phase_replays(self, work):
        expect, trace = inputs("combat-phases")
        cases = [*((game, True) for game in pinned_games()), ("sky2", False)]
        entries = []
        for game, has_hits in cases:
            identity = {"game": game, "build_sha256": pinned_games()[game]}
            session = f"fixture-{game}-{'mixed' if has_hits else 'markers-only'}-phases"
            wanted = dict(expect, **identity)
            rows = trace["events"]
            if not has_hits:
                wanted["encounter_actions"] = [dict(row, effects=[]) for row in expect["encounter_actions"]]
                wanted["combat_phases"] = [dict(row, effects=[]) for row in expect["combat_phases"]]
                rows = [row for row in rows if row["kind"] != "effect_applied"]
            rows = [dict(row, seq=index, session=session) for index, row in enumerate(rows)]
            expectation = work / f"{session}-expect.json"
            expectation.write_bytes(encode(wanted))
            journal = work / f"{session}.jsonl"
            payload = journal_payload(dict(trace, **identity, session=session), rows)
            journal.write_bytes(payload + journal_trailer(payload, len(rows)))
            entries.append({"expectation": expectation.name, "journal": journal.name})
        manifest = work / "combat-phases-batch.json"
        manifest.write_bytes(encode({"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": entries}))
        output = work / "combat-phases-replay.json"
        exported = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                                   "--details-batch", str(manifest), "--details-output", str(output)],
                                  capture_output=True, text=True, timeout=30)
        self.assertEqual(exported.returncode, 0, exported.stderr)
        (work / "combat-phases-report.json").write_text(exported.stdout, encoding="utf-8")
        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(output)]
        meters = json.loads(subprocess.check_output(meter, timeout=30))
        phases = json.loads(subprocess.check_output([*meter, "--combat-phases"], timeout=30))
        amounts = json.loads(subprocess.check_output([*meter, "--damage-amounts"], timeout=30))
        for name, rows in (("meters", meters), ("timeline", phases), ("amounts", amounts)):
            (work / f"combat-phases-{name}.json").write_bytes(encode(rows))
            self.assertEqual([row["id"] for row in rows], json.loads(exported.stdout)["details_replay"]["encounters"])
        self.assertEqual(len(meters), len(cases))
        for (_, has_hits), meter_result, timeline, damage in zip(cases, meters, phases, amounts, strict=True):
            totals = {mode: {row["Key"]: row["Value"] for row in rows} for mode, rows in meter_result["meters"].items()}
            expected = {"PlayerDamage": {"leader": 11, "ally": 9}, "EnemyDamage": {"wolf": 3}, "PlayerTaken": {"leader": 3},
                        "EnemyTaken": {"wolf": 20}, "Healing": {}, "Deaths": {}}
            self.assertEqual(totals, expected if has_hits else dict.fromkeys(expected, {}))
            self.assertEqual([(row["Sequence"], row["EventStage"], row["RawEffectId"]) for row in timeline["phases"]],
                             [(2, "combat-phase-field", "field-opening"), (5 if has_hits else 4, "combat-phase-command", "command-main"),
                              (9 if has_hits else 6, "combat-phase-field", "field-return")])
            self.assertTrue(all(row["TargetId"] == "" and all(row[field] is None for field in ("ActionId", "SourceId", "EffectiveAmount"))
                                for row in timeline["phases"]))
            self.assertEqual([(row["ActionId"], row["SourceId"], row["amounts"]["Effective"]) for row in damage["hits"]],
                             [("opening-arc", "leader", 4), ("opening-arc", "leader", 7), ("focus", "ally", 9), ("lunge", "wolf", 3)]
                             if has_hits else [])

    def check_barrier_absorption_replays(self, work):
        expect, trace = inputs("absorption")
        cases = [*((game, True) for game in pinned_games()), ("sky2", False)]
        entries = []
        for game, has_hits in cases:
            identity = {"game": game, "build_sha256": pinned_games()[game]}
            session = f"fixture-{game}-{'mixed' if has_hits else 'block-only'}-absorption"
            wanted = dict(expect, **identity)
            rows = trace["events"]
            if not has_hits:
                wanted["encounter_actions"] = [dict(row, effects=[]) for row in expect["encounter_actions"]]
                wanted["damage_absorptions"] = [row for row in expect["damage_absorptions"] if row["resolution"] == "blocked"]
                rows = [row for row in rows if row["kind"] != "effect_applied" and row.get("resolution") != "damage"]
            rows = [dict(row, seq=index, session=session) for index, row in enumerate(rows)]
            expectation = work / f"{session}-expect.json"
            expectation.write_bytes(encode(wanted))
            journal = work / f"{session}.jsonl"
            payload = journal_payload(dict(trace, **identity, session=session), rows)
            journal.write_bytes(payload + journal_trailer(payload, len(rows)))
            entries.append({"expectation": expectation.name, "journal": journal.name})
        manifest = work / "absorption-batch.json"
        manifest.write_bytes(encode({"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": entries}))
        output = work / "absorption-replay.json"
        exported = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                                   "--details-batch", str(manifest), "--details-output", str(output)],
                                  capture_output=True, text=True, timeout=30)
        self.assertEqual(exported.returncode, 0, exported.stderr)
        (work / "absorption-report.json").write_text(exported.stdout, encoding="utf-8")
        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(output)]
        meters = json.loads(subprocess.check_output(meter, timeout=30))
        barriers = json.loads(subprocess.check_output([*meter, "--resources"], timeout=30))
        amounts = json.loads(subprocess.check_output([*meter, "--damage-amounts"], timeout=30))
        for name, rows in (("meters", meters), ("timeline", barriers), ("amounts", amounts)):
            (work / f"absorption-{name}.json").write_bytes(encode(rows))
            self.assertEqual([row["id"] for row in rows], json.loads(exported.stdout)["details_replay"]["encounters"])
        self.assertEqual(len(meters), len(cases))
        for (_, has_hits), meter_result, timeline, damage in zip(cases, meters, barriers, amounts, strict=True):
            totals = {mode: {row["Key"]: row["Value"] for row in rows} for mode, rows in meter_result["meters"].items()}
            expected = {"PlayerDamage": {"leader": 8, "ally": 5}, "EnemyDamage": {}, "PlayerTaken": {},
                        "EnemyTaken": {"wolf": 8, "boar": 5}, "Healing": {}, "Deaths": {}}
            self.assertEqual(totals, expected if has_hits else dict.fromkeys(expected, {}))
            self.assertEqual([(row["ActionId"], row["RawEffectId"], row["amounts"]) for row in damage["hits"]],
                             [("arc", "arc-hit", {"Total": 14, "Effective": 8, "Overkill": 6}),
                              ("sweep", "sweep-hit", {"Total": 5, "Effective": 5, "Overkill": 0})] if has_hits else [])
            fields = ("ActionId", "SourceId", "TargetId", "RawEffectId", "Resource", "ResourceBefore", "ResourceObservedAfter", "EffectiveAmount")
            blocked = ("sweep", "ally", "boar", "guard-ward", "Barrier", 12, 0, None)
            partial = [("arc", "leader", "wolf", "outer-ward", "Barrier", 9, 4, None),
                       ("arc", "leader", "wolf", "inner-ward", "Barrier", 11, 5, None)]
            self.assertEqual([tuple(row[field] for field in fields) for row in timeline["resources"]],
                             [*partial, blocked] if has_hits else [blocked])

    def check_status_replays(self, work):
        expect, trace = inputs("status")
        profiles = pinned_games()
        entries = []
        for game, variant in [*((game, "mixed") for game in profiles), ("sky2", "status-only")]:
            identity = {"game": game, "build_sha256": profiles[game]}
            session = f"fixture-{game}-{variant}-statuses"
            expectation = dict(expect, **identity)
            rows = trace["events"]
            if variant == "status-only":
                del expectation["encounter_actions"]
                rows = [row for row in rows if row["kind"] != "effect_applied"]
            expectation_path = work / f"{session}-expect.json"
            expectation_path.write_bytes(encode(expectation))
            journal = work / f"{session}.jsonl"
            rows = [dict(row, seq=index, session=session) for index, row in enumerate(rows)]
            payload = journal_payload(dict(trace, **identity, session=session), rows)
            journal.write_bytes(payload + journal_trailer(payload, len(rows)))
            entries.append({"expectation": expectation_path.name, "journal": journal.name})
        manifest = work / "status-batch.json"
        manifest.write_bytes(encode({"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": entries}))
        output = work / "status-replay.json"
        exported = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                                   "--details-batch", str(manifest), "--details-output", str(output)],
                                  capture_output=True, text=True, timeout=30)
        self.assertEqual(exported.returncode, 0, exported.stderr)
        (work / "status-report.json").write_text(exported.stdout, encoding="utf-8")
        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(output)]
        meters = json.loads(subprocess.check_output(meter, timeout=30))
        statuses = json.loads(subprocess.check_output([*meter, "--statuses"], timeout=30))
        (work / "status-meters.json").write_bytes(encode(meters))
        (work / "status-timeline.json").write_bytes(encode(statuses))
        report = json.loads(exported.stdout)
        self.assertEqual(len(meters), len(profiles) + 1)
        self.assertEqual([row["id"] for row in meters], [row["id"] for row in statuses])
        self.assertEqual([row["id"] for row in statuses], report["details_replay"]["encounters"])
        fields = ("Sequence", "ActionId", "SourceId", "TargetId", "MoveId", "RawEffectCode", "RawEffectId", "EventStage")
        for index, (meter_result, timeline, encounter) in enumerate(zip(meters, statuses, report["entries"], strict=True)):
            self.assertEqual([row["duration_us"] for row in encounter["coverage"]["status_observed"]["lifetimes"]], [5_000_000, None])
            has_hit = index < len(profiles)
            totals = {mode: {row["Key"]: row["Value"] for row in rows} for mode, rows in meter_result["meters"].items()}
            self.assertEqual(totals, {"PlayerDamage": {}, "EnemyDamage": {"wolf": 4} if has_hit else {},
                                      "PlayerTaken": {"hero": 4} if has_hit else {}, "EnemyTaken": {}, "Healing": {}, "Deaths": {}})
            rows = timeline["statuses"]
            self.assertEqual([tuple(row[field] for field in fields) for row in rows], [
                (4, "ward-one", "hero", "hero", "ward", 23, "ward-a", "status-applied"),
                (6, "ward-two", "hero", "hero", "ward", 23, "ward-b", "status-applied"),
                (7, "ward-two", "hero", "hero", "ward", 23, "ward-a", "status-refreshed"),
                (9, "purge", "wolf", "hero", "purge", 23, "ward-a", "status-removed"),
                (10, None, None, "hero", None, 23, "ward-b", "status-refreshed"),
            ])
            self.assertTrue(all(row[field] is None for row in rows for field in ("HpBefore", "HpAfter", "EffectiveAmount")))

    def check_all_pinned_titles(self, work):
        cases = {"sky1": 7, "sky2": 11, "ysx": 13, "ysxpn": 17,
                 "daybreak1": 19, "daybreak2": 23, "kyoto": 29, "horizon": 31}
        builds = pinned_games()
        self.assertEqual(set(cases), set(builds))
        entries, expectations = [], []
        for index, (game, damage) in enumerate(cases.items(), 1):
            expect, trace, receipt = supported_trace(*inputs(game), builds[game])
            actor, ability, target = (expect[key] for key in ("actor", "ability", "target"))
            session, encounter = "shared-meter-session", "shared-meter-encounter"
            trace["session"] = receipt["session"] = session
            trace["events"][0]["process"]["pid"] = receipt["process"]["pid"] = 410 + index
            expect["action_effects"] = [{"target": target, "effect_kind": "damage", "count": 1, "amount": damage}]
            expect["gameplay_timing"] = {"max_elapsed_ms": 90_000}
            trace["combatants"] = [{"id": actor, "name": actor, "team": "Party"},
                                   {"id": target, "name": target, "team": "Enemy"}]
            trace["events"].insert(-1, {"kind": "effect_applied", "encounter": encounter, "action": "selected-action",
                                       "actor": actor, "target": target, "effect": "one-hit", "effect_kind": "damage",
                                       "hp_before": 50, "hp_after": 50 - damage})
            for seq, event in enumerate(trace["events"]):
                event.update(seq=seq, session=session)
                if seq > 0:
                    event["observed_at"] = f"2026-12-02T20:01:{seq:02d}Z"
                if "encounter" in event:
                    event["encounter"] = encounter
                if event["kind"] == "action_registered":
                    selected = (event["actor"], event["ability"], event["target"]) == (actor, ability, target)
                    event["action"] = "selected-action" if selected else "unscored-action"
            entry = {}
            for role, document in (("expectation", expect), ("trace", trace), ("launch_receipt", receipt)):
                path = work / f"all-titles-{game}-{role}.json"
                path.write_text(json.dumps(document), encoding="utf-8")
                entry[role] = path.name
            entries.append(entry)
            expectations.append((game, actor, ability, target, damage, expect["outcome"]))

        manifest = {"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": entries}
        manifest_path = work / "all-titles-batch.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        replay_path = work / "all-titles-replay.json"
        cli = [sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py")]
        run = subprocess.run([*cli, "--details-batch", str(manifest_path), "--details-output", str(replay_path)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        (work / "all-titles-report.json").write_text(run.stdout, encoding="utf-8")
        self.assertFalse(report["fresh_live_acceptance"])
        meters = json.loads(subprocess.check_output(
            ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(replay_path)], timeout=30))
        (work / "all-titles-meter-totals.json").write_text(json.dumps(meters, indent=2) + "\n", encoding="utf-8")
        replays = json.loads(replay_path.read_bytes())
        outcomes = {"win": "Victory", "loss": "Defeat", "escape": "Escape"}
        self.assertEqual(len({item["id"] for item in replays}), len(cases))
        for replay, meter, checked, case in zip(replays, meters, report["entries"], expectations, strict=True):
            game, actor, ability, target, damage, outcome = case
            self.assertEqual(checked["coverage"]["game_launched"]["status"], "passed")
            self.assertEqual(checked["coverage"]["gameplay_timing"]["status"], "passed")
            self.assertEqual(checked["encounter"], encounter)
            self.assertEqual(replay["observationIdentity"]["executableSha256"], builds[game])
            self.assertEqual(replay["observationIdentity"]["game"], game)
            self.assertEqual(replay["outcome"], outcomes[outcome])
            self.assertFalse(replay["isComplete"])
            hit, = (event for event in replay["events"] if event["kind"] == "Damage")
            self.assertEqual((hit["sourceId"], hit["moveId"], hit["targetId"], hit["effectiveAmount"], hit["actionId"]),
                             (actor, ability, target, damage, "selected-action"))
            totals = {mode: {item["Key"]: item["Value"] for item in rows} for mode, rows in meter["meters"].items()}
            self.assertEqual(totals, {"PlayerDamage": {actor: damage}, "EnemyTaken": {target: damage}, "Healing": {},
                                      "EnemyDamage": {}, "PlayerTaken": {}, "Deaths": {}})

        failed_trace = json.loads((work / entries[-1]["trace"]).read_bytes())
        effect = next(row for row in failed_trace["events"] if row["kind"] == "effect_applied")
        effect["actor"] = effect["target"]
        bad_trace = work / "all-titles-conflicting-trace.json"
        bad_trace.write_text(json.dumps(failed_trace), encoding="utf-8")
        entries[-1]["trace"] = bad_trace.name
        bad_manifest = work / "all-titles-conflicting-batch.json"
        bad_manifest.write_text(json.dumps(manifest), encoding="utf-8")
        refused = work / "all-titles-refused.json"
        failure = subprocess.run([*cli, "--details-batch", str(bad_manifest), "--details-output", str(refused)],
                                 capture_output=True, text=True, timeout=30)
        self.assertEqual(failure.returncode, 1, failure.stderr)
        self.assertEqual(json.loads(failure.stdout)["entries"][-1]["coverage"]["effect_applied"]["status"], "failed")
        self.assertFalse(refused.exists())

    def check_unattributed_hp_loss(self, work, baseline, baseline_meters):
        expect = json.loads((FIXTURES / "structured-gameplay-horizon-effects-expect.json").read_bytes())
        expect["unattributed_hp_loss"] = [
            {"target": "party-leader", "hp_before": 42, "hp_after": 0},
            {"target": "secondary-target", "hp_before": 25, "hp_after": 20},
        ]
        trace = deepcopy(baseline)
        end = trace["events"].pop()
        scope = {"kind": "hp_loss_observed", "session": end["session"], "encounter": end["encounter"]}
        trace["events"].extend([
            {**scope, "seq": 12, "loss": "unattributed-party", "target": "party-leader", "hp_before": 42, "hp_after": 0,
             "observed_at": "2026-12-02T00:00:10Z"},
            {**scope, "seq": 13, "loss": "unattributed-enemy", "target": "secondary-target", "hp_before": 25, "hp_after": 20,
             "observed_at": "2026-12-02T00:00:11Z"},
            {**end, "seq": 14, "observed_at": "2026-12-02T00:00:12Z"},
        ])
        expect_path, trace_path, replay_path = [work / f"hp-loss-{name}.json" for name in ("expect", "trace", "replay")]
        expect_path.write_text(json.dumps(expect), encoding="utf-8")
        trace_path.write_text(json.dumps(trace), encoding="utf-8")
        run = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                              "--expect", str(expect_path), "--trace", str(trace_path), "--details-output", str(replay_path)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        (work / "hp-loss-report.json").write_text(run.stdout, encoding="utf-8")
        report = json.loads(run.stdout)
        self.assertEqual([row["amount"] for row in report["coverage"]["hp_loss_observed"]["observed"]], [42, 5])

        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(replay_path)]
        [projected] = json.loads(subprocess.check_output([*meter, "--hp-loss"], timeout=30))
        (work / "hp-loss-timeline.json").write_text(json.dumps(projected, indent=2) + "\n", encoding="utf-8")
        self.assertEqual(projected["id"], baseline_meters["id"])
        losses = projected["losses"]
        self.assertEqual([(row["Sequence"], row["TargetId"], row["RawEffectId"], row["HpBefore"], row["HpAfter"], row["EffectiveAmount"])
                          for row in losses], [(12, "party-leader", "unattributed-party", 42, 0, 42),
                                               (13, "secondary-target", "unattributed-enemy", 25, 20, 5)])
        self.assertTrue(all(row[key] is None for row in losses for key in ("SourceId", "ActionId", "MoveId", "ResolvedAmount")))
        [meters] = json.loads(subprocess.check_output(meter, timeout=30))
        self.assertEqual(meters, baseline_meters)

    def check_resolved_damage(self, work, baseline, baseline_meters):
        expect = json.loads((FIXTURES / "structured-gameplay-horizon-effects-expect.json").read_bytes())
        expect["action_resolved_damage"] = [
            {"target": "training-target", "amount": 17, "resolved_amount": 17},
            {"target": "training-target", "amount": 14, "resolved_amount": 31},
            {"target": "secondary-target", "amount": 0, "resolved_amount": None},
        ]
        trace = deepcopy(baseline)
        trace["events"][4].update(hp_before=36, hp_after=19, resolved_amount=17)
        trace["events"][6].update(hp_before=19, hp_after=14, resolved_amount=3)
        trace["events"][7].update(hp_before=14, hp_after=0, resolved_amount=31)
        expect_path, trace_path, replay_path = [work / f"resolved-{name}.json" for name in ("expect", "trace", "replay")]
        expect_path.write_text(json.dumps(expect), encoding="utf-8")
        trace_path.write_text(json.dumps(trace), encoding="utf-8")
        run = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                              "--expect", str(expect_path), "--trace", str(trace_path), "--details-output", str(replay_path)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        (work / "resolved-report.json").write_text(run.stdout, encoding="utf-8")
        coverage = json.loads(run.stdout)["coverage"]["action_resolved_damage"]
        self.assertEqual([(hit["seq"], hit["amount"], hit["resolved_amount"]) for hit in coverage["observed"]],
                         [(4, 17, 17), (7, 14, 31), (8, 0, None)])

        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(replay_path)]
        [projected] = json.loads(subprocess.check_output([*meter, "--damage-amounts"], timeout=30))
        (work / "resolved-damage-amounts.json").write_text(json.dumps(projected, indent=2) + "\n", encoding="utf-8")
        self.assertEqual(projected["id"], baseline_meters["id"])
        amounts = {hit["Sequence"]: hit["amounts"] for hit in projected["hits"]}
        self.assertEqual(amounts, {
            4: {"Total": 17, "Effective": 17, "Overkill": 0},
            6: {"Total": 3, "Effective": 5, "Overkill": None},
            7: {"Total": 31, "Effective": 14, "Overkill": 17},
            8: {"Total": None, "Effective": 0, "Overkill": None},
            11: {"Total": None, "Effective": 7, "Overkill": None},
        })
        [meters] = json.loads(subprocess.check_output(meter, timeout=30))
        self.assertEqual(meters, baseline_meters)

    def check_resource_projection(self, work, baseline, baseline_meters):
        expect = json.loads((FIXTURES / "structured-gameplay-horizon-effects-expect.json").read_bytes())
        expect["action_resource_changes"] = [
            {"target": "party-leader", "resource": "EP", "before": 24, "after": 18},
            {"target": "other-member", "resource": "CP", "before": 40, "after": 48},
        ]
        trace = {**baseline, "events": baseline["events"][:-1]}
        end = baseline["events"][-1]
        scope = {"session": end["session"], "encounter": end["encounter"], "kind": "resource_changed"}
        trace["events"].extend([
            {**scope, "seq": 12, "observed_at": "2026-12-02T00:00:10Z", "action": "act-1", "actor": "party-leader",
             "target": "party-leader", "resource": "EP", "change": "ep-cost", "before": 24, "after": 18},
            {**scope, "seq": 13, "observed_at": "2026-12-02T00:00:11Z", "action": "act-2", "actor": "other-member",
             "target": "other-member", "resource": "CP", "change": "cp-cap", "before": 40, "after": 40},
            {**scope, "seq": 14, "observed_at": "2026-12-02T00:00:12Z", "action": "act-1", "actor": "party-leader",
             "target": "other-member", "resource": "CP", "change": "cp-award", "before": 40, "after": 48},
            {**end, "seq": 15, "observed_at": "2026-12-02T00:00:13Z"},
        ])
        expect_path, trace_path, replay_path = [work / f"resources-{kind}.json" for kind in ("expect", "trace", "replay")]
        expect_path.write_text(json.dumps(expect), encoding="utf-8")
        trace_path.write_text(json.dumps(trace), encoding="utf-8")
        run = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                              "--expect", str(expect_path), "--trace", str(trace_path), "--details-output", str(replay_path)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        (work / "resources-report.json").write_text(run.stdout, encoding="utf-8")
        coverage = json.loads(run.stdout)["coverage"]["resource_changed"]
        self.assertEqual([(row["change"], row["delta"]) for row in coverage["observed"]], [("ep-cost", -6), ("cp-award", 8)])

        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(replay_path)]
        [projected] = json.loads(subprocess.check_output([*meter, "--resources"], timeout=30))
        (work / "resources-timeline.json").write_text(json.dumps(projected, indent=2) + "\n", encoding="utf-8")
        self.assertEqual(projected["id"], baseline_meters["id"])
        rows = projected["resources"]
        self.assertEqual([(entry["Sequence"], entry["RawEffectId"], entry["Resource"],
                           entry["ResourceBefore"], entry["ResourceObservedAfter"], entry["EffectiveAmount"])
                          for entry in rows], [(12, "ep-cost", "EP", 24, 18, None),
                                               (13, "cp-cap", "CP", 40, 40, None),
                                               (14, "cp-award", "CP", 40, 48, None)])
        self.assertEqual([(entry["ActionId"], entry["SourceId"], entry["TargetId"], entry["MoveId"])
                          for entry in rows], [("act-1", "party-leader", "party-leader", "sweep"),
                                               ("act-2", "other-member", "other-member", "tap"),
                                               ("act-1", "party-leader", "other-member", "sweep")])
        [meters] = json.loads(subprocess.check_output(meter, timeout=30))
        self.assertEqual(meters, baseline_meters)

    def check_sampled_daybreak_resources(self, work):
        builds = pinned_games()
        windows, expected = [], {}
        for game, hp_after in (("daybreak1", 49), ("daybreak2", 46)):
            build = builds[game]
            first = dict(kind="sample", sequence=1, at_unix=300, state="present", scope=1,
                         hp=50, max_hp=60, ep=12, max_ep=20, cp=30, max_cp=100)
            next_scope = dict(first, sequence=4, at_unix=303, scope=2, hp=10, ep=20)
            rows = [
                dict(kind="start", format=PLAYER_JOURNAL, build_sha256=build, version=1),
                first, dict(first, sequence=2, at_unix=301, hp=hp_after, cp=33),
                dict(kind="sample", sequence=3, at_unix=302, state="read_failed"),
                next_scope, dict(next_scope, sequence=5, at_unix=304, ep=16),
                dict(kind="stop", sequence=5),
            ]
            fixture = work / f"{game}-resource-fixture.log"
            journal = work / f"{game}-resource-journal.jsonl"
            replay = work / f"{game}-resource-replay.json"
            fixture.write_bytes(b"".join(b"[PlayerResourceJournal] " + encode(row) for row in rows))
            record_trace(fixture, journal, f"{game}-sampled-fixture", player_samples=1)
            tool = ROOT / "tools/combat_observations.py"
            result = subprocess.run([sys.executable, str(tool), "details-replay", str(journal), str(replay)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            [window] = json.loads(replay.read_bytes())
            self.assertEqual(window["observationIdentity"]["executableSha256"], build)
            self.assertEqual(window["observationIdentity"]["game"], game)
            self.assertFalse(window["isComplete"])
            self.assertEqual(window["outcome"], "Unknown")
            windows.append(window)
            expected[window["id"]] = [
                ("selected-player-1", "HP", 50, hp_after),
                ("selected-player-1", "CP", 30, 33),
                ("selected-player-2", "EP", 20, 16),
            ]
        self.assertEqual(len(expected), 2)
        combined = work / "daybreak-sampled-windows.json"
        combined.write_text(json.dumps(windows), encoding="utf-8")
        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(combined)]
        projected = json.loads(subprocess.check_output([*meter, "--resources"], timeout=30))
        (work / "daybreak-sampled-timelines.json").write_text(json.dumps(projected, indent=2) + "\n", encoding="utf-8")
        for resource_window in projected:
            rows = resource_window["resources"]
            self.assertEqual([(r["TargetId"], r["Resource"], r["ResourceBefore"], r["ResourceObservedAfter"]) for r in rows],
                             expected[resource_window["id"]])
            self.assertTrue(all(r["ActionId"] is None and r["SourceId"] is None and r["EffectiveAmount"] is None for r in rows))
        meters = json.loads(subprocess.check_output(meter, timeout=30))
        (work / "daybreak-sampled-meter-totals.json").write_text(json.dumps(meters, indent=2) + "\n", encoding="utf-8")
        self.assertEqual([row["id"] for row in meters], list(expected))
        self.assertTrue(all(not any(row["meters"].values()) for row in meters))

    def check_sampled_nordics_hp(self, work):
        builds = pinned_games()
        windows = []
        for game, hp_after in (("ysx", 30), ("ysxpn", 35)):
            build = builds[game]
            first = dict(kind="sample", sequence=1, at_unix=300, state="present", member_id=1, character_id=1,
                         controlled=True, party_row=0, scene_count=1, scene_kind="path", scene_hex="61",
                         stored_name_hex="41", stored_name_hash=1,
                         hp_le=struct.pack("<f", 40).hex(), max_hp_le=struct.pack("<f", 60).hex())
            rows = [dict(kind="start", format=NORDICS_PARTY_JOURNAL, build_sha256=build, version=1), first,
                    dict(first, sequence=2, at_unix=301, hp_le=struct.pack("<f", hp_after).hex()),
                    dict(first, sequence=3, at_unix=302, hp_le=struct.pack("<f", 27.5).hex()),
                    dict(kind="stop", sequence=3)]
            fixture = work / f"{game}-party-fixture.log"
            journal = work / f"{game}-party-journal.jsonl"
            replay = work / f"{game}-party-replay.json"
            fixture.write_bytes(b"".join(b"[NordicsParty] " + encode(row) for row in rows))
            record_trace(fixture, journal, f"{game}-party-fixture", nordics_party=1)
            tool = ROOT / "tools/combat_observations.py"
            result = subprocess.run([sys.executable, str(tool), "details-replay", str(journal), str(replay)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            [window] = json.loads(replay.read_bytes())
            self.assertEqual(window["observationIdentity"]["executableSha256"], build)
            self.assertEqual(window["observationIdentity"]["game"], game)
            self.assertEqual(window["outcome"], "Unknown")
            self.assertFalse(window["isComplete"])
            self.assertIn("Observed changes without exact integer endpoints: 1.", window["issues"])
            windows.append(window)

        combined = work / "nordics-sampled-windows.json"
        combined.write_text(json.dumps(windows), encoding="utf-8")
        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(combined)]
        projected = json.loads(subprocess.check_output([*meter, "--resources"], timeout=30))
        (work / "nordics-sampled-timelines.json").write_text(json.dumps(projected, indent=2) + "\n", encoding="utf-8")
        observed = []
        for projection in projected:
            [row] = projection["resources"]
            observed.append((row["TargetId"], row["Resource"], row["ResourceBefore"], row["ResourceObservedAfter"]))
            self.assertEqual((row["ActionId"], row["SourceId"], row["EffectiveAmount"]), (None, None, None))
        self.assertEqual(observed, [("party-member-1", "HP", 40, 30), ("party-member-1", "HP", 40, 35)])
        meters = json.loads(subprocess.check_output(meter, timeout=30))
        (work / "nordics-sampled-meter-totals.json").write_text(json.dumps(meters, indent=2) + "\n", encoding="utf-8")
        self.assertEqual([row["id"] for row in meters], [window["id"] for window in windows])
        self.assertTrue(all(not any(row["meters"].values()) for row in meters))

    def check_timed_kyoto_hp(self, work):
        journal, timing = kyoto_hp_recording(work)
        timing_file, replay = work / "kyoto-timing.json", work / "kyoto-replay.json"
        timing_file.write_text(json.dumps(timing), encoding="utf-8")
        cli = [sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"), "--timed-hp-replay", str(journal)]
        withheld = work / "kyoto-withheld.json"
        run = subprocess.run([*cli, "--details-output", str(withheld)], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertFalse(withheld.exists())
        run = subprocess.run([*cli, "--resource-timing", str(timing_file), "--details-output", str(replay)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        (work / "kyoto-timed-hp-report.json").write_text(run.stdout, encoding="utf-8")
        report = json.loads(run.stdout)
        self.assertFalse(report["fresh_live_acceptance"])
        self.assertEqual(report["changes"], 2)

        meter = ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(replay)]
        [projected] = json.loads(subprocess.check_output([*meter, "--resources"], timeout=30))
        (work / "kyoto-timed-hp-timeline.json").write_text(json.dumps(projected, indent=2) + "\n", encoding="utf-8")
        self.assertEqual(projected["id"], report["window_id"])
        self.assertEqual([(r["Sequence"], r["TargetId"], r["ResourceBefore"], r["ResourceObservedAfter"])
                          for r in projected["resources"]],
                         [(4, "selected-player-1", 16777217, 16777216), (8, "selected-player-2", 19, 19)])
        self.assertTrue(all(r["ActionId"] is None and r["SourceId"] is None and r["EffectiveAmount"] is None
                            for r in projected["resources"]))
        [meters] = json.loads(subprocess.check_output(meter, timeout=30))
        (work / "kyoto-timed-hp-meter-totals.json").write_text(json.dumps(meters, indent=2) + "\n", encoding="utf-8")
        self.assertFalse(any(meters["meters"].values()))

    def check_move_projection(self, work, trace):
        trace = deepcopy(trace)
        expect = json.loads((FIXTURES / "structured-gameplay-horizon-effects-expect.json").read_bytes())
        expect["ability_name"] = "Training Sweep"
        trace["events"][3]["ability_name"] = "Training Sweep"
        end = trace["events"].pop()
        action = {"session": trace["session"], "encounter": end["encounter"],
                  "actor": "party-leader", "target": "secondary-target"}
        trace["events"].extend([
            {**action, "seq": 12, "kind": "action_registered", "action": "unnamed-sweep", "ability": "sweep",
             "observed_at": "2026-12-02T00:00:10Z"},
            {**action, "seq": 13, "kind": "effect_applied", "action": "unnamed-sweep", "effect": "unnamed-result",
             "effect_kind": "damage", "hp_before": 25, "hp_after": 19, "observed_at": "2026-12-02T00:00:11Z"},
            {**action, "seq": 14, "kind": "action_registered", "action": "second-sweep", "ability": "sweep",
             "ability_name": "Training Sweep", "observed_at": "2026-12-02T00:00:12Z"},
            {**action, "seq": 15, "kind": "effect_applied", "action": "second-sweep", "effect": "second-result",
             "effect_kind": "damage", "hp_before": 19, "hp_after": 16, "observed_at": "2026-12-02T00:00:13Z"},
            {**end, "seq": 16, "observed_at": "2026-12-02T00:00:14Z"},
        ])
        expect_path, trace_path, replay_path = [work / name for name in
                                               ("moves-expect.json", "moves-trace.json", "moves-replay.json")]
        expect_path.write_text(json.dumps(expect), encoding="utf-8")
        trace_path.write_text(json.dumps(trace), encoding="utf-8")
        report = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                                 "--expect", str(expect_path), "--trace", str(trace_path),
                                 "--details-output", str(replay_path)], capture_output=True, text=True, timeout=30)
        self.assertEqual(report.returncode, 0, report.stderr)
        (work / "moves-report.json").write_text(report.stdout, encoding="utf-8")
        [projected] = json.loads(subprocess.check_output(
            ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(replay_path), "--moves"], timeout=30))
        (work / "move-groups.json").write_text(json.dumps(projected, indent=2) + "\n", encoding="utf-8")
        groups = projected["moves"]
        named, unresolved = groups["PlayerDamage"]["party-leader"]
        self.assertEqual((named["Name"], named["Value"], named["damageClass"]), ("Training Sweep", 34, "Unknown"))
        self.assertEqual([hit["Sequence"] for hit in named["hits"]], [4, 7, 8, 15])
        self.assertEqual([hit["ActionId"] for hit in named["hits"]], ["act-1"] * 3 + ["second-sweep"])
        self.assertTrue(all(hit["MoveNameProvenance"] == "structured-action-registration" for hit in named["hits"]))
        self.assertEqual((unresolved["Key"], unresolved["Value"]), ("result:13", 6))
        self.assertEqual(unresolved["hits"], [{"Sequence": 13, "ActionId": "unnamed-sweep", "MoveId": "sweep",
                                              "MoveName": None, "MoveNameProvenance": None, "DamageClassProvenance": None}])
        self.assertEqual(groups["Healing"]["party-leader"][0]["Value"], 4)
        self.assertEqual([entry["Value"] for entry in groups["EnemyTaken"]["secondary-target"]], [6, 3])
        self.check_class_projection(work, expect, trace, projected)

    def check_class_projection(self, work, expect, trace, baseline):
        expect["action_damage_classes"] = [
            {"target": "training-target", "amount": 17, "damage_class": "physical"},
            {"target": "training-target", "amount": 14, "damage_class": "arts"},
            {"target": "secondary-target", "amount": 0, "damage_class": "unknown"},
        ]
        for seq, damage_class in ((4, "physical"), (7, "arts"), (15, "other")):
            trace["events"][seq].update(damage_class=damage_class, damage_class_provenance=f"fixture:{damage_class}")
        expect_path, trace_path, replay_path = [work / f"classes-{kind}.json" for kind in ("expect", "trace", "replay")]
        expect_path.write_text(json.dumps(expect), encoding="utf-8")
        trace_path.write_text(json.dumps(trace), encoding="utf-8")
        run = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                              "--expect", str(expect_path), "--trace", str(trace_path), "--details-output", str(replay_path)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        (work / "classes-report.json").write_text(run.stdout, encoding="utf-8")
        coverage = json.loads(run.stdout)["coverage"]["action_damage_classes"]
        self.assertEqual([row["seq"] for row in coverage["observed"]], [4, 7, 8])
        self.assertEqual([row["provenance"] for row in coverage["observed"]], ["fixture:physical", "fixture:arts", None])

        [projected] = json.loads(subprocess.check_output(
            ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(replay_path), "--moves"], timeout=30))
        (work / "classes-move-groups.json").write_text(json.dumps(projected, indent=2) + "\n", encoding="utf-8")
        self.assertEqual(projected["id"], baseline["id"])
        groups = projected["moves"]["PlayerDamage"]["party-leader"]
        named = {group["damageClass"]: group for group in groups if group["Name"] == "Training Sweep"}
        self.assertEqual(len(named), 4)
        self.assertEqual({key: (group["Value"], [(hit["Sequence"], hit["DamageClassProvenance"]) for hit in group["hits"]])
                          for key, group in named.items()}, {
                              "Physical": (17, [(4, "fixture:physical")]), "Arts": (14, [(7, "fixture:arts")]),
                              "Other": (3, [(15, "fixture:other")]), "Unknown": (0, [(8, None)]),
                          })
        self.assertEqual(next(group for group in groups if group["Key"] == "result:13")["damageClass"], "Unknown")
        for mode, rows in baseline["moves"].items():
            self.assertEqual({key: sum(group["Value"] for group in groups) for key, groups in rows.items()},
                             {key: sum(group["Value"] for group in groups) for key, groups in projected["moves"][mode].items()})

    def check_death_recap(self, work):
        expect = json.loads((FIXTURES / "structured-gameplay-horizon-effects-expect.json").read_bytes())
        trace = json.loads((FIXTURES / "structured-gameplay-horizon-effects-trace.json").read_bytes())
        trace["combatants"].append({"id": "support-member", "name": "Support Member", "team": "Party"})
        trace["events"][3]["ability_name"] = "Training Sweep"
        end = trace["events"].pop()
        scope = {"session": trace["session"], "encounter": end["encounter"], "actor": "training-target"}
        first = {**scope, "action": "knockout-attack", "target": "party-leader"}
        incidental = {**scope, "action": "another-attack", "target": "other-member"}
        revive = {**scope, "actor": "support-member", "action": "revive-leader", "target": "party-leader"}
        second = {**first, "action": "return-attack"}
        trace["events"].extend([
            {**first, "seq": 10, "kind": "action_registered", "ability": "counterattack",
             "observed_at": "2026-12-02T00:00:08Z"},
            {**first, "seq": 11, "kind": "effect_applied", "effect": "leader-zero", "effect_kind": "damage",
             "hp_before": 49, "hp_after": 0, "observed_at": "2026-12-02T00:00:09Z"},
            {**first, "seq": 12, "kind": "knockout_observed", "knockout": "leader-ko",
             "observed_at": "2026-12-02T00:00:10Z"},
            {**incidental, "seq": 13, "kind": "action_registered", "ability": "counterattack",
             "observed_at": "2026-12-02T00:00:11Z"},
            {**incidental, "seq": 14, "kind": "effect_applied", "effect": "member-zero", "effect_kind": "damage",
             "hp_before": 8, "hp_after": 0, "observed_at": "2026-12-02T00:00:12Z"},
            {**revive, "seq": 15, "kind": "action_registered", "ability": "restore",
             "ability_name": "Restore", "observed_at": "2026-12-02T00:00:13Z"},
            {**revive, "seq": 16, "kind": "revival_observed", "revival": "raise-leader",
             "observed_at": "2026-12-02T00:00:14Z"},
            {**revive, "seq": 17, "kind": "effect_applied", "effect": "raise-heal", "effect_kind": "healing",
             "hp_before": 0, "hp_after": 20, "observed_at": "2026-12-02T00:00:14Z"},
            {**second, "seq": 18, "kind": "action_registered", "ability": "counterattack",
             "observed_at": "2026-12-02T00:00:15Z"},
            {**second, "seq": 19, "kind": "effect_applied", "effect": "leader-zero-again", "effect_kind": "damage",
             "hp_before": 20, "hp_after": 0, "observed_at": "2026-12-02T00:00:16Z"},
            {**second, "seq": 20, "kind": "knockout_observed", "knockout": "leader-ko-again",
             "observed_at": "2026-12-02T00:00:16Z"},
            {**end, "seq": 21, "outcome": "escape", "observed_at": "2026-12-02T00:00:17Z"},
        ])
        expect["outcome"] = "escape"
        expect["knockouts"] = [
            {"target": "party-leader", "actor": "training-target", "action": "knockout-attack"},
            {"target": "party-leader", "actor": "training-target", "action": "return-attack"},
        ]
        expect["revivals"] = [{"target": "party-leader", "actor": "support-member", "action": "revive-leader",
                               "after_knockouts": 1}]
        expect_path, trace_path, replay_path = [work / name for name in
                                               ("recap-expect.json", "recap-trace.json", "recap-replay.json")]
        expect_path.write_text(json.dumps(expect), encoding="utf-8")
        trace_path.write_text(json.dumps(trace), encoding="utf-8")
        report = subprocess.run([sys.executable, str(ROOT / "tools/structured_gameplay_acceptance.py"),
                                 "--expect", str(expect_path), "--trace", str(trace_path),
                                 "--details-output", str(replay_path)], capture_output=True, text=True, timeout=30)
        self.assertEqual(report.returncode, 0, report.stderr)
        (work / "recap-report.json").write_text(report.stdout, encoding="utf-8")
        [replay] = json.loads(replay_path.read_bytes())
        self.assertEqual(replay["outcome"], "Escape")
        self.assertFalse(replay["isComplete"])
        transitions = [row for row in replay["events"] if row["kind"] in ("Knockout", "Revival")]
        self.assertEqual([(row["sequence"], row["rawEffectId"]) for row in transitions],
                         [(12, "leader-ko"), (16, "raise-leader"), (20, "leader-ko-again")])
        [projected] = json.loads(subprocess.check_output(
            ["dotnet", str(work / "bin/Release/net9.0/MeterChecks.dll"), str(replay_path), "--recaps"], timeout=30))
        (work / "death-recaps.json").write_text(json.dumps(projected, indent=2) + "\n", encoding="utf-8")
        self.assertEqual(projected["deaths"], [{"Key": "party-leader", "Value": 2}])
        first_recap, second_recap = projected["recaps"]
        self.assertEqual([(recap["Sequence"], recap["TargetId"]) for recap in projected["recaps"]],
                         [(12, "party-leader"), (20, "party-leader")])
        timeline = first_recap["timeline"]
        self.assertEqual([row["Sequence"] for row in timeline], [9, 10, 11, 12])
        self.assertTrue(all(row["TargetId"] == "party-leader" for row in timeline))
        self.assertEqual(timeline[0]["MoveName"], "Training Sweep")
        self.assertEqual(timeline[-2]["EffectiveAmount"], 49)
        self.assertEqual(timeline[-1], {"Sequence": 12, "ActionId": "knockout-attack",
                                       "SourceId": "training-target", "TargetId": "party-leader",
                                       "MoveName": None, "kind": "Knockout", "EffectiveAmount": None})
        timeline = second_recap["timeline"]
        self.assertEqual([row["Sequence"] for row in timeline], [9, 10, 11, 12, 15, 16, 17, 18, 19, 20])
        self.assertEqual(timeline[5], {"Sequence": 16, "ActionId": "revive-leader", "SourceId": "support-member",
                                      "TargetId": "party-leader", "MoveName": "Restore", "kind": "Revival",
                                      "EffectiveAmount": None})
        self.assertEqual((timeline[6]["kind"], timeline[6]["EffectiveAmount"]), ("Healing", 20))
        self.assertEqual((timeline[-1]["kind"], timeline[-1]["ActionId"]), ("Knockout", "return-attack"))


if __name__ == "__main__":
    unittest.main()
