#!/usr/bin/env python3
"""Price Alerts and the NSE clock (nse-alerts). An alert is information, never an order.

    python3 tools/alerts.py clock                           # NSE open or closed, next open (IST)
    python3 tools/alerts.py add --from-plan                 # stop, target and flat-by from data/plan.json
    python3 tools/alerts.py add --symbol RELIANCE --below 1188
    python3 tools/alerts.py add --symbol TCS --above 2560 --note "breakout level"
    python3 tools/alerts.py add --symbol INFY --pct 3       # moved 3% from the previous close
    python3 tools/alerts.py add --at 15:05 --label "flat by close"
    python3 tools/alerts.py add --opening-bell
    python3 tools/alerts.py check                           # rings what hit, once each
    python3 tools/alerts.py quote RELIANCE TCS --write       # -> data/prices.json
    python3 tools/alerts.py list | reset <id>

Rules live in data/alerts.json; which ones rang, in data/state/alerts.json.
above/target ring at or above the price, below/stop at or below; pct_move once
a day; time once a trading day; opening_bell when NSE opens. A rule with a
"date" is watched that day only (from-plan rules carry the plan's date).
Quotes: Upstox (live) with a token, else Yahoo (delayed). A check reads the
latest price: a price can pass a level between two checks.
"""

import argparse
import datetime
import json
import re

import _boot  # noqa: F401
from ndt import quotes
from ndt.clock import market_status, now_ist, parse_hhmm, parse_now, session
from ndt.util import NDTError, data_path, load_config, num, read_json, state_path, write_json

RULES = data_path("alerts.json")
STATE = state_path("alerts.json")
PLAN = data_path("plan.json")
TYPES = {"above", "below", "stop", "target", "pct_move", "opening_bell", "time"}
NO_QUOTE = {"opening_bell", "time"}


def validate(r):
    t = r.get("type")
    if t not in TYPES:
        raise NDTError("rule %s: unknown type %r" % (r.get("id"), t))
    if t not in NO_QUOTE and not r.get("symbol"):
        raise NDTError("rule %s needs a symbol" % r.get("id"))
    if t in ("above", "below", "stop", "target") and not isinstance(r.get("price"), (int, float)):
        raise NDTError("rule %s needs a numeric price" % r.get("id"))
    if t == "pct_move" and not isinstance(r.get("pct"), (int, float)):
        raise NDTError("rule %s needs a numeric pct" % r.get("id"))
    if t == "time":
        parse_hhmm(r.get("at"), "rule %s at" % r.get("id"))


def evaluate(rules, qs, status, state, now):
    state = json.loads(json.dumps(state or {}))
    rung = state.setdefault("rung", {})
    today = status["date"]
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    rings = []
    for r in rules:
        validate(r)
        rid = r.get("id") or "%s-%s" % (r.get("symbol", "market"), r["type"])
        if r.get("date") and str(r["date"]) != today:
            continue
        typ = {"stop": "below", "target": "above"}.get(r["type"], r["type"])
        rang_today = str(rung.get(rid, ""))[:10] == today
        if typ == "opening_bell":
            if status["open"] and not rang_today:
                rings.append({"id": rid, "symbol": "", "message": "Opening bell: NSE is open (%s IST)." % status["now_ist"]})
                rung[rid] = stamp
            continue
        if typ == "time":
            at = parse_hhmm(r["at"])
            if status.get("session") and now.time() >= at and not rang_today:
                sym = str(r.get("symbol") or "").upper()
                msg = "%s: it is %s IST (set for %s)%s." % ((r.get("label") or "time alert").capitalize(),
                                                          now.strftime("%H:%M"), at.strftime("%H:%M"),
                                                          ", the market closes at %s" % status["session"]["close"]
                                                          if status["open"] else ", the market has closed")
                if sym:
                    msg += " If %s is still open, close it: ticket.py flatten --symbol %s, then nse-risk and your yes." % (sym, sym)
                rings.append({"id": rid, "symbol": sym, "message": msg})
                rung[rid] = stamp
            continue
        sym = r["symbol"].upper()
        q = qs.get(sym)
        if not q:
            continue
        p = q["price"]
        if typ in ("above", "below"):
            hit = p >= r["price"] if typ == "above" else p <= r["price"]
            if hit and rid not in rung:
                label = {"stop": "stop", "target": "target"}.get(r["type"], "alert level")
                rings.append({"id": rid, "symbol": sym, "message": "%s %s %.2f: %s your %s %s%s (%s price)." % (
                    sym, "is" if status["open"] else "last", p, "at or above" if typ == "above" else "at or below",
                    label, num(r["price"]), (" (" + r["note"] + ")") if r.get("note") else "", q.get("source"))})
                rung[rid] = stamp
            elif not hit and rid in rung and r.get("rearm"):
                del rung[rid]
        elif typ == "pct_move":
            ref = r.get("ref") or q.get("prev_close")
            if not ref:
                continue
            move = 100.0 * (p / float(ref) - 1)
            want = r.get("direction")
            if abs(move) >= r["pct"] and (not want or (want == "up") == (move > 0)) and not rang_today:
                rings.append({"id": rid, "symbol": sym, "message": "%s moved %+.2f%% to %.2f (from %.2f)." % (
                    sym, move, p, float(ref))})
                rung[rid] = stamp
    state["last_check"] = stamp
    return rings, state


def rules_from_plan(plan, flat):
    sym = str(plan["symbol"]).upper()
    out = []
    for key in ("stop", "target"):
        v = plan.get(key)
        if not isinstance(v, (int, float)) or v <= 0:
            raise NDTError("the plan has no %s (run nse-exit)" % key)
        out.append({"id": "%s-plan-%s" % (sym.lower(), key), "symbol": sym, "type": key, "price": float(v),
                    "note": "plan %s" % key})
    out.append({"id": "%s-flat-by" % sym.lower(), "symbol": sym, "type": "time", "at": plan.get("flat_by") or flat,
                "label": "flat by close"})
    for r in out:
        r["date"] = str(plan["date"])
    return out


def cmd_clock(a):
    st = market_status(parse_now(a.now))
    if a.json:
        print(json.dumps(st, indent=2))
        return 0 if st["open"] else 1
    print("IST %s (%s): NSE %s, %s." % (st["now_ist"], st["weekday"], "OPEN" if st["open"] else "closed", st["reason"]))
    if st.get("session"):
        s = st["session"]
        print("Today's session: %s to %s%s." % (s["open"], s["close"], (" (%s)" % s["name"]) if s.get("name") else ""))
    if not st["open"] and st.get("next_open"):
        print("Next open: %s IST." % st["next_open"])
    if not st["calendar_known"]:
        print("The holiday list for this year is unknown: check nseindia.com.")
    return 0 if st["open"] else 1


def cmd_quote(a):
    syms = [s.upper() for s in a.symbols]
    if a.plan:
        p = read_json(PLAN, "plan", required=False) or {}
        if p.get("symbol"):
            syms.append(p["symbol"].upper())
    syms = list(dict.fromkeys(syms))
    if not syms:
        raise NDTError("which stocks? alerts.py quote RELIANCE TCS")
    qs, errs = quotes.get(syms, load_config().get("data_source", "auto"))
    if a.write and qs:
        quotes.write(qs)
    for s in syms:
        q = qs.get(s)
        if q:
            chg = (" (%+.2f%% vs previous close %.2f)" % (100 * (q["price"] / q["prev_close"] - 1), q["prev_close"])) \
                if q.get("prev_close") else ""
            circ = (" circuit %.2f-%.2f" % (q["lower_circuit"], q["upper_circuit"])) if q.get("upper_circuit") else ""
            print("%-12s %10.2f%s  at %s IST  [%s]%s" % (s, q["price"], chg, q.get("time_ist") or "?", q["source"], circ))
    for e in errs:
        print("error: " + e)
    if a.write and qs:
        print("Wrote %d price(s) to data/prices.json." % len(qs))
    print("Yahoo quotes are delayed; Upstox quotes are live. Your broker's price is the one that fills.")
    return 0 if qs else 1


def cmd_check(a):
    doc = read_json(RULES, "alert rules", required=False) or {}
    rules = doc.get("rules") or []
    if not rules:
        raise NDTError("no rules yet: alerts.py add --from-plan, or add --symbol X --above P")
    now = parse_now(a.now)
    status = market_status(now)
    watched = [r for r in rules if not r.get("date") or r["date"] == status["date"]]
    syms = list(dict.fromkeys(str(r.get("symbol", "")).upper() for r in watched if r.get("type") not in NO_QUOTE))
    qs, errs = quotes.get(syms, load_config().get("data_source", "auto")) if syms else ({}, [])
    rings, state = evaluate(rules, qs, status, read_json(STATE, "alert state", required=False), now)
    if not a.no_write:
        write_json(STATE, state)
        if qs:
            quotes.write(qs)
    if a.json:
        print(json.dumps({"market": status, "rings": rings, "errors": errs,
                          "quotes": {s: q["price"] for s, q in qs.items()}}, indent=2))
        return 0 if rings else 1
    print("NSE %s (%s IST, %s)." % ("OPEN" if status["open"] else "closed", status["now_ist"], status["reason"]))
    for r in rings:
        print("ALERT " + r["message"])
    if not rings:
        print("Nothing hit. %d rule(s) watched today%s." % (len(watched), (", " + ", ".join(
            "%s %.2f" % (s, qs[s]["price"]) for s in syms if s in qs)) if qs else ""))
    for e in errs:
        print("error: " + e)
    if rings:
        print("An alert is information, not an order. Paper trades: ticket.py paper-check. Live: check the Upstox app.")
    return 0 if rings else 1


def cmd_add(a):
    doc = read_json(RULES, "alert rules", required=False) or {"rules": []}
    doc.setdefault("rules", [])
    if a.from_plan:
        plan = read_json(PLAN, "plan (run nse-exit first)")
        new = rules_from_plan(plan, load_config().get("flat_by") or "15:05")
        ids = {r["id"] for r in new}
        doc["rules"] = [r for r in doc["rules"] if r.get("id") not in ids] + new
        st = read_json(STATE, "alert state", required=False) or {}
        for i in ids:
            (st.get("rung") or {}).pop(i, None)
        write_json(STATE, st)
        write_json(RULES, doc)
        for r in new:
            print("Added %s: %s" % (r["id"], json.dumps(r)))
        return 0
    if a.opening_bell:
        rule = {"id": a.id or "opening-bell", "type": "opening_bell"}
    elif a.at:
        parse_hhmm(a.at, "--at")
        rule = {"id": a.id or "time-%s" % a.at.replace(":", ""), "type": "time", "at": a.at, "label": a.label or "time alert"}
        if a.symbol:
            rule["symbol"] = a.symbol.upper()
    else:
        if not a.symbol:
            raise NDTError("--symbol is required (or --from-plan, --at, --opening-bell)")
        sym = a.symbol.upper()
        if a.above is not None:
            rule = {"type": "above", "price": a.above}
        elif a.below is not None:
            rule = {"type": "below", "price": a.below}
        elif a.pct is not None:
            rule = {"type": "pct_move", "pct": a.pct}
            if a.direction:
                rule["direction"] = a.direction
        else:
            raise NDTError("give --above, --below or --pct")
        rule = dict({"id": a.id or "%s-%s-%s" % (sym.lower(), rule["type"], num(rule.get("price", rule.get("pct"))))},
                    symbol=sym, **rule)
        if a.rearm:
            rule["rearm"] = True
        if a.note:
            rule["note"] = a.note
    if a.date:
        rule["date"] = a.date
    validate(rule)
    if any(r.get("id") == rule["id"] for r in doc["rules"]):
        raise NDTError("a rule with id %s already exists" % rule["id"])
    doc["rules"].append(rule)
    write_json(RULES, doc)
    print("Added %s: %s" % (rule["id"], json.dumps(rule)))
    return 0


def cmd_list(a):
    doc = read_json(RULES, "alert rules", required=False) or {}
    st = read_json(STATE, "alert state", required=False) or {}
    if not doc.get("rules"):
        print("No rules yet.")
        return 1
    for r in doc["rules"]:
        rung = (st.get("rung") or {}).get(r.get("id"))
        print("%-28s %s%s" % (r.get("id"), json.dumps({k: v for k, v in r.items() if k != "id"}),
                              ("  (rang %s)" % rung) if rung else ""))
    return 0


def cmd_reset(a):
    st = read_json(STATE, "alert state", required=False) or {}
    if a.id not in (st.get("rung") or {}):
        print("%s has not rung." % a.id)
        return 1
    del st["rung"][a.id]
    write_json(STATE, st)
    print("Re-armed %s." % a.id)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("clock")
    p.add_argument("--now")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("quote")
    p.add_argument("symbols", nargs="*")
    p.add_argument("--plan", action="store_true", help="also the plan's stock")
    p.add_argument("--write", action="store_true")
    p = sub.add_parser("check")
    p.add_argument("--now")
    p.add_argument("--no-write", action="store_true")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("add")
    p.add_argument("--from-plan", action="store_true")
    p.add_argument("--opening-bell", action="store_true")
    p.add_argument("--at")
    p.add_argument("--label")
    p.add_argument("--symbol")
    p.add_argument("--above", type=float)
    p.add_argument("--below", type=float)
    p.add_argument("--pct", type=float)
    p.add_argument("--direction", choices=["up", "down"])
    p.add_argument("--rearm", action="store_true")
    p.add_argument("--note")
    p.add_argument("--date")
    p.add_argument("--id")
    sub.add_parser("list")
    p = sub.add_parser("reset")
    p.add_argument("id")
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    return {"clock": cmd_clock, "quote": cmd_quote, "check": cmd_check, "add": cmd_add, "list": cmd_list,
            "reset": cmd_reset}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
