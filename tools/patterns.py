#!/usr/bin/env python3
"""Pattern test (nse-patterns, EXP-14): after a known NIFTY price pattern, did the market tend to bounce back or keep
falling? Each pattern is judged on development years and confirmed on held-out years.

    python3 tools/patterns.py run           # -> data/lab/patterns.json
    python3 tools/patterns.py show
    python3 tools/patterns.py today         # which patterns fired at the latest close, with their tested record

Data: NIFTYBEES (the NIFTY 50 ETF) adjusted daily prices from NSE's bhavcopy, 2005-01-01 onward (thin trading in
2002-2004 is left out); India VIX from NSE's index files where present. A pattern is read at the close of day t; the
outcome is NIFTYBEES' return from the NEXT session's open to the close h sessions later (h = 1, 5, 20), minus the
average of the same return over ALL days of the same period (the "excess"). Events of one pattern closer than h
sessions apart count once (the first), so samples do not overlap.

Patterns (fixed list, EXP-14):
  big_down        close-to-close fall of 2% or more          big_up          rise of 2% or more
  streak3_down    third (or later) consecutive lower close   gap_down        open 1% or more below the previous close
  rsi_oversold    RSI(14, Wilder) closes below 30            rsi_overbought  RSI(14) closes above 70
  below_200       close crosses below its 200-session average above_200      crosses above it
  death_cross     50-session average crosses below the 200   golden_cross    50 crosses above 200
  low_52w         close is the lowest of 252 sessions        high_52w        close is the highest of 252 sessions
  vix_spike       India VIX up 20% or more on the day        drawdown_10     first close 10% or more below the
                                                                             252-session high (after being above it)
Split: DEVELOPMENT 2005-2018, HELD-OUT 2019 onward. Labels (registered): "bounce" / "continuation" when the excess has
the same sign in both halves AND |t| >= 2 in the held-out half; "weak" when the signs agree but held-out |t| < 2;
"no pattern" when the signs differ. "Worth trading" also needs the held-out excess above 0.25% (NIFTYBEES round-trip
charges and slippage) for a bounce (long-only: a continuation can only mean staying out). 13 patterns x 3 horizons =
39 tests, so about two "bounce"/"continuation" labels are expected by chance alone: read them as leads, not rules.
Nothing here places orders. Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import math
import os

import _boot  # noqa: F401
from ndt import history as H
from ndt.util import DISCLAIMER, NDTError, data_path, write_json

OUT = data_path("lab", "patterns.json")
FIRST = datetime.date(2005, 1, 1)
DEV_END = "2018-12-31"
HORIZONS = (1, 5, 20)
PATTERNS = ("big_down", "big_up", "streak3_down", "gap_down", "rsi_oversold", "rsi_overbought", "below_200",
            "above_200", "death_cross", "golden_cross", "low_52w", "high_52w", "vix_spike", "drawdown_10")
DOWNSIDE = {"big_down", "streak3_down", "gap_down", "rsi_oversold", "below_200", "death_cross", "low_52w",
            "vix_spike", "drawdown_10"}
COST = 0.0025
T_HELD = 2.0


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def rsi(closes, n=14):
    """Wilder RSI; None for the first n values."""
    out = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = losses = 0.0
    for k in range(1, n + 1):
        d = closes[k] - closes[k - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    ag, al = gains / n, losses / n
    out[n] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    for k in range(n + 1, len(closes)):
        d = closes[k] - closes[k - 1]
        ag = (ag * (n - 1) + max(d, 0.0)) / n
        al = (al * (n - 1) + max(-d, 0.0)) / n
        out[k] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def sma(xs, n):
    out = [None] * len(xs)
    t = 0.0
    for k, x in enumerate(xs):
        t += x
        if k >= n:
            t -= xs[k - n]
        if k >= n - 1:
            out[k] = t / n
    return out


def signals(o, c, vix=None):
    """{pattern: [session indices where it fires at the close]} from opens o and closes c (lists)."""
    n = len(c)
    r = rsi(c)
    s50, s200 = sma(c, 50), sma(c, 200)
    out = {p: [] for p in PATTERNS}
    hi = None
    above_dd = True
    for k in range(1, n):
        ch = c[k] / c[k - 1] - 1
        if ch <= -0.02:
            out["big_down"].append(k)
        if ch >= 0.02:
            out["big_up"].append(k)
        if k >= 3 and c[k] < c[k - 1] < c[k - 2] < c[k - 3]:
            out["streak3_down"].append(k)
        if o[k] and o[k] / c[k - 1] - 1 <= -0.01:
            out["gap_down"].append(k)
        if r[k] is not None and r[k - 1] is not None:
            if r[k] < 30 <= r[k - 1]:
                out["rsi_oversold"].append(k)
            if r[k] > 70 >= r[k - 1]:
                out["rsi_overbought"].append(k)
        if s200[k] is not None and s200[k - 1] is not None:
            if c[k] < s200[k] and c[k - 1] >= s200[k - 1]:
                out["below_200"].append(k)
            if c[k] > s200[k] and c[k - 1] <= s200[k - 1]:
                out["above_200"].append(k)
            if s50[k] is not None and s50[k - 1] is not None:
                if s50[k] < s200[k] and s50[k - 1] >= s200[k - 1]:
                    out["death_cross"].append(k)
                if s50[k] > s200[k] and s50[k - 1] <= s200[k - 1]:
                    out["golden_cross"].append(k)
        if k >= 251:
            win = c[k - 251:k + 1]
            if c[k] <= min(win):
                out["low_52w"].append(k)
            if c[k] >= max(win):
                out["high_52w"].append(k)
            hi = max(win)
            dd = c[k] / hi - 1
            if dd <= -0.10 and above_dd:
                out["drawdown_10"].append(k)
                above_dd = False
            elif dd > -0.10:
                above_dd = True
        if vix and vix[k] and vix[k - 1] and vix[k] / vix[k - 1] - 1 >= 0.20:
            out["vix_spike"].append(k)
    return out


def forward(o, c, k, h):
    """Return from the open of session k+1 to the close of session k+h (None near the end)."""
    if k + h >= len(c) or not o[k + 1]:
        return None
    return c[k + h] / o[k + 1] - 1


def _t(xs):
    n = len(xs)
    if n < 3:
        return None
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return m / sd * math.sqrt(n) if sd else None


def evaluate(dates, o, c, sig, dev_end=DEV_END):
    """Per pattern and horizon: development and held-out stats of the excess forward return."""
    base = {}
    for h in HORIZONS:
        for half in ("dev", "held"):
            xs = [forward(o, c, k, h) for k in range(len(c)) if (dates[k] <= dev_end) == (half == "dev")]
            xs = [x for x in xs if x is not None]
            base[(h, half)] = sum(xs) / len(xs) if xs else 0.0
    out = {}
    for p, ks in sig.items():
        out[p] = {}
        for h in HORIZONS:
            res = {}
            for half in ("dev", "held"):
                last = -10 ** 9
                xs, hits = [], 0
                for k in ks:
                    if (dates[k] <= dev_end) != (half == "dev") or k - last < h:
                        continue
                    f = forward(o, c, k, h)
                    if f is None:
                        continue
                    last = k
                    xs.append(f - base[(h, half)])
                    hits += f > 0
                res[half] = {"events": len(xs), "excess": sum(xs) / len(xs) if xs else None, "t": _t(xs),
                             "up_share": hits / float(len(xs)) if xs else None, "base": base[(h, half)]}
            d, he = res["dev"], res["held"]
            if d["excess"] is None or he["excess"] is None or d["events"] < 5 or he["events"] < 5:
                label = "too few events"
            elif (d["excess"] > 0) != (he["excess"] > 0):
                label = "no pattern"
            elif he["t"] is not None and abs(he["t"]) >= T_HELD:
                label = "bounce" if he["excess"] > 0 else "continuation"
            else:
                label = "weak (%s)" % ("bounce" if he["excess"] > 0 else "continuation")
            res["label"] = label
            res["worth_trading"] = label == "bounce" and he["excess"] > COST
            out[p][str(h)] = res
    return out


def load_series():
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    s = p.series.get("NIFTYBEES")
    if s is None:
        raise NDTError("NIFTYBEES is not in the stored data: python3 tools/history.py sync")
    vix_by_day = {}
    for d in H.stored_days("index"):
        try:
            v = H.load_day("index", d)["rows"].get("India VIX")
        except (OSError, ValueError):
            continue
        if v:
            vix_by_day[d] = v[3]
    fair = H.fair_opens(p)          # NIFTYBEES's recorded open is unreliable in recent years (EXP-14b)
    dates, o, c, vix = [], [], [], []
    for k in range(len(s)):
        d = p.dates[s.day[k]]
        if d < FIRST:
            continue
        dates.append(d.isoformat())
        o.append(fair.get(d, s.o[k]))
        c.append(s.c[k])
        vix.append(vix_by_day.get(d))
    return dates, o, c, vix


def cmd_run(a):
    dates, o, c, vix = load_series()
    sig = signals(o, c, vix)
    res = evaluate(dates, o, c, sig)
    doc = {"registration": "EXP-14", "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "data": {"first": dates[0], "last": dates[-1], "sessions": len(dates)}, "dev_end": DEV_END,
           "source": "NSE bhavcopy (NIFTYBEES adjusted closes; opens from 2012-02-22 are fair opens from the NIFTY 50 "
                     "index's overnight change, EXP-14b), NSE index files (India VIX)", "patterns": res,
           "latest": {p: (dates[ks[-1]] if ks else None) for p, ks in sig.items()}}
    write_json(OUT, doc)
    _print(doc)
    return 0


def _print(doc):
    _say("EXP-14 pattern test, NIFTYBEES %s .. %s; development to %s, held-out after. Excess = next-open to h-session "
         "close return minus the average day." % (doc["data"]["first"], doc["data"]["last"], doc["dev_end"]))
    for p, by in doc["patterns"].items():
        for h, r in by.items():
            d, he = r["dev"], r["held"]
            _say("%-15s %2s d  dev %3d ev %+6.2f%% (t %5s) | held %3d ev %+6.2f%% (t %5s) up %3s  -> %s%s" % (
                p, h, d["events"], 100 * (d["excess"] or 0), "%.1f" % d["t"] if d["t"] is not None else "n/a",
                he["events"], 100 * (he["excess"] or 0), "%.1f" % he["t"] if he["t"] is not None else "n/a",
                "%.0f%%" % (100 * he["up_share"]) if he["up_share"] is not None else "n/a", r["label"],
                "  [worth trading]" if r["worth_trading"] else ""))


def cmd_show(a):
    if not os.path.exists(OUT):
        raise NDTError("run tools/patterns.py run first")
    with open(OUT, encoding="utf-8") as fh:
        _print(json.load(fh))
    _say(DISCLAIMER)
    return 0


def cmd_today(a):
    if not os.path.exists(OUT):
        raise NDTError("run tools/patterns.py run first")
    with open(OUT, encoding="utf-8") as fh:
        doc = json.load(fh)
    dates, o, c, vix = load_series()
    sig = signals(o, c, vix)
    k = len(dates) - 1
    fired = [p for p, ks in sig.items() if ks and ks[-1] >= k - 2]
    _say("Patterns at the latest closes (%s): %s" % (dates[-1], ", ".join(fired) or "none"))
    for p in fired:
        for h, r in doc["patterns"][p].items():
            he = r["held"]
            _say("  %-15s %2s sessions: held-out excess %+.2f%% (t %s, %d events) -> %s" % (
                p, h, 100 * (he["excess"] or 0), "%.1f" % he["t"] if he["t"] is not None else "n/a", he["events"],
                r["label"]))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("show")
    sub.add_parser("today")
    a = ap.parse_args()
    return {"run": cmd_run, "show": cmd_show, "today": cmd_today}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
