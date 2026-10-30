#!/usr/bin/env python3
"""Hourly check (nse-hourly): your holdings, the market, today's ideas and IPOs, turned into a short plain-language
"plan for this hour". Scheduled every market hour (10:00 to 15:00 IST, Mon-Fri) in the Claude app (task nse-live-hourly,
which also seals the EXP-18 forecasts with tools/live.py):

    cd ~/nse-day-trader && python3 tools/hourly.py

    python3 tools/hourly.py --no-network     # use stored end-of-day data only (no quotes, filings or IPO bids)
    python3 tools/hourly.py --show           # print the latest plan without running a new check

Each run writes data/hourly/latest.json and latest.md, and appends to data/hourly/<date>.jsonl (the day's log).
What it checks, each line with its reason and source:
  holdings   live price (Upstox with a token, else Yahoo, free and delayed ~15 min) and value after charges; the
             share's rule flag from tools/holdings.py (Buy more / Hold / Review with reasons); whether the live price
             is under its exit idea (2 average daily ranges under the last close, at most 10%: the same level the
             Under list shows; a rule of thumb for limiting a loss, not a tested exit); a move of 5% or more today;
             NSE filings in the last 3 hours that the news tool marks important
  market     NIFTY 50 and India VIX now (NSE), and the registered trend rule's state (tools/conditions.py)
  ideas      today's Under list (tools/under100.py), the top ideas you do not hold (a watch list, paper only)
  IPOs       issues bidding today or closing today, with live NSE bids when they exist (tools/ipostats.py)
The plan only says what the tested rules say and why; no rule here is certain, and nothing here places an order.
Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import os

import _boot  # noqa: F401
from ndt import history as H
from ndt import journal
from ndt.clock import market_status, now_ist
from ndt.util import DISCLAIMER, NDTError, data_path, inr, read_json, write_json

OUT_DIR = data_path("hourly")
BIG_MOVE = 0.05


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _item(priority, symbol, action, why, source):
    return {"priority": priority, "symbol": symbol, "action": action, "why": why, "source": source}


def live_prices(symbols, network):
    if not network or not symbols:
        return {}, []
    from ndt import quotes
    try:
        return quotes.get(symbols)
    except NDTError as e:
        return {}, [str(e)]


def event_items(held, cal, now, within=3):
    """A holding with results or a board meeting today .. `within` days (NSE event calendar): today is urgent."""
    from ndt import events as EV
    out = []
    for sym in sorted(held):
        for e in EV.due(cal, sym, now.date(), within):
            out.append(_item(1 if e["date"] == now.date().isoformat() else 2, sym,
                             "Results due" if e["results"] else "Board meeting", EV.warning(e, now.date()),
                             "NSE event calendar"))
    return out


def holdings_items(doc, prices, panel, network, now):
    items = []
    import under100 as U
    filings = {}
    if network:
        try:
            import news as N
            for h in doc.get("holdings", []):
                if h["status"] == "open" and h["symbol"] not in filings:
                    try:
                        filings[h["symbol"]] = [f for f in N.nse_announcements(h["symbol"], 1)
                                                if f["important"] and (now - f["time"]).total_seconds() < 3 * 3600]
                    except NDTError:
                        filings[h["symbol"]] = []
        except ImportError:
            pass
    total_value = total_pnl = 0.0
    for h in doc.get("holdings", []):
        if h["status"] != "open":
            continue
        sym = h["symbol"]
        q = prices.get(sym) or {}
        live = q.get("price")
        px = live or h.get("close")
        src = ("%s, %s" % (q.get("source"), q.get("time_ist")) if live else "NSE close %s" % h.get("close_date"))
        value = h["qty"] * px if px else None
        if value is not None:
            total_value += value
            total_pnl += value - h["qty"] * h["buy_price"]
        s = panel.series.get(sym) if panel else None
        stop = None
        if s is not None and len(s) > 25:
            stop = U.stop_for(s, len(s) - 1)
        moved = (live / q["prev_close"] - 1) if live and q.get("prev_close") else None
        said = False
        if stop and px and px < stop:
            items.append(_item(1, sym, "Below its exit idea",
                               "Price %s is under the exit idea %s (2 average daily ranges under the last close). The "
                               "rule of thumb: decide whether to sell if it closes below it; it is not a tested exit."
                               % (inr(px), inr(stop)), src))
            said = True
        if moved is not None and abs(moved) >= BIG_MOVE:
            items.append(_item(1 if moved < 0 else 2, sym, "Big move today",
                               "%+.1f%% since yesterday's close: check the news before acting." % (100 * moved), src))
            said = True
        for f in filings.get(sym, []):
            items.append(_item(1, sym, "New NSE filing",
                               "%s (filed %s)" % (f["title"][:160], f["time"].strftime("%H:%M")), "NSE filing"))
            said = True
        flag = h.get("flag")
        if flag == "REVIEW":
            items.append(_item(1, sym, "Rules say: review", "; ".join(h.get("reasons", [])), "tools/holdings.py rules"))
        elif not said:
            items.append(_item(3, sym, "Hold: nothing new" if flag != "BUY MORE" else "Rules allow adding",
                               "; ".join(h.get("reasons", [])[:2]), src))
    return items, total_value, total_pnl


def market_items(network):
    items = []
    try:
        import conditions as CO
        r = CO.readout()
        rule = r["rules"][0]
        items.append(_item(2, "MARKET", "Trend rule %s" % ("IN" if rule["state"].startswith("IN") else "OUT"),
                           rule["detail"] + (" Under this rule, no new buys of the index while it is OUT." if
                                             not rule["state"].startswith("IN") else ""), "tools/conditions.py, NSE"))
    except Exception as e:
        items.append(_item(3, "MARKET", "Market readout not available", str(e)[:120], "tools/conditions.py"))
    if network:
        try:
            from ndt import market
            ctx = market.context(True)
            if ctx:
                items.append(_item(2, "MARKET", "NIFTY now", market.label(ctx), "NSE allIndices"))
        except Exception:
            pass
    return items


def idea_items(held):
    u = read_json(data_path("under100", "today.json"), "under list", required=False)
    if not u or not u.get("picks"):
        return []
    fresh = [p for p in u["picks"] if p["symbol"] not in held][:3]
    if not fresh:
        return []
    return [_item(3, "IDEAS", "Ideas to watch (paper only)",
                  "From the Under Rs %g list of %s: %s." % (u["cap"], u["as_of"], "; ".join(
                      "%s %s (%s)" % (p["symbol"], inr(p["close"]), (p.get("plain_why") or [""])[0][:70]) for p in fresh)),
                  "tools/under100.py")]


def ipo_items(today):
    u = read_json(data_path("ipo", "upcoming.json"), "upcoming IPOs", required=False)
    out = []
    for x in (u or {}).get("issues", []):
        if not x.get("open") or not x.get("close"):
            continue
        if x["open"] <= today <= x["close"]:
            when = "closes today" if x["close"] == today else "bidding until %s" % x["close"]
            out.append(_item(2 if x["close"] == today else 3, x["symbol"], "IPO %s" % when, x.get("headline", ""),
                             "NSE, tools/ipostats.py"))
        elif x["open"] > today and (datetime.date.fromisoformat(x["open"]) -
                                    datetime.date.fromisoformat(today)).days <= 1:
            out.append(_item(3, x["symbol"], "IPO opens %s" % x["open"], x.get("headline", ""), "NSE"))
    return out


def ipo_refresh_due(now, max_age_hours=6):
    """Refresh live IPO bids (slow: ~20 s an issue at NSE) only when an issue is bidding today or the file is old."""
    path = data_path("ipo", "upcoming.json")
    u = read_json(path, "upcoming IPOs", required=False)
    if not u or not os.path.exists(path):
        return True
    today = now.date().isoformat()
    if any(x.get("open") and x.get("close") and x["open"] <= today <= x["close"] for x in u.get("issues", [])):
        return True
    age = (datetime.datetime.now().timestamp() - os.path.getmtime(path)) / 3600.0
    return age > max_age_hours


def run(network=True):
    now = now_ist()
    st = market_status(now)
    import holdings as HO
    doc = HO.refresh()
    held = set(h["symbol"] for h in doc.get("holdings", []) if h["status"] == "open")
    prices, errors = live_prices(sorted(held), network and (st.get("open") or st.get("phase") != "closed"))
    panel = H.panel_cached(first=datetime.date(2002, 1, 1)) if held else None
    items, value, pnl = holdings_items(doc, prices, panel, network, now)
    if held and network:
        from ndt import events as EV
        cal = EV.calendar(now.date())
        if cal.get("error"):
            errors.append(cal["error"])
        items += event_items(held, cal, now)
    if network and ipo_refresh_due(now):
        try:
            import contextlib
            import io
            import ipostats as IS
            with contextlib.redirect_stdout(io.StringIO()):
                IS.cmd_upcoming(None)
        except Exception as e:
            errors.append("IPO bids not refreshed: %s" % e)
    items += market_items(network) + idea_items(held) + ipo_items(now.date().isoformat())
    items.sort(key=lambda x: x["priority"])
    urgent = [x for x in items if x["priority"] == 1]
    if not held:
        headline = "No holdings yet: import your Upstox report in My portfolio to get checks on your own shares."
    elif urgent:
        headline = "%d thing%s need%s a look: %s." % (len(urgent), "s" if len(urgent) > 1 else "",
                                                     "" if len(urgent) > 1 else "s",
                                                     "; ".join("%s (%s)" % (x["symbol"], x["action"].lower())
                                                               for x in urgent[:4]))
    else:
        headline = "Nothing urgent: your %d holding%s show no rule alerts this hour." % (len(held), "" if len(held) == 1
                                                                                       else "s")
    plan = {"checked_at": now.strftime("%Y-%m-%d %H:%M:%S"), "market": st, "headline": headline, "items": items,
            "holdings_value": round(value, 2), "holdings_gain_before_charges": round(pnl, 2),
            "prices_source": "Upstox (live)" if any((q.get("source") == "upstox") for q in prices.values()) else
            "Yahoo (free, ~15 min delayed)" if prices else "NSE end-of-day closes", "errors": errors,
            "note": "Rule signals with their reasons, not advice; nothing here places an order."}
    os.makedirs(OUT_DIR, exist_ok=True)
    write_json(os.path.join(OUT_DIR, "latest.json"), plan)
    with open(os.path.join(OUT_DIR, "latest.md"), "w", encoding="utf-8") as fh:
        fh.write(markdown(plan) + "\n")
    with open(os.path.join(OUT_DIR, "%s.jsonl" % now.date().isoformat()), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(plan, default=str) + "\n")
    return plan


def markdown(plan):
    L = ["# Your plan for this hour (%s IST)" % plan["checked_at"], "", plan["headline"], ""]
    for x in plan["items"]:
        L.append("- %s **%s: %s**. %s (%s)" % ({1: "[!]", 2: "[i]", 3: "[ ]"}[x["priority"]], x["symbol"], x["action"],
                                               x["why"], x["source"]))
    L += ["", "Prices: %s. %s" % (plan["prices_source"], plan["note"]), DISCLAIMER]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-network", action="store_true")
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    if a.show:
        plan = read_json(os.path.join(OUT_DIR, "latest.json"), "hourly plan", required=False)
        if not plan:
            raise NDTError("no hourly check yet: python3 tools/hourly.py")
    else:
        plan = run(network=not a.no_network)
    print(markdown(plan))
    return 0


if __name__ == "__main__":
    _boot.run(main)
