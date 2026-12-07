"""Project archived setter effects from the existing pinned Details replay."""
import hashlib
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from combat_observations import encode, output_file


MAX_REPLAY = 128 * 1024 * 1024
EFFECTS = {'Damage': 'damage', 'Healing': 'healing', 'HpLoss': 'hp_loss'}


def uint32(value):
    return type(value) is int and 0 <= value <= 0xffffffff


def measured_amount(event, kind):
    before, after = event.get('hpBefore'), event.get('hpAfter')
    amount = event.get('effectiveAmount')
    if (event.get('eventStage') != 'resource-setter-entry' or event.get('resource') != 'HP' or
            not all(map(uint32, (before, after, amount)))):
        return None
    difference = after - before if kind == 'healing' else before - after
    return amount if difference == amount else None


def actor_table(entries):
    actors = {}
    for index, entry in enumerate(entries, 1):
        identity = entry.get('id') if isinstance(entry, dict) else None
        if not isinstance(identity, str) or not identity or identity in actors:
            raise ValueError('Missing or duplicate Details combatant identity')
        team = entry.get('team')
        if team not in ('Party', 'Enemy', 'Unknown'):
            raise ValueError('Unsupported Details combatant team')
        name = entry.get('name')
        if name is not None and not isinstance(name, str):
            raise ValueError('Invalid Details combatant name')
        actors[identity] = dict(id=index, team=team, name=name, totals={})
    return actors


def action_rollups(effects):
    actions = {}
    for row in effects:
        sequence = row['action_sequence']
        if sequence is None:
            continue
        action = actions.get(sequence)
        if action is None:
            action = dict(action_sequence=sequence, source_id=row['source_id'], target_id=row['target_id'],
                          effect_sequences=[], effective_damage=0)
            actions[sequence] = action
        action['effect_sequences'].append(row['sequence'])
        action['effective_damage'] += row['amount']
    return [actions[sequence] for sequence in sorted(actions)]


def projected_encounter(encounter, *, with_actions=False):
    if (not isinstance(encounter, dict) or type(encounter.get('schemaVersion')) is not int or
            encounter['schemaVersion'] != 2 or type(encounter.get('isComplete')) is not bool or
            not isinstance(encounter.get('id'), str) or not encounter['id'] or
            not isinstance(encounter.get('actors'), list) or not isinstance(encounter.get('events'), list)):
        raise ValueError('Expected a Details version 2 encounter')
    actors = actor_table(encounter['actors'])
    anchors, rows = {}, []
    totals, unknown_sources, unknown_targets = Counter(), Counter(), Counter()
    unmeasured, other = Counter(), Counter()

    def credit(actor, metric, amount):
        bucket = actor['totals']
        bucket[metric] = bucket.get(metric, 0) + amount

    for sequence, event in enumerate(encounter['events'], 1):
        if (not isinstance(event, dict) or type(event.get('sequence')) is not int or
                event['sequence'] != sequence or not isinstance(event.get('kind'), str)):
            raise ValueError('Details event is out of order or lacks its kind')
        action = event.get('actionId')
        source_key, target_key = event.get('sourceId'), event.get('targetId')
        if any(value is not None and not isinstance(value, str) for value in (action, source_key, target_key)):
            raise ValueError('Invalid Details event identity')
        kind = EFFECTS.get(event['kind'])
        if kind is None:
            other[event['kind']] += 1
            if event['kind'] == 'ActionObserved' and action and event.get('eventStage') == 'attack-effect-call':
                if action in anchors:
                    raise ValueError('Duplicate Details action anchor')
                anchors[action] = (source_key, target_key, sequence)
            continue

        amount = measured_amount(event, kind)
        if amount is None:
            unmeasured[kind] += 1
            continue
        target = actors.get(target_key)
        anchor = anchors.get(action) if kind == 'damage' else None
        linked = anchor is not None and anchor[:2] == (source_key, target_key)
        source = actors.get(source_key) if linked and target is not None else None
        resolved = event.get('resolvedAmount')
        if kind != 'damage' or not uint32(resolved) or resolved < amount:
            resolved = None
        rows.append(dict(sequence=sequence, kind=kind, amount=amount,
                         resolved_amount=resolved,
                         source_id=source['id'] if source else None, target_id=target['id'] if target else None,
                         action_sequence=anchor[2] if source else None))
        totals[kind] += amount
        if source:
            credit(source, 'damage_dealt', amount)
        else:
            unknown_sources[kind] += amount
        if target:
            metric = {'damage':'damage_taken', 'healing':'healing_received', 'hp_loss':'unattributed_hp_loss'}[kind]
            credit(target, metric, amount)
        else:
            unknown_targets[kind] += amount

    result = dict(encounter=encounter['id'], capture_complete=encounter['isComplete'], outcome=encounter.get('outcome'),
                  actors=list(actors.values()), effects=rows, totals=dict(totals),
                  unattributed_source=dict(unknown_sources), unattributed_target=dict(unknown_targets),
                  unmeasured_events=dict(unmeasured), other_event_counts=dict(other))
    if with_actions:
        result['actions'] = action_rollups(rows)
        result['unlinked_action_observations'] = len(anchors) - len(result['actions'])
    return result


def export_effect_summary(source, output, peer, trace_name=None, *, with_actions=False):
    from details_battle_replay import export_battles

    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.parent) as temporary:
        replay = Path(temporary) / 'replay.json'
        receipt = export_battles(source, replay, peer, trace_name)
        with replay.open('rb') as stream:
            raw = stream.read(MAX_REPLAY + 1)
        if len(raw) > MAX_REPLAY:
            raise ValueError('Projected Details replay exceeds 128 MiB')
        encounters = json.loads(raw)
        if not isinstance(encounters, list) or len(encounters) != len(receipt['encounters']):
            raise ValueError('Projected Details encounter inventory differs')
        header = dict(format='fdkss.archived-effect-summary', version=2 if with_actions else 1, game=receipt['game'],
                      build_sha256=receipt['build_sha256'], session=receipt['session'],
                      evidence='details-setter-entry-projection', replay_sha256=hashlib.sha256(raw).hexdigest(),
                      projected_trace_sha256=receipt['replayed_trace_sha256'],
                      projector_lf_sha256=receipt['projector_lf_sha256'], encounters=len(encounters))
        with output_file(output) as stream:
            stream.write(encode(header))
            for encounter, expected in zip(encounters, receipt['encounters']):
                projected = projected_encounter(encounter,with_actions=with_actions)
                if projected['encounter'] != expected['id'] or len(encounter['events']) != expected['events']:
                    raise ValueError('Projected Details encounter identity or size differs')
                stream.write(encode(projected))
