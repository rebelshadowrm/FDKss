"""Compare shipped Sky2 journal output with the protected resume and copied field."""
import hashlib
import io
import json
from pathlib import Path

from combat_observations import BATTLE_JOURNAL, JOURNAL, JOURNALS, PLAYER_JOURNAL, log_rows
from isolated_player_resource import validate_sample
from live_actor_query_report import require
from passive_game_report import equal, regular
from run_sky2_integration import digest


MODS = {'ResourceJournal': JOURNAL, 'PlayerResourceJournal': PLAYER_JOURNAL, 'BattleRosterJournal': BATTLE_JOURNAL}
MAX_LOG = 8 * 1024 * 1024


def stage_journals(candidate, stage):
    hashes = {}
    root = Path(__file__).resolve().parents[1]
    reference = root/'examples/Mods' if (root/'examples/Mods').is_dir() else root/'bin/Mods'
    for name in MODS:
        relative = Path(name)/'Scripts/main.lua'
        source = regular(candidate/'Mods'/relative)
        require(source.stat().st_size <= 16384 and digest(source) == digest(regular(reference/relative)),
                'Candidate journal differs from the shipped example')
        dest = stage/'Mods'/relative
        dest.parent.mkdir(parents=True)
        with dest.open('xb') as stream:
            stream.write(source.read_bytes())
        hashes[name] = digest(dest)
        require(hashes[name] == digest(source), 'Journal changed during staging')
        (dest.parent.parent/'enabled.txt').touch(exist_ok=False)
    return hashes


def starts(data, build):
    seen = set()
    for line in data.splitlines(keepends=True):
        if not line.endswith(b'\n'):
            continue
        for adapter in MODS.values():
            prefix = JOURNALS[adapter][0]
            if line.startswith(prefix):
                row = json.loads(line[len(prefix)-1:])
                if row.get('kind') == 'start' and row.get('format') == adapter and row.get('version') == 1 and str(
                        row.get('build_sha256')).lower() == build:
                    seen.add(adapter)
    return len(seen) == len(MODS)


def started_prefix(path, build):
    if not path.is_file():
        return None
    with path.open('rb') as stream:
        data = stream.read(MAX_LOG+1)
    require(len(data) <= MAX_LOG, 'Startup journal log exceeded its bound')
    if starts(data, build):
        return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    return None


def audit(folder, receipt, native, contract):
    from run_isolated_game_test import field_matches
    checked = native['resource_startup']
    stage = folder/'stage'
    scripts = {name:digest(regular(stage/'Mods'/name/'Scripts/main.lua')) for name in MODS}
    require(equal(scripts, checked['scripts']), 'Archived journal scripts differ')
    log = regular(stage/'FDKss.log')
    require(log.stat().st_size <= MAX_LOG and digest(log) == checked['log_sha256'], 'Archived journal log differs')
    data = log.read_bytes()
    build = receipt['identity']['sha256']
    samples = [row for row in receipt['startup'] if 'journal_prefix' in row]
    require(len(samples) == 1, 'Missing complete startup journal prefix')
    early, = samples
    size = early['journal_prefix']['bytes']
    settled = [r for r in receipt['startup'] if r['ns']==receipt['journal_field_ns']]
    require(len(settled)==1 and field_matches(settled[0]['field'],contract) and equal(settled[0]['window'],early['window'])
            and early['window'] is not None and early['gap'] is None and not field_matches(early['field'],contract) and
            receipt['native_ns'][0] <= checked['loaded_ns'] <= early['ns'] < receipt['journal_field_ns'] <= receipt['native_ns'][1] and
            type(size) is int and 0 < size <= len(data) and hashlib.sha256(data[:size]).hexdigest() == early['journal_prefix']['sha256']
            and starts(data[:size],build), 'Three journals were not independently observed before the protected field')
    streams = {}
    for adapter in MODS.values():
        prefix, validate, _ = JOURNALS[adapter]
        streams[adapter] = list(validate(log_rows(io.BytesIO(data),1,prefix), build))
    member = checked['member']
    words = validate_sample(member,receipt['identity'],contract,native['memory_before']['address'])
    player = [row for row in streams[PLAYER_JOURNAL] if row['kind']=='sample']
    roster = [row for row in streams[BATTLE_JOURNAL] if row['kind']=='sample']
    keys = ('hp','max_hp','ep','max_ep','cp','max_cp')
    require(player and player[-1]['state']=='present' and tuple(player[-1][k] for k in keys)==words[3:] and
            roster and roster[-1]['state']=='empty' and member['field']['battle_count']==0,
            'Settled player resources or roster differ from the independent field')
    return dict(log_sha256=checked['log_sha256'], scripts=scripts, player_states=[r['state'] for r in player],
                roster_states=[r['state'] for r in roster], settled_player=dict(zip(keys,words[3:])),
                setter_count=sum(r['kind']=='resource' for r in streams[JOURNAL]),
                missed_setters=sum(r['count'] for r in streams[JOURNAL] if r['kind']=='gap'))
