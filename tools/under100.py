#!/usr/bin/env python3
"""Under Rs 100 daily list (nse-under100, HANDOFF 10.6): ten funnel shares worth researching today, each with its
reasons, risks, shares for the budget and a suggested stop; every pick is journaled and graded at one week and one
month (tools/grade.py, kind under100). Paper only: Utkarsh decided to watch it for at least 3 months first.

    python3 tools/under100.py daily                # latest close -> data/under100/<date>.json and today.json
    python3 tools/under100.py daily --cap 150 --positions 5 --no-record
    python3 tools/under100.py show
    python3 tools/under100.py daily --cap all      # shares of ANY price: the 500 most traded -> data/allprices/
    python3 tools/under100.py show --cap all

How the ten are chosen (each step names the test behind it):
  1 the funnel (ndt/funnel.py): Rs 20 to the cap, liquid, not locked, no pump, not on GSM/ASM today
  2 out: a double top completed in the last 20 sessions (EXP-15: a reliable warning, -2.3% vs the funnel over 60
    sessions in 2019+)
  3 first: shares where a pattern KEPT by EXP-15 on cheap shares completed in the last 5 sessions (52-week-high
    breakout; cup and handle), ordered by the composite score
  4 then: the highest composite score (EXP-13's M2 signs; on cheap shares EXP-16 did not pass every check, so the
    score is labelled unproven)
Shares for the budget: budget / --positions (default 5: EXP-15 showed Upstox's flat charges cost 3.05% a round trip
on Rs 2,500 positions, 1.64% on Rs 5,000). Suggested stop: two average true ranges (20 sessions) under the close, at
most 10% under it, on a Rs 0.05 tick: for sizing risk only (EXP-15 measured 20/60-session holds without a stop).
Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import math
import os

import _boot  # noqa: F401
from ndt import funnel as FN
from ndt import history as H
from ndt import journal
from ndt import patterns_stock as PS
from ndt import rank as R
from ndt.util import DISCLAIMER, NDTError, data_path, inr, load_config, write_json

OUT_DIR = data_path("under100")
ALL_DIR = data_path("allprices")      # the no-cap list: the 500 most traded shares of any price (EXP-15/16 "all500")
ALL_TOP = 500
NEWS_HOURS = 72
NEWS_PER_PICK = 4
EXP15 = data_path("lab", "stockpatterns.json")
EXP16 = data_path("lab", "rank2.json")
DIST = data_path("lab", "stockpatterns-dist.json")
SOURCE = "NSE bhavcopy (end of day), rules from EXP-15/EXP-16"
TOP = 10
ALL_PATTERN = {
    "high52_breakout": "Shares of any price among the 500 most traded that hit a new 1-year high, 2019 to 2026, held "
                       "about 3 months",
}
EVENT_DAYS = 7             # results / board meetings within a week of the session the list is for get a warning


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def out_dir(cap):
    return OUT_DIR if cap else ALL_DIR


def kept_patterns(cap):
    """Bullish patterns EXP-15 kept on cheap shares for this cap (any horizon); cap None = shares of any price
    (EXP-15 path B, the 500 most traded: only the 52-week-high breakout held)."""
    if not os.path.exists(EXP15):
        return set()
    with open(EXP15, encoding="utf-8") as fh:
        dec = json.load(fh)["decision"].get("A%d" % cap if cap else "B", [])
    return set(r["pattern"] for r in dec if r["kept"] and r["pattern"] in PS.BULLISH)


def composite_today(p, syms, i):
    bench = R.Bench(type("M", (), {"p": p})())
    rows = []
    for sym in syms:
        s = p.series[sym]
        f = R.features(s, s.upto(i), bench)
        if f:
            rows.append((sym, f))
    if not rows:
        return {}
    cols = {f: R.ranks([x[f] for _, x in rows]) for f in R.FEATURES}
    X = [[cols[f][j] if cols[f][j] is not None else 0.0 for f in R.FEATURES] for j in range(len(rows))]
    sc = R.composite(X)
    order = sorted(range(len(rows)), key=lambda j: -sc[j])
    n = len(rows)
    return {rows[j][0]: {"score": sc[j], "rank": pos + 1, "of": n, "percentile": 1 - pos / float(n)}
            for pos, j in enumerate(order)}


PLAIN_PATTERN = {
    "high52_breakout": ("Closed at its highest price in a year %s.",
                        "Cheap shares (Rs 20-%g) that hit a new 1-year high, 2019 to 2026, held about 3 months"),
    "cup_handle": ("Broke out of a 'cup and handle' shape %s (a slow rounded dip, a short pause, then a jump).",
                   "Cheap shares (Rs 20-%g) after a cup-and-handle breakout, 2019 to 2026, held about 3 months"),
}


_UNI = None


def _universe_name(sym):
    """Company name from data/universe.json (NSE EQUITY_L names), for shares outside NSE's index lists."""
    global _UNI
    if _UNI is None:
        try:
            with open(data_path("universe.json"), encoding="utf-8") as fh:
                _UNI = {r["symbol"]: r.get("name") for r in json.load(fh).get("rows", [])}
        except (OSError, ValueError):
            _UNI = {}
    return _UNI.get(sym)


def _ago(n):
    return "today" if n == 0 else "yesterday" if n == 1 else "%d trading days ago" % n


def event_risks(symbol, cal, day):
    """(events, plain warnings) for results or board meetings within EVENT_DAYS of the session after `day` (the
    session the list is for), from NSE's event calendar (ndt/events.py). A warning only: no pick is dropped for it."""
    from ndt import events as EV
    import grade as G
    start = G.next_sessions(datetime.date.fromisoformat(day), 1)[-1]
    evs = EV.due(cal, symbol, start, EVENT_DAYS)
    return evs, [EV.warning(e, start, absolute=True) for e in evs]


def plain(r, dist, exp16, names, day, cap=FN.CAP, cal=None):
    """Fields in plain words for the dashboard (the technical fields stay alongside)."""
    meta = names.get(r["symbol"], {})
    r["name"] = meta.get("company") or _universe_name(r["symbol"]) or r["symbol"]
    r["industry"] = meta.get("industry")
    why = [PLAIN_PATTERN[n][0] % _ago(ago) for n, ago in r["patterns"] if n in PLAIN_PATTERN]
    why.append("Its price trend scores %s out of %s among the %sshares checked today (steady rise, calmer swings)."
               % (r["composite_rank"], r["composite_of"], "cheap " if cap else ""))
    r["plain_why"] = why
    rec = None
    for n, _ in r["patterns"]:
        x = ((dist.get(n) or {}).get("60") or {}).get("held")
        if x:
            rec = {"kind": "pattern", "what": PLAIN_PATTERN[n][1] % cap if cap else ALL_PATTERN.get(n, n),
                   "count": x["events"],
                   "made_money": x["positive_share"], "typical": x["return_median"], "bad_case": x["return_p10"],
                   "worst": x["return_worst"], "best": x["return_best"]}
            break
    if rec is None and not cap and exp16 and (exp16.get("fallback_all500") or {}).get("R1"):
        pf = exp16["fallback_all500"]["R1"]["portfolio_held"]
        rec = {"kind": "score", "what": "A 5-share list rebuilt every month from this trend score alone, the 500 most "
                                        "traded shares of any price, 2019 to 2026 (EXP-16 all-shares check)",
               "per_year": pf.get("cagr"), "worst_fall": pf.get("max_dd"), "nifty_per_year": pf.get("bench_cagr"),
               "nifty_worst_fall": pf.get("bench_max_dd")}
    if rec is None and cap and exp16 and (exp16.get("held") or {}).get("R1"):
        pf = exp16["held"]["R1"]["portfolio"]
        rec = {"kind": "score", "what": "A 5-share list rebuilt every month from this trend score alone, 2019 to 2026, "
                                        "after Upstox charges (tested on Rs 20-100 shares)",
               "per_year": pf.get("cagr"), "worst_fall": pf.get("max_dd"), "nifty_per_year": pf.get("bench_cagr"),
               "nifty_worst_fall": pf.get("bench_max_dd")}
    r["record"] = rec
    risks = []
    if r["close"] < 50:
        risks.append("Very cheap share: its price jumps around more, and big players can push it more easily.")
    if r["median_value_cr"] < 5:
        risks.append("Not much trading (about Rs %.1f crore a day): it can be hard to sell quickly at a fair price."
                     % r["median_value_cr"])
    if r["change_6m"] > 0.8:
        risks.append("Already up %.0f%% in 6 months: shares that ran this far often fall back hard." % (
            100 * r["change_6m"]))
    risks.append("A stop-loss is not guaranteed: the price can open far below it.")
    if not r.get("shares"):
        risks.insert(0, "One share costs %s, more than the %s set aside per position: it needs a bigger budget "
                        "slot." % (inr(r["close"]), inr(r.get("per_position") or 0, 0)))
    if cal is not None:
        r["events"], warn = event_risks(r["symbol"], cal, day)
        risks = warn + risks                              # the dated warning first: DHANBANK fell 13% on results day
    r["plain_risks"] = risks
    try:
        import grade as G
        d0 = datetime.date.fromisoformat(day)
        r["check_dates"] = [G.next_sessions(d0, 5)[-1].isoformat(), G.next_sessions(d0, 20)[-1].isoformat()]
    except Exception:
        r["check_dates"] = None


def stop_for(s, k):
    """Two average true ranges (20 sessions) under the close, never more than 10% under it, on a Rs 0.05 tick."""
    tr = []
    for j in range(max(1, k - 19), k + 1):
        pc = s.c[j - 1]
        tr.append(max(s.h[j] - s.l[j], abs(s.h[j] - pc), abs(s.l[j] - pc)) / s.mult(k))
    atr = sum(tr) / len(tr) if tr else 0.0
    stop = max(s.raw[k] - 2 * atr, s.raw[k] * 0.90)
    return math.floor(stop / 0.05 + 1e-9) * 0.05


def attach_news(picks, fetch=None):
    """The latest news for each pick (NSE filings, Google News naming the company, Upstox news with a token), with
    each headline's keyword tone (+1 per good-sounding word, -1 per bad one). Context only: the ranking does not use
    news until a pre-registered test shows it helps. -> errors."""
    import news as N
    got, errors = (fetch or N.recent_for)([r["symbol"] for r in picks], NEWS_HOURS)
    for r in picks:
        items = got.get(r["symbol"], [])
        r["news"] = [{"time": it["time"].strftime("%Y-%m-%d %H:%M") if it.get("time") else None,
                      "source": it.get("source"), "kind": it.get("kind"), "title": (it.get("title") or "")[:220],
                      "link": it.get("link"), "tags": it.get("tags") or [], "tone": N.tone(it.get("title")),
                      "important": bool(it.get("important"))} for it in items[:NEWS_PER_PICK]]
        r["news_count"] = len(items)
    return errors


def daily(cap, positions, budget, record=True, lists=None, news=None):
    """The day's list. cap: the Rs cap of the cheap-share funnel, or None for shares of any price (the 500 most
    traded). news: attach each pick's latest news (default: only for the any-price list)."""
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    i = len(p.dates) - 1
    day = p.dates[i].isoformat()
    members = FN.members(p, i, FN.FLOOR, cap or 1e12)
    if not cap:
        members = members[:ALL_TOP]                       # sorted by median traded value: the tested all500 group
    guards = FN.live_guards([s for s, _ in members], lists) if lists else {}
    keep = kept_patterns(cap)
    dist = {}
    if os.path.exists(DIST):
        with open(DIST, encoding="utf-8") as fh:
            dist = json.load(fh)["dist"].get("cheap%d" % cap if cap else "all500", {})
    exp16 = None
    if os.path.exists(EXP16):
        with open(EXP16, encoding="utf-8") as fh:
            exp16 = json.load(fh)
    syms = [s for s, _ in members if not guards.get(s)]
    try:
        from ndt import drivers
        names = drivers.industries()
    except NDTError:
        names = {}
    try:
        from ndt import events as EV
        cal = EV.calendar()
    except Exception as e:                                # the list is still built; it says the dates were not checked
        cal = {"by_symbol": {}, "error": "NSE event calendar not read: %s" % str(e)[:160]}
    comp = composite_today(p, syms, i)
    rows = []
    for sym, facts in members:
        if guards.get(sym):
            continue
        s = p.series[sym]
        k = s.upto(i)
        if s.day[k] != i:
            continue
        A = PS.Arr(s)
        recent, warn = [], []
        for kk in range(max(2, k - 19), k + 1):
            for name in PS.fired(A, kk, tuple(keep) + ("double_top",)):
                if name == "double_top":
                    warn.append(k - kk)
                elif k - kk < 5:
                    recent.append((name, k - kk))
        if warn:
            continue
        best = {}
        for name, ago in recent:
            best[name] = min(ago, best.get(name, ago))
        recent = sorted(best.items(), key=lambda x: x[1])
        c = comp.get(sym, {})
        rows.append({"symbol": sym, "close": s.raw[k], "median_value_cr": facts["median_value"] / 1e7,
                     "change_6m": facts["rise_6m"], "patterns": recent, "composite_pct": c.get("percentile"),
                     "composite_rank": c.get("rank"), "composite_of": c.get("of"),
                     "stop": stop_for(s, k)})
    with_pat = sorted([r for r in rows if r["patterns"]], key=lambda r: -(r["composite_pct"] or 0))
    rest = sorted([r for r in rows if not r["patterns"]], key=lambda r: -(r["composite_pct"] or 0))
    picks = (with_pat + rest)[:TOP]
    per = budget / float(positions)
    for r in picks:
        r["shares"] = int(per // r["close"]) if r["close"] else 0
        r["per_position"] = per
        r["risk_to_stop_rs"] = round(r["shares"] * (r["close"] - r["stop"]), 2)
        why = []
        for name, ago in r["patterns"]:
            rec = ((dist.get(name) or {}).get("60") or {}).get("held") or {}
            why.append("%s %d session(s) ago (EXP-15 kept; since 2019 beat the funnel %s of the time over 60 "
                       "sessions, worst %s)" % (name, ago, "%.0f%%" % (100 * rec["beat_universe"]) if rec else "n/a",
                                                "%+.0f%%" % (100 * rec["return_worst"]) if rec else "n/a"))
        why.append("composite score ranks %s of %s funnel shares (unproven on cheap shares: EXP-16 %s)" % (
            r["composite_rank"], r["composite_of"], "failed" if exp16 and not exp16.get("passes_on_cheap") else
            "not run" if not exp16 else "passed"))
        r["why"] = why
        risks = []
        if r["close"] < 50:
            risks.append("under Rs 50: swings harder, operator risk")
        if r["median_value_cr"] < 5:
            risks.append("thin trading (Rs %.1f cr a day)" % r["median_value_cr"])
        if r["change_6m"] > 0.8:
            risks.append("up %.0f%% in 6 months: late-stage runs reverse hard" % (100 * r["change_6m"]))
        risks.append("a stop is not guaranteed: gaps and circuit locks can skip it")
        r["risks"] = risks
        plain(r, dist, exp16, names, day, cap, cal)
        for e in r.get("events", []):
            r["risks"].insert(0, "%s due %s (NSE event calendar)" % ("results" if e["results"] else "board meeting",
                                                                  e["date"]))
    news_errors = attach_news(picks) if (news if news is not None else not cap) else None
    doc = {"as_of": day, "cap": cap, "positions": positions, "budget": budget, "per_position": per,
           "universe": "Rs %g-%g funnel" % (FN.FLOOR, cap) if cap else "the %d most traded shares, any price from Rs %g"
           % (ALL_TOP, FN.FLOOR), "news_errors": news_errors,
           "funnel_size": len(members), "dropped_by_surveillance": [s for s, g in guards.items() if g],
           "kept_patterns": sorted(keep), "picks": picks, "source": SOURCE,
           "events_checked": cal.get("fetched_ist"), "events_error": cal.get("error"),
           "paper_only": "watch for at least 3 months before using money (HANDOFF 10.6)"}
    d = out_dir(cap)
    os.makedirs(d, exist_ok=True)
    write_json(os.path.join(d, "%s.json" % day), doc)
    write_json(os.path.join(d, "today.json"), doc)
    if record:
        record_picks(doc)
    return doc


def record_picks(doc):
    """Journal a day's list for grading (tools/grade.py, kind under100); a list recorded twice adds nothing.
    Also used by tools/cloud.py pull for lists the GitHub cloud built while the Mac was off."""
    cap, day = doc["cap"], doc["as_of"]
    for r in doc["picks"]:
        journal.record_suggestion("under100" if cap else "allprices", r["symbol"], "%s: %s" % (
            "Under Rs %g" % cap if cap else "All prices", ", ".join(n for n, _ in r["patterns"]) or "composite score"),
            {"close_date": day, "price": r["close"], "cap": cap, "setups": [n for n, _ in r["patterns"]] or ["composite"],
             "stop": r["stop"], "shares": r["shares"], "composite_pct": r["composite_pct"]}, SOURCE, day)


def _print(doc):
    _say("%s at the close of %s: funnel %d shares; budget %s in %d positions of %s; kept patterns: %s" % (
        "Under Rs %g" % doc["cap"] if doc["cap"] else "All prices (%s)" % doc.get("universe"), doc["as_of"],
        doc["funnel_size"], inr(doc["budget"]), doc["positions"], inr(doc["per_position"]),
        ", ".join(doc["kept_patterns"]) or "none (run tools/stockpatterns.py run)"))
    for n, r in enumerate(doc["picks"], 1):
        _say("%2d. %-12s close %s  %d shares  stop %s (risk %s)" % (n, r["symbol"], inr(r["close"]), r["shares"],
                                                                     inr(r["stop"]), inr(r["risk_to_stop_rs"])))
        for w in r["why"]:
            _say("      why: %s" % w)
        for x in r["risks"]:
            _say("      risk: %s" % x)
        for x in r.get("news") or []:
            _say("      news %s (%s, tone %+d): %s" % (x["time"], x["source"], x["tone"], x["title"][:120]))
    _say("Research list, paper only (%s). Not advice. %s" % (doc["paper_only"], DISCLAIMER))


def cmd_daily(a):
    cfg = load_config()
    cap = None if str(a.cap).lower() == "all" else float(a.cap or cfg.get("funnel_max_price") or FN.CAP)
    budget = float(a.budget or cfg.get("budget") or 25000)
    lists = None
    try:
        from ndt import surveillance
        lists = surveillance.load()
    except NDTError as e:
        _say("note: NSE surveillance lists not read (%s): GSM/ASM not checked" % e)
    doc = daily(cap, a.positions, budget, record=not a.no_record, lists=lists)
    _print(doc)
    return 0


def cmd_show(a):
    path = os.path.join(out_dir(None if str(a.cap).lower() == "all" else 1), "today.json")
    if not os.path.exists(path):
        raise NDTError("run tools/under100.py daily first")
    with open(path, encoding="utf-8") as fh:
        _print(json.load(fh))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("daily")
    q.add_argument("--cap", help="the price cap in rupees, or 'all' for shares of any price (the 500 most traded)")
    q.add_argument("--positions", type=int, default=5)
    q.add_argument("--budget", type=float)
    q.add_argument("--no-record", action="store_true")
    sh = sub.add_parser("show")
    sh.add_argument("--cap", help="'all' shows the any-price list")
    a = ap.parse_args()
    return {"daily": cmd_daily, "show": cmd_show}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
