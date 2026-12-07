"""Freeze pinned AMD64 original function evidence; no runtime acceptance."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import tempfile

from discover_actor_cleanup_callers import capstone_decoder
from trace_engine_calls import inspect_function
from pe_unwind import from_pe


def freeze_functions(image, sections, families, entries):
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64
    if not 1 <= len(entries) <= 64 or len(set(entries)) != len(entries):
        raise ValueError('one to 64 unique primary entries required')
    decoder = Cs(CS_ARCH_X86, CS_MODE_64)
    rows = []
    for entry in entries:
        fn = inspect_function(image, sections, families, entry, capstone_decoder(image))
        if not fn['walk']['complete_static_walk']:
            raise ValueError(f'incomplete function walk: {entry:#x}')
        a, b = families.contiguous(entry)
        linear = {ins.address: (ins.size, ins.bytes.hex()) for ins in decoder.disasm(image[a:b], a)}
        if any(linear.get(int(row['rva'], 16)) != (row['size'], row['code_hex'])
               for row in fn['instructions']):
            raise ValueError(f'entry walk disagrees with independent linear decoding: {entry:#x}')
        rows.append(dict(entry=entry, function=fn))
    return rows


def freeze_tail_thunks(image, sections, entries):
    """Preserve short entry-anchored forwarding sequences without unwind records.

    Entries must come from separately preserved pointer/capture evidence. This
    does not recover function boundaries or approve a receiver/calling convention.
    """
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64, CS_GRP_CALL, CS_GRP_JUMP, CS_GRP_RET, CS_GRP_INT, CS_GRP_IRET
    from capstone.x86_const import X86_OP_IMM
    if len(entries) > 16 or len(set(entries)) != len(entries):
        raise ValueError('at most 16 unique tail-thunk entries required')
    decoder = Cs(CS_ARCH_X86, CS_MODE_64)
    decoder.detail = True
    def executable(at, size):
        return type(at) is int and 0 <= at < at + size <= len(image) and any(a <= at < at+size <= b for a,b in sections)
    rows = []
    for entry in entries:
        if not executable(entry, 1):
            raise ValueError('tail-thunk entry outside executable image')
        limit = min(entry+32, len(image), next(b for a,b in sections if a <= entry < b))
        instructions, cursor, target = [], entry, None
        for ins in decoder.disasm(image[entry:limit], entry):
            if ins.address != cursor or ins.mnemonic in ('ud2', 'hlt'):
                raise ValueError('unsupported tail-thunk instruction')
            cursor += ins.size
            if ins.group(CS_GRP_JUMP):
                if ins.mnemonic != 'jmp' or len(ins.operands) != 1 or ins.operands[0].type != X86_OP_IMM:
                    raise ValueError('tail thunk must end with a direct unconditional jump')
                target = ins.operands[0].imm
                if not executable(target, 1) or entry <= target < cursor:
                    raise ValueError('tail-thunk target must leave the sequence into executable image')
            elif any(ins.group(group) for group in (CS_GRP_CALL, CS_GRP_RET, CS_GRP_INT, CS_GRP_IRET)):
                raise ValueError('calls, returns and interrupts are not forwarding tail thunks')
            elif ins.mnemonic not in ('mov', 'lea', 'add', 'sub', 'xor', 'and', 'or', 'nop'):
                raise ValueError('unsupported forwarding tail-thunk prefix')
            instructions.append(dict(rva=hex(ins.address), size=ins.size, code_hex=ins.bytes.hex()))
            if target is not None:
                break
        if target is None:
            raise ValueError('no direct tail jump within 32-byte executable bound')
        code = image[entry:cursor]
        rows.append(dict(entry=entry, code_hex=code.hex(), body_sha256=hashlib.sha256(code).hexdigest(),
                         instructions=instructions, tail_target_rva=target,
                         boundary='Explicit entry through first direct tail jump; not an unwind function family',
                         receiver_verified=False, runtime_profile_accepted=False))
    return rows


def fixed_rcx_tail_target(code, entry, offset):
    """Decode the selected SUB RCX, imm8 and JMP rel32 sequence."""
    if (type(entry) is not int or not 0 <= entry <= 0xffffffff - 9 or
            type(offset) is not int or not 1 <= offset <= 127 or len(code) != 9 or
            code[:3] != b'\x48\x83\xe9' or code[3] != offset or code[4] != 0xe9):
        return None
    end = entry + len(code)
    target = end + struct.unpack_from('<i', code, 5)[0]
    return target if 0 <= target <= 0xffffffff and not entry <= target < end else None


def decode_leaf_sequence(code, entry, *, allow_trailing=False):
    """Decode bounded straight-line data instructions through a plain RET."""
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64
    from capstone.x86_const import X86_OP_IMM, X86_OP_REG, X86_REG_RSP, X86_REG_ESP, X86_REG_SP
    if not 1 <= len(code) <= 512 or type(entry) is not int or not 0 <= entry <= 0xffffffff-len(code):
        raise ValueError('bounded leaf bytes/entry required')
    decoder=Cs(CS_ARCH_X86,CS_MODE_64);decoder.detail=True
    allowed={'mov','movaps','movups','movdqa','movdqu','movss','movsd',
             'lea','xor','xorps','xorpd','pxor','nop'}
    instructions=[];cursor=entry
    for ins in decoder.disasm(code,entry):
        if len(instructions)>=64 or ins.address!=cursor:
            raise ValueError('leaf sequence exceeds instruction bound or has a decode gap')
        cursor+=ins.size
        returned=ins.mnemonic=='ret' and bytes(ins.bytes)==b'\xc3'
        register_add = (ins.mnemonic == 'add' and len(ins.operands) == 2 and
                        ins.operands[0].type == X86_OP_REG and ins.operands[0].size in (4, 8) and
                        ins.operands[1].type == X86_OP_IMM)
        if not returned and (not (ins.mnemonic in allowed or register_add) or
                             set(ins.regs_access()[1]) & {X86_REG_RSP,X86_REG_ESP,X86_REG_SP}):
            raise ValueError('unsupported control/data instruction in leaf sequence')
        instructions.append(dict(rva=hex(ins.address),size=ins.size,code_hex=ins.bytes.hex(),
                                 kind='return' if returned else 'ordinary'))
        if returned:
            if not allow_trailing and cursor!=entry+len(code):
                raise ValueError('supplied leaf bytes continue after first plain RET')
            return instructions
    raise ValueError('no plain RET within bounded straight-line leaf sequence')


def freeze_leaf_sequences(image, sections, registered, functions, calls=(), words=(), *, preferred_base=0):
    """Anchor a small straight-line sequence through its first plain RET.

    A selected reachable direct CALL or exact original pointer word establishes
    the entry. This is not an unwind family, receiver/ABI proof or execution.
    Registered code, branches, calls and stack-pointer changes remain refused.
    """
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64, CS_GRP_CALL
    from capstone.x86_const import X86_OP_IMM
    requests = [('direct-call', a, b) for a, b in calls] + [('pointer-word', a, b) for a, b in words]
    if len(requests) > 16 or len(set(requests)) != len(requests):
        raise ValueError('at most 16 unique leaf anchors required')
    if any(type(at) is not int or not 0 <= at <= 0xffffffff for _, a, b in requests for at in (a, b)):
        raise ValueError('bounded leaf anchor/entry RVAs required')
    if type(preferred_base) is not int or not 0 <= preferred_base <= 0xffffffffffffffff-0xffffffff:
        raise ValueError('bounded preferred image base required')
    if not 1 <= len(image) <= 128*1024*1024 or not sections or any(not 0 <= a < b <= len(image) for a, b in sections):
        raise ValueError('bounded image/executable sections required')
    decoder = Cs(CS_ARCH_X86, CS_MODE_64); decoder.detail = True
    if any(f['function']['walk'].get('complete_static_walk') is not True for f in functions):
        raise ValueError('leaf call anchors require complete selected function walks')
    reachable = {int(i['rva'], 16) for f in functions for i in f['function']['instructions']}
    def executable(at, size):
        return any(a <= at < at+size <= b for a, b in sections)
    anchored = {}
    for kind, origin, entry in requests:
        if not executable(entry, 1):
            raise ValueError('leaf entry outside executable image')
        if kind == 'direct-call':
            if origin not in reachable:
                raise ValueError('leaf call anchor is not selected entry-reachable code')
            decoded = list(decoder.disasm(image[origin:origin+15], origin, count=1))
            if (not decoded or not decoded[0].group(CS_GRP_CALL) or len(decoded[0].operands) != 1 or
                    decoded[0].operands[0].type != X86_OP_IMM or decoded[0].operands[0].imm != entry):
                raise ValueError('leaf direct-call target differs from anchor')
            raw = bytes(decoded[0].bytes)
        else:
            if origin > len(image)-8:
                raise ValueError('leaf pointer word outside image')
            raw = image[origin:origin+8]
            if int.from_bytes(raw, 'little') != preferred_base+entry:
                raise ValueError('leaf pointer word differs from exact preferred-VA target')
        anchored.setdefault(entry, []).append(dict(kind=kind, rva=hex(origin), code_hex=raw.hex()))
    rows = []
    for entry, anchors in sorted(anchored.items()):
        limit = min(entry+512, next(b for a, b in sections if a <= entry < b))
        instructions=decode_leaf_sequence(image[entry:limit],entry,allow_trailing=True)
        cursor=int(instructions[-1]['rva'],16)+instructions[-1]['size']
        if any(a < cursor and entry < b for a,b in registered):
            raise ValueError('leaf sequence intersects registered runtime-function code')
        code = image[entry:cursor]
        rows.append(dict(entry=entry, end_rva=cursor, code_hex=code.hex(), body_sha256=hashlib.sha256(code).hexdigest(),
                         instructions=instructions, anchors=anchors,
                         boundary='Anchored entry through first plain RET; not a registered function family',
                         receiver_verified=False, runtime_profile_accepted=False))
    return rows


def freeze_pe(path, expected_sha256, entries, words=(), thunks=(), leaf_calls=(), leaf_words=(), *, leaf_data=False):
    import pefile
    if not re.fullmatch(r'[0-9a-fA-F]{64}', expected_sha256):
        raise ValueError('explicit 64-digit executable SHA-256 required')
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_sha256.lower():
        raise ValueError('executable SHA-256 mismatch')
    try:
        pe = pefile.PE(data=data)
    except pefile.PEFormatError as error:
        raise ValueError(f'invalid PE: {error}') from error
    if (pe.FILE_HEADER.Machine, pe.OPTIONAL_HEADER.Magic) != (0x8664, 0x20b) or not 1 <= pe.OPTIONAL_HEADER.SizeOfImage <= 0x8000000:
        raise ValueError('bounded AMD64 PE32+ required')
    image = pe.get_memory_mapped_image()
    sections = [(s.VirtualAddress, s.VirtualAddress + s.Misc_VirtualSize)
                for s in pe.sections if s.Characteristics & 0x20000000]
    if len(words) > 64 or len(set(words)) != len(words) or any(type(at) is not int or not 0 <= at <= len(image)-8 for at in words):
        raise ValueError('at most 64 unique bounded pointer-word RVAs required')
    base = pe.OPTIONAL_HEADER.ImageBase
    families = from_pe(pe)
    functions = freeze_functions(image, sections, families, entries)
    leaves = freeze_leaf_sequences(image, sections, [(a,b) for a,b,_ in families.records],
                                  functions, leaf_calls, leaf_words, preferred_base=base)
    result = dict(format='fdkss.frozen_engine_evidence', version=1,
        executable=str(path.resolve()), executable_sha256=digest,
        preferred_image_base=base, fixtures=functions, leaf_sequences=leaves,
        tail_thunks=freeze_tail_thunks(image, sections, thunks),
        pointer_words=[dict(rva=at, code_hex=image[at:at+8].hex()) for at in words],
        imports={hex(imp.address-base): imp.name.decode('ascii')
                 for descriptor in getattr(pe, 'DIRECTORY_ENTRY_IMPORT', [])
                 for imp in descriptor.imports if imp.name},
        runtime_profile_accepted=False, receiver_verified=False,
        provenance='Pinned PE; complete primary-entry walks cross-checked against independent linear Capstone decoding. Both decodings use Capstone; this is not an independent decoder implementation.',
        limitations=['Selected functions and original words only; no complete producer coverage.',
                     'Calls assumed to return; exceptional paths and indirect effects unmodeled.',
                     'Original bytes do not establish type, ABI, lifetime or synchronization.'])
    if leaf_data:
        from engine_leaf_data import capture
        data_sections=[dict(rva=s.VirtualAddress,bytes=s.Misc_VirtualSize,characteristics=s.Characteristics)
                       for s in pe.sections if s.Misc_VirtualSize]
        result['leaf_data']=capture(image,data_sections,leaves)
        result['limitations'].append('Leaf data describes original PE-declared read-only spans, not runtime protection, constancy or field semantics.')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executable', type=Path)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--entry', action='append', required=True, type=lambda s: int(s, 0))
    parser.add_argument('--word', action='append', default=[], type=lambda s: int(s, 0))
    parser.add_argument('--thunk', action='append', default=[], type=lambda s: int(s, 0),
                        help='explicit pointer/capture-anchored short direct forwarding thunk; not a recovered function boundary')
    def anchor(text):
        parts = text.split(':')
        if len(parts) != 2:
            raise argparse.ArgumentTypeError('Expected anchor-RVA:entry-RVA')
        try:return tuple(int(part,0) for part in parts)
        except ValueError as error:raise argparse.ArgumentTypeError('Expected numeric anchor and entry RVAs') from error
    parser.add_argument('--leaf-call', action='append', default=[], type=anchor,
                        help='selected reachable direct CALL RVA:leaf entry; straight-line data through first RET only')
    parser.add_argument('--leaf-word', action='append', default=[], type=anchor,
                        help='exact preferred-VA pointer word RVA:leaf entry; no RTTI or receiver inference')
    parser.add_argument('--leaf-data', action='store_true',
                        help='capture bounded RIP move-read dependencies of selected anchored leaves from read-only non-code PE sections')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--replace', action='store_true', help='replace an existing backed-up fixture')
    args = parser.parse_args()
    temporary = None
    try:
        if args.output.resolve() == args.executable.resolve() or args.output.exists() and args.output.samefile(args.executable):
            raise ValueError('output must not overwrite executable')
        if args.output.exists() and not args.replace:
            raise ValueError('output exists; back it up before using --replace')
        result = freeze_pe(args.executable, args.sha256, args.entry, args.word, args.thunk, args.leaf_call, args.leaf_word,leaf_data=args.leaf_data)
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=args.output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(result, indent=2)+'\n')
        os.replace(temporary, args.output)
        temporary = None
    except (ValueError, OSError) as error:
        parser.error(str(error))
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


if __name__ == '__main__':
    main()
