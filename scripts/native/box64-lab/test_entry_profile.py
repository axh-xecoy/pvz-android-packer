import csv
import struct
import unittest

import check_cluster
import check_guest
from profile_entry import FIELDS, read_records, split
from summarize_dispatch import ROOT, timings
from summarize_sparse import scans
from variants import MEM_BUILDS


class EntryTraceTests(unittest.TestCase):
    def test_monotonic_records(self):
        header = [2, 125, 10**9, 3037001, 2, 0, 0, 3]
        body = struct.pack('<6Q', 100, 30, 101, 30, 0, 0)
        self.assertEqual(read_records(struct.pack('<8Q', *header)+body)[1], [(100,30),(101,30)])
        for i, value in ((0,1),(2,1000),(4,3),(6,1)):
            changed = header.copy()
            changed[i] = value
            with self.assertRaises(ValueError):
                read_records(struct.pack('<8Q', *changed)+body)

    def test_half_open_samples(self):
        s = 10**9
        header = (2, 125, s, 3037001, 5, 0, 0, 10)
        records = [(n*s, n) for n in (1, 2, 5, 10, 12)]
        times = [s,2*s,5*s,*range(6*s,13*s,s)]
        edges = [(s, [0,0,0,*header[:4],1,0,0,10,0]),
                 (12*s, [s,0,0,*header[:4],5,0,0,10,0])]
        peak, tail = list(split(header, records, edges, times))
        self.assertEqual(peak[3], {2:1})
        self.assertEqual(tail[3], {10:1})
        edges[1][1][4] += 1
        with self.assertRaises(ValueError):
            list(split(header, records, edges, times))

    def test_cpu_report(self):
        with (ROOT/'any-an00-entry-cpu.csv').open(newline='', encoding='ascii') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([(r['trial'],r['window']) for r in rows],
                         [(a,b) for a in ('cold','warm') for b in ('peak','tail')])
        for row in rows:
            self.assertEqual(sum(int(row[k]) for k in FIELDS), int(row['samples']))
            self.assertGreater(int(row['duration_ns']), 0)

    def test_memory_queries(self):
        self.assertEqual(check_guest.generate(memory=True)[1], 584)
        self.assertEqual(check_cluster.generate(memory_chain=True)[1], 4691)
        self.assertEqual(len(dict(timings(ROOT/'any-an00-trace-query.csv', MEM_BUILDS))), 3)
        self.assertEqual(len(dict(scans(ROOT/'any-an00-trace-sparse.csv', MEM_BUILDS))), 3)
