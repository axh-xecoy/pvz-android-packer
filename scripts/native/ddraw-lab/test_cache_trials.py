import unittest

from cache_trials import intervals


class TestIntervals(unittest.TestCase):
    def interval(self, elapsed, frames, offered, hist):
        a = dict(t=2500, frames=7, offered=100)
        b = dict(t=2500+elapsed, frames=7+frames, offered=100+offered, hist=hist)
        return intervals(a, b)

    def test_two_stalls_are_aggregated(self):
        self.assertEqual(self.interval(1601, 4, 17, '2,14:1,16:1'), (2, 1571, False))

    def test_grid_and_threshold(self):
        for n in (1858, 1860):
            self.assertEqual(self.interval(319, 2, 2*n, '1,159:1'), (1, 160, True))
            self.assertEqual(self.interval(60, 3, 3*n, '0,20:3'), (0, 0, True))
        self.assertFalse(self.interval(40, 2, 3718, '0,20:2')[2])

    def test_missing_or_invalid_data(self):
        for elapsed, n, hist in [(500, 3, '0,20:2'), (500, 2, '0,20:2'),
                                 (159, 1, '1'), (160, 1, '0,160:1'), (0, 0, '0')]:
            with self.subTest(hist=hist), self.assertRaises(ValueError):
                self.interval(elapsed, n, 0, hist)


if __name__ == '__main__':
    unittest.main()
