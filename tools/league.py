#!/usr/bin/env python3
"""EXP-23: the profit league. A measurement layer on top of the already-sealed, already-frozen EXP-18
(forward/<date>/grade.json) and EXP-20b (forward-kronos/<date>/grade.json) forecasts. It changes neither model and
places no order: it only replays each model's OWN calls (p >= CALL_AT) as the existing Rs 5,000 whole-share paper
buy (already priced and charged in every graded row's "net"), tracks a separate paper account per model, and ranks
them. "Harsh punishment" is Kahneman & Tversky's loss-aversion coefficient (Econometrica 1979, 2.25), applied to a
day's net loss in the SCOREKEEPING only -- it is not a bigger real loss and nothing here executes a trade.

    python3 tools/league.py run        # rebuild research/league/result.json + LEAGUE.md from committed grade.json files
    python3 tools/league.py show       # print the standings

See EXPERIMENTS.md EXP-23 for the registered design (fixed before any result was seen).
"""

import glob
import json
import math
import os
import sys

import _boot  # noqa: F401
from ndt.util import ROOT, inr, write_json

EXPERIMENT = "EXP-23"
START_CAPITAL = 25000.0
CALL_AT = 0.55                      # a model "takes" a forecast at or above this chance of up (EXP-18's own CALL)
PUNISH = 2.25                       # Kahneman-Tversky loss aversion (1979), fixed before any result, not fit here
ETA = 1.0 / (3 * START_CAPITAL)     # Hedge learning rate: keeps day-1 weights close to equal at this sample size
OUT_DIR = os.path.join(ROOT, "research", "league")
RESULT = os.path.join(OUT_DIR, "result.json")
REPORT = os.path.join(ROOT, "LEAGUE.md")
VIEWS = {
    "exp18": {"folder": "forward", "models": ("coin", "history", "same_morning"),
              "title": "EXP-18 (older model), every graded day"},
    "kronos": {"folder": "forward-kronos", "models": ("coin", "history", "same_morning", "kronos"),
               "title": "EXP-20b days, all four models on the same forecasts"},
}
PLAIN = {"coin": "Coin (always 50%)", "history": "Same time of day", "same_morning": "Same kind of morning",
         "kronos": "Kronos"}


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _rows(folder):
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, folder, "2*", "grade.json"))):
        with open(f, encoding="utf-8") as fh:
            g = json.load(fh)
        for r in g.get("rows", []):
            if r.get("p") and r.get("net") is not None:
                out.append(dict(r, day=g["day"]))
    return out


def standings(view):
    rows = _rows(view["folder"])
    days = sorted({r["day"] for r in rows})
    models = [m for m in view["models"] if rows and m in rows[0]["p"]]
    capital = {m: START_CAPITAL for m in models}
    stopped = {m: None for m in models}
    curve = {m: [] for m in models}
    taken = {m: {"n": 0, "wins": 0, "raw_pnl": 0.0, "scored_pnl": 0.0} for m in models}
    by_day = {d: [r for r in rows if r["day"] == d] for d in days}
    for d in days:
        for m in models:
            already_stopped = stopped[m] is not None
            day_rows = [] if already_stopped else [r for r in by_day[d] if r["p"][m] >= CALL_AT]
            day_net = sum(r["net"] for r in day_rows)
            scored = day_net if day_net >= 0 else PUNISH * day_net
            if not already_stopped:
                capital[m] += scored
                if capital[m] <= 0:
                    stopped[m] = d
                for r in day_rows:
                    taken[m]["n"] += 1
                    taken[m]["wins"] += 1 if r["net"] > 0 else 0
                    taken[m]["raw_pnl"] += r["net"]
                taken[m]["scored_pnl"] += scored
            curve[m].append({"day": d, "capital": round(capital[m], 2), "took": len(day_rows),
                             "day_net": round(day_net, 2)})
    weights = _hedge_weights(models, taken)
    table = []
    for m in models:
        t = taken[m]
        table.append({"model": m, "plain": PLAIN.get(m, m), "capital": round(capital[m], 2),
                      "pnl": round(capital[m] - START_CAPITAL, 2), "raw_pnl": round(t["raw_pnl"], 2),
                      "trades_taken": t["n"], "win_rate": round(t["wins"] / t["n"], 4) if t["n"] else None,
                      "stopped_on": stopped[m], "weight_if_split_today": weights[m]})
    table.sort(key=lambda x: -x["capital"])
    return {"folder": view["folder"], "title": view["title"], "days": days, "models": models,
            "start_capital": START_CAPITAL, "call_at": CALL_AT, "punish": PUNISH, "table": table,
            "curve": curve}


def _hedge_weights(models, taken):
    """exp(eta * cumulative SCORED pnl), normalised. Shown only as "the split their own record would suggest
    today" -- never executed, resets with every new review point (see EXP-23)."""
    scores = {m: taken[m]["scored_pnl"] for m in models}
    if not scores:
        return {}
    hi = max(scores.values())
    w = {m: math.exp(ETA * (scores[m] - hi)) for m in models}       # shift for stability, ratios unchanged
    total = sum(w.values()) or 1.0
    return {m: round(w[m] / total, 4) for m in models}


def run():
    os.makedirs(OUT_DIR, exist_ok=True)
    views = {}
    for key, v in VIEWS.items():
        s = standings(v)
        if s["days"]:
            views[key] = s
    doc = {"experiment": EXPERIMENT, "start_capital": START_CAPITAL, "call_at": CALL_AT, "punish": PUNISH,
           "note": "Measurement only: replays each model's own calls on already-sealed, already-charged "
                   "forecasts. Never places an order. Neither EXP-18 nor EXP-20b is changed by this.",
           "views": views}
    write_json(RESULT, doc)
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write(report_md(doc))
    return doc


def report_md(doc):
    lines = ["# EXP-23: the profit league (reward / punish scoreboard)", "",
             "Written by `python3 tools/league.py run` (do not edit by hand). A separate paper account per model, "
             "start Rs %s, replaying only that model's own calls (p >= %.0f%%) on forecasts already sealed and "
             "graded by EXP-18 or EXP-20b -- the Rs 5,000 whole-share buy, sold at 15:15, after Upstox charges, "
             "is the SAME trade already scored there. A losing day is scored at %sx (Kahneman-Tversky loss "
             "aversion, 1979) to punish it harder than an equal win rewards; a model whose paper account reaches "
             "Rs 0 stops taking new trades and its line goes flat from that day." % (
                 inr(doc["start_capital"], 0), doc["call_at"] * 100, doc["punish"]), "",
             "**What this cannot do:** EXP-2, EXP-18 and EXP-20 all found no skill at calling direction 15-60 "
             "minutes ahead (every model scores worse than always saying 50%). This scoreboard can only rank the "
             "existing models fairly against each other and stop paper capital following the worse one faster; "
             "it cannot create an edge that the underlying forecast does not have. Measurement, never advice; "
             "nothing here places, sizes or changes an order.", ""]
    for v in doc["views"].values():
        lines.append("## %s" % v["title"])
        lines.append("")
        lines.append("| Model | Paper capital | P&L | Trades taken | Win rate | Stopped | Split if pooled today |")
        lines.append("|---|---|---|---|---|---|---|")
        for row in v["table"]:
            lines.append("| %s | %s | %s | %d | %s | %s | %.0f%% |" % (
                row["plain"], inr(row["capital"], 0), inr(row["pnl"], 0, sign=True), row["trades_taken"],
                ("%.0f%%" % (row["win_rate"] * 100)) if row["win_rate"] is not None else "-",
                row["stopped_on"] or "no", row["weight_if_split_today"] * 100))
        lines.append("")
        lines.append("%d graded trading days: %s" % (len(v["days"]), ", ".join(v["days"])))
        lines.append("")
    lines.append("Education and tooling, not financial advice. Most people who day trade lose money.")
    return "\n".join(lines) + "\n"


def today_line(doc, view_key="exp18"):
    """One short line for Telegram: today's P&L per model in this view, if today is in it."""
    v = (doc.get("views") or {}).get(view_key)
    if not v or not v["days"]:
        return None
    today = v["days"][-1]
    parts = []
    for m in v["models"]:
        c = next((x for x in v["curve"][m] if x["day"] == today), None)
        if c:
            parts.append("%s %s" % (PLAIN.get(m, m), inr(c["day_net"], 0, sign=True)))
    best = max(v["table"], key=lambda r: r["capital"])
    return ("League today (%s): %s. Ahead: %s, paper capital %s." %
            (today, "; ".join(parts), best["plain"], inr(best["capital"], 0)))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        doc = run()
        for v in doc["views"].values():
            _say(v["title"] + ":")
            for row in v["table"]:
                _say("  %-16s capital %s  P&L %s  trades %d" % (
                    row["plain"], inr(row["capital"], 0), inr(row["pnl"], 0, sign=True), row["trades_taken"]))
        _say("wrote", RESULT, "and", REPORT)
    elif cmd == "show":
        if not os.path.exists(RESULT):
            _say("no result yet: run `python3 tools/league.py run` first")
            return 1
        with open(RESULT, encoding="utf-8") as fh:
            doc = json.load(fh)
        for v in doc["views"].values():
            _say(v["title"] + ":")
            for row in v["table"]:
                _say("  %-16s capital %s" % (row["plain"], inr(row["capital"], 0)))
    else:
        _say("usage: league.py [run|show]")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
