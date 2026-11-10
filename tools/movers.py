#!/usr/bin/env python3
"""Today's movers (nse-movers, EXP-22): a watch list rebuilt every morning from what the market did yesterday.

    python3 tools/movers.py test             # the registered past-days test -> data/lab/movers.json
    python3 tools/movers.py today            # the list for the next session after the latest stored day
    python3 tools/movers.py show

The list answers "which liquid shares are likely to MOVE most today", not "which will go up". It ranks the 200 most
traded NSE shares on their usual daily range, yesterday's relative volume and yesterday's range expansion
(list A, known before the open); list B adds the size of the opening gap (known at 09:15). A share on the list is
NOT a buy signal. Source: NSE bhavcopy. Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import math
import os
import sys

import _boot  # noqa: F401
from ndt import costs as C
from ndt import history as H
from ndt.util import NDTError, data_path, write_json

OUT = data_path("lab", "movers.json")
TODAY = data_path("lab", "movers-today.json")
FIRST = datetime.date(2010, 1, 1)
UNIVERSE, TOP, LOOK, LIQ, MIN_PRICE, MAX_GAP, POSITION = 200, 10, 20, 126, 50.0, 0.20, 5000.0
PANEL = ("RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "SBIN", "ITC", "LT", "BHARTIARTL", "SUNPHARMA")


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    return 0.0 if not n else (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0)


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def _t(xs):
    n = len(xs)
    if n < 3:
        return None
    m = sum(xs) / n
    v = sum((x - m) ** 2 for x in xs) / (n - 1)
    return m / math.sqrt(v / n) if v > 0 else None


def cost_fraction(value=POSITION):
    return C.round_trip(value / 100.0, 100.0, 100.0)["total"] / value


def universe(p, i):
    """The 200 most traded EQ shares from sessions before panel day i."""
    rows = []
    for s in p.series.values():
        if s.etf:
            continue
        k = s.upto(i - 1)
        if k is None or k + 1 < LIQ or s.day[k] < i - 5 or s.raw[k] < MIN_PRICE or s.series[k:k + 1] != b"E":
            continue
        rows.append((_median(s.value[k - LIQ + 1:k + 1]), s.symbol))
    rows.sort(reverse=True)
    return [sym for _, sym in rows[:UNIVERSE]]


def features(s, k):
    """Signals for session k from sessions before it (k = len(s) gives the next, not yet traded, session)."""
    if k < LOOK + 2:
        return None
    rng = [(s.h[j] - s.l[j]) / s.c[j] for j in range(k - LOOK - 1, k) if s.c[j] > 0]
    if len(rng) < LOOK + 1:
        return None
    usual = sum(rng[1:]) / LOOK
    before = sum(rng[:-1]) / LOOK
    medv = _median(s.value[k - LOOK - 1:k - 1])
    if usual <= 0 or before <= 0 or medv <= 0:
        return None
    return {"usual": usual, "relvol": s.value[k - 1] / medv, "expand": rng[-1] / before}


def _ranks(rows, key):
    order = sorted(range(len(rows)), key=lambda j: rows[j][key])
    n = max(1, len(rows) - 1)
    for r, j in enumerate(order):
        rows[j]["r_" + key] = r / n


def score(rows, gap=False):
    for key in ("usual", "relvol", "expand") + (("gapsize",) if gap else ()):
        _ranks(rows, key)
    for r in rows:
        r["a"] = (r["r_usual"] + r["r_relvol"] + r["r_expand"]) / 3.0
        if gap:
            r["b"] = (r["r_usual"] + r["r_relvol"] + r["r_expand"] + r["r_gapsize"]) / 4.0
    return rows


def day_rows(p, i, syms):
    rows = []
    for sym in syms:
        s = p.series[sym]
        k = s.at(i)
        if k is None or s.o[k] <= 0 or s.c[k - 1] <= 0:
            continue
        f = features(s, k)
        if not f:
            continue
        gap = s.o[k] / s.c[k - 1] - 1
        if abs(gap) > MAX_GAP:
            continue
        f.update(symbol=sym, gap=gap, gapsize=abs(gap) / f["usual"], range=(s.h[k] - s.l[k]) / s.o[k],
                 ret=s.c[k] / s.o[k] - 1)
        rows.append(f)
    return score(rows, gap=True)


def run_test(p):
    cost = cost_fraction()
    start = p.day_index(FIRST) + 1
    days, syms, month, prev = [], [], None, {"a": set(), "b": set()}
    for i in range(start, len(p.dates)):
        d = p.dates[i]
        if (d.year, d.month) != month:
            month, syms = (d.year, d.month), universe(p, i)
        rows = day_rows(p, i, syms)
        if len(rows) < 100:
            continue
        rec = {"date": d.isoformat(), "uni_range": _mean([r["range"] for r in rows]),
               "uni_ret": _mean([r["ret"] for r in rows])}
        pan = [r for r in rows if r["symbol"] in PANEL]
        rec["panel_range"] = _mean([r["range"] for r in pan])
        for key in ("a", "b"):
            top = sorted(rows, key=lambda r: -r[key])[:TOP]
            names = {r["symbol"] for r in top}
            rec[key + "_range"] = _mean([r["range"] for r in top])
            rec[key + "_ret"] = _mean([r["ret"] for r in top]) - cost
            rec[key + "_new"] = len(names - prev[key]) if prev[key] else None
            prev[key] = names
            if key == "b":
                up = [r["ret"] for r in top if r["gap"] > 0]
                dn = [r["ret"] for r in top if r["gap"] < 0]
                rec["b_up_ret"] = _mean(up) - cost if up else None
                rec["b_down_ret"] = _mean(dn) - cost if dn else None
        days.append(rec)
    return days, cost


def _block(days, key):
    def part(ds):
        ratio = _mean([d[key + "_range"] for d in ds]) / _mean([d["uni_range"] for d in ds])
        rets = [d[key + "_ret"] for d in ds if d.get(key + "_ret") is not None]
        return {"range": _mean([d[key + "_range"] for d in ds]), "ratio": ratio, "ret": _mean(rets), "days": len(rets)}
    h = len(days) // 2
    diff = [d[key + "_range"] - d["uni_range"] for d in days]
    rets = [d[key + "_ret"] for d in days if d.get(key + "_ret") is not None]
    out = {"all": part(days), "first": part(days[:h]), "second": part(days[h:]), "range_t": _t(diff),
           "ret_t": _t(rets), "win_days": sum(1 for x in rets if x > 0) / float(len(rets))}
    news = [d[key + "_new"] for d in days if d.get(key + "_new") is not None]
    out["new_names_a_day"] = _mean(news)
    out["finds_movers"] = bool(out["first"]["ratio"] >= 1.25 and out["second"]["ratio"] >= 1.25
                               and (out["range_t"] or 0) >= 2)
    out["direction_edge"] = bool((out["ret_t"] or 0) >= 2 and out["first"]["ret"] > 0 and out["second"]["ret"] > 0)
    return out


def _side(days, key):
    h = len(days) // 2
    xs = [d[key] for d in days if d.get(key) is not None]
    a = [d[key] for d in days[:h] if d.get(key) is not None]
    b = [d[key] for d in days[h:] if d.get(key) is not None]
    return {"ret": _mean(xs), "t": _t(xs), "first": _mean(a), "second": _mean(b), "days": len(xs),
            "direction_edge": bool((_t(xs) or 0) >= 2 and _mean(a) > 0 and _mean(b) > 0)}


def cmd_test(a):
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    days, cost = run_test(p)
    if not days:
        raise NDTError("no days to test")
    h = len(days) // 2
    doc = {"experiment": "EXP-22", "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "from": days[0]["date"], "mid": days[h]["date"], "to": days[-1]["date"], "days": len(days),
           "charges": cost, "universe_range": _mean([d["uni_range"] for d in days]),
           "universe_ret_before_charges": _mean([d["uni_ret"] for d in days]),
           "panel_range": _mean([d["panel_range"] for d in days if d["panel_range"] is not None]),
           "list_a": _block(days, "a"), "list_b": _block(days, "b"),
           "list_b_gap_up": _side(days, "b_up_ret"), "list_b_gap_down": _side(days, "b_down_ret"),
           "source": "NSE bhavcopy, adjusted; Upstox intraday charges on Rs 5,000; slippage not included"}
    write_json(OUT, doc)
    show(doc)
    return 0


def show(doc):
    _say("EXP-22 %s .. %s (%d days; halves split at %s)" % (doc["from"], doc["to"], doc["days"], doc["mid"]))
    _say("usual day's range: all 200 shares %.2f%%, the 10 fixed panel shares %.2f%%" % (
        100 * doc["universe_range"], 100 * doc["panel_range"]))
    for key, name in (("list_a", "List A (before the open)"), ("list_b", "List B (with the opening gap)")):
        b = doc[key]
        _say("%s: range %.2f%% = %.2fx the universe (halves %.2fx / %.2fx, t %.1f); %.1f of 10 names new each day"
             % (name, 100 * b["all"]["range"], b["all"]["ratio"], b["first"]["ratio"], b["second"]["ratio"],
                b["range_t"], b["new_names_a_day"]))
        _say("   buy all ten at the open, sell at the close, after charges: %+.3f%% a day (halves %+.3f%% / %+.3f%%, "
             "t %.1f, up on %.0f%% of days) -> finds movers: %s; direction edge: %s" % (
                 100 * b["all"]["ret"], 100 * b["first"]["ret"], 100 * b["second"]["ret"], b["ret_t"],
                 100 * b["win_days"], "YES" if b["finds_movers"] else "no", "YES" if b["direction_edge"] else "no"))
    for key, name in (("list_b_gap_up", "List B, gap-up shares only"), ("list_b_gap_down", "gap-down shares only")):
        s = doc[key]
        _say("%s: %+.3f%% a day after charges (halves %+.3f%% / %+.3f%%, t %.1f) -> direction edge: %s" % (
            name, 100 * s["ret"], 100 * s["first"], 100 * s["second"], s["t"], "YES" if s["direction_edge"] else "no"))


RECORD = ("EXP-22, 4,175 days 2010-2026: shares on this list moved 1.56x as much in the day as the average of "
          "the 200 most traded (1.52x and 1.59x in the two halves). Buying all ten at the open and selling at the "
          "close LOST 0.51% a day after charges (up on 37% of days), so this is a watch list, not a buy list.")


def build(p=None):
    """The list for the session after the latest stored day."""
    p = p or H.panel_cached(first=datetime.date(2002, 1, 1))
    i = len(p.dates)
    rows = []
    for sym in universe(p, i):
        s = p.series[sym]
        if s.day[len(s) - 1] != i - 1:
            continue
        f = features(s, len(s))
        if f:
            f.update(symbol=sym, close=s.raw[len(s) - 1])
            rows.append(f)
    top = sorted(score(rows), key=lambda r: -r["a"])[:TOP]
    return {"experiment": "EXP-22", "as_of": p.dates[-1].isoformat(), "note": "likely to move most in the next "
            "session (size, not direction); not a buy list", "record": RECORD, "picks": [
                {"symbol": r["symbol"], "close": round(r["close"], 2), "usual_range_pct": round(100 * r["usual"], 2),
                 "relative_volume": round(r["relvol"], 2), "range_expansion": round(r["expand"], 2),
                 "score": round(r["a"], 3)} for r in top]}


def cmd_today(a):
    doc = build()
    write_json(TODAY, doc)
    _say("Movers list for the session after %s (size of move, not direction; not a buy list):" % doc["as_of"])
    for n, r in enumerate(doc["picks"], 1):
        _say("%2d. %-12s Rs %-9.2f usual range %.1f%%, yesterday's volume %.1fx normal, range %.1fx normal" % (
            n, r["symbol"], r["close"], r["usual_range_pct"], r["relative_volume"], r["range_expansion"]))
    return 0


def cmd_show(a):
    if not os.path.exists(OUT):
        raise NDTError("run tools/movers.py test first")
    with open(OUT, encoding="utf-8") as fh:
        show(json.load(fh))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("test", cmd_test), ("today", cmd_today), ("show", cmd_show)):
        sub.add_parser(name).set_defaults(fn=fn)
    a = ap.parse_args()
    try:
        return a.fn(a)
    except NDTError as e:
        _say("error:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
