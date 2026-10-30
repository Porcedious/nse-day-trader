"""ndt/events.py and the results warnings it feeds (Under list, live status, holdings check). Offline."""

import datetime
import unittest

import helpers  # noqa: F401  (paths, offline)

import cloud as CL
import hourly as HR
import under100 as U
from ndt import events as EV

ROWS = [   # as NSE's ranged event-calendar call returned them (DHANBANK's row is the one from 26 Oct 2026)
    {"symbol": "DHANBANK", "company": "Dhanlaxmi Bank Limited", "purpose": "Financial Results",
     "bm_desc": "To consider and approve the financial results for the period ended September 30, 2026",
     "date": "26-Oct-2026"},
    {"symbol": "SBC", "purpose": "Financial Results/Dividend", "bm_desc": "Results  and\n dividend", "date": "29-Oct-2026"},
    {"symbol": "SBC", "purpose": "Financial Results/Dividend", "bm_desc": "Results  and\n dividend", "date": "29-Oct-2026"},
    {"symbol": "MUFIN", "purpose": "Fund Raising", "bm_desc": "Raise funds", "date": "27-Oct-2026"},
    {"symbol": "BAD", "purpose": "Financial Results", "date": "someday"},
]
D26 = datetime.date(2026, 10, 26)


class Calendar(unittest.TestCase):
    def test_parse(self):
        by = EV.parse(ROWS)
        self.assertEqual(by["DHANBANK"], [{"date": "2026-10-26", "purpose": "Financial Results", "results": True,
                                           "detail": ROWS[0]["bm_desc"]}])
        self.assertEqual(len(by["SBC"]), 1)                       # the same row twice is kept once
        self.assertEqual(by["SBC"][0]["detail"], "Results and dividend")
        self.assertFalse(by["MUFIN"][0]["results"])
        self.assertNotIn("BAD", by)

    def test_ranged_call_and_due(self):
        asked = []

        def fetch(path):
            asked.append(path)
            return ROWS
        cal = EV.calendar(D26, days=14, fetch=fetch)
        self.assertEqual(asked, ["event-calendar?index=equities&from_date=23-10-2026&to_date=09-11-2026"])
        self.assertEqual([e["date"] for e in EV.due(cal, "dhanbank", D26, 0)], ["2026-10-26"])   # today counts
        self.assertEqual(EV.due(cal, "SBC", D26, 2), [])
        self.assertEqual(len(EV.due(cal, "SBC", D26, 3)), 1)

    def test_failure_and_offline(self):
        def fail(path):
            raise EV.NDTError("NSE answered HTTP 403")
        cal = EV.calendar(D26, fetch=fail)
        self.assertEqual(cal["by_symbol"], {})
        self.assertIn("403", cal["error"])
        self.assertIn("offline", EV.calendar(D26)["error"])          # tests never reach NSE or the real cache

    def test_warning_text(self):
        e = EV.parse(ROWS)["DHANBANK"][0]
        self.assertTrue(EV.warning(e, D26).startswith("Results due TODAY (NSE event calendar)"))
        self.assertIn("tomorrow", EV.warning(e, D26 - datetime.timedelta(days=1)))
        self.assertIn("on Mon 26 Oct", EV.warning(e, D26 - datetime.timedelta(days=3), absolute=True))
        self.assertTrue(EV.warning(EV.parse(ROWS)["MUFIN"][0], D26).startswith("Board meeting tomorrow"))


class Warnings(unittest.TestCase):
    cal = {"by_symbol": EV.parse(ROWS)}

    def test_under_list(self):
        # the list built on Friday 23 Oct is for Monday 26 Oct: DHANBANK's results that day are flagged
        evs, warn = U.event_risks("DHANBANK", self.cal, "2026-10-23")
        self.assertEqual([e["date"] for e in evs], ["2026-10-26"])
        self.assertTrue(warn[0].startswith("Results due on Mon 26 Oct"))
        self.assertEqual(U.event_risks("RELIANCE", self.cal, "2026-10-23"), ([], []))

    def test_holdings_check(self):
        now = datetime.datetime(2026, 10, 26, 10, 20)
        items = HR.event_items({"DHANBANK", "MUFIN", "RELIANCE"}, self.cal, now)
        self.assertEqual([(x["symbol"], x["priority"], x["action"]) for x in items],
                         [("DHANBANK", 1, "Results due"), ("MUFIN", 2, "Board meeting")])

    def test_status_tag(self):
        events = {"by_symbol": {"DHANBANK": EV.parse(ROWS)["DHANBANK"], "SBC": EV.parse(ROWS)["SBC"]}}
        self.assertIn("[!] Results due TODAY", CL.event_tag(events, "DHANBANK", D26))
        self.assertIn("Results due Thu 29 Oct", CL.event_tag(events, "SBC", D26))
        self.assertEqual(CL.event_tag(events, "SBC", D26 - datetime.timedelta(days=5)), "")   # beyond 3 days
        self.assertEqual(CL.event_tag(None, "SBC", D26), "")


if __name__ == "__main__":
    unittest.main()
