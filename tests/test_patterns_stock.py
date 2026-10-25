"""ndt/patterns_stock.py detectors on synthetic shapes, and no look-ahead (offline)."""

import math
import unittest

import helpers  # noqa: F401  (paths, offline)
from ndt import patterns_stock as PS


class S:
    """A minimal Series stand-in: o, h, l, c, value lists."""

    def __init__(self, c, o=None, h=None, l=None, v=None):
        self.c = c
        self.o = o or c[:]
        self.h = h or [x * 1.005 for x in c]
        self.l = l or [x * 0.995 for x in c]
        self.value = v or [1e7] * len(c)


def wave(n, base, amp, period, drift=0.0):
    return [base * (1 + drift) ** k * (1 + amp * math.sin(2 * math.pi * k / period)) for k in range(n)]


class Detectors(unittest.TestCase):
    def test_high52_first_day_only(self):
        c = [100.0] * 260 + [101.0, 102.0, 103.0]
        A = PS.Arr(S(c))
        self.assertTrue(PS.high52_breakout(A, 260))
        self.assertFalse(PS.high52_breakout(A, 261))

    def test_reclaim_and_break_200(self):
        c = [100.0] * 210 + [90.0] * 20 + [105.0]
        A = PS.Arr(S(c))
        self.assertTrue(PS.break_200(A, 210))
        self.assertTrue(PS.reclaim_200(A, 230))

    def test_bull_flag(self):
        c = [50.0] * 30 + [50.0 * 1.02 ** k for k in range(1, 16)]        # pole: +35% over 15 sessions
        top = c[-1]
        c += [top * (1 - 0.005 * k) for k in range(1, 11)]                 # 10-session gentle flag
        c += [top * 1.03]
        A = PS.Arr(S(c))
        self.assertTrue(PS.bull_flag(A, len(c) - 1))

    def test_double_bottom(self):
        down = [100 - k for k in range(30)]          # 100 -> 71
        up = [71 + 1.5 * k for k in range(1, 21)]    # -> 101
        down2 = [101 - 1.5 * k for k in range(1, 21)]   # -> 71
        up2 = [71 + 1.0 * k for k in range(1, 35)]   # through 101
        c = [100.0] * 20 + down + up + down2 + up2
        A = PS.Arr(S(c))
        hits = [k for k in range(len(c)) if PS.double_bottom(A, k)]
        self.assertEqual(len(hits), 1)
        self.assertGreater(c[hits[0]], max(c[50:71]) - 1e-9)

    def test_gap_up_hold_and_nr7(self):
        c = [100.0] * 60 + [104.0]
        o = c[:-1] + [103.5]
        l = [x * 0.995 for x in c[:-1]] + [103.0]
        v = [1e7] * 60 + [3e7]
        A = PS.Arr(S(c, o=o, l=l, v=v))
        self.assertTrue(PS.gap_up_hold(A, 60))
        h = [101.0] * 10 + [100.6] + [102.0]
        lo = [99.0] * 10 + [99.6] + [100.5]
        c2 = [100.0] * 11 + [101.5]
        A2 = PS.Arr(S(c2, h=h, l=lo))
        self.assertTrue(PS.nr7_breakout(A2, 11))

    def test_no_look_ahead(self):
        c = wave(400, 100, 0.15, 60, 0.0008)
        A1 = PS.Arr(S(c))
        future = c[:300] + [x * 1.5 for x in c[300:]]
        A2 = PS.Arr(S(future))
        for k in range(200, 300):                    # every session before the change must agree
            self.assertEqual(PS.fired(A1, k), PS.fired(A2, k))


if __name__ == "__main__":
    unittest.main()
