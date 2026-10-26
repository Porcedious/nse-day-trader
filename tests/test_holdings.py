"""ndt/journal.py holdings and tools/holdings.py valuation, tax estimate and rule flags (offline, temp journal)."""

import datetime
import os
import tempfile
import unittest

import helpers  # noqa: F401  (paths, offline)
from ndt import costs, journal
from ndt.util import NDTError

import holdings as HO


class Journal(unittest.TestCase):
    def setUp(self):
        self.old = (journal.DB, journal.HOLDINGS)
        d = tempfile.mkdtemp()
        journal.DB = os.path.join(d, "j.db")
        journal.HOLDINGS = os.path.join(d, "holdings.json")

    def tearDown(self):
        journal.DB, journal.HOLDINGS = self.old

    def test_add_sell_remove(self):
        a = journal.add_holding(symbol="reliance", buy_date="2026-10-20", qty=8, buy_price=1190.5)
        b = journal.add_holding(symbol="TCS", buy_date="2026-10-21", qty=3, buy_price=3050)
        journal.update_holding(a, status="sold", sold_date="2026-11-02", sold_price=1250)
        journal.update_holding(b, status="removed")
        rows = journal.holdings()
        self.assertEqual([(r["symbol"], r["status"]) for r in rows], [("RELIANCE", "sold")])

    def test_validation(self):
        with self.assertRaises(NDTError):
            journal.add_holding(symbol="X", buy_date="20-10-2026", qty=1, buy_price=10)
        with self.assertRaises(NDTError):
            journal.add_holding(symbol="X", buy_date="2026-10-20", qty=0, buy_price=10)
        a = journal.add_holding(symbol="X", buy_date="2026-10-20", qty=1, buy_price=10)
        with self.assertRaises(NDTError):
            journal.update_holding(a, status="sold", sold_price=11)          # a sale needs its date

    def test_refresh_values_and_tax(self):
        journal.add_holding(symbol="AAA", buy_date="2026-01-01", qty=10, buy_price=100.0)
        journal.add_holding(symbol="BBB", buy_date="2024-01-01", qty=10, buy_price=100.0)
        saved = (HO.latest_closes, HO.rank_latest, HO.market_trend, HO.H.panel_cached, HO.OUT)
        HO.latest_closes = lambda: {"AAA": (120.0, "2026-10-23"), "BBB": (150.0, "2026-10-23")}
        HO.rank_latest = lambda: None
        HO.market_trend = lambda: (True, "2026-10-23")
        HO.H.panel_cached = lambda first=None: type("P", (), {"series": {}, "dates": []})()
        HO.OUT = os.path.join(tempfile.mkdtemp(), "h.json")
        try:
            doc = HO.refresh()
        finally:
            HO.latest_closes, HO.rank_latest, HO.market_trend, HO.H.panel_cached, HO.OUT = saved
        a = [h for h in doc["holdings"] if h["symbol"] == "AAA"][0]
        b = [h for h in doc["holdings"] if h["symbol"] == "BBB"][0]
        buy = costs.delivery_order(1000.0, "buy")
        sell = costs.delivery_order(1200.0, "sell")
        self.assertAlmostEqual(a["pnl_after_charges"], round(1200 - sell - 1000 - buy, 2), places=2)
        self.assertEqual(a["term"], "short")
        self.assertAlmostEqual(a["tax_estimate"], round(a["pnl_after_charges"] * 0.20, 2), places=1)
        self.assertEqual(b["term"], "long")
        self.assertEqual(b["tax_estimate"], 0.0)                         # under the Rs 1.25 lakh LTCG exemption


class Flags(unittest.TestCase):
    def test_flags(self):
        rank = ("M2", "2026-09-30", {"TOP": 0.95, "LOW": 0.10}, False)
        up = {"above_200d": True, "from_52w_high": -0.05}
        down = {"above_200d": False, "from_52w_high": -0.40}
        self.assertEqual(HO.flag("TOP", False, rank, up, True)[0], "BUY MORE")
        self.assertEqual(HO.flag("TOP", False, rank, up, False)[0], "HOLD")      # market trend rule OUT
        self.assertEqual(HO.flag("LOW", False, rank, up, True)[0], "REVIEW")
        self.assertEqual(HO.flag("ZZZ", False, rank, down, True)[0], "REVIEW")
        self.assertEqual(HO.flag("NIFTYBEES", True, rank, None, False)[0], "HOLD")
        self.assertIn("model unproven", " ".join(HO.flag("TOP", False, rank, up, True)[1]))


if __name__ == "__main__":
    unittest.main()
