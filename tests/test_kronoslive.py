"""tools/kronoslive.py (EXP-20b) and tools/kronospage.py: live cases without look-ahead, sealing, grading against
EXP-18 on the same rows, and the chart page (offline, no Kronos: the paths are made up)."""

import datetime
import json
import os
import random
import tempfile
import unittest

import helpers  # noqa: F401  (paths, offline)

import kronoslive as K
import kronospage as KP
import live as L
from test_kronostest import fake_bars, sessions
from ndt.util import NDTError


class KronosLive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved = (K.OUT, K.CASES, K.LATEST, K.REPORT, K.SETTINGS, L.OUT, KP.FK)
        K.OUT = os.path.join(self.tmp, "fk")
        K.CASES = os.path.join(self.tmp, "cases.json")
        K.LATEST = os.path.join(self.tmp, "latest.json")
        K.REPORT = os.path.join(self.tmp, "K.md")
        K.SETTINGS = os.path.join(self.tmp, "fk", "settings.json")
        L.OUT = os.path.join(self.tmp, "fw")
        KP.FK = K.OUT
        self.days = sessions(30)
        rows = fake_bars(self.days)
        self.bars = [{"t": datetime.datetime.fromisoformat(r[0]), "o": r[1], "h": r[2], "l": r[3], "c": r[4],
                      "v": r[5]} for r in rows]
        self.fetch = lambda sym: (self.bars, None)
        self.syms = [("NIFTYBEES", "market"), ("RELIANCE", "panel")]

    def tearDown(self):
        K.OUT, K.CASES, K.LATEST, K.REPORT, K.SETTINGS, L.OUT, KP.FK = self.saved

    def _paths(self, doc, drift=0.0):
        p = os.path.join(self.tmp, "preds.jsonl")
        rnd = random.Random(5)
        with open(p, "w") as fh:
            for c in doc["cases"]:
                P = []
                for _ in range(20):
                    x, path = c["price"], []
                    for _ in c["y_times"]:
                        x *= 1 + drift + rnd.gauss(0, 0.001)
                        path.append(x)
                    P.append(path)
                fh.write(json.dumps({"id": c["id"], "ends": [q[-1] for q in P], "paths": P,
                                     "highs": [max(q) for q in P], "lows": [min(q) for q in P]}) + "\n")
        return p

    def test_cases_see_only_closed_bars(self):
        d = self.days[-1]
        now = datetime.datetime.combine(d, datetime.time(10, 20, 30))
        doc, msg = K.build_cases(now=now, fetch=self.fetch, symbols=self.syms)
        c = doc["cases"][0]
        cutoff = datetime.datetime.combine(d, datetime.time(10, 20))
        self.assertTrue(all(datetime.datetime.fromisoformat(b[0]) + datetime.timedelta(minutes=5) <= cutoff
                            for b in c["x"]))
        self.assertEqual(len(c["x"]), 240)
        self.assertEqual(c["y_times"][0][11:16], "10:20")                 # the next bar after the last one seen
        self.assertEqual(c["y_times"][-1][11:16], "15:10")                # the bar that closes at 15:15
        self.assertNotIn("end", c)
        with open(K.CASES + "l") as fh:
            self.assertEqual(len(fh.readlines()), 2)

    def test_closed_market_and_sealed_hour(self):
        sat = datetime.datetime(2026, 11, 7, 10, 20)
        doc, msg = K.build_cases(now=sat, fetch=self.fetch, symbols=self.syms)
        self.assertIsNone(doc)
        self.assertIn("not open", msg)

    def test_seal_grade_learn_and_page(self):
        for d in self.days[-3:]:
            for hh in (9, 12):
                now = datetime.datetime.combine(d, datetime.time(hh, 20, 30))
                doc, _ = K.build_cases(now=now, fetch=self.fetch, symbols=self.syms)
                L.predict(now=now, fetch=self.fetch, symbols=self.syms)
                sealed, path = K.seal(self._paths(doc, 0.0005), 10, now=now)
                self.assertTrue(L.sealed_ok(sealed))
                p = sealed["predictions"][0]
                self.assertEqual(len(p["fan"]["q"]), 5)
                self.assertLessEqual(p["band90"][0], p["band50"][0])
                self.assertTrue(p["so_far"])
                again, msg = K.build_cases(now=now, fetch=self.fetch, symbols=self.syms)
                self.assertIsNone(again)
                self.assertIn("already sealed", msg)
            g = K.grade_day(d, fetch=self.fetch, now=datetime.datetime.combine(d, datetime.time(16, 0)))
            self.assertEqual(len(g["rows"]), 4)
            self.assertTrue(all(set(r["p"]) == set(K.CMP) for r in g["rows"]))
        s = K.learn()
        self.assertEqual(s["days"], 3)
        self.assertEqual(s["like_for_like"], 12)
        self.assertIn("kronos", s["models"])
        page = KP.render()
        for anchor in ("id='score'", "id='fans'", "id='calibration'", "id='ranges'", "id='hours'", "id='past'"):
            self.assertIn(anchor, page)
        self.assertNotIn("<script", page)

    def test_edited_file_is_refused(self):
        d = self.days[-1]
        now = datetime.datetime.combine(d, datetime.time(9, 20, 30))
        doc, _ = K.build_cases(now=now, fetch=self.fetch, symbols=self.syms)
        _, path = K.seal(self._paths(doc), now=now)
        with open(path) as fh:
            x = json.load(fh)
        x["predictions"][0]["p"] = 0.99
        with open(path, "w") as fh:
            json.dump(x, fh)
        g = K.grade_day(d, fetch=self.fetch, now=datetime.datetime.combine(d, datetime.time(16, 0)))
        self.assertEqual(g["refused_edited"], [os.path.basename(path)])
        self.assertEqual(g["rows"], [])

    def test_seal_without_paths_raises(self):
        d = self.days[-1]
        K.build_cases(now=datetime.datetime.combine(d, datetime.time(9, 20, 30)), fetch=self.fetch,
                      symbols=self.syms)
        empty = os.path.join(self.tmp, "none.jsonl")
        open(empty, "w").close()
        with self.assertRaises(NDTError):
            K.seal(empty)


if __name__ == "__main__":
    unittest.main()
