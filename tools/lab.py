#!/usr/bin/env python3
"""Strategy Lab (nse-lab): slower investing styles measured on 20+ years of NSE's own daily data.

    python3 tools/lab.py run                    # simulate every style (about 10-20 minutes), save data/lab/results.json
    python3 tools/lab.py run --only lowvol30,momentum30 --quick     # main capital, pre-tax only
    python3 tools/lab.py show                   # the scorecard: return, worst fall, risk, halves, label
    python3 tools/lab.py show --style momentum30
    python3 tools/lab.py picks                  # what each style holds now and would trade at the next open,
                                                #   in shares for your budget (config.json "budget")
    python3 tools/lab.py picks --style lowvol30 --record     # save that style's picks in the journal
    python3 tools/lab.py check                  # sanity checks: our NIFTYBEES and clones vs NSE's official indices
    python3 tools/lab.py run --exchanges nse,bse    # EXP-12: the same styles on NSE + BSE-only shares
    python3 tools/lab.py show --exchanges nse,bse   #   (saved as data/lab/results-nse-bse.json)
    python3 tools/lab.py compare                # EXP-11 (NSE) vs EXP-12 (NSE + BSE) side by side

Styles (rules, sources and the simulation rules are in ndt/lab.py; registered as EXP-11 in EXPERIMENTS.md before
the first run):
  low      nifty_hold (the yardstick), index_trend (10-month filter), allocation_60_20_20 (NIFTY/gold/cash)
  medium   lowvol30 (NIFTY100 Low Vol 30 rules)
  higher   momentum30 (NIFTY200 Momentum 30 rules), momentum12_1 (monthly top 12), breakout_trail (52-week high,
           10 ATR trailing stop), trend_template (Minervini price rules)
  rejected the intraday breakout plan, 5-day setups and price prediction (EXP-1..EXP-10), listed with evidence.

Every result: signals at the close, fills at the next open, Upstox delivery charges + slippage, whole shares,
no survivorship bias, idle cash at an assumed 6% a year, development 2003-2014 vs held-out 2015 onward. The past
does not promise the future; every style here has fallen 30-70% at some point. Nothing here places orders.
Source label in every output: "NSE bhavcopy (end of day), simulated". Needs data/history (tools/history.py sync).
NSE + BSE (EXP-12): a company listed on both uses its NSE prices; BSE-only shares (and the BSE years of a company
before it listed on NSE) join as "BSE:<scrip code>" with BSE's group-wise exchange charges, 0.50% slippage a side
and no dividends (BSE's corporate-action feed is not reachable). BSE files start in March 2006.
Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import os
import time

import _boot  # noqa: F401
from ndt import history as H
from ndt import journal
from ndt import lab as L
from ndt.util import DISCLAIMER, NDTError, data_path, inr, load_config, write_json

RESULTS = data_path("lab", "results.json")
RESULTS_BSE = data_path("lab", "results-nse-bse.json")
SOURCE = "NSE bhavcopy (end of day), simulated"
SOURCE_BSE = "NSE + BSE bhavcopies (end of day), simulated"
MAIN, SMALL, LARGE = 200000, 25000, 1000000
REGISTRATION = "EXP-11"
SIGNIFICANT_T = 2.7           # about a 5% Bonferroni bar for 8 styles (EXPERIMENTS.md EXP-11)


def _pct(x, nd=1):
    return "n/a" if x is None else ("%+.*f%%" % (nd, x * 100))


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def label(style_id, m):
    """The registered verdict (EXP-11)."""
    if style_id == "nifty_hold":
        return "yardstick", "The index itself: every other style is compared with this."
    d, h = m.get("development"), m.get("held_out")
    bd, bh = m.get("bench_development"), m.get("bench_held_out")
    if not (d and h and bd and bh):
        return "not enough data", "Needs both halves (2003-2014 and 2015 onward)."
    beat_d, beat_h = d["cagr"] > bd["cagr"], h["cagr"] > bh["cagr"]
    t = m.get("excess_t")
    pub, bpub = m.get("after_publication"), m.get("bench_after_publication")
    lost_after_pub = bool(pub and bpub and pub["cagr"] <= bpub["cagr"])
    if beat_d and beat_h and t is not None and t >= SIGNIFICANT_T and not lost_after_pub:
        return "beat the index", "Higher return than NIFTYBEES in both halves, and too consistent to be luck (t %.1f)." % t
    if beat_d and beat_h:
        why = []
        if t is None or t < SIGNIFICANT_T:
            why.append("the margin could be luck (t %.1f, needs %.1f)" % (t or 0, SIGNIFICANT_T))
        if lost_after_pub:
            why.append("it lagged the index after its rule went public")
        return "beat it, with caveats", "Higher return than NIFTYBEES in both halves, but " + " and ".join(why) + "."
    if beat_h and not beat_d:
        return "mixed", "Beat NIFTYBEES only in the held-out half (2015 onward)."
    if beat_d and not beat_h:
        return "mixed", "Beat NIFTYBEES only in the development half (2003-2014), not since."
    return "did not beat", "Lower return than simply holding NIFTYBEES in both halves."


def _with_bse(args):
    ex = (getattr(args, "exchanges", None) or "nse").lower().replace(" ", "")
    if ex not in ("nse", "nse,bse", "bse,nse"):
        raise NDTError("--exchanges is nse or nse,bse")
    return ex != "nse"


def _load_market(refresh=False, bse=False):
    t0 = time.time()
    first = datetime.date(2002, 1, 1)
    p = H.panel_nse_bse(first=first, refresh=refresh, progress=_say) if bse else \
        H.panel_cached(first=first, refresh=refresh)
    if not p.dates:
        raise NDTError("no NSE history stored yet: run python3 tools/history.py sync first")
    _say("panel: %d sessions %s .. %s, %d shares (%.0f s)" % (len(p.dates), p.dates[0], p.dates[-1],
                                                             len(p.series), time.time() - t0))
    return L.Market(p)


def cmd_run(args):
    bse = _with_bse(args)
    mkt = _load_market(args.refresh, bse)
    results = RESULTS_BSE if bse else RESULTS
    dates = mkt.dates
    only = set(args.only.split(",")) if args.only else None
    styles = [c for c in L.STRATEGIES if not only or c.id in only or c.id == "nifty_hold"]
    bench_cache = {}

    def bench(start_i, capital, tax):
        key = (start_i, capital, tax)
        if key not in bench_cache:
            _, b = L.run_one(mkt, L.NiftyHold, capital, tax=tax, start_i=start_i)
            bench_cache[key] = b
        return bench_cache[key]

    out = {"as_of": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "registration": "EXP-12" if bse else REGISTRATION, "exchanges": "NSE+BSE" if bse else "NSE",
           "source": SOURCE_BSE if bse else SOURCE, "data": {"first": dates[0].isoformat(), "last": dates[-1].isoformat(),
                                      "sessions": len(dates), "shares": len(mkt.p.series),
                                      "notes": {k: (v if isinstance(v, int) else len(v))
                                                for k, v in mkt.p.notes.items()}},
           "assumptions": {"cash_rate": L.CASH_RATE, "rf": L.RF, "development_end": L.DEV_END.isoformat(),
                           "slippage": {"top200": L.SLIP_TOP, "other": L.SLIP_OTHER, "etf": L.SLIP_ETF},
                           "order_cap_of_median_value": L.ORDER_CAP_OF_VALUE, "min_price": L.MIN_PRICE,
                           "tax": {"stcg": L.STCG, "ltcg": L.LTCG, "ltcg_exempt": L.LTCG_EXEMPT, "slab": L.SLAB},
                           "capital": {"main": MAIN, "small": SMALL, "large": LARGE},
                           "significant_t": SIGNIFICANT_T},
           "styles": [], "rejected": L.REJECTED}
    prev = {}
    if only and os.path.exists(results):
        with open(results, encoding="utf-8") as fh:
            prev = {s["id"]: s for s in json.load(fh).get("styles", [])}
    for cls in L.STRATEGIES:
        if cls not in styles:
            if cls.id in prev:
                out["styles"].append(prev[cls.id])
            continue
        t0 = time.time()
        st, sim = L.run_one(mkt, cls, MAIN)
        if sim is None:
            _say("%s: skipped (its ETF is not in the data)" % cls.id)
            continue
        si = sim.curve[0][0]
        b = bench(si, MAIN, False)
        m = L.summarize(sim, b, st, dates)
        lab, why = label(cls.id, m)
        row = {"id": cls.id, "name": cls.name, "tier": cls.tier, "summary": cls.summary, "rules": cls.rules,
               "sources": list(cls.sources), "published": cls.published, "start": dates[si].isoformat(),
               "capital": MAIN, "metrics": m, "label": lab, "label_why": why,
               "curve": L.downsample(sim.curve, dates, b.curve if b else None, every=5),
               "holdings": L.holdings(sim, len(dates) - 1, capital=MAIN)}
        if not args.quick:
            st2, simt = L.run_one(mkt, cls, MAIN, tax=True, start_i=si)
            bt = bench(si, MAIN, True)
            yrs = (dates[simt.curve[-1][0]] - dates[si]).days / 365.25
            fin, bfin = simt.liquidate_after_tax(len(dates) - 1), bt.liquidate_after_tax(len(dates) - 1)
            row["after_tax"] = {"final": round(fin, 2), "cagr": (fin / MAIN) ** (1 / yrs) - 1,
                                "taxes_paid": round(simt.log["taxes"], 2),
                                "bench_final": round(bfin, 2), "bench_cagr": (bfin / MAIN) ** (1 / yrs) - 1}
            for name, cap in (("small", SMALL), ("large", LARGE)):
                _, s2 = L.run_one(mkt, cls, cap, start_i=si)
                p2 = L.period(s2.curve, dates)
                row[name] = {"capital": cap, "cagr": p2["cagr"], "max_dd": p2["max_dd"],
                             "unaffordable": s2.log["unaffordable"],
                             "cost_drag_per_year": (s2.log["costs"] + s2.log["slippage"]) /
                             (sum(e for _, e in s2.curve) / len(s2.curve)) / max(yrs, 1e-9)}
        if cls.id == "nifty_hold":
            row["sip"] = {"5y": L.sip_study(mkt, 10000, 5), "10y": L.sip_study(mkt, 10000, 10)}
        out["styles"].append(row)
        f = m["full"]
        _say("%-20s %s  CAGR %s  worst fall %s  vol %s  vs NIFTYBEES %s/yr (t %s)  [%s]  %.0f s" % (
            cls.id, dates[si], _pct(f["cagr"]), _pct(f["max_dd"], 0), _pct(f["vol"], 0),
            _pct(m.get("excess_per_year")), "%.1f" % m["excess_t"] if m.get("excess_t") is not None else "n/a",
            lab, time.time() - t0))
    if bse:
        out["assumptions"]["bse"] = {"slippage_bse_only": L.SLIP_BSE_ONLY, "exchange_pct_ab": L.BSE_EXCH_AB,
                                     "exchange_pct_x": L.BSE_EXCH_X, "first_bse_day": H.BSE_FROM.isoformat(),
                                     "matches": mkt.p.notes.get("bse_matches")}
    write_json(results, out)
    _say("saved %s. %s" % (results, DISCLAIMER))
    return 0


def _results(bse=False):
    path = RESULTS_BSE if bse else RESULTS
    if not os.path.exists(path):
        raise NDTError("no lab results yet: run python3 tools/lab.py run%s" % (" --exchanges nse,bse" if bse else ""))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def cmd_compare(args):
    """EXP-11 (NSE only) vs EXP-12 (NSE + BSE), style by style."""
    a, b = _results(False), _results(True)
    bb = {s["id"]: s for s in b["styles"]}
    _say("NSE only (%s, run %s) vs NSE + BSE (%s, run %s); Rs 2 lakh, after charges and slippage" % (
        a["registration"], a["as_of"], b["registration"], b["as_of"]))
    _say("%-20s %18s %18s %10s %12s" % ("style", "NSE CAGR / fall", "NSE+BSE CAGR / fall", "BSE buys", "BSE share"))
    for s in a["styles"]:
        t = bb.get(s["id"])
        if not t:
            continue
        f, g = s["metrics"]["full"], t["metrics"]["full"]
        tr = t["metrics"]["trades"]
        buys = tr.get("bse_buys", 0)
        _say("%-20s %8s / %-7s %8s / %-7s %10d %11.1f%%" % (
            s["id"], _pct(f["cagr"]), _pct(f["max_dd"], 0), _pct(g["cagr"]), _pct(g["max_dd"], 0), buys,
            100.0 * buys / max(1, tr["buys"])))
    m = (b.get("assumptions", {}).get("bse") or {}).get("matches")
    if m:
        _say("BSE shares: %s" % ", ".join("%s %s" % (k, v) for k, v in sorted(m.items())))
    _say("BSE share = BSE-only buys as a share of all buys. Source: %s. %s" % (SOURCE_BSE, DISCLAIMER))
    return 0


def cmd_show(args):
    res = _results(_with_bse(args))
    if args.json:
        print(json.dumps(res if not args.style else [s for s in res["styles"] if s["id"] == args.style], indent=1))
        return 0
    _say("Strategy Lab (%s, %s; data %s .. %s; run %s)" % (res["registration"], res["source"], res["data"]["first"],
                                                           res["data"]["last"], res["as_of"]))
    _say("Capital Rs %s; Upstox delivery charges + slippage; idle cash %.0f%%/yr assumed; development 2003-2014, "
         "held-out 2015+." % (inr(MAIN).replace("Rs ", ""), res["assumptions"]["cash_rate"] * 100))
    for s in res["styles"]:
        if args.style and s["id"] != args.style:
            continue
        m = s["metrics"]
        f, d, h = m["full"], m.get("development"), m.get("held_out")
        _say("")
        _say("[%s] %s  (%s risk, from %s)  -> %s" % (s["id"], s["name"], s["tier"], s["start"], s["label"].upper()))
        _say("   %s" % s["summary"])
        _say("   whole period: %s a year, worst fall %s (%s to %s, %s), volatility %s, worst year %s %s" % (
            _pct(f["cagr"]), _pct(f["max_dd"], 0), f["dd"]["peak"], f["dd"]["trough"],
            "recovered " + f["dd"]["recovered"] if f["dd"]["recovered"] else "not recovered yet",
            _pct(f["vol"], 0), m["worst_year"][0], _pct(m["worst_year"][1], 0)))
        bf = m.get("bench_full")
        if bf and s["id"] != "nifty_hold":
            _say("   NIFTYBEES same dates: %s a year, worst fall %s" % (_pct(bf["cagr"]), _pct(bf["max_dd"], 0)))
            _say("   halves: 2003-2014 %s vs %s | 2015+ %s vs %s | 3-year windows beating it %s" % (
                _pct(d["cagr"]) if d else "n/a", _pct(m["bench_development"]["cagr"]) if d else "n/a",
                _pct(h["cagr"]) if h else "n/a", _pct(m["bench_held_out"]["cagr"]) if h else "n/a",
                "%.0f%%" % (m["beat_3y_share"] * 100) if m.get("beat_3y_share") is not None else "n/a"))
        if s.get("after_tax"):
            a = s["after_tax"]
            _say("   after tax (today's rules): %s a year (NIFTYBEES %s)" % (_pct(a["cagr"]), _pct(a["bench_cagr"])))
        if s.get("small"):
            _say("   with Rs 25,000: %s a year, worst fall %s, %d buys too small to afford a single share" % (
                _pct(s["small"]["cagr"]), _pct(s["small"]["max_dd"], 0), s["small"]["unaffordable"]))
        sip = (s.get("sip") or {}).get("5y")
        if sip:
            w = sip.get("windows") or {}
            _say("   SIP Rs 10,000 a month since %s: XIRR %s; every 5-year SIP: median %s, worst %s (started %s), best "
                 "%s; %.0f%% of them below 0%%, %.0f%% below 8%%" % (
                     sip["from"], _pct(sip["xirr"]), _pct(w.get("median")), _pct(w.get("min")), w.get("worst_start"),
                     _pct(w.get("max")), 100 * w.get("below_zero", 0), 100 * w.get("below_8pct", 0)))
        tr = m["trades"]
        _say("   trades: %d buys, %d sells; costs and slippage %s a year of capital; %s" % (
            tr["buys"], tr["sells"], _pct(tr["cost_drag_per_year"], 2), s["label_why"]))
    if not args.style:
        _say("")
        for r in res["rejected"]:
            _say("[rejected] %s: %s" % (r["name"], r["evidence"]))
    _say("")
    _say("Source: %s. %s" % (SOURCE, DISCLAIMER))
    return 0


def cmd_picks(args):
    res = _results(_with_bse(args))
    cfg = load_config()
    budget = args.budget or cfg.get("budget") or SMALL
    asof = res["data"]["last"]
    for s in res["styles"]:
        if args.style and s["id"] != args.style:
            continue
        hd = s.get("holdings") or {}
        _say("")
        _say("[%s] %s, as of the close of %s (%s); budget %s" % (s["id"], s["name"], asof, SOURCE, inr(budget)))
        if not hd.get("hold") and not hd.get("buy_next_open"):
            _say("   holds cash now (%s)" % ("its rule is out of the market" if s["id"] == "index_trend" else "no position"))
        for h in hd.get("hold", []):
            sh = int(h["weight"] * budget // h["close"]) if h["close"] else 0
            _say("   hold %-12s %5.1f%%  close %s  -> %d shares with your budget%s%s" % (
                h["symbol"], h["weight"] * 100, inr(h["close"]), sh,
                "  (stop: a close below %s)" % inr(h["stop_close"]) if h.get("stop_close") else "",
                "  SELL at next open" if h.get("order") == "sell" else ""))
        for h in hd.get("buy_next_open", []):
            sh = int(h["weight"] * budget // h["close"]) if h["close"] else 0
            _say("   BUY  %-12s %5.1f%%  close %s  -> %d shares with your budget" % (
                h["symbol"], h["weight"] * 100, inr(h["close"]), sh))
        if args.record:
            for h in hd.get("hold", []) + hd.get("buy_next_open", []):
                journal.record_suggestion("lab", h["symbol"], "%s: %s" % (s["name"], "buy" if h in hd.get(
                    "buy_next_open", []) else "hold"), {"style": s["id"], "weight": h["weight"], "close": h["close"],
                                                        "label": s["label"]}, SOURCE, "%s %s" % (s["id"], asof))
            _say("   recorded in the journal (kind lab).")
    _say("")
    _say("These are a rule's holdings, not advice. Small budgets cannot hold 30 shares: compare the ETF. " + DISCLAIMER)
    return 0


def cmd_check(args):
    """Our data vs NSE's official indices (price indices, from data/history/index; 2012 onward)."""
    mkt = _load_market()
    dates = mkt.dates
    idx_days = [d for d in H.stored_days("index")]
    if not idx_days:
        raise NDTError("no NSE index files stored: python3 tools/history.py sync --only index")

    closes = {}
    for d in idx_days:
        try:
            rows = H.load_day("index", d)["rows"]
        except Exception:
            continue
        for k, v in rows.items():
            closes.setdefault(k.lower(), {})[d] = v[3]

    def index_curve(name):
        return closes.get(name.lower(), {})

    def monthly(series_by_date):
        ms = {}
        for d in sorted(series_by_date):
            ms[(d.year, d.month)] = series_by_date[d]
        keys = sorted(ms)
        return {keys[n]: ms[keys[n]] / ms[keys[n - 1]] - 1 for n in range(1, len(keys))}

    def compare(label_, ours, theirs):
        a, b = monthly(ours), monthly(theirs)
        keys = sorted(set(a) & set(b))
        if len(keys) < 12:
            _say("%s: not enough overlap" % label_)
            return
        xa, xb = [a[k] for k in keys], [b[k] for k in keys]
        ma, mb = sum(xa) / len(xa), sum(xb) / len(xb)
        cov = sum((x - ma) * (y - mb) for x, y in zip(xa, xb))
        va = sum((x - ma) ** 2 for x in xa)
        vb = sum((y - mb) ** 2 for y in xb)
        corr = cov / (va * vb) ** 0.5 if va and vb else float("nan")
        ga = 1.0
        gb = 1.0
        for x, y in zip(xa, xb):
            ga *= 1 + x
            gb *= 1 + y
        yrs = len(keys) / 12.0
        _say("%s: %d months %s..%s, correlation of monthly returns %.3f, ours %s a year vs index %s a year" % (
            label_, len(keys), "%d-%02d" % keys[0], "%d-%02d" % keys[-1], corr, _pct(ga ** (1 / yrs) - 1),
            _pct(gb ** (1 / yrs) - 1)))

    nb = mkt.p.series.get(L.NIFTY_ETF)
    nifty = index_curve("Nifty 50")
    if nb is not None and nifty:
        ours = {dates[i]: c for i, c in zip(nb.day, nb.c)}
        compare("NIFTYBEES (adjusted, with dividends) vs NIFTY 50 price index", ours, nifty)
    for sid, name in (("lowvol30", "NIFTY100 Low Volatility 30"), ("momentum30", "NIFTY200 Momentum 30"),
                      ("nifty_hold", "Nifty 50")):
        theirs = index_curve(name)
        if not theirs:
            _say("%s: no official closes found under that name" % name)
            continue
        st, sim = L.run_one(mkt, L.BY_ID[sid], MAIN)
        ours = {dates[i]: e for i, e in sim.curve}
        compare("%s clone (after costs, cash 6%%) vs official %s (price index, no costs)" % (sid, name), ours, theirs)
    n = mkt.p.notes
    _say("adjustments: splits/bonuses confirmed %d, small %d, dropped %d, demergers %d, inferred %d, dividends %d, "
         "suspect moves %d (tools/history.py notes lists them)" % (
             n["splits_used"], n["splits_small"], len(n["splits_dropped"]), len(n["events"]),
             len(n["inferred_splits"]), n["dividends"], len(n["suspect_moves"])))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--only", help="comma list of style ids (nifty_hold always runs as the yardstick)")
    p.add_argument("--quick", action="store_true", help="main capital, pre-tax only")
    p.add_argument("--refresh", action="store_true", help="rebuild the adjusted panel cache")
    p.add_argument("--exchanges", default="nse", help="nse (EXP-11, default) or nse,bse (EXP-12)")
    p = sub.add_parser("show")
    p.add_argument("--style")
    p.add_argument("--exchanges", default="nse")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("picks")
    p.add_argument("--style")
    p.add_argument("--exchanges", default="nse")
    p.add_argument("--budget", type=float)
    p.add_argument("--record", action="store_true")
    sub.add_parser("check")
    sub.add_parser("compare")
    args = ap.parse_args()
    return {"run": cmd_run, "show": cmd_show, "picks": cmd_picks, "check": cmd_check,
            "compare": cmd_compare}[args.cmd](args)


if __name__ == "__main__":
    _boot.run(main)
