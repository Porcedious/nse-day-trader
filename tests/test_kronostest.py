"""tools/kronostest.py (EXP-20): cases without look-ahead, the snapshot seal and the scoring (offline, no Kronos)."""

import datetime
import gzip
import json
import os
import tempfile
import unittest

import helpers  # noqa: F401  (paths, offline)

import kronostest as K
import live as L
from ndt.clock import session
from ndt.util import NDTError


def sessions(n, start=datetime.date(2026, 8, 3)):
    out, d = [], start
    while len(out) < n:
        s = session(d)
        if s and s["kind"] == "regular":
            out.append(d)
        d += datetime.timedelta(days=1)
    return out


def fake_bars(days, base=100.0):
    """72 bars a day; even days drift up, odd days down, so the 15:15 price differs from the price at each run."""
    rows = []
    for i, d in enumerate(days):
        step = 0.001 if i % 2 == 0 else -0.001
        c = base
        for k in range(L.END_SLOT + 1):
            t = datetime.datetime.combine(d, L.OPEN) + datetime.timedelta(seconds=L.STEP_S * k)
            o, c = c, round(c * (1 + step), 2)
            rows.append([t.strftime("%Y-%m-%dT%H:%M:%S"), o, max(o, c), min(o, c), c, None if k == 0 else 1000])
    return rows


class KronosTest(unittest.TestCase):
    def setUp(self):
        self.days = sessions(L.MIN_SESSIONS + 6)
        self.snap = {"bars": {"NIFTYBEES": fake_bars(self.days)}, "fetched_ist": "2026-11-03 18:00:00"}

    def test_cases_see_only_closed_bars(self):
        cases, truth = K.build(self.snap)
        self.assertEqual(len(cases), 6 * len(K.RUNS))
        for c in cases:
            cutoff = datetime.datetime.fromisoformat("%sT%s:00" % (c["day"], c["run"]))
            last = datetime.datetime.fromisoformat(c["x"][-1][0])
            self.assertLessEqual(last + datetime.timedelta(seconds=L.STEP_S), cutoff)
            self.assertEqual(len(c["x"]), K.LOOK)
            self.assertEqual(datetime.datetime.fromisoformat(c["y_times"][0]), last + datetime.timedelta(seconds=L.STEP_S))
            self.assertTrue(c["y_times"][-1].endswith("15:10:00"))
            self.assertNotIn("end", c)
            self.assertIn(c["id"], truth)
        self.assertEqual({len(c["y_times"]) for c in cases if c["run"] == "09:20"}, {L.END_SLOT})
        self.assertTrue(all(r[5] is not None for c in cases for r in c["x"]))   # unknown 09:15 volume -> 0

    def test_kronos_view(self):
        v = K.kronos_view(100.0, [101.0] * 15 + [99.0] * 5, 50)
        self.assertAlmostEqual(v["p"], (15 + 0.5) / 21, places=4)
        self.assertEqual(v["band90"][1], 101.0)
        self.assertEqual(K.kronos_view(100.0, [100.0] * 20, 50)["p"], 0.5)

    def test_score_perfect_kronos_beats_history(self):
        cases, truth = K.build(self.snap)
        preds = {c["id"]: [truth[c["id"]]["end"]] * K.PATHS for c in cases}
        s = K.score(cases, truth, preds)
        self.assertEqual(s["forecasts"], len(cases))
        self.assertLess(s["models"]["kronos"]["brier"], s["models"]["history"]["brier"])
        self.assertGreater(s["models"]["kronos"]["gain_vs_coin_per_day"], 0.2)
        self.assertIn("EXP-20 result", K.result_md(s, {}))
        wide = {c["id"]: [truth[c["id"]]["end"] * f for f in (0.98, 1.02)] * (K.PATHS // 2) for c in cases}
        self.assertEqual(K.score(cases, truth, wide)["inside_90"]["kronos"], 1.0)

    def test_snapshot_seal(self):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "bars.json.gz")
        old = K.SNAPSHOT
        try:
            K.OUT, K.SNAPSHOT = tmp, path
            doc = K.snapshot(fetch=lambda s: (K._bars(self.snap["bars"]["NIFTYBEES"]), None),
                             now=datetime.datetime(2026, 11, 3, 18, 0))
            self.assertEqual(len(doc["bars"]), len(K.SHARES))
            self.assertEqual(K.load_snapshot(path)["sha256"], doc["sha256"])
            doc["bars"]["NIFTYBEES"][0][4] = 1.0
            with gzip.open(path, "wt", encoding="utf-8") as fh:
                json.dump(doc, fh)
            with self.assertRaises(NDTError):
                K.load_snapshot(path)
        finally:
            K.SNAPSHOT = old


if __name__ == "__main__":
    unittest.main()
