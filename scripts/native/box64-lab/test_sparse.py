from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_strip import generate, model
from summarize_sparse import scans, runs, ROOT, LANDING_BUILDS, SCALAR_TRIAL
from summarize_sparse import GROUP_TRIAL, DEVICE_TRIAL
from summarize_entry import report, memory
from variants import parse_calls, parse_sparse, CALL_BUILDS, NONZERO, PAIR_BUILDS, SPARSE_BUILDS


class ZeroRunTests(unittest.TestCase):
    def test_scan_groups_and_dual_device_runs(self):
        rows = dict(scans(ROOT/'any-an00-scan-groups.csv', GROUP_TRIAL))
        self.assertEqual(set(rows), set(GROUP_TRIAL))
        self.assertTrue(all(len(r) == len(NONZERO) for r in rows.values()))
        self.assertEqual(len(runs(ROOT/'dual-scan-scenes.csv', builds=DEVICE_TRIAL)), 16)

    def test_return_trials(self):
        self.assertEqual(len(runs(ROOT/'any-an00-landing-scenes.csv',
                                  builds=('handoff', 'landing', 'scalar'))), 12)
        for trial, builds in [('landing', LANDING_BUILDS), ('scalar-landing', SCALAR_TRIAL)]:
            results = dict(scans(ROOT/f'any-an00-{trial}.csv', builds, calls=True))
            self.assertEqual(set(results), set(builds))
            for costs in results.values():
                self.assertEqual(len(costs), 5)
                self.assertTrue(all(t > 0 for t in costs))

    def test_state_and_future_writes(self):
        self.assertEqual(model(0, 4, (1, 3), [1]*5, 9), (5, 13, (9*33+11)*33+13))
        self.assertEqual(model(0, 2, (), [1, 0, 0], 3, True), (3, 5, (3*33+4)*33+5))
        self.assertEqual(model(-1, 3, (2,3), [0, 0, 0, 1, 1], 0), (4, 1, 0))
        self.assertEqual(generate()[1], 616)

    def test_scans_validate_each_density(self):
        lines = [f'sample,0,{i*10+r},8192,{n*8192},100,110'
                 for i,n in enumerate(NONZERO) for r in range(8)]
        self.assertEqual(len(parse_sparse('\n'.join(lines))), 56)
        for bad in [lines[1:], lines+lines[1:2], [lines[0].replace('8192,0','8192,1')]+lines[1:]]:
            with self.assertRaises(ValueError):
                parse_sparse('\n'.join(bad))

    def test_verified_data(self):
        data = dict(scans(ROOT/'any-an00-sparse.csv'))
        self.assertEqual(set(data), set(SPARSE_BUILDS))
        for row in data.values():
            self.assertEqual(len(row), 7)
        self.assertEqual(len(runs(ROOT/'any-an00-sparse-scenes.csv')), 20)

    def test_call_checksums_and_coverage(self):
        rows = [f'sample,{mode},{r},16384,1048576,100,101'
                for mode in range(5) for r in range(10)]
        self.assertEqual(len(parse_calls('\n'.join(rows))), 50)
        for bad in [rows[1:], rows + rows[:1], [rows[0].replace('1048576','0')]+rows[1:],
                    [rows[0].replace('sample,0,','sample,5,')]+rows[1:]]:
            with self.assertRaises(ValueError):
                parse_calls('\n'.join(bad))

    def test_followup_data(self):
        for filename, builds, calls in [('pair', PAIR_BUILDS, False), ('early', CALL_BUILDS, True)]:
            path = ROOT/f'any-an00-{filename}.csv'
            rows = dict(scans(path, builds, calls))
            self.assertEqual(set(rows), set(builds))
            for row in rows.values():
                self.assertEqual(len(row), 5 if calls else 7)
            with self.assertRaises(ValueError):
                list(scans(path, builds, not calls))

    def test_incomplete_ordinary(self):
        with TemporaryDirectory() as directory:
            p = Path(directory)/'scenes.csv'
            p.write_text('build,scene,window,frames,present_ns,cpu_ns,queued_ns\n', encoding='ascii')
            with self.assertRaises(ValueError):
                runs(p)

    def test_entry_counters(self):
        trials = dict(report(ROOT/'any-an00-entry.csv'))
        self.assertEqual(len(trials), 5)
        for rows in trials.values():
            self.assertGreater(sum(r['frames'] for r in rows), 100)
        totals = memory(ROOT/'any-an00-entry-memory.csv')
        self.assertIn('low_anon_x_p', totals)
        self.assertIn('high_anon_x_p', totals)

    def test_entry_duplicate_and_missing_samples(self):
        lines = (ROOT/'any-an00-entry.csv').read_text(encoding='ascii').splitlines()
        with TemporaryDirectory() as directory:
            p = Path(directory)/'entry.csv'
            for broken in [lines[:2]+lines[1:], lines[:1]+lines[2:], lines[:-8]]:
                p.write_text('\n'.join(broken), encoding='ascii')
                with self.assertRaises(ValueError):
                    list(report(p))

    def test_impossible_frame_intervals(self):
        with TemporaryDirectory() as directory:
            p = Path(directory)/'scenes.csv'
            p.write_text('build,scene,window,frames,present_ns,cpu_ns,queued_ns,under_25ms,over_41ms,max_ns\n'
                         'scan,fog,0,2,50000000,24000000,0,1,1,30000000\n', encoding='ascii')
            with self.assertRaisesRegex(ValueError, 'frame intervals'):
                runs(p)
