"""Project a verified resource observation window into a partial Sora2-Details replay."""
from datetime import datetime, timedelta, timezone
import hashlib

from combat_observations import (
    JOURNAL, NORDICS_PARTY_JOURNAL, PLAYER_JOURNAL, SKY2, PartyHealthChanges,
    encode, output_file, read_recording, timeline_row,
)


def details_time(seconds):
    try:
        return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)).isoformat()
    except OverflowError as error:
        raise ValueError("Observation timestamp outside Details replay range") from error


def resource_window(stream):
    header, rows = read_recording(stream)
    # read_recording checks each journal's exact game/build pairing and validates
    # its rows and footer as the caller consumes them.
    if header["adapter"] not in (PLAYER_JOURNAL, JOURNAL, NORDICS_PARTY_JOURNAL):
        raise ValueError("Details resource windows require a supported player, party or setter journal")
    return header, rows


def export_details_replay(source, output):
    with source.open("rb") as stream, output_file(output) as dest:
        header, rows = resource_window(stream)
        if header["adapter"] == JOURNAL:
            write_setter_window(header, rows, dest)
        elif header["adapter"] == NORDICS_PARTY_JOURNAL:
            write_party_window(header, rows, dest)
        else:
            write_player_window(header, rows, dest)


SETTER_TARGET = "unidentified-receiver"


def setter_effect(row):
    if not 1 <= row["sequence"] <= 2**63-1:
        raise ValueError("Setter sequence outside Details replay range")
    stage = "setter-post-copy-failed" if row["post_copy_failed"] else "original-setter-post"
    return dict(sequence=row["sequence"], observedAt=details_time(row["at_unix"]), kind="ResourceChange",
                targetId=SETTER_TARGET, sourceId=None, actionId=None, effectiveAmount=None, eventStage=stage,
                resource=row["resource"].upper(), resourceOperation=row["operation"],
                requestedResourceValue=row["request"], resourceBefore=row["before"], resourceMaximum=row["maximum"],
                resourceObservedAfter=row["after"], resourceMaximumAfter=row["after_maximum"])


def setter_actors(events):
    return ([dict(id=SETTER_TARGET, name="Unidentified receiver", team="Other",
                  nameProvenance="Placeholder shared by unresolved observations")] if events else [])


def setter_gap(row):
    first = row["after_sequence"] + 1
    last = row["after_sequence"] + row["count"]
    return f"Missing setter observations {first} through {last} ({row['count']} total)."


def message(kind, **fields):
    return dict(type=kind, message=fields)


def observation_hello(origin, build=SKY2):
    return message("hello", protocolVersion=2, origin=origin, executableSha256=build,
                   capabilities=dict(sourceIdentity=False, moveIdentity=False, effectiveHpChange=False,
                                     damageClass=False, encounterBoundary=False))


def observation_identity(game, build, adapter, session):
    return dict(game=game, executableSha256=build, adapter=adapter, session=session)


def recorded_identity(header):
    return observation_identity(header["game"], header["build_sha256"], header["adapter"], header["session"])


def window_start(window_id, label, at, actors, identity=None):
    label = "".join(c if c.isprintable() else " " for c in label[:150])
    packet = message("observation-start", encounterId=window_id, at=at, actors=actors, label=label)
    if identity is not None:
        packet["message"]["observationIdentity"] = identity
    return packet


def setter_message(window_id, row):
    if row["kind"] == "gap":
        return message("gap", encounterId=window_id, reason=setter_gap(row))
    if row["kind"] == "resource":
        return message("effect", encounterId=window_id, effect=setter_effect(row))
    if row["kind"] == "stop":
        return message("observation-stop", encounterId=window_id)
    return None


def player_actor(scope):
    return dict(id=f"selected-player-{scope}", name=f"Selected player (scope {scope})", team="Other",
                nameProvenance="FDKss sampled selection")


def player_changes(previous, current, sequence):
    if not previous or previous["state"] != "present" or current["state"] != "present" or previous["scope"] != current["scope"]:
        return
    for key in ("hp","ep","cp"):
        maximum = "max_" + key
        if (previous[key],previous[maximum]) != (current[key],current[maximum]):
            sequence += 1
            yield dict(sequence=sequence, observedAt=details_time(current["at_unix"]), kind="ResourceChange",
                       targetId=f"selected-player-{current['scope']}", sourceId=None, actionId=None, moveId=None, moveName=None,
                       effectiveAmount=None, eventStage="sampled-player-resources", resource=key.upper(),
                       resourceBefore=previous[key], resourceMaximum=previous[maximum],
                       resourceObservedAfter=current[key], resourceMaximumAfter=current[maximum])


def export_details_messages(source, output):
    """Write a fixture connection for one sealed resource window, using its replay ID."""
    with source.open("rb") as stream, output_file(output) as dest:
        header, rows = resource_window(stream)
        if header["adapter"] == NORDICS_PARTY_JOURNAL:
            raise ValueError("Details fixture messages require a supported player or setter journal")
        setters = header["adapter"] == JOURNAL
        started, previous, has_setters = None, None, False
        actors = {}
        digest = hashlib.sha256(encode(header))
        for index, row in enumerate(rows,1):
            digest.update(encode(dict(sequence=index, raw=row)))
            if started is None and "at_unix" in row and row["kind"] in ("start","resource","sample"):
                started = details_time(row["at_unix"])
            if row["kind"] == "resource":
                has_setters = True
            elif row["kind"] == "sample":
                if any(player_changes(previous,row,0)):
                    actors[row["scope"]] = player_actor(row["scope"])
                previous = row
        if started is None:
            raise ValueError("No timestamp to date the observation window")
        window_id = ("fdkss-setter-" if setters else "fdkss-player-")+digest.hexdigest()
        dest.write(encode(observation_hello("Fixture", header["build_sha256"])))
        label = ("Resource setters: " if setters else "Player resource samples: ")+header["session"]
        actors = setter_actors(has_setters) if setters else list(actors.values())
        opening = encode(window_start(window_id,label,started,actors,recorded_identity(header)))
        if len(opening)>1024*1024:
            raise ValueError("Actor descriptions exceed the Details capture line limit")
        dest.write(opening)
        stream.seek(0)
        again, rows = read_recording(stream)
        actual = hashlib.sha256(encode(again))
        previous, sequence = None, 0
        for index, row in enumerate(rows,1):
            actual.update(encode(dict(sequence=index, raw=row)))
            if row["kind"]=="sample":
                if row["state"]!="present":
                    reason = f"Player resource sample {row['sequence']}: {row['state']}."
                    dest.write(encode(message("gap",encounterId=window_id,reason=reason)))
                for event in player_changes(previous,row,sequence):
                    sequence = event["sequence"]
                    dest.write(encode(message("effect",encounterId=window_id,effect=event)))
                previous = row
            packet = setter_message(window_id,row)
            if packet is not None:
                dest.write(encode(packet))
        if actual.digest() != digest.digest():
            raise ValueError("Resource recording changed during export")


def write_setter_window(header, rows, dest):
    digest = hashlib.sha256(encode(header))
    started = None
    events = 0
    failed = 0
    issues = ["Partial setter window. Encounter boundaries, source, action and individual receiver identity are unknown."]
    dest.write(b'[{"events":[')
    for index, row in enumerate(rows, 1):
        digest.update(encode(dict(sequence=index, raw=row)))
        if row["kind"] == "start" and "at_unix" in row:
            started = details_time(row["at_unix"])
        elif row["kind"] == "gap":
            issues.append(setter_gap(row))
        elif row["kind"] == "resource":
            event = setter_effect(row)
            if started is None:
                started = event["observedAt"]
            if row["post_copy_failed"]:
                failed += 1
            if events:
                dest.write(b",")
            dest.write(encode(event))
            events += 1
    if started is None:
        raise ValueError("No timestamp in this setter journal to date the replay window")
    signature = digest.hexdigest()
    actors = setter_actors(events)
    issues.extend([f"Post-write value unavailable on {failed} observations.", f"FDKss observation digest: {signature}."])
    metadata = dict(schemaVersion=3, id="fdkss-setter-"+signature, label="Resource setters: "+header["session"],
                    startedAt=started, outcome="Unknown", isComplete=False, actors=actors, issues=issues,
                    observationIdentity=recorded_identity(header))
    dest.write(b"]," + encode(metadata)[1:].rstrip() + b"]\n")


def write_player_window(header, rows, dest):
    digest = hashlib.sha256(encode(header))
    actors = {}
    started = previous = None
    events = interruptions = 0
    dest.write(b'[{"events":[')
    for seq, row in enumerate(rows, 1):
        digest.update(encode(dict(sequence=seq, raw=row)))
        if row["kind"] != "sample":
            continue
        at = details_time(row["at_unix"])
        if started is None:
            started = at
        if row["state"] != "present":
            previous = None
            interruptions += 1
            continue
        for event in player_changes(previous,row,events):
            actors[row["scope"]] = player_actor(row["scope"])
            if events:
                dest.write(b",")
            dest.write(encode(event))
            events += 1
        previous = row
    if started is None:
        raise ValueError("The recording contains no timed player sample")
    signature = digest.hexdigest()
    metadata = dict(schemaVersion=3, id="fdkss-player-"+signature, label="Player resource samples: "+header["session"],
                    startedAt=started, outcome="Unknown", isComplete=False, actors=list(actors.values()),
                    observationIdentity=recorded_identity(header),
                    issues=["Sampled window; encounter boundaries, action attribution and intervening writes are unknown.",
                            f"Unavailable or interrupted observations: {interruptions}.",
                            f"FDKss observation digest: {signature}."])
    dest.write(b"]," + encode(metadata)[1:].rstrip() + b"]\n")


def write_party_window(header, rows, dest):
    digest = hashlib.sha256(encode(header))
    party = PartyHealthChanges()
    actors = {}
    earliest = latest = None
    events = gaps = omitted = 0
    dest.write(b'[{"events":[')
    for ordinal, raw in enumerate(rows, 1):
        digest.update(encode(dict(sequence=ordinal, raw=raw)))
        if raw["kind"] != "sample":
            continue
        at = raw["at_unix"]
        if latest is not None and at < latest:
            raise ValueError("Party health observation timestamp regressed")
        latest = at
        if earliest is None:
            earliest = at
        row = timeline_row(NORDICS_PARTY_JOURNAL, ordinal, raw)
        previous = party.predecessor(row)
        if raw["state"] != "present" or "scene_kind" not in raw:
            gaps += 1
        if previous is None or previous[1] == row["values"]:
            continue
        _, before = previous
        after = row["values"]
        endpoints = [point[field] for point in (before, after) for field in ("hp", "max_hp")]
        if any(not value.is_integer() or not 0 <= value <= 0x7fffffff for value in endpoints):
            omitted += 1
            continue

        member = row["member_id"]
        target = f"party-member-{member}"
        actors[member] = dict(id=target, name=f"Party member {member}", team="Other",
                              nameProvenance="FDKss sampled party ID")
        hp_before, max_before, hp_after, max_after = map(int, endpoints)
        event = dict(sequence=raw["sequence"], observedAt=details_time(at), kind="ResourceChange",
                     targetId=target, sourceId=None, actionId=None, moveId=None, effectiveAmount=None,
                     eventStage="sampled-party-health", resource="HP", resourceBefore=hp_before,
                     resourceMaximum=max_before, resourceObservedAfter=hp_after, resourceMaximumAfter=max_after)
        if events:
            dest.write(b",")
        dest.write(encode(event))
        events += 1
    if earliest is None:
        raise ValueError("The recording contains no timed party sample")
    signature = digest.hexdigest()
    metadata = dict(schemaVersion=3, id="fdkss-party-"+signature, label="Party HP samples: "+header["session"],
                    startedAt=details_time(earliest), outcome="Unknown", isComplete=False, actors=list(actors.values()),
                    observationIdentity=recorded_identity(header),
                    issues=["Sampled party window. Encounter boundaries, action attribution and intervening writes are unknown.",
                            f"Unavailable or interrupted observations: {gaps}.",
                            f"Observed changes without exact integer endpoints: {omitted}.",
                            f"FDKss observation digest: {signature}."])
    dest.write(b"]," + encode(metadata)[1:].rstrip() + b"]\n")
