"""tools/falls.py swing/episode logic and tools/conditions.py tagging and forward-return evidence (offline)."""

import unittest

import helpers  # noqa: F401  (paths, offline)

import conditions as CO
import falls as F


class Falls(unittest.TestCase):
    def test_swings_and_merge(self):
        # 100 -> 80 (-20%), rally to 90 (below the peak), down to 70, recover to 110, dip 5% (ignored)
        pts = [100, 95, 88, 80, 85, 90, 84, 75, 70, 80, 95, 105, 110, 104.5, 112]
        eps = F.episodes(pts, 0.10)
        self.assertEqual(eps, [(0, 8)])                  # one fall, peak 100 -> trough 70
        self.assertAlmostEqual(pts[8] / pts[0] - 1, -0.30)

    def test_new_high_splits_falls(self):
        pts = [100, 85, 105, 120, 100, 125]
        self.assertEqual(F.episodes(pts, 0.10), [(0, 1), (3, 4)])

    def test_ongoing_fall_is_reported(self):
        pts = [100, 110, 95, 92]
        self.assertEqual(F.episodes(pts, 0.10), [(1, 3)])


class Conditions(unittest.TestCase):
    def test_categories(self):
        self.assertIn("rbi_rates", CO.categories("RBI keeps repo rate unchanged"))
        self.assertIn("fii_flows", CO.categories("FPIs pull out Rs 20,000 crore in October"))
        self.assertIn("oil", CO.categories("Brent crude jumps 4% on supply fears"))
        self.assertEqual(CO.categories("Company names new chief marketing officer"), [])

    def test_forward_and_evidence(self):
        rows = [{"date": "2020-%02d-01" % m, "niftybees": 100.0 + m} for m in range(1, 13)] + \
               [{"date": "2021-%02d-01" % m, "niftybees": 120.0 + m} for m in range(1, 13)]
        fwd = CO.forward(rows, 12)
        self.assertAlmostEqual(fwd[0], 121.0 / 101.0 - 1)
        self.assertIsNone(fwd[-1])
        ev = CO.evidence(rows, fwd, lambda r: True)
        self.assertEqual(ev["months"], 12)
        self.assertEqual(ev["years"], 1)
        self.assertEqual(ev["share_negative"], 0.0)

    def test_percentile(self):
        self.assertEqual(CO.percentile([1, 2, 3, 4], 2), 0.5)
        self.assertIsNone(CO.percentile([], 2))


if __name__ == "__main__":
    unittest.main()
