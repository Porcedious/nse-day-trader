#!/usr/bin/env python3
"""Daily routine (nse-routine): the pre-open brief and the after-close review, the same steps every day.

    python3 tools/routine.py open        # about 08:45 IST on a trading day
    python3 tools/routine.py close       # after 15:45 IST
    python3 tools/routine.py open --force          # run on a holiday or weekend too
    python3 tools/routine.py close --now "2026-10-26 16:00"

open   1. the NSE clock: on a weekend or holiday it stops here (exit 0, says why)
       2. daily scan of every stock (refreshes the universe and NSE's sec_list/ASM/GSM lists)
          -> data/watchlist.json + journal, with NIFTY/VIX context
       3. news for the top 15 hits (NSE filings first, results coming up, publisher feeds)
       4. the latest bulk/block deals (round trips flagged)
       5. context labels: S&P 500, Nasdaq, Nikkei, Hang Seng, WTI crude, USD/INR (Yahoo daily) and
          FII/DII cash flows (NSE, provisional)
       -> data/reviews/YYYY-MM-DD-open.md and .json
close  1. grade.py run: every suggestion whose horizon has finished (no look-ahead)
       2. today's intraday grades with their context, stop-outs first, each set against the
          backtest group it falls in ("narrow range: -0.32R a trade in the backtest")
       3. forward grades so far against the backtest: does the live record agree with history?
       4. the backtest is re-run when data/backtest/orb.json is older than 7 days (orb + daily)
       5. proposals: a factor is proposed only when it is a LEAD in the backtest AND the forward
          grades of its outer groups point the same way with at least 30 trades each. A proposal
          is text for Utkarsh (and the agent) to decide on; no rule is ever changed by this tool.
       -> data/reviews/YYYY-MM-DD-close.md and .json
Each step runs its tool as a separate process (fixed argv, no shell); a failed step is reported in
the review and the other steps still run. Exit code 0 unless the review itself could not be written.
"""

import argparse
import datetime
import json
import os
import subprocess
import sys

import _boot  # noqa: F401
from ndt import journal, market
from ndt.clock import market_status, now_ist, parse_now, session
from ndt.util import DISCLAIMER, ROOT, NDTError, data_path, inr, read_json, write_json

REVIEWS = data_path("reviews")
BACKTEST_MAX_AGE_DAYS = 7
MIN_FORWARD = 30
TOOLS = os.path.join(ROOT, "tools")


def run_tool(argv, timeout=1800):
    """One tool as its own process. -> {argv, code, out, err, seconds}."""
    t0 = datetime.datetime.now()
    try:
        p = subprocess.run([sys.executable, os.path.join(TOOLS, argv[0])] + argv[1:], cwd=ROOT,
                           capture_output=True, text=True, timeout=timeout)
        code, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        code, out, err = None, "", "timed out after %d s" % timeout
    return {"argv": argv, "code": code, "out": out.strip(), "err": err.strip()[-2000:],
            "seconds": round((datetime.datetime.now() - t0).total_seconds(), 1)}


def step_line(r):
    ok = r["code"] in (0, 1)        # the tools exit 1 for "nothing found", not only for errors
    return "%s `%s` (%.0f s)%s" % ("ok " if ok else "FAILED", " ".join(r["argv"]), r["seconds"],
                                   "" if ok else ": " + (r["err"].splitlines()[-1] if r["err"] else "no output"))


# ---------------------------------------------------------------- open

def cmd_open(a):
    now = parse_now(a.now)
    st = market_status(now)
    s = session(now.date())
    if not a.force and (not s or s["kind"] != "regular"):
        print("No regular NSE session on %s (%s): nothing to prepare. Next open %s IST." % (
            now.date(), st["reason"] or (s or {}).get("name"), st.get("next_open")))
        return 0
    steps = [run_tool(["scan.py", "daily", "--show", "15"]),
             run_tool(["news.py", "--hours", "24", "--max", "15"]),
             run_tool(["insider.py", "deals"])]
    cues, flows = market.global_cues(), market.flows()
    w = read_json(data_path("watchlist.json"), "watchlist", required=False) or {}
    news = read_json(data_path("news.json"), "news", required=False) or {}
    doc = {"kind": "open", "date": now.date().isoformat(), "created_at": now.strftime("%Y-%m-%d %H:%M IST"),
           "steps": steps, "global": cues, "flows": flows, "market": w.get("market"),
           "watchlist": {"as_of": w.get("as_of"), "hits": len(w.get("hits") or []),
                         "top": (w.get("hits") or [])[:15], "surveillance": w.get("surveillance")},
           "events": news.get("events"), "important_filings": [i for i in news.get("items") or []
                                                                if i.get("important")][:20],
           "evidence": evidence_summary()}
    path = write_review(doc, open_md(doc))
    print(open_md(doc))
    print("\nWrote %s." % os.path.relpath(path, ROOT))
    return 0


def open_md(doc):
    L = ["# Pre-open brief, %s" % doc["date"], "", "Created %s. Paper trading: the evidence below says why." % doc["created_at"], ""]
    m = doc.get("market")
    if m:
        L.append("**NIFTY 50** %s (%+.2f%%), **India VIX** %s (%+.2f%%), NSE time %s." % (
            "{:,.2f}".format(m["nifty"]), m.get("nifty_pct") or 0, m.get("vix"), m.get("vix_pct") or 0, m.get("nse_time")))
    if doc["global"]:
        L.append("Overnight: " + ", ".join("%s %+.2f%%" % (g["name"], g["pct"]) for g in doc["global"]) + ".")
    for f in doc["flows"]:
        L.append("%s net %s crore on %s (buy %s, sell %s; provisional)." % (
            f["category"], "{:+,.2f}".format(f["net"]), f["date"], "{:,.0f}".format(f["buy"]), "{:,.0f}".format(f["sell"])))
    L.append("These are labels, not signals: nothing here has been shown to predict an intraday breakout yet.")
    L += ["", "## Watchlist (%s, %d hits)" % (doc["watchlist"]["as_of"], doc["watchlist"]["hits"])]
    for h in doc["watchlist"]["top"]:
        L.append("- %s %s: %s%s" % (h["symbol"], inr(h.get("price")), ", ".join(h.get("setups") or []),
                                    "  [%s]" % h["asm"] if h.get("asm") else ""))
    if doc.get("events"):
        L += ["", "## Results coming up (a result inside a trade can gap past any stop)"]
        L += ["- %s %s: %s" % (e["date"], e["symbol"], e["purpose"]) for e in doc["events"]]
    if doc.get("important_filings"):
        L += ["", "## Filings that often move a price"]
        L += ["- %s %s: %s" % (i.get("time"), i["symbol"], i["title"][:160]) for i in doc["important_filings"]]
    L += ["", "## Evidence so far", ""] + doc["evidence"]
    L += ["", "## Steps"] + ["- " + step_line(r) for r in doc["steps"]] + ["", DISCLAIMER]
    return "\n".join(L)


# ---------------------------------------------------------------- close

def evidence_summary():
    """Plain lines: the backtest's headline numbers and the forward grades so far."""
    out = []
    bt = read_json(data_path("backtest", "orb.json"), "backtest", required=False)
    if bt:
        o = bt["overall"]
        out.append("- Backtest (%s to %s, %d sessions, %d F&O stocks): the ORB plan averaged %+.3fR a trade after "
                   "charges and slippage over %d trades (halves %+.3f / %+.3f)." % (
                       bt["from"], bt["to"], bt["sessions"], bt["stocks"], o["avg_r_net"], o["n"],
                       o["avg_r_first_half"], o["avg_r_second_half"]))
    fw = forward_intraday()
    if fw["n"]:
        out.append("- Forward grades (live suggestions since the start): %d breakouts, target %d, stop %d, flat %d, "
                   "average %+.3fR after costs." % (fw["n"], fw["target"], fw["stop"], fw["flat"], fw["avg_r_net"]))
    else:
        out.append("- Forward grades: none yet (the first intraday grades come after a trading day closes).")
    if not out:
        out.append("- No backtest yet: python3 tools/backtest.py orb --write")
    return out


def forward_intraday(rows=None):
    """Forward intraday grades, each breakout once (as grade.py show counts them)."""
    import grade as G
    rows = rows if rows is not None else journal.grades(horizon="intraday")
    s = G.summarise(rows)["intraday"].get("orb") or {}
    return {"n": s.get("n", 0), "target": s.get("target", 0), "stop": s.get("stop", 0), "flat": s.get("flat", 0),
            "avg_r_net": s.get("avg_r_net")}


def context_of(details):
    """The backtest's context numbers, from a suggestion's own details (scan_orb or entry), where they exist."""
    d = details or {}
    oh = d.get("or_high") or (d.get("opening_range") or {}).get("high")
    ol = d.get("or_low") or (d.get("opening_range") or {}).get("low")
    m = d.get("market") or {}
    out = {"or_width_pct": round(100 * (oh / ol - 1), 3) if (oh and ol) else None,
           "pct_over": d.get("pct_over") or (d.get("trigger") or {}).get("pct_over"),
           "nifty_pct": m.get("nifty_pct")}
    return out


def bucket(factor, value):
    """The backtest group a value falls in, from data/backtest/orb.json's group labels."""
    if value is None or not factor:
        return None
    gs = factor.get("groups") or []
    if len(gs) != 3:
        return None
    lo = float(gs[0]["group"].split("<")[1].strip(" )"))
    hi = float(gs[2]["group"].split(">=")[1].strip(" )"))
    return gs[0] if value < lo else gs[2] if value >= hi else gs[1]


def proposals(bt, rows):
    """Leads that hold in the backtest AND in at least MIN_FORWARD forward trades per outer group."""
    out = []
    for f in (bt or {}).get("factors") or []:
        if not str(f.get("verdict", "")).startswith("LEAD") or len(f.get("groups") or []) != 3:
            continue
        lo_rs, hi_rs = [], []
        for r in rows:
            v = context_of(r.get("details")).get(f["factor"])
            g = bucket(f, v)
            if g is f["groups"][0] and r["metrics"].get("r_net") is not None:
                lo_rs.append(r["metrics"]["r_net"])
            elif g is f["groups"][2] and r["metrics"].get("r_net") is not None:
                hi_rs.append(r["metrics"]["r_net"])
        bt_dir = f["groups"][2]["avg_r_net"] - f["groups"][0]["avg_r_net"]
        line = {"factor": f["factor"], "label": f["label"], "backtest": f["verdict"], "forward_low_n": len(lo_rs),
                "forward_high_n": len(hi_rs)}
        if len(lo_rs) >= MIN_FORWARD and len(hi_rs) >= MIN_FORWARD:
            fw_dir = sum(hi_rs) / len(hi_rs) - sum(lo_rs) / len(lo_rs)
            line["forward_diff_r"] = round(fw_dir, 3)
            line["status"] = "PROPOSE (backtest and forward agree)" if fw_dir * bt_dir > 0 else \
                "forward grades disagree with the backtest: no change"
        else:
            line["status"] = "wait: %d and %d forward trades in the outer groups (need %d each)" % (
                len(lo_rs), len(hi_rs), MIN_FORWARD)
        out.append(line)
    return out


def cmd_close(a):
    now = parse_now(a.now)
    steps = [run_tool(["grade.py", "run"] + (["--now", a.now] if a.now else []))]
    bt_path = data_path("backtest", "orb.json")
    bt = read_json(bt_path, "backtest", required=False)
    age = (datetime.datetime.now().timestamp() - os.path.getmtime(bt_path)) / 86400.0 if os.path.exists(bt_path) else None
    if not a.no_backtest and (age is None or age > BACKTEST_MAX_AGE_DAYS):
        steps.append(run_tool(["backtest.py", "orb", "--write"], timeout=3600))
        steps.append(run_tool(["backtest.py", "daily", "--write"], timeout=3600))
        bt = read_json(bt_path, "backtest", required=False)
    rows = journal.grades(horizon="intraday")
    today = now.date().isoformat()
    todays = [r for r in rows if str(r.get("as_of", ""))[:10] == today]
    factors = {f["factor"]: f for f in (bt or {}).get("factors") or []}
    notes = []
    for r in sorted(todays, key=lambda r: (r["metrics"].get("outcome") != "stop", r["symbol"])):
        m, ctx = r["metrics"], context_of(r.get("details"))
        where = []
        for k in ("or_width_pct", "pct_over", "nifty_pct"):
            g = bucket(factors.get(k), ctx.get(k))
            if g:
                where.append("%s %s: %+.2fR in the backtest" % (factors[k]["label"], g["group"], g["avg_r_net"]))
        notes.append({"symbol": r["symbol"], "kind": r["kind"], "as_of": r["as_of"], "outcome": m.get("outcome"),
                      "r_net": m.get("r_net"), "exit_time": m.get("exit_time"), "context": ctx, "backtest_groups": where})
    daily = [r for r in journal.grades() if r["horizon"] in ("1d", "5d") and r["metrics"].get("horizon_date") == today]
    doc = {"kind": "close", "date": today, "created_at": now.strftime("%Y-%m-%d %H:%M IST"), "steps": steps,
           "today_intraday": notes, "today_daily": [{"symbol": r["symbol"], "horizon": r["horizon"],
                                                     "ret_pct": r["metrics"].get("ret_pct"),
                                                     "excess_pct": r["metrics"].get("excess_pct"),
                                                     "setups": r["metrics"].get("setups")} for r in daily],
           "forward": forward_intraday(rows), "evidence": evidence_summary(), "proposals": proposals(bt, rows),
           "global": market.global_cues(), "flows": market.flows()}
    path = write_review(doc, close_md(doc))
    print(close_md(doc))
    print("\nWrote %s." % os.path.relpath(path, ROOT))
    return 0


def close_md(doc):
    L = ["# After-close review, %s" % doc["date"], "", "Created %s." % doc["created_at"], ""]
    L.append("## Today's intraday suggestions, graded (%d)" % len(doc["today_intraday"]))
    if not doc["today_intraday"]:
        L.append("None today.")
    for n in doc["today_intraday"]:
        L.append("- %s (%s, %s): %s at %s, %s after costs. %s" % (
            n["symbol"], n["kind"], n["as_of"], n["outcome"], n.get("exit_time") or "-",
            ("%+.2fR" % n["r_net"]) if n.get("r_net") is not None else "n/a",
            ("Backtest groups: " + "; ".join(n["backtest_groups"]) + ".") if n["backtest_groups"] else ""))
    if doc["today_daily"]:
        L += ["", "## Daily-scan hits whose horizon ended today"]
        L += ["- %s %s (%s): %+.2f%%, %+.2f points vs NIFTY 50" % (d["symbol"], d["horizon"], ", ".join(d["setups"] or []),
                                                                d["ret_pct"] or 0, d["excess_pct"] or 0)
              for d in doc["today_daily"]]
    L += ["", "## Evidence so far", ""] + doc["evidence"]
    L += ["", "## Proposals (decided by Utkarsh, never applied automatically)"]
    if not doc["proposals"]:
        L.append("No backtest lead to check against the forward grades yet.")
    for p in doc["proposals"]:
        L.append("- %s: %s. %s" % (p["label"], p["backtest"], p["status"]))
    if doc["global"] or doc["flows"]:
        L += ["", "Context today (labels): " + ", ".join("%s %+.2f%%" % (g["name"], g["pct"]) for g in doc["global"]) +
              "".join("; %s net %s cr" % (f["category"], "{:+,.0f}".format(f["net"])) for f in doc["flows"])]
    L += ["", "## Steps"] + ["- " + step_line(r) for r in doc["steps"]] + ["", DISCLAIMER]
    return "\n".join(L)


def write_review(doc, md):
    os.makedirs(REVIEWS, exist_ok=True)
    base = os.path.join(REVIEWS, "%s-%s" % (doc["date"], doc["kind"]))
    write_json(base + ".json", doc)
    with open(base + ".md.tmp", "w", encoding="utf-8") as fh:
        fh.write(md + "\n")
    os.replace(base + ".md.tmp", base + ".md")
    return base + ".md"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("open")
    p.add_argument("--force", action="store_true", help="run on a non-trading day too")
    p.add_argument("--now")
    p = sub.add_parser("close")
    p.add_argument("--no-backtest", action="store_true", help="do not re-run an old backtest")
    p.add_argument("--now")
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    try:
        return {"open": cmd_open, "close": cmd_close}[a.cmd](a)
    except OSError as e:
        raise NDTError("could not write the review: %s" % e)


if __name__ == "__main__":
    _boot.run(main)
