#!/usr/bin/env python3
"""Live Kronos forecasts (EXP-20b): every market hour, beside the EXP-18 forecasts, Kronos draws sample paths of
the rest of the day; after the close they are graded against the 15:15 price and against the EXP-18 models.

    python3 tools/kronoslive.py cases               # build this hour's cases (context bars only) -> data/kronos-live/
    python3 tools/kronoslive.py seal --preds F      # turn Kronos's paths into a sealed forecast file
                                                    #   -> forward-kronos/<date>/<HHMM>.json
    python3 tools/kronoslive.py grade               # after 15:20 IST: grade every sealed day not graded yet, then learn
    python3 tools/kronoslive.py learn               # rebuild forward-kronos/learning.json and KRONOS.md
    python3 tools/kronoslive.py show                # the latest Kronos forecast and the record so far
    python3 tools/kronoslive.py setting KEY         # print a frozen setting (the workflow reads model / paths)

Kronos itself (research/kronos/run_kronos.py) needs PyTorch, so it runs on GitHub's servers
(research/kronos/modal_app.py, on Modal's GPUs and scheduler) next to the EXP-18 job on GitHub; this file stays standard-library Python.

What is forecast is the EXP-18 question (EXPERIMENTS.md), on the same shares, at the same times, graded the same
way: the chance the price at 15:15 IST ends ABOVE the price now, the middle-half and 90% ranges for the 15:15
price, and the chance that whole shares for Rs 5,000 bought now and sold at 15:15 make money after Upstox's
intraday charges. Kronos also gives what the history models cannot: a fan of the whole rest-of-day path, and the
day's likely high and low from here. The settings (model, sample paths, context bars) are FROZEN in
forward-kronos/settings.json at the EXP-20b registration; a change is a new experiment.

Sealing: as EXP-18, each file carries a sha256 of its own content and grade refuses an edited file.
Measurement only: nothing here places, sizes or changes an order or a rule. Not advice.
Exit code 0 on success (including "market closed: nothing to do"), 1 on an error.
"""

import argparse
import datetime
import json
import os

import _boot  # noqa: F401
import live as L
from ndt.clock import OPEN, market_status, now_ist
from ndt.util import DISCLAIMER, NDTError, ROOT, data_path, inr, read_json, write_json

EXPERIMENT = "EXP-20b"
OUT = os.path.join(ROOT, "forward-kronos")
SETTINGS = os.path.join(OUT, "settings.json")
REPORT = os.path.join(ROOT, "KRONOS.md")
CASES = data_path("kronos-live", "cases.json")
LATEST = data_path("kronos-live", "latest.json")
FAN_Q = (0.05, 0.25, 0.5, 0.75, 0.95)
CMP = ("coin", "history", "same_morning", "kronos")       # the models compared on the same rows
PLAIN = {"coin": "Coin (always 50%)", "history": "Same time of day (EXP-18)",
         "same_morning": "Same kind of morning (EXP-18)", "kronos": "Kronos"}
DEFAULTS = {"model": "NeoQuasar/Kronos-mini", "paths": 20, "look": 240, "T": 1.0, "top_p": 0.9}


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def settings():
    s = dict(DEFAULTS)
    s.update(read_json(SETTINGS, "Kronos live settings", required=False) or {})
    return s


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S")


def day_dir(day):
    return os.path.join(OUT, day if isinstance(day, str) else day.isoformat())


def sealed_files(day):
    d = day_dir(day)
    if not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, n) for n in os.listdir(d) if n[:4].isdigit() and n.endswith(".json"))


def _grid(bars, cutoff):
    days = L.by_day(bars, cutoff)
    return sorted((b for d in days.values() for b in d.values()), key=lambda b: b["t"]), days


# ---- cases ------------------------------------------------------------------------------------------------------

def build_cases(now=None, fetch=L.yahoo_bars, symbols=None, force=False):
    """This hour's cases: for each share, the last `look` closed 5-minute bars and the times still to come (never the
    answer). -> (doc or None, message)."""
    now = now or now_ist()
    st = market_status(now)
    if not st.get("open"):
        return None, "market not open (%s): nothing forecast" % (st.get("reason") or st.get("phase"))
    if (st.get("session") or {}).get("kind") != "regular":
        return None, "special session: EXP-20b forecasts regular sessions only"
    today, hour = now.date(), now.strftime("%H")
    if not force:
        for p in sealed_files(today):
            if os.path.basename(p)[:2] == hour:
                return None, "already sealed this hour: %s" % os.path.relpath(p, ROOT)
    cfg = settings()
    plan, under_as_of = (symbols, None) if symbols else L.universe_for_run()
    open_dt = datetime.datetime.combine(today, OPEN)
    cases, skipped = [], []
    for sym, group in plan:
        try:
            bars, data_time = fetch(sym)
        except NDTError as e:
            skipped.append({"symbol": sym, "why": str(e)[:160]})
            continue
        cutoff = min(now, data_time) if data_time else now
        k = int((cutoff - open_dt).total_seconds() // L.STEP_S) - 1
        if k >= L.END_SLOT:
            skipped.append({"symbol": sym, "why": "too late: the 15:15 price is already known"})
            continue
        grid, days = _grid(bars, cutoff)
        mine = days.get(today) or {}
        used = [s for s in mine if k - L.STALE <= s <= k]
        if k < 0 or not used:
            skipped.append({"symbol": sym, "why": "no trade in the last 30 minutes (or the data lags)"})
            continue
        last = max(used)
        price = mine[last]["c"]
        ctx = grid[-cfg["look"]:]
        if len(ctx) < cfg["look"]:
            skipped.append({"symbol": sym, "why": "fewer than %d closed bars of history" % cfg["look"]})
            continue
        # Kronos continues from its last context bar, so the steps start right after the last bar it saw
        y = [_iso(datetime.datetime.combine(today, OPEN) + datetime.timedelta(seconds=L.STEP_S * s))
             for s in range(last + 1, L.END_SLOT + 1)]
        cases.append({"id": "%s|%s|%s" % (sym, today.isoformat(), now.strftime("%H%M")), "symbol": sym,
                      "group": group, "day": today.isoformat(), "run": now.strftime("%H:%M"), "price": price,
                      "slot": last, "open": L.open_of(mine),
                      "price_time": (mine[last]["t"] + datetime.timedelta(seconds=L.STEP_S)).strftime("%H:%M"),
                      "x": [[_iso(b["t"]), b["o"], b["h"], b["l"], b["c"], b["v"] or 0] for b in ctx],
                      "y_times": y})
    if not cases:
        return None, "no case could be made: %s" % "; ".join("%s %s" % (x["symbol"], x["why"]) for x in skipped[:4])
    doc = {"experiment": EXPERIMENT, "made_ist": now.strftime("%Y-%m-%d %H:%M:%S"), "settings": cfg,
           "under_list_as_of": under_as_of, "skipped": skipped, "cases": cases}
    write_json(CASES, doc)
    with open(CASES + "l", "w", encoding="utf-8") as fh:            # cases.jsonl, the runner's input
        for c in _batches(cases):
            fh.write(json.dumps(c, separators=(",", ":")) + "\n")
    return doc, "%d cases for %s (%d skipped)" % (len(cases), now.strftime("%H:%M"), len(skipped))


def _batches(cases):
    """The runner batches by (day, run); cases with a different number of steps go in their own batch."""
    for c in cases:
        yield dict(c, run="%s/%d" % (c["run"], len(c["y_times"])))


# ---- seal -------------------------------------------------------------------------------------------------------

def _q(xs, q, tick=0.05):
    s = sorted(xs)
    return round(round(L.quantile(s, q) / tick) * tick, 2)


def view(case, row):
    """Chance of up, ranges, profit chance, fan and day high/low from the sample paths."""
    price, ends = case["price"], row["ends"]
    n = len(ends)
    above = sum(1 for e in ends if e > price) + 0.5 * sum(1 for e in ends if e == price)
    qty = L.shares_for(price)
    profit = sum(1 for e in ends if L.net_pnl(qty, price, e) > 0)
    out = {"symbol": case["symbol"], "group": case["group"], "price": round(price, 2), "open": case.get("open"),
           "slot": case["slot"], "price_time": case["price_time"], "qty": qty,
           "p": round((above + 0.5) / (n + 1), 4), "median": _q(ends, 0.5),
           "band50": [_q(ends, 0.25), _q(ends, 0.75)], "band90": [_q(ends, 0.05), _q(ends, 0.95)],
           "p_profit": round(profit / n, 4), "paths": n,
           "so_far": [[(datetime.datetime.fromisoformat(b[0]) + datetime.timedelta(seconds=L.STEP_S)).strftime("%H:%M"),
                       b[4]] for b in case["x"] if b[0][:10] == case["day"]]}
    if row.get("paths"):
        steps = len(row["paths"][0])
        out["fan"] = {"times": [(datetime.datetime.fromisoformat(t) + datetime.timedelta(seconds=L.STEP_S)).strftime(
                          "%H:%M") for t in case["y_times"]][:steps],
                      "q": [[_q([p[i] for p in row["paths"]], q) for i in range(steps)] for q in FAN_Q]}
    if row.get("highs"):
        out["day_high"] = [_q(row["highs"], 0.25), _q(row["highs"], 0.5), _q(row["highs"], 0.75)]
        out["day_low"] = [_q(row["lows"], 0.25), _q(row["lows"], 0.5), _q(row["lows"], 0.75)]
    return out


def seal(preds_path, runtime_s=None, now=None):
    doc = read_json(CASES, "this hour's Kronos cases")
    preds = {}
    with open(preds_path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                r = json.loads(line)
                preds[r["id"]] = r
    out = [view(c, preds[c["id"]]) for c in doc["cases"] if c["id"] in preds]
    if not out:
        raise NDTError("no Kronos paths in %s" % preds_path)
    made = doc["made_ist"]
    day = made[:10]
    now = now or now_ist()
    sealed = L.seal({"experiment": EXPERIMENT, "kind": "kronos live forecast", "day": day, "made_ist": made,
                     "sealed_ist": now.strftime("%Y-%m-%d %H:%M:%S"), "source": "yahoo",
                     "target": "price at %s" % L.END_TIME, "settings": doc["settings"],
                     "runtime_s": runtime_s, "under_list_as_of": doc.get("under_list_as_of"),
                     "predictions": out, "skipped": doc.get("skipped", []),
                     "missing": sorted(c["symbol"] for c in doc["cases"] if c["id"] not in preds)})
    path = os.path.join(day_dir(day), "%s.json" % made[11:16].replace(":", ""))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json(path, sealed)
    write_json(LATEST, sealed)
    return sealed, path


# ---- grade ------------------------------------------------------------------------------------------------------

def _exp18_for(day, made_hhmm):
    """EXP-18's forecasts made in the same market hour (for a like-for-like comparison) -> {symbol: prediction}."""
    best = {}
    for p in L.sealed_files(day):
        if os.path.basename(p)[:2] == made_hhmm[:2]:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
            if L.sealed_ok(d):
                best = {x["symbol"]: x for x in d["predictions"]}
                break
    return best


def grade_day(day, fetch=L.yahoo_bars, now=None):
    now = now or now_ist()
    d = datetime.date.fromisoformat(day) if isinstance(day, str) else day
    if (now.date(), now.time()) < (d, L.GRADE_AFTER):
        return None
    files = sealed_files(d)
    if not files:
        return None
    cache, rows, refused, missing = {}, [], [], []
    for path in files:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        if not L.sealed_ok(doc):
            refused.append(os.path.basename(path))
            continue
        made = doc["made_ist"][11:16]
        other = _exp18_for(d, made.replace(":", ""))
        for p in doc["predictions"]:
            sym = p["symbol"]
            if sym not in cache:
                try:
                    bars, _ = fetch(sym)
                    day_bars = L.by_day(bars).get(d) or {}
                    cache[sym] = (L.price_at(day_bars, L.END_SLOT, L.END_STALE),
                                  [day_bars[k]["c"] for k in sorted(day_bars)],
                                  [(day_bars[k]["t"] + datetime.timedelta(seconds=L.STEP_S)).strftime("%H:%M")
                                   for k in sorted(day_bars)],
                                  max((b["h"] for b in day_bars.values()), default=None),
                                  min((b["l"] for b in day_bars.values()), default=None))
                except NDTError:
                    cache[sym] = (None, [], [], None, None)
            end = cache[sym][0]
            if end is None:
                missing.append(sym)
                continue
            up = 1 if end > p["price"] else 0
            probs = {"coin": 0.5, "kronos": p["p"]}
            o = other.get(sym)
            if o:
                probs["history"], probs["same_morning"] = o["p"]["history"], o["p"]["same_morning"]
            rows.append({"file": os.path.basename(path), "made": made, "hour": int(made[:2]), "symbol": sym,
                         "group": p["group"], "price": p["price"], "end": round(end, 2), "up": up, "p": probs,
                         "brier": {m: round((v - up) ** 2, 5) for m, v in probs.items()},
                         "median": p["median"], "band50": p["band50"], "band90": p["band90"],
                         "in50": p["band50"][0] <= end <= p["band50"][1],
                         "in90": p["band90"][0] <= end <= p["band90"][1],
                         "exp18_in90": (o["band90"][0] <= end <= o["band90"][1]) if o else None,
                         "exp18_in50": (o["band50"][0] <= end <= o["band50"][1]) if o else None,
                         "qty": p["qty"], "p_profit": p["p_profit"],
                         "net": round(L.net_pnl(p["qty"], p["price"], end), 2),
                         "first_run": path == files[0]})
    actual = {s: {"closes": v[1], "times": v[2], "high": v[3], "low": v[4]} for s, v in cache.items() if v[1]}
    g = {"experiment": EXPERIMENT, "kind": "kronos live grade", "day": d.isoformat(),
         "graded_ist": now.strftime("%Y-%m-%d %H:%M:%S"), "files": [os.path.basename(p) for p in files],
         "refused_edited": refused, "no_end_price": sorted(set(missing)), "rows": rows, "actual": actual}
    write_json(os.path.join(day_dir(d), "grade.json"), g)
    return g


def grade(now=None, fetch=L.yahoo_bars, force=False):
    now = now or now_ist()
    done = []
    if not os.path.isdir(OUT):
        return done
    for name in sorted(os.listdir(OUT)):
        if len(name) != 10 or not os.path.isdir(os.path.join(OUT, name)):
            continue
        if os.path.exists(os.path.join(OUT, name, "grade.json")) and not force:
            continue
        if (now.date() - datetime.date.fromisoformat(name)).days > 55:
            continue
        g = grade_day(name, fetch, now)
        if g:
            done.append(g)
    return done


# ---- learn ------------------------------------------------------------------------------------------------------

def load_grades():
    out = []
    if os.path.isdir(OUT):
        for name in sorted(os.listdir(OUT)):
            p = os.path.join(OUT, name, "grade.json")
            if len(name) == 10 and os.path.exists(p):
                out.append(read_json(p, "grade"))
    return out


def _cover(rows, key):
    xs = [r[key] for r in rows if r.get(key) is not None]
    return round(L._mean(1.0 if x else 0.0 for x in xs), 4) if xs else None


def calibration(rows, model="kronos"):
    out = []
    for lo, hi in L.BUCKETS:
        b = [r for r in rows if model in r["p"] and lo <= r["p"][model] < hi]
        if b:
            out.append({"from": lo, "to": min(hi, 1.0), "n": len(b), "said": round(L._mean(r["p"][model] for r in b), 4),
                        "came_true": round(L._mean(r["up"] for r in b), 4)})
    return out


def summarise(grades):
    full = {g["day"]: g["rows"] for g in grades if g["rows"]}
    # like-for-like: only rows where all four models have a chance (EXP-18 forecast the same share that hour)
    same = {d: [r for r in rs if all(m in r["p"] for m in CMP)] for d, rs in full.items()}
    same = {d: rs for d, rs in same.items() if rs}
    rows = [r for d in sorted(full) for r in full[d]]
    n_days = len(full)
    models = {m: L.model_view(same, m) for m in CMP if m != "coin"} if same else {}
    daily = []
    for d in sorted(full):
        rs, ss = full[d], same.get(d, [])
        daily.append({"day": d, "forecasts": len(rs),
                      "brier": {m: round(L._mean(r["brier"][m] for r in ss), 4) if ss else None for m in CMP},
                      "inside_90": _cover(rs, "in90"), "exp18_inside_90": _cover(rs, "exp18_in90"),
                      "ended_above": round(L._mean(r["up"] for r in rs), 4)})
    by_hour = {}
    for r in rows:
        by_hour.setdefault(r["hour"], []).append(r)
    first = [r for r in rows if r["first_run"]]
    said_up = [r for r in first if r["p"]["kronos"] >= 0.5 + L.CALL]
    return {"experiment": EXPERIMENT, "settings": settings(), "updated_ist": now_ist().strftime("%Y-%m-%d %H:%M"),
            "days": n_days, "forecasts": len(rows), "like_for_like": sum(len(v) for v in same.values()),
            "ended_above": round(L._mean(r["up"] for r in rows), 4) if rows else None,
            "models": models, "verdict": {m: L.verdict(v, len(same)) for m, v in models.items()},
            "inside_50": {"kronos": _cover(rows, "in50"), "exp18": _cover(rows, "exp18_in50")},
            "inside_90": {"kronos": _cover(rows, "in90"), "exp18": _cover(rows, "exp18_in90")},
            "band_scale_needed": L.band_scale_needed(rows),
            "calibration": {m: calibration(rows, m) for m in ("kronos", "history")},
            "by_hour": [{"hour": h, "n": len(rs), "kronos": round(L._mean(r["brier"]["kronos"] for r in rs), 4),
                         "inside_90": _cover(rs, "in90")} for h, rs in sorted(by_hour.items())],
            "open_buys": {"all": L.paper(first), "kronos_said_up": L.paper(said_up)},
            "daily": daily}


def report_md(s):
    lines = ["# Kronos live forecasts (EXP-20b)", "",
             "Written by `python3 tools/kronoslive.py learn` (do not edit by hand). Measurements, not advice.", "",
             "Kronos (%s, %d sample paths, %d bars of context) forecasts the same shares at the same times as EXP-18:"
             " the chance the 15:15 price ends above the price now, its ranges, and a fan of the rest of the day."
             % (s["settings"]["model"], s["settings"]["paths"], s["settings"]["look"]), "",
             "%d graded trading days, %d forecasts (%d with all four models on the same row)." % (
                 s["days"], s["forecasts"], s["like_for_like"]), "",
             "| Model | Brier (lower is better) | Better than the coin per day | t over days | Verdict |",
             "|---|---|---|---|---|", "| Coin (always 50%) | 0.2500 | - | - | baseline |"]
    for m in ("history", "same_morning", "kronos"):
        v = s["models"].get(m)
        if v and v["brier"] is not None:
            lines.append("| %s | %.4f | %+.4f | %s | %s |" % (PLAIN[m], v["brier"], v["gain_vs_coin_per_day"] or 0,
                                                              v["t_over_days"], s["verdict"][m]))
    i50, i90 = s["inside_50"], s["inside_90"]
    if i90["kronos"] is not None:
        lines += ["", "Ranges: %.1f%% of 15:15 prices inside Kronos's middle half (should be ~50%%) and %.1f%% inside"
                  " its 90%% range (should be ~90%%)%s." % (
                      100 * (i50["kronos"] or 0), 100 * i90["kronos"],
                      "; EXP-18's 90%% range held %.1f%% on the same rows" % (100 * i90["exp18"])
                      if i90["exp18"] is not None else "")]
    ob = s["open_buys"]
    if ob["all"]:
        lines += ["", "First run of the day, Rs 5,000 paper buys sold at 15:15 after charges: all %d -> %d made money,"
                  " net %s." % (ob["all"]["n"], ob["all"]["wins"], inr(ob["all"]["net"], 2))]
        if ob["kronos_said_up"]:
            lines.append("Only where Kronos said 55%% or more up: %d -> %d made money, net %s." % (
                ob["kronos_said_up"]["n"], ob["kronos_said_up"]["wins"], inr(ob["kronos_said_up"]["net"], 2)))
    lines += ["", "| Day | Forecasts | Coin | Same time of day | Same morning | Kronos | Kronos inside 90% |",
              "|---|---|---|---|---|---|---|"]
    for d in reversed(s["daily"]):
        b = d["brier"]
        lines.append("| %s | %d | %s | %s | %s | %s | %s |" % (
            d["day"], d["forecasts"], *["%.4f" % b[m] if b[m] is not None else "-" for m in CMP],
            "%.0f%%" % (100 * d["inside_90"]) if d["inside_90"] is not None else "-"))
    lines += ["", DISCLAIMER, ""]
    return "\n".join(lines)


def learn():
    s = summarise(load_grades())
    os.makedirs(OUT, exist_ok=True)
    write_json(os.path.join(OUT, "learning.json"), s)
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write(report_md(s))
    return s


# ---- cli --------------------------------------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=("cases", "seal", "grade", "learn", "show", "setting"))
    ap.add_argument("key", nargs="?")
    ap.add_argument("--preds")
    ap.add_argument("--runtime", type=float)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    try:
        if a.cmd == "setting":
            print(settings()[a.key])
        elif a.cmd == "cases":
            doc, msg = build_cases(force=a.force)
            _say(msg)
            if os.environ.get("GITHUB_OUTPUT"):
                with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
                    fh.write("cases=%s\n" % ("yes" if doc else "no"))
        elif a.cmd == "seal":
            if not a.preds:
                raise NDTError("seal needs --preds")
            doc, path = seal(a.preds, a.runtime)
            _say("sealed %s: %d Kronos forecasts (sha256 %s)" % (os.path.relpath(path, ROOT),
                                                                 len(doc["predictions"]), doc["sha256"][:16]))
        elif a.cmd == "grade":
            done = grade(force=a.force)
            s = learn()
            _say("graded %d day(s); %d days on record" % (len(done), s["days"]))
        elif a.cmd == "learn":
            s = learn()
            _say("%d days, %d forecasts -> %s" % (s["days"], s["forecasts"], os.path.relpath(REPORT, ROOT)))
        else:
            s = read_json(os.path.join(OUT, "learning.json"), "Kronos learning", required=False)
            print(report_md(s) if s else "EXP-20b has no graded day yet.")
    except NDTError as e:
        print("error: %s" % e)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
