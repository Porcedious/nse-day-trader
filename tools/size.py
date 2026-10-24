#!/usr/bin/env python3
"""Budget Manager (nse-budget): sizes the planned trade to your rules. Nothing is placed.

    python3 tools/size.py                     # data/plan.json + config.json
    python3 tools/size.py --write             # write data/orders.json (one proposed trade)
    python3 tools/size.py --limit --write     # a limit entry at the plan's entry price
    python3 tools/size.py --budget 50000      # override the config budget for this run

The size is the smallest of five limits (whole shares):
  max loss       shares whose loss at the stop PLUS slippage PLUS the round-trip
                 charges fits max_loss_per_trade_inr (charges: ndt/costs.py, Upstox
                 intraday rates; slippage: config "slippage", ndt/slippage.py: a market
                 entry fills above the entry, the SL-M stop below the stop; a limit
                 entry has none). The assumption is printed with the size.
  position cap   budget x max_position_pct / entry
  max order      max_order_inr / entry
  cash           (budget minus the cash buffer) / entry, never more than the cash
                 in data/portfolio.json (no leverage: allow_margin is false)
The entry it sizes at: your limit price; for a market order the plan's entry,
or a FRESH price from data/prices.json (under 15 minutes old) when it is higher
(a price that ran up means a bigger loss at the same stop: fewer shares).

Refused, with the reason: zero shares, under min_order_inr, reward:risk under
min_reward_risk (after charges, unless reward_risk_after_charges is false), the
stop not below the entry, the target not above it, a plan for another day, a
blocked symbol. One proposed trade goes to data/orders.json: an INTRADAY (product
I) buy with its stop-loss and target. Upstox has no bracket orders, so the stop
and the target are two separate sell orders once the buy fills (nse-broker).
"""

import argparse
import datetime

import _boot  # noqa: F401
from ndt import costs, slippage
from ndt.clock import now_ist, parse_now
from ndt.instruments import lookup
from ndt.util import NDTError, data_path, inr, load_config, num, read_json, to_tick, write_json

PLAN = data_path("plan.json")
ORDERS = data_path("orders.json")
PRICES = data_path("prices.json")
PORTFOLIO = data_path("portfolio.json")
FRESH_MINUTES = 15


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def fresh_price(doc, sym, now):
    """(price, time, fresh) from data/prices.json (times are IST)."""
    det = ((doc or {}).get("detail") or {}).get(sym) or {}
    p = _f(((doc or {}).get("prices") or {}).get(sym))
    if not p:
        return None, None, False
    t = det.get("time_ist") or det.get("fetched_ist")
    try:
        when = datetime.datetime.strptime(str(t)[:19], "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return p, None, False
    age = (now - when).total_seconds()
    return p, when, -60 <= age <= FRESH_MINUTES * 60


def size_trade(plan, cfg, tick, budget=None, limit=None, price=None, cash=None, today=None):
    sym = str(plan.get("symbol") or "").upper()
    if str(plan.get("side") or "buy").lower() != "buy":
        raise NDTError("this pack sizes long (buy) day trades only")
    if today and plan.get("date") and str(plan["date"]) != today:
        raise NDTError("the plan is for %s and today is %s: make a new plan with nse-exit" % (plan["date"], today))
    entry_plan, stop, target = _f(plan.get("entry")), _f(plan.get("stop")), _f(plan.get("target"))
    for name, v in (("entry", entry_plan), ("stop", stop), ("target", target)):
        if not v or v <= 0:
            raise NDTError("the plan needs a positive %s (run nse-exit)" % name)
    if sym in {str(b).upper() for b in (cfg.get("blocked") or [])}:
        raise NDTError("%s is on your blocked list" % sym)
    budget = _f(budget if budget is not None else cfg.get("budget"))
    if not budget or budget <= 0:
        raise NDTError("no budget: set \"budget\" in config.json (rupees for day trading, money you can afford "
                       "to lose) or pass --budget")
    buf_pct = _f(cfg.get("cash_buffer_pct")) or 0.0
    if limit is not None:
        ref, ref_from = to_tick(limit, tick, "nearest"), "limit"
    elif price is not None and to_tick(price, tick, "nearest") > entry_plan:
        ref, ref_from = to_tick(price, tick, "nearest"), "price"
    else:
        ref, ref_from = entry_plan, "plan"
    if stop >= ref:
        raise NDTError("the stop %.2f is not below the entry %.2f" % (stop, ref))
    if target <= ref:
        raise NDTError("the target %.2f is not above the entry %.2f: the move already happened. Skip it or make a "
                       "new plan" % (target, ref))
    risk = round(ref - stop, 2)
    buffer_ = round(budget * buf_pct / 100.0, 2)
    available = budget - buffer_
    cash_note = "budget %s minus the %s buffer" % (inr(budget, 0), inr(buffer_, 0))
    if cash is not None and cash - buffer_ < available:
        available = cash - buffer_
        cash_note = "cash %s in data/portfolio.json minus the %s buffer" % (inr(cash, 0), inr(buffer_, 0))
    available = max(round(available, 2), 0.0)
    market = limit is None
    limits = []
    max_loss = _f(cfg.get("max_loss_per_trade_inr"))
    if max_loss:
        q = slippage.max_qty(max_loss, ref, stop, tick, cfg, market)
        limits.append({"name": "max loss", "shares": q,
                       "how": "%s max loss / (%.2f risk a share + slippage + charges)" % (inr(max_loss, 0), risk)})
    cap_pct = _f(cfg.get("max_position_pct"))
    if cap_pct:
        cap = budget * cap_pct / 100.0
        limits.append({"name": "position cap", "shares": int(cap // ref),
                       "how": "%s%% of %s = %s / %.2f" % (num(cap_pct), inr(budget, 0), inr(cap, 0), ref)})
    max_order = _f(cfg.get("max_order_inr"))
    if max_order:
        limits.append({"name": "max order", "shares": int(max_order // ref), "how": "%s / %.2f" % (inr(max_order, 0), ref)})
    limits.append({"name": "cash", "shares": int(available // ref), "how": "%s = %s / %.2f" % (cash_note, inr(available, 0), ref)})
    qty = max(0, min(l["shares"] for l in limits))
    bound = [l["name"] for l in limits if l["shares"] == qty][0]
    for l in limits:
        l["binds"] = l["name"] == bound
    cost = round(qty * ref, 2)
    fl = slippage.fills(ref, stop, target, tick, cfg, market)
    m = slippage.trade_money(qty, ref, stop, target, tick, cfg, market) if qty else None
    ch_stop = costs.round_trip(qty, fl["entry"], fl["stop"], cfg) if qty else None
    ch_tgt = costs.round_trip(qty, fl["entry"], fl["target"], cfg) if qty else None
    loss_net = m["loss_net"] if m else 0.0
    win_net = m["win_net"] if m else 0.0
    rr_gross = round((target - ref) / risk, 2)
    rr_net = round(win_net / loss_net, 2) if loss_net > 0 else None
    refusal = None
    min_rr = _f(cfg.get("min_reward_risk"))
    use_net = cfg.get("reward_risk_after_charges", True)
    if qty == 0:
        if bound == "max loss":
            refusal = ("one share risks %.2f plus slippage and charges, more than your %s max loss per trade. No order. "
                       "Skip it, or plan a closer stop with nse-exit." % (risk, inr(max_loss, 0)))
        else:
            refusal = "one share of %s costs %s, more than your %s limit. No order." % (sym, inr(ref), bound)
    elif min_rr and (rr_net if use_net else rr_gross) is not None and (rr_net if use_net else rr_gross) < min_rr - 1e-9:
        refusal = ("reward:risk %s%s is under your minimum %s, so nse-risk would block it. No order."
                   % (rr_net if use_net else rr_gross, " after charges and slippage" if use_net else "", num(min_rr)))
    elif cost < (_f(cfg.get("min_order_inr")) or 0):
        refusal = "%d shares of %s is %s, under your %s minimum order. No order." % (
            qty, sym, inr(cost), inr(cfg.get("min_order_inr"), 0))
    return {"symbol": sym, "date": plan.get("date"), "setup": plan.get("setup", ""),
            "entry_time": plan.get("entry_time"), "entry_plan": entry_plan, "entry": ref, "entry_from": ref_from,
            "stop": stop, "target": target, "risk_per_share": risk, "reward_risk": rr_gross,
            "reward_risk_net": rr_net, "budget": budget, "cash_available": available, "limits": limits, "qty": qty,
            "bound_by": bound, "cost": cost, "max_loss_gross": round(qty * risk, 2), "max_loss": loss_net,
            "win_net": win_net, "charges_at_stop": ch_stop, "charges_at_target": ch_tgt,
            "slippage_at_stop": m["slippage_at_stop"] if m else 0.0,
            "slippage_at_target": m["slippage_at_target"] if m else 0.0, "fills": fl,
            "slippage": slippage.assumption(cfg, fl),
            "flat_by": plan.get("flat_by") or cfg.get("flat_by"), "order_type": "limit" if limit is not None else "market",
            "refusal": refusal}


def trade_order(s, key):
    if s["refusal"] or s["qty"] <= 0:
        return None
    o = {"symbol": s["symbol"], "side": "buy", "qty": str(int(s["qty"])), "type": s["order_type"], "product": "I",
         "validity": "DAY", "stop_loss": "%.2f" % s["stop"], "take_profit": "%.2f" % s["target"],
         "instrument_key": key}
    if s["order_type"] == "limit":
        o["limit_price"] = "%.2f" % s["entry"]
    o["why"] = ("%s on %s: %d shares, bound by your %s (loss at the stop %s incl. about %s slippage and %s charges)"
                % ({"orb": "opening-range breakout", "level": "close above a level"}.get(s["setup"], s["setup"] or "trade"),
                   s["symbol"], s["qty"], s["bound_by"], inr(s["max_loss"]), inr(s["slippage_at_stop"]),
                   inr(s["charges_at_stop"]["total"])))
    o["plan"] = {"entry": s["entry"], "stop": s["stop"], "target": s["target"], "risk_per_share": s["risk_per_share"],
                 "max_loss": s["max_loss"], "max_loss_gross": s["max_loss_gross"], "win_net": s["win_net"],
                 "reward_risk": s["reward_risk"], "reward_risk_net": s["reward_risk_net"], "setup": s["setup"],
                 "entry_time": s["entry_time"], "flat_by": s["flat_by"], "date": s["date"],
                 "slippage_per_share": s["fills"]["per_share"], "slippage_at_stop": s["slippage_at_stop"]}
    return o


def report(s, order, notes=()):
    out = ["%s buy, %s, entry %.2f%s. Stop %.2f, target %.2f." % (
        s["symbol"], s["setup"] or "trade", s["entry_plan"], (" at " + s["entry_time"]) if s["entry_time"] else "",
        s["stop"], s["target"])]
    out += list(notes)
    src = {"plan": "the plan's entry", "price": "the latest price, above the plan's entry", "limit": "your limit price"}
    out.append("Sized at %.2f (%s). Risk %.2f a share. Reward:risk %s before charges, %s after charges and slippage." % (
        s["entry"], src[s["entry_from"]], s["risk_per_share"], s["reward_risk"], s["reward_risk_net"]))
    out.append(s["slippage"][0].upper() + s["slippage"][1:] + ".")
    out.append("")
    out.append("Limits (whole shares; the smallest wins):")
    for l in s["limits"]:
        out.append("  %-13s %-62s %5d shares%s" % (l["name"], l["how"], l["shares"], "  <- binds" if l["binds"] else ""))
    out.append("")
    if order is None:
        out.append("No order: " + s["refusal"])
        out.append("Education and tooling, not financial advice.")
        return "\n".join(out)
    cs, ct = s["charges_at_stop"], s["charges_at_target"]
    out.append("Size: %d shares of %s = %s at %.2f." % (s["qty"], s["symbol"], inr(s["cost"]), s["entry"]))
    out.append("At the stop:   loss %s + slippage %s + charges %s = %s." % (
        inr(s["max_loss_gross"]), inr(s["slippage_at_stop"]), inr(cs["total"]), inr(s["max_loss"])))
    out.append("At the target: gain %s - slippage %s - charges %s = %s." % (
        inr(s["qty"] * (s["target"] - s["entry"])), inr(s["slippage_at_target"]), inr(ct["total"]),
        inr(s["win_net"], sign=True)))
    out.append("Charges at the stop: brokerage %s, STT %s, exchange %s, SEBI %s, stamp %s, GST %s." % (
        inr(cs["brokerage"]), inr(cs["stt"]), inr(cs["exchange"]), inr(cs["sebi"]), inr(cs["stamp"]), inr(cs["gst"])))
    out.append("A stop is an order, not a promise: in a fast market it can fill below %.2f." % s["stop"])
    out.append("")
    out.append("Proposed trade (nothing has been placed): BUY %s %s intraday (product I), %s, then a stop-loss sell "
               "at %s and a target sell at %s." % (order["qty"], order["symbol"],
                                                   ("limit %s" % order["limit_price"]) if order["type"] == "limit" else "market",
                                                   order["stop_loss"], order["take_profit"]))
    if s["flat_by"]:
        out.append("Flat by %s IST: anything still open then gets closed (nse-alerts rings, nse-broker flatten)." % s["flat_by"])
    out.append("Next: nse-risk checks it, then nse-broker asks you yes or no.")
    out.append("Education and tooling, not financial advice.")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", default=PLAN)
    ap.add_argument("--budget", type=float)
    ap.add_argument("--limit", nargs="?", const=True, help="limit entry (at the plan's entry, or this price)")
    ap.add_argument("--now")
    ap.add_argument("--write", nargs="?", const=ORDERS)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    now = parse_now(a.now)
    cfg = load_config()
    plan = read_json(a.plan, "plan (run nse-exit first)")
    row = lookup(plan["symbol"])
    tick = float(row["tick"])
    limit = None
    if a.limit is True:
        limit = plan["entry"]
    elif a.limit:
        limit = float(a.limit)
    prices = read_json(PRICES, "prices", required=False)
    p, when, fresh = fresh_price(prices, plan["symbol"], now)
    notes = []
    if p and not fresh:
        notes.append("Note: the %s price in data/prices.json is older than %d minutes, so it is not used." % (
            plan["symbol"], FRESH_MINUTES))
    pf = read_json(PORTFOLIO, "portfolio", required=False)
    cash = _f((pf or {}).get("cash"))
    s = size_trade(plan, cfg, tick, a.budget, limit, p if fresh else None, cash, now.date().isoformat())
    order = trade_order(s, row["key"])
    if a.write:
        doc = {"created_by": "nse-budget", "created_at": now.strftime("%Y-%m-%d %H:%M:%S IST"), "status": "proposed",
               "paper": bool(cfg.get("paper", True)), "orders": [order] if order else [],
               "note": "Proposals only. Nothing is placed until nse-risk passes it and you say yes."}
        if order:
            write_json(a.write, doc)
    if a.json:
        import json
        print(json.dumps({"sizing": s, "order": order}, indent=2, default=str))
    else:
        print(report(s, order, notes))
        if a.write and order:
            print("Wrote data/orders.json.")
    return 0 if order else 1


if __name__ == "__main__":
    _boot.run(main)
