import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import p2kronos as P2  # noqa: E402


def fake(n_days, kronos_p):
    """n_days sessions of 4 cases each; half end up. truth holds the 15:15 price; kronos ends cluster at kronos_p."""
    cs, truth, preds = [], {}, {}
    for d in range(n_days):
        day = "2026-01-%02d" % (d + 1) if d < 28 else "2026-02-%02d" % (d - 27)
        for j in range(4):
            cid = "S%d|%s|09:20" % (j, day)
            up = j % 2
            cs.append({"id": cid, "day": day, "price": 100.0})
            truth[cid] = {"end": 101.0 if up else 99.0,
                          "history": {"p": 0.5, "band50": [99.0, 101.0], "band90": [98.0, 102.0], "qty": 50}}
            ups = int(round(kronos_p * 20))
            preds[cid] = [101.0] * ups + [99.0] * (20 - ups)
    return cs, truth, preds


class P2Grading(unittest.TestCase):
    def test_pick_and_confirm_use_different_sessions(self):
        cs, truth, preds = fake(40, 0.5)
        old = P2.FIRST_HALF_DAYS
        P2.FIRST_HALF_DAYS = 20
        try:
            r = P2.score_cell(cs, truth, preds)
        finally:
            P2.FIRST_HALF_DAYS = old
        self.assertEqual(r["pick"]["days"], 20)
        self.assertEqual(r["confirm"]["days"], 20)

    def test_the_cell_with_the_lower_pick_brier_is_picked(self):
        good = {"pick": {"brier_kronos": 0.24}, "confirm": None}
        bad = {"pick": {"brier_kronos": 0.30}, "confirm": None}
        self.assertEqual(P2.pick_cell({"a": bad, "b": good}), "b")
        self.assertIsNone(P2.pick_cell({"a": {"pick": None, "confirm": None}}))

    def test_pass_needs_t_and_both_halves(self):
        ok = {"t_over_days": 2.5, "first_half_gain": 0.01, "second_half_gain": 0.02}
        self.assertTrue(P2.passed(ok))
        self.assertFalse(P2.passed(dict(ok, second_half_gain=-0.001)))
        self.assertFalse(P2.passed(dict(ok, t_over_days=1.9)))
        self.assertFalse(P2.passed(None))

    def test_a_coin_like_kronos_does_not_pass(self):
        cs, truth, preds = fake(40, 0.5)
        r = P2.score_cell(cs, truth, preds)
        self.assertFalse(P2.passed(r["confirm"]))


if __name__ == "__main__":
    unittest.main()
