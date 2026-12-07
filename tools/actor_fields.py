"""Independent copies of established Actor fields, optionally for a predicate.

Callers select an exact validated field profile before entering this helper.
Partial rows are internal predicate inputs, never owned-snapshot envelopes.
"""
import math
import struct


def stored_string(address,hashed,raw,require):
    source=raw(address,40 if hashed else 36)
    length=struct.unpack_from('<I',source,32)[0]
    require(length<=31 and source[length]==0 and b'\0' not in source[:length],
            'Inconsistent stored Actor string length/terminator')
    return dict(hex=source[:length].hex(),hash=struct.unpack_from('<I',source,36)[0] if hashed else None)


def copy_row(kind,own,actor,class_name,raw,require,*,where=None):
    """Copy all row fields, or only the declared predicate's fields.

    Unrequested slots/components are placeholders in a private partial row.
    Class filtering and selected-row bounds belong to the traversal caller.
    Every consumed source goes through the inventory's tracked raw reader.
    """
    row=dict(class_name=class_name)
    if kind=='spatial':
        for name,offset,count in [('translation',own['translation'],3),('rotation_xyzw',own['rotation'],4)]:
            if where is None:
                values=list(struct.unpack('<'+'f'*count,raw(actor+offset,count*4)))
                require(all(math.isfinite(v) for v in values),'Nonfinite stored spatial component')
                row[name]=values
            elif name in where:
                component=where[name]['component']-1
                value=struct.unpack('<f',raw(actor+offset+4*component,4))[0]
                require(math.isfinite(value),'Nonfinite stored spatial component')
                values=[None]*count;values[component]=value;row[name]=values
        return row
    if kind not in ('metadata','records'):raise ValueError('Unknown Actor field kind')
    if where is None or 'flags' in where:
        row['update_flags']=struct.unpack('<I',raw(actor+(own['flags'] if kind=='metadata' else 0x18c),4))[0]
    if where is None or 'stored_string' in where:
        slots=own['strings'] if kind=='metadata' else [dict(offset=0x10,has_hash=True)]
        strings=[None]*len(slots)
        indices=range(len(slots)) if where is None else [where['stored_string']['slot']-1]
        for index in indices:
            slot=slots[index];strings[index]=stored_string(actor+slot['offset'],slot['has_hash'],raw,require)
        if kind=='metadata':row['strings']=strings
        else:row.update(name_hex=strings[0]['hex'],name_hash=strings[0]['hash'])
    return row
