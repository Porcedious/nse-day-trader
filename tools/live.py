#!/usr/bin/env python3
"""Live forecasts that learn (nse-live, EXP-18): every market hour, seal a forecast for the rest of the day; after
the close, grade it; keep a running record any agent can continue from.

    python3 tools/live.py predict            # at 09:20 and each hour 10:00-15:00: seal -> forward/<date>/<HHMM>.json
    python3 tools/live.py predict --commit   # ... and git-commit + push the sealed file (proves it came first)
    python3 tools/live.py grade              # after 15:20 IST: grade every sealed day not graded yet, then learn
    python3 tools/live.py grade --commit     # ... and commit + push forward/ and LEARNING.md
    python3 tools/live.py learn              # rebuild forward/learning.json and LEARNING.md from the grades
    python3 tools/live.py note --text "NIFTY fell after US yields rose" --source https://... --commit  # day's reason
    python3 tools/live.py show               # the latest forecasts and what has been learned, in plain words

What is forecast (frozen for EXP-18, see EXPERIMENTS.md): for each share, from the 5-minute bars CLOSED by the run
time (Yahoo, free; the same source is used to grade), the price at 15:15 IST (the close of the 15:10 bar, Yahoo's
last real bar of the day; the official close is an average of 15:00-15:30 and is not used):
  chance the 15:15 price is ABOVE the price now, from three fixed models
    coin          always 50% (the baseline every model must beat)
    history       the share of this stock's last 60 sessions whose 15:15 price was above their price at the same
                  time of day
    same_morning  the same, only over past sessions whose morning went the same way as today's (price at this time
                  above or below that day's 09:15 open), pulled toward 50% by 10 sessions (few cases count less)
  ranges for the 15:15 price: the middle half (25-75%) and 90% (5-95%) of those past sessions' moves, applied to
  the price now
  profit after charges: whole shares for Rs 5,000 bought now and sold at 15:15, after Upstox's intraday charges
  (ndt/costs.py; no slippage): the share of those past moves that would have made money, and the price needed
  to cover the charges. Graded the same way: did that paper buy make money? The day's FIRST run (09:20, just
  after the open) is the "bought at the open" check of the suggested shares.
Shares: a fixed panel (NIFTYBEES and BANKBEES for the market, ten large companies) plus the first five shares of
the latest Under list (tools/under100.py). Holdings are NOT included: forward/ is committed to git and your holdings
stay out of it (tools/hourly.py checks them every hour).

Sealing: each forecast file carries a sha256 of its own content; grade refuses a file that was edited. With --commit
the file is committed (and pushed) at once, so git shows it existed before the close.
Learning is measurement only: Brier scores against the coin, the share of 15:15 prices inside the ranges, by hour,
by group and by chance bucket. Nothing here changes a trading rule or a model; a change is a new pre-registered
experiment. Forecasts are not advice and nothing here places an order.
Exit code 0 on success (including "market closed: nothing to do"), 1 on an error.
"""

import argparse
import datetime
import hashlib
import json
import math
import os
import subprocess

import _boot  # noqa: F401
from ndt import costs as C
from ndt.clock import OPEN, market_status, now_ist, session
from ndt.util import DISCLAIMER, NDTError, ROOT, data_path, inr, read_json, write_json

EXPERIMENT = "EXP-18"
VERSION = 2                # 2: open run (09:20) and the profit-after-charges check, both added before any live data
OUT = os.path.join(ROOT, "forward")
LEARNING = os.path.join(ROOT, "LEARNING.md")
NOTES = os.path.join(OUT, "notes.jsonl")
LATEST = data_path("live", "latest.json")          # for the dashboard (data/ is not committed)
MARKET = ("NIFTYBEES", "BANKBEES")
PANEL = ("RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "SBIN", "ITC", "LT", "BHARTIARTL", "SUNPHARMA")
UNDER_MAX = 5
POSITION = 5000.0          # the paper buy for the profit check: whole shares for Rs 5,000 (Rs 25,000 / 5 positions)
STEP_S = 300
END_SLOT = 71              # the 15:10 bar (slot 0 = 09:15), which closes at 15:15
END_TIME = "15:15"
GRADE_AFTER = datetime.time(15, 20)
STALE = 6                  # a price "at" a slot is the close of the latest bar within 6 slots (30 minutes) before it
END_STALE = 2              # the 15:15 price must come from the 15:00, 15:05 or 15:10 bar
LOOKBACK = 60
MIN_SESSIONS = 20
SHRINK = 10
CALL = 0.05                # a model "calls" up at >= 55%, down at <= 45%
MODELS = ("coin", "history", "same_morning")
REVIEW_DAYS = 20
PASS_T = 2.0
BUCKETS = ((0.0, 0.35), (0.35, 0.45), (0.45, 0.55), (0.55, 0.65), (0.65, 1.0001))
PROFIT_BUCKETS = ((0.0, 0.2), (0.2, 0.35), (0.35, 0.5), (0.5, 0.65), (0.65, 1.0001))


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def canonical(doc):
    return json.dumps({k: v for k, v in doc.items() if k != "sha256"}, sort_keys=True, default=str).encode()


def seal(doc):
    doc["sha256"] = hashlib.sha256(canonical(doc)).hexdigest()
    return doc


def sealed_ok(doc):
    return hashlib.sha256(canonical(doc)).hexdigest() == doc.get("sha256")


def slot_of(t):
    return int((t - datetime.datetime.combine(t.date(), OPEN)).total_seconds()) // STEP_S


def by_day(bars, cutoff=None):
    """{date: {slot: bar}} for on-grid bars of regular sessions, slots 0..END_SLOT; with `cutoff`, only bars that
    have CLOSED by then (start + 5 minutes <= cutoff)."""
    out = {}
    for b in bars:
        t = b["t"]
        if t.second or (t.minute * 60) % STEP_S:
            continue
        if cutoff is not None and t + datetime.timedelta(seconds=STEP_S) > cutoff:
            continue
        s = session(t.date())
        if not s or s["kind"] != "regular":
            continue
        k = slot_of(t)
        if 0 <= k <= END_SLOT:
            out.setdefault(t.date(), {})[k] = b
    return out


def price_at(day, slot, stale=STALE):
    """Close of the latest bar at or before `slot` (within `stale` slots), else None."""
    for k in range(slot, max(slot - stale, 0) - 1, -1):
        if k in day:
            return day[k]["c"]
    return None


def open_of(day):
    for k in (0, 1, 2):
        if k in day:
            return day[k]["o"]
    return None


def _sign(x):
    return 1 if x > 0 else -1 if x < 0 else 0


def quantile(sorted_xs, q):
    if not sorted_xs:
        return None
    pos = q * (len(sorted_xs) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


def shares_for(price):
    return max(1, int(POSITION // price))


def net_pnl(qty, buy, sell):
    """Rupees after Upstox intraday charges (ndt/costs.py), no slippage."""
    return qty * (sell - buy) - C.round_trip(qty, buy, sell)["total"]


def forecast(days, today, slot, price, open_today):
    """The three models, the ranges and the chance of a profit after charges, from past sessions strictly before
    `today`. -> dict or None (too few)."""
    past = []
    for d in sorted(x for x in days if x < today)[-LOOKBACK:]:
        day = days[d]
        at, end, op = price_at(day, slot), price_at(day, END_SLOT, END_STALE), open_of(day)
        if at and end and op:
            past.append((end / at, _sign(at - op)))
    if len(past) < MIN_SESSIONS:
        return None
    ratios = sorted(r for r, _ in past)
    s = _sign(price - open_today)
    same = [r for r, m in past if m == s] if s else [r for r, _ in past]
    up_all = sum(1 for r, _ in past if r > 1)
    up_same = sum(1 for r in same if r > 1)
    p_same = (up_same + 0.5 * SHRINK) / (len(same) + SHRINK)
    tick = 0.05
    qty = shares_for(price)
    profit = sum(1 for r in ratios if net_pnl(qty, price, price * r) > 0)
    breakeven = price
    while net_pnl(qty, price, breakeven) <= 0 and breakeven < price * 1.2:
        breakeven = round(breakeven + tick, 2)

    def px(r):
        return round(round(price * r / tick) * tick, 2)

    return {"n": len(past), "n_same": len(same),
            "p": {"coin": 0.5, "history": round(up_all / len(past), 4), "same_morning": round(p_same, 4)},
            "median": px(quantile(ratios, 0.5)),
            "band50": [px(quantile(ratios, 0.25)), px(quantile(ratios, 0.75))],
            "band90": [px(quantile(ratios, 0.05)), px(quantile(ratios, 0.95))],
            "qty": qty, "breakeven": breakeven, "p_profit": round(profit / len(past), 4)}


def yahoo_bars(symbol):
    from ndt import yahoo
    s = yahoo.chart(symbol, "60d", "5m")
    return s["bars"], s.get("data_time")


def under_symbols():
    u = read_json(data_path("under100", "today.json"), "under list", required=False) or {}
    return [p["symbol"] for p in u.get("picks", [])][:UNDER_MAX], u.get("as_of")


def universe_for_run():
    under, as_of = under_symbols()
    out = [(s, "market") for s in MARKET] + [(s, "panel") for s in PANEL]
    seen = set(s for s, _ in out)
    out += [(s, "under") for s in under if s not in seen]
    return out, as_of


def day_dir(day):
    return os.path.join(OUT, day if isinstance(day, str) else day.isoformat())


def sealed_files(day):
    d = day_dir(day)
    if not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, n) for n in os.listdir(d) if n[:4].isdigit() and n.endswith(".json"))


def predict(now=None, fetch=yahoo_bars, symbols=None, force=False):
    """Seal one forecast file for this market hour. -> (doc or None, message)."""
    now = now or now_ist()
    st = market_status(now)
    if not st.get("open"):
        return None, "market not open (%s): nothing forecast" % (st.get("reason") or st.get("phase"))
    if (st.get("session") or {}).get("kind") != "regular":
        return None, "special session (%s): EXP-18 forecasts regular sessions only" % st["session"].get("name")
    today = now.date()
    hour = now.strftime("%H")
    if not force:
        for p in sealed_files(today):
            if os.path.basename(p)[:2] == hour:
                return None, "already sealed this hour: %s" % os.path.relpath(p, ROOT)
    plan, under_as_of = (symbols, None) if symbols else universe_for_run()
    open_dt = datetime.datetime.combine(today, OPEN)
    preds, skipped = [], []
    for sym, group in plan:
        try:
            bars, data_time = fetch(sym)
        except NDTError as e:
            skipped.append({"symbol": sym, "why": str(e)[:160]})
            continue
        cutoff = min(now, data_time) if data_time else now      # a bar counts once the data has passed its close
        k = int((cutoff - open_dt).total_seconds() // STEP_S) - 1  # the time-of-day slot just closed
        if k >= END_SLOT:
            skipped.append({"symbol": sym, "why": "too late: the 15:15 price is already known"})
            continue
        days = by_day(bars, cutoff)
        mine = days.get(today) or {}
        used = [s for s in mine if k - STALE <= s <= k]
        if k < 0 or not used:
            skipped.append({"symbol": sym, "why": "no trade in the last 30 minutes (or the data lags)"})
            continue
        price, op = mine[max(used)]["c"], open_of(mine)
        if not op:
            skipped.append({"symbol": sym, "why": "no 09:15-09:25 bar today (opening price unknown)"})
            continue
        f = forecast(days, today, k, price, op)
        if not f:
            skipped.append({"symbol": sym, "why": "fewer than %d past sessions with prices at this time" %
                            MIN_SESSIONS})
            continue
        bar_t = mine[max(used)]["t"]
        preds.append(dict(f, symbol=sym, group=group, slot=k,
                          price_time=(bar_t + datetime.timedelta(seconds=STEP_S)).strftime("%H:%M"),
                          price=round(price, 2), open=round(op, 2), move_so_far=round(price / op - 1, 5),
                          data_time=data_time.strftime("%Y-%m-%d %H:%M:%S") if data_time else None))
    if not preds:
        return None, "no forecast could be made: %s" % "; ".join("%s %s" % (x["symbol"], x["why"]) for x in skipped[:4])
    doc = seal({"experiment": EXPERIMENT, "version": VERSION, "kind": "live forecast", "day": today.isoformat(),
                "made_ist": now.strftime("%Y-%m-%d %H:%M:%S"), "source": "yahoo", "target": "price at %s" % END_TIME,
                "under_list_as_of": under_as_of, "models": list(MODELS), "predictions": preds, "skipped": skipped})
    path = os.path.join(day_dir(today), "%s.json" % now.strftime("%H%M"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_json(path, doc)
    return doc, "sealed %s: %d forecasts (sha256 %s)" % (os.path.relpath(path, ROOT), len(preds), doc["sha256"][:16])


def grade_day(day, fetch=yahoo_bars, now=None):
    """Grade every sealed file of `day`. -> grade doc or None when the 15:15 prices are not known yet."""
    now = now or now_ist()
    d = datetime.date.fromisoformat(day) if isinstance(day, str) else day
    if (now.date(), now.time()) < (d, GRADE_AFTER):
        return None
    files = sealed_files(d)
    if not files:
        return None
    cache, rows, refused, missing = {}, [], [], []
    for path in files:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        if not sealed_ok(doc):
            refused.append(os.path.basename(path))
            continue
        made = doc["made_ist"][11:16]
        for p in doc["predictions"]:
            sym = p["symbol"]
            if sym not in cache:
                try:
                    bars, _ = fetch(sym)
                    cache[sym] = price_at(by_day(bars).get(d) or {}, END_SLOT, END_STALE)
                except NDTError:
                    cache[sym] = None
            end = cache[sym]
            if end is None:
                missing.append(sym)
                continue
            up = 1 if end > p["price"] else 0
            rows.append({"file": os.path.basename(path), "made": made, "hour": int(made[:2]), "symbol": sym,
                         "group": p["group"], "price": p["price"], "end": round(end, 2), "up": up,
                         "p": p["p"], "brier": {m: round((p["p"][m] - up) ** 2, 5) for m in MODELS},
                         "median": p["median"], "band50": p["band50"], "band90": p["band90"],
                         "in50": p["band50"][0] <= end <= p["band50"][1],
                         "in90": p["band90"][0] <= end <= p["band90"][1],
                         "qty": p.get("qty"), "p_profit": p.get("p_profit"),
                         "net": round(net_pnl(p["qty"], p["price"], end), 2) if p.get("qty") else None,
                         "first_run": path == files[0]})
    nifty = cache.get("NIFTYBEES")
    g = {"experiment": EXPERIMENT, "kind": "live grade", "day": d.isoformat(),
         "graded_ist": now.strftime("%Y-%m-%d %H:%M:%S"), "files": [os.path.basename(p) for p in files],
         "refused_edited": refused, "no_end_price": sorted(set(missing)), "rows": rows,
         "nifty_end": nifty}
    write_json(os.path.join(day_dir(d), "grade.json"), g)
    return g


def grade(now=None, fetch=yahoo_bars, force=False):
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
            continue                                         # Yahoo keeps about 60 days of 5-minute bars
        g = grade_day(name, fetch, now)
        if g:
            done.append(g)
    return done


# ---- learning ---------------------------------------------------------------------------------------------------

def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def _t(xs):
    xs = list(xs)
    if len(xs) < 3:
        return None
    m = _mean(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))
    return m / (sd / math.sqrt(len(xs))) if sd > 0 else None


def model_view(rows_by_day, model):
    days = sorted(rows_by_day)
    rows = [r for d in days for r in rows_by_day[d]]
    gain = [(_mean(r["brier"]["coin"] for r in rows_by_day[d]) - _mean(r["brier"][model] for r in rows_by_day[d]))
            for d in days]
    half = len(days) // 2
    ups = [r for r in rows if r["p"][model] >= 0.5 + CALL]
    downs = [r for r in rows if r["p"][model] <= 0.5 - CALL]
    return {"brier": round(_mean(r["brier"][model] for r in rows), 5) if rows else None,
            "gain_vs_coin_per_day": round(_mean(gain), 5) if gain else None,
            "t_over_days": round(_t(gain), 2) if _t(gain) is not None else None,
            "first_half_gain": round(_mean(gain[:half]), 5) if half else None,
            "second_half_gain": round(_mean(gain[half:]), 5) if half else None,
            "up_calls": len(ups), "up_calls_right": round(_mean(r["up"] for r in ups), 3) if ups else None,
            "down_calls": len(downs),
            "down_calls_right": round(_mean(1 - r["up"] for r in downs), 3) if downs else None}


def verdict(mv, n_days):
    if n_days < REVIEW_DAYS:
        return "too early: %d of %d trading days graded" % (n_days, REVIEW_DAYS)
    if (mv["t_over_days"] or 0) >= PASS_T and (mv["first_half_gain"] or 0) > 0 and (mv["second_half_gain"] or 0) > 0:
        return "beats the coin (t %.1f over %d days, both halves)" % (mv["t_over_days"], n_days)
    return "no edge over the coin (t %s over %d days)" % (mv["t_over_days"], n_days)


def surprise(r):
    """How far the 15:15 price landed from the forecast middle, in 90%-range half-widths (over 1 = outside)."""
    lo, hi, med, end = r["band90"][0], r["band90"][1], r["median"], r["end"]
    side = hi if end >= med else lo
    return max((end - med) / (side - med), 0.0) if side != med else (0.0 if end == med else float("inf"))


def band_scale_needed(rows, cover=0.9):
    """How much wider the 90% ranges would have had to be to hold `cover` of the 15:15 prices (1.0 = just right).
    Measurement only: a widening is a new experiment, never applied here."""
    f = sorted(x for x in (surprise(r) for r in rows) if x != float("inf"))
    return round(quantile(f, cover), 2) if f else None


def paper(rs):
    """Buy each at its forecast price, sell at 15:15: how many made money after charges, and the rupees."""
    rs = [r for r in rs if r.get("net") is not None]
    if not rs:
        return None
    return {"n": len(rs), "wins": sum(1 for r in rs if r["net"] > 0), "net": round(sum(r["net"] for r in rs), 2),
            "invested": round(sum(r["qty"] * r["price"] for r in rs), 2)}


def open_view(rs):
    first = [r for r in rs if r.get("first_run")]
    if not first:
        return None
    groups = {}
    for gname in ("under", "panel", "market"):
        v = paper([r for r in first if r["group"] == gname])
        if v:
            groups[gname] = v
    return {"made": first[0]["made"], "by_group": groups,
            "rows": [{"symbol": r["symbol"], "group": r["group"], "price": r["price"], "end": r["end"],
                      "qty": r["qty"], "net": r["net"], "p_profit": r["p_profit"]} for r in first
                     if r.get("net") is not None]}


def summarise(grades, notes=()):
    rows_by_day = {g["day"]: g["rows"] for g in grades if g["rows"]}
    rows = [r for d in sorted(rows_by_day) for r in rows_by_day[d]]
    n_days = len(rows_by_day)
    out = {"experiment": EXPERIMENT, "updated_ist": now_ist().strftime("%Y-%m-%d %H:%M"), "days": n_days,
           "forecasts": len(rows), "review_at_days": REVIEW_DAYS, "models": {}, "bands": {}, "by_hour": {},
           "by_group": {}, "calibration": [], "days_log": []}
    if not rows:
        return out
    for m in MODELS:
        mv = model_view(rows_by_day, m)
        mv["verdict"] = "baseline" if m == "coin" else verdict(mv, n_days)
        out["models"][m] = mv
    out["share_up"] = round(_mean(r["up"] for r in rows), 3)
    out["bands"] = {"in50": round(_mean(r["in50"] for r in rows), 3), "in90": round(_mean(r["in90"] for r in rows), 3),
                    "scale_needed_for_90": band_scale_needed(rows),
                    "verdict": ("too early" if n_days < REVIEW_DAYS else
                                "honest" if 0.85 <= _mean(r["in90"] for r in rows) <= 0.95 and
                                0.40 <= _mean(r["in50"] for r in rows) <= 0.60 else "not honest")}
    for key, name in (("hour", "by_hour"), ("group", "by_group")):
        for v in sorted(set(r[key] for r in rows)):
            rs = [r for r in rows if r[key] == v]
            out[name][str(v)] = {"n": len(rs), "coin": round(_mean(r["brier"]["coin"] for r in rs), 4),
                                 "history": round(_mean(r["brier"]["history"] for r in rs), 4),
                                 "same_morning": round(_mean(r["brier"]["same_morning"] for r in rs), 4),
                                 "in90": round(_mean(r["in90"] for r in rs), 3), "share_up": round(
                                     _mean(r["up"] for r in rs), 3)}
    for lo, hi in BUCKETS:
        rs = [r for r in rows if lo <= r["p"]["history"] < hi]
        if rs:
            out["calibration"].append({"from": lo, "to": min(hi, 1.0), "n": len(rs),
                                       "said": round(_mean(r["p"]["history"] for r in rs), 3),
                                       "happened": round(_mean(r["up"] for r in rs), 3)})
    pr = [r for r in rows if r.get("net") is not None and r.get("p_profit") is not None]
    if pr:
        cal = []
        for lo, hi in PROFIT_BUCKETS:
            rs = [r for r in pr if lo <= r["p_profit"] < hi]
            if rs:
                cal.append({"from": lo, "to": min(hi, 1.0), "n": len(rs), "said": round(_mean(r["p_profit"] for r in rs), 3),
                            "happened": round(_mean(1 if r["net"] > 0 else 0 for r in rs), 3)})
        firsts = [r for r in pr if r.get("first_run")]
        out["profit"] = {"forecasts": len(pr), "made_profit": round(_mean(1 if r["net"] > 0 else 0 for r in pr), 3),
                         "said": round(_mean(r["p_profit"] for r in pr), 3), "calibration": cal,
                         "open_run": {g: paper([r for r in firsts if r["group"] == g]) for g in ("under", "panel", "market")
                                      if paper([r for r in firsts if r["group"] == g])}}
    by_note = {}
    for n in notes:
        by_note.setdefault(n["day"], []).append(n)
    for g in sorted(grades, key=lambda g: g["day"], reverse=True):
        rs = g["rows"]
        if not rs:
            continue
        nb = [r for r in rs if r["symbol"] == "NIFTYBEES"]
        misses = [r for r in sorted(rs, key=lambda r: -surprise(r)) if not r["in90"]][:3]
        out["days_log"].append({
            "day": g["day"], "forecasts": len(rs), "files": len(g["files"]), "share_up": round(_mean(r["up"] for r in rs), 3),
            "brier": {m: round(_mean(r["brier"][m] for r in rs), 4) for m in MODELS},
            "in50": round(_mean(r["in50"] for r in rs), 3), "in90": round(_mean(r["in90"] for r in rs), 3),
            "nifty": [{"made": r["made"], "price": r["price"], "end": r["end"], "p": r["p"]["history"]} for r in nb],
            "misses": [{"symbol": r["symbol"], "made": r["made"], "price": r["price"], "end": r["end"],
                        "band90": r["band90"]} for r in misses],
            "open_run": open_view(rs),
            "refused_edited": g.get("refused_edited", []), "notes": by_note.get(g["day"], [])})
    return out


def load_grades():
    out = []
    if not os.path.isdir(OUT):
        return out
    for name in sorted(os.listdir(OUT)):
        p = os.path.join(OUT, name, "grade.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                out.append(json.load(fh))
    return out


def load_notes():
    if not os.path.exists(NOTES):
        return []
    with open(NOTES, encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def pct(x, d=1):
    return "-" if x is None else ("%." + str(d) + "f%%") % (100 * x)


PLAIN = {"coin": "Coin (always 50%)", "history": "Same time of day, last 60 sessions",
         "same_morning": "Same kind of morning"}


def learning_md(s):
    L = ["# What the live forecasts have learned (EXP-18)", "",
         "Written by `python3 tools/live.py learn` from `forward/` (do not edit by hand: add the day's market reason "
         "with `python3 tools/live.py note`). Updated %s IST." % s["updated_ist"], "",
         "## How any agent continues this", "",
         "1. Just after the open (09:20 IST) and every market hour 10:00 to 15:00 IST, Monday to Friday: `cd "
         "~/nse-day-trader && python3 tools/live.py predict --commit && python3 tools/hourly.py`. It does nothing on "
         "holidays or outside market hours.",
         "2. After 15:20 IST: `python3 tools/live.py grade --commit`. It grades every sealed day not graded yet "
         "(also days missed while the Mac was off, up to 55 days back), rebuilds this file, commits and pushes.",
         "3. Every evening after NSE publishes the day's files (about 20:00 IST): `python3 tools/history.py sync && "
         "python3 tools/under100.py daily && python3 tools/grade.py run`, so the next morning forecasts the fresh "
         "Under list.",
         "4. Find the day's main market reason in dated news (NSE, Reuters, Economic Times, GDELT) and add it: "
         "`python3 tools/live.py note --text \"...\" --source URL --commit`.",
         "5. The models, the shares and the 15:15 target are FROZEN until the review at %d graded trading days. Do not "
         "tune them on these days. A change (wider ranges, a market term, other shares) is a NEW experiment "
         "registered in EXPERIMENTS.md first, then tested on new days." % REVIEW_DAYS,
         "6. Never place orders from these forecasts; they are measurements, not advice.", "",
         "## What is forecast", "",
         "Just after the open and each market hour, for NIFTYBEES and BANKBEES (the market), ten large companies (%s) "
         "and the first five shares of the latest Under list: the chance the price at 15:15 IST ends ABOVE the price "
         "now, the range it should land in, and the chance that whole shares for %s bought now and sold at 15:15 make "
         "money after Upstox's intraday charges. Prices: Yahoo 5-minute bars (free, can lag). Three fixed models: %s." % (
             ", ".join(PANEL), inr(POSITION, 0), "; ".join("%s" % PLAIN[m] for m in MODELS)),
         "",
         "A Brier score measures a chance forecast: 0 is perfect, 0.25 is what always saying 50% earns. Lower is "
         "better. Earlier tests (EXP-2) found no skill at calling the direction 15 to 60 minutes ahead, so the "
         "expected result here is also \"no edge\"; the ranges were roughly honest there.", ""]
    L += ["## Scoreboard", ""]
    if not s["forecasts"]:
        L += ["No graded day yet. The first forecasts are sealed during market hours and graded after 15:20.", ""]
    else:
        L += ["%d graded trading day%s, %d forecasts; %s of the 15:15 prices ended above the price at forecast time." % (
            s["days"], "" if s["days"] == 1 else "s", s["forecasts"], pct(s["share_up"])), "",
            "| Model | Brier (lower is better) | Better than the coin per day | t over days | Calls \"up\" right | "
            "Calls \"down\" right | Verdict |", "|---|---|---|---|---|---|---|"]
        for m in MODELS:
            v = s["models"][m]
            L.append("| %s | %.4f | %s | %s | %s | %s | %s |" % (
                PLAIN[m], v["brier"], "-" if m == "coin" else "%+.4f" % v["gain_vs_coin_per_day"],
                "-" if m == "coin" or v["t_over_days"] is None else v["t_over_days"],
                "-" if not v["up_calls"] else "%s of %d" % (pct(v["up_calls_right"], 0), v["up_calls"]),
                "-" if not v["down_calls"] else "%s of %d" % (pct(v["down_calls_right"], 0), v["down_calls"]),
                v["verdict"]))
        b = s["bands"]
        L += ["", "Ranges: %s of 15:15 prices landed inside the middle-half range (should be about 50%%) and %s inside "
              "the 90%% range (should be about 90%%). To hold 90%%, the 90%% ranges would have needed to be %sx as wide "
              "(1.0 = right; measurement only). Verdict: %s." % (pct(b["in50"]), pct(b["in90"]),
                                                                  b["scale_needed_for_90"], b["verdict"]), "",
              "### By hour of the forecast", "", "| Hour | Forecasts | Coin | Same time of day | Same kind of morning | "
              "Inside 90% range | Ended above |", "|---|---|---|---|---|---|---|"]
        for h, v in sorted(s["by_hour"].items(), key=lambda x: int(x[0])):
            L.append("| %s:00 | %d | %.4f | %.4f | %.4f | %s | %s |" % (h, v["n"], v["coin"], v["history"],
                                                                         v["same_morning"], pct(v["in90"]),
                                                                         pct(v["share_up"])))
        L += ["", "### By group", "", "| Group | Forecasts | Coin | Same time of day | Same kind of morning | Inside 90% "
              "range | Ended above |", "|---|---|---|---|---|---|---|"]
        for g, v in sorted(s["by_group"].items()):
            L.append("| %s | %d | %.4f | %.4f | %.4f | %s | %s |" % (g, v["n"], v["coin"], v["history"],
                                                                       v["same_morning"], pct(v["in90"]),
                                                                       pct(v["share_up"])))
        pf = s.get("profit")
        if pf:
            GN = {"under": "Under-list shares", "panel": "Large companies", "market": "Market ETFs"}
            L += ["", "### Would the shares have made money the same day?", "",
                  "Paper check, not a trade: at the day's FIRST run (just after the open), buy whole shares for about "
                  "%s of each, sell at the 15:15 price, after Upstox's intraday charges (slippage not included)." % inr(
                      POSITION, 0), ""]
            for g, v in pf["open_run"].items():
                L.append("- %s: %d of %d buys made money (%s); net %s on %s bought in all." % (
                    GN[g], v["wins"], v["n"], pct(v["wins"] / v["n"], 0), inr(v["net"]), inr(v["invested"])))
            L += ["- Over every forecast (all hours): the forecasts gave %s on average for a profit after charges; %s "
                  "made one." % (pct(pf["said"]), pct(pf["made_profit"])), "",
                  "| Profit chance said | Forecasts | Average said | Actually made money |", "|---|---|---|---|"]
            for c in pf["calibration"]:
                L.append("| %s to %s | %d | %s | %s |" % (pct(c["from"], 0), pct(c["to"], 0), c["n"], pct(c["said"]),
                                                          pct(c["happened"])))
        L += ["", "### Does \"x% chance\" come true x% of the time? (same-time-of-day model)", "",
              "| Chance said | Forecasts | Average said | Actually ended above |", "|---|---|---|---|"]
        for c in s["calibration"]:
            L.append("| %s to %s | %d | %s | %s |" % (pct(c["from"], 0), pct(c["to"], 0), c["n"], pct(c["said"]),
                                                      pct(c["happened"])))
        L += [""]
    L += ["## Day log (newest first)", ""]
    for d in s["days_log"]:
        wd = datetime.date.fromisoformat(d["day"]).strftime("%A")
        L += ["### %s (%s)" % (d["day"], wd), "",
              "- %d forecasts from %d sealed run%s; %s ended above the price at forecast time." % (
                  d["forecasts"], d["files"], "" if d["files"] == 1 else "s", pct(d["share_up"])),
              "- Brier: coin %.4f, same time of day %.4f, same kind of morning %.4f. Inside ranges: middle half %s, "
              "90%% %s." % (d["brier"]["coin"], d["brier"]["history"], d["brier"]["same_morning"], pct(d["in50"]),
                            pct(d["in90"]))]
        if d["nifty"]:
            L.append("- NIFTYBEES: " + "; ".join("at %s %s -> %s at 15:15 (said %s up)" % (
                n["made"], inr(n["price"]), inr(n["end"]), pct(n["p"], 0)) for n in d["nifty"]) + ".")
        ov = d.get("open_run")
        if ov and ov["by_group"].get("under"):
            u = ov["by_group"]["under"]
            L.append("- Under-list shares bought at the %s run and sold at 15:15: %d of %d made money after charges, "
                     "net %s (%s)." % (ov["made"], u["wins"], u["n"], inr(u["net"]), "; ".join(
                         "%s %s" % (r["symbol"], inr(r["net"], sign=True)) for r in ov["rows"] if r["group"] == "under")))
        if d["misses"]:
            L.append("- Outside the 90% range: " + "; ".join("%s from %s at %s to %s (90%% range %s-%s)" % (
                m["symbol"], inr(m["price"]), m["made"], inr(m["end"]), inr(m["band90"][0]), inr(m["band90"][1]))
                for m in d["misses"]) + ".")
        if d["refused_edited"]:
            L.append("- Refused (edited after sealing): %s." % ", ".join(d["refused_edited"]))
        for n in d["notes"]:
            L.append("- Market reason (noted %s): %s%s" % (n["added_ist"], n["text"],
                                                           " (source: %s)" % n["source"] if n.get("source") else ""))
        L.append("")
    L += ["---", "", DISCLAIMER, ""]
    return "\n".join(L)


def learn():
    s = summarise(load_grades(), load_notes())
    os.makedirs(OUT, exist_ok=True)
    write_json(os.path.join(OUT, "learning.json"), s)
    with open(LEARNING, "w", encoding="utf-8") as fh:
        fh.write(learning_md(s))
    return s


def add_note(text, source=None, day=None):
    text = " ".join(str(text or "").split())
    if not text:
        raise NDTError("the note is empty")
    if len(text) > 600:
        raise NDTError("keep the note under 600 characters")
    day = day or now_ist().date().isoformat()
    datetime.date.fromisoformat(day)
    os.makedirs(OUT, exist_ok=True)
    row = {"day": day, "added_ist": now_ist().strftime("%Y-%m-%d %H:%M"), "text": text, "source": source or None}
    with open(NOTES, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
    return row


# ---- git, display -------------------------------------------------------------------------------------------------

def git_commit(paths, message):
    """Commit only `paths`, then push. -> list of plain messages (failures are reported, not raised)."""
    said = []
    rel = [os.path.relpath(p, ROOT) for p in paths if os.path.exists(p)]
    if not rel:
        return ["nothing to commit"]
    try:
        subprocess.run(["git", "add", "--"] + rel, cwd=ROOT, check=True, capture_output=True, timeout=60)
        r = subprocess.run(["git", "commit", "-q", "-m", message, "--"] + rel, cwd=ROOT, capture_output=True,
                           text=True, timeout=60)
        if r.returncode != 0:
            out = (r.stdout + r.stderr).strip()
            return ["not committed: %s" % (out.splitlines()[-1] if out else "git commit failed")]
        said.append("committed: %s" % message)
        r = subprocess.run(["git", "push", "-q"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        said.append("pushed" if r.returncode == 0 else "push failed (commit kept locally): %s" % (
            (r.stderr or "").strip().splitlines()[-1:] or [""])[0][:160])
    except (OSError, subprocess.SubprocessError) as e:
        said.append("git failed: %s" % e)
    return said


def plain_forecast(doc):
    L = ["Forecasts sealed at %s IST for the price at %s (%s)." % (doc["made_ist"][11:16], END_TIME, doc["day"])]
    for p in doc["predictions"]:
        h = p["p"]["history"]
        lean = "leans up" if h >= 0.5 + CALL else "leans down" if h <= 0.5 - CALL else "no lean"
        L.append("  %-11s now %s (%+.1f%% since 09:15, as of %s): %s up by 15:15 (%s; same-kind-of-morning %s); "
                 "likely %s to %s, 90%% range %s to %s%s" % (
                     p["symbol"], inr(p["price"]), 100 * p["move_so_far"], p["price_time"], pct(h, 0), lean,
                     pct(p["p"]["same_morning"], 0), inr(p["band50"][0]), inr(p["band50"][1]), inr(p["band90"][0]),
                     inr(p["band90"][1]), "; profit after charges on %d shares (needs %s): %s" % (
                         p["qty"], inr(p["breakeven"]), pct(p["p_profit"], 0)) if p.get("qty") else ""))
    for x in doc.get("skipped", []):
        L.append("  %-11s skipped: %s" % (x["symbol"], x["why"]))
    L.append("These are measurements under test (EXP-18), not tips: earlier tests found no reliable short-term "
             "direction skill. Not advice; nothing here places an order.")
    return "\n".join(L)


def plain_learning(s):
    if not s.get("forecasts"):
        return "Learning so far: no graded day yet."
    m = s["models"]
    u = ((s.get("days_log") or [{}])[0].get("open_run") or {}).get("by_group", {}).get("under")
    today = (" Latest day: %d of %d Under-list shares bought at the first run made money by 15:15 after charges (net "
             "%s)." % (u["wins"], u["n"], inr(u["net"]))) if u else ""
    return ("Learning so far (%d day%s, %d forecasts): Brier coin %.4f, same time of day %.4f (%s), same kind of "
            "morning %.4f (%s). Inside the 90%% range: %s (should be ~90%%)." % (
                s["days"], "" if s["days"] == 1 else "s", s["forecasts"], m["coin"]["brier"], m["history"]["brier"],
                m["history"]["verdict"], m["same_morning"]["brier"], m["same_morning"]["verdict"],
                pct(s["bands"]["in90"])) + today)


def write_latest(doc=None, s=None):
    old = read_json(LATEST, "live latest", required=False) or {}
    if doc is not None:
        old["forecast"] = doc
    if s is not None:
        old["learning"] = s
    if old:
        write_json(LATEST, old)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("predict")
    p.add_argument("--commit", action="store_true")
    p.add_argument("--force", action="store_true", help="seal again even if this hour already has a file")
    g = sub.add_parser("grade")
    g.add_argument("--commit", action="store_true")
    g.add_argument("--force", action="store_true", help="grade again days that already have a grade")
    sub.add_parser("learn")
    n = sub.add_parser("note")
    n.add_argument("--text", required=True)
    n.add_argument("--source")
    n.add_argument("--day")
    n.add_argument("--commit", action="store_true")
    sub.add_parser("show")
    a = ap.parse_args()
    if a.cmd == "predict":
        doc, msg = predict(force=a.force)
        _say(msg)
        if doc:
            write_latest(doc)
            _say(plain_forecast(doc))
            if a.commit:
                path = os.path.join(day_dir(doc["day"]), "%s.json" % doc["made_ist"][11:16].replace(":", ""))
                for x in git_commit([path], "%s sealed forecasts %s %s IST" % (EXPERIMENT, doc["day"],
                                                                                 doc["made_ist"][11:16])):
                    _say(x)
    elif a.cmd == "grade":
        done = grade(force=a.force)
        _say("graded %d day%s: %s" % (len(done), "" if len(done) == 1 else "s",
                                       ", ".join("%s (%d forecasts%s)" % (g["day"], len(g["rows"]),
                                                                          ", %d refused as edited" %
                                                                          len(g["refused_edited"])
                                                                          if g["refused_edited"] else "")
                                                 for g in done) or "none due"))
        s = learn()
        write_latest(s=s)
        _say(plain_learning(s))
        if a.commit:
            paths = [os.path.join(day_dir(g["day"]), "grade.json") for g in done]
            paths += [os.path.join(OUT, "learning.json"), LEARNING]
            for x in git_commit(paths, "%s graded %s; learning updated" % (
                    EXPERIMENT, ", ".join(g["day"] for g in done) or "nothing new")):
                _say(x)
    elif a.cmd == "learn":
        s = learn()
        write_latest(s=s)
        _say(plain_learning(s))
    elif a.cmd == "note":
        row = add_note(a.text, a.source, a.day)
        s = learn()
        write_latest(s=s)
        _say("noted for %s: %s" % (row["day"], row["text"]))
        if a.commit:
            for x in git_commit([NOTES, os.path.join(OUT, "learning.json"), LEARNING],
                                "%s market note for %s" % (EXPERIMENT, row["day"])):
                _say(x)
    else:
        doc = (read_json(LATEST, "live latest", required=False) or {}).get("forecast")
        if doc:
            _say(plain_forecast(doc))
        s = read_json(os.path.join(OUT, "learning.json"), "learning", required=False)
        _say(plain_learning(s or {}))
    _say(DISCLAIMER)
    return 0


if __name__ == "__main__":
    _boot.run(main)
