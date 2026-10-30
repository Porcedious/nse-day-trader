"""tools/newsmood.py: the invest-today verdict, the morning headlines, GDELT tone parsing and EXP-19's statistics."""

import datetime
import json
import random
import unittest

import helpers  # noqa: F401  (paths, offline)

import newsmood as NM


class Verdict(unittest.TestCase):
    out = {"state": "OUT", "detail": "below", "record": "r"}
    inn = {"state": "IN", "detail": "above", "record": "r"}
    bad = {"gdelt": {"bad_news_day": True}}
    calm = {"gdelt": {"bad_news_day": False}}

    def test_trend_rule_leads(self):
        self.assertEqual(NM.verdict(self.out, self.calm, None, [])[0], "WAIT")
        self.assertEqual(NM.verdict(self.out, self.bad, {"direction_signal": True}, [])[0], "WAIT")
        self.assertEqual(NM.verdict(self.inn, self.calm, None, [])[0], "OK TO CONSIDER")
        self.assertEqual(NM.verdict({"state": None}, self.calm, None, [])[0], "UNKNOWN")

    def test_news_moves_it_only_if_tested(self):
        self.assertEqual(NM.verdict(self.inn, self.bad, {"direction_signal": True}, [])[0], "CAUTION")
        word, why = NM.verdict(self.inn, self.bad, {"direction_signal": False}, [])
        self.assertEqual(word, "OK TO CONSIDER")                     # untested news never flips the verdict
        self.assertIn("no reliable link", why)
        self.assertIn("not tested yet", NM.verdict(self.inn, self.bad, None, [])[1])

    def test_bigger_swing_warning(self):
        word, why = NM.verdict(self.inn, self.bad, {"direction_signal": False, "risk_signal": True}, [])
        self.assertEqual(word, "OK TO CONSIDER")                     # size, not direction: the verdict stays
        self.assertIn("bigger swing than usual", why)

    def test_results_today_named(self):
        self.assertIn("RELIANCE, SUNPHARMA", NM.verdict(self.inn, self.calm, None, ["RELIANCE", "SUNPHARMA"])[1])


class Inputs(unittest.TestCase):
    def test_headlines(self):
        now = NM.now_ist()
        items = [{"source": "ET Markets", "title": "Sensex slumps as crude oil jumps on Iran fears", "time": now},
                 {"source": "LiveMint", "title": "Sensex slumps as crude oil jumps on Iran fears", "time": now},
                 {"source": "Business Standard", "title": "Nifty gains as rupee climbs", "time": now},
                 {"source": "Moneycontrol", "title": "Old story", "time": now - datetime.timedelta(days=3)}]
        h = NM.headlines_now(fetch_feeds=lambda: (items, ["Moneycontrol RSS: 503"]))
        self.assertEqual((h["count"], h["errors"]), (2, ["Moneycontrol RSS: 503"]))   # duplicate and stale dropped
        self.assertEqual(h["themes"].get("oil"), 1)
        self.assertEqual(h["themes"].get("rupee"), 1)

    def test_gdelt_now(self):
        today = datetime.datetime.now(datetime.timezone.utc).date()
        days = [today - datetime.timedelta(days=k) for k in range(260, 0, -1)]
        data = [{"date": d.strftime("%Y%m%dT000000Z"), "value": 1.0 + 0.01 * (i % 50)} for i, d in enumerate(days)]
        data[-1]["value"] = -3.0                                       # yesterday: the worst day of the stretch
        g = NM.gdelt_now(fetch=lambda url: json.dumps({"timeline": [{"data": data}]}).encode())
        self.assertEqual((g["tone"], g["percentile_250d"], g["bad_news_day"]), (-3.0, 0.0, True))
        self.assertIn("error", NM.gdelt_now(fetch=lambda url: b"not json"))

    def test_a_failed_source_does_not_blank_the_check(self):
        import os
        import tempfile
        from ndt import events as EV
        from ndt import market
        saved = (NM.OUT, NM.trend_state, NM.headlines_now, NM.gdelt_now, market.global_cues, market.flows, EV.calendar)
        tmp = tempfile.mkdtemp()
        try:
            def boom():
                raise TimeoutError("timed out")
            NM.OUT = os.path.join(tmp, "today.json")
            NM.trend_state = lambda: Verdict.out
            NM.headlines_now = boom
            NM.gdelt_now = lambda: {"error": "HTTP 429"}
            market.global_cues = boom
            market.flows = lambda: []
            EV.calendar = lambda d: {"by_symbol": {}, "error": "NSE event calendar not read: HTTP 403"}
            doc = NM.today(network=True)
            self.assertEqual(doc["verdict"], "WAIT")                       # the trend rule still decides
            self.assertEqual(doc["errors"], ["headlines: TimeoutError: timed out",
                                             "global cues: TimeoutError: timed out",
                                             "NSE event calendar not read: HTTP 403"])
            self.assertEqual(NM.problems(doc)[-1], "GDELT: HTTP 429")
            self.assertIn("Not read this time: headlines", NM.plain(doc))
        finally:
            (NM.OUT, NM.trend_state, NM.headlines_now, NM.gdelt_now, market.global_cues, market.flows,
             EV.calendar) = saved
            import shutil
            shutil.rmtree(tmp)


class Statistics(unittest.TestCase):
    def test_spearman(self):
        rho, t, n = NM.spearman(list(range(30)), [2 * x + 1 for x in range(30)])
        self.assertAlmostEqual(rho, 1.0)
        self.assertEqual(n, 30)
        self.assertEqual(NM.spearman([1, 2], [2, 1])[0], None)

    def test_one_test_finds_a_planted_link(self):
        rng = random.Random(7)
        rows = []
        d = datetime.date(2017, 1, 2)
        for i in range(2000):
            tone = rng.gauss(0.5, 1.0)
            rows.append({"date": (d + datetime.timedelta(days=int(1.75 * i))).isoformat(), "tone": tone, "surprise": None,
                         "r1": 0.003 * tone + rng.gauss(0, 0.01), "abs1": 0.0, "r5": None})
        t = NM.one_test(rows, "tone", "r1")
        self.assertTrue(t["label"].startswith("linked"))
        self.assertGreater(t["held"]["rest_mean"], t["held"]["bad_mean"])
        noise = [dict(r, r1=rng.gauss(0, 0.01)) for r in rows]
        self.assertFalse(NM.one_test(noise, "tone", "r1")["label"].startswith("linked"))


if __name__ == "__main__":
    unittest.main()
