"""Resume a protected save restoration after an isolated test controller exits."""
from pathlib import Path, PureWindowsPath
import re

from game_process_resources import check_selection
from game_test_saves import archive_isolated_copy, directory_identity, rename_for_isolation, write_journal
from isolated_scene_field import FIELDS as PROTECTED_SCENES
from live_actor_query_report import digest, fields, load, require
from passive_game_report import equal, regular, timestamp
from run_game_tests import select_profile
from run_sky2_integration import inventory, tree_digest


OWNER_FORMAT = 'fdkss.isolated-game-owner'
RECOVERY_FORMAT = 'fdkss.isolated-game-recovery'
RECOVERY_RECEIPT = 'save-recovery.json'
JOURNAL_LIMIT = 1024 * 1024
JOURNAL_STATES = ('preparing', 'prepared-copy', 'original-renamed', 'active-copied-fixture', 'original-restored', 'complete')
AREAS = {'saves': ('storage','fixture'), 'preferences': ('preferences-storage','preferences-fixture')}


def present(path):
    return path.exists() or path.is_symlink() or path.is_junction()


def identifier(value):
    return isinstance(value, list) and len(value) == 2 and all(type(v) is int and v >= 0 for v in value) and value[1] > 0


def recovery_owner(output, profile):
    owner, sha = load(regular(output/'runner-owner.json'), limit=4096)
    multiple = isinstance(owner,dict) and owner.get('version') == 2
    fields(owner, 'format version game executable_sha256 controller' + (' protected_areas' if multiple else ''))
    require(owner['format'] == OWNER_FORMAT and type(owner['version']) is int and owner['version'] in (1, 2) and
            (owner['game'], owner['executable_sha256']) == (profile['id'], profile['sha256']),
            'Recovery owner does not match the selected exact game')
    require(not multiple or (owner['protected_areas']==list(AREAS) and profile['id'] in PROTECTED_SCENES),
            'Recovery owner does not cover the selected protected directories')
    controller = owner['controller']
    fields(controller, 'pid creation_filetime')
    check_selection(**controller)
    return owner,sha


def recovery_controller(output, profile, area):
    owner,_ = recovery_owner(output,profile)
    require(owner['version']==2 or area=='saves','Recovery owner does not cover the selected protected directories')
    return owner['controller']


def restore(output, root, profile, *, owner_is_active, game_is_running, area='saves'):
    require(area in AREAS, 'Unknown protected recovery area')
    output = output.absolute()
    root = root.absolute()
    for parent in (output, *output.parents, root.parent, *root.parent.parents):
        directory_identity(parent)
    require(not output.is_relative_to(root) and not root.is_relative_to(output),
            'Recovery output must be separate from the game data directory')
    controller = recovery_controller(output,profile,area)

    def guard():
        require(not owner_is_active(controller), 'The isolated controller is still running')
        require(not game_is_running(), 'The selected game is still running')

    guard()
    storage_name, fixture_name = AREAS[area]
    storage = output/storage_name
    directory_identity(storage)
    journal = regular(storage/'save-isolation.json')
    value, original_journal_hash = load(journal, limit=JOURNAL_LIMIT)
    fields(value, 'version state root original copy generated original_inventory fixture fixture_inventory original_identity copy_identity')
    require(type(value['version']) is int and value['version'] == 2 and value['state'] in JOURNAL_STATES and
            Path(value['root']) == root and Path(value['fixture']) == output/fixture_name, 'Unsupported or mismatched recovery journal')
    original = Path(value['original'])
    token = re.fullmatch(r'\.fdkss-([0-9a-f]{32})\.original', original.name)
    require(token is not None and original.parent == root.parent, 'Protected original is outside the selected game directory')
    staged = root.with_name(f'.fdkss-{token[1]}.copy')
    generated = root.with_name(f'.fdkss-{token[1]}.generated')
    require(Path(value['copy']) == staged and Path(value['generated']) == generated, 'Recovery sibling paths differ')
    original_id, copy_id = value['original_identity'], value['copy_identity']
    files = value['original_inventory']
    require(identifier(original_id) and (copy_id is None or identifier(copy_id) and copy_id != original_id) and
            isinstance(files, dict) and all(digest(sha) for sha in files.values()), 'Invalid recovery directory identities or inventory')
    if present(generated):
        require(directory_identity(generated) == copy_id, 'Generated directory identity differs')
    if present(staged):
        require(directory_identity(staged) != original_id and
                (copy_id is None or directory_identity(staged) == copy_id), 'Staged directory identity differs')
    if present(original):
        require(directory_identity(original) == original_id and inventory(original) == files,
                'Protected original directory or inventory differs')
        if present(root):
            require(not present(generated) and not present(staged) and directory_identity(root) == copy_id,
                    'An unrelated directory occupies the original game data path')
            guard()
            rename_for_isolation(root, generated)
        guard()
        rename_for_isolation(original, root)
        value['state'] = 'original-restored'
        write_journal(journal, value)
    require(directory_identity(root) == original_id and inventory(root) == files,
            'Restored original directory or inventory differs')
    for source, name in ((generated, 'generated-saves'), (staged, 'unused-copy')):
        if present(source):
            guard()
            archive_isolated_copy(source, storage/name, root.parent)
    value['state'] = 'complete'
    write_journal(journal, value)
    return dict(status='recovered', game=profile['id'], controller=controller, previous_journal_sha256=original_journal_hash,
                original_data_sha256=tree_digest(files), originals_restored=True)


def restore_pair(output, roots, profile, *, owner_is_active, game_is_running):
    require(isinstance(roots,dict) and set(roots)==set(AREAS), 'Expected separate protected save and preference paths')
    saves, preferences = (Path(roots[area]).absolute() for area in AREAS)
    require(not saves.is_relative_to(preferences) and not preferences.is_relative_to(saves),
            'Protected save and preference directories overlap')
    recovery_controller(Path(output).absolute(),profile,'preferences')
    results = {}
    for area in reversed(AREAS):
        try:
            results[area] = restore(output,roots[area],profile,owner_is_active=owner_is_active,
                                    game_is_running=game_is_running,area=area)
        except (OSError,ValueError,TypeError,KeyError) as error:
            results[area] = dict(status='failed',error=dict(type=type(error).__name__,message=str(error)[:512]))
    restored = all(result.get('originals_restored') is True for result in results.values())
    return dict(status='recovered' if restored else 'failed',game=profile['id'],areas=results,originals_restored=restored)


def check_recovered_area(output, area, result, owner):
    require(isinstance(result,dict),'Expected an area recovery result')
    if result.get('status')=='failed':
        fields(result,'status error')
        error = result['error']
        fields(error,'type message')
        require(isinstance(error['type'],str) and 0<len(error['type'])<=128 and
                isinstance(error['message'],str) and len(error['message'])<=512,'Malformed area recovery error')
        return dict(status='failed',error=error)
    fields(result,'status game controller previous_journal_sha256 original_data_sha256 originals_restored')
    require(result['status']=='recovered' and result['game']==owner['game'] and
            equal(result['controller'],owner['controller']) and result['originals_restored'] is True and
            digest(result['previous_journal_sha256']) and digest(result['original_data_sha256']),
            'Recorded recovery outcome or controller differs')
    storage_name, fixture_name = AREAS[area]
    storage = output/storage_name
    directory_identity(storage)
    journal,sha = load(regular(storage/'save-isolation.json'),limit=JOURNAL_LIMIT)
    fields(journal,'version state root original copy generated original_inventory fixture fixture_inventory original_identity copy_identity')
    root,original,staged,generated,fixture = (PureWindowsPath(journal[key]) for key in
                                             ('root','original','copy','generated','fixture'))
    token = re.fullmatch(r'\.fdkss-([0-9a-f]{32})\.original',original.name)
    require(root.anchor and original.parent==root.parent and token is not None and
            staged==root.with_name(f'.fdkss-{token[1]}.copy') and
            generated==root.with_name(f'.fdkss-{token[1]}.generated') and fixture.name==fixture_name,
            'Archived recovery journal paths differ')
    files = journal['original_inventory']
    copy_id, original_id = journal['copy_identity'],journal['original_identity']
    require(type(journal['version']) is int and journal['version']==2 and journal['state']=='complete' and
            identifier(original_id) and
            (copy_id is None or identifier(copy_id) and copy_id!=original_id) and
            isinstance(files,dict) and all(digest(entry) for entry in files.values()) and
            tree_digest(files)==result['original_data_sha256'],'Completed recovery journal or original inventory differs')
    return dict(status='recovered', original_data_sha256=result['original_data_sha256'],
                previous_journal_sha256=result['previous_journal_sha256'],completed_journal_sha256=sha)


def check_recovery_areas(output, core, owner):
    if owner['version']==1:
        checked = {'saves':check_recovered_area(output,'saves',core,owner)}
    else:
        fields(core,'status game areas originals_restored')
        fields(core['areas'],' '.join(AREAS))
        checked = {area:check_recovered_area(output,area,core['areas'][area],owner) for area in AREAS}
        restored = all(result['status']=='recovered' for result in checked.values())
        require(core['game']==owner['game'] and core['originals_restored'] is restored and
                core['status']==('recovered' if restored else 'failed'),'Paired recovery outcome differs')
    journals = {area:result['completed_journal_sha256'] for area,result in checked.items()
                if result['status']=='recovered'}
    return checked,journals


def record_recovery(output, profile, result, observed_utc):
    timestamp(observed_utc)
    directory_identity(output)
    directory_identity(output/'storage')
    owner,owner_sha = recovery_owner(output,profile)
    _,journals = check_recovery_areas(output,result,owner)
    receipt = dict(result,format=RECOVERY_FORMAT,version=1,observed_utc=observed_utc,
                   executable_sha256=profile['sha256'],owner_sha256=owner_sha,completed_journals=journals)
    write_journal(output/'storage'/RECOVERY_RECEIPT,receipt)
    return receipt


def report_recovery(path):
    path = regular(Path(path)).absolute()
    require(path.name==RECOVERY_RECEIPT and path.parent.name=='storage','Expected the saved recovery receipt')
    value,sha = load(path,limit=JOURNAL_LIMIT)
    require(isinstance(value,dict),'Expected an isolated game recovery receipt')
    output = path.parent.parent
    directory_identity(path.parent)
    profile = select_profile(value['game'],'core-lifecycle')
    owner,owner_sha = recovery_owner(output,profile)
    timestamp(value['observed_utc'])
    linked = 'format' in value
    metadata = {'observed_utc'}
    if linked:
        metadata.update(('format','version','executable_sha256','owner_sha256','completed_journals'))
        require(value['format']==RECOVERY_FORMAT and type(value['version']) is int and value['version']==1 and
                value['owner_sha256']==owner_sha and value['executable_sha256']==profile['sha256'],
                'Linked recovery owner or game pin differs')
    core = {key:entry for key,entry in value.items() if key not in metadata}
    areas,journals = check_recovery_areas(output,core,owner)
    require(not linked or equal(value['completed_journals'],journals),'Linked completed recovery journal differs')
    return dict(status=core['status'],receipt=str(path),sha256=sha,game=profile['id'],
                executable_sha256=profile['sha256'],observed_utc=value['observed_utc'],
                controller=owner['controller'],final_journal_links_recorded=linked,areas=areas)
