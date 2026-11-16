import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import p1b as P  # noqa: E402


class Maths(unittest.TestCase):
    def test_solve_hand_case(self):
        x = P.solve([[2.0, 1.0], [1.0, 3.0]], [5.0, 10.0])                  # 2x+y=5, x+3y=10 -> x=1, y=3
        self.assertAlmostEqual(x[0], 1.0)
        self.assertAlmostEqual(x[1], 3.0)

    def test_solve_needs_pivoting(self):
        x = P.solve([[0.0, 1.0], [1.0, 1.0]], [2.0, 3.0])                   # y=2, x=1
        self.assertAlmostEqual(x[0], 1.0)
        self.assertAlmostEqual(x[1], 2.0)

    def test_ols_recovers_a_line(self):
        rows = [[1.0, float(x)] for x in range(10)]
        ys = [3.0 + 2.0 * x for x in range(10)]
        b = P.ols(rows, ys)
        self.assertAlmostEqual(b[0], 3.0, places=6)
        self.assertAlmostEqual(b[1], 2.0, places=6)

    def test_pinball_is_zero_at_the_truth_and_asymmetric(self):
        self.assertEqual(P.pinball(0.0, [0.0] * 4), 0.0)
        self.assertGreater(P.pinball(1.0, [0.0] * 4), 0.0)
        self.assertAlmostEqual(P.pinball(1.0, [0.0, 0.0, 0.0, 0.0]), (0.05 + 0.25 + 0.75 + 0.95) / 4)


if __name__ == "__main__":
    unittest.main()
