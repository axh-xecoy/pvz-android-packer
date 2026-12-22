"""Host-side regression checks for the optional AOT region experiment."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from aot_region import Scan, emit, recognize
from summarize_region import JIT, ROOT, timings


class RegionTest(unittest.TestCase):
    # Synthetic loop: skip index 2, stop at 7. The address of the loop is immaterial.
    data = bytes.fromhex('8d1429 837c901000 0f8407000000 83802401000001 83c101 '
                         '81f90200000074f5 81f9070000007ed8')

    def test_shape(self):
        shape = recognize(self.data)
        self.assertEqual(shape, Scan(16, 292, (2,), 7, 40))
        self.assertEqual(list(shape.spans()), [(0, 2), (3, 8)])
        for offset in (0, 8, 10, 20, 23, 31, 38, 39):
            broken = bytearray(self.data)
            broken[offset] ^= 1
            self.assertIsNone(recognize(broken))
        for end in range(len(self.data)):
            self.assertIsNone(recognize(self.data[:end]))

    def test_adjoining_exclusions_and_tail(self):
        shape = Scan(44, 7460, (265, 275, 294, 295), 562, 64)
        spans = list(shape.spans())
        self.assertEqual(spans, [(0, 265), (266, 275), (276, 294), (296, 563)])
        self.assertEqual(sum(end-start for start, end in spans), 559)
        # One 16-lane body per long span, plus each span's tail.
        sites = (16+9) + 9 + (16+2) + (16+11)
        self.assertEqual(emit(shape, True).count('cbnz w6'), sites)
        self.assertEqual(emit(shape, False).count('cbz w6'), sites)
        with self.assertRaises(ValueError):
            emit(shape, True, 0)

    def test_saved_runs(self):
        for device in ('any-an00', 'plc110'):
            for layout in ('region', 'rotate'):
                path = ROOT / f'{device}-aot-{layout}.csv'
                self.assertEqual(len(list(timings(path))), 7)
                jit = ROOT / f'{device}-jit-{layout}.csv'
                self.assertEqual(len(list(timings(jit, JIT))), 7)
                with self.assertRaises(ValueError):
                    list(timings(jit))
        with TemporaryDirectory() as folder:
            incomplete = Path(folder)/'incomplete.csv'
            incomplete.write_bytes(path.read_bytes().splitlines(keepends=True)[0])
            with self.assertRaises(ValueError):
                list(timings(incomplete))


if __name__ == '__main__':
    unittest.main()
