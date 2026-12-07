"""Report saved Sky2 encounter evidence without accessing a game or sending input."""
import argparse
import hashlib
import json
from pathlib import Path

MAX_BYTES = 16 * 1024 * 1024
IMAGES = {'.png', '.jpg', '.jpeg', '.webp', '.bmp'}
SKY2 = 'd8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf'


def read(path):
    path = Path(path)
    with path.open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('Evidence file exceeds budget')
    return raw


def document(path):
    value = json.loads(read(path))
    if not isinstance(value, dict):
        raise ValueError('Expected evidence object')
    return value


def identity(path):
    return dict(path=str(path), sha256=hashlib.sha256(read(path)).hexdigest())


def image_references(value):
    if isinstance(value, str) and Path(value).suffix.lower() in IMAGES:
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from image_references(child)
    elif isinstance(value, list):
        for child in value:
            yield from image_references(child)


def inspect_manifests(paths, root):
    """Inspect explicit lists and listed JSON attachments, never crawl a directory."""
    result = []
    for path in paths:
        manifest = document(path)
        attachments = manifest.get('artifacts', [])
        if not isinstance(attachments, list) or len(attachments) > 256:
            raise ValueError('Expected bounded manifest artifact list')
        references = set(image_references(manifest))
        checked = []
        for row in attachments:
            if not isinstance(row, dict) or not isinstance(row.get('path'), str):
                raise ValueError('Expected manifest artifact path')
            attachment = Path(row['path'])
            attachment = attachment if attachment.is_absolute() else root / attachment
            entry = dict(path=row['path'], exists=attachment.is_file())
            if entry['exists'] and attachment.suffix.lower() == '.json':
                raw = read(attachment)
                entry['sha256'] = hashlib.sha256(raw).hexdigest()
                if 'sha256' in row and entry['sha256'] != row['sha256']:
                    raise ValueError('Listed JSON attachment hash mismatch: ' + row['path'])
                try:
                    values = [json.loads(raw)]
                except json.JSONDecodeError:
                    lines = raw.splitlines()
                    if len(lines) > 10000:
                        raise ValueError('Too many attachment JSONL records')
                    try:
                        values = [json.loads(line) for line in lines if line.strip()]
                    except json.JSONDecodeError:
                        values = []
                        entry['inspection_error'] = 'Attachment is neither JSON nor JSONL'
                for value in values:
                    references.update(image_references(value))
            checked.append(entry)
        images = []
        for reference in sorted(references):
            candidate = Path(reference)
            candidate = candidate if candidate.is_absolute() else root / candidate
            images.append(dict(path=reference, exists=candidate.is_file(),
                               game_only_content_verified=False))
        result.append(dict(**identity(path), attachments=checked, image_references=images,
                           scope='Direct manifest and its listed JSON attachments only; image content is not interpreted.'))
    return result


def battle_samples(trial):
    samples = [trial.get('baseline', {})] + trial.get('terminal_samples', [])
    if len(samples) > 10000:
        raise ValueError('Too many battle samples')
    previous = None
    entered = False
    observed = []
    for sample in samples:
        activity, owner = sample.get('activity', {}), sample.get('owner', {})
        active, roster = activity.get('active'), activity.get('roster_count')
        count, thread = owner.get('count'), owner.get('thread')
        valid = (type(active) is bool and type(roster) is int and roster >= 0
                 and type(count) is int and count >= 0 and type(thread) is int and thread > 0)
        if not valid:
            previous = None
            observed.append(dict(state='incomplete_sample'))
            continue
        if previous is not None and thread == previous['thread'] and count > previous['owner_count']:
            if previous['active'] is False and active is True and roster > 0:
                entered = True
        row = dict(active=active, roster_count=roster, owner_count=count, thread=thread)
        observed.append(row)
        previous = row
    return dict(status='inactive_to_active_with_roster_observed' if entered else
                'not_observed_in_saved_samples' if any('active' in row for row in observed) else 'unknown',
                samples=observed, caused_by_input='unknown',
                limit='Sampled activity and roster evidence only; missing transitions and gaps are not proof battle never occurred.')


def report(monster_map, approach, trial, *, manifests=(), root=Path('.'), observation=None):
    table, saved_approach, saved_trial = map(document, (monster_map, approach, trial))
    if (table.get('format'), table.get('game')) != ('fdkss.table_inspection', 'sky2'):
        raise ValueError('Expected saved Sky2 table inspection')
    if saved_approach.get('format') != 'fdkss.private-sky2-encount-approach':
        raise ValueError('Expected saved approach receipt')
    if saved_trial.get('format') != 'fdkss.private-sky2-encount-input':
        raise ValueError('Expected saved input receipt')
    if any(d.get('identity', {}).get('sha256') != SKY2 for d in (saved_approach, saved_trial)):
        raise ValueError('Expected saved receipts for the pinned Sky2 build')
    target = saved_approach['target_monster']
    index = target['table_index']
    sections = [h for h in table['headers'] if h['name'] == 'MonsterSettingParam']
    if len(sections) != 1 or sections[0]['status'] != 'decoded':
        raise ValueError('Expected one decoded MonsterSettingParam section')
    if sections[0].get('schema', {}).get('variant') != 'FALCOM_PC_SORA2':
        raise ValueError('Expected pinned Sky2 MonsterSettingParam schema')
    if type(index) is not int or not 0 <= index < len(sections[0]['records']):
        raise ValueError('Invalid saved target table index')
    fields = sections[0]['records'][index]['fields']
    audit = inspect_manifests(manifests, Path(root))
    visual = dict(setting='not_captured', subject='not_captured', screenshot=None,
                  source='no_operator_observation', verified_by_reporter=False)
    if observation is not None:
        claim = document(observation)
        if claim.get('setting') not in ('indoors', 'outdoors', 'inconclusive', 'not_captured'):
            raise ValueError('Invalid operator setting observation')
        if claim.get('subject') not in ('hostile_visible', 'friendly_visible', 'no_enemy_visible', 'inconclusive', 'not_captured'):
            raise ValueError('Invalid operator subject observation')
        if not isinstance(claim.get('notes'), str) or not claim['notes'].strip():
            raise ValueError('Operator observation requires context notes')
        visual.update(setting=claim['setting'], subject=claim['subject'], notes=claim['notes'],
                      source='operator_supplied_observation', observation=identity(observation))
        if claim.get('screenshot') is not None:
            image = Path(claim['screenshot'])
            image = image if image.is_absolute() else Path(observation).parent / image
            if image.suffix.lower() not in IMAGES:
                raise ValueError('Expected optional screenshot image path')
            visual['screenshot'] = identity(image)
    elif any(a['image_references'] or any('inspection_error' in row or not row['exists']
                                        for row in a['attachments']) for a in audit):
        visual.update(setting='inconclusive', subject='inconclusive', source='manifest_visual_evidence_unresolved')
    flags = {}
    for key in ('gameplay_request_sent', 'gameplay_edge_observed', 'encounter_verified'):
        value = saved_trial.get(key)
        if value is not None and type(value) is not bool:
            raise ValueError('Expected boolean saved input flag')
        flags[key] = value
    return dict(format='fdkss.sky2.encounter-evidence', version=1,
        sources={name: identity(path) for name, path in
                 (('monster_map', monster_map), ('approach', approach), ('input_trial', trial))},
        expected_from_map=dict(table_index=index, actor_template=fields['string1'], area=fields['battle'],
            matches_saved_approach_target=(fields['string1'] == target.get('template') and fields['battle'] == target.get('area')),
            visibility='unknown', disposition='unknown', indoor_or_outdoor='unknown'),
        visual=visual, manifest_audit=audit,
        delivered_input=dict(request_sent=flags['gameplay_request_sent'], edge_observed=flags['gameplay_edge_observed'],
                             source='saved_trial_receipt', means_combat=False),
        battle_transition=battle_samples(saved_trial), saved_encounter_verified_claim=flags['encounter_verified'],
        trial_context=dict(approach_identity=saved_approach.get('identity'), input_identity=saved_trial.get('identity'),
            approach_map=saved_approach.get('initial_field', {}).get('map_id'),
            input_map=saved_trial.get('field', {}).get('map_id'),
            limit='Separate saved trials; proximity, map membership, input delivery and visual claims are not causal combat proof.'),
        limits=['No process access, native execution, input delivery or screenshot interpretation.',
                'Missing screenshots do not show that an enemy was absent. A hostile appearance does not prove combat eligibility.',
                'A positive sampled transition does not identify its cause or corroborate another trial.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('monster-map', 'approach', 'input-trial', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--manifest', type=Path, action='append', default=[])
    parser.add_argument('--root', type=Path, default=Path.cwd(), help='Base for manifest-listed repository paths')
    parser.add_argument('--observation', type=Path, help='Optional operator notes and screenshot reference')
    args = parser.parse_args()
    try:
        result = report(args.monster_map, args.approach, args.input_trial,
                        manifests=args.manifest, root=args.root, observation=args.observation)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(1, str(error) + '\n')
    print('Wrote offline encounter evidence: ' + str(args.output))


if __name__ == '__main__':
    main()
