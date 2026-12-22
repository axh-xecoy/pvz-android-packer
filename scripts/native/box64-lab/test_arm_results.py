from pathlib import Path
from statistics import median
import tempfile
import unittest

from arm_results import DATA, TESTS, measure, parse, sequence


class ArmWineTests(unittest.TestCase):
    def test_handoff_rounds(self):
        records = measure(DATA / 'any-an00-armwine-handoff.csv', 'handoff')
        self.assertEqual(len(records), 12)
        self.assertTrue(all(len(v) == 6 for v in records.values()))
        text = 'private channel accepted\nstarting FEX\n' + ''.join(
            f'sync {m} 100 10000000\n' for _, m, _ in sequence('handoff'))
        rows = list(parse(text, 'handoff', 0, 'f'))
        self.assertEqual([row[4] for row in rows[:4]], [256, 262144, 128, 128])
        with self.assertRaises(ValueError):
            list(parse(text.replace('sync 3', 'sync 1'), 'handoff', 0, 'f'))

    def test_recorded_samples(self):
        for test, counts in TESTS.items():
            with self.subTest(test=test):
                data = measure(DATA / f'any-an00-armwine-{test}.csv', test)
                self.assertEqual(len(data), 3 * len(counts))
                self.assertTrue(all(len(v) == 6 for v in data.values()))

    def test_missing_rows_and_warmup(self):
        lines = (DATA / 'any-an00-armwine-wait.csv').read_text().splitlines()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'trial.csv'
            path.write_text('\n'.join(lines[:-1]))
            with self.assertRaises(ValueError):
                measure(path, 'wait')
            # Set process 0's mode 0 warmup to an outlier.
            lines[1] = '0,w,0,0,65536,999999999,10000000'
            path.write_text('\n'.join(lines))
            values = measure(path, 'wait')
            ticks = [int(lines[i].split(',')[5]) for i in range(4, 17, 3)]
            self.assertAlmostEqual(values['w', 0][0], median(ticks) * 100 / 65536)

    def test_backend_and_cpu_checks(self):
        text = 'private channel accepted\nstarting FEX\n' + ''.join(
            f'cpu {m} 20000 10000000\n' for _, m, _ in sequence('cpu'))
        self.assertEqual(len(list(parse(text, 'cpu', 0, 'f'))), 56)
        for bad in [text + 'WowBox64', text.replace('cpu 1', 'cpu 2'), text.rstrip()[:-10]]:
            with self.assertRaises(ValueError):
                list(parse(bad, 'cpu', 0, 'f'))

    def test_dd_requires_enumeration_and_release(self):
        pairs = [(i, 0) for i in range(8)] + [(8, 3), (9, 10000000)]
        pairs.extend((m, 250) for _, m, _ in sequence('dd'))
        text = 'private channel accepted\nWowBox64\n' + ''.join(
            f'probe {m} {v:08x}\n' for m, v in pairs)
        end = 'probe 2 00000000\n'
        self.assertEqual(len(list(parse(text + end, 'dd', 0, 'b'))), 14)
        for bad in [text, text.replace('probe 8 00000003', 'probe 8 00000000') + end]:
            with self.assertRaises(ValueError):
                list(parse(bad, 'dd', 0, 'b'))
