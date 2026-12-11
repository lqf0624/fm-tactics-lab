from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from find_activation_flag import find

SPIN = bytes.fromhex('48 8d a4 24 d8 ff ff ff 83 3d')


def synthetic_pe(spin_offsets, flag_rva=0x1800, flags=0xe0000020):
    """A minimal x64 PE with one 0x1000-byte section at RVA 0x1000 holding spin routines."""
    raw = bytearray(0x400 + 0x1000)
    raw[0:2] = b'MZ'
    struct.pack_into('<I', raw, 0x3c, 0x40)
    raw[0x40:0x44] = b'PE\0\0'
    struct.pack_into('<HH', raw, 0x44, 0x8664, 1)
    struct.pack_into('<H', raw, 0x54, 0xf0)
    opt = 0x58
    struct.pack_into('<H', raw, opt, 0x20b)
    struct.pack_into('<I', raw, opt + 16, 0x1000)
    struct.pack_into('<Q', raw, opt + 24, 0x180000000)
    struct.pack_into('<II', raw, opt + 56, 0x2000, 0x400)
    section = opt + 0xf0
    raw[section:section + 8] = b'.edata\0\0'
    struct.pack_into('<IIII', raw, section + 8, 0x1000, 0x1000, 0x1000, 0x400)
    struct.pack_into('<I', raw, section + 36, flags)
    for offset in spin_offsets:
        spin_rva = 0x1000 + offset
        displacement = flag_rva - (spin_rva + 8 + 7)
        raw[0x400 + offset:0x400 + offset + 18] = SPIN + struct.pack('<i', displacement) + bytes.fromhex('00 74 04 f3 90 eb f3')
    return bytes(raw)


class FindActivationFlagTests(unittest.TestCase):
    def test_finds_the_word_the_spin_routine_waits_on(self):
        hit = find(synthetic_pe([0x100]))
        self.assertEqual(hit['spin_rva'], 0x1100)
        self.assertEqual(hit['activation_flag_rva'], 0x1800)
        self.assertEqual(hit['flag_section_flags'], 0xe0000020)

    def test_rejects_zero_or_several_routines(self):
        with self.assertRaises(ValueError):
            find(synthetic_pe([]))
        with self.assertRaises(ValueError):
            find(synthetic_pe([0x100, 0x200]))

    def test_rejects_an_unaligned_word_or_a_section_that_is_not_protected(self):
        with self.assertRaises(ValueError):
            find(synthetic_pe([0x100], flag_rva=0x1802))
        with self.assertRaises(ValueError):
            find(synthetic_pe([0x100], flags=0x60000020))


if __name__ == '__main__':
    unittest.main()
