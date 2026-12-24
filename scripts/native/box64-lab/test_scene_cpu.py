from pathlib import Path
import unittest

from scene_cpu import parse, summary


class SceneCpuTest(unittest.TestCase):
    def test_benchmark_data(self):
        folder = Path(__file__).resolve().parents[3]/'docs/benchmarks'
        for device in ('any-an00', 'plc110'):
            modes = list(summary(folder/f'{device}-scene-byte.csv'))
            self.assertEqual(len(modes), 5)
            for values in modes:
                self.assertEqual(set(values), {'native', 'scan', 'baseline', 'byte'})

    def test_bad_inputs(self):
        rows = [f'sample,{m},{r},{count},{check},800,900' for r in range(7)
                for m,(count, check) in enumerate(((32,4275990624), (2048,3667394560),
                                                  (128,16384), (128,16384), (128,16384)))]
        self.assertEqual(len(parse('\n'.join(rows))), 35)
        for last in ('', rows[0], rows[-1].replace('16384', '16385'),
                     rows[-1].replace('800', '0')):
            with self.assertRaises(ValueError):
                parse('\n'.join(rows[:-1]+[last]))
