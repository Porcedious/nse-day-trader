#!/usr/bin/env python3
"""Order tickets, your yes, paper trading and the decision log (nse-broker).

This tool never sends an order to a broker. In PAPER mode (the default) it
simulates the fills on real prices; in LIVE mode it shows you exactly what to
place in the Upstox app and records what happened.

    python3 tools/ticket.py show                       # every ticket, READY or not
    python3 tools/ticket.py approve --index 1 --reply "yes"
    python3 tools/ticket.py paper-fill --index 1       # paper: fill the entry at the live price
    python3 tools/ticket.py paper-check                # paper: did the stop, target or flat-by hit?
    python3 tools/ticket.py result --index 1 --status placed --filled-qty 8 --filled-price 1196.70   # live
    python3 tools/ticket.py fill --symbol RELIANCE --side sell --qty 8 --price 1213.50              # live
    python3 tools/ticket.py flatten --symbol RELIANCE
    python3 tools/ticket.py log

Three gates before anything counts as placed: nse-risk passed THIS exact order
today (fingerprint), you typed an explicit yes for this one order (word for
word; "yes to all", "sure", "ok", or a yes naming another stock is refused),
and, live, you placed it yourself in the Upstox app.

Why the toolkit does not place live orders itself: Upstox's Analytics Token is
read-only, and since 1 April 2026 SEBI/NSE rules require API orders to come
from a registered static IP. Placing in the Upstox app keeps every live order
in your own hands.

Paper fills (data/portfolio.json and the journal):
  entry   market: the latest price when you run paper-fill (Upstox live, else Yahoo,
          which can lag) plus the entry slippage; limit: fills only if the latest
          price is at or below it, at that price (no slippage)
  exits   paper-check walks the 1-minute (Upstox) or 5-minute (Yahoo) candles after
          the entry: a candle whose low reaches the stop exits at the stop, or at the
          candle's open if it opened below it (a gap), minus the stop slippage; a
          candle whose high reaches the target exits at the target (or its open if it
          opened above), minus the target slippage. If one candle touches both, the
          stop counts (conservative). At flat_by the trade closes at that candle's
          open, minus the entry slippage (a market order). Charges come off every exit.
  Slippage: config "slippage" (ndt/slippage.py); every fill line prints the amount.
"""

import argparse
import datetime
import hashlib
import json
import re

import _boot  # noqa: F401
from ndt import bars as B
from ndt import costs, journal, quotes, slippage, upstox
from ndt.clock import OPEN, now_ist, parse_hhmm, parse_now, session
from ndt.instruments import lookup, universe
from ndt.util import NDTError, data_path, inr, load_config, read_json, state_path, write_json

ORDERS = data_path("orders.json")
RISK = state_path("risk.json")
BROKER = state_path("broker.json")
PORTFOLIO = data_path("portfolio.json")
PLAN = data_path("plan.json")
CORE = ("symbol", "side", "qty", "type", "product", "validity", "limit_price", "stop_loss", "take_profit")
YES_WORDS = ("yes", "y", "haan")
BATCH_WORDS = {"all", "every", "everything", "rest", "remaining", "them", "both", "batch", "each", "sab"}
REPLAY_MINUTES = 15
DOUBT_WORDS = {"no", "not", "dont", "don't", "wait", "cancel", "stop", "but", "maybe", "later", "hold", "unless",
               "if", "nahi", "mat"}


def fingerprint(order):
    core = {k: str(order[k]) for k in CORE if order.get(k) is not None}
    return hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def plain(o):
    how = ("limit %s" % o["limit_price"]) if o.get("type") == "limit" else "market"
    s = "%s %s %s, %s, intraday" % (str(o.get("side", "")).upper(), o.get("qty"), o.get("symbol"), how)
    if o.get("stop_loss"):
        s += ", stop-loss %s" % o["stop_loss"]
    if o.get("take_profit"):
        s += ", target %s" % o["take_profit"]
    return s


def amounts(o):
    nums = [_f(o.get(k)) for k in ("qty", "limit_price", "stop_loss", "take_profit")]
    p = o.get("plan") or {}
    nums += [_f(p.get("max_loss")), _f(p.get("entry"))]
    return [n for n in nums if n is not None]


def parse_yes(reply, order, batch_symbols=()):
    raw = (reply or "").strip()
    if not raw:
        return False, "the reply is empty"
    if "?" in raw:
        return False, "the reply is a question, not a yes"
    words = re.findall(r"[a-z']+", raw.lower())
    if not words or words[0] not in YES_WORDS:
        return False, "only a reply that starts with \"yes\" counts (not ok, sure, go, do it)"
    if BATCH_WORDS & set(words):
        return False, "a yes covers one order at a time, not a batch"
    if DOUBT_WORDS & set(words[1:]):
        return False, "the reply has a condition or a doubt in it; ask again"
    sym = str(order.get("symbol", "")).upper()
    tokens = set(re.findall(r"[A-Z][A-Z0-9&\-]{1,19}", raw.upper()))
    known = {s.upper() for s in batch_symbols}
    try:
        known |= set(universe())          # a yes naming ANY other NSE stock is not a yes for this one
    except NDTError:
        pass
    named = tokens & (known - {sym})
    if named:
        return False, "the reply names %s, but this order is for %s" % (", ".join(sorted(named)), sym)
    nums = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", raw)]
    if nums and not any(abs(n - w) < 0.005 for n in nums for w in amounts(order)):
        return False, "the reply says %s, but this order is %s" % (", ".join("%g" % n for n in nums), plain(order))
    return True, "explicit yes for %s" % plain(order)


def load_state():
    return read_json(BROKER, "broker log", required=False) or {"orders": []}


def latest(state, fp, today):
    found = None
    for r in state.get("orders", []):
        if r.get("fingerprint") == fp and r.get("date") == today:
            found = r
    return found


def status_of(order, risk, state, today):
    fp = fingerprint(order)
    if not risk:
        return False, "NOT READY: nse-risk has not checked these orders (run check.py)", None
    if risk.get("date") != today:
        return False, "NOT READY: the risk check is from %s, not today; run check.py again" % risk.get("date"), None
    rv = next((r for r in risk.get("results", []) if r.get("fingerprint") == fp), None)
    if rv is None:
        return False, "NOT READY: this exact order was not in the last risk check (it changed); run check.py again", None
    if rv.get("verdict") != "PASS":
        return False, "BLOCKED by nse-risk: " + "; ".join(rv.get("reasons", [])), rv
    rec = latest(state, fp, today)
    if rec:
        if rec.get("status") == "approved":
            return False, "APPROVED by you at %s, waiting to be placed (paper-fill or the Upstox app)" % rec.get("at"), rv
        return False, "DONE: %s at %s" % (rec.get("status"), rec.get("at")), rv
    return True, "READY: nse-risk PASS, waiting for your yes", rv


def upstox_legs(o):
    """What to place in the Upstox app (or the API body shape, for reference)."""
    key = o.get("instrument_key")
    entry = {"instrument_token": key, "transaction_type": "BUY", "quantity": int(float(o["qty"])), "product": "I",
             "validity": "DAY", "order_type": "LIMIT" if o.get("type") == "limit" else "MARKET",
             "price": float(o["limit_price"]) if o.get("type") == "limit" else 0, "trigger_price": 0}
    stop = {"instrument_token": key, "transaction_type": "SELL", "quantity": int(float(o["qty"])), "product": "I",
            "validity": "DAY", "order_type": "SL-M", "price": 0, "trigger_price": float(o["stop_loss"])}
    tgt = {"instrument_token": key, "transaction_type": "SELL", "quantity": int(float(o["qty"])), "product": "I",
           "validity": "DAY", "order_type": "LIMIT", "price": float(o["take_profit"]), "trigger_price": 0}
    return entry, stop, tgt


def render(o, idx, total, cfg, risk, state, today):
    ready, label, rv = status_of(o, risk, state, today)
    paper = cfg.get("paper", True)
    lines = ["ORDER %d of %d, %s" % (idx, total, "PAPER (simulated fills on real prices)" if paper else
                                     "LIVE: REAL MONEY, you place it in the Upstox app")]
    lines.append("  " + plain(o))
    p = o.get("plan") or {}
    if p.get("max_loss") is not None:
        lines.append("  max loss about %s at the stop incl. slippage and charges (it can fill worse in a fast "
                     "market); about %s after charges and slippage at the target"
                     % (inr(p["max_loss"]), inr(p.get("win_net"), sign=True)))
    if o.get("why"):
        lines.append("  why: " + o["why"])
    lines.append("  " + label)
    for w in (rv or {}).get("warnings", []):
        lines.append("  note: " + w)
    if not paper:
        e, s, t = upstox_legs(o)
        lines.append("  In the Upstox app: 1) BUY %d %s, Intraday, %s. 2) When it fills, SELL %d, Intraday, SL-M "
                     "trigger %.2f. 3) SELL %d, Intraday, LIMIT %.2f. When the stop or the target fills, CANCEL the other."
                     % (e["quantity"], o["symbol"], "Market" if e["order_type"] == "MARKET" else "Limit %.2f" % e["price"],
                        s["quantity"], s["trigger_price"], t["quantity"], t["price"]))
    if ready:
        lines.append("  Reply \"yes\" to %s this one order, or \"no\" to skip it." % ("paper-trade" if paper else "approve"))
    return "\n".join(lines), ready


def get_portfolio(cfg):
    pf = read_json(PORTFOLIO, "portfolio", required=False)
    if pf is None:
        budget = _f(cfg.get("budget"))
        if not budget:
            raise NDTError("no data/portfolio.json and no budget in config.json")
        pf = {"cash": budget, "positions": [], "mode": "paper" if cfg.get("paper", True) else "live"}
    return pf


def apply_fill(cfg, symbol, side, qty, price):
    pf = get_portfolio(cfg)
    qty, price = float(qty), float(price)
    pos = next((p for p in pf.setdefault("positions", []) if p.get("symbol") == symbol), None)
    if side == "buy":
        if pos is None:
            pos = {"symbol": symbol, "qty": 0.0, "avg_price": 0.0}
            pf["positions"].append(pos)
        new_q = pos["qty"] + qty
        pos["avg_price"] = round((pos["avg_price"] * pos["qty"] + price * qty) / new_q, 4)
        pos["qty"] = new_q
        pf["cash"] = round(pf["cash"] - qty * price, 2)
    else:
        if pos is None or pos["qty"] + 1e-9 < qty:
            raise NDTError("cannot record selling %g %s: the portfolio holds %s" % (qty, symbol, pos["qty"] if pos else 0))
        pos["qty"] -= qty
        if pos["qty"] <= 1e-9:
            pf["positions"].remove(pos)
        pf["cash"] = round(pf["cash"] + qty * price, 2)
    write_json(PORTFOLIO, pf)
    return pf


def log(state, rec):
    state.setdefault("orders", []).append(rec)
    write_json(BROKER, state)


def _load(a):
    doc = read_json(ORDERS, "orders file (run nse-budget or ticket.py flatten first)")
    orders = doc.get("orders", doc) if isinstance(doc, dict) else doc
    if not orders:
        raise NDTError("no orders in data/orders.json")
    now = parse_now(getattr(a, "now", None))
    return orders, load_config(), read_json(RISK, "risk", required=False), load_state(), now.date().isoformat(), now


def _pick(orders, i):
    if not i or not 1 <= i <= len(orders):
        raise NDTError("say which order: --index 1 to %d" % len(orders))
    return orders[i - 1]


def cmd_show(a):
    orders, cfg, risk, state, today, now = _load(a)
    blocks, any_ready = [], False
    for i, o in enumerate(orders, 1):
        text, ready = render(o, i, len(orders), cfg, risk, state, today)
        blocks.append(text)
        any_ready = any_ready or ready
    print("\n\n".join(blocks))
    print("\nOne order at a time: a yes covers one ticket, never the batch. Education and tooling, not financial advice.")
    return 0 if any_ready else 1


def cmd_approve(a):
    orders, cfg, risk, state, today, now = _load(a)
    o = _pick(orders, a.index)
    ready, label, rv = status_of(o, risk, state, today)
    if not ready:
        raise NDTError("order %d is not ready: %s" % (a.index, label))
    ok, why = parse_yes(a.reply, o, [x.get("symbol", "") for x in orders])
    if not ok:
        print("Not recorded: %s. Ask again with the ticket for order %d." % (why, a.index))
        return 1
    p = o.get("plan") or {}
    log(state, {"at": now.strftime("%Y-%m-%d %H:%M:%S"), "date": today, "index": a.index,
                "fingerprint": fingerprint(o), "symbol": o["symbol"], "side": o["side"], "qty": o["qty"],
                "kind": (rv or {}).get("kind", "entry"), "max_loss": p.get("max_loss"), "status": "approved",
                "reply": a.reply, "plain": plain(o), "paper": bool(cfg.get("paper", True))})
    print("Recorded your yes for order %d: %s." % (a.index, plain(o)))
    if cfg.get("paper", True):
        print("Paper mode: run ticket.py paper-fill --index %d to fill it at the latest price." % a.index)
    else:
        print("Place it in the Upstox app now (the ticket shows the three orders), then: ticket.py result --index %d "
              "--status placed --filled-qty Q --filled-price P" % a.index)
    return 0


def cmd_decline(a):
    orders, cfg, risk, state, today, now = _load(a)
    o = _pick(orders, a.index)
    log(state, {"at": now.strftime("%Y-%m-%d %H:%M:%S"), "date": today, "index": a.index,
                "fingerprint": fingerprint(o), "symbol": o["symbol"], "side": o["side"], "status": "declined",
                "reply": a.reply or "no", "plain": plain(o)})
    print("Recorded: you said no to order %d (%s). Nothing was sent." % (a.index, plain(o)))
    return 0


def _suggestion_for(sym, today):
    rows = journal.suggestions(symbol=sym, limit=20)
    for r in rows:
        if str(r.get("as_of", "")).startswith(today) and r["kind"] in ("entry", "scan_orb", "scan_daily"):
            return r["id"]
    return None


def cmd_paper_fill(a):
    orders, cfg, risk, state, today, now = _load(a)
    if not cfg.get("paper", True):
        raise NDTError("paper-fill is for paper mode (\"paper\": true in config.json)")
    o = _pick(orders, a.index)
    fp = fingerprint(o)
    rec = latest(state, fp, today)
    if not rec or rec.get("status") != "approved":
        raise NDTError("order %d has no yes recorded today: show the ticket and ask first" % a.index)
    if o["side"] != "buy":
        return _paper_exit_order(o, cfg, state, today, now)
    price, src = paper_price(o["symbol"], cfg, now)
    if o.get("type") == "limit" and price > float(o["limit_price"]) + 1e-9:
        print("Not filled: the latest price %.2f (%s) is above your limit %s. Try paper-fill again later; it stays "
              "approved today." % (price, src, o["limit_price"]))
        return 1
    tick = float(lookup(o["symbol"], need_intraday=False)["tick"])
    e_slip = slippage.amount(price, tick, "entry", cfg) if o.get("type") != "limit" else 0.0
    fill = round(price + e_slip, 2) if o.get("type") != "limit" else min(price, float(o["limit_price"]))
    qty = int(float(o["qty"]))
    apply_fill(cfg, o["symbol"], "buy", qty, fill)
    p = o.get("plan") or {}
    tid = journal.add_trade(suggestion_id=_suggestion_for(o["symbol"], today), mode="paper", symbol=o["symbol"],
                            side="buy", qty=qty, entry_price=fill, entry_time=now.strftime("%Y-%m-%d %H:%M:%S"),
                            stop=float(o["stop_loss"]), target=float(o["take_profit"]),
                            flat_by=p.get("flat_by") or cfg.get("flat_by"), status="open", plan=p)
    sid = _suggestion_for(o["symbol"], today)
    if sid:
        journal.decide(sid, status="traded", note="paper trade #%d" % tid)
    log(state, {"at": now.strftime("%Y-%m-%d %H:%M:%S"), "date": today, "index": a.index, "fingerprint": fp,
                "symbol": o["symbol"], "side": "buy", "qty": o["qty"], "kind": "entry", "max_loss": p.get("max_loss"),
                "status": "placed", "paper": True, "fill_price": fill, "trade_id": tid, "plain": plain(o)})
    slip = fill - float(p.get("entry") or fill)
    print("PAPER FILL: bought %d %s at %.2f (%s price %.2f at %s IST%s)%s." % (
        qty, o["symbol"], fill, src, price, now.strftime("%H:%M:%S"),
        (" + %.2f slippage" % e_slip) if e_slip else "",
        (", %.2f %s the plan's entry" % (abs(slip), "above" if slip > 0 else "below")) if abs(slip) >= 0.01 else ""))
    print("Paper " + slippage.assumption(cfg) + ".")
    print("Paper stop %s and target %s are now watched by: ticket.py paper-check (run it every few minutes, or let "
          "the dashboard do it). Trade #%d in the journal." % (o["stop_loss"], o["take_profit"], tid))
    return 0


def paper_price(sym, cfg, now):
    """(price, source) for a paper fill. Live: the latest quote. A --now replay (more than
    REPLAY_MINUTES from the real clock): the close of the last 5-minute bar closed by then,
    so a replayed fill is never priced at today's quote."""
    if abs((now_ist() - now).total_seconds()) > REPLAY_MINUTES * 60:
        doc = B.day_bars(sym, now.date(), "5m", now=now, source=cfg.get("data_source", "auto"))
        if not doc["bars"]:
            raise NDTError("replay at %s: no closed 5-minute bar of %s yet" % (now.strftime("%Y-%m-%d %H:%M"), sym))
        b = doc["bars"][-1]
        return b["c"], "replay: %s bar closing %s" % (doc["source"], b["end"].strftime("%H:%M"))
    q, errs = quotes.get([sym], cfg.get("data_source", "auto"))
    if sym not in q:
        raise NDTError("no price for %s: %s" % (sym, "; ".join(errs)))
    return q[sym]["price"], q[sym]["source"]


def _paper_exit_order(o, cfg, state, today, now):
    quote, _ = paper_price(o["symbol"], cfg, now)
    price = slippage.exit_fill(quote, float(lookup(o["symbol"], need_intraday=False)["tick"]), cfg)
    for t in journal.trades(status="open"):
        if t["symbol"] == o["symbol"] and t["mode"] == "paper":
            _close_trade(t, price, now, "flatten", cfg)
    log(state, {"at": now.strftime("%Y-%m-%d %H:%M:%S"), "date": today, "fingerprint": fingerprint(o),
                "symbol": o["symbol"], "side": "sell", "qty": o["qty"], "kind": "exit", "status": "placed",
                "paper": True, "fill_price": price, "plain": plain(o)})
    print("PAPER: sold %s %s at %.2f (price %.2f minus %.2f slippage; %s)." % (
        o["qty"], o["symbol"], price, quote, round(quote - price, 2), slippage.assumption(cfg)))
    return 0


def _close_trade(t, price, when, reason, cfg):
    qty = int(t["qty"])
    gross, ch, net = costs.net_pnl(qty, t["entry_price"], price, cfg)
    try:
        apply_fill(cfg, t["symbol"], "sell", qty, price)
    except NDTError:
        pass
    journal.update_trade(t["id"], exit_price=round(price, 2), exit_time=when.strftime("%Y-%m-%d %H:%M:%S"),
                         exit_reason=reason, charges=ch, pnl_gross=gross, pnl_net=net, status="closed")
    if t.get("suggestion_id"):
        try:
            journal.decide(t["suggestion_id"], outcome={"trade_id": t["id"], "exit": reason, "pnl_net": net})
        except NDTError:
            pass
    return gross, ch, net


def simulate_exit(t, bars, flat_by, tick=None, cfg=None):
    """Walk candles after the entry. -> (price, time, reason) or None if still open.
    With a tick, each exit price is less that leg's slippage (ndt/slippage.py)."""
    entry_t = datetime.datetime.strptime(t["entry_time"], "%Y-%m-%d %H:%M:%S")
    stop, target = float(t["stop"]), float(t["target"])

    def less(p, leg):
        return slippage.exit_fill(p, tick, cfg, leg) if tick else p
    for b in bars:
        if b["t"] < entry_t.replace(second=0) or b["end"] <= entry_t:
            continue
        if b["t"].time() >= flat_by:
            return less(b["o"], "entry"), b["t"], "flat-by %s" % flat_by.strftime("%H:%M")
        if b["l"] <= stop:
            return (less(min(stop, b["o"]), "stop"), b["t"], "stop" + (" (gap below)" if b["o"] < stop else ""))
        if b["h"] >= target:
            return (less(max(target, b["o"]), "target"), b["t"], "target" + (" (gap above)" if b["o"] > target else ""))
    return None


def cmd_paper_check(a):
    cfg = load_config()
    now = parse_now(a.now)
    open_trades = [t for t in journal.trades(status="open") if t["mode"] == "paper"]
    if not open_trades:
        print("No open paper trades.")
        return 1
    state = load_state()
    closed = 0
    for t in open_trades:
        day = datetime.datetime.strptime(t["entry_time"], "%Y-%m-%d %H:%M:%S").date()
        flat_by = parse_hhmm(t.get("flat_by") or cfg.get("flat_by") or "15:05", "flat_by")
        interval = "1m" if upstox.has_token() else "5m"
        try:
            doc = B.day_bars(t["symbol"], day, interval, now=now, source=cfg.get("data_source", "auto"))
        except NDTError as e:
            print("%s: could not read candles: %s" % (t["symbol"], e))
            continue
        tick = float(lookup(t["symbol"], need_intraday=False)["tick"])
        hit = simulate_exit(t, doc["bars"], flat_by, tick, cfg)
        if hit is None and (now.date() > day or now.time() >= flat_by):
            # past flat-by (or a later day) with no candle at/after it in the data: use the last close
            if doc["bars"]:
                lb = doc["bars"][-1]
                hit = (slippage.exit_fill(lb["c"], tick, cfg), lb["t"],
                       "flat-by (last candle %s)" % lb["t"].strftime("%H:%M"))
        if hit is None:
            last = doc["bars"][-1]["c"] if doc["bars"] else None
            print("%s paper trade #%d open: bought %d at %.2f, stop %.2f, target %.2f%s (%s candles)." % (
                t["symbol"], t["id"], t["qty"], t["entry_price"], t["stop"], t["target"],
                (", last %.2f" % last) if last else "", doc["source"]))
            continue
        price, when, reason = hit
        gross, ch, net = _close_trade(t, round(price, 2), when, reason, cfg)
        log(state, {"at": now.strftime("%Y-%m-%d %H:%M:%S"), "date": day.isoformat(), "symbol": t["symbol"],
                    "side": "sell", "qty": str(t["qty"]), "kind": "exit", "status": "filled", "paper": True,
                    "fill_price": round(price, 2), "reason": reason, "trade_id": t["id"]})
        closed += 1
        print("PAPER EXIT %s #%d: %s at %.2f after slippage (%s IST). Gross %s, charges %s, net %s." % (
            t["symbol"], t["id"], reason, price, when.strftime("%H:%M"), inr(gross, sign=True), inr(ch),
            inr(net, sign=True)))
        print("  " + slippage.assumption(cfg) + ".")
    return 0 if closed else 1


def cmd_result(a):
    orders, cfg, risk, state, today, now = _load(a)
    o = _pick(orders, a.index)
    fp = fingerprint(o)
    rec = latest(state, fp, today)
    if not rec or rec.get("status") != "approved":
        raise NDTError("order %d has no yes recorded today; a result can only follow an approval" % a.index)
    new = {"at": now.strftime("%Y-%m-%d %H:%M:%S"), "date": today, "index": a.index, "fingerprint": fp,
           "symbol": rec["symbol"], "side": rec["side"], "qty": rec.get("qty"), "kind": rec.get("kind"),
           "max_loss": rec.get("max_loss"), "status": a.status, "plain": rec["plain"], "paper": False}
    if a.broker_id:
        new["broker_order_id"] = a.broker_id
    if a.note:
        new["note"] = a.note
    log(state, new)
    print("Recorded order %d as %s." % (a.index, a.status))
    if a.status == "placed" and a.filled_qty and a.filled_price:
        apply_fill(cfg, rec["symbol"], rec["side"], a.filled_qty, a.filled_price)
        p = o.get("plan") or {}
        tid = journal.add_trade(mode="live", symbol=rec["symbol"], side=rec["side"], qty=int(float(a.filled_qty)),
                                entry_price=float(a.filled_price), entry_time=now.strftime("%Y-%m-%d %H:%M:%S"),
                                stop=_f(o.get("stop_loss")), target=_f(o.get("take_profit")),
                                flat_by=p.get("flat_by"), status="open", plan=p,
                                suggestion_id=_suggestion_for(rec["symbol"], today))
        print("Added the fill to data/portfolio.json and the journal (trade #%d)." % tid)
    return 0


def cmd_fill(a):
    cfg = load_config()
    now = parse_now(a.now)
    sym = a.symbol.upper()
    apply_fill(cfg, sym, a.side, a.qty, a.price)
    state = load_state()
    log(state, {"at": now.strftime("%Y-%m-%d %H:%M:%S"), "date": now.date().isoformat(), "status": "filled",
                "symbol": sym, "side": a.side, "qty": a.qty, "fill_price": float(a.price), "paper": False})
    if a.side == "sell":
        for t in journal.trades(status="open"):
            if t["symbol"] == sym and t["mode"] == "live":
                gross, ch, net = _close_trade(t, float(a.price), now, a.reason or "sell", cfg)
                print("Closed live trade #%d: gross %s, charges about %s, net %s." % (t["id"], inr(gross, sign=True),
                                                                                    inr(ch), inr(net, sign=True)))
    print("Recorded %s %s %s at %.2f." % (a.side, a.qty, sym, float(a.price)))
    return 0


def cmd_flatten(a):
    cfg = load_config()
    sym = a.symbol.upper()
    now = parse_now(a.now)
    pf = read_json(PORTFOLIO, "portfolio", required=False) or {}
    qty = a.qty or sum(p.get("qty", 0) for p in pf.get("positions", []) if p.get("symbol") == sym)
    if not qty or float(qty) <= 0:
        raise NDTError("nothing to flatten: no %s in data/portfolio.json (give --qty if you hold some)" % sym)
    row = lookup(sym, need_intraday=False)
    order = {"symbol": sym, "side": "sell", "qty": str(int(float(qty))), "type": "market", "product": "I",
             "validity": "DAY", "instrument_key": row["key"],
             "why": "flat by %s IST: closes the %s day trade before the broker's square-off" % (
                 cfg.get("flat_by") or "15:05", sym)}
    write_json(ORDERS, {"created_by": "nse-broker", "created_at": now.strftime("%Y-%m-%d %H:%M:%S IST"),
                        "status": "proposed", "paper": bool(cfg.get("paper", True)), "orders": [order]})
    print("Flatten %s: %s. Wrote data/orders.json." % (sym, plain(order)))
    print("Next: check.py (an exit is never blocked by the day limits), ticket.py show, then your yes.")
    if not cfg.get("paper", True):
        print("Live: cancel the open stop-loss and target orders in the Upstox app first, or they will sell again.")
    return 0


def cmd_log(a):
    state = load_state()
    today = now_ist().date().isoformat()
    rows = [r for r in state.get("orders", []) if a.all or r.get("date") == today]
    if not rows:
        print("No decisions recorded%s." % ("" if a.all else " today"))
        return 1
    for r in rows:
        print("%s  %-9s %s%s%s" % (r.get("at"), r.get("status"), r.get("plain") or "%s %s %s" % (
            r.get("side"), r.get("qty"), r.get("symbol")),
            (' reply "%s"' % r["reply"]) if r.get("reply") else "",
            (" at %.2f" % r["fill_price"]) if r.get("fill_price") else ""))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    for name in ("show", "approve", "decline", "paper-fill", "result"):
        p = sub.add_parser(name)
        p.add_argument("--now")
        if name != "show":
            p.add_argument("--index", type=int, required=True)
        if name in ("approve", "decline"):
            p.add_argument("--reply", required=(name == "approve"))
        if name == "result":
            p.add_argument("--status", required=True, choices=["placed", "denied", "failed"])
            p.add_argument("--broker-id")
            p.add_argument("--note")
            p.add_argument("--filled-qty")
            p.add_argument("--filled-price")
    p = sub.add_parser("paper-check")
    p.add_argument("--now")
    p = sub.add_parser("fill")
    p.add_argument("--symbol", required=True)
    p.add_argument("--side", required=True, choices=["buy", "sell"])
    p.add_argument("--qty", required=True)
    p.add_argument("--price", required=True)
    p.add_argument("--reason")
    p.add_argument("--now")
    p = sub.add_parser("flatten")
    p.add_argument("--symbol", required=True)
    p.add_argument("--qty")
    p.add_argument("--now")
    p = sub.add_parser("log")
    p.add_argument("--all", action="store_true")
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    return {"show": cmd_show, "approve": cmd_approve, "decline": cmd_decline, "paper-fill": cmd_paper_fill,
            "paper-check": cmd_paper_check, "result": cmd_result, "fill": cmd_fill, "flatten": cmd_flatten,
            "log": cmd_log}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
