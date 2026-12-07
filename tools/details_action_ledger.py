"""Join a Sora2-Details research projection to its original Sky2 observations."""
import hashlib
import json
from dataclasses import dataclass


def fingerprint(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).digest()


@dataclass
class DetailsActions:
    metadata: dict
    rows: list

    def match(self, sequence, raw):
        if sequence > len(self.rows) or self.rows[sequence-1][0] != fingerprint(raw):
            raise ValueError(f"FDKss recording differs from Details at observation {sequence}")
        return self.rows[sequence-1][1]


def load_details_actions(trace_path, ledger_path, max_line):
    with ledger_path.open("rb") as stream:
        data = stream.read(128*1024*1024 + 1)
    if len(data) > 128*1024*1024:
        raise ValueError("Details ledger exceeds 128 MiB")
    ledger = json.loads(data)
    if not isinstance(ledger, dict):
        raise ValueError("Expected a Details research ledger")
    timeline = ledger.get("actionTimeline")
    if (ledger.get("origin") != "RawResearchLedger" or type(ledger.get("schemaVersion")) is not int or
            ledger["schemaVersion"] != 1 or not isinstance(timeline, dict) or
            timeline.get("origin") != "ResearchActionTimeline" or type(timeline.get("schemaVersion")) is not int or
            timeline["schemaVersion"] != 1 or type(timeline.get("completeActionStream")) is not bool or
            ledger.get("completeActionStream") is not timeline["completeActionStream"] or
            type(ledger.get("captureDetached")) is not bool or not isinstance(timeline.get("coverageGaps"), list)):
        raise ValueError("Unsupported Details ledger or research timeline")
    batch = ledger.get("batchId")
    observations, events, candidates = ledger.get("observations"), timeline.get("timeline"), timeline.get("actionCandidates")
    if (not isinstance(batch, str) or not batch or len(batch)>256 or
            not all(isinstance(rows, list) for rows in (observations, events, candidates)) or
            len(events) != len(observations) or not events):
        raise ValueError("Incomplete Details timeline")
    ids = {f"{batch}:record:{i}" for i in range(1, len(events)+1)}
    actions, anchors = set(), {}
    for action in candidates:
        if not isinstance(action, dict):
            raise ValueError("Invalid Details action candidate")
        key, anchor = action.get("actionCandidateId"), action.get("observationId")
        if not isinstance(key, str) or not key or key in actions or not isinstance(anchor, str) or anchor not in ids:
            raise ValueError("Missing or duplicate Details action identity")
        for field in ("stageObservationIds", "effectObservationIds"):
            links = action.get(field)
            if not isinstance(links, list) or any(not isinstance(link, str) or link not in ids for link in links):
                raise ValueError("Details action refers to a missing observation")
        actions.add(key)
        anchors.setdefault(anchor, []).append(action)
    rows = []
    trace_hash, length = hashlib.sha256(), 0
    with trace_path.open("rb") as stream:
        for i, (observation, event) in enumerate(zip(observations, events), 1):
            line = stream.readline(max_line+1)
            if not line or len(line)>max_line:
                raise ValueError("Missing or oversized Details observation")
            trace_hash.update(line)
            length += len(line)
            raw = json.loads(line)
            expected_id = f"{batch}:record:{i}"
            if not all(isinstance(obj, dict) for obj in (raw, event, observation)):
                raise ValueError("Invalid Details observation")
            digest = fingerprint(raw)
            if (observation.get("observationId") != expected_id or event.get("observationId") != expected_id or
                    event.get("observedAt") != raw.get("at") or event.get("rawHook") != raw.get("name") or
                    digest != fingerprint(observation.get("raw"))):
                raise ValueError(f"Details projection differs from raw observation {i}")
            action_key = event.get("actionCandidateId")
            if action_key is not None and (not isinstance(action_key, str) or action_key not in actions):
                raise ValueError("Details timeline refers to a missing action candidate")
            entry = {"event":event}
            if expected_id in anchors:
                entry["action_candidates"] = anchors[expected_id]
            rows.append((digest, entry))
        if (stream.read(1) or type(ledger.get("traceCommittedLength")) is not int or
                length != ledger["traceCommittedLength"] or trace_hash.hexdigest() != ledger.get("traceSha256")):
            raise ValueError("Details trace length or SHA-256 differs from its ledger")
    metadata = dict(format="fdkss.details-action-timeline", version=1, batch=batch,
                    ledger_sha256=hashlib.sha256(data).hexdigest(), trace_sha256=trace_hash.hexdigest(),
                    capture_detached=ledger["captureDetached"], complete_action_stream=timeline["completeActionStream"],
                    coverage_gaps=timeline["coverageGaps"], lookup_provenance=ledger.get("lookupProvenance"))
    return DetailsActions(metadata, rows)
