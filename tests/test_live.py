"""tools/live.py (EXP-18): forecasts from past sessions, sealing, grading and the learning summary (offline)."""

import datetime
import json
import os
import shutil
import tempfile
import unittest

import helpers  # noqa: F401  (paths, offline)

import live as L
from ndt.clock import session

TODAY = datetime.date(2026, 10, 26)


def day_path(d, start, at_frac, end_move, slots=L.END_SLOT + 1, skip=()):
    """72 bars from `start`, straight to start*(1+at_frac) by slot 36, then to the end move by slot 71."""
    out = []
    t0 = datetime.datetime.combine(d, L.OPEN)
    for k in range(slots):
        if k in skip:
            continue
        if k <= 36:
            c = start * (1 + at_frac * k / 36.0)
        else:
            mid = start * (1 + at_frac)
            c = mid * (1 + end_move * (k - 36) / 35.0)
        o = out[-1]["c"] if out else start
        out.append({"t": t0 + datetime.timedelta(minutes=5 * k), "o": o, "h": max(o, c), "l": min(o, c), "c": round(c, 2),
                    "v": 100})
    return out


def past_days(n, before=TODAY):
    days, d = [], before - datetime.timedelta(days=1)
    while len(days) < n:
        if session(d) and session(d)["kind"] == "regular":
            days.append(d)
        d -= datetime.timedelta(days=1)
    return sorted(days)


def history(n=30):
    """Mornings alternate up/down; the afternoon always continues the morning's way."""
    bars = []
    for i, d in enumerate(past_days(n)):
        up = i % 2 == 0
        bars += day_path(d, 100.0, 0.01 if up else -0.01, 0.005 if up else -0.005)
    return bars


class Forecast(unittest.TestCase):
    def test_models(self):
        days = L.by_day(history(30))
        f = L.forecast(days, TODAY, 20, 100.5, 100.0)            # today: an up morning
        self.assertEqual(f["n"], 30)
        self.assertAlmostEqual(f["p"]["history"], 0.5)          # half the past afternoons rose from slot 20
        self.assertEqual(f["n_same"], 15)
        self.assertAlmostEqual(f["p"]["same_morning"], (15 + 5) / 25.0)   # all 15 up mornings kept rising, shrunk
        self.assertEqual(f["p"]["coin"], 0.5)
        lo, hi = f["band90"]
        self.assertLess(lo, 100.5)
        self.assertGreater(hi, 100.5)
        self.assertLessEqual(f["band50"][0], f["median"])
        self.assertLessEqual(f["median"], f["band50"][1])

    def test_too_few_sessions(self):
        self.assertIsNone(L.forecast(L.by_day(history(10)), TODAY, 20, 100.0, 100.0))

    def test_cutoff_and_price_at(self):
        bars = day_path(TODAY, 100.0, 0.01, 0.0)
        cut = datetime.datetime.combine(TODAY, datetime.time(10, 2))
        mine = L.by_day(bars, cut)[TODAY]
        self.assertEqual(max(mine), 8)                          # the 09:55 bar closed at 10:00; 10:00 is forming
        sparse = {0: {"o": 1, "c": 10.0}, 3: {"o": 1, "c": 11.0}}
        self.assertEqual(L.price_at(sparse, 8), 11.0)
        self.assertIsNone(L.price_at(sparse, 20))               # last trade over 30 minutes earlier

    def test_quantile(self):
        self.assertEqual(L.quantile([1, 2, 3, 4, 5], 0.5), 3)
        self.assertAlmostEqual(L.quantile([1, 2], 0.25), 1.25)


class Loop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved = (L.OUT, L.NOTES, L.LEARNING, L.LATEST)
        L.OUT = os.path.join(self.tmp, "forward")
        L.NOTES = os.path.join(L.OUT, "notes.jsonl")
        L.LEARNING = os.path.join(self.tmp, "LEARNING.md")
        L.LATEST = os.path.join(self.tmp, "latest.json")
        self.past = history(30)
        self.full_today = day_path(TODAY, 100.0, 0.01, 0.005)

    def tearDown(self):
        L.OUT, L.NOTES, L.LEARNING, L.LATEST = self.saved
        shutil.rmtree(self.tmp)

    def fetch_at(self, now):
        def f(sym):
            if sym == "BAD":
                raise L.NDTError("Yahoo has no data for BAD")
            return self.past + [b for b in self.full_today if b["t"] <= now], now
        return f

    def test_predict_seal_grade_learn(self):
        now = datetime.datetime.combine(TODAY, datetime.time(11, 0, 20))
        doc, msg = L.predict(now, self.fetch_at(now), symbols=[("AAA", "panel"), ("BAD", "panel")])
        self.assertIsNotNone(doc, msg)
        self.assertTrue(L.sealed_ok(doc))
        p = doc["predictions"][0]
        self.assertEqual((p["symbol"], p["slot"], p["price_time"]), ("AAA", 20, "11:00"))
        self.assertGreater(p["p"]["same_morning"], 0.7)
        self.assertEqual(doc["skipped"][0]["symbol"], "BAD")
        again, msg = L.predict(now + datetime.timedelta(minutes=5), self.fetch_at(now), symbols=[("AAA", "panel")])
        self.assertIsNone(again)
        self.assertIn("already sealed", msg)
        # not gradable before 15:20
        self.assertEqual(L.grade(datetime.datetime.combine(TODAY, datetime.time(15, 0)), self.fetch_at(now)), [])
        after = datetime.datetime.combine(TODAY, datetime.time(15, 40))
        done = L.grade(after, self.fetch_at(after))
        self.assertEqual(len(done), 1)
        r = done[0]["rows"][0]
        self.assertEqual(r["up"], 1)                            # the afternoon kept rising
        self.assertAlmostEqual(r["brier"]["coin"], 0.25)
        self.assertLess(r["brier"]["same_morning"], r["brier"]["coin"])
        self.assertEqual(L.grade(after, self.fetch_at(after)), [])      # already graded
        L.add_note("NIFTY rose with global markets", "https://example.org/x", TODAY.isoformat())
        s = L.learn()
        self.assertEqual((s["days"], s["forecasts"]), (1, 1))
        self.assertIn("too early", s["models"]["history"]["verdict"])
        with open(L.LEARNING, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("### 2026-10-26 (Monday)", text)
        self.assertIn("NIFTY rose with global markets", text)
        self.assertIn("FROZEN", text)

    def test_profit_check_and_open_run(self):
        first = datetime.datetime.combine(TODAY, datetime.time(9, 21))
        doc, msg = L.predict(first, self.fetch_at(first), symbols=[("AAA", "under")])
        self.assertIsNotNone(doc, msg)
        p = doc["predictions"][0]
        self.assertEqual(p["slot"], 0)                          # the 09:15 bar, closed at 09:20
        self.assertEqual(p["qty"], int(L.POSITION // p["price"]))
        self.assertGreater(p["breakeven"], p["price"])          # charges must be covered first
        self.assertGreater(L.net_pnl(p["qty"], p["price"], p["breakeven"]), 0)
        self.assertTrue(0 <= p["p_profit"] <= p["p"]["history"])
        later = datetime.datetime.combine(TODAY, datetime.time(11, 0, 20))
        L.predict(later, self.fetch_at(later), symbols=[("AAA", "under")])
        after = datetime.datetime.combine(TODAY, datetime.time(15, 40))
        g = L.grade(after, self.fetch_at(after))[0]
        self.assertEqual([r["first_run"] for r in g["rows"]], [True, False])
        r = g["rows"][0]
        self.assertAlmostEqual(r["net"], L.net_pnl(r["qty"], r["price"], r["end"]), places=2)
        self.assertGreater(r["net"], 0)                         # +1.5% on the day beats the charges
        s = L.summarise([g])
        u = s["days_log"][0]["open_run"]["by_group"]["under"]
        self.assertEqual((u["n"], u["wins"]), (1, 1))
        self.assertEqual(s["profit"]["forecasts"], 2)
        self.assertIn("made money after charges", L.learning_md(s))

    def test_edited_file_is_refused(self):
        now = datetime.datetime.combine(TODAY, datetime.time(10, 0, 30))
        doc, _ = L.predict(now, self.fetch_at(now), symbols=[("AAA", "panel")])
        path = L.sealed_files(TODAY)[0]
        doc["predictions"][0]["p"]["history"] = 0.99
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        after = datetime.datetime.combine(TODAY, datetime.time(15, 30))
        g = L.grade(after, self.fetch_at(after))[0]
        self.assertEqual(g["refused_edited"], [os.path.basename(path)])
        self.assertEqual(g["rows"], [])

    def test_closed_and_too_late(self):
        sunday = datetime.datetime(2026, 10, 25, 11, 0)
        self.assertIsNone(L.predict(sunday, self.fetch_at(sunday), symbols=[("AAA", "panel")])[0])
        late = datetime.datetime.combine(TODAY, datetime.time(15, 20))
        doc, msg = L.predict(late, self.fetch_at(late), symbols=[("AAA", "panel")])
        self.assertIsNone(doc)
        self.assertIn("too late", msg)


class Learning(unittest.TestCase):
    def grade(self, day, rows):
        return {"day": day, "files": ["1000.json"], "rows": rows, "refused_edited": []}

    def row(self, p_hist, up, end=101.0, hour=10):
        return {"made": "%d:00" % hour, "hour": hour, "symbol": "AAA", "group": "panel", "price": 100.0, "end": end,
                "up": up, "p": {"coin": 0.5, "history": p_hist, "same_morning": 0.5},
                "brier": {"coin": 0.25, "history": (p_hist - up) ** 2, "same_morning": 0.25},
                "median": 100.0, "band50": [99.5, 100.5], "band90": [99.0, 101.0], "in50": 99.5 <= end <= 100.5,
                "in90": 99.0 <= end <= 101.0}

    def test_verdict_after_review_days(self):
        days = [datetime.date(2026, 11, 2) + datetime.timedelta(days=i) for i in range(L.REVIEW_DAYS)]
        grades = [self.grade(d.isoformat(), [self.row(0.7, 1), self.row(0.3, 0), self.row(0.6, i % 2)])
                  for i, d in enumerate(days)]
        s = L.summarise(grades)
        self.assertIn("beats the coin", s["models"]["history"]["verdict"])
        self.assertIn("no edge", s["models"]["same_morning"]["verdict"])
        self.assertEqual(s["models"]["history"]["up_calls"], 2 * L.REVIEW_DAYS)

    def test_band_scale(self):
        rows = [self.row(0.5, 1, end=101.5), self.row(0.5, 1, end=100.5)]
        self.assertGreater(L.band_scale_needed(rows), 1.0)      # one price 1.5x the band's half-width away


if __name__ == "__main__":
    unittest.main()
