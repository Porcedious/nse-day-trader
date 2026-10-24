"""P6: NIFTY 50 / India VIX stored with live suggestions only (null for replays); a label, not a filter."""

import argparse
import contextlib
import datetime
import io
import json
import unittest

import helpers
from ndt import bars as B
from ndt import journal, market, surveillance
from ndt.util import NDTError

import entry as EN


def fixture_doc():
    with open(helpers.fix("nse_allindices.json")) as fh:
        return json.load(fh)


class Parse(unittest.TestCase):
    def test_fixture(self):
        c = market.parse(fixture_doc(), "2026-10-24 17:30:00")
        self.assertEqual((c["nifty"], c["nifty_pct"], c["vix"], c["vix_pct"]), (22600, -0.39, 16.76, 6.32))
        self.assertEqual((c["nifty_prev_close"], c["nse_time"]), (22687.65, "23-Oct-2026 15:30"))
        self.assertEqual(c["source"], "NSE allIndices")

    def test_label(self):
        t = market.label(market.parse(fixture_doc()))
        self.assertIn("NIFTY 50 22,600.00 (-0.39%)", t)
        self.assertIn("India VIX 16.76 (+6.32%)", t)
        self.assertIn("not a filter", t)
        self.assertIn("replay", market.label(None, replay=True))

    def test_no_nifty_row(self):
        self.assertIsNone(market.parse({"data": [{"index": "NIFTY BANK", "last": 1}]}))


class LiveOnly(unittest.TestCase):
    def setUp(self):
        self.calls = 0

    def fetch(self):
        self.calls += 1
        return fixture_doc()

    def test_replays_store_null_without_fetching(self):
        for kw in ({"now_flag": "2026-10-23 10:00"}, {"offline": "x.json"}, {"at": "10:00"}):
            self.assertIsNone(market.for_run(fetch=self.fetch, **kw), kw)
        self.assertEqual(self.calls, 0)

    def test_live_stores_context(self):
        c = market.for_run(fetch=self.fetch)
        self.assertEqual((c["nifty"], self.calls), (22600, 1))

    def test_offline_env_and_errors(self):
        self.assertIsNone(market.context(True))            # NDT_OFFLINE is set for the tests
        self.assertEqual(market.last_error, "offline")

        def boom():
            raise NDTError("nseindia.com answered 403 for allIndices")
        self.assertIsNone(market.context(True, boom))
        self.assertIn("403", market.label(None))


class JournalKeepsLiveContext(unittest.TestCase):
    def setUp(self):
        helpers.temp_journal(self)
        self.live = market.parse(fixture_doc())

    def details(self):
        return journal.suggestions()[0]["details"]

    def test_replay_does_not_erase(self):
        journal.record_suggestion("scan_orb", "X", "t", {"price": 1, "market": self.live}, "s", "2026-10-23 10:00 IST")
        journal.record_suggestion("scan_orb", "X", "t", {"price": 1, "market": None}, "s", "2026-10-23 10:00 IST")
        self.assertEqual(self.details()["market"]["nifty"], 22600)
        newer = dict(self.live, nifty=22650)
        journal.record_suggestion("scan_orb", "X", "t", {"price": 1, "market": newer}, "s", "2026-10-23 10:00 IST")
        self.assertEqual(self.details()["market"]["nifty"], 22650)

    def test_replay_first_stays_null(self):
        journal.record_suggestion("entry", "X", "t", {"market": None}, "s", "2026-10-23 09:35")
        journal.record_suggestion("entry", "X", "t", {"market": None, "a": 2}, "s", "2026-10-23 09:35")
        self.assertIsNone(self.details()["market"])


class EntryReplayStoresNull(unittest.TestCase):
    def setUp(self):
        helpers.temp_journal(self)
        helpers.use_universe([helpers.urow("RELIANCE", 0.10)])
        surveillance._lists = helpers.fixture_lists()

    def tearDown(self):
        helpers.reset_globals()

    def test_offline_replay_trigger(self):
        path = helpers.fix("y_reliance_60d5m.json")
        raw, _, _, _ = B.load_offline(path, "RELIANCE")
        for day in sorted({b["t"].date() for b in raw}, reverse=True):
            a = argparse.Namespace(symbol="RELIANCE", now="%s 15:00" % day, offline=path, setup="orb", or_minutes=15,
                                   interval="5m", level=None, min_volume_x=None, side="buy", source="auto",
                                   write=None, json=True)
            with contextlib.redirect_stdout(io.StringIO()):
                code = EN.cmd_check(a)
            if code == 0:
                break
        else:
            self.fail("no ORB trigger in the fixture")
        rows = journal.suggestions(kind="entry")
        self.assertEqual(len(rows), 1)
        self.assertIn("market", rows[0]["details"])
        self.assertIsNone(rows[0]["details"]["market"])


if __name__ == "__main__":
    unittest.main()
