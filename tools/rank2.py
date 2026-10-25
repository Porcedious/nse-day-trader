#!/usr/bin/env python3
"""Cheap-share ranking with chart patterns (nse-rank2, EXP-16): learned on the Under-Rs-100 funnel, tested once on
2019 onward, then tested on costly shares (transfer); all500 is the fallback.

    python3 tools/rank2.py run         # development choice + ONE held-out run -> data/lab/rank2.json
    python3 tools/rank2.py show
    python3 tools/rank2.py picks [--top 5] [--budget 25000]

Models (ndt/rank2.py): R1 = EXP-13's M2 composite (benchmark), R2 = composite + pattern flags (+52-week-high
breakout, +cup and handle, -double top in the last 20 sessions), R3 = boosted stumps on all 12 features.
Universe: the funnel scored up to Rs 200; new buys only at or below Rs 100 (a holding that rises past Rs 100 is kept
while it ranks in the top 30%). Portfolio: top 5 at each month end (5 x Rs 5,000 from a Rs 25,000 budget: EXP-15 showed Rs 2,500 positions lose
3.05% a round trip to Upstox's flat charges), equal weight, next open, a holding stays while in the top 30%; ndt/lab.py
Sim with Rs 25,000, Upstox delivery charges, slippage, whole shares, cash 6%. Also reported at Rs 2 lakh.
Split: development 2008-2018 (learners first predict in 2010 after a 5-year burn-in from 2005), held-out 2019+.
Decision rule: EXPERIMENTS.md EXP-16. Nothing here places orders. Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import os
import subprocess
import time

import _boot  # noqa: F401
from ndt import funnel as FN
from ndt import history as H
from ndt import lab as L
from ndt import rank as R
from ndt import rank2 as R2
from ndt.util import DISCLAIMER, NDTError, ROOT, data_path, inr, load_config, write_json

OUT = data_path("lab", "rank2.json")
DEV_FIRST, DEV_LAST, HELD_FIRST = "2008-01-01", "2018-12-31", "2019-01-01"
SMALL, MAIN = 25000, 200000


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except Exception:
        return None


class Top(R.RankStyle):
    """Top N by score; new buys only from the month's buyable set; a holding stays while in the top 30% of all
    scored shares (so a share that rose past Rs 100 is not sold for rising)."""
    N = 5

    def __init__(self, sc, model, buyable=None):
        R.RankStyle.__init__(self, sc, model)
        self.buyable = buyable

    def on_close(self, sim, i):
        self._eq.append(sim.equity(i))
        s = self.sc.get(i)
        if s is None:
            return
        order = sorted(s, key=lambda x: -s[x])
        rank = {sym: n for n, sym in enumerate(order)}
        keep_n = int(self.KEEP * len(order))
        pick = [sym for sym in sim.units if rank.get(sym, 10 ** 9) < keep_n][:self.N]
        can = self.buyable.get(i) if self.buyable else None
        for sym in order:
            if len(pick) >= self.N:
                break
            if sym not in pick and (can is None or sym in can):
                pick.append(sym)
        if pick:
            sim.target({sym: 0.995 / len(pick) for sym in pick}, i, band=0.25)


def portfolio(mkt, sc, model, capital, buyable=None):
    st = Top(sc[model], model, buyable)
    si = st.start_index(mkt)
    if si is None:
        return None
    sim = L.Sim(mkt, capital)
    sim.run(st, si, len(mkt.dates) - 1)
    return sim


def period(sim, bench, mkt, first, last):
    d = mkt.dates
    f, l_ = datetime.date.fromisoformat(first), datetime.date.fromisoformat(last)
    p = L.period(sim.curve, d, f, l_)
    b = L.period(bench.curve, d, f, l_)
    if not p or not b:
        return None
    return {"cagr": p["cagr"], "max_dd": p["max_dd"], "vol": p["vol"], "sharpe": p["sharpe"],
            "bench_cagr": b["cagr"], "bench_max_dd": b["max_dd"],
            "monthly": [r for _, r in R.monthly_returns([(i, e) for i, e in sim.curve if first <= d[i].isoformat()
                                                         <= last], d)]}


def ic(months, sc, first, last):
    xs = [x for _, x in R.monthly_ic(months, sc, first, last)]
    return {"months": len(xs), "mean_ic": sum(xs) / len(xs) if xs else None, "ic_t": R.t_stat(xs)}


def universe_average(mkt, months, first, last):
    """Monthly equal-weight universe return (next open -> next month end) as an index, for the excess check."""
    out = []
    for m in months:
        if first <= m["date"] <= last:
            rs = [r for r in m["ret"] if r is not None]
            if rs:
                out.append(sum(rs) / len(rs))
    return out


def cmd_run(a):
    t0 = time.time()
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    mkt = L.Market(p)
    pc = R2.PatternCache(p)
    first_i = p.day_index(datetime.date(2005, 1, 1))
    _say("building cheap-share months (funnel Rs 20-100)...")
    cheap = R2.build_months(mkt, R2.universe_cheap, pc, first_i, progress=_say, buy_cap=FN.CAP)
    sc, models = R2.scores(cheap, progress=_say)
    cheap_buy, buyable = R2.buyable_only(cheap), R2.buy_sets(cheap)
    _say("cheap months %d (%.0f s)" % (len(cheap), time.time() - t0))
    _, bench_small = L.run_one(mkt, L.NiftyHold, SMALL)
    out = {"registration": "EXP-16", "commit": _commit(), "run_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "universe": "cheap100 (funnel Rs 20-100)", "dev": {}, "held": {}}
    for m in R2.MODELS:
        sim = portfolio(mkt, sc, m, SMALL, buyable)
        for half, (f, l_) in (("dev", (DEV_FIRST, DEV_LAST)), ("held", (HELD_FIRST, p.dates[-1].isoformat()))):
            pr = period(sim, bench_small, mkt, f, l_) if sim else None
            out[half][m] = {"ic": ic(cheap_buy, sc[m], f, l_), "portfolio": {k: v for k, v in (pr or {}).items()
                                                                         if k != "monthly"},
                            "_monthly": (pr or {}).get("monthly", [])}
    cand = max(("R2", "R3"), key=lambda m: out["dev"][m]["ic"]["ic_t"] or -9)
    out["candidate"] = cand
    # registered checks on the held-out years
    c, r1 = out["held"][cand], out["held"]["R1"]
    n = min(len(c["_monthly"]), len(r1["_monthly"]))
    srs = []
    for m in R2.MODELS:
        xs = out["held"][m]["_monthly"][:n]
        sd = R._std(xs) if len(xs) > 2 else None
        srs.append((sum(xs) / len(xs)) / sd if sd else 0.0)
    dsr = R.deflated_sharpe(srs[R2.MODELS.index(cand)], n, srs) if n > 3 else None
    pbo = R.pbo({m: out["held"][m]["_monthly"][:n] for m in R2.MODELS}, blocks=8) if n >= 16 else None
    checks = {"ic_t_ge_3": (c["ic"]["ic_t"] or 0) >= 3,
              "beats_R1_after_costs": (c["portfolio"].get("cagr") or -1) > (r1["portfolio"].get("cagr") or -1),
              "deflated_sharpe_ge_0_95": dsr is not None and dsr >= 0.95,
              "pbo_le_0_10": pbo is not None and pbo <= 0.10}
    out["checks"], out["detail"] = checks, {"deflated_sharpe": dsr, "pbo": pbo, "months": n}
    out["passes_on_cheap"] = all(checks.values())
    # transfer: the cheap-trained candidate on costly shares (2019+)
    _say("transfer test on costly shares (top 500 above Rs 100)...")
    costly = R2.build_months(mkt, R2.universe_costly, pc, first_i, progress=_say)
    sc_c, _ = R2.scores(costly, models=dict(models))
    tr_ic = ic(costly, sc_c[cand], HELD_FIRST, p.dates[-1].isoformat())
    ua = universe_average(mkt, costly, HELD_FIRST, p.dates[-1].isoformat())
    out["transfer"] = {"ic": tr_ic, "transfers": (tr_ic["ic_t"] or 0) >= 2 and (tr_ic["mean_ic"] or 0) > 0,
                       "universe_months": len(ua)}
    # fallback on all500 when the cheap test fails
    if not out["passes_on_cheap"]:
        _say("cheap-share checks failed: registered fallback on all500...")
        allm = R2.build_months(mkt, R2.universe_all, pc, first_i, progress=_say)
        sc_a, _ = R2.scores(allm)
        _, bench_main = L.run_one(mkt, L.NiftyHold, MAIN)
        fb = {}
        for m in R2.MODELS:
            sim = portfolio(mkt, sc_a, m, MAIN)
            pr = period(sim, bench_main, mkt, HELD_FIRST, p.dates[-1].isoformat()) if sim else None
            fb[m] = {"ic_dev": ic(allm, sc_a[m], DEV_FIRST, DEV_LAST),
                     "ic_held": ic(allm, sc_a[m], HELD_FIRST, p.dates[-1].isoformat()),
                     "portfolio_held": {k: v for k, v in (pr or {}).items() if k != "monthly"}}
        out["fallback_all500"] = fb
    for half in ("dev", "held"):
        for m in R2.MODELS:
            out[half][m].pop("_monthly", None)
    write_json(OUT, out)
    _print(out)
    return 0


def _print(d):
    _say("EXP-16 cheap-share ranking (%s), commit %s, run %s; candidate %s" % (d["universe"], d["commit"], d["run_at"],
                                                                              d["candidate"]))
    for half in ("dev", "held"):
        for m, v in d[half].items():
            pf = v["portfolio"]
            _say("  %-4s %-2s IC %+.3f (t %s, %d months) | top 5 at Rs 25,000: %s a year, worst fall %s | NIFTYBEES %s, %s"
                 % (half, m, v["ic"]["mean_ic"] or 0, "%.1f" % v["ic"]["ic_t"] if v["ic"]["ic_t"] is not None else "n/a",
                    v["ic"]["months"], "%+.1f%%" % (100 * pf["cagr"]) if pf.get("cagr") is not None else "n/a",
                    "%+.0f%%" % (100 * pf["max_dd"]) if pf.get("max_dd") is not None else "n/a",
                    "%+.1f%%" % (100 * pf["bench_cagr"]) if pf.get("bench_cagr") is not None else "n/a",
                    "%+.0f%%" % (100 * pf["bench_max_dd"]) if pf.get("bench_max_dd") is not None else "n/a"))
    _say("  checks: %s -> passes on cheap shares: %s" % (d["checks"], d["passes_on_cheap"]))
    t = d["transfer"]
    _say("  transfer to costly shares 2019+: IC %+.3f t %s -> %s" % (
        t["ic"]["mean_ic"] or 0, "%.1f" % t["ic"]["ic_t"] if t["ic"]["ic_t"] is not None else "n/a",
        "transfers" if t["transfers"] else "does not transfer"))
    for m, v in (d.get("fallback_all500") or {}).items():
        pf = v["portfolio_held"]
        _say("  fallback all500 %s: IC dev %+.3f t %.1f | held %+.3f t %.1f | top 5 2019+ %s, worst %s" % (
            m, v["ic_dev"]["mean_ic"] or 0, v["ic_dev"]["ic_t"] or 0, v["ic_held"]["mean_ic"] or 0,
            v["ic_held"]["ic_t"] or 0, "%+.1f%%" % (100 * pf["cagr"]) if pf.get("cagr") is not None else "n/a",
            "%+.0f%%" % (100 * pf["max_dd"]) if pf.get("max_dd") is not None else "n/a"))


def cmd_show(a):
    if not os.path.exists(OUT):
        raise NDTError("run tools/rank2.py run first")
    with open(OUT, encoding="utf-8") as fh:
        _print(json.load(fh))
    _say(DISCLAIMER)
    return 0


def cmd_picks(a):
    if not os.path.exists(OUT):
        raise NDTError("run tools/rank2.py run first")
    with open(OUT, encoding="utf-8") as fh:
        d = json.load(fh)
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    mkt = L.Market(p)
    pc = R2.PatternCache(p)
    i = mkt.month_ends[-1] if mkt.month_ends else len(p.dates) - 1
    months = R2.build_months(mkt, R2.universe_cheap, pc, p.day_index(datetime.date(2005, 1, 1)), buy_cap=FN.CAP)
    sc, _ = R2.scores(months)
    model = d["candidate"]
    last = max(sc[model])
    can = R2.buy_sets(months)[last]
    s = {k: v for k, v in sc[model][last].items() if k in can}
    order = sorted(s, key=lambda x: -s[x])[:a.top]
    budget = a.budget or load_config().get("budget") or SMALL
    _say("%s top %d of the Rs 20-100 funnel at the month end %s (%s; adopted: %s):" % (
        model, a.top, p.dates[last], "NSE bhavcopy, simulated rule", d["passes_on_cheap"]))
    for n, sym in enumerate(order, 1):
        ser = p.series[sym]
        k = ser.upto(last)
        _say("  %d. %-12s close %s -> %d shares for %s" % (n, sym, inr(ser.raw[k]), int(budget / a.top // ser.raw[k]),
                                                          inr(budget / a.top)))
    _say("A rule's ranking, not advice. " + DISCLAIMER)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("show")
    q = sub.add_parser("picks")
    q.add_argument("--top", type=int, default=5)
    q.add_argument("--budget", type=float)
    a = ap.parse_args()
    return {"run": cmd_run, "show": cmd_show, "picks": cmd_picks}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
