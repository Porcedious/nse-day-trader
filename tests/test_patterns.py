"""tools/patterns.py (EXP-14) signal logic and evaluation (offline, synthetic prices)."""

import unittest

import helpers  # noqa: F401  (paths, offline)

import patterns as P


class Signals(unittest.TestCase):
    def test_rsi_bounds(self):
        up = [100 + k for k in range(30)]
        self.assertEqual(P.rsi(up)[-1], 100.0)
        down = [100 - k for k in range(30)]
        self.assertLess(P.rsi(down)[-1], 1.0)

    def test_basic_patterns(self):
        c = [100.0] * 260 + [97.0, 96.0, 95.0, 94.0]
        o = c[:]
        o[260] = 98.5                                   # gap down 1.5%
        sig = P.signals(o, c)
        self.assertIn(260, sig["big_down"])             # -3%
        self.assertIn(260, sig["gap_down"])
        self.assertIn(262, sig["streak3_down"])          # 97, 96, 95 below 100
        self.assertIn(263, sig["low_52w"])
        self.assertIn(260, sig["below_200"])

    def test_evaluate_no_overlap_and_labels(self):
        n = 600
        dates = ["2010-01-01"] * 300 + ["2020-01-01"] * 300
        c = [100.0 * (1.0005 ** k) for k in range(n)]
        o = c[:]
        sig = {"big_down": list(range(10, 290, 3)) + list(range(310, 590, 3))}
        for p in P.PATTERNS:
            sig.setdefault(p, [])
        res = P.evaluate(dates, o, c, sig, dev_end="2015-12-31")
        r5 = res["big_down"]["5"]
        self.assertLessEqual(r5["dev"]["events"], 280 // 5 + 1)    # events at least 5 sessions apart
        self.assertEqual(res["big_up"]["1"]["label"], "too few events")


if __name__ == "__main__":
    unittest.main()
