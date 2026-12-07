"""Bounded original PE leaf-read dependencies; no runtime constancy/type proof."""
import hashlib

MAX_REFERENCES=64
MAX_IMAGE=128*1024*1024


def read_sites(leaves):
    from capstone import Cs,CS_ARCH_X86,CS_MODE_64
    from capstone.x86_const import X86_OP_MEM,X86_REG_RIP
    from freeze_engine_evidence import decode_leaf_sequence
    from trace_engine_references import reference
    if not isinstance(leaves,list) or not 1<=len(leaves)<=16:raise ValueError('Leaf data requires1..16 anchored sequences')
    decoder=Cs(CS_ARCH_X86,CS_MODE_64);decoder.detail=True
    result=[];seen=set()
    for leaf in leaves:
        at=leaf['entry'];code=bytes.fromhex(leaf['code_hex'])
        if (type(at) is not int or at in seen or type(leaf['end_rva']) is not int or
                leaf['end_rva']!=at+len(code) or hashlib.sha256(code).hexdigest()!=leaf['body_sha256']):
            raise ValueError('Leaf data source entry/size/hash differs')
        seen.add(at);decode_leaf_sequence(code,at)
        for ins in decoder.disasm(code,at):
            operands=[o for o in ins.operands if o.type==X86_OP_MEM and o.mem.base==X86_REG_RIP]
            if not operands or ins.mnemonic=='lea':continue
            effect=reference(bytes(ins.bytes),0,ins.size)
            if (len(operands)!=1 or effect is None or effect['size']!=ins.size or
                    effect['operation']!='read' or effect['operand_bytes']!=operands[0].size):
                raise ValueError('Unsupported leaf RIP read/write effect')
            result.append(dict(sequence_entry=at,instruction_rva=ins.address,instruction_hex=ins.bytes.hex(),
                               rva=ins.address+effect['target_rva'],bytes=effect['operand_bytes']))
            if len(result)>MAX_REFERENCES:raise ValueError('Leaf data exceeds64 read references')
    return result


def sections_checked(sections,image_bytes):
    if type(image_bytes) is not int or not 1<=image_bytes<=MAX_IMAGE:raise ValueError('Bounded leaf data image required')
    if not isinstance(sections,list) or not 1<=len(sections)<=64:raise ValueError('Bounded PE section descriptions required')
    for row in sections:
        if not isinstance(row,dict) or set(row)!={'rva','bytes','characteristics'}:raise ValueError('Invalid leaf data section')
        at,size,flags=(row[k] for k in ('rva','bytes','characteristics'))
        if (any(type(v) is not int for v in (at,size,flags)) or not 0<=at<at+size<=image_bytes or
                not 0<=flags<=0xffffffff):raise ValueError('Overlapping/out-of-image leaf data section')
    previous=0
    for row in sorted(sections,key=lambda s:s['rva']):
        at,size=row['rva'],row['bytes']
        if at<previous:raise ValueError('Overlapping/out-of-image leaf data section')
        previous=at+size


def data_section(sections,at,size):
    if type(at) is not int or type(size) is not int or size not in (1,2,4,8,16):raise ValueError('Invalid leaf data span')
    found=[s for s in sections if s['rva']<=at<at+size<=s['rva']+s['bytes']]
    if len(found)!=1 or not found[0]['characteristics']&0x40000000 or found[0]['characteristics']&0xa0000000:
        raise ValueError('Leaf dependency is not PE-declared read-only non-code data')


def capture(image,sections,leaves):
    sections_checked(sections,len(image));sites=read_sites(leaves);refs=[]
    code_sections(sections,leaves)
    for leaf in leaves:
        if image[leaf['entry']:leaf['end_rva']]!=bytes.fromhex(leaf['code_hex']):raise ValueError('Leaf bytes differ from pinned image')
    for site in sites:
        data_section(sections,site['rva'],site['bytes'])
        raw=bytes(image[site['rva']:site['rva']+site['bytes']])
        refs.append(dict(site,code_hex=raw.hex(),sha256=hashlib.sha256(raw).hexdigest()))
    return dict(version=1,image_bytes=len(image),sections=[dict(s) for s in sections],references=refs)


def code_sections(sections,leaves):
    for leaf in leaves:
        found=[s for s in sections if s['rva']<=leaf['entry']<leaf['end_rva']<=s['rva']+s['bytes']]
        if len(found)!=1 or not found[0]['characteristics']&0x20000000:raise ValueError('Leaf source is outside executable section')


def validate(value,leaves):
    if (not isinstance(value,dict) or set(value)!={'version','image_bytes','sections','references'} or
            type(value['version']) is not int or value['version']!=1):raise ValueError('Invalid leaf data format/version')
    sections_checked(value['sections'],value['image_bytes']);sites=read_sites(leaves);refs=value['references']
    code_sections(value['sections'],leaves)
    if not isinstance(refs,list) or len(refs)!=len(sites):raise ValueError('Leaf data read coverage differs')
    for site,ref in zip(sites,refs):
        if (not isinstance(ref,dict) or set(ref)!=set(site)|{'code_hex','sha256'} or
                any(type(ref[k]) is not int for k in ('sequence_entry','instruction_rva','rva','bytes')) or
                any(ref[k]!=v for k,v in site.items())):raise ValueError('Leaf dependency instruction/target differs')
        data_section(value['sections'],ref['rva'],ref['bytes']);raw=bytes.fromhex(ref['code_hex'])
        if len(raw)!=ref['bytes'] or ref['code_hex']!=raw.hex() or hashlib.sha256(raw).hexdigest()!=ref['sha256']:
            raise ValueError('Leaf dependency bytes/hash differ')
    return refs
