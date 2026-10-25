"""Stock chart-pattern library (HANDOFF 10.2, tested in EXP-15). Each detector is a pure function of one share's
ADJUSTED daily open/high/low/close and traded value, read at the close of session k using sessions <= k only, and
returns True on the FIRST session the pattern completes (its breakout/breakdown day). The definitions below were
written before any test was run; tuning them on results would be data mining.

Sources for the shapes (definitions simplified to exact rules here): Bulkowski, Encyclopedia of Chart Patterns (US,
before costs); Lo, Mamaysky & Wang (2000) local-extrema method; Darvas, How I Made $2,000,000 in the Stock Market
(boxes); Minervini, Trade Like a Stock Market Wizard (VCP); George & Hwang (2004) 52-week high; Crabel (NR7).
BennyThadikaran/stock-pattern (GPL) was read for ideas only, no code copied.

Swing points: a local low (high) at session j is a close that is the lowest (highest) of closes j-5..j+5; it is only
known at session j+5, so a detector at k uses swing points with j <= k-5.

Bullish (EXP-15 tests these):
  high52_breakout   close above the highest close of the previous 251 sessions, the previous close was not
  darvas_breakout   box = sessions k-20..k-1; box top (highest high) set within its first 10 sessions and within 2%
                    of the 252-session high; box depth (top - lowest low) / top <= 15%; close above the box top
  vcp_breakout      sessions k-60..k-1 in three 20-session parts; each part's depth (high - low) / high smaller than
                    the one before, the last <= 10%; close 60 sessions ago above its 200-session average and the
                    50-session average above the 200 at k-1; close above the last part's high on traded value >= 1.5x
                    its 50-session average
  cup_handle        left rim = highest close of k-150..k-40; cup bottom 12-35% below it, at least 30 sessions after the
                    rim; right rim = highest close of k-25..k-5, within 5% of the left rim; the handle (right rim to
                    k-1) stays in the upper half of the cup and falls no more than 12%; close above the handle's high
  double_bottom     two swing lows within 4% of each other, 15-90 sessions apart, both in k-120..k-5, with a swing high
                    between them at least 10% above the higher low; close crosses above that swing high
  inverse_hs        three swing lows in k-150..k-5: the middle (head) at least 5% below both shoulders, shoulders within
                    8% of each other; neckline = the higher of the two swing highs between them; close crosses above
  ascending_tri     in k-40..k-1 at least two swing highs within 2% of each other (flat top = their highest) and two
                    swing lows, the later at least 3% above the earlier; close above the flat top
  bull_flag         pole: close k-10 at least 20% above close k-25; flag k-10..k-1: range <= 12% of its high and close
                    k-1 <= close k-10; close above the flag's highest high
  reclaim_200       close crosses above the 200-session average
  golden_cross      the 50-session average crosses above the 200-session average
  gap_up_hold       open >= 3% above the previous close, the low stays above the previous close, close >= open, traded
                    value >= 2x its 50-session average
  nr7_breakout      session k-1 had the narrowest high-low range of the last 7 and was inside session k-2's range;
                    close above session k-1's high
Bearish warnings (shown, tested as "avoid" signals):
  double_top        mirror of double_bottom (two swing highs within 4%, a swing low >= 10% below the lower one between;
                    close crosses below that swing low)
  hs_top            mirror of inverse_hs
  break_200         close crosses below the 200-session average
"""

import bisect

BULLISH = ("high52_breakout", "darvas_breakout", "vcp_breakout", "cup_handle", "double_bottom", "inverse_hs",
           "ascending_tri", "bull_flag", "reclaim_200", "golden_cross", "gap_up_hold", "nr7_breakout")
BEARISH = ("double_top", "hs_top", "break_200")
ALL = BULLISH + BEARISH
SWING = 5


class Arr:
    """Precomputed arrays for one Series (adjusted prices): moving averages, rolling extremes and swing points."""

    def __init__(self, s):
        self.o, self.h, self.l, self.c, self.v = list(s.o), list(s.h), list(s.l), list(s.c), list(s.value)
        n = len(self.c)
        self.n = n
        self.sma50 = _sma(self.c, 50)
        self.sma200 = _sma(self.c, 200)
        self.v50 = _sma(self.v, 50)
        self.maxc251_prev = [None] + _rolling(self.c, 251, max)[:-1]        # highest close of the previous 251
        self.maxh252_prev = [None] + _rolling(self.h, 252, max)[:-1]
        self.lows, self.highs = _swings(self.c, SWING)

    def swing_lows(self, lo, hi):
        """Swing-low indices j with lo <= j <= hi."""
        a, b = bisect.bisect_left(self.lows, lo), bisect.bisect_right(self.lows, hi)
        return self.lows[a:b]

    def swing_highs(self, lo, hi):
        a, b = bisect.bisect_left(self.highs, lo), bisect.bisect_right(self.highs, hi)
        return self.highs[a:b]


def _sma(xs, n):
    out = [None] * len(xs)
    t = 0.0
    for k, x in enumerate(xs):
        t += x
        if k >= n:
            t -= xs[k - n]
        if k >= n - 1:
            out[k] = t / n
    return out


def _rolling(xs, n, fn):
    from collections import deque
    dq, out = deque(), []
    better = (lambda a, b: a >= b) if fn is max else (lambda a, b: a <= b)
    for k, x in enumerate(xs):
        while dq and better(x, xs[dq[-1]]):
            dq.pop()
        dq.append(k)
        if dq[0] <= k - n:
            dq.popleft()
        out.append(xs[dq[0]] if k >= n - 1 else None)
    return out


def _swings(c, w):
    lows, highs = [], []
    for j in range(w, len(c) - w):
        win = c[j - w:j + w + 1]
        if c[j] == min(win) and c[j] < c[j - 1]:
            lows.append(j)
        if c[j] == max(win) and c[j] > c[j - 1]:
            highs.append(j)
    return lows, highs


def _cross_above(a, line, k):
    return line[k] is not None and line[k - 1] is not None and a[k] > line[k] and a[k - 1] <= line[k - 1]


# ---------------------------------------------------------------- detectors: f(A, k) -> bool

def high52_breakout(A, k):
    m, mp = A.maxc251_prev[k], A.maxc251_prev[k - 1]
    return m is not None and mp is not None and A.c[k] > m and not A.c[k - 1] > mp


def darvas_breakout(A, k):
    if k < 260:
        return False
    lo, hi = k - 20, k - 1
    hs = A.h[lo:hi + 1]
    top = max(hs)
    j = lo + hs.index(top)
    bottom = min(A.l[lo:hi + 1])
    yr = A.maxh252_prev[k]
    return (j - lo < 10 and yr is not None and top >= 0.98 * yr and (top - bottom) / top <= 0.15
            and A.c[k] > top and A.c[k - 1] <= top)


def vcp_breakout(A, k):
    if k < 260 or A.sma200[k - 60] is None or A.sma50[k - 1] is None or A.v50[k - 1] is None:
        return False
    depths, last_high = [], None
    for part in range(3):
        a, b = k - 60 + 20 * part, k - 60 + 20 * part + 19
        hi, lo = max(A.h[a:b + 1]), min(A.l[a:b + 1])
        depths.append((hi - lo) / hi)
        last_high = hi
    return (depths[0] > depths[1] > depths[2] and depths[2] <= 0.10
            and A.c[k - 60] > A.sma200[k - 60] and A.sma50[k - 1] > A.sma200[k - 1]
            and A.c[k] > last_high and A.c[k - 1] <= last_high and A.v[k] >= 1.5 * A.v50[k - 1])


def cup_handle(A, k):
    if k < 160:
        return False
    c = A.c
    seg = c[k - 150:k - 39]
    left = max(seg)
    a = k - 150 + seg.index(left)
    rseg = c[k - 25:k - 4]
    right = max(rseg)
    r = k - 25 + rseg.index(right)
    if r - a < 30 or abs(right / left - 1) > 0.05:
        return False
    bottom = min(c[a:r + 1])
    depth = 1 - bottom / left
    if not (0.12 <= depth <= 0.35):
        return False
    handle_low = min(A.l[r:k])
    if handle_low < bottom + 0.5 * (left - bottom) or handle_low < right * 0.88:
        return False
    top = max(A.h[r:k])
    return c[k] > top and c[k - 1] <= top


def _double(A, k, lows=True):
    c = A.c
    pts = A.swing_lows(k - 120, k - SWING) if lows else A.swing_highs(k - 120, k - SWING)
    for x in range(len(pts) - 1, 0, -1):
        j2 = pts[x]
        for y in range(x - 1, -1, -1):
            j1 = pts[y]
            gap = j2 - j1
            if gap < 15:
                continue
            if gap > 90:
                break
            if abs(c[j2] / c[j1] - 1) > 0.04:
                continue
            mids = A.swing_highs(j1 + 1, j2 - 1) if lows else A.swing_lows(j1 + 1, j2 - 1)
            if not mids:
                continue
            if lows:
                m = max(c[j] for j in mids)
                if m < 1.10 * max(c[j1], c[j2]):
                    continue
                return c[k] > m and c[k - 1] <= m
            m = min(c[j] for j in mids)
            if m > 0.90 * min(c[j1], c[j2]):
                continue
            return c[k] < m and c[k - 1] >= m
        return False
    return False


def double_bottom(A, k):
    return k >= 30 and _double(A, k, True)


def double_top(A, k):
    return k >= 30 and _double(A, k, False)


def _hs(A, k, inverse=True):
    if k < 160:
        return False
    c = A.c
    pts = A.swing_lows(k - 150, k - SWING) if inverse else A.swing_highs(k - 150, k - SWING)
    if len(pts) < 3:
        return False
    ls, hd, rs = pts[-3], pts[-2], pts[-1]
    if inverse:
        if not (c[hd] <= 0.95 * c[ls] and c[hd] <= 0.95 * c[rs] and abs(c[rs] / c[ls] - 1) <= 0.08):
            return False
        mids = A.swing_highs(ls + 1, rs - 1)
        if not mids:
            return False
        neck = max(c[j] for j in mids)
        return c[k] > neck and c[k - 1] <= neck
    if not (c[hd] >= 1.05 * c[ls] and c[hd] >= 1.05 * c[rs] and abs(c[rs] / c[ls] - 1) <= 0.08):
        return False
    mids = A.swing_lows(ls + 1, rs - 1)
    if not mids:
        return False
    neck = min(c[j] for j in mids)
    return c[k] < neck and c[k - 1] >= neck


def inverse_hs(A, k):
    return _hs(A, k, True)


def hs_top(A, k):
    return _hs(A, k, False)


def ascending_tri(A, k):
    if k < 50:
        return False
    c = A.c
    hs = A.swing_highs(k - 40, k - 5)
    ls = A.swing_lows(k - 40, k - 5)
    if len(hs) < 2 or len(ls) < 2:
        return False
    tops = [c[j] for j in hs]
    flat = max(tops)
    if sum(1 for t in tops if t >= 0.98 * flat) < 2:
        return False
    if not c[ls[-1]] >= 1.03 * c[ls[0]]:
        return False
    return c[k] > flat and c[k - 1] <= flat


def bull_flag(A, k):
    if k < 30:
        return False
    c = A.c
    if c[k - 10] < 1.20 * c[k - 25]:
        return False
    fh, fl = max(A.h[k - 10:k]), min(A.l[k - 10:k])
    if (fh - fl) / fh > 0.12 or c[k - 1] > c[k - 10]:
        return False
    return c[k] > fh and c[k - 1] <= fh


def reclaim_200(A, k):
    return _cross_above(A.c, A.sma200, k)


def break_200(A, k):
    s = A.sma200
    return s[k] is not None and s[k - 1] is not None and A.c[k] < s[k] and A.c[k - 1] >= s[k - 1]


def golden_cross(A, k):
    return _cross_above(A.sma50, A.sma200, k) if A.sma50[k] is not None and A.sma50[k - 1] is not None else False


def gap_up_hold(A, k):
    v50 = A.v50[k - 1]
    return (v50 is not None and A.o[k] >= 1.03 * A.c[k - 1] and A.l[k] > A.c[k - 1] and A.c[k] >= A.o[k]
            and A.v[k] >= 2 * v50)


def nr7_breakout(A, k):
    if k < 8:
        return False
    rng = [A.h[j] - A.l[j] for j in range(k - 7, k)]
    inside = A.h[k - 1] <= A.h[k - 2] and A.l[k - 1] >= A.l[k - 2]
    return rng[-1] == min(rng) and inside and A.c[k] > A.h[k - 1]


DETECTORS = {name: globals()[name] for name in ALL}


def fired(A, k, names=ALL):
    """Names of the patterns that complete at session k."""
    if k < 2:
        return []
    return [n for n in names if DETECTORS[n](A, k)]
