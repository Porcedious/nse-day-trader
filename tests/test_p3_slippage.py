"""P3: slippage = max(ticks, bps) per leg, rounded up to the tick, used the same way everywhere."""

import argparse
import datetime
import unittest

import helpers
from ndt import slippage
from ndt.util import NDTError

import check as CK
import exit as EX
import size as SZ
import ticket as TK
import timemachine as TM

ZERO = {"entry_ticks": 0, "entry_bps": 0, "stop_ticks": 0, "stop_bps": 0, "target_ticks": 0}
# Captured from the code before P3 (commit 46c2998), RELIANCE plan on the saved 60-day 5m fixture.
BASE_EXIT = {"qty": 97, "charges_at_target": 88.61, "charges_at_stop": 88.26, "net_at_target": 726.19,
             "net_at_stop": -495.66, "reward_risk_net": 1.47, "charges_pct_of_risk": 21.7}
BASE_SIZE = {"qty": 10, "bound_by": "position cap", "max_loss": 74.42, "win_net": 51.39, "reward_risk_net": 0.69}
BASE_TM_NET = {"qty": 50, "win_net": 781.33, "loss_net": 493.3, "charges_at_target": 68.67, "charges_at_stop": 68.3,
               "avg_net_inr": -102.95, "avg_net_R": -0.209, "r_net_at_target": 1.584, "break_even_share": 0.387}


def plan(tick=0.10):
    c = EX.compute(1196.5, tick, "or_mid", None, "r", 2.0, 1201.6, 1183.0)
    return {"symbol": "RELIANCE", "side": "buy", "date": "2026-10-23", "entry": c["entry"], "stop": c["stop"],
            "target": c["target"], "risk_per_share": c["risk"], "setup": "orb", "entry_time": "9:35 AM",
            "flat_by": "15:05", "tick": tick}


def tm_args(**kw):
    a = dict(plan=None, symbol="RELIANCE", date="2026-10-23", entry=1196.5, stop=1188.0, target=1213.5,
             entry_time="9:35 AM", setup="orb", or_minutes=15, stop_rule="auto", replays=10000, seed=19, window=2,
             sessions=0, until=None, source="auto", offline=helpers.fix("y_reliance_60d5m.json"),
             now="2026-10-23 09:36", json=True, write=None, block_bootstrap=0, scale_or=False)
    a.update(kw)
    return argparse.Namespace(**a)


class Amount(unittest.TestCase):
    def test_docstring_example(self):
        self.assertEqual(slippage.amount(1196.50, 0.10, "entry"), 0.3)     # 2 bp = 0.24 -> 0.30
        self.assertEqual(slippage.amount(1192.30, 0.10, "stop"), 0.6)      # 5 bp = 0.596 -> 0.60
        self.assertEqual(slippage.amount(1204.90, 0.10, "target"), 0.0)

    def test_ticks_win_on_cheap_stock(self):
        self.assertEqual(slippage.amount(50.00, 0.01, "entry"), 0.01)      # 1 tick = 2 bp = 0.01
        self.assertEqual(slippage.amount(50.00, 0.01, "stop"), 0.03)       # 5 bp = 0.025 -> 0.03 > 2 ticks
        self.assertEqual(slippage.amount(20.00, 0.05, "stop"), 0.1)        # 2 ticks 0.10 > 5 bp 0.01

    def test_exact_tick_math(self):
        cfg = {"slippage": {"entry_ticks": 3, "entry_bps": 0}}
        self.assertEqual(slippage.amount(100.0, 0.10, "entry", cfg), 0.3)  # not 0.4 from float noise

    def test_bad_config(self):
        with self.assertRaises(NDTError):
            slippage.amount(100, 0.05, "entry", {"slippage": {"entry_bps": -1}})

    def test_fills_and_limit_entry(self):
        f = slippage.fills(1196.5, 1192.3, 1204.9, 0.10, {})
        self.assertEqual((f["entry"], f["stop"], f["target"]), (1196.8, 1191.7, 1204.9))
        f = slippage.fills(1196.5, 1192.3, 1204.9, 0.10, {}, market_entry=False)
        self.assertEqual(f["entry"], 1196.5)

    def test_max_qty_fits(self):
        cfg = helpers.base_cfg()
        q = slippage.max_qty(500, 1196.5, 1192.3, 0.10, cfg)
        self.assertLessEqual(slippage.trade_money(q, 1196.5, 1192.3, None, 0.10, cfg)["loss_net"], 500)
        self.assertGreater(slippage.trade_money(q + 1, 1196.5, 1192.3, None, 0.10, cfg)["loss_net"], 500)
        self.assertLess(q, BASE_EXIT["qty"])

    def test_assumption_text(self):
        t = slippage.assumption({}, slippage.fills(1196.5, 1192.3, 1204.9, 0.10, {}))
        self.assertIn("entry +0.30, stop -0.60, target -0.00", t)


class ZeroSlippageIsTheOldCode(unittest.TestCase):
    def setUp(self):
        helpers.use_universe([helpers.urow("RELIANCE", 0.10)])
        self.cfg = helpers.base_cfg(slippage=dict(ZERO))

    def tearDown(self):
        helpers.reset_globals()

    def test_exit(self):
        cv = EX.charges_view(plan(), self.cfg)
        self.assertEqual({k: cv[k] for k in BASE_EXIT}, BASE_EXIT)

    def test_size(self):
        s = SZ.size_trade(plan(), self.cfg, 0.10, today="2026-10-23")
        self.assertEqual({k: s[k] for k in BASE_SIZE}, BASE_SIZE)

    def test_timemachine_net(self):
        orig = TM.load_config
        self.addCleanup(setattr, TM, "load_config", orig)
        TM.load_config = lambda: dict(self.cfg)
        doc = TM.run(tm_args())
        self.assertEqual({k: doc["net"][k] for k in BASE_TM_NET}, BASE_TM_NET)


class DefaultSlippageEverywhere(unittest.TestCase):
    def setUp(self):
        helpers.use_universe([helpers.urow("RELIANCE", 0.10)])
        # budget big enough that max loss binds, so every tool sizes the same trade
        self.cfg = helpers.base_cfg(budget=1000000, max_position_pct=100)

    def tearDown(self):
        helpers.reset_globals()

    def test_same_numbers_in_exit_size_check(self):
        p = plan()
        cv = EX.charges_view(p, self.cfg)
        s = SZ.size_trade(p, self.cfg, 0.10, today="2026-10-23")
        self.assertEqual(s["bound_by"], "max loss")
        self.assertEqual(s["qty"], cv["qty"])
        self.assertEqual(s["max_loss"], -cv["net_at_stop"])
        self.assertEqual(s["win_net"], cv["net_at_target"])
        self.assertLessEqual(s["max_loss"], 500)
        order = SZ.trade_order(s, "NSE_EQ|TESTRELIANCE")
        now = datetime.datetime(2026, 10, 23, 10, 0)
        res = CK.check([order], self.cfg, None, {}, None, now, helpers.fixture_lists())
        r = res["results"][0]
        self.assertEqual(r["max_loss"], s["max_loss"])
        self.assertEqual(r["reward_risk_net"], s["reward_risk_net"])
        self.assertTrue(any(i.startswith("slippage assumed") for i in r["info"]))
        self.assertGreater(s["slippage_at_stop"], 0)
        self.assertLess(cv["reward_risk_net"], BASE_EXIT["reward_risk_net"])

    def test_limit_entry_has_no_entry_slippage(self):
        s = SZ.size_trade(plan(), self.cfg, 0.10, limit=1196.5, today="2026-10-23")
        self.assertEqual(s["fills"]["per_share"]["entry"], 0.0)
        self.assertEqual(s["fills"]["entry"], 1196.5)

    def test_timemachine_breakeven_moves_up(self):
        orig = TM.load_config
        self.addCleanup(setattr, TM, "load_config", orig)
        TM.load_config = lambda: dict(self.cfg)
        doc = TM.run(tm_args())
        self.assertGreater(doc["net"]["break_even_share"], BASE_TM_NET["break_even_share"])
        self.assertIn("slippage assumed", doc["net"]["slippage"])
        self.assertIn("after charges and slippage", doc["verdict"])


class PaperExits(unittest.TestCase):
    def bars(self, rows):
        out = []
        for hhmm, o, h, l, c in rows:
            t = datetime.datetime(2026, 10, 23, int(hhmm[:2]), int(hhmm[3:]))
            out.append({"t": t, "o": o, "h": h, "l": l, "c": c, "end": t + datetime.timedelta(minutes=5)})
        return out

    def setUp(self):
        self.t = {"entry_time": "2026-10-23 09:35:10", "stop": 1192.3, "target": 1204.9}
        self.flat = datetime.time(15, 5)

    def test_stop_gap_less_slippage(self):
        b = self.bars([("09:35", 1196, 1197, 1195, 1196), ("09:40", 1190.0, 1191, 1188, 1189)])
        p, _, why = TK.simulate_exit(self.t, b, self.flat, 0.10, {})
        self.assertEqual((p, why), (1189.4, "stop (gap below)"))      # open 1190.00 - 0.60
        p, _, _ = TK.simulate_exit(self.t, b, self.flat)               # no tick: the old behaviour
        self.assertEqual(p, 1190.0)

    def test_target_and_flat(self):
        b = self.bars([("09:35", 1196, 1205, 1195, 1204)])
        self.assertEqual(TK.simulate_exit(self.t, b, self.flat, 0.10, {})[0], 1204.9)
        b = self.bars([("09:35", 1196, 1197, 1195, 1196), ("15:05", 1198.0, 1199, 1197, 1198)])
        p, _, why = TK.simulate_exit(self.t, b, self.flat, 0.10, {})
        self.assertEqual((p, why), (1197.7, "flat-by 15:05"))          # 1198.00 - max(0.10, 0.24 -> 0.30)


if __name__ == "__main__":
    unittest.main()
