"""tools/experiments.py: the pieces each registered experiment relies on."""

import datetime
import random
import unittest

import helpers

import experiments as EX


def bar(day, hhmm, o, h, l, c, slot=None):
    t = datetime.datetime.combine(day, datetime.time(int(hhmm[:2]), int(hhmm[3:])))
    s = slot if slot is not None else ((t.hour * 60 + t.minute) - (9 * 60 + 15)) // 5
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "v": 1, "slot": s, "end": t + datetime.timedelta(minutes=5)}


D = datetime.date(2026, 10, 23)


class TimeExit(unittest.TestCase):
    cfg = helpers.base_cfg()
    trade = {"date": "2026-10-23", "trigger_end": "09:35", "entry": 100.0, "stop": 99.0, "qty": 100}

    def test_exit_after_the_hold(self):
        bars = [bar(D, "09:35", 100, 100.5, 99.5, 100.4), bar(D, "09:40", 100.4, 101, 100.2, 100.9),
                bar(D, "09:45", 100.9, 101.2, 100.8, 101.0)]
        r15 = EX.time_exit(self.trade, bars, 0.05, self.cfg, 15)
        self.assertGreater(r15, 0)                     # exited at the 09:45 bar's close, 101.00 less slippage
        self.assertIsNone(EX.time_exit(self.trade, bars[:2], 0.05, self.cfg, 15))

    def test_stop_first(self):
        bars = [bar(D, "09:35", 100, 100.2, 98.9, 99.0)]
        self.assertAlmostEqual(EX.time_exit(self.trade, bars, 0.05, self.cfg, 15), -1.0, places=2)


class MirrorShort(unittest.TestCase):
    def test_breakdown_hits_target(self):
        cfg = helpers.base_cfg()
        bars = [bar(D, "09:15", 100, 101, 99, 100), bar(D, "09:20", 100, 100.5, 99.2, 99.5),
                bar(D, "09:25", 99.5, 100, 99.1, 99.3), bar(D, "09:30", 99.3, 99.4, 98.6, 98.8),   # closes below 99
                bar(D, "09:35", 98.8, 98.9, 96.0, 96.2)]
        r = EX.short_trade(bars, D, 0.05, cfg)
        self.assertEqual(r["outcome"], "target")          # stop 100.00 (mid), risk 1.20, target 96.40
        self.assertGreater(r["r"], 1.0)

    def test_no_breakdown(self):
        bars = [bar(D, "09:15", 100, 101, 99, 100), bar(D, "09:20", 100, 100.5, 99.2, 99.5),
                bar(D, "09:25", 99.5, 100, 99.1, 99.3), bar(D, "09:30", 99.3, 100.4, 99.2, 100.2)]
        self.assertIsNone(EX.short_trade(bars, D, 0.05, helpers.base_cfg()))


class ShortPaths(unittest.TestCase):
    def test_flat_pool_keeps_price(self):
        pool = [[(1.0, 1.0, 1.0, 1.0)] * 5 for _ in range(72)]
        p = EX.short_paths(pool, 10, 100.0, 50, random.Random(1), 0)
        self.assertEqual(set(p[12]), {100.0})
        p = EX.short_paths(pool, 10, 100.0, 50, random.Random(1), 6)
        self.assertEqual(len(p[3]), 50)

    def test_reproducible(self):
        pool = [[(1.0, 1.01, 0.99, 1.0 + 0.001 * k) for k in range(-3, 4)] for _ in range(72)]
        a = EX.short_paths(pool, 10, 100.0, 100, random.Random(5), 0)[6]
        b = EX.short_paths(pool, 10, 100.0, 100, random.Random(5), 0)[6]
        self.assertEqual(a, b)


class Clustered(unittest.TestCase):
    def test_by_day(self):
        rows = [{"date": "d1", "r": 1.0}, {"date": "d1", "r": 1.0}, {"date": "d1", "r": 1.0}, {"date": "d2", "r": -1.0}]
        s = EX.clustered(rows)
        self.assertEqual((s["n"], s["avg"]), (2, 0.0))           # two days, not four trades
        self.assertEqual(EX.stats([1.0, 1.0, 1.0, -1.0])["avg"], 0.5)


if __name__ == "__main__":
    unittest.main()
