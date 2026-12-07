"""Rebase the already parsed, hash-verified x64 images used by Sky restoration."""
import struct


X64 = 0x8664
PE32_PLUS = 0x20b
ABSOLUTE = 0
DIR64 = 10
MAX_ADDRESS = (1 << 64) - 1
POINTER = struct.Struct('<Q')


def relocated_pe64_image(pe, loaded_base):
    if pe.FILE_HEADER.Machine != X64 or pe.OPTIONAL_HEADER.Magic != PE32_PLUS:
        raise ValueError('Only x64 PE32+ base relocations are supported')
    preferred = pe.OPTIONAL_HEADER.ImageBase
    if type(loaded_base) is not int or not 0 < loaded_base <= MAX_ADDRESS or not 0 < preferred <= MAX_ADDRESS:
        raise ValueError('Image base is outside the x64 address range')
    image = pe.get_memory_mapped_image()
    delta = loaded_base - preferred
    if not delta:
        return image

    rvas = []
    for block in getattr(pe, 'DIRECTORY_ENTRY_BASERELOC', ()):
        for entry in block.entries:
            if entry.type == ABSOLUTE:
                continue
            if entry.type != DIR64 or not 0 <= entry.rva <= len(image) - POINTER.size:
                raise ValueError('Unsupported or out-of-bounds x64 base relocation')
            rvas.append(entry.rva)
    if not rvas:
        raise ValueError('Rebased x64 image has no DIR64 relocations')

    mapped = bytearray(image)
    previous_end = 0
    for rva in sorted(rvas):
        if rva < previous_end:
            raise ValueError('Overlapping x64 base relocations')
        original, = POINTER.unpack_from(mapped, rva)
        relocated = original + delta
        if not 0 <= relocated <= MAX_ADDRESS:
            raise ValueError('Rebased pointer is outside the x64 address range')
        POINTER.pack_into(mapped, rva, relocated)
        previous_end = rva + POINTER.size
    return bytes(mapped)
