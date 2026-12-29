"""Export FDK MSVC RTTI, vtables and verified property SDKs without running a game."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import tempfile


SKY1_HASH = '4f84cb3be200cfd0485d9d6b2fec0ba70a63d73d3fb8a29a515e3a7abdbf13cf'
SKY2_HASH = 'd8b2911d1576216bdc22d070550e4f531e105de7ed2981885849669f4acf8aaf'
ROOT_TYPES = {
    'application': '.?AVApplication@sora@@', 'framework': '.?AVFramework@fdk@@',
    'fieldmap': '.?AVManager@fieldmap@sora@@', 'scene': '.?AVScene@fieldmap@sora@@',
    'player_controller': '.?AVPlayer@fieldmap@sora@@', 'player': '.?AVActor@chara@sora@@',
    'actor': '.?AVActor@fdk@@',
    'script_manager': '.?AVManager@script@sora@@',
    'player_model': '.?AVModel@fdk@@',
}


def verified_native_scalars(pe, game):
    profiles = {
        'sky1': (0x3d7620, 0x817cf0, 'abec2cb1908714dc80320f08449a2742eaa7fcbd003f2285f9f5c5169c508973'),
        'sky2': (0x4c4510, 0xb30f70, '2f33140eb2e02c6836c9f6e05b61cbf1dcb75dedd7d617203bff6b1a9925cb87'),
    }
    if game not in profiles or pe.FILE_HEADER.Machine != 0x8664:
        raise ValueError('native scalar export requires a supported AMD64 profile')
    handler, sign_mask, digest = profiles[game]
    if not any(s.Characteristics & 0x20000000 and s.VirtualAddress <= handler and
               handler + 139 <= s.VirtualAddress + s.Misc_VirtualSize for s in pe.sections):
        raise ValueError('native absolute-value handler is outside executable sections')
    code = pe.get_data(handler, 139)
    if len(code) != 139 or hashlib.sha256(code).hexdigest() != digest:
        raise ValueError('native absolute-value handler body changed')
    if handler + 106 + struct.unpack_from('<i', code, 102)[0] != sign_mask or pe.get_data(sign_mask, 16) != struct.pack('<4I', *([0x7fffffff] * 4)):
        raise ValueError('native absolute-value sign mask changed')
    return [dict(binding='engine.native_abs', class_name='.?AVCommandSys@script@sora@@',
                 group=0, command=39, handler_rva=hex(handler), verified_signature=True,
                 native_abi='RCX=command object; RDX=Thread storage; native return register ignored',
                 scalar_result='Copied tagged scalar from Thread+0x14', input_count=1,
                 input_types=['signed integer in [-536870911,536870911]', 'finite VM float'],
                 body_size=len(code), body_sha256=digest, sign_mask_rva=hex(sign_mask),
                 limitations='One pinned scalar signature; no arbitrary native or actor-context execution.')]


def verified_native_selections(pe, game):
    entries = {'sky1': (0x3d7310, 0x3d7430), 'sky2': (0x4c4200, 0x4c4320)}
    if game not in entries or pe.FILE_HEADER.Machine != 0x8664:
        raise ValueError('native selection export requires a supported AMD64 profile')
    source = Path(__file__).resolve().parents[1] / 'src/windows/native_select_profiles.inc'
    if not source.is_file():
        source = Path(__file__).with_name('native_select_profiles.inc')
    pins = source.read_text()
    rows = []
    for operation, command, handler in zip(('min', 'max'), (25, 26), entries[game]):
        match = re.search(operation + r'_code\[\]="([0-9a-f]+)"', pins)
        if not match:
            raise ValueError('missing native selection body pin')
        code = bytes.fromhex(match[1])
        if len(code) != 280 or pe.get_data(handler, len(code)) != code or not any(
                section.Characteristics & 0x20000000 and section.VirtualAddress <= handler and
                handler + len(code) <= section.VirtualAddress + section.Misc_VirtualSize for section in pe.sections):
            raise ValueError('native selection body changed or is outside executable sections')
        rows.append(dict(binding='engine.native_' + operation, class_name='.?AVCommandSys@script@sora@@',
            group=0, command=command, handler_rva=hex(handler), verified_signature=True,
            native_abi='RCX=command object; RDX=private Thread storage; native return register ignored',
            scalar_result='Selected original tagged argument copied from Thread+0x14; ties choose second argument',
            input_count=2, input_types=['signed 30-bit integer', 'finite normal/zero VM float'],
            comparison='Integer comparison for two integers; float32 conversion for mixed/float inputs',
            body_size=len(code), body_sha256=hashlib.sha256(code).hexdigest(),
            limitations='Direct private-storage and bounded synchronous VM invocation; no async/wait, arbitrary native or actor-context execution.'))
    return rows


def verified_native_square_roots(pe, game):
    entries = {'sky1': 0x3d71c0, 'sky2': 0x4c40b0}
    if game not in entries or pe.FILE_HEADER.Machine != 0x8664:
        raise ValueError('native sqrt export requires a supported AMD64 profile')
    source = Path(__file__).resolve().parents[1] / 'src/windows/native_sqrt_profiles.inc'
    if not source.is_file():
        source = Path(__file__).with_name('native_sqrt_profiles.inc')
    match = re.search('sqrt_' + game + r'_code\[\]="([0-9a-f]+)"', source.read_text())
    if not match:
        raise ValueError('missing native sqrt body pin')
    code = bytes.fromhex(match[1]); handler = entries[game]
    if len(code) != 138 or pe.get_data(handler, len(code)) != code or not any(
            section.Characteristics & 0x20000000 and section.VirtualAddress <= handler and
            handler + len(code) <= section.VirtualAddress + section.Misc_VirtualSize for section in pe.sections):
        raise ValueError('native sqrt body changed or is outside executable sections')
    return [dict(binding='engine.native_sqrt', class_name='.?AVCommandSys@script@sora@@',
        group=0, command=23, handler_rva=hex(handler), verified_signature=True, input_count=1,
        native_abi='RCX=command object; RDX=private Thread storage; native return register ignored',
        scalar_result='Copied tagged VM float from Thread+0x14',
        input_types=['nonnegative signed 30-bit integer', 'nonnegative finite normal/zero VM float'],
        body_size=len(code), body_sha256=hashlib.sha256(code).hexdigest(),
        limitations='Negative domain and external CRT error path refused; no async/wait or actor-context invocation.')]


def verified_native_resource_setters(pe, game):
    source = Path(__file__).resolve().parents[1] / 'src/windows/resource_setter_profiles.inc'
    # Installed SDK tools carry the same pins beside the exporter.
    if not source.is_file():
        source = Path(__file__).with_name('resource_setter_profiles.inc')
    match = re.search(r'inline constexpr SetterProfile\s+' + game + r'_setter\{(0x[0-9a-f]+),\s*((?:"[0-9a-f]+"\s*)+)\};', source.read_text())
    if not match:
        raise ValueError('missing native resource setter profile')
    entry = int(match[1], 16)
    code = bytes.fromhex(''.join(re.findall(r'"([0-9a-f]+)"', match[2])))
    if pe.get_data(entry, len(code)) != code:
        raise ValueError('native resource setter body or dispatch tables changed')
    return [dict(binding='engine.set_player_resource', entry_rva=hex(entry),
                 verified_signature=True, body_and_tables_size=len(code),
                 body_and_tables_sha256=hashlib.sha256(code).hexdigest(),
                 native_abi='RCX=status data; EDX=selector; R8D=signed 32-bit requested value; native return ignored',
                 selected_paths=[dict(name=name,selector=selector,status_offset=hex(offset)) for name,selector,offset in
                                 [('hp',7,0xc),('ep',9,0x14),('cp',11,0x1c)]],
                 result='Requested resource clamped to [0, maximum], copied after native execution',
                 observation=dict(hook='status.resource_change', observer_only=True, selectors=list(range(7,13)),
                     operations={'set':[7,9,11],'add':[8,10,12]},
                     additive_semantics='32-bit wrap before signed clamp; copied post value is authoritative',
                     pre_arguments=['diagnostic_status_address','opaque_status_word','level','resource','operation','signed_request','before','before_maximum'],
                     post_arguments=['same copied pre arguments','after_or_nil','after_maximum_or_nil','error_if_copy_failed'],
                     limitations='Owner-thread native game calls only; copied values, no persistent receiver; no argument/result replacement. Explicit native APIs bypass observers.'),
                 limitations='Only the three selected paths are callable. Status has no verified RTTI or public pointer handle.')]


def verified_native_status_getters(pe, game):
    if game not in ('sky1', 'sky2') or pe.FILE_HEADER.Machine != 0x8664:
        raise ValueError('native status export requires a supported AMD64 profile')
    source = Path(__file__).resolve().parents[1] / 'src/windows/player_resources_profiles.inc'
    if not source.is_file():
        source = Path(__file__).with_name('player_resources_profiles.inc')
    match = re.search(r'inline constexpr Profile\s+' + game +
                      r'\{(0x[0-9a-f]+),(0x[0-9a-f]+),(0x[0-9a-f]+),\s*"([0-9a-f]+)"\};', source.read_text())
    if not match:
        raise ValueError('missing native status getter profile')
    entry = int(match[3], 16)
    code = bytes.fromhex(match[4])
    if pe.get_data(entry, len(code)) != code:
        raise ValueError('native status getter body or dispatch tables changed')
    if not any(s.Characteristics & 0x20000000 and s.VirtualAddress <= entry and
               entry + len(code) <= s.VirtualAddress + s.Misc_VirtualSize for s in pe.sections):
        raise ValueError('native status getter is outside executable sections')
    table, indices = (108, 156) if game == 'sky1' else (140, 196)
    paths = []
    for selector, offset in [(0,4),(7,12),(9,20),(11,28),(80,36),(81,40),(82,44),(83,48),(84,52)]:
        target = struct.unpack_from('<I', code, table + code[indices + selector]*4)[0]
        if not entry <= target <= entry + len(code) - 4 or code[target-entry:target-entry+4] != bytes([0x8b,0x41,offset,0xc3]):
            raise ValueError('native status selected leaf path changed')
        paths.append(dict(selector=selector, status_offset=hex(offset), branch_rva=hex(target)))
    return [dict(binding='engine.character_status_value', owner_class=ROOT_TYPES['player'],
                 entry_rva=hex(entry), verified_signature=True,
                 signature='std::uint32_t (const void* status, std::uint32_t selector)',
                 native_abi='RCX=transient status pointer; EDX=selector; EAX=raw uint32 result',
                 body_and_tables_size=len(code), body_and_tables_sha256=hashlib.sha256(code).hexdigest(),
                 selected_paths=paths, effects='Selected paths read one uint32; no writes or external calls.',
                 limitations='Only nine selected paths; no Status RTTI, retained pointers, named stat semantics or other-selector ABI claims.')]


def recover(pe):
    image = pe.get_memory_mapped_image()
    base = pe.OPTIONAL_HEADER.ImageBase
    size = len(image)

    def unpack(fmt, rva):
        length = struct.calcsize(fmt)
        if rva < 0 or rva + length > size:
            raise ValueError('out of image')
        return struct.unpack_from(fmt, image, rva)

    def name(rva):
        if not 0 < rva < size - 16:
            raise ValueError('invalid type descriptor')
        end = image.find(b'\0', rva + 16, min(size, rva + 16 + 512))
        if end < 0:
            raise ValueError('unterminated RTTI name')
        value = image[rva + 16:end].decode('ascii')
        if not re.fullmatch(r'\.\?A[VU][A-Za-z0-9_?$@]+', value):
            raise ValueError('invalid RTTI name')
        return value

    code_ranges = [(s.VirtualAddress, s.VirtualAddress + s.Misc_VirtualSize)
                   for s in pe.sections if s.Characteristics & 0x20000000]

    def executable(rva):
        return any(start <= rva < end for start, end in code_ranges)

    classes, locators = {}, {}
    for section in pe.sections:
        if not section.Characteristics & 0x40000000 or section.Characteristics & 0x20000000:
            continue
        start = section.VirtualAddress
        stop = min(size - 24, start + min(section.Misc_VirtualSize, section.SizeOfRawData))
        for rva in range(start, stop + 1, 4):
            if image[rva:rva + 4] != b'\x01\0\0\0':
                continue
            signature, offset, constructor, td, hierarchy, self_rva = unpack('<6I', rva)
            if signature != 1 or self_rva != rva:
                continue
            try:
                type_name = name(td)
                hs, attributes, count, array = unpack('<4I', hierarchy)
                if hs != 0 or not 1 <= count <= 1024:
                    continue
                bases = []
                for index in range(count):
                    descriptor, = unpack('<I', array + index * 4)
                    base_td, contained, member, vbtable, displacement, flags = unpack('<IIiiiI', descriptor)
                    bases.append({'class': name(base_td), 'contained_bases': contained,
                                  'member_displacement': member, 'vbtable_displacement': vbtable,
                                  'virtual_displacement': displacement, 'attributes': flags})
            except (ValueError, UnicodeDecodeError, struct.error):
                continue
            entry = classes.setdefault(type_name, {'name': type_name, 'type_descriptor_rva': hex(td),
                                                   'bases': bases, 'vtables': []})
            locators[rva] = (entry, offset, constructor)

    # Vtable[-1] stores an absolute COL pointer. Enumerate image-aligned references.
    for section in pe.sections:
        if section.Characteristics & 0x20000000 or not section.Characteristics & 0x40000000:
            continue
        start = (section.VirtualAddress + 7) & ~7
        stop = min(size - 16, section.VirtualAddress + min(section.Misc_VirtualSize, section.SizeOfRawData))
        for rva in range(start, stop, 8):
            locator_va, = unpack('<Q', rva)
            locator = locators.get(locator_va - base)
            if not locator:
                continue
            methods = []
            for index in range(512):
                if rva + 8 + index * 8 + 8 > size:
                    break
                va, = unpack('<Q', rva + 8 + index * 8)
                if not executable(va - base):
                    break
                methods.append({'slot': index, 'rva': hex(va - base), 'signature': 'unknown'})
            if methods:
                entry, offset, constructor = locator
                entry['vtables'].append({'rva': hex(rva + 8), 'subobject_offset': offset,
                                         'constructor_displacement': constructor,
                                         'methods': methods,
                                         'termination': 'bounded executable-pointer scan; boundary unverified'})
    return sorted(classes.values(), key=lambda entry: entry['name'])


def verified_properties(schema):
    pattern = re.compile(r'^FDKSS_PROPERTY\((\w+), (\w+), (0x[0-9a-f]+), (FDKSS_\w+), (\w+), (true|false)\)$')
    properties = []
    for line in schema.read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('//'):
            continue
        match = pattern.fullmatch(line)
        if not match:
            raise ValueError(f'invalid schema entry: {line}')
        root, name, offset, kind, storage, writable = match.groups()
        properties.append({'root': root, 'class': ROOT_TYPES[root], 'name': name,
                           'offset': int(offset, 16), 'value_type': kind,
                           'storage': storage, 'writable': writable == 'true', 'verified': True})
        if storage == 'computed_resource':
            status_offset={'hp':12,'max_hp':16,'ep':20,'max_ep':24,'cp':28,'max_cp':32}[name]
            properties[-1].update(computed=True, offset=None, source_offset=int(offset,16),
                status_offset=status_offset, expression='character.resources().' + name,
                constraints='Fresh exact Chara reference, pinned getter, revalidated copied status chain; hp/ep/cp use restricted native clamp setter, maxima read-only.')
        if storage == 'computed_yaw':
            properties[-1].update(computed=True, offset=None, source_offset=int(offset, 16),
                                  expression='remainder(2*atan2(rotation_y,rotation_w),2*pi)',
                                  constraints='Finite upright quaternion; setter preserves position via set_placement; no automatic undo.')
    return properties


def verified_methods(schema):
    pattern = re.compile(r'^FDKSS_METHOD\((\w+), (0x[0-9a-f]+), (0x[0-9a-f]+), (FDKSS_\w+)\)$')
    methods = []
    for line in schema.read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('//'):
            continue
        match = pattern.fullmatch(line)
        if not match:
            raise ValueError(f'invalid method schema entry: {line}')
        name, slot, rva, kind = match.groups()
        result = 'void' if kind == 'FDKSS_NIL' else 'const char*' if kind == 'FDKSS_STRING' else 'std::uint32_t'
        methods.append({'class': ROOT_TYPES['player'], 'name': name, 'slot': int(slot, 16) // 8,
                        'rva': rva, 'value_type': kind, 'cpp_return_type': result,
                        'signature': result + ' (void* actor)', 'verified': True})
        if name == 'set_native_state_byte':
            methods[-1].update(cpp_arguments='void* actor, std::uint8_t value',
                signature='void (void* actor, std::uint8_t value)', lua_arguments=['value'],
                effects='Writes one raw character state byte through the pinned virtual setter; no automatic undo.')
    placement_schema = schema.with_name(schema.name.replace('_methods.inc', '_placement.inc'))
    for line in placement_schema.read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('//'):
            continue
        match = re.fullmatch(r'FDKSS_PLACEMENT\((\w+), (0x[0-9a-f]+)\)', line)
        if not match:
            raise ValueError(f'invalid placement schema entry: {line}')
        name, rva = match.groups()
        methods.append({'class': ROOT_TYPES['player'], 'name': name, 'slot': None,
                        'rva': rva, 'value_type': 'FDKSS_NIL', 'cpp_return_type': 'void',
                        'signature': 'void (void* actor, const Placement* placement)',
                        'verified': True, 'lua_arguments': ['x', 'y', 'z', 'yaw_radians'],
                        'effects': 'Sets current/previous position, yaw quaternion and clears interpolation; no automatic undo.'})
    actor_schema = schema.with_name(schema.name.replace('_methods.inc', '_actor_methods.inc'))
    for line in actor_schema.read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('//'):
            continue
        match = re.fullmatch(r'FDKSS_ACTOR_METHOD\((\w+), (0x[0-9a-f]+), (0x[0-9a-f]+)\)', line)
        if not match:
            raise ValueError(f'invalid actor method schema entry: {line}')
        name, slot, rva = match.groups()
        methods.append({'class': ROOT_TYPES['actor'], 'name': name, 'slot': int(slot, 16) // 8,
                        'rva': rva, 'value_type': 'FDKSS_NUMBER', 'cpp_return_type': 'const float*',
                        'signature': 'const float* (void* actor)', 'verified': True,
                        'lua_result_count': 16, 'effects': 'Copies 16 finite floats in engine matrix order; no pointer escapes to Lua.'})
    type_schema = schema.with_name(schema.name.replace('_methods.inc', '_actor_types.inc'))
    for line in type_schema.read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('//'):
            continue
        match = re.fullmatch(r'FDKSS_ACTOR_TYPE\((0x[0-9a-f]+), (0x[0-9a-f]+), (0x[0-9a-f]+), (0x[0-9a-f]+), (0x[0-9a-f]+), (0x[0-9a-f]+), (0x[0-9a-f]+), "([^"]+)"\)', line)
        if not match:
            raise ValueError(f'invalid actor type schema entry: {line}')
        table, name_rva, id_rva, flags_rva, text, ident, flags, class_name = match.groups()
        for slot, name, rva in ((1, 'type_name', name_rva), (2, 'type_id', id_rva), (3, 'type_flags', flags_rva)):
            if any(m['class'] == class_name and m['name'] == name for m in methods):
                continue
            result = 'const char*' if slot == 1 else 'std::uint32_t'
            symbol = re.match(r'\.\?AV(\w+)@', class_name).group(1) + '_' + name
            methods.append({'class': class_name, 'name': name, 'cpp_name': symbol, 'slot': slot,
                            'rva': rva, 'vtable_rva': table, 'value_type': 'FDKSS_STRING' if slot == 1 else 'FDKSS_INTEGER',
                            'cpp_return_type': result, 'signature': result + ' (void* actor)', 'verified': True,
                            'expected_string_rva': text if slot == 1 else None,
                            'expected_value': None if slot == 1 else int(ident if slot == 2 else flags, 16)})
    return methods


def write_sdk(directory, properties, methods, game='sky1', runtime_lua=None):
    from copied_api_sdk import RUNTIME_ANNOTATION, read_annotation, runtime_declarations

    if runtime_lua is None:
        annotation = Path(__file__).resolve().parents[1] / 'include/fdkss' / RUNTIME_ANNOTATION
        runtime_lua = runtime_declarations(read_annotation(annotation))
    header = ['// Generated verified layout prefixes. Not complete engine types or safe object handles.',
              '#pragma once', '#include <cstddef>', '#include <cstdint>',
              f'namespace fdkss::{game}::sdk {{']
    lua = [*runtime_lua, '-- Generated verified properties, including inherited Actor transforms.',
           '---@class FDKClassBase', '---@field name string', '---@field contained_bases integer',
           '---@field member_offset integer', '---@field vbtable_offset integer',
           '---@field virtual_displacement integer', '---@field attributes integer',
           '---@class FDKClassInfo', '---@field name string', '---@field count integer',
           '---@field flags integer', '---@field object_offset integer', '---@field constructor_offset integer',
           '---@field bases FDKClassBase[]',
           '---@class FDKModelInfo', '---@field name string', '---@field format_version integer',
           '---@field mesh_count integer', '---@field node_count integer']
    lua += ['---@class FDKPropertyDeclaration','---@field name string','---@field type string',
            '---@field writable boolean','---@field conditional_write boolean','---@field components? string[]',
            '---@class FdkPropertySnapshot', '---@field root string',
            '---@field values table<string,string|number|boolean|number[]>', '---@field atomic false']
    lua += ['---@class FDKActorMethodDeclaration','---@field name string','---@field receiver "actor"|"character"',
            '---@field argument_count integer','---@field result_type string','---@field result_count integer',
            '---@field mutates boolean']
    lua += ['---@class FDKActorSceneLocations','---@field count integer Observed slot occurrences.',
            '---@field locations {direct_slot:integer,path:{class_name:string,ordinal:integer}[]}[]',
            '---@field truncated boolean','---@field atomic false']
    lua += ['---@class FDKSceneActorSlotPose','---@field path {class_name:string,ordinal:integer}[]',
            '---@field direct_slot integer','---@field class_name string','---@field first_name string',
            '---@field position number[]','---@field rotation_xyzw number[]','---@field atomic false',
            '---@class FDKSceneActorSlotSample','---@field state "present"|"missing"|"absent"',
            '---@field scene_kind? string','---@field scene_value? string',
            '---@field pose? FDKSceneActorSlotPose','---@field atomic false']
    lua += ['---@alias FDKPoseFailure "scene_changed"|"scene_unavailable"|"slot_count_changed"|"no_match"|"reference_changed"|"read_failed"',
            '---@alias FDKPoseReader fun():(FDKSceneActorSlotPose?,FDKPoseFailure?)']
    lua += ['---@class FDKPlayerLocation',
            '---@field scene_kind "map_id"', '---@field scene_value string',
            '---@field position number[]', '---@field atomic false',
            '---@alias FDKPlayerLocationFailure "scene_changed"|"scene_unavailable"|"selection_changed"|"reference_changed"|"player_unavailable"|"read_failed"',
            '---@alias FDKPlayerLocationReader fun():(FDKPlayerLocation?,FDKPlayerLocationFailure?)']
    lua += ['---@class FDKBoundInventoryItem',
            '---@field initial_count integer', '---@field count integer',
            '---@field count_delta integer Current count minus the count at binding.',
            '---@field initial_acquisition_mark? boolean', '---@field acquisition_mark? boolean',
            '---@class FDKPlayerInventory',
            '---@field map_id string', '---@field items table<integer,FDKBoundInventoryItem>', '---@field atomic false',
            '---@alias FDKPlayerInventoryFailure "scene_changed"|"scene_unavailable"|"selection_changed"|"reference_changed"|"player_unavailable"|"inventory_unavailable"|"read_failed"',
            '---@alias FDKPlayerInventoryReader fun():(FDKPlayerInventory?,FDKPlayerInventoryFailure?)']
    lua += ['---@class FDKGuardedSceneSlotSample',
            '---@field state "unique"|"missing"|"absent"','---@field count integer',
            '---@field values? table<string,string|integer|number|boolean|number[]>',
            '---@field scene_kind? string','---@field scene_value? string','---@field atomic false',
            '---@class FDKGuardedSceneSlotQuery',
            '---@field property_schema fun(self:FDKGuardedSceneSlotQuery):FDKPropertyDeclaration[]',
            '---@field copy_properties fun(self:FDKGuardedSceneSlotQuery,names:string[]):FDKGuardedSceneSlotSample',
            '---@field set_property_if_current? fun(self:FDKGuardedSceneSlotQuery,name:"hp"|"ep"|"cp"|"position",expected:integer|number[],replacement:integer|number[]):{state:"applied"|"submitted"|"value_changed"|"selection_changed",applied?:boolean,submitted?:boolean,previous?:integer|number[],value?:integer,maximum?:integer,atomic:false}',
            '---@field observe_properties fun(self:FDKGuardedSceneSlotQuery,names:string[],seconds:number,callback:fun(current:FDKGuardedSceneSlotSample,previous:FDKGuardedSceneSlotSample?,initial:boolean),on_interruption?:fun()):integer',
            '---@field containing_scenes fun(self:FDKGuardedSceneSlotQuery):{state:string,count:integer,scenes:{count:integer,path:{class_name:string,ordinal:integer}[]}[],atomic:false}',
            '---@field matching_slots fun(self:FDKGuardedSceneSlotQuery):{state:string,count:integer,slots:{direct_slot:integer,class_name:string,first_name:string,path:{class_name:string,ordinal:integer}[]}[],atomic:false}']
    lua += ['---@class FDKSceneActorLocatorPage','---@field first_slot integer','---@field slot_count integer',
            '---@field examined_slots integer','---@field skipped_slots integer','---@field next_slot? integer',
            '---@field slots {path:{class_name:string,ordinal:integer}[],direct_slot:integer,class_name:string,first_name:string}[]',
            '---@field truncated boolean','---@field atomic false']
    lua += ['---@class FDKScenePathEntry','---@field path {class_name:string,ordinal:integer}[]',
            '---@field parent_index? integer','---@field slot_count integer',
            '---@class FDKScenePathsSnapshot','---@field scene_count integer','---@field scenes FDKScenePathEntry[]','---@field atomic false',
            '---@class FDKScenePathsObservation: FDKScenePathsSnapshot','---@field scene_kind "map_id"','---@field scene_value string']
    if game=='sky2':
        lua += ['---@class FDKFieldMonsterSetup','---@field map_id string','---@field area_name string',
                '---@field actor_template string','---@field table_index integer Zero-based within the loaded table.',
                '---@field atomic false']
    lua += ['---@class FDKBattleActivity','---@field active boolean','---@field roster_count integer',
            '---@field raw_flags? integer Stored flags sampled while active.', '---@field atomic false']
    roots = ROOT_TYPES
    for root in roots:
        fields = sorted((p for p in properties if p['root'] == root), key=lambda p: p['source_offset'] if p.get('computed') else p['offset'])
        lua += [f'---@class FDK_{root}' + (' : FDK_actor' if root == 'player' else ''), '---@field class string|nil', '---@field address string|nil']
        lua += [f'---@field class_info fun(self:FDK_{root}):FDKClassInfo', f'---@field is_a fun(self:FDK_{root}, class_name:string):boolean']
        lua.append(f'---@field property_schema fun(self:FDK_{root},structured?:boolean):FDKPropertyDeclaration[]')
        lua += [f'---@field copy_properties fun(self:FDK_{root},names:string[]):FdkPropertySnapshot?',
                f'---@field observe_properties fun(self:FDK_{root},names:string[],seconds:number,callback:fun(current:FdkPropertySnapshot?,previous:FdkPropertySnapshot?,initial:boolean)):integer']
        if root in ('actor','player','framework'):
            lua.append(f'---@field set_property_if_current fun(self:FDK_{root},name:string,expected:number|number[],replacement:number|number[]):'
                       '{applied:boolean,previous:number,value:number,maximum:integer?,atomic:false}|{submitted:boolean,previous:number[],atomic:false}')
        for p in fields:
            lua_type = {'FDKSS_NUMBER': 'number', 'FDKSS_INTEGER': 'integer', 'FDKSS_STRING': 'string', 'FDKSS_BOOLEAN': 'boolean'}[p['value_type']]
            lua.append(f"---@field {p['name']} {lua_type}|nil {'Writable.' if p['writable'] else 'Read-only.'}{(' Computed; upright characters only.' if p['storage']=='computed_yaw' else ' Computed through current character status link.') if p.get('computed') else ''}")
        if root == 'actor':
            lua.append('---@field scene_locations fun(self:FDK_actor,limit?:integer):FDKActorSceneLocations Requires a guarded Scene Actor.')
            if game=='sky2':
                lua.append('---@field field_monster_setup fun(self:FDK_actor):FDKFieldMonsterSetup? Requires a guarded Scene Actor.')
            lua.append('---@field method_schema fun(self:FDK_actor):FDKActorMethodDeclaration[] Methods declared for this guarded receiver.')
            lua.append('---@field reference_status fun(self:FDK_actor):"current"|"expired"|"not_member"|"type_changed"|"unavailable"')
            lua.append('---@field is_current_player fun(self:FDK_actor):boolean Expired Scene references raise an error.')
            lua.append('---@field set_player_position_if_current fun(self:FDK_actor,expected:number[],replacement:number[]):{submitted:boolean,previous:number[],atomic:false} Requires this Scene Actor to be the current player.')
        if root in ('player','actor'):
            lua += [f'---@field status_value fun(self:FDK_{root}, selector:integer):integer|nil Restricted native raw uint32 getter.',
                    f'---@field resources fun(self:FDK_{root}):FDKPlayerResources|nil Character references only.',
                    f'---@field conditions fun(self:FDK_{root}):FDKConditionRecord[]|nil Character references only.']
            lua.append(f'---@field observe_conditions fun(self:FDK_{root},seconds:number,callback:fun(current:FDKConditionRecord[]?,previous:FDKConditionRecord[]?,initial:boolean),on_failure?:fun(reason:string)):integer Follows one guarded character until cancellation or read failure.')
            lua.append(f'---@field model_info fun(self:FDK_{root}):FDKModelInfo|nil Copied current Chara/ObjectActor Model metadata.')
        if root == 'player' and methods:
            lua.append('---@field method_schema fun(self:FDK_player):FDKActorMethodDeclaration[]|nil Current player in the guarded Scene collection.')
            lua.append('---@field call fun(self:FDK_player, method:"type_name"|"type_id"|"type_flags"|"set_placement"|"set_native_state_byte"|"get_transform", ...:number):string|integer|number|nil')
        if root == 'actor' and methods:
            lua.append('---@field call fun(self:FDK_actor, method:"get_transform"|"type_name"|"type_id"|"type_flags"):' + ','.join(['number|string|integer'] + ['number|nil'] * 15))
            lua.append('-- Actor type_name/type_id/type_flags calls are also available on 22 covered concrete classes; the base pure virtuals are rejected.')
        fields = [p for p in fields if not p.get('computed')]
        if not fields:
            continue
        header.append(f'struct {root}_prefix {{')
        cursor = 0
        for p in fields:
            if p['offset'] > cursor:
                header.append(f"    std::byte reserved_{cursor:x}[{p['offset'] - cursor}];")
            storage = p['storage']
            declaration = f"char {p['name']}[{storage[4:]}]" if storage in ('char32', 'char64') else f"{'std::' + storage if storage in ('uint8_t', 'uint32_t', 'uint64_t') else storage} {p['name']}"
            header.append(f'    {declaration};')
            cursor = p['offset'] + (int(storage[4:]) if storage in ('char32', 'char64') else 1 if storage in ('bool', 'uint8_t') else 8 if storage == 'uint64_t' else 4)
        header.append('};')
        for p in fields:
            header.append(f"static_assert(offsetof({root}_prefix, {p['name']}) == 0x{p['offset']:x});")
    if any(method['slot'] is None for method in methods):
        header += ['struct Placement { std::uint32_t flags; float x, y, z, yaw_radians; };',
                   'static_assert(sizeof(Placement) == 20 && offsetof(Placement, yaw_radians) == 16);']
    for method in methods:
        arguments = method.get('cpp_arguments', 'void* actor, const Placement* placement' if method['slot'] is None else 'void* actor')
        symbol = method.get('cpp_name', method['name'])
        header += [f"using {symbol}_fn = {method['cpp_return_type']} (*)({arguments});",
                   f"inline constexpr std::uintptr_t {symbol}_rva = {method['rva']};"]
        if method['slot'] is not None:
            header.append(f"inline constexpr std::size_t {symbol}_slot = {method['slot']};")
    header += ['// Copied battle wire values, not an engine object layout or handle.',
               'struct BattleSnapshotRecord { std::uint32_t status_word, level, hp, max_hp, ep, max_ep, cp, max_cp; };',
               'static_assert(sizeof(BattleSnapshotRecord) == 32);',
               'inline constexpr std::size_t battle_snapshot_limit = 70;']
    header.append(f'}} // namespace fdkss::{game}::sdk')
    lua += ['---@class FDKCommandGroup', '---@field class string Read-only.', '---@field address string Read-only diagnostic.',
            '---@field group integer Read-only.', '---@field slot_count integer Read-only.', '---@field implemented_count integer Read-only.',
            '---@field command_ids fun(self:FDKCommandGroup):integer[] Implemented slots in ascending order from one validated copy.',
            '---@field class_info fun(self:FDKCommandGroup):FDKClassInfo', '---@field is_a fun(self:FDKCommandGroup, class_name:string):boolean']
    lua += ['---@class FDKEngineRoots'] + [f'---@field {root} FDK_{root}' for root in roots if root != 'actor']
    lua += [
        '---@class FDKEntitySelection', '---@field entity_id integer', '---@field count integer',
        '---@field state "missing"|"unique"|"ambiguous"', '---@field actor? FDK_actor Unique guarded Scene reference.',
        '---@class FDKScriptVariableInfo', '---@field name string', '---@field index integer',
        '---@field raw_metadata integer', '---@field raw_value integer', '---@field value integer|number|string|nil',
        '---@class FDKScriptRegistration', '---@field index integer Zero-based manager registry slot at observation.',
        '---@field owner integer Original registration owner key.', '---@field group integer Original registration group.',
        '---@field references integer Observed positive engine reference count.',
        '---@class FDKScriptRegistrations', '---@field name string', '---@field entries FDKScriptRegistration[]',
        '---@field atomic false',
        '---@class FDKRegisteredParameters: FDKScriptParameters', '---@field owner integer', '---@field group integer',
        '---@field registration_index integer', '---@field atomic false',
        '---@class FDKRegisteredFunctionPage: FDKFunctionPage', '---@field owner integer','---@field group integer',
        '---@field registration_index integer','---@field atomic false',
        '---@class FDKRegisteredVariablePage', '---@field owner integer', '---@field group integer',
        '---@field registration_index integer', '---@field total integer', '---@field entries FDKScriptVariableInfo[]',
        '---@field next_index? integer', '---@field atomic false',
        '---@class FDKScriptReference', '---@field info fun(self:FDKScriptReference):table|nil',
        '---@field registrations fun(self:FDKScriptReference):FDKScriptRegistrations|nil',
        '---@field registered_variable fun(self:FDKScriptReference,owner:integer,group:integer,name:string):FDKRegisteredVariable|nil',
        '---@field observe_registrations fun(self:FDKScriptReference,seconds:number,callback:fun(change:FDKRegistrationChanges),on_interruption?:fun()):integer',
        '---@field registered_variable_at fun(self:FDKScriptReference,owner:integer,group:integer,index:integer):FDKRegisteredVariable|nil',
        '---@field registered_variables fun(self:FDKScriptReference,owner:integer,group:integer,offset:integer,limit:integer):FDKRegisteredVariablePage|nil',
        '---@field observe_registered_variable fun(self:FDKScriptReference,owner:integer,group:integer,name:string,seconds:number,callback:fun(current:FDKRegisteredVariable?,previous:FDKRegisteredVariable?,initial:boolean),on_interruption?:fun()):integer',
        '---@field functions fun(self:FDKScriptReference):string[]',
        '---@field variables fun(self:FDKScriptReference):string[]',
        '---@field variable_info fun(self:FDKScriptReference, name:string):FDKScriptVariableInfo|nil',
        '---@field set_variable fun(self:FDKScriptReference, name:string, value:integer|number):integer|number',
        '---@field function_info fun(self:FDKScriptReference, name:string):table|nil',
        '---@field function_at fun(self:FDKScriptReference, index:integer):table|nil',
        '---@field call_registered_pure_async fun(self:FDKScriptReference,owner:integer,group:integer,fn:string,quantum:integer,...:integer|number|nil):integer',
        '---@field preview_registered_pure fun(self:FDKScriptReference,owner:integer,group:integer,fn:string,...:integer|number|nil):string|integer|number|nil',
        '---@field registered_functions fun(self:FDKScriptReference,owner:integer,group:integer,offset:integer,limit:integer):FDKRegisteredFunctionPage|nil',
        '---@field registered_parameters_at fun(self:FDKScriptReference,owner:integer,group:integer,index:integer):FDKRegisteredParameters|nil',
        '---@field parameters_at fun(self:FDKScriptReference, index:integer):FDKScriptParameters|nil',
        '---@field call_constant fun(self:FDKScriptReference, name:string):integer|number|string|nil',
        '---@field call_pure fun(self:FDKScriptReference, name:string, ...:integer|number|nil):integer|number|string|nil',
        '---@field call_pure_async fun(self:FDKScriptReference, name:string, quantum:integer, ...:integer|number|nil):integer',
        '---@field preview_pure fun(self:FDKScriptReference, name:string, ...:integer|number|nil):integer|number|string|nil',
        '---@class FDKRegisteredVariable: FDKScriptVariableInfo','---@field registration_index integer',
        '---@field owner integer','---@field group integer','---@field atomic false',
        '---@class FDKRegistrationGroup','---@field owner integer','---@field group integer',
        '---@field entries {index:integer,references:integer}[]',
        '---@class FDKRegistrationChanges','---@field name string','---@field initial boolean','---@field count integer',
        '---@field added FDKRegistrationGroup[]','---@field removed FDKRegistrationGroup[]',
        '---@field changed {before:FDKRegistrationGroup,after:FDKRegistrationGroup}[]',
        '---@class FDKQuartzSlot', '---@field index integer Zero-based storage index.', '---@field item_id integer', '---@field level integer',
        '---@class FDKInventoryChange', '---@field item_id integer', '---@field before? integer', '---@field after integer', '---@field delta? integer',
        '---@class FDKInventoryChanges', '---@field map_id string', '---@field initial boolean', '---@field held integer',
        '---@field changes FDKInventoryChange[]', '---@field atomic false',
        '---@class FDKQuartzSlots', '---@field char_id integer', '---@field present boolean', '---@field slots FDKQuartzSlot[]', '---@field atomic false',
        '---@class FDKPlayerResources',
        '---@field hp integer', '---@field max_hp integer',
        '---@field ep integer', '---@field max_ep integer',
        '---@field cp integer', '---@field max_cp integer',
        '---@class FDKPlayerResourceSample', '---@field state "present"|"unavailable"|"transition"|"read_failed"',
        '---@field scope? integer Local observed player/Scene interval.', '---@field hp? integer', '---@field max_hp? integer',
        '---@field ep? integer', '---@field max_ep? integer', '---@field cp? integer', '---@field max_cp? integer',
        '---@class FDKConditionRecord', '---@field raw_key integer', '---@field raw_bytes string Copied 72-byte native record.',
        *(['---@field remaining_counter integer Signed value sampled from the Sky2 conditional decrement loop.'] if game=='sky2' else []),
        '---@class FDKBattleRecord: FDKPlayerResources',
        '---@field index integer Zero-based position in this copy; no persistent identity.',
        '---@field status_word integer Uninterpreted first status DWORD; no enum or lifetime guarantee.',
        '---@field level integer',
        '---@class FDKBattleSnapshot', '---@field count integer',
        '---@field records FDKBattleRecord[]', '---@field atomic boolean Always false; copied values with change rechecks.',
        '---@alias FDKResourceChangePre fun(address:string, status_word:integer, level:integer, resource:string, operation:string, request:integer, before:integer, maximum:integer)',
        '---@alias FDKResourceChangePost fun(address:string, status_word:integer, level:integer, resource:string, operation:string, request:integer, before:integer, maximum:integer, after:integer|nil, after_maximum:integer|nil, error?:string)',
        '---@class FDKApi: FDKLuaRuntime', '---@field engine FDKEngineRoots',
        '---@field mod_panel fun(operation:"open"|"selected"|"close"):boolean',
        '---@field set_overlay_text fun(text:string|nil):integer|boolean',
        '---@field set_assets_enabled fun(enabled:boolean):integer|boolean',
        '---@field set_asset_exclusions fun(keys:string[]):integer|boolean',
        '---@field asset_provider fun(key:string):string|nil',
        '---@field quartz_slots fun(character:integer):FDKQuartzSlots|nil',
        '---@field quartz_slot_options fun(character:integer,index:integer,first_id?:integer):{char_id:integer,index:integer,current:FDKQuartzSlots,options:{item_id:integer,name:string|nil,count:integer,code:integer|nil,reason:string}[],next_item_id:integer|nil,atomic:false}|nil',
        '---@field quartz_install_checks fun(character:integer,desired:integer[]):{char_id:integer,current:FDKQuartzSlots,checks:{index:integer,item_id:integer,code:integer|nil,reason:string}[],atomic:false}|nil',
        '---@field quartz_stock_requirements fun(character:integer,desired:integer[]):{char_id:integer,current:FDKQuartzSlots,items:{item_id:integer,desired_slots:integer,currently_slotted:integer,additional_copies:integer,observed_inventory:integer|nil,shortfall_against_observed_count:integer|nil}[],atomic:false}|nil',
        '---@field quartz_item_definitions fun(ids:integer[]):{items:table<integer,{item_id:integer,element:integer,characters:integer[],any_character:boolean}>,missing_ids:integer[],atomic:false}|nil',
        "---@field quartz_catalog fun():{items:table<integer,{item_id:integer,duplicate_group:integer,duplicate_scope:'character'|'line'|'none',minimum_slot_level?:integer}>,atomic:false}|nil",
        '---@field orbment_slot_definitions fun(character:integer):{char_id:integer,slot_capacity:integer,slots:{index:integer,line_id:integer,element_restriction:integer,level_bypass?:boolean}[],atomic:false}|nil',
        '---@field observe_quartz_slots fun(character:integer,seconds:number,callback:fun(current:FDKQuartzSlots?,previous:FDKQuartzSlots?,initial:boolean),on_failure?:fun(reason:string)):integer',
        '---@field item_definitions fun(ids:integer[],with_names?:boolean):{items:table<integer,{item_id:integer,stack_size:integer,return_limit:integer,name?:string}>,missing_ids:integer[],atomic:false}|nil',
        '---@field inventory_counts fun(ids:integer[]):{counts:table<integer,integer>,atomic:false}|nil',
        '---@field inventory_items fun():{items:{item_id:integer,count:integer}[],atomic:false}|nil Nonzero stock in ascending item ID order.',
        '---@field inventory_records fun(ids:integer[]):{items:table<integer,{count:integer,acquisition_mark:boolean?}>,atomic:false}|nil Copied counts and available ordinary acquisition marks.',
        '---@field bind_player_inventory fun(ids:integer[]):(FDKPlayerInventoryReader?,FDKPlayerInventory|FDKPlayerInventoryFailure) Compare party stock until the first failed player, map or inventory check.',
        '---@field observe_inventory_changes fun(seconds:number,callback:fun(sample:FDKInventoryChanges),on_interruption?:fun()):integer',
        '---@field observe_inventory_counts fun(ids:integer[],seconds:number,callback:fun(current:table<integer,integer>?,previous:table<integer,integer>?,initial:boolean),on_failure?:fun(reason:string)):integer',
        '---@field property_schema fun(root:string,structured?:boolean):FDKPropertyDeclaration[]',
        '---@field set_property_if_current fun(root:string,name:string,expected:number|number[],replacement:number|number[]):{applied:boolean,previous:number,value:number,maximum:integer?,atomic:false}|{submitted:boolean,previous:number[],atomic:false}',
        '---@field observe_player_resources fun(seconds:number, callback:fun(current:FDKPlayerResourceSample,previous:FDKPlayerResourceSample|nil,initial:boolean)):integer',
        '---@field hook fun(name:string, phase:string, callback:function):integer Register during mod initialization.',
        '---@field hook_schema fun(name?:string):{name:string,phase:"pre"|"post",accepts_replacement:boolean}[] Currently available phases.',
        '---@field observe_hook fun(name:string,phase:"pre"|"post",callback:function):integer Discards callback return values.',
        '---@field observe_script_command fun(group:integer,command:integer,callback:fun(event:{group:integer,command:integer,program:string,function_name:string,arguments:table})):integer Observe one implemented Sky command before argument filters. Remove with unhook.',
        '---@field observe_script_command_completion fun(group:integer,command:integer,callback:fun(event:{group:integer,command:integer,program:string,function_name:string,arguments:table,result_word:integer?,result:number|string|nil})):integer Observe owned entry arguments and the original result slot at completion. Remove with unhook.',
        '---@field script_command_completion_history fun(group:integer,command:integer,capacity:integer):{read:fun(after_sequence:integer,limit:integer?):{entries:table[],missed:integer,sequence:integer,latest:integer},stop:fun():boolean} Keep owned completions for one selected slot, with capacity 1..1024.',
        '---@field decode_command_arguments fun(count:integer?,raw:string?):{state:"complete"|"unavailable",count:integer?,arguments:table[]?} Logical argument order from script.command.capture.',
        '---@field unhook fun(token:integer):boolean',
        '---@field battle_snapshot fun():FDKBattleSnapshot|nil No addresses, handles, writes or native calls.',
        '---@field set_player_position_if_current fun(expected:number[],replacement:number[]):{submitted:boolean,previous:number[],atomic:false}',
        '---@field observe_battle_roster fun(seconds:number,callback:fun(state:"empty"|"populated"|"unavailable"|"read_failed",snapshot:FDKBattleSnapshot|nil)):integer',
        '---@field player_conditions fun():FDKConditionRecord[]|nil',
        '---@field player_resources fun():FDKPlayerResources|nil',
        '---@field set_player_resource fun(name:string, value:integer):integer',
        '---@field find_objects fun(class_filter?:string, name_filter?:string, include_derived?:boolean):FDK_actor[]',
        '---@field find_unique_actor fun(selector:{name?:string,class_name?:string,entity_id?:integer}):{state:string,count:integer,actor:FDK_actor?}|nil',
        '---@field scene_actor_at_path fun(path:{class_name:string,ordinal:integer}[],direct_slot:integer,expected_class:string,expected_name?:string):FDK_actor?',
        '---@field scene_actor_slot_query fun(path:{class_name:string,ordinal:integer}[],direct_slot:integer,expected_class:string,expected_name?:string):FDKGuardedSceneSlotQuery',
        '---@field scene_actor_slots_by_path fun(path:{class_name:string,ordinal:integer}[],first_slot:integer,limit:integer):FDKSceneActorLocatorPage?',
        '---@field scene_paths_snapshot fun():FDKScenePathsSnapshot?',
        '---@field observe_scene_paths fun(seconds:number,callback:fun(current:FDKScenePathsObservation?,previous:FDKScenePathsObservation?,initial:boolean),on_interruption:fun(reason:string)?):integer',
        '---@field prepare_scene_actor_resource_edit fun(locator:{path:{class_name:string,ordinal:integer}[],direct_slot:integer,class_name:string,first_name:string},resource:"hp"|"ep"|"cp",expected:integer,replacement:integer):{commit:fun():{state:"applied"|"value_changed"|"selection_changed"|"spent",applied?:boolean,previous?:integer,value?:integer,maximum?:integer,atomic:false},cancel:fun():boolean}?',
        '---@field set_scene_actor_resource_if_current fun(locator:{path:{class_name:string,ordinal:integer}[],direct_slot:integer,class_name:string,first_name:string},resource:"hp"|"ep"|"cp",expected:integer,replacement:integer):{state:"applied"|"value_changed"|"selection_changed",applied?:boolean,previous?:integer,value?:integer,maximum?:integer,atomic:false}',
        '---@field prepare_scene_actor_position_edit fun(locator:{path:{class_name:string,ordinal:integer}[],direct_slot:integer,class_name:string,first_name:string},expected:number[],replacement:number[]):{commit:fun():{state:"submitted"|"value_changed"|"selection_changed"|"spent",submitted?:boolean,previous?:number[],atomic:false},cancel:fun():boolean}?',
        '---@field copy_scene_actor_at_path fun(path:{class_name:string,ordinal:integer}[],direct_slot:integer,expected_class:string,expected_name?:string):FDKSceneActorSlotPose?',
        '---@field bind_scene_actor_pose fun(path:{class_name:string,ordinal:integer}[],direct_slot:integer,class_name:string,expected_slot_count:integer,expected_name?:string):(FDKPoseReader?,FDKSceneActorSlotPose|FDKPoseFailure)',
        '---@field observe_scene_actor_at_path fun(path:{class_name:string,ordinal:integer}[],direct_slot:integer,expected_class:string,expected_name:string|nil,seconds:number,callback:fun(current:FDKSceneActorSlotSample,previous:FDKSceneActorSlotSample?,initial:boolean),on_interruption?:fun(reason:"scene_changed"|"scene_unavailable"|"read_failed"|"slot_count_changed"),expected_slot_count?:integer):integer',
        '---@field find_actor_by_entity_id fun(id:integer, class_name?:string):FDKEntitySelection|nil',
        '---@field current_player_actor fun():FDK_actor|nil',
        '---@field player_location_snapshot fun():FDKPlayerLocation?',
        '---@field bind_player_location fun():(FDKPlayerLocationReader?,FDKPlayerLocation|FDKPlayerLocationFailure)',
        '---@field observe_player_region fun(center:{scene_kind:string,scene_value:string,position:number[]},radius:number,seconds:number,callback:fun(state:string,previous:string?,initial:boolean),on_failure?:fun(reason:string)):integer',
        '---@field rotate_vector fun(rotation_xyzw:number[],vector:number[]):number[] Original native quaternion-vector operation.',
        '---@field command_group fun(group:integer):FDKCommandGroup',
        '---@field find_command_groups fun(class_filter?:string):FDKCommandGroup[]',
        '---@field find_object fun(class_filter?:string, name_filter?:string, include_derived?:boolean):FDK_actor|nil',
        '---@field notify_on_actor_discovered fun(class_filter:string|nil, callback:fun(actor:FDK_actor)):integer',
        '---@field cancel_actor_notification fun(id:integer):boolean',
        '---@field script fun(name:string):FDKScriptReference',
        '---@field script_wait fun(seconds:number, quantum?:integer):integer',
        '---@field call_compiled_async fun(bytes:string, name:string, quantum?:integer, ...:integer|number|nil):integer',
        '---@field call_compiled fun(bytes:string, name:string, ...:integer|number|nil):integer|number|string|nil',
        '---@field preview_compiled fun(bytes:string, name:string, ...:integer|number|nil):integer|number|string|nil',
        '---@field find_scripts fun(name_filter?:string):FDKScriptReference[]']
    lua += ['---@field battle_activity_snapshot fun():FDKBattleActivity?',
            '---@field observe_battle_activity fun(seconds:number,callback:fun(current:FDKBattleActivity?,previous:FDKBattleActivity?,initial:boolean),on_interruption?:fun(reason:string)):integer']
    lua += ['---@type FDKApi', 'fdk = fdk or {}']
    (directory / f'{game}_layouts.hpp').write_text('\n'.join(header) + '\n', encoding='utf-8')
    (directory / 'fdk.lua').write_text('\n'.join(lua) + '\n', encoding='utf-8')


def metadata_profile(digest):
    profiles=json.loads(Path(__file__).with_name('game_test_profiles.json').read_text())['profiles']
    matches=[p for p in profiles if p['sha256']==digest]
    if len(matches)!=1:raise ValueError('executable is not a supported pinned FDK build')
    return matches[0]


def protect_sdk_output(executable, output, game, metadata_only):
    names=['metadata.json'] if metadata_only else ['metadata.json',game+'_layouts.hpp','fdk.lua']
    for name in names:
        destination=(output/name).resolve()
        if destination==executable.resolve() or destination.exists() and destination.samefile(executable):
            raise ValueError('SDK output would overwrite its executable input')


def metadata_only_report(pe, digest, profile):
    return dict(format_version=1,mode='metadata-only',game_profile=profile['id'],build_sha256=digest,
        preferred_image_base=hex(pe.OPTIONAL_HEADER.ImageBase),classes=recover(pe),
        verified_properties=[],verified_methods=[],verified_native_scalar_calls=[],
        verified_native_resource_setters=[],verified_native_status_getters=[],
        runtime_support_inferred=False,
        limitations=['Offline original RTTI/type/vtable discovery only; no live object enumeration or retained references.',
                     'Inheritance offsets are not arbitrary fields; final vtable boundaries and signatures remain candidates.',
                     'No callable declarations, native property layouts or game-state capabilities generated by this mode.'])


def value_call_catalog(pe, profile, annotation_root):
    from copied_api_sdk import annotation, selected

    routines = {
        'sky1': (0x5af40, 393, '23f8c150b4b944e0e31e8b55c746006653407700b2cfa4ce59026404f6b51266'),
        'sky2': (0x61e10, 393, '23f8c150b4b944e0e31e8b55c746006653407700b2cfa4ce59026404f6b51266'),
        'ysx': (0x72f70, 390, 'c8af963fd2e3bcfc4fc0fdb30ef24d2ec525e2d1fab307c6698af6e54b528b41'),
        'ysxpn': (0x6f380, 390, '3dac2f266219b8d96d6d87a26289790b20de047d1e959eb2e6e932036d9e6d09'),
        'horizon': (0xafeb0, 390, '3dac2f266219b8d96d6d87a26289790b20de047d1e959eb2e6e932036d9e6d09'),
        'daybreak1': (0x4df70, 390, 'c8af963fd2e3bcfc4fc0fdb30ef24d2ec525e2d1fab307c6698af6e54b528b41'),
        'daybreak2': (0x55500, 390, 'c8af963fd2e3bcfc4fc0fdb30ef24d2ec525e2d1fab307c6698af6e54b528b41'),
        'kyoto': (0x4d380, 393, '23f8c150b4b944e0e31e8b55c746006653407700b2cfa4ce59026404f6b51266'),
    }
    game = selected(profile)
    if game not in routines:
        raise ValueError('No accepted quaternion-vector call for this pinned build')
    rva, size, digest = routines[game]
    if not any(s.Characteristics & 0x20000000 and s.VirtualAddress <= rva and
               rva + size <= s.VirtualAddress + min(s.Misc_VirtualSize, s.SizeOfRawData)
               for s in pe.sections):
        raise ValueError('Vector routine is outside the file-backed executable section')
    body = pe.get_data(rva, size)
    if len(body) != size or hashlib.sha256(body).hexdigest() != digest:
        raise ValueError('Original quaternion-vector routine differs')
    path = annotation_root / 'vector_rotation.lua'
    if path.is_symlink() or not path.is_file():
        raise ValueError('Regular vector rotation declaration required')
    with path.open('rb') as stream:
        data = stream.read(65537)
    annotation(data, ('rotate_vector',))
    name = 'lua/vector_rotation.lua'
    operation = dict(binding='engine.rotate_vector', lua='fdk.rotate_vector',
                     arguments=['rotation_xyzw: float32[4]', 'vector: float32[3]'],
                     result='float32[3]', finite_components=True, normalized=False,
                     inputs_copied=True, output_owned=True, receiver=None,
                     dispatch='verified application update owner' if game in ('sky1','sky2') else 'verified Framework update owner',
                     body_rva=hex(rva),
                     body_size=size, body_sha256=digest, annotation=name,
                     annotation_sha256=hashlib.sha256(data).hexdigest())
    return dict(format='fdkss.native-value-call-sdk', version=1, game_profile=game,
                executable=profile['executable'], build_sha256=profile['sha256'],
                native_value_calls=[operation], runtime_observed=False), {name:data}


def write_catalog(output, report, assets):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        bundle = Path(temp) / 'sdk'
        bundle.mkdir()
        for name, data in assets.items():
            destination = bundle / name
            destination.parent.mkdir(exist_ok=True)
            destination.write_bytes(data)
        (bundle/'metadata.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
        bundle.rename(output)


def main():
    import pefile
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executable', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--metadata-only',action='store_true',help='Pinned eight-game RTTI metadata only; no native layouts/call signatures')
    modes.add_argument('--copied-api-only',action='store_true',help='Previously accepted non-Sky copied-value API/editor declarations; no RTTI scan, native layouts or calls')
    modes.add_argument('--value-calls-only',action='store_true',help='Export verified Lua value-call contracts from the exact original game image')
    args = parser.parse_args()
    data = args.executable.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if (not (args.metadata_only or args.copied_api_only or args.value_calls_only) and
            digest not in (SKY1_HASH, SKY2_HASH)):
        parser.error('verified native SDK declarations require a pinned Sky build; use --metadata-only for other pinned profiles')
    try: profile=metadata_profile(digest)
    except ValueError as error:parser.error(str(error))
    pe = pefile.PE(data=data)
    if pe.FILE_HEADER.Machine != 0x8664:
        parser.error('expected AMD64')
    if args.copied_api_only or args.value_calls_only:
        from copied_api_sdk import catalog
        if pe.OPTIONAL_HEADER.Magic!=0x20b or not 1<=pe.OPTIONAL_HEADER.SizeOfImage<=128*1024*1024:
            parser.error('API catalog requires a bounded AMD64 PE32+ image')
        if args.output.exists():parser.error('API output must be a new directory; preserve prior exports separately')
        protect_sdk_output(args.executable,args.output,profile['id'],True)
        annotation_root = Path(__file__).resolve().parents[1]/'include/fdkss'
        try:
            if args.value_calls_only:
                report,assets=value_call_catalog(pe,profile,annotation_root)
            else:
                report,assets=catalog(profile,annotation_root)
            write_catalog(args.output,report,assets)
        except (ValueError,OSError) as error:parser.error(str(error))
        if args.value_calls_only:
            print(json.dumps(dict(status='exported',game=profile['id'],native_value_calls=len(report['native_value_calls']),runtime_observed=False)))
        else:
            print(json.dumps(dict(status='exported',game=profile['id'],copied_operations=len(report['copied_operations']),annotation_files=len(assets),native_declarations=0,runtime_support_inferred=False)))
        return
    if args.metadata_only:
        if args.output.exists():parser.error('metadata-only output must be a new directory; preserve prior exports separately')
        protect_sdk_output(args.executable,args.output,profile['id'],True)
        report=metadata_only_report(pe,digest,profile)
        args.output.mkdir(parents=True,exist_ok=True)
        (args.output/'metadata.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
        print(f"Exported {len(report['classes'])} RTTI classes for {profile['id']}; metadata only, no runtime support inferred")
        return
    classes = recover(pe)
    game = profile['id']
    protect_sdk_output(args.executable,args.output,game,False)
    from copied_api_sdk import RUNTIME_ANNOTATION, combat_observation_catalog, read_annotation, runtime_declarations
    annotation = Path(__file__).resolve().parents[1] / 'include/fdkss' / RUNTIME_ANNOTATION
    try:
        runtime_lua = runtime_declarations(read_annotation(annotation))
    except (ValueError, OSError) as error:
        parser.error(str(error))
    properties = verified_properties(Path(__file__).resolve().parents[1] / f'include/fdkss/{game}_properties.inc')
    methods = verified_methods(Path(__file__).resolve().parents[1] / f'include/fdkss/{game}_methods.inc')
    native_scalars = verified_native_scalars(pe, game) + verified_native_selections(pe, game) + verified_native_square_roots(pe, game)
    native_resources = verified_native_resource_setters(pe, game)
    native_status = verified_native_status_getters(pe, game)
    for entry in classes:
        for table in entry['vtables']:
            for slot in table['methods']:
                known = next((method for method in methods if method['class'] == entry['name'] and
                              method['slot'] == slot['slot'] and method['rva'] == slot['rva']), None)
                if known:
                    slot.update(name=known['name'], signature=known['signature'], verified_signature=True)
    args.output.mkdir(parents=True, exist_ok=True)
    report = {'format_version': 1, 'build_sha256': digest, 'preferred_image_base': hex(pe.OPTIONAL_HEADER.ImageBase),
              'classes': classes, 'verified_properties': properties, 'verified_methods': methods,
              'verified_native_scalar_calls': native_scalars,
              'verified_native_resource_setters': native_resources,
              'verified_native_status_getters': native_status,
              'combat_observation': combat_observation_catalog(profile),
              'battle_snapshot': {'binding':'engine.battle_snapshot','lua':'fdk.battle_snapshot',
                                  'limit':70,'record_bytes':32,'atomic':False,'persistent_handles':False,
                                  'fields':['status_word','level','hp','max_hp','ep','max_ep','cp','max_cp']},
              'limitations': ['RTTI hierarchy offsets describe inheritance, not arbitrary fields.',
                             'Vtable signatures are unknown except marked verified methods; final slot boundaries are unverified.',
                             'RVA exports require loaded image base; no live lifetime information is supplied.']}
    (args.output / 'metadata.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    write_sdk(args.output, properties, methods, game, runtime_lua)
    print(f'Exported {len(classes)} RTTI classes, {sum(len(c["vtables"]) for c in classes)} vtables, {len(properties)} verified properties, {len(methods)} actor methods and {len(native_scalars)} native scalar signatures to {args.output}')


if __name__ == '__main__':
    main()
