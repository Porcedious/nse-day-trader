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


FIRST_HALF_DAYS = 150          # registered: pick on the first 150 sessions by date, confirm on the rest


def _rows_by_day(cs, truth, preds):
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
        rows_by_day.setdefault(c["day"], []).append({
            "up": up, "p": p, "brier": {m: round((p[m] - up) ** 2, 5) for m in p},
            "in90": {"kronos": k["band90"][0] <= end <= k["band90"][1],
                     "history": h["band90"][0] <= end <= h["band90"][1]}})
    return rows_by_day


def _t(gains):
    n = len(gains)
    if n < 2:
        return None
    m = sum(gains) / n
    sd = (sum((g - m) ** 2 for g in gains) / (n - 1)) ** 0.5
    return m / (sd / n ** 0.5) if sd else None


def score_days(rows_by_day, days):
    """Kronos against the coin over `days` (sorted): Brier, t over days, gain in each half of these days."""
    gains = [sum(r["brier"]["coin"] - r["brier"]["kronos"] for r in rows_by_day[d]) / len(rows_by_day[d])
             for d in days if rows_by_day.get(d)]
    rows = [r for d in days for r in rows_by_day.get(d, [])]
    if not rows:
        return None
    half = len(gains) // 2
    t = _t(gains)
    return {"days": len(gains), "forecasts": len(rows),
            "brier_coin": round(sum(r["brier"]["coin"] for r in rows) / len(rows), 5),
            "brier_kronos": round(sum(r["brier"]["kronos"] for r in rows) / len(rows), 5),
            "brier_history": round(sum(r["brier"]["history"] for r in rows) / len(rows), 5),
            "gain_per_day": round(sum(gains) / len(gains), 5), "t_over_days": round(t, 2) if t else None,
            "first_half_gain": round(sum(gains[:half]) / half, 5) if half else None,
            "second_half_gain": round(sum(gains[half:]) / (len(gains) - half), 5) if len(gains) - half else None,
            "inside_90_kronos": round(sum(1 for r in rows if r["in90"]["kronos"]) / len(rows), 4)}


def score_cell(cs, truth, preds):
    """Registered rule: first FIRST_HALF_DAYS sessions pick the cell, the later sessions confirm it."""
    rbd = _rows_by_day(cs, truth, preds)
    days = sorted(rbd)
    return {"pick": score_days(rbd, days[:FIRST_HALF_DAYS]), "confirm": score_days(rbd, days[FIRST_HALF_DAYS:])}


def passed(confirm):
    return bool(confirm) and (confirm["t_over_days"] or -9) >= 2.0 and (confirm["first_half_gain"] or -1) > 0 \
        and (confirm["second_half_gain"] or -1) > 0


def pick_cell(results):
    """The cell with the lowest Kronos Brier on the pick sessions (None when no cell has any)."""
    have = {c: r for c, r in results.items() if r.get("pick")}
    return min(have, key=lambda c: have[c]["pick"]["brier_kronos"]) if have else None


def grade():
    with open(CASES, encoding="utf-8") as fh:
        cs = [json.loads(line) for line in fh]
    with open(os.path.join(CASES_DIR, "truth.json"), encoding="utf-8") as fh:
        truth = json.load(fh)
    results = {}
    for path in sorted(glob.glob(os.path.join(OUT, "*.jsonl"))):
        cell = os.path.splitext(os.path.basename(path))[0]
        results[cell] = score_cell(cs, truth, _load_preds(path))
        _say(cell, results[cell])
    if not results:
        _say("no research/kronos/p2/<cell>.jsonl found yet -- run the Modal grid first")
        return None
    best = pick_cell(results)
    doc = {"experiment": "P2", "cells": CELLS, "picked": best, "results": results,
           "passed": passed(results[best]["confirm"]) if best else False}
    write_json(RESULT, doc)
    with open(RESULT_MD, "w", encoding="utf-8") as fh:
        fh.write(result_md(doc))
    _say("wrote", RESULT, "and", RESULT_MD)
    return doc


def result_md(doc):
    lines = ["# P2: Kronos-mini re-tested on clean post-release sessions", "",
             "Written by `python3 tools/p2kronos.py grade`. Upstox 5-minute bars, sessions from %s, EXP-18 panel + "
             "market shares, 09:20 and 12:20 runs. Cells are PICKED on the first %d sessions and CONFIRMED on the "
             "later ones; pass = t >= 2.0 over the confirm days and a gain in both halves of them. Cells not run "
             "(cost limit) are listed as not run. This never changes EXP-20 or the live EXP-20b." % (
                 CLEAN_FROM, FIRST_HALF_DAYS), "",
             "| Cell | Pick Brier (Kronos) | Confirm days | Confirm Brier coin / Kronos / history | t | 1st half | "
             "2nd half | Inside 90% | Passes |", "|---|---|---|---|---|---|---|---|---|"]
    for cell in doc["cells"]:
        r = doc["results"].get(cell)
        if not r or not r.get("confirm"):
            lines.append("| %s | - | - | - | - | - | - | - | not run |" % cell)
            continue
        c = r["confirm"]
        lines.append("| %s%s | %.4f | %d | %.4f / %.4f / %.4f | %s | %s | %s | %.0f%% | %s |" % (
            cell, " (picked)" if cell == doc["picked"] else "", r["pick"]["brier_kronos"], c["days"],
            c["brier_coin"], c["brier_kronos"], c["brier_history"], c["t_over_days"], c["first_half_gain"],
            c["second_half_gain"], 100 * c["inside_90_kronos"], "YES" if passed(c) else "no"))
    lines += ["", "Education and tooling, not financial advice."]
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
