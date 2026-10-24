"""tools/blindtest.py: the one cut (closed bars only) and the seal (an edited file is refused)."""

import datetime
import hashlib
import unittest

import helpers

import blindtest as BL


class Cut(unittest.TestCase):
    def test_upto_keeps_only_closed_bars(self):
        t = datetime.datetime(2026, 10, 23, 9, 50)
        bars = [{"t": t - datetime.timedelta(minutes=5)}, {"t": t}, {"t": t + datetime.timedelta(minutes=5)}]
        kept = BL.upto(bars, datetime.datetime(2026, 10, 23, 10, 0))
        self.assertEqual([b["t"].strftime("%H:%M") for b in kept], ["09:45", "09:50", "09:55"])  # 09:55 bar closes 10:00
        kept = BL.upto(bars, datetime.datetime(2026, 10, 23, 9, 59))
        self.assertEqual([b["t"].strftime("%H:%M") for b in kept], ["09:45", "09:50"])           # still forming: out

    def test_seal(self):
        doc = {"day": "2026-10-23", "predictions": [{"symbol": "X", "p": 0.1}]}
        doc["sha256"] = hashlib.sha256(BL.canonical(doc)).hexdigest()
        self.assertEqual(hashlib.sha256(BL.canonical(doc)).hexdigest(), doc["sha256"])
        doc["predictions"][0]["p"] = 0.2
        self.assertNotEqual(hashlib.sha256(BL.canonical(doc)).hexdigest(), doc["sha256"])


if __name__ == "__main__":
    unittest.main()


class Scoring(unittest.TestCase):
    def row(self, day, outcome, p_t, p_s, p_n, price=100.0):
        f = {"p_target": p_t, "p_stop": p_s, "p_neither": p_n, "p5": 90.0, "p25": 98.0, "median": 100.0, "p75": 102.0,
             "p95": 110.0, "variants": {}}
        return {"day": day, "outcome": outcome, "forecast": f, "price_at_flat": price}

    def test_perfect_forecast_beats_baseline(self):
        rows = [self.row("2026-10-01", "stop", 0.0, 1.0, 0.0), self.row("2026-10-01", "target", 1.0, 0.0, 0.0)]
        base = {"2026-10-01": {"target": 1 / 3.0, "stop": 1 / 3.0, "flat": 1 / 3.0}}
        s = BL.score(rows, "default", base)
        self.assertEqual(s["brier"], 0.0)
        self.assertAlmostEqual(s["brier_baseline"], 2 / 3.0, places=3)
        self.assertEqual((s["in50"], s["in90"]), (1.0, 1.0))

    def test_days_without_baseline_are_not_scored(self):
        rows = [self.row("2026-10-01", "stop", 0.2, 0.6, 0.2)]
        self.assertIsNone(BL.score(rows, "default", {}))

    def test_missing_variant_skipped(self):
        rows = [self.row("2026-10-01", "stop", 0.2, 0.6, 0.2)]
        self.assertIsNone(BL.score(rows, "block6", {"2026-10-01": {"target": .2, "stop": .5, "flat": .3}}))
