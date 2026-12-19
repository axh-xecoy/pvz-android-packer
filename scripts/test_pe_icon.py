from pathlib import Path
import struct
import tempfile
import unittest

import pe_icon


def icon_pe(png):
    pe = bytearray(1024 + len(png))
    rsrc = 512
    pe[:2] = b'MZ'
    struct.pack_into('<I', pe, 60, 64)
    struct.pack_into('<4sHHIIIHH', pe, 64, b'PE\0\0', 0x14c, 1, 0, 0, 0, 120, 2)
    optional = 88
    struct.pack_into('<H', pe, optional, 0x10b)
    struct.pack_into('<I', pe, optional + 92, 3)
    struct.pack_into('<II', pe, optional + 112, 4096, len(pe) - rsrc)
    struct.pack_into('<8sIIII', pe, optional + 120, b'.rsrc', len(pe)-rsrc, 4096, len(pe)-rsrc, rsrc)

    def index(off, entries):
        struct.pack_into('<H', pe, rsrc + off + 14, len(entries))
        for i, (name, data) in enumerate(entries):
            struct.pack_into('<II', pe, rsrc + off + 16 + 8*i, name, data)

    tree = 0x80000000
    index(0, [(3, tree | 32), (14, tree | 56)])
    index(32, [(8, tree | 80)])
    index(56, [(1, tree | 104)])
    index(80, [(1033, 128)])
    index(104, [(1033, 144)])
    struct.pack_into('<II', pe, rsrc + 128, 4096 + 192, len(png))
    struct.pack_into('<II', pe, rsrc + 144, 4096 + 160, 20)
    struct.pack_into('<HHHBBBBHHIH', pe, rsrc + 160, 0, 1, 1, 128, 128, 0, 0, 1, 32, len(png), 8)
    pe[rsrc+192:rsrc+192+len(png)] = png
    return pe


class PeIconTest(unittest.TestCase):
    def test_ico_uses_largest_frame_and_checks_bounds(self):
        large = pe_icon.default_icon()
        small = large[:16] + struct.pack(">II", 16, 16) + large[24:]
        def ico(offset):
            return (struct.pack("<HHH", 0, 1, 2)
                    + struct.pack("<BBBBHHII", 16, 16, 0, 0, 1, 32, len(small), 38)
                    + struct.pack("<BBBBHHII", 128, 128, 0, 0, 1, 32, len(large), offset)
                    + small + large)
        self.assertEqual(pe_icon.read_ico(ico(38 + len(small))), large)
        self.assertEqual(pe_icon.read_ico(ico(0xffffffff)), small)
        with self.assertRaisesRegex(ValueError, "ICO"):
            pe_icon.read_ico(ico(0)[:37])

    def test_extract_png_resource_without_running_exe(self):
        png = pe_icon.default_icon()
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / '游戏.exe'
            exe.write_bytes(icon_pe(png))
            self.assertEqual(pe_icon.extract_icon(exe), png)

    def test_bad_directory_fails_cleanly(self):
        data = icon_pe(pe_icon.default_icon())
        struct.pack_into('<I', data, 88 + 116, 2)
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'game.exe'
            exe.write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'out of bounds'):
                pe_icon.extract_icon(exe)


if __name__ == '__main__':
    unittest.main()
