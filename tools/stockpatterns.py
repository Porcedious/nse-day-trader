#!/usr/bin/env python3
"""Stock pattern test (nse-stockpatterns, EXP-15): do the chart patterns of ndt/patterns_stock.py pick shares that
beat the other shares of their universe? Learned on cheap shares first, as Utkarsh asked; costly shares and all
shares only test what the cheap shares chose.

    python3 tools/stockpatterns.py run          # every event 2005-2026, all branches -> data/lab/stockpatterns.json
    python3 tools/stockpatterns.py show
    python3 tools/stockpatterns.py today [--cap 100]   # patterns completing at the latest close in the funnel
    python3 tools/stockpatterns.py dist         # outcome ranges per pattern (beat share, median, 10th/90th
                                                #   percentile, worst) -> data/lab/stockpatterns-dist.json

Universes (point in time, from the latest month end on or before the event):
  cheap100 / cheap150   the Under-Rs-100 funnel (ndt/funnel.py) with a Rs 100 or Rs 150 cap
  costly100 / costly150 the 500 most traded shares (Market.liquidity) whose raw close is ABOVE that cap
  all500                the 500 most traded shares, any price
Event: a pattern completes at session k's close (first session only; the same pattern on the same share less than
h sessions after the last counted one is ignored). Outcome: buy at the next open, value at the close h sessions
later (h = 20, 60), minus the equal-weight average of the same return for every member of that universe that day
("excess"). t-statistics use one number per event day (the day's average excess), so same-day events are not
counted as independent. A share that stops trading is valued at its last close.
Costs (shown, not in the excess): Upstox delivery round trip 3.05% at Rs 2,500 a position, 1.64% at Rs 5,000,
0.51% at Rs 25,000, plus 0.50% slippage (0.25% a side) for these shares.

Decision path (EXP-15, registered before the first run):
  A  learn on cheap shares: a bullish pattern is CHOSEN when its 2005-2018 excess on cheapXXX is > 0 with t >= 2
     (a bearish one when < 0 with t <= -2); it is KEPT when its 2019+ excess on cheapXXX has the same sign with
     |t| >= 2; it TRANSFERS when its 2019+ excess on costlyXXX has the same sign with |t| >= 2.
  B  fallback, all stocks: if no pattern is kept in A (for the Rs 100 cap), the same choose/keep steps on all500.
  Worth trading at a size: kept AND 2019+ excess minus that size's costs and slippage > 0.
Exit code 0 on success, 1 on an error.
"""

import argparse
import bisect
import datetime
import json
import math
import os
import time

import _boot  # noqa: F401
from ndt import funnel as FN
from ndt import history as H
from ndt import lab as L
from ndt import patterns_stock as PS
from ndt.util import DISCLAIMER, NDTError, data_path, write_json

OUT = data_path("lab", "stockpatterns.json")
DIST = data_path("lab", "stockpatterns-dist.json")
FIRST = datetime.date(2005, 1, 1)
DEV_END = "2018-12-31"
HORIZONS = (20, 60)
CAPS = (100.0, 150.0)
COSTS = {"Rs 2,500": 0.0305, "Rs 5,000": 0.0164, "Rs 25,000": 0.0051}
SLIPPAGE = 0.005
T_MIN = 2.0
BREAKOUT_GATE = {"high52_breakout", "darvas_breakout", "vcp_breakout", "cup_handle", "bull_flag"}


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def month_universes(mkt):
    """{month-end day index: {universe name: set(symbols)}} for every month end from 2004 on."""
    p = mkt.p
    out = {}
    for i in mkt.month_ends:
        if p.dates[i] < FIRST - datetime.timedelta(days=40):
            continue
        u = {}
        top = mkt.liquidity(i)
        allset = set(sym for sym, _ in top)
        u["all500"] = allset
        for cap in CAPS:
            tag = "%d" % cap
            u["cheap" + tag] = set(sym for sym, _ in FN.members(p, i, FN.FLOOR, cap))
            u["costly" + tag] = set(sym for sym in allset if p.series[sym].raw[p.series[sym].upto(i)] > cap)
        out[i] = u
    return out


def universe_at(mu, me_list, i):
    j = bisect.bisect_right(me_list, i) - 1
    return mu[me_list[j]] if j >= 0 else {}


def fwd(s, k, h):
    """Next-open to close h sessions later for Series s from session k (None without a next session)."""
    if k + 1 >= len(s):
        return None
    k2 = min(k + h, len(s) - 1)
    o = s.o[k + 1]
    return s.c[k2] / o - 1 if o > 0 else None


def scan(mkt, mu, progress=None):
    """All events: [(pattern, symbol, day index, {universe names}, {h: forward return})]."""
    p = mkt.p
    me_list = sorted(mu)
    members = set()
    for u in mu.values():
        for v in u.values():
            members |= v
    events = []
    t0 = time.time()
    for n, sym in enumerate(sorted(members)):
        s = p.series[sym]
        A = PS.Arr(s)
        max5 = [None] * 5 + [max(A.c[k - 5:k]) for k in range(5, len(s))]
        last = {}
        for k in range(260, len(s)):
            i = s.day[k]
            if p.dates[i] < FIRST:
                continue
            u = universe_at(mu, me_list, i)
            inside = [name for name, v in u.items() if sym in v]
            if not inside:
                continue
            names = PS.ALL if A.c[k] > max5[k] else [x for x in PS.ALL if x not in BREAKOUT_GATE]
            for pat in PS.fired(A, k, names):
                prev = last.get(pat)
                if prev is not None and k - prev < min(HORIZONS):
                    continue
                last[pat] = k
                events.append((pat, sym, i, inside, {h: fwd(s, k, h) for h in HORIZONS}))
        if progress and n % 200 == 0:
            progress("scanned %d of %d shares, %d events (%.0f s)" % (n, len(members), len(events), time.time() - t0))
    return events


class Bench:
    """Equal-weight average forward return of a universe's members on a day (cached)."""

    def __init__(self, mkt, mu):
        self.p, self.mu, self.me = mkt.p, mu, sorted(mu)
        self.cache = {}

    def avg(self, name, i, h):
        key = (name, i, h)
        if key not in self.cache:
            xs = []
            for sym in universe_at(self.mu, self.me, i).get(name, ()):
                s = self.p.series[sym]
                k = s.upto(i)
                if k is not None and s.day[k] == i:
                    f = fwd(s, k, h)
                    if f is not None:
                        xs.append(f)
            self.cache[key] = sum(xs) / len(xs) if xs else None
        return self.cache[key]


def stats(rows):
    """rows [(day, excess)] -> mean excess, t over day-averages, events, days, share beating."""
    if not rows:
        return {"events": 0, "days": 0, "excess": None, "t": None, "beat_share": None}
    by = {}
    for d, x in rows:
        by.setdefault(d, []).append(x)
    days = [sum(v) / len(v) for v in by.values()]
    n = len(days)
    m = sum(days) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in days) / (n - 1)) if n > 1 else 0.0
    return {"events": len(rows), "days": n, "excess": sum(x for _, x in rows) / len(rows),
            "t": (m / sd * math.sqrt(n)) if sd > 0 else None, "beat_share": sum(1 for _, x in rows if x > 0) / len(rows)}


def evaluate(events, bench, dates):
    """{universe: {pattern: {h: {dev: stats, held: stats}}}}."""
    out = {}
    for pat, sym, i, inside, f in events:
        half = "dev" if dates[i].isoformat() <= DEV_END else "held"
        for name in inside:
            for h in HORIZONS:
                if f[h] is None:
                    continue
                b = bench.avg(name, i, h)
                if b is None:
                    continue
                out.setdefault(name, {}).setdefault(pat, {}).setdefault(h, {"dev": [], "held": []})[half].append(
                    (i, f[h] - b))
    return {u: {pat: {h: {half: stats(rows) for half, rows in by.items()} for h, by in hs.items()}
                for pat, hs in pats.items()} for u, pats in out.items()}


def _sign_ok(st, bullish):
    if st["excess"] is None or st["t"] is None or st["days"] < 5:
        return False
    return (st["t"] >= T_MIN) if bullish else (st["t"] <= -T_MIN)


def decide(res):
    """The registered decision path."""
    out = {}
    for cap in ("100", "150"):
        cheap, costly = res.get("cheap" + cap, {}), res.get("costly" + cap, {})
        rows = []
        for pat in PS.ALL:
            bull = pat in PS.BULLISH
            for h in HORIZONS:
                st = cheap.get(pat, {}).get(h)
                if not st:
                    continue
                chosen = _sign_ok(st["dev"], bull)
                kept = chosen and _sign_ok(st["held"], bull)
                tr = costly.get(pat, {}).get(h)
                transfers = kept and bool(tr) and _sign_ok(tr["held"], bull)
                worth = {}
                if kept and bull:
                    for size, c in COSTS.items():
                        worth[size] = st["held"]["excess"] - c - SLIPPAGE > 0
                rows.append({"pattern": pat, "h": h, "chosen": chosen, "kept": kept, "transfers": transfers,
                             "worth_trading": worth})
        out["A" + cap] = rows
    kept100 = [r for r in out["A100"] if r["kept"]]
    allr = res.get("all500", {})
    rows = []
    for pat in PS.ALL:
        bull = pat in PS.BULLISH
        for h in HORIZONS:
            st = allr.get(pat, {}).get(h)
            if not st:
                continue
            chosen = _sign_ok(st["dev"], bull)
            kept = chosen and _sign_ok(st["held"], bull)
            worth = {size: st["held"]["excess"] - c - SLIPPAGE > 0 for size, c in COSTS.items()} if kept and bull else {}
            rows.append({"pattern": pat, "h": h, "chosen": chosen, "kept": kept, "worth_trading": worth})
    out["B"] = rows
    out["B_is_the_result"] = not kept100
    out["tests"] = sum(len(v) for k, v in out.items() if isinstance(v, list))
    return out


def cmd_run(a):
    t0 = time.time()
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    mkt = L.Market(p)
    mu = month_universes(mkt)
    _say("universes: %d month ends (%.0f s)" % (len(mu), time.time() - t0))
    events = scan(mkt, mu, progress=_say)
    _say("events: %d (%.0f s)" % (len(events), time.time() - t0))
    bench = Bench(mkt, mu)
    res = evaluate(events, bench, p.dates)
    dec = decide(res)
    counts = {}
    for pat, *_ in events:
        counts[pat] = counts.get(pat, 0) + 1
    doc = {"registration": "EXP-15", "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "data": {"first": FIRST.isoformat(), "last": p.dates[-1].isoformat(), "events": len(events),
                    "by_pattern": counts},
           "dev_end": DEV_END, "costs": COSTS, "slippage": SLIPPAGE, "results": {
               u: {pat: {str(h): v for h, v in hs.items()} for pat, hs in pats.items()} for u, pats in res.items()},
           "decision": dec, "source": "NSE bhavcopy (end of day), simulated"}
    write_json(OUT, doc)
    _print(doc)
    return 0


def _fmt(st):
    if not st or st["excess"] is None:
        return "%-26s" % "n/a"
    return "%+6.2f%% t %5s (%4d ev)" % (100 * st["excess"], "%.1f" % st["t"] if st["t"] is not None else "n/a",
                                       st["events"])


def _print(doc):
    _say("EXP-15 stock patterns: %s events %s..%s; development to %s. Excess = vs the same-day universe average." % (
        doc["data"]["events"], doc["data"]["first"], doc["data"]["last"], doc["dev_end"]))
    for u in ("cheap100", "costly100", "cheap150", "costly150", "all500"):
        r = doc["results"].get(u, {})
        _say("")
        _say("[%s]" % u)
        for pat in PS.ALL:
            for h in ("20", "60"):
                st = r.get(pat, {}).get(h)
                if st:
                    _say("  %-16s %2s  dev %s | held %s" % (pat, h, _fmt(st["dev"]), _fmt(st["held"])))
    d = doc["decision"]
    _say("")
    for br in ("A100", "A150"):
        ch = [r for r in d[br] if r["chosen"]]
        kp = [r for r in d[br] if r["kept"]]
        _say("%s: chosen on 2005-2018 cheap shares: %s; kept on 2019+: %s; transfer to costly shares: %s" % (
            br, ", ".join("%s/%d" % (r["pattern"], r["h"]) for r in ch) or "none",
            ", ".join("%s/%d" % (r["pattern"], r["h"]) for r in kp) or "none",
            ", ".join("%s/%d" % (r["pattern"], r["h"]) for r in kp if r["transfers"]) or "none"))
        for r in kp:
            if r["worth_trading"]:
                _say("   %s/%d worth trading after costs at: %s" % (r["pattern"], r["h"], ", ".join(
                    k for k, v in r["worth_trading"].items() if v) or "no size"))
    kb = [r for r in d["B"] if r["kept"]]
    _say("B (all 500 shares)%s: chosen %s; kept %s" % (
        " = THE RESULT (nothing kept on cheap shares)" if d["B_is_the_result"] else " (information only)",
        ", ".join("%s/%d" % (r["pattern"], r["h"]) for r in d["B"] if r["chosen"]) or "none",
        ", ".join("%s/%d" % (r["pattern"], r["h"]) for r in kb) or "none"))
    _say("%d choose/keep tests in all; at |t| >= 2 about 1 in 20 can pass by chance." % d["tests"])


def cmd_show(a):
    if not os.path.exists(OUT):
        raise NDTError("run tools/stockpatterns.py run first")
    with open(OUT, encoding="utf-8") as fh:
        _print(json.load(fh))
    _say(DISCLAIMER)
    return 0


def _q(xs, f):
    return xs[min(len(xs) - 1, int(f * len(xs)))] if xs else None


def cmd_dist(a):
    """The same events as `run` (same scan, same benchmark), summarised as ranges for research notes. Adds nothing to
    EXP-15's decision; it only describes the spread behind each average."""
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    mkt = L.Market(p)
    mu = month_universes(mkt)
    events = scan(mkt, mu, progress=_say)
    bench = Bench(mkt, mu)
    acc = {}
    for pat, sym, i, inside, f in events:
        half = "dev" if p.dates[i].isoformat() <= DEV_END else "held"
        for name in inside:
            for h in HORIZONS:
                if f[h] is None:
                    continue
                b = bench.avg(name, i, h)
                if b is None:
                    continue
                acc.setdefault((name, pat, h, half), []).append((f[h] - b, f[h]))
    out = {}
    for (name, pat, h, half), rows in acc.items():
        ex = sorted(x for x, _ in rows)
        raw = sorted(r for _, r in rows)
        out.setdefault(name, {}).setdefault(pat, {}).setdefault(str(h), {})[half] = {
            "events": len(rows), "beat_universe": sum(1 for x in ex if x > 0) / len(ex),
            "excess_median": _q(ex, 0.5), "excess_p10": _q(ex, 0.1), "excess_p90": _q(ex, 0.9),
            "return_median": _q(raw, 0.5), "return_p10": _q(raw, 0.1), "return_worst": raw[0], "return_best": raw[-1],
            "positive_share": sum(1 for r in raw if r > 0) / len(raw)}
    write_json(DIST, {"created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "dev_end": DEV_END,
                      "note": "ranges of the EXP-15 events; returns are next open to the close h sessions later, "
                              "before costs", "dist": out})
    _say("saved %s" % DIST)
    return 0


def cmd_today(a):
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    i = len(p.dates) - 1
    cap = float(a.cap or 100)
    res = None
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as fh:
            res = json.load(fh)
    hits = []
    for sym, f in FN.members(p, i, FN.FLOOR, cap):
        s = p.series[sym]
        k = s.upto(i)
        if s.day[k] != i:
            continue
        for pat in PS.fired(PS.Arr(s), k):
            hits.append((sym, pat, f))
    _say("Patterns completing at the close of %s in the Rs 20-%g funnel: %d" % (p.dates[i], cap, len(hits)))
    for sym, pat, f in hits:
        line = "  %-12s %-16s close %.2f" % (sym, pat, f["close"])
        if res:
            st = res["results"].get("cheap%d" % cap, {}).get(pat, {}).get("60", {}).get("held")
            if st and st["excess"] is not None:
                line += "  | 2019+ record (60 sessions): %+.2f%% vs the funnel, t %s, %d events" % (
                    100 * st["excess"], "%.1f" % st["t"] if st["t"] is not None else "n/a", st["events"])
        _say(line)
    _say("A pattern is a reason to research, not to buy. " + DISCLAIMER)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("show")
    sub.add_parser("dist")
    q = sub.add_parser("today")
    q.add_argument("--cap", type=float)
    a = ap.parse_args()
    return {"run": cmd_run, "show": cmd_show, "today": cmd_today, "dist": cmd_dist}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
