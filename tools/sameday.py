#!/usr/bin/env python3
"""Same-day odds (nse-sameday): how often buying at the open and selling at the close actually made money, share by
share, after Upstox's intraday charges, and whether a share's good record lasted.

    python3 tools/sameday.py build            # last 12 months -> data/lab/sameday.json
    python3 tools/sameday.py show [SYMBOL]

Utkarsh asked for "all stock names which will give profit in a day from market start to market close". No rule or
model here can promise that, and this tool shows why with the real record:
  - every liquid NSE share (EQ, median traded value >= Rs 2 crore, close >= Rs 20, >= 160 sessions in the year),
    each session's open-to-close move (adjusted prices, NSE bhavcopy), counted as a win only when it beat the intraday
    round-trip charges for a Rs 5,000 position (ndt/costs.py: brokerage, STT, exchange, SEBI, stamp, GST);
  - the year split in two halves: a share's win rate in the first half against its win rate in the second, so a lucky
    streak can be told from a lasting edge.
Slippage is NOT included (it would lower every figure further). A past win rate is not a forecast.
Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import math
import os

import _boot  # noqa: F401
from ndt import costs as C
from ndt import history as H
from ndt.util import NDTError, data_path, write_json

OUT = data_path("lab", "sameday.json")
POSITION = 5000.0
MIN_VALUE, MIN_PRICE, MIN_SESSIONS = 2e7, 20.0, 160


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def cost_fraction(value=POSITION):
    return C.round_trip(value / 100.0, 100.0, 100.0)["total"] / value


def measure(p, first, mid, last_i, cost):
    """{symbol: {first: [moves], second: [moves]}} for the liquid shares, open -> close of each session."""
    out = {}
    for sym, s in p.series.items():
        if s.etf or sym.startswith("BSE:"):
            continue
        ks = [k for k in range(len(s)) if first <= s.day[k] <= last_i and s.series[k] == 69]
        if len(ks) < MIN_SESSIONS:
            continue
        vals = sorted(s.value[k] for k in ks)
        if vals[len(vals) // 2] < MIN_VALUE or s.raw[ks[-1]] < MIN_PRICE:
            continue
        a, b = [], []
        for k in ks:
            if s.o[k] > 0:
                (a if s.day[k] <= mid else b).append(s.c[k] / s.o[k] - 1)
        if len(a) >= 60 and len(b) >= 60:
            out[sym] = {"first": a, "second": b}
    return out


def summarise(moves, cost):
    def wins(xs, c):
        return sum(1 for x in xs if x > c) / float(len(xs))
    rows = {}
    for sym, m in moves.items():
        a, b = m["first"], m["second"]
        rows[sym] = {"days": len(a) + len(b), "win_before_charges": wins(a + b, 0.0), "win_after_charges": wins(a + b, cost),
                     "win_first_half": wins(a, cost), "win_second_half": wins(b, cost),
                     "avg_move": sum(a + b) / (len(a) + len(b)), "best_day": max(a + b), "worst_day": min(a + b)}
    allm = [x for m in moves.values() for x in m["first"] + m["second"]]
    n = len(rows)
    x = [r["win_first_half"] for r in rows.values()]
    y = [r["win_second_half"] for r in rows.values()]
    mx, my = sum(x) / n, sum(y) / n
    den = math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))
    corr = sum((a - mx) * (b - my) for a, b in zip(x, y)) / den if den else None
    order = sorted(rows, key=lambda k: -rows[k]["win_first_half"])
    tenth = max(10, n // 10)
    top, bottom = order[:tenth], order[-tenth:]
    avg = lambda L, f: sum(rows[k][f] for k in L) / len(L)
    return rows, {
        "shares": n, "share_days": len(allm), "win_before_charges": sum(1 for v in allm if v > 0) / len(allm),
        "win_after_charges": sum(1 for v in allm if v > cost) / len(allm), "avg_move": sum(allm) / len(allm),
        "shares_60pct_second_half": sum(1 for r in rows.values() if r["win_second_half"] >= 0.6),
        "half_correlation": corr,
        "top_tenth": {"first": avg(top, "win_first_half"), "second": avg(top, "win_second_half"), "count": len(top)},
        "bottom_tenth": {"first": avg(bottom, "win_first_half"), "second": avg(bottom, "win_second_half")},
        "streaks": [{"symbol": k, "first": rows[k]["win_first_half"], "second": rows[k]["win_second_half"]}
                    for k in order[:10]]}


def cmd_build(a):
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    last = len(p.dates) - 1
    end = p.dates[last]
    first = p.day_index(end - datetime.timedelta(days=365)) + 1
    mid = p.day_index(end - datetime.timedelta(days=182))
    cost = cost_fraction()
    rows, summ = summarise(measure(p, first, mid, last, cost), cost)
    doc = {"created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "from": p.dates[first].isoformat(),
           "mid": p.dates[mid].isoformat(), "to": end.isoformat(), "position": POSITION, "charges": cost,
           "charges_rupees": round(cost * POSITION, 2), "summary": summ, "shares": rows,
           "source": "NSE bhavcopy (end of day: open and close of each session), Upstox intraday charges; slippage "
                     "not included", "sebi": "SEBI (Jul 2024): 71% of individual intraday traders lost money in FY23"}
    write_json(OUT, doc)
    s = summ
    _say("%d liquid shares, %d share-days %s .. %s" % (s["shares"], s["share_days"], doc["from"], doc["to"]))
    _say("open -> close made money on %.1f%% of share-days before charges, %.1f%% after Rs %.2f charges per Rs %d" % (
        100 * s["win_before_charges"], 100 * s["win_after_charges"], doc["charges_rupees"], POSITION))
    _say("shares that won on 60%%+ of days in the second half: %d of %d; first-half top tenth %.1f%% -> %.1f%%" % (
        s["shares_60pct_second_half"], s["shares"], 100 * s["top_tenth"]["first"], 100 * s["top_tenth"]["second"]))
    return 0


def cmd_show(a):
    if not os.path.exists(OUT):
        raise NDTError("run tools/sameday.py build first")
    with open(OUT, encoding="utf-8") as fh:
        doc = json.load(fh)
    if a.symbol:
        r = doc["shares"].get(a.symbol.upper())
        if not r:
            raise NDTError("%s is not among the liquid shares measured" % a.symbol.upper())
        _say("%s, %s .. %s: made money open -> close on %.0f%% of %d days after charges (%.0f%% before); first half "
             "%.0f%%, second half %.0f%%; average day %+.2f%%" % (
                 a.symbol.upper(), doc["from"], doc["to"], 100 * r["win_after_charges"], r["days"],
                 100 * r["win_before_charges"], 100 * r["win_first_half"], 100 * r["win_second_half"],
                 100 * r["avg_move"]))
        return 0
    s = doc["summary"]
    _say("%.1f%% of share-days made money after charges; %d of %d shares won on 60%%+ of days lately." % (
        100 * s["win_after_charges"], s["shares_60pct_second_half"], s["shares"]))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    q = sub.add_parser("show")
    q.add_argument("symbol", nargs="?")
    a = ap.parse_args()
    return {"build": cmd_build, "show": cmd_show}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
