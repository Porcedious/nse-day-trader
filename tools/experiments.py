#!/usr/bin/env python3
"""Experiments (nse-experiments): the pre-registered tests in EXPERIMENTS.md, run exactly as written there.

    python3 tools/experiments.py exp3          # short holds after a breakout: exit 15 / 30 / 60 minutes after the trigger
    python3 tools/experiments.py exp4          # breakouts with an NSE filing in the 24 hours before the trigger
    python3 tools/experiments.py exp2          # short-horizon price forecasts at 10 times of the day (slow)
    python3 tools/experiments.py exp3 --json

All use the triggers of data/backtest/orb.json (tools/backtest.py orb --write: the live entry rule on 213 F&O
stocks, cash segment) and the 5-minute bars cached with it. The split is by session date: DEVELOPMENT = the
earlier half, HELD-OUT = the later half. Each prints the decision rule from EXPERIMENTS.md and what it gives;
results go to data/experiments/<exp>.json. Nothing here changes a trading rule.
"""

import argparse
import datetime
import json
import os
import random
import statistics
import sys

import _boot  # noqa: F401
from ndt import bars as B
from ndt import costs, net, slippage
from ndt.clock import OPEN, now_ist, parse_hhmm, session
from ndt.instruments import universe
from ndt.util import DISCLAIMER, NDTError, cache_path, data_path, read_json, write_json

import backtest as BT
import news as NW
import timemachine as TM

OUT = data_path("experiments")
Z = 1.96


def load_trades():
    doc = read_json(data_path("backtest", "orb.json"), "backtest (run: python3 tools/backtest.py orb --write)")
    trades = doc["trades"]
    dates = sorted({t["date"] for t in trades})
    mid = dates[len(dates) // 2]
    created = datetime.datetime.strptime(doc["created_at"][:16], "%Y-%m-%d %H:%M")
    return doc, trades, mid, created


def stats(rs):
    rs = [r for r in rs if r is not None]
    if len(rs) < 2:
        return {"n": len(rs), "avg": rs[0] if rs else None, "ci": None}
    m, sd = statistics.mean(rs), statistics.stdev(rs)
    h = Z * sd / len(rs) ** 0.5
    return {"n": len(rs), "avg": round(m, 3), "ci": [round(m - h, 3), round(m + h, 3)]}


def fmt(s):
    if not s or s["avg"] is None:
        return "n/a"
    return "%+.3fR (95%% %s, n=%d)" % (s["avg"], ("%+.3f..%+.3f" % tuple(s["ci"])) if s["ci"] else "n/a", s["n"])


def day_bars(sym, day, created, cache):
    k = (sym, day)
    if k not in cache:
        raw = cache.setdefault(("raw", sym), None) or BT.fetch(sym, "60d", "5m", created)
        cache[("raw", sym)] = raw
        d = datetime.date.fromisoformat(day)
        cache[k] = B.session_slice(raw, d, "5m", datetime.datetime.combine(d, session(d)["close"]))[0]
    return cache[k]


# ---------------------------------------------------------------- EXP-3

def time_exit(t, bars, tick, cfg, minutes):
    """The breakout held for `minutes` after the trigger (or-mid stop still live; flat_by caps it). -> r_net."""
    d = datetime.date.fromisoformat(t["date"])
    start = datetime.datetime.combine(d, parse_hhmm(t["trigger_end"]))
    stop_at = start + datetime.timedelta(minutes=minutes)
    flat = datetime.datetime.combine(d, parse_hhmm(cfg.get("flat_by") or "15:05"))
    exit_px, leg = None, "entry"
    for b in bars:
        if b["t"] < start:
            continue
        if b["t"] >= flat:
            exit_px = b["o"]
            break
        if b["l"] <= t["stop"]:
            exit_px, leg = min(t["stop"], b["o"]), "stop"
            break
        if b["end"] >= stop_at:
            exit_px = b["c"]
            break
    if exit_px is None:
        return None
    qty = t["qty"]
    if not qty:
        return None
    fe = slippage.fills(t["entry"], t["stop"], None, tick, cfg)["entry"]
    xf = slippage.exit_fill(exit_px, tick, cfg, leg)
    pnl = qty * (xf - fe) - costs.round_trip(qty, fe, xf, cfg)["total"]
    loss = slippage.trade_money(qty, t["entry"], t["stop"], None, tick, cfg)["loss_net"]
    return pnl / loss if loss else None


def cmd_exp3(a):
    from ndt.util import load_config
    cfg = load_config()
    doc, trades, mid, created = load_trades()
    u = universe()
    cache = {}
    res = {"current plan (or-mid stop, 2R, 15:05)": {"dev": [], "held": []}}
    for m in (15, 30, 60):
        res["exit %d min after the trigger" % m] = {"dev": [], "held": []}
    for i, t in enumerate(trades):
        half = "dev" if t["date"] < mid else "held"
        res["current plan (or-mid stop, 2R, 15:05)"][half].append(t["r_net"])
        bars = day_bars(t["symbol"], t["date"], created, cache)
        tick = float(u[t["symbol"]]["tick"]) if t["symbol"] in u else 0.05
        for m in (15, 30, 60):
            res["exit %d min after the trigger" % m][half].append(time_exit(t, bars, tick, cfg, m))
        if (i + 1) % 2000 == 0:
            print("  %d of %d trades" % (i + 1, len(trades)), file=sys.stderr)
    out = {"exp": "EXP-3", "split_date": mid, "variants": {k: {h: stats(v[h]) for h in v} for k, v in res.items()}}
    cur = out["variants"]["current plan (or-mid stop, 2R, 15:05)"]["held"]
    decisions = {}
    for k, v in out["variants"].items():
        if k.startswith("current"):
            continue
        h = v["held"]
        ok = h["ci"] and h["ci"][0] > 0 and cur["ci"] and h["ci"][0] > cur["ci"][1]
        decisions[k] = "ADOPT for forward testing" if ok else "rejected (held-out not positive after costs, or not " \
                                                            "clearly better than the current plan)"
    out["decisions"] = decisions
    write_json(os.path.join(OUT, "exp3.json"), out)
    if a.json:
        print(json.dumps(out, indent=2))
        return 0
    print("EXP-3 short holds after a breakout (EXPERIMENTS.md). %d trades; development < %s <= held-out." % (len(trades), mid))
    for k, v in out["variants"].items():
        print("  %-40s development %-38s held-out %s" % (k, fmt(v["dev"]), fmt(v["held"])))
    print("Decision rule: adopt only if positive after costs on held-out with the interval above zero AND clearly "
          "better than the current plan there.")
    for k, d in decisions.items():
        print("  %s: %s" % (k, d))
    print(DISCLAIMER)
    return 0


# ---------------------------------------------------------------- EXP-4

def filings(sym, fr, to):
    """NSE filings for a symbol between two dates, cached (exchange timestamps, IST)."""
    path = cache_path("experiments", "filings-%s-%s-%s.json" % (sym.replace("&", "_"), fr, to))
    doc = read_json(path, "filings", required=False)
    if doc is None:
        q = "corporate-announcements?index=equities&symbol=%s&from_date=%s&to_date=%s" % (
            NW.urllib.parse.quote(sym), fr.strftime("%d-%m-%Y"), to.strftime("%d-%m-%Y"))
        data = net.nse().api(q, "https://www.nseindia.com/companies-listing/corporate-filings-announcements")
        doc = [{"t": x.get("sort_date"), "desc": x.get("desc"), "text": (x.get("attchmntText") or "")[:300]}
               for x in (data if isinstance(data, list) else [])]
        write_json(path, doc, indent=None)
    out = []
    for x in doc:
        try:
            out.append((datetime.datetime.strptime(x["t"], "%Y-%m-%d %H:%M:%S"), x["desc"] or "", x["text"] or ""))
        except (TypeError, ValueError):
            continue
    return out


def cmd_exp4(a):
    doc, trades, mid, created = load_trades()
    dates = sorted({t["date"] for t in trades})
    fr = datetime.date.fromisoformat(dates[0]) - datetime.timedelta(days=2)
    to = datetime.date.fromisoformat(dates[-1])
    syms = sorted({t["symbol"] for t in trades})
    book = {}
    for i, s in enumerate(syms):
        try:
            book[s] = filings(s, fr, to)
        except NDTError as e:
            print("  %s: %s" % (s, e), file=sys.stderr)
        if (i + 1) % 50 == 0:
            print("  filings for %d of %d stocks" % (i + 1, len(syms)), file=sys.stderr)
    groups = {"no filing in the 24 h before": {"dev": [], "held": []},
              "any filing in the 24 h before": {"dev": [], "held": []},
              "IMPORTANT filing in the 24 h before": {"dev": [], "held": []}}
    tagged = 0
    for t in trades:
        if t["symbol"] not in book:
            continue
        trig = datetime.datetime.combine(datetime.date.fromisoformat(t["date"]), parse_hhmm(t["trigger_end"]))
        near = [f for f in book[t["symbol"]] if trig - datetime.timedelta(hours=24) <= f[0] <= trig]
        imp = [f for f in near if NW.IMPORTANT.search(f[1] + " " + f[2])]
        half = "dev" if t["date"] < mid else "held"
        if imp:
            groups["IMPORTANT filing in the 24 h before"][half].append(t["r_net"])
        if near:
            groups["any filing in the 24 h before"][half].append(t["r_net"])
            tagged += 1
        else:
            groups["no filing in the 24 h before"][half].append(t["r_net"])
    out = {"exp": "EXP-4", "split_date": mid, "trades": len(trades), "with_filing": tagged,
           "groups": {k: {h: stats(v[h]) for h in v} for k, v in groups.items()}}
    g = out["groups"]
    decisions = {}
    for k in ("any filing in the 24 h before", "IMPORTANT filing in the 24 h before"):
        both = True
        for h in ("dev", "held"):
            x, y = g[k][h], g["no filing in the 24 h before"][h]
            if not (x["ci"] and y["ci"] and (x["ci"][0] > y["ci"][1] or x["ci"][1] < y["ci"][0])):
                both = False
        same_side = g[k]["dev"]["avg"] is not None and g[k]["held"]["avg"] is not None and \
            (g[k]["dev"]["avg"] - g["no filing in the 24 h before"]["dev"]["avg"]) * \
            (g[k]["held"]["avg"] - g["no filing in the 24 h before"]["held"]["avg"]) > 0
        decisions[k] = ("PROPOSE a news rule (%s)" % ("prefer" if g[k]["held"]["avg"] > g["no filing in the 24 h before"]["held"]["avg"]
                                                       else "avoid")) if (both and same_side) else \
            "no rule: the difference does not hold in both halves with separate intervals"
    out["decisions"] = decisions
    write_json(os.path.join(OUT, "exp4.json"), out)
    if a.json:
        print(json.dumps(out, indent=2))
        return 0
    print("EXP-4 news before the trigger (NSE filings, exchange timestamps, 24 h window, no look-ahead).")
    print("%d trades; %d had a filing in the 24 hours before the trigger; development < %s <= held-out." % (
        len(trades), tagged, mid))
    for k, v in g.items():
        print("  %-38s development %-38s held-out %s" % (k, fmt(v["dev"]), fmt(v["held"])))
    for k, d in decisions.items():
        print("  %s: %s" % (k, d))
    print("Headlines cannot be rebuilt for past dates; they are archived daily from 2026-10-26 for a later test.")
    print(DISCLAIMER)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    for name in ("exp3", "exp4"):
        p = sub.add_parser(name)
        p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    return {"exp3": cmd_exp3, "exp4": cmd_exp4}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
