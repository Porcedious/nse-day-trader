"""ndt/drivers.py, ndt/gdelt.py parsing and tools/note.py risk/markdown logic (offline)."""

import datetime
import json
import unittest

import helpers  # noqa: F401  (paths, offline)
from ndt import drivers as D
from ndt import gdelt as G

import note as N


class Drivers(unittest.TestCase):
    def test_tags_and_exposure(self):
        self.assertIn("oil_mideast", D.tag("Brent jumps as Iran threatens Hormuz"))
        self.assertIn("us_rates_dollar_fii", D.tag("FPIs pull out Rs 20,000 crore as Fed signals hike"))
        self.assertEqual(D.tag("Company appoints new auditor"), [])
        self.assertIn("china", D.exposure("Metals & Mining"))
        self.assertEqual(D.exposure("Unknown"), {})

    def test_lists_parse(self):
        csv_text = b"Company Name,Industry,Symbol,Series,ISIN Code\nSuzlon Energy Ltd.,Capital Goods,SUZLON,EQ,INE040H01021\n"
        out = D.industries(fetch=lambda u: csv_text)
        self.assertEqual(out["SUZLON"]["industry"], "Capital Goods")


class Gdelt(unittest.TestCase):
    def test_articles_parse(self):
        body = json.dumps({"articles": [{"seendate": "20260319T060000Z", "domain": "hindustantimes.com",
                                         "title": "Sensex falls 1,900 pts", "url": "https://x", "language": "English",
                                         "sourcecountry": "India"}]}).encode()
        out = G.articles("x", datetime.datetime(2001, 1, 1), datetime.datetime(2001, 1, 2), fetch=lambda u: body)
        self.assertEqual(out[0]["time"], "2026-03-19 06:00")
        self.assertEqual(out[0]["title"], "Sensex falls 1,900 pts")


class Note(unittest.TestCase):
    def test_risks_and_markdown(self):
        price = {"date": "2026-10-23", "close": 37.4, "high_52w": 60.0, "low_52w": 36.0, "change_6m": -0.3,
                 "volatility_60d": 0.5, "median_value_cr": 3.0, "funnel_pass": True, "funnel_fails": [],
                 "source": "NSE"}
        pats = [{"pattern": "double_top", "sessions_ago": 2, "bearish": True,
                 "record_2019_on": {"60": {"beat_universe": 0.39, "return_worst": -0.6, "return_p10": -0.3,
                                           "excess_median": -0.02}}}]
        r = N.risks(price, pats, ["surveillance: on ASM"])
        text = " ".join(r)
        self.assertIn("under Rs 50", text)
        self.assertIn("volatile", text)
        self.assertIn("thin trading", text)
        self.assertIn("warning pattern", text)
        doc = {"symbol": "X", "company": None, "created_at": "t", "price": price, "patterns": pats,
               "model": {"note": "n/a"}, "news": {"filings": [], "headlines": []},
               "sector": {"industry": "n/a", "label": "rule of thumb", "drivers": {}, "headlines": {}},
               "market": {"trend_rule": "OUT", "from_high": -0.1, "as_of": "d"}, "risks": r}
        self.assertIn("## Risks", N.markdown(doc))


if __name__ == "__main__":
    unittest.main()
