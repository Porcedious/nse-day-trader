"""tools/stockpatterns.py (EXP-15) pipeline on a synthetic panel (offline)."""

import math
import random
import unittest

import helpers  # noqa: F401  (paths, offline)
from ndt import lab as L

import stockpatterns as SP
from test_lab import make_panel


class Pipeline(unittest.TestCase):
    def test_scan_evaluate_decide(self):
        rnd = random.Random(11)
        n = 900
        prices = {}
        for j in range(12):
            p, xs = (40.0 if j < 6 else 400.0), []
            for _ in range(n):
                p *= math.exp(rnd.gauss(0.0004, 0.025))
                xs.append(round(p, 2))
            prices["S%02d" % j] = xs
        panel = make_panel(prices)
        old = SP.FIRST
        SP.FIRST = panel.dates[300]
        try:
            mkt = L.Market(panel)
            mu = SP.month_universes(mkt)
            some = mu[sorted(mu)[-1]]
            self.assertTrue(some["cheap100"] <= some["all500"] | some["cheap100"])
            self.assertFalse(some["cheap100"] & some["costly100"])           # cheap and costly never overlap
            events = SP.scan(mkt, mu)
            self.assertTrue(events)
            res = SP.evaluate(events, SP.Bench(mkt, mu), panel.dates)
            dec = SP.decide(res)
            self.assertIn("A100", dec)
            self.assertIn("B", dec)
            for pat, sym, i, inside, f in events:
                self.assertTrue(set(inside) <= {"cheap100", "cheap150", "costly100", "costly150", "all500"})
        finally:
            SP.FIRST = old

    def test_stats_cluster_by_day(self):
        st = SP.stats([(1, 0.1), (1, 0.1), (2, -0.05), (3, 0.02)])
        self.assertEqual(st["days"], 3)
        self.assertEqual(st["events"], 4)


if __name__ == "__main__":
    unittest.main()
