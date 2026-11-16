"""Forecast maths shared by the adaptive layer (EXP-24) and its backtest, on archive-shaped sessions
({"o": open, "c": [72 slot closes or None]}, see ndt/intraday.py). The numbers match tools/live.py's EXP-18
`forecast()` (same stale rules, same shrink) with the look-back as a parameter; tests/test_adaptive.py checks that.
Pure functions, standard library only."""

import math

from . import costs as C

END_SLOT = 71
STALE = 6               # a price "at" a slot = the latest close within 6 slots (30 minutes) before it
END_STALE = 2           # the 15:15 price comes from slot 71, 70 or 69
MIN_SESSIONS = 20
SHRINK = 10
POSITION = 5000.0
TICK = 0.05


def sign(x):
    return 1 if x > 0 else -1 if x < 0 else 0


def px_at(c, slot, stale=STALE):
    for k in range(slot, max(slot - stale, 0) - 1, -1):
        if c[k] is not None:
            return c[k]
    return None


def quantile(sorted_xs, q):
    if not sorted_xs:
        return None
    pos = q * (len(sorted_xs) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


def pairs_for(rows, slot):
    """[(ratio 15:15 / price at slot, sign of (price at slot - open))] for past session rows (oldest first)."""
    out = []
    for r in rows:
        at, end, op = px_at(r["c"], slot), px_at(r["c"], END_SLOT, END_STALE), r["o"]
        if at and end and op:
            out.append((end / at, sign(at - op)))
    return out


def hist_from_pairs(pairs, price, open_today):
    """-> None (fewer than MIN_SESSIONS) or {"n", "p_hist", "p_morn", "logs" (sorted log ratios)}."""
    if len(pairs) < MIN_SESSIONS:
        return None
    s = sign(price - open_today)
    same = [r for r, m in pairs if m == s] if s else [r for r, _ in pairs]
    up_all = sum(1 for r, _ in pairs if r > 1)
    up_same = sum(1 for r in same if r > 1)
    return {"n": len(pairs), "p_hist": up_all / len(pairs),
            "p_morn": (up_same + 0.5 * SHRINK) / (len(same) + SHRINK),
            "logs": sorted(math.log(r) for r, _ in pairs)}


def hist_forecast(rows, slot, price, open_today):
    return hist_from_pairs(pairs_for(rows, slot), price, open_today)


def qty_for(price):
    return max(1, int(POSITION // price))


def net_pnl(qty, buy, sell):
    return qty * (sell - buy) - C.round_trip(qty, buy, sell)["total"]


def breakeven_move(price):
    """Log move needed for whole shares (about Rs 5,000) to clear Upstox intraday charges, or None if even +20%
    would not. Bisection on the sell price (net P&L rises with it)."""
    qty = qty_for(price)
    lo, hi = price, price * 1.2
    if net_pnl(qty, price, hi) <= 0:
        return None
    for _ in range(30):
        mid = (lo + hi) / 2
        if net_pnl(qty, price, mid) > 0:
            hi = mid
        else:
            lo = mid
    return math.log(hi / price)


def p_profit(logs, price):
    """Share of the past log moves that would have cleared the charges."""
    be = breakeven_move(price)
    if be is None or not logs:
        return 0.0
    return sum(1 for m in logs if m > be) / len(logs)


def tick_round(x):
    return round(round(x / TICK) * TICK, 2)
