import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import league as LG  # noqa: E402


def row(day, model_ps, net):
    p = {"coin": 0.5}
    p.update(model_ps)
    return {"day": day, "p": p, "net": net}


class League(unittest.TestCase):
    def test_a_model_only_takes_calls_at_or_above_the_threshold(self):
        rows = [row("2026-01-01", {"history": 0.60}, 100.0),      # taken (>= 0.55)
                row("2026-01-01", {"history": 0.50}, -500.0)]     # not taken
        view = {"folder": "x", "models": ("coin", "history"), "title": "t"}
        LG._rows = lambda folder: rows  # noqa: SLF001
        try:
            s = LG.standings(view)
        finally:
            del LG._rows
        hist = next(r for r in s["table"] if r["model"] == "history")
        self.assertEqual(hist["trades_taken"], 1)
        self.assertAlmostEqual(hist["capital"], LG.START_CAPITAL + 100.0)
        coin = next(r for r in s["table"] if r["model"] == "coin")
        self.assertEqual(coin["trades_taken"], 0)
        self.assertAlmostEqual(coin["capital"], LG.START_CAPITAL)

    def test_a_losing_day_is_punished_harder_than_an_equal_win_rewards(self):
        win = [row("2026-01-01", {"history": 0.60}, 100.0)]
        loss = [row("2026-01-01", {"history": 0.60}, -100.0)]
        view = {"folder": "x", "models": ("coin", "history"), "title": "t"}
        LG._rows = lambda folder, _r=win: _r  # noqa: SLF001
        try:
            s_win = LG.standings(view)
        finally:
            del LG._rows
        LG._rows = lambda folder, _r=loss: _r  # noqa: SLF001
        try:
            s_loss = LG.standings(view)
        finally:
            del LG._rows
        gain = next(r for r in s_win["table"] if r["model"] == "history")["pnl"]
        drop = next(r for r in s_loss["table"] if r["model"] == "history")["pnl"]
        self.assertAlmostEqual(gain, 100.0)
        self.assertAlmostEqual(drop, -100.0 * LG.PUNISH)

    def test_a_model_that_hits_zero_capital_stops_taking_new_trades(self):
        rows = [row("2026-01-0%d" % d, {"history": 0.60}, -30000.0) for d in range(1, 3)]
        view = {"folder": "x", "models": ("coin", "history"), "title": "t"}
        LG._rows = lambda folder, _r=rows: _r  # noqa: SLF001
        try:
            s = LG.standings(view)
        finally:
            del LG._rows
        hist = next(r for r in s["table"] if r["model"] == "history")
        self.assertEqual(hist["trades_taken"], 1)                 # the second day's call was never taken
        self.assertEqual(hist["stopped_on"], "2026-01-01")        # the first harsh loss already wipes it out
        self.assertLess(hist["capital"], 0.0)                     # the punishment is not floored at zero

    def test_weights_sum_to_one_and_favour_the_better_model(self):
        rows = [row("2026-01-01", {"history": 0.60, "kronos": 0.60}, 100.0)] + \
               [row("2026-01-01", {"history": 0.60, "kronos": 0.60}, -50.0)]
        # history takes both rows (same model p here for simplicity); check weight math directly instead
        taken = {"history": {"scored_pnl": 500.0}, "kronos": {"scored_pnl": -500.0}}
        w = LG._hedge_weights(["history", "kronos"], taken)  # noqa: SLF001
        self.assertAlmostEqual(sum(w.values()), 1.0, places=6)
        self.assertGreater(w["history"], w["kronos"])


if __name__ == "__main__":
    unittest.main()
