"""P2: circuit limits ESTIMATED from NSE's price band and the previous close (no Upstox quotes)."""

import datetime
import unittest

import helpers
from ndt import surveillance

import check as CK

NOW = datetime.datetime(2026, 10, 23, 10, 0)


def order(sym, entry=100.0, stop=99.0, target=103.0, qty=50):
    return {"symbol": sym, "side": "buy", "qty": str(qty), "type": "market", "product": "I", "validity": "DAY",
            "stop_loss": "%.2f" % stop, "take_profit": "%.2f" % target,
            "plan": {"entry": entry, "stop": stop, "target": target}}


def quote(price, prev_close, fresh=True, **extra):
    d = {"prev_close": prev_close, "time_ist": "2026-10-23 09:59:00", "source": "yahoo"}
    d.update(extra)
    return (price, fresh, d)


class Estimate(unittest.TestCase):
    def test_round_numbers(self):
        e = surveillance.estimate_circuits(100.0, "5", 0.05)
        self.assertEqual((e["upper"], e["lower"], e["source"]), (105.0, 95.0, "estimated"))

    def test_rounds_inward_to_the_tick(self):
        e = surveillance.estimate_circuits(123.45, "5", 0.05)       # 129.6225 / 117.2775
        self.assertEqual((e["upper"], e["lower"]), (129.6, 117.3))
        e = surveillance.estimate_circuits(1190.0, "20", 0.10)      # 1428.00 / 952.00
        self.assertEqual((e["upper"], e["lower"]), (1428.0, 952.0))

    def test_no_band_or_no_close(self):
        self.assertIsNone(surveillance.estimate_circuits(100.0, "No Band", 0.05))
        self.assertIsNone(surveillance.estimate_circuits(None, "5", 0.05))
        self.assertIsNone(surveillance.estimate_circuits(100.0, None, 0.05))


class InCheck(unittest.TestCase):
    def setUp(self):
        self.lists = helpers.fixture_lists()
        sec, asm, gsm = self.lists["sec"], self.lists["asm"], self.lists["gsm"]
        self.b5 = sorted(s for s, r in sec.items() if r["series"] == ["EQ"] and r["band"] == "5"
                         and s not in asm and s not in gsm)[0]
        self.nob = "RELIANCE"
        self.assertEqual(sec[self.nob]["band"], "No Band")
        helpers.use_universe([helpers.urow(self.b5, 0.05), helpers.urow(self.nob, 0.05)])
        self.cfg = helpers.base_cfg()

    def tearDown(self):
        helpers.reset_globals()

    def run1(self, o, prices):
        return CK.check([o], self.cfg, None, prices, None, NOW, self.lists)["results"][0]

    def test_target_clearly_above_blocks(self):
        r = self.run1(order(self.b5, target=105.5), {self.b5: quote(100.0, 100.0)})
        self.assertEqual(r["verdict"], "BLOCK")
        self.assertTrue(any("estimated upper circuit 105.00" in x for x in r["reasons"]), r["reasons"])
        self.assertEqual(r["circuits"]["source"], "estimated")
        self.assertTrue(any("ESTIMATED" in x for x in r["info"]))

    def test_target_within_a_tick_warns(self):
        for tgt in (105.05, 105.0, 104.95):
            r = self.run1(order(self.b5, target=tgt), {self.b5: quote(100.0, 100.0)})
            self.assertEqual(r["verdict"], "PASS", (tgt, r["reasons"]))
            self.assertTrue(any("within a tick of the estimated upper circuit" in w for w in r["warnings"]), tgt)
        r = self.run1(order(self.b5, target=104.9), {self.b5: quote(100.0, 100.0)})
        self.assertFalse(any("within a tick" in w for w in r["warnings"]))

    def test_stop_clearly_below_lower_blocks(self):
        r = self.run1(order(self.b5, entry=96.0, stop=94.5, target=99.0, qty=20), {self.b5: quote(96.0, 100.0)})
        self.assertTrue(any("estimated lower circuit 95.00" in x for x in r["reasons"]), r["reasons"])

    def test_narrow_band_warns(self):
        r = self.run1(order(self.b5), {self.b5: quote(100.0, 100.0)})
        self.assertTrue(any("narrow price band (+-5%" in w for w in r["warnings"]))

    def test_no_band_computes_nothing(self):
        r = self.run1(order(self.nob, target=150.0), {self.nob: quote(100.0, 100.0)})
        self.assertIsNone(r["circuits"])
        self.assertTrue(any("not estimated" in w for w in r["warnings"]))
        self.assertFalse(any("circuit" in x for x in r["reasons"]))

    def test_stale_price_no_estimate(self):
        r = self.run1(order(self.b5, target=105.5), {self.b5: quote(100.0, 100.0, fresh=False)})
        self.assertIsNone(r["circuits"])
        self.assertTrue(any("circuit limits unknown" in w for w in r["warnings"]))

    def test_upstox_limits_override(self):
        q = quote(100.0, 100.0, upper_circuit=106.0, lower_circuit=94.0, source="upstox")
        r = self.run1(order(self.b5, target=105.5), {self.b5: q})
        self.assertEqual(r["circuits"], {"upper": 106.0, "lower": 94.0, "source": "upstox"})
        self.assertFalse(any("estimated" in x for x in r["reasons"] + r["warnings"] + r["info"]))
        self.assertEqual(r["verdict"], "PASS", r["reasons"])


if __name__ == "__main__":
    unittest.main()
