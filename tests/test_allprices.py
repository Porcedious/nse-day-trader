"""The no-cap "All prices" list: news per pick, the any-price records and texts, grading kind (offline)."""

import datetime
import unittest

import helpers  # noqa: F401  (paths, offline)

import cloud as CL
import grade as G
import news as N
import under100 as U

T = datetime.datetime(2026, 10, 30, 13, 30)


def pick(sym, close, shares=2):
    return {"symbol": sym, "close": close, "shares": shares, "per_position": 5000.0, "patterns": [["high52_breakout", 0]],
            "composite_rank": 5, "composite_of": 482, "median_value_cr": 40.0, "change_6m": 0.3, "stop": close * 0.95,
            "risk_to_stop_rs": 100.0}


class News(unittest.TestCase):
    def test_attach_news(self):
        items = [{"time": T, "source": "Livemint", "kind": "headline", "title": "Laurus Labs share price at record high "
                  "after Q2 results", "link": "https://x", "tags": ["results"], "important": False}] * 6
        picks = [pick("LAURUSLABS", 2405.5), pick("COFORGE", 2045.0)]
        errors = U.attach_news(picks, fetch=lambda syms, hours: ({"LAURUSLABS": items}, ["Google News for X: 503"]))
        self.assertEqual(errors, ["Google News for X: 503"])
        n = picks[0]["news"]
        self.assertEqual((len(n), picks[0]["news_count"]), (U.NEWS_PER_PICK, 6))
        self.assertEqual((n[0]["time"], n[0]["tone"], n[0]["tags"]), ("2026-10-30 13:30", 1, ["results"]))
        self.assertEqual((picks[1]["news"], picks[1]["news_count"]), ([], 0))

    def test_band_is_not_the_company(self):
        keep = N.headline_filter("ETERNAL", "Eternal Limited", set())
        self.assertFalse(keep("FILTH IS ETERNAL's van was stolen from Capitol Hill area")[0])
        self.assertTrue(keep("Eternal shares jump 5% after Blinkit orders rise")[0])
        keep = N.headline_filter("RELIANCE", "Reliance Industries Limited", set())
        self.assertTrue(keep("RELIANCE hits record high")[0])           # the ticker alone, not inside capitals


class AnyPrice(unittest.TestCase):
    def test_records_and_texts(self):
        dist = {"high52_breakout": {"60": {"held": {"events": 9016, "positive_share": 0.58, "return_median": 0.03,
                                                    "return_p10": -0.18, "return_worst": -0.77, "return_best": 8.23}}}}
        r = pick("ANANDRATHI", 2252.0)
        U.plain(r, dist, None, {}, "2026-10-30", None)
        self.assertIn("500 most traded", r["record"]["what"])
        self.assertIn("among the shares checked", r["plain_why"][-1])          # not "cheap shares"
        exp16 = {"fallback_all500": {"R1": {"portfolio_held": {"cagr": 0.236, "max_dd": -0.382, "bench_cagr": 0.11,
                                                               "bench_max_dd": -0.363}}}}
        r = dict(pick("DIVISLAB", 9780.0, shares=0), patterns=[])
        U.plain(r, {}, exp16, {}, "2026-10-30", None)
        self.assertEqual((r["record"]["kind"], r["record"]["per_year"]), ("score", 0.236))
        self.assertTrue(r["plain_risks"][0].startswith("One share costs Rs 9,780.00, more than the Rs 5,000"))

    def test_grading_and_folders(self):
        self.assertEqual(G.horizons({"kind": "allprices"}), ["5d", "20d"])
        self.assertIn("allprices", G.KINDS)
        self.assertNotEqual(U.out_dir(None), U.out_dir(150))

    def test_status_section(self):
        allp = {"as_of": "2026-10-30", "picks": [dict(pick("ZYDUSLIFE", 1245.5), plain_why=["Closed at its highest price "
                "in a year today."], plain_risks=["Results due on Wed 04 Nov (NSE event calendar). Prices can jump."],
                news=[{"title": "Zydus Lifesciences surges 5%"}])]}
        import os
        import tempfile
        old, CL.STATUS = CL.STATUS, os.path.join(tempfile.mkdtemp(), "STATUS.md")
        try:
            with open(CL.status_md("evening", T, allp=allp), encoding="utf-8") as fh:
                text = fh.read()
        finally:
            CL.STATUS = old
        self.assertIn("## All prices", text)
        self.assertIn("**ZYDUSLIFE**", text)
        self.assertIn("Results due on Wed 04 Nov", text)
        self.assertIn("Latest news: Zydus Lifesciences surges 5%", text)


if __name__ == "__main__":
    unittest.main()
