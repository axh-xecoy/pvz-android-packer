from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_cluster import generate
from summarize_dispatch import ROOT, summary, timings, windows
from variants import CLUSTER_BUILDS, parse_queries


class DispatchTest(unittest.TestCase):
    def test_oracle(self):
        asm, count = generate()
        self.assertEqual(count, 4691)
        for token in ('jne near', 'jne short', 'cmp edx,', 'cmp dword [esi]', 'pushfd'):
            self.assertIn(token, asm)

    def test_reject_missing_duplicate_and_wrong_results(self):
        good = [f'sample,{m},{rep},80,22313360,700,900'
                for m in range(3) for rep in range(10)]
        self.assertEqual(len(parse_queries('\n'.join(good))), 30)
        for bad in [good[:-1], good+[good[0]], [good[0].replace('3360', '3361')]+good[1:]]:
            with self.assertRaises(ValueError):
                parse_queries('\n'.join(bad))

    def test_verified_capture(self):
        result = dict(timings(ROOT / 'any-an00-dispatch.csv'))
        self.assertEqual(set(result), set(CLUSTER_BUILDS))
        for build in ('loop', 'cluster'):
            data = dict(windows(ROOT / f'any-an00-{build}-cpu.csv'))
            self.assertEqual(len(data), 4)
            fog = summary([data['fogA'], data['fogB']])
            self.assertLessEqual(sum(fog[5:]), fog[4])
            self.assertLessEqual(fog[3]+fog[4], fog[1])

    def test_missing_build(self):
        rows = (ROOT / 'any-an00-dispatch.csv').read_text(encoding='ascii').splitlines()
        with TemporaryDirectory() as directory:
            p = Path(directory)/'incomplete.csv'
            p.write_text('\n'.join(r for r in rows if 'small-cluster' not in r), encoding='ascii')
            with self.assertRaises(ValueError):
                list(timings(p))
