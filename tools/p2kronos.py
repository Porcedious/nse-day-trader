#!/usr/bin/env python3
"""P2 (EXPERIMENTS.md, registered 2026-11-16; Utkarsh approved, budget under $2): Kronos-mini re-tested on the
~310 clean sessions after its August 2025 release (one month grace), using the Upstox 5-minute cache P1 already
fetched (data/upstox5m/) instead of EXP-20's 40-session Yahoo snapshot -- and, because Upstox carries real volume
at every slot, the 09:15-bar-has-no-volume issue (code review finding F4) does not apply here, so that variant is
dropped. A small grid: top_p 0.9 (EXP-20's own setting) vs 1.0, context 240 (EXP-20b's live setting) vs 480 bars.
Cases always carry 480 bars of context; the narrower-context cells just tell Kronos to use fewer of them
(--max-context), so one case file covers the whole grid. Never touches tools/kronostest.py, EXP-20's snapshot, or
EXP-20b's live settings.

    python3 tools/p2kronos.py cases                      # build data/p2kronos/cases.jsonl (run once)
    ~/.ndt-modal/bin/modal run research/kronos/modal_app.py::p2 --cell topp0.9_ctx240 --probe 2   # time it first
    ~/.ndt-modal/bin/modal run research/kronos/modal_app.py::p2 --cell topp0.9_ctx240              # full cell
    python3 tools/p2kronos.py grade                       # score every research/kronos/p2/<cell>.jsonl found
"""

import datetime
import glob
import json
import os
import sys

import _boot  # noqa: F401
import live as L
from ndt.util import ROOT, data_path, write_json

SHARES = L.MARKET + L.PANEL
LOOK = 480                                                   # superset context; --max-context trims it per cell
RUNS = ("09:20", "12:20")
CLEAN_FROM = datetime.date(2025, 8, 25)                       # one month after Kronos's August 2025 release
CACHE = data_path("upstox5m")
CASES_DIR = data_path("p2kronos")
CASES = os.path.join(CASES_DIR, "cases.jsonl")
OUT = os.path.join(ROOT, "research", "kronos", "p2")
RESULT = os.path.join(OUT, "result.json")
RESULT_MD = os.path.join(OUT, "RESULT.md")
CELLS = ["topp0.9_ctx240", "topp0.9_ctx480", "topp1.0_ctx240", "topp1.0_ctx480"]


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _iso(t):
    return t.isoformat()


def load_symbol(sym):
    with open(os.path.join(CACHE, sym + ".json"), encoding="utf-8") as fh:
        rows = json.load(fh)
    return [{"t": datetime.datetime.fromisoformat(r[0]), "o": r[1], "h": r[2], "l": r[3], "c": r[4], "v": r[5]}
            for r in rows]


def cases(now_cutoff=None):
    """-> (cases, truth). Mirrors tools/kronostest.py build(), Upstox data, LOOK=480, days >= CLEAN_FROM only.

    Performance note (same bug and same fix as tools/p1history.py build_rows, found while running this): scanning
    the full multi-year `grid`/calling L.by_day(bars, cutoff) once per (day, run) rescans every bar of the
    symbol's whole history each time. `bisect` on a precomputed, monotonic list of bar end-times replaces the
    grid scan, and `all_days` (no cutoff) replaces `known` for L.forecast, which only ever reads days strictly
    before `today` -- those are complete regardless of cutoff."""
    import bisect
    os.makedirs(CASES_DIR, exist_ok=True)
    out_cases, truth = [], {}
    for sym in SHARES:
        bars = load_symbol(sym)
        all_days = L.by_day(bars)
        grid = sorted((b for d in all_days.values() for b in d.values()), key=lambda b: b["t"])
        end_times = [b["t"] + datetime.timedelta(seconds=L.STEP_S) for b in grid]
        days = [d for d in sorted(all_days) if d >= CLEAN_FROM]
        if now_cutoff:
            days = [d for d in days if d < now_cutoff]
        for d in days:
            full = all_days[d]
            end = L.price_at(full, L.END_SLOT, L.END_STALE)
            if end is None:
                continue
            for run in RUNS:
                cutoff = datetime.datetime.combine(d, datetime.time.fromisoformat(run))
                k = int((cutoff - datetime.datetime.combine(d, L.OPEN)).total_seconds() // L.STEP_S) - 1
                mine = {sl: b for sl, b in full.items() if sl <= k}
                used = [sl for sl in mine if k - L.STALE <= sl <= k]
                op = L.open_of(mine)
                if not used or not op:
                    continue
                price = mine[max(used)]["c"]
                pos = bisect.bisect_right(end_times, cutoff)
                ctx = grid[max(0, pos - LOOK):pos]
                if len(ctx) < LOOK:
                    continue
                f = L.forecast(all_days, d, k, price, op)     # EXP-18's own 60-session rule, for comparison only
                if not f:
                    continue
                cid = "%s|%s|%s" % (sym, d.isoformat(), run)
                y = [_iso(datetime.datetime.combine(d, L.OPEN) + datetime.timedelta(seconds=L.STEP_S * s))
                     for s in range(k + 1, L.END_SLOT + 1)]
                out_cases.append({"id": cid, "symbol": sym, "day": d.isoformat(), "run": run, "price": price,
                                  "x": [[_iso(b["t"]), b["o"], b["h"], b["l"], b["c"], b["v"] or 0] for b in ctx],
                                  "y_times": y})
                truth[cid] = {"end": end, "history": {"p": f["p"]["history"], "band50": f["band50"],
                                                      "band90": f["band90"], "qty": f["qty"]}}
    return out_cases, truth


def write_cases():
    cs, truth = cases()
    write_json(os.path.join(CASES_DIR, "truth.json"), truth)
    with open(CASES, "w", encoding="utf-8") as fh:
        for c in cs:
            fh.write(json.dumps(dict(c, run="%s/%d" % (c["run"], len(c["y_times"])))) + "\n")
    days = sorted({c["day"] for c in cs})
    _say("%d cases, %d sessions (%s..%s), %d shares -> %s" % (
        len(cs), len(days), days[0] if days else "-", days[-1] if days else "-", len(SHARES), CASES))


def kronos_view(price, ends, qty):
    n = len(ends)
    above = sum(1 for e in ends if e > price) + 0.5 * sum(1 for e in ends if e == price)
    profit = sum(1 for e in ends if L.net_pnl(qty, price, e) > 0)
    s = sorted(ends)
    return {"p": round((above + 0.5) / (n + 1), 4),
            "band50": [L.quantile(s, 0.25), L.quantile(s, 0.75)], "band90": [L.quantile(s, 0.05), L.quantile(s, 0.95)],
            "p_profit": round(profit / n, 4)}


def _load_preds(path):
    out = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                row = json.loads(line)
                out[row["id"]] = row["ends"]
    return out


def score_cell(cs, truth, preds):
    rows_by_day = {}
    for c in cs:
        ends = preds.get(c["id"])
        if not ends:
            continue
        t = truth[c["id"]]
        end, h = t["end"], t["history"]
        k = kronos_view(c["price"], ends, h["qty"])
        up = 1 if end > c["price"] else 0
        p = {"coin": 0.5, "history": h["p"], "kronos": k["p"]}
        rows_by_day.setdefault(c["day"], []).append({"up": up, "p": p,
            "brier": {m: round((p[m] - up) ** 2, 5) for m in p},
            "in90": {"kronos": k["band90"][0] <= end <= k["band90"][1],
                     "history": h["band90"][0] <= end <= h["band90"][1]}})
    days = sorted(rows_by_day)
    gains = [sum(rows_by_day[d][i]["brier"]["coin"] - rows_by_day[d][i]["brier"]["kronos"]
                for i in range(len(rows_by_day[d]))) / len(rows_by_day[d]) for d in days]
    half = len(gains) // 2
    n = len(gains)
    m = sum(gains) / n if n else None
    sd = (sum((g - m) ** 2 for g in gains) / (n - 1)) ** 0.5 if n > 1 else None
    t_stat = (m / (sd / n ** 0.5)) if sd else None
    all_rows = [r for rs in rows_by_day.values() for r in rs]
    return {"days": len(days), "forecasts": len(all_rows),
            "brier": {mod: round(sum(r["brier"][mod] for r in all_rows) / len(all_rows), 5) for mod in
                      ("coin", "history", "kronos")} if all_rows else None,
            "gain_per_day": round(m, 5) if m is not None else None, "t_over_days": round(t_stat, 2) if t_stat else None,
            "first_half_gain": round(sum(gains[:half]) / half, 5) if half else None,
            "second_half_gain": round(sum(gains[half:]) / half, 5) if half else None,
            "inside_90_kronos": round(sum(1 for r in all_rows if r["in90"]["kronos"]) / len(all_rows), 4)
                               if all_rows else None}


def grade():
    with open(CASES, encoding="utf-8") as fh:
        cs = [json.loads(line) for line in fh]
    with open(os.path.join(CASES_DIR, "truth.json"), encoding="utf-8") as fh:
        truth = json.load(fh)
    results = {}
    for path in sorted(glob.glob(os.path.join(OUT, "*.jsonl"))):
        cell = os.path.splitext(os.path.basename(path))[0]
        preds = _load_preds(path)
        results[cell] = score_cell(cs, truth, preds)
        _say(cell, results[cell])
    if not results:
        _say("no research/kronos/p2/<cell>.jsonl found yet -- run the Modal grid first")
        return None
    doc = {"experiment": "P2", "cells": CELLS, "results": results}
    write_json(RESULT, doc)
    with open(RESULT_MD, "w", encoding="utf-8") as fh:
        fh.write(result_md(doc))
    _say("wrote", RESULT, "and", RESULT_MD)
    return doc


def result_md(doc):
    lines = ["# P2: Kronos-mini re-tested on clean post-release sessions", "",
             "Written by `python3 tools/p2kronos.py grade`. Upstox 5-minute bars, sessions from %s onward, the "
             "EXP-18 panel + market shares, 09:20 and 12:20 runs. Pick the best cell on the first half of days, "
             "confirm on the second half -- same pass rule as EXP-20 (t >= 2.0 over days AND a gain in both "
             "halves). This never changes EXP-20 or the live EXP-20b.", "",
             "| Cell | Days | Forecasts | Brier coin | Brier Kronos | Brier history | t over days | 1st half | "
             "2nd half | Inside 90%% | Pass? |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for cell in doc["cells"]:
        r = doc["results"].get(cell)
        if not r:
            lines.append("| %s | - | - | - | - | - | - | - | - | - | not run |" % cell)
            continue
        passed = (r["t_over_days"] or -9) >= 2.0 and (r["first_half_gain"] or -1) > 0 and \
            (r["second_half_gain"] or -1) > 0
        b = r["brier"] or {}
        lines.append("| %s | %d | %d | %.4f | %.4f | %.4f | %s | %s | %s | %s | %s |" % (
            cell, r["days"], r["forecasts"], b.get("coin", 0), b.get("kronos", 0), b.get("history", 0),
            r["t_over_days"], r["first_half_gain"], r["second_half_gain"],
            ("%.0f%%" % (100 * r["inside_90_kronos"])) if r["inside_90_kronos"] is not None else "-",
            "YES" if passed else "no"))
    lines.append("")
    lines.append("Education and tooling, not financial advice.")
    return "\n".join(lines) + "\n"


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "cases"
    if cmd == "cases":
        write_cases()
    elif cmd == "grade":
        grade()
    else:
        _say("usage: p2kronos.py [cases|grade]")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
