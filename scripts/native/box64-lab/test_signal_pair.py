import csv
from pathlib import Path
import tempfile
import unittest

from summarize import expected_count, REPEATS
from summarize_variants import load
from variants import LOOP_BUILDS, SIGNAL_BUILDS, collect


class SignalPairTest(unittest.TestCase):
    @staticmethod
    def data(file, names):
        with file.open('w', newline='', encoding='ascii') as stream:
            rows = csv.writer(stream)
            rows.writerow('cycle layout build mode round repeats checksum cpu_ns wall_ns rss_kib'.split())
            for name in names:
                for layout in ('g16', 'g16384'):
                    for mode in range(8):
                        rounds = list(range(2, 8))
                        if mode == 5:
                            rounds.append(0)
                        if mode == 7:
                            rounds += [0, 1]
                        for r in rounds:
                            count = REPEATS[mode] if r >= 2 else (32 if mode == 5 else 1)
                            checksum = (expected_count() if mode < 5 else 128) * count
                            rows.writerow([0, layout, name, mode, r, count, checksum, count, count, 4096])

    def test_matching_pairs_are_distinct_from_layout_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/'pairs.csv'
            self.data(f, SIGNAL_BUILDS)
            cycles, results = load(f, SIGNAL_BUILDS)
            self.assertEqual(len(cycles), 1)
            self.assertEqual(len(results), 10)
            self.assertEqual(results[0, 'g16', 'off-base'], [1]*8 + [4])
            with self.assertRaises(ValueError):
                load(f)
            self.data(f, SIGNAL_BUILDS[:-1])
            with self.assertRaises(ValueError):
                load(f, SIGNAL_BUILDS)

    def test_loop_uses_matching_indexed_runs_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp)/'loops.csv'
            self.data(f, LOOP_BUILDS)
            cycles, results = load(f, LOOP_BUILDS)
            self.assertEqual(len(cycles), 1)
            self.assertEqual(results[0, 'g16384', 'small-loop'], [1]*8 + [4])
            with self.assertRaises(ValueError):
                load(f, SIGNAL_BUILDS)
            self.data(f, LOOP_BUILDS[:-1])
            with self.assertRaises(ValueError):
                load(f, LOOP_BUILDS)
            with self.assertRaisesRegex(ValueError, 'Select one experiment'):
                collect(None, None, None, None, 1, signal_pair=True, loop=True)
