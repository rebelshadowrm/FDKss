"""Check saved gameplay telemetry against an independently authored scenario."""
import argparse
from bisect import bisect_left
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re

from combat_observation_log import MAX_BYTES as MAX_COMBAT_LOG_BYTES, read_log
from combat_journal_replay import verify_journal_replay
from combat_observations import encode, output_file
from daybreak_quartz_planner import plan_additions, plan_indexed_additions, plan_shared_additions
from details_effect_summary import MAX_REPLAY as MAX_DETAILS_REPLAY, projected_encounter
from quartz_loadout import (
    FORMAT as QUARTZ_CAPTURE_FORMAT, LAYOUTS as QUARTZ_LAYOUTS, PRESET as QUARTZ_PRESET_FORMAT,
    has_acquisition_mark, observed_acquisition_marks, observed_inventory, ordinary_quartz_stack, plan_quartz_party,
    search_equipment_rearrangement, validate as validate_quartz_capture, verify_restoration,
)


FORMAT = "fdkss.structured-gameplay"
QUARTZ_PARTY_CAPTURE_FORMAT = "fdkss.quartz-party-capture"
QUARTZ_APPLICATION_ARRAYS = ("quartz_captures", "quartz_party_presets", "quartz_party_route_evidence")
QUARTZ_APPLICATION_FILES = {*QUARTZ_APPLICATION_ARRAYS, "quartz_preset", "quartz_tables"}
STEPS = ("scenario_loaded", "field_ready", "combat_started", "action_registered", "encounter_ended")
MODES = ("fixture", "replay", "supported_launch", "active_gameplay")
LAUNCH_MODES = ("supported_launch", "active_gameplay")
OUTCOMES = ("win", "loss", "escape")
EFFECT_KINDS = ("damage", "healing")
ACTION_FIELDS = ("actor", "ability", "target")
ACTION_OUTCOME_IDENTITIES = ("actor", "ability", "registered_target", "target")
ACTION_OUTCOME_RESULTS = ("miss", "evaded", "fully_blocked", "immune")
ACTION_TRIGGER_RELATIONS = ("assist", "counter", "follow_up")
STATUS_TRANSITIONS = ("applied", "refreshed", "removed")
HP_EFFECT_FIELDS = ("target", "effect_kind", "hp_before", "hp_after")
HP_CHANGE_EVENTS = ("effect_applied", "hp_effect_observed", "hp_loss_observed")
DAMAGE_CLASSES = ("unknown", "physical", "arts", "other")
COMBAT_RESOURCES = ("EP", "CP")
TRANSITIONS = {"knockout": "knockouts", "revival": "revivals"}
TRANSITION_EVENTS = {f"{name}_observed": name for name in TRANSITIONS}
COMBATANT_EVENTS = ("action_registered", "action_outcome_observed", "status_observed", "effect_applied", "damage_absorbed", "resource_changed",
                    "hp_loss_observed", "hp_effect_observed", "hp_checkpoint", *TRANSITION_EVENTS)
COMBAT_STREAM_EVENTS = {*COMBATANT_EVENTS, "combatant_changed", "combat_phase_changed"}
DAYBREAK_QUARTZ_LINES = ("weapon", "shield", "drive", "extra")
XIPHA_ROUTE_STEP_LIMIT = 64
MAX_BYTES = 2_000_000


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:/-]{1,128}", value) is not None


def display_name(value):
    return isinstance(value, str) and 0 < len(value) <= 128 and bool(value.strip()) and value.isprintable()


def uint(value):
    return type(value) is int and 0 <= value <= 0xffffffff


def require(condition, problem):
    if not condition:
        raise ValueError(problem)


def header(document, role):
    require(isinstance(document, dict) and document.get("format") == f"{FORMAT}.{role}" and
            type(document.get("version")) is int and document["version"] == 1, f"invalid {role} header")
    for key in ("game", "scenario"):
        require(identifier(document.get(key)), f"invalid {role} {key}")
    build = document.get("build_sha256")
    require(isinstance(build, str) and re.fullmatch(r"[0-9a-f]{64}", build), f"invalid {role} build SHA-256")


def check_loadout(value):
    require(isinstance(value, dict) and uint(value.get("char_id")), "invalid loadout character")
    slots = value.get("slots")
    require(isinstance(slots, list) and 0 < len(slots) <= 64 and all(
        isinstance(slot, dict) and uint(slot.get("item_id")) and uint(slot.get("level")) for slot in slots
    ), "invalid loadout slots")
    check_loadout_stock(value)


def check_loadout_stock(value):
    stock = value.get("stock")
    require(isinstance(stock, dict) and all(
        isinstance(item, str) and re.fullmatch(r"[1-9][0-9]{0,9}", item) and uint(int(item)) and uint(count)
        for item, count in stock.items()
    ), "invalid loadout stock")
    marks = value.get("acquisition_marks", {})
    require(isinstance(marks, dict) and len(marks) <= 64 and all(
        isinstance(item, str) and re.fullmatch(r"[1-9][0-9]{0,3}", item)
        and has_acquisition_mark(int(item)) and type(mark) is bool for item, mark in marks.items()
    ), "invalid loadout acquisition marks")


def check_acquisition_marks(expected, observed):
    marks = [{"item_id": int(item), "expected": mark, "observed": observed.get(item)}
             for item, mark in expected.items()]
    missing = [row["item_id"] for row in marks if row["observed"] is None]
    changed = [row for row in marks if row["observed"] is not None and row["observed"] != row["expected"]]
    status = "failed" if changed else "unavailable" if missing else "passed"
    return {"status": status, "marks": marks, "missing": missing, "mismatches": changed}


def quartz_member_key(value):
    return isinstance(value, str) and re.fullmatch(r"0|[1-9][0-9]{0,4}", value) is not None and int(value) < 65535


def quartz_buffer_slots(application):
    buffers = application.get("buffer_slots", [])
    members = application.get("members", {})
    require(isinstance(buffers, list) and ("buffer_slots" not in application or bool(members)),
            "Quartz buffer slots require a party expectation")
    allowed = set()
    for buffer in buffers:
        require(isinstance(buffer, dict) and set(buffer) == {"char_id", "index"}
                and uint(buffer["char_id"]) and uint(buffer["index"]), "invalid Quartz buffer slot")
        member, index = str(buffer["char_id"]), buffer["index"]
        require(member in members and index < len(members[member]["before"])
                and all(members[member][point][index]["item_id"] == 0 for point in ("before", "after")),
                "Quartz buffer slots must be empty in the initial and desired loadouts")
        key = buffer["char_id"], index
        require(key not in allowed, "duplicate Quartz buffer slot")
        allowed.add(key)
    return allowed


def check_quartz_application_expectation(expect):
    application = expect["quartz_application"]
    layout = QUARTZ_LAYOUTS.get(expect["game"])
    require(layout is not None and layout.build == expect["build_sha256"],
            "Quartz application requires a pinned Sky layout")
    require(isinstance(application, dict) and identifier(application.get("preset")), "invalid Quartz application preset")
    require("route_plan_sha256" not in application or ("members" in application and is_sha256(application["route_plan_sha256"])),
            "invalid Quartz party route plan digest")
    if "members" in application:
        members = application["members"]
        require(isinstance(members, dict) and 2 <= len(members) <= 16 and all(map(quartz_member_key, members))
                and "preset_sha256" not in application, "Quartz party application requires two to sixteen member IDs")
        for point in ("before", "after"):
            stock = application.get(point)
            require(isinstance(stock, dict) and set(stock) <= {"stock", "acquisition_marks"},
                    f"invalid Quartz party {point} inventory expectation")
            check_loadout_stock(stock)
    else:
        members = {None: application}
    for member, expected in members.items():
        require(isinstance(expected, dict) and ("preset_sha256" not in expected or is_sha256(expected["preset_sha256"]))
                and (member is None or "preset_sha256" in expected), "invalid expected authored Quartz preset digest")
        for point in ("before", "after"):
            loadout = expected.get(point)
            if member is not None:
                loadout = {"char_id": int(member), "slots": loadout, "stock": {}}
            check_loadout(loadout)
            require(len(loadout["slots"]) == layout.slots, f"invalid Quartz application {point} slot count")
        if member is None:
            require(expected["before"]["char_id"] == expected["after"]["char_id"],
                    "Quartz application must check the same character before and after")
    quartz_buffer_slots(application)


def scenario_steps(expect):
    header(expect, "expectation")
    scope = expect.get("scenario_scope", "combat")
    require(scope in ("combat", "loadouts"), "invalid scenario scope")
    if "gameplay_timing" in expect:
        timing = expect["gameplay_timing"]
        require(isinstance(timing, dict) and set(timing) == {"max_elapsed_ms"} and uint(timing["max_elapsed_ms"]),
                "gameplay_timing requires a nonnegative max_elapsed_ms")
    for key in ("save", "scene"):
        require(identifier(expect.get(key)), f"invalid expectation {key}")
    if scope == "loadouts":
        combat_checks = {*ACTION_FIELDS, "ability_name", "outcome", "field", "action_occurrence", "encounter_actions", "action_effects",
                         "action_outcomes", "action_triggers", "status_transitions",
                         "action_damage_classes", "action_resolved_damage", "action_resource_changes", "damage_absorptions",
                         "unattributed_hp_loss", "unlinked_hp_effects", "hp_continuity", "combatant_lifecycle", "combat_phases", "combat_streams",
                         *TRANSITIONS.values()}
        require(not combat_checks.intersection(expect), "Loadouts scenario cannot contain combat expectations")
        require("quartz_application" in expect, "Loadouts scenario requires a Quartz application expectation")
        return scenario_quartz_steps(expect, ("scenario_loaded",))
    for key in ACTION_FIELDS:
        require(identifier(expect.get(key)), f"invalid expectation {key}")
    if "action_occurrence" in expect:
        occurrence = expect["action_occurrence"]
        require(type(occurrence) is int and 1 <= occurrence <= 10000, "invalid expected action occurrence")
    if "ability_name" in expect:
        require(display_name(expect["ability_name"]), "invalid expected ability name")
    require(expect.get("outcome") in OUTCOMES, "invalid expected outcome")
    field = expect.get("field")
    require(isinstance(field, dict) and field.get("kind") in ("movement", "hostile"),
            "invalid field expectation")
    keys = ("actor", "from", "to") if field["kind"] == "movement" else ("target",)
    require(all(identifier(field.get(key)) for key in keys), "invalid field expectation identity")
    if field["kind"] == "movement":
        require(field["from"] != field["to"], "movement requires distinct checkpoints")
    steps = STEPS
    if "action_effects" in expect:
        expected_effect_totals(expect["action_effects"])
    if "encounter_actions" in expect:
        expected_encounter_actions(expect["encounter_actions"])
    if "combat_phases" in expect:
        require("encounter_actions" in expect, "combat_phases requires an independent encounter action history")
        expected_combat_phases(expect["combat_phases"], expect["encounter_actions"])
        steps = (*steps[:-1], "combat_phase_changed", steps[-1])
    if "action_triggers" in expect:
        require("encounter_actions" in expect, "action_triggers requires an independent encounter action history")
        expected_action_triggers(expect["action_triggers"], len(expect["encounter_actions"]))
    if "action_effects" in expect or "encounter_actions" in expect:
        steps = (*steps[:-1], "effect_applied", steps[-1])
    if "action_outcomes" in expect:
        expected_action_outcomes(expect["action_outcomes"])
        steps = (*steps[:-1], "action_outcome_observed", steps[-1])
    if "damage_absorptions" in expect:
        expected_damage_absorptions(expect["damage_absorptions"], expect)
        steps = (*steps[:-1], "damage_absorbed", steps[-1])
    if "status_transitions" in expect:
        expected_status_transitions(expect["status_transitions"])
        steps = (*steps[:-1], "status_observed", steps[-1])
    if "combatant_lifecycle" in expect:
        expected_combatant_lifecycle(expect["combatant_lifecycle"])
        steps = (*steps[:-1], "combatant_changed", steps[-1])
    if "action_damage_classes" in expect:
        classes = expect["action_damage_classes"]
        require("action_effects" in expect and isinstance(classes, list) and len(classes) <= 10000,
                "action_damage_classes requires action_effects and a bounded damage-class list")
        require(all(isinstance(row, dict) and identifier(row.get("target")) and uint(row.get("amount"))
                    and row.get("damage_class") in DAMAGE_CLASSES for row in classes),
                "invalid expected damage classification")
    if "action_resolved_damage" in expect:
        totals = expect["action_resolved_damage"]
        require("action_effects" in expect and isinstance(totals, list) and len(totals) <= 10000,
                "action_resolved_damage requires action_effects and a bounded damage list")
        require(all(isinstance(row, dict) and identifier(row.get("target")) and uint(row.get("amount"))
                    and "resolved_amount" in row and valid_resolved_amount(row["resolved_amount"]) for row in totals),
                "invalid expected resolved damage")
    if "action_resource_changes" in expect:
        changes = expect["action_resource_changes"]
        require(isinstance(changes, list) and 0 < len(changes) <= 10000, "invalid expected action resource changes")
        for change in changes:
            resource_change(change)
        steps = (*steps[:-1], "resource_changed", steps[-1])
    if "unattributed_hp_loss" in expect:
        losses = expect["unattributed_hp_loss"]
        require(isinstance(losses, list) and len(losses) <= 10000, "invalid expected unattributed HP losses")
        for loss in losses:
            hp_loss_values(loss)
        steps = (*steps[:-1], "hp_loss_observed", steps[-1])
    if "unlinked_hp_effects" in expect:
        effects = expect["unlinked_hp_effects"]
        require(isinstance(effects, list) and len(effects) <= 10000, "invalid expected HP effects without an action")
        for effect in effects:
            require(isinstance(effect, dict) and set(effect) <= {*HP_EFFECT_FIELDS, "actor", "is_critical"},
                    "invalid expected HP effect without an action")
            unlinked_hp_effect_values(effect)
        steps = (*steps[:-1], "hp_effect_observed", steps[-1])
    if "hp_continuity" in expect:
        bounds = expect["hp_continuity"]
        require(isinstance(bounds, dict) and 0 < len(bounds) <= 256 and all(
            identifier(target) and isinstance(hp, dict) and set(hp) == {"start", "end"} and all(map(uint, hp.values()))
            for target, hp in bounds.items()), "invalid expected combatant HP checkpoints")
        require(any(kind in steps for kind in HP_CHANGE_EVENTS), "HP continuity requires an independent HP effect or loss check")
        steps = (*steps[:-1], "hp_checkpoint", steps[-1])
    for name, key in TRANSITIONS.items():
        if key not in expect:
            continue
        rows = expect[key]
        require(isinstance(rows, list) and len(rows) <= 10000, f"invalid expected {name} observations")
        for row in rows:
            transition_identity(row, name)
            if name == "revival" and "after_knockouts" in row:
                count = row["after_knockouts"]
                require("knockouts" in expect and type(count) is int and 0 <= count <= 10000,
                        "revival after_knockouts requires an independent knockout list and nonnegative count")
        steps = (*steps[:-1], f"{name}_observed", steps[-1])
    if "combat_streams" in expect:
        expected_combat_streams(expect["combat_streams"], set(steps) & COMBAT_STREAM_EVENTS)
    return scenario_quartz_steps(expect, steps)


def scenario_quartz_steps(expect, steps):
    if "quartz_loadout" in expect:
        check_loadout(expect["quartz_loadout"])
        steps = (*steps, "quartz_loadout")
    if "quartz_application" in expect:
        check_quartz_application_expectation(expect)
        steps = (*steps, "quartz_preset_applied")
    return steps


def expected_effect_totals(rows):
    require(isinstance(rows, list) and 0 < len(rows) <= 10000, "invalid expected action effects")
    totals = {}
    for row in rows:
        require(isinstance(row, dict) and identifier(row.get("target")) and row.get("effect_kind") in EFFECT_KINDS
                and type(row.get("count")) is int and 0 < row["count"] <= 10000
                and type(row.get("amount")) is int and 0 <= row["amount"] <= row["count"] * 0xffffffff,
                "invalid expected action effect total")
        key = row["target"], row["effect_kind"]
        require(key not in totals, "duplicate expected action effect target/kind")
        totals[key] = row["count"], row["amount"]
    return totals


def hp_effect_values(row):
    require(isinstance(row, dict) and identifier(row.get("target")) and row.get("effect_kind") in EFFECT_KINDS
            and uint(row.get("hp_before")) and uint(row.get("hp_after")), "invalid applied HP effect")
    before, after = row["hp_before"], row["hp_after"]
    require((before >= after if row["effect_kind"] == "damage" else before <= after),
            "applied HP effect direction differs from kind")
    effect = {key: row[key] for key in HP_EFFECT_FIELDS}
    if "is_critical" in row:
        flag = row["is_critical"]
        require(row["effect_kind"] == "damage" and (flag is None or type(flag) is bool),
                "invalid observed critical-hit flag")
        effect["is_critical"] = flag
    return effect


def unlinked_hp_effect_values(row):
    effect = hp_effect_values(row)
    require(row.get("actor") is None or identifier(row["actor"]), "invalid HP effect source")
    return dict(effect, actor=row.get("actor"))


def expected_encounter_actions(rows):
    require(isinstance(rows, list) and 0 < len(rows) <= 10000, "invalid expected encounter actions")
    effects = 0
    for row in rows:
        require(isinstance(row, dict) and set(row) == {*ACTION_FIELDS, "effects"}
                and all(identifier(row[key]) for key in ACTION_FIELDS) and isinstance(row["effects"], list),
                "invalid expected encounter action")
        effects += len(row["effects"])
        require(len(rows) + effects <= 10000, "too many expected encounter action and effect records")
        for effect in row["effects"]:
            require(isinstance(effect, dict) and set(effect) <= {*HP_EFFECT_FIELDS, "is_critical"},
                    "invalid expected action HP effect")
            hp_effect_values(effect)


def expected_combat_streams(spec, observable):
    require(isinstance(spec, dict) and 1 <= len(spec) <= 16 and all(map(identifier, spec)), "invalid expected combat streams")
    seen = set()
    records = 0
    for stream in spec.values():
        require(isinstance(stream, dict) and stream.keys() == {"kinds", "records"} and uint(stream["records"]),
                "invalid expected combat stream")
        kinds = stream["kinds"]
        require(isinstance(kinds, list) and kinds and all(isinstance(kind, str) and kind in observable for kind in kinds)
                and len(set(kinds)) == len(kinds) and seen.isdisjoint(kinds),
                "combat stream kinds must be independently checked and assigned once")
        seen.update(kinds)
        records += stream["records"]
    require(records <= 10000, "too many expected combat stream records")


def source_cursor(cursor):
    require(isinstance(cursor, dict) and cursor.keys() == {"epoch", "ordinal"} and identifier(cursor["epoch"])
            and type(cursor["ordinal"]) is int and 0 <= cursor["ordinal"] < 2**64, "invalid combat source cursor")
    return cursor


def combat_stream_cursors(boundary, expected):
    cursors = boundary.get("source_cursors", {}) if boundary is not None else {}
    require(isinstance(cursors, dict) and cursors.keys() <= expected.keys(), "invalid combat source boundary cursors")
    return {stream: source_cursor(cursor) for stream, cursor in cursors.items()}


def check_combat_stream(expected, rows, before, after, unavailable_kinds, *, open_encounter):
    conflicts, missing = [], []
    anchored = [(0, "combat_started", before)] if before is not None else []
    for index, (row, cursor) in enumerate(rows, 1):
        if cursor is None:
            missing.append(row["seq"])
        else:
            anchored.append((index, row["seq"], cursor))
    if after is not None:
        anchored.append((len(rows), "encounter_ended", after))
    if len(rows) > expected or (not open_encounter and not unavailable_kinds and len(rows) != expected):
        conflicts.append({"reason": "normalized record count differs from the independent stream expectation"})
    if before is not None and after is not None and after["ordinal"] - before["ordinal"] != expected:
        conflicts.append({"reason": "source boundary count differs from the independent stream expectation"})
    for (prior_index, prior_label, prior), (index, label, cursor) in zip(anchored, anchored[1:]):
        recorded_delta = cursor["ordinal"] - prior["ordinal"]
        minimum_delta = index - prior_index
        comparison = {"previous": prior_label, "current": label, "observed_delta": recorded_delta,
                      "expected_for_recorded_events": minimum_delta}
        if cursor["epoch"] != prior["epoch"]:
            conflicts.append({**comparison, "reason": "producer epoch changed within the encounter"})
        elif recorded_delta < minimum_delta or (not unavailable_kinds and recorded_delta != minimum_delta):
            conflicts.append({**comparison, "reason": "source sequence skips or repeats an ordinal"})
    status = ("failed" if conflicts else "unavailable" if missing or unavailable_kinds or open_encounter
              or before is None or after is None else "passed")
    return {"status": status, "expected_records": expected, "observed_records": len(rows), "before": before, "after": after,
            "records_with_source_sequence": len(rows) - len(missing), "missing_sequences": missing,
            "unavailable_kinds": unavailable_kinds, "conflicts": conflicts}


def combat_stream_coverage(trace, expected, start, end, unavailable, *, open_encounter):
    streams = {kind: name for name, stream in expected.items() for kind in stream["kinds"]}
    before = combat_stream_cursors(start, expected)
    after = combat_stream_cursors(end, expected)
    observations = {name: [] for name in expected}
    conflicts = []
    end_seq = end["seq"] if end is not None else None
    for row in trace["events"]:
        name = streams.get(row["kind"])
        cursor = None
        if "source_sequence" in row:
            value = row["source_sequence"]
            require(isinstance(value, dict) and value.keys() == {"stream", "epoch", "ordinal"} and identifier(value["stream"]),
                    "invalid combat source sequence")
            cursor = source_cursor({key: value[key] for key in ("epoch", "ordinal")})
            if value["stream"] != name:
                conflicts.append({"seq": row["seq"], "reason": "event source stream differs from the independently assigned kind"})
        if name is not None:
            if not within_encounter(row, start, end_seq):
                conflicts.append({"seq": row["seq"], "reason": "source sequence observation is outside its encounter"})
            else:
                observations[name].append((row, cursor))
    checks = {name: check_combat_stream(stream["records"], observations[name], before.get(name), after.get(name),
                                        sorted(set(stream["kinds"]) & unavailable.keys()), open_encounter=open_encounter)
              for name, stream in expected.items()}
    statuses = {row["status"] for row in checks.values()}
    status = "failed" if conflicts or "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    return {"status": status, "streams": checks, "conflicts": conflicts}


def phase_mode(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,31}", value) is not None


def expected_combat_phases(phases, actions):
    require(isinstance(phases, list) and 1 <= len(phases) <= 256, "invalid expected combat phases")
    registered, effects = 0, Counter()
    for phase in phases:
        require(isinstance(phase, dict) and phase.keys() == {"mode", "registrations", "effects"}
                and phase_mode(phase["mode"]) and isinstance(phase["registrations"], list) and isinstance(phase["effects"], list),
                "invalid expected combat phase")
        for registration in phase["registrations"]:
            require(uint(registration) and registration == registered + 1 and registration <= len(actions),
                    "combat phase registrations must cover each expected action in order")
            registered += 1
        for effect in phase["effects"]:
            require(isinstance(effect, dict) and effect.keys() == {"registration", "ordinal"}
                    and uint(effect["registration"]) and 1 <= effect["registration"] <= registered and uint(effect["ordinal"]),
                    "invalid combat phase effect reference")
            registration = effect["registration"]
            require(effect["ordinal"] == effects[registration] + 1 and effect["ordinal"] <= len(actions[registration - 1]["effects"]),
                    "combat phases must reference each action effect in order")
            effects[registration] += 1
    require(registered == len(actions) and all(effects[index] == len(action["effects"]) for index, action in enumerate(actions, 1)),
            "combat phases must cover every expected action and applied HP effect")


def observed_combat_phase(row):
    phase = row.get("phase")
    require(isinstance(phase, dict) and phase.keys() == {"id", "mode"}
            and identifier(phase["id"]) and phase_mode(phase["mode"]), "invalid observed combat phase")
    return phase


def combat_phase_coverage(trace, expected, actions, start, end, *, unavailable, open_encounter):
    phases, conflicts, missing_times = [], [], []
    phase_ids = set()
    registrations = {action: index for index, action in enumerate(actions, 1)}
    effect_counts = Counter()
    end_seq = end["seq"] if end is not None else None
    end_at = observation_time(end) if end and end.get("observed_at") is not None else None
    previous_at = None
    initial = start is not None and "phase" in start
    stream_missing = "combat_phase_changed" in unavailable or not initial
    actions_missing = "action_registered" in unavailable
    effects_missing = "effect_applied" in unavailable
    for row in trace["events"]:
        kind, seq = row["kind"], row["seq"]
        phase_start = (row is start and initial) or kind == "combat_phase_changed"
        if kind == "combat_phase_changed":
            require(row.keys() <= {"kind", "seq", "session", "encounter", "phase", "observed_at", "source_sequence"}
                    and identifier(row.get("encounter")), "invalid observed combat phase transition")
            if not within_encounter(row, start, end_seq):
                conflicts.append({"seq": seq, "reason": "combat phase change is outside its encounter"})
                continue
        belongs = kind in ("action_registered", "effect_applied") and within_encounter(row, start, end_seq)
        if not (phase_start or belongs):
            continue
        if row.get("observed_at") is not None:
            at = observation_time(row)
            if (previous_at is not None and at < previous_at) or (end_at is not None and at > end_at):
                conflicts.append({"seq": seq, "reason": "combat phase record has a conflicting timestamp"})
            previous_at = at
        elif phase_start:
            missing_times.append(seq)
        if phase_start:
            phase = observed_combat_phase(row)
            if phase["id"] in phase_ids:
                conflicts.append({"seq": seq, "reason": "combat phase reuses an instance ID"})
            phase_ids.add(phase["id"])
            phases.append({**phase, "seq": seq, "registrations": [], "effects": [],
                           "observed_effective_hp": None if stream_missing or actions_missing or effects_missing else {"damage": 0, "healing": 0}})
        elif not stream_missing:
            current = phases[-1]
            registration = registrations.get(row.get("action"))
            if kind == "action_registered":
                current["registrations"].append(registration)
            elif linked_action(row, actions, end_seq) is None:
                conflicts.append({"seq": seq, "reason": "phase HP effect lacks a verified action link"})
            else:
                effect_counts[registration] += 1
                current["effects"].append({"registration": registration, "ordinal": effect_counts[registration], "seq": seq})
                current["observed_effective_hp"][row["effect_kind"]] += abs(row["hp_after"] - row["hp_before"])
    if not stream_missing:
        if len(phases) > len(expected) or (not open_encounter and len(phases) < len(expected)):
            conflicts.append({"reason": "combat phase count differs from the expectation"})
        for index, (actual, wanted) in enumerate(zip(phases, expected)):
            prefix = open_encounter and index == len(phases) - 1
            observed_effects = [{key: hit[key] for key in ("registration", "ordinal")} for hit in actual["effects"]]
            fields = {} if actions_missing else {"registrations": actual["registrations"]}
            if not actions_missing and not effects_missing:
                fields["effects"] = observed_effects
            if actual["mode"] != wanted["mode"] or any(observed_sequence_status(values, wanted[key], prefix) == "failed"
                                                        for key, values in fields.items()):
                conflicts.append({"seq": actual["seq"], "reason": "combat phase mode, registrations or effects differ from the expectation"})
    status = "failed" if conflicts else "unavailable" if stream_missing or actions_missing or effects_missing or missing_times or open_encounter else "passed"
    return {"status": status, "observed": phases, "missing_timestamps": missing_times, "conflicts": conflicts,
            **({"reason": unavailable.get("combat_phase_changed", "initial combat phase was not observed")} if stream_missing else {})}


def expected_action_triggers(rows, action_count):
    require(isinstance(rows, list) and len(rows) < action_count, "invalid expected action triggers")
    registrations = set()
    for row in rows:
        require(isinstance(row, dict) and row.keys() == {"registration", "parent_registration", "relation"}
                and uint(row["registration"]) and uint(row["parent_registration"])
                and 1 <= row["parent_registration"] < row["registration"] <= action_count
                and row["relation"] in ACTION_TRIGGER_RELATIONS, "invalid expected action trigger")
        require(row["registration"] not in registrations, "duplicate expected registration for action trigger")
        registrations.add(row["registration"])


def action_trigger_coverage(actions, expected, *, open_encounter=False):
    wanted = {row["registration"]: row for row in expected}
    registrations = {row["action"]: index for index, row in enumerate(actions, 1)}
    observed, conflicts = {}, []
    for index, row in enumerate(actions, 1):
        if "trigger" not in row:
            continue
        trigger = row["trigger"]
        require(isinstance(trigger, dict) and trigger.keys() == {"action", "relation"}
                and identifier(trigger["action"]) and trigger["relation"] in ACTION_TRIGGER_RELATIONS,
                "invalid observed action trigger")
        parent_index = registrations.get(trigger["action"])
        if parent_index is None or parent_index >= index or actions[parent_index - 1]["encounter"] != row["encounter"]:
            conflicts.append({"seq": row["seq"], "reason": "trigger does not reference an earlier action in this encounter"})
            continue
        parent = actions[parent_index - 1]
        if parent.get("observed_at") is not None and row.get("observed_at") is not None and observation_time(parent) > observation_time(row):
            conflicts.append({"seq": row["seq"], "reason": "trigger timestamp predates its parent action"})
        identity = {"registration": index, "parent_registration": parent_index, "relation": trigger["relation"]}
        observed[index] = {**identity, "seq": row["seq"], "action": row["action"], "parent_action": parent["action"],
                           "actor": row["actor"], "ability": row["ability"], "target": row["target"], "parent_actor": parent["actor"]}
        if identity != wanted.get(index):
            conflicts.append({"seq": row["seq"], "reason": "observed action trigger differs from the expected registration or relation"})
    missing = sorted(wanted.keys() - observed.keys())
    status = "failed" if conflicts else "unavailable" if open_encounter or missing else "passed"
    return {"status": status, "observed": list(observed.values()), "missing_registrations": missing, "conflicts": conflicts}


def transition_identity(row, name):
    require(isinstance(row, dict) and identifier(row.get("target")), f"{name} lacks target identity")
    actor, action = row.get("actor"), row.get("action")
    require(actor is None or identifier(actor), f"invalid {name} actor identity")
    require(action is None or (identifier(action) and actor is not None), f"{name} action requires an actor identity")
    return {"target": row["target"], "actor": actor, "action": action}


def within_encounter(row, start, end_seq):
    return (start is not None and row["encounter"] == start["encounter"] and row["seq"] > start["seq"]
            and (end_seq is None or row["seq"] < end_seq))


def observed_sequence_status(observed, expected, open_encounter):
    if open_encounter:
        return "unavailable" if observed == expected[:len(observed)] else "failed"
    return "passed" if observed == expected else "failed"


def combatant_ids(value):
    require(isinstance(value, list) and len(value) <= 256 and all(map(identifier, value))
            and len(set(value)) == len(value), "invalid or duplicate initial combatant ID")
    return set(value)


def combatant_transition(row):
    require(isinstance(row, dict) and identifier(row.get("target")) and row.get("transition") in ("joined", "retired"),
            "invalid combatant transition")
    return {key: row[key] for key in ("target", "transition")}


def expected_combatant_lifecycle(spec):
    require(isinstance(spec, dict) and spec.keys() == {"combatants", "initial", "transitions"}, "invalid combatant lifecycle expectation")
    roster = details_combatants(spec)
    active = combatant_ids(spec["initial"])
    seen = set(active)
    rows = spec["transitions"]
    require(isinstance(rows, list) and len(rows) <= 512, "invalid expected combatant transitions")
    for row in rows:
        identity = combatant_transition(row)
        target = identity["target"]
        require(row == identity, "unexpected field in expected combatant transition")
        if identity["transition"] == "joined":
            require(target not in seen, "expected combatant reuses an earlier instance identity")
            active.add(target)
            seen.add(target)
        else:
            require(target in active, "expected retirement has no active combatant instance")
            active.remove(target)
    require(seen == roster.keys(), "expected combatant inventory differs from initial and joined instances")


def combatant_lifecycle_coverage(trace, spec, start, end, *, changes_unavailable=None, open_encounter=False, shared_journal=False):
    expected = details_combatants(spec)
    roster = details_combatants(trace) if "combatants" in trace else {}
    conflicts = [{"combatant": actor, "reason": "combatant name or team differs from the expectation"}
                 for actor in sorted(expected.keys() & roster.keys()) if expected[actor] != roster[actor]]
    if not shared_journal:
        conflicts.extend({"combatant": actor, "reason": "unexpected combatant in the roster"} for actor in sorted(roster.keys() - expected.keys()))
    missing = sorted(expected.keys() - roster.keys())
    initial = combatant_ids(start["initial_combatants"]) if start and "initial_combatants" in start else None
    if initial is not None and initial != set(spec["initial"]):
        conflicts.append({"seq": start["seq"], "reason": "initial combatant instances differ from the expectation"})
    seen = set(initial or ())
    active = set(seen)
    registered = {}
    observed, actual, missing_times = [], [], []
    end_seq = end["seq"] if end is not None else None
    previous_at = observation_time(start) if start and start.get("observed_at") is not None else None
    end_at = observation_time(end) if end and end.get("observed_at") is not None else None
    for row in trace["events"]:
        kind = row["kind"]
        if kind == "combatant_changed":
            identity = combatant_transition(row)
            require(row.keys() <= {*identity, "kind", "seq", "session", "encounter", "observed_at", "source_sequence"}
                    and identifier(row.get("encounter")), "invalid observed combatant transition")
            target, seq = row["target"], row["seq"]
            if not within_encounter(row, start, end_seq):
                conflicts.append({"seq": seq, "reason": "combatant transition is outside its encounter"})
                continue
            if row.get("observed_at") is None:
                missing_times.append(seq)
            else:
                at = observation_time(row)
                if (previous_at is not None and at < previous_at) or (end_at is not None and at > end_at):
                    conflicts.append({"seq": seq, "reason": "combatant transition timestamp conflicts with the encounter"})
                previous_at = at
            if row["transition"] == "joined":
                if target in seen:
                    conflicts.append({"seq": seq, "target": target, "reason": "combatant arrival reuses an instance identity"})
                seen.add(target)
                active.add(target)
            else:
                if initial is not None and target not in active:
                    conflicts.append({"seq": seq, "target": target, "reason": "retirement has no active combatant instance"})
                active.discard(target)
            observed.append(identity)
            actual.append({**identity, "seq": seq})
        elif kind in COMBATANT_EVENTS and start and row["seq"] > start["seq"] and (end_seq is None or row["seq"] < end_seq):
            for field in ("actor", "target"):
                actor = row.get(field)
                if actor is None:
                    continue
                earlier_source = field == "actor" and kind != "action_registered" and identifier(row.get("action")) and linked_action(row, registered, end_seq)
                inactive = initial is not None and changes_unavailable is None and kind != "hp_checkpoint" and not earlier_source
                if not identifier(actor) or actor not in expected or (inactive and actor not in active):
                    conflicts.append({"seq": row["seq"], "field": field, "combatant": actor, "reason": "combat event references an inactive instance"})
            if kind == "action_registered" and row["actor"] in active:
                registered[row["action"]] = row
    sequence_status = "unavailable" if changes_unavailable else observed_sequence_status(observed, spec["transitions"], open_encounter)
    if sequence_status == "failed":
        conflicts.append({"reason": "combatant transitions differ from the independent expectation"})
    status = "failed" if conflicts else "unavailable" if missing or missing_times or initial is None or sequence_status == "unavailable" else "passed"
    return {"status": status, "initial": sorted(initial) if initial is not None else None, "observed": actual,
            "missing_combatants": missing, "missing_timestamps": missing_times, "conflicts": conflicts,
            **({"reason": changes_unavailable} if changes_unavailable else {})}


def expected_action_outcomes(rows):
    require(isinstance(rows, list) and len(rows) <= 10000, "invalid expected action outcomes")
    fields = {"registration", "result", *ACTION_OUTCOME_IDENTITIES}
    for row in rows:
        require(isinstance(row, dict) and row.keys() == fields and type(row["registration"]) is int
                and 1 <= row["registration"] <= 10000 and row["result"] in ACTION_OUTCOME_RESULTS
                and all(identifier(row[key]) for key in ACTION_OUTCOME_IDENTITIES), "invalid expected action outcome")


def action_outcome_coverage(rows, expected, actions, effects, start, end_seq, *, open_encounter=False):
    observations, observed, bad_links = [], [], []
    attempts = {}
    registration = {action: index for index, action in enumerate(actions, 1)}
    fields = {"kind", "seq", "session", "encounter", "action", "actor", "target", "attempt", "result"}
    for row in rows:
        require(fields <= row.keys() <= fields | {"observed_at", "source_sequence"}
                and all(identifier(row[key]) for key in ("encounter", "action", "actor", "target", "attempt"))
                and row["result"] in ACTION_OUTCOME_RESULTS, "invalid observed action outcome")
        attempt = row["attempt"]
        require(attempt not in attempts, "duplicate action outcome attempt")
        attempts[attempt] = row["seq"]
        action = linked_action(row, actions, end_seq)
        if action is None or not within_encounter(row, start, end_seq):
            bad_links.append(row["seq"])
            continue
        identity = {"registration": registration[row["action"]], "actor": row["actor"], "ability": action["ability"],
                    "registered_target": action["target"], "target": row["target"], "result": row["result"]}
        observed.append(identity)
        observations.append({**identity, "action": row["action"], "attempt": attempt, "seq": row["seq"]})
    if bad_links:
        return {"status": "failed", "reason": "action outcome is outside its registered action or encounter",
                "sequences": bad_links, "observed": observations}
    conflicts = [{"attempt": row["attempt"], "outcome_seq": attempts[row["attempt"]], "effect_seq": row["seq"]}
                 for row in effects if row.get("attempt") in attempts]
    if conflicts:
        return {"status": "failed", "reason": "non-damaging action outcome shares an attempt with an applied HP effect",
                "conflicts": conflicts, "observed": observations}
    status = observed_sequence_status(observed, expected, open_encounter)
    result = {"status": status, "observed": observations}
    if status == "failed":
        result["reason"] = "explicit action outcomes differ from scenario"
    return result


def damage_absorption_values(row):
    fields = ("resolution", "target", "barrier", "before", "after", "incoming_amount")
    require(isinstance(row, dict) and row.get("resolution") in ("damage", "blocked")
            and all(identifier(row.get(key)) for key in ("target", "barrier"))
            and all(uint(row.get(key)) and row[key] <= 0x7fffffff for key in ("before", "after", "incoming_amount"))
            and row["before"] > row["after"] and row["incoming_amount"] > 0, "invalid observed barrier absorption")
    return {key: row[key] for key in fields}


def expected_damage_absorptions(rows, expect):
    require(isinstance(rows, list) and len(rows) <= 10000, "invalid expected damage absorptions")
    for row in rows:
        values = damage_absorption_values(row)
        require(row.keys() == {*values, "registration", "ordinal"}
                and all(uint(row[key]) and 1 <= row[key] <= 10000 for key in ("registration", "ordinal")),
                "invalid expected barrier absorption occurrence")
        prerequisite = "encounter_actions" if row["resolution"] == "damage" else "action_outcomes"
        require(prerequisite in expect, f"damage absorption requires an independent {prerequisite} expectation")


def damage_absorption_results(effects, outcomes):
    matches, ordinals = {}, Counter()
    for resolution, rows, field, value in (("damage", effects, "effect_kind", "damage"),
                                         ("blocked", outcomes, "result", "fully_blocked")):
        for row in rows:
            if row[field] != value:
                continue
            scope = (resolution, row["action"])
            ordinals[scope] += 1
            if "attempt" in row:
                matches.setdefault((resolution, row["attempt"]), []).append((row, ordinals[scope]))
    return matches


def damage_absorption_coverage(rows, expected, actions, effects, outcomes, start, end_seq, unavailable, *, open_encounter):
    results = damage_absorption_results(effects, outcomes)
    registrations = {action: index for index, action in enumerate(actions, 1)}
    conflicts, pending, observations = [], [], []
    groups = {}
    attempt_identities = {}
    seen = set()
    for index, row in enumerate(rows):
        values = damage_absorption_values(row)
        require(row.keys() <= {*values, "kind", "seq", "session", "encounter", "action", "actor", "attempt", "observed_at", "source_sequence"}
                and all(identifier(row.get(key)) for key in ("encounter", "action", "actor", "attempt")), "invalid absorption action or attempt")
        attempt, seq = row["attempt"], row["seq"]
        attempt_identity = (row["action"], row["target"], row["resolution"])
        if attempt_identities.setdefault(attempt, attempt_identity) != attempt_identity:
            conflicts.append({"seq": seq, "reason": "absorption attempt changes its action, target or resolution"})
        reduction = (attempt, row["barrier"])
        if reduction in seen:
            conflicts.append({"seq": seq, "reason": "barrier consumption was recorded twice for one attempt"})
        seen.add(reduction)
        action = linked_action(row, actions, end_seq)
        if action is None or not within_encounter(row, start, end_seq):
            conflicts.append({"seq": seq, "reason": "absorption is outside its registered action or encounter"})
            continue
        identity = {**values, "registration": registrations[row["action"]]}
        if row.get("observed_at") is None:
            pending.append({"seq": seq, "reason": "barrier observation timestamp is unavailable"})
        group = groups.setdefault((row["resolution"], attempt), {"result": None, "reductions": []})
        group["reductions"].append(values)
        candidates = results.get((row["resolution"], attempt), [])
        stream = "effect_applied" if row["resolution"] == "damage" else "action_outcome_observed"
        if not candidates and (open_encounter or stream in unavailable):
            pending.append({"seq": seq, "reason": "matching damage result or full block is unavailable"})
        elif len(candidates) != 1 or any(candidates[0][0][key] != row[key] for key in ("action", "actor", "target", "encounter")):
            conflicts.append({"seq": seq, "reason": "absorption lacks a unique result with the same attempt, action and target"})
        else:
            result, ordinal = candidates[0]
            identity["ordinal"] = ordinal
            group["result"] = result
        if index >= len(expected) or any(expected[index].get(key) != value for key, value in identity.items()):
            conflicts.append({"seq": seq, "reason": "absorption differs from the independent expectation"})
        observations.append({**identity, "seq": seq, "action": row["action"], "attempt": attempt, "absorbed": row["before"] - row["after"]})
    if not open_encounter and len(rows) != len(expected):
        conflicts.append({"reason": "absorption record count differs from the independent expectation"})
    for (resolution, attempt), group in groups.items():
        result, reductions = group["result"], group["reductions"]
        absorbed = sum(row["before"] - row["after"] for row in reductions)
        incoming = {row["incoming_amount"] for row in reductions}
        if len(incoming) != 1 or absorbed > min(incoming):
            conflicts.append({"attempt": attempt, "reason": "barrier reductions contradict the observed incoming damage"})
            continue
        if result is None:
            continue
        resolved = result.get("resolved_amount") if resolution == "damage" else 0
        if resolved is None:
            pending.append({"attempt": attempt, "reason": "post-barrier resolved damage was not observed"})
            continue
        effective = result["hp_before"] - result["hp_after"] if resolution == "damage" else 0
        total = resolved + absorbed
        observed_incoming = incoming.pop()
        if (resolution == "damage" and resolved == 0) or effective > resolved or total > observed_incoming or (
                not open_encounter and total != observed_incoming):
            conflicts.append({"attempt": attempt, "reason": "effective HP, resolved damage and absorption do not reconcile",
                              "effective_hp": effective, "post_barrier_resolved": resolved, "absorbed": absorbed, "incoming": observed_incoming})
    status = "failed" if conflicts else "unavailable" if pending or open_encounter else "passed"
    return {"status": status, "observed": observations, "conflicts": conflicts, "missing": pending}


def status_transition_values(row):
    fields = ("status_code", "transition", "target")
    require(isinstance(row, dict) and uint(row.get("status_code")) and row["status_code"] <= 0x7fffffff
            and row.get("transition") in STATUS_TRANSITIONS and identifier(row.get("target"))
            and ("actor" not in row or identifier(row["actor"])), "invalid status transition")
    return {key: row[key] for key in (*fields, "actor") if key in row}


def expected_status_transitions(rows):
    require(isinstance(rows, list) and len(rows) <= 10000, "invalid expected status transitions")
    for row in rows:
        identity = status_transition_values(row)
        require(row.keys() <= {*identity, "application", "registration"}
                and uint(row.get("application")) and 1 <= row["application"] <= 10000
                and ("registration" not in row or ("actor" in identity and uint(row["registration"])
                     and 1 <= row["registration"] <= 10000)), "invalid expected status application or registration")


def status_transition_coverage(rows, expected, actions, start, end, *, open_encounter):
    observed, observations, conflicts, missing_times = [], [], [], []
    instances = {}
    registrations = {action: index for index, action in enumerate(actions, 1)}
    end_seq = end["seq"] if end is not None else None
    previous_at = observation_time(start) if start and start.get("observed_at") is not None and rows else None
    end_at = observation_time(end) if end and end.get("observed_at") is not None and rows else None
    for boundary in (start, end):
        if rows and boundary is not None and boundary.get("observed_at") is None:
            missing_times.append(boundary["seq"])
    for row in rows:
        identity = status_transition_values(row)
        instance = row.get("status_instance")
        require(row.keys() <= {*identity, "status_instance", "kind", "seq", "session", "encounter", "observed_at", "action", "source_sequence"}
                and identifier(instance) and identifier(row.get("encounter"))
                and ("action" not in row or (identifier(row["action"]) and "actor" in identity)),
                "invalid status instance or action identity")
        seq = row["seq"]
        action = linked_action(row, actions, end_seq) if "action" in row else None
        if not within_encounter(row, start, end_seq) or ("action" in row and action is None):
            conflicts.append({"seq": seq, "reason": "status is outside its encounter or registered action"})
            continue
        at = observation_time(row) if row.get("observed_at") is not None else None
        if at is None:
            missing_times.append(seq)
        else:
            action_at = observation_time(action) if action and action.get("observed_at") is not None else None
            if ((previous_at is not None and at < previous_at) or (end_at is not None and at > end_at)
                    or (action_at is not None and at < action_at)):
                conflicts.append({"seq": seq, "reason": "status timestamp conflicts with its encounter or action"})
            previous_at = at

        current = instances.get(instance)
        subject = {key: identity[key] for key in ("target", "status_code")}
        if row["transition"] == "applied":
            if current is not None:
                conflicts.append({"seq": seq, "reason": "status application reuses an instance identity"})
                continue
            current = {**subject, "application": len(instances) + 1, "applied_at": at, "removed_seq": None,
                       "applied_seq": seq, "duration_us": None}
            instances[instance] = current
        elif current is None or current["removed_seq"] is not None or any(current[key] != value for key, value in subject.items()):
            conflicts.append({"seq": seq, "reason": "status transition lacks a matching active instance"})
            continue
        elif row["transition"] == "removed":
            current["removed_seq"] = seq
            if at is not None and current["applied_at"] is not None and at >= current["applied_at"]:
                current["duration_us"] = (at - current["applied_at"]) // timedelta(microseconds=1)

        identity["application"] = current["application"]
        if action is not None:
            identity["registration"] = registrations[row["action"]]
        observed.append(identity)
        observations.append({**identity, "status_instance": instance, "action": row.get("action"), "seq": seq,
                             "observed_at": at.isoformat() if at is not None else None})
    missing_attribution = []
    for actual, wanted, observation in zip(observed, expected, observations):
        if any(key not in wanted or wanted[key] != value for key, value in actual.items()):
            conflicts.append({"seq": observation["seq"], "reason": "status differs from the expected transition"})
        missing = [key for key in ("actor", "registration") if key in wanted and key not in actual]
        if missing:
            missing_attribution.append({"seq": observation["seq"], "fields": missing})
    if len(observed) > len(expected) or (not open_encounter and len(observed) < len(expected)):
        conflicts.append({"reason": "status transition count differs from scenario", "expected": len(expected), "observed": len(observed)})
    status = "failed" if conflicts else "unavailable" if open_encounter or missing_times or missing_attribution else "passed"
    lifetimes = [{"status_instance": instance, **{key: value for key, value in current.items() if key != "applied_at"},
                  "status": "passed" if status != "failed" and current["duration_us"] is not None else "unavailable"}
                 for instance, current in instances.items()]
    return {"status": status, "observed": observations, "lifetimes": lifetimes, "conflicts": conflicts,
            "missing_timestamps": missing_times, "missing_attribution": missing_attribution}


def transition_coverage(name, rows, expected, actions, start, end_seq, *, open_encounter=False):
    occurrences = set()
    observed, actual, bad_links = [], [], []
    for row in rows:
        occurrence = row.get(name)
        require(identifier(occurrence) and occurrence not in occurrences, f"invalid or duplicate {name} occurrence")
        require(identifier(row.get("encounter")), f"{name} lacks encounter identity")
        occurrences.add(occurrence)
        identity = transition_identity(row, name)
        observed.append(identity)
        actual.append({**identity, name: occurrence, "seq": row["seq"]})
        action_id = identity["action"]
        action = actions.get(action_id)
        wrong_action = action_id is not None and (
            action is None or row["seq"] <= action["seq"] or action["actor"] != identity["actor"] or
            action["encounter"] != row["encounter"])
        if not within_encounter(row, start, end_seq) or wrong_action:
            bad_links.append(row["seq"])
    if bad_links:
        return {"status": "failed", "reason": f"{name} outside its encounter or registered action scope",
                "sequences": bad_links}
    status = observed_sequence_status(observed, [transition_identity(row, name) for row in expected], open_encounter)
    if status == "failed":
        return {"status": "failed", "reason": f"explicit {name} observations differ from scenario", "observed": actual}
    return {"status": status, "observed": actual}


def hp_loss_values(row):
    require(isinstance(row, dict) and identifier(row.get("target")) and uint(row.get("hp_before"))
            and uint(row.get("hp_after")) and row["hp_before"] > row["hp_after"], "invalid observed HP loss")
    return {key: row[key] for key in ("target", "hp_before", "hp_after")}


def hp_loss_coverage(rows, expected, start, end_seq, *, open_encounter=False):
    occurrences = set()
    values, observations, outside = [], [], []
    for row in rows:
        loss = row.get("loss")
        require(identifier(loss) and loss not in occurrences, "invalid or duplicate HP loss occurrence")
        occurrences.add(loss)
        require(identifier(row.get("encounter")), "HP loss lacks encounter identity")
        require(all(row.get(key) is None for key in ("actor", "action", "ability", "ability_name",
                                                     "damage_class", "damage_class_provenance", "resolved_amount", "is_critical")),
                "unattributed HP loss cannot carry attributed damage metadata")
        hp = hp_loss_values(row)
        if not within_encounter(row, start, end_seq):
            outside.append(row["seq"])
        values.append(hp)
        observations.append({**hp, "loss": loss, "seq": row["seq"], "amount": hp["hp_before"] - hp["hp_after"]})
    if outside:
        return {"status": "failed", "reason": "HP loss is outside the observed encounter", "sequences": outside}
    status = observed_sequence_status(values, [hp_loss_values(row) for row in expected], open_encounter)
    if status == "failed":
        return {"status": "failed", "reason": "observed HP losses differ from scenario", "observed": observations}
    return {"status": status, "observed": observations}


def check_hp_continuity(groups, expected, start, end_seq, unavailable):
    checkpoints = {target: {"start": [], "end": []} for target in expected}
    changes = {target: [] for target in expected}
    unexpected = []
    for row in groups["hp_checkpoint"]:
        require(identifier(row.get("target")) and identifier(row.get("encounter"))
                and row.get("point") in ("start", "end") and uint(row.get("hp")), "invalid observed HP checkpoint")
        if row["target"] not in checkpoints or not within_encounter(row, start, end_seq):
            unexpected.append(row["seq"])
        else:
            checkpoints[row["target"]][row["point"]].append({"seq": row["seq"], "hp": row["hp"]})
    for kind in HP_CHANGE_EVENTS:
        for row in groups.get(kind, ()):
            if row["target"] in changes:
                changes[row["target"]].append(row)
    missing_streams = {key: unavailable[key] for key in HP_CHANGE_EVENTS if key in unavailable}
    reports = {}
    for target, bounds in expected.items():
        points = checkpoints[target]
        impacts = sorted(changes[target], key=lambda row: row["seq"])
        missing = [point for point, rows in points.items() if not rows]
        duplicates = [point for point, rows in points.items() if len(rows) > 1]
        mismatches = [point for point, rows in points.items() if any(row["hp"] != bounds[point] for row in rows)]
        opening, closing = (rows[0] if rows else None for rows in points.values())
        outside = [row["seq"] for row in impacts if (opening and row["seq"] <= opening["seq"])
                   or (closing and row["seq"] >= closing["seq"])]
        reversed_bounds = bool(opening and closing and opening["seq"] >= closing["seq"])
        current = opening
        gaps = []
        for row in impacts:
            if current is not None and row["hp_before"] != current["hp"]:
                gaps.append({"previous_seq": current["seq"], "seq": row["seq"],
                             "expected_hp": current["hp"], "observed_hp": row["hp_before"]})
            current = {"seq": row["seq"], "hp": row["hp_after"]}
        if closing and current is not None and closing["hp"] != current["hp"]:
            gaps.append({"previous_seq": current["seq"], "seq": closing["seq"],
                         "expected_hp": current["hp"], "observed_hp": closing["hp"]})
        status = ("failed" if duplicates or mismatches or outside or reversed_bounds or (gaps and not missing_streams) else
                  "unavailable" if missing or missing_streams or end_seq is None else "passed")
        reports[target] = {"status": status, "expected": bounds, "observed": points, "changes_checked": len(impacts),
                           "missing": missing, "duplicates": duplicates, "checkpoint_mismatches": mismatches,
                           "outside_checkpoints": outside, "reversed_checkpoints": reversed_bounds, "gaps": gaps}
    statuses = {row["status"] for row in reports.values()}
    status = "failed" if unexpected or "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    result = {"status": status, "combatants": reports, "unexpected_checkpoints": unexpected, "unavailable_streams": missing_streams}
    if "hp_checkpoint" in unavailable:
        result["checkpoint_unavailable_reason"] = unavailable["hp_checkpoint"]
    return result


def check_revival_order(revivals, expected, knockouts):
    ordered = [(actual, wanted["after_knockouts"]) for actual, wanted in zip(revivals["observed"], expected)
               if "after_knockouts" in wanted]
    if not ordered:
        return
    if knockouts["status"] != "passed":
        revivals.update(status="unavailable", reason="revival order requires verified knockout observations")
        return
    sequences = {}
    for knockout in knockouts["observed"]:
        sequences.setdefault(knockout["target"], []).append(knockout["seq"])
    mismatches = []
    for actual, wanted in ordered:
        actual["after_knockouts"] = bisect_left(sequences.get(actual["target"], ()), actual["seq"])
        if actual["after_knockouts"] != wanted:
            mismatches.append({"seq": actual["seq"], "expected_after_knockouts": wanted})
    if mismatches:
        revivals.update(status="failed", reason="revival is out of order relative to knockouts", mismatches=mismatches)


def linked_action(row, actions, end_seq):
    action = actions.get(row["action"])
    if (action is None or row["seq"] <= action["seq"] or (end_seq is not None and row["seq"] >= end_seq) or
            row["actor"] != action["actor"] or row["encounter"] != action["encounter"]):
        return None
    return action


def valid_resolved_amount(value):
    return value is None or (type(value) is int and 0 <= value <= 0x7fffffff)


def validate_effect_occurrence(row, seen):
    occurrence = row.get("effect")
    require(identifier(occurrence) and occurrence not in seen, "invalid or duplicate effect occurrence")
    seen.add(occurrence)
    kind = row.get("effect_kind")
    if "damage_class" in row or "damage_class_provenance" in row:
        cls, provenance = row.get("damage_class"), row.get("damage_class_provenance")
        require(kind == "damage" and cls in DAMAGE_CLASSES, "invalid observed damage classification")
        require(provenance is None if cls == "unknown" else identifier(provenance),
                "damage classification requires provenance for an observed class only")
    if "resolved_amount" in row:
        require(kind == "damage" and valid_resolved_amount(row["resolved_amount"]), "invalid observed resolved damage")


def collect_effects(rows, actions, end_seq):
    effects = set()
    by_action, bad_links = {}, []
    for row in rows:
        validate_effect_occurrence(row, effects)
        require("attempt" not in row or identifier(row["attempt"]), "invalid HP effect attempt identity")
        require(all(identifier(row.get(key)) for key in ("action", "actor", "target", "encounter")),
                "effect lacks action, actor, target or encounter identity")
        effect = hp_effect_values(row)
        if linked_action(row, actions, end_seq) is None:
            bad_links.append(row["seq"])
        else:
            by_action.setdefault(row["action"], []).append(dict(effect, effect=row["effect"], seq=row["seq"]))
    return by_action, bad_links


def critical_hit_differences(observed, expected):
    conflicting, missing = [], []
    for row, wanted in zip(observed, expected):
        flag = row.get("is_critical")
        if "is_critical" in wanted and flag != wanted["is_critical"]:
            (missing if flag is None else conflicting).append(row["seq"])
    return conflicting, missing


def unlinked_hp_effect_coverage(rows, expected, start, end_seq, used_effects, *, open_encounter=False):
    observations, outside = [], []
    for row in rows:
        validate_effect_occurrence(row, used_effects)
        require(identifier(row.get("encounter")), "HP effect lacks encounter identity")
        require(all(row.get(key) is None for key in ("action", "ability", "ability_name")),
                "HP effect without an action cannot carry action or ability identity")
        values = unlinked_hp_effect_values(row)
        if not within_encounter(row, start, end_seq):
            outside.append(row["seq"])
        observations.append(dict(values, effect=row["effect"], seq=row["seq"],
                                 amount=abs(values["hp_before"] - values["hp_after"])))
    result = {"observed": observations}
    if outside:
        return {**result, "status": "failed", "reason": "HP effect is outside the observed encounter", "sequences": outside}
    wanted = [{key: row[key] for key in HP_EFFECT_FIELDS} for row in expected]
    seen = [{key: row[key] for key in HP_EFFECT_FIELDS} for row in observations]
    status = observed_sequence_status(seen, wanted, open_encounter)
    if status == "failed":
        return {**result, "status": "failed", "reason": "observed HP effects differ from scenario"}
    missing, conflicting = [], []
    for actual, expectation in zip(observations, expected):
        if actual["actor"] == expectation.get("actor"):
            continue
        (missing if actual["actor"] is None else conflicting).append(actual["seq"])
    if conflicting:
        return {**result, "status": "failed", "reason": "observed HP effect source differs from scenario", "sequences": conflicting}
    wrong_critical, missing_critical = critical_hit_differences(observations, expected)
    if wrong_critical:
        return {**result, "status": "failed", "reason": "observed critical-hit flags differ from scenario", "sequences": wrong_critical}
    if missing:
        return {**result, "status": "unavailable", "reason": "expected HP effect source was not observed", "sequences": missing}
    if missing_critical:
        return {**result, "status": "unavailable", "reason": "expected critical-hit flags were not observed",
                "sequences": missing_critical}
    return {**result, "status": status}


def effect_coverage(effects, bad_links, expected, selected, *, open_encounter=False):
    """Assess linked observed effects for the independently selected action."""
    if bad_links:
        return {"status": "failed", "reason": "effect outside its registered action scope", "sequences": bad_links}
    hits, amounts = Counter(), Counter()
    selected_effects = effects.get(selected["action"], ()) if selected else ()
    for row in selected_effects:
        key = row["target"], row["effect_kind"]
        hits[key] += 1
        amounts[key] += abs(row["hp_before"] - row["hp_after"])

    observed = {key: (count, amounts[key]) for key, count in hits.items()}
    totals = [{"target": target, "effect_kind": kind, "count": count, "amount": amount}
              for (target, kind), (count, amount) in sorted(observed.items())]
    if open_encounter:
        within_totals = all(key in expected and count <= expected[key][0] and amount <= expected[key][1]
                            and (count != expected[key][0] or amount == expected[key][1])
                            for key, (count, amount) in observed.items())
        if within_totals:
            return {"status": "unavailable", "totals": totals}
    if selected is None or observed != expected:
        return {"status": "failed", "reason": "applied effect totals differ from scenario", "totals": totals}
    return {"status": "passed", "action": selected["action"], "totals": totals}


def encounter_action_coverage(actions, effects, bad_links, expected, *, effect_unavailable=None, open_encounter=False):
    observed = [dict({key: row[key] for key in ACTION_FIELDS}, action=row["action"], seq=row["seq"],
                     effects=effects.get(row["action"], [])) for row in actions]
    result = {"observed": observed}
    if bad_links:
        return {**result, "status": "failed", "reason": "effect outside its registered action scope", "sequences": bad_links}
    observed_identity = [tuple(row[key] for key in ACTION_FIELDS) for row in observed]
    expected_identity = [tuple(row[key] for key in ACTION_FIELDS) for row in expected]
    action_status = observed_sequence_status(observed_identity, expected_identity, open_encounter)
    if action_status == "failed":
        return {**result, "status": "failed", "reason": "ordered encounter actions differ from scenario"}
    if effect_unavailable is not None:
        return {**result, "status": "unavailable", "reason": effect_unavailable}
    unequal, conflicting, missing = [], [], []
    for actual, wanted in zip(observed, expected):
        values = [{key: effect[key] for key in HP_EFFECT_FIELDS} for effect in actual["effects"]]
        expected_values = [{key: effect[key] for key in HP_EFFECT_FIELDS} for effect in wanted["effects"]]
        if observed_sequence_status(values, expected_values, open_encounter) == "failed":
            unequal.append(actual["seq"])
        else:
            wrong, absent = critical_hit_differences(actual["effects"], wanted["effects"])
            conflicting.extend(wrong)
            missing.extend(absent)
    if unequal:
        return {**result, "status": "failed", "reason": "ordered HP effects differ from scenario", "action_sequences": unequal}
    if conflicting:
        return {**result, "status": "failed", "reason": "observed critical-hit flags differ from scenario", "sequences": sorted(conflicting)}
    if missing:
        return {**result, "status": "unavailable", "reason": "expected critical-hit flags were not observed", "sequences": sorted(missing)}
    return {**result, "status": action_status}


def damage_observations(rows, action):
    for row in rows:
        if row["effect_kind"] == "damage" and row["action"] == action:
            yield row, {"target": row["target"], "amount": row["hp_before"] - row["hp_after"],
                        "effect": row["effect"], "seq": row["seq"]}


def compare_damage_observations(observed, expected, action, field, unknown):
    result = {"action": action, "observed": observed}
    if (len(observed) != len(expected) or any(
            (actual["target"], actual["amount"]) != (wanted["target"], wanted["amount"])
            for actual, wanted in zip(observed, expected))):
        return {**result, "status": "failed", "reason": "ordered damage effects differ from scenario"}
    differences = [actual[field] for actual, wanted in zip(observed, expected) if actual[field] != wanted[field]]
    label = field.replace("_", " ")
    if any(actual != unknown for actual in differences):
        return {**result, "status": "failed", "reason": f"observed {label} differs from scenario"}
    if differences:
        return {**result, "status": "unavailable", "reason": f"required {label} was not observed"}
    return {**result, "status": "passed"}


def damage_class_coverage(rows, expected, action):
    observed = [{**damage, "damage_class": row.get("damage_class", "unknown"),
                 "provenance": row.get("damage_class_provenance")}
                for row, damage in damage_observations(rows, action)]
    return compare_damage_observations(observed, expected, action, "damage_class", "unknown")


def resolved_damage_coverage(rows, expected, action):
    observed = [{**damage, "resolved_amount": row.get("resolved_amount")}
                for row, damage in damage_observations(rows, action)]
    return compare_damage_observations(observed, expected, action, "resolved_amount", None)


def resource_change(row):
    require(isinstance(row, dict) and identifier(row.get("target")) and row.get("resource") in COMBAT_RESOURCES
            and all(type(row.get(key)) is int and 0 <= row[key] <= 0x7fffffff for key in ("before", "after")),
            "invalid EP or CP resource change")
    return {key: row[key] for key in ("target", "resource", "before", "after")}


def resource_coverage(rows, expected, actions, selected, end_seq, *, open_encounter=False):
    occurrences = set()
    selected_changes, observations, bad_links = [], [], []
    for row in rows:
        occurrence = row.get("change")
        require(identifier(occurrence) and occurrence not in occurrences, "invalid or duplicate resource change occurrence")
        occurrences.add(occurrence)
        require(all(identifier(row.get(key)) for key in ("action", "actor", "encounter")),
                "resource change lacks action, actor or encounter identity")
        change = resource_change(row)
        action = linked_action(row, actions, end_seq)
        if action is None:
            bad_links.append(row["seq"])
        elif action is selected:
            selected_changes.append(change)
            observations.append({**change, "change": occurrence, "seq": row["seq"],
                                 "delta": change["after"] - change["before"]})
    if bad_links:
        return {"status": "failed", "reason": "resource change outside its registered action scope", "sequences": bad_links}
    status = observed_sequence_status(selected_changes, [resource_change(row) for row in expected], open_encounter)
    if status == "failed" or (selected is None and not open_encounter):
        return {"status": "failed", "reason": "action resource changes differ from scenario", "observed": observations}
    return {"status": status, "action": selected["action"] if selected else None, "observed": observations}


def validate_trace_event_order(events, session, *, contiguous=True):
    previous = None
    for row in events:
        require(isinstance(row, dict), "invalid event")
        seq = row.get("seq")
        require(row.get("session") == session, "cross-session event")
        require(type(seq) is int and seq >= 0 and (previous is None or seq > previous)
                and (not contiguous or previous is None or seq == previous + 1),
                "event sequence is duplicated, regressed or has a gap")
        previous = seq


def trace_rows(trace, expect, steps, *, shared_journal=False):
    header(trace, "trace")
    require(all(trace[key] == expect[key] for key in ("game", "build_sha256", "scenario")),
            "trace game/build/scenario differs from expectation")
    require(trace.get("scenario_scope", "combat") == expect.get("scenario_scope", "combat"),
            "trace scenario scope differs from expectation")
    mode, session = trace.get("mode"), trace.get("session")
    require(mode in MODES and identifier(session) and identifier(trace.get("producer")),
            "invalid trace mode, session or producer")
    unavailable = trace.get("unavailable", {})
    require(isinstance(unavailable, dict) and all(
        key in (*steps, "game_launched") and isinstance(reason, str) and reason.strip() and len(reason) <= 512
        for key, reason in unavailable.items()
    ), "invalid unavailable coverage")
    events = trace.get("events")
    require(isinstance(events, list) and len(events) <= 10000, "expected at most 10000 events")
    validate_trace_event_order(events, session, contiguous=not shared_journal)
    groups = {kind: [] for kind in (*steps, "game_launched")}
    for row in events:
        kind = row.get("kind")
        require(isinstance(kind, str) and kind in groups, "unexpected event kind")
        require(not {"source_cursors", "source_sequence"}.intersection(row) or "combat_streams" in expect,
                "combat source sequences require an independent stream expectation")
        require("source_cursors" not in row or kind in ("combat_started", "encounter_ended"),
                "combat source cursors require an encounter boundary")
        require(kind not in unavailable, f"{kind} has both an event and an unavailable declaration")
        require(mode != "supported_launch" or kind == "game_launched", "launch-only trace contains gameplay")
        groups[kind].append(row)
    return groups, unavailable


def launch_timestamp(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                                                   r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})", value),
            "invalid saved launch timestamp")
    return parse_observed_at(value)


def to_filetime(timestamp):
    since_epoch = timestamp - datetime(1601, 1, 1, tzinfo=timezone.utc)
    return ((since_epoch.days * 86400 + since_epoch.seconds) * 1_000_000 + since_epoch.microseconds) * 10


def saved_process(process):
    require(isinstance(process, dict) and uint(process.get("pid")) and process["pid"] > 0
            and type(process.get("creation_filetime")) is int and 0 < process["creation_filetime"] < 2**64,
            "invalid saved launch process identity")
    return {key: process[key] for key in ("pid", "creation_filetime")}


def process_binding(document):
    process = saved_process(document.get("process"))
    observed_at = launch_timestamp(document.get("observed_at"))
    require(process["creation_filetime"] <= to_filetime(observed_at), "saved launch observation precedes process creation")
    return {**process, "observed_at": observed_at}


def validated_launch_receipt(receipt):
    header(receipt, "launch-receipt")
    require(identifier(receipt.get("producer")) and identifier(receipt.get("session")),
            "invalid saved launch receipt producer or session")
    binding = process_binding(receipt)
    requested_at = launch_timestamp(receipt.get("launch_requested_at"))
    require(to_filetime(requested_at) <= binding["creation_filetime"], "saved launch process predates its request")
    return binding, requested_at


def check_launch_receipt(trace, launch, receipt):
    builds, profiles_sha256 = pinned_game_builds()
    if receipt is not None:
        receipt_binding, requested_at = validated_launch_receipt(receipt)
    if builds.get(trace["game"]) != trace["build_sha256"]:
        return {"status": "failed", "reason": "launch trace build is unpinned for its title"}, profiles_sha256
    if receipt is None:
        binding = {"status": "unavailable", "reason": "no independent saved launch receipt supplied"} if launch else None
        return binding, profiles_sha256
    differing = [key for key in ("game", "build_sha256", "scenario", "producer", "session")
                 if receipt[key] != trace[key]]
    if launch is not None:
        try:
            trace_binding = process_binding(launch)
            differing.extend(key for key, value in receipt_binding.items() if trace_binding[key] != value)
        except ValueError as error:
            return {"status": "failed", "reason": str(error)}, profiles_sha256
    if differing:
        return {"status": "failed", "reason": "saved launch receipt differs from the trace", "mismatches": differing}, profiles_sha256
    if launch is None:
        return None, profiles_sha256
    binding = {**receipt_binding, "observed_at": receipt_binding["observed_at"].isoformat(),
               "launch_requested_at": requested_at.isoformat()}
    return {"status": "passed", "seq": launch["seq"], "process_binding": binding}, profiles_sha256


def check_gameplay_timing(trace, launch, expected=None):
    if trace["mode"] != "active_gameplay" or launch["status"] != "passed":
        return {"status": "unavailable", "reason": "timing requires a verified saved launch and active-gameplay trace"}

    started_at = launch_timestamp(launch["process_binding"]["observed_at"])
    max_elapsed = timedelta(milliseconds=expected["max_elapsed_ms"]) if expected is not None else None
    previous_at, previous_seq = started_at, launch["seq"]
    missing, conflicts = [], []
    checked = 0
    for row in trace["events"]:
        if row["kind"] == "game_launched":
            continue
        event = {"seq": row["seq"], "kind": row["kind"]}
        if row.get("observed_at") is None:
            missing.append(event)
            continue
        try:
            at = observation_time(row)
        except ValueError:
            conflicts.append({**event, "reason": "invalid observation timestamp"})
            continue
        checked += 1
        if at < previous_at:
            conflicts.append({**event, "reason": "observation timestamp regressed", "previous_seq": previous_seq})
        elif max_elapsed is not None and at - started_at > max_elapsed:
            conflicts.append({**event, "reason": "observation exceeds the expected elapsed time"})
        if at >= previous_at:
            previous_at, previous_seq = at, row["seq"]

    result = {"observations_checked": checked, "launch_observed_at": started_at.isoformat()}
    if expected is not None:
        result["max_elapsed_ms"] = expected["max_elapsed_ms"]
    result.update(missing=missing, conflicts=conflicts)
    if conflicts:
        return {**result, "status": "failed", "reason": "recorded gameplay timestamps conflict with the scenario"}
    if missing or not checked:
        return {**result, "status": "unavailable", "reason": "gameplay observation timestamps are missing"}
    return {**result, "status": "passed", "elapsed_us": (previous_at - started_at) // timedelta(microseconds=1)}


def evaluate(expect, trace=None, *, launch_receipt=None, quartz_captures=None, quartz_preset=None,
             quartz_party_presets=None, quartz_tables=None, quartz_route_evidence=None, partial_journal=False,
             shared_journal=False):
    steps = scenario_steps(expect)
    metadata_checks = tuple(key for key in ("ability_name", "encounter_actions", "action_triggers", "action_damage_classes", "action_resolved_damage", "combat_streams",
                                           "gameplay_timing") if key in expect)
    report = {"format": f"{FORMAT}.report", "version": 1,
              **{key: expect[key] for key in ("game", "build_sha256", "scenario")},
              "mode": None, "producer": None, "session": None, "encounter": None,
              "fresh_live_acceptance": False, "coverage": {}}
    loadouts_only = expect.get("scenario_scope") == "loadouts"
    if loadouts_only:
        report.update(scenario_scope="loadouts", combat={"status": "unavailable", "reason": "Loadouts scenario scope"})
    coverage = report["coverage"]
    require(launch_receipt is None or (isinstance(trace, dict) and trace.get("mode") in LAUNCH_MODES),
            "a saved launch receipt requires a supported-launch or active-gameplay trace")
    require(quartz_captures is None or (isinstance(trace, dict) and trace.get("mode") == "active_gameplay"
                                      and "quartz_application" in expect),
            "Quartz application captures require an active-gameplay trace and a quartz_application expectation")
    require((quartz_preset is None and quartz_party_presets is None and quartz_tables is None) or quartz_captures is not None,
            "Authored Quartz verification requires before and after captures")
    party = "members" in expect.get("quartz_application", {})
    require((quartz_party_presets is None or party) and (quartz_preset is None or not party),
            "Quartz preset files must match the single-character or party expectation")
    require(quartz_route_evidence is None or (party and quartz_captures is not None),
            "Quartz route evidence requires a saved party application")
    if trace is None:
        coverage.update({step: {"status": "unavailable", "reason": "no trace supplied"}
                         for step in ("game_launched", *steps, *metadata_checks)})
        return {**report, "status": "unavailable"}

    groups, unavailable = trace_rows(trace, expect, steps, shared_journal=shared_journal)
    report.update({key: trace[key] for key in ("mode", "producer", "session")})

    def record(step, rows, matches=None, *, blocked=False, open_step=partial_journal):
        if step in unavailable:
            coverage[step] = {"status": "unavailable", "reason": unavailable[step]}
        elif blocked:
            coverage[step] = {"status": "unavailable", "reason": "required preceding evidence unavailable"}
        elif not rows:
            coverage[step] = ({"status": "unavailable", "reason": "no observation in committed journal records"}
                              if open_step else {"status": "failed", "reason": "no observation"})
        elif len(rows) != 1 or (matches and not matches(rows[0])):
            coverage[step] = {"status": "failed", "reason": "observation differs from scenario"}
        else:
            coverage[step] = {"status": "passed", "seq": rows[0]["seq"]}
            return rows[0]
        return None

    mode = trace["mode"]
    launch = None
    if mode in LAUNCH_MODES or groups["game_launched"] or "game_launched" in unavailable:
        launch = record("game_launched", groups["game_launched"])
    else:
        coverage["game_launched"] = {"status": "unavailable", "reason": "no launch evidence in trace"}
    if mode in LAUNCH_MODES:
        binding, report["profiles_sha256"] = check_launch_receipt(trace, launch, launch_receipt)
        if binding is not None:
            coverage["game_launched"] = binding
    if mode == "supported_launch":
        coverage.update({step: {"status": "unavailable", "reason": "launch-only trace"}
                         for step in (*steps, *metadata_checks)})
        return {**report, "status": coverage["game_launched"]["status"]}
    if "gameplay_timing" in expect:
        coverage["gameplay_timing"] = check_gameplay_timing(trace, coverage["game_launched"], expect["gameplay_timing"])

    def after(row, prerequisite):
        return prerequisite is not None and row["seq"] > prerequisite["seq"]

    def missing(step, rows):
        return not rows and coverage[step]["status"] == "unavailable"

    loads = groups["scenario_loaded"]
    loaded = record("scenario_loaded", loads,
                    lambda row: row.get("save") == expect["save"] and row.get("scene") == expect["scene"] and
                    (mode != "active_gameplay" and launch is None or after(row, launch)),
                    blocked=mode == "active_gameplay" and missing("game_launched", loads))

    def record_quartz():
        if "quartz_loadout" in expect:
            target = expect["quartz_loadout"]

            def loadout_matches(row):
                observed = row.get("loadout")
                check_loadout(observed)
                return (after(row, loaded) and row.get("save") == expect["save"] and
                        observed["char_id"] == target["char_id"] and observed["slots"] == target["slots"] and
                        all(observed["stock"].get(item) == count for item, count in target["stock"].items()))

            snapshots = groups["quartz_loadout"]
            snapshot = record("quartz_loadout", snapshots, loadout_matches, blocked=missing("scenario_loaded", snapshots))
            if snapshot is not None and "acquisition_marks" in target:
                marks = check_acquisition_marks(target["acquisition_marks"], snapshot["loadout"].get("acquisition_marks", {}))
                coverage["quartz_loadout"].update(status=marks["status"], acquisition_marks=marks)

        if "quartz_application" in expect:
            applications = groups["quartz_preset_applied"]
            applied = record("quartz_preset_applied", applications,
                             lambda row: after(row, loaded) and row.get("save") == expect["save"]
                             and row.get("preset") == expect["quartz_application"]["preset"] and identifier(row.get("operation")),
                             blocked=missing("scenario_loaded", applications))
            if applied is not None:
                coverage["quartz_preset_applied"].update(
                    check_quartz_application(expect, trace, loaded, applied, coverage["game_launched"], quartz_captures,
                                             quartz_party_presets if party else quartz_preset, quartz_tables,
                                             route_evidence=quartz_route_evidence))

    def finish():
        checks = (*steps, *metadata_checks)
        required = (*checks, "game_launched") if mode == "active_gameplay" or groups["game_launched"] else checks
        statuses = {coverage[step]["status"] for step in required}
        return {**report, "status": "failed" if "failed" in statuses else
                "unavailable" if "unavailable" in statuses else "passed"}

    if loadouts_only:
        record_quartz()
        return finish()

    field = groups["field_ready"]
    ready = record("field_ready", field,
                   lambda row: after(row, loaded) and row.get("field") == expect["field"],
                   blocked=missing("scenario_loaded", field))
    starts = groups["combat_started"]
    start = record("combat_started", starts,
                   lambda row: after(row, ready) and identifier(row.get("encounter")),
                   blocked=missing("field_ready", starts))
    if start:
        report["encounter"] = start["encounter"]

    actions, ends = groups["action_registered"], groups["encounter_ended"]
    end_seq = ends[0]["seq"] if len(ends) == 1 else None
    open_encounter = partial_journal and not ends
    action_rows = {}
    matches = []
    for action in actions:
        action_id = action.get("action")
        require(identifier(action_id) and action_id not in action_rows, "invalid or duplicate action occurrence")
        require(all(identifier(action.get(key)) for key in ("encounter", *ACTION_FIELDS)),
                "action lacks encounter, actor, ability or target identity")
        require("trigger" not in action or "action_triggers" in expect, "action trigger requires an independent scenario expectation")
        name = action.get("ability_name")
        require(name is None or display_name(name), "invalid observed ability name")
        action_rows[action_id] = action
        if all(action[key] == expect[key] for key in ACTION_FIELDS):
            matches.append(action)
    occurrence = expect.get("action_occurrence")
    if occurrence is not None:
        matches = matches[occurrence - 1:occurrence]
    selected = None
    invalid_actions = any(not after(row, start) or row["encounter"] != report["encounter"] or
                          (end_seq is not None and row["seq"] >= end_seq) for row in actions)
    if invalid_actions:
        coverage["action_registered"] = {"status": "failed", "reason": "action outside the selected encounter"}
    else:
        selected = record("action_registered", matches, blocked=missing("combat_started", actions), open_step=open_encounter)
        if selected:
            coverage["action_registered"].update({key: selected[key] for key in ("action", *ACTION_FIELDS)})
        elif actions and not matches and not open_encounter:
            coverage["action_registered"] = {"status": "failed", "reason": "expected actor/ability/target was not registered"}

    observed_name = selected.get("ability_name") if selected else None
    if observed_name is not None:
        coverage["action_registered"]["ability_name"] = observed_name
    if "ability_name" in expect:
        if observed_name is None:
            coverage["ability_name"] = {"status": "unavailable", "reason": "selected action has no observed display name"}
        else:
            coverage["ability_name"] = {"status": "passed" if observed_name == expect["ability_name"] else "failed",
                                        "observed": observed_name, "expected": expect["ability_name"]}

    if "action_triggers" in expect:
        if invalid_actions:
            coverage["action_triggers"] = {"status": "failed", "reason": "action outside the selected encounter"}
        elif missing("action_registered", actions):
            coverage["action_triggers"] = {"status": "unavailable", "reason": "required action registrations unavailable"}
        else:
            coverage["action_triggers"] = action_trigger_coverage(actions, expect["action_triggers"], open_encounter=open_encounter)

    if "effect_applied" in groups:
        effects = groups["effect_applied"]
        by_action, bad_links = collect_effects(effects, action_rows, end_seq)
    if "encounter_actions" in expect:
        if invalid_actions:
            history = {"status": "failed", "reason": "action outside the selected encounter"}
        elif missing("action_registered", effects):
            history = {"status": "unavailable", "reason": "required action observations unavailable"}
        else:
            history = encounter_action_coverage(actions, by_action, bad_links, expect["encounter_actions"],
                                                effect_unavailable=unavailable.get("effect_applied"),
                                                open_encounter=open_encounter)
        coverage["encounter_actions"] = history
        if "action_effects" not in expect:
            coverage["effect_applied"] = {"status": history["status"]}
    if "combat_phases" in expect:
        coverage["combat_phase_changed"] = combat_phase_coverage(
            trace, expect["combat_phases"], action_rows, start, ends[0] if len(ends) == 1 else None,
            unavailable=unavailable, open_encounter=open_encounter)
    if "action_effects" in expect:
        if "effect_applied" in unavailable or missing("action_registered", effects):
            record("effect_applied", effects, blocked=True)
        else:
            coverage["effect_applied"] = effect_coverage(
                by_action, bad_links, expected_effect_totals(expect["action_effects"]), selected,
                open_encounter=open_encounter)
        for key, check in (("action_damage_classes", damage_class_coverage), ("action_resolved_damage", resolved_damage_coverage)):
            if key not in expect:
                continue
            if coverage["effect_applied"]["status"] == "passed":
                coverage[key] = check(effects, expect[key], selected["action"])
            else:
                coverage[key] = {"status": "unavailable", "reason": "action effects could not be verified"}
    if "action_outcomes" in expect:
        outcomes = groups["action_outcome_observed"]
        if "action_outcome_observed" in unavailable or missing("action_registered", outcomes):
            record("action_outcome_observed", outcomes, blocked=True)
        else:
            coverage["action_outcome_observed"] = action_outcome_coverage(
                outcomes, expect["action_outcomes"], action_rows, groups.get("effect_applied", ()), start, end_seq,
                open_encounter=open_encounter)
    if "damage_absorptions" in expect:
        rows = groups["damage_absorbed"]
        if "damage_absorbed" in unavailable or missing("action_registered", rows):
            record("damage_absorbed", rows, blocked=True)
        else:
            coverage["damage_absorbed"] = damage_absorption_coverage(
                rows, expect["damage_absorptions"], action_rows, groups.get("effect_applied", ()),
                groups.get("action_outcome_observed", ()), start, end_seq, unavailable, open_encounter=open_encounter)
    if "status_transitions" in expect:
        status_rows = groups["status_observed"]
        if "status_observed" in unavailable or missing("combat_started", status_rows):
            record("status_observed", status_rows, blocked=True)
        else:
            coverage["status_observed"] = status_transition_coverage(
                status_rows, expect["status_transitions"], action_rows, start, ends[0] if len(ends) == 1 else None,
                open_encounter=open_encounter)
    if "combatant_lifecycle" in expect:
        coverage["combatant_changed"] = combatant_lifecycle_coverage(
            trace, expect["combatant_lifecycle"], start, ends[0] if len(ends) == 1 else None,
            changes_unavailable=unavailable.get("combatant_changed"), open_encounter=open_encounter, shared_journal=shared_journal)
    if "action_resource_changes" in expect:
        changes = groups["resource_changed"]
        if "resource_changed" in unavailable or missing("action_registered", changes):
            record("resource_changed", changes, blocked=True)
        else:
            coverage["resource_changed"] = resource_coverage(
                changes, expect["action_resource_changes"], action_rows, selected, end_seq, open_encounter=open_encounter)
    if "unattributed_hp_loss" in expect:
        losses = groups["hp_loss_observed"]
        if "hp_loss_observed" in unavailable or missing("combat_started", losses):
            record("hp_loss_observed", losses, blocked=True)
        else:
            coverage["hp_loss_observed"] = hp_loss_coverage(
                losses, expect["unattributed_hp_loss"], start, end_seq, open_encounter=open_encounter)
    if "unlinked_hp_effects" in expect:
        unlinked = groups["hp_effect_observed"]
        if "hp_effect_observed" in unavailable or missing("combat_started", unlinked):
            record("hp_effect_observed", unlinked, blocked=True)
        else:
            used_effects = {row["effect"] for row in groups.get("effect_applied", ())}
            coverage["hp_effect_observed"] = unlinked_hp_effect_coverage(
                unlinked, expect["unlinked_hp_effects"], start, end_seq, used_effects, open_encounter=open_encounter)
    if "hp_continuity" in expect:
        coverage["hp_checkpoint"] = check_hp_continuity(groups, expect["hp_continuity"], start, end_seq, unavailable)
    for kind, name in TRANSITION_EVENTS.items():
        key = TRANSITIONS[name]
        if key not in expect:
            continue
        rows = groups[kind]
        if kind in unavailable or missing("combat_started", rows):
            record(kind, rows, blocked=True)
        else:
            coverage[kind] = transition_coverage(
                name, rows, expect[key], action_rows, start, end_seq, open_encounter=open_encounter)
    revivals = coverage.get("revival_observed")
    if revivals and revivals["status"] == "passed":
        check_revival_order(revivals, expect["revivals"], coverage.get("knockout_observed"))

    record("encounter_ended", ends,
           lambda row: after(row, start) and row.get("encounter") == report["encounter"] and
           row.get("outcome") == expect["outcome"], blocked=missing("combat_started", ends))
    if "combat_streams" in expect:
        coverage["combat_streams"] = combat_stream_coverage(
            trace, expect["combat_streams"], start, ends[0] if len(ends) == 1 else None, unavailable, open_encounter=open_encounter)

    record_quartz()
    return finish()


def unique_fields(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON field")
    return result


def invalid_constant(value):
    raise ValueError(f"invalid JSON constant {value}")


def read_document(path, max_bytes=MAX_BYTES):
    with path.open("rb") as stream:
        raw = stream.read(max_bytes + 1)
    require(len(raw) <= max_bytes, f"document exceeds {max_bytes} bytes")
    return (json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_fields, parse_constant=invalid_constant),
            hashlib.sha256(raw).hexdigest())


def read_trace_journal_bytes(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    require(len(raw) <= MAX_BYTES, f"journal exceeds {MAX_BYTES} bytes")
    return raw


def read_trace_journal(path):
    """Read committed JSONL observations and verify the optional completion record."""
    return parse_trace_journal(read_trace_journal_bytes(path))


def parse_trace_journal(raw):
    lines = raw.split(b"\n")
    tail = lines.pop()
    require(1 <= len(lines) <= 10002, "journal requires a committed header and at most 10000 events")

    def decode(line, encoding="utf-8"):
        document = json.loads(line.decode(encoding), object_pairs_hook=unique_fields, parse_constant=invalid_constant)
        require(isinstance(document, dict), "journal records must be JSON objects")
        return document

    trace = decode(lines[0], "utf-8-sig")
    header(trace, "trace-journal")
    mode = trace.get("mode")
    scope = trace.get("scenario_scope", "combat")
    require(mode in ("fixture", "replay", "active_gameplay") and "events" not in trace
            and (scope == "combat" or (scope == "loadouts" and mode == "active_gameplay")),
            "journal requires a fixture, replay or active-gameplay combat header, or an active-gameplay Loadouts header")
    builds, _ = pinned_game_builds()
    require(trace["game"] in builds, "journal title is outside the pinned game register")
    require(mode == "fixture" or builds[trace["game"]] == trace["build_sha256"],
            "journal build is unpinned for its title")
    trace.update(format=f"{FORMAT}.trace", events=[])
    payload = hashlib.sha256(lines[0] + b"\n")
    operations = set()
    sealed = False
    for index, line in enumerate(lines[1:], 1):
        row = decode(line)
        kind = row.get("kind")
        require(isinstance(kind, str), "journal record requires an event kind")
        if kind == "journal_end":
            require(index == len(lines) - 1 and not tail, "journal trailer must be the last record")
            require(set(row) == {"kind", "records", "payload_sha256"}
                    and type(row["records"]) is int and row["records"] == len(trace["events"])
                    and row["payload_sha256"] == payload.hexdigest(), "journal trailer count or digest differs")
            sealed = True
        else:
            if mode == "active_gameplay":
                require((kind == "game_launched") == (index == 1),
                        "active-gameplay journal requires one initial launch observation")
                if kind == "quartz_preset_applied":
                    operation = row.get("operation")
                    require(identifier(operation) and operation not in operations, "invalid or duplicate journal Quartz operation")
                    operations.add(operation)
            else:
                require(kind != "game_launched", "fixture or replay journal cannot record launch coverage")
            trace["events"].append(row)
            payload.update(line + b"\n")
    require(len(trace["events"]) <= 10000, "journal supports at most 10000 events")
    require(mode != "active_gameplay" or not sealed or trace["events"],
            "sealed active-gameplay journal requires a launch observation")
    capture = {"sealed": sealed, "records": len(trace["events"]), "payload_sha256": payload.hexdigest(),
               "uncommitted_tail_bytes": len(tail)}
    require(identifier(trace.get("session")), "invalid journal session")
    validate_trace_event_order(trace["events"], trace["session"])
    return trace, hashlib.sha256(raw).hexdigest(), capture


def shared_journal_encounters(trace, capture):
    """Index one load and its following field and combat sequences."""
    events = trace["events"]
    load_index = int(trace["mode"] == "active_gameplay")
    quartz_events = ({"quartz_loadout", "quartz_preset_applied"} if load_index else {"quartz_loadout"})
    if len(events) <= load_index and not capture["sealed"]:
        return {}
    require(len(events) > load_index and events[load_index]["kind"] == "scenario_loaded",
            "shared journal requires an initial saved scene")
    require(all(event["kind"] != "scenario_loaded" for event in events[load_index + 1:]),
            "shared journal requires one save load")
    fields = [index for index, event in enumerate(events) if event.get("kind") == "field_ready"]
    initial = events[:fields[0]] if fields else events
    require(all(event["kind"] in quartz_events for event in initial[load_index + 1:]),
            "shared journal requires a field observation before combat")
    encounters = {}
    for start, stop in zip(fields, (*fields[1:], len(events))):
        rows = events[start:stop]
        starts = [row for row in rows if row.get("kind") == "combat_started"]
        ends = [row for row in rows if row.get("kind") == "encounter_ended"]
        open_tail = stop == len(events) and not capture["sealed"]
        if not starts and not ends and open_tail and all(row["kind"] in quartz_events for row in rows[1:]):
            continue
        require(len(starts) == 1 and all(row["kind"] in quartz_events for row in rows[1:rows.index(starts[0])]),
                "shared journal field must be followed by a single combat start")
        encounter = starts[0].get("encounter")
        require(identifier(encounter) and encounter not in encounters, "invalid or duplicate shared journal encounter")
        require((not ends and open_tail) or
                (len(ends) == 1 and ends[0].get("encounter") == encounter and
                 all(row["seq"] <= ends[0]["seq"] or row["kind"] in quartz_events for row in rows)),
                "shared journal encounter requires a matching end record")
        prefix = initial if start == fields[0] else events[:load_index + 1]
        encounters[encounter] = dict(trace, events=[*prefix, *rows])
    return encounters


def evaluate_trace_journal(expect, trace, capture, *, shared_journal=False, session_trace=None, **evidence):
    report = evaluate(expect, trace, partial_journal=not capture["sealed"], shared_journal=shared_journal,
                      **evidence)
    report["journal"] = capture
    if trace["mode"] == "active_gameplay":
        timing = check_gameplay_timing(session_trace or trace, report["coverage"]["game_launched"])
        report["journal_timing"] = timing
        if timing["status"] == "failed" or report["status"] == "passed":
            report["status"] = timing["status"]
    if not capture["sealed"]:
        if report["status"] == "passed":
            report["status"] = "unavailable"
        for check in report["coverage"].values():
            if check["status"] == "unavailable":
                check.setdefault("reason", "coverage is incomplete in the committed journal records")
    return report


def manifest_input_path(root, value):
    require(isinstance(value, str) and value.strip() and "\0" not in value, "invalid manifest input path")
    return root / value


def manifest_input_pins(entry, scalar_fields, array_fields=()):
    pins = entry.get("input_sha256", {})
    problem = "input_sha256 must pin supplied inputs with one digest per ordered Quartz path"
    require(isinstance(pins, dict) and pins.keys() <= entry.keys(), problem)
    for field, wanted in pins.items():
        if field in array_fields:
            require(isinstance(wanted, list) and isinstance(entry[field], list)
                    and len(wanted) == len(entry[field]) and all(map(is_sha256, wanted)), problem)
        else:
            require(field in scalar_fields and is_sha256(wanted), problem)
    return pins


def input_pin_mismatches(pins, hashes):
    mismatches = []
    for field, expected in pins.items():
        if field not in hashes:
            continue
        observed = hashes[field]
        if field in QUARTZ_APPLICATION_ARRAYS:
            mismatches.extend({"input": f"{field}[{index}]", "expected": want, "observed": actual}
                              for index, (want, actual) in enumerate(zip(expected, observed, strict=True)) if want != actual)
        elif expected != observed:
            mismatches.append({"input": field, "expected": expected, "observed": observed})
    return mismatches


def read_manifest_quartz_application(root, entry):
    evidence, hashes = {}, {}
    if "quartz_captures" in entry:
        paths = entry["quartz_captures"]
        require(isinstance(paths, list) and len(paths) == 2, "quartz_captures requires before and after paths")
        captures = read_quartz_captures([manifest_input_path(root, path) for path in paths])
        evidence["quartz_captures"] = captures
        hashes["quartz_captures"] = [digest for _, digest in captures]
    if "quartz_preset" in entry:
        evidence["quartz_preset"] = read_document(manifest_input_path(root, entry["quartz_preset"]), max_bytes=65536)
        hashes["quartz_preset"] = evidence["quartz_preset"][1]
    if "quartz_tables" in entry:
        evidence["quartz_tables"] = manifest_input_path(root, entry["quartz_tables"])
    if "quartz_party_presets" in entry:
        paths = entry["quartz_party_presets"]
        require(isinstance(paths, list), "quartz_party_presets requires authored preset paths")
        presets = read_quartz_party_presets([manifest_input_path(root, path) for path in paths])
        evidence["quartz_party_presets"] = presets
        hashes["quartz_party_presets"] = [digest for _, digest in presets.values()]
    if "quartz_party_route_evidence" in entry:
        paths = entry["quartz_party_route_evidence"]
        require(isinstance(paths, list), "quartz_party_route_evidence requires a plan and optional capture paths")
        route = read_quartz_route_evidence([manifest_input_path(root, path) for path in paths])
        evidence["quartz_route_evidence"] = route
        hashes["quartz_party_route_evidence"] = [route[1], *(digest for _, digest in route[2])]
    return evidence, hashes


def check_journal_seal_entry(root, entry, trace, window, receipt, *, shared):
    fields = {"expectation", "sha256"}
    require(isinstance(entry, dict) and fields <= entry.keys() <= fields | QUARTZ_APPLICATION_FILES | {"input_sha256"}
            and is_sha256(entry["sha256"]), "journal seal scenario requires an expectation path and SHA-256")
    paths = QUARTZ_APPLICATION_FILES.intersection(entry)
    require(not paths or trace["mode"] == "active_gameplay", "journal seal application evidence requires active-gameplay mode")
    pins = manifest_input_pins(entry, {"quartz_preset"}, QUARTZ_APPLICATION_ARRAYS)
    require(pins.keys() == paths - {"quartz_tables"}, "journal seal requires pins for all supplied Quartz application files")
    expectation, digest = read_document(manifest_input_path(root, entry["expectation"]))
    if digest != entry["sha256"]:
        return {"status": "failed", "reason": "expectation differs from its pin",
                "expected_sha256": entry["sha256"], "expectation_sha256": digest}
    evidence, hashes = read_manifest_quartz_application(root, entry)
    mismatches = input_pin_mismatches(pins, hashes)
    result = {"expectation_sha256": digest}
    if hashes:
        result["quartz_input_sha256"] = hashes
    if mismatches:
        return {**result, "status": "failed", "reason": "Quartz application files differ from their pins",
                "mismatches": mismatches}
    if window is None:
        scenario_steps(expectation)
        require(all(expectation[key] == trace[key] for key in ("game", "build_sha256", "scenario"))
                and expectation.get("scenario_scope", "combat") == "combat", "journal expectation scope differs from source")
        return {**result, "status": "unavailable", "reason": "encounter start has not been observed"}
    end_kind = "encounter_ended" if shared else "quartz_preset_applied"
    complete = any(row["kind"] == end_kind for row in window["events"])
    check = evaluate(expectation, window, partial_journal=not complete, shared_journal=shared, launch_receipt=receipt,
                     **evidence)
    if shared and not complete and check["status"] != "failed":
        check.update(status="unavailable", reason="encounter end has not been observed")
    return {**check, **result}


def seal_gameplay_journal(manifest_path, output):
    manifest, manifest_sha = read_document(manifest_path, max_bytes=65536)
    required = {"format", "version", "journal", "journal_sha256"}
    require(isinstance(manifest, dict) and required <= manifest.keys() <= required | {"encounters", "loadouts", "launch_receipt"}
            and ("encounters" in manifest) != ("loadouts" in manifest)
            and manifest["format"] == f"{FORMAT}.journal-seal" and type(manifest["version"]) is int
            and manifest["version"] == 1 and is_sha256(manifest["journal_sha256"]), "invalid gameplay journal seal manifest")
    entries = manifest.get("encounters", {})
    require("encounters" not in manifest or (isinstance(entries, dict) and 1 <= len(entries) <= 32 and all(map(identifier, entries))),
            "journal seal requires one to thirty-two independent encounter expectations")
    root = manifest_path.parent
    raw = read_trace_journal_bytes(manifest_input_path(root, manifest["journal"]))
    source_sha = hashlib.sha256(raw).hexdigest()
    result = {"format": f"{FORMAT}.journal-seal-report", "version": 1, "manifest_sha256": manifest_sha,
              "source_sha256": source_sha, "fresh_live_acceptance": False}
    if source_sha != manifest["journal_sha256"]:
        return {**result, "status": "failed", "reason": "journal source differs from its pin",
                "expected_source_sha256": manifest["journal_sha256"]}
    trace, _, capture = parse_trace_journal(raw)
    require(not capture["sealed"], "journal source is already sealed")
    loadouts_only = trace.get("scenario_scope") == "loadouts"
    require(loadouts_only == ("loadouts" in manifest), "journal seal manifest scope differs from journal")
    active = trace["mode"] == "active_gameplay"
    require("launch_receipt" not in manifest or active, "journal seal launch receipt requires active-gameplay mode")
    receipt = None
    if "launch_receipt" in manifest:
        entry = manifest["launch_receipt"]
        require(isinstance(entry, dict) and set(entry) == {"path", "sha256"} and is_sha256(entry["sha256"]),
                "journal seal launch receipt requires a path and SHA-256")
        receipt, digest = read_launch_receipt(manifest_input_path(root, entry["path"]))
        result["launch_receipt_sha256"] = digest
        if digest != entry["sha256"]:
            return {**result, "status": "failed", "reason": "launch receipt differs from its pin",
                    "expected_launch_receipt_sha256": entry["sha256"]}
    if active:
        launch = trace["events"][0] if trace["events"] else None
        binding, _ = check_launch_receipt(trace, launch, receipt)
        result["launch_binding"] = binding or {"status": "unavailable", "reason": "no committed launch observation"}
        result["journal_timing"] = check_gameplay_timing(trace, result["launch_binding"])
    windows = {} if loadouts_only else shared_journal_encounters(trace, capture)
    unexpected = sorted(windows.keys() - entries.keys())
    checks = {encounter: check_journal_seal_entry(root, entry, trace, windows.get(encounter), receipt, shared=True)
              for encounter, entry in entries.items()}
    events = trace["events"]
    waiting_for_start = sum(row["kind"] == "field_ready" for row in events) > len(windows)
    result.update(game=trace["game"], build_sha256=trace["build_sha256"], session=trace["session"], mode=trace["mode"],
                  source_journal=capture, encounters=checks, unexpected_encounters=unexpected,
                  waiting_for_combat_start=waiting_for_start)
    statuses = {check["status"] for check in checks.values()}
    if loadouts_only:
        result["loadouts"] = check_journal_seal_entry(root, manifest["loadouts"], trace, trace, receipt, shared=False)
        statuses.add(result["loadouts"]["status"])
    if active:
        statuses.update(result[key]["status"] for key in ("launch_binding", "journal_timing"))
    if unexpected or "failed" in statuses:
        return {**result, "status": "failed"}
    if capture["uncommitted_tail_bytes"] or waiting_for_start or "unavailable" in statuses:
        return {**result, "status": "unavailable"}

    trailer = encode({"kind": "journal_end", "records": capture["records"], "payload_sha256": capture["payload_sha256"]})
    sealed = raw + trailer
    require(len(sealed) <= MAX_BYTES, f"sealed journal exceeds {MAX_BYTES} bytes")
    with output_file(output) as stream:
        stream.write(sealed)
    return {**result, "status": "passed", "sealed_journal_sha256": hashlib.sha256(sealed).hexdigest()}


def read_launch_receipt(path):
    receipt, digest = read_document(path, max_bytes=65536)
    require(isinstance(receipt, dict), "saved launch receipt must be a JSON object")
    return receipt, digest


def read_quartz_captures(paths):
    return tuple(read_document(path, max_bytes=65536) for path in paths)


def read_quartz_route_evidence(paths):
    require(0 < len(paths) <= 224, "Expected a pinned Quartz party plan and its intermediate captures")
    plan, *phases = paths
    document, digest = read_document(plan, max_bytes=262144)
    return document, digest, read_quartz_captures(phases)


def read_quartz_party_presets(paths):
    require(0 < len(paths) <= 16, "Expected one to sixteen authored Quartz party preset files")
    presets = {}
    for path in paths:
        preset, digest = read_document(path, max_bytes=65536)
        require(isinstance(preset, dict) and preset.get("format") == QUARTZ_PRESET_FORMAT,
                "Expected an authored Sky Quartz preset file")
        validate_quartz_capture(preset, allow_preset=True)
        member = str(preset["char_id"])
        require(member not in presets, "Duplicate authored Quartz preset character")
        presets[member] = (preset, digest)
    return presets


def combat_replay_report(report, build, producer):
    require(report.get("scenario_scope") != "loadouts", "Combat observation replay requires a combat expectation")
    require(build is None or build == report["build_sha256"], "combat export build differs from expectation")
    for check in report["coverage"].values():
        check["reason"] = "combat export has no linked save or gameplay session"
    coverage = report["coverage"]
    coverage["action_registered"]["reason"] = "combat export has no action attribution"
    coverage["encounter_ended"]["reason"] = "combat export has no explicit encounter outcome"
    if "effect_applied" in coverage:
        coverage["effect_applied"]["reason"] = "combat export has no attributed applied effects"
    if "encounter_actions" in coverage:
        coverage["encounter_actions"]["reason"] = "combat export has no ordered registered actions and linked HP effects"
    if "action_damage_classes" in coverage:
        coverage["action_damage_classes"]["reason"] = "combat export has no attributed damage classes"
    if "action_resolved_damage" in coverage:
        coverage["action_resolved_damage"]["reason"] = "combat export has no attributed resolved damage"
    if "resource_changed" in coverage:
        coverage["resource_changed"]["reason"] = "combat export has no action-linked EP or CP changes"
    if "hp_loss_observed" in coverage:
        coverage["hp_loss_observed"]["reason"] = "combat export has no verified unattributed HP-loss events"
    if "hp_effect_observed" in coverage:
        coverage["hp_effect_observed"]["reason"] = "combat export has no verified HP effects without action attribution"
    if "hp_checkpoint" in coverage:
        coverage["hp_checkpoint"]["reason"] = "combat export has no linked combatant HP checkpoints"
    for kind, name in TRANSITION_EVENTS.items():
        if kind in coverage:
            coverage[kind]["reason"] = f"combat export has no explicit {name} observations"
    if "quartz_loadout" in coverage:
        coverage["quartz_loadout"]["reason"] = "combat export has no Quartz loadout data"
    if "quartz_preset_applied" in coverage:
        coverage["quartz_preset_applied"]["reason"] = "combat export has no verified Quartz application captures"
    return {**report, "mode": "replay", "producer": producer}


def compact_combat_summary(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_COMBAT_LOG_BYTES + 1)
    retention = {}
    log, windows = read_log(raw, stream_retention=retention)
    build = log.get("build_sha256")
    states = Counter((row["kind"], row["state"]) for row in log["records"])
    return {"sha256": hashlib.sha256(raw).hexdigest(), "version": log["version"], "build_sha256": build,
            "build_match": "matched" if build else "unavailable", "sources": log["sources"],
            "retained_records": len(log["records"]), "dropped_records": log["dropped_records"],
            "stream_retention": retention,
            "record_states": [{"kind": kind, "state": state, "count": count}
                              for (kind, state), count in sorted(states.items())],
            "activity_windows": windows}


def evaluate_combat_log(expect, path):
    """Review one documented compact export at its original observation scope."""
    report = evaluate(expect)
    compact = compact_combat_summary(path)
    return {**combat_replay_report(report, compact["build_sha256"], "combat-observation-log"), "combat_log": compact}


def sealed_combat_summary(path):
    boundaries = Counter()

    def observe(row):
        if row["kind"] == "activity" and "boundary" in row:
            boundaries[row["boundary"]] += 1

    journal = verify_journal_replay(path, observe=observe)
    build = journal["build_sha256"]
    journal["sealed_payload_sha256"] = journal.pop("sha256")
    journal.update(build_match="matched" if build else "unavailable", sampled_boundaries=dict(sorted(boundaries.items())))
    return journal


def evaluate_combat_journal(expect, path):
    """Verify the seal and summarize an existing long-form encounter observation file."""
    report = evaluate(expect)
    journal = sealed_combat_summary(path)
    return {**combat_replay_report(report, journal["build_sha256"], "combat-observation-journal-replay"), "combat_journal": journal}


def compare_quartz_capture(expect, capture, digest, *, key="quartz_loadout"):
    target = expect.get(key)
    require(target is not None, f"Quartz comparison requires a {key} expectation")
    check_loadout(target)
    validate_quartz_capture(capture)
    require(all(capture[key] == expect[key] for key in ("game", "build_sha256")),
            "Quartz export game/build differs from expectation")
    require(capture["char_id"] == target["char_id"], "Quartz export character differs from expectation")
    expected_slots = target["slots"]
    require(len(capture["slots"]) == len(expected_slots), "Quartz expectation has the wrong number of slots")
    slots = quartz_slot_mismatches(expected_slots, capture["slots"])
    stock = compare_quartz_stock(target, capture)
    status = stock.pop("status")
    return {"status": "failed" if slots else status, "sha256": digest, "char_id": capture["char_id"],
            "slot_count": len(expected_slots), "slot_mismatches": slots, **stock}


def quartz_slot_mismatches(expected_slots, observed_slots):
    mismatches = []
    for index, (expected, observed) in enumerate(zip(expected_slots, observed_slots, strict=True)):
        keys = ("item_id", "level")
        wanted, actual = ({key: slot[key] for key in keys} for slot in (expected, observed))
        if actual != wanted:
            mismatches.append({"index": index, "expected": wanted, "observed": actual})
    return mismatches


def compare_quartz_stock(target, capture):
    counts = observed_inventory(capture)
    stock = [{"item_id": int(item), "expected": count, "observed": counts.get(int(item))}
             for item, count in target["stock"].items()]
    missing = [row["item_id"] for row in stock if row["observed"] is None]
    changed = [row for row in stock if row["observed"] is not None and row["observed"] != row["expected"]]
    status = "failed" if changed else "unavailable" if missing else "passed"
    result = {"status": status, "stock": stock, "missing_stock": missing, "stock_mismatches": changed}
    if "acquisition_marks" in target:
        observed = {str(item): mark for item, mark in observed_acquisition_marks(capture).items()}
        marks = check_acquisition_marks(target["acquisition_marks"], observed)
        statuses = (status, marks["status"])
        result.update(acquisition_marks=marks, status="failed" if "failed" in statuses else
                      "unavailable" if "unavailable" in statuses else "passed")
    return result


def check_authored_quartz_preset(expect, expected, applied, after, authored):
    pinned = expected.get("preset_sha256")
    recorded = applied.get("preset_sha256") if applied is not None else None
    missing = [field for field, value in (("expectation", pinned), ("operation", recorded), ("preset_file", authored))
               if value is None and (field != "operation" or applied is not None)]
    mismatches = []
    if applied is not None and "preset_sha256" in applied and (not is_sha256(recorded) or (pinned is not None and recorded != pinned)):
        mismatches.append("operation_sha256")
    result = {"missing": missing, "mismatches": mismatches, "slot_mismatches": []}
    if authored is not None:
        preset, digest = authored
        require(isinstance(preset, dict) and preset.get("format") == QUARTZ_PRESET_FORMAT,
                "Expected an authored Sky Quartz preset file")
        validate_quartz_capture(preset, allow_preset=True)
        result.update(sha256=digest, base_sha256=preset["base_sha256"])
        if any(pin is not None and digest != pin for pin in (pinned, recorded)):
            mismatches.append("file_sha256")
        scope = {"game": expect["game"], "build_sha256": expect["build_sha256"], "char_id": expected["after"]["char_id"]}
        different_scope = [key for key, value in scope.items() if value != preset[key]]
        mismatches.extend(different_scope)
        if not different_scope:
            for plan, wanted in zip(preset["slots"], expected["after"]["slots"], strict=True):
                item = plan["item_id"]
                observed = after["slots"][plan["index"]]["item_id"] if after is not None else None
                if item != wanted["item_id"] or (observed is not None and item != observed):
                    result["slot_mismatches"].append({"index": plan["index"], "authored_item": item,
                                                      "expected_item": wanted["item_id"], "observed_item": observed})
    if after is None and applied is not None:
        missing.append("after_capture")
    result["status"] = ("failed" if mismatches or result["slot_mismatches"] else
                        "unavailable" if missing else "passed")
    return result


def quartz_stock_balance_row(item, equipped_delta, inventory_delta):
    net = inventory_delta + equipped_delta if inventory_delta is not None and equipped_delta is not None else None
    status = "unavailable" if net is None else "passed" if net == 0 else "failed"
    return {"item_id": item, "equipped_delta": equipped_delta, "inventory_delta": inventory_delta,
            "net_delta": net, "status": status}


def check_quartz_application_stock(before, after, tables, slot_pairs, *, scope):
    pairs = [(old["item_id"], new["item_id"]) for initial, final in slot_pairs
             for old, new in zip(initial, final, strict=True)]
    changed = sorted({item for old, new in pairs if old != new for item in (old, new)} - {0})
    result = {"scope": scope, "items": []}
    if not changed:
        return {**result, "status": "passed"}
    if tables is None:
        return {**result, "status": "unavailable", "reason": "requires the pinned English item table", "affected_items": changed}
    game = before["game"]
    catalog = quartz_catalog_module()
    elements = catalog.ordinary_quartz_elements(tables, game)
    result["item_table_sha256"] = catalog.ITEM_TABLE_PINS[game]
    initial_slots, final_slots = map(Counter, zip(*pairs))
    initial_stock, final_stock = map(observed_inventory, (before, after))
    for item in changed:
        equipped = final_slots[item] - initial_slots[item]
        available = (initial_stock.get(item), final_stock.get(item))
        if not ordinary_quartz_stack(item, elements, 0):
            row = quartz_stock_balance_row(item, equipped, None)
            row["reason"] = "item outside the ordinary Quartz profile"
        elif any(count is None for count in available):
            row = quartz_stock_balance_row(item, equipped, None)
            row["reason"] = "missing stock count before or after the application"
        elif not all(ordinary_quartz_stack(item, elements, count) for count in available):
            row = quartz_stock_balance_row(item, equipped, None)
            row.update(status="failed", reason="observed stock exceeds the ordinary Quartz count width")
        else:
            row = quartz_stock_balance_row(item, equipped, available[1] - available[0])
        result["items"].append(row)
    statuses = {row["status"] for row in result["items"]}
    result["status"] = "failed" if "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    return result


def quartz_party_capture_members(expect, capture):
    require(isinstance(capture, dict) and capture.get("format") == QUARTZ_PARTY_CAPTURE_FORMAT
            and type(capture.get("version")) is int and capture["version"] == 1 and capture.get("atomic") is False,
            "Expected a saved Sky Quartz party capture")
    require(all(capture.get(key) == expect[key] for key in ("game", "build_sha256")),
            "Quartz party capture game/build differs from expectation")
    members = capture.get("members")
    require(isinstance(members, dict) and len(members) <= 16 and all(map(quartz_member_key, members)),
            "Invalid Quartz party capture members")
    for member, slots in members.items():
        validate_quartz_capture({"format": QUARTZ_CAPTURE_FORMAT, "version": 1, "atomic": False,
                                "game": expect["game"], "build_sha256": expect["build_sha256"],
                                "char_id": int(member), "slots": slots})
    return members


def compare_quartz_party_capture(expect, point, capture, digest):
    members = quartz_party_capture_members(expect, capture)
    party = expect["quartz_application"]
    expected = party["members"]
    results = {}
    for member, slots in members.items():
        if member in expected:
            differences = quartz_slot_mismatches(expected[member][point], slots)
            results[member] = {"slot_mismatches": differences, "status": "failed" if differences else "passed"}
    missing = sorted(expected.keys() - members.keys(), key=int)
    extra = sorted(members.keys() - expected.keys(), key=int)
    stock = compare_quartz_stock(party[point], capture)
    status = ("failed" if extra or stock["status"] == "failed" or any(row["status"] == "failed" for row in results.values())
              else "unavailable" if missing or stock["status"] == "unavailable" else "passed")
    return {"status": status, "sha256": digest, "missing_members": missing, "unexpected_members": extra,
            "members": results, "shared_stock": stock}


def check_quartz_party_presets(expect, applied, after, authored):
    members = expect["quartz_application"]["members"]
    recorded = applied.get("member_preset_sha256", {}) if applied is not None else {}
    require(isinstance(recorded, dict) and len(recorded) <= 16 and all(map(quartz_member_key, recorded)),
            "Invalid recorded Quartz party preset digests")
    authored = authored or {}
    extra = sorted((recorded.keys() | authored.keys()) - members.keys(), key=int)
    checks = {}
    for member, selection in members.items():
        expected = {"preset_sha256": selection["preset_sha256"], "after": {"char_id": int(member), "slots": selection["after"]}}
        operation = None if applied is None else {"preset_sha256": recorded[member]} if member in recorded else {}
        captured = {"slots": after["members"][member]} if after is not None and member in after["members"] else None
        checks[member] = check_authored_quartz_preset(expect, expected, operation, captured, authored.get(member))
    statuses = {check["status"] for check in checks.values()}
    status = "failed" if extra or "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    return {"status": status, "members": checks, "unexpected_members": extra}


def quartz_party_table_pins(catalog, game):
    if game == "sky2":
        return catalog.PINS
    return {"t_item.tbl": catalog.ITEM_TABLE_PINS[game], "t_orbment.tbl": catalog.SKY1_ORBMENT_PIN}


def evaluate_quartz_party_preflight(expect, path, tables, authored):
    report = evaluate(expect)
    require("members" in expect.get("quartz_application", {}), "Quartz party preflight requires a party expectation")
    capture, digest = read_document(path, max_bytes=65536)
    baseline = compare_quartz_party_capture(expect, "before", capture, digest)
    if "save" not in capture and baseline["status"] != "failed":
        baseline.update(status="unavailable", reason="initial capture lacks a saved scenario ID")
    elif "save" in capture and capture["save"] != expect["save"]:
        baseline.update(status="failed", reason="initial capture is for another save")
    presets = check_quartz_party_presets(expect, None, None, authored)
    plan = {"fits": None, "steps": None, "reason": "requires the verified party capture, presets and copied tables"}
    table_pins = None
    if (tables is not None and presets["status"] == "passed" and baseline["status"] != "failed"
            and not baseline["missing_members"] and capture.get("save") == expect["save"]):
        catalog = quartz_catalog_module()
        game = expect["game"]
        try:
            inputs = catalog.preview_inputs(tables, game, with_stack_limits=True)
        except FileNotFoundError as error:
            plan.update(reason="missing copied compatibility table",
                        missing_table=Path(error.filename).name if error.filename else None)
        else:
            table_pins = quartz_party_table_pins(catalog, game)
            current = {int(member): slots for member, slots in sorted(capture["members"].items(), key=lambda pair: int(pair[0]))}
            desired = {int(member): preset["slots"] for member, (preset, _) in authored.items()}
            application = expect["quartz_application"]
            plan = plan_quartz_party(game, current, desired, observed_inventory(capture),
                                    buffer_slots=quartz_buffer_slots(application), **inputs)
            if "buffer_slots" in application:
                plan["buffer_slots"] = application["buffer_slots"]
    statuses = (baseline["status"], presets["status"])
    status = ("failed" if "failed" in statuses or plan["fits"] is False else
              "unavailable" if "unavailable" in statuses or plan["fits"] is None else "passed")
    for check in report["coverage"].values():
        check["reason"] = "party preflight uses saved configuration and copied tables"
    return {**report, "status": status, "mode": "replay", "producer": "quartz-catalog",
            "assessment_scope": "quartz_party_preflight",
            "quartz_party_preflight": {"baseline": baseline, "authored_presets": presets,
                                      "source_sha256": table_pins, "plan": plan}}


def party_route_capture_evidence(expect, captures):
    expected = expect["quartz_application"]["members"]
    session, process, previous_at = None, None, None
    checks = []
    for number, (capture, digest) in enumerate(captures):
        members = quartz_party_capture_members(expect, capture)
        observed_inventory(capture)
        missing = [field for field in ("save", "session", "process", "observed_at") if field not in capture]
        conflicts = []
        if "save" in capture and capture["save"] != expect["save"]:
            conflicts.append("save")
        if "session" in capture:
            identity = capture["session"]
            require(identifier(identity), "Invalid Quartz party route session")
            if session is not None and session != identity:
                conflicts.append("session")
            session = identity
        if "process" in capture:
            identity = saved_process(capture["process"])
            if process is not None and process != identity:
                conflicts.append("process")
            process = identity
        if "observed_at" in capture:
            observed_at = launch_timestamp(capture["observed_at"])
            predates_process = "process" in capture and to_filetime(observed_at) < process["creation_filetime"]
            if predates_process or (previous_at is not None and observed_at < previous_at):
                conflicts.append("observed_at")
            elif observed_at == previous_at:
                missing.append("observed_at_order")
            previous_at = observed_at
        absent_members = sorted(expected.keys() - members.keys(), key=int)
        extra = sorted(members.keys() - expected.keys(), key=int)
        status = "failed" if conflicts or extra else "unavailable" if missing or absent_members else "passed"
        checks.append({"phase": number, "sha256": digest, "status": status, "missing_fields": missing,
                       "conflicting_fields": conflicts, "missing_members": absent_members, "unexpected_members": extra})
    return checks


def planned_quartz_party_steps(expect, document, table_pins, elements):
    require(isinstance(document, dict) and document.get("format") == f"{FORMAT}.report"
            and type(document.get("version")) is int and document["version"] == 1
            and document.get("assessment_scope") == "quartz_party_preflight" and document.get("status") == "passed"
            and document.get("fresh_live_acceptance") is False
            and all(document.get(field) == expect[field] for field in ("game", "build_sha256", "scenario")),
            "Expected a passing preflight for this Sky title, build and scenario")
    result = document.get("quartz_party_preflight")
    require(isinstance(result, dict) and result.get("source_sha256") == table_pins,
            "Quartz party preflight compatibility table pins differ")
    baseline, presets, plan = (result.get(key) for key in ("baseline", "authored_presets", "plan"))
    require(isinstance(baseline, dict) and baseline.get("status") == "passed" and is_sha256(baseline.get("sha256"))
            and isinstance(presets, dict) and presets.get("status") == "passed" and isinstance(presets.get("members"), dict)
            and isinstance(plan, dict) and plan.get("fits") is True and isinstance(plan.get("steps"), list),
            "Quartz party preflight lacks a verified baseline, presets or route")
    members = expect["quartz_application"]["members"]
    require(presets["members"].keys() == members.keys() and all(isinstance(value, dict) and value.get("status") == "passed"
            and value.get("sha256") == members[member]["preset_sha256"] for member, value in presets["members"].items()),
            "Quartz party preflight used different authored presets")
    slots = QUARTZ_LAYOUTS[expect["game"]].slots
    buffers = quartz_buffer_slots(expect["quartz_application"])
    require(plan.get("buffer_slots", []) == expect["quartz_application"].get("buffer_slots", []),
            "Quartz party preflight used different declared buffer slots")
    affected = set()
    for loadout in members.values():
        for old, new in zip(loadout["before"], loadout["after"], strict=True):
            if old["item_id"] != new["item_id"]:
                affected.update((old["item_id"], new["item_id"]))
    steps = plan["steps"]
    require(len(steps) <= 2 * slots * len(members), "Quartz party route exceeds the supported step bound")
    for number, step in enumerate(steps, 1):
        require(isinstance(step, dict) and uint(step.get("char_id")) and str(step["char_id"]) in members
                and uint(step.get("index")) and step["index"] < slots and uint(step.get("outgoing"))
                and uint(step.get("incoming")) and step["outgoing"] != step["incoming"],
                f"Invalid planned Quartz party step {number}")
        member, index = str(step["char_id"]), step["index"]
        if (step["char_id"], index) in buffers:
            require(all(step[direction] == 0 or step[direction] in affected for direction in ("outgoing", "incoming")),
                    f"Planned Quartz party step {number} uses an unrelated item in a buffer slot")
        else:
            loadout = members[member]
            require(loadout["before"][index]["item_id"] != loadout["after"][index]["item_id"],
                    f"Planned Quartz party step {number} uses an undeclared buffer slot")
        for direction in ("outgoing", "incoming"):
            item = step[direction]
            if item:
                count = step.get(f"{direction}_inventory_after")
                require(type(count) is int and ordinary_quartz_stack(item, elements, count),
                        f"Invalid planned Quartz party stack after step {number}")
    return baseline["sha256"], steps


def evaluate_quartz_party_route(expect, plan_path, paths, tables, expected_sha256, *, rollback_paths=None):
    report = evaluate(expect)
    require("members" in expect.get("quartz_application", {}), "Quartz party route requires a party expectation")
    require(is_sha256(expected_sha256), "Expected an independently recorded Quartz party plan SHA-256")
    document, digest = read_document(plan_path, max_bytes=262144)
    require(digest == expected_sha256, "Quartz party plan digest differs from its pin")
    require(0 < len(paths) <= 225, "Supply the initial party capture and at most one capture per planned step")
    if rollback_paths is not None:
        require(len(rollback_paths) < len(paths), "Supply at most one rollback capture for each observed forward step")
    rollback = read_quartz_captures(rollback_paths) if rollback_paths is not None else None
    status, route = check_quartz_party_route(expect, document, digest, read_quartz_captures(paths), tables,
                                            rollback=rollback)
    for check in report["coverage"].values():
        check["reason"] = "party route uses a saved plan and independent phase captures"
    if rollback is not None:
        return {**report, "status": route["rollback"]["status"], "mode": "replay", "producer": "quartz-catalog",
                "assessment_scope": "quartz_party_rollback", "forward_route_status": status, "quartz_party_route": route}
    return {**report, "status": status, "mode": "replay", "producer": "quartz-catalog",
            "assessment_scope": "quartz_party_route", "quartz_party_route": route}


def check_quartz_party_rollback(expect, forward, observed_steps, returned, inputs, *, evidence_status):
    from quartz_route import preview_party_rollback, verify_party_step

    result = {"mode": "verify" if returned else "preview", "from_phase": len(forward) - 1,
              "from_capture_sha256": forward[-1][1]}
    if evidence_status == "failed":
        return {**result, "status": "failed", "reason": "forward route evidence conflicts"}
    if evidence_status == "unavailable":
        return {**result, "status": "unavailable", "reason": "observed forward steps need complete evidence"}
    game = expect["game"]
    members = expect["quartz_application"]["members"].keys()
    steps, checks = preview_party_rollback(game, observed_steps, forward, inputs, members)
    result["preflight_checks"] = checks
    statuses = {row["status"] for row in checks}
    if "failed" in statuses or "unavailable" in statuses:
        status = "failed" if "failed" in statuses else "unavailable"
        return {**result, "status": status, "reason": "reverse replacement checks did not pass"}
    result["plan_steps"] = steps
    if not returned:
        return {**result, "status": "passed"}

    evidence = party_route_capture_evidence(expect, (*forward, *returned))[len(forward):]
    starting_points = (forward[-1], *returned[:-1])
    observed = [dict(verify_party_step(game, step, first[0], second[0], inputs, members), step=index)
                for index, (step, first, second) in enumerate(zip(steps, starting_points, returned), 1)]
    missing_steps = list(range(len(returned) + 1, len(steps) + 1))
    restored = compare_quartz_party_capture(expect, "before", *returned[-1]) if not missing_steps else None
    statuses = {row["status"] for row in (*evidence, *observed)}
    if restored is not None:
        statuses.add(restored["status"])
    status = ("failed" if "failed" in statuses else
              "unavailable" if missing_steps or "unavailable" in statuses else "passed")
    return {**result, "status": status, "captures": evidence, "steps": observed,
            "missing_steps": missing_steps, "restored_configuration": restored}


def check_quartz_party_route(expect, document, digest, captures, tables, *, application_after=None, rollback=None):
    from quartz_route import verify_party_step

    require(expect["quartz_application"].get("route_plan_sha256", digest) == digest,
            "Quartz party plan digest differs from the saved application expectation")
    game = expect["game"]
    catalog = quartz_catalog_module()
    pins = quartz_party_table_pins(catalog, game)
    inputs = catalog.preview_inputs(tables, game, with_stack_limits=True)
    baseline_sha, steps = planned_quartz_party_steps(expect, document, pins, inputs["elements"])
    prefix_limit = len(steps) + 1 if application_after is None else max(1, len(steps))
    require(0 < len(captures) <= prefix_limit, "Supply the initial party capture and at most one capture per planned step")
    if application_after is not None and len(captures) == prefix_limit:
        captures = (*captures, application_after)
    evidence = party_route_capture_evidence(expect, captures)
    before, before_sha = captures[0]
    baseline = compare_quartz_party_capture(expect, "before", before, before_sha)
    baseline_match = before_sha == baseline_sha
    members = expect["quartz_application"]["members"].keys()
    pairs = zip(steps, captures, captures[1:])
    observed_steps = [dict(verify_party_step(game, step, first[0], second[0], inputs, members), step=number)
                      for number, (step, first, second) in enumerate(pairs, 1)]
    missing_steps = list(range(len(captures), len(steps) + 1))
    final = compare_quartz_party_capture(expect, "after", *captures[-1]) if not missing_steps else None
    statuses = {row["status"] for row in (*evidence, *observed_steps, baseline)}
    if final is not None:
        statuses.add(final["status"])
    idle_stock_changes = []
    if not steps and application_after is not None:
        old, new = (observed_inventory(capture) for capture in (before, application_after[0]))
        idle_stock_changes = sorted(item for item in old.keys() & new.keys() if old[item] != new[item])
    status = ("failed" if not baseline_match or "failed" in statuses or idle_stock_changes else
              "unavailable" if missing_steps or "unavailable" in statuses else "passed")
    route = {"plan_sha256": digest, "source_sha256": pins, "initial_capture_matches_plan": baseline_match,
             "captures": evidence, "steps": observed_steps, "missing_steps": missing_steps, "final_configuration": final}
    if idle_stock_changes:
        route["unexpected_inventory_changes"] = idle_stock_changes
    if rollback is not None:
        evidence_status = ("failed" if status == "failed" else
                           "unavailable" if "unavailable" in statuses else "passed")
        route["rollback"] = check_quartz_party_rollback(expect, captures, observed_steps, rollback, inputs,
                                                       evidence_status=evidence_status)
    return status, route


def check_application_route(expect, applied, captures, tables, evidence):
    pin = expect["quartz_application"].get("route_plan_sha256")
    recorded = applied.get("route_plan_sha256")
    phases = applied.get("route_capture_sha256")
    conflicts = []
    if "route_plan_sha256" in applied and (not is_sha256(recorded) or (pin is not None and recorded != pin)):
        conflicts.append("route_plan_sha256")
    if "route_capture_sha256" in applied and (not isinstance(phases, list) or len(phases) > 223
                                               or not all(map(is_sha256, phases))):
        conflicts.append("route_capture_sha256")
    missing = [field for field, value in (("expected_plan_sha256", pin), ("route_plan_sha256", recorded),
                                          ("route_capture_sha256", phases), ("route_evidence", evidence),
                                          ("copied_tables", tables)) if value is None]
    if evidence is not None:
        document, digest, intermediate = evidence
        if any(candidate is not None and digest != candidate for candidate in (pin, recorded)):
            conflicts.append("plan_file_sha256")
        if "route_capture_sha256" not in conflicts and phases is not None:
            conflicts.extend(f"route_capture_sha256[{index}]" for index, (expected, (_, observed)) in
                             enumerate(zip(phases, intermediate)) if expected != observed)
    result = {"conflicts": conflicts, "missing_evidence": missing}
    if conflicts:
        return {**result, "status": "failed"}
    if evidence is None or tables is None or pin is None:
        return {**result, "status": "unavailable"}
    try:
        status, route = check_quartz_party_route(expect, document, digest, (captures[0], *intermediate), tables,
                                                application_after=captures[1])
    except FileNotFoundError:
        return {**result, "status": "unavailable", "reason": "requires both copied compatibility tables"}
    except ValueError as error:
        return {**result, "status": "failed", "reason": str(error)}
    if phases is not None:
        expected_count = max(0, len(route["steps"]) + len(route["missing_steps"]) - 1)
        if len(phases) > expected_count:
            conflicts.append("extra_recorded_route_captures")
        elif len(phases) < expected_count:
            missing.append("recorded_intermediate_capture_digests")
    return {**result, **route, "status": ("failed" if conflicts or status == "failed" else
                                         "unavailable" if missing else status)}


def check_quartz_application(expect, trace, loaded, applied, launch, captures, authored=None, tables=None, *, route_evidence=None):
    if launch["status"] != "passed" or trace["mode"] != "active_gameplay" or captures is None:
        return {"status": "unavailable", "reason": "requires a saved launch binding and independent before and after captures"}
    before_sha, after_sha = (applied.get(f"{point}_sha256") for point in ("before", "after"))
    if not all(map(is_sha256, (before_sha, after_sha))) or before_sha == after_sha:
        return {"status": "failed", "reason": "preset operation requires two distinct capture digests"}
    expected = expect["quartz_application"]
    party = "members" in expected
    other_scope = "preset_sha256" if party else "member_preset_sha256"
    if other_scope in applied:
        return {"status": "failed", "reason": "Recorded preset digests differ from the expected application scope"}
    route_requested = (route_evidence is not None or "route_plan_sha256" in expected or
                       "route_plan_sha256" in applied or "route_capture_sha256" in applied)
    if route_requested and not party:
        return {"status": "failed", "reason": "Route evidence requires a party application"}
    binding = launch["process_binding"]
    process = saved_process(binding)
    observations = {}
    times = {"launch": launch_timestamp(binding["observed_at"])}
    for step, row in (("load", loaded), ("apply", applied)):
        if "observed_at" in row:
            times[step] = launch_timestamp(row["observed_at"])
    for point, pinned_digest, (capture, digest) in zip(("before", "after"), (before_sha, after_sha), captures, strict=True):
        comparison = (compare_quartz_party_capture(expect, point, capture, digest) if party else
                      compare_quartz_capture(dict(expect, quartz_loadout=expected[point]), capture, digest))
        scope = {"save": expect["save"], "session": trace["session"]}
        missing = [key for key in scope if key not in capture]
        mismatches = [key for key, value in scope.items() if key in capture and capture[key] != value]
        if "process" not in capture:
            missing.append("process")
        elif saved_process(capture["process"]) != process:
            mismatches.append("process")
        if "observed_at" in capture:
            times[point] = launch_timestamp(capture["observed_at"])
        else:
            missing.append("observed_at")
        if digest != pinned_digest:
            mismatches.append("sha256")
        comparison.update(missing_capture_fields=missing, capture_mismatches=mismatches)
        status = comparison["status"]
        comparison["status"] = ("failed" if mismatches or status == "failed" else
                                "unavailable" if missing else status)
        observations[point] = comparison
    timeline = ("launch", "load", "before", "apply", "after")
    missing_times = [step for step in timeline if step not in times]
    known = [step for step in timeline if step in times]
    out_of_order = any(times[left] > times[right] or (times[left] == times[right] and "apply" in (left, right))
                       for left, right in zip(known, known[1:]))
    statuses = {row["status"] for row in observations.values()}
    result = {"operation": applied["operation"], "preset": applied["preset"], "captures": observations,
              "missing_timestamps": missing_times, "timestamps_out_of_order": out_of_order}
    if party or authored is not None or tables is not None or "preset_sha256" in expected or "preset_sha256" in applied:
        before, after = (capture for capture, _ in captures)
        bound_captures = not (out_of_order or missing_times or any(
            row["missing_capture_fields"] or row["capture_mismatches"] for row in observations.values()))
        if party:
            presets = check_quartz_party_presets(expect, applied, after, authored)
            result["authored_presets"] = presets
            members = expected["members"]
            complete = all(capture["members"].keys() == members.keys() for capture in (before, after))
            slot_pairs = ((before["members"][member], after["members"][member]) for member in members) if complete else ()
            scope = "participating characters and shared inventory"
        else:
            presets = check_authored_quartz_preset(expect, expected, applied, after, authored)
            result["authored_preset"] = presets
            complete = True
            slot_pairs = [(before["slots"], after["slots"])]
            scope = "selected character and inventory"
        if bound_captures and complete:
            stock = check_quartz_application_stock(before, after, tables, slot_pairs, scope=scope)
        else:
            reason = "requires bound before and after captures" if complete else "requires captures for all party members"
            stock = {"status": "unavailable", "reason": reason}
        result["stock_conservation"] = stock
        statuses.update((presets["status"], stock["status"]))
    if route_requested:
        route = check_application_route(expect, applied, captures, tables, route_evidence)
        result["route"] = route
        statuses.add(route["status"])
    result["status"] = ("failed" if out_of_order or "failed" in statuses else
                        "unavailable" if missing_times or "unavailable" in statuses else "passed")
    return result


def evaluate_quartz_export(expect, path):
    """Compare one documented Sky snapshot with independent expected equipment and stock."""
    report = evaluate(expect)
    capture, digest = read_document(path, max_bytes=65536)
    comparison = compare_quartz_capture(expect, capture, digest)
    status = comparison.pop("status")
    for check in report["coverage"].values():
        check["reason"] = "Quartz export has no linked scenario session"
    return {**report, "status": status, "mode": "replay", "producer": "quartz-loadout",
            "assessment_scope": "quartz_export",
            "quartz_export": comparison}


def saved_slot_changes(rows, slots):
    fields = {"index", "before_item", "after_item", "before_level", "after_level"}
    require(isinstance(rows, list) and len(rows) <= slots and all(
        isinstance(row, dict) and set(row) == fields and all(map(uint, row.values())) and row["index"] < slots
        and (row["before_item"], row["before_level"]) != (row["after_item"], row["after_level"]) for row in rows
    ), "invalid saved Quartz slot changes")
    indices = [row["index"] for row in rows]
    require(indices == sorted(set(indices)), "saved Quartz slot changes must be unique and in slot order")


def compare_saved_quartz_characters(document, expected, slots):
    rows = document.get("characters")
    require(isinstance(rows, list) and len(rows) <= 200, "invalid saved Quartz character comparison")
    observed = {}
    totals = Counter()
    for row in rows:
        require(isinstance(row, dict) and uint(row.get("char_id")) and row["char_id"] < 65535
                and row["char_id"] not in observed, "invalid or duplicate saved Quartz character ID")
        before, after = row.get("before_records"), row.get("after_records")
        require(all(uint(value) and value <= 100 for value in (before, after)) and before + after > 0,
                "invalid saved Quartz character record counts")
        if before == after == 1:
            changes = row.get("changes")
            saved_slot_changes(changes, slots)
            state = "changed" if changes else "unchanged"
        else:
            require("changes" not in row, "unpaired saved character records cannot supply slot changes")
            state = "ambiguous" if max(before, after) > 1 else "added" if not before else "removed"
        require(row.get("state") == state, "saved Quartz character state differs from record counts or slot changes")
        observed[row["char_id"]] = row
        totals.update(before=before, after=after)
    for side in ("before", "after"):
        excluded = document[side].get("excluded_records")
        require(uint(excluded) and totals[side] + excluded == 100, "inconsistent saved Quartz character inventory")

    reports = []
    for character in sorted(set(observed) | set(expected)):
        actual = observed.get(character, {})
        state, changes = actual.get("state"), actual.get("changes")
        wanted = expected.get(character, [])
        status = "unavailable" if state in (None, "ambiguous") else "passed" if changes == wanted else "failed"
        reports.append({"char_id": character, "state": state, "status": status,
                        "expected_changes": wanted, "observed_changes": changes})
    return reports


def saved_stock_entry(value, item):
    return (isinstance(value, dict) and {"count"} <= set(value) <= {"count", "acquisition_mark"}
            and uint(value["count"]) and ("acquisition_mark" not in value or
                                          (has_acquisition_mark(item) and type(value["acquisition_mark"]) is bool)))


def compare_saved_quartz_stock(rows, expected):
    require(isinstance(rows, list) and len(rows) <= 64, "invalid saved Quartz inventory comparison")
    observed = {}
    for row in rows:
        require(isinstance(row, dict) and uint(row.get("item_id")) and row["item_id"] < 5000
                and row["item_id"] not in observed and type(row.get("changed")) is bool,
                "invalid or duplicate saved Quartz inventory ID")
        item = row["item_id"]
        require(all(saved_stock_entry(row.get(side), item) for side in ("before", "after")),
                "invalid saved Quartz inventory values")
        before, after = row["before"], row["after"]
        require(before.keys() != after.keys() or row["changed"] == (before != after),
                "saved Quartz inventory change flag differs from observed values")
        observed[item] = {side: row[side] for side in ("before", "after")}

    reports = []
    for item, wanted in sorted(expected.items()):
        actual = observed.get(item, {})
        missing, different = [], []
        for side in ("before", "after"):
            for key, value in wanted[side].items():
                datum = actual.get(side, {}).get(key)
                if datum is None:
                    missing.append(f"{side}.{key}")
                elif datum != value:
                    different.append(f"{side}.{key}")
        status = "failed" if different else "unavailable" if missing else "passed"
        reports.append({"item_id": item, "status": status, "expected": wanted, "observed": actual,
                        "missing": missing, "mismatches": different})
    return reports


def compare_saved_quartz_conservation(characters, stock_reports, items):
    paired = all(row["observed_changes"] is not None for row in characters)
    equipped = Counter()
    if paired:
        for row in characters:
            for slot in row["observed_changes"]:
                equipped[slot["before_item"]] -= 1
                equipped[slot["after_item"]] += 1
    observed_stock = {row["item_id"]: row["observed"] for row in stock_reports}
    reports = []
    for item in sorted(items):
        stock = observed_stock[item]
        inventory_delta = stock["after"]["count"] - stock["before"]["count"] if stock else None
        equipped_delta = equipped[item] if paired else None
        reports.append(quartz_stock_balance_row(item, equipped_delta, inventory_delta))
    return reports


def evaluate_saved_quartz_comparison(expect, path):
    """Accept the existing copied-save comparison export against independent expected changes."""
    report = evaluate(expect)
    document, digest = read_document(path, max_bytes=256 * 1024)
    layout = QUARTZ_LAYOUTS.get(expect["game"])
    require(layout is not None and isinstance(document, dict) and document.get("format") == "fdkss.saved-quartz-comparison"
            and type(document.get("version")) is int and document["version"] == 1 and document.get("game") == expect["game"]
            and document.get("build_sha256") == expect["build_sha256"] == layout.build, "invalid copied Sky Quartz comparison profile")
    wanted = expect.get("sky_saved_quartz_comparison")
    require(isinstance(wanted, dict), "saved Quartz comparison requires a sky_saved_quartz_comparison expectation")
    identities = {}
    for side in ("before", "after"):
        digest_expected = wanted.get(f"{side}_sha256")
        require(isinstance(digest_expected, str) and re.fullmatch(r"[0-9a-f]{64}", digest_expected),
                f"invalid expected {side} copied-save SHA-256")
        snapshot = document.get(side)
        source = snapshot.get("source") if isinstance(snapshot, dict) else None
        require(isinstance(source, dict) and source.get("kind") == "copied_save"
                and source.get("sha256") == digest_expected and display_name(snapshot.get("map_id")),
                f"saved Quartz comparison {side} copy identity differs from expectation")
        identities[side] = {"sha256": digest_expected, "map_id": snapshot["map_id"]}
    characters, stock = wanted.get("characters"), wanted.get("stock", {})
    require(isinstance(characters, dict) and 0 < len(characters) <= 100 and all(
        isinstance(key, str) and re.fullmatch(r"0|[1-9][0-9]{0,4}", key) and int(key) < 65535 for key in characters
    ), "invalid expected saved Quartz character IDs")
    for changes in characters.values():
        saved_slot_changes(changes, layout.slots)
    require(isinstance(stock, dict) and len(stock) <= 64 and all(
        isinstance(key, str) and re.fullmatch(r"0|[1-9][0-9]{0,3}", key) and int(key) < 5000 and isinstance(values, dict)
        and set(values) == {"before", "after"} and all(saved_stock_entry(value, int(key)) for value in values.values())
        for key, values in stock.items()
    ), "invalid expected saved Quartz inventory values")
    conserve = wanted.get("conserve_stock", ())
    if "conserve_stock" in wanted:
        require(isinstance(conserve, list) and 0 < len(conserve) <= 64
                and all(has_acquisition_mark(item) and str(item) in stock for item in conserve)
                and len(set(conserve)) == len(conserve), "conserve_stock requires distinct tracked ordinary inventory IDs")

    character_reports = compare_saved_quartz_characters(document, {int(key): value for key, value in characters.items()}, layout.slots)
    stock_reports = compare_saved_quartz_stock(document.get("inventory", []), {int(key): value for key, value in stock.items()})
    comparison = {"comparison_sha256": digest, **identities, "characters": character_reports, "stock": stock_reports}
    conservation = compare_saved_quartz_conservation(character_reports, stock_reports, conserve) if conserve else []
    if conservation:
        comparison["conservation"] = conservation
    statuses = {row["status"] for row in (*character_reports, *stock_reports, *conservation)}
    status = "failed" if "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    for coverage in report["coverage"].values():
        coverage["reason"] = "copied-save comparison has no linked gameplay scenario session"
    return {**report, "status": status, "mode": "replay", "producer": "quartz-loadout",
            "assessment_scope": "sky_saved_quartz_comparison", "sky_saved_quartz_comparison": comparison}


def quartz_round_trip(expect, captures, digests, restored_path, route):
    from quartz_route import route_process_match

    initial = compare_quartz_capture(expect, captures[0], digests[0], key="quartz_initial_loadout")
    restored, digest = read_document(restored_path, max_bytes=65536)
    baseline = compare_quartz_capture(expect, restored, digest, key="quartz_initial_loadout")
    affected = {row["item_id"] for step in route["steps"] for row in step["inventory"]}
    requested = {int(item) for key in ("quartz_initial_loadout", "quartz_loadout") for item in expect[key]["stock"]}
    stock_items = sorted(affected | {item for item in requested if has_acquisition_mark(item)})
    restoration = verify_restoration(captures[0], restored, stock_items)
    same_process = route_process_match((*captures, restored))
    statuses = (initial["status"], baseline["status"])
    if restoration["state"] == "mismatched" or "failed" in statuses:
        status = "failed"
    elif restoration["state"] == "incomplete" or same_process is None or "unavailable" in statuses:
        status = "unavailable"
    else:
        status = "passed"
    return {**restoration, "status": status, "round_trip_same_process": same_process,
            "initial_configuration": initial, "restored_configuration": baseline}


def quartz_catalog_module():
    try:
        import quartz_catalog
    except ModuleNotFoundError as error:
        if error.name not in ("quartz_catalog", "table_inspect"):
            raise
        raise ValueError("Quartz table support requires the OfflinePeerTools component") from error
    return quartz_catalog


def evaluate_quartz_route(expect, plan_path, capture_paths, tables, restored_path=None):
    """Replay the planned sequence and check the final capture against a separate expectation."""
    from quartz_route import verify_route

    catalog = quartz_catalog_module()
    report = evaluate(expect)
    require(2 <= len(capture_paths) <= 64, "Quartz route needs 2 to 64 ordered captures")
    if restored_path is not None:
        require(restored_path.resolve() not in {path.resolve() for path in capture_paths},
                "Restoration requires a separate capture file")
    plan, plan_sha = read_document(plan_path, max_bytes=65536)
    captures, digests = zip(*(read_document(path, max_bytes=65536) for path in capture_paths))
    final = compare_quartz_capture(expect, captures[-1], digests[-1])
    game = expect["game"]
    route = verify_route(plan, captures, catalog.ordinary_quartz_elements(tables, game))
    if route["state"] == "mismatched" or final["status"] == "failed":
        status = "failed"
    elif route["state"] == "incomplete" or final["status"] == "unavailable" or route["same_process"] is None:
        status = "unavailable"
    else:
        status = "passed"
    for check in report["coverage"].values():
        check["reason"] = "Quartz route captures have no linked gameplay scenario session"
    result = {**report, "status": status, "mode": "replay", "producer": "quartz-loadout",
              "assessment_scope": "quartz_route",
              "quartz_route": {**route, "preview_sha256": plan_sha, "capture_sha256": list(digests),
                               "item_table_sha256": catalog.ITEM_TABLE_PINS[game], "final_configuration": final}}
    if restored_path is not None:
        restoration = quartz_round_trip(expect, captures, digests, restored_path, route)
        statuses = (status, restoration["status"])
        result.update(assessment_scope="quartz_round_trip", quartz_restoration=restoration,
                      status="failed" if "failed" in statuses else
                      "unavailable" if "unavailable" in statuses else "passed")
    return result


def check_daybreak_lines(lines, problem):
    require(isinstance(lines, dict) and set(lines) == set(DAYBREAK_QUARTZ_LINES) and all(
        isinstance(ids, list) and len(ids) <= 64 and all(uint(item) for item in ids) for ids in lines.values()
    ), problem)


def check_daybreak_shard_skills(expected, summaries, catalog, tables, game, *, slot_checks=None):
    require(isinstance(expected, list) and 0 < len(expected) <= 384, "invalid Shard Skill expectations")
    keys = set()
    for check in expected:
        require(isinstance(check, dict) and check.get("line") in DAYBREAK_QUARTZ_LINES
                and uint(check.get("skill_id")) and check["skill_id"] <= 65535
                and type(check.get("base_requirements_met")) is bool, "invalid Shard Skill expectation")
        require("slot_requirements_met" not in check or type(check["slot_requirements_met"]) is bool,
                "invalid slot-adjusted Shard Skill expectation")
        key = check["line"], check["skill_id"]
        require(key not in keys, "duplicate Shard Skill expectation for a line")
        keys.add(key)
        requirements = check.get("requirements")
        require(isinstance(requirements, dict) and set(requirements) == set(catalog.ELEMENTS) and all(
            uint(amount) and amount <= 255 for amount in requirements.values()
        ), "invalid expected Shard Skill elemental requirements")

    source = catalog.horizon_shard_skills(tables) if game == "horizon" else catalog.daybreak_shard_skills(tables, game)
    if source is None:
        return {"status": "unavailable", "reason": "copied t_shard_skill.tbl was not supplied"}
    rows = []
    slots = (slot_checks or {}).get("lines", {})
    for check in expected:
        line, skill_id = check["line"], check["skill_id"]
        skill = source["skills"].get(skill_id)
        require(skill is not None, f"unknown {'Horizon' if game == 'horizon' else 'Daybreak'} Shard Skill ID {skill_id}")
        amounts = summaries[line]["base_elemental_amounts"]
        shortfall = {key: needed - amounts[key] for key, needed in skill["requirements"].items() if needed > amounts[key]}
        met = not shortfall
        requirements_match = skill["requirements"] == check["requirements"]
        row = {"line": line, "skill_id": skill_id, **skill, "expected_requirements": check["requirements"],
               "requirements_match": requirements_match, "shortfall": shortfall, "base_requirements_met": met,
               "expected_base_requirements_met": check["base_requirements_met"],
               "matches": requirements_match and met == check["base_requirements_met"]}
        if "slot_requirements_met" in check:
            adjusted = slots.get(line, {}).get("adjusted_elemental_amounts")
            differences = (None if adjusted is None else
                           {key: needed - adjusted[key] for key, needed in skill["requirements"].items() if needed > adjusted[key]})
            meets = None if differences is None else not differences
            row.update(slot_requirements_met=meets, slot_shortfall=differences,
                       expected_slot_requirements_met=check["slot_requirements_met"],
                       slot_requirements_match=None if meets is None else meets == check["slot_requirements_met"])
        rows.append(row)
    result = "passed"
    if any(not row["matches"] or row.get("slot_requirements_match") is False for row in rows):
        result = "failed"
    elif any(row.get("slot_requirements_match", True) is None for row in rows):
        result = "unavailable"
    return {"status": result,
            "source_sha256": source["sha256"], "schema": source["schema"], "checks": rows}


def check_catalog_line_restrictions(lines, quartz):
    violations, unavailable = [], []
    for line in DAYBREAK_QUARTZ_LINES:
        for index, item in enumerate(lines[line]):
            evidence = quartz[item]["line_restriction"]
            decision = {"line": line, "index": index, "item_id": item, "restriction": evidence}
            if evidence["status"] != "passed":
                unavailable.append(decision)
            elif line not in evidence["allowed_lines"]:
                violations.append(decision)
    return {"status": "failed" if violations else "unavailable" if unavailable else "passed",
            "violations": violations, "unavailable": unavailable}


def check_xipha_slot_eligibility(line, index, item, layout):
    result = {"line": line, "slot_index": index, "item_id": item["item_id"], "affinity": item.get("affinity")}
    if index >= len(layout):
        return {**result, "status": "failed", "reason": "slot is outside the supplied line layout"}
    slot = layout[index]
    affinity = slot["element"]
    result["slot"] = slot
    if slot["state"] == "locked":
        return {**result, "status": "failed", "reason": "slot is recorded as locked"}
    mismatch = affinity not in (None, "unknown") and result["affinity"] not in (None, affinity)
    if mismatch:
        return {**result, "status": "failed", "reason": "Quartz affinity differs from the exclusive slot element"}
    if slot["state"] == "unknown" or affinity == "unknown" or (affinity is not None and result["affinity"] is None):
        return {**result, "status": "unavailable", "reason": "slot state or affinity is unknown"}
    return {**result, "status": "passed"}


def check_xipha_slot_placement(line, index, item, layout, multiplier, *, horizon):
    result = check_xipha_slot_eligibility(line, index, item, layout)
    if result["status"] != "passed":
        return result
    if horizon and item["elemental_values_status"] != "corroborated":
        return {**result, "status": "unavailable", "reason": "Quartz elemental values are uncorroborated"}
    factor = 1 if result["slot"]["element"] is None else multiplier
    if factor is None:
        return {**result, "status": "unavailable", "reason": "copied t_quartz_line.tbl was not supplied"}
    return {**result, "multiplier": factor,
            "contribution": {key: value * factor for key, value in item["elemental_amount"].items()}}


def check_xipha_slot_indices(indices, lines):
    check_daybreak_lines(indices, "invalid Xipha Quartz slot indices")
    require(all(len(ids) == len(set(ids)) for ids in indices.values()), "duplicate Xipha Quartz slot index")
    if lines is not None:
        require(all(len(indices[line]) == len(lines[line]) for line in DAYBREAK_QUARTZ_LINES),
                "Xipha Quartz slot indices must pair one-to-one with line items")


def check_xipha_slot_layout(layout, elements):
    require(isinstance(layout, dict) and set(layout) == set(DAYBREAK_QUARTZ_LINES) and all(
        isinstance(slots, list) and len(slots) <= 64 and all(
            isinstance(slot, dict) and set(slot) == {"state", "element"} and slot["state"] in ("open", "locked", "unknown")
            and slot["element"] in (None, "unknown", *elements) for slot in slots) for slots in layout.values()),
        "invalid independent Xipha slot layout")


def xipha_slot_placements(preset, layout, quartz, multiplier, *, horizon):
    return {line: [check_xipha_slot_placement(line, index, quartz[item], layout[line], multiplier, horizon=horizon)
                   for index, item in zip(preset["slot_indices"][line], preset["lines"][line], strict=True)]
            for line in DAYBREAK_QUARTZ_LINES}


def xipha_slot_amounts(placements, elements):
    if any(row["status"] != "passed" for row in placements):
        return None
    return {key: sum(row["contribution"][key] for row in placements) for key in elements}


def check_xipha_slots(preset, check, quartz, catalog, tables, game):
    fields = ("slot_indices", "slot_layout", "slot_adjusted_elemental_amounts")
    if "slot_indices" not in preset and not any(key in check for key in fields):
        return None
    elements = catalog.ELEMENTS
    layout = check.get("slot_layout")
    expected_indices = check.get("slot_indices")
    expected_totals = check.get("slot_adjusted_elemental_amounts")
    actual_indices = preset.get("slot_indices")
    for indices, lines in ((actual_indices, preset["lines"]), (expected_indices, check.get("lines"))):
        if indices is not None:
            check_xipha_slot_indices(indices, lines)
    if layout is not None:
        check_xipha_slot_layout(layout, elements)
    if expected_totals is not None:
        require(isinstance(expected_totals, dict) and set(expected_totals) == set(DAYBREAK_QUARTZ_LINES) and all(
            isinstance(amounts, dict) and set(amounts) == set(elements) and all(map(uint, amounts.values()))
            for amounts in expected_totals.values()), "invalid expected slot-adjusted elemental amounts")
    missing = [label for label, value in (("preset slot_indices", actual_indices), ("expected slot_indices", expected_indices),
                                          ("slot_layout", layout), ("slot_adjusted_elemental_amounts", expected_totals),
                                          ("expected lines", check.get("lines"))) if value is None]
    index_conflicts = [line for line in DAYBREAK_QUARTZ_LINES if actual_indices is not None and expected_indices is not None
                       and actual_indices[line] != expected_indices[line]]
    report = {"scope": "supplied-layout", "missing": missing, "index_conflicts": index_conflicts}
    if layout is None or actual_indices is None:
        return {**report, "status": "failed" if index_conflicts else "unavailable"}

    source = catalog.xipha_slot_rate(tables, game)
    multiplier = None if source is None else source["multiplier"]
    results, statuses = {}, set()
    for line, placements in xipha_slot_placements(preset, layout, quartz, multiplier, horizon=game == "horizon").items():
        line_statuses = {row["status"] for row in placements}
        amounts = xipha_slot_amounts(placements, elements)
        indices_match = None if expected_indices is None else actual_indices[line] == expected_indices[line]
        totals_match = None if expected_totals is None or amounts is None else amounts == expected_totals[line]
        if indices_match is False or totals_match is False:
            line_statuses.add("failed")
        results[line] = {"slot_indices": actual_indices[line],
                         "expected_slot_indices": None if expected_indices is None else expected_indices[line],
                         "slot_indices_match": indices_match, "placements": placements, "adjusted_elemental_amounts": amounts,
                         "expected_adjusted_elemental_amounts": None if expected_totals is None else expected_totals[line],
                         "adjusted_elemental_amounts_match": totals_match}
        statuses.update(line_statuses)
    status = "failed" if "failed" in statuses else "unavailable" if "unavailable" in statuses or missing else "passed"
    return {**report, "status": status, "multiplier_evidence": source, "lines": results}


def xipha_equip_limits(value, quartz):
    if value is None:
        return None, {}
    require(isinstance(value, dict) and value.keys() == {"covered_items", "groups"}, "invalid Xipha equip limits")
    items, groups = value["covered_items"], value["groups"]
    require(isinstance(items, list) and len(items) <= 512 and all(uint(item) and item in quartz for item in items)
            and len(items) == len(set(items)), "invalid covered Quartz in Xipha equip limits")
    covered = set(items)
    require(isinstance(groups, dict) and len(groups) <= 256 and all(map(identifier, groups)), "invalid Xipha equip-limit groups")
    for group in groups.values():
        require(isinstance(group, dict) and group.keys() == {"items", "max_equipped"}
                and uint(group["max_equipped"]) and group["max_equipped"] <= 256,
                "invalid Xipha equip-limit group")
        members = group["items"]
        require(isinstance(members, list) and 1 <= len(members) <= 512 and all(uint(item) and item in covered for item in members)
                and len(members) == len(set(members)), "Xipha equip-limit group requires unique covered Quartz IDs")
    return covered, groups


def check_xipha_equip_limits(rules, counts):
    covered, groups = rules
    rows = {key: {"equipped": sum(counts[item] for item in value["items"]), "max_equipped": value["max_equipped"]}
            for key, value in sorted(groups.items())}
    exceeded = [key for key, row in rows.items() if row["equipped"] > row["max_equipped"]]
    missing = sorted(counts.keys() - (covered or set()))
    status = "failed" if exceeded else "unavailable" if covered is None or missing else "passed"
    return {"status": status, "groups": rows, "exceeded_groups": exceeded, "uncovered_item_ids": missing}


def prepare_xipha_equip_limits(presets, checks, quartz):
    limits, reports = {}, {}
    for member, preset in presets.items():
        if "equip_limits" not in checks[member]:
            continue
        covered, groups = xipha_equip_limits(checks[member]["equip_limits"], quartz)
        starting = Counter(item for ids in preset["lines"].values() for item in ids)
        reports[member] = check_xipha_equip_limits((covered, groups), starting)
        headroom = {(member, group): row["max_equipped"] - row["equipped"] for group, row in reports[member]["groups"].items()}
        memberships = {}
        for group, rule in groups.items():
            for item in rule["items"]:
                memberships.setdefault(item, []).append((member, group))
        limits[member] = (covered, memberships, headroom)
    return limits, reports


def catalog_preset_selection(preset, check, quartz, catalog, tables, game):
    title = "Horizon" if game == "horizon" else "Daybreak"
    require(isinstance(preset, dict) and isinstance(check, dict), f"invalid {title} preset selection or expectation")
    name, expected_name = preset.get("name"), check.get("name")
    require(all(map(display_name, (name, expected_name))), f"invalid {title} preset name")
    lines, expected = preset.get("lines"), check.get("base_elemental_amounts")
    check_daybreak_lines(lines, f"invalid {title} preset lines")
    expected_lines = None
    if "lines" in check or game == "horizon":
        expected_lines = check.get("lines")
        check_daybreak_lines(expected_lines, f"invalid expected {title} preset lines")
    required = Counter(item for ids in lines.values() for item in ids)
    require(all(item in quartz for item in required), f"{title} preset contains an unknown Quartz ID")
    if expected_lines is not None:
        require(all(item in quartz for ids in expected_lines.values() for item in ids),
                f"{title} preset expectation contains an unknown Quartz ID")
    restrictions = check_catalog_line_restrictions(lines, quartz)
    result = {"name": name, "name_matches": name == expected_name, "line_restrictions": restrictions}
    slot_checks = check_xipha_slots(preset, check, quartz, catalog, tables, game)
    statuses = {restrictions["status"]}
    if "equip_limits" in check:
        decision = check_xipha_equip_limits(xipha_equip_limits(check["equip_limits"], quartz), required)
        statuses.add(decision["status"])
        result["equip_limits"] = decision
    if slot_checks is not None:
        result["slot_checks"] = slot_checks
        statuses.add(slot_checks["status"])
    if game == "horizon":
        conflicts = horizon_uncorroborated_items(quartz, required)
        if conflicts:
            matches = lines == expected_lines
            status = "failed" if "failed" in statuses or name != expected_name or not matches else "unavailable"
            return {**result, "ordered_lines_match": matches, "elemental_amounts_unavailable": conflicts}, required, None, status

    elements = catalog.ELEMENTS
    require(isinstance(expected, dict) and set(expected) == set(DAYBREAK_QUARTZ_LINES) and all(
        isinstance(line, dict) and set(line) == set(elements) and all(map(uint, line.values()))
        for line in expected.values()
    ), f"invalid expected {title} base elemental amounts")

    summaries = {}
    for line in DAYBREAK_QUARTZ_LINES:
        items = [quartz[item] for item in lines[line]]
        amounts = daybreak_elemental_amounts(items, elements)
        summaries[line] = {"quartz": [{"id": item["item_id"], "name": item["name"],
                                       **({"elemental_corroboration": item["elemental_corroboration"]}
                                          if "elemental_corroboration" in item else {})} for item in items],
                           "base_elemental_amounts": amounts, "matches": amounts == expected[line]}
        if expected_lines is not None:
            summaries[line].update(expected_item_ids=expected_lines[line], item_ids_match=lines[line] == expected_lines[line])

    shard_skills = (check_daybreak_shard_skills(check["shard_skills"], summaries, catalog, tables, game, slot_checks=slot_checks)
                    if "shard_skills" in check else None)
    line_mismatch = any(not row["matches"] or row.get("item_ids_match") is False for row in summaries.values())
    if shard_skills:
        statuses.add(shard_skills["status"])
    if name != expected_name or line_mismatch:
        statuses.add("failed")
    status = "failed" if "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    return {**result, "lines": summaries}, required, shard_skills, status


def daybreak_elemental_amounts(items, elements):
    return {key: sum(item["elemental_amount"][key] for item in items) for key in elements}


def daybreak_stock_map(value, problem):
    require(isinstance(value, dict) and all(isinstance(key, str) and re.fullmatch(r"[1-9][0-9]{0,9}", key)
                                           and uint(count) for key, count in value.items()), problem)


def daybreak_stock(required, available):
    stock = []
    for item, count in sorted(required.items()):
        owned = available.get(str(item))
        stock.append({"item_id": item, "required": count, "available": owned,
                      "sufficient": None if owned is None else owned >= count})
    flags = {row["sufficient"] for row in stock}
    return stock, "failed" if False in flags else "unavailable" if None in flags else "passed"


def daybreak_quartz_profile(expect):
    game = expect["game"]
    builds, _ = pinned_game_builds()
    require(game in ("daybreak1", "daybreak2") and expect["build_sha256"] == builds.get(game),
            "Daybreak Quartz expectation requires the exact pinned executable build for its title")
    return game


def evaluate_daybreak_quartz_preset(expect, preset_path, tables):
    """Check one authored selection and supplied stock without a slot-layout claim."""
    return evaluate_catalog_quartz_preset(expect, preset_path, tables, horizon=False)


def evaluate_horizon_quartz_preset(expect, preset_path, tables, *, japanese_item_table=None):
    return evaluate_catalog_quartz_preset(expect, preset_path, tables, horizon=True, japanese_item_table=japanese_item_table)


def horizon_quartz_profile(expect):
    builds, _ = pinned_game_builds()
    require(expect["game"] == "horizon" and expect["build_sha256"] == builds["horizon"],
            "Horizon Quartz expectation requires the exact pinned Horizon build")
    return "horizon"


def horizon_uncorroborated_items(quartz, item_ids):
    fields = ("item_id", "elemental_values_status", "elemental_amount", "described_elemental_amount",
              "japanese_described_elemental_amount")
    return [{key: quartz[item][key] for key in fields if key in quartz[item]} for item in sorted(item_ids)
            if quartz[item]["elemental_values_status"] != "corroborated"]


def evaluate_catalog_quartz_preset(expect, preset_path, tables, *, horizon, japanese_item_table=None):
    report = evaluate(expect)
    if horizon:
        game = horizon_quartz_profile(expect)
        scope = "horizon_quartz_preset"
    else:
        game = daybreak_quartz_profile(expect)
        scope = "daybreak_quartz_preset"
    preset, digest = read_document(preset_path, max_bytes=65536)
    require(isinstance(preset, dict) and preset.get("game") == game
            and preset.get("format") == "fdkss." + scope.replace("_", "-")
            and type(preset.get("version")) is int and preset["version"] == 1, "invalid Quartz preset profile")
    check = expect.get(scope)
    require(isinstance(check, dict), f"Quartz preset requires a {scope} expectation")
    available = check.get("available_stock", {})
    daybreak_stock_map(available, "invalid Quartz stock counts")
    catalog = quartz_catalog_module()
    table = catalog.horizon_quartz_catalog(tables, japanese_item_table) if horizon else catalog.daybreak_catalog(tables, game)
    quartz = {row["item_id"]: row for row in table["quartz"]}
    for coverage in report["coverage"].values():
        coverage["reason"] = "Quartz preset planning supplies no gameplay observations" if horizon else \
            "Daybreak preset planning supplies no gameplay observations"
    result = {**report, "mode": "replay", "producer": "quartz-catalog", "assessment_scope": scope}
    preview = {"preset_sha256": digest, "source_sha256": table["source_sha256"], "slot_eligibility": "unavailable"}
    result[scope] = preview
    selected, required, shard_skills, selection = catalog_preset_selection(preset, check, quartz, catalog, tables, game)
    stock, stock_status = daybreak_stock(required, available)
    statuses = (selection, stock_status)
    status = "failed" if "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    preview.update(selected, stock=stock)
    if shard_skills is not None:
        preview["shard_skills"] = shard_skills
    return {**result, "status": status}


def quartz_suggestion_targets(request, game, family):
    header = {"format", "version", "game", "name", "lines"}
    options = {"skill_ids", "candidate_ids", "max_additions"}
    title = family.capitalize()
    problem = f"invalid {title} Quartz suggestion request"
    require(isinstance(request, dict) and header <= request.keys() and request["format"] == f"fdkss.{family}-quartz-suggestion"
            and type(request["version"]) is int and request["game"] == game and display_name(request["name"]), problem)
    check_daybreak_lines(request["lines"], f"invalid {title} Quartz starting lines")
    if "slot_indices" in request:
        check_xipha_slot_indices(request["slot_indices"], request["lines"])
        header.add("slot_indices")
    if request["version"] == 1:
        require(set(request) == header | options | {"line"} and request["line"] in DAYBREAK_QUARTZ_LINES, problem)
        targets = {request["line"]: {key: request[key] for key in options}}
    else:
        require(request["version"] == 2 and set(request) == header | {"targets"}, problem)
        targets = request["targets"]
        require(isinstance(targets, dict) and len(targets) >= 2 and set(targets) <= set(DAYBREAK_QUARTZ_LINES),
                "Quartz suggestion requires two to four known target lines")
    return quartz_line_targets(request["lines"], targets, family)


def quartz_line_targets(lines, targets, family):
    require(isinstance(targets, dict) and targets.keys() <= set(DAYBREAK_QUARTZ_LINES), "invalid target lines")
    title = family.capitalize()
    options = {"skill_ids", "candidate_ids", "max_additions"}
    for line, target in targets.items():
        require(isinstance(target, dict) and set(target) == options, f"invalid {title} Quartz target options")
        limit, skills, candidates = (target[key] for key in ("max_additions", "skill_ids", "candidate_ids"))
        require(type(limit) is int and 0 <= limit <= 64 - len(lines[line]), f"invalid {title} Quartz addition limit")
        require(isinstance(skills, list) and 0 < len(skills) <= 32 and all(uint(item) and item <= 65535 for item in skills)
                and len(set(skills)) == len(skills), "invalid suggested Shard Skill IDs")
        require(isinstance(candidates, list) and len(candidates) <= 128 and all(map(uint, candidates))
                and len(set(candidates)) == len(candidates), "invalid candidate Quartz IDs")
    return {line: targets[line] for line in DAYBREAK_QUARTZ_LINES if line in targets}


def candidate_xipha_equip_limits(limits, item):
    if limits is None:
        return False, []
    covered, memberships, headroom = limits
    return covered is None or item not in covered, [key[1] for key in memberships.get(item, ()) if headroom[key] <= 0]


def xipha_equip_search_options(limits, members):
    if not limits:
        return {}
    return {"equip_groups": [limits[member][1] if member in limits else {} for member in members],
            "equip_headroom": {group: remaining for _, _, headroom in limits.values() for group, remaining in headroom.items()}}


def catalog_quartz_requests(groups, quartz, skills, elements, available, reserved, *, horizon, equip_limits):
    requests, decisions, unknown, conflicts = [], [], set(), set()
    for member, line, starting_items, target in groups:
        starting = daybreak_elemental_amounts([quartz[item] for item in starting_items], elements)
        requirements = [skills[key]["requirements"] for key in target["skill_ids"]]
        shortfall = tuple(max(0, max(row[element] for row in requirements) - starting[element]) for element in elements)
        limit = target["max_additions"]
        candidates, excluded, unqualified, capped, uncovered = [], [], [], [], []
        if any(shortfall) and limit:
            for item in target["candidate_ids"]:
                rule = quartz[item]["line_restriction"]
                if rule["status"] == "passed" and line not in rule["allowed_lines"]:
                    excluded.append({"item_id": item, "restriction": rule})
                    continue
                count = available.get(str(item))
                if member in equip_limits and (count is None or count > reserved[item]):
                    unknown_limit, blocked = candidate_xipha_equip_limits(equip_limits[member], item)
                    if blocked:
                        capped.append({"item_id": item, "groups": blocked})
                        continue
                    known_amounts = not horizon or quartz[item]["elemental_values_status"] == "corroborated"
                    if unknown_limit and (not known_amounts or any(
                            wanted and quartz[item]["elemental_amount"][key] for key, wanted in zip(elements, shortfall))):
                        uncovered.append(item)
                        continue
                if count is None:
                    unknown.add(item)
                if rule["status"] != "passed":
                    if count is None or count > reserved[item]:
                        unqualified.append({"item_id": item, "restriction": rule})
                    continue
                if horizon and quartz[item]["elemental_values_status"] != "corroborated":
                    if count is None or count > reserved[item]:
                        conflicts.add(item)
                    continue
                candidates.append((item, tuple(quartz[item]["elemental_amount"][key] for key in elements)))
        requests.append((shortfall, candidates, limit))
        decision = {"starting_shortfall": dict(zip(elements, shortfall))}
        if excluded:
            decision["excluded_line_restrictions"] = excluded
        if unqualified:
            decision["candidate_line_restrictions_unavailable"] = unqualified
        if capped:
            decision["excluded_equip_limits"] = capped
        if uncovered:
            decision["candidate_equip_limits_unavailable"] = sorted(uncovered)
        decisions.append(decision)
    return requests, decisions, unknown, conflicts


def indexed_quartz_start(presets, checks, quartz, catalog, tables, game):
    layouts = {member: checks[member].get("slot_layout") for member in presets}
    for layout in layouts.values():
        if layout is not None:
            check_xipha_slot_layout(layout, catalog.ELEMENTS)
    rate = catalog.xipha_slot_rate(tables, game) if any(layout is not None for layout in layouts.values()) else None
    multiplier = None if rate is None else rate["multiplier"]
    reports, statuses = {}, set()
    for member, preset in presets.items():
        layout = layouts[member]
        if layout is None:
            reports[member] = {"status": "unavailable", "reason": "independent slot layout was not supplied"}
        else:
            placements = xipha_slot_placements(preset, layout, quartz, multiplier, horizon=game == "horizon")
            checks_status = {row["status"] for rows in placements.values() for row in rows}
            status = "failed" if "failed" in checks_status else "unavailable" if "unavailable" in checks_status else "passed"
            reports[member] = {"status": status, "placements": placements}
        statuses.add(reports[member]["status"])
    status = "failed" if "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    return status, reports, rate


def indexed_quartz_choices(line, target, need, free_slots, layout, quartz, elements, stock, multiplier, *, horizon, equip_limits):
    choices, excluded, unavailable, unknown_stock, capped = [], [], [], [], []
    for item_id in sorted(target["candidate_ids"]):
        item = quartz[item_id]
        rule = item["line_restriction"]
        if rule["status"] == "passed" and line not in rule["allowed_lines"]:
            excluded.append({"item_id": item_id, "restriction": rule})
            continue
        if stock[item_id] == 0:
            continue
        known_amounts = not horizon or item["elemental_values_status"] == "corroborated"
        if known_amounts and not any(wanted and item["elemental_amount"][key] for key, wanted in zip(elements, need)):
            continue
        placements = [check_xipha_slot_placement(line, index, item, layout, multiplier, horizon=horizon) for index in free_slots]
        possible = [dec for dec in placements if dec["status"] != "failed"]
        if not possible:
            continue
        unknown_limit, blocked = candidate_xipha_equip_limits(equip_limits, item_id)
        if blocked:
            capped.append({"item_id": item_id, "groups": blocked})
            continue
        reasons = {dec["reason"] for dec in possible if dec["status"] == "unavailable"}
        if unknown_limit:
            reasons.add("Quartz equip limits are unavailable")
        if rule["status"] != "passed":
            reasons.add("Quartz lack corroborated line restrictions")
        if reasons:
            unavailable.append({"item_id": item_id, "reasons": sorted(reasons)})
        if stock[item_id] is None:
            unknown_stock.append(item_id)
        elif rule["status"] == "passed" and not unknown_limit:
            choices.extend((dec["slot_index"], item_id, tuple(dec["contribution"][key] for key in elements))
                           for dec in possible if dec["status"] == "passed")
    return choices, {"excluded_line_restrictions": excluded, "unavailable_candidates": unavailable,
                     "unknown_stock_item_ids": unknown_stock, **({"excluded_equip_limits": capped} if capped else {})}


def plan_catalog_indexed_additions(targets, presets, checks, starting, quartz, skills, elements, available, reserved, rate, *, horizon, equip_limits):
    stock = {item: available[str(item)] - reserved[item] if str(item) in available else None
             for target in targets.values() for item in target["candidate_ids"]}
    multiplier = None if rate is None else rate["multiplier"]
    requests, decisions = [], {}
    impossible = False
    incomplete = False
    for (member, line), target in targets.items():
        amounts = xipha_slot_amounts(starting[member]["placements"][line], elements)
        requirements = [skills[skill]["requirements"] for skill in target["skill_ids"]]
        need = tuple(max(0, max(row[key] for row in requirements) - amounts[key]) for key in elements)
        limit = target["max_additions"]
        choices = []
        decision = {"starting_shortfall": dict(zip(elements, need))}
        if any(need) and limit:
            layout = checks[member]["slot_layout"][line]
            occupied = set(presets[member]["slot_indices"][line])
            free_slots = [index for index in range(len(layout)) if index not in occupied]
            choices, evidence = indexed_quartz_choices(line, target, need, free_slots, layout, quartz, elements, stock,
                                                       multiplier, horizon=horizon, equip_limits=equip_limits.get(member))
            decision.update(evidence)
        unknown = bool(decision.get("unavailable_candidates") or decision.get("unknown_stock_item_ids"))
        impossible |= any(need) and not choices and not unknown
        incomplete |= unknown
        requests.append((need, choices, limit))
        decisions[member, line] = decision
    no_allocation = "no indexed allocation covers the slot-adjusted requirements within the supplied slots, stock and addition limits"
    if impossible:
        return "failed", no_allocation, decisions, None
    if incomplete:
        return "unavailable", "candidate slot placements or stock are unavailable", decisions, None
    options = xipha_equip_search_options(equip_limits, (member for member, _ in targets))
    status, additions = plan_indexed_additions(requests, stock, **options)
    reason = "search budget exhausted" if status == "unavailable" else no_allocation if status == "failed" else None
    return status, reason, decisions, additions


def add_indexed_quartz(preset, line, additions, report):
    picks = [item for _, item in additions]
    slots = [index for index, _ in additions]
    preset["lines"][line] = [*preset["lines"][line], *picks]
    preset["slot_indices"][line] = [*preset["slot_indices"][line], *slots]
    report.update(added_item_ids=picks, added_slot_indices=slots)


def evaluate_daybreak_quartz_suggestion(expect, request_path, tables, output):
    return evaluate_catalog_quartz_suggestion(expect, request_path, tables, output, horizon=False)


def evaluate_horizon_quartz_suggestion(expect, request_path, tables, output, *, japanese_item_table=None):
    return evaluate_catalog_quartz_suggestion(expect, request_path, tables, output, horizon=True,
                                             japanese_item_table=japanese_item_table)


def evaluate_catalog_quartz_suggestion(expect, request_path, tables, output, *, horizon, japanese_item_table=None):
    report = evaluate(expect)
    family = "horizon" if horizon else "daybreak"
    game = horizon_quartz_profile(expect) if horizon else daybreak_quartz_profile(expect)
    request, digest = read_document(request_path, max_bytes=65536)
    targets = quartz_suggestion_targets(request, game, family)
    lines = request["lines"]
    multi_line = request["version"] == 2
    indexed = "slot_indices" in request
    threshold = "slot_requirements_met" if indexed else "base_requirements_met"

    check = expect.get(f"{family}_quartz_preset")
    require(isinstance(check, dict) and "lines" in check and isinstance(check.get("shard_skills"), list),
            "Quartz suggestion requires independent lines and Shard Skill expectations")
    expected_skills = {(row["line"], row["skill_id"]) for row in check["shard_skills"]
                       if isinstance(row, dict) and uint(row.get("skill_id")) and row.get("line") in DAYBREAK_QUARTZ_LINES
                       and row.get(threshold) is True}
    requested_skills = {(line, skill) for line, target in targets.items() for skill in target["skill_ids"]}
    require(requested_skills <= expected_skills, "Quartz suggestion requires expected success for every requested Shard Skill")
    available = check.get("available_stock", {})
    daybreak_stock_map(available, f"invalid {family.capitalize()} stock counts")

    for coverage in report["coverage"].values():
        coverage["reason"] = f"{family.capitalize()} Quartz suggestion supplies no gameplay observations"
    scope = f"{family}_quartz_suggestion"
    result = {**report, "mode": "replay", "producer": "quartz-catalog", "assessment_scope": scope}
    suggestion = {"request_sha256": digest, "slot_eligibility": "unavailable"}
    line_reports = {line: {"skill_ids": target["skill_ids"]} for line, target in targets.items()}
    if multi_line:
        suggestion["targets"] = line_reports
    else:
        line = request["line"]
        suggestion.update(line=line, **line_reports[line])
        line_reports[line] = suggestion
    result[scope] = suggestion

    def finish(status, reason=None):
        if reason is not None:
            suggestion["reason"] = reason
        return {**result, "status": status}

    catalog = quartz_catalog_module()
    table = catalog.horizon_quartz_catalog(tables, japanese_item_table) if horizon else catalog.daybreak_catalog(tables, game)
    quartz = {row["item_id"]: row for row in table["quartz"]}
    reserved = Counter(item for ids in lines.values() for item in ids)
    requested_items = {item for target in targets.values() for item in target["candidate_ids"]}
    require((reserved.keys() | requested_items) <= quartz.keys(), f"{family.capitalize()} suggestion contains an unknown Quartz ID")
    suggestion["source_sha256"] = table["source_sha256"]
    preset = {"format": f"fdkss.{family}-quartz-preset", "version": 1, "game": game, "name": request["name"],
              "lines": dict(lines)}
    equip_limits, equip_reports = prepare_xipha_equip_limits({None: preset}, {None: check}, quartz)
    if equip_reports:
        suggestion["starting_equip_limits"] = equip_reports[None]
        if equip_reports[None]["status"] == "failed":
            return finish("failed", "starting Quartz exceed a character equip limit")
    if indexed:
        preset["slot_indices"] = dict(request["slot_indices"])
        starting_status, starting, rate = indexed_quartz_start({None: preset}, {None: check}, quartz, catalog, tables, game)
        suggestion.update(starting_slots=starting[None], multiplier_evidence=rate)
        if starting_status == "failed":
            return finish("failed", "starting Quartz occupy invalid slots")
    restrictions = check_catalog_line_restrictions(lines, quartz)
    suggestion["starting_line_restrictions"] = restrictions
    stock, status = daybreak_stock(reserved, available)
    suggestion["reserved_stock"] = stock
    if restrictions["status"] == "failed":
        return finish("failed", "starting Quartz violate documented line restrictions")
    if status != "passed":
        return finish(status, "starting lines require more than known stock" if status == "failed" else "starting stock is missing")
    if restrictions["status"] == "unavailable":
        return finish("unavailable", "starting Quartz lack corroborated line restrictions")
    if indexed and starting_status == "unavailable":
        return finish("unavailable", "starting slot evidence is unavailable")
    if equip_reports and equip_reports[None]["status"] == "unavailable":
        return finish("unavailable", "starting Quartz lack character equip-limit evidence")
    if horizon and not indexed:
        unqualified = horizon_uncorroborated_items(quartz, reserved)
        if unqualified:
            suggestion["starting_elemental_values_unavailable"] = unqualified
            return finish("unavailable", "starting Quartz have uncorroborated elemental values")

    skills = catalog.horizon_shard_skills(tables) if horizon else catalog.daybreak_shard_skills(tables, game)
    if skills is None:
        return finish("unavailable", "copied t_shard_skill.tbl was not supplied")
    require(all(key in skills["skills"] for _, key in requested_skills), f"unknown {family.capitalize()} Shard Skill ID in suggestion")
    suggestion["shard_skill_sha256"] = skills["sha256"]
    elements = catalog.ELEMENTS
    if indexed:
        requests = {(None, line): target for line, target in targets.items()}
        status, reason, decisions, additions = plan_catalog_indexed_additions(
            requests, {None: preset}, {None: check}, starting, quartz, skills["skills"], elements, available, reserved, rate,
            horizon=horizon, equip_limits=equip_limits)
        for (_, line), decision in decisions.items():
            line_reports[line].update(decision)
        if status != "passed":
            return finish(status, reason)
        for line, added in zip(targets, additions, strict=True):
            add_indexed_quartz(preset, line, added, line_reports[line])
    else:
        groups = [(None, line, lines[line], target) for line, target in targets.items()]
        requests, decisions, unknown, conflicts = catalog_quartz_requests(groups, quartz, skills["skills"], elements, available,
                                                                          reserved, horizon=horizon, equip_limits=equip_limits)
        for line, decision in zip(targets, decisions, strict=True):
            line_reports[line].update(decision)
        if conflicts:
            suggestion["candidate_elemental_values_unavailable"] = horizon_uncorroborated_items(quartz, conflicts)
        if unknown:
            suggestion["unknown_stock_item_ids"] = sorted(unknown)
        if any("candidate_line_restrictions_unavailable" in decision for decision in decisions):
            return finish("unavailable", "candidate Quartz lack corroborated line restrictions")
        if any("candidate_equip_limits_unavailable" in decision for decision in decisions):
            return finish("unavailable", "candidate Quartz lack character equip-limit evidence")
        if conflicts:
            return finish("unavailable", "candidate Quartz have uncorroborated elemental values")
        if unknown:
            return finish("unavailable", "candidate stock is missing")
        remaining = {item: available[str(item)] - reserved[item] for _, candidates, _ in requests for item, _ in candidates}
        if multi_line or equip_limits:
            status, additions = plan_shared_additions(requests, remaining, **xipha_equip_search_options(equip_limits, [None] * len(requests)))
        else:
            shortfall, candidates, limit = requests[0]
            status, added = plan_additions(shortfall, [(item, remaining[item], amounts) for item, amounts in candidates], limit)
            additions = (added,)
        if status != "passed":
            return finish(status, "search budget exhausted" if status == "unavailable" else
                          "no selection covers the base requirements within the supplied stock and addition limit")
        for line, added in zip(targets, additions, strict=True):
            line_reports[line]["added_item_ids"] = list(added)
            preset["lines"][line] = [*lines[line], *added]
    selected, required, shard_skills, selection = catalog_preset_selection(preset, check, quartz, catalog, tables, game)
    final_stock, final_status = daybreak_stock(required, available)
    suggestion.update(line_checks=selected, shard_skills=shard_skills, stock=final_stock)
    if selection != "passed" or final_status != "passed":
        return finish("failed" if "failed" in (selection, final_status) else "unavailable",
                      "draft did not pass the independent preset checks")
    raw = encode(preset)
    with output_file(output) as stream:
        stream.write(raw)
    suggestion["preset_sha256"] = hashlib.sha256(raw).hexdigest()
    return finish("passed")


def evaluate_daybreak_quartz_party(expect, party_path, tables):
    """Check authored presets for simultaneous use against one shared stock observation."""
    return evaluate_catalog_quartz_party(expect, party_path, tables, horizon=False)


def evaluate_horizon_quartz_party(expect, party_path, tables, *, japanese_item_table=None):
    return evaluate_catalog_quartz_party(expect, party_path, tables, horizon=True, japanese_item_table=japanese_item_table)


def xipha_exchange_slots(value, quartz, *, partial=False):
    require(isinstance(value, dict) and set(value) <= set(DAYBREAK_QUARTZ_LINES)
            and (partial or set(value) == set(DAYBREAK_QUARTZ_LINES)), "invalid Xipha exchange lines")
    require(all(isinstance(items, list) and len(items) <= 64 and all(
        item is None or (partial and item == "unknown") or (uint(item) and item in quartz) for item in items)
        for items in value.values()), "invalid Xipha exchange slot contents")


def xipha_slot_issues(member, line, index, item, layout, quartz):
    if item is None:
        return []
    rule = quartz[item]["line_restriction"]
    eligibility = check_xipha_slot_eligibility(line, index, quartz[item], layout)
    issues = []
    if rule["status"] != "passed" or line not in rule["allowed_lines"]:
        status = "unavailable" if rule["status"] != "passed" else "failed"
        issues.append({"member": member, "line": line, "slot_index": index, "item_id": item,
                       "status": status, "line_restriction": rule})
    if eligibility["status"] != "passed":
        issues.append({"member": member, **eligibility})
    return issues


def check_xipha_exchange_snapshot(snapshot, phase, check, quartz, limits):
    fields = {"phase", "session", "capture_id", "observed_at", "members", "stock"}
    if "launch_receipt_sha256" in check:
        fields.update(("save", "scene", "process"))
    require(isinstance(snapshot, dict) and set(snapshot) <= fields, "invalid Xipha exchange snapshot")
    missing, conflicts, placements = [], [], []
    for key in ("phase", "session", "capture_id"):
        if key not in snapshot:
            missing.append({"field": key})
        else:
            require(identifier(snapshot[key]), f"invalid Xipha exchange {key}")
    for key, expected in (("phase", phase), ("session", check["session"])):
        if key in snapshot and snapshot[key] != expected:
            conflicts.append({"field": key, "expected": expected, "observed": snapshot[key]})
    observed_at = None
    if "observed_at" in snapshot:
        observed_at = observation_time(snapshot)
    else:
        missing.append({"field": "observed_at"})
    members, expected_members = snapshot.get("members", {}), check["members"]
    require(isinstance(members, dict) and len(members) <= 16 and all(map(identifier, members)),
            "invalid Xipha exchange snapshot members")
    for slots in members.values():
        xipha_exchange_slots(slots, quartz, partial=True)
    conflicts.extend({"field": "unexpected_member", "member": member} for member in sorted(members.keys() - expected_members.keys()))
    equipped = {}
    for member, expected in sorted(expected_members.items()):
        for line, wanted in expected[phase].items():
            observed = members.get(member, {}).get(line)
            location = {"member": member, "line": line}
            if observed is None:
                missing.append({"field": "slots", **location})
                continue
            if len(observed) != len(wanted):
                conflicts.append({"field": "slot_count", **location, "expected": len(wanted), "observed": len(observed)})
            for index, item in enumerate(observed):
                slot = {**location, "slot_index": index}
                if item == "unknown":
                    missing.append({"field": "slot_item", **slot})
                    continue
                equipped[member, line, index] = item
                if index < len(wanted) and item != wanted[index]:
                    conflicts.append({"field": "slot_item", **slot, "expected": wanted[index], "observed": item})
                placements.extend(xipha_slot_issues(member, line, index, item, expected["slot_layout"][line], quartz))
    stock = snapshot.get("stock", {})
    daybreak_stock_map(stock, "invalid Xipha exchange stock")
    require(all(int(item) in quartz for item in stock), "Xipha exchange stock contains an unknown Quartz ID")
    statuses = {row["status"] for row in placements}
    equip_reports = {member: check_xipha_equip_limits(rules, Counter(item for (owner, _, _), item in equipped.items()
                                                                    if owner == member and item is not None))
                     for member, rules in limits.items()}
    statuses.update(row["status"] for row in equip_reports.values())
    status = "failed" if conflicts or "failed" in statuses else "unavailable" if missing or "unavailable" in statuses else "passed"
    return ({"status": status, "conflicts": conflicts, "missing": missing, "placement_issues": placements,
             **({"equip_limits": equip_reports} if equip_reports else {}),
             **{key: snapshot[key] for key in ("session", "capture_id", "observed_at") if key in snapshot}},
            equipped, stock, observed_at)


def check_xipha_exchange_preset(path, check, game, quartz):
    if "preset_sha256" not in check:
        require(path is None and "preset_member" not in check, "Xipha exchange preset requires an independent preset_sha256")
        return None
    expected_sha = check["preset_sha256"]
    expected_members = check["members"]
    require(is_sha256(expected_sha), "invalid expected Xipha preset digest")
    require("preset_member" not in check or (identifier(check["preset_member"]) and check["preset_member"] in expected_members),
            "Xipha preset member must identify a declared exchange member")
    base = {"expected_sha256": expected_sha}
    if path is None:
        return {**base, "status": "unavailable", "reason": "no indexed preset was supplied"}
    document, digest = read_document(path, max_bytes=65536)
    base["sha256"] = digest
    if digest != expected_sha:
        return {**base, "status": "failed", "reason": "preset bytes differ from the independent digest"}

    family = "horizon" if game == "horizon" else "daybreak"
    header_fields = {"format", "version", "game"}
    preset_fields = {"name", "lines", "slot_indices"}
    require(isinstance(document, dict) and document.get("game") == game
            and type(document.get("version")) is int and document["version"] == 1, "invalid Xipha exchange preset profile")
    if document.get("format") == f"fdkss.{family}-quartz-party":
        require(document.keys() == header_fields | {"members"} and "preset_member" not in check,
                "Xipha party preset already declares its member identities")
        presets = document["members"]
        require(isinstance(presets, dict) and 2 <= len(presets) <= 16 and all(map(identifier, presets)),
                "invalid Xipha exchange party preset members")
    else:
        require(document.get("format") == f"fdkss.{family}-quartz-preset" and "preset_member" in check
                and document.keys() == header_fields | preset_fields, "invalid indexed Xipha preset or missing preset_member")
        presets = {check["preset_member"]: {key: document[key] for key in preset_fields}}
    for preset in presets.values():
        require(isinstance(preset, dict) and preset.keys() == preset_fields and display_name(preset["name"]),
                "invalid indexed Xipha exchange member preset")
        check_daybreak_lines(preset["lines"], "invalid Xipha exchange preset lines")
        require(all(item in quartz for line in preset["lines"].values() for item in line), "unknown Quartz in Xipha exchange preset")
        check_xipha_slot_indices(preset["slot_indices"], preset["lines"])

    conflicts = [{"member": member, "reason": "preset member is outside the exchange"}
                 for member in sorted(presets.keys() - expected_members.keys())]
    for member_id, member in sorted(expected_members.items()):
        preset = presets.get(member_id)
        for line in DAYBREAK_QUARTZ_LINES:
            if preset is None:
                planned = member["before"][line]
            else:
                planned = [None] * len(member["slot_layout"][line])
                for index, item in zip(preset["slot_indices"][line], preset["lines"][line], strict=True):
                    if index >= len(planned):
                        conflicts.append({"member": member_id, "line": line, "slot_index": index, "preset_item_id": item,
                                          "reason": "preset slot is outside the exchange layout"})
                    else:
                        planned[index] = item
            for index, (item, expected) in enumerate(zip(planned, member["after"][line], strict=True)):
                if item != expected:
                    conflicts.append({"member": member_id, "line": line, "slot_index": index, "preset_item_id": item,
                                      "expected_item_id": expected, "reason": "preset differs from the independent after slots" if preset
                                      else "independent after slots change a member outside the preset"})
    return {**base, "status": "failed" if conflicts else "passed", "members": sorted(presets), "conflicts": conflicts}


def xipha_stock_balance(check, snapshots, phases):
    first, second = phases
    before, before_slots, before_stock, _ = snapshots[first]
    after, after_slots, after_stock, _ = snapshots[second]
    members = check["members"]
    expected_stock = [check[f"{phase}_stock"] for phase in phases]
    affected = {item for member in members.values() for line in DAYBREAK_QUARTZ_LINES
                for old, new in zip(member[first][line], member[second][line], strict=True) if old != new
                for item in (old, new) if item is not None}
    affected.update(item for slot in before_slots.keys() & after_slots.keys() if before_slots[slot] != after_slots[slot]
                    for item in (before_slots[slot], after_slots[slot]) if item is not None)
    stock_items = affected | {int(item) for stock in (*expected_stock, before_stock, after_stock) for item in stock}
    slot_count = sum(len(line) for member in members.values() for line in member["before"].values())
    equipped_before, equipped_after = map(Counter, (before_slots.values(), after_slots.values()))
    complete_slots = len(before_slots) == len(after_slots) == slot_count and not any(
        row["field"] in ("slot_count", "unexpected_member") for phase in (before, after) for row in phase["conflicts"])
    balance = []
    for item in sorted(stock_items):
        seen = [stock.get(str(item)) for stock in (before_stock, after_stock)]
        wanted = [stock.get(str(item)) for stock in expected_stock]
        delta = seen[1] - seen[0] if None not in seen else None
        equipped_delta = equipped_after[item] - equipped_before[item] if complete_slots else None
        row = quartz_stock_balance_row(item, equipped_delta, delta)
        mismatches = [phase for phase, actual, expected in zip(phases, seen, wanted, strict=True)
                      if None not in (actual, expected) and actual != expected]
        if mismatches:
            row["status"] = "failed"
        elif row["status"] == "passed" and item in affected and None in wanted:
            row["status"] = "unavailable"
        balance.append({**row, "observed_stock": dict(zip(phases, seen, strict=True)),
                        "expected_stock": dict(zip(phases, wanted, strict=True)), "phase_mismatches": mismatches})
    return balance


def check_xipha_capture_order(snapshots):
    conflicts, captures = [], {}
    chronology = "passed"
    last_phase, last_time = None, None
    for phase, (report, _, _, observed_at) in snapshots.items():
        capture_id = report.get("capture_id")
        if capture_id is not None:
            existing = captures.setdefault(capture_id, phase)
            if existing != phase:
                conflicts.append(f"{existing} and {phase} use the same capture identity")
        if last_time is not None and observed_at is not None and observed_at < last_time:
            conflicts.append(f"{phase} capture predates {last_phase} capture")
            chronology = "failed"
        elif chronology != "failed" and (observed_at is None or observed_at == last_time):
            chronology = "unavailable"
        if observed_at is not None and (last_time is None or observed_at >= last_time):
            last_phase, last_time = phase, observed_at
    return chronology, conflicts


def check_xipha_saved_session(expect, check, exchange, phases, launch_evidence):
    if "launch_receipt_sha256" not in check:
        require(launch_evidence is None, "Xipha exchange launch receipt requires an independent launch_receipt_sha256")
        return None
    expected_digest = check["launch_receipt_sha256"]
    require(is_sha256(expected_digest), "invalid expected Xipha launch receipt SHA-256")
    binding, digest = None, None
    conflicts, missing = [], []
    identity = {key: expect[key] for key in ("game", "build_sha256", "scenario", "save", "scene")}
    identity["session"] = check["session"]
    if launch_evidence is None:
        missing.append({"field": "launch_receipt"})
    else:
        receipt, digest = launch_evidence
        if digest != expected_digest:
            conflicts.append({"field": "launch_receipt_sha256", "expected": expected_digest, "observed": digest})
        else:
            binding, _ = validated_launch_receipt(receipt)
            for key in ("game", "build_sha256", "scenario", "session"):
                if receipt[key] != identity[key]:
                    conflicts.append({"field": key, "expected": identity[key], "observed": receipt[key]})
    process = None if binding is None else {key: binding[key] for key in ("pid", "creation_filetime")}
    first_process = process
    observed_times = {}
    for phase in phases:
        snapshot = exchange.get(phase, {})
        for key in ("save", "scene", "process", "observed_at"):
            if snapshot.get(key) is None:
                missing.append({"phase": phase, "field": key})
        for key in ("save", "scene"):
            if snapshot.get(key) is not None:
                require(identifier(snapshot[key]), f"invalid Xipha snapshot {key}")
                if snapshot[key] != identity[key]:
                    conflicts.append({"phase": phase, "field": key, "expected": identity[key], "observed": snapshot[key]})
        observed = None
        if snapshot.get("process") is not None:
            observed = saved_process(snapshot["process"])
            if first_process is None:
                first_process = observed
            elif observed != first_process:
                conflicts.append({"phase": phase, "field": "process", "expected": first_process, "observed": observed})
        if snapshot.get("observed_at") is not None:
            at = observation_time(snapshot)
            observed_times[phase] = at.isoformat()
            if (binding is not None and at < binding["observed_at"]) or (observed is not None and to_filetime(at) < observed["creation_filetime"]):
                conflicts.append({"phase": phase, "field": "observed_at", "reason": "snapshot time predates the saved launch or process"})
    return {"status": "failed" if conflicts else "unavailable" if missing else "passed", **identity,
            "expected_launch_receipt_sha256": expected_digest, "launch_receipt_sha256": digest, "process": process,
            "snapshot_times": observed_times, "conflicts": conflicts, "missing": missing}


def project_xipha_route_stock(old, new, stock, caps):
    missing, conflicts = [], []
    for item, delta in ((old, 1), (new, -1)):
        if item is None:
            continue
        key = str(item)
        count = stock.get(key)
        if count is None:
            missing.append({"item_id": item, "field": "stock"})
            continue
        if delta < 0 and count == 0:
            conflicts.append({"item_id": item, "reason": "incoming Quartz is out of stock"})
            continue
        if delta > 0 and caps is not None:
            if key not in caps:
                missing.append({"item_id": item, "field": "stack_limit"})
            elif count >= caps[key]:
                conflicts.append({"item_id": item, "reason": "outgoing Quartz stack is full"})
        stock[key] = count + delta
    return missing, conflicts


def apply_expected_xipha_route_step(step, slots, stock, caps, quartz, members, limits):
    fields = {"id", "member", "line", "index", "from_item", "to_item"}
    require(isinstance(step, dict) and step.keys() == fields and identifier(step["id"])
            and identifier(step["member"]) and step["member"] in slots and step["line"] in DAYBREAK_QUARTZ_LINES
            and uint(step["index"]) and all(item is None or (uint(item) and item in quartz)
                                          for item in (step["from_item"], step["to_item"]))
            and step["from_item"] != step["to_item"], "invalid expected Xipha route step")
    line = slots[step["member"]][step["line"]]
    index, old, new = step["index"], step["from_item"], step["to_item"]
    if index >= len(line) or line[index] != old:
        return {"status": "failed", "reason": "from_item differs from the preceding projected slot"}
    missing, conflicts = project_xipha_route_stock(old, new, stock, caps)
    line[index] = new
    member, line_name = step["member"], step["line"]
    for issue in xipha_slot_issues(member, line_name, index, new, members[member]["slot_layout"][line_name], quartz):
        (conflicts if issue["status"] == "failed" else missing).append(issue)
    if step["member"] in limits:
        counts = Counter(item for items in slots[step["member"]].values() for item in items if item is not None)
        decision = check_xipha_equip_limits(limits[step["member"]], counts)
        if decision["status"] == "failed":
            conflicts.append({"reason": "projected slots exceed an equip limit", "groups": decision["exceeded_groups"]})
        elif decision["status"] == "unavailable":
            missing.append({"field": "equip_limits", "item_ids": decision["uncovered_item_ids"]})
    return {"status": "failed" if conflicts else "unavailable" if missing else "passed", "missing": missing, "conflicts": conflicts}


def xipha_route_caps(route, quartz):
    caps = route.get("stack_limits")
    if "stack_limits" in route:
        daybreak_stock_map(caps, "invalid expected Xipha route stack limits")
        require(all(int(item) in quartz for item in caps), "expected route stack limit contains an unknown Quartz ID")
    return caps


def check_xipha_exchange_route(expect, check, exchange, snapshots, quartz, limits, launch_evidence):
    if "route" not in check:
        require("route" not in exchange, "Xipha route snapshots require an independent route expectation")
        return None
    wanted, observed = check["route"], exchange.get("route", {})
    legs = {"forward": ("before", "interrupted"), "rollback": ("interrupted", "restored")} if "recovery" in check else {"forward": ("before", "after")}
    require(isinstance(wanted, dict) and legs.keys() <= wanted.keys() <= legs.keys() | {"stack_limits"}
            and isinstance(observed, dict) and observed.keys() <= legs.keys(), "invalid Xipha route")
    caps = xipha_route_caps(wanted, quartz)
    ordered, additional, reports = {}, {}, {}
    statuses, step_ids = set(), set()
    route_check = {**check, "members": {member: dict(values) for member, values in check["members"].items()}}
    for leg, (start_phase, end_phase) in legs.items():
        plans, captures = wanted[leg], observed.get(leg, [])
        require(isinstance(plans, list) and len(plans) <= XIPHA_ROUTE_STEP_LIMIT
                and isinstance(captures, list) and len(captures) < XIPHA_ROUTE_STEP_LIMIT,
                "invalid Xipha route step or snapshot list")
        count = max(0, len(plans) - 1)
        leg_conflicts = []
        if len(captures) > count:
            leg_conflicts.append("unexpected intermediate snapshots")
        if len(captures) < count or leg not in observed:
            statuses.add("unavailable")
        slots = {member: {line: list(items) for line, items in values[start_phase].items()}
                 for member, values in check["members"].items()}
        stock = dict(check[f"{start_phase}_stock"])
        ordered[start_phase] = snapshots[start_phase]
        statuses.update((snapshots[start_phase][0]["status"], snapshots[end_phase][0]["status"]))
        previous = start_phase
        steps = []
        for index, step in enumerate(plans, 1):
            projection = apply_expected_xipha_route_step(step, slots, stock, caps, quartz, check["members"], limits)
            require(step["id"] not in step_ids, "duplicate expected Xipha route step ID")
            step_ids.add(step["id"])
            statuses.add(projection["status"])
            phase = end_phase if index == len(plans) else f"{leg}-{index}"
            if phase != end_phase:
                wrapper = captures[index - 1] if index <= len(captures) else {}
                require(isinstance(wrapper, dict) and wrapper.keys() <= {"id", "snapshot"}, "invalid intermediate Xipha route snapshot")
                if "id" in wrapper:
                    require(identifier(wrapper["id"]), "invalid observed Xipha route step ID")
                    if wrapper["id"] != step["id"]:
                        leg_conflicts.append(f"step {index} has a different observation ID")
                else:
                    statuses.add("unavailable")
                additional[phase] = wrapper.get("snapshot", {})
                route_check[f"{phase}_stock"] = dict(stock)
                for member, values in route_check["members"].items():
                    values[phase] = {line: list(items) for line, items in slots[member].items()}
                ordered[phase] = check_xipha_exchange_snapshot(additional[phase], phase, route_check, quartz, limits)
            else:
                ordered[phase] = snapshots[phase]
            balance = xipha_stock_balance(route_check, ordered, (previous, phase))
            statuses.add(ordered[phase][0]["status"])
            statuses.update(row["status"] for row in balance)
            steps.append({"id": step["id"], "phase": phase, "projection": projection, "capture": ordered[phase][0], "stock": balance})
            previous = phase
        ordered[end_phase] = snapshots[end_phase]
        if not plans:
            statuses.update(row["status"] for row in xipha_stock_balance(route_check, ordered, (start_phase, end_phase)))
        if any(slots[member] != values[end_phase] for member, values in check["members"].items()):
            leg_conflicts.append("projected route does not reach the independent endpoint slots")
        endpoint_stock = check[f"{end_phase}_stock"]
        if any(stock[item] != endpoint_stock[item] for item in stock.keys() & endpoint_stock.keys()):
            leg_conflicts.append("projected route does not reach the independent endpoint stock")
        if leg_conflicts:
            statuses.add("failed")
        reports[leg] = {"expected_intermediate_snapshots": count, "observed_intermediate_snapshots": len(captures),
                        "steps": steps, "conflicts": leg_conflicts}
    chronology, binding_conflicts = check_xipha_capture_order(ordered)
    statuses.add(chronology)
    session = check_xipha_saved_session(expect, check, {**exchange, **additional}, tuple(ordered), launch_evidence)
    if session is not None:
        statuses.add(session["status"])
    status = "failed" if binding_conflicts or "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    return {"status": status, "chronology": chronology, "binding_conflicts": binding_conflicts, **reports,
            **({"session_binding": session} if session is not None else {})}


def check_xipha_operation_timeline(receipt, exchange, recovery):
    sequence = [("before", exchange["before"].get("observed_at")), ("started_at", receipt.get("started_at"))]
    route = exchange.get("route", {})
    sequence.extend((step["phase"], step["capture"].get("observed_at")) for step in route.get("forward", {}).get("steps", ())
                    if step["phase"].startswith("forward-"))
    if recovery:
        sequence.extend((("interrupted_at", receipt.get("interrupted_at")), ("interrupted", exchange["interrupted"].get("observed_at")),
                         ("rollback_started_at", receipt.get("rollback_started_at"))))
        sequence.extend((step["phase"], step["capture"].get("observed_at")) for step in route.get("rollback", {}).get("steps", ())
                        if step["phase"].startswith("rollback-"))
    final_phase = "restored" if recovery else "after"
    sequence.extend((("finished_at", receipt.get("finished_at")), (final_phase, exchange[final_phase].get("observed_at"))))
    atomic_pairs = {("started_at", "finished_at"), ("started_at", "interrupted_at"), ("rollback_started_at", "finished_at")}
    previous_at, previous = None, None
    missing, ties, conflicts = [], [], []
    for label, value in sequence:
        if value is None:
            missing.append(label)
            continue
        at = parse_observed_at(value)
        interval = {"earlier": previous, "later": label}
        if previous_at is not None and at < previous_at:
            conflicts.append({**interval, "reason": "operation or capture timestamp is out of order"})
        elif at == previous_at and (previous, label) not in atomic_pairs:
            ties.append(interval)
        previous_at, previous = at, label
    return {"status": "failed" if conflicts else "unavailable" if missing or ties else "passed",
            "missing": missing, "unresolved_ties": ties, "conflicts": conflicts}


def check_xipha_saved_operation(expect, check, path, exchange, snapshot_status):
    if "operation" not in check:
        require(path is None, "Xipha operation receipt requires an independent operation expectation")
        return None
    wanted = check["operation"]
    require(isinstance(wanted, dict) and wanted.keys() == {"id", "sha256"}
            and identifier(wanted["id"]) and is_sha256(wanted["sha256"]), "invalid Xipha operation expectation")
    base = {"id": wanted["id"], "expected_sha256": wanted["sha256"], "fresh_live_acceptance": False}
    if path is None:
        return {**base, "status": "unavailable", "reason": "no saved Xipha operation receipt was supplied"}
    receipt, digest = read_document(path, max_bytes=65536)
    base["sha256"] = digest
    if digest != wanted["sha256"]:
        return {**base, "status": "failed", "reason": "operation receipt bytes differ from the independent digest"}

    recovery = "recovery" in check
    phases = ("before", "interrupted", "restored") if recovery else ("before", "after")
    session, preset = exchange.get("session_binding", {}), exchange.get("preset", {})
    expected_fields = {**{key: expect[key] for key in ("game", "build_sha256", "scenario", "save", "scene")},
                       "session": check["session"], "process": session.get("process"), "operation": wanted["id"],
                       "outcome": "restored" if recovery else "applied", "exchange_sha256": exchange["exchange_sha256"],
                       "preset_sha256": check.get("preset_sha256"), "launch_receipt_sha256": check.get("launch_receipt_sha256")}
    metadata = {"format", "version", "capture_ids", "started_at", "finished_at", "interrupted_at", "rollback_started_at"}
    require(isinstance(receipt, dict) and receipt.keys() <= metadata | expected_fields.keys()
            and receipt.get("format") == "fdkss.xipha-quartz-operation" and type(receipt.get("version")) is int
            and receipt["version"] == 1, "invalid saved Xipha operation receipt")
    missing, conflicts = [], []
    for key, expected in expected_fields.items():
        if key not in receipt:
            missing.append(key)
            continue
        observed = receipt[key]
        if key == "process":
            observed = saved_process(observed)
        elif key == "outcome":
            require(observed in ("applied", "restored", "interrupted", "failed"), "invalid saved Xipha operation outcome")
        else:
            validator = is_sha256 if key.endswith("sha256") else identifier
            require(validator(observed), f"invalid saved Xipha operation {key}")
        if expected is not None and observed != expected:
            conflicts.append({"field": key, "expected": expected, "observed": observed})
    captures = receipt.get("capture_ids", {})
    require(isinstance(captures, dict) and captures.keys() <= set(phases) and all(map(identifier, captures.values())),
            "invalid saved Xipha operation capture identities")
    for phase in phases:
        expected = exchange[phase].get("capture_id")
        if phase not in captures:
            missing.append(f"capture_ids.{phase}")
        elif expected is not None and captures[phase] != expected:
            conflicts.append({"field": f"capture_ids.{phase}", "expected": expected, "observed": captures[phase]})
    if not recovery and {"interrupted_at", "rollback_started_at"} & receipt.keys():
        conflicts.append({"reason": "forward operation receipt records a recovery"})
    chronology = check_xipha_operation_timeline(receipt, exchange, recovery)
    evidence = {"session_binding": session.get("status", "unavailable"), "preset": preset.get("status", "unavailable"),
                "snapshots": snapshot_status, "operation_timing": chronology["status"]}
    status = ("failed" if conflicts or "failed" in evidence.values() else
              "unavailable" if missing or "unavailable" in evidence.values() else "passed")
    return {**base, "status": status, "outcome": receipt.get("outcome"), "capture_ids": captures,
            "chronology": chronology, "evidence": evidence, "missing": missing, "conflicts": conflicts}


def xipha_exchange_inputs(expect, tables, japanese_item_table):
    game = horizon_quartz_profile(expect) if expect["game"] == "horizon" else daybreak_quartz_profile(expect)
    require(japanese_item_table is None or game == "horizon", "Japanese item evidence requires a Horizon exchange")
    check = expect.get("xipha_quartz_exchange")
    required = {"session", "members", "before_stock", "after_stock"}
    require(isinstance(check, dict) and required <= check.keys() <= required | {"preset_sha256", "preset_member", "recovery", "launch_receipt_sha256", "operation", "route"}
            and identifier(check["session"]), "invalid independent Xipha exchange expectation")
    recovery = "recovery" in check
    phases = ("before", "interrupted", "restored") if recovery else ("before", "after")
    members = check["members"]
    require(isinstance(members, dict) and 1 <= len(members) <= 16 and all(map(identifier, members)),
            "invalid expected Xipha exchange members")
    recovery_slots = {}
    if recovery:
        requested = check["recovery"]
        require(isinstance(requested, dict) and requested.keys() == {"slots", "stock"}
                and isinstance(requested["slots"], dict) and requested["slots"].keys() == members.keys(),
                "Xipha recovery expectation requires interrupted slots for every declared member and interrupted stock")
        recovery_slots = requested["slots"]
        check = {**check, "interrupted_stock": requested["stock"], "restored_stock": check["before_stock"]}

    catalog = quartz_catalog_module()
    table = catalog.horizon_quartz_catalog(tables, japanese_item_table) if game == "horizon" else catalog.daybreak_catalog(tables, game)
    quartz = {row["item_id"]: row for row in table["quartz"]}
    limits = {}
    member_fields = {"slot_layout", "before", "after"}
    for member_id, member in members.items():
        require(isinstance(member, dict) and member_fields <= member.keys() <= member_fields | {"equip_limits"},
                "invalid expected Xipha exchange member")
        if "equip_limits" in member:
            limits[member_id] = xipha_equip_limits(member["equip_limits"], quartz)
        layout = member["slot_layout"]
        check_xipha_slot_layout(layout, catalog.ELEMENTS)
        slot_maps = [member["before"], member["after"]]
        if recovery:
            slot_maps.append(recovery_slots[member_id])
        for slots in slot_maps:
            xipha_exchange_slots(slots, quartz)
            require(all(len(slots[line]) == len(layout[line]) for line in DAYBREAK_QUARTZ_LINES),
                    "expected Xipha slot counts differ from the supplied layout")
    for phase in dict.fromkeys((*phases, "after")):
        stock = check[f"{phase}_stock"]
        daybreak_stock_map(stock, "invalid independently expected Xipha exchange stock")
        require(all(int(item) in quartz for item in stock), "expected stock contains an unknown Quartz ID")
    if recovery:
        check = {**check, "members": {member_id: {**member, "interrupted": recovery_slots[member_id], "restored": member["before"]}
                                     for member_id, member in members.items()}}
    return game, check, phases, table, quartz, limits


def read_xipha_exchange(path, expect, sections):
    exchange, digest = read_document(path)
    header = {"format", "version", "game", "build_sha256"}
    require(isinstance(exchange, dict) and set(exchange) <= header | set(sections)
            and exchange.get("format") == "fdkss.xipha-quartz-exchange" and type(exchange.get("version")) is int
            and exchange["version"] == 1 and all(exchange.get(key) == expect[key] for key in ("game", "build_sha256")),
            "invalid Xipha exchange profile or build")
    return exchange, digest


def plan_xipha_forward(check, observed_stock, caps, quartz, limits, evidence_statuses):
    """Plan changed slots only, using saved loose counts as one party inventory."""
    coordinates, initial, target = [], [], []
    before_counts, after_counts, fixed = Counter(), Counter(), {}
    placements, equip_reports = [], {}
    for member, row in sorted(check["members"].items()):
        counts = Counter()
        fixed[member] = Counter()
        for line in DAYBREAK_QUARTZ_LINES:
            for index, (old, new) in enumerate(zip(row["before"][line], row["after"][line], strict=True)):
                if old is not None:
                    before_counts[old] += 1
                if new is not None:
                    after_counts[new] += 1
                    counts[new] += 1
                placements.extend(xipha_slot_issues(member, line, index, new, row["slot_layout"][line], quartz))
                if old != new:
                    coordinates.append((member, line, index))
                    initial.append(old or 0)
                    target.append(new or 0)
                elif old is not None:
                    fixed[member][old] += 1
        if member in limits:
            equip_reports[member] = check_xipha_equip_limits(limits[member], counts)

    returned = {item for item in initial if item}
    items = returned | {item for item in target if item}
    items.update(int(item) for phase in ("before", "after") for item in check[f"{phase}_stock"])
    inventory = {}
    for item in sorted(items):
        key = str(item)
        observed = observed_stock.get(key)
        before, after = (check[f"{phase}_stock"].get(key) for phase in ("before", "after"))
        capacity = caps.get(key)
        projected = None if observed is None else observed + before_counts[item] - after_counts[item]
        conflicts = []
        if observed is not None and before is not None and observed != before:
            conflicts.append("before count differs from the independent baseline")
        if projected is not None and projected < 0:
            conflicts.append("party has insufficient copies")
        if projected is not None and after is not None and projected != after:
            conflicts.append("projected after count differs from the independent target")
        if capacity is not None and any(count is not None and count > capacity for count in (observed, projected)):
            conflicts.append("before or projected after count exceeds the stack limit")
        missing = [field for field, count in (("observed_before", observed), ("expected_before", before), ("expected_after", after))
                   if count is None]
        if item in returned and capacity is None:
            missing.append("stack_limit")
        status = "failed" if conflicts else "unavailable" if missing else "passed"
        inventory[key] = {"status": status, "before": observed, "projected_after": projected, "stack_limit": capacity,
                          "missing": missing, "conflicts": conflicts}

    result = {"stock": inventory, "placement_issues": placements, "equip_limits": equip_reports}
    statuses = evidence_statuses | {row["status"] for row in (*placements, *equip_reports.values(), *inventory.values())}
    if "failed" in statuses:
        return {**result, "status": "failed", "reason": "baseline, preset, or projected target conflicts with evidence"}
    if "unavailable" in statuses:
        return {**result, "status": "unavailable", "reason": "baseline, preset, or route evidence is incomplete"}
    if len(coordinates) > XIPHA_ROUTE_STEP_LIMIT:
        return {**result, "status": "unavailable", "reason": "changed slots exceed the route step bound"}

    def can_install(index, item, state):
        member = coordinates[index][0]
        if member not in limits:
            return True
        counts = fixed[member].copy()
        for position, (owner, _, _) in enumerate(coordinates):
            equipped = item if position == index else state[position]
            if owner == member and equipped:
                counts[equipped] += 1
        decision = check_xipha_equip_limits(limits[member], counts)["status"]
        return {"passed": True, "failed": False, "unavailable": None}[decision]

    def project(change, stock):
        missing, conflicts = project_xipha_route_stock(change["before_item"] or None, change["after_item"] or None, stock, caps)
        return (False if conflicts else None if missing else True), change

    starting_stock = {key: row["before"] for key, row in inventory.items()}
    plan = search_equipment_rearrangement(tuple(initial), tuple(target), starting_stock, can_install, project, max_states=8192)
    if plan["fits"] is False:
        return {**result, "status": "failed", "reason": "no route fits the supplied rules using the changed slots"}
    if plan["steps"] is None or len(plan["steps"]) > XIPHA_ROUTE_STEP_LIMIT:
        return {**result, "status": "unavailable", "reason": "route exceeds the search or step bounds"}
    steps = []
    for ordinal, step in enumerate(plan["steps"], 1):
        member, line, index = coordinates[step["index"]]
        steps.append({"id": f"step-{ordinal}", "member": member, "line": line, "index": index,
                      "from_item": step["before_item"] or None, "to_item": step["after_item"] or None})
    return {**result, "status": "passed", "route": {"forward": steps, "stack_limits": caps}}


def evaluate_xipha_quartz_preflight(expect, path, tables, *, japanese_item_table=None, preset_path=None, launch_evidence=None):
    report = evaluate(expect)
    game, check, _, table, quartz, limits = xipha_exchange_inputs(expect, tables, japanese_item_table)
    wanted = check.get("route", {})
    require(isinstance(wanted, dict) and wanted.keys() <= {"stack_limits"} and "preset_sha256" in check
            and "recovery" not in check and "operation" not in check, "Xipha preflight requires a pinned preset and an unplanned forward expectation")
    caps = xipha_route_caps(wanted, quartz) or {}
    exchange, digest = read_xipha_exchange(path, expect, ("before",))
    baseline, _, stock, _ = check_xipha_exchange_snapshot(exchange.get("before", {}), "before", check, quartz, limits)
    preset = check_xipha_exchange_preset(preset_path, check, game, quartz)
    session = check_xipha_saved_session(expect, check, exchange, ("before",), launch_evidence)
    statuses = {baseline["status"], preset["status"]}
    if session is not None:
        statuses.add(session["status"])
    plan = plan_xipha_forward(check, stock, caps, quartz, limits, statuses)
    scope = "xipha_quartz_preflight"
    for coverage in report["coverage"].values():
        coverage["reason"] = "Xipha preflight uses a saved baseline and independently authored preset rules"
    return {**report, "status": plan["status"], "mode": "replay", "producer": "quartz-catalog", "assessment_scope": scope,
            "combat": {"status": "unavailable", "reason": "standalone Loadouts planning"},
            scope: {"baseline": {**baseline, "sha256": digest}, "preset": preset, "source_sha256": table["source_sha256"],
                    **({"session_binding": session} if session is not None else {}), "plan": plan}}


def evaluate_xipha_quartz_exchange(expect, exchange_path, tables, *, japanese_item_table=None, preset_path=None,
                                  launch_evidence=None, operation_path=None):
    report = evaluate(expect)
    scope = "xipha_quartz_exchange"
    game, check, phases, table, quartz, limits = xipha_exchange_inputs(expect, tables, japanese_item_table)
    recovery = "recovery" in check
    exchange, digest = read_xipha_exchange(exchange_path, expect, (*phases, "route"))
    preset_check = check_xipha_exchange_preset(preset_path, check, game, quartz)

    snapshots = {phase: check_xipha_exchange_snapshot(exchange.get(phase, {}), phase, check, quartz, limits) for phase in phases}
    chronology, binding_conflicts = check_xipha_capture_order(snapshots)
    session_binding = check_xipha_saved_session(expect, check, exchange, phases, launch_evidence)
    route = check_xipha_exchange_route(expect, check, exchange, snapshots, quartz, limits, launch_evidence)
    checkpoints = {phase: snapshot[0] for phase, snapshot in snapshots.items()}
    statuses = {row["status"] for row in checkpoints.values()} | {chronology}
    stock_pairs = [("before", "interrupted"), ("interrupted", "restored"), ("before", "restored")] if recovery else [("before", "after")]
    balances = {f"{first}_to_{second}": xipha_stock_balance(check, snapshots, (first, second))
                for first, second in stock_pairs}
    statuses.update(row["status"] for balance in balances.values() for row in balance)
    if route is not None:
        statuses.add(route["status"])
    snapshot_status = "failed" if binding_conflicts or "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    if preset_check is not None:
        statuses.add(preset_check["status"])
    if session_binding is not None:
        statuses.add(session_binding["status"])
    status = "failed" if binding_conflicts or "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    for coverage in report["coverage"].values():
        coverage["reason"] = "saved Xipha exchange supplies slot and stock snapshots"
    exchange_report = {"exchange_sha256": digest, "source_sha256": table["source_sha256"], "expected_session": check["session"],
                       **checkpoints, "chronology": chronology, "binding_conflicts": binding_conflicts,
                       **({"stock_by_phase": balances, "forward_exchange": {"status": "unavailable", "reason": "recovery snapshots only"}}
                          if recovery else {"stock": balances["before_to_after"]}),
                       "application": {"status": "unavailable", "reason": "requires a supported preset operation receipt"},
                       **({"route": route} if route is not None else {}),
                       **({"session_binding": session_binding} if session_binding is not None else {}),
                       **({"preset": preset_check} if preset_check is not None else {})}
    operation = check_xipha_saved_operation(expect, check, operation_path, exchange_report, snapshot_status)
    if operation is not None:
        exchange_report["operation"] = operation
        if not recovery:
            exchange_report["application"] = {"status": operation["status"], "scope": "saved-operation-receipt", "operation": operation["id"]}
        statuses.add(operation["status"])
        status = "failed" if binding_conflicts or "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    return {**report, "status": status, "mode": "replay", "producer": "xipha-quartz-exchange", "assessment_scope": scope,
            "combat": {"status": "unavailable", "reason": "standalone Loadouts evidence"}, scope: exchange_report}


def evaluate_catalog_quartz_party(expect, party_path, tables, *, horizon, japanese_item_table=None):
    report = evaluate(expect)
    family = "horizon" if horizon else "daybreak"
    game = horizon_quartz_profile(expect) if horizon else daybreak_quartz_profile(expect)
    party, digest = read_document(party_path, max_bytes=65536)
    require(isinstance(party, dict) and party.get("game") == game
            and party.get("format") == f"fdkss.{family}-quartz-party"
            and type(party.get("version")) is int and party["version"] == 1, f"invalid {family.capitalize()} party profile")
    scope = f"{family}_quartz_party"
    members = party.get("members")
    expectations = catalog_party_expectations(members, expect.get(scope))
    catalog = quartz_catalog_module()
    table = catalog.horizon_quartz_catalog(tables, japanese_item_table) if horizon else catalog.daybreak_catalog(tables, game)
    preview, status = catalog_party_selection(members, expectations, table, catalog, tables, game)
    for coverage in report["coverage"].values():
        coverage["reason"] = f"{family.capitalize()} party planning supplies no gameplay observations"
    return {**report, "status": status, "mode": "replay", "producer": "quartz-catalog", "assessment_scope": scope,
            scope: {"party_sha256": digest, **preview}}


def catalog_party_expectations(members, check):
    require(isinstance(check, dict), "Quartz party requires an independent party expectation")
    expected = check.get("members")
    require(isinstance(members, dict) and 2 <= len(members) <= 16 and all(map(identifier, members))
            and isinstance(expected, dict) and set(members) == set(expected),
            "Quartz party requires two to sixteen independently identified matching members")
    available, stock_expected = check.get("available_stock", {}), check.get("required_stock")
    daybreak_stock_map(available, "invalid Quartz party available stock")
    daybreak_stock_map(stock_expected, "invalid expected Quartz party required stock")
    return expected, available, stock_expected


def catalog_party_selection(members, expectations, table, catalog, tables, game):
    expected, available, stock_expected = expectations
    quartz = {row["item_id"]: row for row in table["quartz"]}

    required = Counter()
    previews = {}
    statuses = set()
    for member, preset in members.items():
        require(isinstance(preset, dict) and {"name", "lines"} <= preset.keys() <= {"name", "lines", "slot_indices"},
                "invalid inline Quartz party preset")
        member_expected = expected[member]
        require(isinstance(member_expected, dict) and "lines" in member_expected and "available_stock" not in member_expected,
                "Quartz party member expectations require exact lines and one shared stock observation")
        preview, quantities, shard_skills, status = catalog_preset_selection(
            preset, member_expected, quartz, catalog, tables, game)
        required.update(quantities)
        previews[member] = {**preview, "status": status, "required_stock": {str(item): count for item, count in quantities.items()}}
        if shard_skills is not None:
            previews[member]["shard_skills"] = shard_skills
        statuses.add(status)
    stock, stock_status = daybreak_stock(required, available)
    required_matches = {str(item): count for item, count in required.items()} == stock_expected
    statuses.add(stock_status)
    status = "failed" if not required_matches or "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    return {"source_sha256": table["source_sha256"], "members": previews, "stock": stock,
            "expected_required_stock": stock_expected, "required_stock_matches": required_matches,
            "slot_eligibility": "unavailable"}, status


def evaluate_quartz_party_suggestion(expect, request_path, tables, output, *, japanese_item_table=None):
    report = evaluate(expect)
    horizon = expect["game"] == "horizon"
    require(horizon or japanese_item_table is None, "Japanese Horizon item table requires a Horizon party suggestion")
    family = "horizon" if horizon else "daybreak"
    game = horizon_quartz_profile(expect) if horizon else daybreak_quartz_profile(expect)
    request, digest = read_document(request_path, max_bytes=262144)
    require(isinstance(request, dict) and set(request) == {"format", "version", "game", "members"}
            and request["format"] == "fdkss.quartz-party-suggestion" and type(request["version"]) is int
            and request["version"] == 1 and request["game"] == game, "invalid Quartz party suggestion request")
    members = request["members"]
    expectations = catalog_party_expectations(members, expect.get(f"{family}_quartz_party"))
    expected, available, _ = expectations
    indexed = any(isinstance(options, dict) and "slot_indices" in options for options in members.values())
    member_fields = {"name", "lines", "targets", "slot_indices"} if indexed else {"name", "lines", "targets"}
    threshold = "slot_requirements_met" if indexed else "base_requirements_met"
    party, targets = {}, {}
    for member, options in sorted(members.items()):
        require(isinstance(options, dict) and set(options) == member_fields and display_name(options["name"]),
                "invalid Quartz party member suggestion")
        lines = options["lines"]
        check_daybreak_lines(lines, "invalid starting Quartz party lines")
        party[member] = {"name": options["name"], "lines": dict(lines)}
        if indexed:
            check_xipha_slot_indices(options["slot_indices"], lines)
            party[member]["slot_indices"] = dict(options["slot_indices"])
        member_check = expected[member]
        require(isinstance(member_check, dict) and isinstance(member_check.get("shard_skills", []), list),
                "invalid Quartz party member expectation")
        expected_skills = {(row["line"], row["skill_id"]) for row in member_check.get("shard_skills", [])
                           if isinstance(row, dict) and row.get("line") in DAYBREAK_QUARTZ_LINES
                           and uint(row.get("skill_id")) and row.get(threshold) is True}
        for line, target in quartz_line_targets(lines, options["targets"], family).items():
            require(all((line, skill) in expected_skills for skill in target["skill_ids"]),
                    "Quartz party suggestion requires expected success for each requested member and Shard Skill")
            targets[member, line] = target
    require(targets, "Quartz party suggestion requires at least one target line")

    for check in report["coverage"].values():
        check["reason"] = "Quartz party suggestions supply no gameplay observations"
    suggestion = {"request_sha256": digest, "slot_eligibility": "unavailable"}
    result = {**report, "mode": "replay", "producer": "quartz-catalog", "assessment_scope": "quartz_party_suggestion",
              "quartz_party_suggestion": suggestion}

    def finish(status, reason=None):
        if reason is not None:
            suggestion["reason"] = reason
        return {**result, "status": status}

    catalog = quartz_catalog_module()
    table = catalog.horizon_quartz_catalog(tables, japanese_item_table) if horizon else catalog.daybreak_catalog(tables, game)
    quartz = {row["item_id"]: row for row in table["quartz"]}
    reserved = Counter(item for preset in party.values() for items in preset["lines"].values() for item in items)
    candidate_ids = {item for target in targets.values() for item in target["candidate_ids"]}
    require((reserved.keys() | candidate_ids) <= quartz.keys(), "Quartz party suggestion contains an unknown Quartz ID")
    restrictions = {member: check_catalog_line_restrictions(preset["lines"], quartz) for member, preset in party.items()}
    restriction_statuses = {row["status"] for row in restrictions.values()}
    stock, status = daybreak_stock(reserved, available)
    suggestion.update(source_sha256=table["source_sha256"], reserved_stock=stock, starting_line_restrictions=restrictions)
    equip_limits, equip_reports = prepare_xipha_equip_limits(party, expected, quartz)
    if equip_reports:
        suggestion["starting_equip_limits"] = equip_reports
        if any(row["status"] == "failed" for row in equip_reports.values()):
            return finish("failed", "starting Quartz exceed a character equip limit")
    if indexed:
        starting_status, starting, rate = indexed_quartz_start(party, expected, quartz, catalog, tables, game)
        suggestion.update(starting_slots=starting, multiplier_evidence=rate)
        if starting_status == "failed":
            return finish("failed", "starting Quartz occupy invalid slots")
    if "failed" in restriction_statuses:
        return finish("failed", "starting Quartz violate documented line restrictions")
    if status != "passed":
        return finish(status, "starting lines require more than known stock" if status == "failed" else "starting stock is missing")
    if "unavailable" in restriction_statuses:
        return finish("unavailable", "starting Quartz lack corroborated line restrictions")
    if indexed and starting_status == "unavailable":
        return finish("unavailable", "starting slot evidence is unavailable")
    if any(row["status"] == "unavailable" for row in equip_reports.values()):
        return finish("unavailable", "starting Quartz lack character equip-limit evidence")
    if horizon and not indexed:
        unqualified = horizon_uncorroborated_items(quartz, reserved)
        if unqualified:
            suggestion["starting_elemental_values_unavailable"] = unqualified
            return finish("unavailable", "starting Quartz have uncorroborated elemental values")

    skills = catalog.horizon_shard_skills(tables) if horizon else catalog.daybreak_shard_skills(tables, game)
    if skills is None:
        return finish("unavailable", "copied t_shard_skill.tbl was not supplied")
    require(all(skill in skills["skills"] for target in targets.values() for skill in target["skill_ids"]),
            "unknown Shard Skill ID in Quartz party suggestion")
    suggestion["shard_skill_sha256"] = skills["sha256"]
    elements = catalog.ELEMENTS
    targets_report = {member: {} for member in party}
    suggestion["targets"] = targets_report
    if indexed:
        status, reason, decisions, additions = plan_catalog_indexed_additions(
            targets, party, expected, starting, quartz, skills["skills"], elements, available, reserved, rate,
            horizon=horizon, equip_limits=equip_limits)
        for (member, line), decision in decisions.items():
            targets_report[member][line] = decision
        if status != "passed":
            return finish(status, reason)
        for (member, line), items in zip(targets, additions, strict=True):
            add_indexed_quartz(party[member], line, items, targets_report[member][line])
    else:
        groups = [(member, line, party[member]["lines"][line], target) for (member, line), target in targets.items()]
        requests, decisions, unknown, conflicts = catalog_quartz_requests(groups, quartz, skills["skills"], elements, available,
                                                                          reserved, horizon=horizon, equip_limits=equip_limits)
        for (member, line), decision in zip(targets, decisions, strict=True):
            targets_report[member][line] = decision
        if unknown:
            suggestion["unknown_stock_item_ids"] = sorted(unknown)
        if conflicts:
            suggestion["candidate_elemental_values_unavailable"] = horizon_uncorroborated_items(quartz, conflicts)
        if any("candidate_line_restrictions_unavailable" in decision for decision in decisions):
            return finish("unavailable", "candidate Quartz lack corroborated line restrictions")
        if any("candidate_equip_limits_unavailable" in decision for decision in decisions):
            return finish("unavailable", "candidate Quartz lack character equip-limit evidence")
        if conflicts:
            return finish("unavailable", "candidate Quartz have uncorroborated elemental values")
        if unknown:
            return finish("unavailable", "candidate stock is missing")
        remaining = {item: available[str(item)] - reserved[item] for _, candidates, _ in requests for item, _ in candidates}
        options = xipha_equip_search_options(equip_limits, (member for member, _ in targets))
        status, additions = plan_shared_additions(requests, remaining, **options)
        if status != "passed":
            return finish(status, "search budget exhausted" if status == "unavailable" else
                          "no party allocation covers the base requirements within the supplied stock and addition limits")
        for (member, line), items in zip(targets, additions, strict=True):
            party[member]["lines"][line] = [*party[member]["lines"][line], *items]
            targets_report[member][line]["added_item_ids"] = list(items)
    preview, status = catalog_party_selection(party, expectations, table, catalog, tables, game)
    suggestion["party_checks"] = preview
    if status != "passed":
        return finish(status, "draft did not pass the independent party checks")
    raw = encode({"format": f"fdkss.{family}-quartz-party", "version": 1, "game": game, "members": party})
    require(len(raw) <= 65536, "generated Quartz party preset exceeds the verifier's size limit")
    with output_file(output) as stream:
        stream.write(raw)
    suggestion["party_sha256"] = hashlib.sha256(raw).hexdigest()
    return finish("passed")


def details_combatants(trace):
    roster = trace.get("combatants")
    require(isinstance(roster, list) and 0 < len(roster) <= 256, "Details export requires a combatant roster")
    actors = {}
    for actor in roster:
        require(isinstance(actor, dict) and identifier(actor.get("id"))
                and display_name(actor.get("name"))
                and actor.get("team") in ("Party", "Enemy", "Other"), "invalid Details combatant")
        require(actor["id"] != "unknown" and actor["id"] not in actors, "reserved or duplicate Details combatant ID")
        actors[actor["id"]] = {key: actor[key] for key in ("id", "name", "team")}
    return actors


def parse_observed_at(value):
    require(isinstance(value, str) and len(value) <= 40 and value[10:11] == "T", "requires an observed timestamp")
    try:
        timestamp = datetime.fromisoformat(value)
        offset = timestamp.utcoffset()
        require(offset is not None and abs(offset.total_seconds()) <= 14 * 3600
                and offset.total_seconds() % 60 == 0, "timestamp requires a valid UTC offset")
        return timestamp.astimezone(timezone.utc)
    except (ValueError, OverflowError) as error:
        raise ValueError("invalid observation timestamp") from error


def observation_time(row):
    return parse_observed_at(row.get("observed_at"))


def details_encounter(trace, report):
    """Project one independently accepted fixture or saved effect trace."""
    require(report.get("scenario_scope") != "loadouts", "Details export requires combat observations")
    coverage = report["coverage"]
    loss = coverage.get("hp_loss_observed", {})
    unlinked = coverage.get("hp_effect_observed", {})
    outcomes = coverage.get("action_outcome_observed", {})
    statuses = coverage.get("status_observed", {})
    triggers = coverage.get("action_triggers", {})
    lifecycle = coverage.get("combatant_changed", {})
    phases = coverage.get("combat_phase_changed", {})
    has_hp_effect = (coverage.get("effect_applied", {}).get("status") == "passed"
                     and any(row["kind"] == "effect_applied" for row in trace["events"]))
    has_effect = (has_hp_effect or coverage.get("resource_changed", {}).get("status") == "passed"
                  or (loss.get("status") == "passed" and bool(loss["observed"]))
                  or (unlinked.get("status") == "passed" and bool(unlinked["observed"])))
    has_outcome = outcomes.get("status") == "passed" and bool(outcomes["observed"])
    has_status = statuses.get("status") == "passed" and bool(statuses["observed"])
    has_trigger = triggers.get("status") == "passed" and bool(triggers["observed"])
    has_lifecycle = lifecycle.get("status") == "passed" and bool(lifecycle["observed"])
    has_phases = phases.get("status") == "passed" and bool(phases["observed"])
    launch = coverage["game_launched"].get("process_binding") if report["mode"] == "active_gameplay" else None
    require(report["status"] == "passed" and (launch or report["mode"] in ("fixture", "replay"))
            and (has_effect or has_outcome or has_status or has_trigger or has_lifecycle or has_phases),
            "Details export requires an accepted encounter with verified HP or resource effects, action outcomes, status transitions, action triggers, combatant changes or phases")
    actors = details_combatants(trace)
    require(len(report["game"]) <= 64, "Details game identifier is too long")
    identity = {"game": report["game"], "executableSha256": report["build_sha256"],
                "adapter": "fdkss.structured-gameplay", "session": report["session"]}
    if report["mode"] == "fixture":
        identity["pipeOrigin"] = "Fixture"
    scoped_id = [report[key] for key in ("game", "build_sha256", "session", "encounter")]
    encounter_id = "structured-" + hashlib.sha256(encode(scoped_id)).hexdigest()
    events, actions, totals = [], {}, Counter()
    previous = parse_observed_at(launch["observed_at"]) if launch else None
    for row in trace["events"]:
        kind = row["kind"]
        if kind not in ("combat_started", "combatant_changed", "combat_phase_changed", "encounter_ended", *COMBATANT_EVENTS) or kind == "hp_checkpoint":
            continue
        at = observation_time(row)
        require(previous is None or at >= previous, "Details observation timestamp regressed")
        previous = at
        if kind == "combat_started":
            start = at.isoformat()
        if (kind == "combat_started" and has_phases) or kind == "combat_phase_changed":
            phase = row["phase"]
            require(row["seq"] <= 2**63 - 1, "event sequence exceeds the Details integer range")
            events.append({"sequence": row["seq"], "observedAt": at.isoformat(), "targetId": "", "kind": "ActionObserved",
                           "eventStage": "combat-phase-" + phase["mode"], "rawEffectId": phase["id"]})
        if kind in ("combat_started", "combat_phase_changed"):
            continue
        if kind == "encounter_ended":
            outcome = {"win": "Victory", "loss": "Defeat", "escape": "Escape"}[row["outcome"]]
            continue
        actor = row.get("actor")
        require((actor is None or actor in actors) and row["target"] in actors,
                "Details event references an unknown combatant")
        require(row["seq"] <= 2**63 - 1, "event sequence exceeds the Details integer range")
        if kind == "action_registered":
            actions[row["action"]] = row
        action_id = row.get("action")
        action = actions[action_id] if action_id is not None else {}
        event = {"sequence": row["seq"], "observedAt": at.isoformat(), "actionId": action_id,
                 "sourceId": actor, "targetId": row["target"], "moveId": action.get("ability"),
                 "kind": "ActionObserved", "eventStage": kind}
        if action.get("ability_name") is not None:
            event.update(moveName=action["ability_name"], moveNameProvenance="structured-action-registration")
        if kind == "action_registered" and "trigger" in row:
            trigger = row["trigger"]
            event.update(eventStage="action-trigger-" + trigger["relation"].replace("_", "-"), rawEffectId=trigger["action"])
        if kind == "action_outcome_observed":
            event.update(eventStage="action-outcome-" + row["result"].replace("_", "-"), rawEffectId=row["attempt"])
        if kind == "status_observed":
            event.update(kind="Status", eventStage="status-" + row["transition"],
                         rawEffectCode=row["status_code"], rawEffectId=row["status_instance"])
        if kind == "combatant_changed":
            event["eventStage"] = "combatant-" + row["transition"]
        if kind in ("effect_applied", "hp_effect_observed"):
            before, after = row["hp_before"], row["hp_after"]
            amount = abs(after - before)
            effect_kind = row["effect_kind"]
            totals[effect_kind] += amount
            require(max(before, after, totals[effect_kind]) <= 0x7fffffff, "HP values exceed the Details integer range")
            event.update(kind=effect_kind.capitalize(), effectiveAmount=amount, hpBefore=before, hpAfter=after,
                         rawEffectId=row["effect"], resource="HP")
            if row.get("resolved_amount") is not None:
                event["resolvedAmount"] = row["resolved_amount"]
            if row.get("is_critical") is not None:
                event["isCritical"] = row["is_critical"]
            if row.get("damage_class") in ("physical", "arts", "other"):
                event.update(damageClass=row["damage_class"].capitalize(),
                             damageClassProvenance=row["damage_class_provenance"])
        if kind == "resource_changed":
            event.update(kind="ResourceChange", resource=row["resource"], resourceBefore=row["before"],
                         resourceObservedAfter=row["after"], rawEffectId=row["change"])
        if kind == "damage_absorbed":
            event.update(kind="ResourceChange", eventStage="damage-absorbed-" + row["resolution"], resource="Barrier",
                         resourceBefore=row["before"], resourceObservedAfter=row["after"], rawEffectId=row["barrier"])
        if kind == "hp_loss_observed":
            before, after = row["hp_before"], row["hp_after"]
            require(before <= 0x7fffffff, "HP values exceed the Details integer range")
            event.update(kind="HpLoss", effectiveAmount=before - after, hpBefore=before, hpAfter=after,
                         rawEffectId=row["loss"], resource="HP")
        if kind in TRANSITION_EVENTS:
            transition = TRANSITION_EVENTS[kind]
            event.update(kind=transition.capitalize(), rawEffectId=row[transition])
        events.append(event)
    if "journal_encounter" in report:
        observed_ids = {event["targetId"] for event in events}
        observed_ids.update(event["sourceId"] for event in events)
        observed_ids.update(lifecycle.get("initial") or ())
        actors = {actor_id: actor for actor_id, actor in actors.items() if actor_id in observed_ids}
    return {"id": encounter_id, "label": f'{report["game"]}/{report["scenario"]}',
            "startedAt": start, "outcome": outcome, "isComplete": False, "schemaVersion": 2,
            "observationIdentity": identity, "actors": list(actors.values()), "events": events,
            "issues": ["Only the supplied structured gameplay events are represented."]}


def publish_details_replay(encounters, path):
    data = encode(encounters)
    with output_file(path) as stream:
        stream.write(data)
    return hashlib.sha256(data).hexdigest()


def read_resource_timing(path):
    receipt, digest = read_document(path)
    required = {"format", "version", "game", "build_sha256", "session", "origin", "journal_sha256", "samples"}
    require(isinstance(receipt, dict) and set(receipt) == required
            and receipt["format"] == f"{FORMAT}.resource-timing" and type(receipt["version"]) is int
            and receipt["version"] == 1 and identifier(receipt["game"]) and identifier(receipt["session"])
            and receipt["origin"] in ("fixture", "recorded") and is_sha256(receipt["build_sha256"])
            and is_sha256(receipt["journal_sha256"]), "invalid resource timing receipt")
    samples = receipt["samples"]
    require(isinstance(samples, list) and len(samples) <= 10000, "resource timing receipt requires up to 10000 samples")
    times = {}
    previous = 0
    for sample in samples:
        require(isinstance(sample, dict) and set(sample) == {"order", "observed_at"}
                and type(sample["order"]) is int and previous < sample["order"] <= 2**63 - 1,
                "resource timing record orders must strictly increase")
        previous = sample["order"]
        times[previous] = parse_observed_at(sample["observed_at"])
    return receipt, digest, times


def project_timed_hp(samples, times, identity, journal_sha):
    actors, events = {}, []
    previous = None
    for row in samples:
        if row["state"] != "present":
            previous = None
            continue
        hp = row["values"]["hp"]
        if previous is not None and previous["scope"] == row["scope"]:
            before = previous["values"]["hp"]
            if (before["current"], before["maximum"]) != (hp["current"], hp["maximum"]):
                target = f'selected-player-{row["scope"]}'
                actors[target] = {"id": target, "name": f'Selected player (scope {row["scope"]})', "team": "Other"}
                events.append({"sequence": row["order"], "observedAt": times[row["order"]].isoformat(),
                               "kind": "ResourceChange", "targetId": target, "sourceId": None, "actionId": None,
                               "effectiveAmount": None, "eventStage": "sampled-player-health", "resource": "HP",
                               "resourceBefore": before["current"], "resourceMaximum": before["maximum"],
                               "resourceObservedAfter": hp["current"], "resourceMaximumAfter": hp["maximum"]})
        previous = row
    window_id = "structured-hp-" + hashlib.sha256(encode([identity["session"], journal_sha])).hexdigest()
    return {"schemaVersion": 3, "id": window_id, "label": "Selected player HP samples: " + identity["session"],
            "startedAt": times[samples[0]["order"]].isoformat(), "outcome": "Unknown", "isComplete": False,
            "observationIdentity": identity, "actors": list(actors.values()), "events": events,
            "issues": ["Sampled HP window. Encounter boundaries, action attribution and intervening writes are unknown.",
                       f"Unavailable samples: {sum(row['state'] != 'present' for row in samples)}.",
                       f"FDKSS sealed journal SHA-256: {journal_sha}."]}


def evaluate_timed_hp_replay(source, timing_path=None, output_path=None):
    builds, profiles_sha = pinned_game_builds()
    build = builds["kyoto"]
    samples = []

    def check_header(header):
        require(header.get("build_sha256") == build and header["sources"].get("resources") == "player_health",
                "timed HP replay requires a pinned Kyoto player-health journal")

    def observe(row):
        if row["kind"] == "resources":
            require(len(samples) < 10000, "timed HP replay supports up to 10000 resource samples")
            samples.append(row)

    journal = verify_journal_replay(source, observe=observe, on_header=check_header)
    journal_sha = journal["sha256"]
    report = {"format": f"{FORMAT}.timed-hp-report", "version": 1, "mode": "replay", "game": "kyoto",
              "build_sha256": build, "profiles_sha256": profiles_sha, "journal_sha256": journal_sha,
              "resource_samples": len(samples), "fresh_live_acceptance": False,
              "active_gameplay": {"status": "unavailable"},
              "action_attribution": {"status": "unavailable"}, "encounter_outcome": {"status": "unavailable"}}
    if timing_path is None:
        return {**report, "status": "unavailable", "reason": "no independent resource timing receipt supplied"}
    try:
        receipt, digest, times = read_resource_timing(timing_path)
    except FileNotFoundError:
        return {**report, "status": "unavailable", "reason": "declared resource timing receipt is absent"}
    report.update(timing_sha256=digest, origin=receipt["origin"], session=receipt["session"])
    identity = {"game": "kyoto", "build_sha256": build, "journal_sha256": journal_sha}
    differing = [key for key, value in identity.items() if receipt[key] != value]
    if differing:
        return {**report, "status": "failed", "reason": "timing receipt differs from the sealed journal",
                "mismatches": differing}

    orders = {row["order"] for row in samples}
    extras = sorted(times.keys() - orders)
    if extras:
        return {**report, "status": "failed", "reason": "timing receipt references non-resource rows", "orders": extras}
    timed = list(times.items())
    regressed = [order for (_, earlier), (order, later) in zip(timed, timed[1:]) if later < earlier]
    if regressed:
        return {**report, "status": "failed", "reason": "resource observation timestamp regressed", "orders": regressed}
    missing = sorted(orders - times.keys())
    if missing or not samples:
        return {**report, "status": "unavailable", "reason": "resource sample timestamps are unavailable", "orders": missing}

    window_identity = {"game": "kyoto", "executableSha256": build, "adapter": "fdkss.timed-player-health",
                       "session": receipt["session"]}
    if receipt["origin"] == "fixture":
        window_identity["pipeOrigin"] = "Fixture"
    window = project_timed_hp(samples, times, window_identity, journal_sha)
    report.update(status="passed", window_id=window["id"], changes=len(window["events"]))
    if output_path is not None:
        report["details_replay"] = {"sha256": publish_details_replay([window], output_path), "encounter": window["id"]}
    return report


def export_details_replay(trace, report, path):
    encounter = details_encounter(trace, report)
    digest = publish_details_replay([encounter], path)
    return {"sha256": digest, "encounter": encounter["id"], "events": len(encounter["events"])}


def check_details_sessions(reports, intervals):
    sessions = {}
    scope = ("game", "build_sha256", "session")
    for report in reports:
        if report["status"] == "passed" and report["session"] is not None:
            sessions.setdefault(tuple(report[key] for key in scope), []).append(report)

    checks = []
    for identity, entries in sessions.items():
        if len(entries) < 2:
            continue
        bindings, windows = [], []
        for report in entries:
            process = report["coverage"]["game_launched"].get("process_binding", {})
            mode = "active_gameplay" if report["mode"] in LAUNCH_MODES else report["mode"]
            bindings.append({"mode": mode, "producer": report["producer"],
                             "pid": process.get("pid"), "creation_filetime": process.get("creation_filetime")})
            if report["entry"] in intervals:
                start, end = intervals[report["entry"]]
                windows.append((start, end, report["entry"]))

        conflicts = []
        entry_ids = [report["entry"] for report in entries]
        different = [field for field, value in bindings[0].items()
                     if any(binding[field] != value for binding in bindings[1:])]
        if different:
            conflicts.append({"reason": "session binding differs", "entries": entry_ids, "fields": different})
        previous = None
        for start, end, entry in sorted(windows):
            if previous is not None and start < previous[0]:
                conflicts.append({"reason": "combat intervals overlap within the session",
                                  "entries": [previous[1], entry]})
            if previous is None or end > previous[0]:
                previous = end, entry
        checks.append({**dict(zip(scope, identity, strict=True)), "entries": entry_ids,
                       "status": "failed" if conflicts else "passed", "conflicts": conflicts})
    return checks


SAVED_LOADOUTS_BATCH_SOURCES = {
    "quartz_export": (evaluate_quartz_export, "quartz_export", "sha256"),
    "quartz_saved_comparison": (evaluate_saved_quartz_comparison, "sky_saved_quartz_comparison", "comparison_sha256"),
    "daybreak_quartz_preset": (evaluate_daybreak_quartz_preset, "daybreak_quartz_preset", "preset_sha256"),
    "daybreak_quartz_party": (evaluate_daybreak_quartz_party, "daybreak_quartz_party", "party_sha256"),
    "horizon_quartz_preset": (evaluate_horizon_quartz_preset, "horizon_quartz_preset", "preset_sha256"),
    "horizon_quartz_party": (evaluate_horizon_quartz_party, "horizon_quartz_party", "party_sha256"),
    "xipha_quartz_exchange": (evaluate_xipha_quartz_exchange, "xipha_quartz_exchange", "exchange_sha256"),
}


def batch_pin_failure(index, mismatches):
    return {"entry": index, "status": "failed", "input_identity": {
        "status": "failed", "reason": "saved inputs differ from pinned byte identities", "mismatches": mismatches}}


def evaluate_batch_loadouts(entry, source, root, expect):
    fields = {"expectation", source, "quartz_tables", "input_sha256", "horizon_japanese_item_table"}
    if source == "xipha_quartz_exchange":
        fields.update(("xipha_preset", "launch_receipt", "xipha_operation"))
    require(set(entry) <= fields, "standalone Loadouts entries do not accept trace, launch or application evidence")
    evaluator, scope, digest_key = SAVED_LOADOUTS_BATCH_SOURCES[source]
    path = manifest_input_path(root, entry[source])
    uses_tables = source not in ("quartz_export", "quartz_saved_comparison")
    require(("quartz_tables" in entry) == uses_tables, "quartz_tables is required for Daybreak and Horizon Loadouts entries only")
    options = {}
    if "xipha_preset" in entry:
        options["preset_path"] = manifest_input_path(root, entry["xipha_preset"])
    if "launch_receipt" in entry:
        options["launch_evidence"] = read_launch_receipt(manifest_input_path(root, entry["launch_receipt"]))
    if "xipha_operation" in entry:
        options["operation_path"] = manifest_input_path(root, entry["xipha_operation"])
    if "horizon_japanese_item_table" in entry:
        require(source in ("horizon_quartz_preset", "horizon_quartz_party", "xipha_quartz_exchange"),
                "Japanese item evidence requires a Horizon Loadouts entry")
        options["japanese_item_table"] = manifest_input_path(root, entry["horizon_japanese_item_table"])
    tables = [manifest_input_path(root, entry["quartz_tables"])] if uses_tables else []
    report = evaluator(expect, path, *tables, **options)
    report["combat"] = {"status": "unavailable", "reason": "standalone Loadouts evidence"}
    hashes = {source: report[scope][digest_key]}
    if "xipha_preset" in entry:
        hashes["xipha_preset"] = report[scope]["preset"]["sha256"]
    if "launch_receipt" in entry:
        hashes["launch_receipt"] = report[scope]["session_binding"]["launch_receipt_sha256"]
    if "xipha_operation" in entry:
        hashes["xipha_operation"] = report[scope]["operation"]["sha256"]
    return report, hashes


def batch_session_links(manifest, entries):
    links = manifest.get("session_links", [])
    require(isinstance(links, list) and len(links) <= 32, "invalid Details batch session links")
    seen = set()
    for link in links:
        require(isinstance(link, dict) and link.keys() == {"combat_entry", "loadouts_entry"}
                and all(uint(index) and 1 <= index <= len(entries) for index in link.values()), "invalid Details batch session link")
        combat, loadouts = link["combat_entry"], link["loadouts_entry"]
        require(combat != loadouts and (combat, loadouts) not in seen, "duplicate or self-referential Details batch session link")
        require(isinstance(entries[combat - 1], dict) and {"trace", "journal"} & entries[combat - 1].keys()
                and isinstance(entries[loadouts - 1], dict) and "xipha_quartz_exchange" in entries[loadouts - 1],
                "session link requires a combat trace or journal and a saved Xipha exchange")
        seen.add((combat, loadouts))
    return links


def check_batch_session_links(links, reports, combat_bindings):
    checks = []
    for link in links:
        combat, loadouts = (reports[link[role] - 1] for role in ("combat_entry", "loadouts_entry"))
        if combat["status"] != "passed" or loadouts["status"] != "passed":
            status = "failed" if "failed" in (combat["status"], loadouts["status"]) else "unavailable"
            checks.append({**link, "status": status, "reason": "linked entry did not pass"})
            continue
        left = combat_bindings.get(link["combat_entry"])
        right = loadouts["xipha_quartz_exchange"].get("session_binding")
        if left is None or right is None or right["status"] != "passed" or left["loaded_at"] is None:
            checks.append({**link, "status": "unavailable", "reason": "requires receipt-bound combat, an observed save load and receipt-bound snapshots"})
            continue
        fields = ("game", "build_sha256", "scenario", "session", "save", "scene", "process", "launch_receipt_sha256")
        conflicts = [key for key in fields if left[key] != right[key]]
        loaded_at = left["loaded_at"]
        if not left["launch_at"] <= loaded_at <= left["combat_start"]:
            conflicts.append("save_load_chronology")
        if any(parse_observed_at(value) < loaded_at for value in right["snapshot_times"].values()):
            conflicts.append("snapshot_before_save_load")
        checks.append({**link, "status": "failed" if conflicts else "passed", "session": left["session"],
                       "launch_receipt_sha256": left["launch_receipt_sha256"], "conflicts": conflicts})
    return checks


def duplicate_xipha_batch_operations(reports):
    entries_by_operation = {}
    for report in reports:
        exchange = report.get("xipha_quartz_exchange", {})
        operation = exchange.get("operation", {})
        if report["status"] == "passed" and operation.get("status") == "passed":
            scope = (report["game"], report["build_sha256"], exchange["expected_session"], operation["id"])
            entries_by_operation.setdefault(scope, []).append(report["entry"])
    return [{"status": "failed", "game": game, "build_sha256": build, "session": session, "operation": operation,
             "entries": entries, "reason": "saved operation identity is reused in the same session"}
            for (game, build, session, operation), entries in entries_by_operation.items() if len(entries) > 1]


def evaluate_details_batch(manifest_path, output_path):
    manifest, digest = read_document(manifest_path, max_bytes=65536)
    require(isinstance(manifest, dict) and manifest.get("format") == f"{FORMAT}.details-batch"
            and type(manifest.get("version")) is int and manifest["version"] == 1,
            "invalid Details batch manifest")
    entries = manifest.get("entries")
    require(isinstance(entries, list) and 2 <= len(entries) <= 32, "Details batch requires 2 to 32 entries")
    links = batch_session_links(manifest, entries)
    linked_combat_entries = {link["combat_entry"] for link in links}
    combat_bindings = {}
    reports, encounters, identities, intervals = [], [], set(), {}
    journal_digests = {}
    for index, entry in enumerate(entries, 1):
        try:
            require(isinstance(entry, dict), "invalid Details batch entry")
            sources = [key for key in ("trace", "journal", *SAVED_LOADOUTS_BATCH_SOURCES) if key in entry]
            require(len(sources) == 1, "entry requires one trace, journal or standalone Loadouts source")
            source_key = sources[0]
            loadouts = source_key in SAVED_LOADOUTS_BATCH_SOURCES
            require(loadouts or "horizon_japanese_item_table" not in entry, "Japanese item evidence requires a Horizon Loadouts entry")
            require(source_key == "xipha_quartz_exchange" or "xipha_preset" not in entry,
                    "xipha_preset requires a saved Xipha Quartz exchange entry")
            require(source_key == "xipha_quartz_exchange" or "xipha_operation" not in entry,
                    "xipha_operation requires a saved Xipha Quartz exchange entry")
            root = manifest_path.parent
            expectation = manifest_input_path(root, entry.get("expectation"))
            source_path = manifest_input_path(root, entry[source_key])
            selected_encounter = entry.get("journal_encounter")
            require("journal_encounter" not in entry or (source_key == "journal" and identifier(selected_encounter)),
                    "journal_encounter requires a journal and a valid encounter ID")
            scalar_pins = {"expectation", source_key}
            array_pins = () if loadouts else QUARTZ_APPLICATION_ARRAYS
            if not loadouts:
                scalar_pins.update(("launch_receipt", "quartz_preset"))
            if source_key == "xipha_quartz_exchange":
                scalar_pins.update(("xipha_preset", "launch_receipt", "xipha_operation"))
            pins = manifest_input_pins(entry, scalar_pins, array_pins)
            expect, expect_sha = read_document(expectation)
            if loadouts:
                mismatches = input_pin_mismatches(pins, {"expectation": expect_sha})
                if mismatches:
                    reports.append(batch_pin_failure(index, mismatches))
                    continue
                report, hashes = evaluate_batch_loadouts(entry, source_key, root, expect)
                mismatches = input_pin_mismatches(pins, hashes)
                if mismatches:
                    reports.append(batch_pin_failure(index, mismatches))
                    continue
                report.update(entry=index, expectation_sha256=expect_sha, loadouts_source=source_key,
                              loadouts_source_sha256=hashes[source_key])
                if pins:
                    report["input_identity"] = {"status": "passed", "pins": pins}
                reports.append(report)
                continue
            capture, session_trace = None, None
            if source_key == "journal":
                journal_path = source_path.resolve()
                trace, trace_sha, capture = read_trace_journal(journal_path)
                session_trace = trace
                require(journal_digests.setdefault(journal_path, trace_sha) == trace_sha,
                        "journal content changed between batch entries")
                if selected_encounter is not None:
                    require(trace.get("scenario_scope", "combat") == "combat", "journal_encounter requires a combat journal")
                    windows = shared_journal_encounters(trace, capture)
                    require(selected_encounter in windows or not capture["sealed"],
                            "selected encounter is absent from the sealed journal")
                    pending = trace["events"][:1] if trace["mode"] == "active_gameplay" else []
                    trace = windows.get(selected_encounter, dict(trace, events=pending))
            else:
                trace, trace_sha = read_document(source_path)
            require(isinstance(trace, dict), "trace must be a JSON object")
            receipt, receipt_sha = None, None
            if "launch_receipt" in entry:
                receipt_path = entry["launch_receipt"]
                require(isinstance(receipt_path, str) and receipt_path.strip() and "\0" not in receipt_path,
                        "entry launch_receipt must be a path")
                receipt, receipt_sha = read_launch_receipt(manifest_path.parent / receipt_path)
            hashes = {"expectation": expect_sha, source_key: trace_sha, "launch_receipt": receipt_sha}
            mismatches = input_pin_mismatches(pins, hashes)
            if mismatches:
                reports.append(batch_pin_failure(index, mismatches))
                continue
            evidence, quartz_hashes = read_manifest_quartz_application(root, entry)
            mismatches = input_pin_mismatches(pins, quartz_hashes)
            if mismatches:
                reports.append(batch_pin_failure(index, mismatches))
                continue
            if capture is None:
                report = evaluate(expect, trace, launch_receipt=receipt, **evidence)
            else:
                report = evaluate_trace_journal(expect, trace, capture, shared_journal=selected_encounter is not None,
                                                launch_receipt=receipt, session_trace=session_trace, **evidence)
                if selected_encounter is not None:
                    report["journal_encounter"] = selected_encounter
            report.update(entry=index, expectation_sha256=expect_sha, trace_sha256=trace_sha)
            if receipt_sha is not None:
                report["launch_receipt_sha256"] = receipt_sha
            if pins:
                report["input_identity"] = {"status": "passed", "pins": pins}
            if quartz_hashes:
                report["quartz_input_sha256"] = quartz_hashes
            reports.append(report)
            if (report["status"] != "passed" or report.get("scenario_scope") == "loadouts"
                    or report["mode"] == "supported_launch"):
                continue
            encounter = details_encounter(trace, report)
            require(encounter["id"] not in identities, "duplicate scoped Details encounter")
            identities.add(encounter["id"])
            encounters.append(encounter)
            report["details_encounter"] = encounter["id"]
            end = next(row for row in trace["events"] if row["kind"] == "encounter_ended")
            intervals[index] = parse_observed_at(encounter["startedAt"]), observation_time(end)
            if index in linked_combat_entries and report["mode"] == "active_gameplay":
                load = next(row for row in trace["events"] if row["kind"] == "scenario_loaded")
                process = report["coverage"]["game_launched"]["process_binding"]
                combat_bindings[index] = {**{key: report[key] for key in ("game", "build_sha256", "scenario", "session")},
                    **{key: load[key] for key in ("save", "scene")}, "launch_receipt_sha256": receipt_sha,
                    "process": {key: process[key] for key in ("pid", "creation_filetime")},
                    "launch_at": launch_timestamp(process["observed_at"]), "combat_start": intervals[index][0],
                    "loaded_at": observation_time(load) if load.get("observed_at") is not None else None}
        except (OSError, ValueError, RecursionError) as error:
            raise ValueError(f"Details batch entry {index}: {error}") from error
    session_checks = check_details_sessions(reports, intervals)
    link_checks = check_batch_session_links(links, reports, combat_bindings)
    operation_conflicts = duplicate_xipha_batch_operations(reports)
    statuses = {report["status"] for report in (*reports, *session_checks, *link_checks, *operation_conflicts)}
    status = "failed" if "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    result = {"format": f"{FORMAT}.details-batch-report", "version": 1, "status": status,
              "mode": "replay", "fresh_live_acceptance": False, "manifest_sha256": digest, "entries": reports}
    if session_checks:
        result["session_checks"] = session_checks
    if link_checks:
        result["session_links"] = link_checks
    if operation_conflicts:
        result["operation_conflicts"] = operation_conflicts
    if status == "passed":
        if encounters:
            result["details_replay"] = {"sha256": publish_details_replay(encounters, output_path),
                                        "encounters": [encounter["id"] for encounter in encounters]}
        else:
            result.update(status="unavailable", details_export={"status": "unavailable", "reason": "batch has no combat encounters"})
    return result


def is_sha256(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def audit_archived_details_replay(path, expected_sha256):
    require(is_sha256(expected_sha256), "Expected a pinned Details replay SHA-256")
    document, digest = read_document(path, max_bytes=MAX_DETAILS_REPLAY)
    require(digest == expected_sha256, "Archived Details replay digest differs from its pin")
    require(isinstance(document, list) and len(document) <= 512, "Expected up to 512 archived Details encounters")
    encounters, seen = [], set()
    for value in document:
        projected = projected_encounter(value, with_actions=True)
        encounter = projected["encounter"]
        require(encounter not in seen, "Duplicate archived Details encounter identity")
        seen.add(encounter)
        actions = projected["actions"]
        linked_effects = sum(len(row["effect_sequences"]) for row in actions)
        ability_ids = [value["events"][row["action_sequence"] - 1].get("moveId") for row in actions]
        require(all(ability is None or isinstance(ability, str) for ability in ability_ids),
                "Invalid archived Details ability identity")
        known_abilities = sum(bool(ability and ability.strip()) for ability in ability_ids)
        outcome = projected["outcome"]
        require(outcome in (None, "InProgress", "Victory", "Escape", "Defeat", "Interrupted", "Unknown"),
                "Invalid archived Details outcome")
        encounters.append({
            "encounter": encounter, "capture_complete": projected["capture_complete"], "outcome": outcome,
            "outcome_available": outcome in ("Victory", "Defeat", "Escape"),
            "measured_effect_counts": dict(Counter(row["kind"] for row in projected["effects"])),
            "unmeasured_events": projected["unmeasured_events"],
            "linked_damage_effects": linked_effects, "linked_damage_amount": sum(row["effective_damage"] for row in actions),
            "linked_actions": len(actions), "linked_actions_with_ability_id": known_abilities,
            "unlinked_action_observations": projected["unlinked_action_observations"],
            "unattributed_source_amount": projected["unattributed_source"],
        })
    totals = {key: sum(row[key] for row in encounters) for key in
              ("linked_damage_effects", "linked_damage_amount", "linked_actions", "linked_actions_with_ability_id",
               "unlinked_action_observations")}
    totals.update(encounters=len(encounters), partial_encounters=sum(not row["capture_complete"] for row in encounters),
                  encounters_with_outcome=sum(row["outcome_available"] for row in encounters))
    missing = {"status": "unavailable", "reason": "requires an independently bound supported gameplay trace"}
    ability_complete = totals["linked_actions"] > 0 and totals["linked_actions"] == totals["linked_actions_with_ability_id"]
    outcomes_complete = bool(encounters) and totals["encounters_with_outcome"] == len(encounters)
    return {"format": f"{FORMAT}.archived-details-report", "version": 1, "status": "passed" if encounters else "unavailable",
            "mode": "replay", "fresh_live_acceptance": False, "replay_sha256": digest, "totals": totals,
            "coverage": {"gameplay_session": missing, "registered_actions": missing,
                         "linked_ability_ids": {"status": "passed" if ability_complete else "unavailable"},
                         "outcomes": {"status": "passed" if outcomes_complete else "unavailable"}},
            "encounters": encounters}


def pinned_game_builds():
    profiles, digest = read_document(Path(__file__).with_name("game_test_profiles.json"), max_bytes=65536)
    require(isinstance(profiles, dict) and profiles.get("version") == 1 and profiles.get("format") == "fdkss.game-test-profiles"
            and isinstance(profiles.get("profiles"), list) and len(profiles["profiles"]) == 8
            and all(isinstance(profile, dict) and identifier(profile.get("id")) and is_sha256(profile.get("sha256"))
                    for profile in profiles["profiles"]),
            "invalid game-test profile register")
    builds = {profile["id"]: profile["sha256"] for profile in profiles["profiles"]}
    require(len(builds) == len(profiles["profiles"]), "duplicate game-test profile")
    return builds, digest


def check_fixture_matrix():
    root = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
    builds, profile_digest = pinned_game_builds()
    files = {}

    def read_fixture(label):
        filename = f"structured-gameplay-{label}.json"
        value, files[filename] = read_document(root / filename, max_bytes=65536)
        return value

    expectations = read_fixture("additional-expectations")
    traces = read_fixture("additional-traces")
    require(isinstance(expectations, dict) and isinstance(traces, dict) and expectations.keys() == traces.keys(),
            "Invalid additional gameplay fixture inventory")
    for game in ("sky2", "horizon"):
        require(game not in expectations, "Duplicate gameplay fixture title")
        expectations[game] = read_fixture(f"{game}-expect")
        traces[game] = read_fixture(f"{game}-trace")
    require(set(expectations) == set(builds), "Gameplay fixtures must cover all pinned titles")
    history_expectation = read_fixture("action-history-expect")
    history_trace = read_fixture("action-history-trace")
    require(history_trace.get("mode") == "fixture", "Invalid action-history fixture mode")
    hp_expectation = read_fixture("hp-continuity-expect")
    hp_trace = read_fixture("hp-continuity-trace")
    require(hp_trace.get("mode") == "fixture", "Invalid HP continuity fixture mode")
    outcomes_expectation = read_fixture("action-outcomes-expect")
    outcomes_trace = read_fixture("action-outcomes-trace")
    require(outcomes_trace.get("mode") == "fixture", "Invalid action outcomes fixture mode")
    status_expectation = read_fixture("status-expect")
    status_trace = read_fixture("status-trace")
    require(status_trace.get("mode") == "fixture", "Invalid status fixture mode")
    trigger_expectation = read_fixture("action-triggers-expect")
    trigger_trace = read_fixture("action-triggers-trace")
    require(trigger_trace.get("mode") == "fixture", "Invalid action trigger fixture mode")
    combatant_expectation = read_fixture("combatants-expect")
    combatant_trace = read_fixture("combatants-trace")
    require(combatant_trace.get("mode") == "fixture", "Invalid combatant fixture mode")
    phase_expectation = read_fixture("combat-phases-expect")
    phase_trace = read_fixture("combat-phases-trace")
    require(phase_trace.get("mode") == "fixture", "Invalid combat phase fixture mode")
    stream_expectation = read_fixture("combat-streams-expect")
    stream_trace = read_fixture("combat-streams-trace")
    require(stream_trace.get("mode") == "fixture", "Invalid combat stream fixture mode")
    absorption_expectation = read_fixture("absorption-expect")
    absorption_trace = read_fixture("absorption-trace")
    require(absorption_trace.get("mode") == "fixture", "Invalid absorption fixture mode")

    games = {}
    sessions = set()
    for game in builds:
        expect, trace = expectations[game], traces[game]
        require(isinstance(expect, dict) and isinstance(trace, dict) and expect.get("game") == trace.get("game") == game
                and trace.get("mode") == "fixture", "Invalid authored gameplay fixture scope")
        positive = evaluate(expect, trace)
        require(positive["session"] not in sessions, "Duplicate gameplay fixture session")
        sessions.add(positive["session"])
        broken = dict(trace, events=[dict(row, encounter="fixture-conflicting-end")
                                     if row["kind"] == "encounter_ended" else row for row in trace["events"]])
        negative = evaluate(expect, broken)
        attribution = positive["coverage"]["action_registered"]
        history_session = f"fixture-{game}-action-history"
        identity = {"game": game, "build_sha256": builds[game]}
        history = dict(history_trace, **identity, session=history_session,
                       events=[dict(row, session=history_session) for row in history_trace["events"]])
        wanted_history = dict(history_expectation, **identity)
        verified_history = evaluate(wanted_history, history)
        swapped_effect = "first-secondary"
        changed_history = dict(history, events=[dict(row, action="cast-two") if row.get("effect") == swapped_effect else row
                                                for row in history["events"]])
        wrong_history = evaluate(wanted_history, changed_history)["coverage"]["encounter_actions"]
        missing_source = dict(history, events=[dict(row, actor=None) if row.get("effect") == "observed-damage-with-source" else row
                                               for row in history["events"]])
        source_check = evaluate(wanted_history, missing_source)["coverage"]["hp_effect_observed"]
        changed_critical = dict(history, events=[dict(row, is_critical=True) if row.get("effect") == "second-primary" else row
                                                 for row in history["events"]])
        critical_check = evaluate(wanted_history, changed_critical)["coverage"]["encounter_actions"]
        hp_session = f"fixture-{game}-hp-continuity"
        hp_fixture = dict(hp_trace, **identity, session=hp_session,
                          events=[dict(row, session=hp_session) for row in hp_trace["events"]])
        hp_wanted = dict(hp_expectation, **identity)
        verified_hp = evaluate(hp_wanted, hp_fixture)
        broken_hp = dict(hp_fixture, events=[dict(row, hp_before=11, hp_after=4)
                                           if row.get("effect") == "sweep-followup" else row for row in hp_fixture["events"]])
        hp_conflict = evaluate(hp_wanted, broken_hp)["coverage"]
        outcomes_session = f"fixture-{game}-action-outcomes"
        outcomes_fixture = dict(outcomes_trace, **identity, session=outcomes_session,
                                events=[dict(row, session=outcomes_session) for row in outcomes_trace["events"]])
        wanted_outcomes = dict(outcomes_expectation, **identity)
        verified_outcomes = evaluate(wanted_outcomes, outcomes_fixture)
        rebound = dict(outcomes_fixture, events=[dict(row, action="arc-one") if row.get("attempt") == "arc-two-first" else row
                                                 for row in outcomes_fixture["events"]])
        outcome_conflict = evaluate(wanted_outcomes, rebound)["coverage"]["action_outcome_observed"]
        shared_attempt = dict(outcomes_fixture, events=[dict(row, attempt="arc-one-first") if row.get("effect") == "landed-arc" else row
                                                        for row in outcomes_fixture["events"]])
        attempt_conflict = evaluate(wanted_outcomes, shared_attempt)["coverage"]["action_outcome_observed"]
        status_session = f"fixture-{game}-status"
        status_fixture = dict(status_trace, **identity, session=status_session,
                              events=[dict(row, session=status_session) for row in status_trace["events"]])
        wanted_status = dict(status_expectation, **identity)
        verified_status = evaluate(wanted_status, status_fixture)
        incorrect_instance = dict(status_fixture, events=[dict(row, status_instance="ward-b")
                                  if row.get("transition") == "removed" else row for row in status_fixture["events"]])
        status_conflict = evaluate(wanted_status, incorrect_instance)["coverage"]["status_observed"]
        trigger_session = f"fixture-{game}-action-triggers"
        trigger_fixture = dict(trigger_trace, **identity, session=trigger_session,
                               events=[dict(row, session=trigger_session) for row in trigger_trace["events"]])
        wanted_triggers = dict(trigger_expectation, **identity)
        verified_triggers = evaluate(wanted_triggers, trigger_fixture)
        wrong_parent = dict(trigger_fixture, events=[dict(row, trigger={"action": "arc-second", "relation": "assist"})
                            if row.get("kind") == "action_registered" and row["action"] == "assist" else row
                            for row in trigger_fixture["events"]])
        trigger_conflict = evaluate(wanted_triggers, wrong_parent)["coverage"]["action_triggers"]
        combatant_session = f"fixture-{game}-combatants"
        combatant_fixture = dict(combatant_trace, **identity, session=combatant_session,
                                 events=[dict(row, session=combatant_session) for row in combatant_trace["events"]])
        wanted_combatants = dict(combatant_expectation, **identity)
        verified_combatants = evaluate(wanted_combatants, combatant_fixture)
        reused_instance = dict(combatant_fixture, events=[dict(row, target="wolf-a") if row.get("transition") == "joined" else row
                                                        for row in combatant_fixture["events"]])
        combatant_conflict = evaluate(wanted_combatants, reused_instance)["coverage"]["combatant_changed"]
        phase_session = f"fixture-{game}-combat-phases"
        phase_fixture = dict(phase_trace, **identity, session=phase_session,
                             events=[dict(row, session=phase_session) for row in phase_trace["events"]])
        wanted_phases = dict(phase_expectation, **identity)
        verified_phases = evaluate(wanted_phases, phase_fixture)
        reused_phase = dict(phase_fixture, events=[dict(row, phase={**row["phase"], "id": "field-opening"})
                            if row.get("kind") == "combat_phase_changed" else row for row in phase_fixture["events"]])
        phase_conflict = evaluate(wanted_phases, reused_phase)["coverage"]["combat_phase_changed"]
        stream_session = f"fixture-{game}-combat-streams"
        stream_fixture = dict(stream_trace, **identity, session=stream_session,
                              events=[dict(row, session=stream_session) for row in stream_trace["events"]])
        wanted_streams = dict(stream_expectation, **identity)
        verified_streams = evaluate(wanted_streams, stream_fixture)
        missing_source_record = dict(stream_fixture, events=[dict(row, source_sequence={**row["source_sequence"], "ordinal": 215})
                                     if row.get("effect") == "lunge-hit" else row for row in stream_fixture["events"]])
        stream_conflict = evaluate(wanted_streams, missing_source_record)["coverage"]["combat_streams"]
        absorption_session = f"fixture-{game}-absorption"
        absorption_fixture = dict(absorption_trace, **identity, session=absorption_session,
                                  events=[dict(row, session=absorption_session) for row in absorption_trace["events"]])
        wanted_absorption = dict(absorption_expectation, **identity)
        verified_absorption = evaluate(wanted_absorption, absorption_fixture)
        wrong_total = dict(absorption_fixture, events=[dict(row, resolved_amount=15) if row.get("effect") == "arc-hit" else row
                                                       for row in absorption_fixture["events"]])
        absorption_conflict = evaluate(wanted_absorption, wrong_total)["coverage"]["damage_absorbed"]
        passed = (positive["status"] == "passed" and negative["coverage"]["encounter_ended"]["status"] == "failed"
                  and positive["coverage"]["game_launched"]["status"] == "unavailable"
                  and all(attribution.get(key) == expect[key] for key in ACTION_FIELDS)
                  and verified_history["status"] == "passed"
                  and wrong_history["status"] == "failed" and source_check["status"] == "unavailable"
                  and critical_check["status"] == "failed" and verified_hp["status"] == "passed"
                  and hp_conflict["hp_checkpoint"]["status"] == "failed" and hp_conflict["effect_applied"]["status"] == "passed"
                  and verified_outcomes["status"] == "passed" and outcome_conflict["status"] == "failed"
                  and attempt_conflict["status"] == "failed" and verified_status["status"] == "passed"
                  and status_conflict["status"] == "failed" and verified_triggers["status"] == "passed"
                  and trigger_conflict["status"] == "failed" and verified_combatants["status"] == "passed"
                  and combatant_conflict["status"] == "failed" and verified_phases["status"] == "passed"
                  and phase_conflict["status"] == "failed" and verified_streams["status"] == "passed"
                  and stream_conflict["status"] == "failed" and verified_absorption["status"] == "passed"
                  and absorption_conflict["status"] == "failed")
        games[game] = {"status": "passed" if passed else "failed", "fixture": positive,
                       "conflicting_encounter_end": negative["coverage"]["encounter_ended"],
                       "action_history": verified_history,
                       "missing_hp_effect_source": {key: source_check[key] for key in ("status", "reason", "sequences")
                                                    if key in source_check},
                       "conflicting_critical_hit": {key: critical_check[key] for key in ("status", "reason", "sequences")
                                                   if key in critical_check},
                       "hp_continuity_fixture": verified_hp,
                       "discontinuous_hp": hp_conflict["hp_checkpoint"],
                       "action_outcomes_fixture": verified_outcomes,
                       "conflicting_action_outcome": outcome_conflict,
                       "conflicting_attempt_effect": attempt_conflict,
                       "status_fixture": verified_status,
                       "conflicting_status_instance": status_conflict,
                       "action_triggers_fixture": verified_triggers,
                       "conflicting_action_trigger": trigger_conflict,
                       "combatants_fixture": verified_combatants,
                       "conflicting_combatant_lifecycle": combatant_conflict,
                       "combat_phases_fixture": verified_phases,
                       "conflicting_combat_phase": phase_conflict,
                       "combat_streams_fixture": verified_streams,
                       "conflicting_combat_stream": stream_conflict,
                       "damage_absorption_fixture": verified_absorption,
                       "conflicting_damage_absorption": absorption_conflict,
                       "conflicting_action_effect": {key: wrong_history[key] for key in ("status", "reason", "action_sequences")
                                                     if key in wrong_history}}
    return {"format": f"{FORMAT}.fixture-matrix-report", "version": 1,
            "status": "passed" if all(row["status"] == "passed" for row in games.values()) else "failed",
            "mode": "fixture", "fresh_live_acceptance": False, "profiles_sha256": profile_digest,
            "fixture_sha256": files, "games": games}


def evaluate_combat_corpus(path):
    manifest, digest = read_document(path, max_bytes=65536)
    require(isinstance(manifest, dict) and manifest.get("format") == f"{FORMAT}.combat-corpus"
            and type(manifest.get("version")) is int and manifest["version"] == 1, "invalid combat corpus manifest")
    entries = manifest.get("entries")
    require(isinstance(entries, list) and 0 < len(entries) <= 64, "combat corpus requires 1 to 64 exports")
    builds, profiles_digest = pinned_game_builds()
    summaries = {"compact": (compact_combat_summary, "sha256"), "sealed": (sealed_combat_summary, "sealed_payload_sha256")}
    counts = {game: {"fixture": Counter(), "recorded": Counter()} for game in builds}
    results, digests = [], set()
    for number, entry in enumerate(entries, 1):
        require(isinstance(entry, dict) and identifier(entry.get("game")) and entry["game"] in builds
                and entry.get("kind") in ("compact", "sealed") and entry.get("origin") in ("fixture", "recorded")
                and isinstance(entry.get("path"), str) and 0 < len(entry["path"]) <= 1024 and entry["path"].strip()
                and "\0" not in entry["path"] and is_sha256(entry.get("sha256")), f"invalid combat corpus entry {number}")
        game, kind, origin = entry["game"], entry["kind"], entry["origin"]
        key = kind, entry["sha256"]
        require(key not in digests, f"duplicate export digest in combat corpus entry {number}")
        digests.add(key)
        read_summary, hash_field = summaries[kind]
        result = {"entry": number, **{field: entry[field] for field in ("game", "kind", "origin", "path", "sha256")}}
        try:
            summary = read_summary(path.parent / entry["path"])
            require(summary[hash_field] == entry["sha256"], "export digest differs from manifest")
            build = summary["build_sha256"]
            require(build is None or build == builds[game], "combat export build differs from pinned title")
            result.update(status="passed" if build else "unavailable", observation=summary)
            if build is None:
                result["reason"] = "export has no executable build digest"
        except FileNotFoundError:
            result.update(status="unavailable", reason="declared export is absent")
        except (OSError, ValueError, RecursionError) as error:
            result.update(status="failed", reason=str(error)[:256])
        results.append(result)
        counts[game][origin][result["status"]] += 1

    games = {}
    for game, origins in counts.items():
        scopes = {}
        for origin, states in origins.items():
            status = "failed" if states["failed"] else "unavailable" if states["unavailable"] or not states["passed"] else "passed"
            scopes[f"{origin}_replay"] = {"status": status, "counts": dict(states)}
        games[game] = {"build_sha256": builds[game], **scopes,
                       "details": {"status": "unavailable",
                                   "reason": "requires same-session registered actions, attributed effects and explicit outcomes"},
                       "active_gameplay": {"status": "unavailable", "reason": "requires a supported same-session state/action export"}}
    statuses = {row["status"] for row in results}
    covered = {row["game"] for row in results if row["status"] == "passed"}
    status = "failed" if "failed" in statuses else "unavailable" if "unavailable" in statuses or covered != set(builds) else "passed"
    return {"format": f"{FORMAT}.combat-corpus-report", "version": 1, "status": status, "mode": "replay",
            "fresh_live_acceptance": False, "manifest_sha256": digest, "profiles_sha256": profiles_digest,
            "entries": results, "games": games}


def archived_launch_result(path):
    document, digest = read_document(path, max_bytes=1024 * 1024)
    require(isinstance(document, dict) and document.get("format") == "fdkss.game-test-launch-evidence"
            and type(document.get("version")) is int and document["version"] == 1
            and document.get("fresh_live_acceptance") is False, "invalid archived launch evidence")
    matrix, runs = document.get("matrix"), document.get("runs")
    require(isinstance(matrix, dict) and is_sha256(matrix.get("sha256")) and matrix.get("status") in ("passed", "failed")
            and isinstance(matrix.get("errors"), list) and len(matrix["errors"]) <= 32
            and all(isinstance(error, str) and len(error) <= 256 for error in matrix["errors"])
            and uint(matrix.get("errors_omitted"))
            and (matrix["status"] == "failed" or not (matrix["errors"] or matrix["errors_omitted"]))
            and isinstance(runs, list) and 0 < len(runs) <= 512, "invalid archived launch matrix summary")
    builds, profiles_digest = pinned_game_builds()
    groups = {game: [] for game in builds}
    trials, bindings = set(), set()
    for row in runs:
        require(isinstance(row, dict) and identifier(row.get("trial")) and row["trial"] not in trials
                and identifier(row.get("game")) and row["game"] in groups and identifier(row.get("scenario"))
                and row.get("receipt_status") in ("passed", "failed", "unavailable"), "invalid or duplicate archived launch trial")
        trials.add(row["trial"])
        launch = row.get("launch")
        receipt, field = row.get("receipt_sha256"), row.get("saved_field_trace_sha256")
        require(isinstance(launch, dict) and launch.get("status") in ("passed", "failed", "unavailable")
                and (receipt is None or is_sha256(receipt)) and (field is None or is_sha256(field)),
                "invalid archived launch trial evidence")
        if launch["status"] == "passed":
            require(matrix["status"] == row["receipt_status"] == "passed" and is_sha256(receipt)
                    and launch.get("build_sha256") == builds[row["game"]] and is_sha256(launch.get("identity_sha256"))
                    and type(launch.get("pid")) is int and 0 < launch["pid"] <= 0xffffffff
                    and type(launch.get("creation_filetime")) is int and 0 < launch["creation_filetime"] < 2**64,
                    "archived launch binding does not match an audited pinned trial")
            binding = launch["pid"], launch["creation_filetime"]
            require(binding not in bindings, "duplicate archived launch process binding")
            bindings.add(binding)
            launched = observation_time({"observed_at": launch.get("launch_completed_utc")})
            bound = observation_time({"observed_at": launch.get("bound_utc")})
            require(launched <= bound and (field is None or row["scenario"] == "saved-field"),
                    "archived launch or saved-field evidence has inconsistent scope")
        else:
            require(field is None and isinstance(launch.get("reason"), str) and 0 < len(launch["reason"]) <= 256
                    and (row["receipt_status"] != "failed" or launch["status"] == "failed"),
                    "unaccepted launch cannot supply checked saved-field evidence")
        groups[row["game"]].append(row)

    games = {}
    for game, trials_for_game in groups.items():
        counts = Counter(row["launch"]["status"] for row in trials_for_game)
        status = "failed" if counts["failed"] else "passed" if counts["passed"] else "unavailable"
        fields = [row["trial"] for row in trials_for_game if row.get("saved_field_trace_sha256")]
        games[game] = {"build_sha256": builds[game], "archived_launch": {"status": status, "counts": dict(counts)},
                       "archived_saved_field": {"status": "passed" if fields else "unavailable", "trials": fields},
                       "supported_launch": {"status": "unavailable", "reason": "requires a fresh supported launch receipt"},
                       "active_gameplay": {"status": "unavailable", "reason": "requires a supported same-session state/action export"},
                       "details": {"status": "unavailable", "reason": "requires linked registered actions, applied effects and encounter outcome"},
                       "loadouts": {"status": "unavailable", "reason": "requires a supported preset operation and independent before/after slot and stock exports"}}
    statuses = {row["archived_launch"]["status"] for row in games.values()}
    status = "failed" if matrix["status"] == "failed" or "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    return {"format": f"{FORMAT}.archived-launch-report", "version": 1, "status": status,
            "scope": "historical runner launch bindings and checked saved-field trace references", "fresh_live_acceptance": False,
            "evidence_sha256": digest, "profiles_sha256": profiles_digest, "matrix": matrix, "games": games, "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--trace", type=Path)
    source.add_argument("--trace-journal", type=Path, help="Check a saved structured gameplay JSONL journal")
    source.add_argument("--seal-gameplay-journal", type=Path, help="Seal a journal after every encounter matches independent expectations")
    source.add_argument("--combat-log", type=Path, help="Audit one saved CombatObservation compact JSON export")
    source.add_argument("--combat-journal-replay", type=Path, help="Verify one sealed CombatObservation replay JSONL")
    source.add_argument("--timed-hp-replay", type=Path, help="Check a sealed Kyoto player-health replay")
    source.add_argument("--quartz-export", type=Path, help="Compare one saved Sky Quartz snapshot")
    source.add_argument("--quartz-saved-comparison", type=Path, help="Check a copied-save Sky Quartz comparison export")
    source.add_argument("--quartz-route", type=Path, nargs="+", metavar="FILE",
                        help="Quartz preview, initial capture and ordered post-step captures")
    source.add_argument("--quartz-party-preflight", type=Path, help="Plan a Sky party exchange from its initial saved capture")
    source.add_argument("--quartz-party-route", type=Path, nargs="+", metavar="FILE",
                        help="Pinned Sky party preflight, initial capture and ordered post-step captures")
    source.add_argument("--daybreak-quartz-preset", type=Path, help="Check a Daybreak preset using copied tables")
    source.add_argument("--daybreak-quartz-party", type=Path, help="Check Daybreak party presets against one shared inventory")
    source.add_argument("--daybreak-quartz-suggestion", type=Path, help="Draft stock-constrained additions for Daybreak Quartz lines")
    source.add_argument("--horizon-quartz-preset", type=Path, help="Check a Horizon preset using corroborated copied Quartz tables")
    source.add_argument("--horizon-quartz-suggestion", type=Path, help="Draft stock-constrained Horizon Quartz additions")
    source.add_argument("--horizon-quartz-party", type=Path, help="Check Horizon party presets against shared stock")
    source.add_argument("--quartz-party-suggestion", type=Path, help="Draft Daybreak or Horizon party presets from shared stock")
    source.add_argument("--xipha-quartz-preflight", type=Path, help="Plan a Xipha preset route from a saved baseline snapshot")
    source.add_argument("--xipha-quartz-exchange", type=Path, help="Compare saved Daybreak or Horizon slots and stock before and after a preset")
    source.add_argument("--details-batch", type=Path, help="Manifest of expectation and trace or journal pairs for Details")
    source.add_argument("--combat-corpus", type=Path, help="Audit pinned compact and sealed combat observation exports")
    source.add_argument("--archived-launch-report", type=Path, help="Check archived launch evidence emitted by the receipt auditor")
    source.add_argument("--archived-details-replay", type=Path, help="Audit an existing projected Details replay")
    source.add_argument("--fixture-matrix", action="store_true", help="Run the packaged authored eight-title fixtures")
    parser.add_argument("--replay-sha256", help="Independently recorded digest for --archived-details-replay")
    parser.add_argument("--plan-sha256", help="Independently recorded digest for --quartz-party-route")
    parser.add_argument("--resource-timing", type=Path, help="Independent sample timestamps for --timed-hp-replay")
    parser.add_argument("--launch-receipt", type=Path, help="Independently saved process binding for a trace, journal, or Xipha exchange")
    parser.add_argument("--quartz-application", type=Path, nargs=2, metavar=("BEFORE", "AFTER"),
                        help="Independent Sky Quartz captures linked to a saved trace")
    parser.add_argument("--quartz-preset", type=Path, help="Authored Sky Quartz preset linked to --quartz-application")
    parser.add_argument("--xipha-preset", type=Path, help="Pinned indexed single or party preset for Xipha preflight or exchange")
    parser.add_argument("--xipha-operation", type=Path, help="Pinned saved operation receipt linked to --xipha-quartz-exchange")
    parser.add_argument("--quartz-party-preset", type=Path, action="append",
                        help="Authored Sky party preset for one character (repeatable)")
    parser.add_argument("--quartz-party-route-evidence", type=Path, nargs="+", metavar="FILE",
                        help="Saved party application plan and ordered intermediate captures")
    parser.add_argument("--quartz-tables", type=Path, help="Copied English table folder for Quartz checks")
    parser.add_argument("--daybreak-preset-output", type=Path, help="Write a new independently checked Daybreak preset")
    parser.add_argument("--horizon-preset-output", type=Path, help="Write a new independently checked Horizon preset")
    parser.add_argument("--horizon-japanese-item-table", type=Path, help="Pinned Japanese Horizon item table for additional description evidence")
    parser.add_argument("--quartz-party-output", type=Path, help="Write a new independently checked party preset")
    parser.add_argument("--quartz-restored", type=Path, help="Capture after returning to the initial Quartz loadout")
    parser.add_argument("--quartz-party-rollback", type=Path, nargs="*", metavar="CAPTURE",
                        help="Preview rollback or verify ordered rollback captures after a party route")
    parser.add_argument("--details-output", type=Path, help="Write a new Details replay from a trace, journal or batch")
    parser.add_argument("--journal-output", type=Path, help="Write a new sealed gameplay journal")
    args = parser.parse_args()
    try:
        standalone_tables = (args.quartz_route or args.quartz_party_route or args.daybreak_quartz_preset
                             or args.daybreak_quartz_party or args.daybreak_quartz_suggestion or args.horizon_quartz_preset
                             or args.horizon_quartz_suggestion or args.horizon_quartz_party or args.quartz_party_suggestion
                             or args.xipha_quartz_exchange or args.xipha_quartz_preflight)
        require(not standalone_tables or args.quartz_tables,
                "--quartz-tables is required for Quartz routes and catalog-based preset checks")
        require(not args.quartz_tables or standalone_tables or args.quartz_application or args.quartz_party_preflight,
                "--quartz-tables requires a Quartz route, application, party preflight, or catalog-based preset check")
        require(bool(args.daybreak_preset_output) == bool(args.daybreak_quartz_suggestion),
                "--daybreak-preset-output is required with --daybreak-quartz-suggestion")
        require(bool(args.horizon_preset_output) == bool(args.horizon_quartz_suggestion),
                "--horizon-preset-output is required with --horizon-quartz-suggestion")
        require(not args.horizon_japanese_item_table or args.horizon_quartz_preset or args.horizon_quartz_suggestion
                or args.horizon_quartz_party or args.quartz_party_suggestion or args.xipha_quartz_exchange or args.xipha_quartz_preflight,
                "--horizon-japanese-item-table requires a Horizon preset or party check or suggestion")
        require(bool(args.quartz_party_output) == bool(args.quartz_party_suggestion),
                "--quartz-party-output is required with --quartz-party-suggestion")
        require(not args.quartz_restored or args.quartz_route, "--quartz-restored requires --quartz-route")
        require(args.quartz_party_rollback is None or args.quartz_party_route,
                "--quartz-party-rollback requires --quartz-party-route")
        require(not args.details_output or args.trace or args.trace_journal or args.details_batch or args.timed_hp_replay,
                "--details-output requires a trace, journal, batch or timed HP replay")
        require(bool(args.journal_output) == bool(args.seal_gameplay_journal),
                "--journal-output is required with --seal-gameplay-journal")
        require(not args.resource_timing or args.timed_hp_replay, "--resource-timing requires --timed-hp-replay")
        require(not args.launch_receipt or args.trace or args.trace_journal or args.xipha_quartz_exchange or args.xipha_quartz_preflight,
                "--launch-receipt requires a trace, journal, Xipha preflight, or Xipha exchange")
        require(not args.quartz_application or args.trace or args.trace_journal,
                "--quartz-application requires --trace or --trace-journal")
        require(not args.quartz_preset or args.quartz_application, "Single-character Quartz presets require --quartz-application")
        require(not args.xipha_preset or args.xipha_quartz_exchange or args.xipha_quartz_preflight,
                "--xipha-preset requires Xipha preflight or exchange")
        require(not args.xipha_operation or args.xipha_quartz_exchange, "--xipha-operation requires --xipha-quartz-exchange")
        require(not args.quartz_party_preset or args.quartz_application or args.quartz_party_preflight,
                "Party presets require --quartz-application or --quartz-party-preflight")
        require(not args.quartz_party_route_evidence or args.quartz_application,
                "--quartz-party-route-evidence requires --quartz-application")
        require(bool(args.replay_sha256) == bool(args.archived_details_replay),
                "--replay-sha256 is required with --archived-details-replay")
        require(bool(args.plan_sha256) == bool(args.quartz_party_route),
                "--plan-sha256 is required with --quartz-party-route")
        if args.seal_gameplay_journal:
            require(not args.expect, "Journal seal manifests supply their own encounter expectations")
            report = seal_gameplay_journal(args.seal_gameplay_journal, args.journal_output)
            print(json.dumps(report, indent=2))
            return {"passed": 0, "failed": 1, "unavailable": 3}[report["status"]]
        if args.fixture_matrix:
            require(not args.expect, "Packaged fixtures supply their own expectations")
            report = check_fixture_matrix()
            print(json.dumps(report, indent=2))
            return 0 if report["status"] == "passed" else 1
        if args.archived_details_replay:
            require(not args.expect, "Archived Details audit uses the replay pin without --expect")
            report = audit_archived_details_replay(args.archived_details_replay, args.replay_sha256)
            print(json.dumps(report, indent=2))
            return 0 if report["status"] == "passed" else 3
        if args.archived_launch_report or args.combat_corpus:
            require(not args.expect, "archive and corpus reports use the pinned game register without --expect")
            report = archived_launch_result(args.archived_launch_report) if args.archived_launch_report else evaluate_combat_corpus(args.combat_corpus)
            print(json.dumps(report, indent=2))
            return {"passed": 0, "failed": 1, "unavailable": 3}[report["status"]]
        if args.timed_hp_replay:
            require(not args.expect, "Timed HP replay uses the independent timing receipt without --expect")
            report = evaluate_timed_hp_replay(args.timed_hp_replay, args.resource_timing, args.details_output)
            print(json.dumps(report, indent=2))
            return {"passed": 0, "failed": 1, "unavailable": 3}[report["status"]]
        if args.details_batch:
            require(args.details_output and not args.expect, "--details-batch requires --details-output and supplies its expectations")
            report = evaluate_details_batch(args.details_batch, args.details_output)
            print(json.dumps(report, indent=2))
            return {"passed": 0, "failed": 1, "unavailable": 3}[report["status"]]
        require(args.expect is not None, "--expect is required")
        expect, expect_sha = read_document(args.expect)
        trace, trace_sha = read_document(args.trace) if args.trace else (None, None)
        if args.trace_journal:
            trace, trace_sha, capture = read_trace_journal(args.trace_journal)
        require(not args.trace or isinstance(trace, dict), "trace must be a JSON object")
        receipt, receipt_sha = read_launch_receipt(args.launch_receipt) if args.launch_receipt else (None, None)
        captures = read_quartz_captures(args.quartz_application) if args.quartz_application else None
        authored = read_document(args.quartz_preset, max_bytes=65536) if args.quartz_preset else None
        party_presets = read_quartz_party_presets(args.quartz_party_preset) if args.quartz_party_preset else None
        route_evidence = read_quartz_route_evidence(args.quartz_party_route_evidence) if args.quartz_party_route_evidence else None
        if args.trace_journal:
            report = evaluate_trace_journal(expect, trace, capture, launch_receipt=receipt, quartz_captures=captures,
                                            quartz_preset=authored, quartz_party_presets=party_presets,
                                            quartz_tables=args.quartz_tables, quartz_route_evidence=route_evidence)
        elif args.combat_log:
            report = evaluate_combat_log(expect, args.combat_log)
        elif args.combat_journal_replay:
            report = evaluate_combat_journal(expect, args.combat_journal_replay)
        elif args.quartz_export:
            report = evaluate_quartz_export(expect, args.quartz_export)
        elif args.quartz_saved_comparison:
            report = evaluate_saved_quartz_comparison(expect, args.quartz_saved_comparison)
        elif args.quartz_route:
            plan, *captures = args.quartz_route
            report = evaluate_quartz_route(expect, plan, captures, args.quartz_tables, args.quartz_restored)
        elif args.quartz_party_preflight:
            report = evaluate_quartz_party_preflight(expect, args.quartz_party_preflight, args.quartz_tables, party_presets)
        elif args.quartz_party_route:
            path, *phases = args.quartz_party_route
            report = evaluate_quartz_party_route(expect, path, phases, args.quartz_tables, args.plan_sha256,
                                                rollback_paths=args.quartz_party_rollback)
        elif args.daybreak_quartz_preset:
            report = evaluate_daybreak_quartz_preset(expect, args.daybreak_quartz_preset, args.quartz_tables)
        elif args.daybreak_quartz_party:
            report = evaluate_daybreak_quartz_party(expect, args.daybreak_quartz_party, args.quartz_tables)
        elif args.daybreak_quartz_suggestion:
            report = evaluate_daybreak_quartz_suggestion(expect, args.daybreak_quartz_suggestion,
                                                         args.quartz_tables, args.daybreak_preset_output)
        elif args.horizon_quartz_preset:
            report = evaluate_horizon_quartz_preset(expect, args.horizon_quartz_preset, args.quartz_tables,
                                                   japanese_item_table=args.horizon_japanese_item_table)
        elif args.horizon_quartz_suggestion:
            report = evaluate_horizon_quartz_suggestion(expect, args.horizon_quartz_suggestion,
                                                        args.quartz_tables, args.horizon_preset_output,
                                                        japanese_item_table=args.horizon_japanese_item_table)
        elif args.horizon_quartz_party:
            report = evaluate_horizon_quartz_party(expect, args.horizon_quartz_party, args.quartz_tables,
                                                  japanese_item_table=args.horizon_japanese_item_table)
        elif args.quartz_party_suggestion:
            report = evaluate_quartz_party_suggestion(expect, args.quartz_party_suggestion, args.quartz_tables, args.quartz_party_output,
                                                      japanese_item_table=args.horizon_japanese_item_table)
        elif args.xipha_quartz_preflight:
            report = evaluate_xipha_quartz_preflight(expect, args.xipha_quartz_preflight, args.quartz_tables,
                                                    japanese_item_table=args.horizon_japanese_item_table, preset_path=args.xipha_preset,
                                                    launch_evidence=(receipt, receipt_sha) if receipt is not None else None)
        elif args.xipha_quartz_exchange:
            report = evaluate_xipha_quartz_exchange(expect, args.xipha_quartz_exchange, args.quartz_tables,
                                                   japanese_item_table=args.horizon_japanese_item_table, preset_path=args.xipha_preset,
                                                   launch_evidence=(receipt, receipt_sha) if receipt is not None else None,
                                                   operation_path=args.xipha_operation)
        else:
            report = evaluate(expect, trace, launch_receipt=receipt, quartz_captures=captures,
                              quartz_preset=authored, quartz_party_presets=party_presets, quartz_tables=args.quartz_tables,
                              quartz_route_evidence=route_evidence)
        if receipt_sha is not None:
            report["launch_receipt_sha256"] = receipt_sha
        if args.details_output and report["status"] == "passed":
            report["details_replay"] = export_details_replay(trace, report, args.details_output)
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(2, f"{error}\n")
    report.update(expectation_sha256=expect_sha, trace_sha256=trace_sha)
    print(json.dumps(report, indent=2))
    return {"passed": 0, "failed": 1, "unavailable": 3}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
