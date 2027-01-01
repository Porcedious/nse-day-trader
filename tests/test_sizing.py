import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: F401,E402  (paths, offline)
from ndt import sizing  # noqa: E402


def pred(sym, p, price=100.0, call="no buy", group="panel", up=0.01):
    """up = the model's own price guess as a fraction above the price (0.01 = guess 1% up)."""
    return {"symbol": sym, "price": price, "p_profit_adj": p, "call": call, "group": group, "median": round(price * (1 + up), 2),
            "members": {"hist250": 0.55, "morn250": 0.45, "kronos": 0.6}}


STRICT = {"plan": {"min_edge": 0.003}}      # the profit rule; the live default is the looser paper "learning mode"


class Sizing(unittest.TestCase):
    def test_more_confidence_gets_more_shares_and_totals_stay_in_budget(self):
        preds = [pred("A", 0.52), pred("B", 0.47), pred("C", 0.46)]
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

    def test_guess_down_or_flat_or_under_charges_means_no_buy(self):
        for up in (-0.003, 0.0, 0.002):                         # down, flat, up but less than the ~0.26% charges
            picks, info = sizing.size_picks([pred("A", 0.60, up=up)], 0.8, 25000, STRICT)
            self.assertEqual(picks, [], up)
            self.assertIn("A", info["skipped"])
        picks, _ = sizing.size_picks([pred("A", 0.60, up=0.004)], 0.8, 25000, STRICT)         # up 0.4%: clears the charges
        self.assertEqual([p["symbol"] for p in picks], ["A"])

    def test_learning_mode_buys_flat_guesses_but_not_clearly_down_ones(self):
        picks, _ = sizing.size_picks([pred("A", 0.50, up=0.0), pred("B", 0.50, up=-0.01)], 0.8, 25000)
        self.assertEqual([p["symbol"] for p in picks], ["A"])

    def test_a_good_guess_with_a_low_chance_is_also_no_buy(self):
        picks, _ = sizing.size_picks([pred("A", 0.40, up=0.01)], 0.8, 25000)
        self.assertEqual(picks, [])

    def test_same_share_is_skipped_after_two_days_in_a_row_unless_clearly_stronger(self):
        weak = [pred("A", 0.48, up=0.004), pred("B", 0.47, up=0.004)]
        picks, _ = sizing.size_picks(weak, 0.8, 25000, streaks={"A": 2})
        self.assertEqual([p["symbol"] for p in picks], ["B"])
        strong = [pred("A", 0.58, up=0.01)]
        picks, _ = sizing.size_picks(strong, 0.8, 25000, streaks={"A": 3, "C": 1})
        self.assertEqual([p["symbol"] for p in picks], ["A"])

    def test_thin_shares_are_skipped_when_the_list_says_so(self):
        picks, info = sizing.size_picks([pred("A", 0.50), pred("B", 0.50)], 0.8, 25000, liquidity={"A": 2.0, "B": 9.0})
        self.assertEqual([p["symbol"] for p in picks], ["B"])
        self.assertEqual(info["skipped"]["A"], "too thinly traded")

    def test_loss_guard_scales_the_plan_down(self):
        cfg = {"max_daily_loss_inr": 100}
        picks, info = sizing.size_picks([pred("A", 0.60, price=50.0)], 0.0, 25000, cfg)
        self.assertLessEqual(sum(p["amount"] for p in picks) * 0.03, 100 + 50 * 0.03)
        self.assertIn("loss_guard", info)

    def test_random_control_is_repeatable_and_skips_market_etfs(self):
        preds = [pred(c, 0.4) for c in "ABCDEFGH"] + [pred("ETF", 0.4, group="market")]
        a = sizing.random_control(preds, 3, "2026-12-18")
        b = sizing.random_control(preds, 3, "2026-12-18")
        self.assertEqual([p["symbol"] for p in a], [p["symbol"] for p in b])
        self.assertEqual(len(a), 3)
        self.assertNotIn("ETF", [p["symbol"] for p in a])

    def test_run_lengths_counts_days_in_a_row_back_from_yesterday(self):
        import plan
        self.assertEqual(plan.run_lengths([{"A", "B"}, {"A"}, {"A", "C"}]), {"A": 3, "C": 1})
        self.assertEqual(plan.run_lengths([{"A"}, {"B"}, {"A"}]), {"A": 1})
        self.assertEqual(plan.run_lengths([]), {})


if __name__ == "__main__":
    unittest.main()
