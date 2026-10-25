#!/usr/bin/env python3
"""Monthly stock ranking model (nse-rank, EXP-13): build, judge on development years, then ONE held-out test.

    python3 tools/rank.py dev          # 2008-2018: rank IC and portfolios for M1..M5; picks the candidate and the
                                       #   overlay settings from these years only -> data/lab/rank-dev.json
    python3 tools/rank.py heldout      # 2019 onward, run ONCE (refuses if data/lab/rank-heldout.json exists)
    python3 tools/rank.py show         # both results side by side
    python3 tools/rank.py picks        # today's top 10 for the candidate model (needs dev)

Split (Utkarsh: 70/30): learning and choosing on 2003-2018 (about 70% of the data), testing on 2019-01 to the
latest month (about 30%), never looked at before the held-out run. Learning models refit every January on
everything known by then (walk-forward), so the held-out predictions use only past data; the CHOICES (which
model, the overlay's volatility target) come from 2008-2018 alone. ndt/rank.py has the features and models;
EXPERIMENTS.md EXP-13 the registered decision rule. Same simulator as the Strategy Lab (ndt/lab.py Sim): next-open
fills, Upstox delivery charges, slippage, whole shares, Rs 2 lakh, idle cash 6%.
Nothing here places orders. A ranking that beat the past is not a promise. Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import math
import os
import subprocess
import time

import _boot  # noqa: F401
from ndt import history as H
from ndt import lab as L
from ndt import rank as R
from ndt.util import DISCLAIMER, NDTError, ROOT, data_path, inr, load_config, write_json

DEV = data_path("lab", "rank-dev.json")
HELD = data_path("lab", "rank-heldout.json")
CACHE = data_path("lab", "rank-scores.json")
DEV_FIRST, DEV_LAST = "2008-01-01", "2018-12-31"
HELD_FIRST = "2019-01-01"
CAPITAL = 200000
OVERLAYS = (None, "vol", "trend", "panic")
SIG_T = 3.0


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except Exception:
        return None


class Style(R.RankStyle):
    """RankStyle with the EXP-13 protection overlays:
      vol    exposure = min(1, target / book's 126-session volatility), target frozen from 2008-2018
      trend  exposure = share of NIFTYBEES' 1-, 3- and 12-month returns that beat cash (0, 1/3, 2/3, 1)
      panic  hold NIFTYBEES instead of the picks while NIFTYBEES' 504-session return is negative AND its
             126-session volatility is above the median of its own history to date (a bear, high-volatility state)"""

    def __init__(self, sc, model, overlay=None, vol_target=None):
        R.RankStyle.__init__(self, sc, model, vol_target if overlay == "vol" else None)
        self.overlay = overlay
        self.id = "rank_%s%s" % (model.lower(), "_" + overlay if overlay else "")
        self.name = "Monthly ranking %s%s" % (model, {"vol": " + volatility control", "trend": " + graded trend",
                                                      "panic": " + crash switch"}.get(overlay, ""))
        self._vols = []

    def _nb(self, sim, i):
        s = sim.series(L.NIFTY_ETF)
        return s, (s.upto(i) if s else None)

    def trend_exposure(self, sim, i):
        s, k = self._nb(sim, i)
        if k is None or k < 252:
            return 1.0
        n = 0
        for back in (21, 63, 252):
            cash = (1 + L.CASH_RATE) ** (back / 252.0) - 1
            n += s.c[k] / s.c[k - back] - 1 > cash
        return n / 3.0

    def panic(self, sim, i):
        s, k = self._nb(sim, i)
        if k is None or k < 504:
            return False
        lr = [math.log(s.c[j] / s.c[j - 1]) for j in range(k - 125, k + 1)]
        v = R._std(lr)
        self._vols.append(v)
        med = sorted(self._vols)[len(self._vols) // 2]
        return s.c[k] / s.c[k - 504] - 1 < 0 and v > med

    def on_close(self, sim, i):
        self._eq.append(sim.equity(i))
        if self.sc.get(i) is None:
            return
        if self.overlay == "panic" and self.panic(sim, i):
            sim.target({L.NIFTY_ETF: 0.995}, i, band=0.25)
            return
        s = self.sc[i]
        order = sorted(s, key=lambda x: -s[x])
        rank = {sym: n for n, sym in enumerate(order)}
        keep_n = int(self.KEEP * len(order))
        pick = [sym for sym in sim.units if sym != L.NIFTY_ETF and rank.get(sym, 10 ** 9) < keep_n][:self.N]
        for sym in order:
            if len(pick) >= self.N:
                break
            if sym not in pick:
                pick.append(sym)
        x = 0.995
        if self.overlay == "vol":
            x *= self.exposure(sim, i)
        elif self.overlay == "trend":
            x *= self.trend_exposure(sim, i)
        if x <= 0.01:
            sim.target({}, i)
            return
        sim.target({sym: x / len(pick) for sym in pick}, i, band=0.25)


def _market():
    t0 = time.time()
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    _say("panel: %d sessions, %d shares (%.0f s)" % (len(p.dates), len(p.series), time.time() - t0))
    return L.Market(p)


def _scores(mkt, refresh=False):
    """Features and walk-forward scores for every month end, cached (keyed on the panel's last day and the code)."""
    key = "%s|%d|%s" % (mkt.dates[-1], len(mkt.dates), _commit())
    if not refresh and os.path.exists(CACHE):
        with open(CACHE, encoding="utf-8") as fh:
            doc = json.load(fh)
        if doc.get("key") == key:
            months = doc["months"]
            sc = {m: {int(i): v for i, v in d.items()} for m, d in doc["scores"].items()}
            return months, sc
    t0 = time.time()
    months = R.build_months(mkt, progress=_say)
    _say("features: %d month ends (%.0f s)" % (len(months), time.time() - t0))
    sc = R.scores(months, progress=_say)
    slim = [{"i": m["i"], "date": m["date"], "syms": m["syms"], "ret": m["ret"]} for m in months]
    write_json(CACHE, {"key": key, "months": slim, "scores": sc})
    return slim, sc


def _portfolio(mkt, sc, model, overlay=None, vol_target=None):
    st = Style(sc[model], model, overlay, vol_target)
    si = st.start_index(mkt)
    sim = L.Sim(mkt, CAPITAL)
    sim.run(st, si, len(mkt.dates) - 1)
    return st, sim


def _period_stats(sim, bench, mkt, first, last):
    d = mkt.dates
    p = L.period(sim.curve, d, datetime.date.fromisoformat(first), datetime.date.fromisoformat(last))
    b = L.period(bench.curve, d, datetime.date.fromisoformat(first), datetime.date.fromisoformat(last))
    cv = [(i, e) for i, e in sim.curve if first <= d[i].isoformat() <= last]
    bc = [(i, e) for i, e in bench.curve if first <= d[i].isoformat() <= last]
    ex, t = L.monthly_excess_t(cv, bc, d)
    mr = [r for _, r in R.monthly_returns(cv, d)]
    return {"cagr": p["cagr"], "max_dd": p["max_dd"], "vol": p["vol"], "sharpe": p["sharpe"],
            "bench_cagr": b["cagr"], "bench_max_dd": b["max_dd"], "excess_per_year": ex, "excess_t": t,
            "monthly": mr, "dd": p["dd"]}


def _ic_stats(months, sc, first, last):
    ics = [x for _, x in R.monthly_ic(months, sc, first, last)]
    return {"months": len(ics), "mean_ic": sum(ics) / len(ics) if ics else None, "ic_t": R.t_stat(ics),
            "positive_share": sum(1 for x in ics if x > 0) / float(len(ics)) if ics else None}


def cmd_dev(args):
    mkt = _market()
    months, sc = _scores(mkt, args.refresh)
    out = {"registration": "EXP-13", "phase": "development", "period": [DEV_FIRST, DEV_LAST], "commit": _commit(),
           "run_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "models": {}}
    _, bench = L.run_one(mkt, L.NiftyHold, CAPITAL)
    for m in R.MODELS:
        ic = _ic_stats(months, sc[m], DEV_FIRST, DEV_LAST)
        st, sim = _portfolio(mkt, sc, m)
        ps = _period_stats(sim, bench, mkt, DEV_FIRST, DEV_LAST)
        out["models"][m] = {"ic": ic, "portfolio": {k: v for k, v in ps.items() if k != "monthly"}}
        _say("%s  IC %+.3f (t %.1f, %d months)  top-10 CAGR %+.1f%%  worst fall %+.0f%%  vs NIFTYBEES %+.1f%%" % (
            m, ic["mean_ic"] or 0, ic["ic_t"] or 0, ic["months"], 100 * ps["cagr"], 100 * ps["max_dd"],
            100 * ps["bench_cagr"]))
    cand = max(("M2", "M3", "M4", "M5"), key=lambda m: out["models"][m]["ic"]["ic_t"] or -9)
    out["candidate"] = cand
    st, sim = _portfolio(mkt, sc, cand)
    vt = R.book_vol(sim.curve, DEV_FIRST, DEV_LAST, mkt.dates)
    out["vol_target"] = vt
    out["overlays"] = {}
    for ov in OVERLAYS[1:]:
        st2, sim2 = _portfolio(mkt, sc, cand, ov, vt)
        ps = _period_stats(sim2, bench, mkt, DEV_FIRST, DEV_LAST)
        out["overlays"][ov] = {k: v for k, v in ps.items() if k != "monthly"}
        _say("%s + %-5s top-10 CAGR %+.1f%%  worst fall %+.0f%%" % (cand, ov, 100 * ps["cagr"], 100 * ps["max_dd"]))
    write_json(DEV, out)
    _say("candidate (highest development IC t among M2-M5): %s; volatility target %.1f%%. Saved %s" % (
        cand, 100 * (vt or 0), DEV))
    return 0


def _rolling_beat(a, b, years=3):
    """Share of rolling 3-year windows of monthly returns in which a beats b."""
    n = years * 12
    if len(a) < n or len(b) < n:
        return None
    wins = tot = 0
    for s in range(0, min(len(a), len(b)) - n + 1):
        ga = gb = 1.0
        for x, y in zip(a[s:s + n], b[s:s + n]):
            ga *= 1 + x
            gb *= 1 + y
        tot += 1
        wins += ga > gb
    return wins / float(tot)


def cmd_heldout(args):
    if os.path.exists(HELD) and not args.force_rerun_after_code_fix:
        raise NDTError("the held-out test has already run (%s). It runs once; read it with tools/rank.py show" % HELD)
    if not os.path.exists(DEV):
        raise NDTError("run tools/rank.py dev first (the candidate and overlay settings come from it)")
    with open(DEV, encoding="utf-8") as fh:
        dev = json.load(fh)
    mkt = _market()
    months, sc = _scores(mkt)
    last = mkt.dates[-1].isoformat()
    _, bench = L.run_one(mkt, L.NiftyHold, CAPITAL)
    cand, vt = dev["candidate"], dev["vol_target"]
    out = {"registration": "EXP-13", "phase": "held-out", "period": [HELD_FIRST, last], "commit": _commit(),
           "run_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "candidate": cand, "models": {}}
    monthly = {}
    for m in R.MODELS:
        ic = _ic_stats(months, sc[m], HELD_FIRST, last)
        st, sim = _portfolio(mkt, sc, m)
        ps = _period_stats(sim, bench, mkt, HELD_FIRST, last)
        monthly[m] = ps.pop("monthly")
        out["models"][m] = {"ic": ic, "portfolio": ps}
        _say("%s  IC %+.3f (t %.1f, %d months)  top-10 CAGR %+.1f%%  worst fall %+.0f%%  vs NIFTYBEES %+.1f%%" % (
            m, ic["mean_ic"] or 0, ic["ic_t"] or 0, ic["months"], 100 * ps["cagr"], 100 * ps["max_dd"],
            100 * ps["bench_cagr"]))
    out["overlays"] = {}
    for ov in OVERLAYS[1:]:
        st2, sim2 = _portfolio(mkt, sc, cand, ov, vt)
        ps = _period_stats(sim2, bench, mkt, HELD_FIRST, last)
        ps.pop("monthly")
        out["overlays"][ov] = ps
        _say("%s + %-5s top-10 CAGR %+.1f%%  worst fall %+.0f%%" % (cand, ov, 100 * ps["cagr"], 100 * ps["max_dd"]))
    # the registered checks
    c, m1 = out["models"][cand], out["models"]["M1"]
    n = min(len(monthly[cand]), len(monthly["M1"]))
    sr = [R._std(monthly[m][:n]) for m in R.MODELS]
    srs = [(sum(monthly[m][:n]) / n) / s if s else 0.0 for m, s in zip(R.MODELS, sr)]
    trials = srs + [0.0] * 0
    dsr = R.deflated_sharpe(srs[R.MODELS.index(cand)], n, trials)
    pb = R.pbo({m: monthly[m][:n] for m in R.MODELS})
    beat3 = _rolling_beat(monthly[cand][:n], monthly["M1"][:n])
    checks = {"ic_t_ge_3": (c["ic"]["ic_t"] or 0) >= SIG_T,
              "beats_momentum_after_costs": (c["portfolio"]["cagr"] or 0) > (m1["portfolio"]["cagr"] or 0),
              "beats_momentum_in_60pct_of_3y_windows": beat3 is not None and beat3 >= 0.60,
              "deflated_sharpe_ge_0_95": dsr is not None and dsr >= 0.95,
              "pbo_le_0_10": pb is not None and pb <= 0.10}
    out["checks"] = checks
    out["detail"] = {"deflated_sharpe": dsr, "pbo": pb, "beat_m1_3y_share": beat3, "months": n,
                     "trials": list(R.MODELS)}
    out["adopted"] = all(checks.values())
    base = c["portfolio"]["max_dd"]
    out["protection"] = {}
    for ov, ps in out["overlays"].items():
        out["protection"][ov] = {"worst_fall": ps["max_dd"], "cagr": ps["cagr"],
                                 "passes": ps["max_dd"] >= base * (2.0 / 3.0) and
                                 ps["cagr"] >= c["portfolio"]["cagr"] - 0.02}
    write_json(HELD, out)
    _say("checks: %s" % ", ".join("%s %s" % (k, "PASS" if v else "fail") for k, v in checks.items()))
    _say("adopted as a model that beat momentum: %s. Saved %s" % ("YES" if out["adopted"] else "NO", HELD))
    return 0


def cmd_show(args):
    for path in (DEV, HELD):
        if not os.path.exists(path):
            _say("%s: not run yet" % os.path.basename(path))
            continue
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        _say("")
        _say("%s %s %s .. %s (commit %s, run %s); candidate %s" % (doc["registration"], doc["phase"], doc["period"][0],
                                                                  doc["period"][1], doc["commit"], doc["run_at"],
                                                                  doc.get("candidate")))
        for m, v in doc["models"].items():
            ic, ps = v["ic"], v["portfolio"]
            _say("  %s  IC %+.3f t %.1f | top-10 %+.1f%%/yr, worst fall %+.0f%% | NIFTYBEES %+.1f%%, %+.0f%%" % (
                m, ic["mean_ic"] or 0, ic["ic_t"] or 0, 100 * ps["cagr"], 100 * ps["max_dd"],
                100 * ps["bench_cagr"], 100 * ps["bench_max_dd"]))
        for ov, ps in (doc.get("overlays") or {}).items():
            _say("  %s + %-5s %+.1f%%/yr, worst fall %+.0f%%" % (doc.get("candidate"), ov, 100 * ps["cagr"],
                                                               100 * ps["max_dd"]))
        if doc.get("checks"):
            _say("  checks: %s -> adopted %s" % (doc["checks"], doc["adopted"]))
    _say("")
    _say("Backtests overstate live results (research: live Sharpe ~73% below backtests for tuned models). "
         + DISCLAIMER)
    return 0


def cmd_picks(args):
    if not os.path.exists(DEV):
        raise NDTError("run tools/rank.py dev first")
    with open(DEV, encoding="utf-8") as fh:
        dev = json.load(fh)
    mkt = _market()
    months, sc = _scores(mkt)
    cand = args.model or dev["candidate"]
    last_i = max(sc[cand])
    s = sc[cand][last_i]
    order = sorted(s, key=lambda x: -s[x])
    budget = args.budget or load_config().get("budget") or 25000
    _say("%s top %d at the close of %s (NSE bhavcopy, simulated rule; budget %s, equal weight):" % (
        cand, args.top, mkt.dates[last_i], inr(budget)))
    for n, sym in enumerate(order[:args.top], 1):
        ser = mkt.p.series[sym]
        k = ser.upto(last_i)
        px = ser.raw[k]
        sh = int(budget / args.top // px) if px else 0
        _say("  %2d. %-12s close %s  score %+.3f  -> %d shares" % (n, sym, inr(px), s[sym], sh))
    _say("A rule's ranking, not advice. " + DISCLAIMER)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("dev")
    p.add_argument("--refresh", action="store_true")
    p = sub.add_parser("heldout")
    p.add_argument("--force-rerun-after-code-fix", action="store_true",
                   help="only when a BUG (not a result) forced a fix; log the reason in HANDOFF section 8")
    sub.add_parser("show")
    p = sub.add_parser("picks")
    p.add_argument("--model")
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--budget", type=float)
    args = ap.parse_args()
    return {"dev": cmd_dev, "heldout": cmd_heldout, "show": cmd_show, "picks": cmd_picks}[args.cmd](args)


if __name__ == "__main__":
    _boot.run(main)
