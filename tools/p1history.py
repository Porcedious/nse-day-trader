#!/usr/bin/env python3
"""P1 (EXPERIMENTS.md, registered 2026-11-16; Utkarsh approved from PROPOSALS.md round 3): re-test EXP-18's exact
rule on Upstox's longer 5-minute history (2022-01 onward, ~1,200 sessions) instead of Yahoo's 60-day window, plus
two pre-declared variants (longer look-back; the day's first run later than 09:20). Never imports or changes
tools/live.py's own state; EXP-18 itself is untouched. The HAR-style volatility range (round-2 R2) is not in this
run -- queued next, said plainly in the report rather than rushed.

    python3 tools/p1history.py fetch     # cache Upstox 5-min bars (needs secrets/upstox.json; run once)
    python3 tools/p1history.py run       # score the baseline + variants, dev 2022-2024 / confirm 2025-2026
"""

import datetime
import json
import os
import sys

import _boot  # noqa: F401
import live as L
from ndt.clock import now_ist
from ndt.instruments import lookup
from ndt.upstox import historical
from ndt.util import ROOT, data_path, inr, write_json

SYMBOLS = L.MARKET + L.PANEL
CACHE = data_path("upstox5m")
OUT = os.path.join(ROOT, "research", "p1history")
RESULT = os.path.join(OUT, "result.json")
RESULT_MD = os.path.join(OUT, "RESULT.md")
START = datetime.date(2022, 1, 1)
DEV_END = datetime.date(2024, 12, 31)                         # pick here
RUN_TIMES = ("09:20", "10:20", "11:20", "12:20", "13:20", "14:20")
OPEN_VARIANTS = ("09:20", "09:30", "09:40", "09:50")          # P1 amendment, 2026-11-16: is 09:20 too noisy?
LOOKBACKS = (60, 120, 250)                                    # 60 = EXP-18's own setting


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def fetch(now=None):
    now = now or now_ist()
    end = now.date() - datetime.timedelta(days=1)
    os.makedirs(CACHE, exist_ok=True)
    for sym in SYMBOLS:
        path = os.path.join(CACHE, sym + ".json")
        if os.path.exists(path):
            _say(sym, "already cached, skip")
            continue
        key = lookup(sym, need_intraday=False)["key"]
        bars = historical(key, "minutes", 5, end, START)
        write_json(path, [[b["t"].isoformat(), b["o"], b["h"], b["l"], b["c"], b["v"]] for b in bars])
        _say(sym, len(bars), "bars saved")


def load_symbol(sym):
    with open(os.path.join(CACHE, sym + ".json"), encoding="utf-8") as fh:
        rows = json.load(fh)
    return [{"t": datetime.datetime.fromisoformat(r[0]), "o": r[1], "h": r[2], "l": r[3], "c": r[4], "v": r[5]}
            for r in rows]


def forecast_lookback(all_days, sorted_days, idx, slot, price, open_today, lookback):
    """EXP-18's exact math (tools/live.py forecast()), with `lookback` in place of the frozen LOOKBACK=60.
    `sorted_days`/`idx` (today's position in it) replace a per-call sort of every known day (see build_rows)."""
    past = []
    for d in sorted_days[max(0, idx - lookback):idx]:
        day = all_days[d]
        at, end, op = L.price_at(day, slot), L.price_at(day, L.END_SLOT, L.END_STALE), L.open_of(day)
        if at and end and op:
            past.append((end / at, L._sign(at - op)))
    if len(past) < L.MIN_SESSIONS:
        return None
    ratios = sorted(r for r, _ in past)
    s = L._sign(price - open_today)
    same = [r for r, m in past if m == s] if s else [r for r, _ in past]
    up_all = sum(1 for r, _ in past if r > 1)
    up_same = sum(1 for r in same if r > 1)
    p_same = (up_same + 0.5 * L.SHRINK) / (len(same) + L.SHRINK)
    qty = L.shares_for(price)
    profit = sum(1 for r in ratios if L.net_pnl(qty, price, price * r) > 0)
    return {"n": len(past), "p": {"coin": 0.5, "history": round(up_all / len(past), 4),
            "same_morning": round(p_same, 4)},
            "band90": [price * L.quantile(ratios, 0.05), price * L.quantile(ratios, 0.95)],
            "band50": [price * L.quantile(ratios, 0.25), price * L.quantile(ratios, 0.75)],
            "qty": qty, "p_profit": round(profit / len(past), 4)}


def _brier(rows, model):
    return sum((r["p"][model] - r["up"]) ** 2 for r in rows) / len(rows) if rows else None


def _t(gains):
    n = len(gains)
    if n < 2:
        return None
    m = sum(gains) / n
    var = sum((g - m) ** 2 for g in gains) / (n - 1)
    sd = var ** 0.5
    return (m / (sd / n ** 0.5)) if sd else None


def score_variant(rows_by_day, model):
    days = sorted(rows_by_day)
    gains = [sum(0.25 - r["brier"][model] for r in rows_by_day[d]) / len(rows_by_day[d]) for d in days
             if rows_by_day[d]]
    half = len(gains) // 2
    return {"days": len(days), "forecasts": sum(len(v) for v in rows_by_day.values()),
            "brier": _brier([r for d in days for r in rows_by_day[d]], model),
            "gain_per_day": round(sum(gains) / len(gains), 5) if gains else None,
            "t_over_days": round(_t(gains), 2) if _t(gains) else None,
            "first_half_gain": round(sum(gains[:half]) / half, 5) if half else None,
            "second_half_gain": round(sum(gains[half:]) / half, 5) if half else None}


def build_rows(bars_by_symbol, lookback, run_time):
    """Walk forward exactly as EXP-18's cloud job would have, at one run time, for every session -> rows by day.

    Performance note (found while running this): calling L.by_day(bars, cutoff) once per session rescans every
    bar of the symbol's whole history (it has no cutoff-aware index), which made the naive version O(days *
    total_bars) -- too slow to finish (killed after 2+ CPU-minutes with not even the first variant done). Past
    days are already complete regardless of `cutoff` (only TODAY's own slots need the "nothing after the run
    time" cut), so by_day(bars) is computed ONCE per symbol and today's dict is sliced locally instead -- same
    result as L.by_day(bars, cutoff), O(days * lookback) instead."""
    rows_by_day = {}
    for sym, bars in bars_by_symbol.items():
        all_days = L.by_day(bars)
        days = sorted(all_days)
        time_of_day = datetime.time.fromisoformat(run_time)
        for idx in range(L.MIN_SESSIONS, len(days)):
            d = days[idx]
            full = all_days[d]
            end = L.price_at(full, L.END_SLOT, L.END_STALE)
            if end is None:
                continue
            cutoff = datetime.datetime.combine(d, time_of_day)
            k = int((cutoff - datetime.datetime.combine(d, L.OPEN)).total_seconds() // L.STEP_S) - 1
            mine = {sl: b for sl, b in full.items() if sl <= k}        # == L.by_day(bars, cutoff).get(d), cheaply
            used = [sl for sl in mine if k - L.STALE <= sl <= k]
            op = L.open_of(mine)
            if not used or not op or k < 0:
                continue
            price = mine[max(used)]["c"]
            f = forecast_lookback(all_days, days, idx, k, price, op, lookback)
            if not f:
                continue
            up = 1 if end > price else 0
            rows_by_day.setdefault(d.isoformat(), []).append({
                "symbol": sym, "day": d.isoformat(), "price": price, "end": end, "up": up,
                "p": f["p"], "brier": {m: round((f["p"][m] - up) ** 2, 5) for m in f["p"]},
                "band50": f["band50"], "band90": f["band90"],
                "in50": f["band50"][0] <= end <= f["band50"][1], "in90": f["band90"][0] <= end <= f["band90"][1]})
    return rows_by_day


def coverage(rows_by_day, key):
    rows = [r for rs in rows_by_day.values() for r in rs]
    return round(sum(1 for r in rows if r[key]) / len(rows), 4) if rows else None


def split(rows_by_day, before):
    dev = {d: rs for d, rs in rows_by_day.items() if datetime.date.fromisoformat(d) <= before}
    confirm = {d: rs for d, rs in rows_by_day.items() if datetime.date.fromisoformat(d) > before}
    return dev, confirm


def run():
    os.makedirs(OUT, exist_ok=True)
    bars_by_symbol = {sym: load_symbol(sym) for sym in SYMBOLS}
    doc = {"experiment": "P1", "symbols": list(SYMBOLS), "start": START.isoformat(), "dev_end": DEV_END.isoformat(),
           "lookback_variants": {}, "open_minute_variants": {}}

    _say("building baseline (09:20, lookback 60) and lookback variants...")
    for lb in LOOKBACKS:
        rows_by_day = build_rows(bars_by_symbol, lb, "09:20")
        dev, confirm = split(rows_by_day, DEV_END)
        doc["lookback_variants"][str(lb)] = {
            "dev": {m: score_variant(dev, m) for m in ("coin", "history", "same_morning")},
            "confirm": {m: score_variant(confirm, m) for m in ("coin", "history", "same_morning")},
            "coverage_confirm": {"in50": coverage(confirm, "in50"), "in90": coverage(confirm, "in90")}}
        _say("  lookback %d: dev days %d, confirm days %d" % (lb, len(dev), len(confirm)))

    _say("building open-minute variants (09:20/09:30/09:40/09:50, lookback 60)...")
    for rt in OPEN_VARIANTS:
        rows_by_day = build_rows(bars_by_symbol, 60, rt)
        dev, confirm = split(rows_by_day, DEV_END)
        all_rows = [r for rs in rows_by_day.values() for r in rs]
        moves = sorted(abs((r["end"] / r["price"]) - 1) for r in all_rows)
        median_move = moves[len(moves) // 2] if moves else None
        doc["open_minute_variants"][rt] = {
            "dev": {m: score_variant(dev, m) for m in ("coin", "history", "same_morning")},
            "confirm": {m: score_variant(confirm, m) for m in ("coin", "history", "same_morning")},
            "coverage_confirm": {"in50": coverage(confirm, "in50"), "in90": coverage(confirm, "in90")},
            "median_abs_move_to_1515": round(median_move, 5) if median_move else None}
        _say("  %s: %d forecasts, median |move| to 15:15 %.3f%%" % (
            rt, len(all_rows), 100 * median_move if median_move else 0))

    write_json(RESULT, doc)
    with open(RESULT_MD, "w", encoding="utf-8") as fh:
        fh.write(result_md(doc))
    _say("wrote", RESULT, "and", RESULT_MD)
    return doc


def result_md(doc):
    lines = ["# P1: the EXP-18 rule re-tested on Upstox's longer history", "",
             "Written by `python3 tools/p1history.py run`. %s shares, 5-minute Upstox bars %s onward. Pick on "
             "%s or earlier (dev), confirm on later days (confirm) -- same pass rule as EXP-18: t >= 2.0 over "
             "days AND a gain in both halves of the CONFIRM window. This never changes EXP-18 itself." % (
                 len(doc["symbols"]), doc["start"], doc["dev_end"]), ""]
    lines.append("## Look-back: 60 (EXP-18's own setting) vs 120 vs 250 sessions, first run 09:20")
    lines.append("")
    lines.append("| Look-back | Model | Dev Brier | Dev days | Confirm Brier | Confirm t | 1st half | 2nd half | "
                 "Pass? |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for lb, v in doc["lookback_variants"].items():
        for m in ("coin", "history", "same_morning"):
            d, c = v["dev"][m], v["confirm"][m]
            passed = (c["t_over_days"] or 0) >= 2.0 and (c["first_half_gain"] or 0) > 0 and \
                (c["second_half_gain"] or 0) > 0
            lines.append("| %s | %s | %.4f | %d | %.4f | %s | %s | %s | %s |" % (
                lb, m, d["brier"] or 0, d["days"], c["brier"] or 0, c["t_over_days"],
                c["first_half_gain"], c["second_half_gain"], "YES" if passed else "no"))
    lines.append("")
    lines.append("Confirm-window range coverage (should be about 50% / 90%): " + "; ".join(
        "look-back %s: %.0f%% / %.0f%%" % (lb, 100 * (v["coverage_confirm"]["in50"] or 0),
                                           100 * (v["coverage_confirm"]["in90"] or 0))
        for lb, v in doc["lookback_variants"].items()))
    lines.append("")
    lines.append("## Does the first run's minute matter? 09:20 vs 09:30 vs 09:40 vs 09:50 (Utkarsh, 2026-11-16: "
                 "\"a lot of fluctuation... at 9:20\")")
    lines.append("")
    lines.append("| First run | Median |move| to 15:15 | Dev Brier (history) | Confirm Brier | Confirm t | "
                 "1st half | 2nd half | Pass? |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for rt, v in doc["open_minute_variants"].items():
        d, c = v["dev"]["history"], v["confirm"]["history"]
        passed = (c["t_over_days"] or 0) >= 2.0 and (c["first_half_gain"] or 0) > 0 and \
            (c["second_half_gain"] or 0) > 0
        lines.append("| %s | %.3f%% | %.4f | %.4f | %s | %s | %s | %s |" % (
            rt, 100 * (v["median_abs_move_to_1515"] or 0), d["brier"] or 0, c["brier"] or 0,
            c["t_over_days"], c["first_half_gain"], c["second_half_gain"], "YES" if passed else "no"))
    lines.append("")
    lines.append("Not run yet (round-2 R2, queued next): the HAR-style volatility range and the small-sample "
                 "width correction. Education and tooling, not financial advice.")
    return "\n".join(lines) + "\n"


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "fetch":
        fetch()
    elif cmd == "run":
        run()
    else:
        _say("usage: p1history.py [fetch|run]")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
