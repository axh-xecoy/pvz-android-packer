import io
import unittest

from scene_sched import interval


def trace(last_cpu=500, size=-1):
    return io.StringIO('start_ns,end_ns,cpu_ns,queue_ns,slices,state,minflt,majflt,map_bytes\n'
                       f'100,102,30,8,1,S,1,0,{size}\n'
                       f'500,502,210,14,4,R,3,0,{size}\n'
                       f'900,902,{last_cpu},22,9,R,8,1,{size}\n')


class ScheduleTests(unittest.TestCase):
    def test_boundary_skew_and_missing_map(self):
        r = interval(trace(), 480, 901)
        self.assertEqual(r, dict(wall_ns=400, cpu_ns=290, queue_ns=8, slices=5,
                                 process_minflt=5, process_majflt=1, map_growth=None,
                                 start_skew_ns=21, end_skew_ns=0))
        self.assertEqual(interval(trace(size=64), 101, 501)['map_growth'], 0)

    def test_invalid_windows(self):
        for a, b in ((100, 700), (300, 902), (600, 620), (401, 401), (701, 301)):
            with self.assertRaises(ValueError):
                interval(trace(), a, b)

    def test_counter_reset(self):
        with self.assertRaises(ValueError):
            interval(trace(last_cpu=100), 101, 901)
