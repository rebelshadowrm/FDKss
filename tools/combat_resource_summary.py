"""Summarize observed resource movements within one sealed FDKss recording."""
from collections import Counter
import hashlib

from combat_journal_replay import verify_journal_replay
from combat_observation_log import MAX_BYTES, read_log, source_streams, stream_name
from combat_observations import (
    ADAPTER, JOURNAL, NORDICS_PARTY_JOURNAL, PARTY_LABEL_EVIDENCE, PLAYER_JOURNAL, SKY2, PartyHealthChanges,
    encode, output_file, party_label, player_resource_names, read_recording, timeline_row,
)


def export_resource_summary(source, output):
    totals = {}
    missed = interruptions = other_probe_rows = 0
    previous = None
    party = PartyHealthChanges()
    footer = {}

    def group(resource, measurement, subject=None):
        key = (resource, measurement, subject)
        if key not in totals:
            totals[key] = dict(resource=resource, measurement=measurement, subject=subject,
                               baselines=0, comparisons=0, unmeasured=0, increased=0, decreased=0)
        return totals[key]

    def compare(bucket, delta):
        if delta is None:
            bucket["unmeasured"] += 1
            return
        bucket["comparisons"] += 1
        if delta > 0:
            bucket["increased"] += delta
        elif delta < 0:
            bucket["decreased"] -= delta

    with source.open("rb") as stream, output_file(output) as dest:
        header, rows = read_recording(stream, verified_footer=footer)
        adapter = header["adapter"]
        if adapter not in (JOURNAL, PLAYER_JOURNAL, NORDICS_PARTY_JOURNAL, ADAPTER):
            raise ValueError("No resource summary for this recording adapter")
        for ordinal, raw in enumerate(rows, 1):
            kind = raw["kind"]
            if adapter == ADAPTER:
                site = raw.get("name")
                if kind != "hit" or site not in ("HpSet", "AgateHp"):
                    other_probe_rows += 1
                    continue
                basis = "probe_setter_entry" if site == "HpSet" else "probe_watched_write"
                values = timeline_row(adapter, ordinal, raw).get("values")
                compare(group("hp", basis), values["observed_delta"] if values else None)
            elif kind == "gap":
                missed += raw["count"]
            elif kind == "resource":
                values = timeline_row(adapter, ordinal, raw)["values"]
                compare(group(values["resource"], "setter_callback"), values["observed_delta"])
            elif kind == "sample" and adapter == PLAYER_JOURNAL:
                if raw["state"] != "present":
                    previous = None
                    interruptions += 1
                    continue
                for resource in player_resource_names(header["build_sha256"]):
                    bucket = group(resource, "sampled_player", raw["scope"])
                    if previous and previous["scope"] == raw["scope"]:
                        compare(bucket, raw[resource] - previous[resource])
                    else:
                        bucket["baselines"] += 1
                previous = raw
            elif kind == "sample" and adapter == NORDICS_PARTY_JOURNAL:
                row = timeline_row(adapter, ordinal, raw)
                change = party.observe(row, include_unchanged=True)
                bucket = group("hp", "sampled_party_member", raw["member_id"])
                if raw["state"] != "present" or "scene_kind" not in raw:
                    interruptions += 1
                elif change is None:
                    bucket["baselines"] += 1
                else:
                    compare(bucket, change["hp_delta"])

        for bucket in totals.values():
            if not bucket["comparisons"]:
                bucket["increased"] = bucket["decreased"] = None
        report = dict(format="fdkss.resource-summary", version=1, game=header["game"],
                      build_sha256=header["build_sha256"], session=header["session"], adapter=adapter,
                      recording=footer, missed_setter_observations=missed,
                      interrupted_samples=interruptions, other_probe_rows=other_probe_rows,
                      source_attribution=None, action_attribution=None, encounter=None,
                      totals=[totals[key] for key in sorted(totals)])
        dest.write(encode(report))


def read_observations(source, observe, *, compact, stream_retention=None, on_header=None):
    if not compact:
        coverage = verify_journal_replay(source, observe=observe, on_header=on_header)
        coverage['journal_seal_sha256'] = coverage.pop('sha256')
        if stream_retention is not None:
            stream_retention.update(
                (stream, dict(retained=coverage['streams'].get(stream, 0), evicted=0))
                for stream in source_streams(coverage['sources'])
            )
        return coverage

    with source.open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    log, windows = read_log(raw, stream_retention=stream_retention)
    if on_header is not None:
        on_header(log)
    streams = Counter()
    for row in log['records']:
        streams[stream_name(row, log['sources'])] += 1
        observe(row)
    open_window = windows[-1]['window_id'] if windows and windows[-1]['closing'] == 'capture_stopped' else None
    return dict(log_sha256=hashlib.sha256(raw).hexdigest(), dropped_records=log['dropped_records'],
                build_sha256=log.get('build_sha256'), sources=log['sources'], records=len(log['records']),
                streams=dict(streams), open_window_id=open_window)


def export_observation_target_report(source, output, *, compact=False):
    """Report retained setter targets in delivery order with callback-local evidence."""
    states = Counter()
    labelled = 0
    use_party_labels = False

    def start(header):
        nonlocal use_party_labels
        if header['sources'].get('resource_target_status') != 'roster_status_word':
            raise ValueError('Target report requires an opt-in target status capture')
        build = header.get('build_sha256')
        use_party_labels = build == SKY2
        report = dict(kind='header', format='fdkss.combat-observation-target-report', version=1,
                      build_sha256=build, target_scope='setter_callback')
        if use_party_labels:
            report['party_label_evidence'] = PARTY_LABEL_EVIDENCE
        dest.write(encode(report))

    def observe(row):
        nonlocal labelled
        if row['kind'] != 'resource_change':
            return
        target = row['target']
        states[target['state']] += 1
        label = party_label(target['status_word']) if use_party_labels and 'status_word' in target else None
        labelled += int(label is not None)
        dest.write(encode(dict(row, party_label=label)))

    with output_file(output) as dest:
        retention = {}
        coverage = read_observations(source, observe, compact=compact, stream_retention=retention, on_header=start)
        dest.write(encode(dict(kind='coverage', setter_deliveries=sum(states.values()), labelled_deliveries=labelled,
                               target_states=dict(states), stream_retention=retention, **coverage)))


def new_scope(row):
    scope = dict(kind='resource_scope', basis=row['basis'], scope=row['scope'], subject=row['subject'],
                 first_order=row['order'], samples=0, values={})
    if 'party_id' in row:
        scope['party_id'] = row['party_id']
    return scope


def resource_scope_key(row):
    return row['party_id'] if row['basis'] == 'party_member' else None


def add_sample(scope, row, *, omitted_predecessor):
    scope['last_order'] = row['order']
    scope['samples'] += 1
    for name, value in sorted(row['values'].items()):
        amount = dict(current=value['current'], maximum=value['maximum'])
        if name not in scope['values']:
            scope['values'][name] = dict(first=amount, last=amount, comparisons=0, increased=None, decreased=None)
            scope['values'][name][omitted_predecessor] = 'delta' in value
            continue
        total = scope['values'][name]
        delta = value['delta']
        total['last'] = amount
        total['comparisons'] += 1
        total['increased'] = (total['increased'] or 0) + max(0, delta)
        total['decreased'] = (total['decreased'] or 0) + max(0, -delta)


def export_observation_summary(source, output, *, compact=False):
    """Write resource scope rows only after the source validates in full."""
    current = {}
    gaps = Counter()
    scopes = 0

    def finish_scope(key):
        nonlocal scopes
        scope = current.pop(key, None)
        if scope is not None:
            dest.write(encode(scope))
            scopes += 1

    def observe(row):
        if row['kind'] != 'resources':
            return
        key = resource_scope_key(row)
        if row['state'] != 'present':
            finish_scope(key)
            gaps[row['state']] += 1
            return

        scope = current.get(key)
        if scope is None or scope['scope'] != row['scope']:
            finish_scope(key)
            scope = current[key] = new_scope(row)
        add_sample(scope, row, omitted_predecessor='preceding_sample_missing')

    with output_file(output) as dest:
        dest.write(encode(dict(kind='header', format='fdkss.combat-observation-summary', version=1)))
        retention = {}
        coverage = read_observations(source, observe, compact=compact, stream_retention=retention)
        for key in tuple(current):
            finish_scope(key)
        if 'party_ids' in coverage['sources']:
            coverage['stream_retention'] = retention
        dest.write(encode(dict(kind='coverage', resource_scopes=scopes, resource_gaps=dict(gaps), **coverage)))


def add_setter_observation(totals, row):
    name = row['resource']
    if name not in totals:
        totals[name] = dict(first_order=row['order'], deliveries=0, copied=0, readback_unavailable=0,
                            unchanged=0, increased=None, decreased=None, target_states=Counter())
    total = totals[name]
    total['last_order'] = row['order']
    total['deliveries'] += 1
    total['target_states'][row['target']['state']] += 1
    if row['state'] != 'copied':
        total['readback_unavailable'] += 1
        return
    delta = row['delta']
    total['copied'] += 1
    total['unchanged'] += int(delta == 0)
    total['increased'] = (total['increased'] or 0) + max(0, delta)
    total['decreased'] = (total['decreased'] or 0) + max(0, -delta)


def export_observation_window_summary(source, output, *, compact=False, setter_effects=False):
    """Summarize same-window samples and optionally copied native setter deliveries."""
    window = None
    scopes = {}
    window_count = scope_count = 0
    unassigned_setters = {}

    def finish_scope(key):
        nonlocal scope_count
        scope = scopes.pop(key, None)
        if scope is not None:
            dest.write(encode(scope))
            window['resource_scopes'] += 1
            scope_count += 1

    def finish_window(closing, order):
        nonlocal window, window_count
        for key in tuple(scopes):
            finish_scope(key)
        window.update(closing=closing, close_order=order)
        dest.write(encode(window))
        window_count += 1
        window = None

    def activity(row):
        nonlocal window
        if 'window_id' not in row:
            return
        boundary = row.get('boundary')
        order = row['order']
        if window is None:
            opening = boundary if boundary in ('observed_start', 'initially_active') else 'evicted'
            window = dict(kind='activity_window', basis=row['basis'], window_id=row['window_id'],
                          opening=opening, open_order=order if opening != 'evicted' else None,
                          first_active_order=None, last_active_order=None, active_samples=0,
                          resource_scopes=0, resource_gaps=Counter())
            if setter_effects:
                window['setter_effects'] = {}
        if row['state'] == 'active':
            if not window['active_samples']:
                window['first_active_order'] = order
            window['last_active_order'] = order
            window['active_samples'] += 1
        else:
            finish_window(boundary, order)

    def observe(row):
        if row['kind'] == 'activity':
            activity(row)
        elif row['kind'] == 'resource_change' and setter_effects:
            totals = window['setter_effects'] if window is not None else unassigned_setters
            add_setter_observation(totals, row)
        elif row['kind'] == 'resources' and window is not None:
            key = resource_scope_key(row)
            if row['state'] != 'present':
                finish_scope(key)
                window['resource_gaps'][row['state']] += 1
                return
            scope = scopes.get(key)
            if scope is None or scope['scope'] != row['scope']:
                finish_scope(key)
                scope = scopes[key] = new_scope(row)
                scope['window_id'] = window['window_id']
            add_sample(scope, row, omitted_predecessor='preceding_comparison_excluded')

    with output_file(output) as dest:
        dest.write(encode(dict(kind='header', format='fdkss.combat-observation-window-summary',
                               version=2 if setter_effects else 1)))
        stream_retention = {} if setter_effects else None
        coverage = read_observations(source, observe, compact=compact, stream_retention=stream_retention)
        if window is not None:
            finish_window('capture_stopped', None)
        if setter_effects:
            coverage['stream_retention'] = stream_retention
            coverage['setter_effects_without_retained_activity'] = unassigned_setters
        dest.write(encode(dict(kind='coverage', activity_windows=window_count, resource_scopes=scope_count, **coverage)))
