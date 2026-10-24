"""tools/backtest.py: the same live entry rule and grade, no look-ahead, honest factor verdicts."""

import datetime
import unittest

import helpers
from ndt import bars as B

import backtest as BT
import grade as G


class OrbOnFixture(unittest.TestCase):
    def setUp(self):
        self.raw, _, _, _ = B.load_offline(helpers.fix("y_reliance_60d5m.json"), "RELIANCE")
        days = sorted({b["t"].date() for b in self.raw})
        self.daily = {d: {"c": 1000.0} for d in days}          # previous closes (only the gap uses them)
        self.cfg = helpers.base_cfg()

    def run_bt(self, now, variants=(BT.DEFAULT_VARIANT,)):
        return BT.orb_trades("RELIANCE", self.raw, self.daily, self.raw, self.daily, 0.10, self.cfg, now, variants)

    def test_trades_and_context(self):
        t = self.run_bt(datetime.datetime(2026, 10, 24, 12, 0))
        self.assertGreater(len(t), 10)
        x = t[0]
        for k in ("outcome", "r_net", "variant", "gap_pct", "or_width_pct", "trig_min", "pct_over", "nifty_pct"):
            self.assertIn(k, x)
        self.assertTrue(all(x["trig_min"] >= 20 for x in t))       # never before the 09:35 close of the first bar
        self.assertTrue(all(x["exit_time"] <= "15:05" for x in t))

    def test_no_session_after_now(self):
        t = self.run_bt(datetime.datetime(2026, 10, 23, 15, 0))   # Friday still trading at 15:00
        self.assertFalse(any(x["date"] >= "2026-10-23" for x in t))

    def test_variants_share_triggers(self):
        t = self.run_bt(datetime.datetime(2026, 10, 24, 12, 0), BT.GRID[:2] + [("or_low", 2.0)])
        names = {x["variant"] for x in t}
        self.assertEqual(names, {"or-mid 1R", "or-mid 1.5R", "or-low 2R"})
        by = {}
        for x in t:
            by.setdefault(x["variant"], []).append((x["date"], x["entry"]))
        self.assertEqual(by["or-mid 1R"], by["or-mid 1.5R"])

    def test_or_low_variant_is_the_range_low(self):
        st = {"date": datetime.date(2026, 10, 23), "entry": 101.2, "trigger_end": datetime.time(9, 35),
              "or_high": 101.0, "or_low": 99.0, "interval": "5m"}
        t0 = datetime.datetime(2026, 10, 23, 9, 35)
        bars = [{"t": t0, "o": 101.2, "h": 101.5, "l": 98.95, "c": 99.2, "end": t0 + datetime.timedelta(minutes=5)}]
        m, _ = G.grade_intraday(st, bars, 0.05, self.cfg, 1.0, "or_low")
        self.assertEqual((m["stop"], m["target"], m["outcome"]), (99.0, 103.4, "stop"))
        self.assertIn("opening-range low, 1R", m["rule"])


class Verdicts(unittest.TestCase):
    def trade(self, d, r, x, outcome="stop"):
        return {"date": d, "r_net": r, "outcome": outcome, "pnl_net": r * 100, "gap_pct": x, "or_width_pct": x,
                "trig_min": 30, "pct_over": x, "vol_x": x, "nifty_pct": x, "nifty_above_open": x > 0}

    def test_lead_needs_both_halves_and_separate_intervals(self):
        trades = []
        for i in range(120):
            d = "2026-09-%02d" % (1 + i % 28)
            hi = i % 2 == 0
            trades.append(self.trade(d, 1.0 if hi else -1.0, 2.0 + i / 1000.0 if hi else -2.0 - i / 1000.0,
                                     "target" if hi else "stop"))
        f = {x["factor"]: x for x in BT.factor_table(trades)}
        self.assertTrue(f["gap_pct"]["verdict"].startswith("LEAD"))
        noise = [self.trade("2026-09-%02d" % (1 + i % 28), (-1) ** i, float(i % 7)) for i in range(120)]
        self.assertFalse(any(v["verdict"].startswith("LEAD") for v in BT.factor_table(noise)))

    def test_daily_rows_use_only_past_closes(self):
        bars = []
        t = datetime.datetime(2026, 1, 1, 9, 15)
        for i in range(40):
            bars.append({"t": t + datetime.timedelta(days=i), "o": 100.0, "h": 101.0, "l": 99.0,
                         "c": 100.0 + i, "v": 10 ** 7})
        nifty = {b["t"].date(): {"c": 1000.0} for b in bars}
        rows = BT.daily_rows("X", bars, nifty)
        last = rows[-1]
        self.assertEqual(last["date"], bars[-2]["t"].date().isoformat())    # the last day has no next session
        self.assertIn("breakout_20d", last["setups"])
        self.assertAlmostEqual(last["ret1"], round(100 * (139.0 / 138.0 - 1), 3))
        self.assertNotIn("ret5", last)


if __name__ == "__main__":
    unittest.main()
