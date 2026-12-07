"""Inventory member effects in complete original AMD64 walks.

Whole-image discovery uses encoded positive disp32. Watches report operands
that overlap member byte ranges. Selected complete functions also support
decoded low/zero displacements.
Displacements identify instruction candidates, not receiver types or field
schemas. Atomic RMW, vector accesses and address-taking remain explicit.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from discover_actor_cleanup_callers import capstone_decoder
from pe_unwind import from_pe
from trace_engine_calls import inspect_function


MAX_DISCOVERY_OPERAND_BYTES = 64
MAX_DISCOVERY_DISPLACEMENTS = 256
DEFAULT_MEMBER_OFFSET = 0x100000
MAX_MEMBER_OFFSET = 0x1000000
VECTOR_COPY_MOVES = frozenset({
    'movapd', 'movaps', 'movupd', 'movups', 'movdqa', 'movdqu',
    'vmovapd', 'vmovaps', 'vmovupd', 'vmovups',
    'vmovdqa', 'vmovdqa32', 'vmovdqa64',
    'vmovdqu', 'vmovdqu8', 'vmovdqu16', 'vmovdqu32', 'vmovdqu64',
})


def effects(image,function,members,encoded_disp32,*,watches=(),max_member_offset=DEFAULT_MEMBER_OFFSET):
    from capstone import Cs,CS_ARCH_X86,CS_MODE_64,CS_AC_READ,CS_AC_WRITE
    from capstone.x86_const import X86_OP_MEM
    decoder=Cs(CS_ARCH_X86,CS_MODE_64);decoder.detail=True;sites=[]
    for instruction in function['instructions']:
        at=int(instruction['rva'],16)
        ins=next(decoder.disasm(image[at:at+instruction['size']],at,count=1))
        for operand_index,operand in enumerate(ins.operands):
            if operand.type!=X86_OP_MEM or not operand.mem.base or ins.reg_name(operand.mem.base)=='rip':continue
            displacement = operand.mem.disp
            address_taken = ins.mnemonic=='lea'
            width = 1 if address_taken else operand.size
            if encoded_disp32 and (not 128 <= displacement <= max_member_offset or width > MAX_DISCOVERY_OPERAND_BYTES):
                width = 0
            overlaps = [dict(member=hex(start),bytes=length) for start,length in watches
                        if width>0 and displacement<start+length and start<displacement+width]
            if displacement not in members and not overlaps:continue
            offset=ins.disp_offset
            # Preserve the original raw disp32 proof despite Capstone5's
            # disp_size=2 on some66-prefixed vector encodings.
            if encoded_disp32 and (not offset or offset+4>ins.size or image[at+offset:at+offset+4]!=struct.pack('<i',displacement)):continue
            access = operand.access
            # Capstone 5 reports some vector memory copy destinations as reads.
            if operand_index == 0 and ins.mnemonic in VECTOR_COPY_MOVES:
                access = CS_AC_WRITE
            site = dict(rva=hex(at),member=hex(displacement),instruction=ins.mnemonic+' '+ins.op_str,code_hex=ins.bytes.hex(),
                base_register=ins.reg_name(operand.mem.base),index_register=ins.reg_name(operand.mem.index),
                operand_bytes=operand.size,address_taken=address_taken,read=bool(access&CS_AC_READ),
                write=bool(access&CS_AC_WRITE),locked=0xf0 in ins.prefix,atomic_memory_exchange=ins.mnemonic=='xchg')
            if overlaps:site['overlapping_watches']=overlaps
            sites.append(site)
    return sites


def watch_ranges(watches, *, max_member_offset=DEFAULT_MEMBER_OFFSET):
    if type(max_member_offset) is not int or not DEFAULT_MEMBER_OFFSET <= max_member_offset <= MAX_MEMBER_OFFSET:
        raise ValueError('Member offset ceiling must be between 0x100000 and 0x1000000')
    if any(not isinstance(watch,(tuple,list)) or len(watch)!=2 or any(type(n) is not int for n in watch) or
           not 0<=watch[0]<watch[0]+watch[1]<=max_member_offset+1 for watch in watches):
        raise ValueError('Member watch requires a nonempty bounded range')
    if len({tuple(watch) for watch in watches})!=len(watches):
        raise ValueError('Duplicate member watch range')
    return [dict(member=hex(start),bytes=length) for start,length in watches]


def select_entries(families,entries=(),entry_range=None):
    if len(entries)>64 or len(set(entries))!=len(entries) or any(type(e) is not int or not 0<=e<=0xffffffff for e in entries):
        raise ValueError('At most64 unique explicit entry RVAs required')
    selected=set(entries)
    if entry_range is not None:
        if (len(entry_range)!=2 or any(type(e) is not int for e in entry_range) or
                not 0<=entry_range[0]<entry_range[1]<=0x100000000 or entry_range[1]-entry_range[0]>0x100000):
            raise ValueError('Entry range must be ascending and at most1MiB')
        low,high=entry_range
        selected.update(primary[0] for primary in families.families if low<=primary[0]<high)
    if not 1<=len(selected)<=64:raise ValueError('Selection requires1..64 unique entries; narrow the range')
    return sorted(selected)


def explicit_rtti_locator(image, image_base, table_rva, table, selected):
    locator = struct.unpack_from('<Q', image, table_rva - 8)[0] - image_base
    if not 0 < locator <= len(image) - 24 or locator % 4:
        raise ValueError('Selected vtable locator is outside the mapped image')
    code = image[locator:locator + 24]
    signature, offset, constructor, descriptor, hierarchy, self_rva = struct.unpack('<6I', code)
    if (signature != 1 or self_rva != locator or offset != table['subobject_offset'] or
            constructor != table['constructor_displacement'] or descriptor != int(selected['type_descriptor_rva'], 16)
            or not 0 < hierarchy <= len(image) - 16):
        raise ValueError('Selected vtable locator differs from the recovered RTTI class or offsets')
    name = selected['name'].encode('ascii') + b'\0'
    if not 0 < descriptor <= len(image) - 16 - len(name) or image[descriptor + 16:descriptor + 16 + len(name)] != name:
        raise ValueError('Selected vtable locator points to a different original class name')
    return dict(vtable_rva=hex(table_rva), locator_rva=hex(locator), locator_code_hex=code.hex(),
                subobject_offset=offset, constructor_displacement=constructor)


def select_rtti_slots(image, image_base, classes, class_name, slots=(), *, vtable_rva=None):
    if not isinstance(class_name, str) or not 1 <= len(class_name) <= 512:
        raise ValueError('A bounded exact decorated RTTI class name is required')
    if len(slots) > 64 or len(set(slots)) != len(slots) or any(type(slot) is not int or not 0 <= slot < 512 for slot in slots):
        raise ValueError('At most64 unique virtual slots in 0..511 required')
    matches = [row for row in classes if row['name'] == class_name]
    if len(matches) != 1:
        raise ValueError('Exact RTTI class is absent or ambiguous')
    selected = matches[0]
    if vtable_rva is None:
        tables = [row for row in selected['vtables'] if row['subobject_offset'] == row['constructor_displacement'] == 0]
        label = 'primary vtable'
    else:
        if type(vtable_rva) is not int or not 8 <= vtable_rva <= len(image) - 8 or vtable_rva % 8:
            raise ValueError('Bounded aligned vtable RVA required')
        tables = [row for row in selected['vtables'] if int(row['rva'], 16) == vtable_rva]
        label = 'selected vtable'
    if len(tables) != 1:
        raise ValueError(f'Recovered {label} is absent or ambiguous for the exact RTTI class')
    table = tables[0]
    table_rva = int(table['rva'], 16)
    methods = {row['slot']: int(row['rva'], 16) for row in table['methods']}
    if table_rva < 8 or table_rva % 8 or len(methods) != len(table['methods']):
        raise ValueError(f'Invalid {label} address or duplicate method slots')
    if any(type(slot) is not int or not 0 <= slot < 512 or not 0 < entry < len(image)
           for slot, entry in methods.items()):
        raise ValueError(f'Invalid {label} slot or entry RVA')
    requested = sorted(slots) if slots else sorted(methods)
    if not 1 <= len(requested) <= 64:
        raise ValueError('Select1..64 recovered virtual slots')
    if any(slot not in methods for slot in requested):
        raise ValueError(f'Requested slot was not recovered from the {label}')
    table_proof = (dict(primary_vtable_rva=hex(table_rva)) if vtable_rva is None else
                   explicit_rtti_locator(image, image_base, table_rva, table, selected))
    words = []
    for slot in requested:
        word_rva = table_rva + slot * 8
        entry = methods[slot]
        if word_rva + 8 > len(image) or struct.unpack_from('<Q', image, word_rva)[0] != image_base + entry:
            raise ValueError(f'Recovered {label} slot differs from the original pointer word')
        words.append(dict(slot=slot, word_rva=hex(word_rva), entry_rva=hex(entry)))
    entries = sorted({methods[slot] for slot in requested})
    return entries, dict(class_name=class_name, type_descriptor_rva=selected['type_descriptor_rva'],
                         **table_proof, slots=words)


def fixed_rtti_adjustors(image, sections, families, selection):
    from freeze_engine_evidence import fixed_rcx_tail_target

    offset = selection.get('subobject_offset')
    if ('vtable_rva' not in selection or type(offset) is not int or not 1 <= offset <= 127 or
            selection['constructor_displacement'] != 0):
        raise ValueError('Fixed adjustor following requires an explicit secondary table with a positive imm8 offset and zero constructor displacement')

    def registered(at):
        try:
            return families.contiguous(at)
        except ValueError:
            return None

    routes = []
    for entry in sorted({int(row['entry_rva'], 16) for row in selection['slots']}):
        code = image[entry:entry + 9]
        target = fixed_rcx_tail_target(code, entry, offset)
        if target is None or not any(lo <= entry < entry + 9 <= hi for lo, hi in sections):
            continue
        if any(registered(at) is not None for at in range(entry, entry + 9)):
            continue
        body = registered(target)
        if body is None or body[0] != target or not any(lo <= target < body[1] <= hi for lo, hi in sections):
            continue
        routes.append(dict(entry_rva=hex(entry), target_rva=hex(target), receiver_delta=-offset,
                           code_hex=code.hex(), body_sha256=hashlib.sha256(code).hexdigest()))
    return routes


def trace_selected_members(image,executable,families,members,entries,decode,*,watches=(),max_member_offset=DEFAULT_MEMBER_OFFSET):
    if not 1<=len(image)<=0x8000000 or not executable or any(not 0<=a<b<=len(image) for a,b in executable):
        raise ValueError('bounded mapped image/executable sections required')
    ranges = watch_ranges(watches, max_member_offset=max_member_offset)
    if (not 1<=len(members)+len(watches)<=64 or any(type(n) is not int or not 0<=n<=max_member_offset for n in members) or
            len(set(members))!=len(members)):
        raise ValueError(f'One to 64 selected members and ranges in 0..{max_member_offset:#x} required')
    entries=select_entries(families,entries);accepted=[];rejected=[];unmatched=[];total=0
    for entry in entries:
        try:
            a,b=families.contiguous(entry)
            if a!=entry or not 0<=a<b<=len(image) or b-a>0x100000 or not any(x<=a<b<=y for x,y in executable):
                raise ValueError('Exact primary body within executable bounds and at most1MiB required')
            total+=b-a
            if total>0x800000:raise ValueError('Selected bodies exceed8MiB total budget')
            function=inspect_function(image,executable,families,entry,decode)
        except ValueError as error:
            rejected.append(dict(entry_rva=hex(entry),reason=str(error)));continue
        if not function['walk']['complete_static_walk']:
            rejected.append(dict(function=function,reason='incomplete static walk'));continue
        sites=effects(image,function,members,False,watches=watches)
        if sites:accepted.append(dict(function=function,sites=sites))
        else:unmatched.append(dict(entry_rva=hex(entry),body_sha256=function['walk']['body_sha256']))
    result = dict(format='fdkss.engine_member_effects',version=1,members=[hex(n) for n in members],
        selection=dict(mode='primary_entries',requested_entries=[hex(e) for e in entries],body_bytes_considered=total),
        functions=accepted,rejected=rejected,unmatched_entries=unmatched,runtime_profile_accepted=False,receiver_verified=False,
        limitations=['Only selected complete primary-entry families; decoded nonnegative memory displacements, including disp8 and zero.',
            'Entry ranges select primary starts; complete family bodies are never truncated to range endpoints. Rejected/unmatched entries remain explicit.',
            'Calls assumed to return; exceptional paths, arithmetic/memory aliases and callees outside selected bodies remain unmodeled.',
            'Displacement matches, including stack/indexed accesses, do not identify receivers, field schemas, all writers, synchronization or lifetime.'])
    if watches:
        result['watches'] = ranges
        result['limitations'][0] = ('Only selected complete primary-entry families. Range matches use decoded operand widths '
                                    'and raw signed displacements. LEA matches its address only.')
    if max_member_offset != DEFAULT_MEMBER_OFFSET:
        result['max_member_offset'] = hex(max_member_offset)
    return result


def trace_members(image, executable, families, members, decode, *, watches=(), max_member_offset=DEFAULT_MEMBER_OFFSET):
    if not 1 <= len(image) <= 0x8000000 or not executable or any(not 0 <= a < b <= len(image) for a,b in executable):
        raise ValueError('bounded mapped image/executable sections required')
    ranges = watch_ranges(watches, max_member_offset=max_member_offset)
    if (not 1 <= len(members) + len(watches) <= 64 or len(set(members)) != len(members) or
            any(type(n) is not int or not 128 <= n <= max_member_offset for n in members)):
        raise ValueError(f'one to 64 unique disp32 members and watches in 128..{max_member_offset:#x} required')
    displacements = dict.fromkeys(members)
    for start,length in watches:
        if start < 128:
            raise ValueError('Whole-image watch requires a start at or above 128')
        earliest = max(128, start - MAX_DISCOVERY_OPERAND_BYTES + 1)
        stop = start + length
        if stop - earliest > MAX_DISCOVERY_DISPLACEMENTS:
            raise ValueError('Whole-image watches exceed the 256 encoded displacement budget')
        displacements.update(dict.fromkeys(range(earliest, stop)))
        if len(displacements) > MAX_DISCOVERY_DISPLACEMENTS:
            raise ValueError('Whole-image watches exceed the 256 encoded displacement budget')
    candidates, rejected = {}, []
    for member in displacements:
        pattern=struct.pack('<i',member)
        for a,b in executable:
            cursor=a
            while cursor+4 <= b:
                at=image.find(pattern,cursor,b)
                if at<0:
                    break
                cursor=at+1
                try:
                    start,end=families.contiguous(at)
                    if not 0 <= start <= at < at+4 <= end <= len(image) or not any(x <= start < end <= y for x,y in executable):
                        raise ValueError('candidate family leaves executable section')
                except ValueError as error:
                    rejected.append(dict(rva=hex(at),member=hex(member),reason=str(error)))
                    continue
                candidates.setdefault((start,end),[]).append(dict(rva=hex(at),member=hex(member)))
    accepted=[]
    for (a,b),raw in sorted(candidates.items()):
        function=inspect_function(image,executable,families,a,decode)
        if not function['walk']['complete_static_walk']:
            rejected.append(dict(function=function,raw_candidates=raw,reason='incomplete static walk'))
            continue
        sites=effects(image,function,members,True,watches=watches,max_member_offset=max_member_offset)
        if sites:
            accepted.append(dict(function=function,sites=sites,raw_candidates=raw))
        else:
            rejected.append(dict(function_rva=hex(a),raw_candidates=raw,reason='no entry-reachable matching disp32 operand'))
    result = dict(format='fdkss.engine_member_effects',version=1,members=[hex(n) for n in members],
        functions=accepted,rejected=rejected,runtime_profile_accepted=False,receiver_verified=False,
        limitations=['Encoded positive disp32 members only; indirect aliases/arithmetic offsets and disp8 forms are outside coverage.',
            'Complete entry-reachable unwind families only; calls assumed to return; exceptional edges unmodeled.',
            'Offsets and atomic instructions do not prove receiver identity, field type, producer coverage, synchronization or lifetime.'])
    if watches:
        result['watches'] = ranges
        result['watch_discovery'] = dict(encoded_displacements=len(displacements),
                                         max_decoded_operand_bytes=MAX_DISCOVERY_OPERAND_BYTES)
        result['limitations'].append(f'Watch discovery only covers encoded disp32 starts in 128..{max_member_offset:#x} and decoded operand widths up to 64 bytes. LEA matches its address only.')
    if max_member_offset != DEFAULT_MEMBER_OFFSET:
        result['max_member_offset'] = hex(max_member_offset)
    return result


def main():
    import pefile
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executable',type=Path)
    parser.add_argument('--member',action='append',default=[],type=lambda s:int(s,0))
    parser.add_argument('--watch',action='append',default=[],help='MEMBER:BYTES, overlap in selected entries or encoded disp32 discovery')
    parser.add_argument('--max-member-offset', type=lambda s: int(s, 0), default=DEFAULT_MEMBER_OFFSET,
                        help='member displacement ceiling, 0x100000..0x1000000')
    parser.add_argument('--entry',action='append',type=lambda s:int(s,0),default=[],help='Inspect selected exact primary entries; enables decoded low/zero displacements')
    parser.add_argument('--entry-range',help='Select registered primary starts in START:END (exclusive), at most1MiB/64 entries')
    parser.add_argument('--rtti-class',help='Select methods from one exact decorated class with one primary vtable')
    parser.add_argument('--vtable-slot',action='append',type=lambda s:int(s,0),default=[],help='With --rtti-class, inspect this recovered slot')
    parser.add_argument('--vtable-rva', type=lambda s: int(s, 0),
                        help='With --rtti-class, select this exact recovered table including secondary tables')
    parser.add_argument('--follow-fixed-adjustors', action='store_true',
                        help='With an explicit secondary table, add registered targets of supported fixed RCX adjustors')
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    try:
        explicit_entries = bool(args.entry) or args.entry_range is not None
        if args.rtti_class is not None and explicit_entries:
            raise ValueError('RTTI class selection supplies its own entries')
        if args.vtable_slot and args.rtti_class is None:
            raise ValueError('Virtual slot selection requires --rtti-class')
        if args.vtable_rva is not None and args.rtti_class is None:
            raise ValueError('Explicit vtable RVA requires --rtti-class')
        if args.follow_fixed_adjustors and args.vtable_rva is None:
            raise ValueError('Fixed adjustor following requires --vtable-rva')
        selected = explicit_entries or args.rtti_class is not None
        if not args.member and not args.watch:
            raise ValueError('At least one --member or --watch required')
        watches = [tuple(int(part,0) for part in value.split(':')) for value in args.watch]
        if args.output.resolve()==args.executable.resolve() or args.output.exists() and args.output.samefile(args.executable):
            raise ValueError('output must not overwrite executable')
        data=args.executable.read_bytes(); pe=pefile.PE(data=data)
        if (pe.FILE_HEADER.Machine,pe.OPTIONAL_HEADER.Magic)!=(0x8664,0x20b) or not 1 <= pe.OPTIONAL_HEADER.SizeOfImage <= 0x8000000:
            raise ValueError('bounded AMD64 PE32+ required')
        image=pe.get_memory_mapped_image()
        sections=[(s.VirtualAddress,s.VirtualAddress+s.Misc_VirtualSize) for s in pe.sections if s.Characteristics&0x20000000]
        families=from_pe(pe)
        if selected:
            span=None;rtti=None;adjustors=None
            if args.entry_range is not None:
                parts=args.entry_range.split(':')
                if len(parts)!=2:raise ValueError('START:END entry range required')
                span=tuple(int(p,0) for p in parts)
            if args.rtti_class is not None:
                from dump_sdk import recover
                entries, rtti = select_rtti_slots(image, pe.OPTIONAL_HEADER.ImageBase, recover(pe),
                                                 args.rtti_class, args.vtable_slot, vtable_rva=args.vtable_rva)
                if args.follow_fixed_adjustors:
                    adjustors = fixed_rtti_adjustors(image, sections, families, rtti)
                    entries = sorted(set(entries) | {int(row['target_rva'], 16) for row in adjustors})
            else:
                entries=select_entries(families,args.entry,span)
            result=trace_selected_members(image,sections,families,args.member,entries,capstone_decoder(image),
                                          watches=watches,max_member_offset=args.max_member_offset)
            if span is not None:result['selection']['entry_range']=[hex(e) for e in span]
            if rtti is not None:
                result['rtti_selection'] = rtti
                table_kind = 'primary vtable' if args.vtable_rva is None else 'selected vtable'
                result['limitations'].append(f'Original {table_kind} words select candidate code. Table boundaries, receiver data flow and callable behavior require separate evidence.')
            if adjustors is not None:
                result['rtti_adjustors'] = adjustors
                result['limitations'].append('Selected fixed RCX adjustors add registered body candidates and preserve the original slot entries. Receiver validity, dynamic offsets and callable ABI require separate evidence.')
        else:result=trace_members(image,sections,families,args.member,capstone_decoder(image),watches=watches,
                                  max_member_offset=args.max_member_offset)
        result.update(executable=str(args.executable.resolve()),executable_sha256=hashlib.sha256(data).hexdigest())
        args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    except (ValueError,OSError,pefile.PEFormatError) as error:
        parser.error(str(error))


if __name__=='__main__':
    main()
