"""tools/cloud.py and ndt/gitsync.py: the shared runner, status page and run log (offline: git is never touched)."""

import datetime
import json
import os
import shutil
import tempfile
import unittest

import helpers

import cloud as CL
import live as L
from ndt import gitsync
from test_live import TODAY, day_path, history


class Runner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        helpers.temp_journal(self)
        self.saved = (CL.CLOUD, CL.STATUS, CL.UNDER, CL.LOCAL_UNDER, CL.EVENTS, CL.ALLP, CL.LOCAL_ALLP, CL.DAILY,
                      gitsync.RUNS, L.OUT, L.NOTES, L.LEARNING, L.LATEST, L.predict, L.grade)
        CL.CLOUD = os.path.join(self.tmp, "cloud")
        CL.STATUS = os.path.join(CL.CLOUD, "STATUS.md")
        CL.UNDER = os.path.join(CL.CLOUD, "under100")
        CL.LOCAL_UNDER = os.path.join(self.tmp, "data-under100-today.json")
        CL.EVENTS = os.path.join(CL.CLOUD, "events.json")
        CL.ALLP = os.path.join(CL.CLOUD, "allprices")
        CL.LOCAL_ALLP = os.path.join(self.tmp, "data-allprices-today.json")
        CL.DAILY = os.path.join(CL.CLOUD, "daily")
        self.saved_mood = (CL.MOOD, CL.TREND)
        CL.MOOD = os.path.join(CL.CLOUD, "newsmood")
        CL.TREND = os.path.join(CL.CLOUD, "trend.json")
        import newsmood as NM
        self.saved_nm_out = NM.OUT
        NM.OUT = os.path.join(self.tmp, "newsmood-today.json")
        import phonepage as PP
        self.saved_page = PP.PAGE
        PP.PAGE = os.path.join(self.tmp, "site-index.html")
        gitsync.RUNS = os.path.join(CL.CLOUD, "runs.md")
        L.OUT = os.path.join(self.tmp, "forward")
        L.NOTES = os.path.join(L.OUT, "notes.jsonl")
        L.LEARNING = os.path.join(self.tmp, "LEARNING.md")
        L.LATEST = os.path.join(self.tmp, "latest.json")
        bars = history(30) + day_path(TODAY, 100.0, 0.01, 0.005)
        real, real_grade = L.predict, L.grade
        L.predict = lambda now=None, **k: real(now, lambda s: ([b for b in bars if b["t"] <= now], now),
                                                symbols=[("AAA", "under")])
        L.grade = lambda now=None, **k: real_grade(now, lambda s: (bars, now))

    def tearDown(self):
        (CL.CLOUD, CL.STATUS, CL.UNDER, CL.LOCAL_UNDER, CL.EVENTS, CL.ALLP, CL.LOCAL_ALLP, CL.DAILY, gitsync.RUNS, L.OUT,
         L.NOTES, L.LEARNING, L.LATEST, L.predict, L.grade) = self.saved
        CL.MOOD, CL.TREND = self.saved_mood
        import newsmood as NM
        NM.OUT = self.saved_nm_out
        import phonepage as PP
        PP.PAGE = self.saved_page
        shutil.rmtree(self.tmp)

    def test_weekend_keeps_nothing(self):
        out = CL.run("hourly", datetime.datetime(2026, 10, 25, 11, 0))
        self.assertIn("market not open", out["result"])
        self.assertFalse(os.path.exists(gitsync.RUNS))

    def test_open_run_writes_status_and_log(self):
        out = CL.run("auto", datetime.datetime.combine(TODAY, datetime.time(9, 22)))
        self.assertEqual(out["kind"], "open")
        self.assertEqual(out["git"], ["git skipped (offline)"])
        with open(CL.STATUS, encoding="utf-8") as fh:
            self.assertIn("**AAA**", fh.read())
        with open(gitsync.RUNS, encoding="utf-8") as fh:
            log = fh.read()
        self.assertIn("no open holdings", log)
        line = log.strip().splitlines()[-1]
        self.assertRegex(line, r"^- 2026-10-26 \d\d:\d\d IST \| mac \| open \| sealed ")
        after = CL.run("close", datetime.datetime.combine(TODAY, datetime.time(15, 50)))
        self.assertIn("graded 1 day(s): 2026-10-26 1 forecasts", after["result"])
        # the close run keeps a permanent report for the day and an index of all days
        with open(os.path.join(CL.DAILY, "2026-10-26.md"), encoding="utf-8") as fh:
            day = fh.read()
        self.assertTrue(day.startswith("# Monday 26 October 2026"))
        self.assertIn("1 sealed runs (09:22 IST), 1 forecasts; each used the last 30 trading days", day)
        self.assertIn("| AAA | under | ", day)                                  # the first-run paper buy, in rupees
        self.assertIn("## Every run that day", day)
        with open(os.path.join(CL.DAILY, "README.md"), encoding="utf-8") as fh:
            self.assertIn("| [2026-10-26](2026-10-26.md) |", fh.read())

    def test_prepare_takes_the_newer_cloud_list(self):
        os.makedirs(CL.UNDER, exist_ok=True)
        with open(CL.LOCAL_UNDER, "w", encoding="utf-8") as fh:
            json.dump({"as_of": "2026-10-23", "cap": 150, "picks": []}, fh)
        for as_of, want in (("2026-10-22", "2026-10-23"), ("2026-10-26", "2026-10-26")):
            with open(os.path.join(CL.UNDER, "today.json"), "w", encoding="utf-8") as fh:
                json.dump({"as_of": as_of, "cap": 150, "picks": []}, fh)
            CL.prepare()
            with open(CL.LOCAL_UNDER, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["as_of"], want)       # only a newer cloud list replaces the local one

    def test_check_errors_reach_the_run_log(self):
        import newsmood as NM
        real = NM.today
        try:
            def boom():
                raise RuntimeError("feed parser broke")
            NM.today = boom
            out = CL.run("premarket", datetime.datetime.combine(TODAY, datetime.time(8, 50)))
            self.assertIn("invest-today check failed: RuntimeError: feed parser broke", out["result"])
            with open(gitsync.RUNS, encoding="utf-8") as fh:
                self.assertIn("feed parser broke", fh.read())                 # the cause is kept, not swallowed
            NM.today = lambda: {"verdict": "WAIT", "why": "w", "checked_ist": "2026-10-26 16:00", "mood": {
                "rss": {"errors": ["Moneycontrol RSS: HTTP 403"]}, "gdelt": {"error": "HTTP 429"}},
                "errors": ["global cues: TimeoutError: timed out"]}
            doc, paths, note = CL.morning_check(datetime.datetime.combine(TODAY, datetime.time(16, 0)))
            self.assertEqual(note, "invest-today check: WAIT; not read: global cues: TimeoutError: timed out; "
                                   "Moneycontrol RSS: HTTP 403; GDELT: HTTP 429")
            self.assertEqual([os.path.basename(x) for x in paths], ["latest.json"])   # no "first check" after the close
        finally:
            NM.today = real


class Git(unittest.TestCase):
    def test_runner_and_offline(self):
        old = dict(os.environ)
        try:
            os.environ["GITHUB_ACTIONS"] = "true"
            self.assertEqual(gitsync.runner(), "github-actions")
            del os.environ["GITHUB_ACTIONS"]
            os.environ["NDT_RUNNER"] = "master"
            self.assertEqual(gitsync.runner(), "master")
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(gitsync.commit(["x"], "m"), ["git skipped (offline)"])
        self.assertEqual(gitsync.pull(), "git skipped (offline)")


if __name__ == "__main__":
    unittest.main()
