"""tools/hourly.py alert logic (offline, synthetic holdings, prices and panel)."""

import datetime
import unittest

import helpers  # noqa: F401  (paths, offline)

import hourly as HR
from test_lab import make_panel


class Alerts(unittest.TestCase):
    def setUp(self):
        self.panel = make_panel({"AAA": [100.0] * 40, "BBB": [50.0] * 40, "CCC": [80.0] * 40})
        self.doc = {"holdings": [
            {"symbol": "AAA", "status": "open", "qty": 10, "buy_price": 95.0, "close": 100.0, "close_date": "d",
             "flag": "HOLD", "reasons": ["model n/a"]},
            {"symbol": "BBB", "status": "open", "qty": 10, "buy_price": 45.0, "close": 50.0, "close_date": "d",
             "flag": "REVIEW", "reasons": ["below its 200-day average"]},
            {"symbol": "CCC", "status": "open", "qty": 10, "buy_price": 70.0, "close": 80.0, "close_date": "d",
             "flag": "HOLD", "reasons": ["fine"]}]}
        self.now = datetime.datetime(2026, 10, 26, 11, 0)

    def test_items(self):
        prices = {"AAA": {"price": 88.0, "prev_close": 100.0, "source": "yahoo", "time_ist": "t"},   # under stop, -12%
                  "CCC": {"price": 81.0, "prev_close": 80.0, "source": "yahoo", "time_ist": "t"}}
        items, value, pnl = HR.holdings_items(self.doc, prices, self.panel, False, self.now)
        by = {}
        for x in items:
            by.setdefault(x["symbol"], []).append(x["action"])
        self.assertIn("Below its exit idea", by["AAA"])
        self.assertIn("Big move today", by["AAA"])
        self.assertEqual(by["BBB"], ["Rules say: review"])
        self.assertEqual(by["CCC"], ["Hold: nothing new"])
        self.assertAlmostEqual(value, 880 + 500 + 810)
        self.assertTrue(all(x["priority"] == 1 for x in items if x["symbol"] in ("AAA", "BBB")))

    def test_ipo_items(self):
        import json
        import os
        import tempfile
        from ndt import util
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, "ipo"))
        with open(os.path.join(d, "ipo", "upcoming.json"), "w") as fh:
            json.dump({"issues": [{"symbol": "X", "open": "2026-10-24", "close": "2026-10-26", "headline": "h"},
                                  {"symbol": "Y", "open": "2026-10-27", "close": "2026-10-29", "headline": "h"},
                                  {"symbol": "Z", "open": "2026-11-05", "close": "2026-11-07", "headline": "h"}]}, fh)
        old = HR.data_path
        HR.data_path = lambda *p: os.path.join(d, *p)
        try:
            items = HR.ipo_items("2026-10-26")
        finally:
            HR.data_path = old
        self.assertEqual([(x["symbol"], x["action"]) for x in items],
                         [("X", "IPO closes today"), ("Y", "IPO opens 2026-10-27")])


if __name__ == "__main__":
    unittest.main()
