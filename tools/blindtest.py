#!/usr/bin/env python3
"""Blind test (nse-blindtest): predict a past session from what was known at a cutoff, seal it, then check it.

    python3 tools/blindtest.py predict --date 2026-10-23 --at 10:00     # -> data/blindtest/2026-10-23-1000.json
    git add data/blindtest && git commit -m "sealed predictions"          # (data/ is ignored: use -f) proves the order
    python3 tools/blindtest.py check --date 2026-10-23 --at 10:00       # -> ...-1000-check.json and a report

predict uses ONLY what existed at the cutoff:
  liquidity  NSE's official bhavcopy of the PREVIOUS session (sec_bhavdata_full_DDMMYYYY.csv): close >= Rs 50 and
             turnover >= Rs 5 crore, series EQ (the scanner's own filter uses the day's full volume, which a
             cutoff must not see)
  lists      NSE's sec_list / ASM / GSM (GSM and non-EQ left out; ASM lists dated that morning)
  scan       stage 1: Yahoo spark 5-minute closes, bars CLOSED by the cutoff; stage 2: each candidate's 5-minute
             bars closed by the cutoff, the live entry rule (tools/entry.py evaluate)
  plan       tools/exit.py compute: or-mid stop, 2R target, tick rounding; flat by config flat_by
  forecast   the Time Machine (tools/timemachine.py functions) on sessions strictly BEFORE the day: chances of
             target first / stop first / neither, chance of being above the entry at flat_by, and the price at
             flat_by (median, 25-75% and 5-95% bands); the history of the same rule; the evidence verdict
  news       NSE filings, Google News and publisher RSS with a publish time at or before the cutoff only
Every input is cut by one function (bars must have CLOSED by the cutoff), and the file stores the latest data
time each input used. The JSON carries a sha256 of its own content; check refuses a file that was edited.

check reads the whole session afterwards: the same plan graded by tools/grade.py's rule (target, stop or
flat, after charges and slippage), the price at flat_by against the forecast bands, the official close, a
Brier score for the three outcomes against a baseline that always predicts the backtest's base rates, and
the money at the max-loss size. A small sample decides nothing; it shows whether the forecasts are honest.
"""

import argparse
import csv
import datetime
import hashlib
import io
import json
import os
import sys

import _boot  # noqa: F401
from ndt import bars as B
from ndt import net, yahoo
from ndt.clock import OPEN, clock12, hm, now_ist, parse_hhmm, prev_trading_day, session
from ndt.instruments import universe
from ndt.util import DISCLAIMER, NDTError, data_path, inr, load_config, read_json, write_json

import entry as EN
import exit as EX
import grade as G
import news as NW
import scan as SC
import timemachine as TM

OUT = data_path("blindtest")
BHAV = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_%s.csv"
MIN_PRICE, MIN_TURNOVER = 50.0, 5e7
BASE_RATES = {"target": 0.191, "stop": 0.496, "flat": 0.313}     # the ORB backtest (data/backtest/orb.json, 2026-10-24)


def upto(bars, cutoff):
    """THE cut: only bars that had CLOSED by the cutoff."""
    return [b for b in bars if b.get("end", b["t"] + datetime.timedelta(minutes=5)) <= cutoff]


def bhavcopy(day):
    """{SYMBOL: {close, turnover}} for series EQ on `day` (NSE's official file)."""
    raw = net.nse().archive(BHAV % day.strftime("%d%m%Y")).decode("utf-8", "replace")
    out = {}
    for r in csv.DictReader(io.StringIO(raw)):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        if r.get("SERIES") != "EQ":
            continue
        try:
            out[r["SYMBOL"]] = {"close": float(r["CLOSE_PRICE"]), "turnover": float(r["TURNOVER_LACS"]) * 1e5}
        except (KeyError, ValueError):
            continue
    return out


def news_before(sym, name, cutoff, names):
    """Filings and headlines published at or before the cutoff."""
    items = []
    try:
        for it in NW.nse_announcements(sym, 3):
            if it["time"] and it["time"] <= cutoff:
                items.append(it)
    except NDTError:
        pass
    keep = NW.headline_filter(sym, name, names)
    try:
        for it in NW.google_news(sym, name, 72, keep):
            if it["time"] and it["time"] <= cutoff:
                items.append(it)
    except NDTError:
        pass
    items = NW.dedupe(NW.tag(items))
    return [{"time": i["time"].strftime("%Y-%m-%d %H:%M"), "source": i["source"], "kind": i["kind"],
             "title": i["title"][:200], "tags": i.get("tags"), "important": i.get("important")}
            for i in sorted(items, key=lambda i: i["time"], reverse=True)[:12]]


def forecast(sym, day, cutoff, closed_today, trig, orr, tick, cfg, replays=10000, seed=19):
    """Plan + Time Machine numbers from data known at the cutoff."""
    plan = EX.compute(trig["price"], tick, "or_mid", None, "r", 2.0, orr["high"], orr["low"])
    flat = parse_hhmm(cfg.get("flat_by") or "15:05", "flat_by")
    last = (flat.hour * 60 + flat.minute - (OPEN.hour * 60 + OPEN.minute)) // 5 - 1
    k = trig["bar_index"]
    raw = yahoo.chart(sym, "60d", "5m")["bars"]
    sessions, _ = B.full_sessions(raw, day, last)                 # strictly before the day
    if len(sessions) < TM.MIN_SESSIONS:
        raise NDTError("only %d complete past sessions" % len(sessions))
    pool = TM.build_pool(sessions, last)
    mc = TM.simulate(pool, plan["entry"], plan["stop"], plan["target"], k, last, replays, seed, 2)
    mc["pool_sessions"] = len(sessions)
    p = {"entry": plan["entry"], "stop": plan["stop"], "target": plan["target"], "setup": "orb", "or_minutes": 15,
         "stop_rule": "or_mid", "target_r": 2.0}
    nv = TM.net_view(mc, p, cfg, tick)
    entry_day = {b["slot"]: b for b in closed_today}             # only bars closed by the cutoff
    rule = TM.resolve_rule(p, entry_day, tick)
    hist = TM.history_replay(sessions, rule, last, tick) if rule else {"triggered": 0}
    ev = TM.evidence_view(mc, nv, hist)
    band = mc["bands"][-1]                                       # 5, 25, 50, 75, 95 % at flat_by
    return {"plan": plan, "flat_by": hm(flat), "p_target": mc["p_target"], "p_stop": mc["p_stop"],
            "p_neither": mc["p_neither"], "p_green": mc["p_green"], "median": mc["median_close"],
            "p5": mc["p5_close"], "p95": mc["p95_close"], "p25": band[1], "p75": band[3],
            "break_even_share": (nv or {}).get("break_even_share"), "qty": (nv or {}).get("qty"),
            "verdict": TM.verdict(mc, nv, clock12(flat), ev), "evidence_enough": ev.get("enough"),
            "history": {k2: hist.get(k2) for k2 in ("sessions", "triggered", "target", "stop", "close", "avg_R")},
            "pool": "%d sessions %s to %s" % (len(sessions), sessions[0][0], sessions[-1][0])}


def canonical(doc):
    return json.dumps({k: v for k, v in doc.items() if k != "sha256"}, sort_keys=True, default=str).encode()


def path_for(day, at, check=False):
    return os.path.join(OUT, "%s-%s%s.json" % (day.isoformat(), at.strftime("%H%M"), "-check" if check else ""))


def cmd_predict(a):
    cfg = load_config()
    day = datetime.date.fromisoformat(a.date)
    at = parse_hhmm(a.at, "--at")
    cutoff = datetime.datetime.combine(day, at)
    s = session(day)
    if not s or s["kind"] != "regular":
        raise NDTError("%s is not a regular NSE session" % day)
    if cutoff.time() < datetime.time(9, 35):
        raise NDTError("--at must be 09:35 or later (the first bar after the range closes at 09:35)")
    if os.path.exists(path_for(day, at)) and not a.force:
        raise NDTError("%s exists: a sealed prediction is never overwritten (use --force only before checking)"
                       % os.path.relpath(path_for(day, at)))
    prev = prev_trading_day(day)
    u = universe()
    bhav = bhavcopy(prev)
    liquid = sorted((sym for sym, r in bhav.items() if sym in u and r["close"] >= MIN_PRICE and
                     r["turnover"] >= MIN_TURNOVER), key=lambda x: -bhav[x]["turnover"])
    liquid, left, asm, surv_warn, _ = SC.surveillance_gate(liquid, cfg, day)
    print("Blind prediction for %s at %s IST: %d liquid stocks (by %s's bhavcopy)..." % (
        day, at.strftime("%H:%M"), len(liquid), prev), file=sys.stderr)
    data, failed = SC.fetch_spark(liquid, B.yahoo_range(day)[1], "5m", quiet=True)
    cands = []
    for sym in liquid:
        sp = data.get(sym)
        if not sp:
            continue
        bars = upto(SC.stage1_bars(sp, day, cutoff), cutoff)
        if SC.usable(bars, day, cutoff, 3) and SC.orb_candidate(bars, 3):
            cands.append(sym)
    cands = cands[:a.max_confirm]
    print("  %d stage-1 candidates; checking real highs and lows..." % len(cands), file=sys.stderr)
    preds, latest = [], None
    names = {NW.short_name(r.get("name"), k) for k, r in u.items()}
    for sym in cands:
        try:
            raw = yahoo.chart(sym, B.yahoo_range(day)[1], "5m")["bars"]
        except NDTError as e:
            failed[sym] = str(e)
            continue
        closed, _ = B.session_slice(raw, day, "5m", cutoff)
        closed = upto(closed, cutoff)
        doc = {"symbol": sym, "source": "yahoo", "bars": closed, "forming": None, "notes": [], "prev_close": None,
               "data_time": None}
        res = EN.evaluate(doc, cutoff, setup="orb", or_minutes=15, interval="5m", cfg=cfg)
        if res["status"] != "triggered":
            continue
        tick = float(u[sym]["tick"])
        try:
            fc = forecast(sym, day, cutoff, closed, res["trigger"], res["opening_range"], tick, cfg)
        except NDTError as e:
            failed[sym] = "forecast: %s" % e
            continue
        last_bar = max(b["end"] for b in closed)
        latest = max(latest, last_bar) if latest else last_bar
        preds.append({"symbol": sym, "name": u[sym].get("name"), "asm": asm.get(sym), "fno": u[sym].get("fno"),
                      "prev_close": bhav[sym]["close"], "prev_turnover_cr": round(bhav[sym]["turnover"] / 1e7, 2),
                      "trigger": res["trigger"], "opening_range": res["opening_range"], "last_bar_used": str(last_bar),
                      "forecast": fc, "news_before_cutoff": news_before(sym, u[sym].get("name"), cutoff, names)})
        print("  %s triggered %s at %.2f" % (sym, res["trigger"]["time"], res["trigger"]["price"]), file=sys.stderr)
    doc = {"kind": "blind prediction", "day": day.isoformat(), "cutoff_ist": cutoff.strftime("%Y-%m-%d %H:%M"),
           "created_real_ist": now_ist().strftime("%Y-%m-%d %H:%M:%S"), "previous_session": prev.isoformat(),
           "rule": "orb trigger by the cutoff; or-mid stop, 2R, flat by %s" % (cfg.get("flat_by") or "15:05"),
           "inputs": {"liquidity": BHAV % prev.strftime("%d%m%Y"), "liquid_stocks": len(liquid),
                      "left_out": {k: len(v) for k, v in left.items()}, "stage1_candidates": len(cands),
                      "latest_bar_end_used": str(latest) if latest else None, "surveillance_notes": surv_warn},
           "failed": failed, "predictions": preds}
    doc["sha256"] = hashlib.sha256(canonical(doc)).hexdigest()
    write_json(path_for(day, at), doc)
    print_predictions(doc)
    print("\nSealed %s (sha256 %s). Commit it before running check." % (os.path.relpath(path_for(day, at)),
                                                                       doc["sha256"][:16]))
    return 0


def print_predictions(doc):
    print("Blind predictions for %s, made only from data up to %s IST (latest bar used ended %s):" % (
        doc["day"], doc["cutoff_ist"][11:], (doc["inputs"]["latest_bar_end_used"] or "-")[11:16]))
    for p in doc["predictions"]:
        f, t = p["forecast"], p["trigger"]
        print("  %-11s trigger %s at %.2f | stop %.2f target %.2f | target first %4.1f%%, stop first %4.1f%%, neither "
              "%4.1f%% | at %s: median %.2f (50%%: %.2f-%.2f, 90%%: %.2f-%.2f) | news before: %d" % (
                  p["symbol"], t["time"], t["price"], f["plan"]["stop"], f["plan"]["target"], 100 * f["p_target"],
                  100 * f["p_stop"], 100 * f["p_neither"], f["flat_by"], f["median"], f["p25"], f["p75"], f["p5"],
                  f["p95"], len(p["news_before_cutoff"])))
    if not doc["predictions"]:
        print("  no stock triggered by the cutoff")


def cmd_check(a):
    cfg = load_config()
    day = datetime.date.fromisoformat(a.date)
    at = parse_hhmm(a.at, "--at")
    doc = read_json(path_for(day, at), "sealed prediction (run predict first)")
    if hashlib.sha256(canonical(doc)).hexdigest() != doc.get("sha256"):
        raise NDTError("the sealed prediction was edited after sealing (sha256 does not match): no check")
    s = session(day)
    if now_ist() < datetime.datetime.combine(day, s["close"]) + datetime.timedelta(minutes=15):
        raise NDTError("the session has not finished: check after %s 15:45 IST" % day)
    u = universe()
    rows = []
    for p in doc["predictions"]:
        sym, f, t = p["symbol"], p["forecast"], p["trigger"]
        raw = yahoo.chart(sym, B.yahoo_range(day)[1], "5m")["bars"]
        closed, _ = B.session_slice(raw, day, "5m", datetime.datetime.combine(day, s["close"]))
        st = {"date": day, "entry": t["price"], "trigger_end": parse_hhmm(t["close_time"]),
              "or_high": p["opening_range"]["high"], "or_low": p["opening_range"]["low"], "interval": "5m"}
        m, why = G.grade_intraday(st, closed, float(u[sym]["tick"]), cfg)
        fb = parse_hhmm(f["flat_by"])
        at_flat = next((b["c"] for b in closed if b["end"].time() == fb), None)
        daily = {b["t"].date(): b for b in yahoo.chart(sym, "1mo", "1d")["bars"]}
        close = daily.get(day, {}).get("c")
        outcome = (m or {}).get("outcome")
        probs = {"target": f["p_target"], "stop": f["p_stop"], "flat": f["p_neither"]}
        brier = sum((probs[c] - (1.0 if outcome == c else 0.0)) ** 2 for c in probs) if outcome in probs else None
        base = sum((BASE_RATES[c] - (1.0 if outcome == c else 0.0)) ** 2 for c in probs) if outcome in probs else None
        rows.append({"symbol": sym, "outcome": outcome, "exit_price": (m or {}).get("exit_price"),
                     "exit_time": (m or {}).get("exit_time"), "pnl_net": (m or {}).get("pnl_net"),
                     "r_net": (m or {}).get("r_net"), "price_at_flat": at_flat, "official_close": close,
                     "in_50": at_flat is not None and f["p25"] <= at_flat <= f["p75"],
                     "in_90": at_flat is not None and f["p5"] <= at_flat <= f["p95"],
                     "median_error_pct": round(100 * (at_flat / f["median"] - 1), 3) if at_flat else None,
                     "green_at_flat": at_flat is not None and at_flat > t["price"], "p_green": f["p_green"],
                     "probs": probs, "brier": round(brier, 4) if brier is not None else None,
                     "brier_base": round(base, 4) if base is not None else None, "why_ungraded": why})
    n = len([r for r in rows if r["outcome"]])
    summ = {"n": n,
            "outcomes": {c: sum(1 for r in rows if r["outcome"] == c) for c in ("target", "stop", "flat")},
            "predicted_mean": {c: round(sum(r["probs"][c] for r in rows) / len(rows), 3) for c in BASE_RATES} if rows else {},
            "in_50_share": round(sum(1 for r in rows if r["in_50"]) / float(len(rows)), 3) if rows else None,
            "in_90_share": round(sum(1 for r in rows if r["in_90"]) / float(len(rows)), 3) if rows else None,
            "brier": round(sum(r["brier"] for r in rows if r["brier"] is not None) / n, 4) if n else None,
            "brier_base": round(sum(r["brier_base"] for r in rows if r["brier_base"] is not None) / n, 4) if n else None,
            "pnl_net": round(sum(r["pnl_net"] or 0 for r in rows), 2),
            "avg_r_net": round(sum(r["r_net"] or 0 for r in rows) / n, 3) if n else None}
    out = {"kind": "blind check", "prediction_sha256": doc["sha256"], "checked_real_ist": now_ist().strftime("%Y-%m-%d %H:%M"),
           "day": doc["day"], "cutoff_ist": doc["cutoff_ist"], "rows": rows, "summary": summ}
    write_json(path_for(day, at, check=True), out)
    print("Blind check of %s (predicted from data up to %s IST; sealed sha256 %s, verified):" % (
        doc["day"], doc["cutoff_ist"][11:], doc["sha256"][:16]))
    for r, p in zip(rows, doc["predictions"]):
        f = p["forecast"]
        print("  %-11s predicted target/stop/neither %2.0f/%2.0f/%2.0f%% -> %-6s %s %s | at %s: %s vs median %.2f "
              "(%s) | close %s | %s" % (
                  r["symbol"], 100 * f["p_target"], 100 * f["p_stop"], 100 * f["p_neither"], (r["outcome"] or "n/a").upper(),
                  "at %.2f %s" % (r["exit_price"], r["exit_time"]) if r["exit_price"] else "", "",
                  f["flat_by"], ("%.2f" % r["price_at_flat"]) if r["price_at_flat"] else "n/a", f["median"],
                  "inside 50% band" if r["in_50"] else "inside 90% band" if r["in_90"] else "OUTSIDE 90% band",
                  ("%.2f" % r["official_close"]) if r["official_close"] else "n/a",
                  ("%s net (%+.2fR)" % (inr(r["pnl_net"], sign=True), r["r_net"])) if r["pnl_net"] is not None else "-"))
    o = summ
    if n:
        print("\nOutcomes: target %d, stop %d, flat %d of %d. Forecast average: target %.0f%%, stop %.0f%%, neither %.0f%%."
              % (o["outcomes"]["target"], o["outcomes"]["stop"], o["outcomes"]["flat"], n,
                 100 * o["predicted_mean"]["target"], 100 * o["predicted_mean"]["stop"], 100 * o["predicted_mean"]["flat"]))
        print("Price bands: %d of %d inside the 50%% band (expected about half), %d inside the 90%% band (expected "
              "about 9 in 10)." % (round(o["in_50_share"] * len(rows)), len(rows), round(o["in_90_share"] * len(rows))))
        print("Brier score %.3f vs %.3f for always predicting the backtest's base rates (lower is better)." % (
            o["brier"], o["brier_base"]))
        print("Money at your max-loss size: %s in all, %+.2fR a trade after charges and slippage." % (
            inr(o["pnl_net"], sign=True), o["avg_r_net"]))
    print("%d trades decide nothing on their own; the daily grades (tools/grade.py) build the real record. %s" % (
        n, DISCLAIMER))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    for name in ("predict", "check"):
        p = sub.add_parser(name)
        p.add_argument("--date", required=True)
        p.add_argument("--at", default="10:00")
        if name == "predict":
            p.add_argument("--max-confirm", type=int, default=200)
            p.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    return {"predict": cmd_predict, "check": cmd_check}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
