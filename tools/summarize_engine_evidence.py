"""Compact selected offline tracer/freezer evidence without promoting native support."""
import argparse
import bisect
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

FORMATS={'fdkss.engine_direct_calls','fdkss.engine_import_calls','fdkss.engine_import_thunks','fdkss.engine_references',
         'fdkss.engine_member_effects','fdkss.frozen_engine_evidence'}
MAX_INPUT=128*1024*1024
MAX_ROWS=64


def address(value):
    result=int(value,0) if isinstance(value,str) else value
    if type(result) is not int or not 0<=result<=0xffffffff:raise ValueError('Bounded RVA required')
    return result


def rows(value):
    if value.get('format') not in FORMATS or value.get('version')!=1:
        raise ValueError('Unsupported tracer/freezer format/version')
    if value['format']=='fdkss.frozen_engine_evidence':
        result=[('fixture',r['function'],[]) for r in value['fixtures']]
        leaves=value.get('leaf_sequences',[])
        if not isinstance(leaves,list) or len(leaves)>16:raise ValueError('Excessive or invalid leaf sequences')
        if 'leaf_data' in value:
            from engine_leaf_data import validate
            validate(value['leaf_data'],leaves)
        for leaf in leaves:
            body=bytes.fromhex(leaf['code_hex']);start=address(leaf['entry']);end=address(leaf['end_rva'])
            if not 1<=len(body)<=512 or end-start!=len(body) or body[-1:]!=b'\xc3' or hashlib.sha256(body).hexdigest()!=leaf['body_sha256']:
                raise ValueError('Leaf sequence size/hash/return differs')
            source=leaf['instructions'];cursor=start
            from freeze_engine_evidence import decode_leaf_sequence
            if source!=decode_leaf_sequence(body,start):raise ValueError('Leaf instruction decoding differs')
            if not isinstance(source,list) or not 1<=len(source)<=64:raise ValueError('Invalid leaf instruction count')
            for index,i in enumerate(source):
                checked=instruction(i,start,end,body)
                if address(i['rva'])!=cursor or i['kind']!=('return' if index==len(source)-1 else 'ordinary'):
                    raise ValueError('Leaf sequence has a gap or unexpected instruction kind')
                cursor+=checked['size']
            if cursor!=end or source[-1]['code_hex']!='c3':raise ValueError('Leaf sequence does not end at first plain RET')
            anchors=leaf['anchors'];base=value['preferred_image_base']
            if type(base) is not int or not 0<=base<=0xffffffffffffffff-0xffffffff or not isinstance(anchors,list) or not 1<=len(anchors)<=16:
                raise ValueError('Invalid leaf anchor/base description')
            seen=set()
            for anchor in anchors:
                at=address(anchor['rva']);raw=bytes.fromhex(anchor['code_hex']);kind=anchor['kind']
                if (kind,at) in seen:raise ValueError('Duplicate leaf anchor')
                seen.add((kind,at))
                if kind=='pointer-word':
                    if len(raw)!=8 or int.from_bytes(raw,'little')!=base+start:raise ValueError('Leaf pointer anchor differs')
                elif kind=='direct-call':
                    found=False
                    for fixture in value['fixtures']:
                        fn=fixture['function'];walk=fn['walk'];a=address(walk['function_rva']);code=bytes.fromhex(fn['code_hex'])
                        if (walk['complete_static_walk'] is True and hashlib.sha256(code).hexdigest()==walk['body_sha256'] and
                                a<=at<at+len(raw)<=a+len(code) and code[at-a:at-a+len(raw)]==raw and
                                any(address(i['rva'])==at and i['code_hex']==raw.hex() and 'call' in i['kind'] and
                                    address(i['target_rva'])==start for i in fn['instructions'] if i.get('target_rva') is not None)):
                            found=True;break
                    if not found:raise ValueError('Leaf call anchor lacks matching selected complete body')
                else:raise ValueError('Unknown leaf anchor kind')
            result.append(('leaf-sequence',dict(code_hex=leaf['code_hex'],instructions=source,
                anchors=[dict(kind=a['kind'],rva=a['rva']) for a in anchors],
                walk=dict(function_rva=hex(start),end_rva=hex(end),body_sha256=leaf['body_sha256'],complete_static_walk=False)),[]))
    else:
        result=[('function',r.get('evidence',r.get('function',r)),r.get('sites',[])) for r in value.get('functions',[])]
        if value['format'] in ('fdkss.engine_direct_calls','fdkss.engine_import_calls','fdkss.engine_import_thunks'):
            result.extend(('caller-walk',r,r.get('sites',[])) for r in value.get('callers',[]))
    if len(result)>4096:raise ValueError('At most4096 bounded evidence rows required')
    return result


def instruction(row,start,end,body=None):
    at=address(row['rva']);raw=bytes.fromhex(row['code_hex'])
    if type(row['size']) is not int or not 1<=row['size']<=15 or len(raw)!=row['size'] or not start<=at<at+len(raw)<=end:
        raise ValueError('Instruction size/address outside body')
    if body is not None and body[at-start:at-start+len(raw)]!=raw:
        raise ValueError('Instruction bytes differ from provided body')
    return dict(rva=hex(at),size=len(raw),kind=row['kind'],target_rva=row.get('target_rva'),code_hex=raw.hex())


def checked_rtti_selection(selection, requested):
    common = {'class_name', 'type_descriptor_rva', 'slots'}
    legacy = common | {'primary_vtable_rva'}
    explicit = common | {'vtable_rva', 'locator_rva', 'locator_code_hex', 'subobject_offset', 'constructor_displacement'}
    if not isinstance(selection, dict) or set(selection) not in (legacy, explicit):
        raise ValueError('Invalid recorded RTTI selection')
    name = selection['class_name']
    table_field = 'primary_vtable_rva' if 'primary_vtable_rva' in selection else 'vtable_rva'
    table = address(selection[table_field])
    descriptor = address(selection['type_descriptor_rva'])
    slots = selection['slots']
    if not isinstance(name, str) or not 1 <= len(name) <= 512 or table < 8 or table % 8 or not isinstance(slots, list) or not 1 <= len(slots) <= 64:
        raise ValueError('Invalid recorded RTTI class, vtable or slot count')
    result = dict(class_name=name, type_descriptor_rva=hex(descriptor))
    result[table_field] = hex(table)
    if table_field == 'vtable_rva':
        loc = address(selection['locator_rva'])
        code = bytes.fromhex(selection['locator_code_hex'])
        if not 0 < loc <= 0xffffffff - 23 or loc % 4 or len(code) != 24:
            raise ValueError('Invalid recorded RTTI locator size or bounds')
        signature, offset, constructor, td, hierarchy, self_rva = struct.unpack('<6I', code)
        if ((signature, td, self_rva) != (1, descriptor, loc) or not descriptor or not hierarchy or
                type(selection['subobject_offset']) is not int or selection['subobject_offset'] != offset or
                type(selection['constructor_displacement']) is not int or selection['constructor_displacement'] != constructor):
            raise ValueError('Recorded RTTI locator bytes differ from its type or offsets')
        result.update(locator_rva=hex(loc), locator_code_hex=code.hex(),
                      subobject_offset=offset, constructor_displacement=constructor)
    normalized = []
    seen_slots, entries = set(), set()
    for row in slots:
        if not isinstance(row, dict) or set(row) != {'slot', 'word_rva', 'entry_rva'}:
            raise ValueError('Invalid recorded RTTI slot')
        slot, word, target = row['slot'], address(row['word_rva']), address(row['entry_rva'])
        if type(slot) is not int or not 0 <= slot < 512 or slot in seen_slots or word != table + slot * 8:
            raise ValueError('Recorded RTTI slot does not match its selected table word')
        seen_slots.add(slot)
        entries.add(target)
        normalized.append(dict(slot=slot, word_rva=hex(word), entry_rva=hex(target)))
    if requested is not None and entries != set(requested):
        raise ValueError('Recorded RTTI entries differ from selected body accounting')
    return dict(result, slots=normalized)


def checked_fixed_adjustors(rows, rtti, requested, rejected):
    from freeze_engine_evidence import fixed_rcx_tail_target

    offset = rtti.get('subobject_offset')
    if ('vtable_rva' not in rtti or not 1 <= offset <= 127 or rtti['constructor_displacement'] != 0 or
            not isinstance(rows, list) or len(rows) > 64):
        raise ValueError('Invalid fixed adjustor scope or row count')
    entries = {address(row['entry_rva']) for row in rtti['slots']}
    sources, targets, normalized = set(), set(), []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'entry_rva', 'target_rva', 'receiver_delta', 'code_hex', 'body_sha256'}:
            raise ValueError('Invalid recorded fixed adjustor row')
        entry, target = address(row['entry_rva']), address(row['target_rva'])
        code = bytes.fromhex(row['code_hex'])
        if (entry in sources or entry not in entries or entry not in rejected or fixed_rcx_tail_target(code, entry, offset) != target or
                type(row['receiver_delta']) is not int or row['receiver_delta'] != -offset or
                hashlib.sha256(code).hexdigest() != row['body_sha256']):
            raise ValueError('Recorded fixed adjustor does not match its bytes, slot or offset')
        sources.add(entry)
        targets.add(target)
        normalized.append(dict(row, entry_rva=hex(entry), target_rva=hex(target), code_hex=code.hex()))
    if entries | targets != set(requested):
        raise ValueError('Recorded slot and adjustor targets differ from selected body accounting')
    return normalized


def checked_import_slots(imports):
    if not isinstance(imports, list) or not 1 <= len(imports) <= 64:
        raise ValueError('Invalid bounded source import selection')
    slots = {}
    for item in imports:
        if not isinstance(item, dict) or set(item) != {'iat_rva', 'dll', 'name', 'ordinal'}:
            raise ValueError('Invalid recorded PE import')
        at, dll, name, ordinal = address(item['iat_rva']), item['dll'], item['name'], item['ordinal']
        named = isinstance(name, str) and bool(name) and name.isascii() and ordinal is None
        by_ordinal = name is None and type(ordinal) is int and 0 <= ordinal <= 0xffff
        if at in slots or not isinstance(dll, str) or not dll or not dll.isascii() or not (named or by_ordinal):
            raise ValueError('Invalid or duplicate recorded PE import')
        slots[at] = dict(iat_rva=hex(at), dll=dll, name=name, ordinal=ordinal)
    return slots


def check_import_sites(row, sites, targets, start, end, *, thunks=False):
    candidates = row['raw_candidates']
    if (row['walk']['complete_static_walk'] is not True or not isinstance(sites, list) or not 1 <= len(sites) <= 4096 or
            not isinstance(candidates, list) or len(candidates) > 4096):
        raise ValueError('Invalid accepted import caller walk')
    key = 'target_rva' if thunks else 'iat_rva'
    opcodes = {'direct_call': b'\xe8', 'tail_jump': b'\xe9'} if thunks else {'import_call': b'\xff\x15'}
    source = {(address(site['rva']), address(site[key])) for site in candidates}
    seen = set()
    for site in sites:
        at, target = address(site['rva']), address(site[key])
        raw = bytes.fromhex(site['code_hex'])
        opcode = opcodes.get(site['kind'])
        if (opcode is None or len(raw) != len(opcode) + 4 or not raw.startswith(opcode) or
                not start <= at < at + len(raw) <= end or target not in targets or at in seen or
                at + len(raw) + struct.unpack_from('<i', raw, len(opcode))[0] != target or (at, target) not in source):
            raise ValueError('Recorded call or jump does not match its selected relative target')
        seen.add(at)


def checked_import_thunks(thunks, slots, callers):
    from trace_engine_calls import import_jump_slot

    if not isinstance(thunks, list) or not 1 <= len(thunks) <= 64:
        raise ValueError('Invalid bounded source import jump selection')
    entries, used = {}, set()
    for row in thunks:
        if not isinstance(row, dict) or set(row) != {'entry_rva', 'iat_rva', 'code_hex', 'incoming_sites'}:
            raise ValueError('Invalid recorded import jump')
        at, slot = address(row['entry_rva']), address(row['iat_rva'])
        code, count = bytes.fromhex(row['code_hex']), row['incoming_sites']
        if at in entries or slot not in slots or import_jump_slot(at, code) != slot or type(count) is not int or count < 0:
            raise ValueError('Recorded import jump bytes, slot or incoming count differ')
        entries[at] = dict(entry_rva=hex(at), iat_rva=hex(slot), code_hex=code.hex(), incoming_sites=count)
        used.add(slot)
    if used != slots.keys():
        raise ValueError('Recorded import jump slot selection differs')
    observed, seen_callers = Counter(), set()
    for caller in callers:
        walk, sites = caller['walk'], caller['sites']
        start, end = address(walk['function_rva']), address(walk['end_rva'])
        if start in seen_callers:
            raise ValueError('Duplicate recorded import jump caller')
        seen_callers.add(start)
        check_import_sites(caller, sites, entries, start, end, thunks=True)
        observed.update(address(site['target_rva']) for site in sites)
    if any(row['incoming_sites'] != observed[at] for at, row in entries.items()):
        raise ValueError('Recorded import jump incoming site counts differ')
    return list(entries.values())


def check_switch_table_data(data, function, case, projected):
    from trace_engine_calls import MAX_SWITCH_DWORD_CELLS, MAX_SWITCH_REMAP_BYTES, switch_data_ranges

    jump_table = address(case['jump_table_rva'])
    direct = case.get('table_kind') == 'direct_dword'
    count = case['index_limit'] + 1
    if direct:
        if not isinstance(data, dict) or set(data) != {'dword_hex'} or not isinstance(data['dword_hex'], str):
            raise ValueError('Invalid recorded direct switch table data')
        if not 1 <= count <= MAX_SWITCH_DWORD_CELLS or len(data['dword_hex']) != 8 * count:
            raise ValueError('Invalid bounded direct switch cells')
        words = bytes.fromhex(data['dword_hex'])
        if len(words) != 4 * count:
            raise ValueError('Invalid bounded direct switch cells')
        dwords = {i: words[i * 4:i * 4 + 4] for i in range(count)}
        ranges = [(jump_table, jump_table + len(words))]
        spans = {jump_table: words}
        summary = dict(indexed_dwords=count)
    else:
        if not isinstance(data, dict) or set(data) != {'byte_hex', 'dword_cells'}:
            raise ValueError('Invalid recorded switch table data')
        remap = bytes.fromhex(data['byte_hex'])
        cells = data['dword_cells']
        indices = sorted(set(remap))
        if (len(remap) != count or not 1 <= len(remap) <= MAX_SWITCH_REMAP_BYTES or
                not isinstance(cells, list) or len(cells) != len(indices)):
            raise ValueError('Invalid bounded remap or referenced cells')
        dwords = {}
        for index, cell in zip(indices, cells):
            if (not isinstance(cell, dict) or set(cell) != {'byte_value', 'dword_hex'} or
                    type(cell['byte_value']) is not int or cell['byte_value'] != index):
                raise ValueError('Recorded switch table does not contain exactly its referenced cells')
            word = bytes.fromhex(cell['dword_hex'])
            if len(word) != 4:
                raise ValueError('Recorded switch table cell is not a dword')
            dwords[index] = word
        byte_table = address(case['byte_table_rva'])
        ranges = switch_data_ranges(byte_table, len(remap), jump_table, dwords)
        spans = {byte_table: remap, **{jump_table + 4 * i: word for i, word in dwords.items()}}
        summary = dict(remap_bytes=len(remap), referenced_dwords=len(cells))
    start, end = address(projected['function_rva']), address(projected['end_rva'])
    code = bytes.fromhex(function['code_hex'])
    if len(code) != end - start:
        raise ValueError('Recorded switch function body bounds differ')
    for at, raw in spans.items():
        first, last = max(at, start), min(at + len(raw), end)
        if first < last and raw[first - at:last - at] != code[first - start:last - start]:
            raise ValueError('Recorded switch table bytes differ from the saved function body')

    def in_data(at):
        return any(low <= at < high for low, high in ranges)

    destinations = {address(case['default_rva']), *(int.from_bytes(raw, 'little') for raw in dwords.values())}
    if any(not start <= at < end or in_data(at) for at in destinations) or in_data(start):
        raise ValueError('Recorded switch table target leaves code or enters selected data')
    lookup = case['lookup']
    if lookup is not None:
        index = case['normalized_index'] if direct else remap[case['normalized_index']]
        if (not direct and lookup['byte_value'] != index) or bytes.fromhex(lookup['dword_hex']) != dwords[index]:
            raise ValueError('Recorded switch lookup differs from the full table')
    reached_data = set()
    for unresolved in projected['unresolved']:
        at = address(unresolved['rva'])
        if unresolved['reason'] == 'edge enters selected data':
            if not in_data(at):
                raise ValueError('Recorded projected path enters an unverified data address')
            reached_data.add(at)
        elif unresolved['reason'] == 'undecodable or truncated before selected data':
            bound = address(unresolved['bound_rva'])
            if in_data(at) or not 0 < bound - at < 15 or not any(low == bound for low, _ in ranges):
                raise ValueError('Recorded projected instruction has an invalid data bound')
    for edge in projected['edges']:
        source, destination = address(edge['source']), address(edge['destination'])
        if in_data(source) or (not edge['external'] and in_data(destination) and destination not in reached_data):
            raise ValueError('Recorded projected edge crosses selected data without an unresolved path')
    summary['data_spans'] = [dict(start_rva=hex(low), end_rva=hex(high)) for low, high in ranges]
    return summary


def compact_stop_calls(rows, function):
    from trace_engine_calls import checked_stop_call

    if not isinstance(rows, list) or not 1 <= len(rows) <= 16:
        raise ValueError('Invalid bounded source stop call selection')
    selected = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'call_rva', 'entry_rva', 'end_rva', 'stop_rva', 'code_hex', 'body_sha256'}:
            raise ValueError('Invalid recorded stop call')
        site = checked_stop_call(function, row)
        if site in selected:
            raise ValueError('Duplicate recorded stop call')
        selected[site] = {key: row[key] for key in ('call_rva', 'entry_rva', 'stop_rva', 'body_sha256')}
    return selected


def compact_switch_cases(cases, functions, stop_sites=()):
    if not isinstance(cases, list) or not 1 <= len(cases) <= 64 or len(functions) != 1:
        raise ValueError('Invalid bounded source switch cases')
    function, = functions
    walk = function['walk']
    start, end = address(walk['function_rva']), address(walk['end_rva'])
    instructions = {address(row['rva']): row['size'] for row in function['instructions']}
    seen, compact, recorded_tables = set(), [], {}
    for case in cases:
        selector, guard, jump, default, selected, jump_table = (
            address(case[key]) for key in ('selector_rva', 'guard_rva', 'indirect_jump_rva', 'default_rva',
                                           'selected_rva', 'jump_table_rva'))
        value, adjustment, index, limit = (case[key] for key in ('input_u32', 'index_adjustment', 'normalized_index', 'index_limit'))
        direct = case.get('table_kind') == 'direct_dword'
        if ('table_kind' in case and not direct or direct and ('byte_table_rva' in case or adjustment != -1) or
                not direct and 'byte_table_rva' not in case):
            raise ValueError('Invalid recorded switch table layout')
        byte_table = None if direct else address(case['byte_table_rva'])
        if (any(type(item) is not int for item in (value, adjustment, index, limit)) or not 0 <= value <= 0xffffffff or
                not -(1 << 31) <= adjustment < (1 << 31) or not 0 <= limit <= 0xffffffff or
                index != (value + adjustment) & 0xffffffff or (selector, value) in seen or
                not {selector, guard, jump} <= instructions.keys() or not start <= default < end or not start <= selected < end):
            raise ValueError('Recorded switch guard, normalization or destination differs')
        seen.add((selector, value))
        lookup = case['lookup']
        if index <= limit:
            keys = {'dword_hex', 'dword_rva'} if direct else {'dword_hex', 'dword_rva', 'byte_rva', 'byte_value'}
            if not isinstance(lookup, dict) or set(lookup) != keys or not isinstance(lookup['dword_hex'], str):
                raise ValueError('Recorded in-range switch must supply a table cell')
            cell_index = index if direct else lookup['byte_value']
            if not direct and (type(cell_index) is not int or not 0 <= cell_index <= 255 or
                               address(lookup['byte_rva']) != byte_table + index):
                raise ValueError('Recorded switch byte remap differs')
            raw = bytes.fromhex(lookup['dword_hex'])
            if (len(raw) != 4 or address(lookup['dword_rva']) != jump_table + 4 * cell_index or
                    int.from_bytes(raw, 'little') != selected):
                raise ValueError('Recorded switch table cell differs')
            if direct:
                at = jump_table + 4 * index
                first, last = max(at, start), min(at + 4, end)
                if first < last and raw[first - at:last - at] != bytes.fromhex(function['code_hex'])[first - start:last - start]:
                    raise ValueError('Recorded direct switch cell differs from the saved function body')
        elif lookup is not None or selected != default:
            raise ValueError('Recorded out-of-range switch must use its default')
        projected = case['projected_walk']
        if (any(projected[key] != walk[key] for key in ('function_rva', 'end_rva', 'body_sha256')) or
                type(projected['complete_static_walk']) is not bool or
                projected['complete_static_walk'] != (not projected['unresolved'])):
            raise ValueError('Recorded projected switch walk differs from the selected body')
        watched_edges = {at: set() for at in (guard, jump)}
        for edge in projected['edges']:
            source = address(edge['source'])
            if source in watched_edges:
                watched_edges[source].add((address(edge['destination']), edge['external']))
        expected = ({(guard + instructions[guard], False)}, {(selected, False)}) if lookup is not None else (
            {(default, False)}, set())
        if (watched_edges[guard], watched_edges[jump]) != expected:
            raise ValueError('Recorded projected switch edges differ')
        row = dict(selector_rva=hex(selector), input_u32=value, normalized_index=index, index_limit=limit,
                   selected_rva=hex(selected), lookup=lookup, projected_complete=projected['complete_static_walk'],
                   projected_unresolved_count=len(projected['unresolved']), scope=case['scope'])
        if direct:
            row['table_kind'] = 'direct_dword'
        if 'table_data' in case:
            table = case['table_data']
            if recorded_tables.setdefault(selector, table) != table:
                raise ValueError('Recorded projections disagree on selected switch table data')
            row['table_data'] = check_switch_table_data(table, function, case, projected)
        if stop_sites:
            reached = case['reached_stop_calls']
            if not isinstance(reached, list) or len(reached) > len(stop_sites):
                raise ValueError('Invalid recorded reached stop calls')
            stops = [address(at) for at in reached]
            destinations = {start}
            for edge in projected['edges']:
                if address(edge['source']) in stop_sites:
                    raise ValueError('Projected edge continues after a checked stop call')
                if not edge['external']:
                    destinations.add(address(edge['destination']))
            expected = destinations.intersection(stop_sites)
            if (stops != sorted(set(stops)) or not set(stops) <= expected or
                    projected['complete_static_walk'] and set(stops) != expected):
                raise ValueError('Recorded reached stop calls differ from the projected walk')
            row['reached_stop_calls'] = reached
        elif 'reached_stop_calls' in case:
            raise ValueError('Recorded switch stop calls lack source evidence')
        compact.append(row)
    return compact


def summarize(value,entries=(),around=None,radius=32,calls=False,decode=None,entry_range=None,site_context=False):
    if type(radius) is not int or not 0<=radius<=512:raise ValueError('Radius must be0..512 bytes')
    selected={address(e) for e in entries}
    if len(selected)>64:raise ValueError('At most64 selected entries')
    if around is not None:around=address(around)
    if entry_range is not None:
        low,high=map(address,entry_range)
        if low>=high:raise ValueError('Ascending exclusive entry range required')
    output=[];matched=0;source_rows=rows(value);matched_leaves=set()
    import_call_report = value['format'] == 'fdkss.engine_import_calls'
    import_thunk_report = value['format'] == 'fdkss.engine_import_thunks'
    import_slots = checked_import_slots(value['imports']) if import_call_report or import_thunk_report else None
    import_thunks = checked_import_thunks(value['thunks'], import_slots, value['callers']) if import_thunk_report else None
    for role,row,sites in source_rows:
        if not isinstance(row,dict):raise ValueError('Evidence row object required')
        if row.get('rejected'):
            at=address(row['entry_rva'])
            if selected and at not in selected:continue
            if entry_range is not None and not low<=at<high:continue
            if around is not None and at!=around:continue
            matched+=1
            if len(output)>=MAX_ROWS:continue
            output.append(dict(role=role,entry_rva=hex(at),status='rejected',reason=row['reason']));continue
        walk=row['walk'];start,end=address(walk['function_rva']),address(walk['end_rva'])
        if not 0<end-start<=1024*1024:raise ValueError('Invalid bounded function span')
        if type(walk['complete_static_walk']) is not bool:raise ValueError('Explicit static-walk status required')
        if selected and start not in selected:continue
        if entry_range is not None and not low<=start<high:continue
        if around is not None and not start<=around<end:continue
        matched+=1
        if role=='leaf-sequence':matched_leaves.add(start)
        if len(output)>=MAX_ROWS:continue
        unresolved=walk.get('unresolved',[])
        result=dict(role=role,entry_rva=hex(start),end_rva=hex(end),
                    complete_static_walk=walk['complete_static_walk'],
                    unresolved_count=len(unresolved),unresolved=unresolved[:64],
                    unresolved_truncated=len(unresolved)>64)
        if role=='leaf-sequence':
            result.update(registered_function_family=False,anchors=row['anchors'],
                sequence_boundary='Anchored entry through first plain RET; no ABI, receiver or lifetime proof')
        if not isinstance(sites,list) or len(sites)>4096:raise ValueError('Excessive or invalid selected sites')
        if import_call_report and role == 'caller-walk':
            check_import_sites(row, sites, import_slots, start, end)
        result.update(selected_site_count=len(sites),selected_sites=sites[:64],selected_sites_truncated=len(sites)>64)
        if 'code_hex' not in row:
            result.update(status='walk-only',body_bytes_available=False,
                          recorded_body_sha256=walk.get('body_sha256'),
                          next_step='Inspect this primary entry with trace_engine_calls.py --entry for body bytes')
        else:
            body=bytes.fromhex(row['code_hex'])
            digest=hashlib.sha256(body).hexdigest()
            if len(body)!=end-start or digest!=walk['body_sha256']:raise ValueError('Body size/hash differs from walk')
            for site in sites:
                if 'code_hex' not in site:raise ValueError('Body-backed selected site lacks bytes')
                raw=bytes.fromhex(site['code_hex']);at=address(site['rva'])
                if not raw or not start<=at<at+len(raw)<=end or body[at-start:at-start+len(raw)]!=raw:
                    raise ValueError('Selected site bytes differ from provided body')
            source=row['instructions']
            if len(source)>100000:raise ValueError('Excessive instruction count')
            if 'instruction_count' in walk and walk['instruction_count']!=len(source):raise ValueError('Instruction count differs from walk')
            instructions=[instruction(i,start,end,body) for i in source]
            if any(address(a['rva'])+a['size']>address(b['rva']) for a,b in zip(instructions,instructions[1:])):
                raise ValueError('Overlapping or unordered instructions')
            centers=sorted(address(s['rva']) for s in sites) if site_context else []
            def near_site(at):
                index=bisect.bisect_left(centers,at)
                return any(0<=n<len(centers) and abs(centers[n]-at)<=radius for n in (index-1,index))
            chosen=[i for i in instructions if ((calls and 'call' in i['kind']) or near_site(address(i['rva'])) or
                    (around is not None and around-radius<=address(i['rva'])<=around+radius))]
            result.update(status='body-consistent',body_bytes_available=True,bytes=len(body),sha256=digest,
                          instruction_count=len(instructions),selected_instruction_count=len(chosen),
                          instructions_truncated=len(chosen)>512,instructions=chosen[:512])
            if decode:
                for i in result['instructions']:i['assembly']=decode(bytes.fromhex(i['code_hex']),address(i['rva']))
        output.append(result)
    if (selected or around is not None or entry_range is not None) and not output:raise ValueError('No supplied evidence row matches the selection')
    result=dict(format='fdkss.engine-evidence-summary',version=1,source_format=value['format'],
                recorded_executable_sha256=value.get('executable_sha256'),rows=output,
                source_rows=len(source_rows),matched_rows=matched,rows_truncated=matched>len(output),
                rejected_candidates=value.get('rejected',[])[:64],
                rejected_candidates_truncated=len(value.get('rejected',[]))>64,
                scope='Byte consistency inside supplied evidence; no executable reread, ABI, lifetime or runtime acceptance',
                limitations=value.get('limitations',[]))
    if import_slots is not None:
        result['source_imports'] = list(import_slots.values())
    if import_thunks is not None:
        result['source_import_thunks'] = import_thunks
    if 'switch_cases' in value:
        stop_sites = {}
        if 'stop_calls' in value:
            if len(value['functions']) != 1:
                raise ValueError('Recorded stop calls require one original caller entry')
            stop_sites = compact_stop_calls(value['stop_calls'], value['functions'][0])
            result['source_stop_calls'] = list(stop_sites.values())
        result['source_switch_cases'] = compact_switch_cases(value['switch_cases'], value['functions'], stop_sites)
    elif 'stop_calls' in value:
        raise ValueError('Recorded stop calls require switch projections')
    if 'rtti_adjustors' in value and (value['format'] != 'fdkss.engine_member_effects' or
                                     'selection' not in value or 'rtti_selection' not in value):
        raise ValueError('Fixed adjustors require an explicit recorded RTTI member selection')
    if 'max_member_offset' in value:
        from trace_engine_members import DEFAULT_MEMBER_OFFSET, watch_ranges

        ceiling = address(value['max_member_offset'])
        members, watches = value.get('members'), value.get('watches', [])
        if (value['format'] != 'fdkss.engine_member_effects' or ceiling <= DEFAULT_MEMBER_OFFSET or
                not isinstance(members, list) or not isinstance(watches, list) or not 1 <= len(members) + len(watches) <= 64):
            raise ValueError('Invalid recorded member offset ceiling or selection')
        ranges = [(address(row['member']), row['bytes']) for row in watches]
        watch_ranges(ranges, max_member_offset=ceiling)
        minimum = 0 if 'selection' in value else 128
        if any(not minimum <= address(member) <= ceiling for member in members):
            raise ValueError('Recorded member exceeds its displacement scope')
        result['source_max_member_offset'] = hex(ceiling)
    if value['format']=='fdkss.frozen_engine_evidence' and 'leaf_data' in value:
        refs=value['leaf_data']['references'];chosen=[r for r in refs if r['sequence_entry'] in matched_leaves]
        result['leaf_data']=dict(sequences_scanned=len(value['leaf_sequences']),matched_sequences=len(matched_leaves),
            source_read_references=len(refs),matched_read_references=len(chosen),omitted_read_references=len(refs)-len(chosen),
            references=[dict(sequence_entry_rva=hex(r['sequence_entry']),instruction_rva=hex(r['instruction_rva']),
                             data_rva=hex(r['rva']),bytes=r['bytes'],sha256=r['sha256']) for r in chosen],
            scope='Recorded PE-declared read-only spans and source instructions; no executable reread, runtime constancy, type or ABI proof')
    if value['format']=='fdkss.engine_member_effects' and 'selection' in value:
        selection=value['selection'];requested=selection['requested_entries'];unmatched=value['unmatched_entries']
        if (selection.get('mode')!='primary_entries' or not isinstance(requested,list) or not 1<=len(requested)<=64 or
                not isinstance(unmatched,list) or len(unmatched)>64):raise ValueError('Invalid bounded source member selection')
        wanted=[address(e) for e in requested]
        if len(set(wanted))!=len(wanted):raise ValueError('Duplicate source requested entries')
        accepted=[address(row['walk']['function_rva']) for _,row,_ in source_rows]
        rejected=[address(row['entry_rva'] if 'entry_rva' in row else row['function']['walk']['function_rva']) for row in value.get('rejected',[])]
        absent=[]
        for row in unmatched:
            at=address(row['entry_rva']);digest=row['body_sha256']
            if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):raise ValueError('Invalid unmatched source body hash')
            absent.append(at)
        observed=accepted+rejected+absent
        if len(observed)!=len(wanted) or len(set(observed))!=len(observed) or set(observed)!=set(wanted):
            raise ValueError('Source selected entry accounting differs')
        result['source_selection']=dict(mode='primary_entries',requested_entries=[hex(e) for e in wanted],
            matching_entries=len(accepted),rejected_entries=len(rejected),unmatched_entries=len(absent))
        result['unmatched_source_entries']=[dict(entry_rva=hex(at),body_sha256=row['body_sha256']) for at,row in zip(absent,unmatched)]
        if 'rtti_selection' in value:
            rtti = checked_rtti_selection(value['rtti_selection'], None if 'rtti_adjustors' in value else wanted)
            result['source_rtti_selection'] = rtti
            if 'rtti_adjustors' in value:
                result['source_rtti_adjustors'] = checked_fixed_adjustors(value['rtti_adjustors'], rtti, wanted, rejected)
    return result


def capstone_decoder():
    from capstone import Cs,CS_ARCH_X86,CS_MODE_64
    decoder=Cs(CS_ARCH_X86,CS_MODE_64)
    def decode(raw,at):
        instructions=list(decoder.disasm(raw,at,count=1))
        if len(instructions)!=1 or instructions[0].size!=len(raw):raise ValueError('Selected instruction decoding differs')
        i=instructions[0];return (i.mnemonic+' '+i.op_str).strip()
    return decode


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence',type=Path)
    parser.add_argument('--entry',action='append',default=[],type=lambda s:int(s,0))
    parser.add_argument('--around',type=lambda s:int(s,0))
    parser.add_argument('--entry-range',help='Select primary entries START:END (exclusive), expressed as RVAs')
    parser.add_argument('--radius',type=int,default=32)
    parser.add_argument('--calls',action='store_true')
    parser.add_argument('--site-context',action='store_true',help='Include instruction neighborhoods around selected member/reference sites')
    parser.add_argument('--disassemble',action='store_true',help='Decode selected instructions using pinned Capstone dependency')
    parser.add_argument('--output',type=Path,help='New private output, otherwise stdout')
    args=parser.parse_args()
    try:
        with args.evidence.open('rb') as stream:data=stream.read(MAX_INPUT+1)
        if len(data)>MAX_INPUT:raise ValueError('Evidence input exceeds128MiB bound')
        entry_range=None
        if args.entry_range:
            parts=args.entry_range.split(':')
            if len(parts)!=2:raise ValueError('Entry range must be START:END')
            entry_range=tuple(int(part,0) for part in parts)
        value=summarize(json.loads(data),args.entry,args.around,args.radius,args.calls,
                        capstone_decoder() if args.disassemble else None,entry_range,args.site_context)
        value['source']=str(args.evidence.resolve());value['source_sha256']=hashlib.sha256(data).hexdigest()
        output=json.dumps(value,indent=2,allow_nan=False)+'\n'
        if args.output:
            with args.output.open('x',encoding='utf8') as stream:stream.write(output)
        else:print(output,end='')
        return 0
    except (OSError,ValueError,KeyError,TypeError,AttributeError,ImportError) as error:
        print(json.dumps(dict(status='refused',error=str(error))));return 2


if __name__=='__main__':raise SystemExit(main())
