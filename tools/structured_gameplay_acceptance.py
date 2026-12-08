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
FORMAT = "fdkss.structured-gameplay"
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


def scenario_steps(expect):
    header(expect, "expectation")
    scope = expect.get("scenario_scope", "combat")
    require(scope == "combat", "gameplay QA requires combat scenario scope")
    require(not {"quartz_loadout", "quartz_application"}.intersection(expect),
            "consumer loadout expectations require the loadout verifier")
    if "gameplay_timing" in expect:
        timing = expect["gameplay_timing"]
        require(isinstance(timing, dict) and set(timing) == {"max_elapsed_ms"} and uint(timing["max_elapsed_ms"]),
                "gameplay_timing requires a nonnegative max_elapsed_ms")
    for key in ("save", "scene"):
        require(identifier(expect.get(key)), f"invalid expectation {key}")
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
    roster = combatant_roster(spec)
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
    expected = combatant_roster(spec)
    roster = combatant_roster(trace) if "combatants" in trace else {}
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


def evaluate(expect, trace=None, *, launch_receipt=None, partial_journal=False, shared_journal=False):
    steps = scenario_steps(expect)
    metadata_checks = tuple(key for key in ("ability_name", "encounter_actions", "action_triggers", "action_damage_classes", "action_resolved_damage", "combat_streams",
                                           "gameplay_timing") if key in expect)
    report = {"format": f"{FORMAT}.report", "version": 1,
              **{key: expect[key] for key in ("game", "build_sha256", "scenario")},
              "mode": None, "producer": None, "session": None, "encounter": None,
              "fresh_live_acceptance": False, "coverage": {}}
    coverage = report["coverage"]
    require(launch_receipt is None or (isinstance(trace, dict) and trace.get("mode") in LAUNCH_MODES),
            "a saved launch receipt requires a supported-launch or active-gameplay trace")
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

    def finish():
        checks = (*steps, *metadata_checks)
        required = (*checks, "game_launched") if mode == "active_gameplay" or groups["game_launched"] else checks
        statuses = {coverage[step]["status"] for step in required}
        return {**report, "status": "failed" if "failed" in statuses else
                "unavailable" if "unavailable" in statuses else "passed"}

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
    require(mode in ("fixture", "replay", "active_gameplay") and "events" not in trace and scope == "combat",
            "journal requires a fixture, replay or active-gameplay combat header")
    builds, _ = pinned_game_builds()
    require(trace["game"] in builds, "journal title is outside the pinned game register")
    require(mode == "fixture" or builds[trace["game"]] == trace["build_sha256"],
            "journal build is unpinned for its title")
    trace.update(format=f"{FORMAT}.trace", events=[])
    payload = hashlib.sha256(lines[0] + b"\n")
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
    if len(events) <= load_index and not capture["sealed"]:
        return {}
    require(len(events) > load_index and events[load_index]["kind"] == "scenario_loaded",
            "shared journal requires an initial saved scene")
    require(all(event["kind"] != "scenario_loaded" for event in events[load_index + 1:]),
            "shared journal requires one save load")
    fields = [index for index, event in enumerate(events) if event.get("kind") == "field_ready"]
    initial = events[:fields[0]] if fields else events
    require(len(initial) == load_index + 1,
            "shared journal requires a field observation before combat")
    encounters = {}
    for start, stop in zip(fields, (*fields[1:], len(events))):
        rows = events[start:stop]
        starts = [row for row in rows if row.get("kind") == "combat_started"]
        ends = [row for row in rows if row.get("kind") == "encounter_ended"]
        open_tail = stop == len(events) and not capture["sealed"]
        if not starts and not ends and open_tail and len(rows) == 1:
            continue
        require(len(starts) == 1 and rows.index(starts[0]) == 1,
                "shared journal field must be followed by a single combat start")
        encounter = starts[0].get("encounter")
        require(identifier(encounter) and encounter not in encounters, "invalid or duplicate shared journal encounter")
        require((not ends and open_tail) or
                (len(ends) == 1 and ends[0].get("encounter") == encounter and
                 rows[-1] is ends[0]),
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


def check_journal_seal_entry(root, entry, trace, window, receipt, *, shared):
    fields = {"expectation", "sha256"}
    require(isinstance(entry, dict) and entry.keys() == fields
            and is_sha256(entry["sha256"]), "journal seal scenario requires an expectation path and SHA-256")
    expectation, digest = read_document(manifest_input_path(root, entry["expectation"]))
    if digest != entry["sha256"]:
        return {"status": "failed", "reason": "expectation differs from its pin",
                "expected_sha256": entry["sha256"], "expectation_sha256": digest}
    result = {"expectation_sha256": digest}
    if window is None:
        scenario_steps(expectation)
        require(all(expectation[key] == trace[key] for key in ("game", "build_sha256", "scenario"))
                and expectation.get("scenario_scope", "combat") == "combat", "journal expectation scope differs from source")
        return {**result, "status": "unavailable", "reason": "encounter start has not been observed"}
    complete = any(row["kind"] == "encounter_ended" for row in window["events"])
    check = evaluate(expectation, window, partial_journal=not complete, shared_journal=shared, launch_receipt=receipt)
    if shared and not complete and check["status"] != "failed":
        check.update(status="unavailable", reason="encounter end has not been observed")
    return {**check, **result}


def seal_gameplay_journal(manifest_path, output):
    manifest, manifest_sha = read_document(manifest_path, max_bytes=65536)
    required = {"format", "version", "journal", "journal_sha256", "encounters"}
    require(isinstance(manifest, dict) and required <= manifest.keys() <= required | {"launch_receipt"}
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
    windows = shared_journal_encounters(trace, capture)
    unexpected = sorted(windows.keys() - entries.keys())
    checks = {encounter: check_journal_seal_entry(root, entry, trace, windows.get(encounter), receipt, shared=True)
              for encounter, entry in entries.items()}
    events = trace["events"]
    waiting_for_start = sum(row["kind"] == "field_ready" for row in events) > len(windows)
    result.update(game=trace["game"], build_sha256=trace["build_sha256"], session=trace["session"], mode=trace["mode"],
                  source_journal=capture, encounters=checks, unexpected_encounters=unexpected,
                  waiting_for_combat_start=waiting_for_start)
    statuses = {check["status"] for check in checks.values()}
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


def combatant_roster(trace):
    roster = trace.get("combatants")
    require(isinstance(roster, list) and 0 < len(roster) <= 256, "combatant roster is required")
    actors = {}
    for actor in roster:
        require(isinstance(actor, dict) and identifier(actor.get("id"))
                and display_name(actor.get("name"))
                and actor.get("team") in ("Party", "Enemy", "Other"), "invalid combatant")
        require(actor["id"] != "unknown" and actor["id"] not in actors, "reserved or duplicate combatant ID")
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


def is_sha256(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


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
                       "attributed_combat": {"status": "unavailable",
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
                       "combat": {"status": "unavailable", "reason": "requires linked registered actions, applied effects and encounter outcome"}}
    statuses = {row["archived_launch"]["status"] for row in games.values()}
    status = "failed" if matrix["status"] == "failed" or "failed" in statuses else "unavailable" if "unavailable" in statuses else "passed"
    return {"format": f"{FORMAT}.archived-launch-report", "version": 1, "status": status,
            "scope": "historical runner launch bindings and checked saved-field trace references", "fresh_live_acceptance": False,
            "evidence_sha256": digest, "profiles_sha256": profiles_digest, "matrix": matrix, "games": games, "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect", type=Path)
    parser.add_argument("--launch-receipt", type=Path)
    parser.add_argument("--journal-output", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--trace", type=Path)
    source.add_argument("--trace-journal", type=Path)
    source.add_argument("--combat-log", type=Path)
    source.add_argument("--combat-journal-replay", type=Path)
    source.add_argument("--combat-corpus", type=Path)
    source.add_argument("--archived-launch-report", type=Path)
    source.add_argument("--seal-gameplay-journal", type=Path)
    source.add_argument("--fixture-matrix", action="store_true")
    args = parser.parse_args()

    try:
        special = args.fixture_matrix or args.combat_corpus or args.archived_launch_report or args.seal_gameplay_journal
        require(bool(args.expect) != bool(special), "provide an expectation or a standalone evidence operation")
        require(bool(args.journal_output) == bool(args.seal_gameplay_journal),
                "journal sealing requires both a manifest and --journal-output")
        require(not args.launch_receipt or args.trace or args.trace_journal,
                "a launch receipt requires a trace or trace journal")
        if args.fixture_matrix:
            report = check_fixture_matrix()
        elif args.combat_corpus:
            report = evaluate_combat_corpus(args.combat_corpus)
        elif args.archived_launch_report:
            report = archived_launch_result(args.archived_launch_report)
        elif args.seal_gameplay_journal:
            report = seal_gameplay_journal(args.seal_gameplay_journal, args.journal_output)
        else:
            expect, expectation_digest = read_document(args.expect)
            receipt, receipt_digest = read_launch_receipt(args.launch_receipt) if args.launch_receipt else (None, None)
            if args.trace_journal:
                trace, digest, capture = read_trace_journal(args.trace_journal)
                report = evaluate_trace_journal(expect, trace, capture, launch_receipt=receipt)
                report["journal_sha256"] = digest
            elif args.combat_log:
                report = evaluate_combat_log(expect, args.combat_log)
            elif args.combat_journal_replay:
                report = evaluate_combat_journal(expect, args.combat_journal_replay)
            else:
                trace, trace_digest = read_document(args.trace) if args.trace else (None, None)
                report = evaluate(expect, trace, launch_receipt=receipt)
                if trace_digest:
                    report["trace_sha256"] = trace_digest
            report["expectation_sha256"] = expectation_digest
            if receipt_digest:
                report["launch_receipt_sha256"] = receipt_digest
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(report, indent=2))
    return {"passed": 0, "failed": 1, "unavailable": 3}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
