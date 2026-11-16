import datetime
import json
import math
import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: F401,E402  (paths, offline)
import adaptive as AD  # noqa: E402
import live as L  # noqa: E402
from ndt import adaptive as A  # noqa: E402
from ndt import intraday as IA  # noqa: E402
from ndt import rules as R  # noqa: E402
from test_kronostest import fake_bars, sessions  # noqa: E402


def to_bars(rows):
    return [{"t": datetime.datetime.fromisoformat(r[0]), "o": r[1], "h": r[2], "l": r[3], "c": r[4], "v": r[5]}
            for r in rows]


class Pure(unittest.TestCase):
    def test_hedge_rewards_the_better_member_and_keeps_a_floor(self):
        w = {"a": 0.5, "b": 0.5}
        for _ in range(200):
            w = A.hedge_update(w, {"a": 0.20, "b": 0.30}, 50)
        self.assertAlmostEqual(sum(w.values()), 1.0, places=9)
        self.assertGreater(w["a"], 0.9)
        self.assertGreaterEqual(w["b"], A.FIXED_SHARE / 2 - 1e-12)

    def test_member_without_a_loss_today_keeps_its_relative_weight(self):
        w = A.hedge_update({"a": 0.5, "b": 0.5}, {"a": 0.25, "b": None}, 10)
        self.assertGreater(w["b"], w["a"])

    def test_missing_member_is_shared_out_pro_rata(self):
        p = A.combine({"coin": 0.5, "hist250": 0.6, "kronos": None}, {"coin": 0.2, "hist250": 0.3, "kronos": 0.5})
        self.assertAlmostEqual(p, (0.2 * 0.5 + 0.3 * 0.6) / 0.5)

    def test_range_multiplier_moves_by_the_registered_amount(self):
        up = A.range_multiplier_update(1.0, 1.0, "m90", 0.1, 10)
        self.assertAlmostEqual(up, math.exp(0.1 * 0.9))
        down = A.range_multiplier_update(1.0, 0.0, "m90", 0.1, 10)
        self.assertAlmostEqual(down, math.exp(-0.1 * 0.1))
        self.assertEqual(A.range_multiplier_update(2.99, 1.0, "m90", 5.0, 10), A.M_MAX)
        self.assertEqual(A.range_multiplier_update(0.51, 0.0, "m50", 5.0, 10), A.M_MIN)
        self.assertEqual(A.range_multiplier_update(1.3, 1.0, "m90", 0.1, 4), 1.3)      # fewer than 5 forecasts

    def test_threshold_picks_the_lowest_qualifying_bar_or_none(self):
        led = []
        for d in range(40):                                  # 40 days; only forecasts at p >= 0.65 make money
            day = "2026-01-%02d" % (d + 1) if d < 31 else "2026-02-%02d" % (d - 30)
            led += [{"day": day, "p": 0.66, "net": 5.0 + (d % 3)}, {"day": day, "p": 0.62, "net": -8.0}]
        self.assertEqual(A.choose_threshold(led), 0.65)
        self.assertIsNone(A.choose_threshold([dict(r, net=-abs(r["net"])) for r in led]))
        self.assertIsNone(A.choose_threshold(led[:6]))                                  # too few forecasts

    def test_apply_range_is_centred_and_scales_with_the_multiplier(self):
        rng = random.Random(1)
        logs = sorted(rng.gauss(0, 0.01) for _ in range(250))
        med, b50, b90 = A.apply_range(100.0, logs, 1.0, 1.0)
        _, w50, w90 = A.apply_range(100.0, logs, 2.0, 2.0)
        self.assertLess(b90[0], b50[0])
        self.assertGreater(b90[1], b50[1])
        self.assertGreater(w90[1] - w90[0], 1.8 * (b90[1] - b90[0]))


class Rules(unittest.TestCase):
    def test_matches_exp18_forecast_on_the_archive(self):
        days = IA.load("RELIANCE")
        if len(days) < 300:
            self.skipTest("no committed archive")
        dates = sorted(days)
        as_days = IA.as_days(days)
        rng = random.Random(7)
        for idx in rng.sample(range(100, len(dates)), 6):
            for k in (0, 24):
                d = dates[idx]
                c = days[d]["c"]
                price = R.px_at(c, k)
                if not price:
                    continue
                f_live = L.forecast(as_days, d, k, price, days[d]["o"])
                past = [days[x] for x in dates[max(0, idx - L.LOOKBACK):idx]]
                f_new = R.hist_forecast(past, k, price, days[d]["o"])
                if f_live is None:
                    self.assertIsNone(f_new)
                    continue
                self.assertAlmostEqual(f_new["p_hist"], f_live["p"]["history"], places=3)
                self.assertAlmostEqual(f_new["p_morn"], f_live["p"]["same_morning"], places=3)

    def test_breakeven_move_clears_the_charges(self):
        be = R.breakeven_move(500.0)
        qty = R.qty_for(500.0)
        self.assertGreater(R.net_pnl(qty, 500.0, 500.0 * math.exp(be + 1e-4)), 0)
        self.assertLessEqual(R.net_pnl(qty, 500.0, 500.0 * math.exp(be - 1e-4)), 0)


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = (AD.OUT, AD.STATE)
        AD.OUT, AD.STATE = os.path.join(self.tmp, "fa"), os.path.join(self.tmp, "fa", "state.json")
        os.makedirs(AD.OUT)
        self.days = sessions(L.MIN_SESSIONS + 7)
        self.rows = fake_bars(self.days)
        self.state = A.fresh_state({"eta": 50, "g": 0.1})
        self.state["weights"] = {"coin": 0.4, "hist250": 0.3, "morn250": 0.3}
        json.dump(self.state, open(AD.STATE, "w"))
        self.now = datetime.datetime.combine(self.days[-1], datetime.time(12, 20))

    def tearDown(self):
        AD.OUT, AD.STATE = self.old

    def bars(self, spike_after=None):
        out = to_bars(self.rows)
        if spike_after:
            for b in out:
                if b["t"] > spike_after:
                    b["c"] = b["h"] = b["o"] = 9999.0
        return out

    def predict(self, bars):
        return AD.predict(now=self.now, fetch=lambda s: (bars, None), symbols=[("ZZTEST", "panel")],
                          state=self.state, kronos={}, force=True)

    def test_forecast_never_reads_bars_after_the_cutoff(self):
        a, _ = self.predict(self.bars())
        b, _ = self.predict(self.bars(spike_after=self.now))
        self.assertIsNotNone(a)
        pa, pb = a["predictions"][0], b["predictions"][0]
        for key in ("price", "p", "median", "band90", "p_profit_adj"):
            self.assertEqual(pa[key], pb[key])
        self.assertIsNone(pa["members"]["kronos"])
        self.assertEqual(pa["call"], "no buy" if pa["threshold_used"] is None or pa["p_profit_adj"] < 0.6 else "buy")

    def test_an_edited_file_is_refused_and_a_clean_one_is_graded(self):
        doc, _ = self.predict(self.bars())
        later = datetime.datetime.combine(self.days[-1], datetime.time(16, 0))
        g = AD.grade_day(self.days[-1], fetch=lambda s: (self.bars(), None), now=later)
        self.assertEqual(len(g["rows"]), 1)
        self.assertEqual(g["refused_edited"], [])
        path = AD.sealed_files(self.days[-1])[0]
        d = json.load(open(path))
        d["predictions"][0]["price"] = 1.0
        json.dump(d, open(path, "w"))
        g2 = AD.grade_day(self.days[-1], fetch=lambda s: (self.bars(), None), now=later)
        self.assertEqual(g2["refused_edited"], [os.path.basename(path)])
        self.assertEqual(g2["rows"], [])

    def test_update_is_idempotent_and_applies_days_in_date_order(self):
        def grade_doc(day, brier_h):
            row = {"day": day, "group": "panel", "first_run": True, "p": {}, "p_profit_adj": 0.5, "net": -5.0,
                   "brier": {"coin": 0.25, "hist250": brier_h, "morn250": 0.25, "adaptive": 0.25},
                   "in90": True, "in50": True}
            return {"day": day, "rows": [row] * 6}
        for day, b in (("2026-03-03", 0.10), ("2026-03-02", 0.40)):                  # written out of order
            os.makedirs(os.path.join(AD.OUT, day))
            json.dump(grade_doc(day, b), open(os.path.join(AD.OUT, day, "grade.json"), "w"))
        self.assertEqual(AD.update(), ["2026-03-02", "2026-03-03"])
        after = json.load(open(AD.STATE))
        self.assertEqual(AD.update(), [])
        self.assertEqual(json.load(open(AD.STATE)), after)
        self.assertEqual(after["updated_through"], "2026-03-03")
        self.assertEqual([h["day"] for h in after["history"]], ["2026-03-02", "2026-03-03"])


class Messages(unittest.TestCase):
    def test_short_telegram_blocks_use_the_adaptive_files(self):
        import telegram as TG
        tmp = tempfile.mkdtemp()
        old = TG.ROOT
        TG.ROOT = tmp
        try:
            d = os.path.join(tmp, "forward-adaptive", "2026-03-02")
            os.makedirs(d)
            pred = {"symbol": "ABC", "price": 100.0, "median": 100.2, "p_profit_adj": 0.42, "call": "no buy",
                    "threshold_used": None}
            json.dump({"predictions": [pred]}, open(os.path.join(d, "0920.json"), "w"))
            self.assertIn("NO BUY today", TG.adaptive_call("2026-03-02"))
            pred.update(call="buy", threshold_used=0.6, p_profit_adj=0.7)
            json.dump({"predictions": [pred]}, open(os.path.join(d, "0920.json"), "w"))
            self.assertIn("ABC", TG.adaptive_call("2026-03-02"))
            self.assertIsNone(TG.adaptive_call("2026-03-03"))
        finally:
            TG.ROOT = old


if __name__ == "__main__":
    unittest.main()
