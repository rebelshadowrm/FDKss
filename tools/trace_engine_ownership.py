"""Bounded intraprocedural address aliases for original AMD64 function evidence.

Reports watched memory effects and alias escapes. Receiver seeds are explicit
hypotheses, not inferred types. This tool never approves lifetime or attachment.
"""
import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import re
from typing import NamedTuple

from discover_actor_cleanup_callers import capstone_decoder, walk_function
from freeze_engine_evidence import decode_leaf_sequence, freeze_leaf_sequences
from pe_unwind import from_pe
from trace_engine_calls import inspect_function
from trace_engine_members import VECTOR_COPY_MOVES
from trace_engine_references import trace_references

REGISTERS = ('rax', 'rbx', 'rcx', 'rdx', 'rsi', 'rdi', 'rbp', 'rsp',
             'r8', 'r9', 'r10', 'r11', 'r12', 'r13', 'r14', 'r15')
VOLATILE = ('rax', 'rcx', 'rdx', 'r8', 'r9', 'r10', 'r11')
UNKNOWN = frozenset({None})
TOP = frozenset({'overflow'})
INDEX_REGISTERS = {'edx':'rdx','r8d':'r8','r9d':'r9'}


class Scalar(NamedTuple):
    value: int
    complete_register: bool


class RootOffset(NamedTuple):
    offset: int


def canonical(name):
    for full in REGISTERS:
        if name == full or full.startswith('r') and full[1:].isdigit() and name in (full+'d', full+'w', full+'b'):
            return full
    for full, aliases in [('rax', ('eax', 'ax', 'al', 'ah')), ('rbx', ('ebx', 'bx', 'bl', 'bh')),
                          ('rcx', ('ecx', 'cx', 'cl', 'ch')), ('rdx', ('edx', 'dx', 'dl', 'dh')),
                          ('rsi', ('esi', 'si', 'sil')), ('rdi', ('edi', 'di', 'dil')),
                          ('rbp', ('ebp', 'bp', 'bpl')), ('rsp', ('esp', 'sp', 'spl'))]:
        if name in aliases:
            return full
    return None


def bounded(values):
    values = frozenset(values)
    if ('overflow' in values or len(values) > 8 or
            any(type(v) is int and not -0x8000000 <= v <= 0x8000000 or
                isinstance(v, Scalar) and not 0 <= v.value <= 0xffffffff or
                isinstance(v, RootOffset) and not -0x8000000 <= v.offset <= 0x8000000 for v in values)):
        return TOP
    return values


def displaced(value, displacement):
    if type(value) is int:
        return value + displacement
    if isinstance(value, RootOffset):
        return RootOffset(value.offset + displacement)
    return None


def shift(values, displacement):
    if values == TOP:
        return TOP
    return bounded(displaced(v, displacement) for v in values)


def root_offsets(values):
    return sorted(value.offset for value in values if isinstance(value, RootOffset))


def is_root_load(ins, slot):
    if slot is None or ins.mnemonic != 'mov' or ins.addr_size != 8 or len(ins.operands) != 2:
        return False
    from capstone.x86_const import X86_OP_MEM, X86_OP_REG, X86_REG_RIP

    destination, source = ins.operands
    return (destination.type == X86_OP_REG and destination.size == 8 and source.type == X86_OP_MEM and
            source.size == 8 and not source.mem.index and not source.mem.segment and source.mem.base == X86_REG_RIP and
            ins.address + ins.size + source.mem.disp == slot)


def discover_root_readers(image, sections, families, slot, decode, entry_range=None):
    """Select complete reference families using original decoded qword loads."""
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64

    start, end = (0, len(image)) if entry_range is None else entry_range
    if not 0 <= start < end <= len(image):
        raise ValueError('Root reader entry range leaves the mapped image')
    references = trace_references(image, sections, families, [slot], decode)
    cs = Cs(CS_ARCH_X86, CS_MODE_64)
    cs.detail = True
    functions, readers, others, rejected = [], [], [], []
    outside = 0
    for row in references['functions']:
        fn = row['evidence']
        entry = fn['walk']['function_rva']
        if not start <= int(entry, 16) < end:
            outside += 1
            continue
        loads = []
        for site in row['sites']:
            if site['operation'] != 'read' or site['operand_bytes'] != 8:
                continue
            at = int(site['rva'], 16)
            instruction = next(cs.disasm(image[at:at + site['size']], at, count=1), None)
            if instruction is not None and instruction.size == site['size'] and is_root_load(instruction, slot):
                loads.append(site['rva'])
        if loads:
            readers.append(dict(entry_rva=entry, load_rvas=loads))
            functions.append(fn)
        else:
            others.append(dict(entry_rva=entry, sites=row['sites']))
    for row in references['rejected']:
        if 'evidence' in row:
            entry = row['evidence']['walk']['function_rva']
            item = dict(entry_rva=entry, raw_candidates=row['raw_candidates'], reason=row['reason'])
        else:
            entry = row['rva']
            item = dict(row)
        if start <= int(entry, 16) < end:
            rejected.append(item)
        else:
            outside += 1
    if len(functions) > 64:
        raise ValueError(f'Found {len(functions)} complete root readers. Select an --entry-range with at most 64 readers')
    scope = dict(slot_rva=hex(slot), entry_range=None if entry_range is None else [hex(start), hex(end)],
                 readers=readers, other_references=others, rejected=rejected, outside_range=outside,
                 limitations=references['limitations'])
    return functions, scope


def leaf_sites(leaf):
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64, CS_AC_READ, CS_AC_WRITE
    from capstone.x86_const import X86_OP_MEM, X86_OP_IMM

    entry = leaf['entry']
    body = bytes.fromhex(leaf['code_hex'])
    if (leaf['end_rva']!=entry+len(body) or hashlib.sha256(body).hexdigest()!=leaf['body_sha256'] or
            leaf['instructions']!=decode_leaf_sequence(body,entry)):
        raise ValueError('Projected leaf bytes or decode inventory differs')
    decoder = Cs(CS_ARCH_X86,CS_MODE_64)
    decoder.detail = True
    allowed_writes = set(VOLATILE)-{'rcx'}
    sites = []
    for ins in decoder.disasm(body,entry):
        if ins.mnemonic in ('ret','nop'):
            continue
        writes = {canonical(ins.reg_name(reg)) for reg in ins.regs_access()[1] if ins.reg_name(reg)!='rflags'}
        if ins.mnemonic not in ('mov','xor') or not writes<=allowed_writes:
            raise ValueError('Projected leaf changes unsupported instruction state')
        for index,operand in enumerate(ins.operands):
            if operand.type!=X86_OP_MEM:
                continue
            if (ins.mnemonic!='mov' or ins.addr_size!=8 or ins.reg_name(operand.mem.base)!='rcx' or
                    operand.mem.index or operand.mem.segment or operand.size not in (1,2,4,8)):
                raise ValueError('Projected leaf requires simple RCX-relative memory moves')
            site = dict(rva=hex(ins.address),code_hex=ins.bytes.hex(),instruction=ins.mnemonic+' '+ins.op_str,
                displacement=operand.mem.disp,operand_bytes=operand.size,read=bool(operand.access&CS_AC_READ),
                write=bool(operand.access&CS_AC_WRITE))
            if index==0 and ins.operands[1].type==X86_OP_IMM:
                site['immediate_bits'] = hex(ins.operands[1].imm & ((1<<(8*operand.size))-1))
            sites.append(site)
    return sites


def analyze_aliases(function, watches, receiver_rva=None, *, scalar_indices=None, leaves=(), root_slot=None, root_watches=()):
    """Conservative may-alias CFG walk; unknown paths remain visibly ambiguous.

    Calls clobber Windows x64 volatile registers; no callee summaries, stack
    alias reloads, indirect pointer chasing or exceptional edges are modeled.
    """
    import capstone
    from capstone.x86_const import X86_OP_REG, X86_OP_IMM, X86_OP_MEM
    walk = function.get('walk', {})
    if not walk.get('complete_static_walk'):
        raise ValueError('alias analysis requires a complete static walk')
    if (not watches and not root_watches or len(watches) > 64 or
            any(type(a) is not int or type(n) is not int or not 0 <= a < a+n <= 0x8000000 for a, n in watches)):
        raise ValueError('one to 64 bounded watched byte ranges required')
    if (bool(root_watches) != (root_slot is not None) or
            root_slot is not None and (type(root_slot) is not int or not 0 < root_slot <= 0x8000000 - 8 or root_slot % 8)):
        raise ValueError('Root watches require one aligned original root slot RVA')
    if (len(root_watches) > 64 or any(type(a) is not int or type(n) is not int or not 0 <= a < a+n <= 0x1000000
                                      for a, n in root_watches) or len({(a, n) for a, n in root_watches}) != len(root_watches)):
        raise ValueError('Expected up to 64 distinct bounded root watch ranges')
    if receiver_rva is not None and (type(receiver_rva) is not int or not 0 <= receiver_rva < 0x8000000):
        raise ValueError('receiver hypothesis must be a bounded image RVA')
    if scalar_indices is None:
        scalar_indices = {}
    if not isinstance(scalar_indices,dict) or any(reg not in INDEX_REGISTERS for reg in scalar_indices):
        raise ValueError('Scalar index hypotheses require edx, r8d or r9d')
    if any(not isinstance(values,(list,tuple)) or not 1<=len(values)<=8 or
           any(type(v) is not int or not 0<=v<=0xffffffff for v in values) or len(set(values))!=len(values)
           for values in scalar_indices.values()):
        raise ValueError('Scalar index requires 1 to 8 distinct unsigned 32-bit values')
    if len(leaves)>16:
        raise ValueError('At most 16 leaf sequences may be projected')
    start, end = int(walk['function_rva'], 16), int(walk['end_rva'], 16)
    code = bytes.fromhex(function['code_hex'])
    if not 0 <= start < end <= 0x8000000 or len(code) != end-start or hashlib.sha256(code).hexdigest() != walk['body_sha256']:
        raise ValueError('function bytes do not match complete-walk identity')
    # Reconstruct edges from the preserved original bytes: a tampered cached
    # CFG must not suppress a writer or manufacture a receiver path.
    image = bytes(start) + code
    independently_decoded = {}
    decode = capstone_decoder(image)
    def record(at, limit):
        row = decode(at, limit)
        if row:
            independently_decoded[at] = row
        return row
    rebuilt = walk_function(image, start, end, -1, record)
    if not rebuilt['complete_static_walk'] or rebuilt['edges'] != walk['edges']:
        raise ValueError('CFG evidence disagrees with original bytes')
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64); decoder.detail = True
    decoded = {}
    for row in function['instructions']:
        at = int(row['rva'], 16)
        instruction = next(decoder.disasm(code[at-start:at-start+row['size']], at, count=1), None)
        if not start <= at < end or not instruction or instruction.size != row['size'] or instruction.bytes.hex() != row['code_hex']:
            raise ValueError('instruction evidence disagrees with original bytes')
        decoded[at] = instruction
    if len(decoded) != len(function['instructions']) or decoded.keys() != independently_decoded.keys():
        raise ValueError('instruction inventory disagrees with original reachability')
    successors = {at: [] for at in decoded}
    for edge in walk['edges']:
        a, b = int(edge['source'], 16), int(edge['destination'], 16)
        if a not in decoded or not edge['external'] and b not in decoded:
            raise ValueError('CFG edge is not a decoded instruction')
        if not edge['external']:
            successors[a].append(b)
    if start not in decoded:
        raise ValueError('missing primary entry')

    anchored_leaves = {}
    for leaf in leaves:
        anchors = [anchor for anchor in leaf['anchors'] if int(anchor['rva'],0) in decoded]
        if not anchors:
            continue
        projected = leaf_sites(leaf)
        for anchor in anchors:
            at = int(anchor['rva'],0)
            call = decoded[at]
            if (at in anchored_leaves or anchor['kind']!='direct-call' or anchor['code_hex']!=call.bytes.hex() or
                    not call.group(capstone.CS_GRP_CALL) or len(call.operands)!=1 or
                    call.operands[0].type!=X86_OP_IMM or call.operands[0].imm!=leaf['entry']):
                raise ValueError('Projected leaf differs from the exact selected direct call')
            anchored_leaves[at] = (leaf,projected)

    def address(ins, memory, state):
        if memory.segment:
            return UNKNOWN
        name = ins.reg_name(memory.base)
        base = state.get(canonical(name), UNKNOWN)
        if root_slot is not None and ins.addr_size != 8:
            base = bounded(v if not isinstance(v, RootOffset) else None for v in base)
        if memory.index:
            if not scalar_indices or ins.addr_size!=8:
                return UNKNOWN
            index = state.get(canonical(ins.reg_name(memory.index)),UNKNOWN)
            if base==TOP or index==TOP:
                return TOP
            return bounded(displaced(a, i.value * memory.scale + memory.disp)
                           if isinstance(i, Scalar) and i.complete_register else None
                           for a in base for i in index)
        if name == 'rip':
            return bounded({ins.address + ins.size + memory.disp})
        return shift(base,memory.disp)

    def transfer(ins, state):
        result = dict(state)
        for reg in ins.regs_access()[1]:
            key = canonical(ins.reg_name(reg))
            if key:
                result[key] = UNKNOWN
        operands = ins.operands
        if len(operands) >= 2 and operands[0].type == X86_OP_REG and operands[0].size == 8:
            dest = canonical(ins.reg_name(operands[0].reg)); source = operands[1]
            if dest and ins.mnemonic == 'mov' and source.type == X86_OP_REG and source.size == 8:
                result[dest] = state.get(canonical(ins.reg_name(source.reg)), UNKNOWN)
            elif dest and source.type == X86_OP_MEM and is_root_load(ins, root_slot):
                result[dest] = frozenset({RootOffset(0)})
            elif dest and ins.mnemonic == 'lea' and source.type == X86_OP_MEM:
                result[dest] = address(ins, source.mem, state)
            elif dest and ins.mnemonic in ('add', 'sub') and source.type == X86_OP_IMM:
                result[dest] = shift(state.get(dest, UNKNOWN), source.imm * (-1 if ins.mnemonic == 'sub' else 1))
            elif dest and ins.mnemonic.startswith('cmov') and source.type == X86_OP_REG:
                result[dest] = bounded(state.get(dest, UNKNOWN) | state.get(canonical(ins.reg_name(source.reg)), UNKNOWN))
            elif (dest and scalar_indices and ins.mnemonic=='imul' and len(operands)==3 and source.type==X86_OP_REG and
                  source.size==8 and operands[2].type==X86_OP_IMM and 0<=operands[2].imm<=0x8000000):
                values = state.get(canonical(ins.reg_name(source.reg)),UNKNOWN)
                result[dest] = TOP if values==TOP else bounded(
                    Scalar(v.value*operands[2].imm,True) if isinstance(v,Scalar) and v.complete_register else None
                    for v in values)
        elif (scalar_indices and len(operands)==2 and ins.mnemonic=='mov' and
              all(op.type==X86_OP_REG and op.size==4 for op in operands)):
            dest = canonical(ins.reg_name(operands[0].reg))
            if dest:
                values = state.get(canonical(ins.reg_name(operands[1].reg)),UNKNOWN)
                result[dest] = TOP if values==TOP else bounded(
                    Scalar(v.value&0xffffffff,True) if isinstance(v,Scalar) else None for v in values)
        if ins.group(capstone.CS_GRP_CALL):
            for reg in VOLATILE:
                result[reg] = UNKNOWN
        return result

    initial = {reg: UNKNOWN for reg in REGISTERS}
    if receiver_rva is not None:
        initial['rcx'] = frozenset({receiver_rva})
    for register,values in scalar_indices.items():
        # An argument hypothesis names the low word. A modeled 32-bit move
        # supplies the separate zero-extension needed for 64-bit addressing.
        initial[INDEX_REGISTERS[register]] = frozenset(Scalar(v,False) for v in values)
    states, pending, steps = {start: initial}, deque([start]), 0
    while pending:
        at = pending.popleft(); steps += 1
        if steps > 1000000:
            raise ValueError('alias fixed-point budget exceeded')
        result = transfer(decoded[at], states[at])
        for successor in successors[at]:
            prior = states.get(successor)
            merged = result if prior is None else {reg: bounded(prior[reg] | result[reg]) for reg in REGISTERS}
            if prior != merged:
                states[successor] = merged
                pending.append(successor)
    effects, escapes, unresolved = [], [], []
    leaf_calls = []
    root_loads, root_effects, root_escapes, root_unresolved = [], [], [], []
    external_jumps = {int(edge['source'], 16) for edge in walk['edges'] if edge['external']}
    for at, state in sorted(states.items()):
        ins = decoded[at]
        if is_root_load(ins, root_slot):
            root_loads.append(dict(rva=hex(at), code_hex=ins.bytes.hex(), destination=ins.reg_name(ins.operands[0].reg)))
        for index, operand in enumerate(ins.operands):
            address_taken = ins.mnemonic == 'lea'
            if operand.type != X86_OP_MEM or address_taken and root_slot is None:
                continue
            addresses = address(ins, operand.mem, state)
            if root_slot is not None:
                width = 1 if address_taken else operand.size
                root_hits = [v for v in root_offsets(addresses) if any(v < a+n and a < v+width for a, n in root_watches)]
                if root_hits:
                    access = capstone.CS_AC_WRITE if index == 0 and ins.mnemonic in VECTOR_COPY_MOVES else operand.access
                    root_effects.append(dict(rva=hex(at), code_hex=ins.bytes.hex(), instruction=ins.mnemonic+' '+ins.op_str,
                        member_offsets=[hex(v) for v in root_hits], operand_bytes=width, address_taken=address_taken,
                        read=not address_taken and bool(access & capstone.CS_AC_READ),
                        write=not address_taken and bool(access & capstone.CS_AC_WRITE), ambiguous=len(addresses) != 1,
                        locked=0xf0 in ins.prefix, atomic_memory_exchange=ins.mnemonic == 'xchg'))
                base = state.get(canonical(ins.reg_name(operand.mem.base)), UNKNOWN)
                if root_offsets(base) and (None in addresses or addresses == TOP):
                    root_unresolved.append(dict(rva=hex(at), reason='unknown path, index or address width through a root-derived base'))
            if address_taken:
                continue
            known = sorted(v for v in addresses if type(v) is int)
            hits = [v for v in known if any(v < a+n and a < v+operand.size for a, n in watches)]
            if hits:
                effects.append(dict(rva=hex(at), instruction=ins.mnemonic+' '+ins.op_str,
                    address_rvas=[hex(v) for v in hits], operand_bytes=operand.size,
                    read=bool(operand.access & capstone.CS_AC_READ), write=bool(operand.access & capstone.CS_AC_WRITE),
                    ambiguous=None in addresses or len(addresses) != 1))
            # Indexed accesses through a known base are not silently treated as
            # exact addresses. A later experiment must recover the index range.
            if (operand.mem.index and any(type(v) is int for v in state.get(canonical(ins.reg_name(operand.mem.base)), UNKNOWN)) and
                    (None in addresses or addresses==TOP)):
                unresolved.append(dict(rva=hex(at), reason='indexed access through known address; index range unmodeled'))
        if ins.group(capstone.CS_GRP_CALL) or ins.mnemonic == 'jmp' and at in external_jumps:
            args = {reg: [hex(v) for v in sorted(x for x in state[reg] if type(x) is int)] for reg in ('rcx','rdx','r8','r9')}
            args = {reg: values for reg, values in args.items() if values}
            if args:
                escapes.append(dict(rva=hex(at), instruction=ins.mnemonic+' '+ins.op_str, register_addresses=args,
                    reason='callee effects, receiver identity and retained aliases unverified'))
            if root_slot is not None:
                registers = {reg: [hex(v) for v in root_offsets(state[reg])] for reg in ('rcx', 'rdx', 'r8', 'r9')}
                registers = {reg: values for reg, values in registers.items() if values}
                if registers:
                    target = ins.operands[0] if len(ins.operands) == 1 else None
                    root_escapes.append(dict(rva=hex(at), code_hex=ins.bytes.hex(), kind='argument',
                        target_rva=hex(target.imm) if target is not None and target.type == X86_OP_IMM else None,
                        register_offsets=registers,
                        ambiguous_registers=[reg for reg in registers if len(state[reg]) != 1]))
        if root_slot is not None and ins.group(capstone.CS_GRP_RET) and root_offsets(state['rax']):
            root_escapes.append(dict(rva=hex(at), code_hex=ins.bytes.hex(), kind='return',
                                     register_offsets={'rax': [hex(v) for v in root_offsets(state['rax'])]},
                                     ambiguous_registers=['rax'] if len(state['rax']) != 1 else []))
        if at in anchored_leaves:
            leaf,sites = anchored_leaves[at]
            found = []
            for site in sites:
                addresses = shift(state['rcx'],site['displacement'])
                width = site['operand_bytes']
                hits = sorted(v for v in addresses if type(v) is int and any(v<a+n and a<v+width for a,n in watches))
                if hits:
                    found.append(dict(site,address_rvas=[hex(v) for v in hits],ambiguous=len(addresses)!=1))
            leaf_calls.append(dict(call_rva=hex(at),entry_rva=hex(leaf['entry']),body_sha256=leaf['body_sha256'],
                receiver_candidates=[hex(v) for v in sorted(v for v in state['rcx'] if type(v) is int)],
                receiver_ambiguous=len(state['rcx'])!=1 or not any(type(v) is int for v in state['rcx']),effects=found))
        # A pointer spill/store can escape even when the destination is unknown.
        if ins.mnemonic == 'mov' and len(ins.operands)==2 and ins.operands[0].type==X86_OP_MEM and ins.operands[1].type==X86_OP_REG and ins.operands[1].size==8:
            values = state.get(canonical(ins.reg_name(ins.operands[1].reg)), UNKNOWN)
            known = sorted(v for v in values if type(v) is int)
            if known:
                escapes.append(dict(rva=hex(at), instruction=ins.mnemonic+' '+ins.op_str,
                    stored_address_rvas=[hex(v) for v in known], reason='stored alias; memory reloads/retention unmodeled'))
            if root_slot is not None and root_offsets(values):
                root_escapes.append(dict(rva=hex(at), code_hex=ins.bytes.hex(), kind='store',
                    stored_offsets=[hex(v) for v in root_offsets(values)], ambiguous=len(values) != 1))
        if any(values == TOP for values in state.values()):
            unresolved.append(dict(rva=hex(at), reason='address alternative/extent bound exceeded'))
    report = dict(format='fdkss.engine_address_aliases', version=1, function_rva=hex(start),
        body_sha256=walk['body_sha256'], receiver_hypothesis_rva=None if receiver_rva is None else hex(receiver_rva),
        watches=[dict(rva=hex(a), bytes=n) for a,n in watches], effects=effects, escapes=escapes,
        unresolved=unresolved, fixed_point_steps=steps, runtime_profile_accepted=False,
        lifetime_verified=False, complete_producer_coverage=False,
        limitations=['Receiver seed is a hypothesis requiring independent caller/receiver proof.',
            'Only register copies, RIP/base LEA, immediate add/sub and conditional register copies retain aliases.',
            'Stack/memory reloads, global pointer loads, index ranges, callee effects and exceptions are unmodeled.',
            'Windows x64 volatile registers are discarded after calls; predicates remain unsolved.',
            'Missing watched effects cannot establish absence of writers or same-address reuse.'])
    if scalar_indices:
        report['scalar_index_hypotheses'] = {reg:sorted(values) for reg,values in sorted(scalar_indices.items())}
        report['limitations'][2] = ('Indexed operands use only modeled scalar alternatives. Stack/memory reloads, '
                                    'global pointer loads, unknown indices, callee effects and exceptions remain unmodeled.')
    if leaf_calls:
        report['projected_leaf_calls'] = leaf_calls
        report['limitations'].append('Selected direct-call leaves describe simple RCX-relative memory effects conditional on the copied receiver hypotheses.')
    if root_slot is not None:
        report['root_pointee'] = dict(slot_rva=hex(root_slot), watches=[dict(offset=hex(a), bytes=n) for a, n in root_watches],
            loads=root_loads, effects=root_effects, escapes=root_escapes, unresolved=root_unresolved,
            scope='May-alias offsets from selected exact RIP-relative qword loads. Pointer values and generations are unknown.')
        report['limitations'][2] = ('Only the selected original root slot supplies symbolic qword loads. Stack/memory reloads, '
                                    'other pointer loads, unknown indices, callee effects and exceptions remain unmodeled.')
    return report


def main():
    import pefile
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executable', type=Path)
    entries = parser.add_mutually_exclusive_group(required=True)
    entries.add_argument('--entry', action='append', default=[], type=lambda s: int(s, 0))
    entries.add_argument('--discover-root-readers', action='store_true', help='Select complete decoded readers of --root-slot')
    parser.add_argument('--entry-range', help='START:END (exclusive) for original root reader discovery')
    parser.add_argument('--watch', action='append', default=[], help='RVA:BYTES for a mapped-image range')
    parser.add_argument('--root-slot', type=lambda s: int(s, 0), help='RVA of one original global qword load source')
    parser.add_argument('--root-watch', action='append', default=[], help='OFFSET:BYTES relative to the selected root pointee')
    parser.add_argument('--sha256', help='Expected executable SHA-256 (required with --root-slot)')
    parser.add_argument('--receiver', action='append', default=[], help='ENTRY:RVA; conditional receiver seed')
    parser.add_argument('--index', action='append', default=[], help='ENTRY:REGISTER:VALUES with edx, r8d or r9d and comma-separated integers')
    parser.add_argument('--leaf-call',action='append',default=[],help='CALL:ENTRY for an original straight-line RCX-relative leaf')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if len(args.entry) > 64 or len(set(args.entry)) != len(args.entry):
        parser.error('one to 64 unique entries required')
    try:
        watches = [tuple(int(v,0) for v in s.split(':')) for s in args.watch]
        root_watches = [tuple(int(v, 0) for v in s.split(':')) for s in args.root_watch]
        receivers = [tuple(int(v,0) for v in s.split(':')) for s in args.receiver]
        leaf_calls = [tuple(int(v,0) for v in s.split(':')) for s in args.leaf_call]
        if any(len(pair)!=2 for pair in watches+root_watches+receivers+leaf_calls) or len(dict(receivers))!=len(receivers) or any(entry not in args.entry for entry,_ in receivers):
            raise ValueError('invalid watch/receiver pairs')
        if not watches and not root_watches or bool(root_watches) != (args.root_slot is not None):
            raise ValueError('Use --watch or a --root-slot with one or more --root-watch ranges')
        if (args.sha256 is not None or args.root_slot is not None) and not re.fullmatch(r'[0-9a-fA-F]{64}', args.sha256 or ''):
            raise ValueError('Explicit 64-digit executable SHA-256 required')
        if args.discover_root_readers and not root_watches:
            raise ValueError('Root reader discovery requires --root-slot and --root-watch')
        entry_range = None
        if args.entry_range is not None:
            if not args.discover_root_readers:
                raise ValueError('--entry-range requires --discover-root-readers')
            entry_range = tuple(int(value, 0) for value in args.entry_range.split(':'))
            if len(entry_range) != 2:
                raise ValueError('Entry range requires START:END')
        index_hypotheses = {}
        for entry,register,values in (value.split(':') for value in args.index):
            at = int(entry,0)
            if at not in args.entry:
                raise ValueError('Scalar index requires a selected entry')
            bucket = index_hypotheses.setdefault(at,{})
            if register in bucket:
                raise ValueError('Duplicate scalar index register for entry')
            bucket[register] = [int(value,0) for value in values.split(',')]
        if args.output.resolve()==args.executable.resolve() or args.output.exists() and args.output.samefile(args.executable):
            raise ValueError('output must not overwrite executable')
        data = args.executable.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if args.sha256 is not None and digest != args.sha256.lower():
            raise ValueError('Executable SHA-256 mismatch')
        pe = pefile.PE(data=data)
        if (pe.FILE_HEADER.Machine,pe.OPTIONAL_HEADER.Magic)!=(0x8664,0x20b) or not 1 <= pe.OPTIONAL_HEADER.SizeOfImage <= 0x8000000:
            raise ValueError('bounded AMD64 PE32+ required')
        image=pe.get_memory_mapped_image()
        if any(not 0<=a<a+n<=len(image) for a,n in watches) or any(not 0<=rva<len(image) for _,rva in receivers):
            raise ValueError('watch/receiver leaves mapped image')
        slot = args.root_slot
        if slot is not None and (not 0 < slot <= len(image) - 8 or slot % 8 or
                not any(section.Characteristics & 0x60000000 == 0x40000000 and
                        section.VirtualAddress <= slot <= section.VirtualAddress + section.Misc_VirtualSize - 8
                        for section in pe.sections)):
            raise ValueError('Root slot must be an aligned qword in readable non-executable image data')
        sections=[(s.VirtualAddress,s.VirtualAddress+s.Misc_VirtualSize) for s in pe.sections if s.Characteristics&0x20000000]
        families=from_pe(pe); decode=capstone_decoder(image); seeds=dict(receivers)
        selection = None
        if args.discover_root_readers:
            functions, selection = discover_root_readers(image, sections, families, slot, decode, entry_range)
        else:
            functions = [inspect_function(image, sections, families, entry, decode) for entry in args.entry]
        leaves = freeze_leaf_sequences(image,sections,[(a,b) for a,b,_ in families.records],
            [dict(function=row) for row in functions],leaf_calls) if leaf_calls else []
        reports = []
        for row in functions:
            entry = int(row['walk']['function_rva'], 16)
            reports.append(analyze_aliases(row, watches, seeds.get(entry), scalar_indices=index_hypotheses.get(entry),
                                           leaves=leaves, root_slot=slot, root_watches=root_watches))
        result=dict(executable=str(args.executable.resolve()), executable_sha256=digest,
            functions=reports, runtime_profile_accepted=False)
        if selection is not None:
            result['root_discovery'] = selection
        args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    except (ValueError,OSError,pefile.PEFormatError) as error:
        parser.error(str(error))


if __name__=='__main__':
    main()
