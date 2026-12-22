import csv
from pathlib import Path
import tempfile
import unittest

from summarize_wine import COUNTS, DATA, ORDERS, measure, rows


class WineTests(unittest.TestCase):
    def test_no_previous_process_or_warmup_in_medians(self):
        with tempfile.TemporaryDirectory() as temp:
            for kind, counts in COUNTS.items():
                path = Path(temp)/kind
                with path.open('w', newline='', encoding='ascii') as f:
                    writer = csv.writer(f)
                    writer.writerow('cycle config round mode count ticks frequency'.split())
                    for i, order in enumerate(ORDERS):
                        for config in order:
                            base = 100 * ord(config) + i
                            # Each hot sample differs, so an extra row shifts the median.
                            for r in range(6):
                                for mode, n in enumerate(counts):
                                    ticks = n * (100000 if r == 0 else base + r + mode)
                                    writer.writerow((i, config, r, mode, n, ticks, 10**9))
                values = measure(path, kind)
                for (config, mode), times in values.items():
                    self.assertEqual(times, [100 * ord(config) + i + 3 + mode for i in range(6)])
                with path.open('a', encoding='ascii') as f:
                    f.write('0,p,0,0,65536,1,1\n')
                with self.assertRaises(ValueError):
                    measure(path, kind)

    def test_output_shape(self):
        for kind, counts in COUNTS.items():
            output = ''.join(f'pe32 ticks=0000000001 freq=0010000000 mode={m}\r\n'
                             for _ in range(6) for m in range(len(counts)))
            self.assertEqual(len(list(rows(output, kind, 1, 'p'))), 6 * len(counts))
            for bad in (output + output, output[:-5], output.replace('mode=1', 'mode=0')):
                with self.assertRaises(ValueError):
                    list(rows(bad, kind, 1, 'p'))

    def test_recorded_data(self):
        for kind, counts in COUNTS.items():
            values = measure(DATA / f'any-an00-wine-{kind}.csv', kind)
            self.assertEqual(len(values), 3 * len(counts))
