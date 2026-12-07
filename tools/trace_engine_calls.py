"""Trace direct and selected PE import calls in original x64 function families.

Offline evidence only. Does not infer receiver types, ABI or runtime ownership.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct

from discover_actor_cleanup_callers import capstone_decoder, walk_function
from pe_unwind import from_pe


def inspect_function(image, executable, families, entry, decode, *, data_ranges=()):
    """Preserve a whole primary-entry family; rejected walks are evidence only."""
    if type(entry) is not int or not 1 <= len(image) <= 128 * 1024 * 1024:
        raise ValueError('invalid entry or mapped-image bound')
    if not executable or any(not 0 <= a < b <= len(image) for a, b in executable):
        raise ValueError('invalid executable section bounds')
    a, b = families.contiguous(entry)
    if a != entry or not 0 <= a < b <= len(image) or not any(x <= a and b <= y for x, y in executable):
        raise ValueError('exact primary entry within executable sections required')
    instructions = {}
    def record(at, end):
        row = decode(at, end)
        if row:
            instructions[at] = row
        return row
    walk = walk_function(image, a, b, -1, record, data_ranges=data_ranges)
    return dict(walk=walk, code_hex=image[a:b].hex(), runtime_profile_accepted=False,
                instructions=[dict(rva=hex(at), size=row['size'], kind=row['kind'],
                                   target_rva=None if row.get('target') is None else hex(row['target']),
                                   code_hex=image[at:at + row['size']].hex())
                              for at, row in sorted(instructions.items())])


def analyze_barrier(function, before, after):
    """Check static paths from one decoded instruction to a required later node.

    This is control-flow evidence only: visiting a call is not proof that a wait
    succeeds. Calls are assumed to return; exceptional edges and conditional
    feasibility remain outside the underlying static walk.
    """
    if not function.get('walk', {}).get('complete_static_walk'):
        raise ValueError('barrier analysis requires a complete static walk')
    instructions = {int(row['rva'], 16): row for row in function['instructions']}
    if type(before) is not int or type(after) is not int or before == after or \
            before not in instructions or after not in instructions:
        raise ValueError('two distinct decoded entry-reachable instruction RVAs required')
    successors = {at: set() for at in instructions}
    external = set()
    for edge in function['walk']['edges']:
        source, destination = int(edge['source'], 16), int(edge['destination'], 16)
        if source not in successors:
            raise ValueError('edge source is not a decoded instruction')
        if edge['external']:
            external.add(source)
        elif destination not in successors:
            raise ValueError('edge destination is not a decoded instruction')
        else:
            successors[source].add(destination)
    pending, avoiding, exits = [before], set(), set()
    reaches_after = False
    while pending:
        at = pending.pop()
        if at == after:
            reaches_after = True
            continue
        if at in avoiding:
            continue
        avoiding.add(at)
        if at in external or not successors[at]:
            exits.add(at)
        pending.extend(successors[at])
    # A reachable cycle can avoid the barrier indefinitely under unsolved
    # predicates. Removing acyclic vertices detects this without recursive DFS.
    incoming = {at: 0 for at in avoiding}
    for at in avoiding:
        for destination in successors[at] & avoiding:
            incoming[destination] += 1
    ready = [at for at, count in incoming.items() if count == 0]
    removed = 0
    while ready:
        at = ready.pop(); removed += 1
        for destination in successors[at] & avoiding:
            incoming[destination] -= 1
            if incoming[destination] == 0:
                ready.append(destination)
    cycle = removed != len(avoiding)
    return dict(before_rva=hex(before), barrier_rva=hex(after),
        barrier_reachable=reaches_after,
        bypass_exit_rvas=[hex(at) for at in sorted(exits)],
        avoiding_barrier_cycle_possible=cycle,
        all_finite_static_exit_paths_cross_barrier=reaches_after and not exits,
        barrier_on_every_static_path=reaches_after and not exits and not cycle,
        runtime_synchronization_verified=False,
        limitations='Instruction ordering only: calls assumed to return, predicates unsolved; wait results, handles, receiver ownership, exceptions and runtime synchronization are unverified.')


MAX_SWITCH_REMAP_BYTES = 4096
MAX_SWITCH_DWORD_CELLS = 4096


def checked_stop_call(function, selection):
    """Check an exact caller anchor and a bounded, straight-line trap wrapper."""
    site, entry, end, stop = (int(selection[key], 16) for key in ('call_rva', 'entry_rva', 'end_rva', 'stop_rva'))
    body = bytes.fromhex(selection['code_hex'])
    start, caller_end = (int(function['walk'][key], 16) for key in ('function_rva', 'end_rva'))
    if (not 0 <= entry < end <= 0xffffffff or not 1 <= len(body) <= 512 or end - entry != len(body) or
            entry < caller_end and start < end or hashlib.sha256(body).hexdigest() != selection['body_sha256']):
        raise ValueError('invalid bounded original trap wrapper body')
    row = next((i for i in function['instructions'] if i['rva'] == hex(site)), None)
    if not row or row['kind'] != 'call' or row['target_rva'] != hex(entry):
        raise ValueError('stop call requires a decoded direct call to the exact wrapper entry')
    code = bytes.fromhex(row['code_hex'])
    original = bytes.fromhex(function['code_hex'])
    if (not start <= site < site + 5 <= caller_end or len(code) != 5 or code[0] != 0xe8 or
            original[site - start:site - start + 5] != code or site + 5 + struct.unpack_from('<i', code, 1)[0] != entry):
        raise ValueError('stop call requires matching original rel32 bytes')

    decode = capstone_decoder(body)
    at = 0
    for _ in range(64):
        instruction = decode(at, len(body))
        if not instruction:
            break
        size, kind = instruction['size'], instruction['kind']
        if kind == 'stop' and body[at:at + size] in (b'\xcc', b'\x0f\x0b') and entry + at == stop:
            return site
        if kind not in ('ordinary', 'call'):
            break
        at += size
    raise ValueError('stop wrapper must reach the exact INT3 or UD2 in a bounded straight-line walk')


def select_stop_calls(image, executable, families, function, pairs, decode):
    if 'walk' not in function:
        raise ValueError('stop calls require an inspected primary caller entry')
    selected = []
    for site, entry in pairs:
        wrapper = inspect_function(image, executable, families, entry, decode)
        walk = wrapper['walk']
        if not walk['complete_static_walk'] or not wrapper['instructions']:
            raise ValueError('stop wrapper requires a complete original walk')
        row = dict(call_rva=hex(site), entry_rva=walk['function_rva'], end_rva=walk['end_rva'],
                   stop_rva=wrapper['instructions'][-1]['rva'], code_hex=wrapper['code_hex'],
                   body_sha256=walk['body_sha256'])
        checked_stop_call(function, row)
        selected.append(row)
    return selected


def switch_data_ranges(byte_table, count, jump_table, cell_indices):
    ranges = sorted([(byte_table, byte_table + count),
                     *((jump_table + index * 4, jump_table + index * 4 + 4) for index in cell_indices)])
    if any(left[1] > right[0] for left, right in zip(ranges, ranges[1:])):
        raise ValueError('compressed switch data spans overlap')
    return ranges


def project_switch_case(image, executable, readable, families, function, selector, value, decode,
                        *, with_table_data=False, stop_calls=()):
    """Resolve a selected case for a supported image-relative AMD64 switch."""
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64
    from capstone.x86_const import X86_OP_REG, X86_OP_IMM, X86_OP_MEM

    if type(value) is not int or not 0 <= value <= 0xffffffff:
        raise ValueError('switch input must be an unsigned 32-bit value')
    if 'walk' not in function:
        raise ValueError('switch selection requires an inspected primary entry')
    entry = int(function['walk']['function_rva'], 16)
    end = int(function['walk']['end_rva'], 16)
    if type(selector) is not int or not entry <= selector < end:
        raise ValueError('switch selector leaves the selected function')
    decoder = Cs(CS_ARCH_X86, CS_MODE_64)
    decoder.detail = True
    block = list(decoder.disasm(image[selector:min(end, selector+120)], selector, count=8))
    names = tuple(ins.mnemonic for ins in block)
    direct = names[:7] == ('dec', 'cmp', 'ja', 'lea', 'mov', 'add', 'jmp')
    if direct:
        block = block[:7]
    elif names != ('lea', 'cmp', 'ja', 'lea', 'movzx', 'mov', 'add', 'jmp'):
        raise ValueError('unsupported switch instruction sequence')
    ordinary = {int(row['rva'], 16): row for row in function['instructions']}
    if any(ordinary.get(ins.address, {}).get('code_hex') != bytes(ins.bytes).hex() for ins in block):
        raise ValueError('switch block must be decoded and entry-reachable in the ordinary walk')
    predecessors = {after.address: before.address for before, after in zip(block, block[1:])}
    for edge in function['walk']['edges']:
        destination = int(edge['destination'], 16)
        if destination in predecessors and int(edge['source'], 16) != predecessors[destination]:
            raise ValueError('switch block has another decoded incoming edge')
    shift, compare, guard, base, *lookups, target, add, jump = block

    def register(op, name):
        return op.type == X86_OP_REG and decoder.reg_name(op.reg) == name

    def memory(op, base_name, index=None, scale=1, width=None):
        return (op.type == X86_OP_MEM and decoder.reg_name(op.mem.base) == base_name and
                decoder.reg_name(op.mem.index) == index and not op.mem.segment and op.mem.scale == scale and
                (width is None or op.size == width))

    index_reg, base_reg, jump_reg = ('edx', 'rcx', 'rdx') if direct else ('eax', 'rdx', 'rcx')
    expected_counts = (1, 2, 1, 2, 2, 2, 1) if direct else (2, 2, 1, 2, 2, 2, 2, 1)
    if (tuple(len(ins.operands) for ins in block) != expected_counts or
            not register(shift.operands[0], index_reg) or
            not register(compare.operands[0], index_reg) or compare.operands[1].type != X86_OP_IMM or
            guard.operands[0].type != X86_OP_IMM or
            not register(base.operands[0], base_reg) or not memory(base.operands[1], 'rip') or
            not register(target.operands[0], 'edx' if direct else 'ecx') or
            not memory(target.operands[1], base_reg, 'rdx' if direct else 'rax', 4, 4) or
            not register(add.operands[0], jump_reg) or not register(add.operands[1], base_reg) or
            not register(jump.operands[0], jump_reg)):
        raise ValueError('unsupported switch register and operand layout')
    offset, byte_table = -1, None
    if not direct:
        lookup, = lookups
        if (not memory(shift.operands[1], 'rdx') or not register(lookup.operands[0], 'eax') or
                not memory(lookup.operands[1], 'rdx', 'rax', width=1)):
            raise ValueError('unsupported compressed switch normalization or byte remap')
        offset = shift.operands[1].mem.disp
        byte_table = lookup.operands[1].mem.disp
    image_base_rva = base.address + base.size + base.operands[1].mem.disp
    if image_base_rva != 0:
        raise ValueError('switch must use the original image base')
    limit = compare.operands[1].imm & 0xffffffff
    default = guard.operands[0].imm
    jump_table = target.operands[1].mem.disp
    if not 0 <= jump_table < len(image) or byte_table is not None and not 0 <= byte_table < len(image):
        raise ValueError('switch table base leaves the mapped image')
    if not entry <= default < end:
        raise ValueError('switch default leaves the selected function')
    index = (value + offset) & 0xffffffff

    def checked_read(at, width):
        if not 0 <= at < at + width <= len(image) or not any(a <= at and at + width <= b for a, b in readable):
            raise ValueError('switch table span leaves readable mapped sections')
        return image[at:at+width]

    table_data = None
    data_ranges = ()
    remap = b''
    dwords = {}
    if with_table_data:
        if direct:
            if limit >= MAX_SWITCH_DWORD_CELLS:
                raise ValueError('direct switch exceeds full table data bound')
            words = checked_read(jump_table, 4 * (limit + 1))
            dwords = {i: words[i * 4:i * 4 + 4] for i in range(limit + 1)}
            data_ranges = [(jump_table, jump_table + len(words))]
            table_data = dict(dword_hex=words.hex())
        else:
            if limit >= MAX_SWITCH_REMAP_BYTES:
                raise ValueError('compressed switch remap exceeds full table data bound')
            remap = checked_read(byte_table, limit + 1)
            dwords = {byte: checked_read(jump_table + 4 * byte, 4) for byte in sorted(set(remap))}
            data_ranges = switch_data_ranges(byte_table, len(remap), jump_table, dwords)
            table_data = dict(byte_hex=remap.hex(), dword_cells=[dict(byte_value=byte, dword_hex=word.hex())
                                                             for byte, word in dwords.items()])
        if any(a <= entry < b or a < jump.address + jump.size and selector < b for a, b in data_ranges):
            raise ValueError('switch data overlaps the function entry or dispatcher')
        destinations = {default, *(int.from_bytes(word, 'little') for word in dwords.values())}
        for address in sorted(destinations):
            instruction = decode(address, end) if entry <= address < end else None
            if not instruction or any(a < address + instruction['size'] and address < b for a, b in data_ranges):
                raise ValueError('switch table target leaves code or overlaps selected data')

    cell = None
    if index <= limit:
        cell_index = index if direct else (remap or checked_read(byte_table, limit + 1))[index]
        cell_rva = jump_table + cell_index * 4
        word = dwords[cell_index] if with_table_data else checked_read(cell_rva, 4)
        selected = struct.unpack('<I', word)[0]
        cell = dict(dword_rva=hex(cell_rva), dword_hex=word.hex()) if direct else dict(
            byte_rva=hex(byte_table + index), byte_value=cell_index, dword_rva=hex(cell_rva), dword_hex=word.hex())
    else:
        selected = default
    destination = decode(selected, end) if entry <= selected < end else None
    if destination is None:
        raise ValueError('switch destination leaves the selected function or is undecodable')
    if cell is not None:
        selected_spans = [(cell_rva, cell_rva + 4)]
        if byte_table is not None:
            selected_spans.append((byte_table, byte_table + limit + 1))
        elif cell_rva <= entry < cell_rva + 4 or cell_rva < jump.address + jump.size and selector < cell_rva + 4:
            raise ValueError('switch data overlaps the function entry or dispatcher')
        if any(a < selected + destination['size'] and selected < b for a, b in selected_spans):
            raise ValueError('switch destination overlaps a selected table span')

    def project(at, bound):
        instruction = decode(at, bound)
        if instruction is None:
            return None
        if at == guard.address:
            if cell is None:
                return dict(instruction, kind='jump', target=selected)
            return dict(instruction, kind='ordinary', target=None)
        if at == jump.address and cell is not None:
            return dict(instruction, target=selected)
        if at in stop_calls:
            return dict(instruction, kind='stop', target=None)
        return instruction

    projected = inspect_function(image, executable, families, entry, project, data_ranges=data_ranges)
    layout = dict(table_kind='direct_dword') if direct else dict(byte_table_rva=hex(byte_table))
    result = dict(selector_rva=hex(selector), input_u32=value, index_adjustment=offset, normalized_index=index,
                  index_limit=limit, guard_rva=hex(guard.address), indirect_jump_rva=hex(jump.address),
                  default_rva=hex(default), **layout, jump_table_rva=hex(jump_table),
                  selected_rva=hex(selected), lookup=cell, projected_walk=projected['walk'],
                  scope='Supplied EDX at the selected block. This fixes only the index guard and its jump. Other paths, calls and runtime values require separate evidence.')
    if table_data is not None:
        result['table_data'] = table_data
    if stop_calls:
        result['reached_stop_calls'] = [r['rva'] for r in projected['instructions'] if int(r['rva'], 16) in stop_calls]
        result['scope'] = ('Supplied EDX at the selected block and checked direct call stops. '
                           'The walk omits exception, unwind and trap-handler paths.')
    return result


compressed_switch_case = project_switch_case


def validate_trace(image, executable, targets):
    if not 1 <= len(image) <= 128 * 1024 * 1024:
        raise ValueError('mapped image exceeds trace bound')
    if not executable or any(not 0 <= a < b <= len(image) for a, b in executable):
        raise ValueError('invalid executable section bounds')
    if not targets or len(targets) > 64 or len(set(targets)) != len(targets):
        raise ValueError('one to 64 unique target RVAs required')


def validate_direct_targets(image, executable, targets):
    validate_trace(image, executable, targets)
    if any(type(at) is not int or not any(a <= at < b for a, b in executable) for at in targets):
        raise ValueError('target leaves executable sections')


def trace(image, executable, families, targets, decode):
    validate_direct_targets(image, executable, targets)
    callers, rejected = scan_calls(image, executable, families, targets, decode)
    return dict(format='fdkss.engine_direct_calls', version=1,
                targets=[hex(at) for at in targets], callers=callers, rejected=rejected,
                runtime_profile_accepted=False, limitations=[
                    'Only direct rel32 calls/tail jumps in contiguous unwind families are considered.',
                    'Calls are assumed to return and conditional predicates are unsolved.',
                    'No exceptional edges, indirect dispatch or complete caller coverage is inferred.',
                    'Targets are instruction-address candidates; receiver types, signatures and ownership remain unverified.'])


def select_import_slots(pe, image, targets):
    if not 1 <= len(targets) <= 64 or len(set(targets)) != len(targets):
        raise ValueError('one to 64 unique import IAT RVAs required')
    readable = [(s.VirtualAddress, s.VirtualAddress + s.Misc_VirtualSize)
                for s in pe.sections if s.Characteristics & 0x40000000]
    if any(type(at) is not int or not 0 <= at <= len(image) - 8 or
           not any(a <= at and at + 8 <= b for a, b in readable) for at in targets):
        raise ValueError('IAT slot leaves readable mapped sections')
    wanted = set(targets)
    found = {}
    for descriptor in getattr(pe, 'DIRECTORY_ENTRY_IMPORT', []):
        for imp in descriptor.imports:
            at = imp.address - pe.OPTIONAL_HEADER.ImageBase
            if at not in wanted:
                continue
            if at in found:
                raise ValueError(f'multiple PE imports at IAT slot {at:#x}')
            found[at] = dict(iat_rva=hex(at), dll=descriptor.dll.decode('ascii'),
                             name=imp.name.decode('ascii') if imp.name else None, ordinal=imp.ordinal)
    missing = wanted - found.keys()
    if missing:
        raise ValueError('no normal PE import at IAT slot(s) ' + ', '.join(hex(at) for at in sorted(missing)))
    return [found[at] for at in targets]


def trace_import_calls(image, executable, families, targets, decode, pe):
    validate_trace(image, executable, targets)
    imports = select_import_slots(pe, image, targets)
    callers, rejected = scan_calls(image, executable, families, targets, decode, import_calls=True)
    return dict(format='fdkss.engine_import_calls', version=1,
                imports=imports, callers=callers, rejected=rejected,
                runtime_profile_accepted=False, limitations=[
                    'Only unprefixed RIP-relative FF 15 CALL instructions through selected normal PE IAT slots are considered.',
                    'Complete entry-reachable static walks in contiguous unwind families are required; calls are assumed to return.',
                    'Delay imports, register-indirect calls, jump thunks and exceptional edges are outside this selection.',
                    'An original import slot does not identify the runtime destination, ABI, receiver or ownership.'])


def import_jump_slot(at, code):
    prefix = code[:-4]
    if prefix != b'\xff\x25' and not (len(prefix) == 3 and 0x40 <= prefix[0] <= 0x4f and prefix[1:] == b'\xff\x25'):
        raise ValueError(f'expected a RIP-relative FF 25 jump at {at:#x}')
    return at + len(code) + struct.unpack_from('<i', code, len(prefix))[0]


def trace_import_thunks(image, executable, families, entries, decode, pe):
    validate_direct_targets(image, executable, entries)
    thunks = []
    for at in entries:
        end = next(end for begin, end in executable if begin <= at < end)
        instruction = decode(at, end)
        if (not instruction or instruction['kind'] != 'jump' or instruction.get('target') is not None or
                at + instruction['size'] > end):
            raise ValueError(f'expected an indirect jump at {at:#x}')
        code = image[at:at + instruction['size']]
        slot = import_jump_slot(at, code)
        thunks.append(dict(entry_rva=hex(at), iat_rva=hex(slot), code_hex=code.hex()))
    slots = list(dict.fromkeys(int(row['iat_rva'], 16) for row in thunks))
    imports = select_import_slots(pe, image, slots)
    callers, rejected = scan_calls(image, executable, families, entries, decode, require_raw_direct=True)
    incoming = Counter(site['target_rva'] for caller in callers for site in caller['sites'])
    for row in thunks:
        row['incoming_sites'] = incoming[row['entry_rva']]
    return dict(format='fdkss.engine_import_thunks', version=1, thunks=thunks, imports=imports,
                callers=callers, rejected=rejected, runtime_profile_accepted=False, limitations=[
                    'Only explicitly selected RIP-relative FF 25 jump instructions through normal PE IAT slots are considered.',
                    'Accepted incoming sites are decoded rel32 CALL or JMP instructions in complete contiguous unwind families.',
                    'A selected entry with zero incoming sites has no complete incoming edge in this scan.',
                    'The jump and incoming sites do not establish a function boundary, runtime import destination, ABI or ownership.'])


def scan_calls(image, executable, families, targets, decode, *, import_calls=False, require_raw_direct=False):
    wanted = set(targets)
    opcodes = (b'\xff\x15',) if import_calls else (b'\xe8', b'\xe9')
    target_key = 'iat_rva' if import_calls else 'target_rva'
    raw, rejected = {}, []
    for begin, end in executable:
        for opcode in opcodes:
            size = len(opcode) + 4
            cursor = begin
            while cursor + size <= end:
                at = image.find(opcode, cursor, end - 4)
                if at < 0:
                    break
                cursor = at + 1
                target = at + size + struct.unpack_from('<i', image, at + len(opcode))[0]
                if target not in wanted:
                    continue
                try:
                    bounds = families.contiguous(at)
                    a, b = bounds
                    if not 0 <= a <= at < at + size <= b <= len(image) or not any(x <= a and b <= y for x, y in executable):
                        raise ValueError('function leaves executable bounds')
                except ValueError as error:
                    rejected.append({'rva': hex(at), target_key: hex(target), 'reason': str(error)})
                    continue
                raw.setdefault(bounds, []).append((at, target))
    callers = []
    # Walk each candidate family once. Target matching uses decoded entry-reachable
    # edges, never raw opcode matches or linear disassembly of skipped bytes.
    for (a, b), matches in sorted(raw.items()):
        instructions = {}

        def record(at, end):
            row = decode(at, end)
            if row:
                instructions[at] = row
            return row

        walk = walk_function(image, a, b, -1, record)
        if import_calls:
            sites = [dict(rva=hex(at), iat_rva=hex(target), kind='import_call', code_hex=image[at:at+6].hex())
                     for at, target in sorted(matches) if at in instructions
                     and instructions[at]['kind'] == 'call' and instructions[at]['size'] == 6
                     and instructions[at].get('target') is None]
        else:
            anchors = dict(matches) if require_raw_direct else None
            sites = [dict(rva=hex(at), target_rva=hex(row['target']),
                          kind='direct_call' if row['kind'] == 'call' else 'tail_jump',
                          code_hex=image[at:at + row['size']].hex())
                     for at, row in sorted(instructions.items())
                     if row['kind'] in ('call', 'jump') and row.get('target') in wanted and
                     (anchors is None or row['size'] == 5 and anchors.get(at) == row.get('target'))]
        row = dict(walk=walk, raw_candidates=[{'rva': hex(at), target_key: hex(target)}
                                            for at, target in sorted(matches)], sites=sites)
        if walk['complete_static_walk'] and sites:
            callers.append(row)
        else:
            row['reason'] = 'incomplete static walk' if not walk['complete_static_walk'] else 'no entry-reachable decoded target edge'
            rejected.append(row)
    return callers, rejected


def main():
    import pefile
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executable', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--target', type=lambda value: int(value, 0), action='append')
    mode.add_argument('--import-iat', type=lambda value: int(value, 0), action='append',
                      help='trace RIP-relative calls through an exact normal PE IAT slot RVA')
    mode.add_argument('--import-thunk', type=lambda value: int(value, 0), action='append',
                      help='verify a selected import jump RVA and trace its incoming direct sites')
    parser.add_argument('--sha256', help='expected executable SHA-256 (required for import and switch selections)')
    parser.add_argument('--entry', type=lambda value: int(value, 0), action='append',
                        help='inspect a complete contiguous family from its exact primary entry')
    parser.add_argument('--barrier', action='append', metavar='BEFORE:AFTER',
                        help='check static instruction ordering within exactly one selected --entry')
    parser.add_argument('--switch-case', action='append', metavar='SELECTOR:VALUE',
                        help='project a pinned byte-remapped or direct dword switch for an unsigned input in EDX')
    parser.add_argument('--with-switch-table-data', action='store_true',
                        help='check the full table data and stop projected paths at its bounds')
    parser.add_argument('--stop-call', action='append', metavar='CALL:ENTRY',
                        help='stop a switch projection at a direct call to a checked original trap wrapper')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    import_mode = args.import_iat or args.import_thunk
    if not args.target and not args.entry and not import_mode:
        parser.error('at least one --target, --import-iat, --import-thunk or --entry required')
    if (import_mode or args.switch_case or args.sha256 is not None) and not re.fullmatch(r'[0-9a-fA-F]{64}', args.sha256 or ''):
        parser.error('explicit 64-digit executable SHA-256 required')
    if args.entry and (len(args.entry) > 64 or len(set(args.entry)) != len(args.entry)):
        parser.error('one to 64 unique --entry RVAs required')
    switch_cases = []
    if args.with_switch_table_data and not args.switch_case:
        parser.error('--with-switch-table-data requires --switch-case')
    stop_pairs = []
    if args.stop_call:
        if not args.switch_case or len(args.stop_call) > 16:
            parser.error('stop calls require --switch-case and at most 16 pairs')
        try:
            for value in args.stop_call:
                site, entry = (int(part, 0) for part in value.split(':'))
                stop_pairs.append((site, entry))
            if len({site for site, _ in stop_pairs}) != len(stop_pairs):
                raise ValueError('stop call sites must be unique')
        except ValueError as error:
            parser.error(str(error))
    if args.switch_case:
        if not args.entry or len(args.entry) != 1 or len(args.switch_case) > 64:
            parser.error('switch cases require exactly one --entry and at most 64 pairs')
        try:
            for value in args.switch_case:
                pair = value.split(':')
                if len(pair) != 2:
                    raise ValueError('expected numeric SELECTOR:VALUE pair')
                switch_cases.append(tuple(int(item, 0) for item in pair))
            if len(set(switch_cases)) != len(switch_cases):
                raise ValueError('switch cases must be unique')
        except ValueError as error:
            parser.error(str(error))
    barriers = []
    if args.barrier:
        if not args.entry or len(args.entry) != 1 or len(args.barrier) > 64:
            parser.error('barriers require exactly one --entry and at most 64 pairs')
        try:
            for value in args.barrier:
                pair = value.split(':')
                if len(pair) != 2:
                    raise ValueError('expected BEFORE:AFTER RVAs')
                barriers.append(tuple(int(at, 0) for at in pair))
            if len(set(barriers)) != len(barriers):
                raise ValueError('barrier pairs must be unique')
        except ValueError as error:
            parser.error(str(error))
    if args.output.resolve() == args.executable.resolve() or args.output.exists() and args.output.samefile(args.executable):
        parser.error('output must not overwrite the executable')
    try:
        original = args.executable.read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        if args.sha256 is not None and digest != args.sha256.lower():
            raise ValueError('executable SHA-256 mismatch')
        pe = pefile.PE(data=original)
        if (import_mode or switch_cases) and ((pe.FILE_HEADER.Machine, pe.OPTIONAL_HEADER.Magic) != (0x8664, 0x20b)
                                            or not 1 <= pe.OPTIONAL_HEADER.SizeOfImage <= 128 * 1024 * 1024):
            raise ValueError('bounded AMD64 PE32+ required for pinned selection')
        families = from_pe(pe)
        image = pe.get_memory_mapped_image()
        executable = [(s.VirtualAddress, s.VirtualAddress + s.Misc_VirtualSize)
                      for s in pe.sections if s.Characteristics & 0x20000000]
        decode = capstone_decoder(image)
        if args.import_iat:
            result = trace_import_calls(image, executable, families, args.import_iat, decode, pe)
        elif args.import_thunk:
            result = trace_import_thunks(image, executable, families, args.import_thunk, decode, pe)
        elif args.target:
            result = trace(image, executable, families, args.target, decode)
        else:
            result = dict(format='fdkss.engine_direct_calls', version=1, targets=[], callers=[], rejected=[],
                          runtime_profile_accepted=False,
                          limitations=['Entry-reachable static edges only; calls assumed to return; no exceptional edges, ABI or runtime ownership proof.'])
    except (ValueError, OSError, pefile.PEFormatError) as error:
        parser.error(str(error))
    result['functions'] = []
    for entry in args.entry or []:
        try:
            row = inspect_function(image, executable, families, entry, decode)
        except ValueError as error:
            row = dict(entry_rva=hex(entry), rejected=True, reason=str(error), runtime_profile_accepted=False)
        result['functions'].append(row)
    if switch_cases:
        readable = [(s.VirtualAddress, s.VirtualAddress + s.Misc_VirtualSize)
                    for s in pe.sections if s.Characteristics & 0x40000000]
        try:
            stop_sites = set()
            if stop_pairs:
                result['stop_calls'] = select_stop_calls(image, executable, families, result['functions'][0],
                                                         stop_pairs, decode)
                stop_sites = {site for site, _ in stop_pairs}
            result['switch_cases'] = [project_switch_case(image, executable, readable, families,
                                       result['functions'][0], selector, value, decode,
                                       with_table_data=args.with_switch_table_data, stop_calls=stop_sites)
                                      for selector, value in switch_cases]
        except ValueError as error:
            parser.error(str(error))
    if barriers:
        try:
            result['barriers'] = [analyze_barrier(result['functions'][0], before, after)
                                  for before, after in barriers]
        except ValueError as error:
            parser.error(str(error))
    result.update(executable=str(args.executable.resolve()), executable_sha256=digest)
    args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
