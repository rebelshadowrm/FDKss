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
from structured_gameplay_acceptance import (
    archived_launch_result, check_fixture_matrix, details_encounter, evaluate, evaluate_combat_corpus, evaluate_combat_log,
    evaluate_details_batch,
    evaluate_daybreak_quartz_party, evaluate_daybreak_quartz_preset, evaluate_daybreak_quartz_suggestion, evaluate_quartz_export,
    evaluate_horizon_quartz_party, evaluate_horizon_quartz_preset, evaluate_horizon_quartz_suggestion,
    evaluate_quartz_party_suggestion,
    evaluate_quartz_party_preflight, evaluate_quartz_party_route, evaluate_quartz_route,
    evaluate_saved_quartz_comparison, evaluate_timed_hp_replay, evaluate_trace_journal, read_document, read_trace_journal,
    evaluate_xipha_quartz_exchange, evaluate_xipha_quartz_preflight, plan_xipha_forward, seal_gameplay_journal,
)
from combat_observation_log import export_journal_replay
from daybreak_quartz_planner import plan_additions, plan_indexed_additions, plan_shared_additions
from quartz_loadout import LAYOUTS, compare_saved_loadouts, plan_preset, plan_quartz_party
from quartz_route_tests import ELEMENTS, captured_route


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


def xipha_catalog_fixture(catalog):
    for row in catalog["quartz"]:
        row.setdefault("line_restriction", {"status": "passed", "allowed_lines": ["weapon", "shield", "drive", "extra"]})
    return catalog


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


def kyoto_hp_recording(root):
    build = pinned_games()["kyoto"]
    sources = {"activity": "wave_battle", "resources": "player_health", "action_attribution": False}
    start = {"kind": "start", "format": "fdkss.combat-observation-journal", "version": 1,
             "build_sha256": build, "sources": sources}

    def health(order, sequence, scope, current, maximum, **delta):
        return {"kind": "resources", "basis": "player_health", "order": order, "sequence": sequence,
                "state": "present", "scope": scope, "subject": "selected_character",
                "values": {"hp": {"current": current, "maximum": maximum, **delta}}}

    rows = [
        start,
        {"kind": "activity", "basis": "wave_battle", "order": 1, "sequence": 1, "state": "inactive"},
        health(2, 1, 1, 16777217, 16777219),
        {"kind": "activity", "basis": "wave_battle", "order": 3, "sequence": 2, "state": "active",
         "window_id": 1, "boundary": "observed_start"},
        health(4, 2, 1, 16777216, 16777219, delta=-1),
        {"kind": "resources", "basis": "player_health", "order": 5, "sequence": 3, "state": "read_failed"},
        {"kind": "activity", "basis": "wave_battle", "order": 6, "sequence": 3, "state": "inactive",
         "window_id": 1, "boundary": "observed_end"},
        health(7, 4, 2, 19, 21),
        health(8, 5, 2, 19, 22, delta=0),
        {"kind": "stop", "records": 8},
    ]
    log = root / "kyoto-fixture.log"
    journal = root / "kyoto-sealed.jsonl"
    log.write_bytes(b"".join(b"[CombatObservation] " + json.dumps(row).encode() + b"\n" for row in rows))
    export_journal_replay(log, journal)
    footer = json.loads(journal.read_bytes().splitlines()[-1])
    timing = {"format": "fdkss.structured-gameplay.resource-timing", "version": 1, "game": "kyoto",
              "build_sha256": build, "session": "kyoto-timed-fixture", "origin": "fixture",
              "journal_sha256": footer["sha256"], "samples": [
                  {"order": 2, "observed_at": "2026-12-02T20:00:01.1Z"},
                  {"order": 4, "observed_at": "2026-12-02T14:00:01.2-06:00"},
                  {"order": 5, "observed_at": "2026-12-02T20:00:01.3Z"},
                  {"order": 7, "observed_at": "2026-12-02T20:00:02Z"},
                  {"order": 8, "observed_at": "2026-12-02T20:00:02Z"},
              ]}
    return journal, timing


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


def quartz_application_inputs(game):
    layout = LAYOUTS[game]
    expect, trace, receipt = supported_trace(*inputs(game), layout.build)
    initial_items = [4340, 3960] + [0] * (layout.slots - 2)
    final_items = [0, 3960] + [0] * (layout.slots - 2)
    expect["quartz_application"] = {"preset": "empty-first"}
    for point, items, count in (("before", initial_items, 1), ("after", final_items, 2)):
        expect["quartz_application"][point] = dict(
            char_id=0, slots=[dict(item_id=item, level=1) for item in items],
            stock={"4340": count}, acquisition_marks={"4340": False})
    _, captures = captured_route()
    for capture, at in zip(captures[:2], ("2026-12-02T20:00:04Z", "2026-12-02T20:00:06Z")):
        capture.update(game=game, build_sha256=layout.build, session=trace["session"],
                       save=expect["save"], process=receipt["process"].copy(), observed_at=at)
        capture["slots"] = capture["slots"][:layout.slots]
        capture["inventory"][0]["acquisition_mark"] = False
    loaded = next(row for row in trace["events"] if row["kind"] == "scenario_loaded")
    loaded["observed_at"] = "2026-12-02T20:00:03Z"
    trace["events"].append(dict(kind="quartz_preset_applied", seq=trace["events"][-1]["seq"] + 1,
                                 session=trace["session"], save=expect["save"], preset="empty-first",
                                 operation="apply-01", observed_at="2026-12-02T20:00:05Z"))
    return expect, trace, receipt, captures[:2]


def bind_quartz_captures(trace, captures):
    applied = trace["events"][-1]
    result = []
    for point, capture in zip(("before", "after"), captures, strict=True):
        digest = hashlib.sha256(json.dumps(capture).encode("utf-8")).hexdigest()
        applied[f"{point}_sha256"] = digest
        result.append((capture, digest))
    return result


def loadouts_scope_inputs(expect, trace):
    expect, trace = deepcopy(expect), deepcopy(trace)
    for field in ("field", "actor", "ability", "target", "outcome", "quartz_loadout"):
        expect.pop(field, None)
    expect["scenario_scope"] = trace["scenario_scope"] = "loadouts"
    trace["events"] = [dict(row, seq=index) for index, row in enumerate(
        row for row in trace["events"] if row["kind"] in ("game_launched", "scenario_loaded", "quartz_preset_applied"))]
    return expect, trace


def pin_authored_preset(expect, trace, preset):
    digest = hashlib.sha256(json.dumps(preset).encode("utf-8")).hexdigest()
    expect["quartz_application"]["preset_sha256"] = digest
    trace["events"][-1]["preset_sha256"] = digest
    return preset, digest


def quartz_party_inputs(game, *, receiver_slot=0, transfer_stock=1, swap=False, stack_counts=None):
    expect, trace, receipt, captures = quartz_application_inputs(game)
    slots = LAYOUTS[game].slots
    initial, final = {"0": 4340, "1": 4330}, {"0": 4330 if swap else 0, "1": 4340}
    stock_before = dict(stack_counts) if stack_counts is not None else {"4330": 2, "4340": transfer_stock}
    stock_after = stock_before.copy()
    if not swap:
        stock_after["4330"] += 1
    application = {"preset": "transfer-quartz", "before": {"stock": stock_before.copy()},
                   "after": {"stock": stock_after.copy()}, "members": {}}
    expect["quartz_application"] = application
    presets, recorded = {}, {}
    for member in initial:
        index = 0 if member == "0" else receiver_slot
        want_before = [{"item_id": initial[member] if slot == index else 0, "level": 1} for slot in range(slots)]
        want_after = [{"item_id": final[member] if slot == index else 0, "level": 1} for slot in range(slots)]
        base = dict(captures[0], char_id=int(member),
                    slots=[dict(slot, index=index) for index, slot in enumerate(want_before)])
        preset = plan_preset(base, [f"{index}={final[member]}"], {4330: "Spare Quartz", 4340: "Training Quartz"})
        digest = hashlib.sha256(json.dumps(preset).encode("utf-8")).hexdigest()
        presets[member], recorded[member] = (preset, digest), digest
        application["members"][member] = {"before": want_before, "after": want_after, "preset_sha256": digest}
    party = []
    for point, capture, stock in zip(("before", "after"), captures, (stock_before, stock_after), strict=True):
        phase = {key: capture[key] for key in ("version", "game", "build_sha256", "atomic", "save", "session", "process", "observed_at")}
        phase.update(format="fdkss.quartz-party-capture",
                     members={member: [dict(slot, index=index) for index, slot in enumerate(loadout[point])]
                              for member, loadout in application["members"].items()},
                     inventory=[{"item_id": int(item), "count": count} for item, count in stock.items()])
        party.append(phase)
    trace["events"][-1].update(preset="transfer-quartz", member_preset_sha256=recorded)
    return expect, trace, receipt, party, presets


def saved_quartz_comparison_fixture(game, *, ambiguous=False, transfer=False, added_stock=0):
    import zstandard

    size, header, map_offset, stock_offset = {
        "sky1": (0x1f4008, (5, 2), 0x4140c, 0x11671c), "sky2": (0x20bd50, (2, 2), 0x5140c, 0x128a44),
    }[game]
    layout = LAYOUTS[game]

    def pack(after):
        data = bytearray(size)
        struct.pack_into("<II", data, 0, *header)
        data[map_offset:map_offset + 7] = b"field-a"
        characters = [5, 8, 12] if after or not ambiguous else [5, 8, 8, 12]
        for index in range(100):
            slot = layout.records - 8 + index * layout.stride
            character = characters[index] if index < len(characters) else 65535
            struct.pack_into("<I", data, slot, character)
            if character == 5:
                struct.pack_into("<I", data, slot + 0x22c, 3900 if after else 0)
            elif character == 8:
                if transfer and not after:
                    struct.pack_into("<I", data, slot + 0x22c, 3900)
                struct.pack_into("<I", data, slot + 0x22c + 4 * layout.slots, 2 if after else 1)
        count = (1 if after and not transfer else 2) + (added_stock if after else 0)
        mark = 0x10000 if after else 0
        struct.pack_into("<I", data, stock_offset + 4 * 3900, count | mark)
        crc = zlib.crc32(memoryview(data)[12:], (len(data) - 12) ^ 0xffffffff) ^ 0xffffffff
        struct.pack_into("<I", data, 8, crc)
        frame = zstandard.ZstdCompressor().compress(data)
        if game == "sky1":
            return frame
        end = 40 + len(frame)
        return struct.pack("<5Q", 40, len(frame), end, 4, end + 4) + frame + b"img!tail"

    before, after = pack(False), pack(True)
    expect, _ = inputs()
    del expect["quartz_loadout"]
    expect.update(game=game, build_sha256=layout.build)
    expect["sky_saved_quartz_comparison"] = {
        "before_sha256": hashlib.sha256(before).hexdigest(), "after_sha256": hashlib.sha256(after).hexdigest(),
        "characters": {"5": [{"index": 0, "before_item": 0, "after_item": 3900, "before_level": 0, "after_level": 0}],
                       "8": [{"index": 0, "before_item": 0, "after_item": 0, "before_level": 1, "after_level": 2}]},
        "stock": {"3900": {"before": {"count": 2, "acquisition_mark": False},
                           "after": {"count": (2 if transfer else 1) + added_stock, "acquisition_mark": True}}},
    }
    if transfer:
        check = expect["sky_saved_quartz_comparison"]
        check["characters"]["8"][0]["before_item"] = 3900
    return expect, compare_saved_loadouts(before, after, game, stock_ids=(3900,))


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

    def test_damage_absorption_verifies_exact_attempts_and_keeps_resolved_hp_distinct(self):
        expect, trace = inputs("absorption")
        key = "damage_absorbed"
        result = evaluate(expect, trace)
        self.assertEqual(result["status"], "passed")
        changes = result["coverage"][key]["observed"]
        self.assertEqual([(row["attempt"], row["absorbed"]) for row in changes],
                         [("arc-impact", 5), ("arc-impact", 6), ("sweep-guarded", 12)])
        replay = details_encounter(trace, result)
        hit, = [row for row in replay["events"] if row.get("rawEffectId") == "arc-hit"]
        self.assertEqual((hit["effectiveAmount"], hit["resolvedAmount"]), (8, 14))
        barrier_rows = [row for row in replay["events"] if row.get("resource") == "Barrier"]
        self.assertEqual(len(barrier_rows), 3)
        self.assertTrue(all(row["kind"] == "ResourceChange" and "effectiveAmount" not in row for row in barrier_rows))

        for seq, values in ((6, {"resolved_amount": 15}), (6, {"resolved_amount": 7}),
                            (8, {"attempt": "sweep-landed"}), (5, {"barrier": "outer-ward"}),
                            (5, {"target": "boar"}), (5, {"encounter": "other-fight"})):
            with self.subTest(seq=seq, values=values):
                wrong = deepcopy(trace)
                wrong["events"][seq].update(values)
                report = evaluate(expect, wrong)["coverage"]
                self.assertEqual(report["encounter_actions"]["status"], "passed")
                self.assertEqual(report[key]["status"], "failed")
        wrong = deepcopy(trace)
        wrong_expectation = deepcopy(expect)
        wrong["events"][8]["after"] = wrong_expectation["damage_absorptions"][2]["after"] = 1
        self.assertEqual(evaluate(wrong_expectation, wrong)["coverage"][key]["status"], "failed")

        for seq, field in ((6, "resolved_amount"), (5, "observed_at")):
            missing = deepcopy(trace)
            del missing["events"][seq][field]
            self.assertEqual(evaluate(expect, missing)["coverage"][key]["status"], "unavailable")
        prefix = dict(trace, events=trace["events"][:5])
        self.assertEqual(evaluate_trace_journal(expect, prefix, {"sealed": False})["coverage"][key]["status"], "unavailable")
        wrong_prefix = deepcopy(prefix)
        wrong_prefix["events"][4]["after"] = 3
        self.assertEqual(evaluate_trace_journal(expect, wrong_prefix, {"sealed": False})["coverage"][key]["status"], "failed")
        unavailable = {**trace, "unavailable": {key: "barrier stream is not available"}, "events": [
            dict(row, seq=index) for index, row in enumerate(row for row in trace["events"] if row["kind"] != key)]}
        self.assertEqual(evaluate(expect, unavailable)["coverage"][key]["status"], "unavailable")
        self.assertEqual(evaluate(expect, dict(unavailable, unavailable={}))["coverage"][key]["status"], "failed")

    def test_combat_streams_check_source_ordinals_without_changing_the_replay(self):
        expect, trace = inputs("combat-streams")
        key = "combat_streams"
        accepted = evaluate(expect, trace)
        self.assertEqual(accepted["status"], "passed")
        streams = accepted["coverage"][key]["streams"]
        self.assertEqual({name: row["records_with_source_sequence"] for name, row in streams.items()},
                         {"actions": 3, "hp": 4, "phases": 2, "knockouts": 0})
        baseline_expect = {field: value for field, value in expect.items() if field != key}
        baseline_trace = dict(trace, events=[{field: value for field, value in row.items()
                                             if field not in ("source_cursors", "source_sequence")} for row in trace["events"]])
        self.assertEqual(details_encounter(trace, accepted), details_encounter(baseline_trace, evaluate(baseline_expect, baseline_trace)))

        for seq, patch in ((7, {"ordinal": 212}), (7, {"ordinal": 210}),
                           (7, {"epoch": "hp-restarted"}), (7, {"stream": "actions"})):
            with self.subTest(seq=seq, patch=patch):
                broken = deepcopy(trace)
                broken["events"][seq]["source_sequence"].update(patch)
                report = evaluate(expect, broken)["coverage"]
                self.assertEqual(report[key]["status"], "failed")
                self.assertEqual(report["encounter_actions"]["status"], "passed")
                self.assertEqual(report["combat_phase_changed"]["status"], "passed")

        missing = deepcopy(trace)
        del missing["events"][7]["source_sequence"]
        result = evaluate(expect, missing)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["coverage"][key]["streams"]["hp"]["missing_sequences"], [7])
        missing["events"][-1]["source_cursors"]["hp"]["ordinal"] = 214
        self.assertEqual(evaluate(expect, missing)["coverage"][key]["streams"]["hp"]["status"], "failed")
        missing_end = deepcopy(trace)
        del missing_end["events"][-1]["source_cursors"]["knockouts"]
        self.assertEqual(evaluate(expect, missing_end)["coverage"][key]["streams"]["knockouts"]["status"], "unavailable")

        unavailable = {**trace, "unavailable": {"effect_applied": "source effect stream absent"}, "events": [
            dict(row, seq=index) for index, row in enumerate(row for row in trace["events"] if row["kind"] != "effect_applied")]}
        self.assertEqual(evaluate(expect, unavailable)["coverage"][key]["streams"]["hp"]["status"], "unavailable")
        prefix = dict(trace, events=trace["events"][:9])
        self.assertEqual(evaluate_trace_journal(expect, prefix, {"sealed": False})["coverage"][key]["status"], "unavailable")
        broken = deepcopy(prefix)
        broken["events"][7]["source_sequence"]["ordinal"] = 214
        self.assertEqual(evaluate_trace_journal(expect, broken, {"sealed": False})["coverage"][key]["status"], "failed")
        with self.assertRaisesRegex(ValueError, "independent stream expectation"):
            evaluate(baseline_expect, trace)

    def test_combat_phases_preserve_action_links_when_effect_impact_crosses_boundary(self):
        expect, trace = inputs("combat-phases")
        key = "combat_phase_changed"
        result = evaluate(expect, trace)
        self.assertEqual(result["status"], "passed")
        phases = result["coverage"][key]["observed"]
        self.assertEqual([row["registrations"] for row in phases], [[1], [2], [3]])
        self.assertEqual([row["observed_effective_hp"]["damage"] for row in phases], [4, 16, 3])
        self.assertEqual(phases[1]["effects"][0], {"registration": 1, "ordinal": 2, "seq": 7})
        replay = details_encounter(trace, result)
        carried, = [row for row in replay["events"] if row.get("rawEffectId") == "carried-hit"]
        self.assertEqual((carried["actionId"], carried["sourceId"], carried["effectiveAmount"]), ("opening-arc", "leader", 7))

        moved = deepcopy(trace)
        moved["events"].insert(5, moved["events"].pop(7))
        for seq, row in enumerate(moved["events"]):
            row["seq"] = seq
            if "observed_at" in row:
                row["observed_at"] = f"2026-12-03T00:00:{seq:02d}Z"
        wrong = evaluate(expect, moved)["coverage"]
        self.assertEqual(wrong["encounter_actions"]["status"], "passed")
        self.assertEqual(wrong[key]["status"], "failed")

        for seq, patch in ((5, {"phase": {"id": "field-opening", "mode": "command"}}),
                           (5, {"phase": {"id": "command-main", "mode": "field"}}),
                           (5, {"encounter": "other-fight"}), (9, {"observed_at": "2026-12-03T00:00:03Z"})):
            with self.subTest(seq=seq, patch=patch):
                wrong = deepcopy(trace)
                wrong["events"][seq].update(patch)
                self.assertEqual(evaluate(expect, wrong)["coverage"][key]["status"], "failed")

        for index, field in ((2, "phase"), (5, "observed_at")):
            missing = deepcopy(trace)
            del missing["events"][index][field]
            self.assertEqual(evaluate(expect, missing)["coverage"][key]["status"], "unavailable")
        missing_stream = {**trace, "unavailable": {key: "transition export unavailable"}, "events": [
            dict(row, seq=seq) for seq, row in enumerate(row for row in trace["events"] if row["kind"] != key)]}
        report = evaluate(expect, missing_stream)["coverage"][key]
        self.assertEqual(report["status"], "unavailable")
        self.assertIsNone(report["observed"][0]["observed_effective_hp"])
        invalid = dict(missing_stream, unavailable={})
        self.assertEqual(evaluate(expect, invalid)["coverage"][key]["status"], "failed")
        no_effects = {**trace, "unavailable": {"effect_applied": "no effect samples"}, "events": [
            dict(row, seq=seq) for seq, row in enumerate(row for row in trace["events"] if row["kind"] != "effect_applied")]}
        self.assertEqual(evaluate(expect, no_effects)["coverage"][key]["status"], "unavailable")
        prefix = dict(trace, events=trace["events"][:8])
        self.assertEqual(evaluate_trace_journal(expect, prefix, {"sealed": False})["coverage"][key]["status"], "unavailable")

    def test_combatant_lifecycle_keeps_distinct_same_name_instances(self):
        expect, trace = inputs("combatants")
        coverage_key = "combatant_changed"
        result = evaluate(expect, trace)
        self.assertEqual(result["status"], "passed")
        lifecycle = result["coverage"][coverage_key]
        self.assertEqual(lifecycle["initial"], ["leader", "wolf-a", "wolf-b"])
        self.assertEqual(lifecycle["observed"], [{"target": "wolf-a", "transition": "retired", "seq": 7},
                                                 {"target": "wolf-c", "transition": "joined", "seq": 8}])
        replay = details_encounter(trace, result)
        wolves = {row["id"]: row["name"] for row in replay["actors"] if row["team"] == "Enemy"}
        self.assertEqual(wolves, dict.fromkeys(("wolf-a", "wolf-b", "wolf-c"), "Training Wolf"))
        delayed, = [row for row in replay["events"] if row.get("rawEffectId") == "delayed-spit"]
        self.assertEqual((delayed["sourceId"], delayed["actionId"], delayed["effectiveAmount"]), ("wolf-a", "spit", 4))

        reused = deepcopy(trace)
        reused["events"][8]["target"] = "wolf-a"
        known = evaluate(expect, reused)["coverage"]
        self.assertEqual(known[coverage_key]["status"], "failed")
        self.assertEqual(known["encounter_actions"]["status"], "passed")
        expired_source = deepcopy(trace)
        expired_source["events"].insert(11, {**trace["events"][4], "action": "late-registration"})
        early_target = deepcopy(trace)
        early_target["events"].insert(12, early_target["events"].pop(8))
        for name, changed in (("retired source registering", expired_source), ("target before arrival", early_target)):
            with self.subTest(conflict=name):
                for seq, event in enumerate(changed["events"]):
                    event["seq"] = seq
                    if "observed_at" in event:
                        event["observed_at"] = f"2026-12-03T00:00:{seq:02d}Z"
                lifecycle = evaluate(expect, changed)["coverage"][coverage_key]
                self.assertTrue(any(row.get("reason") == "combat event references an inactive instance" for row in lifecycle["conflicts"]))
        wrong_team = deepcopy(trace)
        wrong_team["combatants"][0]["team"] = "Party"
        self.assertEqual(evaluate(expect, wrong_team)["coverage"][coverage_key]["status"], "failed")
        extra = deepcopy(trace)
        extra["combatants"].append({"id": "other-window", "name": "Other fight", "team": "Enemy"})
        self.assertEqual(evaluate(expect, extra)["coverage"][coverage_key]["status"], "failed")
        self.assertEqual(evaluate(expect, extra, shared_journal=True)["coverage"][coverage_key]["status"], "passed")

        for field, index in (("initial_combatants", 2), ("observed_at", 8)):
            missing = deepcopy(trace)
            del missing["events"][index][field]
            self.assertEqual(evaluate(expect, missing)["coverage"][coverage_key]["status"], "unavailable")
        missing = deepcopy(trace)
        missing["combatants"] = missing["combatants"][:-1]
        self.assertEqual(evaluate(expect, missing)["coverage"][coverage_key]["missing_combatants"], ["leader"])
        self.assertEqual(evaluate(expect, missing)["status"], "unavailable")
        unavailable = dict(trace, unavailable={coverage_key: "no roster changes recorded"}, events=[
            dict(row, seq=index) for index, row in enumerate(row for row in trace["events"] if row["kind"] != coverage_key)])
        self.assertEqual(evaluate(expect, unavailable)["coverage"][coverage_key]["status"], "unavailable")
        self.assertEqual(evaluate(expect, dict(unavailable, unavailable={}))["coverage"][coverage_key]["status"], "failed")
        prefix = dict(trace, events=trace["events"][:8])
        self.assertEqual(evaluate_trace_journal(expect, prefix, {"sealed": False})["coverage"][coverage_key]["status"], "unavailable")

    def test_status_transitions_preserve_instances_attribution_and_observed_lifetimes(self):
        expect, trace = inputs("status")
        result = evaluate(expect, trace)
        self.assertEqual(result["status"], "passed")
        status = result["coverage"]["status_observed"]
        self.assertEqual([(row["status_instance"], row["duration_us"], row["status"]) for row in status["lifetimes"]],
                         [("ward-a", 5_000_000, "passed"), ("ward-b", None, "unavailable")])
        self.assertEqual([row["application"] for row in status["observed"]], [1, 2, 1, 1, 2])
        for seq, change in (
            (6, {"status_instance": "ward-a"}),
            (7, {"action": "ward-one"}),
            (7, {"action": "purge", "actor": "wolf"}),
            (7, {"status_instance": "unseen"}),
            (7, {"encounter": "other-fight"}),
            (7, {"target": "wolf"}),
            (7, {"status_code": 24}),
            (9, {"status_instance": "ward-b"}),
            (9, {"observed_at": "2026-12-03T00:00:07Z"}),
            (10, {"status_instance": "ward-a"}),
            (10, {"observed_at": "2026-12-03T00:00:13Z"}),
        ):
            with self.subTest(seq=seq, change=change):
                changed = deepcopy(trace)
                changed["events"][seq].update(change)
                self.assertEqual(evaluate(expect, changed)["coverage"]["status_observed"]["status"], "failed")

        missing_time = deepcopy(trace)
        del missing_time["events"][9]["observed_at"]
        result = evaluate(expect, missing_time)
        self.assertEqual(result["status"], "unavailable")
        status = result["coverage"]["status_observed"]
        self.assertEqual(status["missing_timestamps"], [9])
        self.assertTrue(all(row["duration_us"] is None for row in status["lifetimes"]))

        unattributed = deepcopy(trace)
        del unattributed["events"][9]["action"]
        del unattributed["events"][9]["actor"]
        result = evaluate(expect, unattributed)["coverage"]["status_observed"]
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["missing_attribution"], [{"seq": 9, "fields": ["actor", "registration"]}])
        self.assertNotIn("actor", result["observed"][3])

        missing_stream = dict(trace, unavailable={"status_observed": "test export lacks status data"}, events=[
            dict(row, seq=index) for index, row in enumerate(row for row in trace["events"] if row["kind"] != "status_observed")])
        self.assertEqual(evaluate(expect, missing_stream)["status"], "unavailable")
        self.assertEqual(evaluate(expect, dict(missing_stream, unavailable={}))["status"], "failed")

        prefix = dict(trace, events=trace["events"][:8])
        result = evaluate_trace_journal(expect, prefix, {"sealed": False})
        self.assertEqual(result["coverage"]["status_observed"]["status"], "unavailable")
        wrong = deepcopy(prefix)
        wrong["events"][7]["status_instance"] = "ward-b"
        self.assertEqual(evaluate_trace_journal(expect, wrong, {"sealed": False})["coverage"]["status_observed"]["status"], "failed")

        status_only_expectation = {key: value for key, value in expect.items() if key != "encounter_actions"}
        status_only = dict(trace, events=[dict(row, seq=index) for index, row in enumerate(
            row for row in trace["events"] if row["kind"] != "effect_applied")])
        replay = details_encounter(status_only, evaluate(status_only_expectation, status_only))
        last = replay["events"][-1]
        self.assertEqual((last["kind"], last["eventStage"], last["rawEffectCode"], last["rawEffectId"]),
                         ("Status", "status-refreshed", 23, "ward-b"))
        for key in ("sourceId", "actionId", "moveId", "effectiveAmount", "hpBefore", "hpAfter"):
            self.assertIsNone(last.get(key))

    def test_action_outcomes_preserve_attempts_and_reject_conflicting_attribution(self):
        expect, trace = inputs("action-outcomes")
        report = evaluate(expect, trace)
        self.assertEqual(report["status"], "passed")
        observations = report["coverage"]["action_outcome_observed"]["observed"]
        self.assertEqual([(r["registration"], r["action"], r["target"], r["result"]) for r in observations],
                         [(1, "arc-one", "wolf", "miss"), (2, "counter", "hero", "evaded"),
                          (1, "arc-one", "boar", "fully_blocked"), (3, "arc-two", "wolf", "immune")])
        replay = details_encounter(trace, report)
        outcomes = [row for row in replay["events"] if row["eventStage"].startswith("action-outcome-")]
        self.assertEqual([row["rawEffectId"] for row in outcomes],
                         ["arc-one-first", "counter-first", "arc-one-third", "arc-two-first"])
        self.assertTrue(all(row["kind"] == "ActionObserved" and "effectiveAmount" not in row for row in outcomes))
        self.assertEqual([row["effectiveAmount"] for row in replay["events"] if row["kind"] == "Damage"], [7])
        for sequence, field, value in ((4, "action", "arc-two"), (6, "actor", "hero"), (8, "encounter", "another-fight"),
                                       (10, "action", "arc-one"), (10, "result", "miss")):
            with self.subTest(sequence=sequence, field=field, value=value):
                swapped = deepcopy(trace)
                swapped["events"][sequence][field] = value
                result = evaluate(expect, swapped)
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["coverage"]["action_outcome_observed"]["status"], "failed")

        same_attempt = deepcopy(trace)
        same_attempt["events"][7]["attempt"] = "arc-one-first"
        conflict = evaluate(expect, same_attempt)["coverage"]["action_outcome_observed"]
        self.assertEqual(conflict["status"], "failed")
        self.assertEqual(conflict["conflicts"], [{"attempt": "arc-one-first", "outcome_seq": 4, "effect_seq": 7}])
        duplicate = deepcopy(trace)
        duplicate["events"][10]["attempt"] = "arc-one-first"
        with self.assertRaisesRegex(ValueError, "duplicate action outcome attempt"):
            evaluate(expect, duplicate)

        without_outcomes = dict(trace, events=[dict(row, seq=index) for index, row in enumerate(
            row for row in trace["events"] if row["kind"] != "action_outcome_observed")])
        self.assertEqual(evaluate(expect, without_outcomes)["status"], "failed")
        without_outcomes["unavailable"] = {"action_outcome_observed": "producer has no explicit result stream"}
        self.assertEqual(evaluate(expect, without_outcomes)["status"], "unavailable")
        without_hit = dict(trace, events=[dict(row, seq=index) for index, row in enumerate(
            row for row in trace["events"] if row["kind"] != "effect_applied")])
        outcomes_only = {key: value for key, value in expect.items() if key != "encounter_actions"}
        report = evaluate(outcomes_only, without_hit)
        self.assertEqual(report["status"], "passed")
        self.assertTrue(all(row["kind"] == "ActionObserved" for row in details_encounter(without_hit, report)["events"]))

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "outcomes.jsonl"
            for fixture, status in ((trace, "unavailable"), (same_attempt, "failed")):
                path.write_bytes(journal_payload(fixture, fixture["events"][:9]))
                exported, _, capture = read_trace_journal(path)
                result = evaluate_trace_journal(expect, exported, capture)
                self.assertEqual(result["status"], status)
                self.assertEqual(result["coverage"]["action_outcome_observed"]["status"], status)

    def test_shared_journal_replays_independent_encounters_with_original_ordinals(self):
        first, second, trace = shared_journal_inputs()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            journal = root / "session.jsonl"
            refused = root / "withheld.json"
            manifest = {"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": [
                {"expectation": "second.json", "journal": journal.name, "journal_encounter": "followup-encounter"},
                {"expectation": "first.json", "journal": journal.name, "journal_encounter": "local-encounter"},
            ]}
            for name, document in (("first.json", first), ("second.json", second), ("batch.json", manifest)):
                (root / name).write_text(json.dumps(document), encoding="utf-8")

            def assess(events, output=refused, *, sealed=True):
                payload = journal_payload(trace, events)
                journal.write_bytes(payload + journal_trailer(payload, len(events)) if sealed else payload)
                return evaluate_details_batch(root / "batch.json", output)

            output = root / "combined.json"
            report = assess(trace["events"], output)
            self.assertEqual(report["status"], "passed")
            self.assertFalse(report["fresh_live_acceptance"])
            a, b = report["entries"]
            self.assertEqual(a["trace_sha256"], b["trace_sha256"])
            self.assertEqual([a["coverage"]["scenario_loaded"]["seq"], b["coverage"]["scenario_loaded"]["seq"]], [0, 0])
            self.assertEqual([a["coverage"]["action_registered"]["seq"], b["coverage"]["action_registered"]["seq"]], [13, 3])
            self.assertEqual(report["session_checks"][0]["status"], "passed")
            followed, original = json.loads(output.read_bytes())
            self.assertEqual(followed["observationIdentity"], original["observationIdentity"])
            self.assertNotEqual(followed["id"], original["id"])
            self.assertEqual([followed["outcome"], original["outcome"]], ["Escape", "Victory"])
            self.assertEqual([row["actionId"] for row in followed["events"]], ["act-1", "act-1"])
            self.assertEqual({row["id"] for row in followed["actors"]}, {"party-leader", "training-target"})
            self.assertEqual(len(original["actors"]), 4)

            first_fight = trace["events"][:11]
            result = assess(first_fight, sealed=False)
            self.assertEqual(result["status"], "unavailable")
            self.assertEqual(result["entries"][1]["coverage"]["encounter_ended"]["status"], "passed")
            self.assertFalse(refused.exists())
            with self.assertRaisesRegex(ValueError, "selected encounter is absent"):
                assess(first_fight)
            wrong = deepcopy(trace["events"])
            wrong[-2]["actor"] = "other-member"
            result = assess(wrong)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["entries"][0]["coverage"]["effect_applied"]["status"], "failed")
            self.assertFalse(refused.exists())
            with self.assertRaisesRegex(ValueError, "event sequence"):
                assess([*trace["events"][:6], *trace["events"][7:]])
            duplicate = deepcopy(trace["events"])
            for row in duplicate[11:]:
                if "encounter" in row:
                    row["encounter"] = "local-encounter"
            with self.assertRaisesRegex(ValueError, "duplicate shared journal encounter"):
                assess(duplicate)
            self.assertFalse(refused.exists())

    def test_kyoto_timed_hp_preserves_integer_scope_and_requires_matching_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            journal, timing = kyoto_hp_recording(root)
            output, receipt = root / "details.json", root / "timing.json"

            def assess(document, target=output):
                receipt.write_bytes(json.dumps(document).encode())
                return evaluate_timed_hp_replay(journal, receipt, target)

            unavailable = evaluate_timed_hp_replay(journal, output_path=output)
            self.assertEqual(unavailable["status"], "unavailable")
            self.assertEqual(unavailable["resource_samples"], 5)
            self.assertEqual(evaluate_timed_hp_replay(journal, receipt, output)["status"], "unavailable")
            self.assertFalse(output.exists())
            result = assess(timing)
            self.assertEqual((result["status"], result["changes"]), ("passed", 2))
            self.assertFalse(result["fresh_live_acceptance"])
            self.assertEqual(result["action_attribution"]["status"], "unavailable")
            [window] = json.loads(output.read_bytes())
            self.assertEqual(window["observationIdentity"]["pipeOrigin"], "Fixture")
            self.assertEqual(window["observationIdentity"]["session"], timing["session"])
            self.assertEqual((window["outcome"], window["isComplete"]), ("Unknown", False))
            self.assertEqual([(r["sequence"], r["resourceBefore"], r["resourceObservedAfter"],
                               r["resourceMaximum"], r["resourceMaximumAfter"]) for r in window["events"]],
                             [(4, 16777217, 16777216, 16777219, 16777219), (8, 19, 19, 21, 22)])
            self.assertEqual([row["targetId"] for row in window["events"]], ["selected-player-1", "selected-player-2"])
            self.assertEqual(window["events"][0]["observedAt"], "2026-12-02T20:00:01.200000+00:00")
            self.assertTrue(all(row["effectiveAmount"] is None and row["actionId"] is None and row["sourceId"] is None
                                for row in window["events"]))

            refused = root / "refused.json"
            cases = (
                (dict(timing, journal_sha256="0" * 64), "failed", "mismatches", ["journal_sha256"]),
                (dict(timing, build_sha256=pinned_games()["horizon"]), "failed", "mismatches", ["build_sha256"]),
                (dict(timing, samples=timing["samples"][:-1]), "unavailable", "orders", [8]),
                (dict(timing, samples=[dict(timing["samples"][0], order=1), *timing["samples"][1:]]),
                 "failed", "orders", [1]),
                (dict(timing, samples=[dict(timing["samples"][0], observed_at="2026-12-02T20:00:01.21Z"),
                                      *timing["samples"][1:]]), "failed", "orders", [4]),
            )
            for document, status, key, value in cases:
                with self.subTest(status=status, key=key, value=value):
                    result = assess(document, refused)
                    self.assertEqual(result["status"], status)
                    self.assertEqual(result[key], value)
                    self.assertFalse(refused.exists())
            with self.assertRaisesRegex(ValueError, "orders must strictly increase"):
                assess(dict(timing, samples=[timing["samples"][0]] * 2), refused)
            partial = root / "partial.jsonl"
            partial.write_bytes(b"".join(journal.read_bytes().splitlines(keepends=True)[:-1]))
            with self.assertRaisesRegex(ValueError, "footer"):
                evaluate_timed_hp_replay(partial, receipt, refused)
            self.assertFalse(refused.exists())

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

    def test_seal_replays_all_pinned_titles_without_rewriting_the_payload(self):
        for game, build in pinned_games().items():
            with self.subTest(game=game), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                expect, trace = inputs(game)
                expect["build_sha256"] = build
                trace.update(build_sha256=build, mode="replay")
                [encounter] = [row["encounter"] for row in trace["events"] if row["kind"] == "combat_started"]
                payload = journal_payload(trace, trace["events"], separator=b"\r\n")
                capture, output = root / "capture.jsonl", root / "sealed.jsonl"
                capture.write_bytes(payload)
                expectation = root / "expectation.json"
                expectation.write_text(json.dumps(expect), encoding="utf-8")
                manifest = {"format": "fdkss.structured-gameplay.journal-seal", "version": 1, "journal": capture.name,
                            "journal_sha256": hashlib.sha256(payload).hexdigest(), "encounters": {encounter: {
                                "expectation": expectation.name, "sha256": hashlib.sha256(expectation.read_bytes()).hexdigest()}}}
                path = root / "seal.json"
                path.write_text(json.dumps(manifest), encoding="utf-8")
                result = seal_gameplay_journal(path, output)
                self.assertEqual(result["status"], "passed")
                self.assertFalse(result["fresh_live_acceptance"])
                self.assertEqual(result["encounters"][encounter]["coverage"]["game_launched"]["status"], "unavailable")
                sealed = output.read_bytes()
                self.assertTrue(sealed.startswith(payload))
                self.assertEqual(capture.read_bytes(), payload)
                self.assertEqual(result["sealed_journal_sha256"], hashlib.sha256(sealed).hexdigest())
                decoded, digest, journal = read_trace_journal(output)
                self.assertEqual(decoded, trace)
                self.assertEqual(digest, result["sealed_journal_sha256"])
                self.assertTrue(journal["sealed"])
                self.assertEqual(evaluate_trace_journal(expect, decoded, journal)["status"], "passed")
                with self.assertRaises(FileExistsError):
                    seal_gameplay_journal(path, output)
                self.assertEqual(output.read_bytes(), sealed)
                if trace["events"][1]["kind"] == "quartz_loadout":
                    events = trace["events"]
                    reordered = [dict(row, seq=index) for index, row in enumerate((events[0], events[2], events[1], *events[3:]))]
                    changed = journal_payload(trace, reordered, separator=b"\r\n")
                    capture.write_bytes(changed)
                    manifest["journal_sha256"] = hashlib.sha256(changed).hexdigest()
                    path.write_text(json.dumps(manifest), encoding="utf-8")
                    reordered_output = root / "sealed-reordered.jsonl"
                    self.assertEqual(seal_gameplay_journal(path, reordered_output)["status"], "passed")
                    self.assertTrue(reordered_output.read_bytes().startswith(changed))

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

    def test_active_shared_journal_reuses_launch_identity_and_refuses_conflicts(self):
        for game in ("sky2", "horizon"):
            with self.subTest(game=game), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                first, second, trace = shared_journal_inputs(game)
                first, trace, receipt = supported_trace(first, trace, pinned_games()[game])
                launched_at = datetime.fromisoformat(trace["events"][0]["observed_at"])
                for row in trace["events"][1:]:
                    row["observed_at"] = (launched_at + timedelta(seconds=row["seq"])).isoformat()
                source, sealed = root / "capture.jsonl", root / "sealed.jsonl"
                batch_path, seal_path = root / "batch.json", root / "seal.json"
                receipt_path = root / "launch.json"
                receipt_raw = json.dumps(receipt).encode()
                receipt_path.write_bytes(receipt_raw)
                receipt_pin = hashlib.sha256(receipt_raw).hexdigest()
                launch_ref = {"path": receipt_path.name, "sha256": receipt_pin}
                seal = {"format": "fdkss.structured-gameplay.journal-seal", "version": 1,
                        "journal": source.name, "encounters": {}, "launch_receipt": launch_ref}
                batch = {"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": []}
                for encounter, expect in (("local-encounter", first), ("followup-encounter", second)):
                    name = f"{encounter}.json"
                    raw = json.dumps(expect).encode()
                    (root / name).write_bytes(raw)
                    seal["encounters"][encounter] = {"expectation": name, "sha256": hashlib.sha256(raw).hexdigest()}
                    batch["entries"].append({"expectation": name, "journal": sealed.name, "journal_encounter": encounter,
                                             "launch_receipt": receipt_path.name, "input_sha256": {"launch_receipt": receipt_pin}})
                events = trace["events"]
                launch_trace = dict(trace, mode="supported_launch", events=events[:1])
                launch_path = root / "launch-trace.json"
                launch_path.write_text(json.dumps(launch_trace), encoding="utf-8")
                batch["entries"].append({"expectation": "local-encounter.json", "trace": launch_path.name,
                                         "launch_receipt": receipt_path.name})

                def qualify(rows, output):
                    raw = journal_payload(trace, rows)
                    source.write_bytes(raw)
                    seal["journal_sha256"] = hashlib.sha256(raw).hexdigest()
                    seal_path.write_text(json.dumps(seal), encoding="utf-8")
                    return seal_gameplay_journal(seal_path, output)

                withheld = root / "withheld.jsonl"
                self.assertEqual(qualify(events[:1], withheld)["status"], "unavailable")
                seal.pop("launch_receipt")
                self.assertEqual(qualify(events, withheld)["launch_binding"]["status"], "unavailable")
                seal["launch_receipt"] = launch_ref
                wrong = deepcopy(events)
                wrong[0]["process"]["creation_filetime"] += 1
                result = qualify(wrong, withheld)
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["launch_binding"]["mismatches"], ["creation_filetime"])
                wrong = deepcopy(events)
                wrong[-1]["observed_at"] = wrong[0]["observed_at"]
                result = qualify(wrong, withheld)
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["journal_timing"]["conflicts"][0]["seq"], wrong[-1]["seq"])
                missing = deepcopy(events)
                del missing[1]["observed_at"]
                result = qualify(missing, withheld)
                self.assertEqual(result["status"], "unavailable")
                self.assertEqual(result["journal_timing"]["missing"], [{"seq": 1, "kind": "scenario_loaded"}])
                with self.assertRaisesRegex(ValueError, "one initial launch observation"):
                    qualify([*events[:2], dict(events[2], kind="game_launched"), *events[3:]], withheld)
                receipt_path.write_bytes(receipt_raw + b"\n")
                self.assertEqual(qualify(events, withheld)["reason"], "launch receipt differs from its pin")
                self.assertFalse(withheld.exists())
                receipt_path.write_bytes(receipt_raw)
                self.assertEqual(qualify(events, sealed)["status"], "passed")
                batch_path.write_text(json.dumps(batch), encoding="utf-8")
                replay = root / "replay.json"
                result = evaluate_details_batch(batch_path, replay)
                self.assertEqual(result["status"], "passed")
                self.assertFalse(result["fresh_live_acceptance"])
                self.assertEqual(result["session_checks"][0]["status"], "passed")
                self.assertEqual([r["launch_receipt_sha256"] for r in result["entries"]], [receipt_pin] * 3)
                self.assertEqual([r["coverage"]["game_launched"]["seq"] for r in result["entries"]], [0] * 3)
                self.assertEqual([r["coverage"]["action_registered"]["seq"] for r in result["entries"][:2]], [4, 14])
                launch_result = result["entries"][2]
                self.assertEqual(launch_result["mode"], "supported_launch")
                self.assertEqual(launch_result["coverage"]["action_registered"]["status"], "unavailable")
                self.assertNotIn("details_encounter", launch_result)
                self.assertEqual([r["outcome"] for r in json.loads(replay.read_bytes())], ["Victory", "Escape"])
                batch["entries"][0]["journal"] = batch["entries"][1]["journal"] = source.name
                batch_path.write_text(json.dumps(batch), encoding="utf-8")
                changed = journal_payload(trace, wrong)
                source.write_bytes(changed + journal_trailer(changed, len(wrong)))
                result = evaluate_details_batch(batch_path, withheld)
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["entries"][0]["journal_timing"]["status"], "failed")
                source.write_bytes(journal_payload(trace, events[:12]))
                result = evaluate_details_batch(batch_path, withheld)
                self.assertEqual(result["status"], "unavailable")
                self.assertEqual(result["entries"][1]["coverage"]["game_launched"]["status"], "passed")
                self.assertFalse(withheld.exists())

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

    def test_journal_gate_refuses_corrupt_records_and_withholds_unsealed_replay(self):
        expect, trace = inputs("horizon-effects")
        _, fallback = inputs("horizon-effects")
        for row in fallback["events"]:
            row["session"] = "fallback-session"
        fallback["session"] = "fallback-session"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path, output = root / "combat.jsonl", root / "details.json"
            expect_path, trace_path = root / "expect.json", root / "trace.json"
            expect_path.write_text(json.dumps(expect), encoding="utf-8")
            trace_path.write_text(json.dumps(fallback), encoding="utf-8")
            manifest_path = root / "batch.json"
            manifest = {"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": [
                {"expectation": expect_path.name, "journal": path.name},
                {"expectation": expect_path.name, "trace": trace_path.name}]}
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            payload = journal_payload(trace, trace["events"])
            footer = journal_trailer(payload, len(trace["events"]))
            cases = (
                (payload + journal_trailer(payload, 0), "trailer count or digest"),
                (payload.replace(b'"win"', b'"loss"') + footer, "trailer count or digest"),
                (payload + footer + b'{}\n', "trailer must be the last"),
                (payload + b'{broken}\n', "property name"),
                (payload + b'{"kind":"foo","kind":"bar"}\n', "duplicate JSON field"),
                (journal_payload(dict(trace, mode="supported_launch"), []), "fixture, replay or active-gameplay"),
                (journal_payload(dict(trace, mode="replay"), []), "build is unpinned"),
                (journal_payload(trace, [{"kind": "game_launched"}]), "cannot record launch"),
            )
            for raw, error in cases:
                with self.subTest(error=error):
                    path.write_bytes(raw)
                    with self.assertRaisesRegex(ValueError, error):
                        read_trace_journal(path)
            pinned = pinned_games()["horizon"]
            replay = dict(trace, mode="replay", build_sha256=pinned)
            path.write_bytes(journal_payload(replay, []))
            self.assertEqual(read_trace_journal(path)[0]["mode"], "replay")
            path.write_bytes(payload + footer.rstrip(b"\n"))
            self.assertEqual(evaluate_details_batch(manifest_path, output)["status"], "unavailable")
            self.assertFalse(output.exists())
            cli = [sys.executable, str(TOOLS / "structured_gameplay_acceptance.py"), "--expect", str(expect_path),
                   "--trace-journal", str(path), "--details-output", str(output)]
            result = subprocess.run(cli, capture_output=True, check=False)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertFalse(output.exists())
            path.write_bytes(payload + footer)
            self.assertEqual(evaluate_details_batch(manifest_path, output)["status"], "passed")
            replay_document, _ = read_document(output)
            direct = subprocess.run([*cli[:-1], str(root / "direct.json")], capture_output=True, check=False)
            self.assertEqual(direct.returncode, 0, direct.stderr)
            direct_document, _ = read_document(root / "direct.json")
            self.assertEqual(replay_document[0], direct_document[0])

            journal_sha = hashlib.sha256(path.read_bytes()).hexdigest()
            manifest["entries"][0]["input_sha256"] = {"journal": journal_sha}
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            report = evaluate_details_batch(manifest_path, root / "pinned.json")
            self.assertEqual(report["entries"][0]["input_identity"], {
                "status": "passed", "pins": {"journal": journal_sha}})
            payload = journal_payload(trace, trace["events"], separator=b"\r\n")
            path.write_bytes(payload + journal_trailer(payload, len(trace["events"]), separator=b"\r\n"))
            refused = root / "refused.json"
            report = evaluate_details_batch(manifest_path, refused)
            self.assertEqual(report["status"], "failed")
            self.assertEqual(report["entries"][0]["input_identity"]["mismatches"], [
                {"input": "journal", "expected": journal_sha, "observed": hashlib.sha256(path.read_bytes()).hexdigest()}])
            self.assertFalse(refused.exists())

    def test_quartz_party_preflight_checks_capacity_compatibility_and_missing_inputs(self):
        for game in ("sky1", "sky2"):
            with self.subTest(game=game), tempfile.TemporaryDirectory() as folder:
                expect, _, _, captures, presets = quartz_party_inputs(game, receiver_slot=1, transfer_stock=0)
                before = captures[0]
                path = Path(folder) / "before.json"
                slot_definition = {"line_id": 0, "slot_restriction": 0, "level_bypass_byte": 0}
                rules = {item: (0, "none") for item in (4330, 4340)}
                catalog = dict(level_words=dict.fromkeys(rules, 1) if game == "sky2" else None,
                               definitions={char: [slot_definition.copy() for _ in range(LAYOUTS[game].slots)]
                                            for char in (0, 1)},
                               stack_limits=dict.fromkeys(rules, 99), elements=dict.fromkeys(rules, 7),
                               duplicate_rules=rules, character_restrictions=dict.fromkeys(rules, (65535,)))
                with patch("structured_gameplay_acceptance.quartz_catalog_module") as provider:
                    provider.return_value.preview_inputs.return_value = catalog
                    provider.return_value.PINS = {"t_item.tbl": "1" * 64}
                    provider.return_value.ITEM_TABLE_PINS = {game: "1" * 64}
                    provider.return_value.SKY1_ORBMENT_PIN = "2" * 64

                    def run(capture=before, authored=presets):
                        path.write_text(json.dumps(capture), encoding="utf-8")
                        report = evaluate_quartz_party_preflight(expect, path, path.parent, authored)
                        self.assertFalse(report["fresh_live_acceptance"])
                        return report["status"], report["quartz_party_preflight"]["plan"]

                    status, plan = run()
                    self.assertEqual(status, "passed")
                    self.assertEqual([(step["char_id"], step["index"], step["incoming"]) for step in plan["steps"]],
                                     [(0, 0, 0), (1, 1, 4340)])
                    self.assertEqual(plan["steps"][0]["outgoing_inventory_after"], 1)
                    self.assertEqual(plan["steps"][1]["incoming_inventory_after"], 0)

                    current = {int(i): slots for i, slots in before["members"].items()}
                    wanted = {int(i): p["slots"] for i, (p, _) in presets.items()}
                    limited = plan_quartz_party(game, current, wanted,
                                               {4330: 2, 4340: 0}, **catalog, max_states=1)
                    self.assertIsNone(limited["fits"])
                    self.assertEqual(limited["reason"], "search_limit_reached")
                    trade = deepcopy(wanted)
                    trade[0][0]["item_id"] = 4330
                    swap = plan_quartz_party(game, current, trade, {4330: 0, 4340: 0}, **catalog)
                    self.assertTrue(swap["fits"])
                    self.assertEqual([(step["char_id"], step["incoming"], step["temporary"]) for step in swap["steps"]],
                                     [(0, 0, True), (1, 4340, False), (0, 4330, False)])

                    missing = dict(before, inventory=[row for row in before["inventory"] if row["item_id"] != 4340])
                    self.assertEqual(run(missing)[0], "unavailable")
                    self.assertEqual(run(authored={"0": presets["0"]})[0], "unavailable")
                    swapped = {"0": presets["1"], "1": presets["0"]}
                    self.assertEqual(run(authored=swapped)[0], "failed")

                    catalog["stack_limits"][4330] = 2
                    status, blocked = run()
                    self.assertEqual(status, "failed")
                    self.assertEqual(blocked["reason"], "no_supported_sequence")
                    catalog["stack_limits"][4330] = 99
                    catalog["definitions"][1][1]["slot_restriction"] = 2
                    status, blocked = run(missing)
                    self.assertEqual(status, "failed")
                    self.assertEqual(blocked["blocked_installs"][0]["reason"], "slot_element")

    def test_quartz_party_buffer_uses_only_declared_empty_slots_at_full_stock(self):
        for game in ("sky1", "sky2"):
            with (
                self.subTest(game=game), tempfile.TemporaryDirectory() as folder,
                patch("structured_gameplay_acceptance.quartz_catalog_module") as provider,
            ):
                root = Path(folder)
                expect, trace, receipt, captures, presets = quartz_party_inputs(
                    game, swap=True, stack_counts={"4330": 99, "4340": 99})
                before, after = captures
                slots = LAYOUTS[game].slots
                definition = {"line_id": 0, "slot_restriction": 0, "level_bypass_byte": 0}
                keys = (4330, 4340)
                tables = dict(level_words=dict.fromkeys(keys, 1) if game == "sky2" else None,
                              definitions={i: [definition.copy() for _ in range(slots)] for i in (0, 1)},
                              stack_limits=dict.fromkeys(keys, 99), elements={4330: 2, 4340: 7},
                              duplicate_rules=dict.fromkeys(keys, (0, "none")),
                              character_restrictions=dict.fromkeys(keys, (65535,)))
                tables["definitions"][0][2]["slot_restriction"] = 7
                provider.return_value.preview_inputs.return_value = tables
                provider.return_value.PINS = {"t_item.tbl": "1" * 64, "t_orbment.tbl": "2" * 64}
                provider.return_value.ITEM_TABLE_PINS = {game: "1" * 64}
                provider.return_value.SKY1_ORBMENT_PIN = "2" * 64
                provider.return_value.ordinary_quartz_elements.return_value = tables["elements"]

                def save(name, document):
                    path = root / name
                    path.write_text(json.dumps(document), encoding="utf-8")
                    return path

                first, last = save("before.json", before), save("after.json", after)
                no_buffer = evaluate_quartz_party_preflight(expect, first, root, presets)
                self.assertEqual(no_buffer["status"], "failed")
                self.assertEqual(no_buffer["quartz_party_preflight"]["plan"]["reason"], "no_supported_sequence")
                application = expect["quartz_application"]
                application["buffer_slots"] = [dict(char_id=0, index=0)]
                with self.assertRaisesRegex(ValueError, "must be empty"):
                    evaluate_quartz_party_preflight(expect, first, root, presets)
                application["buffer_slots"] = [dict(char_id=0, index=2)] * 2
                with self.assertRaisesRegex(ValueError, "duplicate Quartz buffer slot"):
                    evaluate_quartz_party_preflight(expect, first, root, presets)
                application["buffer_slots"] = [dict(char_id=0, index=2)]
                projected = evaluate_quartz_party_preflight(expect, first, root, presets)
                self.assertEqual(projected["status"], "passed")
                plan = projected["quartz_party_preflight"]["plan"]
                self.assertEqual(plan["buffer_slots"], application["buffer_slots"])
                self.assertEqual([(s["char_id"], s["index"], s["incoming"]) for s in plan["steps"]],
                                 [(0, 2, 4340), (0, 0, 4330), (1, 0, 4340), (0, 2, 0)])
                current = {int(member): loadout for member, loadout in before["members"].items()}
                desired = {int(member): preset["slots"] for member, (preset, _) in presets.items()}
                without_parking = plan_quartz_party(game, current, desired, {4330: 0, 4340: 0},
                                                   buffer_slots=((0, 2),), **tables)
                self.assertTrue(without_parking["fits"])
                self.assertTrue(all(step["index"] == 0 for step in without_parking["steps"]))

                observed = [
                    ("2026-12-02T20:00:04.1Z", 4340, 4330, 4340, 99, 98),
                    ("2026-12-02T20:00:04.2Z", 4330, 4330, 4340, 98, 99),
                    ("2026-12-02T20:00:04.3Z", 4330, 4340, 4340, 99, 98),
                ]
                intermediates = []
                for number, (at, first_item, second_item, buffer_item, stock_4330, stock_4340) in enumerate(observed, 1):
                    phase = deepcopy(before)
                    phase.update(observed_at=at, inventory=[dict(item_id=4330, count=stock_4330),
                                                            dict(item_id=4340, count=stock_4340)])
                    phase["members"]["0"][0]["item_id"] = first_item
                    phase["members"]["1"][0]["item_id"] = second_item
                    phase["members"]["0"][2]["item_id"] = buffer_item
                    intermediates.append(save(f"phase-{number}.json", phase))
                plan_path = save("plan.json", projected)
                pin = hashlib.sha256(plan_path.read_bytes()).hexdigest()
                verified = evaluate_quartz_party_route(expect, plan_path, (first, *intermediates, last), root, pin)
                self.assertEqual(verified["status"], "passed")
                self.assertEqual([row["status"] for row in verified["quartz_party_route"]["steps"]], ["passed"] * 4)

                def rollback(*returned, phases=intermediates):
                    report = evaluate_quartz_party_route(expect, plan_path, (first, *phases), root, pin,
                                                        rollback_paths=returned)
                    self.assertFalse(report["fresh_live_acceptance"])
                    return report["forward_route_status"], report["quartz_party_route"]["rollback"]

                forward_status, recovery = rollback()
                self.assertEqual((forward_status, recovery["status"], recovery["mode"]), ("unavailable", "passed", "preview"))
                self.assertEqual(recovery["from_capture_sha256"], hashlib.sha256(intermediates[-1].read_bytes()).hexdigest())
                self.assertEqual([row["undoes_forward_step"] for row in recovery["preflight_checks"]], [3, 2, 1])
                self.assertEqual([(s["char_id"], s["index"], s["incoming"]) for s in recovery["plan_steps"]],
                                 [(1, 0, 4330), (0, 0, 4340), (0, 2, 0)])
                self.assertEqual(rollback(phases=[])[1]["plan_steps"], [])

                returned = []
                for number, source in enumerate((intermediates[1], intermediates[0], first), 1):
                    capture = json.loads(source.read_bytes())
                    capture["observed_at"] = f"2026-12-02T20:00:{6 + number:02d}Z"
                    returned.append(save(f"rollback-{number}.json", capture))
                _, recovery = rollback(*returned)
                self.assertEqual((recovery["status"], recovery["mode"]), ("passed", "verify"))
                self.assertEqual(recovery["restored_configuration"]["status"], "passed")
                self.assertTrue(all(row["status"] == "passed" for row in recovery["steps"]))
                _, recovery = rollback(returned[0])
                self.assertEqual(recovery["status"], "unavailable")
                self.assertEqual(recovery["missing_steps"], [2, 3])
                unrestored = json.loads(returned[-1].read_bytes())
                unrestored["members"]["0"][2]["item_id"] = 4340
                _, recovery = rollback(*returned[:-1], save("rollback-still-occupied.json", unrestored))
                self.assertEqual(recovery["status"], "failed")
                self.assertEqual(recovery["restored_configuration"]["status"], "failed")

                missing_clock = json.loads(intermediates[0].read_bytes())
                missing_clock.pop("observed_at")
                _, recovery = rollback(phases=[save("missing-clock.json", missing_clock)])
                self.assertEqual(recovery["status"], "unavailable")
                self.assertNotIn("plan_steps", recovery)

                bound = bind_quartz_captures(trace, captures)
                application["route_plan_sha256"] = pin
                middle = tuple(read_document(path) for path in intermediates)
                trace["events"][-1].update(route_plan_sha256=pin, route_capture_sha256=[digest for _, digest in middle])
                accepted = evaluate(expect, trace, launch_receipt=receipt, quartz_captures=bound, quartz_party_presets=presets,
                                    quartz_tables=root, quartz_route_evidence=(projected, pin, middle))
                self.assertEqual(accepted["status"], "passed")
                self.assertEqual(accepted["coverage"]["quartz_preset_applied"]["route"]["status"], "passed")

                late = deepcopy(after)
                late["members"]["0"][2]["item_id"] = 4340
                late_path = save("buffer-still-occupied.json", late)
                verified = evaluate_quartz_party_route(expect, plan_path, (first, *intermediates, late_path), root, pin)
                self.assertEqual(verified["status"], "failed")

                forged_plan = deepcopy(projected)
                forged_plan["quartz_party_preflight"]["plan"]["steps"][0]["incoming"] = 3900
                forged = save("unrelated-buffer-item.json", forged_plan)
                del application["route_plan_sha256"]
                with self.assertRaisesRegex(ValueError, "uses an unrelated item"):
                    evaluate_quartz_party_route(expect, forged, (first, *intermediates, last), root,
                                               hashlib.sha256(forged.read_bytes()).hexdigest())

                del application["buffer_slots"], plan["buffer_slots"]
                forged = save("undeclared-buffer.json", projected)
                with self.assertRaisesRegex(ValueError, "uses an undeclared buffer slot"):
                    evaluate_quartz_party_route(expect, forged, (first, *intermediates, last), root,
                                               hashlib.sha256(forged.read_bytes()).hexdigest())

    def test_quartz_party_route_checks_observed_steps_and_independent_final_slots(self):
        game = "sky2"
        expect, trace, receipt, captures, presets = quartz_party_inputs(game, receiver_slot=1, transfer_stock=0)
        before, after = captures
        slot_definition = {"line_id": 0, "slot_restriction": 0}
        keys = (4330, 4340)
        tables = dict(level_words=dict.fromkeys(keys, 1), definitions={i: [slot_definition] * LAYOUTS[game].slots for i in (0, 1)},
                      stack_limits=dict.fromkeys(keys, 99), elements=dict.fromkeys(keys, 7),
                      duplicate_rules=dict.fromkeys(keys, (0, "none")), character_restrictions=dict.fromkeys(keys, (65535,)))
        with tempfile.TemporaryDirectory() as folder, patch("structured_gameplay_acceptance.quartz_catalog_module") as provider:
            provider.return_value.preview_inputs.return_value = tables
            provider.return_value.PINS = {"t_item.tbl": "1" * 64, "t_orbment.tbl": "2" * 64}
            provider.return_value.ordinary_quartz_elements.return_value = tables["elements"]
            provider.return_value.ITEM_TABLE_PINS = {game: "1" * 64}
            folder = Path(folder)

            def save(name, document):
                path = folder / name
                path.write_text(json.dumps(document), encoding="utf-8")
                return path

            first = save("before.json", before)
            projected = evaluate_quartz_party_preflight(expect, first, folder, presets)
            self.assertEqual(projected["status"], "passed")
            plan = save("plan.json", projected)
            pin = hashlib.sha256(plan.read_bytes()).hexdigest()
            intermediate = deepcopy(before)
            intermediate["observed_at"] = "2026-12-02T20:00:05Z"
            intermediate["members"]["0"][0]["item_id"] = 0
            intermediate["inventory"][1]["count"] = 1
            last = save("after.json", after)

            def check(*phases):
                report = evaluate_quartz_party_route(expect, plan, (first, *phases), folder, pin)
                self.assertFalse(report["fresh_live_acceptance"])
                return report["status"], report["quartz_party_route"]

            middle = save("middle.json", intermediate)
            status, report = check(middle, last)
            self.assertEqual(status, "passed")
            self.assertTrue(report["initial_capture_matches_plan"])
            self.assertEqual([row["status"] for row in report["steps"]], ["passed", "passed"])
            self.assertEqual(report["final_configuration"]["status"], "passed")
            status, report = check(middle)
            self.assertEqual(status, "unavailable")
            self.assertEqual(report["missing_steps"], [2])

            wrong = deepcopy(intermediate)
            wrong["members"]["1"][0]["level"] = 2
            status, report = check(save("wrong-slot.json", wrong), last)
            self.assertEqual(status, "failed")
            self.assertEqual(report["steps"][0]["slot_mismatches"][0]["char_id"], 1)
            self.assertEqual(report["steps"][0]["slot_mismatches"][0]["index"], 0)
            wrong = deepcopy(intermediate)
            wrong["inventory"][1]["count"] = 2
            status, report = check(save("wrong-stock.json", wrong), last)
            self.assertEqual(status, "failed")
            self.assertFalse(report["steps"][0]["inventory"][0]["planned_matches"])
            tables["definitions"][0][0] = {**slot_definition, "slot_restriction": 2}
            checked = evaluate_quartz_party_route(expect, plan, (first, middle), folder, pin, rollback_paths=())
            self.assertEqual(checked["status"], "failed")
            self.assertEqual(checked["forward_route_status"], "unavailable")
            reverse = checked["quartz_party_route"]["rollback"]
            self.assertEqual(reverse["preflight_checks"][0]["install"]["reason"], "slot_element")
            self.assertNotIn("plan_steps", reverse)
            tables["definitions"][0][0] = slot_definition
            context = dict(intermediate, process=dict(intermediate["process"], creation_filetime=intermediate["process"]["creation_filetime"] + 1))
            status, report = check(save("other-process.json", context), last)
            self.assertEqual(status, "failed")
            self.assertIn("process", report["captures"][1]["conflicting_fields"])

            bound_captures = bind_quartz_captures(trace, captures)
            operation = trace["events"][-1]
            expect["quartz_application"]["route_plan_sha256"] = pin
            middle_input = read_document(middle)
            operation.update(route_plan_sha256=pin, route_capture_sha256=[middle_input[1]])

            def apply_route(evidence):
                result = evaluate(expect, trace, launch_receipt=receipt, quartz_captures=bound_captures,
                                  quartz_party_presets=presets, quartz_tables=folder, quartz_route_evidence=evidence)
                application = result["coverage"]["quartz_preset_applied"]
                self.assertEqual(application["captures"]["after"]["status"], "passed")
                self.assertFalse(result["fresh_live_acceptance"])
                return result["status"], application["route"]

            status, route = apply_route((projected, pin, (middle_input,)))
            self.assertEqual(status, "passed")
            self.assertEqual(route["captures"][0]["sha256"], bound_captures[0][1])
            self.assertEqual(route["captures"][-1]["sha256"], bound_captures[1][1])
            loadouts_expect, loadouts_trace = loadouts_scope_inputs(expect, trace)
            members = [save(f"preset-{member}.json", presets[member][0]) for member in reversed(presets)]
            loadouts = {"expectation": save("loadouts-expect.json", loadouts_expect).name,
                        "trace": save("loadouts-trace.json", loadouts_trace).name,
                        "launch_receipt": save("loadouts-launch.json", receipt).name, "quartz_tables": ".",
                        "quartz_captures": [first.name, last.name], "quartz_party_presets": [path.name for path in members],
                        "quartz_party_route_evidence": [plan.name, middle.name]}
            pins = {field: [hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in loadouts[field]]
                    for field in ("quartz_party_presets", "quartz_party_route_evidence")}
            loadouts["input_sha256"] = pins
            combat_expect, combat_trace = inputs("action-history")
            manifest = {"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": [loadouts, {
                "expectation": save("combat-expect.json", combat_expect).name,
                "trace": save("combat-trace.json", combat_trace).name}]}
            mixed = evaluate_details_batch(save("mixed-batch.json", manifest), folder / "mixed-replay.json")
            self.assertEqual(mixed["status"], "passed")
            for field in pins:
                self.assertEqual(mixed["entries"][0]["quartz_input_sha256"][field], pins[field])
            pins["quartz_party_route_evidence"].reverse()
            refused = folder / "mixed-refused.json"
            mixed = evaluate_details_batch(save("mixed-batch.json", manifest), refused)
            self.assertEqual(mixed["status"], "failed")
            self.assertEqual([row["input"] for row in mixed["entries"][0]["input_identity"]["mismatches"]],
                             ["quartz_party_route_evidence[0]", "quartz_party_route_evidence[1]"])
            self.assertFalse(refused.exists())

            self.assertEqual(apply_route(None)[0], "unavailable")
            status, route = apply_route((projected, pin, ()))
            self.assertEqual(status, "unavailable")
            self.assertEqual(route["missing_steps"], [1, 2])
            self.assertIsNone(route["final_configuration"])

            wrong_step = read_document(folder / "wrong-slot.json")
            status, route = apply_route((projected, pin, (wrong_step,)))
            self.assertEqual(status, "failed")
            self.assertEqual(route["conflicts"], ["route_capture_sha256[0]"])
            operation["route_capture_sha256"] = [wrong_step[1]]
            status, route = apply_route((projected, pin, (wrong_step,)))
            self.assertEqual(status, "failed")
            self.assertEqual(route["steps"][0]["status"], "failed")

            other_process = read_document(folder / "other-process.json")
            operation["route_capture_sha256"] = [other_process[1]]
            status, route = apply_route((projected, pin, (other_process,)))
            self.assertEqual(status, "failed")
            self.assertIn("process", route["captures"][1]["conflicting_fields"])

    def test_quartz_party_transfer_reconciles_shared_inventory_once(self):
        for game in ("sky1", "sky2"):
            with self.subTest(game=game), patch("structured_gameplay_acceptance.quartz_catalog_module") as module:
                module.return_value.ordinary_quartz_elements.return_value = ELEMENTS
                module.return_value.ITEM_TABLE_PINS = {game: "1" * 64}
                expect, trace, receipt, captures, presets = quartz_party_inputs(game)
                tools = dict(launch_receipt=receipt, quartz_party_presets=presets, quartz_tables=Path("copied-tables"))

                def check(phases):
                    report = evaluate(expect, trace, quartz_captures=bind_quartz_captures(trace, phases), **tools)
                    self.assertFalse(report["fresh_live_acceptance"])
                    self.assertEqual(report["status"], report["coverage"]["quartz_preset_applied"]["status"])
                    return report["coverage"]["quartz_preset_applied"]

                accepted = check(captures)
                self.assertEqual(accepted["status"], "passed")
                self.assertEqual(accepted["stock_conservation"]["items"], [
                    {"item_id": 4330, "equipped_delta": -1, "inventory_delta": 1, "net_delta": 0, "status": "passed"},
                    {"item_id": 4340, "equipped_delta": 0, "inventory_delta": 0, "net_delta": 0, "status": "passed"}])
                self.assertEqual(accepted["authored_presets"]["members"]["1"]["status"], "passed")

                missing = deepcopy(captures)
                del missing[1]["members"]["1"]
                incomplete = check(missing)
                self.assertEqual(incomplete["status"], "unavailable")
                self.assertEqual(incomplete["captures"]["after"]["missing_members"], ["1"])
                self.assertEqual(incomplete["stock_conservation"]["status"], "unavailable")

                wrong = deepcopy(captures)
                wrong[1]["inventory"][1]["count"] = 2
                expect["quartz_application"]["after"]["stock"]["4340"] = 2
                inflated = check(wrong)
                self.assertEqual(inflated["status"], "failed")
                self.assertEqual(inflated["captures"]["after"]["status"], "passed")
                self.assertEqual(inflated["stock_conservation"]["items"][1]["net_delta"], 1)
                expect["quartz_application"]["after"]["stock"]["4340"] = 1

                missing_stock = deepcopy(captures)
                missing_stock[1]["inventory"].pop(1)
                unavailable = check(missing_stock)
                self.assertEqual(unavailable["status"], "unavailable")
                self.assertIsNone(unavailable["stock_conservation"]["items"][1]["net_delta"])

                trace["events"][-1]["member_preset_sha256"]["1"] = presets["0"][1]
                crossed = check(captures)
                self.assertEqual(crossed["status"], "failed")
                self.assertIn("operation_sha256", crossed["authored_presets"]["members"]["1"]["mismatches"])

    def test_authored_quartz_application_gates_slot_intent_and_stock_independently(self):
        for game in ("sky1", "sky2"):
            with self.subTest(game=game), patch("structured_gameplay_acceptance.quartz_catalog_module") as module:
                module.return_value.ordinary_quartz_elements.return_value = ELEMENTS
                module.return_value.ITEM_TABLE_PINS = {game: "1" * 64}
                expect, trace, receipt, captures = quartz_application_inputs(game)
                preset = plan_preset(captures[0], ["0=empty"], {})
                authored = pin_authored_preset(expect, trace, preset)
                tools = dict(launch_receipt=receipt, quartz_preset=authored, quartz_tables=Path("copied-tables"))

                def check(observations, **overrides):
                    report = evaluate(expect, trace, quartz_captures=bind_quartz_captures(trace, observations),
                                      **dict(tools, **overrides))
                    decision = report["coverage"]["quartz_preset_applied"]
                    self.assertEqual(report["status"], decision["status"])
                    return decision

                passed = check(captures)
                self.assertEqual(passed["authored_preset"]["status"], "passed")
                self.assertEqual(passed["stock_conservation"]["items"], [
                    {"item_id": 4340, "equipped_delta": -1, "inventory_delta": 1, "net_delta": 0, "status": "passed"}])
                self.assertEqual(check(captures, quartz_tables=None)["stock_conservation"]["status"], "unavailable")
                self.assertEqual(check(captures, quartz_preset=None)["authored_preset"]["missing"], ["preset_file"])

                wrong = plan_preset(captures[0], ["1=empty"], {})
                wrong_decision = check(captures, quartz_preset=pin_authored_preset(expect, trace, wrong))
                self.assertEqual(wrong_decision["status"], "failed")
                self.assertEqual([row["index"] for row in wrong_decision["authored_preset"]["slot_mismatches"]], [0, 1])
                pin_authored_preset(expect, trace, preset)
                trace["events"][-1]["preset_sha256"] = "0" * 64
                self.assertEqual(check(captures)["authored_preset"]["mismatches"], ["operation_sha256", "file_sha256"])
                pin_authored_preset(expect, trace, preset)

                augmented = deepcopy(captures)
                augmented[1]["inventory"][0]["count"] = 3
                expect["quartz_application"]["after"]["stock"]["4340"] = 3
                inflated = check(augmented)
                self.assertEqual(inflated["captures"]["after"]["status"], "passed")
                self.assertEqual(inflated["stock_conservation"]["items"][0]["net_delta"], 1)
                self.assertEqual(inflated["status"], "failed")

                del expect["quartz_application"]["after"]["stock"]["4340"]
                del expect["quartz_application"]["after"]["acquisition_marks"]["4340"]
                augmented[1]["inventory"].pop(0)
                missing = check(augmented)
                self.assertEqual(missing["status"], "unavailable")
                self.assertIsNone(missing["stock_conservation"]["items"][0]["inventory_delta"])

    def test_receipt_linked_quartz_application_checks_both_sky_layouts(self):
        for game in ("sky1", "sky2"):
            with self.subTest(game=game):
                expect, trace, receipt, captures = quartz_application_inputs(game)
                bound = bind_quartz_captures(trace, captures)
                report = evaluate(expect, trace, launch_receipt=receipt, quartz_captures=bound)
                checked = report["coverage"]["quartz_preset_applied"]
                self.assertEqual(report["status"], "passed")
                self.assertFalse(report["fresh_live_acceptance"])
                self.assertEqual(checked["operation"], "apply-01")
                self.assertEqual(checked["captures"]["before"]["stock"][0]["observed"], 1)
                self.assertEqual(checked["captures"]["after"]["stock"][0]["observed"], 2)
                self.assertEqual(evaluate(expect, trace, launch_receipt=receipt)["status"], "unavailable")
                self.assertEqual(evaluate(expect, trace, quartz_captures=bound)["status"], "unavailable")

    def test_loadouts_scope_checks_receipt_and_application_without_combat(self):
        for game in ("sky1", "sky2"):
            with self.subTest(game=game):
                expect, trace, receipt, captures = quartz_application_inputs(game)
                expect, trace = loadouts_scope_inputs(expect, trace)
                bound = bind_quartz_captures(trace, captures)
                report = evaluate(expect, trace, launch_receipt=receipt, quartz_captures=bound)
                self.assertEqual(report["status"], "passed")
                self.assertFalse(report["fresh_live_acceptance"])
                self.assertEqual(report["combat"]["status"], "unavailable")
                self.assertEqual(set(report["coverage"]), {"game_launched", "scenario_loaded", "quartz_preset_applied"})
                self.assertEqual(evaluate(expect, trace, quartz_captures=bound)["status"], "unavailable")
                with self.assertRaisesRegex(ValueError, "Details export requires combat"):
                    details_encounter(trace, report)
                with self.assertRaisesRegex(ValueError, "scope differs"):
                    evaluate(expect, dict(trace, scenario_scope="combat"), launch_receipt=receipt, quartz_captures=bound)
                wrong = deepcopy(trace)
                wrong["events"][1]["scene"] = "unrelated-scene"
                self.assertEqual(evaluate(expect, wrong, launch_receipt=receipt, quartz_captures=bound)["status"], "failed")
                with self.assertRaisesRegex(ValueError, "cannot contain combat expectations"):
                    evaluate(dict(expect, outcome="win"), trace, launch_receipt=receipt, quartz_captures=bound)

    def test_active_journals_verify_independent_quartz_evidence_for_both_sky_layouts(self):
        for game in ("sky1", "sky2"):
            with self.subTest(game=game), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                expect, trace, receipt, captures = quartz_application_inputs(game)
                combat, telemetry = inputs("horizon-effects")
                for key in ("game", "build_sha256", "scenario", "save", "scene", "quartz_application"):
                    combat[key] = expect[key]
                bound_captures = bind_quartz_captures(trace, captures)
                trace["combatants"] = telemetry["combatants"]
                events = [*trace["events"][:2], trace["events"][-1]]
                start_at = datetime.fromisoformat("2026-12-02T20:00:07Z")
                events.extend(dict(row, session=trace["session"], observed_at=(start_at + timedelta(seconds=index)).isoformat())
                              for index, row in enumerate(telemetry["events"][1:]))
                trace["events"] = [dict(row, seq=index) for index, row in enumerate(events)]
                loadouts, loadouts_trace = loadouts_scope_inputs(combat, trace)
                loadouts.pop("action_effects")
                fight_id = next(row["encounter"] for row in trace["events"] if row["kind"] == "combat_started")

                def save(name, document):
                    path = root / name
                    path.write_bytes(json.dumps(document).encode("utf-8"))
                    return path

                def digest(path):
                    return hashlib.sha256(path.read_bytes()).hexdigest()

                receipt_path = save("launch.json", receipt)
                before, after = [save(f"{point}.json", capture) for point, capture in zip(("before", "after"), captures)]
                seal_ref = {"path": receipt_path.name, "sha256": digest(receipt_path)}
                files = {"quartz_captures": [before.name, after.name],
                         "input_sha256": {"quartz_captures": [digest(before), digest(after)]}}
                for scope, want, export in (("encounters", combat, trace), ("loadouts", loadouts, loadouts_trace)):
                    with self.subTest(scope=scope):
                        expectation = save(f"{scope}-expect.json", want)
                        source = root / f"{scope}.jsonl"
                        payload = journal_payload(export, export["events"])
                        source.write_bytes(payload)
                        new_output = root / f"{scope}-sealed.jsonl"
                        withheld = root / f"{scope}-withheld.jsonl"
                        entry = {"expectation": expectation.name, "sha256": digest(expectation)}
                        manifest = {"format": "fdkss.structured-gameplay.journal-seal", "version": 1,
                                    "journal": source.name, "journal_sha256": digest(source), "launch_receipt": seal_ref,
                                    scope: {fight_id: entry} if scope == "encounters" else entry}
                        path = root / f"{scope}-seal.json"
                        result = seal_gameplay_journal(save(path.name, manifest), withheld)
                        self.assertEqual(result["status"], "unavailable")
                        entry.update(files)
                        modified = after.read_bytes()
                        after.write_bytes(modified + b"\n")
                        result = seal_gameplay_journal(save(path.name, manifest), withheld)
                        self.assertEqual(result["status"], "failed")
                        check = result[scope][fight_id] if scope == "encounters" else result[scope]
                        self.assertEqual(check["mismatches"][0]["input"], "quartz_captures[1]")
                        self.assertFalse(withheld.exists())
                        after.write_bytes(modified)
                        result = seal_gameplay_journal(path, new_output)
                        self.assertEqual(result["status"], "passed")
                        self.assertTrue(new_output.read_bytes().startswith(payload))
                        decoded, _, capture = read_trace_journal(new_output)
                        accepted = evaluate_trace_journal(want, decoded, capture, launch_receipt=receipt,
                                                          quartz_captures=bound_captures)
                        self.assertEqual(accepted["status"], "passed")
                        self.assertFalse(accepted["fresh_live_acceptance"])
                        self.assertEqual(accepted["coverage"]["quartz_preset_applied"]["operation"], "apply-01")

                mixed = {"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": [
                    {"expectation": "encounters-expect.json", "journal": "encounters-sealed.jsonl", "journal_encounter": fight_id,
                     "launch_receipt": receipt_path.name, **files},
                    {"expectation": "loadouts-expect.json", "journal": "loadouts-sealed.jsonl",
                     "launch_receipt": receipt_path.name, **files}]}
                batch_path = save("batch.json", mixed)
                replay = root / "replay.json"
                accepted = evaluate_details_batch(batch_path, replay)
                self.assertEqual(accepted["status"], "passed")
                self.assertEqual(accepted["session_checks"][0]["status"], "passed")
                self.assertEqual(accepted["entries"][1]["combat"]["status"], "unavailable")
                self.assertNotIn("details_encounter", accepted["entries"][1])
                self.assertEqual(len(json.loads(replay.read_bytes())), 1)

                # Re-pin a mutated artifact in the batch. The operation still binds to its original capture.
                unverified = save("after.json", dict(captures[1], process=dict(receipt["process"], pid=412)))
                files["input_sha256"]["quartz_captures"][1] = digest(unverified)
                refused = root / "refused.json"
                rejected = evaluate_details_batch(save(batch_path.name, mixed), refused)
                self.assertEqual(rejected["status"], "failed")
                for report in rejected["entries"]:
                    result = report["coverage"]["quartz_preset_applied"]
                    self.assertEqual(result["captures"]["after"]["capture_mismatches"], ["process", "sha256"])
                self.assertFalse(refused.exists())

    def test_details_batch_gates_on_loadouts_entries_and_exports_only_encounters(self):
        expect, trace, receipt, captures = quartz_application_inputs("sky2")
        expect, trace = loadouts_scope_inputs(expect, trace)
        bind_quartz_captures(trace, captures)
        combat, combat_trace = inputs("horizon-effects")
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)

            def write(name, document):
                path = directory / name
                path.write_text(json.dumps(document), encoding="utf-8")
                return path

            loadout = {"expectation": "loadout.json", "trace": "loadout-trace.json",
                       "launch_receipt": "launch.json", "quartz_captures": ["before.json", "after.json"]}
            fight = {"expectation": "combat.json", "trace": "combat-trace.json"}
            for name, value in (("loadout.json", expect), ("loadout-trace.json", trace), ("launch.json", receipt),
                                ("before.json", captures[0]), ("after.json", captures[1]),
                                ("combat.json", combat), ("combat-trace.json", combat_trace)):
                write(name, value)
            manifest = {"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": [loadout, fight]}
            output = directory / "replay.json"
            report = evaluate_details_batch(write("batch.json", manifest), output)
            self.assertEqual(report["status"], "passed")
            self.assertEqual(report["entries"][0]["combat"]["status"], "unavailable")
            self.assertNotIn("details_encounter", report["entries"][0])
            self.assertEqual(len(json.loads(output.read_bytes())), 1)
            refused = directory / "refused.json"
            capture_pins = [hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in loadout["quartz_captures"]]
            loadout["input_sha256"] = {"quartz_captures": capture_pins}
            self.assertEqual(evaluate_details_batch(write("batch.json", manifest), directory / "pinned.json")["entries"][0]
                             ["quartz_input_sha256"]["quartz_captures"], capture_pins)
            loadout["input_sha256"] = {"quartz_captures": capture_pins[::-1]}
            rejected = evaluate_details_batch(write("batch.json", manifest), refused)
            self.assertEqual(rejected["status"], "failed")
            self.assertEqual(rejected["entries"][0]["input_identity"]["mismatches"], [
                {"input": "quartz_captures[0]", "expected": capture_pins[1], "observed": capture_pins[0]},
                {"input": "quartz_captures[1]", "expected": capture_pins[0], "observed": capture_pins[1]},
            ])
            self.assertFalse(refused.exists())
            del loadout["input_sha256"]
            loadouts = dict(manifest, entries=[loadout, loadout])
            empty = evaluate_details_batch(write("only-loadouts.json", loadouts), refused)
            self.assertEqual(empty["status"], "unavailable")
            self.assertIn("no combat", empty["details_export"]["reason"])
            self.assertFalse(refused.exists())

            combat["game"], combat_trace["game"] = "sky2", "sky2"
            combat_trace.update(session=trace["session"], producer=trace["producer"])
            for row in combat_trace["events"]:
                row["session"] = trace["session"]
                if "observed_at" in row:
                    at = datetime.fromisoformat(row["observed_at"]) + timedelta(hours=20, minutes=1)
                    row["observed_at"] = at.isoformat()
            combat, combat_trace, combat_receipt = supported_trace(combat, combat_trace, expect["build_sha256"])
            fight["launch_receipt"] = "fight-launch.json"
            for name, value in (("combat.json", combat), ("combat-trace.json", combat_trace),
                                ("fight-launch.json", combat_receipt)):
                write(name, value)
            report = evaluate_details_batch(write("batch.json", manifest), directory / "same-session.json")
            self.assertEqual(report["status"], "passed")
            self.assertEqual(report["session_checks"][0]["status"], "passed")

            trace["events"][1]["scene"] = "unrelated-scene"
            write("loadout-trace.json", trace)
            self.assertEqual(evaluate_details_batch(directory / "batch.json", refused)["status"], "failed")
            self.assertFalse(refused.exists())

    def test_details_batch_gates_on_pinned_offline_loadouts_and_retains_coverage(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def write(name, value):
                path = root / name
                path.write_text(json.dumps(value), encoding="utf-8")
                return path

            entries = []
            for game in ("sky1", "sky2"):
                expect, comparison = saved_quartz_comparison_fixture(game)
                path = write(f"{game}-comparison.json", comparison)
                expectation = write(f"{game}-expect.json", expect)
                entries.append({"expectation": expectation.name, "quartz_saved_comparison": path.name,
                                "input_sha256": {"quartz_saved_comparison": hashlib.sha256(path.read_bytes()).hexdigest()}})
            expect, trace = inputs("action-history")
            entries.insert(1, {"expectation": write("combat-expect.json", expect).name,
                               "trace": write("combat-trace.json", trace).name})
            manifest = {"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": entries}
            batch = write("batch.json", manifest)
            replay = root / "replay.json"
            report = evaluate_details_batch(batch, replay)
            self.assertEqual(report["status"], "passed")
            self.assertEqual(len(json.loads(replay.read_bytes())), 1)
            self.assertNotIn("session_checks", report)
            for entry in (report["entries"][0], report["entries"][2]):
                self.assertIsNone(entry["session"])
                self.assertEqual(entry["combat"]["status"], "unavailable")
                self.assertEqual(entry["coverage"]["game_launched"]["status"], "unavailable")
                self.assertEqual(entry["input_identity"]["status"], "passed")
                self.assertEqual(entry["loadouts_source_sha256"], entry["sky_saved_quartz_comparison"]["comparison_sha256"])
                self.assertNotIn("details_encounter", entry)

            refused = root / "refused.json"
            path.write_bytes(path.read_bytes() + b"\n")
            result = evaluate_details_batch(batch, refused)
            self.assertEqual(result["status"], "failed")
            [mismatch] = result["entries"][2]["input_identity"]["mismatches"]
            self.assertEqual(mismatch["input"], "quartz_saved_comparison")
            self.assertFalse(refused.exists())

            comparison["inventory"] = []
            write(path.name, comparison)
            del entries[2]["input_sha256"]
            result = evaluate_details_batch(write("batch.json", manifest), refused)
            self.assertEqual(result["status"], "unavailable")
            self.assertEqual(result["entries"][2]["sky_saved_quartz_comparison"]["stock"][0]["status"], "unavailable")
            self.assertFalse(refused.exists())

            entries[2]["launch_receipt"] = "irrelevant.json"
            with self.assertRaisesRegex(ValueError, "standalone Loadouts entries do not accept"):
                evaluate_details_batch(write("batch.json", manifest), refused)

    def test_quartz_application_refuses_wrong_capture_and_distinguishes_missing_evidence(self):
        expect, trace, receipt, captures = quartz_application_inputs("sky2")
        for field, value in (("session", "another-session"), ("save", "another-save"),
                             ("process", dict(receipt["process"], creation_filetime=receipt["process"]["creation_filetime"] + 1))):
            with self.subTest(field=field):
                wrong = [captures[0], dict(captures[1], **{field: value})]
                result = evaluate(expect, trace, launch_receipt=receipt, quartz_captures=bind_quartz_captures(trace, wrong))
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["coverage"]["quartz_preset_applied"]["captures"]["after"]["capture_mismatches"], [field])
        missing = deepcopy(captures)
        del missing[0]["process"]
        del missing[1]["inventory"][0]["acquisition_mark"]
        result = evaluate(expect, trace, launch_receipt=receipt, quartz_captures=bind_quartz_captures(trace, missing))
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["coverage"]["quartz_preset_applied"]["captures"]["before"]["missing_capture_fields"], ["process"])
        early = [captures[0], dict(captures[1], observed_at="2026-12-02T20:00:04.999999Z")]
        result = evaluate(expect, trace, launch_receipt=receipt, quartz_captures=bind_quartz_captures(trace, early))
        self.assertEqual(result["status"], "failed")
        self.assertTrue(result["coverage"]["quartz_preset_applied"]["timestamps_out_of_order"])
        bound = bind_quartz_captures(trace, captures)
        trace["events"][-1]["before_sha256"] = "0" * 64
        result = evaluate(expect, trace, launch_receipt=receipt, quartz_captures=bound)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["coverage"]["quartz_preset_applied"]["captures"]["before"]["capture_mismatches"], ["sha256"])

    def test_combat_corpus_keeps_recorded_and_fixture_replay_coverage_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            manifest_path = root / "corpus.json"
            entries = []
            for game, build in pinned_games().items():
                export = compact_export(game, build)
                name = f"{game}.json"
                kind = "compact"
                if game == "kyoto":
                    header = {key: export[key] for key in ("version", "sources", "build_sha256")}
                    header.update(format="fdkss.combat-observation-journal-replay", journal_number=1)
                    payload = "".join(json.dumps(row) + "\n" for row in (header, *export["records"])).encode()
                    digest = hashlib.sha256(payload).hexdigest()
                    footer = {"records": len(export["records"]), "sha256": digest, "open_window_id": None}
                    raw = payload + (json.dumps(footer) + "\n").encode()
                    name, kind = "kyoto.jsonl", "sealed"
                else:
                    raw = json.dumps(export).encode()
                    digest = hashlib.sha256(raw).hexdigest()
                (root / name).write_bytes(raw)
                entries.append(dict(game=game, path=name, origin="recorded" if game == "sky2" else "fixture",
                                    kind=kind, sha256=digest))

            def check(rows):
                manifest_path.write_text(json.dumps(dict(format="fdkss.structured-gameplay.combat-corpus",
                                                         version=1, entries=rows)), encoding="utf8")
                return evaluate_combat_corpus(manifest_path)

            report = check(entries)
            self.assertEqual(report["status"], "passed")
            self.assertFalse(report["fresh_live_acceptance"])
            self.assertEqual(report["games"]["sky2"]["recorded_replay"]["status"], "passed")
            self.assertEqual(report["games"]["sky2"]["fixture_replay"]["status"], "unavailable")
            self.assertEqual(report["games"]["sky1"]["recorded_replay"]["status"], "unavailable")
            self.assertTrue(all(row["details"]["status"] == "unavailable" for row in report["games"].values()))
            kyoto = next(row["observation"] for row in report["entries"] if row["game"] == "kyoto")
            self.assertEqual(kyoto["sampled_boundaries"], {"observed_start": 1, "observed_end": 1})
            self.assertEqual(check(entries[:-1])["status"], "unavailable")
            self.assertEqual(check([dict(entries[0], path="missing.json"), *entries[1:]])["entries"][0]["status"], "unavailable")
            changed = check([dict(entries[0], sha256="0" * 64), *entries[1:]])
            self.assertEqual(changed["status"], "failed")
            self.assertIn("digest differs", changed["entries"][0]["reason"])
            mislabeled = check([dict(entries[0], game=entries[1]["game"]), *entries[1:]])
            self.assertIn("build differs", mislabeled["entries"][0]["reason"])
            with self.assertRaisesRegex(ValueError, "duplicate export digest"):
                check([*entries, entries[0]])

    def test_archived_launch_preserves_all_title_and_scope_boundaries(self):
        runs = []
        for pid, (game, build) in enumerate(pinned_games().items(), 100):
            saved_field = game == 'sky2'
            runs.append(dict(trial=f'{game}-01', game=game, scenario='saved-field' if saved_field else 'core-lifecycle',
                             receipt_status='passed', receipt_sha256='a' * 64, saved_field_trace_sha256='b' * 64 if saved_field else None,
                             launch=dict(status='passed', pid=pid, creation_filetime=110, build_sha256=build,
                                         identity_sha256='c' * 64, launch_completed_utc='2026-11-16T10:00:00Z',
                                         bound_utc='2026-11-16T10:00:02Z')))
        document = dict(format='fdkss.game-test-launch-evidence', version=1, fresh_live_acceptance=False, runs=runs,
                        matrix=dict(sha256='d' * 64, status='passed', errors=[], errors_omitted=0))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'archive.json'

            def check(value):
                path.write_text(json.dumps(value), encoding='utf8')
                return archived_launch_result(path)

            report = check(document)
            self.assertEqual(report['status'], 'passed')
            self.assertFalse(report['fresh_live_acceptance'])
            self.assertEqual(set(report['games']), set(pinned_games()))
            for game, value in report['games'].items():
                self.assertEqual(value['archived_launch']['status'], 'passed')
                self.assertEqual(value['archived_saved_field']['status'], 'passed' if game == 'sky2' else 'unavailable')
                for scope in ('supported_launch', 'active_gameplay', 'details', 'loadouts'):
                    self.assertEqual(value[scope]['status'], 'unavailable')
            missing = check(dict(document, runs=runs[:-1]))
            self.assertEqual(missing['status'], 'unavailable')
            self.assertEqual(missing['games'][runs[-1]['game']]['archived_launch']['counts'], {})
            failed_run = dict(runs[-1], saved_field_trace_sha256=None, launch=dict(status='failed', reason='identity differs'))
            failed = check(dict(document, runs=runs[:-1] + [failed_run]))
            self.assertEqual(failed['status'], 'failed')
            invalid_cases = [
                (dict(document, fresh_live_acceptance=True), 'invalid archived launch evidence'),
                (dict(document, matrix=dict(document['matrix'], status='failed')), 'audited pinned trial'),
                (dict(document, runs=[dict(runs[0], launch=dict(runs[0]['launch'], build_sha256='f' * 64))]),
                 'audited pinned trial'),
                (dict(document, runs=[runs[0], dict(runs[1], launch=dict(runs[1]['launch'], pid=runs[0]['launch']['pid']))]),
                 'duplicate archived launch process binding'),
            ]
            for invalid, message in invalid_cases:
                with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                    check(invalid)

    def test_saved_sky_quartz_conservation_accounts_for_the_whole_transfer(self):
        for game in ("sky1", "sky2"):
            with self.subTest(game=game), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "comparison.json"

                def audit(expect, document):
                    expect["sky_saved_quartz_comparison"]["conserve_stock"] = [3900]
                    path.write_text(json.dumps(document), encoding="utf-8")
                    return evaluate_saved_quartz_comparison(expect, path)

                expect, comparison = saved_quartz_comparison_fixture(game)
                report = audit(expect, comparison)
                self.assertEqual(report["status"], "passed")
                [row] = report["sky_saved_quartz_comparison"]["conservation"]
                self.assertEqual(row, {"item_id": 3900, "equipped_delta": 1, "inventory_delta": -1,
                                       "net_delta": 0, "status": "passed"})
                expect, comparison = saved_quartz_comparison_fixture(game, transfer=True)
                report = audit(expect, comparison)
                self.assertEqual(report["status"], "passed")
                [row] = report["sky_saved_quartz_comparison"]["conservation"]
                self.assertEqual((row["equipped_delta"], row["inventory_delta"], row["net_delta"]), (0, 0, 0))

                expect, comparison = saved_quartz_comparison_fixture(game, transfer=True, added_stock=1)
                report = audit(expect, comparison)
                preview = report["sky_saved_quartz_comparison"]
                self.assertEqual(report["status"], "failed")
                self.assertTrue(all(row["status"] == "passed" for row in (*preview["characters"], *preview["stock"])))
                self.assertEqual(preview["conservation"][0]["net_delta"], 1)

                del comparison["inventory"]
                report = audit(expect, comparison)
                self.assertEqual(report["status"], "unavailable")
                [row] = report["sky_saved_quartz_comparison"]["conservation"]
                self.assertEqual((row["equipped_delta"], row["inventory_delta"], row["net_delta"]), (0, None, None))
                expect, comparison = saved_quartz_comparison_fixture(game, ambiguous=True, transfer=True)
                report = audit(expect, comparison)
                self.assertEqual(report["status"], "unavailable")
                [row] = report["sky_saved_quartz_comparison"]["conservation"]
                self.assertEqual((row["equipped_delta"], row["inventory_delta"], row["net_delta"]), (None, 0, None))

    def test_unattributed_hp_loss_requires_explicit_ordered_encounter_observations(self):
        expect, trace = inputs("horizon-effects")
        early = {"target": "party-leader", "hp_before": 49, "hp_after": 40}
        late = {"target": "secondary-target", "hp_before": 25, "hp_after": 0}
        expect["unattributed_hp_loss"] = [early, late]
        self.assertEqual(evaluate(expect)["coverage"]["hp_loss_observed"]["status"], "unavailable")
        self.assertEqual(evaluate(expect, trace)["coverage"]["hp_loss_observed"]["status"], "failed")
        trace["unavailable"] = {"hp_loss_observed": "producer supplied samples only"}
        self.assertEqual(evaluate(expect, trace)["status"], "unavailable")
        del trace["unavailable"]
        end = trace["events"].pop()
        scope = {"kind": "hp_loss_observed", "session": end["session"], "encounter": end["encounter"],
                 "observed_at": end["observed_at"]}
        first, second = {**scope, **early, "loss": "first"}, {**scope, **late, "loss": "second"}

        def put(*rows):
            trace["events"][10:] = [{**row, "seq": index} for index, row in enumerate(rows, 10)]
            return evaluate(expect, trace)

        report = put(first, second, end)
        self.assertEqual(report["status"], "passed")
        partial = dict(trace, events=trace["events"][:-2])
        loss = evaluate(expect, partial, partial_journal=True)["coverage"]["hp_loss_observed"]
        self.assertEqual(loss["status"], "unavailable")
        self.assertEqual(loss["observed"][0]["amount"], 9)
        partial["events"][-1] = dict(second, seq=10)
        self.assertEqual(evaluate(expect, partial, partial_journal=True)["coverage"]["hp_loss_observed"]["status"], "failed")
        self.assertEqual([row["amount"] for row in report["coverage"]["hp_loss_observed"]["observed"]], [9, 25])
        events = details_encounter(trace, report)["events"]
        self.assertEqual([row["kind"] for row in events[-2:]], ["HpLoss", "HpLoss"])
        self.assertTrue(all(row["sourceId"] is None and row["actionId"] is None for row in events[-2:]))
        self.assertNotIn("resolvedAmount", events[-1])
        self.assertEqual(put(second, first, end)["status"], "failed")
        self.assertEqual(put(first, {**second, "encounter": "other"}, end)["coverage"]["hp_loss_observed"]["sequences"], [11])
        self.assertEqual(put(first, end, second)["coverage"]["hp_loss_observed"]["sequences"], [12])
        with self.assertRaisesRegex(ValueError, "duplicate HP loss"):
            put(first, first, end)
        with self.assertRaisesRegex(ValueError, "invalid observed HP loss"):
            put(first, {**second, "hp_after": 25}, end)
        with self.assertRaisesRegex(ValueError, "cannot carry attributed"):
            put({**first, "action": "act-1"}, second, end)

        put(first, second, end)
        del expect["action_effects"]
        trace["events"] = [{**row, "seq": index} for index, row in enumerate(
            event for event in trace["events"] if event["kind"] != "effect_applied")]
        report = evaluate(expect, trace)
        self.assertEqual(report["status"], "passed")
        self.assertEqual([row["kind"] for row in details_encounter(trace, report)["events"]],
                         ["ActionObserved", "ActionObserved", "HpLoss", "HpLoss"])

    def test_saved_sky_party_comparison_uses_exact_changes_and_observed_stock(self):
        for game in ("sky1", "sky2"):
            with self.subTest(game=game), tempfile.TemporaryDirectory() as tmp:
                expect, comparison = saved_quartz_comparison_fixture(game)
                path = Path(tmp) / "comparison.json"

                def audit(document):
                    path.write_text(json.dumps(document), encoding="utf-8")
                    return evaluate_saved_quartz_comparison(expect, path)

                report = audit(comparison)
                self.assertEqual(report["status"], "passed")
                self.assertFalse(report["fresh_live_acceptance"])
                self.assertEqual(report["coverage"]["scenario_loaded"]["status"], "unavailable")
                verified = report["sky_saved_quartz_comparison"]
                self.assertEqual([(row["char_id"], row["state"]) for row in verified["characters"]],
                                 [(5, "changed"), (8, "changed"), (12, "unchanged")])
                self.assertEqual(verified["stock"][0]["status"], "passed")
                absent = deepcopy(comparison)
                del absent["inventory"]
                self.assertEqual(audit(absent)["status"], "unavailable")
                changed = deepcopy(comparison)
                changed["inventory"][0]["after"]["acquisition_mark"] = False
                bad = audit(changed)["sky_saved_quartz_comparison"]["stock"][0]
                self.assertEqual((bad["status"], bad["mismatches"]), ("failed", ["after.acquisition_mark"]))
                del changed["inventory"][0]["after"]["acquisition_mark"]
                self.assertEqual(audit(changed)["status"], "unavailable")
                changed["characters"][2].update(state="changed", changes=[{
                    "index": 0, "before_item": 0, "after_item": 3900, "before_level": 0, "after_level": 0,
                }])
                self.assertEqual(audit(changed)["status"], "failed")
                changed["after"]["excluded_records"] += 1
                with self.assertRaisesRegex(ValueError, "inconsistent saved Quartz character inventory"):
                    audit(changed)

                expect, ambiguous = saved_quartz_comparison_fixture(game, ambiguous=True)
                report = audit(ambiguous)
                self.assertEqual(report["status"], "unavailable")
                character = report["sky_saved_quartz_comparison"]["characters"][1]
                self.assertEqual((character["char_id"], character["state"], character["observed_changes"]), (8, "ambiguous", None))
                ambiguous["before"]["source"]["sha256"] = "0" * 64
                with self.assertRaisesRegex(ValueError, "before copy identity"):
                    audit(ambiguous)

    def test_resolved_damage_preserves_unknown_and_requires_observed_effect_evidence(self):
        expect, trace = inputs("horizon-effects")
        expect["action_resolved_damage"] = [
            {"target": "training-target", "amount": 17, "resolved_amount": 17},
            {"target": "training-target", "amount": 14, "resolved_amount": 31},
            {"target": "secondary-target", "amount": 0, "resolved_amount": None},
        ]
        self.assertEqual(evaluate(expect)["coverage"]["action_resolved_damage"]["status"], "unavailable")
        self.assertEqual(evaluate(expect, trace)["status"], "unavailable")
        full, capped, missing = (trace["events"][seq] for seq in (4, 7, 8))
        full["resolved_amount"] = 17
        capped["resolved_amount"] = 31
        report = evaluate(expect, trace)
        self.assertEqual(report["status"], "passed")
        self.assertEqual([row["resolved_amount"] for row in report["coverage"]["action_resolved_damage"]["observed"]],
                         [17, 31, None])
        details = {row.get("rawEffectId"): row for row in details_encounter(trace, report)["events"]}
        self.assertEqual((details[capped["effect"]]["resolvedAmount"], details[capped["effect"]]["effectiveAmount"]), (31, 14))
        self.assertNotIn("resolvedAmount", details[missing["effect"]])
        capped["resolved_amount"] = None
        self.assertEqual(evaluate(expect, trace)["status"], "unavailable")
        capped["resolved_amount"] = 30
        self.assertEqual(evaluate(expect, trace)["status"], "failed")
        capped["resolved_amount"] = 31
        missing["resolved_amount"] = 0
        self.assertEqual(evaluate(expect, trace)["status"], "failed")
        expect["action_resolved_damage"][2]["resolved_amount"] = 0
        report = evaluate(expect, trace)
        self.assertEqual(report["status"], "passed")
        events = details_encounter(trace, report)["events"]
        self.assertEqual(next(row for row in events if row.get("rawEffectId") == missing["effect"])["resolvedAmount"], 0)
        for bad in (True, -1, 2**31):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "invalid observed resolved damage"):
                capped["resolved_amount"] = bad
                evaluate(expect, trace)
        capped["resolved_amount"] = 31
        trace["events"][9]["resolved_amount"] = 4
        with self.assertRaisesRegex(ValueError, "invalid observed resolved damage"):
            evaluate(expect, trace)
        del expect["action_effects"]
        with self.assertRaisesRegex(ValueError, "requires action_effects"):
            evaluate(expect, trace)

    def test_damage_class_coverage_preserves_unknown_and_checks_each_hit(self):
        expect, trace = inputs("horizon-effects")
        expect["action_damage_classes"] = [
            {"target": "training-target", "amount": 17, "damage_class": "physical"},
            {"target": "training-target", "amount": 14, "damage_class": "arts"},
            {"target": "secondary-target", "amount": 0, "damage_class": "unknown"},
        ]
        self.assertEqual(evaluate(expect)["coverage"]["action_damage_classes"]["status"], "unavailable")
        self.assertEqual(evaluate(expect, trace)["status"], "unavailable")
        physical, arts = trace["events"][4], trace["events"][7]
        physical.update(damage_class="physical", damage_class_provenance="fixture:first-effect")
        arts.update(damage_class="arts", damage_class_provenance="fixture:second-effect")
        report = evaluate(expect, trace)
        self.assertEqual(report["status"], "passed")
        details = {row.get("rawEffectId"): row for row in details_encounter(trace, report)["events"]}
        self.assertEqual(details[physical["effect"]]["damageClass"], "Physical")
        self.assertEqual(details[arts["effect"]]["damageClassProvenance"], "fixture:second-effect")
        self.assertNotIn("damageClass", details[trace["events"][8]["effect"]])
        self.assertEqual([row["damage_class"] for row in report["coverage"]["action_damage_classes"]["observed"]],
                         ["physical", "arts", "unknown"])

        arts["damage_class"] = "other"
        self.assertEqual(evaluate(expect, trace)["status"], "failed")
        del arts["damage_class"]
        with self.assertRaisesRegex(ValueError, "invalid observed damage classification"):
            evaluate(expect, trace)
        del arts["damage_class_provenance"]
        self.assertEqual(evaluate(expect, trace)["status"], "unavailable")
        arts["damage_class"] = "arts"
        with self.assertRaisesRegex(ValueError, "requires provenance"):
            evaluate(expect, trace)
        arts["damage_class_provenance"] = "fixture:second-effect"
        physical["hp_after"], arts["hp_after"] = 24, 3
        report = evaluate(expect, trace)
        self.assertEqual(report["coverage"]["effect_applied"]["status"], "passed")
        self.assertEqual(report["coverage"]["action_damage_classes"]["status"], "failed")

        trace["events"][9].update(damage_class="physical", damage_class_provenance="fixture:unrelated")
        with self.assertRaisesRegex(ValueError, "invalid observed damage classification"):
            evaluate(expect, trace)
        del expect["action_effects"]
        with self.assertRaisesRegex(ValueError, "requires action_effects"):
            evaluate(expect, trace)

    def test_resource_changes_require_exact_ordered_observations_and_action_scope(self):
        expect, trace = inputs("horizon-effects")
        ep = {"target": "party-leader", "resource": "EP", "before": 24, "after": 18}
        cp = {"target": "other-member", "resource": "CP", "before": 40, "after": 48}
        expect["action_resource_changes"] = [ep, cp]
        end = trace["events"].pop()
        scope = {"session": trace["session"], "encounter": end["encounter"], "kind": "resource_changed",
                 "action": "act-1", "actor": "party-leader", "observed_at": end["observed_at"]}
        spend = {**scope, **ep, "change": "spend"}
        gain = {**scope, **cp, "change": "gain"}

        def put(*rows):
            trace["events"][10:] = [{**row, "seq": index} for index, row in enumerate(rows, 10)]
            return evaluate(expect, trace)

        self.assertEqual(put(end)["coverage"]["resource_changed"]["status"], "failed")
        trace["unavailable"] = {"resource_changed": "only unlinked resource polls available"}
        self.assertEqual(put(end)["status"], "unavailable")
        del trace["unavailable"]
        result = put(spend, gain, end)
        self.assertEqual(result["status"], "passed")
        partial = dict(trace, events=trace["events"][:-2])
        resources = evaluate(expect, partial, partial_journal=True)["coverage"]["resource_changed"]
        self.assertEqual(resources["status"], "unavailable")
        self.assertEqual(resources["observed"][0]["delta"], -6)
        partial["events"][-1] = dict(gain, seq=10)
        self.assertEqual(evaluate(expect, partial, partial_journal=True)["coverage"]["resource_changed"]["status"], "failed")
        self.assertEqual([row["delta"] for row in result["coverage"]["resource_changed"]["observed"]], [-6, 8])
        self.assertEqual(put(gain, spend, end)["status"], "failed")
        self.assertEqual(put({**spend, "before": 25, "after": 19}, gain, end)["status"], "failed")
        for field, replacement in (("action", "unregistered"), ("actor", "other-member"), ("encounter", "other")):
            with self.subTest(field=field):
                bad = put(spend, gain, {**gain, "change": "unscoped", field: replacement}, end)
                self.assertEqual(bad["coverage"]["resource_changed"]["sequences"], [12])
        self.assertEqual(put(spend, end, gain)["coverage"]["resource_changed"]["sequences"], [12])
        with self.assertRaisesRegex(ValueError, "duplicate resource change occurrence"):
            put(spend, spend, end)
        with self.assertRaisesRegex(ValueError, "invalid EP or CP resource change"):
            put({**spend, "resource": "HP"}, gain, end)
        with self.assertRaisesRegex(ValueError, "invalid EP or CP resource change"):
            put({**spend, "before": 2**31}, gain, end)

        put(spend, gain, end)
        del expect["action_effects"]
        trace["events"] = [{**row, "seq": index} for index, row in enumerate(
            event for event in trace["events"] if event["kind"] != "effect_applied")]
        report = evaluate(expect, trace)
        self.assertEqual(report["status"], "passed")
        events = details_encounter(trace, report)["events"]
        self.assertEqual([row["kind"] for row in events], ["ActionObserved", "ActionObserved", "ResourceChange", "ResourceChange"])
        self.assertNotIn("effectiveAmount", events[-1])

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

    def test_knockout_requires_explicit_evidence_and_checks_action_links(self):
        expect, trace = inputs("horizon-effects")
        victim = "training-target"
        expectation = {"target": victim, "actor": "party-leader", "action": "act-1"}
        expect["knockouts"] = [expectation]
        trace["events"][7]["hp_after"] = 0
        expect["action_effects"][0]["amount"] = 35
        result = evaluate(expect, trace)
        self.assertEqual(result["coverage"]["effect_applied"]["status"], "passed")
        self.assertEqual(result["coverage"]["knockout_observed"]["status"], "failed")
        expect["knockouts"] = []
        self.assertEqual(evaluate(expect, trace)["coverage"]["knockout_observed"], {"status": "passed", "observed": []})
        expect["knockouts"] = [expectation]
        trace["unavailable"] = {"knockout_observed": "producer supplied HP effects only"}
        self.assertEqual(evaluate(expect, trace)["coverage"]["knockout_observed"]["status"], "unavailable")
        del trace["unavailable"]

        end = trace["events"].pop()
        knockout = {**expectation, "seq": 10, "kind": "knockout_observed", "knockout": "ko-1",
                    "session": trace["session"], "encounter": end["encounter"], "observed_at": end["observed_at"]}
        trace["events"].extend([knockout, {**end, "seq": 11}])
        observed = {"target": victim, "actor": "party-leader", "action": "act-1", "seq": 10, "knockout": "ko-1"}
        report = evaluate(expect, trace)
        self.assertEqual(report["coverage"]["knockout_observed"], {"status": "passed", "observed": [observed]})
        for field, invalid in (("encounter", "elsewhere"), ("actor", "other-member"), ("action", "absent")):
            with self.subTest(field=field):
                original = knockout[field]
                knockout[field] = invalid
                self.assertEqual(evaluate(expect, trace)["coverage"]["knockout_observed"]["sequences"], [10])
                knockout[field] = original
        trace["events"][10], trace["events"][11] = trace["events"][11], trace["events"][10]
        trace["events"][10]["seq"], trace["events"][11]["seq"] = 10, 11
        self.assertEqual(evaluate(expect, trace)["coverage"]["knockout_observed"]["sequences"], [11])
        trace["events"][10], trace["events"][11] = trace["events"][11], trace["events"][10]
        trace["events"][10]["seq"], trace["events"][11]["seq"] = 10, 11
        trace["events"].insert(11, {**knockout, "seq": 11})
        trace["events"][12]["seq"] = 12
        with self.assertRaisesRegex(ValueError, "duplicate knockout occurrence"):
            evaluate(expect, trace)
        trace["events"].pop(11)
        trace["events"][11]["seq"] = 11
        del knockout["actor"]
        del knockout["action"]
        expect["knockouts"] = [{"target": victim}]
        observed.update(actor=None, action=None)
        report = evaluate(expect, trace)
        self.assertEqual(report["coverage"]["knockout_observed"], {"status": "passed", "observed": [observed]})
        exported = details_encounter(trace, report)["events"][-1]
        self.assertEqual(exported["kind"], "Knockout")
        self.assertIsNone(exported["sourceId"])
        self.assertIsNone(exported["actionId"])
        self.assertIsNone(exported["moveId"])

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

    def test_details_batch_keeps_manifest_order_and_refuses_partial_publication(self):
        expect, trace = inputs("horizon-effects")
        other = deepcopy(trace)
        other["session"] = "next-fixture"
        for event in other["events"]:
            event["session"] = other["session"]
        manifest = {"format": "fdkss.structured-gameplay.details-batch", "version": 1,
                    "entries": [{"expectation": "expect.json", "trace": name} for name in ("first.json", "next.json")]}
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            manifest_path, replay_path = folder / "batch.json", folder / "replay.json"
            for name, document in (("expect.json", expect), ("first.json", trace), ("batch.json", manifest)):
                (folder / name).write_text(json.dumps(document), encoding="utf-8")
            command = [sys.executable, str(TOOLS / "structured_gameplay_acceptance.py"),
                       "--details-batch", str(manifest_path), "--details-output"]

            def run(second, output):
                (folder / "next.json").write_text(json.dumps(second), encoding="utf-8")
                return subprocess.run([*command, str(output)], capture_output=True, text=True, check=False)

            result = run(other, replay_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            raw = replay_path.read_bytes()
            replay = json.loads(raw)
            self.assertEqual(report["manifest_sha256"], hashlib.sha256(manifest_path.read_bytes()).hexdigest())
            self.assertEqual(report["details_replay"]["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertFalse(report["fresh_live_acceptance"])
            self.assertEqual([row["observationIdentity"]["session"] for row in replay],
                             [trace["session"], other["session"]])
            self.assertEqual([row["id"] for row in replay], report["details_replay"]["encounters"])
            self.assertNotEqual(replay[0]["id"], replay[1]["id"])
            self.assertTrue(all(not row["isComplete"] for row in replay))
            self.assertEqual(run(other, replay_path).returncode, 2)
            self.assertEqual(replay_path.read_bytes(), raw)

            refused = folder / "refused.json"
            duplicate = {**trace, "producer": "different-producer"}
            result = run(duplicate, refused)
            self.assertEqual(result.returncode, 2)
            self.assertIn("Details batch entry 2: duplicate scoped Details encounter", result.stderr)
            self.assertFalse(refused.exists())

            malformed = deepcopy(other)
            malformed["combatants"].pop()
            result = run(malformed, refused)
            self.assertEqual(result.returncode, 2)
            self.assertIn("Details batch entry 2: Details event references an unknown combatant", result.stderr)
            self.assertFalse(refused.exists())

            failed = deepcopy(other)
            failed["events"][4]["hp_after"] += 1
            result = run(failed, refused)
            self.assertEqual(result.returncode, 1)
            self.assertEqual([row["status"] for row in json.loads(result.stdout)["entries"]], ["passed", "failed"])
            self.assertFalse(refused.exists())

            unavailable = deepcopy(other)
            unavailable["unavailable"] = {"effect_applied": "effects unavailable in saved source"}
            unavailable["events"] = [row for row in unavailable["events"] if row["kind"] != "effect_applied"]
            for index, row in enumerate(unavailable["events"]):
                row["seq"] = index
            result = run(unavailable, refused)
            self.assertEqual(result.returncode, 3)
            self.assertEqual(json.loads(result.stdout)["entries"][1]["status"], "unavailable")
            self.assertFalse(refused.exists())

    def test_repeated_details_session_verifies_intervals_and_process_binding(self):
        expect, original, receipt = supported_trace(*inputs("horizon-effects"), pinned_games()["horizon"])

        def shifted(encounter, seconds=0, offset=0):
            trace = deepcopy(original)
            for row in trace["events"]:
                if "encounter" in row:
                    row["encounter"] = encounter
                    at = datetime.fromisoformat(row["observed_at"]) + timedelta(hours=20, seconds=3 + seconds)
                    row["observed_at"] = at.astimezone(timezone(timedelta(hours=offset))).isoformat()
            return trace

        first = shifted("first-fight")
        later = shifted("second-fight", seconds=8, offset=-5)
        manifest = {"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": [
            {"expectation": "expect.json", "trace": "next.json", "launch_receipt": "next-launch.json"},
            {"expectation": "expect.json", "trace": "first.json", "launch_receipt": "first-launch.json"}]}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def save(name, document):
                path = root / name
                path.write_text(json.dumps(document), encoding="utf-8")
                return path

            manifest_path = save("batch.json", manifest)
            save("expect.json", expect)
            save("first.json", first)
            save("first-launch.json", receipt)

            def run(trace, second_receipt=receipt, name="refused.json"):
                save("next.json", trace)
                save("next-launch.json", second_receipt)
                return evaluate_details_batch(manifest_path, root / name)

            result = run(later, name="accepted.json")
            [session] = result["session_checks"]
            self.assertEqual(session["session"], first["session"])
            self.assertEqual(session["status"], "passed")
            replay, _ = read_document(root / "accepted.json")
            self.assertGreater(replay[0]["startedAt"], replay[1]["startedAt"])
            self.assertEqual([row["id"] for row in replay], result["details_replay"]["encounters"])

            result = run(shifted("second-fight", seconds=7, offset=2))
            self.assertEqual(result["status"], "failed")
            self.assertEqual([entry["status"] for entry in result["entries"]], ["passed", "passed"])
            [conflict] = result["session_checks"][0]["conflicts"]
            self.assertEqual(conflict["entries"], [2, 1])
            self.assertIn("overlap", conflict["reason"])
            self.assertFalse((root / "refused.json").exists())

            result = run(dict(later, producer="other-producer"), dict(receipt, producer="other-producer"))
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["session_checks"][0]["conflicts"][0]["fields"], ["producer"])

            for changes, fields in (({"pid": receipt["process"]["pid"] + 1}, ["pid"]),
                                    ({"creation_filetime": receipt["process"]["creation_filetime"] + 10}, ["creation_filetime"])):
                with self.subTest(fields=fields):
                    changed_receipt = dict(receipt, process={**receipt["process"], **changes})
                    changed_trace = deepcopy(later)
                    changed_trace["events"][0]["process"] = changed_receipt["process"]
                    result = run(changed_trace, changed_receipt)
                    self.assertEqual(result["status"], "failed")
                    self.assertEqual(result["session_checks"][0]["conflicts"][0]["fields"], fields)
                    self.assertFalse((root / "refused.json").exists())

            paths = {"expectation": root / "expect.json", "trace": root / "first.json",
                     "launch_receipt": root / "first-launch.json"}
            pins = {field: hashlib.sha256(path.read_bytes()).hexdigest() for field, path in paths.items()}
            manifest["entries"][1]["input_sha256"] = pins
            save("batch.json", manifest)
            result = run(later, name="pinned-replay.json")
            self.assertEqual(result["entries"][1]["input_identity"]["status"], "passed")
            for path in paths.values():
                path.write_bytes(path.read_bytes() + b"\n")
            result = run(later)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["entries"][1]["input_identity"]["mismatches"], [
                {"input": field, "expected": pins[field], "observed": hashlib.sha256(path.read_bytes()).hexdigest()}
                for field, path in paths.items()])
            self.assertFalse((root / "refused.json").exists())

            for invalid in ({"trace": "bad"}, {"journal": "0" * 64}):
                manifest["entries"][1]["input_sha256"] = invalid
                save("batch.json", manifest)
                with self.assertRaisesRegex(ValueError, "input_sha256 must pin"):
                    run(later)

    def test_daybreak_preset_checks_refuse_unpinned_or_swapped_executables(self):
        builds = pinned_games()
        paths = Path("unused")
        for game, other in (("daybreak1", "daybreak2"), ("daybreak2", "daybreak1")):
            expect, _ = inputs(game)
            for wrong in ("0" * 64, builds[other]):
                for evaluator in (evaluate_daybreak_quartz_preset, evaluate_daybreak_quartz_party):
                    with self.subTest(game=game, wrong=wrong, evaluator=evaluator.__name__):
                        with self.assertRaisesRegex(ValueError, "exact pinned executable build"):
                            evaluator(dict(expect, build_sha256=wrong), paths, paths)
                with self.assertRaisesRegex(ValueError, "exact pinned executable build"):
                    evaluate_daybreak_quartz_suggestion(dict(expect, build_sha256=wrong), paths, paths, paths)

    def test_horizon_preset_requires_corroborated_values_and_pinned_build(self):
        expect, _ = inputs("horizon")
        expect["build_sha256"] = pinned_games()["horizon"]
        zeros = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        earth = dict(zeros, earth=2)
        lines = {"weapon": [17], "shield": [], "drive": [], "extra": []}
        check = {"name": "Test", "lines": lines, "available_stock": {"17": 1},
                 "base_elemental_amounts": {line: earth if line == "weapon" else zeros for line in lines},
                 "shard_skills": [{"line": "weapon", "skill_id": 100, "base_requirements_met": True, "requirements": earth}]}
        expect["horizon_quartz_preset"] = check
        row = {"item_id": 17, "name": "Defense fixture", "elemental_amount": earth,
               "described_elemental_amount": earth, "elemental_values_status": "corroborated"}
        catalog = {"quartz": [row], "source_sha256": {"t_item.tbl": "a" * 64}}
        skills = {"sha256": "b" * 64, "schema": "fixture", "skills": {100: {"name": "Impact", "requirements": earth}}}
        preset = {"format": "fdkss.horizon-quartz-preset", "version": 1, "game": "horizon", "name": "Test", "lines": lines}
        with tempfile.TemporaryDirectory() as folder, patch("quartz_catalog.horizon_quartz_catalog", return_value=xipha_catalog_fixture(catalog)), \
                patch("quartz_catalog.horizon_shard_skills", return_value=skills):
            root = Path(folder)
            path = root / "preset.json"
            path.write_text(json.dumps(preset), encoding="utf-8")
            passed = evaluate_horizon_quartz_preset(expect, path, root)
            self.assertEqual(passed["status"], "passed")
            self.assertEqual(passed["horizon_quartz_preset"]["shard_skills"]["status"], "passed")
            self.assertFalse(passed["fresh_live_acceptance"])
            with self.assertRaisesRegex(ValueError, "exact pinned Horizon build"):
                evaluate_horizon_quartz_preset(dict(expect, build_sha256=pinned_games()["daybreak2"]), path, root)
            check["available_stock"]["17"] = 0
            self.assertEqual(evaluate_horizon_quartz_preset(expect, path, root)["status"], "failed")
            row.update(elemental_values_status="conflicting", described_elemental_amount=dict(earth, earth=3))
            self.assertEqual(evaluate_horizon_quartz_preset(expect, path, root)["status"], "failed")
            check["available_stock"]["17"] = 1
            check["name"] = "Other name"
            self.assertEqual(evaluate_horizon_quartz_preset(expect, path, root)["status"], "failed")
            check["name"] = "Test"
            unavailable = evaluate_horizon_quartz_preset(expect, path, root)
            self.assertEqual(unavailable["status"], "unavailable")
            [conflict] = unavailable["horizon_quartz_preset"]["elemental_amounts_unavailable"]
            self.assertEqual(conflict["item_id"], 17)
            self.assertEqual(conflict["described_elemental_amount"]["earth"], 3)

    def test_horizon_suggestion_gates_starting_and_available_candidate_values(self):
        expect, _ = inputs("horizon")
        expect["build_sha256"] = pinned_games()["horizon"]
        zeros = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        earth = dict(zeros, earth=2)
        catalog = {"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": item, "name": str(item), "elemental_amount": earth,
             "described_elemental_amount": dict(earth, earth=3) if item == 41 else earth,
             "elemental_values_status": "conflicting" if item == 41 else "corroborated"}
            for item in (17, 29, 41)
        ]}
        skills = {"sha256": "b" * 64, "schema": "fixture", "skills": {100: {"name": "Impact", "requirements": earth}}}
        lines = {"weapon": [29], "shield": [17], "drive": [], "extra": [17]}
        stock = {"17": 2, "29": 1, "41": 1}
        expect["horizon_quartz_preset"] = {
            "name": "Joint fixture", "lines": lines, "available_stock": stock,
            "base_elemental_amounts": {line: earth if items else zeros for line, items in lines.items()},
            "shard_skills": [{"line": line, "skill_id": 100, "requirements": earth, "base_requirements_met": True}
                             for line in ("weapon", "shield")],
        }
        request = {"format": "fdkss.horizon-quartz-suggestion", "version": 2, "game": "horizon", "name": "Joint fixture",
                   "lines": {"weapon": [], "shield": [], "drive": [], "extra": [17]}, "targets": {
                       "shield": {"skill_ids": [100], "candidate_ids": [17], "max_additions": 1},
                       "weapon": {"skill_ids": [100], "candidate_ids": [17, 29, 41], "max_additions": 1}}}
        with tempfile.TemporaryDirectory() as folder, patch("quartz_catalog.horizon_quartz_catalog", return_value=xipha_catalog_fixture(catalog)), \
                patch("quartz_catalog.horizon_shard_skills", return_value=skills):
            root = Path(folder)
            path, output = root / "request.json", root / "preset.json"

            def suggest():
                path.write_text(json.dumps(request), encoding="utf-8")
                return evaluate_horizon_quartz_suggestion(expect, path, root, output)

            result = suggest()
            self.assertEqual(result["status"], "unavailable")
            self.assertEqual(result["horizon_quartz_suggestion"]["candidate_elemental_values_unavailable"][0]["item_id"], 41)
            del stock["41"]
            self.assertEqual(suggest()["horizon_quartz_suggestion"]["unknown_stock_item_ids"], [41])
            stock["41"] = 1
            request["lines"]["drive"] = [41]
            result = suggest()
            self.assertEqual(result["status"], "unavailable")
            self.assertEqual(result["horizon_quartz_suggestion"]["starting_elemental_values_unavailable"][0]["item_id"], 41)
            request["lines"]["drive"] = []
            stock["41"] = 0
            stock["29"] = 0
            self.assertEqual(suggest()["status"], "failed")
            self.assertFalse(output.exists())
            stock["29"] = 1
            result = suggest()
            self.assertEqual(result["status"], "passed")
            self.assertFalse(result["fresh_live_acceptance"])
            self.assertEqual(read_document(output)[0]["lines"], lines)
            self.assertEqual(evaluate_horizon_quartz_preset(expect, output, root)["status"], "passed")

    def test_daybreak_quartz_search_matches_exhaustive_small_inventories(self):
        rng = random.Random(22)
        for _ in range(120):
            candidates = [(item, rng.randrange(3), tuple(rng.randrange(4) for _ in range(3))) for item in range(10, 15)]
            needed, limit = tuple(rng.randrange(7) for _ in range(3)), rng.randrange(5)
            eligible = []
            for copies in product(*(range(stock + 1) for _, stock, _ in candidates)):
                totals = tuple(sum(count * amounts[element] for count, (_, _, amounts) in zip(copies, candidates))
                               for element in range(3))
                if sum(copies) <= limit and all(total >= target for total, target in zip(totals, needed)):
                    eligible.append(tuple(item for count, (item, _, _) in zip(copies, candidates) for _ in range(count)))
            expected = ("passed", min(eligible, key=lambda choice: (len(choice), choice))) if eligible else ("failed", None)
            self.assertEqual(plan_additions(needed, candidates[::-1], limit), expected)
        self.assertEqual(plan_additions((2,), [(17, 1, (1,)), (31, 1, (1,))], 2, budget=1), ("unavailable", None))

    def test_shared_quartz_search_matches_exhaustive_allocations(self):
        rng = random.Random(37)
        for _ in range(120):
            stock = {item: rng.randrange(3) for item in (10, 11, 12)}
            amounts = {item: (rng.randrange(3), rng.randrange(3)) for item in stock}
            requests, valid_lines = [], []
            for _ in range(rng.choice((2, 3))):
                goal, limit = (rng.randrange(4), rng.randrange(4)), rng.randrange(3)
                candidates = {item: values for item, values in amounts.items() if rng.choice((False, True))}
                requests.append((goal, list(reversed(candidates.items())), limit))
                valid = []
                for counts in product(*(range(stock[item] + 1) for item in candidates)):
                    selection = tuple(item for item, count in zip(candidates, counts) for _ in range(count))
                    if (len(selection) <= limit and all(sum(amounts[item][element] for item in selection) >= needed
                                                        for element, needed in enumerate(goal))):
                        valid.append(selection)
                valid_lines.append(valid)
            feasible = []
            for solution in product(*valid_lines):
                chosen = tuple((line, item) for line, items in enumerate(solution) for item in items)
                if all(sum(candidate == item for _, candidate in chosen) <= copies for item, copies in stock.items()):
                    feasible.append((len(chosen), chosen, solution))
            expected = ("passed", min(feasible)[2]) if feasible else ("failed", None)
            self.assertEqual(plan_shared_additions(requests, stock), expected, (requests, stock))

        lines = [((1,), [(17, (1,)), (29, (1,))], 1), ((1,), [(17, (1,))], 1)]
        self.assertEqual(plan_shared_additions(lines, {17: 1, 29: 1}), ("passed", ((29,), (17,))))
        self.assertEqual(plan_shared_additions(lines, {17: 1, 29: 1}, budget=1), ("unavailable", None))

    def test_indexed_quartz_search_matches_exhaustive_allocations(self):
        rng = random.Random(41)
        for _ in range(120):
            stock = {item: rng.randrange(3) for item in (17, 29, 45)}
            requests, legal_assignments = [], []
            for _ in range(rng.randint(1, 3)):
                need, limit = (rng.randrange(5), rng.randrange(5)), rng.randrange(3)
                slots = [[(slot, item, (rng.randrange(4), rng.randrange(4)))
                          for item in stock if rng.choice((False, True))] for slot in (0, 2)]
                requests.append((need, list(reversed([choice for slot in slots for choice in slot])), limit))
                valid = []
                for assignment in product(*([None, *choices] for choices in slots)):
                    picks = [pick for pick in assignment if pick is not None]
                    if len(picks) <= limit and all(sum(row[2][key] for row in picks) >= required
                                                   for key, required in enumerate(need)):
                        valid.append(tuple((index, item) for index, item, _ in picks))
                legal_assignments.append(valid)
            feasible = []
            for lines in product(*legal_assignments):
                flat = tuple((line, index, item) for line, choices in enumerate(lines) for index, item in choices)
                if all(sum(placed == item for _, _, placed in flat) <= count for item, count in stock.items()):
                    feasible.append((len(flat), flat, lines))
            expected = ("passed", min(feasible)[2]) if feasible else ("failed", None)
            self.assertEqual(plan_indexed_additions(requests, stock), expected, (requests, stock))
        limited = [((4,), [(0, 17, (2,)), (2, 17, (4,))], 1)]
        self.assertEqual(plan_indexed_additions(limited, {17: 1}, budget=1), ("unavailable", None))

    def test_indexed_xipha_suggestions_use_slot_bonuses_and_shared_stock(self):
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        zero = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        catalog = xipha_catalog_fixture({"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": item, "name": str(item), "affinity": "earth", "elemental_amount": dict(zero, earth=amount),
             "elemental_values_status": "corroborated"} for item, amount in ((17, 4), (29, 4), (41, 2))
        ]})
        skills = {"sha256": "b" * 64, "schema": "fixture", "skills": {
            100: {"name": "Impact", "requirements": dict(zero, earth=8)},
            101: {"name": "Guard", "requirements": dict(zero, earth=10)},
        }}
        with (tempfile.TemporaryDirectory() as folder,
              patch("quartz_catalog.daybreak_catalog", return_value=catalog),
              patch("quartz_catalog.horizon_quartz_catalog", return_value=catalog),
              patch("quartz_catalog.daybreak_shard_skills", return_value=skills),
              patch("quartz_catalog.horizon_shard_skills", return_value=skills),
              patch("quartz_catalog.xipha_slot_rate", return_value={"multiplier": 2})):
            root = Path(folder)

            def save(name, document):
                path = root / name
                path.write_text(json.dumps(document), encoding="utf-8")
                return path

            def choice(name, items, indices, skill_id, base, boosted):
                return {"name": name, "lines": dict(empty, weapon=items), "slot_indices": dict(empty, weapon=indices),
                        "base_elemental_amounts": dict.fromkeys(empty, zero) | {"weapon": dict(zero, earth=base)},
                        "slot_adjusted_elemental_amounts": dict.fromkeys(empty, zero) | {"weapon": dict(zero, earth=boosted)},
                        "slot_layout": dict(empty, weapon=[{"state": "open", "element": None},
                                                           {"state": "open", "element": "earth"}]),
                        "shard_skills": [{"line": "weapon", "skill_id": skill_id,
                                          "requirements": skills["skills"][skill_id]["requirements"],
                                          "base_requirements_met": False, "slot_requirements_met": True}]}

            for game in ("daybreak1", "daybreak2", "horizon"):
                with self.subTest(game=game):
                    family = "horizon" if game == "horizon" else "daybreak"
                    suggest = evaluate_horizon_quartz_suggestion if game == "horizon" else evaluate_daybreak_quartz_suggestion
                    assess_party = evaluate_horizon_quartz_party if game == "horizon" else evaluate_daybreak_quartz_party
                    expect, _ = inputs(game)
                    expect["build_sha256"] = pinned_games()[game]
                    single_key = f"{family}_quartz_preset"
                    expect[single_key] = {**choice("One", [17], [1], 100, 4, 8), "available_stock": {"17": 1}}
                    request = {"format": f"fdkss.{family}-quartz-suggestion", "version": 1, "game": game, "name": "One",
                               "lines": empty, "slot_indices": empty, "line": "weapon",
                               "skill_ids": [100], "candidate_ids": [17], "max_additions": 1}
                    path = save(game + "-request.json", request)
                    output = root / (game + "-draft.json")
                    result = suggest(expect, path, root, output)
                    self.assertEqual(result["status"], "passed")
                    self.assertEqual(read_document(output)[0]["slot_indices"]["weapon"], [1])
                    decision = result[f"{family}_quartz_suggestion"]
                    self.assertEqual(decision["added_slot_indices"], [1])
                    self.assertEqual(decision["added_item_ids"], [17])
                    self.assertTrue(decision["shard_skills"]["checks"][0]["slot_requirements_met"])

                    unavailable = deepcopy(expect)
                    unavailable[single_key]["slot_layout"]["weapon"][1]["state"] = "unknown"
                    refused = root / (game + "-refused.json")
                    result = suggest(unavailable, path, root, refused)
                    self.assertEqual(result["status"], "unavailable")
                    self.assertEqual(result[f"{family}_quartz_suggestion"]["unavailable_candidates"][0]["item_id"], 17)
                    self.assertFalse(refused.exists())
                    changed = deepcopy(expect)
                    changed[single_key]["slot_indices"]["weapon"] = [0]
                    self.assertEqual(suggest(changed, path, root, refused)["status"], "failed")
                    self.assertFalse(refused.exists())

                    party_key = f"{family}_quartz_party"
                    stock = {"17": 1, "29": 1, "41": 1}
                    expect[party_key] = {"members": {"a": choice("A", [41, 29], [0, 1], 101, 6, 10),
                                                     "b": choice("B", [17], [1], 100, 4, 8)},
                                         "available_stock": stock, "required_stock": stock}
                    party_request = {"format": "fdkss.quartz-party-suggestion", "version": 1, "game": game,
                                     "members": {
                                         "a": {"name": "A", "lines": dict(empty, weapon=[41]),
                                               "slot_indices": dict(empty, weapon=[0]), "targets": {
                                                   "weapon": {"skill_ids": [101], "candidate_ids": [17, 29], "max_additions": 1}}},
                                         "b": {"name": "B", "lines": empty, "slot_indices": empty, "targets": {
                                             "weapon": {"skill_ids": [100], "candidate_ids": [17], "max_additions": 1}}},
                                     }}
                    party_path = save(game + "-party-request.json", party_request)
                    party_output = root / (game + "-party.json")
                    result = evaluate_quartz_party_suggestion(expect, party_path, root, party_output)
                    self.assertEqual(result["status"], "passed")
                    self.assertEqual(result["quartz_party_suggestion"]["targets"]["a"]["weapon"]["added_item_ids"], [29])
                    members = read_document(party_output)[0]["members"]
                    self.assertEqual((members["a"]["slot_indices"]["weapon"], members["b"]["slot_indices"]["weapon"]), ([0, 1], [1]))
                    self.assertEqual(assess_party(expect, party_output, root)["status"], "passed")

    def test_xipha_equip_limits_apply_across_lines_but_are_independent_per_member(self):
        zero = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        earth = dict(zero, earth=4)
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        stock = {"17": 2, "29": 1, "41": 1}
        limits = {"covered_items": [17, 29, 41], "groups": {
            "family": {"items": [17, 29], "max_equipped": 1}, "exact-17": {"items": [17], "max_equipped": 1},
        }}
        catalog = xipha_catalog_fixture({"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": item, "name": str(item), "affinity": "earth", "elemental_amount": earth,
             "elemental_values_status": "corroborated"} for item in (17, 29, 41)
        ]})
        skills = {"sha256": "b" * 64, "schema": "fixture", "skills": {100: {"name": "Impact", "requirements": earth}}}
        with (tempfile.TemporaryDirectory() as folder,
              patch("quartz_catalog.daybreak_catalog", return_value=catalog),
              patch("quartz_catalog.horizon_quartz_catalog", return_value=catalog),
              patch("quartz_catalog.daybreak_shard_skills", return_value=skills),
              patch("quartz_catalog.horizon_shard_skills", return_value=skills),
              patch("quartz_catalog.xipha_slot_rate", return_value=None)):
            root = Path(folder)
            request_path = root / "request.json"
            layout = {line: [{"state": "open", "element": None}] if line in ("weapon", "shield") else [] for line in empty}

            def member_check(name, lines, indexed):
                amounts = {line: earth if items else zero for line, items in lines.items()}
                result = {"name": name, "lines": lines, "base_elemental_amounts": amounts, "equip_limits": deepcopy(limits),
                          "shard_skills": [{"line": line, "skill_id": 100, "requirements": earth, "base_requirements_met": True,
                                           **({"slot_requirements_met": True} if indexed else {})} for line, items in lines.items() if items]}
                if indexed:
                    result.update(slot_indices={line: [0] if items else [] for line, items in lines.items()},
                                  slot_adjusted_elemental_amounts=amounts, slot_layout=layout)
                return result

            for game in ("daybreak1", "daybreak2", "horizon"):
                family = "horizon" if game == "horizon" else "daybreak"
                assess_party = evaluate_horizon_quartz_party if game == "horizon" else evaluate_daybreak_quartz_party
                for indexed in (False, True):
                    with self.subTest(game=game, indexed=indexed):
                        expect, _ = inputs(game)
                        expect["build_sha256"] = pinned_games()[game]
                        key = f"{family}_quartz_party"
                        expect[key] = {"members": {"leader": member_check("Leader", dict(empty, weapon=[17], shield=[41]), indexed),
                                                   "reserve": member_check("Reserve", dict(empty, weapon=[17]), indexed)},
                                       "available_stock": stock, "required_stock": {"17": 2, "41": 1}}
                        target = {"skill_ids": [100], "candidate_ids": [17, 29, 41], "max_additions": 1}
                        reserve = dict(target, candidate_ids=[17])
                        request = {"format": "fdkss.quartz-party-suggestion", "version": 1, "game": game, "members": {
                            "leader": {"name": "Leader", "lines": empty, "targets": {"weapon": target, "shield": target}},
                            "reserve": {"name": "Reserve", "lines": empty, "targets": {"weapon": reserve}},
                        }}
                        if indexed:
                            for member in request["members"].values():
                                member["slot_indices"] = empty
                        request_path.write_text(json.dumps(request), encoding="utf-8")
                        output = root / f"{game}-{indexed}-draft.json"
                        planned = evaluate_quartz_party_suggestion(expect, request_path, root, output)
                        self.assertEqual(planned["status"], "passed")
                        draft = read_document(output)[0]
                        self.assertEqual(draft["members"]["leader"]["lines"]["shield"], [41])
                        self.assertEqual(draft["members"]["reserve"]["lines"]["weapon"], [17])
                        self.assertEqual(assess_party(expect, output, root)["status"], "passed")

                        missing = deepcopy(expect)
                        missing[key]["members"]["leader"]["equip_limits"]["covered_items"].remove(41)
                        refused = root / f"{game}-{indexed}-refused.json"
                        self.assertEqual(evaluate_quartz_party_suggestion(missing, request_path, root, refused)["status"], "unavailable")
                        self.assertFalse(refused.exists())
                        bad = deepcopy(expect)
                        bad[key]["members"]["leader"]["lines"]["shield"] = [29]
                        bad[key]["required_stock"] = {"17": 2, "29": 1}
                        draft["members"]["leader"]["lines"]["shield"] = [29]
                        rejected = root / "rejected.json"
                        rejected.write_text(json.dumps(draft), encoding="utf-8")
                        checked = assess_party(bad, rejected, root)
                        self.assertEqual(checked["status"], "failed")
                        self.assertEqual(checked[key]["members"]["leader"]["equip_limits"]["exceeded_groups"], ["family"])

    def test_xipha_slot_bound_presets_check_affinity_lock_state_and_adjusted_thresholds(self):
        zero = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        base = dict(zero, earth=4, fire=2)
        boosted = dict(zero, earth=8, fire=4)
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        source = xipha_catalog_fixture({"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": 17, "name": "Training Quartz", "affinity": "earth", "elemental_amount": base,
             "elemental_values_status": "corroborated"},
        ]})
        required = dict(zero, earth=6, fire=4)
        skills = {"sha256": "b" * 64, "schema": "fixture", "skills": {100: {"name": "Impact", "requirements": required}}}
        with (tempfile.TemporaryDirectory() as folder,
              patch("quartz_catalog.daybreak_catalog", return_value=source),
              patch("quartz_catalog.horizon_quartz_catalog", return_value=source),
              patch("quartz_catalog.daybreak_shard_skills", return_value=skills),
              patch("quartz_catalog.horizon_shard_skills", return_value=skills),
              patch("quartz_catalog.xipha_slot_rate", return_value={"multiplier": 2, "source_sha256": {}})):
            root = Path(folder)
            candidate = root / "preset.json"
            for game in ("daybreak1", "daybreak2", "horizon"):
                with self.subTest(game=game):
                    horizon = game == "horizon"
                    family = "horizon" if horizon else "daybreak"
                    evaluate_preset = evaluate_horizon_quartz_preset if horizon else evaluate_daybreak_quartz_preset
                    evaluate_party = evaluate_horizon_quartz_party if horizon else evaluate_daybreak_quartz_party
                    expect, _ = inputs(game)
                    expect["build_sha256"] = pinned_games()[game]
                    scope = f"{family}_quartz_preset"
                    lines, indices = dict(empty, weapon=[17]), dict(empty, weapon=[1])
                    skill = {"line": "weapon", "skill_id": 100, "requirements": required,
                             "base_requirements_met": False, "slot_requirements_met": True}
                    exclusive = {"state": "open", "element": "earth"}
                    check = {"name": "Guard", "lines": lines, "slot_indices": indices,
                             "base_elemental_amounts": dict.fromkeys(empty, zero) | {"weapon": base},
                             "slot_adjusted_elemental_amounts": dict.fromkeys(empty, zero) | {"weapon": boosted},
                             "slot_layout": dict(empty, weapon=[{"state": "open", "element": None}, exclusive]),
                             "shard_skills": [skill]}
                    expect[scope] = {**check, "available_stock": {"17": 1}}
                    preset = {"format": f"fdkss.{family}-quartz-preset", "version": 1,
                              "game": game, "name": "Guard", "lines": lines, "slot_indices": indices}
                    candidate.write_text(json.dumps(preset), encoding="utf-8")
                    accepted = evaluate_preset(expect, candidate, root)
                    self.assertEqual(accepted["status"], "passed")
                    self.assertFalse(accepted["fresh_live_acceptance"])
                    result = accepted[scope]
                    self.assertEqual(result["slot_eligibility"], "unavailable")
                    self.assertEqual(result["slot_checks"]["lines"]["weapon"]["adjusted_elemental_amounts"], boosted)
                    [check_row] = result["shard_skills"]["checks"]
                    self.assertFalse(check_row["base_requirements_met"])
                    self.assertTrue(check_row["slot_requirements_met"])

                    alternate = expect[scope]["slot_layout"]["weapon"]
                    for observed, status in (({"state": "open", "element": "fire"}, "failed"),
                                             ({"state": "locked", "element": "earth"}, "failed"),
                                             ({"state": "unknown", "element": "earth"}, "unavailable")):
                        alternate[1] = observed
                        result = evaluate_preset(expect, candidate, root)
                        self.assertEqual(result["status"], status)
                        self.assertIsNone(result[scope]["slot_checks"]["lines"]["weapon"]["adjusted_elemental_amounts"])
                    alternate[1] = exclusive
                    with patch("quartz_catalog.xipha_slot_rate", return_value=None):
                        result = evaluate_preset(expect, candidate, root)
                        self.assertEqual(result["status"], "unavailable")
                        self.assertIsNone(result[scope]["slot_checks"]["multiplier_evidence"])

                    party_scope = f"{family}_quartz_party"
                    expect[party_scope] = {"members": {"guard": check, "reserve": {"name": "Reserve", "lines": empty,
                                            "base_elemental_amounts": dict.fromkeys(empty, zero)}},
                                           "available_stock": {"17": 1}, "required_stock": {"17": 1}}
                    party = {"format": f"fdkss.{family}-quartz-party", "version": 1, "game": game,
                             "members": {"guard": {key: preset[key] for key in ("name", "lines", "slot_indices")},
                                         "reserve": {"name": "Reserve", "lines": empty}}}
                    candidate.write_text(json.dumps(party), encoding="utf-8")
                    result = evaluate_party(expect, candidate, root)
                    self.assertEqual(result["status"], "passed")
                    self.assertEqual(result[party_scope]["members"]["guard"]["slot_checks"]["status"], "passed")

    def test_xipha_exchange_checks_phase_slots_and_shared_inventory(self):
        catalog = xipha_catalog_fixture({"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": item, "affinity": affinity} for item, affinity in ((17, "earth"), (33, "fire"), (41, "earth"), (55, "fire"))
        ]})
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        open_earth = {"state": "open", "element": "earth"}
        open_fire = {"state": "open", "element": "fire"}
        with (tempfile.TemporaryDirectory() as folder,
              patch("quartz_catalog.daybreak_catalog", return_value=catalog),
              patch("quartz_catalog.horizon_quartz_catalog", return_value=catalog)):
            root = Path(folder)
            source, expectation = root / "exchange.json", root / "expect.json"
            for game in ("daybreak1", "daybreak2", "horizon"):
                with self.subTest(game=game):
                    expect, _ = inputs(game)
                    expect["build_sha256"] = pinned_games()[game]
                    expect["xipha_quartz_exchange"] = {"session": "fixture-exchange", "members": {
                        "leader": {"slot_layout": dict(empty, weapon=[open_earth, open_fire]),
                                   "before": dict(empty, weapon=[17, None]), "after": dict(empty, weapon=[None, 33])},
                        "reserve": {"slot_layout": dict(empty, weapon=[open_earth]),
                                    "before": dict(empty, weapon=[41]), "after": dict(empty, weapon=[17])},
                    }, "before_stock": {"17": 0, "33": 1, "41": 0, "55": 2},
                        "after_stock": {"17": 0, "33": 0, "41": 1, "55": 2}}
                    exchange = {"format": "fdkss.xipha-quartz-exchange", "version": 1, "game": game,
                                "build_sha256": expect["build_sha256"], "before": {
                                    "phase": "before", "capture_id": "fixture-1", "session": "fixture-exchange",
                                    "observed_at": "2026-12-03T16:10:00-06:00", "stock": {"17": 0, "33": 1, "41": 0, "55": 2},
                                    "members": {"leader": dict(empty, weapon=[17, None]), "reserve": dict(empty, weapon=[41])},
                                }, "after": {
                                    "phase": "after", "capture_id": "fixture-2", "session": "fixture-exchange",
                                    "observed_at": "2026-12-03T22:10:02Z", "stock": {"17": 0, "33": 0, "41": 1, "55": 2},
                                    "members": {"leader": dict(empty, weapon=[None, 33]), "reserve": dict(empty, weapon=[17])},
                                }}

                    def assess(document, expected=expect, *, preset_path=None):
                        source.write_text(json.dumps(document), encoding="utf-8")
                        return evaluate_xipha_quartz_exchange(expected, source, root, preset_path=preset_path)

                    case = assess(exchange)
                    self.assertEqual(case["status"], "passed")
                    self.assertFalse(case["fresh_live_acceptance"])
                    self.assertEqual(case["mode"], "replay")
                    coverage = case["xipha_quartz_exchange"]
                    self.assertEqual(coverage["application"]["status"], "unavailable")
                    self.assertEqual([(row["equipped_delta"], row["inventory_delta"], row["net_delta"]) for row in coverage["stock"]],
                                     [(0, 0, 0), (1, -1, 0), (-1, 1, 0), (0, 0, 0)])

                    capped = deepcopy(expect)
                    leader = capped["xipha_quartz_exchange"]["members"]["leader"]
                    leader["equip_limits"] = {"covered_items": [17, 33], "groups": {"first": {"items": [33], "max_equipped": 0}}}
                    result = assess(exchange, capped)["xipha_quartz_exchange"]
                    self.assertEqual(result["before"]["status"], "passed")
                    self.assertEqual(result["after"]["equip_limits"]["leader"]["exceeded_groups"], ["first"])
                    self.assertEqual(result["after"]["status"], "failed")
                    leader["equip_limits"] = {"covered_items": [17], "groups": {}}
                    self.assertEqual(assess(exchange, capped)["status"], "unavailable")

                    partial = deepcopy(exchange)
                    partial["after"]["members"]["reserve"]["weapon"] = ["unknown"]
                    self.assertEqual(assess(partial)["status"], "unavailable")
                    del partial["after"]["stock"]["17"]
                    partial["after"]["members"]["leader"]["weapon"] = [33, None]
                    self.assertEqual(assess(partial)["status"], "failed")
                    stock_missing = deepcopy(exchange)
                    del stock_missing["before"]["stock"]["17"]
                    self.assertEqual(assess(stock_missing)["status"], "unavailable")
                    self.assertEqual(assess({key: value for key, value in exchange.items() if key != "after"})["status"], "unavailable")
                    for field, value, status in (("session", "other-session", "failed"), ("capture_id", "fixture-1", "failed"),
                                                 ("phase", "before", "failed"), ("observed_at", "2026-12-03T22:10:00Z", "unavailable"),
                                                 ("observed_at", "2026-12-03T22:09:59Z", "failed")):
                        with self.subTest(field=field, value=value):
                            changed = deepcopy(exchange)
                            changed["after"][field] = value
                            self.assertEqual(assess(changed)["status"], status)

                    stock_leak = deepcopy(exchange)
                    stock_leak["after"]["stock"]["41"] = 0
                    matching_leak = deepcopy(expect)
                    matching_leak["xipha_quartz_exchange"]["after_stock"]["41"] = 0
                    result = assess(stock_leak, matching_leak)
                    self.assertEqual(result["status"], "failed")
                    leak = next(row for row in result["xipha_quartz_exchange"]["stock"] if row["item_id"] == 41)
                    self.assertEqual((leak["net_delta"], leak["phase_mismatches"]), (-1, []))

                    locked = deepcopy(expect)
                    locked["xipha_quartz_exchange"]["members"]["leader"]["slot_layout"]["weapon"][1]["state"] = "locked"
                    self.assertEqual(assess(exchange, locked)["status"], "failed")
                    extra = deepcopy(exchange)
                    extra["after"]["members"]["unexpected"] = empty
                    self.assertEqual(assess(extra)["status"], "failed")
                    wrong_build = dict(exchange, build_sha256="f" * 64)
                    with self.assertRaisesRegex(ValueError, "exchange profile or build"):
                        assess(wrong_build)

                    assess(exchange)
                    expectation.write_text(json.dumps(expect), encoding="utf-8")
                    sky_expect, sky_trace = inputs("action-outcomes")
                    for row in (sky_expect, sky_trace):
                        row.update(game="sky2", build_sha256=pinned_games()["sky2"])
                    sky_paths = [root / "sky-expect.json", root / "sky-trace.json"]
                    for path, data in zip(sky_paths, (sky_expect, sky_trace), strict=True):
                        path.write_text(json.dumps(data), encoding="utf-8")
                    manifest = root / "batch.json"
                    entry = {"expectation": expectation.name, "xipha_quartz_exchange": source.name, "quartz_tables": ".",
                             "input_sha256": {"xipha_quartz_exchange": hashlib.sha256(source.read_bytes()).hexdigest()}}
                    manifest.write_text(json.dumps({"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": [
                        {"expectation": sky_paths[0].name, "trace": sky_paths[1].name}, entry]}), encoding="utf-8")
                    output = root / f"{game}-verified.json"
                    result = evaluate_details_batch(manifest, output)
                    self.assertEqual(result["status"], "passed")
                    self.assertEqual(result["entries"][1]["combat"]["status"], "unavailable")
                    self.assertEqual(len(read_document(output)[0]), 1)
                    source.write_text(json.dumps(exchange, indent=2), encoding="utf-8")
                    refused = root / f"{game}-refused.json"
                    self.assertEqual(evaluate_details_batch(manifest, refused)["status"], "failed")
                    self.assertFalse(refused.exists())

                    family = "horizon" if game == "horizon" else "daybreak"
                    preset_path = root / f"{game}-indexed-preset.json"
                    leader = {"name": "Leader fire", "lines": dict(empty, weapon=[33]), "slot_indices": dict(empty, weapon=[1])}
                    reserve = {"name": "Reserve earth", "lines": dict(empty, weapon=[17]), "slot_indices": dict(empty, weapon=[0])}
                    party = {"format": f"fdkss.{family}-quartz-party", "version": 1, "game": game,
                             "members": {"leader": leader, "reserve": reserve}}

                    def pin_preset(preset, expected=expect, *, member=None):
                        preset_path.write_text(json.dumps(preset), encoding="utf-8")
                        bound = deepcopy(expected)
                        check = bound["xipha_quartz_exchange"]
                        check["preset_sha256"] = hashlib.sha256(preset_path.read_bytes()).hexdigest()
                        if member is not None:
                            check["preset_member"] = member
                        return bound

                    bound_party = pin_preset(party)
                    preset_result = assess(exchange, bound_party, preset_path=preset_path)["xipha_quartz_exchange"]["preset"]
                    self.assertEqual((preset_result["status"], preset_result["members"]), ("passed", ["leader", "reserve"]))
                    self.assertEqual(assess(exchange, bound_party)["status"], "unavailable")
                    with self.assertRaisesRegex(ValueError, "independent preset_sha256"):
                        assess(exchange, preset_path=preset_path)
                    preset_path.write_text(json.dumps(party, indent=2), encoding="utf-8")
                    self.assertEqual(assess(exchange, bound_party, preset_path=preset_path)["status"], "failed")
                    wrong_slot = deepcopy(party)
                    wrong_slot["members"]["leader"]["slot_indices"]["weapon"] = [0]
                    mismatched = assess(exchange, pin_preset(wrong_slot), preset_path=preset_path)["xipha_quartz_exchange"]
                    self.assertEqual(mismatched["after"]["status"], "passed")
                    self.assertEqual(mismatched["preset"]["status"], "failed")

                    single = {"format": f"fdkss.{family}-quartz-preset", "version": 1, "game": game, **leader}
                    bound_single = pin_preset(single, member="leader")
                    self.assertEqual(assess(exchange, bound_single, preset_path=preset_path)["status"], "failed")
                    scoped = deepcopy(exchange)
                    scoped["after"]["members"]["reserve"] = dict(empty, weapon=[41])
                    scoped["after"]["stock"] = {"17": 1, "33": 0, "41": 0, "55": 2}
                    check = bound_single["xipha_quartz_exchange"]
                    check["members"]["reserve"]["after"] = dict(empty, weapon=[41])
                    check["after_stock"] = {"17": 1, "33": 0, "41": 0, "55": 2}
                    self.assertEqual(assess(scoped, bound_single, preset_path=preset_path)["status"], "passed")

                    bound_party = pin_preset(party)
                    self.assertEqual(assess(exchange, bound_party, preset_path=preset_path)["status"], "passed")
                    expectation.write_text(json.dumps(bound_party), encoding="utf-8")
                    pinned_manifest = read_document(manifest)[0]
                    pinned_entry = pinned_manifest["entries"][1]
                    pinned_entry["xipha_preset"] = preset_path.name
                    pinned_entry["input_sha256"]["xipha_preset"] = bound_party["xipha_quartz_exchange"]["preset_sha256"]
                    manifest.write_text(json.dumps(pinned_manifest), encoding="utf-8")
                    replay = root / f"{game}-pinned-preset-replay.json"
                    self.assertEqual(evaluate_details_batch(manifest, replay)["status"], "passed")
                    self.assertEqual(output.read_bytes(), replay.read_bytes())
                    preset_path.write_text(json.dumps(party, indent=2), encoding="utf-8")
                    denied = root / f"{game}-pinned-preset-withheld.json"
                    denied_result = evaluate_details_batch(manifest, denied)
                    self.assertEqual(denied_result["entries"][1]["input_identity"]["mismatches"][0]["input"], "xipha_preset")
                    self.assertFalse(denied.exists())

    def test_xipha_recovery_checks_interrupted_and_restored_party_snapshots(self):
        catalog = xipha_catalog_fixture({"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": item, "affinity": "earth"} for item in (17, 33, 41)
        ]})
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        layout = dict(empty, weapon=[{"state": "open", "element": "earth"}])
        before = {"leader": dict(empty, weapon=[17]), "reserve": dict(empty, weapon=[None])}
        interrupted = {"leader": dict(empty, weapon=[33]), "reserve": dict(empty, weapon=[None])}
        after = {"leader": dict(empty, weapon=[33]), "reserve": dict(empty, weapon=[17])}
        baseline_stock = {"17": 0, "33": 1}
        interrupted_stock = {"17": 1, "33": 0}
        with (tempfile.TemporaryDirectory() as folder,
              patch("quartz_catalog.daybreak_catalog", return_value=catalog),
              patch("quartz_catalog.horizon_quartz_catalog", return_value=catalog)):
            root = Path(folder)
            path = root / "recovery.json"
            preset_path = root / "party.json"
            for game in ("daybreak1", "daybreak2", "horizon"):
                with self.subTest(game=game):
                    expect, _ = inputs(game)
                    expect["build_sha256"] = pinned_games()[game]
                    family = "horizon" if game == "horizon" else "daybreak"
                    preset = {"format": f"fdkss.{family}-quartz-party", "version": 1, "game": game, "members": {
                        "leader": {"name": "Incoming", "lines": dict(empty, weapon=[33]), "slot_indices": dict(empty, weapon=[0])},
                        "reserve": {"name": "Transfer", "lines": dict(empty, weapon=[17]), "slot_indices": dict(empty, weapon=[0])},
                    }}
                    preset_path.write_text(json.dumps(preset), encoding="utf-8")
                    expect["xipha_quartz_exchange"] = {
                        "session": "interrupted-fixture", "preset_sha256": hashlib.sha256(preset_path.read_bytes()).hexdigest(),
                        "members": {member: {"slot_layout": layout, "before": before[member], "after": after[member]} for member in before},
                        "before_stock": baseline_stock, "after_stock": {"17": 0, "33": 0},
                        "recovery": {"slots": interrupted, "stock": interrupted_stock},
                    }
                    exchange = {"format": "fdkss.xipha-quartz-exchange", "version": 1, "game": game,
                                "build_sha256": expect["build_sha256"]}
                    for phase, minute, slots, counts in (("before", 10, before, baseline_stock),
                                                         ("interrupted", 11, interrupted, interrupted_stock),
                                                         ("restored", 12, before, baseline_stock)):
                        exchange[phase] = {"phase": phase, "capture_id": f"fixture-{phase}", "session": "interrupted-fixture",
                                           "observed_at": f"2026-12-03T16:{minute}:00-06:00", "members": deepcopy(slots),
                                           "stock": dict(counts)}

                    def assess(document, expected=expect, preset_file=preset_path):
                        path.write_text(json.dumps(document), encoding="utf-8")
                        return evaluate_xipha_quartz_exchange(expected, path, root, preset_path=preset_file)

                    accepted = assess(exchange)
                    self.assertEqual(accepted["status"], "passed")
                    self.assertFalse(accepted["fresh_live_acceptance"])
                    result = accepted["xipha_quartz_exchange"]
                    self.assertEqual(result["preset"]["status"], "passed")
                    self.assertEqual(result["forward_exchange"]["status"], "unavailable")
                    self.assertEqual(result["application"]["status"], "unavailable")
                    self.assertEqual({phase: [row["net_delta"] for row in rows] for phase, rows in result["stock_by_phase"].items()},
                                     {"before_to_interrupted": [0, 0], "interrupted_to_restored": [0, 0], "before_to_restored": [0, 0]})

                    partial = deepcopy(exchange)
                    del partial["restored"]["stock"]["17"]
                    self.assertEqual(assess(partial)["status"], "unavailable")
                    self.assertEqual(assess({key: value for key, value in exchange.items() if key != "interrupted"})["status"], "unavailable")
                    self.assertEqual(assess(exchange, preset_file=None)["status"], "unavailable")

                    leak_expect = deepcopy(expect)
                    leak_expect["xipha_quartz_exchange"]["recovery"]["stock"]["17"] = 0
                    leak = deepcopy(exchange)
                    leak["interrupted"]["stock"]["17"] = 0
                    rejected = assess(leak, leak_expect)
                    self.assertEqual(rejected["status"], "failed")
                    rows = rejected["xipha_quartz_exchange"]["stock_by_phase"]
                    self.assertEqual([rows[phase][0]["net_delta"] for phase in rows], [-1, 1, 0])

                    unexpected = deepcopy(exchange)
                    unexpected["before"]["stock"]["41"] = 2
                    unexpected["restored"]["stock"]["41"] = 1
                    self.assertEqual(assess(unexpected)["status"], "failed")
                    changed = deepcopy(exchange)
                    changed["restored"]["members"]["reserve"]["weapon"] = [41]
                    self.assertEqual(assess(changed)["status"], "failed")
                    for field, value, status in (("session", "other", "failed"), ("capture_id", "fixture-before", "failed"),
                                                 ("observed_at", "2026-12-03T22:11:00Z", "unavailable"),
                                                 ("observed_at", "2026-12-03T22:09:00Z", "failed")):
                        with self.subTest(field=field, value=value):
                            conflict = deepcopy(exchange)
                            conflict["restored"][field] = value
                            self.assertEqual(assess(conflict)["status"], status)

    def test_details_links_xipha_exchange_to_same_saved_combat_session(self):
        catalog = xipha_catalog_fixture({"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": 17, "affinity": "earth"},
        ]})
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        before, after = dict(empty, weapon=[None]), dict(empty, weapon=[17])
        with (tempfile.TemporaryDirectory() as folder,
              patch("quartz_catalog.daybreak_catalog", return_value=catalog),
              patch("quartz_catalog.horizon_quartz_catalog", return_value=catalog)):
            root = Path(folder)

            def write(name, value):
                path = root / f"{name}.json"
                path.write_text(json.dumps(value), encoding="utf-8")
                return path

            for game in ("daybreak1", "daybreak2", "horizon"):
                with self.subTest(game=game):
                    expect, trace = inputs("action-triggers")
                    expect["game"] = trace["game"] = game
                    expect, trace, receipt = supported_trace(expect, trace, pinned_games()[game])
                    for row in trace["events"][1:]:
                        row["observed_at"] = f"2026-12-02T20:00:{3 + row['seq']:02d}Z"
                    combat_receipt = write(f"{game}-combat-receipt", receipt)
                    combat_entry = {"expectation": write(f"{game}-combat-expect", expect).name,
                                    "trace": write(f"{game}-combat", trace).name, "launch_receipt": combat_receipt.name}
                    loadout = deepcopy(expect)
                    scope = "xipha_quartz_exchange"
                    loadout[scope] = {"session": trace["session"], "before_stock": {"17": 1}, "after_stock": {"17": 0},
                                     "members": {"leader": {"before": before, "after": after,
                                                            "slot_layout": dict(empty, weapon=[{"state": "open", "element": "earth"}])}}}
                    exchange = {"format": "fdkss.xipha-quartz-exchange", "version": 1, "game": game, "build_sha256": expect["build_sha256"]}
                    for phase, slots, count, second in (("before", before, 1, 5), ("after", after, 0, 6)):
                        exchange[phase] = {"phase": phase, "session": trace["session"], "capture_id": phase,
                                           "observed_at": f"2026-12-02T20:00:0{second}Z", "process": dict(receipt["process"]),
                                           "save": expect["save"], "scene": expect["scene"], "members": {"leader": slots}, "stock": {"17": count}}

                    def linked(label, *, observed=exchange, authored=loadout, launch=receipt):
                        authored = deepcopy(authored)
                        entry = {scope: write(f"{game}-{label}-exchange", observed).name, "quartz_tables": "."}
                        if launch is not None:
                            path = write(f"{game}-{label}-receipt", launch)
                            digest = hashlib.sha256(path.read_bytes()).hexdigest()
                            authored[scope]["launch_receipt_sha256"] = digest
                            entry.update(launch_receipt=path.name, input_sha256={"launch_receipt": digest})
                        entry["expectation"] = write(f"{game}-{label}-expect", authored).name
                        output = root / f"{game}-{label}-details.json"
                        manifest = write(f"{game}-{label}-manifest", {"format": "fdkss.structured-gameplay.details-batch", "version": 1,
                                         "entries": [combat_entry, entry], "session_links": [{"combat_entry": 1, "loadouts_entry": 2}]})
                        return evaluate_details_batch(manifest, output), output

                    passed, replay = linked("matched")
                    self.assertEqual(passed["status"], "passed")
                    self.assertEqual(passed["session_links"][0]["status"], "passed")
                    self.assertTrue(replay.is_file())
                    self.assertFalse(passed["fresh_live_acceptance"])
                    self.assertEqual(passed["entries"][1][scope]["application"]["status"], "unavailable")

                    wrong = deepcopy(exchange)
                    del wrong["after"]["process"]
                    pending, output = linked("missing-process", observed=wrong)
                    self.assertEqual(pending["status"], "unavailable")
                    self.assertFalse(output.exists())
                    wrong = deepcopy(exchange)
                    wrong["after"]["process"]["creation_filetime"] += 1000
                    rejected, output = linked("crossed-snapshots", observed=wrong)
                    self.assertEqual(rejected["entries"][1][scope]["session_binding"]["status"], "failed")
                    self.assertFalse(output.exists())

                    stale = deepcopy(receipt)
                    stale["process"]["creation_filetime"] += 1000
                    for phase in wrong:
                        if phase in ("before", "after"):
                            wrong[phase]["process"] = dict(stale["process"])
                    rejected, output = linked("crossed-receipts", observed=wrong, launch=stale)
                    self.assertEqual([row["status"] for row in rejected["entries"]], ["passed", "passed"])
                    self.assertEqual(rejected["session_links"][0]["conflicts"], ["process", "launch_receipt_sha256"])
                    self.assertFalse(output.exists())

                    moved, alternate = deepcopy(exchange), deepcopy(loadout)
                    alternate["scene"] = "other-scene"
                    for phase in ("before", "after"):
                        moved[phase]["scene"] = alternate["scene"]
                    rejected, output = linked("wrong-scene", observed=moved, authored=alternate)
                    self.assertEqual(rejected["session_links"][0]["conflicts"], ["scene"])
                    self.assertFalse(output.exists())

                    earlier = deepcopy(exchange)
                    earlier["before"]["observed_at"] = "2026-12-02T20:00:03Z"
                    rejected, output = linked("before-load", observed=earlier)
                    self.assertEqual(rejected["entries"][1]["status"], "passed")
                    self.assertEqual(rejected["session_links"][0]["conflicts"], ["snapshot_before_save_load"])
                    self.assertFalse(output.exists())

                    unbound = deepcopy(exchange)
                    for phase in ("before", "after"):
                        for key in ("save", "scene", "process"):
                            del unbound[phase][key]
                    pending, output = linked("unbound", observed=unbound, launch=None)
                    self.assertEqual(pending["session_links"][0]["status"], "unavailable")
                    self.assertFalse(output.exists())

    def test_xipha_preflight_frees_a_full_stack_before_replacing_equipped_quartz(self):
        catalog = xipha_catalog_fixture({"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": item, "affinity": "earth"} for item in (17, 33)
        ]})
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        layout = dict(empty, weapon=[{"state": "open", "element": "earth"}])

        with (tempfile.TemporaryDirectory() as folder,
              patch("quartz_catalog.daybreak_catalog", return_value=catalog),
              patch("quartz_catalog.horizon_quartz_catalog", return_value=catalog)):
            root = Path(folder)
            baseline_path, preset_path = root / "baseline.json", root / "preset.json"
            for game in ("daybreak1", "daybreak2", "horizon"):
                with self.subTest(game=game):
                    expect, _, launch = supported_trace(*inputs(game), pinned_games()[game])
                    launch_evidence = launch, hashlib.sha256(json.dumps(launch).encode()).hexdigest()
                    family = "horizon" if game == "horizon" else "daybreak"
                    preset = {"format": f"fdkss.{family}-quartz-party", "version": 1, "game": game, "members": {
                        member: {"name": member, "lines": dict(empty, weapon=[item]), "slot_indices": dict(empty, weapon=[0])}
                        for member, item in (("leader", 33), ("reserve", 17))
                    }}
                    preset_path.write_text(json.dumps(preset), encoding="utf-8")
                    scope = "xipha_quartz_exchange"
                    expect[scope] = {
                        "session": launch["session"], "preset_sha256": hashlib.sha256(preset_path.read_bytes()).hexdigest(),
                        "launch_receipt_sha256": launch_evidence[1], "route": {"stack_limits": {"17": 1}},
                        "members": {"leader": {"slot_layout": layout, "before": dict(empty, weapon=[17]), "after": dict(empty, weapon=[33])},
                                    "reserve": {"slot_layout": layout, "before": dict(empty, weapon=[None]), "after": dict(empty, weapon=[17])}},
                        "before_stock": {"17": 1, "33": 1}, "after_stock": {"17": 1, "33": 0},
                    }

                    def capture(phase, second, leader, reserve, loose_17, loose_33):
                        return {"phase": phase, "capture_id": f"route-{phase}", "session": launch["session"],
                                "observed_at": f"2026-12-02T20:00:{second:02d}Z", "process": launch["process"],
                                "save": expect["save"], "scene": expect["scene"],
                                "members": {"leader": dict(empty, weapon=[leader]), "reserve": dict(empty, weapon=[reserve])},
                                "stock": {"17": loose_17, "33": loose_33}}

                    document = {"format": "fdkss.xipha-quartz-exchange", "version": 1, "game": game,
                                "build_sha256": expect["build_sha256"], "before": capture("before", 5, 17, None, 1, 1)}

                    def assess(case, baseline, preset_file=preset_path, binding=launch_evidence):
                        baseline_path.write_text(json.dumps(baseline), encoding="utf-8")
                        return evaluate_xipha_quartz_preflight(case, baseline_path, root, preset_path=preset_file,
                                                               launch_evidence=binding)

                    report = assess(expect, document)
                    self.assertEqual(report["status"], "passed")
                    self.assertFalse(report["fresh_live_acceptance"])
                    plan = report["xipha_quartz_preflight"]["plan"]
                    self.assertEqual(plan["route"]["forward"], [
                        {"id": "step-1", "member": "reserve", "line": "weapon", "index": 0, "from_item": None, "to_item": 17},
                        {"id": "step-2", "member": "leader", "line": "weapon", "index": 0, "from_item": 17, "to_item": 33},
                    ])

                    routed = deepcopy(expect)
                    routed[scope]["route"] = plan["route"]
                    exchange = dict(document, after=capture("after", 12, 33, 17, 1, 0),
                                    route={"forward": [{"id": "step-1", "snapshot": capture("forward-1", 8, 17, 17, 0, 1)}]})
                    baseline_path.write_text(json.dumps(exchange), encoding="utf-8")
                    verified = evaluate_xipha_quartz_exchange(routed, baseline_path, root, preset_path=preset_path,
                                                             launch_evidence=launch_evidence)
                    self.assertEqual(verified[scope]["route"]["status"], "passed")
                    self.assertEqual(verified["status"], "passed")
                    self.assertEqual(assess(expect, document, preset_file=None)["status"], "unavailable")
                    self.assertEqual(assess(expect, document, binding=None)["status"], "unavailable")

                    unknown = deepcopy(expect)
                    del unknown[scope]["route"]["stack_limits"]["17"]
                    pending = assess(unknown, document)["xipha_quartz_preflight"]["plan"]
                    self.assertEqual(pending["stock"]["17"]["missing"], ["stack_limit"])
                    self.assertEqual(pending["status"], "unavailable")
                    self.assertNotIn("route", pending)

                    blocked = deepcopy(expect)
                    blocked[scope]["route"]["stack_limits"]["17"] = 0
                    blocked[scope]["before_stock"]["17"] = blocked[scope]["after_stock"]["17"] = 0
                    no_spare = dict(document, before=capture("before", 5, 17, None, 0, 1))
                    rejected = assess(blocked, no_spare)["xipha_quartz_preflight"]["plan"]
                    self.assertEqual(rejected["status"], "failed")
                    self.assertIn("using the changed slots", rejected["reason"])
                    self.assertNotIn("route", rejected)

                    different = deepcopy(document)
                    different["before"]["stock"]["17"] = 0
                    self.assertEqual(assess(expect, different)["status"], "failed")
                    del different["before"]["stock"]["17"]
                    self.assertEqual(assess(expect, different)["status"], "unavailable")

    def test_xipha_preflight_avoids_a_transient_equip_limit_violation(self):
        catalog = xipha_catalog_fixture({"quartz": [{"item_id": item, "affinity": "earth"} for item in (17, 33)]})
        quartz = {item["item_id"]: item for item in catalog["quartz"]}
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        check = {"members": {"leader": {"slot_layout": dict(empty, weapon=[{"state": "open", "element": "earth"}] * 2),
                                       "before": dict(empty, weapon=[None, 17]), "after": dict(empty, weapon=[33, None])}},
                 "before_stock": {"17": 0, "33": 1}, "after_stock": {"17": 1, "33": 0}}
        limits = {"leader": ({17, 33}, {"unique": {"items": [17, 33], "max_equipped": 1}})}
        planned = plan_xipha_forward(check, check["before_stock"], {"17": 1}, quartz, limits, {"passed"})
        self.assertEqual(planned["status"], "passed")
        self.assertEqual([step["index"] for step in planned["route"]["forward"]], [1, 0])

        noop = deepcopy(check)
        noop["members"]["leader"]["after"] = noop["members"]["leader"]["before"]
        noop["after_stock"] = noop["before_stock"]
        unchanged = plan_xipha_forward(noop, noop["before_stock"], {}, quartz, limits, {"passed"})
        self.assertEqual(unchanged["status"], "passed")
        self.assertEqual(unchanged["route"]["forward"], [])

    def test_xipha_routes_verify_intermediate_slots_stock_and_identity(self):
        catalog = xipha_catalog_fixture({"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": item, "affinity": "earth"} for item in (17, 33)
        ]})
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        layout = dict(empty, weapon=[{"state": "open", "element": "earth"}])

        def step(identifier, member, old, new):
            return {"id": identifier, "member": member, "line": "weapon", "index": 0, "from_item": old, "to_item": new}

        def capture(phase, second, leader, reserve, loose_17, loose_33):
            return {"phase": phase, "capture_id": f"route-{phase}", "session": "route-fixture",
                    "observed_at": f"2026-12-02T20:00:{second:02d}Z",
                    "members": {"leader": dict(empty, weapon=[leader]), "reserve": dict(empty, weapon=[reserve])},
                    "stock": {"17": loose_17, "33": loose_33}}

        with (tempfile.TemporaryDirectory() as folder,
              patch("quartz_catalog.daybreak_catalog", return_value=catalog),
              patch("quartz_catalog.horizon_quartz_catalog", return_value=catalog)):
            root = Path(folder)
            path = root / "route.json"
            for game in ("daybreak1", "daybreak2", "horizon"):
                expect, _ = inputs(game)
                expect["build_sha256"] = pinned_games()[game]
                before = {"leader": dict(empty, weapon=[17]), "reserve": dict(empty, weapon=[None])}
                after = {"leader": dict(empty, weapon=[33]), "reserve": dict(empty, weapon=[17])}
                interrupted = {"leader": dict(empty, weapon=[33]), "reserve": dict(empty, weapon=[None])}
                route = {"forward": [step("release-17", "leader", 17, None), step("equip-33", "leader", None, 33),
                                     step("transfer-17", "reserve", None, 17)], "stack_limits": {"17": 1, "33": 1}}
                scope = "xipha_quartz_exchange"
                expect[scope] = {
                    "session": "route-fixture", "members": {member: {"slot_layout": layout, "before": before[member],
                                                                     "after": after[member]} for member in before},
                    "before_stock": {"17": 0, "33": 1}, "after_stock": {"17": 0, "33": 0}, "route": route,
                }
                exchange = {
                    "format": "fdkss.xipha-quartz-exchange", "version": 1, "game": game, "build_sha256": expect["build_sha256"],
                    "before": capture("before", 5, 17, None, 0, 1), "after": capture("after", 20, 33, 17, 0, 0),
                    "route": {"forward": [{"id": "release-17", "snapshot": capture("forward-1", 8, None, None, 1, 1)},
                                          {"id": "equip-33", "snapshot": capture("forward-2", 12, 33, None, 1, 0)}]},
                }

                def assess(document, expected):
                    path.write_text(json.dumps(document), encoding="utf-8")
                    return evaluate_xipha_quartz_exchange(expected, path, root)

                for outcome in ("applied", "restored"):
                    with self.subTest(game=game, outcome=outcome):
                        case, document = deepcopy(expect), deepcopy(exchange)
                        leg = case[scope]["route"]
                        if outcome == "restored":
                            case[scope]["recovery"] = {"slots": interrupted, "stock": {"17": 1, "33": 0}}
                            leg["forward"].pop()
                            leg["rollback"] = [step("release-33", "leader", 33, None), step("restore-17", "leader", None, 17)]
                            del document["after"]
                            document["route"]["forward"].pop()
                            document["interrupted"] = capture("interrupted", 20, 33, None, 1, 0)
                            document["route"]["rollback"] = [{"id": "release-33", "snapshot": capture("rollback-1", 25, None, None, 1, 1)}]
                            document["restored"] = capture("restored", 30, 17, None, 0, 1)

                        result = assess(document, case)
                        self.assertEqual(result["status"], "passed")
                        self.assertFalse(result["fresh_live_acceptance"])
                        self.assertEqual(result[scope]["route"]["status"], "passed")
                        self.assertTrue(all(row["net_delta"] == 0 for move in result[scope]["route"]["forward"]["steps"]
                                            for row in move["stock"]))

                        observed_leg = "rollback" if outcome == "restored" else "forward"
                        corrupted = deepcopy(document)
                        corrupted["route"][observed_leg][0]["snapshot"]["members"]["reserve"]["weapon"] = [17]
                        self.assertEqual(assess(corrupted, case)[scope]["route"]["status"], "failed")
                        corrupted = deepcopy(document)
                        corrupted["route"][observed_leg][0]["snapshot"]["stock"]["17"] = 0
                        self.assertEqual(assess(corrupted, case)[scope]["route"]["status"], "failed")
                        del corrupted["route"][observed_leg][0]["snapshot"]["stock"]["17"]
                        self.assertEqual(assess(corrupted, case)[scope]["route"]["status"], "unavailable")

                        for field, value in (("capture_id", "route-before"), ("observed_at", "2026-12-02T20:00:01Z")):
                            corrupted = deepcopy(document)
                            corrupted["route"][observed_leg][0]["snapshot"][field] = value
                            self.assertEqual(assess(corrupted, case)[scope]["route"]["status"], "failed")

                        corrupted = deepcopy(document)
                        corrupted["route"][observed_leg][0]["id"] = "wrong-step"
                        self.assertEqual(assess(corrupted, case)[scope]["route"]["status"], "failed")
                        missing = deepcopy(document)
                        missing["route"][observed_leg][0] = {}
                        self.assertEqual(assess(missing, case)[scope]["route"]["status"], "unavailable")

                        capped = deepcopy(case)
                        capped[scope]["route"]["stack_limits"]["17"] = 0
                        self.assertEqual(assess(document, capped)[scope]["route"]["status"], "failed")
                        del capped[scope]["route"]["stack_limits"]["17"]
                        self.assertEqual(assess(document, capped)[scope]["route"]["status"], "unavailable")

    def test_xipha_operation_receipts_verify_application_and_recovery(self):
        catalog = xipha_catalog_fixture({"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": 17, "affinity": "earth"},
        ]})
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        before, after = dict(empty, weapon=[None]), dict(empty, weapon=[17])
        with (tempfile.TemporaryDirectory() as folder,
              patch("quartz_catalog.daybreak_catalog", return_value=catalog),
              patch("quartz_catalog.horizon_quartz_catalog", return_value=catalog)):
            root = Path(folder)

            def save(label, value):
                path = root / f"{label}.json"
                path.write_text(json.dumps(value), encoding="utf-8")
                return path

            def sha(path):
                return hashlib.sha256(path.read_bytes()).hexdigest()

            for game in ("daybreak1", "daybreak2", "horizon"):
                expect, _, launch = supported_trace(*inputs(game), pinned_games()[game])
                launch_file = save(f"{game}-launch", launch)
                launch_evidence = (launch, sha(launch_file))
                family = "horizon" if game == "horizon" else "daybreak"
                preset_path = save(f"{game}-preset", {"format": f"fdkss.{family}-quartz-preset", "version": 1, "game": game,
                    "name": "Earth slot", "lines": dict(empty, weapon=[17]), "slot_indices": dict(empty, weapon=[0])})
                for outcome in ("applied", "restored"):
                    with self.subTest(game=game, outcome=outcome):
                        case = deepcopy(expect)
                        scope = "xipha_quartz_exchange"
                        check = {"session": launch["session"], "preset_sha256": sha(preset_path), "preset_member": "leader",
                                 "launch_receipt_sha256": launch_evidence[1], "before_stock": {"17": 1}, "after_stock": {"17": 0},
                                 "members": {"leader": {"before": before, "after": after,
                                                        "slot_layout": dict(empty, weapon=[{"state": "open", "element": "earth"}])}}}
                        case[scope] = check
                        capture_rows = [("before", before, 1, 4), ("after", after, 0, 7)]
                        if outcome == "restored":
                            check["recovery"] = {"slots": {"leader": after}, "stock": {"17": 0}}
                            capture_rows = [("before", before, 1, 4), ("interrupted", after, 0, 7), ("restored", before, 1, 10)]
                        document = {"format": "fdkss.xipha-quartz-exchange", "version": 1, "game": game, "build_sha256": expect["build_sha256"]}
                        for phase, slots, stock, time in capture_rows:
                            document[phase] = {"phase": phase, "session": launch["session"], "capture_id": f"{outcome}-{phase}",
                                               "observed_at": f"2026-12-02T20:00:{time:02d}Z", "process": launch["process"],
                                               "save": expect["save"], "scene": expect["scene"], "members": {"leader": slots}, "stock": {"17": stock}}
                        exchange = save(f"{game}-{outcome}-exchange", document)
                        receipt = {"format": "fdkss.xipha-quartz-operation", "version": 1,
                                   **{key: expect[key] for key in ("game", "build_sha256", "scenario", "save", "scene")},
                                   "session": launch["session"], "process": launch["process"], "operation": f"fixture-{outcome}", "outcome": outcome,
                                   "launch_receipt_sha256": launch_evidence[1], "preset_sha256": sha(preset_path), "exchange_sha256": sha(exchange),
                                   "started_at": "2026-12-02T20:00:05Z", "finished_at": "2026-12-02T20:00:06Z",
                                   "capture_ids": {phase: document[phase]["capture_id"] for phase, _, _, _ in capture_rows}}
                        if outcome == "restored":
                            receipt.update(interrupted_at="2026-12-02T20:00:06Z", rollback_started_at="2026-12-02T20:00:08Z",
                                           finished_at="2026-12-02T20:00:09Z")

                        def pin_operation(value):
                            path = save(f"{game}-{outcome}-operation", value)
                            check["operation"] = {"id": f"fixture-{outcome}", "sha256": sha(path)}
                            return path

                        def assess(path, launch_input=launch_evidence):
                            return evaluate_xipha_quartz_exchange(case, exchange, root, preset_path=preset_path,
                                                                   launch_evidence=launch_input, operation_path=path)

                        receipt_path = pin_operation(receipt)
                        result = assess(receipt_path)
                        self.assertEqual(result["status"], "passed")
                        self.assertFalse(result["fresh_live_acceptance"])
                        self.assertEqual(result[scope]["operation"]["outcome"], outcome)
                        self.assertEqual(result[scope]["application"]["status"], "passed" if outcome == "applied" else "unavailable")
                        self.assertEqual(assess(None)["status"], "unavailable")
                        self.assertEqual(assess(receipt_path, None)["status"], "unavailable")
                        receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
                        self.assertEqual(assess(receipt_path)["status"], "failed")

                        for field, wrong in (("preset_sha256", "f" * 64), ("exchange_sha256", "e" * 64),
                                             ("operation", "other-operation"), ("outcome", "failed"),
                                             ("process", dict(launch["process"], pid=launch["process"]["pid"] + 1)),
                                             ("started_at", "2026-12-02T20:00:03Z")):
                            with self.subTest(field=field):
                                rejected = assess(pin_operation(dict(receipt, **{field: wrong})))
                                self.assertEqual(rejected[scope]["operation"]["status"], "failed")
                        right = deepcopy(receipt)
                        right["capture_ids"]["before"] = "different-capture"
                        self.assertEqual(assess(pin_operation(right))["status"], "failed")
                        self.assertEqual(assess(pin_operation(dict(receipt, started_at="2026-12-02T20:00:04Z")))["status"], "unavailable")
                        if outcome == "restored":
                            wrong_recovery = dict(receipt, rollback_started_at="2026-12-02T20:00:06Z")
                            self.assertEqual(assess(pin_operation(wrong_recovery))["status"], "failed")

                        if outcome == "applied":
                            receipt_path = pin_operation(receipt)
                            sky, sky_trace = inputs("action-outcomes")
                            combat = {"expectation": save("combat-expect", sky).name, "trace": save("combat-trace", sky_trace).name}
                            loadout = {"expectation": save(f"{game}-operation-expect", case).name, scope: exchange.name,
                                       "quartz_tables": ".", "launch_receipt": launch_file.name, "xipha_preset": preset_path.name,
                                       "xipha_operation": receipt_path.name, "input_sha256": {"xipha_operation": sha(receipt_path)}}
                            batch = {"format": "fdkss.structured-gameplay.details-batch", "version": 1, "entries": [combat, loadout]}
                            output = root / f"{game}-operation-replay.json"
                            self.assertEqual(evaluate_details_batch(save("operation-batch", batch), output)["status"], "passed")
                            duplicate = dict(batch, entries=[combat, loadout, loadout])
                            denied = root / f"{game}-duplicate-operation-replay.json"
                            result = evaluate_details_batch(save("duplicate-batch", duplicate), denied)
                            self.assertEqual(result["operation_conflicts"][0]["entries"], [2, 3])
                            self.assertEqual(result["status"], "failed")
                            self.assertFalse(denied.exists())

    def test_xipha_presets_and_suggestions_enforce_documented_line_restrictions(self):
        zeros = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        earth = dict(zeros, earth=2)
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        source = xipha_catalog_fixture({"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": 17, "name": "Restricted", "elemental_amount": earth, "elemental_values_status": "conflicting",
             "line_restriction": {"status": "passed", "allowed_lines": ["weapon", "extra"]}},
            {"item_id": 29, "name": "General", "elemental_amount": earth, "elemental_values_status": "corroborated"},
        ]})
        skills = {"sha256": "b" * 64, "schema": "fixture",
                  "skills": {100: {"name": "Earth Impact", "requirements": earth}}}
        with (tempfile.TemporaryDirectory() as folder,
              patch("quartz_catalog.daybreak_catalog", return_value=source),
              patch("quartz_catalog.horizon_quartz_catalog", return_value=source),
              patch("quartz_catalog.daybreak_shard_skills", return_value=skills),
              patch("quartz_catalog.horizon_shard_skills", return_value=skills)):
            root = Path(folder)
            request_path, preset_path = root / "request.json", root / "preset.json"

            def save(path, value):
                path.write_text(json.dumps(value), encoding="utf-8")
                return path

            for game in ("daybreak1", "daybreak2", "horizon"):
                with self.subTest(game=game):
                    horizon = game == "horizon"
                    family = "horizon" if horizon else "daybreak"
                    assess_preset = evaluate_horizon_quartz_preset if horizon else evaluate_daybreak_quartz_preset
                    assess_party = evaluate_horizon_quartz_party if horizon else evaluate_daybreak_quartz_party
                    suggest_preset = evaluate_horizon_quartz_suggestion if horizon else evaluate_daybreak_quartz_suggestion
                    expect, _ = inputs(game)
                    expect["build_sha256"] = pinned_games()[game]
                    skill_check = {"line": "shield", "skill_id": 100, "requirements": earth,
                                   "base_requirements_met": True}
                    choice = {"name": "Guard", "lines": dict(empty, shield=[29]), "shard_skills": [skill_check],
                              "base_elemental_amounts": dict.fromkeys(empty, zeros) | {"shield": earth}}
                    preset_key, party_key = f"{family}_quartz_preset", f"{family}_quartz_party"
                    expect[preset_key] = {**choice, "available_stock": {"29": 1}}
                    target = {"skill_ids": [100], "candidate_ids": [17, 29], "max_additions": 1}
                    request = {"format": f"fdkss.{family}-quartz-suggestion", "version": 1, "game": game,
                               "name": "Guard", "lines": empty, "line": "shield", **target}
                    output = root / f"{game}-draft.json"
                    proposed = suggest_preset(expect, save(request_path, request), root, output)
                    self.assertEqual(proposed["status"], "passed")
                    row = proposed[f"{family}_quartz_suggestion"]
                    self.assertEqual([r["item_id"] for r in row["excluded_line_restrictions"]], [17])
                    self.assertNotIn("unknown_stock_item_ids", row)
                    self.assertEqual(json.loads(output.read_bytes())["lines"]["shield"], [29])
                    refused = root / f"{game}-refused.json"
                    request["candidate_ids"] = [17]
                    self.assertEqual(suggest_preset(expect, save(request_path, request), root, refused)["status"], "failed")
                    self.assertFalse(refused.exists())

                    reserve = {"name": "Reserve", "lines": empty, "base_elemental_amounts": dict.fromkeys(empty, zeros)}
                    expect[party_key] = {"members": {"guard": choice, "reserve": reserve},
                                         "available_stock": {"29": 1}, "required_stock": {"29": 1}}
                    party_request = {"format": "fdkss.quartz-party-suggestion", "version": 1, "game": game,
                                     "members": {"guard": {"name": "Guard", "lines": empty, "targets": {"shield": target}},
                                                 "reserve": {"name": "Reserve", "lines": empty, "targets": {}}}}
                    party_output = root / f"{game}-party.json"
                    approved = evaluate_quartz_party_suggestion(expect, save(request_path, party_request), root, party_output)
                    self.assertEqual(approved["status"], "passed")
                    self.assertEqual(assess_party(expect, party_output, root)[party_key]["members"]["guard"]
                                     ["line_restrictions"]["status"], "passed")

                    forbidden = dict(empty, shield=[17])
                    expect[preset_key] = {**choice, "lines": forbidden, "available_stock": {"17": 1}}
                    preset = {"format": f"fdkss.{family}-quartz-preset", "version": 1, "game": game,
                              "name": "Guard", "lines": forbidden}
                    rejected = assess_preset(expect, save(preset_path, preset), root)
                    self.assertEqual(rejected["status"], "failed")
                    [violation] = rejected[preset_key]["line_restrictions"]["violations"]
                    self.assertEqual((violation["line"], violation["index"], violation["item_id"]), ("shield", 0, 17))
                    party_request["members"]["reserve"]["lines"] = forbidden
                    denied = evaluate_quartz_party_suggestion(expect, save(request_path, party_request), root, refused)
                    self.assertEqual(denied["status"], "failed")
                    self.assertEqual(denied["quartz_party_suggestion"]["starting_line_restrictions"]["reserve"]["status"], "failed")
                    self.assertFalse(refused.exists())

    def test_catalog_party_suggestion_allocates_stock_across_members(self):
        elements = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        earth = dict(elements, earth=2)
        source = {"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": item, "name": str(item), "elemental_amount": earth,
             "described_elemental_amount": dict(earth, earth=3) if item == 41 else earth,
             "elemental_values_status": "conflicting" if item == 41 else "corroborated"}
            for item in (17, 29, 41)
        ]}
        skill = {"name": "Earth Impact", "requirements": earth}
        skills = {"sha256": "b" * 64, "schema": "fixture", "skills": {100: skill}}
        empty = {"weapon": [], "shield": [], "drive": [], "extra": []}
        expected_lines = {"mage": dict(empty, weapon=[29]), "guard": dict(empty, shield=[17]),
                          "reserve": dict(empty, extra=[17])}
        expected = {member: {"name": member, "lines": lines,
                             "base_elemental_amounts": {line: earth if items else elements for line, items in lines.items()}}
                    for member, lines in expected_lines.items()}
        for member, line in (("mage", "weapon"), ("guard", "shield")):
            expected[member]["shard_skills"] = [{"line": line, "skill_id": 100, "requirements": earth,
                                                 "base_requirements_met": True}]
        with tempfile.TemporaryDirectory() as folder, patch("quartz_catalog.daybreak_catalog", return_value=xipha_catalog_fixture(source)), \
                patch("quartz_catalog.horizon_quartz_catalog", return_value=source), \
                patch("quartz_catalog.daybreak_shard_skills", return_value=skills), \
                patch("quartz_catalog.horizon_shard_skills", return_value=skills):
            root = Path(folder)
            for game in ("daybreak1", "daybreak2", "horizon"):
                with self.subTest(game=game):
                    family = "horizon" if game == "horizon" else "daybreak"
                    expectation, _ = inputs(game)
                    expectation["build_sha256"] = pinned_games()[game]
                    stock = {"17": 2, "29": 1}
                    check = {"members": deepcopy(expected), "available_stock": stock, "required_stock": stock.copy()}
                    expectation[f"{family}_quartz_party"] = check
                    request = {"format": "fdkss.quartz-party-suggestion", "version": 1, "game": game, "members": {
                        "reserve": {"name": "reserve", "lines": expected_lines["reserve"], "targets": {}},
                        "mage": {"name": "mage", "lines": empty, "targets": {
                            "weapon": {"max_additions": 1, "skill_ids": [100], "candidate_ids": [17, 29]}}},
                        "guard": {"name": "guard", "lines": empty, "targets": {
                            "shield": {"max_additions": 1, "skill_ids": [100], "candidate_ids": [17]}}},
                    }}
                    path = root / "request.json"
                    path.write_text(json.dumps(request), encoding="utf-8")
                    output = root / f"{game}-party.json"
                    report = evaluate_quartz_party_suggestion(expectation, path, root, output)
                    self.assertEqual(report["status"], "passed")
                    self.assertFalse(report["fresh_live_acceptance"])
                    party, digest = read_document(output)
                    self.assertEqual({key: value["lines"] for key, value in party["members"].items()}, expected_lines)
                    self.assertEqual(report["quartz_party_suggestion"]["party_sha256"], digest)
                    verify = evaluate_horizon_quartz_party if game == "horizon" else evaluate_daybreak_quartz_party
                    self.assertEqual(verify(expectation, output, root)["status"], "passed")

                    withheld = root / "withheld.json"
                    del stock["29"]
                    self.assertEqual(evaluate_quartz_party_suggestion(expectation, path, root, withheld)["status"], "unavailable")
                    stock["29"] = 0
                    self.assertEqual(evaluate_quartz_party_suggestion(expectation, path, root, withheld)["status"], "failed")
                    stock["29"] = 1
                    check["required_stock"]["17"] = 1
                    self.assertEqual(evaluate_quartz_party_suggestion(expectation, path, root, withheld)["status"], "failed")
                    if game == "horizon":
                        stock["41"] = 1
                        check["required_stock"] = {"17": 2, "41": 1}
                        party["members"]["mage"]["lines"]["weapon"] = [41]
                        check["members"]["mage"]["lines"]["weapon"] = [41]
                        conflict = root / "horizon-conflict.json"
                        conflict.write_text(json.dumps(party), encoding="utf-8")
                        self.assertEqual(verify(expectation, conflict, root)["status"], "unavailable")
                        self.assertEqual(verify(expectation, conflict, root)["horizon_quartz_party"]["members"]["mage"]
                                         ["elemental_amounts_unavailable"][0]["item_id"], 41)
                    self.assertFalse(withheld.exists())

    def test_daybreak_quartz_suggestion_reserves_starting_stock_and_gates_publication(self):
        elements = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        source = {"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": item, "name": str(item), "elemental_amount": dict(elements, earth=earth, time=time)}
            for item, earth, time in ((17, 3, 4), (29, 3, 0), (31, 0, 4), (41, 3, 4))
        ]}
        skills = {"sha256": "b" * 64, "schema": "fixture", "skills": {
            101: {"name": "Earth", "requirements": dict(elements, earth=3)},
            102: {"name": "Time", "requirements": dict(elements, time=4)},
        }}
        starting = {"weapon": [], "shield": [17], "drive": [], "extra": []}
        expected = {"name": "Custom", "lines": dict(starting, weapon=[29, 31]),
                    "available_stock": {"17": 1, "29": 1, "31": 1, "41": 0},
                    "base_elemental_amounts": {line: dict(elements, earth=3, time=4) if line in ("weapon", "shield")
                                               else elements for line in starting},
                    "shard_skills": [{"line": "weapon", "skill_id": item, "requirements": row["requirements"],
                                      "base_requirements_met": True} for item, row in skills["skills"].items()]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for game in ("daybreak1", "daybreak2"):
                with self.subTest(game=game):
                    expect, _ = inputs(game)
                    expect.update(build_sha256=pinned_games()[game], daybreak_quartz_preset=deepcopy(expected))
                    request = {"format": "fdkss.daybreak-quartz-suggestion", "version": 1, "game": game,
                               "name": "Custom", "line": "weapon", "lines": starting, "skill_ids": [101, 102],
                               "candidate_ids": [41, 31, 29, 17], "max_additions": 2}
                    path, output = root / "request.json", root / f"{game}-preset.json"

                    def suggest(destination, skill_table=skills):
                        path.write_text(json.dumps(request), encoding="utf-8")
                        with patch("quartz_catalog.daybreak_catalog", return_value=xipha_catalog_fixture(source)), \
                                patch("quartz_catalog.daybreak_shard_skills", return_value=skill_table):
                            return evaluate_daybreak_quartz_suggestion(expect, path, root, destination)

                    report = suggest(output)
                    self.assertEqual(report["status"], "passed")
                    self.assertFalse(report["fresh_live_acceptance"])
                    result = report["daybreak_quartz_suggestion"]
                    self.assertEqual(result["added_item_ids"], [29, 31])
                    self.assertEqual(result["slot_eligibility"], "unavailable")
                    preset, digest = read_document(output)
                    self.assertEqual(preset["lines"], expected["lines"])
                    self.assertEqual(digest, result["preset_sha256"])
                    with self.assertRaises(FileExistsError):
                        suggest(output)
                    self.assertEqual(read_document(output)[1], digest)

                    refused = root / "refused.json"
                    request["max_additions"] = 1
                    self.assertEqual(suggest(refused)["status"], "failed")
                    request["max_additions"] = 2
                    self.assertEqual(suggest(refused, None)["status"], "unavailable")
                    stock = expect["daybreak_quartz_preset"]["available_stock"]
                    del stock["41"]
                    result = suggest(refused)
                    self.assertEqual(result["status"], "unavailable")
                    self.assertEqual(result["daybreak_quartz_suggestion"]["unknown_stock_item_ids"], [41])
                    stock["41"] = 1
                    result = suggest(refused)
                    self.assertEqual(result["status"], "failed")
                    self.assertEqual(result["daybreak_quartz_suggestion"]["added_item_ids"], [41])
                    self.assertFalse(refused.exists())

    def test_daybreak_suggestion_shares_stock_across_multiple_requested_lines(self):
        elements = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        earth = dict(elements, earth=3)
        time = dict(elements, time=4)
        source = {"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": 17, "name": "Rare", "elemental_amount": dict(earth, time=4)},
            {"item_id": 29, "name": "Earth", "elemental_amount": earth},
        ]}
        skills = {"sha256": "b" * 64, "schema": "fixture", "skills": {
            101: {"name": "Impact", "requirements": earth}, 102: {"name": "Delay", "requirements": time}}}
        expect, _ = inputs("daybreak2")
        check = {"name": "Joint", "lines": {"weapon": [29], "shield": [17], "drive": [], "extra": [29]},
                 "available_stock": {"17": 1, "29": 2},
                 "base_elemental_amounts": {"weapon": earth, "shield": dict(earth, time=4), "drive": elements, "extra": earth},
                 "shard_skills": [{"line": line, "skill_id": skill, "requirements": requirement, "base_requirements_met": True}
                                  for line, skill, requirement in (("weapon", 101, earth), ("shield", 102, time))]}
        expect.update(build_sha256=pinned_games()["daybreak2"], daybreak_quartz_preset=check)
        request = {"format": "fdkss.daybreak-quartz-suggestion", "version": 2, "game": "daybreak2", "name": "Joint",
                   "lines": {"weapon": [], "shield": [], "drive": [], "extra": [29]}, "targets": {
                       "shield": {"skill_ids": [102], "candidate_ids": [17], "max_additions": 1},
                       "weapon": {"skill_ids": [101], "candidate_ids": [17, 29], "max_additions": 1}}}
        with tempfile.TemporaryDirectory() as folder, patch("quartz_catalog.daybreak_catalog", return_value=xipha_catalog_fixture(source)), \
                patch("quartz_catalog.daybreak_shard_skills", return_value=skills):
            root = Path(folder)
            path, preset, failed = root / "request.json", root / "preset.json", root / "withheld.json"
            path.write_text(json.dumps(request), encoding="utf-8")
            report = evaluate_daybreak_quartz_suggestion(expect, path, root, preset)
            self.assertEqual(report["status"], "passed")
            results = report["daybreak_quartz_suggestion"]["targets"]
            self.assertEqual({line: row["added_item_ids"] for line, row in results.items()}, {"weapon": [29], "shield": [17]})
            self.assertEqual(read_document(preset)[0]["lines"], check["lines"])
            self.assertEqual(evaluate_daybreak_quartz_preset(expect, preset, root)["status"], "passed")
            check["available_stock"]["29"] = 1
            report = evaluate_daybreak_quartz_suggestion(expect, path, root, failed)
            self.assertEqual(report["status"], "failed")
            del check["available_stock"]["17"]
            report = evaluate_daybreak_quartz_suggestion(expect, path, root, failed)
            self.assertEqual(report["status"], "unavailable")
            self.assertFalse(failed.exists())

    def test_daybreak_preset_checks_base_amounts_and_shares_stock_across_lines(self):
        expect, _ = inputs()
        expect.update(game="daybreak1", build_sha256=pinned_games()["daybreak1"])
        elements = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        source = {"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": 17, "name": "First", "elemental_amount": {**elements, "earth": 2, "time": 1}},
            {"item_id": 29, "name": "Second", "elemental_amount": {**elements, "space": 4}},
            {"item_id": 31, "name": "Same Elements", "elemental_amount": {**elements, "earth": 2, "time": 1}},
        ]}
        preset = {"format": "fdkss.daybreak-quartz-preset", "version": 1, "game": "daybreak1",
                  "name": "Draft", "lines": {"weapon": [17, 29], "shield": [17], "drive": [], "extra": []}}
        expectation = {"name": "Draft", "base_elemental_amounts": {
            "weapon": {**elements, "earth": 2, "time": 1, "space": 4},
            "shield": {**elements, "earth": 2, "time": 1}, "drive": elements, "extra": elements,
        }, "available_stock": {"17": 2, "29": 1, "31": 1}}
        expect["daybreak_quartz_preset"] = expectation
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "preset.json"

            def audit():
                path.write_text(json.dumps(preset), encoding="utf-8")
                with patch("quartz_catalog.daybreak_catalog", return_value=xipha_catalog_fixture(source)) as loader:
                    result = evaluate_daybreak_quartz_preset(expect, path, path.parent)
                    loader.assert_called_once_with(path.parent, "daybreak1")
                    return result

            report = audit()
            self.assertEqual(report["status"], "passed")
            preview = report["daybreak_quartz_preset"]
            self.assertEqual(preview["slot_eligibility"], "unavailable")
            self.assertEqual(preview["stock"], [
                {"item_id": 17, "required": 2, "available": 2, "sufficient": True},
                {"item_id": 29, "required": 1, "available": 1, "sufficient": True},
            ])
            self.assertEqual(preview["lines"]["weapon"]["base_elemental_amounts"],
                             expectation["base_elemental_amounts"]["weapon"])
            self.assertEqual(report["coverage"]["scenario_loaded"]["status"], "unavailable")
            self.assertFalse(report["fresh_live_acceptance"])

            self.assertNotIn("item_ids_match", preview["lines"]["weapon"])
            expectation["lines"] = {"weapon": [17, 29], "shield": [17], "drive": [], "extra": []}
            self.assertTrue(audit()["daybreak_quartz_preset"]["lines"]["weapon"]["item_ids_match"])
            for alternates in ([31, 29], [29, 17]):
                with self.subTest(weapon=alternates):
                    preset["lines"]["weapon"] = alternates
                    report = audit()
                    self.assertEqual(report["status"], "failed")
                    preview = report["daybreak_quartz_preset"]
                    self.assertTrue(preview["lines"]["weapon"]["matches"])
                    self.assertFalse(preview["lines"]["weapon"]["item_ids_match"])
                    self.assertEqual(preview["lines"]["weapon"]["expected_item_ids"], [17, 29])
                    self.assertTrue(all(row["sufficient"] for row in preview["stock"]))
            preset["lines"]["weapon"] = [17, 29]
            expectation["lines"]["weapon"] = [True]
            with self.assertRaisesRegex(ValueError, "invalid expected Daybreak preset lines"):
                audit()
            expectation["lines"]["weapon"] = [99]
            with self.assertRaisesRegex(ValueError, "expectation contains an unknown Quartz ID"):
                audit()
            expectation["lines"]["weapon"] = [17, 29]

            del expectation["available_stock"]["29"]
            self.assertEqual(audit()["status"], "unavailable")
            expectation["available_stock"]["17"] = 0
            self.assertEqual(audit()["status"], "failed")
            expectation["available_stock"]["17"] = 2
            expectation["available_stock"]["29"] = 1
            expectation["base_elemental_amounts"]["weapon"]["space"] = 3
            self.assertEqual(audit()["status"], "failed")

            preset["lines"]["weapon"] = [False]
            with self.assertRaisesRegex(ValueError, "invalid Daybreak preset lines"):
                audit()
            preset["lines"]["weapon"] = [99]
            with self.assertRaisesRegex(ValueError, "unknown Quartz ID"):
                audit()

    def test_daybreak_party_checks_independent_members_and_shared_stock(self):
        expect, _ = inputs()
        expect.update(game="daybreak1", build_sha256=pinned_games()["daybreak1"])
        zero = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        earth = {**zero, "earth": 2}
        catalog = {"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": 17, "name": "Training Quartz", "elemental_amount": earth},
        ]}
        party = {"format": "fdkss.daybreak-quartz-party", "version": 1, "game": "daybreak1", "members": {
            "front": {"name": "Front", "lines": {"weapon": [17], "shield": [], "drive": [], "extra": []}},
            "support": {"name": "Support", "lines": {"weapon": [], "shield": [17], "drive": [], "extra": []}},
        }}
        config = {"available_stock": {"17": 1}, "required_stock": {"17": 2}, "members": {
            "front": {"name": "Front", "lines": {"weapon": [17], "shield": [], "drive": [], "extra": []},
                      "base_elemental_amounts": {"weapon": earth, "shield": zero, "drive": zero, "extra": zero}},
            "support": {"name": "Support", "lines": {"weapon": [], "shield": [17], "drive": [], "extra": []},
                        "base_elemental_amounts": {"weapon": zero, "shield": earth, "drive": zero, "extra": zero}},
        }}
        expect["daybreak_quartz_party"] = config
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "party.json"
            path.write_text(json.dumps(party), encoding="utf-8")
            with patch("quartz_catalog.daybreak_catalog", return_value=xipha_catalog_fixture(catalog)) as loader:
                def audit():
                    return evaluate_daybreak_quartz_party(expect, path, path.parent)

                report = audit()
                loader.assert_called_once_with(path.parent, "daybreak1")
                self.assertEqual(report["status"], "failed")
                self.assertFalse(report["fresh_live_acceptance"])
                preview = report["daybreak_quartz_party"]
                self.assertEqual(preview["slot_eligibility"], "unavailable")
                self.assertEqual([row["status"] for row in preview["members"].values()], ["passed", "passed"])
                self.assertEqual(preview["stock"], [{"item_id": 17, "required": 2, "available": 1, "sufficient": False}])
                config["available_stock"]["17"] = 2
                self.assertEqual(audit()["status"], "passed")
                config["available_stock"].clear()
                self.assertEqual(audit()["status"], "unavailable")
                config["required_stock"]["17"] = 1
                report = audit()
                self.assertEqual(report["status"], "failed")
                self.assertFalse(report["daybreak_quartz_party"]["required_stock_matches"])
                config["members"]["support"]["available_stock"] = {"17": 1}
                with self.assertRaisesRegex(ValueError, "one shared stock observation"):
                    audit()

    def test_daybreak_shard_skills_check_each_lines_base_requirements_and_missing_evidence(self):
        expect, _ = inputs()
        expect.update(game="daybreak2", build_sha256=pinned_games()["daybreak2"])
        elements = dict.fromkeys(("earth", "water", "fire", "wind", "time", "space", "mirage"), 0)
        requirements = {**elements, "earth": 2, "water": 1}
        shard_source = {"sha256": "b" * 64, "schema": {"source": "FalcomSchema"}, "skills": {
            200: {"name": "Training Guard", "record_index": 7, "requirements": requirements},
        }}
        quartz_source = {"source_sha256": {"t_item.tbl": "a" * 64}, "quartz": [
            {"item_id": 17, "name": "First", "elemental_amount": requirements},
            {"item_id": 29, "name": "Second", "elemental_amount": {**elements, "earth": 4}},
        ]}
        weapon = {"line": "weapon", "skill_id": 200, "requirements": requirements.copy(),
                  "base_requirements_met": True}
        shield = {**weapon, "line": "shield", "base_requirements_met": False}
        config = {"name": "Draft", "base_elemental_amounts": {
            "weapon": requirements, "shield": {**elements, "earth": 4}, "drive": elements, "extra": elements,
        }, "available_stock": {"17": 1, "29": 1}, "shard_skills": [weapon, shield]}
        expect["daybreak_quartz_preset"] = config
        preset = {"format": "fdkss.daybreak-quartz-preset", "version": 1, "game": "daybreak2",
                  "name": "Draft", "lines": {"weapon": [17], "shield": [29], "drive": [], "extra": []}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "preset.json"
            path.write_text(json.dumps(preset), encoding="utf-8")
            with patch("quartz_catalog.daybreak_catalog", return_value=xipha_catalog_fixture(quartz_source)), \
                    patch("quartz_catalog.daybreak_shard_skills", return_value=shard_source) as shard_loader:
                def audit():
                    return evaluate_daybreak_quartz_preset(expect, path, path.parent)

                report = audit()
                self.assertEqual(report["status"], "passed")
                self.assertFalse(report["fresh_live_acceptance"])
                shard_loader.assert_called_once_with(path.parent, "daybreak2")
                skills = report["daybreak_quartz_preset"]["shard_skills"]
                self.assertEqual(skills["source_sha256"], shard_source["sha256"])
                self.assertEqual([row["shortfall"] for row in skills["checks"]], [{}, {"water": 1}])
                weapon["requirements"]["earth"] = 3
                self.assertEqual(audit()["status"], "failed")
                weapon["requirements"]["earth"] = 2
                shield["base_requirements_met"] = True
                self.assertEqual(audit()["status"], "failed")
                shield["base_requirements_met"] = False
                config["shard_skills"].append(weapon)
                with self.assertRaisesRegex(ValueError, "duplicate Shard Skill"):
                    audit()
                config["shard_skills"].pop()
                shard_loader.return_value = None
                self.assertEqual(audit()["status"], "unavailable")
                config["available_stock"]["17"] = 0
                self.assertEqual(audit()["status"], "failed")

    def test_quartz_round_trip_compares_baseline_and_all_affected_stacks(self):
        plan, captures = captured_route()
        initial, restored = captures[0], deepcopy(captures[0])
        for snapshot in (initial, restored):
            for row in snapshot["inventory"]:
                row["acquisition_mark"] = row["item_id"] == 4340
        expect, _ = inputs()
        expect["build_sha256"] = plan["build_sha256"]
        expect["quartz_loadout"] = {
            "char_id": 0,
            "slots": [{"item_id": item, "level": 1} for item in (3960, 4340, 0, 0, 0, 0, 0)],
            "stock": {"4340": 1},
        }
        expect["quartz_initial_loadout"] = {
            "char_id": 0,
            "slots": [{"item_id": item, "level": 1} for item in (4340, 3960, 0, 0, 0, 0, 0)],
            "stock": {"4330": 5},
        }
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            plan_path = folder / "preview.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            paths = [folder / f"capture-{index}.json" for index in range(len(captures))]
            restored_path = folder / "restored.json"

            def audit():
                for path, data in zip((*paths, restored_path), (*captures, restored)):
                    path.write_text(json.dumps(data), encoding="utf-8")
                with patch("quartz_catalog.ordinary_quartz_elements", return_value=ELEMENTS):
                    return evaluate_quartz_route(expect, plan_path, paths, folder, restored_path)

            report = audit()
            self.assertEqual(report["status"], "passed")
            self.assertEqual(report["assessment_scope"], "quartz_round_trip")
            self.assertEqual(report["coverage"]["quartz_loadout"]["status"], "unavailable")
            restoration = report["quartz_restoration"]
            self.assertTrue(restoration["round_trip_same_process"])
            self.assertEqual([row["item_id"] for row in restoration["inventory"]], [3960, 4330, 4340])
            self.assertIs(restoration["inventory"][0]["acquisition_after"], False)
            self.assertEqual(restoration["restored_configuration"]["sha256"],
                             hashlib.sha256(restored_path.read_bytes()).hexdigest())
            with self.assertRaisesRegex(ValueError, "separate capture file"):
                evaluate_quartz_route(expect, plan_path, paths, folder, paths[0])

            expect["quartz_loadout"]["acquisition_marks"] = {"4340": True}
            self.assertEqual(audit()["status"], "unavailable")
            captures[-1]["inventory"][0]["acquisition_mark"] = True
            expect["quartz_initial_loadout"]["acquisition_marks"] = {"3960": False}
            self.assertEqual(audit()["status"], "passed")
            expect["quartz_initial_loadout"]["acquisition_marks"]["3960"] = True
            report = audit()
            self.assertEqual(report["status"], "failed")
            restoration = report["quartz_restoration"]
            self.assertEqual(restoration["state"], "matched")
            for key in ("initial_configuration", "restored_configuration"):
                self.assertEqual(restoration[key]["acquisition_marks"]["mismatches"], [
                    {"item_id": 3960, "expected": True, "observed": False},
                ])
            del expect["quartz_initial_loadout"]["acquisition_marks"]

            # 3960 is affected by the route even though neither expectation names its stock.
            affected = restored["inventory"][1]
            del affected["acquisition_mark"]
            report = audit()
            self.assertEqual(report["status"], "unavailable")
            self.assertEqual(report["quartz_restoration"]["state"], "incomplete")
            affected["acquisition_mark"] = True
            self.assertEqual(audit()["status"], "failed")
            affected["acquisition_mark"] = False

            expect["quartz_initial_loadout"]["slots"][0]["item_id"] = 4330
            report = audit()
            self.assertEqual(report["status"], "failed")
            self.assertEqual(report["quartz_restoration"]["state"], "matched")
            self.assertEqual(report["quartz_restoration"]["initial_configuration"]["status"], "failed")
            expect["quartz_initial_loadout"]["slots"][0]["item_id"] = 4340

            del restored["process"]
            self.assertEqual(audit()["status"], "unavailable")
            del initial["process"]
            restored["process"] = {"pid": 11, "creation_filetime": 501}
            with self.assertRaisesRegex(ValueError, "different game processes"):
                audit()

    def test_details_export_preserves_action_identity_and_refuses_invalid_inputs(self):
        expect_path = Path(__file__).with_name("fixtures") / "structured-gameplay-horizon-effects-expect.json"
        _, trace = inputs("horizon-effects")
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            trace_path, replay_path = (folder / name for name in ("trace.json", "replay.json"))
            command = [sys.executable, str(TOOLS / "structured_gameplay_acceptance.py"),
                       "--expect", str(expect_path), "--trace", str(trace_path), "--details-output"]

            def run(path):
                trace_path.write_text(json.dumps(trace), encoding="utf-8")
                return subprocess.run([*command, str(path)], capture_output=True, text=True, check=False)

            result = run(replay_path)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            data = replay_path.read_bytes()
            replay, = json.loads(data)
            self.assertEqual(hashlib.sha256(data).hexdigest(), report["details_replay"]["sha256"])
            self.assertEqual(replay["outcome"], "Victory")
            self.assertFalse(replay["isComplete"])
            self.assertEqual(replay["observationIdentity"]["pipeOrigin"], "Fixture")
            rows = replay["events"]
            self.assertEqual([row["sequence"] for row in rows], list(range(3, 10)))
            self.assertEqual([row.get("effectiveAmount") for row in rows], [None, 17, None, 5, 14, 0, 4])
            self.assertEqual(rows[-1]["moveId"], "sweep")
            self.assertNotIn("moveName", rows[-1])
            self.assertEqual(rows[-2]["targetId"], "secondary-target")
            self.assertEqual(rows[-2]["rawEffectId"], "effect-4")
            self.assertEqual(run(replay_path).returncode, 2)
            self.assertEqual(replay_path.read_bytes(), data)

            refused = folder / "refused.json"
            trace["combatants"].pop()
            missing = run(refused)
            self.assertEqual(missing.returncode, 2)
            self.assertIn("unknown combatant", missing.stderr)
            self.assertFalse(refused.exists())
            trace["combatants"] = replay["actors"]
            trace["events"][7]["observed_at"] = "2026-12-02T00:00:00Z"
            regressed = run(refused)
            self.assertEqual(regressed.returncode, 2)
            self.assertIn("timestamp regressed", regressed.stderr)
            self.assertFalse(refused.exists())
            trace["events"][7]["action"] = "invalid"
            failed = run(refused)
            self.assertEqual(failed.returncode, 1)
            self.assertFalse(refused.exists())

    def test_quartz_route_gate_checks_recorded_steps_and_an_independent_final_configuration(self):
        for game, slot_count in (("sky1", 6), ("sky2", 7)):
            with self.subTest(game=game), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                build = pinned_games()[game]
                plan, captures = captured_route()
                plan.update(game=game, build_sha256=build)
                for capture in captures:
                    capture.update(game=game, build_sha256=build, slots=capture["slots"][:slot_count])
                expect, _ = inputs()
                expect.update(game=game, build_sha256=build, quartz_loadout={
                    "char_id": 0,
                    "slots": [{"item_id": item, "level": 1} for item in (3960, 4340, *([0] * (slot_count - 2)))],
                    "stock": {"3960": 0, "4340": 1, "4330": 5},
                })
                plan_path = folder / "preview.json"
                plan_path.write_text(json.dumps(plan), encoding="utf-8")
                paths = [folder / f"capture-{index}.json" for index in range(len(captures))]

                def audit():
                    for path, capture in zip(paths, captures):
                        path.write_text(json.dumps(capture), encoding="utf-8")
                    with patch("quartz_catalog.ordinary_quartz_elements", return_value=ELEMENTS) as lookup:
                        report = evaluate_quartz_route(expect, plan_path, paths, folder)
                        lookup.assert_called_once_with(folder, game)
                    return report

                report = audit()
                route = report["quartz_route"]
                self.assertEqual(report["status"], "passed")
                self.assertEqual(report["assessment_scope"], "quartz_route")
                self.assertEqual(report["coverage"]["quartz_loadout"]["status"], "unavailable")
                self.assertFalse(report["fresh_live_acceptance"])
                self.assertEqual([row["state"] for row in route["steps"]], ["matched"] * 3)
                self.assertEqual(route["final_configuration"]["status"], "passed")
                self.assertEqual(route["capture_sha256"], [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths])

                expect["quartz_loadout"]["slots"][1]["item_id"] = 4330
                report = audit()
                self.assertEqual(report["quartz_route"]["state"], "matched")
                self.assertEqual(report["status"], "failed")
                expect["quartz_loadout"]["slots"][1]["item_id"] = 4340

                captures[1]["inventory"][0]["count"] += 1
                report = audit()
                self.assertEqual(report["status"], "failed")
                self.assertEqual(report["quartz_route"]["final_configuration"]["status"], "passed")
                captures[1]["inventory"][0]["count"] -= 1

                del captures[1]["process"]
                report = audit()
                self.assertIsNone(report["quartz_route"]["same_process"])
                self.assertEqual(report["status"], "unavailable")
                captures[1]["process"] = captures[0]["process"]

                captures[-1]["inventory"].pop()
                report = audit()
                self.assertEqual(report["quartz_route"]["state"], "matched")
                self.assertEqual(report["status"], "unavailable")
                self.assertEqual(report["quartz_route"]["final_configuration"]["missing_stock"], [4330])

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

    def test_whole_encounter_verifies_repeat_occurrences_and_interleaved_effects(self):
        expect, trace = inputs("action-history")
        result = evaluate(expect, trace)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["coverage"]["action_registered"]["action"], "cast-two")
        history = result["coverage"]["encounter_actions"]
        self.assertEqual(history["status"], "passed")
        self.assertEqual([(action["action"], [hit["seq"] for hit in action["effects"]]) for action in history["observed"]],
                         [("cast-one", [4, 9]), ("counter", [7]), ("cast-two", [8, 10]), ("guard", [])])
        replay = details_encounter(trace, result)
        self.assertEqual([(row["actionId"], row["targetId"], row["effectiveAmount"]) for row in replay["events"]
                          if row["kind"] in ("Damage", "Healing")],
                         [("cast-one", "primary", 8), ("counter", "leader", 6), ("cast-two", "primary", 11),
                          ("cast-one", "secondary", 7), ("cast-two", "leader", 3),
                          (None, "leader", 3), (None, "primary", 4), (None, "leader", 2)])
        expect["action_effects"] = [{"target": "primary", "effect_kind": "damage", "count": 1, "amount": 11},
                                    {"target": "leader", "effect_kind": "healing", "count": 1, "amount": 3}]
        changed = deepcopy(trace)
        changed["events"][7].update(hp_before=29, hp_after=23)
        report = evaluate(expect, changed)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["coverage"]["effect_applied"]["status"], "passed")
        self.assertEqual(report["coverage"]["encounter_actions"]["action_sequences"], [5])
        self.assertEqual(evaluate(dict(expect, action_occurrence=3), trace)["status"], "failed")
        self.assertEqual(evaluate({key: val for key, val in expect.items() if key != "action_occurrence"}, trace)["status"], "failed")
        with self.assertRaisesRegex(ValueError, "invalid expected action occurrence"):
            evaluate(dict(expect, action_occurrence=True), trace)

    def test_whole_encounter_distinguishes_unavailable_evidence_and_conflicts(self):
        expect, trace = inputs("action-history")
        prefix = dict(trace, events=trace["events"][:8])
        report = evaluate(expect, prefix, partial_journal=True)
        self.assertEqual(report["status"], "unavailable")
        self.assertEqual(report["coverage"]["encounter_actions"]["status"], "unavailable")
        bad = deepcopy(prefix)
        bad["events"][-1]["action"] = "unregistered"
        self.assertEqual(evaluate(expect, bad, partial_journal=True)["coverage"]["encounter_actions"]["sequences"], [7])

        events = [dict(row, seq=index) for index, row in enumerate(
            row for row in trace["events"] if row["kind"] != "effect_applied")]
        unavailable = evaluate(expect, dict(trace, events=events, unavailable={"effect_applied": "HP telemetry missing"}))
        self.assertEqual(unavailable["coverage"]["encounter_actions"]["status"], "unavailable")
        absent = evaluate(expect, dict(trace, events=events))
        self.assertEqual(absent["coverage"]["encounter_actions"]["status"], "failed")
        for action in expect["encounter_actions"]:
            action["effects"] = []
        expect.update(unlinked_hp_effects=[], unattributed_hp_loss=[])
        no_effect_trace = dict(trace, events=[dict(row, seq=index) for index, row in enumerate(
            row for row in events if row["kind"] not in ("hp_effect_observed", "hp_loss_observed"))])
        passed = evaluate(expect, no_effect_trace)
        self.assertEqual(passed["status"], "passed")
        with self.assertRaisesRegex(ValueError, "requires an accepted encounter with verified HP or resource effects"):
            details_encounter(no_effect_trace, passed)

    def test_observed_hp_effects_preserve_source_without_inferring_an_action(self):
        expect, trace = inputs("action-history")
        report = evaluate(expect, trace)
        observations = report["coverage"]["hp_effect_observed"]
        self.assertEqual(observations["status"], "passed")
        self.assertEqual([(row["actor"], row["amount"]) for row in observations["observed"]],
                         [(None, 3), ("leader", 4), (None, 2)])
        replay = details_encounter(trace, report)
        self.assertEqual([(row["kind"], row["sourceId"], row["actionId"], row["moveId"]) for row in replay["events"][-4:]],
                         [("Damage", None, None, None), ("Damage", "leader", None, None),
                          ("Healing", None, None, None), ("HpLoss", None, None, None)])

        partial = evaluate(expect, dict(trace, events=trace["events"][:14]), partial_journal=True)
        self.assertEqual(partial["coverage"]["hp_effect_observed"]["status"], "unavailable")
        for actor, status in ((None, "unavailable"), ("secondary", "failed")):
            changed = deepcopy(trace)
            changed["events"][13]["actor"] = actor
            report = evaluate(expect, changed)
            self.assertEqual(report["status"], status)
            self.assertEqual(report["coverage"]["hp_effect_observed"]["sequences"], [13])
        outside = deepcopy(trace)
        outside["events"][12]["encounter"] = "other-encounter"
        self.assertEqual(evaluate(expect, outside)["coverage"]["hp_effect_observed"]["sequences"], [12])
        for changes, error in (({"action": "cast-two"}, "cannot carry action or ability identity"),
                               ({"effect": "second-primary"}, "duplicate effect occurrence")):
            wrong = deepcopy(trace)
            wrong["events"][13].update(changes)
            with self.assertRaisesRegex(ValueError, error):
                evaluate(expect, wrong)

        del expect["encounter_actions"], expect["unattributed_hp_loss"]
        events = [dict(row, seq=index) for index, row in enumerate(
            row for row in trace["events"] if row["kind"] not in ("effect_applied", "hp_loss_observed"))]
        unlinked_only = dict(trace, events=events)
        accepted = evaluate(expect, unlinked_only)
        self.assertEqual(accepted["status"], "passed")
        replay = details_encounter(unlinked_only, accepted)
        self.assertEqual(sum(row["kind"] == "Damage" for row in replay["events"]), 2)

    def test_critical_flags_keep_confirmed_normal_distinct_from_unknown(self):
        expect, trace = inputs("action-history")
        accepted = evaluate(expect, trace)
        self.assertEqual(accepted["status"], "passed")
        events = details_encounter(trace, accepted)["events"]
        self.assertEqual({row["sequence"]: row["isCritical"] for row in events if "isCritical" in row},
                         {4: True, 8: False, 13: False})

        for seq, flag, status, field in (
            (8, None, "unavailable", "encounter_actions"), (8, True, "failed", "encounter_actions"),
            (9, False, "failed", "encounter_actions"), (13, None, "unavailable", "hp_effect_observed"),
            (13, True, "failed", "hp_effect_observed"),
        ):
            with self.subTest(seq=seq, flag=flag):
                changed = deepcopy(trace)
                changed["events"][seq]["is_critical"] = flag
                report = evaluate(expect, changed)
                self.assertEqual(report["status"], status)
                self.assertEqual(report["coverage"][field]["sequences"], [seq])
                with self.assertRaisesRegex(ValueError, "requires an accepted encounter"):
                    details_encounter(changed, report)

        for seq, flag, reason in ((4, 1, "invalid observed critical-hit flag"),
                                  (10, True, "invalid observed critical-hit flag"),
                                  (15, True, "unattributed HP loss cannot carry attributed damage metadata")):
            changed = deepcopy(trace)
            changed["events"][seq]["is_critical"] = flag
            with self.assertRaisesRegex(ValueError, reason):
                evaluate(expect, changed)

    def test_hp_continuity_distinguishes_gaps_and_missing_telemetry(self):
        expect, trace = inputs("hp-continuity")
        result = evaluate(expect, trace)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["coverage"]["hp_checkpoint"]["combatants"]["leader"]["changes_checked"], 2)
        projected = details_encounter(trace, result)
        self.assertEqual([row["sequence"] for row in projected["events"]], [5, 6, 7, 8, 9])

        broken = deepcopy(trace)
        broken["events"][9].update(hp_before=11, hp_after=4)
        report = evaluate(expect, broken)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["coverage"]["effect_applied"]["status"], "passed")
        gaps = report["coverage"]["hp_checkpoint"]["combatants"]["dummy"]["gaps"]
        self.assertEqual(gaps, [{"previous_seq": 6, "seq": 9, "expected_hp": 10, "observed_hp": 11},
                                {"previous_seq": 9, "seq": 11, "expected_hp": 4, "observed_hp": 3}])

        for excluded, unavailable in ((10, {}), (8, {"hp_loss_observed": "HP-loss telemetry was unavailable"})):
            remaining = [dict(row, seq=i) for i, row in enumerate(row for row in trace["events"] if row["seq"] != excluded)]
            report = evaluate(expect, dict(trace, events=remaining, unavailable=unavailable))
            self.assertEqual(report["status"], "unavailable")
            checked = report["coverage"]["hp_checkpoint"]
            self.assertEqual(checked["unavailable_streams"], unavailable)
            self.assertEqual(checked["combatants"]["leader"]["status"], "unavailable")
            if excluded == 10:
                self.assertEqual(checked["combatants"]["leader"]["missing"], ["end"])

        bad_checkpoint = deepcopy(trace)
        bad_checkpoint["events"][10]["hp"] = 32
        report = evaluate(expect, bad_checkpoint)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["coverage"]["hp_checkpoint"]["combatants"]["leader"]["checkpoint_mismatches"], ["end"])
        partial = dict(trace, events=trace["events"][:10])
        self.assertEqual(evaluate(expect, partial, partial_journal=True)["coverage"]["hp_checkpoint"]["status"], "unavailable")

    def test_fixture_matrix_matches_all_pinned_titles(self):
        root = Path(__file__).with_name("fixtures")
        expectations, traces = (read_document(root / f"structured-gameplay-additional-{name}.json")[0]
                                for name in ("expectations", "traces"))
        self.assertEqual(set(expectations), set(traces))
        cases = {game: (expectations[game], traces[game]) for game in expectations}
        self.assertFalse(set(cases) & {"sky2", "horizon"})
        cases.update({game: inputs(game) for game in ("sky2", "horizon")})
        self.assertEqual(set(cases), set(pinned_games()))
        matrix = check_fixture_matrix()
        self.assertFalse(matrix["fresh_live_acceptance"])
        self.assertEqual(matrix["mode"], "fixture")
        self.assertEqual(matrix["status"], "passed")
        self.assertEqual(set(matrix["games"]), set(cases))

        sessions = set()
        quartz_ready = set()
        for game, (expect, trace) in cases.items():
            with self.subTest(game=game):
                result = evaluate(expect, trace)
                self.assertEqual(matrix["games"][game]["fixture"], result)
                self.assertEqual(matrix["games"][game]["conflicting_encounter_end"]["status"], "failed")
                self.assertEqual(matrix["games"][game]["action_history"]["coverage"]["encounter_actions"]["status"], "passed")
                self.assertEqual(matrix["games"][game]["action_history"]["coverage"]["hp_effect_observed"]["status"], "passed")
                self.assertEqual(matrix["games"][game]["missing_hp_effect_source"]["status"], "unavailable")
                self.assertEqual(matrix["games"][game]["conflicting_critical_hit"]["sequences"], [8])
                self.assertEqual(matrix["games"][game]["hp_continuity_fixture"]["status"], "passed")
                self.assertEqual(matrix["games"][game]["discontinuous_hp"]["status"], "failed")
                self.assertEqual(matrix["games"][game]["action_outcomes_fixture"]["status"], "passed")
                self.assertEqual(matrix["games"][game]["conflicting_action_outcome"]["status"], "failed")
                self.assertEqual(matrix["games"][game]["conflicting_attempt_effect"]["status"], "failed")
                self.assertEqual(matrix["games"][game]["conflicting_action_effect"]["action_sequences"], [3, 6])
                self.assertEqual(result["game"], game)
                self.assertEqual(result["status"], "passed")
                self.assertEqual(result["mode"], "fixture")
                self.assertFalse(result["fresh_live_acceptance"])
                self.assertEqual(result["coverage"]["game_launched"]["status"], "unavailable")
                self.assertNotIn(result["session"], sessions)
                sessions.add(result["session"])
                for key in ("actor", "ability", "target"):
                    self.assertEqual(result["coverage"]["action_registered"][key], expect[key])
                if result["coverage"].get("quartz_loadout", {}).get("status") == "passed":
                    quartz_ready.add(game)
                trace["events"][-1]["encounter"] = "different-encounter"
                self.assertEqual(evaluate(expect, trace)["coverage"]["encounter_ended"]["status"], "failed")
        self.assertEqual(quartz_ready, {"sky1", "sky2"})

    def test_compact_export_replay_cannot_claim_gameplay_on_any_pinned_title(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "compact.json"
            for game, build in pinned_games().items():
                with self.subTest(game=game):
                    export = compact_export(game, build)
                    path.write_text(json.dumps(export), encoding="utf-8")
                    expect, _ = inputs()
                    expect.update(game=game, build_sha256=build)
                    if game not in {"sky1", "sky2"}:
                        del expect["quartz_loadout"]
                    report = evaluate_combat_log(expect, path)
                    self.assertEqual(report["mode"], "replay")
                    self.assertEqual(report["status"], "unavailable")
                    self.assertIsNone(report["session"])
                    self.assertIsNone(report["encounter"])
                    self.assertFalse(report["fresh_live_acceptance"])
                    self.assertTrue(all(row["status"] == "unavailable" for row in report["coverage"].values()))
                    detail = report["combat_log"]
                    self.assertEqual(detail["build_match"], "matched")
                    self.assertEqual(detail["retained_records"], len(export["records"]))
                    self.assertEqual(detail["sources"], export["sources"])
                    if "activity" in export["sources"]:
                        self.assertEqual(detail["activity_windows"], [{
                            "window_id": 1, "opening": "observed_start", "open_order": 2,
                            "closing": "observed_end", "close_order": 3,
                        }])
                    else:
                        self.assertEqual(detail["activity_windows"], [])
                        self.assertEqual(detail["record_states"], [{"kind": "resources", "state": "present", "count": 1}])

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

    def test_quartz_export_replay_checks_both_pinned_sky_layouts(self):
        builds = pinned_games()
        sky1 = read_document(Path(__file__).with_name("fixtures") /
                             "structured-gameplay-additional-expectations.json")[0]["sky1"]
        sky2, _ = inputs()
        for expect in (sky1, sky2):
            with self.subTest(game=expect["game"]), tempfile.TemporaryDirectory() as temp:
                game = expect["game"]
                expect["build_sha256"] = builds[game]
                target = expect["quartz_loadout"]
                snapshot = dict(format="fdkss.quartz-loadout", version=1, game=game,
                                build_sha256=builds[game], char_id=target["char_id"], atomic=False,
                                slots=[{"index": i, **slot} for i, slot in enumerate(target["slots"])],
                                inventory=[{"item_id": int(item), "count": count}
                                           for item, count in target["stock"].items()])
                path = Path(temp) / "captured.json"
                path.write_text(json.dumps(snapshot), encoding="utf-8")
                report = evaluate_quartz_export(expect, path)
                self.assertEqual(report["assessment_scope"], "quartz_export")
                self.assertEqual(report["status"], "passed")
                self.assertEqual(report["coverage"]["quartz_loadout"]["status"], "unavailable")
                self.assertFalse(report["fresh_live_acceptance"])
                self.assertEqual(report["quartz_export"]["slot_count"], 6 if game == "sky1" else 7)

                zero = next(row for row in snapshot["inventory"] if row["count"] == 0)
                target["acquisition_marks"] = {str(zero["item_id"]): False}
                report = evaluate_quartz_export(expect, path)
                self.assertEqual(report["status"], "unavailable")
                self.assertEqual(report["quartz_export"]["acquisition_marks"]["missing"], [zero["item_id"]])
                for observed, status in ((True, "failed"), (False, "passed")):
                    zero["acquisition_mark"] = observed
                    path.write_text(json.dumps(snapshot), encoding="utf-8")
                    report = evaluate_quartz_export(expect, path)
                    self.assertEqual(report["status"], status)
                    self.assertIs(report["quartz_export"]["acquisition_marks"]["marks"][0]["observed"], observed)
                zero["acquisition_mark"] = 0
                path.write_text(json.dumps(snapshot), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Invalid ordinary inventory acquisition mark"):
                    evaluate_quartz_export(expect, path)
                zero["acquisition_mark"] = False

                snapshot["inventory"].remove(zero)
                path.write_text(json.dumps(snapshot), encoding="utf-8")
                report = evaluate_quartz_export(expect, path)
                self.assertEqual(report["status"], "unavailable")
                self.assertEqual(report["quartz_export"]["missing_stock"], [zero["item_id"]])

                snapshot["slots"][0]["level"] += 1
                snapshot["inventory"].append({**zero, "count": 1})
                path.write_text(json.dumps(snapshot), encoding="utf-8")
                report = evaluate_quartz_export(expect, path)
                self.assertEqual(report["status"], "failed")
                self.assertEqual(report["quartz_export"]["slot_mismatches"][0]["index"], 0)
                self.assertEqual(report["quartz_export"]["stock_mismatches"], [
                    {"item_id": zero["item_id"], "expected": 0, "observed": 1},
                ])

                snapshot["inventory"].append(zero)
                path.write_text(json.dumps(snapshot), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Invalid inventory observation"):
                    evaluate_quartz_export(expect, path)

    def test_independent_sky2_control_and_horizon_comparison(self):
        sky = evaluate(*inputs())
        horizon = evaluate(*inputs("horizon"))
        self.assertEqual(sky["status"], "passed")
        self.assertEqual(horizon["status"], "passed")
        self.assertEqual(sky["mode"], "fixture")
        self.assertFalse(sky["fresh_live_acceptance"])
        self.assertFalse(horizon["fresh_live_acceptance"])
        self.assertEqual(sky["encounter"], horizon["encounter"])
        self.assertNotEqual(sky["session"], horizon["session"])
        self.assertEqual(sky["coverage"]["quartz_loadout"], {"status": "passed", "seq": 1})
        self.assertEqual(sky["coverage"]["action_registered"], {
            "status": "passed", "seq": 5, "action": "turn-16", "actor": "hero-1",
            "ability": "basic-strike", "target": "moss-beast-7",
        })
        self.assertEqual(horizon["coverage"]["action_registered"]["action"], "attack-9")

    def test_identity_and_duplicate_occurrence_refusals(self):
        for index, field, value, problem in (
            (5, "session", "other-run", "cross-session"),
            (5, "seq", 4, "event sequence"),
            (5, "seq", 9, "event sequence"),
            (5, "action", "turn-15", "duplicate action"),
            (5, "ability", None, "lacks encounter"),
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

    def test_quartz_requires_independent_slot_state_and_explicit_zero_stock(self):
        expect, trace = inputs()
        del trace["events"][1]["loadout"]["stock"]["3700"]
        self.assertEqual(evaluate(expect, trace)["coverage"]["quartz_loadout"]["status"], "failed")
        expect, trace = inputs()
        trace["events"][1]["loadout"]["slots"][0]["level"] += 1
        self.assertEqual(evaluate(expect, trace)["coverage"]["quartz_loadout"]["status"], "failed")

        expect, trace = inputs()
        expect["quartz_loadout"]["acquisition_marks"] = {"3700": False}
        self.assertEqual(evaluate(expect, trace)["status"], "unavailable")
        observed = trace["events"][1]["loadout"]
        observed["acquisition_marks"] = {"3700": True}
        self.assertEqual(evaluate(expect, trace)["status"], "failed")
        observed["acquisition_marks"]["3700"] = False
        self.assertEqual(evaluate(expect, trace)["status"], "passed")
        expect["quartz_loadout"]["acquisition_marks"] = {"310": False}
        with self.assertRaisesRegex(ValueError, "invalid loadout acquisition marks"):
            evaluate(expect, trace)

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

    def test_gameplay_timing_is_shared_with_loadouts_and_requires_valid_timestamps(self):
        expect, trace, receipt, captures = quartz_application_inputs("sky2")
        expect, trace = loadouts_scope_inputs(expect, trace)
        captures = bind_quartz_captures(trace, captures)
        expect["gameplay_timing"] = {"max_elapsed_ms": 3000}
        self.assertEqual(evaluate(expect, trace, launch_receipt=receipt, quartz_captures=captures)["status"], "passed")
        trace["events"][-1]["observed_at"] = "2026-12-02T20:00:05.001Z"
        result = evaluate(expect, trace, launch_receipt=receipt, quartz_captures=captures)
        self.assertEqual(result["coverage"]["quartz_preset_applied"]["status"], "passed")
        self.assertEqual(result["coverage"]["gameplay_timing"]["status"], "failed")

        expect, trace, receipt = supported_trace(*inputs("sky2"), pinned_games()["sky2"])
        expect["gameplay_timing"] = {"max_elapsed_ms": 2000}
        trace["events"][1]["observed_at"] = "2026-12-02T20:00:03"
        timing = evaluate(expect, trace, launch_receipt=receipt)["coverage"]["gameplay_timing"]
        self.assertEqual(timing["status"], "failed")
        self.assertEqual(timing["conflicts"], [
            {"seq": 1, "kind": "scenario_loaded", "reason": "invalid observation timestamp"}])

        expect, trace = inputs("sky2")
        expect["gameplay_timing"] = {"max_elapsed_ms": 2000}
        self.assertEqual(evaluate(expect, trace)["status"], "unavailable")
        with self.assertRaisesRegex(ValueError, "gameplay_timing requires"):
            evaluate(dict(expect, gameplay_timing={"max_elapsed_ms": True}), trace)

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
