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
import zlib

import _boot  # noqa: F401
from ndt import bars as B
from ndt import costs, net, slippage
from ndt.clock import OPEN, now_ist, parse_hhmm, session
from ndt.instruments import universe
from ndt.util import DISCLAIMER, NDTError, cache_path, data_path, read_json, write_json

import backtest as BT
import news as NW
import scan as SC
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


# ---------------------------------------------------------------- EXP-2

CUTOFFS = ("09:45", "10:15", "10:45", "11:15", "11:45", "12:15", "12:45", "13:15", "13:45", "14:15")
HORIZONS = (("15 min", 3), ("30 min", 6), ("60 min", 12))
LAST_SLOT = 71           # the 15:10 bar: Yahoo's last real NSE bar


def short_paths(pool, c, start, n_paths, rng, block):
    """Price paths for the 12 bars after slot c, drawn like the Time Machine (default: each bar from its time of
    day +- 2 slots; block: one past session per run of `block` bars). -> {steps: [prices]} for 3, 6 and 12."""
    n_sess = len(pool[c + 1])
    out = {3: [], 6: [], 12: []}
    for _ in range(n_paths):
        p, sess = start, 0
        for step in range(1, 13):
            i = min(LAST_SLOT, c + step)
            if block:
                if (step - 1) % block == 0:
                    sess = rng.randrange(n_sess)
                r = pool[i][sess]
            else:
                r = rng.choice(pool[min(LAST_SLOT, max(1, i + rng.randint(-2, 2)))])
            p *= r[3]
            if step in out:
                out[step].append(p)
    return out


def q(xs, f):
    return xs[min(len(xs) - 1, int(f * len(xs)))]


def cmd_exp2(a):
    doc, _, _, created = load_trades()
    u = universe()
    syms = sorted(s for s, r in u.items() if r["fno"])
    raws = {}
    for s in syms:
        try:
            raws[s] = BT.fetch(s, "60d", "5m", created)
        except NDTError:
            continue
    days = sorted({b["t"].date() for r in raws.values() for b in r})
    days = [d for d in days if session(d) and session(d)["kind"] == "regular"]
    days = [d for d in days if sum(1 for x in days if x < d) >= TM.MIN_SESSIONS]
    rng_pick = random.Random(7)
    rows, pools = [], {}
    for di, d in enumerate(days):
        today = {}
        for s, raw in raws.items():
            today[s] = {b["slot"]: b for b in B.session_slice(raw, d, "5m", datetime.datetime.combine(d, session(d)["close"]))[0]}
        for cut in CUTOFFS:
            t = parse_hhmm(cut)
            c = (t.hour * 60 + t.minute - (OPEN.hour * 60 + OPEN.minute)) // 5 - 1     # the bar that closed at the cutoff
            have = sorted(s for s in raws if c in today[s])
            pick = rng_pick.sample(have, min(40, len(have)))
            for s in pick:
                if (s, d) not in pools:
                    sessions, _ = B.full_sessions(raws[s], d, LAST_SLOT)
                    pools[(s, d)] = TM.build_pool(sessions, LAST_SLOT) if len(sessions) >= TM.MIN_SESSIONS else None
                pool = pools[(s, d)]
                if not pool:
                    continue
                start = today[s][c]["c"]
                fc = {}
                for name, block in (("default", 0), ("block6", 6)):
                    rng = random.Random(zlib.crc32(("%s|%s|%s|%s" % (s, d, cut, name)).encode()))   # reproducible
                    paths = short_paths(pool, c, start, 1000, rng, block)
                    fc[name] = {}
                    for hname, h in HORIZONS:
                        xs = sorted(paths[h])
                        fc[name][hname] = {"p_up": sum(1 for x in xs if x > start) / float(len(xs)),
                                           "p5": q(xs, .05), "p25": q(xs, .25), "p50": q(xs, .5), "p75": q(xs, .75),
                                           "p95": q(xs, .95)}
                actual = {hname: today[s][c + h]["c"] for hname, h in HORIZONS if (c + h) in today[s] and c + h <= LAST_SLOT}
                rows.append({"day": d.isoformat(), "cutoff": cut, "symbol": s, "start": start, "forecast": fc,
                             "actual": actual})
        print("  %s done (%d of %d), %d forecasts so far" % (d, di + 1, len(days), len(rows)), file=sys.stderr)
    mid = days[len(days) // 2].isoformat()
    result = {"exp": "EXP-2", "split_date": mid, "forecasts": len(rows), "scores": {}}
    for hname, _ in HORIZONS:
        base_by_day, ups, n = {}, 0, 0
        for d in [x.isoformat() for x in days]:      # up-share of EARLIER days only
            if n >= 200:
                base_by_day[d] = ups / float(n)
            for r in rows:
                if r["day"] == d and hname in r["actual"]:
                    n += 1
                    ups += r["actual"][hname] > r["start"]
        for name in ("default", "block6"):
            for half in ("dev", "held"):
                sel = [r for r in rows if hname in r["actual"] and r["day"] in base_by_day and
                       ((r["day"] < mid) == (half == "dev"))]
                if not sel:
                    continue
                br = bb = in50 = in90 = 0.0
                rel = {}
                for r in sel:
                    f = r["forecast"][name][hname]
                    y = 1.0 if r["actual"][hname] > r["start"] else 0.0
                    br += (f["p_up"] - y) ** 2
                    bb += (base_by_day[r["day"]] - y) ** 2
                    in50 += f["p25"] <= r["actual"][hname] <= f["p75"]
                    in90 += f["p5"] <= r["actual"][hname] <= f["p95"]
                    k = min(4, int(f["p_up"] * 5))
                    e = rel.setdefault(k, [0, 0.0, 0.0])
                    e[0] += 1
                    e[1] += f["p_up"]
                    e[2] += y
                m = len(sel)
                result["scores"]["%s %s %s" % (hname, name, half)] = {
                    "n": m, "brier": round(br / m, 4), "brier_coin": 0.25, "brier_baseline": round(bb / m, 4),
                    "in50": round(in50 / m, 3), "in90": round(in90 / m, 3),
                    "reliability": [{"bin": "%d-%d%%" % (20 * k2, 20 * k2 + 20), "n": v[0], "predicted": round(v[1] / v[0], 3),
                                     "actual": round(v[2] / v[0], 3)} for k2, v in sorted(rel.items())]}
    decisions = {}
    for hname, _ in HORIZONS:
        for name in ("default", "block6"):
            h = result["scores"].get("%s %s held" % (hname, name))
            if h:
                decisions["%s %s" % (hname, name)] = "USEFUL (held-out Brier below both baselines)" if \
                    h["brier"] < min(h["brier_coin"], h["brier_baseline"]) else "not useful (no better than a coin or the base rate)"
    result["decisions"] = decisions
    write_json(os.path.join(OUT, "exp2.json"), dict(result, rows=rows))
    if a.json:
        print(json.dumps(result, indent=2))
        return 0
    print("EXP-2 short time slots: %d forecasts (10 cutoffs a day x 40 F&O stocks, 15/30/60 minutes ahead); "
          "development < %s <= held-out." % (len(rows), mid))
    for k, v in sorted(result["scores"].items()):
        print("  %-22s n=%-5d Brier %.4f  coin 0.2500  base rate %.4f   50%% band %4.1f%%   90%% band %4.1f%%" % (
            k, v["n"], v["brier"], v["brier_baseline"], 100 * v["in50"], 100 * v["in90"]))
    for k, v in decisions.items():
        print("  %-16s %s" % (k, v))
    d = result["scores"].get("30 min default held")
    if d:
        print("Reliability, 30 min default, held-out: " + "; ".join(
            "%s -> %.0f%% up (n=%d)" % (b["bin"], 100 * b["actual"], b["n"]) for b in d["reliability"]))
    print(DISCLAIMER)
    return 0


# ---------------------------------------------------------------- EXP-5, EXP-6, EXP-7

def clustered(rows, key="r"):
    """95% interval across DAYS (each day's average), robust to trades on one day moving together."""
    by = {}
    for r in rows:
        if r.get(key) is not None:
            by.setdefault(r["date"], []).append(r[key])
    return stats([sum(v) / len(v) for v in by.values()])


def separate(x, y):
    return bool(x and y and x["ci"] and y["ci"] and (x["ci"][0] > y["ci"][1] or x["ci"][1] < y["ci"][0]))


def daily_book(created, syms):
    out = {}
    for s in syms:
        try:
            out[s] = sorted(BT.fetch(s, "1y", "1d", created), key=lambda b: b["t"])
        except NDTError:
            continue
    return out


def group_report(title, groups, mid, ref, test):
    """groups: {name: [rows with date, r]}; ref/test: group names compared by the registered rule."""
    res = {}
    for g, rows in groups.items():
        res[g] = {h: {"trades": stats([r["r"] for r in rows if (r["date"] < mid) == (h == "dev")]),
                      "days": clustered([r for r in rows if (r["date"] < mid) == (h == "dev")])}
                  for h in ("dev", "held")}
    print(title)
    for g, v in res.items():
        print("  %-34s dev %-36s held-out %-36s held-out by day %s" % (g, fmt(v["dev"]["trades"]), fmt(v["held"]["trades"]),
                                                                      fmt(v["held"]["days"])))
    ok = all(separate(res[test][h]["days"], res[ref][h]["days"]) and res[test][h]["days"]["avg"] > res[ref][h]["days"]["avg"]
             for h in ("dev", "held")) and res[test]["held"]["days"]["ci"] and res[test]["held"]["days"]["ci"][0] > 0
    return res, ("PROPOSE for a forward paper test" if ok else
                 "no: %s does not beat %s with separate day-clustered intervals in both halves while positive after costs"
                 % (test, ref))


def cmd_exp5(a):
    doc, trades, mid, created = load_trades()
    book = daily_book(created, sorted({t["symbol"] for t in trades}))
    groups = {"no daily setup the evening before": [], "any daily setup the evening before": [],
              "bull flag or oversold the evening before": []}
    for t in trades:
        bars = book.get(t["symbol"])
        if not bars or t.get("r_net") is None:
            continue
        closes = [b["c"] for b in bars if b["t"].date().isoformat() < t["date"]]
        if len(closes) < 30:
            continue
        tags, _ = SC.find_setups(closes)
        row = {"date": t["date"], "r": t["r_net"]}
        if tags:
            groups["any daily setup the evening before"].append(row)
            if {"bull_flag", "oversold"} & set(tags):
                groups["bull flag or oversold the evening before"].append(row)
        else:
            groups["no daily setup the evening before"].append(row)
    res, d1 = group_report("EXP-5 confluence (ORB triggers; average R after costs; split %s):" % mid, groups, mid,
                           "no daily setup the evening before", "bull flag or oversold the evening before")
    d2 = group_report("", {k: groups[k] for k in groups}, mid, "no daily setup the evening before",
                      "any daily setup the evening before")[1]
    out = {"exp": "EXP-5", "split_date": mid, "groups": res,
           "decisions": {"bull flag or oversold": d1, "any setup": d2}}
    write_json(os.path.join(OUT, "exp5.json"), out)
    print("  bull flag or oversold: %s\n  any setup: %s\n%s" % (d1, d2, DISCLAIMER))
    return 0


def cmd_exp6(a):
    doc, trades, mid, created = load_trades()
    book = daily_book(created, sorted({t["symbol"] for t in trades}))
    rows = []
    for t in trades:
        bars = book.get(t["symbol"])
        if not bars or t.get("r_net") is None or t.get("nifty_pct") is None:
            continue
        prev = [b["c"] for b in bars if b["t"].date().isoformat() < t["date"]]
        if not prev:
            continue
        rows.append({"date": t["date"], "r": t["r_net"], "rs": 100 * (t["entry"] / prev[-1] - 1) - t["nifty_pct"]})
    dev = sorted(r["rs"] for r in rows if r["date"] < mid)
    lo, hi = dev[len(dev) // 3], dev[2 * len(dev) // 3]          # boundaries from DEVELOPMENT only
    groups = {"weak vs NIFTY (< %+.2f pts)" % lo: [r for r in rows if r["rs"] < lo],
              "middle": [r for r in rows if lo <= r["rs"] < hi],
              "strong vs NIFTY (>= %+.2f pts)" % hi: [r for r in rows if r["rs"] >= hi]}
    names = list(groups)
    res, d = group_report("EXP-6 relative strength at the trigger (boundaries from development; split %s):" % mid,
                          groups, mid, names[0], names[2])
    write_json(os.path.join(OUT, "exp6.json"), {"exp": "EXP-6", "split_date": mid, "bounds": [lo, hi], "groups": res,
                                                 "decision": d})
    print("  %s\n%s" % (d, DISCLAIMER))
    return 0


def cmd_exp7(a):
    doc, _, _, created = load_trades()
    u = universe()
    syms = sorted(s for s, r in u.items() if r["fno"])
    book = daily_book(created, syms)
    nifty = {b["t"].date(): b for b in BT.fetch("NIFTY 50", "1y", "1d", created)}
    rows = []
    for s, bars in book.items():
        closes = [b["c"] for b in bars]
        for i in range(SC.MIN_DAILY_BARS, len(bars) - 5):
            b = bars[i]
            if b["c"] < 50 or b["c"] * (b["v"] or 0) < 10e7:
                continue
            tags, _ = SC.find_setups(closes[:i + 1])
            if not ({"bull_flag", "oversold"} & set(tags)):
                continue
            buy, sell = bars[i + 1]["o"], bars[i + 5]["c"]
            n0, n5 = nifty.get(bars[i + 1]["t"].date()), nifty.get(bars[i + 5]["t"].date())
            net = 100 * (sell / buy - 1) - 0.30
            rows.append({"date": b["t"].date().isoformat(), "symbol": s, "setup": "bull_flag" if "bull_flag" in tags else "oversold",
                         "r": round(net, 3), "ex": round(net - 100 * (n5["c"] / n0["o"] - 1), 3) if (n0 and n5) else None})
    dates = sorted({r["date"] for r in rows})
    mid = dates[len(dates) // 2]
    print("EXP-7 daily setups as 5-day delivery trades (buy next open, sell 5th close, 0.30%% costs assumed); split %s:" % mid)
    out = {"exp": "EXP-7", "split_date": mid, "groups": {}}
    for name in ("bull_flag", "oversold"):
        sel = [r for r in rows if r["setup"] == name]
        g = {}
        for h in ("dev", "held"):
            part = [r for r in sel if (r["date"] < mid) == (h == "dev")]
            g[h] = {"net": stats([r["r"] for r in part]), "net_by_day": clustered(part),
                    "vs_nifty_by_day": clustered(part, "ex")}
        out["groups"][name] = g
        print("  %-10s net %% a trade: dev %-34s held-out %-34s | by day held-out %s | vs NIFTY by day held-out %s" % (
            name, fmt(g["dev"]["net"]).replace("R", "%"), fmt(g["held"]["net"]).replace("R", "%"),
            fmt(g["held"]["net_by_day"]).replace("R", "%"), fmt(g["held"]["vs_nifty_by_day"]).replace("R", "%")))
    write_json(os.path.join(OUT, "exp7.json"), out)
    print("Evidence for a style decision (delivery, multi-day), not a change to the intraday rule. " + DISCLAIMER)
    return 0


# ---------------------------------------------------------------- EXP-8 (mirror diagnostic)

def short_trade(closed, day, tick, cfg):
    """The mirror of the live long rule on one session: -> {date, r, outcome} or None."""
    from ndt.util import to_tick
    if len(closed) < 4:
        return None
    rng = [b for b in closed if b["slot"] < 3]
    if len(rng) < 3:
        return None
    oh, ol = max(b["h"] for b in rng), min(b["l"] for b in rng)
    before = datetime.datetime.combine(day, parse_hhmm(cfg.get("no_entries_before") or "09:30"))
    after = datetime.datetime.combine(day, parse_hhmm(cfg.get("no_entries_after") or "14:30"))
    trig = next((b for b in closed if b["slot"] >= 3 and before <= b["end"] <= after and b["c"] < ol), None)
    if not trig:
        return None
    e = trig["c"]
    stop = to_tick((oh + ol) / 2.0, tick, "up")
    risk = stop - e
    if risk <= 0 or risk < 2 * tick or risk < e * 0.0005:
        return None
    target = to_tick(e - 2 * risk, tick, "nearest")
    flat = datetime.datetime.combine(day, parse_hhmm(cfg.get("flat_by") or "15:05"))
    ex, leg, outcome = None, "entry", None
    for b in closed:
        if b["t"] < trig["end"]:
            continue
        if b["t"] >= flat:
            ex, outcome = b["o"], "flat"
            break
        if b["h"] >= stop:
            ex, leg, outcome = max(stop, b["o"]), "stop", "stop"
            break
        if b["l"] <= target:
            ex, leg, outcome = min(target, b["o"]), "target", "target"
            break
    if ex is None:
        return None
    sell = e - slippage.amount(e, tick, "entry", cfg)                    # market sell to open
    buy_stop = stop + slippage.amount(stop, tick, "stop", cfg)           # the SL-M buy at the stop
    buy = ex + slippage.amount(ex, tick, leg, cfg)
    max_loss = float(cfg.get("max_loss_per_trade_inr") or 500)
    qty = int(max_loss // (buy_stop - sell)) if buy_stop > sell else 0
    while qty > 0 and qty * (buy_stop - sell) + costs.round_trip(qty, buy_stop, sell, cfg)["total"] > max_loss:
        qty -= 1
    if qty <= 0:
        return None
    loss = qty * (buy_stop - sell) + costs.round_trip(qty, buy_stop, sell, cfg)["total"]
    pnl = qty * (sell - buy) - costs.round_trip(qty, buy, sell, cfg)["total"]
    return {"date": day.isoformat(), "r": pnl / loss, "outcome": outcome}


def cmd_exp8(a):
    from ndt.util import load_config
    cfg = load_config()
    doc, trades, mid, created = load_trades()
    u = universe()
    rows = []
    for s in sorted({t["symbol"] for t in trades}):
        raw = BT.fetch(s, "60d", "5m", created)
        for d in sorted({b["t"].date() for b in raw}):
            ss = session(d)
            if not ss or ss["kind"] != "regular":
                continue
            closed, _ = B.session_slice(raw, d, "5m", datetime.datetime.combine(d, ss["close"]))
            r = short_trade(closed, d, float(u[s]["tick"]), cfg)
            if r:
                rows.append(r)
    out = {"exp": "EXP-8", "split_date": mid, "trades": len(rows),
           "outcomes": {c: sum(1 for r in rows if r["outcome"] == c) for c in ("target", "stop", "flat")}}
    for h in ("dev", "held"):
        part = [r for r in rows if (r["date"] < mid) == (h == "dev")]
        out[h] = {"trades": stats([r["r"] for r in part]), "days": clustered(part)}
    write_json(os.path.join(OUT, "exp8.json"), out)
    print("EXP-8 mirror diagnostic: short the first close below the opening range (information only; long-only stays).")
    print("  %d trades (target %d, stop %d, flat %d); split %s" % (len(rows), out["outcomes"]["target"],
                                                                 out["outcomes"]["stop"], out["outcomes"]["flat"], mid))
    for h in ("dev", "held"):
        print("  %-9s trades %-36s by day %s" % ({"dev": "dev", "held": "held-out"}[h], fmt(out[h]["trades"]),
                                                fmt(out[h]["days"])))
    print(DISCLAIMER)
    return 0


# ---------------------------------------------------------------- EXP-9 (results-day breakouts)

RESULTS_FILING = __import__("re").compile(r"Financial Result|Outcome of Board Meeting", __import__("re").I)


def cmd_exp9(a):
    from ndt.clock import prev_trading_day
    doc, trades, mid, created = load_trades()
    dates = sorted({t["date"] for t in trades})
    fr = datetime.date.fromisoformat(dates[0]) - datetime.timedelta(days=2)
    to = datetime.date.fromisoformat(dates[-1])
    events = {}
    for s in sorted({t["symbol"] for t in trades}):
        try:
            fl = filings(s, fr, to)                        # the EXP-4 cache (same window)
        except NDTError:
            continue
        for t0, desc, text in fl:
            if not RESULTS_FILING.search(desc + " " + text):
                continue
            # overnight: after 15:30 on a session -> counts for the NEXT session; before 09:15 -> that day
            d = t0.date()
            if t0.time() >= datetime.time(15, 30) or not session(d):
                nd = d + datetime.timedelta(days=1)
                for _ in range(10):
                    if session(nd) and session(nd)["kind"] == "regular":
                        break
                    nd += datetime.timedelta(days=1)
                events.setdefault(s, set()).add(nd.isoformat())
            elif t0.time() < datetime.time(9, 15):
                events.setdefault(s, set()).add(d.isoformat())
    groups = {"results overnight, gap >= +1%": [], "results overnight, gap <= -1%": [],
              "results overnight, gap in between": [], "no results overnight": []}
    for t in trades:
        if t.get("r_net") is None or t.get("gap_pct") is None:
            continue
        row = {"date": t["date"], "r": t["r_net"]}
        if t["date"] in events.get(t["symbol"], ()):
            g = "results overnight, gap >= +1%" if t["gap_pct"] >= 1 else "results overnight, gap <= -1%" \
                if t["gap_pct"] <= -1 else "results overnight, gap in between"
            groups[g].append(row)
        else:
            groups["no results overnight"].append(row)
    small = [h for h in ("dev", "held") if sum(1 for r in groups["results overnight, gap >= +1%"]
                                               if (r["date"] < mid) == (h == "dev")) < 30]
    res, d = group_report("EXP-9 results-day breakouts (overnight NSE results filings; split %s):" % mid, groups, mid,
                          "no results overnight", "results overnight, gap >= +1%")
    if small:
        d = "not enough data: fewer than 30 gap-up results-day trades in %s" % " and ".join(
            {"dev": "development", "held": "held-out"}[h] for h in small)
    write_json(os.path.join(OUT, "exp9.json"), {"exp": "EXP-9", "split_date": mid, "groups": res, "decision": d,
                                                 "events": sum(len(v) for v in events.values())})
    print("  %d results events in the window. Decision: %s\n%s" % (sum(len(v) for v in events.values()), d, DISCLAIMER))
    return 0


# ---------------------------------------------------------------- EXP-10 (calibration)

def cmd_exp10(a):
    bt_dir = data_path("blindtest")
    checks = sorted(f for f in os.listdir(bt_dir) if f.startswith("sweep-") and f.endswith("-check.json"))
    if not checks:
        raise NDTError("no sweep check yet: python3 tools/blindtest.py sweep-check")
    chk = read_json(os.path.join(bt_dir, checks[-1]), "sweep check")
    rows = [r for r in chk["rows"] if r.get("outcome") in ("target", "stop", "flat")]
    days = sorted({r["day"] for r in rows})
    mid = days[len(days) // 2]
    base, seen = {}, {"target": 0, "stop": 0, "flat": 0}
    for d in days:
        tot = sum(seen.values())
        if tot >= 30:
            base[d] = {c: seen[c] / float(tot) for c in seen}
        for r in rows:
            if r["day"] == d:
                seen[r["outcome"]] += 1
    rows = [r for r in rows if r["day"] in base]

    def probs(r):
        f = r["forecast"]
        return {"target": f["p_target"], "stop": f["p_stop"], "flat": f["p_neither"]}

    def brier(sel, w):
        tot = 0.0
        for r in sel:
            p = probs(r)
            tot += sum((w * p[c] + (1 - w) * base[r["day"]][c] - (1.0 if r["outcome"] == c else 0.0)) ** 2 for c in p)
        return tot / len(sel)

    def cover(sel, k, lo, hi):
        n = ok = 0
        for r in sel:
            if r.get("price_at_flat") is None:
                continue
            s0, f = r["trigger"]["price"], r["forecast"]
            n += 1
            ok += s0 * (f[lo] / s0) ** k <= r["price_at_flat"] <= s0 * (f[hi] / s0) ** k
        return ok / float(n) if n else None
    dev = [r for r in rows if r["day"] < mid]
    held = [r for r in rows if r["day"] >= mid]
    ws = [i / 10.0 for i in range(11)]
    w = min(ws, key=lambda x: brier(dev, x))
    ks = [1.0 + 0.25 * i for i in range(9)]
    k = next((x for x in ks if cover(dev, x, "p5", "p95") >= 0.90), ks[-1])
    out = {"exp": "EXP-10", "sweep_check": checks[-1], "split_date": mid, "w": w, "k": k,
           "dev": {"brier_raw": round(brier(dev, 1.0), 4), "brier_base": round(brier(dev, 0.0), 4),
                   "brier_cal": round(brier(dev, w), 4), "in90_raw": cover(dev, 1.0, "p5", "p95"),
                   "in90_cal": cover(dev, k, "p5", "p95"), "in50_cal": cover(dev, k, "p25", "p75")},
           "held": {"brier_raw": round(brier(held, 1.0), 4), "brier_base": round(brier(held, 0.0), 4),
                    "brier_cal": round(brier(held, w), 4), "in90_raw": cover(held, 1.0, "p5", "p95"),
                    "in90_cal": cover(held, k, "p5", "p95"), "in50_raw": cover(held, 1.0, "p25", "p75"),
                    "in50_cal": cover(held, k, "p25", "p75")}}
    h = out["held"]
    adopt = h["brier_cal"] < min(h["brier_raw"], h["brier_base"]) and h["in90_cal"] is not None and \
        0.85 <= h["in90_cal"] <= 0.95
    out["decision"] = "ADOPT the calibrated odds and bands (shown next to the raw ones)" if adopt else \
        "keep the raw numbers (calibration did not pass on held-out)"
    write_json(os.path.join(OUT, "exp10.json"), out)
    print("EXP-10 calibration on %s (split %s): picked on development w = %.1f (weight on the Time Machine), k = %.2f "
          "(band widening)." % (checks[-1], mid, w, k))
    for name in ("dev", "held"):
        v = out[name]
        print("  %-9s Brier raw %.4f, base rate %.4f, calibrated %.4f | 90%% band raw %s, calibrated %s%s" % (
            {"dev": "dev", "held": "held-out"}[name], v["brier_raw"], v["brier_base"], v["brier_cal"],
            "%.1f%%" % (100 * v["in90_raw"]) if v["in90_raw"] is not None else "n/a",
            "%.1f%%" % (100 * v["in90_cal"]) if v["in90_cal"] is not None else "n/a",
            (" | 50%% band calibrated %.1f%%" % (100 * v["in50_cal"])) if v.get("in50_cal") is not None else ""))
    print("Decision: " + out["decision"])
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    for name in ("exp2", "exp3", "exp4", "exp5", "exp6", "exp7", "exp8", "exp9", "exp10"):
        p = sub.add_parser(name)
        p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    return {"exp2": cmd_exp2, "exp3": cmd_exp3, "exp4": cmd_exp4, "exp5": cmd_exp5, "exp6": cmd_exp6,
            "exp7": cmd_exp7, "exp8": cmd_exp8, "exp9": cmd_exp9, "exp10": cmd_exp10}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
