import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: F401,E402  (paths, offline)
from ndt import sizing  # noqa: E402


def pred(sym, p, price=100.0, call="no buy", group="panel"):
    return {"symbol": sym, "price": price, "p_profit_adj": p, "call": call, "group": group,
            "members": {"hist250": 0.55, "morn250": 0.45, "kronos": 0.6}}


class Sizing(unittest.TestCase):
    def test_more_confidence_gets_more_shares_and_totals_stay_in_budget(self):
        preds = [pred("A", 0.48), pred("B", 0.42), pred("C", 0.40)]
        picks, info = sizing.size_picks(preds, 0.8, 25000)
        by = {p["symbol"]: p for p in picks}
        self.assertGreater(by["A"]["units"], by["B"]["units"])
        self.assertLessEqual(sum(p["amount"] for p in picks), info["deploy_rupees"] + 1e-6)
        self.assertLessEqual(max(p["amount"] for p in picks), 25000 * 0.20 + 1e-6)

    def test_no_trade_below_the_floor(self):
        picks, info = sizing.size_picks([pred("A", 0.35), pred("B", 0.30)], 0.8, 25000)
        self.assertEqual(picks, [])
        self.assertEqual(info["best_symbol"], "A")

    def test_less_trust_in_the_coin_deploys_more_but_never_over_the_cap(self):
        s = sizing.settings()
        self.assertLess(sizing.deploy_fraction(0.9, s), sizing.deploy_fraction(0.5, s))
        self.assertLessEqual(sizing.deploy_fraction(0.0, s), s["max_deploy"])

    def test_buy_calls_win_over_tests_and_market_etfs_are_skipped(self):
        preds = [pred("A", 0.60, call="buy"), pred("B", 0.48), pred("ETF", 0.9, group="market")]
        picks, info = sizing.size_picks(preds, 0.5, 25000)
        self.assertEqual([p["symbol"] for p in picks], ["A"])
        self.assertEqual(info["tier"], "BUY")

    def test_tiny_orders_are_dropped_and_units_are_whole_shares(self):
        picks, _ = sizing.size_picks([pred("A", 0.48, price=9000.0)], 0.8, 25000)
        self.assertTrue(all(isinstance(p["units"], int) and p["units"] >= 1 for p in picks))


if __name__ == "__main__":
    unittest.main()
