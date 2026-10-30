"""EXP-11b / EXP-14b: re-check the trend rule (EXP-11 index_trend) and the NIFTY pattern test (EXP-14) with fair
NIFTYBEES opening prices (registered in EXPERIMENTS.md before the run). Run from the repo root:

    python3 research/opens_recheck/recheck.py

NIFTYBEES's bhavcopy open is unreliable in recent years (average gap from the previous close: 2020 +1.71%, 2021
+3.02%, 2022 +1.14%, 2023-26 +0.3-0.9%, against about +0.1% before 2019, while its close-to-close moves are normal).
A "fair open" is the previous NIFTYBEES close moved by the NIFTY 50 index's own overnight change:
    fair_open(D) = close(D-1) x index_open(D) / index_close(D-1)
It exists from 2012-02-22 (the first index file is 2012-02-21); earlier sessions keep the recorded open.
Trend rule variants (Rs 2,00,000, pre-tax, the EXP-11 main setting; NIFTY buy-and-hold under the same fills):
    recorded    the recorded open (EXP-11 as run)
    fair        the fair open from 2012-02-22
    next_close  every NIFTYBEES fill at that session's close (no opening print at all)
Windows: 2003-01-01 to the end (EXP-11's) and 2012-02-22 to the end (where the fair open exists for every fill).
EXP-14: the same signals and evaluation (tools/patterns.py) with the fair open in place of the recorded one.
"""

import copy
import datetime
import json
import os
import sys
from array import array

sys.path.insert(0, "tools")
import _boot  # noqa: E402,F401
from ndt import history as H  # noqa: E402
from ndt import lab as L  # noqa: E402

OUT = os.path.join("research", "opens_recheck", "result.json")
FAIR_FROM = datetime.date(2012, 2, 22)
CAPITAL = 200000.0


def index_ohlc():
    out = {}
    for d in H.stored_days("index"):
        n = (H.load_day("index", d).get("rows") or {}).get("Nifty 50")
        if n and n[0] and n[3]:
            out[d] = (float(n[0]), float(n[3]))
    return out


def fair_series(p, s):
    """A copy of NIFTYBEES whose opens are fair from FAIR_FROM on. -> (series, sessions changed, mean change)."""
    idx = index_ohlc()
    days = sorted(idx)
    prev_of = {days[i]: days[i - 1] for i in range(1, len(days))}
    f = copy.copy(s)
    f.o = array("d", s.o)
    changed, diffs = 0, []
    for k in range(1, len(s)):
        d = p.dates[s.day[k]]
        if d < FAIR_FROM or d not in idx or d not in prev_of:
            continue
        o_idx, _ = idx[d]
        _, c_prev_idx = idx[prev_of[d]]
        fair = s.c[k - 1] * o_idx / c_prev_idx
        diffs.append(s.o[k] / fair - 1)
        f.o[k] = fair
        changed += 1
    return f, changed, (sum(diffs) / len(diffs) if diffs else None)


def close_fill_series(s):
    f = copy.copy(s)
    f.o = array("d", s.c)
    return f


def stats(sim, dates, first):
    pts = [(i, e) for i, e in sim.curve if dates[i] >= first]
    if len(pts) < 2:
        return None
    cagr = L._cagr(pts[0][1], pts[-1][1], (dates[pts[-1][0]] - dates[pts[0][0]]).days)
    dd = L.drawdown(pts, dates)["max_dd"]
    return {"cagr": round(cagr, 4), "max_dd": round(dd, 4), "from": dates[pts[0][0]].isoformat(),
            "to": dates[pts[-1][0]].isoformat(), "buys": sim.log["buys"], "sells": sim.log["sells"]}


def trend_rule(p):
    s0 = p.series[L.NIFTY_ETF]
    fair, changed, mean_diff = fair_series(p, s0)
    variants = {"recorded": s0, "fair": fair, "next_close": close_fill_series(s0)}
    out = {"fair_sessions": changed, "recorded_open_vs_fair_mean": mean_diff, "variants": {}}
    try:
        for name, s in variants.items():
            p.series[L.NIFTY_ETF] = s
            mkt = L.Market(p)
            row = {}
            for cls in (L.IndexTrend, L.NiftyHold):
                _, sim = L.run_one(mkt, cls, CAPITAL)
                row[cls.id] = {"2003": stats(sim, mkt.dates, L.START), "2012": stats(sim, mkt.dates, FAIR_FROM)}
            out["variants"][name] = row
    finally:
        p.series[L.NIFTY_ETF] = s0
    return out


def patterns_recheck(p):
    import patterns as PT
    dates, o, c, vix = PT.load_series()
    s0 = p.series["NIFTYBEES"]
    fair, _, _ = fair_series(p, s0)
    by_date = {p.dates[fair.day[k]].isoformat(): fair.o[k] for k in range(len(fair))}
    o_fair = [by_date.get(d, x) for d, x in zip(dates, o)]
    orig = PT.evaluate(dates, o, c, PT.signals(o, c, vix))
    new = PT.evaluate(dates, o_fair, c, PT.signals(o_fair, c, vix))
    rows = []
    for pat in orig:
        for h in orig[pat]:
            a, b = orig[pat][h], new[pat][h]
            rows.append({"pattern": pat, "h": h, "recorded": a["label"], "fair": b["label"],
                         "held_excess_recorded": a["held"]["excess"], "held_excess_fair": b["held"]["excess"],
                         "held_t_fair": b["held"]["t"]})
    return {"tests": len(rows), "changed": [r for r in rows if r["recorded"] != r["fair"]], "rows": rows}


def main():
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    res = {"registration": "EXP-11b / EXP-14b", "run": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "trend_rule": trend_rule(p), "exp14": patterns_recheck(p)}
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    t = res["trend_rule"]
    print("fair opens for %d sessions; recorded open was %+.2f%% above fair on average" % (
        t["fair_sessions"], 100 * (t["recorded_open_vs_fair_mean"] or 0)))
    for name, row in t["variants"].items():
        for sid, w in row.items():
            print("  %-10s %-12s 2003+: %s | 2012+: %s" % (name, sid, "%.1f%%/yr, worst %.0f%%" % (
                100 * w["2003"]["cagr"], 100 * w["2003"]["max_dd"]) if w["2003"] else "-", "%.1f%%/yr, worst %.0f%%" % (
                100 * w["2012"]["cagr"], 100 * w["2012"]["max_dd"]) if w["2012"] else "-"))
    e = res["exp14"]
    print("EXP-14: %d tests, %d labels changed with fair opens" % (e["tests"], len(e["changed"])))
    for r in e["changed"]:
        print("  %s/%s: %s -> %s (held-out excess %+.2f%% -> %+.2f%%)" % (
            r["pattern"], r["h"], r["recorded"], r["fair"], 100 * (r["held_excess_recorded"] or 0),
            100 * (r["held_excess_fair"] or 0)))
    return 0


if __name__ == "__main__":
    _boot.run(main)
