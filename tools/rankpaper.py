#!/usr/bin/env python3
"""EXP-25: forward paper cohorts for EXP-13's monthly ranking (EXPERIMENTS.md has the registered rule).

    python3 tools/rankpaper.py record [--dry]   # seal the top 10 of the latest month end (first cohort: 30 Nov 2026)
    python3 tools/rankpaper.py mark             # value every cohort against NIFTYBEES, write forward-rank/RESULT.md

Mac only (needs the NSE panel in data/history; run `python3 tools/history.py sync` first). Paper only: nothing here
places an order. Not advice.
"""

import argparse
import json
import os
import sys

import _boot  # noqa: F401
import live as LV
import rank as RK
from ndt import costs as C
from ndt.util import NDTError, ROOT, inr, write_json

OUT = os.path.join(ROOT, "forward-rank")
FIRST_COHORT = "2026-11-30"
TOP = 10
CAPITAL = 200000.0
BENCH = "NIFTYBEES"


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def cohort_net_return(legs, capital=CAPITAL, kind="stock"):
    """legs = [(buy_open, sell_close)] equal weight over `capital`. Net return after Upstox delivery charges on both
    sides, whole money (no share rounding), no slippage. Pure function (tested)."""
    if not legs:
        return None
    each = capital / len(legs)
    end = 0.0
    for b, s in legs:
        value_out = each * s / b
        end += value_out - C.delivery_order(each, "buy", kind=kind) - C.delivery_order(value_out, "sell", kind=kind)
    return end / capital - 1


def _load_dev():
    with open(RK.DEV, encoding="utf-8") as fh:
        return json.load(fh)


def record(dry=False):
    mkt = RK._market()
    months, sc = RK._scores(mkt)
    cand = _load_dev()["candidate"]
    last_i = max(sc[cand])
    as_of = mkt.dates[last_i].isoformat()
    path = os.path.join(OUT, "%s.json" % as_of)
    if not dry and as_of < FIRST_COHORT:
        _say("latest month end is %s: the first registered cohort is the %s close; nothing recorded" % (as_of, FIRST_COHORT))
        return None
    if os.path.exists(path):
        _say("cohort %s already sealed" % as_of)
        return None
    s = sc[cand][last_i]
    order = sorted(s, key=lambda x: -s[x])[:TOP]
    picks = []
    for sym in order:
        ser = mkt.p.series[sym]
        picks.append({"symbol": sym, "score": round(s[sym], 4), "close": ser.raw[ser.upto(last_i)]})
    doc = LV.seal({"experiment": "EXP-25", "kind": "monthly paper cohort", "model": cand, "as_of": as_of,
                   "capital": CAPITAL, "picks": picks})
    if dry:
        _say("DRY RUN (nothing written): %s top %d at the close of %s: %s" % (
            cand, TOP, as_of, ", ".join(p["symbol"] for p in picks)))
        return doc
    os.makedirs(OUT, exist_ok=True)
    write_json(path, doc)
    _say("sealed", os.path.relpath(path, ROOT))
    return doc


def mark_cohort(doc, mkt):
    """Value one cohort. -> dict with state "closed" (next month end reached) or "open" (marked to the latest close)."""
    i0 = mkt.dates.index(__import__("datetime").date.fromisoformat(doc["as_of"]))
    last = len(mkt.dates) - 1
    if i0 + 1 > last:
        return {"as_of": doc["as_of"], "state": "waiting", "n": 0}
    later = [m for m in mkt.month_ends if m > i0]
    end_i = later[0] if later and later[0] <= last else last
    state = "closed" if later and later[0] <= last else "open"

    def leg(sym):
        ser = mkt.p.series.get(sym)
        if ser is None:
            return None
        kb, ks = ser.upto(i0 + 1), ser.upto(end_i)
        if kb is None or ks is None or kb <= ser.upto(i0) or ser.o[kb] <= 0:
            return None
        return ser.o[kb], ser.c[ks]
    legs = [x for x in (leg(p["symbol"]) for p in doc["picks"]) if x]
    bench = leg(BENCH)
    ret = cohort_net_return(legs)
    b = cohort_net_return([bench], kind="equity_etf") if bench else None
    return {"as_of": doc["as_of"], "state": state, "buy_after": mkt.dates[i0 + 1].isoformat(),
            "value_at": mkt.dates[end_i].isoformat(), "n": len(legs), "net_return": ret, "bench_return": b,
            "excess": (ret - b) if ret is not None and b is not None else None}


def _t(xs):
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / n
    sd = (sum((x - m) ** 2 for x in xs) / (n - 1)) ** 0.5
    return m / (sd / n ** 0.5) if sd else None


def mark():
    mkt = RK._market()
    files = sorted(n for n in os.listdir(OUT) if n[:2] == "20" and n.endswith(".json")) if os.path.isdir(OUT) else []
    rows = []
    for n in files:
        with open(os.path.join(OUT, n), encoding="utf-8") as fh:
            doc = json.load(fh)
        if not LV.sealed_ok(doc):
            _say("refused (edited after sealing):", n)
            continue
        rows.append(mark_cohort(doc, mkt))
    closed = [r for r in rows if r["state"] == "closed" and r["excess"] is not None]
    ex = [r["excess"] for r in closed]
    s = {"experiment": "EXP-25", "cohorts": rows, "closed": len(closed), "review_at": 12,
         "mean_excess": sum(ex) / len(ex) if ex else None, "t": _t(ex),
         "beat_share": sum(1 for x in ex if x > 0) / len(ex) if ex else None}
    write_json(os.path.join(OUT, "result.json"), s)
    with open(os.path.join(OUT, "RESULT.md"), "w", encoding="utf-8") as fh:
        fh.write(result_md(s))
    _say("%d cohorts, %d closed" % (len(rows), len(closed)))
    return s


def result_md(s):
    pct = lambda x: "-" if x is None else "%+.1f%%" % (100 * x)  # noqa: E731
    L_ = ["# EXP-25: monthly ranking, forward paper cohorts", "",
          "Written by `python3 tools/rankpaper.py mark`. Top 10 of EXP-13's M2 at each month-end close, bought at the next "
          "open, valued at the next month-end close, Rs 2,00,000 paper, Upstox delivery charges, against the same money "
          "in NIFTYBEES. %d closed cohorts of the 12 needed for a verdict." % s["closed"], "",
          "| As of | State | Value at | Names | Net return | NIFTYBEES | Excess |", "|---|---|---|---|---|---|---|"]
    for r in s["cohorts"]:
        L_.append("| %s | %s | %s | %s | %s | %s | %s |" % (r["as_of"], r["state"], r.get("value_at", "-"), r["n"],
                                                         pct(r.get("net_return")), pct(r.get("bench_return")),
                                                         pct(r.get("excess"))))
    if s["closed"] >= s["review_at"]:
        L_ += ["", "Mean monthly excess %s, t %s, beat NIFTYBEES in %s of cohorts." % (
            pct(s["mean_excess"]), None if s["t"] is None else round(s["t"], 2), pct(s["beat_share"]))]
    else:
        L_ += ["", "No verdict before %d closed cohorts." % s["review_at"]]
    L_ += ["", "Education and tooling, not financial advice."]
    return "\n".join(L_) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("record", "mark"))
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    try:
        if a.what == "record":
            record(a.dry)
        else:
            mark()
    except NDTError as e:
        _say("error:", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
