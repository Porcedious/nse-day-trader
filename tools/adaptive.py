#!/usr/bin/env python3
"""EXP-24, the adaptive layer: a forecast whose trust in each model, range widths and buy bar re-learn every
evening by FIXED rules (ndt/adaptive.py; the registered recipe is in EXPERIMENTS.md). Own folder forward-adaptive/,
sealed like EXP-18. It never writes into forward/, forward-kronos/ or forward-movers/ and never changes them.

    python3 tools/adaptive.py predict      # seal this hour's forecasts (cloud: right after EXP-18's)
    python3 tools/adaptive.py grade        # grade every sealed day not graded yet (after 15:20 IST)
    python3 tools/adaptive.py update       # apply each newly graded day to state.json (idempotent)
    python3 tools/adaptive.py learn        # rebuild forward-adaptive/learning.json and ADAPTIVE.md
    python3 tools/adaptive.py backtest [--init]   # retro test on cloud/intraday/; --init writes state.json

Measurement only: nothing here places, sizes or changes an order. Not advice.
"""

import argparse
import datetime
import json
import math
import os
import statistics
import sys

import _boot  # noqa: F401
import live as L
from ndt import adaptive as A
from ndt import intraday as IA
from ndt import rules as R
from ndt.clock import market_status, now_ist
from ndt.util import NDTError, ROOT, inr, read_json, write_json

EXPERIMENT = "EXP-24"
OUT = os.path.join(ROOT, "forward-adaptive")
STATE = os.path.join(OUT, "state.json")
REPORT = os.path.join(ROOT, "ADAPTIVE.md")
RESEARCH = os.path.join(ROOT, "research", "adaptive")
LOOKBACK = 250
SHARES = L.MARKET + L.PANEL
RUN_SLOTS = {"09:20": 0, "10:20": 12, "11:20": 24, "12:20": 36, "13:20": 48, "14:20": 60}
ETAS = (5, 20, 50, 100, 200)             # registered grid (EXPERIMENTS.md EXP-24)
GS = (0.05, 0.1, 0.2)
DEV_END = "2024-12-31"
REVIEW_DAYS = 20


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def day_dir(day):
    return os.path.join(OUT, day if isinstance(day, str) else day.isoformat())


def sealed_files(day):
    d = day_dir(day)
    if not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, n) for n in os.listdir(d) if n[:4].isdigit() and n.endswith(".json"))


def load_state():
    st = read_json(STATE, "adaptive state", required=False)
    if not st:
        raise NDTError("no forward-adaptive/state.json: run `python3 tools/adaptive.py backtest --init` first")
    return st


def group_of(sym, plan_group):
    return plan_group if plan_group in A.GROUPS else "under"


# ---- history rows -----------------------------------------------------------------------------------------------

def history_rows(sym, today, bars):
    """The last LOOKBACK finished sessions before `today`: the archive wins over Yahoo for the same date."""
    rows = {}
    for d, day in L.by_day(bars).items():
        if d < today:
            r = IA.from_slots(day)
            if r:
                rows[d] = r
    for d, r in IA.load(sym).items():
        if d < today:
            rows[d] = r
    return [rows[d] for d in sorted(rows)][-LOOKBACK:]


def kronos_chances(day, hour):
    """{symbol: {"p", "slot"}} from EXP-20b's sealed file of this hour (empty when missing or edited). Kronos's
    chance is for ITS price now, so predict() uses it only when its slot equals the adaptive layer's own."""
    d = os.path.join(ROOT, "forward-kronos", day.isoformat())
    if not os.path.isdir(d):
        return {}
    for n in sorted(os.listdir(d)):
        if n[:2] == hour and n[:4].isdigit() and n.endswith(".json"):
            with open(os.path.join(d, n), encoding="utf-8") as fh:
                doc = json.load(fh)
            if L.sealed_ok(doc):
                return {p["symbol"]: {"p": p["p"], "slot": p.get("slot")} for p in doc.get("predictions", [])}
    return {}


# ---- predict ----------------------------------------------------------------------------------------------------

def predict(now=None, fetch=L.yahoo_bars, symbols=None, force=False, state=None, kronos=None):
    """Seal one adaptive forecast file for this market hour. -> (doc or None, message)."""
    now = now or now_ist()
    st = market_status(now)
    if not st.get("open"):
        return None, "market not open (%s): nothing forecast" % (st.get("reason") or st.get("phase"))
    if (st.get("session") or {}).get("kind") != "regular":
        return None, "special session: EXP-24 forecasts regular sessions only"
    today, hour = now.date(), now.strftime("%H")
    if not force:
        for p in sealed_files(today):
            if os.path.basename(p)[:2] == hour:
                return None, "already sealed this hour: %s" % os.path.relpath(p, ROOT)
    state = state or load_state()
    kron = kronos if kronos is not None else kronos_chances(today, hour)
    plan, under_as_of = (symbols, None) if symbols else L.universe_for_run()
    open_dt = datetime.datetime.combine(today, L.OPEN)
    preds, skipped = [], []
    for sym, plan_group in plan:
        grp = group_of(sym, plan_group)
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
        mine = L.by_day(bars, cutoff).get(today) or {}
        used = [s for s in mine if k - L.STALE <= s <= k]
        if k < 0 or not used:
            skipped.append({"symbol": sym, "why": "no trade in the last 30 minutes (or the data lags)"})
            continue
        price, op = mine[max(used)]["c"], L.open_of(mine)
        if not op:
            skipped.append({"symbol": sym, "why": "no 09:15-09:25 bar today (opening price unknown)"})
            continue
        rows = history_rows(sym, today, bars)
        f = R.hist_forecast(rows, k, price, op)
        if not f:
            skipped.append({"symbol": sym, "why": "fewer than %d past sessions" % R.MIN_SESSIONS})
            continue
        kr = kron.get(sym)
        members = {"coin": 0.5, "hist250": round(f["p_hist"], 4), "morn250": round(f["p_morn"], 4),
                   "kronos": kr["p"] if kr and kr.get("slot") == k else None}
        p = A.combine(members, state["weights"])
        m90, m50 = state["m90"][grp], state["m50"][grp]
        median, band50, band90 = A.apply_range(price, f["logs"], m90, m50)
        _, b50, b90 = A.apply_range(price, f["logs"], 1.0, 1.0)
        pp = R.p_profit(f["logs"], price)
        pp_adj = min(1.0, max(0.0, pp + (p - f["p_hist"])))
        # Two independent price guesses (graded side by side to see which one is closer and points the right way):
        #   guess A = "median": the share's own history, the middle of what this time of day usually does by 15:15;
        #   guess B = "guess_chance": what the combined models' chance of an up move implies: sigma * z(p) from today's odds.
        sd = statistics.pstdev(f["logs"]) if len(f["logs"]) > 1 else 0.0
        guess_chance = R.tick_round(price * math.exp(sd * statistics.NormalDist().inv_cdf(min(0.99, max(0.01, p)))))
        th = state.get("threshold")
        bar_t = mine[max(used)]["t"]
        preds.append({"symbol": sym, "group": grp, "slot": k, "price": round(price, 2), "open": round(op, 2),
                      "price_time": (bar_t + datetime.timedelta(seconds=L.STEP_S)).strftime("%H:%M"),
                      "p": round(p, 4), "members": members, "weights_used": {m: round(w, 4) for m, w in
                                                                              state["weights"].items()},
                      "m90_used": round(m90, 4), "m50_used": round(m50, 4), "median": median, "guess_chance": guess_chance,
                      "band50": band50, "band90": band90, "band50_base": b50, "band90_base": b90,
                      "qty": R.qty_for(price), "p_profit": round(pp, 4), "p_profit_adj": round(pp_adj, 4),
                      "threshold_used": th, "call": "buy" if th is not None and pp_adj >= th else "no buy",
                      "n": f["n"], "short_history": f["n"] < LOOKBACK})
    if not preds:
        return None, "no forecast could be made: %s" % "; ".join("%s %s" % (x["symbol"], x["why"])
                                                                  for x in skipped[:4])
    doc = L.seal({"experiment": EXPERIMENT, "version": 1, "kind": "adaptive forecast", "day": today.isoformat(),
                  "made_ist": now.strftime("%Y-%m-%d %H:%M:%S"), "target": "price at %s" % L.END_TIME,
                  "state_updated_through": state.get("updated_through"), "under_list_as_of": under_as_of,
                  "kronos_present": bool(kron), "predictions": preds, "skipped": skipped})
    path = os.path.join(day_dir(today), "%s.json" % now.strftime("%H%M"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json(path, doc)
    return doc, "sealed %s: %d forecasts, %d say buy (sha256 %s)" % (
        os.path.relpath(path, ROOT), len(preds), sum(1 for p in preds if p["call"] == "buy"), doc["sha256"][:16])


def run(now=None, fetch=L.yahoo_bars, commit=True):
    """What the cloud calls every market hour and after the close (its own live.yml step, own commit, so a failure
    here can never touch EXP-18's job): pull (Kronos seals on Modal a minute or two after EXP-18), predict, grade,
    update, learn. -> (doc, graded days, applied days)."""
    from ndt import gitsync
    now = now or now_ist()
    if commit:
        gitsync.pull()
    doc, msg = predict(now, fetch)
    _say(msg)
    done = grade(now, fetch)
    applied = update() if os.path.exists(STATE) else []
    if doc or done or applied:
        learn()
    if commit and (doc or done or applied):
        for line in gitsync.commit([OUT, REPORT], "Adaptive layer (EXP-24) %s" % now.strftime("%Y-%m-%d %H:%M IST")):
            _say(line)
    return doc, done, applied


# ---- grade ------------------------------------------------------------------------------------------------------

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
        for p in doc["predictions"]:
            sym = p["symbol"]
            if sym not in cache:
                try:
                    bars, _ = fetch(sym)
                    cache[sym] = L.price_at(L.by_day(bars).get(d) or {}, L.END_SLOT, L.END_STALE)
                except NDTError:
                    cache[sym] = None
            end = cache[sym]
            if end is None:
                missing.append(sym)
                continue
            up = 1 if end > p["price"] else 0
            probs = {m: v for m, v in p["members"].items() if v is not None}
            probs["adaptive"] = p["p"]
            rows.append({"day": d.isoformat(), "file": os.path.basename(path), "made": made, "symbol": sym,
                         "group": p["group"], "price": p["price"], "end": round(end, 2), "up": up, "p": probs,
                         "brier": {m: round((v - up) ** 2, 5) for m, v in probs.items()},
                         "median": p["median"], "guess_chance": p.get("guess_chance"), "band50": p["band50"], "band90": p["band90"],
                         "in50": p["band50"][0] <= end <= p["band50"][1],
                         "in90": p["band90"][0] <= end <= p["band90"][1],
                         "in50_base": p["band50_base"][0] <= end <= p["band50_base"][1],
                         "in90_base": p["band90_base"][0] <= end <= p["band90_base"][1],
                         "qty": p["qty"], "p_profit_adj": p["p_profit_adj"], "call": p["call"],
                         "threshold_used": p["threshold_used"], "net": round(L.net_pnl(p["qty"], p["price"], end), 2),
                         "first_run": path == files[0]})
    g = {"experiment": EXPERIMENT, "kind": "adaptive grade", "day": d.isoformat(),
         "graded_ist": now.strftime("%Y-%m-%d %H:%M:%S"), "files": [os.path.basename(p) for p in files],
         "refused_edited": refused, "no_end_price": sorted(set(missing)), "rows": rows}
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


def load_grades():
    out = []
    if os.path.isdir(OUT):
        for name in sorted(os.listdir(OUT)):
            p = os.path.join(OUT, name, "grade.json")
            if len(name) == 10 and os.path.exists(p):
                with open(p, encoding="utf-8") as fh:
                    out.append(json.load(fh))
    return out


# ---- update (the nightly learning step) -------------------------------------------------------------------------

def update():
    """Apply every graded day later than state["updated_through"], in date order. Idempotent. -> days applied."""
    state = load_state()
    eta, g = state["settings"]["eta"], state["settings"]["g"]
    applied = []
    for gr in load_grades():
        if state.get("updated_through") and gr["day"] <= state["updated_through"]:
            continue
        if not gr["rows"] or gr.get("refused_edited"):
            continue
        state, rec = A.update_state(state, gr["rows"], eta, g)
        state["history"] = (state.get("history", []) + [rec])[-400:]
        state["updated_through"] = gr["day"]
        applied.append(gr["day"])
    if applied:
        write_json(STATE, state)
    return applied


# ---- learn ------------------------------------------------------------------------------------------------------

def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def _t(xs):
    return A._t(xs)  # noqa: SLF001


def summarise(grades, state):
    days = [g["day"] for g in grades if g["rows"]]
    rows = [r for g in grades for r in g["rows"]]
    out = {"experiment": EXPERIMENT, "days": len(days), "review_at_days": REVIEW_DAYS, "forecasts": len(rows),
           "updated_ist": now_ist().strftime("%Y-%m-%d %H:%M")}
    if not rows:
        return out
    gains = [_mean(r["brier"]["coin"] - r["brier"]["adaptive"] for r in g["rows"]) for g in grades if g["rows"]]
    half = len(gains) // 2
    out["models"] = {}
    for m in ("coin", "hist250", "morn250", "kronos", "adaptive"):
        xs = [r["brier"][m] for r in rows if r["brier"].get(m) is not None]
        if xs:
            out["models"][m] = round(_mean(xs), 4)
    t = _t(gains)
    out["adaptive_vs_coin"] = {"gain_per_day": round(_mean(gains), 5), "t": round(t, 2) if t else None,
                               "first_half": round(_mean(gains[:half]), 5) if half else None,
                               "second_half": round(_mean(gains[half:]), 5) if len(gains) - half else None}
    out["coverage"] = {"in90": round(_mean(1.0 if r["in90"] else 0.0 for r in rows), 4),
                       "in50": round(_mean(1.0 if r["in50"] else 0.0 for r in rows), 4),
                       "in90_base": round(_mean(1.0 if r["in90_base"] else 0.0 for r in rows), 4),
                       "in50_base": round(_mean(1.0 if r["in50_base"] else 0.0 for r in rows), 4)}
    out["kronos_present"] = round(_mean(1.0 if r["p"].get("kronos") is not None else 0.0 for r in rows), 3)
    out["coverage_by_group"] = {}
    for grp in A.GROUPS:
        gr = [r for r in rows if r["group"] == grp]
        if gr:
            out["coverage_by_group"][grp] = {"n": len(gr), "in90": round(_mean(1.0 if r["in90"] else 0.0 for r in gr), 3),
                                             "in50": round(_mean(1.0 if r["in50"] else 0.0 for r in gr), 3)}
    first = [r for r in rows if r["first_run"]]
    buys = [r for r in first if r["call"] == "buy"]
    nobuy = [r for r in first if r["call"] != "buy"]
    out["calls"] = {"buy_n": len(buys), "buy_net": round(sum(r["net"] for r in buys), 2),
                    "buy_won": sum(1 for r in buys if r["net"] > 0),
                    "nobuy_n": len(nobuy), "nobuy_net": round(sum(r["net"] for r in nobuy), 2)}
    out["state"] = {"weights": state.get("weights"), "m90": state.get("m90"), "m50": state.get("m50"),
                    "threshold": state.get("threshold"), "updated_through": state.get("updated_through")}
    out["trail"] = [{"day": h["day"], "weights": h["weights"], "m90": h.get("m90"), "threshold": h.get("threshold")}
                    for h in state.get("history", [])[-REVIEW_DAYS:]]
    return out


def report_md(s):
    pct = lambda x: "-" if x is None else "%.0f%%" % (100 * x)  # noqa: E731
    L_ = ["# EXP-24: the adaptive layer", "",
          "Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; "
          "its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). "
          "Measurement, not advice. %d of %d trading days graded, %d forecasts." % (
              s["days"], s["review_at_days"], s["forecasts"]), ""]
    if "models" not in s:
        return "\n".join(L_ + ["No graded days yet."]) + "\n"
    L_ += ["| Model | Brier (lower is better) |", "|---|---|"]
    L_ += ["| %s | %.4f |" % (m, v) for m, v in s["models"].items()]
    a = s["adaptive_vs_coin"]
    L_ += ["", "Adaptive against the coin per day: %+.5f, t %s, first half %s, second half %s (a pass needs t >= 2.0 "
           "and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002)." % (
               a["gain_per_day"], a["t"], a["first_half"], a["second_half"]), "",
           "Ranges: 90%% range held %s (fixed width: %s), 50%% range held %s (fixed width: %s)." % (
               pct(s["coverage"]["in90"]), pct(s["coverage"]["in90_base"]), pct(s["coverage"]["in50"]),
               pct(s["coverage"]["in50_base"])), ""]
    L_ += ["By group (90%% / 50%% held): %s." % "; ".join(
        "%s %s / %s (%d forecasts)" % (g, pct(v["in90"]), pct(v["in50"]), v["n"])
        for g, v in s["coverage_by_group"].items()),
        "Kronos's chance was present in %s of the forecasts (only when its price-now slot equals ours)." %
        pct(s["kronos_present"]), ""]
    c = s["calls"]
    L_ += ["First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY %d (net %s, %d made money); said NO "
           "BUY %d (net %s)." % (c["buy_n"], inr(c["buy_net"], 0, sign=True), c["buy_won"], c["nobuy_n"],
                                 inr(c["nobuy_net"], 0, sign=True)), ""]
    st = s["state"]
    L_ += ["Where the numbers stand (updated through %s): trust %s; 90%% width x %s; buy bar %s." % (
        st["updated_through"], ", ".join("%s %.0f%%" % (m, 100 * w) for m, w in st["weights"].items()),
        ", ".join("%s %.2f" % (g, v) for g, v in st["m90"].items()),
        "NO BUY (none qualifies)" if st["threshold"] is None else "%.0f%%" % (100 * st["threshold"])), "",
        "Education and tooling, not financial advice. Most people who day trade lose money."]
    return "\n".join(L_) + "\n"


def learn():
    state = load_state()
    s = summarise(load_grades(), state)
    write_json(os.path.join(OUT, "learning.json"), s)
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write(report_md(s))
    return s


# ---- backtest ---------------------------------------------------------------------------------------------------

def build_forecasts():
    """Every (share, session, run time) forecast of the members on the archive, walk-forward (only earlier sessions
    feed a forecast). -> list of dicts grouped later by day. Heavy part, done once for the whole grid."""
    out = []
    for sym in SHARES:
        days = IA.load(sym)
        dates = sorted(days)
        rows = [days[d] for d in dates]
        grp = "market" if sym in L.MARKET else "panel"
        end_px = [R.px_at(r["c"], R.END_SLOT, R.END_STALE) for r in rows]
        for rt, k in RUN_SLOTS.items():
            at = [R.px_at(r["c"], k) for r in rows]
            ratio = [(end_px[j] / at[j]) if at[j] and end_px[j] else None for j in range(len(rows))]
            sgn = [R.sign(at[j] - rows[j]["o"]) if at[j] and rows[j]["o"] else 0 for j in range(len(rows))]
            for idx in range(60, len(rows)):
                price, end, op = at[idx], end_px[idx], rows[idx]["o"]
                if not price or not end or not op:
                    continue
                pairs = [(ratio[j], sgn[j]) for j in range(max(0, idx - LOOKBACK), idx) if ratio[j] is not None]
                f = R.hist_from_pairs(pairs, price, op)
                if not f:
                    continue
                first = rt == "09:20"
                pp = R.p_profit(f["logs"], price) if first else None
                out.append({"day": dates[idx].isoformat(), "group": grp, "first": first, "p_hist": f["p_hist"],
                            "p_morn": f["p_morn"], "m": math.log(end / price), "up": 1 if end > price else 0,
                            "q": [R.quantile(f["logs"], q) for q in (0.05, 0.25, 0.5, 0.75, 0.95)],
                            "pp": pp, "net": R.net_pnl(R.qty_for(price), price, end) if first else None})
    return out


def simulate(forecasts, eta, g, members=("coin", "hist250", "morn250")):
    """Run the nightly learning over all days. -> (daily records, final state)."""
    by_day = {}
    for f in forecasts:
        by_day.setdefault(f["day"], []).append(f)
    state = A.fresh_state({"eta": eta, "g": g})
    state["weights"] = {m: 1.0 / len(members) for m in members}
    state["threshold"] = A.DEFAULT_THRESHOLD
    recs = []
    for day in sorted(by_day):
        w = state["weights"]
        day_rows, base_cover = [], []
        for f in by_day[day]:
            p = A.combine({"coin": 0.5, "hist250": f["p_hist"], "morn250": f["p_morn"]}, w)
            q05, q25, q50, q75, q95 = f["q"]
            m90, m50 = state["m90"][f["group"]], state["m50"][f["group"]]
            lo90, hi90 = q50 + m90 * (q05 - q50), q50 + m90 * (q95 - q50)
            lo50, hi50 = q50 + m50 * (q25 - q50), q50 + m50 * (q75 - q50)
            up = f["up"]
            row = {"day": day, "group": f["group"], "first_run": f["first"],
                   "brier": {"coin": 0.25, "hist250": (f["p_hist"] - up) ** 2, "morn250": (f["p_morn"] - up) ** 2,
                             "adaptive": (p - up) ** 2},
                   "in90": lo90 <= f["m"] <= hi90, "in50": lo50 <= f["m"] <= hi50,
                   "in90_base": q05 <= f["m"] <= q95, "in50_base": q25 <= f["m"] <= q75,
                   "p_profit_adj": None, "net": f["net"], "call_th": state["threshold"]}
            if f["first"]:
                row["p_profit_adj"] = min(1.0, max(0.0, f["pp"] + (p - f["p_hist"])))
            day_rows.append(row)
        rec_rows = [r for r in day_rows if r["p_profit_adj"] is not None or not r["first_run"]]
        for r in rec_rows:
            if r["p_profit_adj"] is None:
                r["p_profit_adj"] = 0.0
        state, rec = A.update_state(state, rec_rows, eta, g)
        state["updated_through"] = day
        recs.append({"day": day, "rows": day_rows, "weights": rec["weights"], "threshold": rec["threshold"]})
    return recs, state


def metrics(recs, lo=None, hi=None):
    sel = [r for r in recs if (lo is None or r["day"] > lo) and (hi is None or r["day"] <= hi)]
    rows = [x for r in sel for x in r["rows"]]
    if not rows:
        return None
    gains = [_mean(0.25 - x["brier"]["adaptive"] for x in r["rows"]) for r in sel]
    half = len(gains) // 2
    buys = [x for x in rows if x["first_run"] and x["p_profit_adj"] is not None and x["call_th"] is not None
            and x["p_profit_adj"] >= x["call_th"]]
    first = [x for x in rows if x["first_run"]]
    t = _t(gains)
    return {"days": len(sel), "forecasts": len(rows),
            "brier": {m: round(_mean(x["brier"][m] for x in rows), 5) for m in ("coin", "hist250", "morn250",
                                                                                  "adaptive")},
            "gain_per_day": round(_mean(gains), 5), "t": round(t, 2) if t else None,
            "first_half": round(_mean(gains[:half]), 5) if half else None,
            "second_half": round(_mean(gains[half:]), 5),
            "in90": round(_mean(1.0 if x["in90"] else 0.0 for x in rows), 4),
            "in50": round(_mean(1.0 if x["in50"] else 0.0 for x in rows), 4),
            "in90_base": round(_mean(1.0 if x["in90_base"] else 0.0 for x in rows), 4),
            "in50_base": round(_mean(1.0 if x["in50_base"] else 0.0 for x in rows), 4),
            "first_run_brier_hist250": round(_mean(x["brier"]["hist250"] for x in first), 5) if first else None,
            "first_run_pp50_n": sum(1 for x in first if (x["p_profit_adj"] or 0) >= 0.5),
            "buy_n": len(buys), "buy_net": round(sum(x["net"] for x in buys), 2),
            "first_run_n": len(first), "first_run_net": round(sum(x["net"] for x in first), 2),
            "no_buy_days": round(sum(1 for r in sel if r["threshold"] is None) / len(sel), 3)}


def backtest(init=False):
    _say("building forecasts from the archive (a few minutes)...")
    fs = build_forecasts()
    _say("%d forecasts; running the grid..." % len(fs))
    runs = {}
    for eta in ETAS:
        for g in GS:
            recs, state = simulate(fs, eta, g)
            runs[(eta, g)] = (recs, state, metrics(recs, None, DEV_END), metrics(recs, DEV_END, None))
    best_eta = min(ETAS, key=lambda e: runs[(e, GS[0])][2]["brier"]["adaptive"])
    best_g = min(GS, key=lambda g: abs(runs[(best_eta, g)][2]["in90"] - 0.9) + abs(runs[(best_eta, g)][2]["in50"] - 0.5))
    recs, state, dev, conf = runs[(best_eta, best_g)]
    doc = {"experiment": EXPERIMENT, "picked": {"eta": best_eta, "g": best_g}, "dev": dev, "confirm": conf,
           "grid_dev": {"%s/%s" % k: v[2] for k, v in runs.items()},
           "grid_confirm": {"%s/%s" % k: v[3] for k, v in runs.items()},
           "final_state": {k: state[k] for k in ("weights", "m90", "m50", "threshold", "updated_through")}}
    os.makedirs(RESEARCH, exist_ok=True)
    write_json(os.path.join(RESEARCH, "result.json"), doc)
    with open(os.path.join(RESEARCH, "RESULT.md"), "w", encoding="utf-8") as fh:
        fh.write(backtest_md(doc))
    _say("picked ETA %s, G %s" % (best_eta, best_g))
    if init:
        seed = A.fresh_state({"eta": best_eta, "g": best_g})
        w = {m: v * 0.75 for m, v in state["weights"].items()}
        w["kronos"] = 0.25
        seed.update({"weights": w, "m90": state["m90"], "m50": state["m50"], "threshold": state["threshold"],
                     "ledger": state["ledger"], "updated_through": state["updated_through"],
                     "history": [{"day": r["day"], "weights": r["weights"], "threshold": r["threshold"]}
                                 for r in recs[-REVIEW_DAYS:]],
                     "seeded_by": "backtest on cloud/intraday/ through %s (no Kronos member there; it starts at 25%%)"
                                  % state["updated_through"]})
        write_json(STATE, seed)
        _say("wrote", STATE)
    return doc


def backtest_md(doc):
    def row(name, m):
        return "| %s | %d | %.4f | %.4f | %s | %s | %s | %s | %s | %s |" % (
            name, m["days"], m["brier"]["coin"], m["brier"]["adaptive"], m["gain_per_day"], m["t"], m["first_half"],
            m["second_half"], "%.0f%% (fixed %.0f%%)" % (100 * m["in90"], 100 * m["in90_base"]),
            "%.0f%% (fixed %.0f%%)" % (100 * m["in50"], 100 * m["in50_base"]))
    p = doc["picked"]
    lines = ["# EXP-24 retro test (cloud/intraday archive, no Kronos member)", "",
             "Settings picked on dev (<= %s): ETA %s (lowest combined Brier), G %s (ranges closest to 90%% / 50%%). "
             "Confirm = later days. Registered pass marks are for the FORWARD test; this only seeds the state." % (
                 DEV_END, p["eta"], p["g"]), "",
             "| Window | Days | Brier coin | Brier adaptive | Gain/day | t | 1st half | 2nd half | 90% range | "
             "50% range |", "|---|---|---|---|---|---|---|---|---|---|",
             row("dev", doc["dev"]), row("confirm", doc["confirm"]), ""]
    for name in ("dev", "confirm"):
        m = doc[name]
        lines.append("%s: every first-run paper buy: %d forecasts, net %s; the layer said BUY on %d (net %s); NO BUY "
                     "bar on %.0f%% of days." % (name, m["first_run_n"], inr(m["first_run_net"], 0, sign=True),
                                                 m["buy_n"], inr(m["buy_net"], 0, sign=True), 100 * m["no_buy_days"]))
    for name in ("dev", "confirm"):
        m = doc[name]
        lines.append("%s: hist250 Brier on the first-run rows alone %s (P1 on confirm: 0.2496); first-run forecasts "
                     "with profit odds of 50%% or more: %d of %d (the buy bar needs 30 at or above one bar)." % (
                         name, m["first_run_brier_hist250"], m["first_run_pp50_n"], m["first_run_n"]))
    lines += ["", "Reading: the buy bar is structurally out of reach, not learned. With Rs 5,000 positions the charges "
              "need about a 0.27% move, and almost no forecast has 50% odds of clearing that (see the counts above), "
              "so NO BUY is the expected call on nearly every day. That is the honest, money-saving answer here, not "
              "evidence of skill. What this layer can show is honest ranges, a combined score near the coin, and "
              "no losing buys.", "", "State it ended in: %s" % json.dumps(doc["final_state"]), "",
              "Education and tooling, not financial advice."]
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("run", "predict", "grade", "update", "learn", "backtest"))
    ap.add_argument("--init", action="store_true", help="backtest: also write forward-adaptive/state.json")
    a = ap.parse_args()
    try:
        if a.what == "run":
            run()
        elif a.what == "predict":
            _say(predict()[1])
        elif a.what == "grade":
            _say("graded: %s" % ", ".join(g["day"] for g in grade()) or "nothing due")
        elif a.what == "update":
            _say("applied: %s" % (", ".join(update()) or "nothing new"))
        elif a.what == "learn":
            s = learn()
            _say("learned: %d days, %d forecasts" % (s["days"], s["forecasts"]))
        else:
            backtest(a.init)
    except NDTError as e:
        _say("error:", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
