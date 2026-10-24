#!/usr/bin/env python3
"""Risk Manager (nse-risk): checks every proposed order against your limits. No network.

    python3 tools/check.py                         # data/orders.json; records data/state/risk.json
    python3 tools/check.py --now "2026-10-23 09:40"
    python3 tools/check.py --no-write --json

An ENTRY opens or adds to a position. An EXIT only reduces what you hold:
getting out must always be possible, so an exit is checked for format, asset
and short selling only; every other rule becomes a warning for it.

Blocks an order:
  format      bad symbol, side, qty (whole shares), type, a limit with no price,
              a price that is not a multiple of the stock's tick size, product
              not I (intraday)
  asset       not an NSE series-EQ stock in data/universe.json (BE/BZ/SME/ETF/F&O)
  short       selling more than you hold (allow_short false)
Blocks an entry, on top:
  blocked     on your "blocked" list
  size        under min_order_inr or over max_order_inr
  position    over max_position_pct of the account
  cash        dips into the cash buffer, or would need margin (no leverage)
  stop        no stop (require_stop) or a stop not below the entry
  loss        qty x (entry - stop) + slippage + round-trip charges over
              max_loss_per_trade_inr. The entry is the limit price, else the HIGHER
              of the plan's entry and a fresh price (under 15 minutes old) from
              data/prices.json. Slippage: config "slippage" (ndt/slippage.py, the
              same numbers nse-budget used; a limit entry has no entry slippage)
  reward:risk under min_reward_risk (after charges and slippage by default)
  daily loss  today's entries' max losses plus this one over max_daily_loss_inr
  trades      max_trades_per_day entries already placed today
  window      before no_entries_before / after no_entries_after (IST), the market
              closed, or a special (non-09:15) session
  circuit     the target above the upper circuit, the stop below the lower
              circuit, or the price within circuit_buffer_pct of a circuit limit.
              Upstox quotes in data/prices.json give the exchange's limits. Without
              them the limits are ESTIMATED from NSE's price band (sec_list.csv) and a
              fresh previous close: a target or stop within a tick of an estimate is
              a warning, clearly past it a block. "No Band" stocks (F&O, dynamic
              bands): nothing is estimated, a warning
  duplicate   the same symbol and side twice in a batch, or already placed today
  daily limit max_orders_per_day orders placed today
  series      not in series EQ in today's NSE sec_list.csv (it overrides the universe file)
  surveillance on NSE's GSM list; on an ASM list only with "asm_policy": "block" (the
              default "warn" shows the ASM stage as a warning). ndt/surveillance.py.
              A list that is missing or not from today is a warning at the top.
Verdicts go to data/state/risk.json with a fingerprint of each exact order, so
nse-broker only treats an order as ready if THIS order passed today.
Exit code 0 when every order passes, 1 when any is blocked.
"""

import argparse
import datetime
import hashlib
import json

import _boot  # noqa: F401
from ndt import slippage, surveillance
from ndt.clock import hm, market_status, now_ist, parse_hhmm, parse_now, session
from ndt.instruments import universe
from ndt.util import NDTError, data_path, inr, load_config, num, on_tick, read_json, state_path, write_json

ORDERS = data_path("orders.json")
PRICES = data_path("prices.json")
PORTFOLIO = data_path("portfolio.json")
BROKER = state_path("broker.json")
RISK = state_path("risk.json")
CORE = ("symbol", "side", "qty", "type", "product", "validity", "limit_price", "stop_loss", "take_profit")
FRESH_MINUTES = 15
EPS = 0.005


def fingerprint(order):
    """Same function in tools/ticket.py: the exact order that was checked."""
    core = {k: str(order[k]) for k in CORE if order.get(k) is not None}
    return hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def load_prices(doc, now):
    """{SYM: (price, fresh, detail)}."""
    out = {}
    for s, p in ((doc or {}).get("prices") or {}).items():
        d = ((doc or {}).get("detail") or {}).get(s) or {}
        fresh = False
        t = d.get("time_ist") or d.get("fetched_ist")
        try:
            when = datetime.datetime.strptime(str(t)[:19], "%Y-%m-%d %H:%M:%S")
            fresh = -60 <= (now - when).total_seconds() <= FRESH_MINUTES * 60
        except (TypeError, ValueError):
            pass
        if _f(p):
            out[s.upper()] = (float(p), fresh, d)
    return out


def account(cfg, portfolio, prices):
    warns = []
    if portfolio is None:
        budget = _f(cfg.get("budget"))
        if not budget:
            raise NDTError("no data/portfolio.json and no budget in config.json: nothing to check the orders against")
        return {"cash": budget, "shares": {}, "values": {}}, warns
    cash = _f(portfolio.get("cash"))
    if cash is None:
        raise NDTError("data/portfolio.json needs a \"cash\" number")
    shares, values = {}, {}
    for p in portfolio.get("positions", []):
        t = str(p.get("symbol") or "").upper()
        n = _f(p.get("qty")) or 0
        shares[t] = shares.get(t, 0) + n
        if t in prices:
            values[t] = shares[t] * prices[t][0]
        else:
            values[t] = shares[t] * (_f(p.get("avg_price")) or 0)
            warns.append("no price for %s: valued at its average buy price" % t)
    return {"cash": cash, "shares": shares, "values": values}, warns


def placed_today(state, today):
    return [r for r in (state or {}).get("orders", []) if r.get("status") == "placed" and r.get("date") == today]


def window_reasons(now, cfg):
    d = now.date()
    s = session(d)
    if not s:
        st = market_status(now)
        return ["window: the market is closed today (%s)" % st["reason"]]
    if s["kind"] != "regular":
        return ["window: special session today (%s, %s-%s): no planned day trades" % (s["name"], hm(s["open"]),
                                                                                     hm(s["close"]))]
    t = now.time()
    if t < s["open"] or t >= s["close"]:
        return ["window: the market is closed (it is %s IST; the session is %s to %s)" % (
            now.strftime("%H:%M"), hm(s["open"]), hm(s["close"]))]
    out = []
    b = cfg.get("no_entries_before")
    e = cfg.get("no_entries_after")
    if b and t < parse_hhmm(b, "no_entries_before"):
        out.append("window: no new entries before %s IST (it is %s)" % (b, now.strftime("%H:%M")))
    if e and t > parse_hhmm(e, "no_entries_after"):
        out.append("window: no new entries after %s IST (it is %s)" % (e, now.strftime("%H:%M")))
    return out


def estimated_circuit_checks(sym, band, det, tick, ref, stop, target, buf, later, warns, info):
    """Circuit rules on limits ESTIMATED from NSE's price band and the previous close (no Upstox
    quotes). Adds to later/warns/info in place. -> the estimate, or None."""
    if band == "No Band":
        warns.append("circuit limits not estimated: %s has no fixed price band in NSE's sec_list (F&O stocks have "
                     "dynamic bands); Upstox quotes give the real limits" % sym)
        return None
    band_f = _f(band)
    if band_f is not None and band_f <= 5:
        warns.append("%s is in a narrow price band (+-%s%%, NSE sec_list): it can hit a circuit and lock" % (sym, num(band_f)))
    est = surveillance.estimate_circuits(det.get("prev_close"), band, tick)
    if not est:
        why = "no price band for %s in NSE's sec_list" % sym if band_f is None else \
            "no fresh previous close in data/prices.json (alerts.py quote %s --write)" % sym
        warns.append("circuit limits unknown: %s; Upstox quotes give the exchange's limits" % why)
        return None
    uc, lc = est["upper"], est["lower"]
    how = "band %s%%, previous close %.2f" % (num(est["band_pct"]), est["prev_close"])
    info.append("circuit limits ESTIMATED from NSE's price band: upper %.2f, lower %.2f (%s); Upstox quotes replace "
                "this estimate" % (uc, lc, how))
    if target:
        d = target - uc
        if d > tick + EPS:
            later.append("circuit: the target %.2f is more than a tick above the estimated upper circuit %.2f (%s): "
                         "it cannot fill" % (target, uc, how))
        elif d >= -tick - EPS:
            warns.append("the target %.2f is within a tick of the estimated upper circuit %.2f (%s): the real limit "
                         "can differ by a tick" % (target, uc, how))
    if stop:
        d = lc - stop
        if d > tick + EPS:
            later.append("circuit: the stop %.2f is more than a tick below the estimated lower circuit %.2f (%s)"
                         % (stop, lc, how))
        elif d >= -tick - EPS:
            warns.append("the stop %.2f is within a tick of the estimated lower circuit %.2f (%s): the real limit "
                         "can differ by a tick" % (stop, lc, how))
    if ref and (uc - ref) / ref * 100 < buf:
        later.append("circuit: the price %.2f is within %s%% of the estimated upper circuit %.2f (it can lock there)"
                     % (ref, num(buf), uc))
    if ref and (ref - lc) / ref * 100 < buf:
        later.append("circuit: the price %.2f is within %s%% of the estimated lower circuit %.2f (a locked lower "
                     "circuit means you cannot sell)" % (ref, num(buf), lc))
    return est


def check(orders, cfg, portfolio=None, prices=None, state=None, now=None, lists=None):
    now = now or now_ist()
    today = now.date().isoformat()
    u = universe()
    acct, top_warn = account(cfg, portfolio, prices or {})
    lists = lists if lists is not None else surveillance.load()
    policy = surveillance.asm_policy(cfg)
    top_warn.extend(surveillance.freshness_warnings(lists, now.date()))
    blocked = {str(b).upper() for b in cfg.get("blocked") or []}
    done = placed_today(state, today)
    entries_today = [r for r in done if r.get("kind") == "entry"]
    loss_today = sum(_f(r.get("max_loss")) or 0 for r in entries_today)
    placed_keys = {(r.get("symbol"), r.get("side")) for r in done}
    win = window_reasons(now, cfg)
    if not cfg.get("paper", True):
        top_warn.append("LIVE (\"paper\": false): these orders would use real money")
    seen, results = set(), []
    batch_entries, batch_loss = 0, 0.0
    for i, o in enumerate(orders, 1):
        reasons, warns, info, later = [], [], [], []
        sym = str(o.get("symbol", "")).strip().upper()
        side = str(o.get("side", "")).lower()
        typ = str(o.get("type", "market")).lower()
        q = _f(o.get("qty"))
        plan = o.get("plan") if isinstance(o.get("plan"), dict) else {}
        row = u.get(sym)
        tick = float(row["tick"]) if row else None
        # format
        if not sym:
            reasons.append("format: no symbol")
        if side not in ("buy", "sell"):
            reasons.append("format: side must be buy or sell")
        if q is None or q <= 0 or abs(q - round(q)) > 1e-9:
            reasons.append("format: qty must be a whole number of shares above 0, got %r" % o.get("qty"))
        if typ not in ("market", "limit"):
            reasons.append("format: type must be market or limit")
        if typ == "limit" and _f(o.get("limit_price")) is None:
            reasons.append("format: a limit order needs a limit_price")
        if str(o.get("product", "I")).upper() != "I":
            reasons.append("format: product must be I (intraday): this pack only day trades")
        for k in ("limit_price", "stop_loss", "take_profit"):
            v = o.get(k)
            if v is None:
                continue
            fv = _f(v)
            if fv is None or fv <= 0:
                reasons.append("format: %s must be a positive price, got %r" % (k, v))
            elif tick and not on_tick(fv, tick):
                reasons.append("format: %s %s is not a multiple of %s's tick size %.2f: NSE rejects it" % (
                    k, v, sym, tick))
        # asset
        if sym and not row:
            reasons.append("asset: %s is not an NSE series-EQ stock in data/universe.json (BE/BZ trade-for-trade, "
                           "SME, ETF and F&O are out)" % sym)
        if sym:
            st = surveillance.status(sym, lists, policy)
            later.extend(st["blocks"])
            warns.extend(st["flags"])
        # reference price
        live = (prices or {}).get(sym)
        live_p = live[0] if live and live[1] else None
        if live and not live[1] and typ == "market":
            warns.append("the %s price in data/prices.json is older than %d minutes: not used" % (sym, FRESH_MINUTES))
        plan_entry = _f(plan.get("entry"))
        if typ == "limit":
            ref, ref_from = _f(o.get("limit_price")), "limit"
        else:
            cands = [(p, w) for p, w in ((plan_entry, "plan"), (live_p, "price")) if p]
            ref, ref_from = (max(cands, key=lambda x: x[0]) if cands else (None, None))
            if ref_from == "price" and plan_entry and live_p > plan_entry + EPS:
                info.append("%s last %.2f is above the plan's entry %.2f: the risk is measured from %.2f" % (
                    sym, live_p, plan_entry, live_p))
        value = q * ref if (q and ref) else None
        held = acct["shares"].get(sym, 0.0)
        kind = "exit" if (side == "sell" and held > 0 and q and q <= held + 1e-9) else "entry"
        if kind == "entry" and value is None:
            later.append("price: no price to value a %s-share order of %s" % (o.get("qty"), sym))
        if sym in blocked:
            later.append("blocked: %s is on your blocked list" % sym)
        if value is not None:
            if value < (_f(cfg.get("min_order_inr")) or 0) - EPS:
                later.append("size: %s is under your %s minimum order" % (inr(value), inr(cfg["min_order_inr"], 0)))
            if _f(cfg.get("max_order_inr")) and value > float(cfg["max_order_inr"]) + EPS:
                later.append("size: %s is over your %s max order" % (inr(value), inr(cfg["max_order_inr"], 0)))
        cash = acct["cash"]
        total = cash + sum(acct["values"].values())
        buffer_ = total * (_f(cfg.get("cash_buffer_pct")) or 0) / 100.0
        if value is not None and side == "buy" and kind == "entry":
            after = cash - value
            if after < -EPS:
                later.append("cash: needs %s but only %s cash; that would be margin (borrowed money)" % (inr(value), inr(cash)))
            elif after < buffer_ - EPS:
                later.append("cash: leaves %s, under your %s%% buffer of %s" % (inr(max(after, 0)),
                                                                              num(cfg["cash_buffer_pct"]), inr(buffer_)))
            cap = total * (_f(cfg.get("max_position_pct")) or 100) / 100.0
            if acct["values"].get(sym, 0) + value > cap + EPS:
                later.append("position: %s would be %s, over your %s%% cap of %s" % (
                    sym, inr(acct["values"].get(sym, 0) + value), num(cfg["max_position_pct"]), inr(cap)))
        if side == "sell" and kind == "entry" and not cfg.get("allow_short"):
            reasons.append("short: selling more %s than you hold (%s shares); short selling is off. If you bought it, "
                           "record the fill first (ticket.py fill)" % (sym, num(held)))
        max_loss = rr = rr_net = risk_ps = mny = circuits = None
        stop = _f(o.get("stop_loss")) or _f(plan.get("stop"))
        target = _f(o.get("take_profit")) or _f(plan.get("target"))
        if kind == "entry" and side == "buy":
            if not stop:
                if cfg.get("require_stop", True):
                    later.append("stop: no stop. Every entry needs one (require_stop): from nse-exit and nse-budget")
            elif ref and q:
                if stop >= ref - EPS:
                    later.append("stop: the stop %.2f must be below the entry %.2f" % (stop, ref))
                else:
                    risk_ps = round(ref - stop, 2)
                    mny = slippage.trade_money(q, ref, stop, target if (target and target > ref + EPS) else None,
                                               tick or 0.05, cfg, typ != "limit")
                    ch_s = mny["charges_at_stop"]
                    max_loss = mny["loss_net"]
                    cap = _f(cfg.get("max_loss_per_trade_inr"))
                    if cap and max_loss > cap + EPS:
                        later.append("loss: %s shares x %.2f risk + %s slippage + %s charges = %s at the stop, over your "
                                     "%s max loss per trade" % (num(q), risk_ps, inr(mny["slippage_at_stop"]), inr(ch_s),
                                                                inr(max_loss), inr(cap, 0)))
                    if target:
                        if target <= ref + EPS:
                            later.append("target: the target %.2f must be above the entry %.2f" % (target, ref))
                        else:
                            rr = round((target - ref) / risk_ps, 2)
                            rr_net = round(mny["win_net"] / max_loss, 2)
                            min_rr = _f(cfg.get("min_reward_risk"))
                            use = rr_net if cfg.get("reward_risk_after_charges", True) else rr
                            if min_rr and use < min_rr - 1e-9:
                                later.append("reward:risk: %.2f%s is under your minimum %s" % (
                                    use, " after charges and slippage" if cfg.get("reward_risk_after_charges", True) else "",
                                num(min_rr)))
                    elif _f(cfg.get("min_reward_risk")):
                        later.append("reward:risk: no target to measure it against")
            daily = _f(cfg.get("max_daily_loss_inr"))
            if daily and max_loss is not None and loss_today + batch_loss + max_loss > daily + EPS:
                later.append("daily loss: %s already at risk today plus %s = %s, over your %s daily limit" % (
                    inr(loss_today + batch_loss), inr(max_loss), inr(loss_today + batch_loss + max_loss), inr(daily, 0)))
            cap_t = int(cfg.get("max_trades_per_day") or 0)
            if cap_t and len(entries_today) + batch_entries >= cap_t:
                later.append("trades: %d entries today plus %d earlier in this batch; your limit is %d a day" % (
                    len(entries_today), batch_entries, cap_t))
            later.extend(win)
            # circuit limits
            det = live[2] if live else {}
            uc, lc = _f(det.get("upper_circuit")), _f(det.get("lower_circuit"))
            buf = _f(cfg.get("circuit_buffer_pct")) or 0
            if uc and lc:
                band = 100.0 * (uc - lc) / 2.0 / ((uc + lc) / 2.0)
                if target and target > uc + EPS:
                    later.append("circuit: the target %.2f is above today's upper circuit %.2f: it cannot fill" % (target, uc))
                if stop and stop < lc - EPS:
                    later.append("circuit: the stop %.2f is below today's lower circuit %.2f" % (stop, lc))
                if ref and (uc - ref) / ref * 100 < buf:
                    later.append("circuit: the price %.2f is within %s%% of the upper circuit %.2f (it can lock there)"
                                 % (ref, num(buf), uc))
                if ref and (ref - lc) / ref * 100 < buf:
                    later.append("circuit: the price %.2f is within %s%% of the lower circuit %.2f (a locked lower "
                                 "circuit means you cannot sell)" % (ref, num(buf), lc))
                if band <= 5.5:
                    warns.append("%s is in a narrow price band (about +-%.0f%%): it can hit a circuit and lock" % (sym, band))
                circuits = {"upper": uc, "lower": lc, "source": det.get("source") or "quote"}
            else:
                circuits = estimated_circuit_checks(sym, st["band"] if sym else None, det if (live and live[1]) else {},
                                                    tick or 0.05, ref, stop, target, buf, later, warns, info)
            if risk_ps:
                info.append("entry %.2f (%s), stop %.2f, target %s: risk %.2f a share" % (
                    ref, {"plan": "the plan's entry", "price": "the latest price", "limit": "the limit price"}[ref_from],
                    stop, ("%.2f" % target) if target else "none", risk_ps))
                info.append("max loss %s incl. slippage and charges (limit %s), reward:risk %s, %s after charges and "
                            "slippage (min %s)" % (inr(max_loss), inr(cfg.get("max_loss_per_trade_inr"), 0), rr, rr_net,
                                                   num(cfg.get("min_reward_risk") or 0)))
                info.append(slippage.assumption(cfg, mny["fills"]))
            info.append("today before this: %d of %s trades, %s of %s daily loss" % (
                len(entries_today) + batch_entries, cfg.get("max_trades_per_day") or "unlimited",
                inr(loss_today + batch_loss), inr(cfg.get("max_daily_loss_inr"), 0)))
        key = (sym, side)
        if key in seen:
            later.append("duplicate: a second %s %s in this batch" % (side, sym))
        if key in placed_keys and kind == "entry":
            later.append("duplicate: a %s %s was already placed today" % (side, sym))
        cap_n = int(cfg.get("max_orders_per_day") or 0)
        passed = sum(1 for r in results if r["verdict"] == "PASS")
        if cap_n and len(done) + passed >= cap_n:
            later.append("daily limit: %d orders placed today plus %d passed in this batch; your limit is %d" % (
                len(done), passed, cap_n))
        seen.add(key)
        if kind == "entry":
            reasons.extend(later)
        else:
            warns.extend("exit, not blocked: " + x for x in later)
        verdict = "BLOCK" if reasons else "PASS"
        if verdict == "PASS":
            if kind == "entry":
                batch_entries += 1
                batch_loss += max_loss or 0.0
            if value is not None:
                if side == "buy":
                    acct["cash"] -= value
                    acct["values"][sym] = acct["values"].get(sym, 0.0) + value
                    acct["shares"][sym] = held + q
                else:
                    acct["cash"] += value
                    acct["values"][sym] = max(acct["values"].get(sym, 0.0) - value, 0.0)
                    acct["shares"][sym] = held - q
        results.append({"index": i, "symbol": sym, "side": side, "kind": kind, "qty": o.get("qty"),
                        "value": round(value, 2) if value is not None else None, "entry_ref": ref,
                        "entry_ref_from": ref_from, "stop": stop, "target": target, "risk_per_share": risk_ps,
                        "max_loss": max_loss, "reward_risk": rr, "reward_risk_net": rr_net, "circuits": circuits,
                        "fingerprint": fingerprint(o), "verdict": verdict, "reasons": reasons, "warnings": warns,
                        "info": info})
    return {"date": today, "now_ist": now.strftime("%Y-%m-%d %H:%M"), "paper": bool(cfg.get("paper", True)),
            "results": results, "pass": sum(1 for r in results if r["verdict"] == "PASS"),
            "block": sum(1 for r in results if r["verdict"] == "BLOCK"), "warnings": top_warn,
            "cash_after": round(acct["cash"], 2),
            "today": {"orders_placed": len(done), "entries_placed": len(entries_today), "loss_at_risk": round(loss_today, 2)}}


def report(res):
    lines = ["WARNING: " + w for w in res["warnings"]]
    if lines:
        lines.append("")
    for r in res["results"]:
        lines.append("%-5s #%d %s %s %s shares, %s" % (r["verdict"], r["index"], r["side"], r["symbol"], r["qty"], r["kind"]))
        lines += ["          " + x for x in r["info"]]
        lines += ["        - " + x for x in r["reasons"]]
        lines += ["        ~ " + x for x in r["warnings"]]
    lines.append("")
    lines.append("%d passed, %d blocked at %s IST. Cash after the passed orders: %s (%s)." % (
        res["pass"], res["block"], res["now_ist"], inr(res["cash_after"]), "paper" if res["paper"] else "LIVE"))
    lines.append("Blocked orders do not go to the broker. Fix the order or your rules, then check again."
                 if res["block"] else "Every order passed. nse-broker still asks you yes or no for each one.")
    lines.append("Education and tooling, not financial advice.")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--orders", default=ORDERS)
    ap.add_argument("--now")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    now = parse_now(a.now)
    doc = read_json(a.orders, "orders file (run nse-budget first)")
    orders = doc.get("orders", doc) if isinstance(doc, dict) else doc
    if not isinstance(orders, list) or not orders:
        raise NDTError("no orders in data/orders.json")
    cfg = load_config()
    prices = load_prices(read_json(PRICES, "prices", required=False), now)
    res = check(orders, cfg, read_json(PORTFOLIO, "portfolio", required=False), prices,
                read_json(BROKER, "broker log", required=False), now)
    if not a.no_write:
        write_json(RISK, dict(res, checked_at=now.strftime("%Y-%m-%d %H:%M:%S IST")))
    print(json.dumps(res, indent=2) if a.json else report(res))
    return 1 if res["block"] else 0


if __name__ == "__main__":
    _boot.run(main)
