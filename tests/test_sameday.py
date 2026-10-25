"""tools/sameday.py summary logic (offline, synthetic moves)."""

import unittest

import helpers  # noqa: F401  (paths, offline)

import sameday as SD


class Summary(unittest.TestCase):
    def test_win_rates_and_streaks(self):
        cost = 0.003
        moves = {"A": {"first": [0.01] * 60 + [-0.01] * 40, "second": [0.01] * 40 + [-0.01] * 60},
                 "B": {"first": [0.002] * 100, "second": [0.002] * 100}}       # always up, but below the charges
        rows, s = SD.summarise(moves, cost)
        self.assertAlmostEqual(rows["A"]["win_first_half"], 0.6)
        self.assertAlmostEqual(rows["A"]["win_second_half"], 0.4)
        self.assertEqual(rows["B"]["win_after_charges"], 0.0)                 # a few rupees up = a loss after charges
        self.assertEqual(rows["B"]["win_before_charges"], 1.0)
        self.assertEqual(s["streaks"][0]["symbol"], "A")
        self.assertEqual(s["shares_60pct_second_half"], 0)

    def test_cost_fraction(self):
        self.assertTrue(0.002 < SD.cost_fraction(5000) < 0.004)


if __name__ == "__main__":
    unittest.main()
