"""Compare shipped Sky journal output with the protected resume and copied field."""
import hashlib
import io
import json
from pathlib import Path
import struct

from combat_observations import BATTLE_JOURNAL, JOURNAL, JOURNALS, PLAYER_JOURNAL, log_rows
from isolated_player_resource import pointer, validate_sample
from known_field import PROFILES, capture_from, validate_copy
from live_actor_query_report import require
from passive_game_report import equal, regular
from run_sky2_integration import digest


MODS = {'ResourceJournal': JOURNAL, 'PlayerResourceJournal': PLAYER_JOURNAL, 'BattleRosterJournal': BATTLE_JOURNAL}
MAX_LOG = 8 * 1024 * 1024
SKY1_GETTER = 0xddbf0
SKY1_GETTER_SIZE = 0xddce1 - SKY1_GETTER
SKY1_GETTER_SHA = '0f8e23f8349ce93f0d0cf1702a5b9295be618d2d9a906d9bbc397dd768fe9ebe'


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


def recorded_unavailable(data):
    prefix = JOURNALS[PLAYER_JOURNAL][0]
    for line in data.splitlines(keepends=True):
        if line.startswith(prefix) and line.endswith(b'\n'):
            row = json.loads(line[len(prefix)-1:])
            if row.get('kind') == 'sample' and row.get('state') == 'unavailable':
                return True
    return False


def started_prefix(path, build, *, require_unavailable=False):
    if not path.is_file():
        return None
    with path.open('rb') as stream:
        data = stream.read(MAX_LOG+1)
    require(len(data) <= MAX_LOG, 'Startup journal log exceeded its bound')
    if starts(data, build) and (not require_unavailable or recorded_unavailable(data)):
        return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    return None


def read_sky1_member(pid, profile, identity, contract, player):
    from game_live_backend import ProfileProcess
    from run_isolated_game_test import field_matches
    from runtime_status import opened_process_identity

    require(profile['id'] == 'sky1' and profile['sha256'] == PROFILES['sky1']['sha256'],
            'Unknown Sky 1 startup resource build')
    with ProfileProcess(pid, profile) as process:
        require(equal(opened_process_identity(process, profile), identity), 'Sky 1 startup process or stage changed')
        field = capture_from(process, profile)
        require(field_matches(field, contract) and field['player_address'] == player,
                'Sky 1 startup fixture lost its selected Actor')
        actor = int(player, 16)
        table = process.pointer(actor)
        link_location = actor + 0x1d38
        link = process.pointer(link_location)
        require(table == process.base + PROFILES['sky1']['actor_table'] and pointer(link, 8),
                'Sky 1 startup Actor table or indirect link differs')
        status = process.pointer(link)
        require(pointer(status, 4), 'Sky 1 startup status address differs')
        words = process.read(status+0xc, 24)
        getter = process.base + SKY1_GETTER
        body_sha = hashlib.sha256(process.read(getter, SKY1_GETTER_SIZE)).hexdigest()
        require(body_sha == SKY1_GETTER_SHA, 'Sky 1 startup getter body differs')
        require(capture_from(process, profile) == field and process.pointer(actor) == table and
                process.pointer(link_location) == link and process.pointer(link) == status and
                process.read(status+0xc, 24) == words and
                hashlib.sha256(process.read(getter, SKY1_GETTER_SIZE)).hexdigest() == body_sha and
                equal(opened_process_identity(process, profile), identity),
                'Sky 1 selected resource path changed during the bounded read')
    return dict(field=field,table=table,link=link,status=status,raw=words.hex(),getter_sha256=body_sha)


def validate_sky1_member(member, identity, contract, player):
    from run_isolated_game_test import field_matches
    from live_actor_query_report import fields

    fields(member, 'field table link status raw getter_sha256')
    field = member['field']
    validate_copy(field)
    require(identity['sha256'] == PROFILES['sky1']['sha256'] and field_matches(field, contract) and
            field['player_address'] == player and member['table'] == identity['image_base']+PROFILES['sky1']['actor_table'] and
            pointer(member['link'], 8) and pointer(member['status'], 4) and member['getter_sha256'] == SKY1_GETTER_SHA,
            'Archived Sky 1 startup resource path differs')
    require(isinstance(member['raw'], str) and len(member['raw']) == 48 and
            all(character in '0123456789abcdef' for character in member['raw']),
            'Archived Sky 1 status word extent differs')
    words = struct.unpack('<6I',bytes.fromhex(member['raw']))
    require(all(words[i] <= words[i+1] <= 0x7fffffff for i in (0,2,4)), 'Sky 1 resource word bounds differ')
    return words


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
    identity, player_address = receipt['identity'], native['memory_before']['address']
    sky1 = build == PROFILES['sky1']['sha256']
    if sky1:
        require(recorded_unavailable(data[:size]), 'Sky 1 unavailable was not recorded in the independent early prefix')
        words = validate_sky1_member(member,identity,contract,player_address)
    else:
        words = validate_sample(member,identity,contract,player_address)[3:]
    player = [row for row in streams[PLAYER_JOURNAL] if row['kind']=='sample']
    roster = [row for row in streams[BATTLE_JOURNAL] if row['kind']=='sample']
    keys = ('hp','max_hp','ep','max_ep','cp','max_cp')
    require(player and (not sky1 or player[0]['state']=='unavailable') and
            player[-1]['state']=='present' and tuple(player[-1][k] for k in keys)==words and
            roster and roster[-1]['state']=='empty' and member['field']['battle_count']==0,
            'Settled player resources or roster differ from the independent field')
    return dict(log_sha256=checked['log_sha256'], scripts=scripts, player_states=[r['state'] for r in player],
                roster_states=[r['state'] for r in roster], settled_player=dict(zip(keys,words)),
                setter_count=sum(r['kind']=='resource' for r in streams[JOURNAL]),
                missed_setters=sum(r['count'] for r in streams[JOURNAL] if r['kind']=='gap'))
