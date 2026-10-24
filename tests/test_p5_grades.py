"""P5: grades table (unique per suggestion and horizon), intraday rule grades, 1d/5d vs NIFTY, no look-ahead."""

import datetime
import json
import unittest

import helpers
from ndt import bars as B
from ndt import journal, yahoo

import grade as G
import scan as SC

DAY = datetime.date(2026, 10, 23)


def bar(hhmm, o, h, l, c, day=DAY, mins=5):
    t = datetime.datetime.combine(day, datetime.time(int(hhmm[:2]), int(hhmm[3:])))
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "v": 1000, "end": t + datetime.timedelta(minutes=mins)}


def setup(entry=101.2, oh=101.0, ol=99.0, trig="09:35"):
    return {"date": DAY, "entry": entry, "trigger_end": datetime.time(int(trig[:2]), int(trig[3:])), "or_high": oh,
            "or_low": ol, "interval": "5m"}


def session_bars(path_rows):
    """Range bars 09:15-09:25 (high 101, low 99), the trigger bar 09:30 (close 101.20, low 98: before the entry),
    then the rows given."""
    rows = [bar("09:15", 100, 101, 99, 100.5), bar("09:20", 100.5, 100.9, 99.5, 100.6),
            bar("09:25", 100.6, 100.95, 100.1, 100.8), bar("09:30", 100.8, 101.3, 98.0, 101.2)]
    return rows + [bar(*r) for r in path_rows]


class Stub(object):
    def __init__(self, intraday=None, daily=None, nifty=None):
        self.i, self.d, self.n = intraday or [], daily or [], nifty or []
        self.calls = 0

    def intraday(self, sym, day, interval):
        self.calls += 1
        return self.i, "test"

    def daily(self, sym, since):
        return self.d

    def nifty(self, since):
        return self.n


class Table(unittest.TestCase):
    def setUp(self):
        helpers.temp_journal(self)

    def test_unique_and_first_wins(self):
        sid = journal.record_suggestion("scan_orb", "TEST", "t", {"a": 1}, "test", "2026-10-23 10:00 IST")
        self.assertTrue(journal.add_grade(sid, "intraday", {"outcome": "target"}, "test"))
        self.assertFalse(journal.add_grade(sid, "intraday", {"outcome": "stop"}, "test"))
        self.assertTrue(journal.add_grade(sid, "1d", {"x": 1}, "test"))
        rows = journal.grades()
        self.assertEqual(len(rows), 2)
        intr = [r for r in rows if r["horizon"] == "intraday"][0]
        self.assertEqual(intr["metrics"], {"outcome": "target"})
        self.assertEqual((intr["kind"], intr["symbol"]), ("scan_orb", "TEST"))
        self.assertTrue(journal.graded(sid, "intraday"))
        self.assertIsNone(journal.suggestions()[0]["outcome"])     # outcome (ticket.py's) is untouched


class Intraday(unittest.TestCase):
    cfg = helpers.base_cfg()

    def g(self, rows, **kw):
        return G.grade_intraday(setup(**kw), session_bars(rows), 0.05, self.cfg)

    def test_target(self):
        m, _ = self.g([("09:35", 101.2, 102.0, 100.9, 101.8), ("09:40", 101.8, 103.7, 101.6, 103.5)])
        self.assertEqual((m["outcome"], m["exit_price"], m["exit_time"]), ("target", 103.6, "09:40"))
        self.assertEqual((m["stop"], m["target"], m["risk_per_share"]), (100.0, 103.6, 1.2))
        self.assertEqual(m["entry_fill"], 101.25)                  # + max(1 tick, 2 bp) = 0.05
        self.assertEqual(m["exit_fill"], 103.6)                    # a limit target: no slippage
        self.assertEqual(m["r_gross"], 2.0)
        self.assertGreater(m["qty"], 0)
        self.assertLess(m["r_net"], 2.0)

    def test_trigger_bar_low_is_not_a_stop(self):
        m, _ = self.g([("09:35", 101.2, 103.7, 100.5, 103.5)])
        self.assertEqual(m["outcome"], "target")                   # the 09:30 bar's 98.00 low came before the entry

    def test_bar_touching_both_is_a_stop(self):
        m, _ = self.g([("09:35", 101.2, 104.0, 99.9, 101.0)])
        self.assertEqual((m["outcome"], m["exit_price"], m["exit_fill"]), ("stop", 100.0, 99.9))

    def test_gap_below_the_stop_fills_at_the_open(self):
        m, _ = self.g([("09:35", 101.2, 101.5, 100.5, 101.0), ("09:40", 99.5, 99.8, 99.0, 99.2)])
        self.assertEqual((m["outcome"], m["gap"], m["exit_price"], m["exit_fill"]), ("stop", True, 99.5, 99.4))

    def test_flat_by_exit_at_the_open(self):
        rows = [("09:35", 101.2, 101.6, 100.6, 101.4), ("15:00", 101.4, 101.7, 101.3, 101.5),
                ("15:05", 101.5, 101.9, 101.4, 101.8), ("15:10", 101.8, 110.0, 101.7, 109.0)]
        m, _ = self.g(rows)
        self.assertEqual((m["outcome"], m["exit_price"], m["exit_fill"], m["exit_time"]),
                         ("flat", 101.5, 101.45, "15:05"))         # the 15:10 spike is after flat_by: never seen

    def test_refused_and_incomplete(self):
        m, _ = G.grade_intraday(setup(entry=100.05, oh=100.04, ol=100.0), session_bars([]), 0.05, self.cfg)
        self.assertEqual(m["outcome"], "refused")
        m, why = self.g([("09:35", 101.2, 101.5, 100.5, 101.0)])
        self.assertIsNone(m)
        self.assertIn("before flat_by", why)

    def test_real_fixture_day(self):
        raw, _, _, _ = B.load_offline(helpers.fix("y_reliance_60d5m.json"), "RELIANCE")
        found = None
        for day in sorted({b["t"].date() for b in raw}):
            closed, _ = B.session_slice(raw, day, "5m", datetime.datetime.combine(day, datetime.time(16, 0)))
            h = SC.orb_hit(closed, 3) if len(closed) >= 70 else None
            if h:
                found = (day, closed, h)
                break
        self.assertIsNotNone(found)
        day, closed, h = found
        st = {"date": day, "entry": h["price"], "trigger_end": h["_t"].time(), "or_high": h["or_high"],
              "or_low": h["or_low"], "interval": "5m"}
        m, why = G.grade_intraday(st, closed, 0.10, self.cfg)
        self.assertIsNotNone(m, why)
        if m["outcome"] != "refused":
            self.assertGreater(m["exit_time"], h["_t"].strftime("%H:%M"))
            self.assertLessEqual(m["exit_time"], "15:05")
            if m["outcome"] == "target" and not m["gap"]:
                self.assertAlmostEqual(m["r_gross"], 2.0, delta=0.06)


class Daily(unittest.TestCase):
    def setUp(self):
        with open(helpers.fix("y_reliance_3mo1d.json")) as fh:
            self.stock = yahoo.chart("RELIANCE", "3mo", "1d", text=fh.read())["bars"]
        with open(helpers.fix("y_nsei_3mo1d.json")) as fh:
            self.nifty = yahoo.chart("NIFTY 50", "3mo", "1d", text=fh.read())["bars"]
        self.sug = {"id": 1, "kind": "scan_daily", "symbol": "RELIANCE", "as_of": "2026-10-15 close",
                    "details": {"close_date": "2026-10-15", "price": None, "setups": ["oversold"]}}

    def close(self, bars, d):
        return [b for b in bars if b["t"].date() == d][0]

    def test_holiday_skipped_in_the_horizon(self):
        self.assertEqual(G.next_sessions(datetime.date(2026, 10, 15), 5)[-1], datetime.date(2026, 10, 23))
        self.assertEqual(G.next_sessions(datetime.date(2026, 10, 19), 1), [datetime.date(2026, 10, 21)])

    def test_5d_against_nifty(self):
        m, why = G.grade_daily(self.sug, self.stock, self.nifty, 5)
        self.assertIsNotNone(m, why)
        c0 = self.close(self.stock, datetime.date(2026, 10, 15))["c"]
        c5 = self.close(self.stock, DAY)["c"]
        n0 = self.close(self.nifty, datetime.date(2026, 10, 15))["c"]
        n5 = self.close(self.nifty, DAY)["c"]
        o1 = self.close(self.stock, datetime.date(2026, 10, 16))["o"]
        self.assertEqual(m["horizon_date"], "2026-10-23")
        self.assertAlmostEqual(m["ret_pct"], round(100 * (c5 / c0 - 1), 3))
        self.assertAlmostEqual(m["nifty_ret_pct"], round(100 * (n5 / n0 - 1), 3))
        self.assertAlmostEqual(m["excess_pct"], round(100 * (c5 / c0 - 1) - 100 * (n5 / n0 - 1), 3), places=3)
        self.assertAlmostEqual(m["ret_from_next_open_pct"], round(100 * (c5 / o1 - 1), 3))

    def test_pending_until_the_horizon_close_is_final(self):
        d = Stub(daily=self.stock, nifty=self.nifty)
        st, why, _ = G.grade_one(self.sug, "5d", d, helpers.base_cfg(), datetime.datetime(2026, 10, 23, 15, 30))
        self.assertEqual(st, "pending")
        st, m, src = G.grade_one(self.sug, "5d", d, helpers.base_cfg(), datetime.datetime(2026, 10, 23, 15, 45))
        self.assertEqual(st, "graded")
        st, m, _ = G.grade_one(self.sug, "1d", d, helpers.base_cfg(), datetime.datetime(2026, 10, 23, 15, 30))
        self.assertEqual((st, m["horizon_date"]), ("graded", "2026-10-16"))


class Runner(unittest.TestCase):
    def setUp(self):
        helpers.temp_journal(self)
        helpers.use_universe([helpers.urow("TESTORB", 0.05)])
        det = {"price": 101.2, "at": "9:35 AM", "or_high": 101.0, "or_low": 99.0, "bar_index": 3}
        self.sid = journal.record_suggestion("scan_orb", "TESTORB", "t", det, "test", "2026-10-23 10:00 IST")
        self.data = Stub(intraday=session_bars([("09:35", 101.2, 103.7, 100.9, 103.5)]))

    def tearDown(self):
        helpers.reset_globals()

    def test_no_grade_before_the_close_then_once(self):
        sugs = journal.suggestions()
        cfg = helpers.base_cfg()
        c, _ = G.run_grades(sugs, self.data, cfg, datetime.datetime(2026, 10, 23, 15, 0))
        self.assertEqual((c["pending"], c["graded"], self.data.calls), (1, 0, 0))   # not even fetched
        c, _ = G.run_grades(sugs, self.data, cfg, datetime.datetime(2026, 10, 23, 15, 31))
        self.assertEqual(c["graded"], 1)
        c, _ = G.run_grades(sugs, self.data, cfg, datetime.datetime(2026, 10, 24, 9, 0))
        self.assertEqual((c["graded"], c["already"]), (0, 1))
        rows = journal.grades()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["metrics"]["outcome"], "target")
        self.assertEqual(rows[0]["data_source"], "test 5m bars")

    def test_summary_counts_a_breakout_once(self):
        det = {"price": 101.2, "at": "9:35 AM", "or_high": 101.0, "or_low": 99.0}
        journal.record_suggestion("scan_orb", "TESTORB", "t", det, "test", "2026-10-23 10:30 IST")
        G.run_grades(journal.suggestions(), self.data, helpers.base_cfg(), datetime.datetime(2026, 10, 23, 16, 0))
        self.assertEqual(len(journal.grades()), 2)
        s = G.summarise(journal.grades())
        self.assertEqual(s["intraday"]["orb"]["n"], 1)
        self.assertEqual(s["intraday"]["orb"]["target"], 1)
        json.dumps(s)


if __name__ == "__main__":
    unittest.main()
