#!/usr/bin/env python3
"""The long intraday archive (cloud/intraday/<SYMBOL>.json, see ndt/intraday.py).

    python3 tools/intraday.py seed      # Mac only: from data/upstox5m/<SYMBOL>.json (P1's cache), once
    python3 tools/intraday.py append    # cloud, every evening: add finished sessions from Yahoo (60-day window)
    python3 tools/intraday.py check     # Upstox vs Yahoo on the overlap: median gap of the 15:15 price per share
    python3 tools/intraday.py status    # days stored per share

A stored day is never rewritten. Measurement tooling; nothing here places an order.
"""

import datetime
import json
import os
import sys

import _boot  # noqa: F401
import live as L
from ndt import intraday as IA
from ndt.clock import now_ist
from ndt.util import NDTError, data_path

SYMBOLS = L.MARKET + L.PANEL


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def days_from_bars(bars, today=None, now=None):
    """Finished regular sessions in `bars` -> {date: {"o","c"}}. A session is finished when it is before `today`,
    or is today and the clock is past 15:30."""
    now = now or now_ist()
    today = today or now.date()
    out = {}
    for d, day in L.by_day(bars).items():
        if d > today or (d == today and now.time() < datetime.time(15, 30)):
            continue
        if L.price_at(day, L.END_SLOT, L.END_STALE) is None:
            continue
        row = IA.from_slots(day)
        if row:
            out[d] = row
    return out


def seed(folder=None):
    cache = data_path("upstox5m")
    for sym in SYMBOLS:
        with open(os.path.join(cache, sym + ".json"), encoding="utf-8") as fh:
            rows = json.load(fh)
        bars = [{"t": datetime.datetime.fromisoformat(r[0]), "o": r[1], "h": r[2], "l": r[3], "c": r[4], "v": r[5]}
                for r in rows]
        n = IA.merge(sym, days_from_bars(bars, today=datetime.date(2100, 1, 1)), folder)
        _say(sym, "added", n, "days")


def append(now=None, fetch=L.yahoo_bars, folder=None, symbols=SYMBOLS):
    """-> total days added. One share failing never stops the others."""
    now = now or now_ist()
    total, notes = 0, []
    for sym in symbols:
        try:
            bars, _ = fetch(sym)
            total += IA.merge(sym, days_from_bars(bars, now=now), folder)
        except NDTError as e:
            notes.append("%s: %s" % (sym, str(e)[:80]))
    return total, notes


def check(fetch=L.yahoo_bars, folder=None):
    worst = 0.0
    for sym in SYMBOLS:
        have = IA.load(sym, folder)
        bars, _ = fetch(sym)
        yahoo = days_from_bars(bars, now=now_ist())
        gaps = sorted(abs(have[d]["c"][71] / yahoo[d]["c"][71] - 1) for d in yahoo
                      if d in have and have[d]["c"][71] and yahoo[d]["c"][71])
        if gaps:
            med = gaps[len(gaps) // 2]
            worst = max(worst, med)
            _say("%-11s overlap %2d days, median gap of the 15:10 close %.4f%%" % (sym, len(gaps), 100 * med))
        else:
            _say(sym, "no overlap")
    _say("worst median gap %.4f%% (over 0.1%% means the sources disagree: do not mix silently)" % (100 * worst))
    return 0 if worst <= 0.001 else 1


def status(folder=None):
    for sym in SYMBOLS:
        d = sorted(IA.load(sym, folder))
        _say("%-11s %4d days %s" % (sym, len(d), "%s..%s" % (d[0], d[-1]) if d else ""))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "seed":
        seed()
    elif cmd == "append":
        n, notes = append()
        _say("added %d days" % n, "; ".join(notes))
    elif cmd == "check":
        return check()
    elif cmd == "status":
        status()
    else:
        _say("usage: intraday.py [seed|append|check|status]")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
