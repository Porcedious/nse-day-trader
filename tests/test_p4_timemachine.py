"""P4: Wilson intervals (history n = trades that hit a side), "not enough evidence", optional modes off by default."""

import unittest

import helpers
from ndt.util import NDTError

import timemachine as TM
from test_p3_slippage import ZERO, tm_args

# Captured from the code before P3/P4 (commit 46c2998): same plan, same fixture, seed 19.
BASE_MC = {"p_target": 0.0694, "p_stop": 0.3927, "p_neither": 0.5379, "p_green": 0.422, "avg_R": -0.081,
           "median_close": 1195.43, "pool_sessions": 58}
BASE_HIST = {"sessions": 58, "triggered": 27, "target": 5, "stop": 7, "close": 15, "avg_R": 0.249}


class Wilson(unittest.TestCase):
    def test_values(self):
        lo, hi = TM.wilson(30, 60)
        self.assertAlmostEqual(lo, 0.3773, places=4)
        self.assertAlmostEqual(hi, 0.6227, places=4)
        self.assertIsNone(TM.wilson(0, 0))
        self.assertEqual(TM.wilson(0, 10)[0], 0.0)
        self.assertEqual(TM.wilson(10, 10)[1], 1.0)


class Evidence(unittest.TestCase):
    mc = {"p_target": 0.3, "p_stop": 0.5, "pool_sessions": 58, "r_at_target": 2.0}
    nv = {"qty": 50, "break_even_share": 0.39, "r_net_at_target": 1.58}

    def test_break_even_inside_history_interval(self):
        ev = TM.evidence_view(self.mc, self.nv, {"target": 5, "stop": 7, "triggered": 27})
        self.assertEqual((ev["history"]["hit_a_side"], ev["history"]["triggered"]), (12, 27))
        self.assertFalse(ev["enough"])
        self.assertTrue(TM.verdict(self.mc, self.nv, "3:05 PM", ev).startswith("Not enough evidence: the break-even"))

    def test_break_even_outside(self):
        ev = TM.evidence_view(self.mc, self.nv, {"target": 40, "stop": 10, "triggered": 55})
        self.assertTrue(ev["enough"])
        self.assertEqual(TM.verdict(self.mc, self.nv, "3:05 PM", ev), TM.verdict_replays(self.mc, self.nv, "3:05 PM"))

    def test_no_history_is_not_evidence(self):
        ev = TM.evidence_view(self.mc, self.nv, {"triggered": 0})
        self.assertFalse(ev["enough"])
        self.assertIn("no real trade", ev["why"])

    def test_mc_interval_is_rough_with_n_sessions(self):
        ev = TM.evidence_view(self.mc, self.nv, {"target": 5, "stop": 7, "triggered": 27})
        r = ev["mc_rough"]
        self.assertEqual((r["label"], r["n_sessions"]), ("rough", 58))
        lo, hi = TM.wilson(0.375 * 58, 58)
        self.assertAlmostEqual(r["low"], round(lo, 4))
        self.assertAlmostEqual(r["high"], round(hi, 4))


class Runs(unittest.TestCase):
    def setUp(self):
        helpers.use_universe([helpers.urow("RELIANCE", 0.10)])
        cfg = helpers.base_cfg(slippage=dict(ZERO))
        orig = TM.load_config
        self.addCleanup(setattr, TM, "load_config", orig)
        TM.load_config = lambda: dict(cfg)

    def tearDown(self):
        helpers.reset_globals()

    def test_default_mode_is_unchanged(self):
        doc = TM.run(tm_args())
        self.assertEqual({k: doc["mc"][k] for k in BASE_MC}, BASE_MC)
        self.assertEqual({k: doc["history"][k] for k in BASE_HIST}, BASE_HIST)
        self.assertEqual(doc["mc"]["mode"], {"block": 0, "or_scale": None})
        ev = doc["evidence"]
        self.assertEqual((ev["history"]["target"], ev["history"]["hit_a_side"]), (5, 12))
        self.assertFalse(ev["enough"])                         # 0.387 is inside the 5-of-12 interval
        self.assertTrue(doc["verdict"].startswith("Not enough evidence"))
        text = "\n".join(TM.report(doc))
        self.assertIn("ROUGH 95 % interval", text)
        self.assertIn("5 of 12 that hit a side; 15 of 27 triggered were still open", text)

    def test_block_bootstrap_is_deterministic_and_different(self):
        a = TM.run(tm_args(block_bootstrap=6))["mc"]
        b = TM.run(tm_args(block_bootstrap=6))["mc"]
        self.assertEqual((a["p_target"], a["p_stop"], a["avg_R"]), (b["p_target"], b["p_stop"], b["avg_R"]))
        self.assertNotEqual((a["p_target"], a["p_stop"]), (BASE_MC["p_target"], BASE_MC["p_stop"]))
        self.assertEqual(a["block"], 6)
        self.assertIn("block bootstrap", "\n".join(TM.report(TM.run(tm_args(block_bootstrap=6)))))

    def test_scale_or(self):
        doc = TM.run(tm_args(scale_or=True))
        sc = doc["mc"]["mode"]["or_scale"]
        self.assertTrue(TM.SCALE_MIN <= sc["factor"] <= TM.SCALE_MAX)
        self.assertEqual(TM.run(tm_args(scale_or=True))["mc"]["p_target"], doc["mc"]["p_target"])
        self.assertIn("Every move is scaled", "\n".join(TM.report(doc)))


class Scaling(unittest.TestCase):
    def test_scale_pool(self):
        pool = [[], [(1.0, 1.02, 0.99, 1.01)]]
        out = TM.scale_pool(pool, 2.0)
        self.assertEqual([round(x, 6) for x in out[1][0]], [1.0, 1.04, 0.98, 1.02])
        self.assertEqual(TM.scale_pool(pool, 1.0)[1][0], pool[1][0])

    def test_clamp_and_missing_range(self):
        def day(h, l):
            return [{"h": h, "l": l}] * 3
        sessions = [(None, day(101.0, 100.0))] * 5            # pool median range 1%
        f, today, med, clamped = TM.or_scale(sessions, {i: {"h": 110.0, "l": 100.0} for i in range(3)}, 3)
        self.assertEqual((f, clamped), (2.0, True))           # 10% today -> 10x, clamped to 2.0
        f, _, _, clamped = TM.or_scale(sessions, {i: {"h": 101.5, "l": 100.0} for i in range(3)}, 3)
        self.assertEqual((f, clamped), (1.5, False))
        with self.assertRaises(NDTError):
            TM.or_scale(sessions, {0: {"h": 1, "l": 1}}, 3)


if __name__ == "__main__":
    unittest.main()


class Calibration(unittest.TestCase):
    def test_pull_toward_base_and_widen(self):
        mc = {"p_target": 0.10, "p_stop": 0.80, "p_neither": 0.10, "p5_close": 90.0, "p95_close": 110.0,
              "median_close": 100.0, "bands": [[90.0, 97.0, 100.0, 103.0, 110.0]]}
        c = TM.calibrated(mc, 100.0)
        self.assertAlmostEqual(c["p_target"], 0.8 * 0.10 + 0.2 * 0.242, places=4)
        self.assertAlmostEqual(c["p_stop"], 0.8 * 0.80 + 0.2 * 0.520, places=4)
        self.assertAlmostEqual(c["p_target"] + c["p_stop"] + c["p_neither"], 1.0, places=3)
        self.assertLess(c["p5"], 90.0)
        self.assertGreater(c["p95"], 110.0)
        self.assertAlmostEqual(c["p95"], round(100 * 1.1 ** 1.25, 2))

    def test_shown_in_the_report(self):
        helpers.use_universe([helpers.urow("RELIANCE", 0.10)])
        self.addCleanup(helpers.reset_globals)
        cfg = helpers.base_cfg()
        orig = TM.load_config
        self.addCleanup(setattr, TM, "load_config", orig)
        TM.load_config = lambda: dict(cfg)
        doc = TM.run(tm_args())
        self.assertIn("mc_calibrated", doc)
        self.assertIn("Calibrated (EXP-10", "\n".join(TM.report(doc)))
        self.assertEqual(doc["mc"]["p_target"], BASE_MC["p_target"])     # the raw numbers are unchanged
