import struct
import unittest

import cpu_windows
import summarize_scene as summary


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.a = [1,2,3,1,111,19200000,3037001,0,0,0,4,700]
        self.b = self.a.copy()
        self.b[0],self.b[7] = 200,3
        self.data = struct.pack('<16Q',1,111,19200000,3037001,3,0,0,4,1,90,2,92,3,90,0,0)

    def test_pc_histogram(self):
        self.assertEqual(cpu_windows.read_samples(self.data,self.a,self.b,[10,11]),{90:2,92:1})

    def test_mixed_process_and_out_of_range_records(self):
        for i,n in ((4,112),(7,4),(11,0)):
            other = self.b.copy()
            other[i] = n
            with self.assertRaises(ValueError):
                cpu_windows.read_samples(self.data,self.a,other,[10,11])

    def test_repeated_presentation(self):
        with self.assertRaises(ValueError):
            cpu_windows.read_samples(self.data,self.a,self.b,[10,10])

    def test_benchmark_integrity(self):
        self.assertEqual(len(list(summary.scene(summary.ROOT/'any-an00-gles-cpu.csv'))),4)
        self.assertEqual(len(list(summary.timings(summary.ROOT/'any-an00-box64-range.csv'))),3)
