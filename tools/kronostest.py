#!/usr/bin/env python3
"""EXP-20: does Kronos (a pre-trained candlestick model) forecast the 15:15 price better than a coin, on past days
it cannot have seen? Measurement only; nothing here changes EXP-18 or any trading rule.

    python3 tools/kronostest.py snapshot           # fetch 60 days of Yahoo 5-minute bars -> research/kronos/bars.json.gz
    python3 tools/kronostest.py cases              # the test cases (context bars only, no answers) -> data/kronos/cases.jsonl
    python3 tools/kronostest.py grade --preds F    # score Kronos's paths against the coin and the EXP-18 history model
    python3 tools/kronostest.py show               # the result in plain words

Kronos itself (research/kronos/run_kronos.py) needs PyTorch, so it runs only on GitHub's servers
(.github/workflows/kronos.yml); this file stays standard-library Python like the rest of the toolkit.

Kronos (github.com/shiyu-coder/Kronos, MIT, arXiv 2508.02739) was released in August 2025, so its training data
ends before then; every test day here is from the last 60 sessions (2026), which it cannot have seen.

Same question as EXP-18, on the same shares and target (frozen in EXPERIMENTS.md): at a run time, the chance the
price at 15:15 IST ends ABOVE the price now, and the ranges it should land in. Kronos draws PATHS sample paths of the
rest of the day from the last LOOK closed 5-minute bars; its chance of "up" is (paths ending above + half the ties
+ 0.5) / (PATHS + 1), its ranges are the 25-75% and 5-95% points of the paths' 15:15 prices. The EXP-18 history
model (tools/live.py forecast) is scored on the same rows, from the same bars, so the two can be compared.
Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import gzip
import hashlib
import json
import os

import _boot  # noqa: F401
import live as L
from ndt.clock import now_ist
from ndt.util import DISCLAIMER, NDTError, ROOT, data_path, read_json, write_json

EXPERIMENT = "EXP-20"
SHARES = L.MARKET + L.PANEL          # the fixed EXP-18 shares (the Under list changes daily, so it is left out)
RUNS = ("09:20", "12:20")            # the open run ("bought at the open") and the middle of the day
LOOK = 240                           # closed 5-minute bars given to Kronos (about 3.3 sessions)
PATHS = 20                           # sample paths per forecast
MODEL = "NeoQuasar/Kronos-mini"
TOKENIZER = "NeoQuasar/Kronos-Tokenizer-2k"
KRONOS_COMMIT = "67b630e67f6a18c9e9be918d9b4337c960db1e9a"   # github.com/shiyu-coder/Kronos, pinned 2026-11-03
OUT = os.path.join(ROOT, "research", "kronos")
SNAPSHOT = os.path.join(OUT, "bars.json.gz")
CASES = data_path("kronos", "cases.jsonl")
RESULT = os.path.join(OUT, "result.json")
RESULT_MD = os.path.join(OUT, "RESULT.md")


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S")


def snapshot(fetch=L.yahoo_bars, now=None):
    """Fetch the bars once and keep them, so the test can be re-run on exactly the same data."""
    now = now or now_ist()
    out, skipped = {}, []
    for sym in SHARES:
        try:
            bars, _ = fetch(sym)
        except NDTError as e:
            skipped.append({"symbol": sym, "why": str(e)[:160]})
            continue
        out[sym] = [[_iso(b["t"]), b["o"], b["h"], b["l"], b["c"], b["v"]] for b in bars]
    body = json.dumps(out, sort_keys=True, separators=(",", ":")).encode("utf-8")
    doc = {"experiment": EXPERIMENT, "fetched_ist": now.strftime("%Y-%m-%d %H:%M:%S"), "source": "yahoo 5m 60d",
           "sha256": hashlib.sha256(body).hexdigest(), "skipped": skipped, "bars": out}
    os.makedirs(OUT, exist_ok=True)
    with gzip.open(SNAPSHOT, "wt", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    return doc


def load_snapshot(path=SNAPSHOT):
    if not os.path.exists(path):
        raise NDTError("no bar snapshot yet: run python3 tools/kronostest.py snapshot")
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        doc = json.load(fh)
    body = json.dumps(doc["bars"], sort_keys=True, separators=(",", ":")).encode("utf-8")
    if hashlib.sha256(body).hexdigest() != doc["sha256"]:
        raise NDTError("the bar snapshot was edited (sha256 does not match)")
    return doc


def _bars(rows):
    return [{"t": datetime.datetime.fromisoformat(r[0]), "o": r[1], "h": r[2], "l": r[3], "c": r[4], "v": r[5]}
            for r in rows]


def _grid(bars):
    """On-grid bars of regular sessions, slots 0..END_SLOT, in time order (what live.by_day keeps)."""
    return sorted((b for d in L.by_day(bars).values() for b in d.values()), key=lambda b: b["t"])


def build(snap):
    """-> (cases, truth). A case holds only what was known at its run time; truth holds the 15:15 price and the
    EXP-18 history model's forecast for the same row."""
    cases, truth = [], {}
    for sym in SHARES:
        rows = snap["bars"].get(sym)
        if not rows:
            continue
        bars = _bars(rows)
        grid = _grid(bars)
        all_days = L.by_day(bars)
        days = sorted(all_days)
        for d in days[L.MIN_SESSIONS:]:
            end = L.price_at(all_days[d], L.END_SLOT, L.END_STALE)
            if end is None:
                continue
            for run in RUNS:
                cutoff = datetime.datetime.combine(d, datetime.time.fromisoformat(run))
                k = int((cutoff - datetime.datetime.combine(d, L.OPEN)).total_seconds() // L.STEP_S) - 1
                known = L.by_day(bars, cutoff)
                mine = known.get(d) or {}
                used = [s for s in mine if k - L.STALE <= s <= k]
                op = L.open_of(mine)
                if not used or not op:
                    continue
                price = mine[max(used)]["c"]
                ctx = [b for b in grid if b["t"] + datetime.timedelta(seconds=L.STEP_S) <= cutoff][-LOOK:]
                if len(ctx) < LOOK:
                    continue
                f = L.forecast(known, d, k, price, op)
                if not f:
                    continue
                cid = "%s|%s|%s" % (sym, d.isoformat(), run)
                y = [_iso(datetime.datetime.combine(d, L.OPEN) + datetime.timedelta(seconds=L.STEP_S * s))
                     for s in range(k + 1, L.END_SLOT + 1)]
                cases.append({"id": cid, "symbol": sym, "day": d.isoformat(), "run": run, "price": price,
                              "x": [[_iso(b["t"]), b["o"], b["h"], b["l"], b["c"], b["v"] or 0] for b in ctx],
                              "y_times": y})
                truth[cid] = {"end": end, "history": {"p": f["p"]["history"], "band50": f["band50"],
                                                      "band90": f["band90"], "qty": f["qty"]}}
    return cases, truth


def write_cases(path=CASES):
    cases, _ = build(load_snapshot())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for c in cases:
            fh.write(json.dumps(c, separators=(",", ":")) + "\n")
    return cases


def kronos_view(price, ends, qty):
    """Chance of up, ranges and the paper buy from Kronos's sample paths (the frozen rule above)."""
    n = len(ends)
    above = sum(1 for e in ends if e > price) + 0.5 * sum(1 for e in ends if e == price)
    s = sorted(ends)
    tick = 0.05

    def px(q):
        return round(round(L.quantile(s, q) / tick) * tick, 2)

    profit = sum(1 for e in ends if L.net_pnl(qty, price, e) > 0)
    return {"p": round((above + 0.5) / (n + 1), 4), "band50": [px(0.25), px(0.75)], "band90": [px(0.05), px(0.95)],
            "p_profit": round(profit / n, 4)}


def load_preds(path):
    out = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                r = json.loads(line)
                out[r["id"]] = r["ends"]
    return out


def score(cases, truth, preds):
    rows_by_day = {}
    for c in cases:
        ends = preds.get(c["id"])
        if not ends:
            continue
        t = truth[c["id"]]
        end, h = t["end"], t["history"]
        k = kronos_view(c["price"], ends, h["qty"])
        up = 1 if end > c["price"] else 0
        p = {"coin": 0.5, "history": h["p"], "kronos": k["p"]}
        net = round(L.net_pnl(h["qty"], c["price"], end), 2)
        rows_by_day.setdefault(c["day"], []).append({
            "id": c["id"], "symbol": c["symbol"], "run": c["run"], "price": c["price"], "end": end, "up": up,
            "p": p, "brier": {m: round((p[m] - up) ** 2, 5) for m in p},
            "in50": {"kronos": k["band50"][0] <= end <= k["band50"][1],
                     "history": h["band50"][0] <= end <= h["band50"][1]},
            "in90": {"kronos": k["band90"][0] <= end <= k["band90"][1],
                     "history": h["band90"][0] <= end <= h["band90"][1]},
            "kronos_p_profit": k["p_profit"], "net": net})
    rows = [r for d in sorted(rows_by_day) for r in rows_by_day[d]]
    n_days = len(rows_by_day)

    def cover(key, m):
        return round(L._mean(1.0 if r[key][m] else 0.0 for r in rows), 4) if rows else None

    by_run = {}
    for run in RUNS:
        sub = {d: [r for r in rs if r["run"] == run] for d, rs in rows_by_day.items()}
        sub = {d: rs for d, rs in sub.items() if rs}
        if sub:
            by_run[run] = {m: L.model_view(sub, m) for m in ("history", "kronos")}
            by_run[run]["forecasts"] = sum(len(v) for v in sub.values())
    said_up = [r for r in rows if r["run"] == RUNS[0] and r["p"]["kronos"] >= 0.5 + L.CALL]
    models = {m: L.model_view(rows_by_day, m) for m in ("history", "kronos")}
    return {"experiment": EXPERIMENT, "days": n_days, "forecasts": len(rows),
            "first_day": min(rows_by_day) if rows_by_day else None, "last_day": max(rows_by_day) if rows_by_day else None,
            "ended_above": round(L._mean(r["up"] for r in rows), 4) if rows else None,
            "models": models, "verdict": {m: verdict(models[m], n_days) for m in models},
            "kronos_vs_history_per_day": _paired(rows_by_day),
            "inside_50": {m: cover("in50", m) for m in ("history", "kronos")},
            "inside_90": {m: cover("in90", m) for m in ("history", "kronos")},
            "by_run": by_run,
            "open_buys_kronos_said_up": {"n": len(said_up),
                                         "made_money": sum(1 for r in said_up if r["net"] > 0),
                                         "net": round(sum(r["net"] for r in said_up), 2)},
            "open_buys_all": {"n": sum(1 for r in rows if r["run"] == RUNS[0]),
                              "made_money": sum(1 for r in rows if r["run"] == RUNS[0] and r["net"] > 0),
                              "net": round(sum(r["net"] for r in rows if r["run"] == RUNS[0]), 2)},
            "rows": rows}


def _paired(rows_by_day):
    """Kronos against the history model, per day (positive = Kronos better)."""
    gain = [L._mean(r["brier"]["history"] for r in rs) - L._mean(r["brier"]["kronos"] for r in rs)
            for _, rs in sorted(rows_by_day.items())]
    half = len(gain) // 2
    t = L._t(gain)
    return {"gain_per_day": round(L._mean(gain), 5) if gain else None, "t_over_days": round(t, 2) if t else None,
            "first_half_gain": round(L._mean(gain[:half]), 5) if half else None,
            "second_half_gain": round(L._mean(gain[half:]), 5) if half else None}


def verdict(mv, n_days):
    """The EXP-18 pass rule, unchanged: t >= 2 over days and a gain in both halves."""
    if (mv["t_over_days"] or 0) >= L.PASS_T and (mv["first_half_gain"] or 0) > 0 and (mv["second_half_gain"] or 0) > 0:
        return "beats the coin (t %.1f over %d days, both halves)" % (mv["t_over_days"], n_days)
    return "no edge over the coin (t %s over %d days)" % (mv["t_over_days"], n_days)


def result_md(s, meta):
    k, h = s["models"]["kronos"], s["models"]["history"]
    ob, oa = s["open_buys_kronos_said_up"], s["open_buys_all"]
    lines = [
        "# EXP-20 result: Kronos against a coin", "",
        "Written by `python3 tools/kronostest.py grade` (do not edit by hand). Not financial advice; measurements only.",
        "", "Kronos model %s, %d sample paths, %d bars of context, run times %s; %d shares; data %s (sha256 %s)." % (
            meta.get("model", MODEL), meta.get("paths", PATHS), LOOK, ", ".join(RUNS), len(SHARES),
            meta.get("fetched_ist"), (meta.get("sha256") or "")[:16]),
        "", "%d forecasts over %d trading days (%s to %s); %.1f%% of 15:15 prices ended above the price at forecast time."
        % (s["forecasts"], s["days"], s["first_day"], s["last_day"], 100 * (s["ended_above"] or 0)), "",
        "A Brier score measures a chance forecast: 0 is perfect, 0.25 is what always saying 50% earns. Lower is better.",
        "", "| Model | Brier | Better than the coin per day | t over days | First half | Second half | Verdict |",
        "|---|---|---|---|---|---|---|",
        "| Coin (always 50%) | 0.2500 | - | - | - | - | baseline |"]
    for name, mv, m in (("Same time of day (EXP-18 history)", h, "history"), ("Kronos", k, "kronos")):
        lines.append("| %s | %.4f | %+.4f | %s | %+.4f | %+.4f | %s |" % (
            name, mv["brier"], mv["gain_vs_coin_per_day"], mv["t_over_days"], mv["first_half_gain"] or 0,
            mv["second_half_gain"] or 0, s["verdict"][m]))
    pv = s["kronos_vs_history_per_day"]
    lines += ["", "Kronos against the history model, per day: %+.4f (t %s; first half %+.4f, second half %+.4f)." % (
        pv["gain_per_day"] or 0, pv["t_over_days"], pv["first_half_gain"] or 0, pv["second_half_gain"] or 0),
        "", "Ranges (should be about 50%% and 90%%): Kronos %.1f%% / %.1f%%, history %.1f%% / %.1f%%." % (
            100 * s["inside_50"]["kronos"], 100 * s["inside_90"]["kronos"],
            100 * s["inside_50"]["history"], 100 * s["inside_90"]["history"]),
        "", "Paper buys at %s (Rs 5,000 each, sold at 15:15, after Upstox charges, no slippage): all %d made money in %d"
        " cases, net Rs %.2f; the %d where Kronos said 55%% or more up made money in %d, net Rs %.2f." % (
            RUNS[0], oa["n"], oa["made_money"], oa["net"], ob["n"], ob["made_money"], ob["net"]), ""]
    for run, v in s["by_run"].items():
        lines.append("- %s (%d forecasts): Kronos Brier %.4f (t %s), history %.4f (t %s)." % (
            run, v["forecasts"], v["kronos"]["brier"], v["kronos"]["t_over_days"], v["history"]["brier"],
            v["history"]["t_over_days"]))
    lines += ["", DISCLAIMER, ""]
    return "\n".join(lines)


def grade(preds_path, meta=None, out=OUT):
    snap = load_snapshot()
    cases, truth = build(snap)
    preds = load_preds(preds_path)
    if not preds:
        raise NDTError("no Kronos predictions in %s" % preds_path)
    s = score(cases, truth, preds)
    meta = dict(meta or {}, fetched_ist=snap["fetched_ist"], sha256=snap["sha256"])
    s["meta"] = meta
    os.makedirs(out, exist_ok=True)
    write_json(os.path.join(out, "result.json"), s)
    with open(os.path.join(out, "RESULT.md"), "w", encoding="utf-8") as fh:
        fh.write(result_md(s, meta))
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=("snapshot", "cases", "grade", "show"))
    ap.add_argument("--preds", help="Kronos paths, one JSON line per case: {id, ends}")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--paths", type=int, default=PATHS)
    ap.add_argument("--out", default=OUT, help="folder for result.json and RESULT.md")
    a = ap.parse_args()
    try:
        if a.cmd == "snapshot":
            d = snapshot()
            print("snapshot: %d shares, sha256 %s -> %s" % (len(d["bars"]), d["sha256"][:16],
                                                             os.path.relpath(SNAPSHOT, ROOT)))
        elif a.cmd == "cases":
            cs = write_cases()
            print("%d cases -> %s" % (len(cs), os.path.relpath(CASES, ROOT)))
        elif a.cmd == "grade":
            if not a.preds:
                raise NDTError("grade needs --preds")
            s = grade(a.preds, {"model": a.model, "paths": a.paths}, out=a.out)
            print("graded %d forecasts over %d days: kronos %s; history %s" % (
                s["forecasts"], s["days"], s["verdict"]["kronos"], s["verdict"]["history"]))
        else:
            s = read_json(RESULT, "EXP-20 result", required=False)
            if not s:
                print("EXP-20 has not been run yet.")
            else:
                print(result_md(s, s.get("meta") or {}))
    except NDTError as e:
        print("error: %s" % e)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
