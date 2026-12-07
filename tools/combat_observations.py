"""Record and replay pinned game observations from Details research traces and FDKss journal mods."""
import argparse
from contextlib import ExitStack, contextmanager
from itertools import chain
from collections.abc import Iterator
import hashlib
from heapq import merge
import json
import os
import re
import struct
from pathlib import Path
from tempfile import NamedTemporaryFile

FORMAT = "fdkss.combat-observations"
ADAPTER = "sora2-details.probe"
SKY2 = "d8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf"
SKY1 = "4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf"
JOURNAL = "fdkss.resource-journal"
BATTLE_JOURNAL = "fdkss.battle-roster-journal"
ACTIVITY_JOURNAL = "fdkss.battle-activity-journal"
TURN_BATTLE_JOURNAL = "fdkss.turn-battle-journal"
CONDITION_JOURNAL = "fdkss.character-condition-journal"
BATTLE_WORDS = ("status_word", "level", "hp", "max_hp", "ep", "max_ep", "cp", "max_cp")
# Confirmed first status DWORDs in the original Details party snapshot and both
# English table readers. Numeric ranges and roster positions do not extend this map.
SKY2_PARTY_LABELS = {
    0: ("Estelle", "chr5000p"), 2: ("Scherazard", "chr5002p"),
    5: ("Agate", "chr0005p"), 6: ("Tita", "chr5006p"),
}
PARTY_LABEL_EVIDENCE = {
    "status_snapshot_sha256": "cb561d6b11dc309398917253a50829d84de500894e92c62947980b6f8ac23386",
    "party_matches_sha256": "e56d6080417cc230c1d14c7b1310115f01a73a05e5a7fa0b3b982b084361ceff",
    "english_name_table_sha256": "6101d18a87112e351c2ba1009933cc77b660630a0497c33d9119a81a9916c548",
    "english_status_table_sha256": "71c3f47d5a2393d5efac262bd4db1da2283bef55dbb85169d54a118c213a0822",
}
PLAYER_JOURNAL = "fdkss.player-resource-journal"
NORDICS_JOURNAL = "fdkss.nordics-health-journal"
NORDICS_PARTY_JOURNAL = "fdkss.nordics-party-health-journal"
SELECTED_HEALTH_JOURNAL = "fdkss.selected-health-journal"
YSX = "224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246"
YSXPN = "34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e"
HORIZON = "d9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b"
DAYBREAK1 = "089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a"
DAYBREAK2 = "2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27"
INTEGER_HEALTH_BUILDS = (HORIZON, DAYBREAK1, DAYBREAK2)
TURN_BATTLE_BUILDS = (HORIZON, DAYBREAK1, DAYBREAK2)
BUILDS = {SKY1: "sky1", SKY2: "sky2", YSX: "ysx", YSXPN: "ysxpn", HORIZON: "horizon",
          DAYBREAK1: "daybreak1", DAYBREAK2: "daybreak2"}
MAX_LINE = 4 * 1024 * 1024


def objects(stream):
    while line := stream.readline(MAX_LINE + 1):
        if len(line) > MAX_LINE:
            raise ValueError("Observation exceeds line limit")
        value = json.loads(line.decode("utf-8-sig"))
        if not isinstance(value, dict):
            raise ValueError("Expected one object per line")
        yield value


def encode(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n").encode()


@contextmanager
def output_file(path):
    # Publish only a finished file. Linking refuses a racing or existing destination.
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            yield stream
            stream.close()
            os.link(tmp, path)
        finally:
            stream.close()
            tmp.unlink()


def identity(record):
    if (record.get("kind") != "executable" or
            str(record.get("sha256")).lower() != SKY2):
        raise ValueError("Expected the pinned Sky2 executable observation")


def observation(record):
    if not isinstance(record, dict) or not isinstance(record.get("kind"), str) or not isinstance(record.get("at"), str):
        raise ValueError("Expected a timestamped probe observation")


def probe_rows(rows):
    for index, raw in enumerate(rows):
        observation(raw)
        if not index:
            identity(raw)
        elif raw["kind"] == "executable":
            raise ValueError("Multiple executable observations in one session")
        yield raw


def journal_rows(rows, build):
    cursor = 0
    first = next(rows, None)
    if (not first or first.get("kind") != "start" or first.get("format") != JOURNAL or
            type(first.get("version")) is not int or first["version"] != 1 or
            first.get("build_sha256", "").lower() != build or
            ("at_unix" in first and type(first["at_unix"]) is not int)):
        raise ValueError("Invalid resource journal start")
    yield first
    for row in rows:
        kind = row.get("kind")
        if kind == "stop":
            if type(row.get("sequence")) is not int or row["sequence"] != cursor or next(rows, None) is not None:
                raise ValueError("Resource journal stop differs from recorded sequence")
            yield row
            return
        if kind == "gap":
            if (type(row.get("after_sequence")) is not int or row["after_sequence"] != cursor or
                    type(row.get("count")) is not int or row["count"] <= 0):
                raise ValueError("Invalid journal loss interval")
            cursor += row["count"]
        elif kind == "resource":
            cursor += 1
            validate_setter_row(row, cursor)
        else:
            raise ValueError("Unexpected record in resource journal")
        yield row
    raise ValueError("Incomplete resource journal")


def validate_setter_row(row, cursor):
    if not isinstance(row, dict) or row.get("kind") != "resource":
        raise ValueError("Expected resource setter observation")
    if (type(row.get("sequence")) is not int or row["sequence"] != cursor or
            row.get("resource") not in ("hp", "ep", "cp") or row.get("operation") not in ("set", "add") or
            any(type(row.get(k)) is not int for k in ("request","before","maximum","at_unix","level","status_word")) or
            not 0 <= row["before"] <= row["maximum"] <= 0x7fffffff or
            not -0x80000000 <= row["request"] <= 0x7fffffff or
            type(row.get("post_copy_failed")) is not bool):
        raise ValueError("Invalid resource journal observation")
    if row["post_copy_failed"]:
        if "after" not in row or "after_maximum" not in row or row["after"] is not None or row["after_maximum"] is not None:
            raise ValueError("Failed post-copy reported a value")
    elif (type(row.get("after")) is not int or type(row.get("after_maximum")) is not int or
          not 0 <= row["after"] <= row["after_maximum"] <= 0x7fffffff):
        raise ValueError("Invalid resource result")
    if any(key.startswith("roster_") for key in row):
        validate_membership(row)


def validate_membership(row):
    fields = ("roster_state", "roster_count", "roster_matches", "roster_index")
    if not all(key in row for key in fields):
        raise ValueError("Incomplete resource roster observation")
    state, size, matches, index = (row[key] for key in fields)
    if state in ("absent", "unavailable"):
        valid = size is None and matches is None and index is None
    else:
        valid = (type(size) is int and type(matches) is int and 0 <= matches <= size <= 70 and
                 ((state == "unique" and matches == 1 and type(index) is int and 0 <= index < size) or
                  (state == "ambiguous" and matches > 1 and index is None) or
                  (state == "unlisted" and matches == 0 and index is None)))
    if not valid or (row["post_copy_failed"] and state != "unavailable"):
        raise ValueError("Invalid resource roster observation")


def sample_rows(rows, build, adapter, states):
    first = next(rows, {})
    if (first.get("kind") != "start" or first.get("format") != adapter or
            type(first.get("version")) is not int or first["version"] != 1 or
            str(first.get("build_sha256")).lower() != build):
        raise ValueError("Invalid sample journal start")
    yield first
    sequence = 0
    for row in rows:
        if row.get("kind") == "stop":
            if type(row.get("sequence")) is not int or row["sequence"] != sequence or next(rows,None) is not None:
                raise ValueError("Invalid sample journal stop")
            yield row
            return
        sequence += 1
        if (row.get("kind") != "sample" or type(row.get("sequence")) is not int or row["sequence"] != sequence or
                type(row.get("at_unix")) is not int or row.get("state") not in states):
            raise ValueError("Invalid journal sample")
        yield row
    raise ValueError("Incomplete sample journal")


def battle_sample_rows(rows, build):
    for row in sample_rows(rows, build, BATTLE_JOURNAL, ("empty", "populated", "unavailable", "read_failed")):
        if row["kind"] == "sample":
            records = row.get("records")
            if row["state"] in ("empty", "populated"):
                if (not isinstance(records, list) or len(records) > 70 or
                        bool(records) != (row["state"] == "populated")):
                    raise ValueError("Battle roster state and row count differ")
                for words in records:
                    if (not isinstance(words, list) or len(words) != len(BATTLE_WORDS) or
                            any(type(n) is not int or not 0 <= n <= 0xffffffff for n in words) or
                            any(not words[i] <= words[i+1] <= 0x7fffffff for i in (2, 4, 6))):
                        raise ValueError("Invalid battle roster words or resource range")
            elif "records" in row:
                raise ValueError("Unavailable battle roster contains records")
        yield row


def validate_battle_activity(value):
    if value is None:
        return
    if (not isinstance(value, dict) or type(value.get("active")) is not bool or
            type(value.get("roster_count")) is not int or not 0 <= value["roster_count"] <= 70 or
            value.get("atomic") is not False):
        raise ValueError("Invalid battle activity sample")
    keys = {"active", "roster_count", "atomic"}
    if value["active"]:
        keys.add("raw_flags")
        flags = value.get("raw_flags")
        if type(flags) is not int or not 0 <= flags <= 0xffffffff:
            raise ValueError("Invalid active battle flags")
    if set(value) != keys:
        raise ValueError("Unexpected battle activity fields")


def validate_turn_battle(value):
    if value is None:
        return
    if (not isinstance(value, dict) or set(value) != {"active", "atomic"} or
            type(value["active"]) is not bool or value["atomic"] is not False):
        raise ValueError("Invalid turn battle sample")


def battle_state_rows(rows, build, journal, builds, validate):
    first = next(rows, {})
    if (first.get("kind") != "start" or first.get("format") != journal or
            type(first.get("version")) is not int or first["version"] != 1 or
            build not in builds or str(first.get("build_sha256")).lower() != build or
            type(first.get("at_unix")) is not int or type(first.get("sequence")) is not int or first["sequence"] != 1):
        raise ValueError("Invalid battle activity journal start")
    yield first
    initial, interrupted = True, False
    for sequence, row in enumerate(rows, 2):
        if type(row.get("sequence")) is not int or row["sequence"] != sequence or type(row.get("at_unix")) is not int:
            raise ValueError("Invalid battle activity journal sequence or time")
        kind = row.get("kind")
        if kind == "stop":
            if next(rows, None) is not None:
                raise ValueError("Data follows battle activity journal stop")
            yield row
            return
        if kind == "gap":
            reason = row.get("reason")
            if interrupted or not isinstance(reason, str) or not 1 <= len(reason) <= 4096:
                raise ValueError("Invalid battle activity interruption")
            initial, interrupted = True, True
        elif kind == "sample":
            if row.get("initial") is not initial or "value" not in row:
                raise ValueError("Invalid battle activity baseline")
            validate(row["value"])
            initial, interrupted = False, False
        else:
            raise ValueError("Unexpected battle activity journal row")
        yield row
    raise ValueError("Incomplete battle activity journal")


def battle_activity_rows(rows, build):
    return battle_state_rows(rows, build, ACTIVITY_JOURNAL, (SKY1, SKY2), validate_battle_activity)


def turn_battle_rows(rows, build):
    return battle_state_rows(rows, build, TURN_BATTLE_JOURNAL, TURN_BATTLE_BUILDS, validate_turn_battle)


PLAYER_STATES = ("present","unavailable","transition","read_failed")


def player_values(row, scope, last_present):
    """Validate a copied sample; a reader joining midstream has no previous scope."""
    keys = ("hp","max_hp","ep","max_ep","cp","max_cp")
    if row["state"] == "present":
        current = row.get("scope")
        if (type(current) is not int or current < 1 or
                (scope is not None and current not in ((scope,scope+1) if last_present else (scope+1,))) or
                any(type(row.get(k)) is not int for k in keys) or
                any(not 0 <= row[k] <= row["max_"+k] <= 0x7fffffff for k in ("hp","ep","cp"))):
            raise ValueError("Invalid player resource values or scope")
        return current
    if row["state"] not in PLAYER_STATES or any(k in row for k in ("scope",*keys)):
        raise ValueError("Invalid or unavailable player sample")
    return scope


def player_sample_rows(rows, build):
    scope, last_present = 0, False
    for row in sample_rows(rows, build, PLAYER_JOURNAL, PLAYER_STATES):
        if row["kind"] == "sample":
            scope = player_values(row,scope,last_present)
            last_present = row["state"] == "present"
        yield row


def condition_sample_rows(rows, build):
    failed = False
    for row in sample_rows(rows, build, CONDITION_JOURNAL, ("empty", "populated", "unavailable", "read_failed")):
        if row["kind"] == "start" and row.get("selection") not in ("current_player", "selected_actor"):
            raise ValueError("Invalid condition journal selection")
        if row["kind"] == "sample":
            if failed:
                raise ValueError("Condition selection continued after terminal read failure")
            state = row["state"]
            if state in ("empty", "populated"):
                records = row.get("records")
                if (not isinstance(records, list) or len(records)>128 or bool(records)!=(state=="populated") or
                        any(not isinstance(raw, str) or not re.fullmatch("[0-9a-f]{144}", raw) for raw in records)):
                    raise ValueError("Invalid ordered condition records")
            elif "records" in row:
                raise ValueError("Unavailable condition storage contains records")
            failed = state=="read_failed"
        yield row


def nordics_sample_rows(rows, build, adapter=NORDICS_JOURNAL):
    fields = ("stored_name_hex", "stored_name_hash", "scene_count", "hp_le", "max_hp_le", "character_id", "party_row")
    for row in sample_rows(rows, build, adapter, ("present", "absent", "interrupted")):
        if adapter == NORDICS_PARTY_JOURNAL and row["kind"] == "sample":
            if type(row.get("member_id")) is not int or row["member_id"] not in (1, 2):
                raise ValueError("Invalid queried Nordics party ID")
            if row["state"] == "present":
                if row.get("character_id") != row["member_id"] or type(row.get("controlled")) is not bool:
                    raise ValueError("Invalid party member identity or control state")
            elif "controlled" in row:
                raise ValueError("Absent or interrupted party sample contains control state")
        if row["kind"] == "sample" and row["state"] == "present":
            name = row.get("stored_name_hex")
            if (not isinstance(name, str) or not re.fullmatch(r"(?:[0-9a-f]{2}){0,31}", name) or
                    0 in bytes.fromhex(name) or type(row.get("stored_name_hash")) is not int or
                    not 0 <= row["stored_name_hash"] <= 0xffffffff or type(row.get("scene_count")) is not int or
                    not 1 <= row["scene_count"] <= 128):
                raise ValueError("Invalid selected character identity")
            if "party_row" in row or "character_id" in row:
                if (type(row.get("character_id")) is not int or row["character_id"] not in (1, 2) or
                        type(row.get("party_row")) is not int or not 0 <= row["party_row"] < 3):
                    raise ValueError("Invalid selected party row or character ID")
            if "scene_kind" in row or "scene_hex" in row:
                bound = {"path": 255, "name": 31}.get(row.get("scene_kind"), 0)
                scene = row.get("scene_hex")
                if (not isinstance(scene, str) or not 2 <= len(scene) <= 2 * bound or
                        not re.fullmatch(r"(?:[0-9a-f]{2})+", scene) or
                        any(c < 32 or c > 126 for c in bytes.fromhex(scene))):
                    raise ValueError("Invalid selected character Scene")
            for key in ("hp_le", "max_hp_le"):
                word = row.get(key)
                if not isinstance(word, str) or not re.fullmatch("[0-9a-f]{8}", word):
                    raise ValueError("Invalid float32 health bytes")
                bits = int.from_bytes(bytes.fromhex(word), "little")
                if bits >= 0x7f800000 and bits != 0x80000000:
                    raise ValueError("Invalid health value")
        elif row["kind"] == "sample" and any(k in row for k in (*fields, "scene_hex", "scene_kind")):
            raise ValueError("Absent or interrupted sample contains character data")
        yield row


def selected_health_rows(rows, build):
    encoding = "i32-le" if build in INTEGER_HEALTH_BUILDS else "f32-le"
    baseline = True
    copied = {"stored_name_hex", "scene_count", "scene_kind", "scene_hex", "encoding", "hp_le", "max_hp_le"}
    sample_fields = {"kind", "sequence", "at_unix", "state"}
    if encoding == "f32-le":
        copied.add("stored_name_hash")
    for row in sample_rows(rows, build, SELECTED_HEALTH_JOURNAL, ("present", "absent", "interrupted")):
        if row["kind"] == "start" and row.get("encoding") != encoding:
            raise ValueError("Selected health journal encoding differs from its build")
        if row["kind"] != "sample":
            yield row
            continue
        state = row["state"]
        if state == "interrupted":
            if set(row) != sample_fields:
                raise ValueError("Interrupted health sample contains copied data")
            baseline = True
        else:
            expected = sample_fields | {"initial"}
            if state == "present":
                expected |= copied
            if set(row) != expected or type(row.get("initial")) is not bool or (baseline and not row["initial"]):
                raise ValueError("Invalid selected health sample or baseline")
            baseline = False
        if state == "present":
            name, scene = row["stored_name_hex"], row["scene_hex"]
            bound = {"name": 31, "path": 255}.get(row["scene_kind"], 0) if isinstance(row["scene_kind"], str) else 0
            if (row["encoding"] != encoding or type(row["scene_count"]) is not int or not 1 <= row["scene_count"] <= 128 or
                    not isinstance(name, str) or not re.fullmatch(r"(?:[0-9a-f]{2}){0,31}", name) or 0 in bytes.fromhex(name) or
                    not isinstance(scene, str) or not 2 <= len(scene) <= 2 * bound or
                    not re.fullmatch(r"(?:[0-9a-f]{2})+", scene) or any(not 32 <= c <= 126 for c in bytes.fromhex(scene))):
                raise ValueError("Invalid selected health identity")
            if encoding == "f32-le" and (type(row["stored_name_hash"]) is not int or not 0 <= row["stored_name_hash"] <= 0xffffffff):
                raise ValueError("Invalid selected health name hash")
            for key in ("hp_le", "max_hp_le"):
                word = row[key]
                if not isinstance(word, str) or not re.fullmatch("[0-9a-f]{8}", word):
                    raise ValueError("Invalid selected health bytes")
                bits = int.from_bytes(bytes.fromhex(word), "little")
                if (encoding == "i32-le" and bits > 0x7fffffff or
                        encoding == "f32-le" and bits >= 0x7f800000 and bits != 0x80000000):
                    raise ValueError("Invalid selected health value")
        yield row


# A journal's mod name, parser and supported builds travel together on capture and replay.
JOURNALS = {
    JOURNAL: (b"[ResourceJournal] {", journal_rows, (SKY1, SKY2)),
    BATTLE_JOURNAL: (b"[BattleRosterJournal] {", battle_sample_rows, (SKY1, SKY2)),
    ACTIVITY_JOURNAL: (b"[BattleActivityJournal] {", battle_activity_rows, (SKY1, SKY2)),
    TURN_BATTLE_JOURNAL: (b"[TurnBattleJournal] {", turn_battle_rows, TURN_BATTLE_BUILDS),
    CONDITION_JOURNAL: (b"[ConditionJournal] {", condition_sample_rows, (SKY1, SKY2)),
    PLAYER_JOURNAL: (b"[PlayerResourceJournal] {", player_sample_rows, (SKY1, SKY2, HORIZON, DAYBREAK1, DAYBREAK2)),
    NORDICS_JOURNAL: (b"[NordicsHealthJournal] {", nordics_sample_rows, (YSX, YSXPN)),
    NORDICS_PARTY_JOURNAL: (b"[NordicsParty] {", lambda rows, build: nordics_sample_rows(rows, build, NORDICS_PARTY_JOURNAL), (YSX, YSXPN)),
    SELECTED_HEALTH_JOURNAL: (b"[SelectedHealthJournal] {", selected_health_rows, (*INTEGER_HEALTH_BUILDS, YSX, YSXPN)),
}


def journal_entries(stream, recording, prefix, *, decode=json.loads):
    current = line_number = attachment = 0
    while line := stream.readline(MAX_LINE + 1):
        line_number += 1
        if len(line) > MAX_LINE:
            raise ValueError("Runtime log line exceeds limit")
        if line_number == 1:
            line = line.removeprefix(b"\xef\xbb\xbf")
        if line.startswith(b"[FDKss] Attached;"):
            attachment = line_number
        if line.startswith(prefix):
            row = decode(line[len(prefix)-1:])
            if not isinstance(row, dict):
                raise ValueError("Expected a journal object")
            if row.get("kind") == "start":
                if current == recording:
                    raise ValueError("Journal restarted before stop")
                current += 1
            if current == recording:
                yield line_number, attachment, row
                if row.get("kind") == "stop":
                    return


def log_rows(stream, recording, prefix=b"[ResourceJournal] {", *, decode=json.loads):
    attachment = None
    for _, current, row in journal_entries(stream, recording, prefix, decode=decode):
        if attachment is None:
            attachment = current
        if current != attachment:
            raise ValueError("Journal crosses an FDKss attachment")
        yield row


def check_session_name(session):
    if not isinstance(session, str) or not 1 <= len(session.strip()) <= 256 or len(session) > 256:
        raise ValueError("Session identity must contain 1..256 characters")


def record_trace(source, output, session, journal_number=None, player_samples=None, nordics_health=None, battle_roster=None,
                 character_conditions=None, nordics_party=None, battle_activity=None, selected_health=None, turn_battle=None):
    check_session_name(session)
    with source.open("rb") as stream, output_file(output) as dest:
        selected = [(adapter, number) for adapter, number in
                    ((JOURNAL, journal_number), (PLAYER_JOURNAL, player_samples), (NORDICS_JOURNAL, nordics_health),
                     (BATTLE_JOURNAL, battle_roster), (CONDITION_JOURNAL, character_conditions),
                     (NORDICS_PARTY_JOURNAL, nordics_party), (ACTIVITY_JOURNAL, battle_activity),
                     (SELECTED_HEALTH_JOURNAL, selected_health), (TURN_BATTLE_JOURNAL, turn_battle))
                    if number is not None]
        if len(selected) > 1:
            raise ValueError("Select one journal adapter")
        if not selected:
            rows = probe_rows(objects(stream))
            build, adapter = SKY2, ADAPTER
        else:
            adapter, number = selected[0]
            if type(number) is not int or number < 1:
                raise ValueError("Journal number must be positive")
            prefix, validate, builds = JOURNALS[adapter]
            journal = log_rows(stream, number, prefix)
            first = next(journal, {})
            build = str(first.get("build_sha256", "")).lower()
            if build not in builds:
                raise ValueError("Missing or unsupported resource journal")
            rows = validate(chain((first,), journal), build)
        header = dict(format=FORMAT, version=1, game=BUILDS[build], build_sha256=build,
                      session=session, adapter=adapter)
        if adapter == ADAPTER:
            header["trace_name"] = source.name
        digest = hashlib.sha256(encode(header))
        dest.write(encode(header))
        sequence = 0
        for sequence, raw in enumerate(rows, 1):
            packet = encode(dict(sequence=sequence, raw=raw))
            if len(packet) > MAX_LINE:
                raise ValueError("Encoded observation exceeds line limit")
            digest.update(packet)
            dest.write(packet)
        if not sequence:
            raise ValueError("Empty observation stream")
        dest.write(encode(dict(records=sequence, sha256=digest.hexdigest())))


def read_recording(stream, *, verified_footer=None):
    rows = objects(stream)
    header = next(rows, {})
    if (header.get("format") != FORMAT or type(header.get("version")) is not int or
            header["version"] != 1 or header.get("adapter") not in (ADAPTER, *JOURNALS) or
            header.get("build_sha256") not in BUILDS or BUILDS[header["build_sha256"]] != header.get("game") or
            (header["adapter"] == ADAPTER and header["game"] != "sky2") or
            (header["adapter"] in JOURNALS and header["build_sha256"] not in JOURNALS[header["adapter"]][2]) or
            not isinstance(header.get("session"), str) or not header["session"].strip() or len(header["session"]) > 256):
        raise ValueError("Unsupported observation log header")
    def packets() -> Iterator[dict]:
        digest = hashlib.sha256(encode(header))
        count = 0
        for row in rows:
            if "records" in row:
                if (count == 0 or type(row["records"]) is not int or
                        row != dict(records=count, sha256=digest.hexdigest()) or next(rows, None) is not None):
                    raise ValueError("Invalid recording footer")
                if verified_footer is not None:
                    verified_footer.update(row)
                return
            count += 1
            if type(row.get("sequence")) is not int or row["sequence"] != count:
                raise ValueError("Missing or unordered observation")
            digest.update(encode(row))
            yield row["raw"]
        raise ValueError("Incomplete recording")

    raw_rows = packets()
    if header["adapter"] == ADAPTER:
        checked = probe_rows(raw_rows)
    else:
        _, validate, _ = JOURNALS[header["adapter"]]
        checked = validate(raw_rows, header["build_sha256"])
    return header, checked


def replay_trace(source, output):
    with source.open("rb") as stream, output_file(output) as dest:
        _, rows = read_recording(stream)
        for raw in rows:
            dest.write(encode(raw))


def resource_values(resource, operation, before, maximum, request, after, after_maximum, evidence):
    return dict(resource=resource, operation=operation, before=before, maximum_before=maximum,
                request=request, after=after, maximum_after=after_maximum,
                observed_delta=None if before is None or after is None else after-before, evidence=evidence)


def condition_records(records):
    if records is None:
        return None
    return [dict(index=i,raw_key=int.from_bytes(bytes.fromhex(record[:8]),"little"),raw_hex=record)
            for i,record in enumerate(records)]


SKY2_CONDITION_SITES = {
    "ConditionRequestEntry":"0x7f750", "ConditionInsertReturnSite":"0x7fd63",
    "ConditionRemoveEntry":"0x80730", "ConditionRemoveReturnSite":"0x80780",
}


def probe_condition_array(raw):
    name = raw.get("name")
    if raw.get("kind") != "hit" or not isinstance(name, str) or name not in SKY2_CONDITION_SITES:
        return None
    if SKY2_CONDITION_SITES[name] != raw.get("rva"):
        return None
    count,limit,requested = (raw.get("condition_vector_"+key) for key in ("count_raw","limit","requested_records"))
    data = raw.get("condition_vector_raw")
    if (type(count) is int and type(limit) is int and type(requested) is int and
            0<=count==requested<=limit<=128 and raw.get("condition_vector_invalid") is False and
            raw.get("condition_vector_truncated") is False):
        if count==0 and data in ("",None):
            return dict(state="empty",records=[])
        if (isinstance(data,str) and len(data)==count*144 and re.fullmatch("[0-9a-fA-F]+",data)):
            return dict(state="populated",records=condition_records([data[i:i+144].lower() for i in range(0,len(data),144)]))
    return dict(state="incomplete",records=None)


class PartyHealthChanges:
    def __init__(self):
        self.scene = None
        self.members = {}

    def predecessor(self, row):
        raw = row["raw"]
        member = raw["member_id"]
        previous = self.members.pop(member, None)
        scene = (raw.get("scene_kind"), raw.get("scene_hex"))
        if raw["state"] != "present" or scene[0] is None:
            return None
        if self.scene != scene:
            self.members.clear()
            self.scene = scene
            previous = None
        identity = (raw["party_row"], raw["stored_name_hash"], raw["stored_name_hex"])
        values = row["values"]
        self.members[member] = (identity, raw["sequence"], values)
        if previous is None or previous[0] != identity:
            return None
        return previous[1], previous[2]

    def observe(self, row, *, include_unchanged=False):
        previous = self.predecessor(row)
        if previous is None:
            return None
        values = row["values"]
        if not include_unchanged and previous[1] == values:
            return None
        sequence, before = previous
        return dict(from_sample=sequence, hp_delta=values["hp"]-before["hp"],
                    max_hp_delta=values["max_hp"]-before["max_hp"])


def timeline_row(adapter, sequence, raw):
    row = dict(sequence=sequence, raw=raw, encounter=None, source=None, target=None, action=None)
    kind = raw["kind"]
    if adapter in (ACTIVITY_JOURNAL, TURN_BATTLE_JOURNAL):
        field = "battle_activity" if adapter == ACTIVITY_JOURNAL else "turn_battle"
        row["kind"] = {"start":"recording_start", "stop":"recording_stop", "sample":field+"_sample",
                       "gap":field+"_gap"}[kind]
        row["time"] = {"unix_seconds":raw["at_unix"]}
        if kind == "sample":
            row["initial"] = raw["initial"]
            row[field] = raw["value"]
        if kind == "gap":
            row["reason"] = raw["reason"]
        return row
    if adapter == CONDITION_JOURNAL:
        row["kind"] = {"start":"recording_start", "stop":"recording_stop", "sample":"character_condition_sample"}[kind]
        row["time"] = {"unix_seconds":raw["at_unix"]} if kind=="sample" else None
        if kind=="sample":
            row["conditions"] = dict(state=raw["state"],records=condition_records(raw.get("records")))
        return row
    if adapter == BATTLE_JOURNAL:
        row["kind"] = {"start":"recording_start", "stop":"recording_stop", "sample":"battle_roster_sample"}[kind]
        row["time"] = {"unix_seconds":raw["at_unix"]} if kind == "sample" else None
        if kind == "sample":
            row["state"] = raw["state"]
            row["records"] = ([dict(index=index, **dict(zip(BATTLE_WORDS, words)))
                               for index, words in enumerate(raw["records"])] if "records" in raw else None)
        return row
    if adapter in (NORDICS_JOURNAL, NORDICS_PARTY_JOURNAL, SELECTED_HEALTH_JOURNAL):
        sample = "party_health_sample" if adapter == NORDICS_PARTY_JOURNAL else "selected_health_sample"
        row["kind"] = {"start":"recording_start", "stop":"recording_stop", "sample":sample}[kind]
        row["time"] = {"unix_seconds":raw["at_unix"]} if kind == "sample" else None
        if kind == "sample":
            row["state"] = raw["state"]
            row["values"] = None
            if adapter == SELECTED_HEALTH_JOURNAL:
                row["initial"] = raw.get("initial")
            if adapter == NORDICS_PARTY_JOURNAL:
                row["member_id"] = raw["member_id"]
            if raw["state"] == "present":
                layout = "<i" if adapter == SELECTED_HEALTH_JOURNAL and raw["encoding"] == "i32-le" else "<f"
                row["values"] = {key:struct.unpack(layout, bytes.fromhex(raw[word]))[0]
                                 for key, word in (("hp", "hp_le"), ("max_hp", "max_hp_le"))}
                if adapter == NORDICS_PARTY_JOURNAL:
                    row["party_member"] = {key:raw[key] for key in ("character_id", "party_row", "controlled")}
                elif "character_id" in raw:
                    row["selected_party_member"] = {key:raw[key] for key in ("character_id", "party_row")}
        return row
    if adapter == PLAYER_JOURNAL:
        row["kind"] = {"start":"recording_start","stop":"recording_stop","sample":"player_resource_sample"}[kind]
        row["time"] = {"unix_seconds":raw["at_unix"]} if kind == "sample" else None
        if kind == "sample":
            row["state"] = raw["state"]
            row["scope"] = raw.get("scope")
            row["values"] = ({k:raw[k] for k in ("hp","max_hp","ep","max_ep","cp","max_cp")}
                             if raw["state"] == "present" else None)
        return row
    if adapter == JOURNAL:
        row["kind"] = {"start":"recording_start", "stop":"recording_stop", "gap":"gap",
                       "resource":"resource_write"}[kind]
        row["time"] = dict(unix_seconds=raw["at_unix"]) if kind=="resource" else None
        if kind == "gap":
            row["missed"] = raw["count"]
        if kind == "resource":
            row["values"] = resource_values(raw["resource"], raw["operation"], raw["before"], raw["maximum"],
                                            raw["request"], raw["after"], raw["after_maximum"],
                                            "post_copy_failed" if raw["post_copy_failed"] else "original_setter_post")
            if "roster_state" in raw:
                row["roster"] = {k:raw["roster_"+k] for k in ("state","count","matches","index")}
        return row
    row.update(kind="probe_observation", time={"probe":raw["at"]})
    if kind != "hit":
        return row
    # These are distinct research probes. A setter request has no observed
    # post-write value even when clamping it would predict the expected result.
    if raw.get("name") == "HpSet":
        before, maximum, request = (raw.get(key) for key in ("hp_before","hp_max","requested_hp"))
        if (type(before) is int and type(maximum) is int and 0 <= before <= maximum <= 0x7fffffff
                and type(request) is int and -0x80000000 <= request <= 0x7fffffff):
            row.update(kind="resource_write", values=resource_values("hp","set",before,maximum,request,None,None,
                                                                     "probe_setter_entry"))
    elif raw.get("name") == "AgateHp":
        before, after = raw.get("before"), raw.get("after")
        if all(type(n) is int and 0 <= n <= 0x7fffffff for n in (before, after)):
            row.update(kind="resource_write", values=resource_values("hp",None,before,None,None,after,None,
                                                                     "probe_watched_write"))
    return row


def party_label(status_word):
    match = SKY2_PARTY_LABELS.get(status_word)
    return dict(name=match[0], status_unit_key=match[1]) if match else None


def probe_battle_activity(raw):
    sites = {"0xc35ad": (0, 1), "0xc4aa4": (1, 1), "0xc5753": (1, 0)}
    rva = raw.get("rva")
    if raw.get("kind") != "hit" or raw.get("name") != "BattleModeWrite" or not isinstance(rva, str) or rva not in sites:
        return None
    pointer_fields = ("rip", "pointer_root_slot", "pointer_root_at_arm", "pointer_root_now",
                      "address", "mode_root_2ce0_ptr", "mode_roster_ptr")
    if any(not isinstance(raw.get(key), str) or not re.fullmatch(r"0x[0-9a-f]{1,16}", raw[key])
           for key in pointer_fields):
        return None
    rip, slot, armed, root, watched, field_address, roster = (int(raw[key], 16) for key in pointer_fields)
    if (root != armed or root < 0x10000 or root > 0x7fffffffffff or root % 8 or
            rip - int(rva, 16) + 0xc5d768 != slot or watched != root + 0x2d30 or
            field_address != root + 0x2ce0 or roster != root + 0x2218 or raw.get("pointer_offset") != "0x2d30"):
        return None
    count, data = raw.get("mode_roster_count_raw"), raw.get("mode_root_2ce0_raw")
    if (type(count) is not int or not 0 <= count <= 70 or raw.get("mode_roster_truncated") is not False or
            not isinstance(data, str) or not re.fullmatch(r"[0-9a-f]{256}", data)):
        return None
    fields = bytes.fromhex(data)
    before, after = sites[rva]
    if (any(type(raw.get(key)) is not int for key in ("before", "after", "low_byte_after")) or
            (raw["before"], raw["after"], raw["low_byte_after"], fields[0x50]) != (before, after, after, after)):
        return None
    value = dict(active=bool(after), roster_count=count, atomic=False)
    if value["active"]:
        value["raw_flags"] = struct.unpack_from("<I", fields, 0xc)[0]
    return value


def export_timeline(source, output, *, party_labels=False, condition_arrays=False, condition_counters=False,
                    details_actions=None, probe_activity=False):
    with source.open("rb") as stream, output_file(output) as dest:
        header, rows = read_recording(stream)
        timeline = dict(header, format="fdkss.combat-timeline", version=1)
        projection = None
        if details_actions is not None:
            from details_action_ledger import load_details_actions
            if header["adapter"] != ADAPTER or header["build_sha256"] != SKY2:
                raise ValueError("Details action projection requires a pinned Sky2 probe recording")
            projection = load_details_actions(*details_actions, MAX_LINE)
            timeline["details_actions"] = projection.metadata
        if condition_counters:
            if header["build_sha256"] != SKY2 or header["adapter"] not in (ADAPTER, CONDITION_JOURNAL):
                raise ValueError("Condition counters require a pinned Sky2 condition journal or probe recording")
            condition_arrays = header["adapter"] == ADAPTER or condition_arrays
            timeline["condition_counters"] = "fdkss.sky2-condition-counter.v1"
        if condition_arrays:
            if header["adapter"]!=ADAPTER or header["build_sha256"]!=SKY2:
                raise ValueError("Details condition arrays require the pinned Sky2 probe adapter")
            timeline["condition_arrays"] = "fdkss.sky2-probe-condition-arrays.v1"
        if probe_activity:
            if header["adapter"] != ADAPTER or header["build_sha256"] != SKY2:
                raise ValueError("Archived battle activity requires the pinned Sky2 probe adapter")
            timeline["battle_activity_evidence"] = "fdkss.sky2-probe-battle-activity.v1"
        if party_labels:
            if header["build_sha256"] != SKY2 or header["adapter"] not in (BATTLE_JOURNAL, JOURNAL):
                raise ValueError("Party labels require a pinned Sky2 battle roster or resource setter recording")
            timeline["party_label_evidence"] = PARTY_LABEL_EVIDENCE
        packet = encode(timeline)
        if len(packet) > MAX_LINE:
            raise ValueError("Timeline header exceeds line limit")
        dest.write(packet)
        digest = hashlib.sha256(packet)
        sequence = 0
        party_health = PartyHealthChanges() if header["adapter"] == NORDICS_PARTY_JOURNAL else None
        for sequence, raw in enumerate(rows, 1):
            row = timeline_row(header["adapter"], sequence, raw)
            if party_health is not None and row["kind"] == "party_health_sample":
                row["sampled_change"] = party_health.observe(row)
            if projection is not None:
                row["details"] = projection.match(sequence, raw)
            if condition_arrays:
                conditions = probe_condition_array(raw)
                if conditions is not None:
                    row["conditions"] = conditions
            if probe_activity:
                activity = probe_battle_activity(raw)
                if activity is not None:
                    row["battle_activity"] = activity
            if condition_counters and "conditions" in row:
                for record in row["conditions"]["records"] or ():
                    counter = bytes.fromhex(record["raw_hex"][88:96])
                    record["remaining_counter"] = int.from_bytes(counter, "little", signed=True)
            if party_labels and row["kind"] == "battle_roster_sample":
                for member in row["records"] or ():
                    member["party_label"] = party_label(member["status_word"])
            elif party_labels and row["kind"] == "resource_write":
                row["receiver_party_label"] = (party_label(raw["status_word"])
                                               if raw.get("roster_state") == "unique" else None)
            packet = encode(row)
            if len(packet) > MAX_LINE:
                raise ValueError("Timeline observation exceeds line limit")
            dest.write(packet)
            digest.update(packet)
        if projection is not None and sequence != len(projection.rows):
            raise ValueError("FDKss recording is shorter than the Details projection")
        dest.write(encode(dict(records=sequence, sha256=digest.hexdigest())))


def checked_window(stream, adapter, number):
    prefix, validate, builds = JOURNALS[adapter]
    entries = journal_entries(stream, number, prefix)
    first = next(entries, None)
    if first is None:
        raise ValueError(f"Missing {adapter} run {number}")
    start, attachment, marker = first
    build = str(marker.get("build_sha256", "")).lower()
    if build not in builds:
        raise ValueError(f"Unsupported build for {adapter}")
    position = start

    def raw_rows():
        nonlocal position
        yield marker
        for position, current, raw in entries:
            if current != attachment:
                raise ValueError("Journal crosses an FDKss attachment")
            yield raw

    def positioned():
        for ordinal, raw in enumerate(validate(raw_rows(), build), 1):
            yield position, adapter, ordinal, raw

    return build, attachment, start, positioned()


def export_session_timeline(source, output, session, selection):
    check_session_name(session)
    if len(selection) < 2 or any(a not in JOURNALS or type(n) is not int or n < 1 for a, n in selection.items()):
        raise ValueError("Select at least two journal adapters and a positive run number for each")
    def identity(stream):
        stat = os.fstat(stream.fileno())
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    with ExitStack() as handles, output_file(output) as dest:
        streams = [handles.enter_context(source.open("rb")) for _ in selection]
        original = identity(streams[0])
        source_hash = hashlib.file_digest(streams[0], "sha256").hexdigest()
        streams[0].seek(0)
        windows = [checked_window(stream, adapter, selection[adapter])
                   for adapter, stream in zip(sorted(selection), streams)]
        builds = {w[0] for w in windows}
        if len(builds) != 1 or len({w[1] for w in windows}) != 1:
            raise ValueError("Journal windows have different builds or attachments")
        build, = builds
        last_start = max(w[2] for w in windows)
        header = dict(format="fdkss.combat-session-timeline", version=1, session=session,
                      game=BUILDS[build], build_sha256=build, log_sha256=source_hash,
                      journal_runs=dict(sorted(selection.items())), order="log_line")
        packet = encode(header)
        dest.write(packet)
        digest = hashlib.sha256(packet)
        party_health = PartyHealthChanges()
        sequence = 0
        for sequence, (line, adapter, ordinal, raw) in enumerate(merge(*(w[3] for w in windows)), 1):
            if raw["kind"] == "stop" and line < last_start:
                raise ValueError("Selected journal windows do not overlap")
            row = timeline_row(adapter, sequence, raw)
            row.update(adapter=adapter, journal_ordinal=ordinal, log_line=line)
            if adapter == NORDICS_PARTY_JOURNAL and row["kind"] == "party_health_sample":
                row["sampled_change"] = party_health.observe(row)
            packet = encode(row)
            if len(packet) > MAX_LINE:
                raise ValueError("Timeline observation exceeds line limit")
            dest.write(packet)
            digest.update(packet)
        if any(identity(stream) != original for stream in streams):
            raise ValueError("Runtime log changed during export")
        dest.write(encode(dict(records=sequence, sha256=digest.hexdigest())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("record", "replay", "log-replay", "journal-replay", "verify-journal", "timeline", "session-timeline",
                 "resource-summary", "observation-summary", "observation-window-summary", "observation-target-report",
                 "details-replay", "details-messages", "details-battles", "details-effects"):
        command = commands.add_parser(name)
        command.add_argument("source", type=Path)
        if name == "verify-journal":
            continue
        command.add_argument("output", type=Path)
        if name in ("details-battles", "details-effects"):
            command.add_argument("--peer", type=Path, required=True, help="Local Sora2-Details source checkout")
            command.add_argument("--trace-name", help="Original probe filename for older recordings without a saved name")
        if name == "details-effects":
            command.add_argument("--actions", action="store_true",
                                 help="Include effective HP damage grouped by linked action observation")
        if name == "journal-replay":
            command.add_argument("--journal-number", type=int, default=1, help="One-based CombatObservation journal run")
        if name in ("observation-summary", "observation-window-summary", "observation-target-report"):
            command.add_argument("--compact", action="store_true", help="Read a compact JSON export instead of a sealed journal replay")
        if name == "observation-window-summary":
            command.add_argument("--setter-effects", action="store_true",
                                 help="Total copied native setter deliveries by resource and retained activity window")
        if name == "timeline":
            command.add_argument("--details-actions", type=Path, nargs=2, metavar=("TRACE", "LEDGER"),
                                 help="Join a matching Sky2 Details research action timeline to its original observations")
            command.add_argument("--condition-counters", action="store_true",
                                 help="Include the signed remaining counter from complete Sky2 condition records")
            command.add_argument("--condition-arrays", action="store_true",
                                 help="Decode ordered raw condition arrays at matching Sky2 Details probe sites")
            command.add_argument("--party-labels", action="store_true",
                                 help="Label corroborated Sky2 roster entries and uniquely matched setter receivers")
            command.add_argument("--probe-battle-activity", action="store_true",
                                 help="Copy activity fields at verified Sky2 probe writer sites")
        if name in ("record", "session-timeline"):
            command.add_argument("--session", required=True)
            selection = command.add_mutually_exclusive_group() if name == "record" else command
            selection.add_argument("--journal-number", type=int, help="Read this one-based ResourceJournal run from FDKss.log")
            selection.add_argument("--player-samples", type=int, help="Read this one-based PlayerResourceJournal run from FDKss.log")
            selection.add_argument("--battle-roster", type=int, help="Read this one-based BattleRosterJournal run from FDKss.log")
            selection.add_argument("--battle-activity", type=int, help="Read this one-based BattleActivityJournal run from FDKss.log")
            selection.add_argument("--turn-battle", type=int, help="Read this one-based TurnBattleJournal run")
            selection.add_argument("--character-conditions", type=int, help="Read this one-based ConditionJournal run from FDKss.log")
            selection.add_argument("--nordics-health", type=int, help="Read this one-based NordicsHealthJournal run from FDKss.log")
            selection.add_argument("--nordics-party", type=int, help="Read this one-based two-member NordicsParty journal")
            selection.add_argument("--selected-health", type=int, help="Read this one-based SelectedHealthJournal run")
    args = parser.parse_args()
    if args.command == "record":
        record_trace(args.source, args.output, args.session, args.journal_number, args.player_samples,
                     args.nordics_health, args.battle_roster, args.character_conditions, args.nordics_party,
                     args.battle_activity, args.selected_health, args.turn_battle)
    elif args.command == "session-timeline":
        requested = {JOURNAL:args.journal_number, PLAYER_JOURNAL:args.player_samples,
                     BATTLE_JOURNAL:args.battle_roster, ACTIVITY_JOURNAL:args.battle_activity, CONDITION_JOURNAL:args.character_conditions,
                     NORDICS_JOURNAL:args.nordics_health, NORDICS_PARTY_JOURNAL:args.nordics_party,
                     SELECTED_HEALTH_JOURNAL:args.selected_health, TURN_BATTLE_JOURNAL:args.turn_battle}
        export_session_timeline(args.source, args.output, args.session,
                                {a:n for a,n in requested.items() if n is not None})
    elif args.command == "timeline":
        export_timeline(args.source, args.output, party_labels=args.party_labels, condition_arrays=args.condition_arrays,
                        condition_counters=args.condition_counters, details_actions=args.details_actions,
                        probe_activity=args.probe_battle_activity)
    elif args.command == "log-replay":
        from combat_observation_log import export_log_replay
        export_log_replay(args.source, args.output)
    elif args.command == "journal-replay":
        from combat_observation_log import export_journal_replay
        export_journal_replay(args.source, args.output, args.journal_number)
    elif args.command == "verify-journal":
        from combat_journal_replay import verify_journal_replay
        print(json.dumps(verify_journal_replay(args.source), indent=2))
    elif args.command == "resource-summary":
        from combat_resource_summary import export_resource_summary
        export_resource_summary(args.source, args.output)
    elif args.command == "observation-summary":
        from combat_resource_summary import export_observation_summary
        export_observation_summary(args.source, args.output, compact=args.compact)
    elif args.command == "observation-window-summary":
        from combat_resource_summary import export_observation_window_summary
        export_observation_window_summary(args.source, args.output, compact=args.compact,
                                          setter_effects=args.setter_effects)
    elif args.command == "observation-target-report":
        from combat_resource_summary import export_observation_target_report
        export_observation_target_report(args.source, args.output, compact=args.compact)
    elif args.command == "details-replay":
        from details_resource_replay import export_details_replay
        export_details_replay(args.source, args.output)
    elif args.command == "details-messages":
        from details_resource_replay import export_details_messages
        export_details_messages(args.source, args.output)
    elif args.command == "details-battles":
        from details_battle_replay import export_battles
        print(json.dumps(export_battles(args.source, args.output, args.peer, args.trace_name), indent=2))
    elif args.command == "details-effects":
        from details_effect_summary import export_effect_summary
        export_effect_summary(args.source, args.output, args.peer, args.trace_name, with_actions=args.actions)
    else:
        replay_trace(args.source, args.output)


if __name__ == "__main__":
    main()
