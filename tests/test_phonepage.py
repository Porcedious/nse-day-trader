"""tools/phonepage.py: the read-only phone page (offline)."""

import datetime
import os
import tempfile
import unittest

import helpers  # noqa: F401  (paths, offline)

import phonepage as PP


class Page(unittest.TestCase):
    def setUp(self):
        self.old = PP.PAGE
        PP.PAGE = os.path.join(tempfile.mkdtemp(), "index.html")

    def tearDown(self):
        PP.PAGE = self.old

    def test_sections_and_escaping(self):
        nm = {"verdict": "WAIT", "why": "Trend <OUT>", "checked_ist": "2026-10-30 08:50", "note": "n",
              "trend": {"detail": "below"}, "mood": {"rss": {"count": 1, "good": 0, "bad": 1, "themes": {"oil": 1},
                                                             "headlines": [{"time": "2026-10-30 08:10", "source": "ET",
                                                                            "title": "Crude <jumps>", "link": "https://x"}]}},
              "global": [{"name": "S&P 500", "pct": -0.3}], "results_today": ["RELIANCE"]}
        html = PP.invest(nm)
        self.assertIn("verdict bad'>WAIT", html)
        self.assertIn("Trend &lt;OUT&gt;", html)                    # page text is escaped
        self.assertIn("S&amp;P 500 -0.3%", html)
        self.assertIn("Results today:</b> RELIANCE", html)
        self.assertIn("No holdings recorded", PP.holdings(None, {"holdings": [{"status": "sold"}]}))

    def test_rebuilds_only_on_real_change(self):
        t = datetime.datetime(2026, 10, 30, 9, 0)
        self.assertEqual(PP.build(t), PP.PAGE)
        self.assertIsNone(PP.build(t + datetime.timedelta(minutes=30)))      # only the time changed: no rebuild
        with open(PP.PAGE, encoding="utf-8") as fh:
            page = fh.read()
        self.assertIn("noindex", page)
        self.assertIn("30 Oct 09:00", page)


class ForecastVsActual(unittest.TestCase):
    def test_calls(self):
        import cloud as CL
        row = lambda sym, p, up, first=True: {"symbol": sym, "group": "panel", "made": "09:20", "price": 100.0,
                                             "end": 101.0 if up else 99.0, "up": up, "median": 100.0,
                                             "band50": [99.5, 100.5], "band90": [98.0, 102.0], "in50": False,
                                             "in90": True, "p": {"history": p}, "first_run": first}
        g = {"rows": [row("A", 0.60, 1), row("B", 0.40, 1), row("C", 0.50, 0), row("D", 0.70, 1, first=False)]}
        out = CL.forecast_vs_actual(g)
        self.assertEqual([(x["symbol"], x["call"], x["right"]) for x in out],
                         [("A", "up", True), ("B", "down", False), ("C", None, None)])     # first run only
        self.assertAlmostEqual(out[0]["move"], 0.01)
        self.assertEqual(len(CL.forecast_vs_actual(g, first_only=False)), 4)


if __name__ == "__main__":
    unittest.main()
