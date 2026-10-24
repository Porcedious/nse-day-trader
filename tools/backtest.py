#!/usr/bin/env python3
"""Backtest (nse-backtest): how the toolkit's own rules did on past sessions, and what made a difference.

    python3 tools/backtest.py orb                      # F&O stocks, the last ~57 sessions of 5-minute bars (Yahoo)
    python3 tools/backtest.py orb --symbols CYIENT,TCS --json
    python3 tools/backtest.py daily                    # daily-scan setups over a year: 1 and 5 sessions vs NIFTY 50
    python3 tools/backtest.py orb --write              # also save data/backtest/orb.json (the dashboard reads it)
    python3 tools/backtest.py orb --grid               # the same triggers under 8 exits: or-mid/or-low x 1/1.5/2/3R

orb    For every stock and past session: the LIVE entry rule (tools/entry.py evaluate: the first
       5-minute bar after the 15-minute range that CLOSES above the range high, closing between
       no_entries_before and no_entries_after), then the default plan graded exactly like
       tools/grade.py (or-mid stop, 2R, flat_by, max-loss size, charges and slippage).
       Context known AT the trigger (no look-ahead): NIFTY 50's change from its previous close at
       the trigger bar's close, NIFTY above its own 09:15 open or not, the stock's opening gap, the
       range width, the trigger time, how far the close is over the range high, and the trigger
       bar's volume against the range bars (Yahoo has no 09:15 volume, so bars 2 and 3).
daily  Each setup of tools/scan.py (the same find_setups and liquidity filter, Rs 50 and Rs 10 crore)
       on each day of a year of daily bars; the return 1 and 5 sessions later against NIFTY 50
       over the same days, and against the average of ALL stock-days (the base rate).
Factor table (orb): each context in three equal groups (terciles) or yes/no. Per group: trades,
target share with a Wilson 95% interval, average R after costs with a 95% interval (mean +- 1.96
standard errors), and the average R in the first and in the second half of the dates. A difference
is a LEAD only when the two outer groups' AVERAGE-R intervals do not overlap AND both halves of the
dates point the same way (the target share alone misleads: a narrow range reaches 2R more often
because its target is closer, and is stopped more often too). Everything else is
noise until more sessions say otherwise; P5 grades (tools/grade.py) add one session a day.

Limits, printed with every result: about 57 sessions of free, unofficial Yahoo bars; today's F&O
list (survivorship: stocks that left F&O are missing); modelled fills. Not a forecast.
5-minute and daily charts are cached for the day in data/cache/backtest/. Exit code 0 with results.
"""

import argparse
import datetime
import json
import os
import statistics
import sys

import _boot  # noqa: F401
from ndt import bars as B
from ndt import yahoo
from ndt.clock import now_ist, parse_hhmm, parse_now, session
from ndt.instruments import universe
from ndt.util import DISCLAIMER, NDTError, cache_path, data_path, inr, load_config, write_json

import entry as EN
import grade as G
import scan as SC

OUT = data_path("backtest")
LIMITS = ("about 57 sessions of free, unofficial Yahoo 5-minute bars; today's F&O list (survivorship bias); "
          "modelled fills and costs. A backtest is not a forecast.")
Z = 1.96


# ---------------------------------------------------------------- data

def _cache_dir(now):
    return cache_path("backtest", now.date().isoformat())


def fetch(sym, rng, interval, now, text_loader=None):
    """Bars for one symbol (or ^NSEI as 'NIFTY 50'), cached for the day."""
    path = os.path.join(_cache_dir(now), "%s-%s-%s.json.gz" % (sym.replace(" ", "_"), rng, interval))
    if os.path.exists(path):
        return B.load_offline(path, sym)[0]
    if text_loader:
        raw = text_loader(sym, rng, interval)
    elif sym == "NIFTY 50":
        raw = yahoo._get("/v8/finance/chart/%%5ENSEI?range=%s&interval=%s" % (rng, interval))
    else:
        raw = None
    s = yahoo.chart(sym, rng, interval, text=raw) if raw is not None else yahoo.chart(sym, rng, interval)
    try:
        B.save_bars(path, sym, s["bars"], "yahoo")
    except OSError:
        pass
    return s["bars"]


def daily_closes(bars):
    return {b["t"].date(): b for b in bars}


def prev_close(book, day):
    ds = [d for d in book if d < day]
    return book[max(ds)]["c"] if ds else None


# ---------------------------------------------------------------- orb

DEFAULT_VARIANT = ("or_mid", 2.0)
GRID = [(s, r) for s in ("or_mid", "or_low") for r in (1.0, 1.5, 2.0, 3.0)]


def orb_trades(sym, raw5, daily, nifty5, niftyd, tick, cfg, now, variants=(DEFAULT_VARIANT,)):
    """Every past session's trigger, graded under each (stop rule, target R) variant. -> list of trades (dicts),
    each with "variant"."""
    out = []
    days = sorted({b["t"].date() for b in raw5})
    n5 = {}
    for b in nifty5:
        n5.setdefault(b["t"].date(), {})[b["t"].strftime("%H:%M")] = b
    for day in days:
        s = session(day)
        if not s or s["kind"] != "regular":
            continue
        close_dt = datetime.datetime.combine(day, s["close"])
        if close_dt > now:
            continue                                   # a session still trading is never used
        closed, _ = B.session_slice(raw5, day, "5m", close_dt)
        if len(closed) < 10:
            continue
        doc = {"symbol": sym, "source": "yahoo", "bars": closed, "forming": None, "notes": [], "prev_close": None,
               "data_time": None}
        res = EN.evaluate(doc, close_dt, setup="orb", or_minutes=15, interval="5m", cfg=cfg)
        if res["status"] != "triggered":
            continue
        trig, orr = res["trigger"], res["opening_range"]
        st = {"date": day, "entry": trig["price"], "trigger_end": parse_hhmm(trig["close_time"]),
              "or_high": orr["high"], "or_low": orr["low"], "interval": "5m"}
        graded = []
        for stop_rule, target_r in variants:
            m, why = G.grade_intraday(st, closed, tick, cfg, target_r, stop_rule)
            if m and m.get("outcome") != "refused":
                m["variant"] = "%s %gR" % (stop_rule.replace("_", "-"), target_r)
                graded.append(m)
        if not graded:
            continue
        pc = prev_close(daily, day)
        npc = prev_close(niftyd, day)
        nb = n5.get(day, {})
        nt = nb.get(trig["bar_start"])
        nopen = nb.get("09:15")
        vols = [b["v"] for b in closed if b["slot"] < 3 and b.get("v")]
        tb = next((b for b in closed if b["t"].strftime("%H:%M") == trig["bar_start"]), None)
        ctx = dict(symbol=sym, date=day.isoformat(), weekday=day.strftime("%a"),
                 gap_pct=round(100 * (closed[0]["o"] / pc - 1), 3) if pc else None,
                 or_width_pct=round(100 * (orr["high"] / orr["low"] - 1), 3),
                 trig_min=int((datetime.datetime.combine(day, st["trigger_end"]) -
                               datetime.datetime.combine(day, s["open"])).total_seconds() // 60),
                 pct_over=trig["pct_over"],
                 vol_x=round(tb["v"] / statistics.mean(vols), 3) if (tb and tb.get("v") and vols) else None,
                 nifty_pct=round(100 * (nt["c"] / npc - 1), 3) if (nt and npc) else None,
                 nifty_above_open=(nt["c"] > nopen["o"]) if (nt and nopen) else None)
        for m in graded:
            m.update(ctx)
            out.append(m)
    return out


FACTORS = [("nifty_pct", "NIFTY 50 change at the trigger (%)"), ("nifty_above_open", "NIFTY above its 09:15 open"),
           ("gap_pct", "stock's opening gap (%)"), ("or_width_pct", "opening-range width (% of price)"),
           ("trig_min", "trigger time (minutes after 09:15)"), ("pct_over", "close over the range high (%)"),
           ("vol_x", "trigger-bar volume vs range bars (x)")]


def wilson(k, n):
    if n <= 0:
        return None
    p = float(k) / n
    d = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * ((p * (1 - p) / n + Z * Z / (4.0 * n * n)) ** 0.5) / d
    return round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)


def group_stats(trades, mid_date):
    n = len(trades)
    k = sum(1 for t in trades if t["outcome"] == "target")
    rs = [t["r_net"] for t in trades if t.get("r_net") is not None]
    first = [t["r_net"] for t in trades if t["date"] < mid_date and t.get("r_net") is not None]
    second = [t["r_net"] for t in trades if t["date"] >= mid_date and t.get("r_net") is not None]
    sd = statistics.stdev(rs) if len(rs) > 1 else None
    r_ci = (round(statistics.mean(rs) - Z * sd / len(rs) ** 0.5, 3), round(statistics.mean(rs) + Z * sd / len(rs) ** 0.5, 3)) \
        if sd is not None else None
    return {"n": n, "target": k, "stop": sum(1 for t in trades if t["outcome"] == "stop"), "r_ci": r_ci,
            "flat": sum(1 for t in trades if t["outcome"] == "flat"),
            "target_share": round(k / float(n), 4) if n else None, "ci": wilson(k, n),
            "avg_r_net": round(statistics.mean(rs), 3) if rs else None,
            "avg_r_first_half": round(statistics.mean(first), 3) if first else None,
            "avg_r_second_half": round(statistics.mean(second), 3) if second else None,
            "pnl_net": round(sum(t["pnl_net"] for t in trades if t.get("pnl_net") is not None), 2)}


def factor_table(trades):
    """Per factor: groups (terciles or yes/no) with stats, and whether the outer groups differ in a way that held
    in both halves of the dates (a LEAD) or not (noise)."""
    dates = sorted(t["date"] for t in trades)
    mid = dates[len(dates) // 2] if dates else ""
    out = []
    for key, label in FACTORS:
        vals = [t for t in trades if t.get(key) is not None]
        if len(vals) < 30:
            out.append({"factor": key, "label": label, "groups": [], "verdict": "too few trades (%d)" % len(vals)})
            continue
        if isinstance(vals[0][key], bool):
            groups = [("no", [t for t in vals if not t[key]]), ("yes", [t for t in vals if t[key]])]
        else:
            xs = sorted(t[key] for t in vals)
            lo, hi = xs[len(xs) // 3], xs[2 * len(xs) // 3]
            groups = [("low (< %g)" % lo, [t for t in vals if t[key] < lo]),
                      ("middle", [t for t in vals if lo <= t[key] < hi]),
                      ("high (>= %g)" % hi, [t for t in vals if t[key] >= hi])]
        stats = [dict(group_stats(g, mid), group=name) for name, g in groups]
        a, b = stats[0], stats[-1]
        verdict = "noise"
        if a["n"] >= 15 and b["n"] >= 15 and a["r_ci"] and b["r_ci"]:
            apart = a["r_ci"][1] < b["r_ci"][0] or b["r_ci"][1] < a["r_ci"][0]
            same = None not in (a["avg_r_first_half"], a["avg_r_second_half"], b["avg_r_first_half"],
                                b["avg_r_second_half"]) and \
                ((b["avg_r_first_half"] - a["avg_r_first_half"]) * (b["avg_r_second_half"] - a["avg_r_second_half"]) > 0)
            if apart and same:
                verdict = "LEAD: %s does better" % (b["group"] if b["avg_r_net"] > a["avg_r_net"] else a["group"])
            elif same:
                verdict = "direction held in both halves, but the intervals overlap: not enough evidence yet"
        out.append({"factor": key, "label": label, "groups": stats, "verdict": verdict})
    return out


def cmd_orb(a):
    now = parse_now(a.now)
    cfg = load_config()
    u = universe()
    syms = [s.strip().upper() for s in a.symbols.split(",")] if a.symbols else sorted(s for s, r in u.items() if r["fno"])
    syms = [s for s in syms if s in u][:a.limit or None]
    if not syms:
        raise NDTError("no symbols to backtest")
    print("Backtest: opening-range breakouts on %d stocks, Yahoo 5-minute bars (free, unofficial)..." % len(syms),
          file=sys.stderr)
    nifty5 = fetch("NIFTY 50", "60d", "5m", now)
    niftyd = daily_closes(fetch("NIFTY 50", "1y", "1d", now))
    variants = GRID if a.grid else [DEFAULT_VARIANT]
    trades, failed = [], {}
    for i, s in enumerate(syms):
        try:
            trades += orb_trades(s, fetch(s, "60d", "5m", now), daily_closes(fetch(s, "1y", "1d", now)), nifty5,
                                 niftyd, float(u[s]["tick"]), cfg, now, variants)
        except NDTError as e:
            failed[s] = str(e)
        if (i + 1) % 50 == 0:
            print("  %d of %d stocks" % (i + 1, len(syms)), file=sys.stderr)
    if not trades:
        raise NDTError("no trades in the backtest (%d stocks failed)" % len(failed))
    if a.grid:
        return report_grid(trades, len(syms), failed, now, a)
    dates = sorted({t["date"] for t in trades})
    doc = {"created_at": now.strftime("%Y-%m-%d %H:%M IST"), "kind": "orb", "stocks": len(syms), "failed": failed,
           "sessions": len(dates), "from": dates[0], "to": dates[-1], "rule": trades[0]["rule"],
           "slippage": trades[0]["slippage"], "overall": group_stats(trades, dates[len(dates) // 2]),
           "factors": factor_table(trades), "limits": LIMITS, "trades": trades}
    if a.write:
        write_json(os.path.join(OUT, "orb.json"), doc)
    if a.json:
        print(json.dumps({k: v for k, v in doc.items() if k != "trades"}, indent=2, default=str))
        return 0
    o = doc["overall"]
    print("ORB backtest, %s to %s (%d sessions), %d stocks (%d failed): %d trades." % (
        doc["from"], doc["to"], doc["sessions"], doc["stocks"], len(failed), o["n"]))
    print("Rule: %s; %s." % (doc["rule"], doc["slippage"]))
    print("Target %d, stop %d, flat %d: target share %.1f%% (95%% %s). Average %+.3fR after charges and slippage; "
          "first half %+.3fR, second half %+.3fR. Total %s at your max-loss size." % (
              o["target"], o["stop"], o["flat"], 100 * o["target_share"], _ci(o["ci"]), o["avg_r_net"],
              o["avg_r_first_half"], o["avg_r_second_half"], inr(o["pnl_net"], sign=True)))
    print("")
    for f in doc["factors"]:
        print("%s: %s" % (f["label"], f["verdict"]))
        for g in f["groups"]:
            print("    %-22s n=%-4d target %5.1f%% (%s)  avg %+.3fR (95%% %s)  halves %+.3f / %+.3f" % (
                g["group"], g["n"], 100 * (g["target_share"] or 0), _ci(g["ci"]), g["avg_r_net"] or 0,
                "%+.2f to %+.2f" % tuple(g["r_ci"]) if g["r_ci"] else "n/a",
                g["avg_r_first_half"] or 0, g["avg_r_second_half"] or 0))
    print("")
    print("Limits: " + LIMITS + " " + DISCLAIMER)
    if a.write:
        print("Wrote data/backtest/orb.json.")
    return 0


def report_grid(trades, n_stocks, failed, now, a):
    """Every exit variant on the same triggers: average R before and after costs, both halves."""
    dates = sorted({t["date"] for t in trades})
    mid = dates[len(dates) // 2]
    rows = []
    for stop_rule, target_r in GRID:
        name = "%s %gR" % (stop_rule.replace("_", "-"), target_r)
        tt = [t for t in trades if t["variant"] == name]
        g = group_stats(tt, mid)
        g.update(variant=name, avg_r_gross=round(statistics.mean(t["r_gross"] for t in tt), 3) if tt else None)
        rows.append(g)
    doc = {"created_at": now.strftime("%Y-%m-%d %H:%M IST"), "kind": "orb-grid", "stocks": n_stocks,
           "failed": failed, "from": dates[0], "to": dates[-1], "sessions": len(dates), "variants": rows,
           "limits": LIMITS}
    if a.write:
        write_json(os.path.join(OUT, "orb-grid.json"), doc)
    if a.json:
        print(json.dumps(doc, indent=2, default=str))
        return 0
    print("ORB exit variants on the same triggers, %s to %s (%d sessions), %d stocks. Average R per trade:"
          % (doc["from"], doc["to"], doc["sessions"], n_stocks))
    print("  %-12s %6s %8s %10s %10s %18s %16s" % ("variant", "trades", "target", "before", "after", "after, 95%",
                                                 "halves (after)"))
    for g in rows:
        print("  %-12s %6d %7.1f%% %+10.3f %+10.3f %18s %+7.3f / %+.3f" % (
            g["variant"], g["n"], 100 * (g["target_share"] or 0), g["avg_r_gross"] or 0, g["avg_r_net"] or 0,
            "%+.3f to %+.3f" % tuple(g["r_ci"]) if g["r_ci"] else "n/a", g["avg_r_first_half"] or 0,
            g["avg_r_second_half"] or 0))
    print("Eight variants were tried on the same data: the best of them looks better than it is (multiple "
          "comparisons). A variant is worth a forward test only if it is positive after costs in BOTH halves.")
    print("Limits: " + LIMITS + " " + DISCLAIMER)
    return 0


def _ci(ci):
    return "%.0f-%.0f%%" % (100 * ci[0], 100 * ci[1]) if ci else "n/a"


# ---------------------------------------------------------------- daily

def daily_rows(sym, bars, nifty, min_price=50.0, min_turnover=10e7):
    """Setups on each day (closes up to that day only) and the returns that followed."""
    bars = sorted(bars, key=lambda b: b["t"])
    closes = [b["c"] for b in bars]
    out = []
    for i in range(SC.MIN_DAILY_BARS, len(bars) - 1):
        b = bars[i]
        if b["c"] < min_price or (b["c"] * (b["v"] or 0)) < min_turnover:
            continue
        tags, _ = SC.find_setups(closes[:i + 1])
        d0 = b["t"].date()
        row = {"symbol": sym, "date": d0.isoformat(), "setups": tags}
        for n in (1, 5):
            if i + n < len(bars):
                dn = bars[i + n]["t"].date()
                r = 100 * (closes[i + n] / closes[i] - 1)
                n0, nn = nifty.get(d0), nifty.get(dn)
                row["ret%d" % n] = round(r, 3)
                row["ex%d" % n] = round(r - 100 * (nn["c"] / n0["c"] - 1), 3) if (n0 and nn) else None
        out.append(row)
    return out


def cmd_daily(a):
    now = parse_now(a.now)
    u = universe()
    syms = [s.strip().upper() for s in a.symbols.split(",")] if a.symbols else sorted(s for s, r in u.items() if r["fno"])
    syms = [s for s in syms if s in u][:a.limit or None]
    print("Backtest: daily setups on %d stocks, a year of Yahoo daily bars..." % len(syms), file=sys.stderr)
    nifty = daily_closes(fetch("NIFTY 50", "1y", "1d", now))
    rows, failed = [], {}
    for s in syms:
        try:
            rows += daily_rows(s, fetch(s, "1y", "1d", now), nifty)
        except NDTError as e:
            failed[s] = str(e)
    if not rows:
        raise NDTError("no stock-days in the backtest")
    dates = sorted({r["date"] for r in rows})
    mid = dates[len(dates) // 2]

    def agg(rs):
        out = {"n": len(rs)}
        for n in (1, 5):
            ex = [r["ex%d" % n] for r in rs if r.get("ex%d" % n) is not None]
            out["avg_ret%d" % n] = round(statistics.mean(r["ret%d" % n] for r in rs if "ret%d" % n in r), 3) \
                if any("ret%d" % n in r for r in rs) else None
            out["avg_ex%d" % n] = round(statistics.mean(ex), 3) if ex else None
            out["beat%d" % n] = round(sum(1 for x in ex if x > 0) / float(len(ex)), 4) if ex else None
            out["ci%d" % n] = wilson(sum(1 for x in ex if x > 0), len(ex)) if ex else None
            for half, sel in (("first", [r for r in rs if r["date"] < mid]), ("second", [r for r in rs if r["date"] >= mid])):
                e = [r["ex%d" % n] for r in sel if r.get("ex%d" % n) is not None]
                out["avg_ex%d_%s" % (n, half)] = round(statistics.mean(e), 3) if e else None
        return out
    base = agg(rows)
    setups = {}
    for k, _ in SC.SETUPS:
        setups[k] = agg([r for r in rows if k in r["setups"]])
    doc = {"created_at": now.strftime("%Y-%m-%d %H:%M IST"), "kind": "daily", "stocks": len(syms), "failed": failed,
           "from": dates[0], "to": dates[-1], "base_rate": base, "setups": setups,
           "limits": "a year of free Yahoo daily bars; today's F&O list (survivorship bias); close-to-close returns, "
                     "no costs. A backtest is not a forecast."}
    if a.write:
        write_json(os.path.join(OUT, "daily.json"), doc)
    if a.json:
        print(json.dumps(doc, indent=2, default=str))
        return 0
    print("Daily-setup backtest, %s to %s, %d stocks (%d failed), %s stock-days." % (
        doc["from"], doc["to"], doc["stocks"], len(failed), "{:,}".format(base["n"])))
    print("Excess = the stock's return minus NIFTY 50's over the same sessions, in points. Beat = share that beat NIFTY.")
    line = "  %-18s n=%-6s 1d excess %+.3f (beat %4.1f%%)   5d excess %+.3f (beat %4.1f%%, 95%% %s)  5d halves %+.3f / %+.3f"
    for name, g in [("ALL stock-days", base)] + [(SC.LABEL[k], v) for k, v in setups.items()]:
        if not g["n"] or g.get("avg_ex5") is None:
            print("  %-18s n=%d" % (name, g["n"]))
            continue
        print(line % (name[:18], "{:,}".format(g["n"]), g["avg_ex1"], 100 * g["beat1"], g["avg_ex5"], 100 * g["beat5"],
                      _ci(g["ci5"]), g["avg_ex5_first"] or 0, g["avg_ex5_second"] or 0))
    print("A setup earns its place only if it beats ALL stock-days in both halves, after costs you pay to trade it.")
    print("Limits: " + doc["limits"] + " " + DISCLAIMER)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    for name in ("orb", "daily"):
        p = sub.add_parser(name)
        p.add_argument("--symbols", help="comma-separated NSE symbols (default: the F&O stocks)")
        p.add_argument("--limit", type=int, default=0, help="first N symbols only")
        p.add_argument("--now", help='pretend it is this IST time (sessions after it are not used)')
        p.add_argument("--write", action="store_true")
        p.add_argument("--json", action="store_true")
        if name == "orb":
            p.add_argument("--grid", action="store_true", help="every exit variant: stop or-mid/or-low x 1R/1.5R/2R/3R")
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    return {"orb": cmd_orb, "daily": cmd_daily}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
