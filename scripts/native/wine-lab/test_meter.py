import re
import unittest
from pathlib import Path

from meter import HEADER, OPS, ROW, SIZE, measure


def sample(procs, enabled=1, dropped=0):
    b = bytearray(SIZE)
    HEADER.pack_into(b, 0, enabled, 20_000_000, 100, len(OPS), dropped)
    for i, (tid, count) in enumerate(procs):
        ROW.pack_into(b, HEADER.size + i*ROW.size, tid, count, count*20, count//2,
                      *([0] * (3*len(OPS)-3)))
    return b


class TestMeter(unittest.TestCase):
    def test_layout(self):
        source = Path(__file__).with_name("io-meter.c").read_text(encoding="utf8")
        self.assertEqual(re.findall(r"^    X\((\w+),", source, re.M) + ["open", "openat"], OPS)

    def test_delta(self):
        before = sample([(100, 5), (101, 2)])
        after = sample([(100, 9), (101, 5), (102, 4)])
        results = [row for row in measure(after, 100, before) if row[2]]
        self.assertEqual(results, [("main", "stat", 4, 4000, 2), ("other", "stat", 7, 7000, 3)])

    def test_invalid(self):
        base = sample([(100, 7)])
        for b in (base[:-1], sample([(100, 8)], 0), sample([(100, 9)], dropped=1),
                  sample([(101, 8)]), sample([(100, 1)]), sample([(100, 8), (100, 9)])):
            with self.assertRaises(ValueError):
                list(measure(b, 100, base))
