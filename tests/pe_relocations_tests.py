from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))

from pe_relocations import relocated_pe64_image


def pe_image(entries, *, machine=0x8664, magic=0x20b, preferred=0x140000000):
    image = bytearray(range(48))
    struct.pack_into('<Q', image, 3, preferred + 0x100)
    struct.pack_into('<Q', image, 20, preferred + 0x200)
    return SimpleNamespace(
        FILE_HEADER=SimpleNamespace(Machine=machine),
        OPTIONAL_HEADER=SimpleNamespace(Magic=magic, ImageBase=preferred),
        DIRECTORY_ENTRY_BASERELOC=[SimpleNamespace(entries=[SimpleNamespace(type=kind, rva=rva)
                                                           for kind, rva in entries])],
        get_memory_mapped_image=lambda: bytes(image),
    )


class RelocatedPe64ImageTests(unittest.TestCase):
    def test_positive_and_negative_rebases_preserve_other_bytes(self):
        pe = pe_image([(10,20), (0,99), (10,3)])
        original = pe.get_memory_mapped_image()
        preferred = pe.OPTIONAL_HEADER.ImageBase
        self.assertEqual(relocated_pe64_image(pe, preferred), original)
        for delta in (-0x30000, 0x60000):
            expected = bytearray(original)
            struct.pack_into('<Q', expected, 3, preferred + 0x100 + delta)
            struct.pack_into('<Q', expected, 20, preferred + 0x200 + delta)
            self.assertEqual(relocated_pe64_image(pe, preferred + delta), bytes(expected))
        self.assertEqual(pe.get_memory_mapped_image(), original)

    def test_rejects_unsupported_or_inconsistent_relocation_tables(self):
        for entries, message in (([(3,3)], 'Unsupported'), ([(10,41)], 'out-of-bounds'),
                                 ([(10,3),(10,3)], 'Overlapping'), ([(10,3),(10,8)], 'Overlapping'),
                                 ([(0,0)], 'no DIR64')):
            with self.subTest(entries=entries), self.assertRaisesRegex(ValueError, message):
                relocated_pe64_image(pe_image(entries), 0x140100000)
        with self.assertRaisesRegex(ValueError, 'Only x64'):
            relocated_pe64_image(pe_image([(10,3)], machine=0x14c), 0x140100000)
        with self.assertRaisesRegex(ValueError, 'Only x64'):
            relocated_pe64_image(pe_image([(10,3)], magic=0x10b), 0x140100000)
        with self.assertRaisesRegex(ValueError, 'Image base'):
            relocated_pe64_image(pe_image([(10,3)]), 0)
        with self.assertRaisesRegex(ValueError, 'Rebased pointer'):
            relocated_pe64_image(pe_image([(10,3)]), (1 << 64) - 1)


if __name__ == '__main__':
    unittest.main()
