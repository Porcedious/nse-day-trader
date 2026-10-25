"""ndt/rank.py (EXP-13): ranks, models, evaluation statistics, and no look-ahead in features (offline)."""

import math
import random
import unittest

import helpers  # noqa: F401  (paths, offline)
from ndt import rank as R

from test_lab import make_panel


class Basics(unittest.TestCase):
    def test_ranks(self):
        self.assertEqual(R.ranks([3, 1, 2]), [0.5, -0.5, 0.0])
        self.assertEqual(R.ranks([1, 1, 2]), [-0.25, -0.25, 0.5])
        self.assertEqual(R.ranks([None, 5, 1]), [None, 0.5, -0.5])

    def test_spearman(self):
        self.assertAlmostEqual(R.spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(R.spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)

    def test_ridge_recovers_weights(self):
        rnd = random.Random(1)
        X = [[rnd.uniform(-0.5, 0.5) for _ in range(3)] for _ in range(2000)]
        y = [0.6 * a - 0.3 * b + rnd.gauss(0, 0.01) for a, b, _ in X]
        w = R.ridge_fit(X, y, lam=0.0)
        self.assertAlmostEqual(w[0], 0.6, places=2)
        self.assertAlmostEqual(w[1], -0.3, places=2)
        self.assertAlmostEqual(w[2], 0.0, places=2)

    def test_stumps_learn_a_step(self):
        X = [[x / 100.0 - 0.5, 0.0] for x in range(100)]
        y = [0.2 if row[0] > 0 else -0.2 for row in X]
        m = R.stumps_fit(X, y, rounds=40, lr=0.2)
        p = R.stumps_predict(m, X)
        self.assertGreater(p[90], 0.15)
        self.assertLess(p[10], -0.15)

    def test_composite_signs(self):
        row = [0.0] * len(R.FEATURES)
        row[R.FEATURES.index("mom12_1")] = 0.5
        row[R.FEATURES.index("vol60")] = 0.5           # high volatility counts against
        self.assertAlmostEqual(R.composite([row])[0], 0.0)

    def test_deflated_sharpe_and_pbo(self):
        self.assertGreater(R.deflated_sharpe(0.3, 120, [0.0, 0.05, 0.02, 0.01]), 0.95)
        self.assertLess(R.deflated_sharpe(0.05, 120, [0.0, 0.05, 0.02, 0.04]), 0.95)
        rnd = random.Random(3)
        noise = {k: [rnd.gauss(0, 0.05) for _ in range(160)] for k in "abcde"}
        self.assertGreater(R.pbo(noise), 0.2)          # pure noise: the in-sample winner often loses out of sample
        good = dict(noise)
        good["a"] = [x + 0.03 for x in noise["a"]]
        self.assertLess(R.pbo(good), 0.1)


class NoLookAhead(unittest.TestCase):
    def test_features_ignore_the_future(self):
        n = 300
        base = [100.0 * (1.001 ** k) for k in range(n)]
        future = base[:]
        for k in range(280, n):
            future[k] = future[k] * 1.3                # a +30% move after session 279 (no split inference)
        p1, p2 = make_panel({"AAA": base}), make_panel({"AAA": future})
        b1, b2 = R.Bench.__new__(R.Bench), R.Bench.__new__(R.Bench)
        b1.r = b2.r = {}
        f1 = R.features(p1.series["AAA"], 279, b1)
        f2 = R.features(p2.series["AAA"], 279, b2)
        self.assertEqual(f1, f2)


if __name__ == "__main__":
    unittest.main()


class EndToEnd(unittest.TestCase):
    def test_pipeline_on_synthetic_prices(self):
        """35 random-walk shares + NIFTYBEES over ~7 years: features, walk-forward scores (with a short burn-in)
        and the overlay portfolios all run, and learners only predict after their burn-in."""
        import rank as T
        from ndt import lab as L
        rnd = random.Random(5)
        n = 1800
        prices = {}
        for j in range(35):
            p, xs = 100.0, []
            for _ in range(n):
                p *= math.exp(rnd.gauss(0.0003, 0.02))
                xs.append(round(p, 2))
            prices["S%02d" % j] = xs
        p, xs = 50.0, []
        for _ in range(n):
            p *= math.exp(rnd.gauss(0.0003, 0.01))
            xs.append(round(p, 2))
        prices["NIFTYBEES"] = xs
        panel = make_panel(prices, isin={"NIFTYBEES": "INF000000000"})
        mkt = L.Market(panel)
        months = R.build_months(mkt)
        self.assertGreater(len(months), 40)
        old = R.BURN_IN_YEARS
        R.BURN_IN_YEARS = 2
        try:
            sc = R.scores(months)
        finally:
            R.BURN_IN_YEARS = old
        first_learn = min(sc["M3"])
        self.assertGreater(first_learn, min(sc["M1"]))
        self.assertEqual(set(sc["M3"]), set(sc["M5"]))
        for ov in (None, "vol", "trend", "panic"):
            st = T.Style(sc["M5"], "M5", ov, 0.15)
            sim = L.Sim(mkt, 200000.0)
            sim.run(st, st.start_index(mkt), len(mkt.dates) - 1)
            self.assertGreater(sim.curve[-1][1], 0)
        ic = R.monthly_ic(months, sc["M2"])
        self.assertTrue(all(-1 <= x <= 1 for _, x in ic))
