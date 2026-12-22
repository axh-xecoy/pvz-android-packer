"""Small synthetic inputs for the Box64 profiler. No device or game needed."""
import unittest

from profile_box64 import classify, index_jit, main_samples, native_ranges


class ProfileTest(unittest.TestCase):
    def test_instruction_ranges_and_reuse(self):
        data = (b"0x100 2 ntdll.dll + 0x20:LOCK ADD Ed"
                b"0x108 1 a + 0x4:RET0x10c 1 b + 0x8:CALL Ed\n"
                b"0x110 1 c + 0x9:RET\n0x110 1 c + 0x9:ADD\n"
                b"0x114 1 d + 0x5:RET\n0x114 1 e + 0x5:RET\n")
        info = {}
        labels = index_jit(data, range(0x100, 0x11c, 4), info)
        self.assertEqual(info[0x104], (b'LOCK', 2, b'ADD ED'))
        self.assertEqual(info[0x108], (b'RET', 1, b''))
        self.assertEqual(info[0x10c], (b'CALL', 1, b'ED'))
        self.assertIsNone(info[0x110])
        self.assertIsNone(info[0x114])
        self.assertIsNone(labels[0x114])
        self.assertNotIn(0x118, info)

    def test_main_only(self):
        def sample(tid):
            return f"record sample: type 9\n  ip 0xa0\n  pid 10, tid {tid}\n"
        self.assertEqual(main_samples(sample(10) * 2 + sample(12), 10), {160: 2})
        with self.assertRaises(ValueError):
            main_samples(sample(10) + "record sample: broken", 10)

    def test_sizes_and_adjacent_headers(self):
        raw = (b"0x110 2 box64//tmp/test.exe + 0x4:MOV reg"
               b"0x118 1 box64//tmp/test.exe + 0x8:POP reg\n"
               b"0x11c 1 box64//wine/wined3d.dll + 0x4:RET\n")
        pcs = [0x110, 0x114, 0x118, 0x11c, 0x120]
        labels = index_jit(raw, reversed(pcs))
        result = [classify(pc, labels, ([], []), "test.exe", 4, 8) for pc in pcs]
        self.assertEqual(result, ["region", "region", "exe_other", "wined3d", "unresolved"])

    def test_ambiguous_pc_and_native_ranges(self):
        raw = b"0x100 1 a + 0x3:MOV\n0x100 1 b + 0x4:POP\n"
        maps = native_ranges("100-200 r-xp 0 fe:01 1 /bin/box64\n200-300 rw-p 0 fe:01 2 /tmp/libc.so\n")
        labels = index_jit(raw, [0x100])
        result = [classify(pc, labels, maps, "test.exe", 0, 20) for pc in (0x100, 0x104, 0x200)]
        self.assertEqual(result, ["unresolved", "box64", "unresolved"])


if __name__ == "__main__":
    unittest.main()
