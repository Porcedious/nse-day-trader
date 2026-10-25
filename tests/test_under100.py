"""tools/under100.py stop rule and tools/grade.py under100 horizons (offline)."""

import unittest

import helpers  # noqa: F401  (paths, offline)

import grade as G
import under100 as U


class S:
    def __init__(self, c, h, l):
        self.c, self.h, self.l = c, h, l
        self.raw = c

    def mult(self, k):
        return 1.0


class Stop(unittest.TestCase):
    def test_two_atr_capped_at_ten_percent(self):
        c = [50.0] * 30
        s = S(c, [51.0] * 30, [49.0] * 30)               # true range 2.0 -> stop 50 - 4 = 46 (8% under)
        self.assertAlmostEqual(U.stop_for(s, 29), 46.0)
        s2 = S(c, [55.0] * 30, [45.0] * 30)              # true range 10 -> 2 ATR = 20, capped at 10% -> 45
        self.assertAlmostEqual(U.stop_for(s2, 29), 45.0)

    def test_tick(self):
        c = [37.4] * 30
        s = S(c, [37.9] * 30, [36.9] * 30)
        st = U.stop_for(s, 29)
        self.assertAlmostEqual(round(st / 0.05) * 0.05, st)


class Grades(unittest.TestCase):
    def test_under100_horizons(self):
        self.assertEqual(G.horizons({"kind": "under100"}), ["5d", "20d"])
        self.assertEqual(G.horizons({"kind": "scan_daily"}), ["1d", "5d"])
        self.assertEqual(G.SESSIONS["20d"], 20)


if __name__ == "__main__":
    unittest.main()
