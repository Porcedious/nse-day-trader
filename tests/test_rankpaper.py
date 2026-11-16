import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import rankpaper as RP  # noqa: E402


class Cohort(unittest.TestCase):
    def test_flat_prices_lose_the_charges(self):
        r = RP.cohort_net_return([(100.0, 100.0)] * 10)
        self.assertLess(r, 0)
        self.assertGreater(r, -0.02)

    def test_a_ten_percent_rise_nets_less_than_ten_percent(self):
        r = RP.cohort_net_return([(100.0, 110.0)] * 10)
        self.assertLess(r, 0.10)
        self.assertGreater(r, 0.08)

    def test_empty_is_none(self):
        self.assertIsNone(RP.cohort_net_return([]))

    def test_t_needs_two_values(self):
        self.assertIsNone(RP._t([0.01]))
        self.assertIsNotNone(RP._t([0.01, 0.02, 0.03]))


if __name__ == "__main__":
    unittest.main()
