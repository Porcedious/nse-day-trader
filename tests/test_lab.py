"""ndt/history.py panel adjustments, ndt/lab.py simulator, ndt/costs.py delivery charges (offline, synthetic data)."""

import datetime
import math
import unittest

import helpers  # noqa: F401  (paths, offline)
from ndt import costs as C
from ndt import history as H
from ndt import lab as L

import lab as LT


def weekdays(n, start=datetime.date(2020, 1, 1)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += datetime.timedelta(days=1)
    return out


def make_panel(prices, actions=None, isin=None, series=None, ohl=None):
    """prices: {symbol: [close per day or None]} -> Panel. Open = high = low = close unless ohl gives
    {symbol: {day: (o, h, l)}}."""
    n = max(len(v) for v in prices.values())
    days = weekdays(n)
    docs = {}
    for k, d in enumerate(days):
        rows = {}
        for sym, cl in prices.items():
            c = cl[k] if k < len(cl) else None
            if c is None:
                continue
            o, h, l = (ohl or {}).get(sym, {}).get(k, (c, c * 1.01, c * 0.99))
            rows[sym] = [o, h, l, c, cl[k - 1] if k else c, 1000, 5e7, (series or {}).get(sym, "EQ")]
        docs[d] = {"rows": rows, "isin": isin or {}}
    return H.panel(days=days, loader=lambda d: docs[d], actions=actions or {}, renames=[])


class Delivery(unittest.TestCase):
    def test_upstox_round_trips(self):
        rt = lambda v, kind="stock": C.delivery_order(v, "buy", kind) + C.delivery_order(v, "sell", kind)
        self.assertAlmostEqual(rt(25000), 126.42, places=1)          # 0.51%
        self.assertAlmostEqual(rt(100000), 293.28, places=1)
        self.assertAlmostEqual(rt(25000, "equity_etf"), 76.67, places=1)
        self.assertLess(rt(25000, "other_etf"), rt(25000, "equity_etf"))

    def test_dp_once_per_scrip_day(self):
        a = C.delivery_order(10000, "sell")
        b = C.delivery_order(10000, "sell", dp=False)
        self.assertAlmostEqual(a - b, 23.6, places=2)                # Rs 20 + 18% GST


class Adjustments(unittest.TestCase):
    def test_bonus_confirmed_and_continuous(self):
        cl = [100.0] * 10 + [50.5] * 10                              # 1:1 bonus on day 10
        ex = weekdays(20)[10]
        p = make_panel({"AAA": cl}, actions={"AAA": {ex: [("bonus", 0.5)]}})
        s = p.series["AAA"]
        self.assertEqual(p.notes["splits_used"], 1)
        self.assertAlmostEqual(s.c[9], 50.0)                          # history halved
        self.assertAlmostEqual(s.raw[9], 100.0)                       # raw kept
        self.assertAlmostEqual(s.c[10] / s.c[9], 1.01, places=6)

    def test_ex_date_a_session_off(self):
        cl = [100.0] * 11 + [50.0] * 9                               # the drop comes one session after NSE's date
        ex = weekdays(20)[10]
        p = make_panel({"AAA": cl}, actions={"AAA": {ex: [("split", 0.5)]}})
        s = p.series["AAA"]
        self.assertAlmostEqual(s.c[10], 50.0)
        self.assertAlmostEqual(s.c[11], 50.0)

    def test_unconfirmed_split_dropped(self):
        cl = [100.0] * 20                                             # NSE lists a split the prices never show
        ex = weekdays(20)[10]
        p = make_panel({"AAA": cl}, actions={"AAA": {ex: [("split", 0.2)]}})
        self.assertEqual(len(p.notes["splits_dropped"]), 1)
        self.assertAlmostEqual(p.series["AAA"].c[0], 100.0)

    def test_split_and_bonus_same_day(self):
        cl = [1000.0] * 10 + [101.0] * 10                           # 1/5 split and 1:1 bonus together: 1/10
        ex = weekdays(20)[10]
        p = make_panel({"AAA": cl}, actions={"AAA": {ex: [("split", 0.2), ("bonus", 0.5)]}})
        self.assertEqual(p.notes["splits_used"], 2)
        self.assertEqual(p.notes["splits_dropped"], [])
        self.assertAlmostEqual(p.series["AAA"].c[9], 100.0)

    def test_dividend_total_return(self):
        cl = [100.0] * 10 + [95.0] * 10                               # Rs 5 dividend
        ex = weekdays(20)[10]
        p = make_panel({"AAA": cl}, actions={"AAA": {ex: [("dividend", 5.0)]}})
        s = p.series["AAA"]
        self.assertAlmostEqual(s.c[10] / s.c[9], 1.0, places=9)

    def test_inferred_clean_split_and_suspect(self):
        p = make_panel({"AAA": [100.0] * 5 + [20.0] * 5, "BBB": [100.0] * 5 + [40.0] * 5},
                       ohl={"BBB": {5: (99.0, 100.0, 39.0)}})          # BBB opens normally, then collapses
        self.assertEqual(len(p.notes["inferred_splits"]), 1)          # AAA opens at 1/5: a hidden split
        self.assertEqual(len(p.notes["suspect_moves"]), 1)            # BBB's -60% is a real fall, kept
        self.assertAlmostEqual(p.series["BBB"].c[0], 100.0)
        self.assertAlmostEqual(p.series["AAA"].c[0], 20.0)

    def test_infer_unlisted(self):
        self.assertEqual(H.infer_unlisted(126.5, 25.5, 26.9, True), ("inferred_splits", 0.2))   # BERGEPAINT 2004
        self.assertEqual(H.infer_unlisted(179.1, 178.0, 40.0, True)[0], "suspect")              # SATYAM 2009: real
        self.assertEqual(H.infer_unlisted(504.6, 155.1, 157.6, True)[0], "inferred_gaps")       # 0.307: no clean ratio
        self.assertEqual(H.infer_unlisted(100.0, 80.0, 80.0, True), (None, None))              # a 20% circuit is real
        self.assertEqual(H.infer_unlisted(100.0, 66.0, 67.0, True)[0], "inferred_bonus")       # 1:2 bonus
        self.assertEqual(H.infer_unlisted(100.0, 20.0, 20.0, False), (None, None))             # after a suspension

    def test_etf_flag(self):
        p = make_panel({"NIFTYBEES": [100.0] * 3, "AAA": [10.0] * 3}, isin={"AAA": "INE001A01036"})
        self.assertTrue(p.series["NIFTYBEES"].etf)
        self.assertFalse(p.series["AAA"].etf)
        self.assertTrue(H.is_etf("XYZ", "INF204KB14I2"))

    def test_match_split_small_factor(self):
        self.assertEqual(H.match_split([100, 95.5, 96], 1, 20 / 21.0), (1, "small"))


class Indicators(unittest.TestCase):
    def test_rolling_extreme(self):
        xs = [3, 1, 4, 1, 5, 9, 2, 6]
        self.assertEqual(L.rolling_extreme(xs, 3, max), [3, 3, 4, 4, 5, 9, 9, 9])
        self.assertEqual(L.rolling_extreme(xs, 3, min), [3, 1, 1, 1, 1, 1, 2, 2])

    def test_vol(self):
        p = make_panel({"AAA": [100 * (1.01 if k % 2 else 0.99) ** 1 for k in range(300)]})
        ind = L.Ind(p.series["AAA"])
        v = ind.vol(299, 252)
        self.assertGreater(v, 0.2)
        self.assertLess(v, 0.4)


class Buy(L.Strategy):
    id = "t_buy"
    published = 2020

    def __init__(self, sym="AAA", day=0):
        self.sym, self.day = sym, day

    def on_close(self, sim, i):
        if i == self.day:
            sim.buy(self.sym, sim.cash, i)


class Simulator(unittest.TestCase):
    def test_fills_next_open_with_costs(self):
        cl = [100.0, 110.0, 121.0, 121.0]
        ohl = {"AAA": {1: (105.0, 111.0, 104.0)}}
        p = make_panel({"AAA": cl}, ohl=ohl)
        mkt = L.Market(p)
        sim = L.Sim(mkt, 100000.0, cash_rate=0.0)
        sim.run(Buy("AAA", 0), 0, 3)
        px = 105.0 * (1 + L.SLIP_OTHER)
        shares = 0
        for n in range(1000, 0, -1):
            if n * px + C.delivery_order(n * px, "buy") <= 100000:
                shares = n
                break
        self.assertAlmostEqual(sim.units["AAA"], shares)              # whole shares at the NEXT open
        cash = 100000 - shares * px - C.delivery_order(shares * px, "buy")
        self.assertAlmostEqual(sim.cash, cash, places=4)
        self.assertAlmostEqual(sim.curve[-1][1], cash + shares * 121.0, places=4)

    def test_upper_circuit_blocks_buy(self):
        cl = [100.0, 105.0, 106.0]
        ohl = {"AAA": {1: (105.0, 105.0, 105.0)}}                     # locked at +5% all day
        p = make_panel({"AAA": cl}, ohl=ohl)
        sim = L.Sim(L.Market(p), 100000.0, cash_rate=0.0)
        sim.run(Buy("AAA", 0), 0, 2)
        self.assertEqual(sim.log["circuit_waits"], 1)
        self.assertEqual(sim.lots["AAA"][0][0], 2)                    # bought a day later

    def test_cash_interest(self):
        p = make_panel({"AAA": [100.0] * 262})
        sim = L.Sim(L.Market(p), 100000.0, cash_rate=0.06)
        sim.run(Buy("ZZZ", -1), 0, 261)
        days = (p.dates[261] - p.dates[0]).days
        self.assertAlmostEqual(sim.cash, 100000 * 1.06 ** (days / 365.0), places=2)

    def test_short_term_tax(self):
        cl = [100.0] * 3 + [130.0] * 3          # +30% (a 2x jump would read as a consolidation)
        p = make_panel({"AAA": cl, "BBB": [50.0] * 6})

        class RoundTrip(L.Strategy):
            def on_close(self, sim, i):
                if i == 0:
                    sim.buy("AAA", 50000, i)
                if i == 3:
                    sim.sell("AAA", i)
        sim = L.Sim(L.Market(p), 100000.0, tax=True, cash_rate=0.0)
        sim.run(RoundTrip(), 0, 5)
        gain = sim.ledger["st"]
        self.assertGreater(gain, 14000)                               # about 14,700 after charges
        self.assertAlmostEqual(sim._tax_due(), 0.20 * gain, places=2)

    def test_stopped_trading_is_cashed(self):
        p = make_panel({"AAA": [100.0] * 5 + [None] * 20, "BBB": [10.0] * 25})
        sim = L.Sim(L.Market(p), 100000.0, cash_rate=0.0)
        sim.run(Buy("AAA", 0), 0, 24)
        self.assertNotIn("AAA", sim.units)
        self.assertEqual(len(sim.log["stopped_trading"]), 1)


class Metrics(unittest.TestCase):
    def test_drawdown_and_cagr(self):
        dates = weekdays(5)
        curve = [(0, 100.0), (1, 120.0), (2, 60.0), (3, 90.0), (4, 130.0)]
        dd = L.drawdown(curve, dates)
        self.assertAlmostEqual(dd["max_dd"], -0.5)
        self.assertEqual(dd["recovered"], dates[4].isoformat())

    def test_labels(self):
        mk = lambda a, b, c, d, t: {"development": {"cagr": a}, "bench_development": {"cagr": b},
                                    "held_out": {"cagr": c}, "bench_held_out": {"cagr": d}, "excess_t": t}
        self.assertEqual(LT.label("x", mk(.15, .12, .14, .11, 3.1))[0], "beat the index")
        self.assertEqual(LT.label("x", mk(.15, .12, .14, .11, 1.5))[0], "beat it, with caveats")
        self.assertEqual(LT.label("x", mk(.10, .12, .14, .11, 1.5))[0], "mixed")
        self.assertEqual(LT.label("x", mk(.10, .12, .10, .11, -1))[0], "did not beat")
        self.assertEqual(LT.label("nifty_hold", {})[0], "yardstick")


if __name__ == "__main__":
    unittest.main()
