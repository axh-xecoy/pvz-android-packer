import unittest

from summarize import DATA
from summarize_variants import load, string_times
from variants import LEAF_BUILDS, parse_strings


class HotspotTests(unittest.TestCase):
    def test_recorded_cycles(self):
        for device in ('any-an00', 'plc110'):
            cycles, _ = load(DATA / f'{device}-box64-leaf32.csv', LEAF_BUILDS)
            self.assertEqual(len(cycles), 6)
            cycles, _ = string_times(DATA / f'{device}-box64-pvzbytes.csv')
            self.assertEqual(len(cycles), 6)

    def test_string_checksums(self):
        rows = []
        for m, expected in enumerate([1, 8, 33, 128, 2, 2, 2, 2, 1, 1, 1, 1]):
            count = [131072, 32768, 65536][m // 4]
            for rep in range(6):
                rows.append(f'sample,{m},{rep},{count},{expected * count},111,222')
        self.assertEqual(len(parse_strings('\n'.join(rows))), 72)
        for bad in ('', rows[0], rows[-1].replace('65536,111', '65535,111'),
                    rows[-1].replace('111,222', '0,222')):
            with self.assertRaises(ValueError):
                parse_strings('\n'.join(rows[:-1] + [bad]))
