#!/usr/bin/env python3
"""Exit Planner (nse-exit): sets the stop and the target BEFORE you enter.
Long side only. It never places an order.

    python3 tools/exit.py plan                                  # from data/entry.json: or-mid stop, 2R target
    python3 tools/exit.py plan --stop or-mid --target 1.5R --write
    python3 tools/exit.py plan --symbol RELIANCE --entry 1201.60 --or-high 1199.00 --or-low 1183.00
    python3 tools/exit.py plan --stop atr:1.5                   # needs the session's bars
    python3 tools/exit.py show                                  # the current data/plan.json

Stops (a long's stop rounds DOWN to the stock's tick size, away from the entry):
  or-mid     the opening-range midpoint (the default for an orb entry)
  or-low     the opening-range low
  price:X    your price          pct:X   X percent under the entry
  atr:K      K times the 14-bar ATR under the entry, on the session's bars up
             to the entry bar (fewer than 14 bars: all of them, and it says so)
Targets (rounded to the nearest tick): 2R (default), 1R, 1.5R ... or price:X.

Every price is a multiple of the stock's NSE tick size (Rs 0.01, 0.05, 0.10,
0.50 or 1.00 depending on the price; from Upstox's daily instrument list), or
the exchange rejects the order. Refused, with the reason: a stop at or above the
entry, a target at or below it, a risk under 0.05% of the price or under two
ticks, an entry.json that has not triggered (unless you give --entry).

flat_by (default 15:05 IST, config "flat_by"): out by then, win or lose. Upstox
squares off intraday positions itself at 15:10 (stocks with F&O) or 15:25 (the
rest) and charges a fee for it, so flat_by must be before 15:10.

The plan also shows the Indian charges (brokerage, STT, exchange, SEBI, stamp,
GST) for the size your max loss allows, and the reward:risk AFTER charges and
slippage (config "slippage", ndt/slippage.py: a market entry fills a little above
the entry, the SL-M stop a little below the stop; the assumption is printed).
A stop is a plan, not a guarantee: a gap or a fast market can fill past it.
"""

import argparse
import datetime
import re

import _boot  # noqa: F401
from ndt import bars as B
from ndt import slippage
from ndt.clock import clock12, hm, now_ist, parse_clock, parse_hhmm, parse_now, session
from ndt.instruments import lookup
from ndt.util import D, NDTError, data_path, inr, load_config, num, read_json, to_tick, write_json

PLAN = data_path("plan.json")
ENTRY = data_path("entry.json")
ATR_BARS = 14
MIN_RISK_PCT = 0.05
NOTE = "A stop is a plan, not a guarantee: a gap or a fast market can fill past it."
BROKER_SQUARE_OFF = datetime.time(15, 10)


def parse_stop(text):
    t = str(text).strip().lower()
    if t in ("or-mid", "or_mid", "mid"):
        return "or_mid", None
    if t in ("or-low", "or_low", "low"):
        return "or_low", None
    m = re.match(r"^(price|pct|atr):\s*(?:rs\.?)?\s*([0-9][0-9,]*\.?[0-9]*)$", t)
    if not m:
        raise NDTError("--stop is or-mid, or-low, price:X, pct:X or atr:K (got %r)" % text)
    kind, val = m.group(1), float(m.group(2).replace(",", ""))
    if val <= 0:
        raise NDTError("--stop %s needs a number above 0" % kind)
    if kind == "pct" and val >= 100:
        raise NDTError("--stop pct:X needs X under 100")
    return kind, val


def parse_target(text):
    t = str(text).strip()
    m = re.match(r"^([0-9]*\.?[0-9]+)\s*[Rr]$", t)
    if m:
        r = float(m.group(1))
        if r <= 0:
            raise NDTError("--target needs an R multiple above 0")
        return "r", r
    m = re.match(r"^price:\s*(?:rs\.?)?\s*([0-9][0-9,]*\.?[0-9]*)$", t.lower())
    if m:
        return "price", float(m.group(1).replace(",", ""))
    raise NDTError("--target is 2R, 1R, 1.5R ... or price:X (got %r)" % text)


def compute(entry, tick, stop_rule, stop_param, target_rule, target_param, or_high=None, or_low=None,
            atr=None, atr_bars=None):
    """Stop, target and risk, exact to the tick."""
    e = to_tick(entry, tick, "nearest")
    if e <= 0:
        raise NDTError("the entry price must be above 0")
    detail = ""
    if stop_rule in ("or_mid", "or_low"):
        if or_high is None or or_low is None:
            raise NDTError("an %s stop needs the opening range (--or-high and --or-low)" % stop_rule.replace("_", "-"))
        oh, ol = float(or_high), float(or_low)
        if oh <= ol:
            raise NDTError("the opening-range high %.2f must be above its low %.2f" % (oh, ol))
        if stop_rule == "or_mid":
            raw = (D(oh) + D(ol)) / 2
            label = "opening-range midpoint"
            detail = "(%.2f + %.2f) / 2 = %s" % (oh, ol, num(raw))
        else:
            raw, label = D(ol), "opening-range low"
    elif stop_rule == "price":
        raw, label = D(stop_param), "your price"
    elif stop_rule == "pct":
        raw = D(e) * (1 - D(stop_param) / 100)
        label = "%s%% under the entry" % num(stop_param)
        detail = "%.2f x (1 - %s%%) = %s" % (e, num(stop_param), num(raw))
    elif stop_rule == "atr":
        if atr is None:
            raise NDTError("an atr stop needs the session's bars")
        raw = D(e) - D(stop_param) * D(round(atr, 6))
        label = "%s x ATR(%d) under the entry" % (num(stop_param), atr_bars)
        detail = "ATR %.4f over %d bars%s" % (atr, atr_bars, " (fewer than 14 so far)" if atr_bars < ATR_BARS else "")
    else:
        raise NDTError("unknown stop rule %r" % stop_rule)
    stop = to_tick(raw, tick, "down")
    if D(stop) != raw:
        detail = (detail + ", rounded down to the %.2f tick" % tick) if detail else \
            "%s rounded down to the %.2f tick" % (num(raw), tick)
    if stop >= e:
        raise NDTError("the stop %.2f (%s) is at or above the entry %.2f: a long's stop goes under the entry"
                       % (stop, label, e))
    if stop <= 0:
        raise NDTError("the stop works out to %.2f: pick a stop above 0" % stop)
    risk = round(e - stop, 2)
    floor_pct = e * MIN_RISK_PCT / 100.0
    if risk + 1e-9 < floor_pct or risk + 1e-9 < 2 * tick:
        raise NDTError("the stop is %.2f under the entry: under %s (0.05%% of the price) or two ticks (%.2f). "
                       "Too tight to survive the spread; widen it." % (risk, "%.2f" % floor_pct, 2 * tick))
    if target_rule == "r":
        target = to_tick(D(e) + D(target_param) * D(risk), tick, "nearest")
        t_label = "%sR (%s times the risk)" % (num(target_param), num(target_param))
    else:
        target = to_tick(target_param, tick, "nearest")
        t_label = None
    if target <= e:
        raise NDTError("the target %.2f is at or below the entry %.2f: a long's target goes above it" % (target, e))
    rr = round((target - e) / risk, 2)
    if t_label is None:
        t_label = "your price (%sR)" % num(rr)
    return {"entry": e, "stop": stop, "stop_label": label, "stop_detail": detail, "target": target,
            "target_r": float(target_param) if target_rule == "r" else rr, "target_label": t_label,
            "risk": risk, "reward_risk": rr}


def atr_of(bars, n=ATR_BARS):
    trs, prev = [], None
    for b in bars:
        tr = b["h"] - b["l"]
        if prev is not None:
            tr = max(tr, abs(b["h"] - prev), abs(b["l"] - prev))
        trs.append(tr)
        prev = b["c"]
    use = trs[-n:]
    return sum(use) / len(use), len(use)


def charges_view(plan, cfg):
    """Charges and slippage for the share count your max loss allows (what nse-budget will size)."""
    max_loss = cfg.get("max_loss_per_trade_inr")
    try:
        max_loss = float(max_loss)
    except (TypeError, ValueError):
        return None
    risk = plan["risk_per_share"]
    tick = float(plan.get("tick") or 0.05)
    qty = slippage.max_qty(max_loss, plan["entry"], plan["stop"], tick, cfg) if risk > 0 else 0
    if qty <= 0:
        return {"qty": 0, "note": "one share risks more than your max loss per trade once charges and slippage are "
                                  "added", "slippage": slippage.assumption(cfg)}
    m = slippage.trade_money(qty, plan["entry"], plan["stop"], plan["target"], tick, cfg)
    return {"qty": qty, "charges_at_target": m["charges_at_target"], "charges_at_stop": m["charges_at_stop"],
            "slippage_at_target": m["slippage_at_target"], "slippage_at_stop": m["slippage_at_stop"],
            "net_at_target": m["win_net"], "net_at_stop": -m["loss_net"],
            "reward_risk_net": round(m["win_net"] / m["loss_net"], 2) if m["loss_net"] > 0 else None,
            "charges_pct_of_risk": round(100.0 * m["charges_at_stop"] / (qty * risk), 1) if qty * risk > 0 else None,
            "fills": m["fills"], "slippage": slippage.assumption(cfg, m["fills"])}


def resolve_flat_by(day, explicit, cfg, entry_time):
    t = parse_hhmm(explicit or cfg.get("flat_by") or "15:05", "--flat-by" if explicit else "flat_by")
    s = session(day) if day else None
    warn = None
    if s:
        if t >= s["close"]:
            raise NDTError("flat_by %s is at or after the %s close" % (hm(t), hm(s["close"])))
    if t >= BROKER_SQUARE_OFF:
        warn = ("flat_by %s is at or after 15:10, when Upstox starts squaring off stocks with F&O (with a fee): "
                "15:05 is safer" % hm(t))
    if entry_time and entry_time >= t:
        raise NDTError("the entry at %s is at or after your flat-by %s: no time left to hold it"
                       % (clock12(entry_time), hm(t)))
    return hm(t), warn


def gather(a):
    if a.symbol and a.from_path:
        raise NDTError("use --from or --symbol, not both")
    if a.symbol:
        if a.entry is None:
            raise NDTError("--symbol needs --entry PRICE")
        if (a.or_high is None) != (a.or_low is None):
            raise NDTError("give both --or-high and --or-low, or neither")
        return {"symbol": a.symbol.upper(), "entry": a.entry, "setup": a.setup or ("orb" if a.or_high else "level"),
                "date": a.date, "entry_time": a.time, "entry_bar": a.entry_bar, "interval": a.interval or "5m",
                "or_high": a.or_high, "or_low": a.or_low, "or_minutes": a.or_minutes, "source": "flags"}
    path = a.from_path or ENTRY
    doc = read_json(path, "entry (run nse-entry first, or give --symbol and --entry)")
    if doc.get("status") != "triggered" and a.entry is None:
        raise NDTError("%s says %s is %s, not triggered: plan once it triggers, or give --entry PRICE to plan ahead"
                       % ("data/entry.json", doc.get("symbol"), doc.get("status") or "unknown"))
    orr = doc.get("opening_range") or {}
    return {"symbol": str(doc.get("symbol") or "").upper(), "entry": a.entry if a.entry is not None else doc.get("price"),
            "setup": a.setup or doc.get("setup") or "orb", "date": a.date or doc.get("date"),
            "entry_time": a.time or (doc.get("time") if a.entry is None else None),
            "entry_bar": a.entry_bar if a.entry_bar is not None else (doc.get("bar_index") if a.entry is None else None),
            "interval": a.interval or doc.get("interval") or "5m",
            "or_high": a.or_high if a.or_high is not None else orr.get("high"),
            "or_low": a.or_low if a.or_low is not None else orr.get("low"),
            "or_minutes": orr.get("minutes") or a.or_minutes, "source": "data/entry.json"}


def build_plan(a, now):
    info = gather(a)
    cfg = load_config()
    row = lookup(info["symbol"])
    tick = float(row["tick"])
    stop_text = a.stop
    if not stop_text:
        if info["setup"] != "orb":
            raise NDTError("a %s setup has no opening-range stop to default to: give --stop price:X, pct:X or atr:K"
                           % info["setup"])
        stop_text = "or-mid"
    stop_rule, stop_param = parse_stop(stop_text)
    target_rule, target_param = parse_target(a.target or "2R")
    day = datetime.date.fromisoformat(str(info["date"])) if info["date"] else now.date()
    entry_time = parse_clock(info["entry_time"], "the entry time") if info["entry_time"] else None
    atr = atr_n = None
    if stop_rule == "atr":
        doc = B.day_bars(info["symbol"], day, info["interval"], now=now, source=a.source, offline=a.offline)
        bars = [b for b in doc["bars"] if info["entry_bar"] is None or b["slot"] <= info["entry_bar"]]
        if len(bars) < 3:
            raise NDTError("an atr stop needs at least 3 closed bars by the entry; found %d" % len(bars))
        atr, atr_n = atr_of(bars)
    c = compute(info["entry"], tick, stop_rule, stop_param, target_rule, target_param, info["or_high"],
                info["or_low"], atr, atr_n)
    flat_by, flat_warn = resolve_flat_by(day, a.flat_by, cfg, entry_time)
    orr = None
    if info["or_high"] is not None and info["or_low"] is not None:
        orr = {"high": float(info["or_high"]), "low": float(info["or_low"]), "minutes": int(info["or_minutes"] or 15)}
    plan = {"created_by": "nse-exit", "symbol": info["symbol"], "name": row.get("name"), "side": "buy",
            "date": day.isoformat(), "setup": info["setup"], "entry": c["entry"],
            "entry_time": clock12(entry_time) if entry_time else None, "entry_bar": info["entry_bar"],
            "interval": info["interval"], "opening_range": orr, "tick": tick, "fno": row.get("fno"),
            "stop": c["stop"], "stop_rule": stop_rule, "stop_label": c["stop_label"], "stop_detail": c["stop_detail"],
            "target": c["target"], "target_r": c["target_r"], "target_label": c["target_label"],
            "risk_per_share": c["risk"], "reward_risk": c["reward_risk"], "flat_by": flat_by,
            "created_at": now.strftime("%Y-%m-%d %H:%M:%S IST"), "note": NOTE}
    if atr is not None:
        plan["atr"] = round(atr, 4)
        plan["atr_bars"] = atr_n
    plan["charges"] = charges_view(plan, cfg)
    warnings = []
    if flat_warn:
        warnings.append(flat_warn)
    mrr = cfg.get("min_reward_risk")
    ch = plan["charges"] or {}
    if mrr is not None:
        rr_check = ch.get("reward_risk_net") if cfg.get("reward_risk_after_charges", True) else c["reward_risk"]
        if rr_check is not None and rr_check < float(mrr):
            warnings.append("reward:risk %s is under your min_reward_risk %s: nse-risk will block it"
                            % (rr_check, num(mrr)) + (" (after charges and slippage)"
                                                      if cfg.get("reward_risk_after_charges", True) else ""))
    if ch.get("charges_pct_of_risk") and ch["charges_pct_of_risk"] > 25:
        warnings.append("charges are %.0f%% of the loss at the stop: the stop is tight for this price, so costs "
                        "eat a big share of every trade" % ch["charges_pct_of_risk"])
    if day != now.date():
        warnings.append("this plan is for %s, not today (%s)" % (day.isoformat(), now.date().isoformat()))
    return plan, warnings


def describe(plan):
    day = datetime.date.fromisoformat(plan["date"])
    setup = {"orb": "opening-range breakout", "level": "close above a level"}.get(plan["setup"], plan["setup"])
    pct = 100.0 * plan["risk_per_share"] / plan["entry"]
    when = (" at %s" % plan["entry_time"]) if plan.get("entry_time") else ""
    if plan.get("entry_bar") is not None and when:
        when += " (bar %d)" % plan["entry_bar"]
    out = ["Exit plan: %s long, %s, %s, tick %.2f" % (plan["symbol"], day.strftime("%a %Y-%m-%d"), setup, plan["tick"])]
    out.append("  Entry         %.2f%s" % (plan["entry"], when))
    out.append("  Stop          %.2f  %s%s" % (plan["stop"], plan["stop_label"],
                                              (": " + plan["stop_detail"]) if plan.get("stop_detail") else ""))
    out.append("  Target        %.2f  %s" % (plan["target"], plan["target_label"]))
    out.append("  Risk a share  %.2f (%.2f%% of the entry)" % (plan["risk_per_share"], pct))
    out.append("  Reward:risk   %s before charges" % num(plan["reward_risk"]))
    ch = plan.get("charges") or {}
    if ch.get("qty"):
        out.append("  Charges       for %d shares (what your max loss allows): about %s if it hits the target, "
                   "%s at the stop" % (ch["qty"], inr(ch["charges_at_target"]), inr(ch["charges_at_stop"])))
        if ch.get("slippage"):
            out.append("  Slippage      %s (%s at the stop for %d shares)" % (
                ch["slippage"].replace("slippage assumed", "assumed", 1), inr(ch.get("slippage_at_stop")), ch["qty"]))
        out.append("  After charges and slippage: target %s, stop %s, reward:risk %s" % (
            inr(ch["net_at_target"], sign=True), inr(ch["net_at_stop"]), ch["reward_risk_net"]))
    elif ch.get("note"):
        out.append("  Charges       " + ch["note"])
    out.append("  Flat by       %s IST, win or lose: no overnight hold%s" % (
        plan["flat_by"], " (F&O stock: Upstox squares off at 15:10)" if plan.get("fno") else ""))
    out.append("Set before the entry. If price hits the stop, you are out; never move it further away.")
    out.append(NOTE)
    return out


def cmd_plan(a):
    now = parse_now(a.now)
    plan, warnings = build_plan(a, now)
    if a.write:
        write_json(a.write, plan)
    if a.json:
        import json
        print(json.dumps(dict(plan, warnings=warnings), indent=2))
        return 0
    for line in describe(plan):
        print(line)
    for w in warnings:
        print("Note: " + w + ".")
    if a.write:
        print("Wrote data/plan.json.")
    print("Next: nse-timemachine replays it, then nse-budget sizes it. Nothing was placed.")
    return 0


def cmd_show(a):
    plan = read_json(a.plan, "plan (make one: exit.py plan --write)")
    for line in describe(dict({"setup": "orb", "stop_label": "", "target_label": "", "tick": 0.05}, **plan)):
        print(line)
    if plan.get("date") != now_ist().date().isoformat():
        print("Note: this plan is for %s, not today." % plan.get("date"))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("plan")
    p.add_argument("--from", dest="from_path")
    p.add_argument("--symbol")
    p.add_argument("--entry", type=float)
    p.add_argument("--or-high", type=float)
    p.add_argument("--or-low", type=float)
    p.add_argument("--or-minutes", type=int, default=15)
    p.add_argument("--setup", choices=["orb", "level"])
    p.add_argument("--date")
    p.add_argument("--time", help="entry time, e.g. 9:35 AM")
    p.add_argument("--entry-bar", type=int)
    p.add_argument("--interval", choices=["5m", "1m"])
    p.add_argument("--stop")
    p.add_argument("--target")
    p.add_argument("--flat-by")
    p.add_argument("--source", default="auto", choices=["auto", "upstox", "yahoo"])
    p.add_argument("--offline")
    p.add_argument("--now")
    p.add_argument("--write", nargs="?", const=PLAN)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("show")
    p.add_argument("--plan", default=PLAN)
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    return {"plan": cmd_plan, "show": cmd_show}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
