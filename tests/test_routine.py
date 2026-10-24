"""tools/routine.py and its new context sources: proposals need backtest + forward agreement; labels parse."""

import json
import unittest

import helpers
from ndt import market

import news as NW
import routine as RT

FACTOR = {"factor": "or_width_pct", "label": "opening-range width (% of price)", "verdict": "LEAD: high (>= 1.094) does better",
          "groups": [{"group": "low (< 0.731)", "avg_r_net": -0.32}, {"group": "middle", "avg_r_net": -0.25},
                     {"group": "high (>= 1.094)", "avg_r_net": -0.20}]}


def grade_row(width, r):
    return {"details": {"or_high": 100.0 * (1 + width / 100.0), "or_low": 100.0}, "metrics": {"r_net": r}}


class Proposals(unittest.TestCase):
    def test_bucket_and_context(self):
        self.assertIs(RT.bucket(FACTOR, 0.5), FACTOR["groups"][0])
        self.assertIs(RT.bucket(FACTOR, 0.9), FACTOR["groups"][1])
        self.assertIs(RT.bucket(FACTOR, 1.2), FACTOR["groups"][2])
        self.assertAlmostEqual(RT.context_of({"or_high": 101.0, "or_low": 100.0})["or_width_pct"], 1.0)
        self.assertAlmostEqual(RT.context_of({"opening_range": {"high": 102.0, "low": 100.0}})["or_width_pct"], 2.0)

    def test_waits_for_thirty_forward_trades(self):
        rows = [grade_row(0.5, -0.5)] * 10 + [grade_row(1.5, 0.2)] * 10
        p = RT.proposals({"factors": [FACTOR]}, rows)[0]
        self.assertTrue(p["status"].startswith("wait"))

    def test_propose_only_when_forward_agrees(self):
        agree = [grade_row(0.5, -0.5)] * 30 + [grade_row(1.5, 0.1)] * 30
        self.assertTrue(RT.proposals({"factors": [FACTOR]}, agree)[0]["status"].startswith("PROPOSE"))
        disagree = [grade_row(0.5, 0.3)] * 30 + [grade_row(1.5, -0.4)] * 30
        self.assertIn("disagree", RT.proposals({"factors": [FACTOR]}, disagree)[0]["status"])

    def test_noise_is_never_proposed(self):
        f = dict(FACTOR, verdict="noise")
        self.assertEqual(RT.proposals({"factors": [f]}, [grade_row(1.5, 1.0)] * 100), [])


class ContextSources(unittest.TestCase):
    def test_global_cues_parse(self):
        doc = {"chart": {"result": [{"timestamp": [1, 2, 3],
                                     "indicators": {"quote": [{"close": [100.0, None, 103.0]}]}}]}}
        out = market.global_cues(fetch=lambda ys: json.dumps(doc))
        self.assertEqual(len(out), len(market.GLOBAL))
        self.assertEqual((out[0]["last"], out[0]["prev"], out[0]["pct"]), (103.0, 100.0, 3.0))

    def test_flows_parse(self):
        rows = [{"buyValue": "19232.31", "category": "DII", "date": "23-Oct-2026", "netValue": "3235.36",
                 "sellValue": "15996.95"}, {"category": "bad"}]
        out = market.flows(fetch=lambda: rows)
        self.assertEqual(out, [{"category": "DII", "date": "23-Oct-2026", "buy": 19232.31, "sell": 15996.95,
                                "net": 3235.36}])

    def test_rss_parse(self):
        raw = (b"<rss><channel><item><title>Swiggy sinks 16% to record low</title><link>https://x/1</link>"
               b"<pubDate>Fri, 23 Oct 2026 10:00:00 GMT</pubDate><description>&lt;p&gt;Losses widen&lt;/p&gt;"
               b"</description></item></channel></rss>")
        items = NW.parse_rss(raw, "ET Markets")
        self.assertEqual((items[0]["source"], items[0]["title"], items[0]["summary"]),
                         ("ET Markets", "Swiggy sinks 16% to record low", "Losses widen"))
        self.assertEqual(items[0]["time"].strftime("%Y-%m-%d %H:%M"), "2026-10-23 15:30")


if __name__ == "__main__":
    unittest.main()
