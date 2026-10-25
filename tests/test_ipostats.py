"""tools/ipostats.py (EXP-17) parsing and statistics (offline)."""

import unittest

import helpers  # noqa: F401  (paths, offline)

import ipostats as IS


class Parse(unittest.TestCase):
    def test_bids_and_past_issues(self):
        doc = {"bidDetails": [{"srNo": "1", "category": "Qualified Institutional Buyers(QIBs)", "noOfTime": "208.5"},
                              {"srNo": "1(a)", "category": "FIIs", "noOfTime": ""},
                              {"srNo": "2", "category": "Non Institutional Investors", "noOfTime": "124.2"},
                              {"srNo": "3", "category": "Retail Individual Investors(RIIs)", "noOfTime": "21.5"},
                              {"srNo": None, "category": "Total", "noOfTime": "96.9"}]}
        self.assertEqual(IS.bids(doc), {"qib": 208.5, "nii": 124.2, "retail": 21.5, "total": 96.9})
        rows = [{"symbol": "ZETWERK", "securityType": "EQ", "issuePrice": "   151", "listingDate": "23-OCT-2026",
                 "ipoEndDate": "19-OCT-2026"},
                {"symbol": "SMEX", "securityType": "SME", "issuePrice": "50", "listingDate": "23-OCT-2026"},
                {"symbol": "OLD", "securityType": "EQ", "issuePrice": "10", "listingDate": "01-JAN-2010"}]
        out = IS.past_issues(fetch=lambda path: rows)
        self.assertEqual([r["symbol"] for r in out], ["ZETWERK"])
        self.assertEqual(out[0]["issue_price"], 151.0)


class Stats(unittest.TestCase):
    def test_spearman_and_base_rates(self):
        xs = list(range(30))
        rho, t, n = IS.spearman_t(xs, [x * 2 for x in xs])
        self.assertAlmostEqual(rho, 1.0)
        rho, t, n = IS.spearman_t(xs, [-x for x in xs])
        self.assertAlmostEqual(rho, -1.0)
        rows = [{"listing_close_gain": 0.2, "ret_1y": -0.5, "excess_1y": -0.6, "excess_6m": -0.1},
                {"listing_close_gain": -0.1, "ret_1y": 0.3, "excess_1y": 0.2, "excess_6m": 0.1}]
        b = IS.base_rates(rows)
        self.assertEqual(b["listed_above_issue"], 0.5)
        self.assertEqual(b["above_issue_after_1y"], 0.5)       # 1.2 x 0.5 = 0.6 < 1; 0.9 x 1.3 = 1.17 > 1
        self.assertEqual(b["beat_nifty_1y"], 0.5)


if __name__ == "__main__":
    unittest.main()
