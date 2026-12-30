"""Export already accepted owned-copy declarations, independently of RTTI recovery.

This catalog does not discover fields, adapt builds or approve native calls.
"""
import hashlib
from pathlib import Path
import re

# Deliberate separate pins: updating another profile cannot promote this catalog.
BUILDS={
    'sky1':('sora_1st.exe', '4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf'),
    'sky2':('sora_2nd.exe', 'd8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf'),
    'ysx':('ysx.exe', '224df0db3e0867cc83d4f71b2e3e78f71f47c430899c76b9beb12da5403ae246'),
    'ysxpn':('ysx_pn.exe', '34badc3071d5c571524a2234ad64a4c4251214de578eaa18c04b96432501765e'),
    'daybreak1':('kuro.exe', '089f044affe12fee66f34f9c6e9d21a0a3104dbc4599cdde91539bd5c130b22a'),
    'daybreak2':('kuro2.exe', '2a35c40bc24f3b6f13f1eca8916b24fe9994c14faf46602242682a67622f4e27'),
    'kyoto':('kyoto_xanadu.exe', '3316e4377cce06b9d2884942756198f1b5ed47b185b44c6794e8cf9f0eee9610'),
    'horizon':('kai.exe', 'd9df0a5174284cfa541eaa244109bb19ff252acd68375532ed59ccff7bd8c58b'),
}
NON_SKY=('ysx','ysxpn','daybreak1','daybreak2','horizon','kyoto')
INTEGER_HEALTH=('daybreak1','daybreak2','horizon')
RUNTIME_FIELDS = ('mod_name', 'version', 'json_null')
RUNTIME_FUNCTIONS = (
    'on', 'off', 'request_self_reload', 'reload_status',
    'log', 'call', 'invoke', 'binding_kind', 'bindings', 'binding_signature',
    'bind_key', 'unbind_key', 'delay', 'every', 'cancel_timer',
    'combat_observation_capabilities', 'observe_combat', 'on_combat_resource_change',
    'save_new_data', 'read_data', 'list_data', 'decode_json', 'encode_json', 'json_array',
    'publish_mod_snapshot', 'read_mod_snapshot', 'observe_mod_snapshot', 'send_mod_event', 'on_mod_event',
    'compiled_functions', 'compiled_parameters_at',
)
RUNTIME_ANNOTATION = 'lua_runtime.lua'
RUNTIME_GLOBAL = ['---@type FDKLuaRuntime', 'fdk = fdk or {}']

SPECS=(
    ('application_state','application_state.lua',NON_SKY,('application_state_snapshot','observe_application_state')),
    ('application_viewport','application_viewport.lua',('kyoto',),('application_viewport_snapshot','observe_application_viewport')),
    ('application_timing','application_timing.lua',('ysx','ysxpn'),('application_timing_snapshot',)),
    ('framework_timing','framework_timing.lua',('daybreak1','daybreak2','horizon','kyoto'),('framework_timing_snapshot',)),
    ('current_scene','current_scene.lua',NON_SKY,('current_scene_snapshot','observe_current_scene')),
    ('scene_inventory','scene_inventory.lua',NON_SKY,('scene_inventory_snapshot','scene_tree_snapshot','scene_paths_snapshot',
        'observe_scene_paths','scene_actor_class_ancestry','observe_scene_actor_class')),
    ('nordics_boss_actor','nordics_boss_actor.lua',('ysx','ysxpn'),('nordics_boss_actor_snapshot',)),
    ('scene_actors','scene_actors.lua',('ysx','ysxpn'),('scene_actors_snapshot',)),
    ('scene_actor_metadata','scene_actor_metadata.lua',NON_SKY,('scene_actor_metadata_snapshot',
        'scene_actor_name_count','observe_scene_actor_name_count')),
    ('scene_actor_spatial','scene_actor_spatial.lua',NON_SKY,('scene_actor_spatial_snapshot',)),
    ('scene_actor_details','scene_actor_details.lua',NON_SKY,('scene_actor_details_snapshot','scene_actor_tree_details_snapshot',
        'scene_actor_page','scene_actor_page_by_path','nearby_scene_actors','scene_actor_pair_distance',
        'scene_actor_transform_snapshot','observe_scene_actor_transform','scene_actor_query','scene_actor_slot_query',
        'scene_actor_slots_by_path','copy_scene_actor_at_path','observe_scene_actor_at_path','bind_scene_actor_pose','scene_actor_region')),
    ('scene_actor_slot_health','scene_actor_slot_health.lua',('ysx','ysxpn'),('scene_actor_health_at_path',)),
    ('scene_actor_slot_keys','scene_actor_slot_keys.lua',('kyoto',),('scene_actor_keys_at_path',)),
    ('scene_actor_selector_page','scene_actor_selector_page.lua',('kyoto',),
        ('copy_scene_actor_pose_with_selector','observe_scene_actor_pose_with_selector')),
    ('scene_actor_by_selector','scene_actor_by_selector.lua',('kyoto',),
        ('find_scene_actor_by_selector','observe_scene_actor_by_selector')),
    ('controlled_character','controlled_character.lua',('ysx','ysxpn','daybreak1','daybreak2','horizon'),
        ('controlled_character_snapshot','controlled_character_scene_snapshot','controlled_character_slot','nearby_player_actors',
         'player_waypoint','observe_controlled_character','player_location_snapshot','bind_player_location','observe_player_region')),
    ('controlled_character_health','controlled_character_health.lua',('ysx','ysxpn',*INTEGER_HEALTH),('controlled_character_health_snapshot',
        'observe_controlled_character_health')),
    ('player_resources','player_resources.lua',('horizon','daybreak1','daybreak2'),('player_resources','observe_player_resources')),
    ('player_health','player_resources.lua',('kyoto',),('player_resources','observe_player_resources')),
    ('turn_battle','turn_battle.lua',('horizon','daybreak1','daybreak2'),('turn_battle_snapshot','observe_turn_battle')),
    ('wave_battle','wave_battle.lua',('kyoto',),('wave_battle_snapshot','observe_wave_battle')),
    ('controlled_party_member','controlled_party_member.lua',('ysx','ysxpn'),('controlled_party_member_snapshot',
        'observe_controlled_party_member')),
    ('party_member','party_member.lua',('ysx','ysxpn'),('party_member_snapshot','observe_party_member')),
)


def selected(profile):
    game=profile.get('id') if isinstance(profile,dict) else None
    if game not in BUILDS or (profile.get('executable'),profile.get('sha256'))!=BUILDS[game]:
        raise ValueError('No copied-API catalog for this exact game/build')
    return game


def combat_observation_catalog(profile):
    game = selected(profile)
    capabilities = {capability for capability, _, games, _ in SPECS if game in games}
    streams = {}
    if game in ('sky1', 'sky2'):
        streams['activity'] = dict(basis='battle_activity')
        capabilities.add('player_resources')
    if 'turn_battle' in capabilities:
        streams['activity'] = dict(basis='turn_battle')
    elif 'wave_battle' in capabilities:
        streams['activity'] = dict(basis='wave_battle')
    if 'player_resources' in capabilities:
        streams['resources'] = dict(basis='player_resources', values=['hp', 'ep', 'cp'])
    elif 'player_health' in capabilities:
        streams['resources'] = dict(basis='player_health', values=['hp'])
    elif 'controlled_party_member' in capabilities:
        streams['resources'] = dict(basis='controlled_party_member', values=['hp'])
    if 'party_member' in capabilities:
        streams['party_resources'] = dict(basis='party_member', values=['hp'], party_ids=[1, 2])
    result = dict(streams=streams, action_attribution=False,
                  runtime_check='fdk.combat_observation_capabilities')
    if game in ('sky1', 'sky2'):
        result['resource_changes'] = 'status.resource_change'
        result['resource_target_status'] = 'roster_status_word'
    return result


def annotation(data,functions):
    if not 1<=len(data)<=65536:raise ValueError('Annotation input exceeds bounds')
    text=data.decode('utf8');found=[]
    for line in text.splitlines():
        line=line.strip()
        if not line or line.startswith('--'):continue
        match=re.fullmatch(r'function fdk\.([a-z_]+)\(([a-z_]+(?:\s*,\s*[a-z_]+)*)?\) end',line)
        if match:found.append(match[1]);continue
        if not re.fullmatch(r'local fdk\s*=\s*\{\}|return fdk',line):
            raise ValueError('Only comment/empty editor declarations may enter this SDK')
    if tuple(found)!=functions:raise ValueError('Annotation functions differ from accepted copied API')
    return text


def read_annotation(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Regular project annotation required: ' + path.name)
    # Read one byte beyond the bound, without trusting the file's size alone.
    with path.open('rb') as stream:
        return stream.read(65537)


def runtime_declarations(data):
    """Validate the common stub and return the class declarations for SDK composition."""
    if not 1 <= len(data) <= 65536:
        raise ValueError('Runtime annotation input exceeds bounds')
    lines = data.decode('utf8').splitlines()
    if lines[-2:] != RUNTIME_GLOBAL or any(
            line.strip() and not line.strip().startswith('---@') for line in lines[:-2]):
        raise ValueError('Only editor declarations may enter the runtime annotation')
    body = lines[:-2]
    class_marker = '---@class FDKLuaRuntime'
    if body.count(class_marker) != 1:
        raise ValueError('Expected one FDKLuaRuntime class')
    fields = re.findall(r'^---@field (\w+) (.+)$', '\n'.join(body[body.index(class_marker)+1:]), re.MULTILINE)
    expected = RUNTIME_FIELDS + RUNTIME_FUNCTIONS
    if tuple(name for name, _ in fields) != expected or tuple(
            name for name, shape in fields if shape.startswith('fun(')) != RUNTIME_FUNCTIONS:
        raise ValueError('Runtime annotation fields differ from the shared Lua API')
    declarations = {name: shape.partition(' # ')[0] for name, shape in fields}
    if (declarations['request_self_reload'] != 'fun():boolean' or
            declarations['reload_status'] != 'fun():"inactive"|"idle"|"queued"|"failed"'):
        raise ValueError('Runtime reload signatures differ from the shared Lua API')
    return body


def catalog(profile,annotation_root):
    game=selected(profile);root=Path(annotation_root);operations=[];assets={}
    runtime_path = 'lua/' + RUNTIME_ANNOTATION
    runtime = read_annotation(root / RUNTIME_ANNOTATION)
    runtime_declarations(runtime)
    assets[runtime_path] = runtime
    runtime_info = dict(annotation=runtime_path, annotation_sha256=hashlib.sha256(runtime).hexdigest(),
                        lua_functions=['fdk.' + name for name in RUNTIME_FUNCTIONS],
                        lua_fields=['fdk.' + name for name in RUNTIME_FIELDS])
    for capability,name,games,functions in SPECS:
        if game not in games:continue
        data=read_annotation(root/name)
        annotation(data,functions);relative='lua/'+name;assets[relative]=data
        binding='engine.'+capability
        if capability=='controlled_character_health' and game in INTEGER_HEALTH:
            binding='engine.controlled_character_health_i32'
        if capability=='player_health':
            binding='engine.player_health_sample'
        operations.append(dict(capability=capability,binding=binding,
            lua_functions=['fdk.'+function for function in functions],annotation=relative,
            annotation_sha256=hashlib.sha256(data).hexdigest(),values_owned=True,
            atomic=False,retained_references=False,native_receiver_calls=False))
        if capability=='current_scene':
            operations[-1]['observer_bindings']=[binding,'engine.scene_load']
        if capability=='scene_inventory' and game in ('ysx','ysxpn'):
            operations[-1]['actor_group_count_binding']='engine.scene_tree_groups'
            operations[-1]['actor_group_member_count_binding']='engine.scene_tree_group_members'
        if capability=='scene_actor_details' and game in (*INTEGER_HEALTH, 'kyoto'):
            operations[-1]['selected_actor_health_properties']={
                'binding':'engine.scene_actor_selected_health_page','names':['hp','max_hp'],'type':'integer'}
        if capability in ('scene_actor_selector_page','scene_actor_by_selector'):
            operations[-1]['observer_bindings']=[binding,'engine.current_scene','engine.scene_load']
        if capability=='scene_actor_details' and game in INTEGER_HEALTH:
            operations[-1]['selected_actor_resource_properties']={
                'binding':'engine.scene_actor_selected_resources_page',
                'names':['hp','max_hp','ep','max_ep','cp','max_cp'],'type':'integer'}
        if capability=='scene_actor_details' and game in ('ysx','ysxpn'):
            operations[-1]['selected_actor_health_properties']={
                'binding':'engine.scene_actor_selected_nordics_health_page','names':['hp','max_hp'],'type':'number'}
        if capability=='controlled_character':
            operations[-1]['locator_binding']='engine.controlled_character_slot'
            operations[-1]['location_reader_bindings']=['engine.controlled_character_location','engine.current_scene','engine.scene_load']
        if capability=='player_resources':
            operations[-1]['observer_bindings']=['engine.player_resource_sample','engine.current_scene','engine.scene_load']
        if capability=='player_health':
            operations[-1]['observer_bindings']=[binding,'engine.current_scene','engine.scene_load']
    report=dict(format='fdkss.copied-api-sdk',version=1,game_profile=game,
        executable=profile['executable'],build_sha256=profile['sha256'],lua_runtime=runtime_info,copied_operations=operations,
        combat_observation=combat_observation_catalog(profile),
        catalog_scope='six-non-Sky-copied-adapters',
        catalog_status='use-existing-full-Sky-SDK' if game.startswith('sky') else 'listed-accepted-copy-contracts',
        catalog_basis='Shared project Lua runtime and previously accepted copied-value contracts; no current process observed',
        native_properties=[],native_methods=[],native_calls=[],runtime_support_inferred=False,
        limitations=['Editor declarations only; do not execute these stubs as a mod.',
            'Check the active runtime capabilities before using the listed engine operations.',
            'Sky copied/engine declarations remain in the existing full Sky SDK; this catalog covers the six non-Sky copy adapters.',
            'No fields, offsets, callable receiver ABI, retained identity, lifetime, atomicity or new live acceptance.'])
    return report,assets
