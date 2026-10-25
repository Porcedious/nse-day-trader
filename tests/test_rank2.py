"""ndt/rank2.py + tools/rank2.py (EXP-16) on a synthetic panel: buy cap respected, learners use buyable rows."""

import math
import random
import unittest

import helpers  # noqa: F401  (paths, offline)
from ndt import lab as L
from ndt import rank2 as R2

import rank2 as T
from test_lab import make_panel


class Pipeline(unittest.TestCase):
    def test_buy_cap_and_scores(self):
        rnd = random.Random(4)
        n = 1500
        prices = {}
        for j in range(30):
            p, xs = (25.0 + 2 * j), []
            for _ in range(n):
                p *= math.exp(rnd.gauss(0.0005, 0.02))
                xs.append(round(max(p, 21.0), 2))
            prices["S%02d" % j] = xs
        p, xs = 50.0, []
        for _ in range(n):
            p *= math.exp(rnd.gauss(0.0003, 0.01))
            xs.append(round(p, 2))
        prices["NIFTYBEES"] = xs
        panel = make_panel(prices, isin={"NIFTYBEES": "INF000"})
        mkt = L.Market(panel)
        months = R2.build_months(mkt, R2.universe_cheap, R2.PatternCache(panel), buy_cap=100.0)
        self.assertTrue(months)
        for m in months:
            for sym, b in zip(m["syms"], m["buy"]):
                s = panel.series[sym]
                self.assertEqual(b, s.raw[s.upto(m["i"])] <= 100.0)
        old = R2.R.BURN_IN_YEARS
        R2.R.BURN_IN_YEARS = 1
        try:
            sc, models = R2.scores(months)
        finally:
            R2.R.BURN_IN_YEARS = old
        self.assertTrue(sc["R1"] and sc["R2"])
        buyable = R2.buy_sets(months)
        st = T.Top(sc["R2"], "R2", buyable)
        sim = L.Sim(mkt, 25000.0)
        bought_above = []
        orig = sim._buy_rupees

        def spy(sym, rupees, i, s, k):
            if sym not in sim.units and s.raw[s.upto(i - 1) if i else k] > 100.0:
                bought_above.append(sym)
            return orig(sym, rupees, i, s, k)
        sim._buy_rupees = spy
        sim.run(st, st.start_index(mkt), len(mkt.dates) - 1)
        self.assertEqual(bought_above, [])


if __name__ == "__main__":
    unittest.main()
