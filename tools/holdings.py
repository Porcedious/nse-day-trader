#!/usr/bin/env python3
"""My portfolio (nse-holdings): the shares you bought, what they are worth, your profit after charges and tax, and
what the tested rules say about each one: buy more, hold, or review for selling.

    python3 tools/holdings.py add RELIANCE --date 2026-10-20 --qty 8 --price 1190.50
    python3 tools/holdings.py add TCS --date 2026-10-21 --amount 10000 --price 3050      # qty from the amount
    python3 tools/holdings.py sell 3 --date 2026-11-02 --price 1250
    python3 tools/holdings.py remove 3                      # entered by mistake (kept in the database as removed)
    python3 tools/holdings.py list
    python3 tools/holdings.py refresh                       # value + flags -> data/holdings.json (the dashboard)
    python3 tools/holdings.py import ~/Downloads/holdings.xlsx [--date 2026-10-20]   # Upstox holdings or tradebook
                                                            #   report (CSV or Excel); see ndt/importer.py

Only the symbol, date, quantity and prices are stored (data/journal.db, table holdings): never a PAN, client code,
bank or demat detail. Prices: the latest stored NSE (or BSE) end-of-day close (tools/history.py sync keeps it
current; the dashboard labels its date). Charges: Upstox delivery charges (ndt/costs.py) for the buy if you did not
enter them, and for a sale at today's close. Tax estimate (today's rules, an estimate, not tax advice): gains on
shares held 12 months or less at 20% (STCG), longer at 12.5% above Rs 1.25 lakh of long-term gains a year (LTCG).

Flags (rules, with the reasons shown; not advice):
  model     the EXP-13 ranking candidate's latest month-end percentile among the 500 most traded shares
            (data/lab/rank-scores.json). Labelled "unproven" unless EXP-13's held-out test adopted it.
  trend     the share's close vs its 200-session average and its fall from the 52-week high (NSE data)
  market    the registered trend rule (EXP-11 index_trend): NIFTYBEES above / below its 10-month average
  BUY MORE  ranked in the top 10%, above its 200-day average, and the market trend rule is IN
  REVIEW    ranked in the bottom 30%, or below its 200-day average AND more than 25% under its 52-week high
  HOLD      everything else (NIFTYBEES and other ETFs follow the market trend rule only)
Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import os

import _boot  # noqa: F401
from ndt import costs, gitsync, journal
from ndt import history as H
from ndt.util import DISCLAIMER, NDTError, clean_symbol, data_path, inr, write_json

OUT = data_path("holdings.json")
RANK_SCORES = data_path("lab", "rank-scores.json")
RANK_DEV = data_path("lab", "rank-dev.json")
RANK_HELD = data_path("lab", "rank-heldout.json")
CONDITIONS = data_path("conditions", "history.json")
STCG, LTCG, LT_EXEMPT = 0.20, 0.125, 125000.0


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _symbol(s):
    s = str(s or "").strip().upper()
    if s.startswith("BSE:") and s[4:].isdigit():
        return s
    return clean_symbol(s)


def share(what):
    """Commit and push cloud/holdings.json so the GitHub cloud jobs and other agents see the change."""
    for x in gitsync.commit([journal.HOLDINGS], "Holdings: %s" % what):
        _say("  git: %s" % x)


def cmd_add(a):
    gitsync.pull()
    if a.qty is None and a.amount is None:
        raise NDTError("give --qty or --amount")
    qty = a.qty if a.qty is not None else int(a.amount // a.price)
    if qty <= 0:
        raise NDTError("the amount buys no whole share at that price")
    hid = journal.add_holding(symbol=_symbol(a.symbol), buy_date=a.date, qty=qty, buy_price=a.price,
                              charges=a.charges, via=a.via, note=a.note)
    _say("holding %d: %s %s shares at %s on %s" % (hid, _symbol(a.symbol), qty, inr(a.price), a.date))
    share("added %s" % _symbol(a.symbol))
    return 0


def cmd_sell(a):
    gitsync.pull()
    journal.update_holding(a.id, status="sold", sold_date=a.date, sold_price=a.price, sold_charges=a.charges)
    _say("holding %d marked sold at %s on %s" % (a.id, inr(a.price), a.date))
    share("holding %d sold" % a.id)
    return 0


def cmd_remove(a):
    gitsync.pull()
    journal.update_holding(a.id, status="removed")
    _say("holding %d removed" % a.id)
    share("holding %d removed" % a.id)
    return 0


def latest_closes():
    """{symbol: (raw close, date)} from the latest stored NSE and BSE files."""
    out = {}
    for kind, prefix in (("bhav", ""), ("bse", "BSE:")):
        days = H.stored_days(kind)
        if not days:
            continue
        d = days[-1]
        for sym, row in H.load_day(kind, d)["rows"].items():
            out[prefix + sym] = (row[3], d.isoformat())
    return out


def rank_latest():
    """(model, date, {symbol: percentile 0..1, 1 = best}, adopted) from the EXP-13 cache, or None."""
    if not (os.path.exists(RANK_SCORES) and os.path.exists(RANK_DEV)):
        return None
    with open(RANK_DEV, encoding="utf-8") as fh:
        cand = json.load(fh).get("candidate")
    adopted = None
    if os.path.exists(RANK_HELD):
        with open(RANK_HELD, encoding="utf-8") as fh:
            adopted = json.load(fh).get("adopted")
    with open(RANK_SCORES, encoding="utf-8") as fh:
        doc = json.load(fh)
    sc = doc["scores"].get(cand) or {}
    if not sc:
        return None
    last = max(sc, key=int)
    s = sc[last]
    order = sorted(s, key=lambda x: s[x])
    n = len(order)
    pct = {sym: (k + 1) / float(n) for k, sym in enumerate(order)}
    date = next((m["date"] for m in doc["months"] if str(m["i"]) == str(last)), None)
    return cand, date, pct, adopted


def market_trend():
    if not os.path.exists(CONDITIONS):
        return None, None
    with open(CONDITIONS, encoding="utf-8") as fh:
        rows = json.load(fh)["rows"]
    return rows[-1].get("above_10m"), rows[-1]["date"]


def share_trend(p, sym):
    s = p.series.get(sym)
    if s is None or len(s) < 200:
        return None
    k = len(s) - 1
    sma = sum(s.c[k - 199:k + 1]) / 200.0
    hi = max(s.c[max(0, k - 251):k + 1])
    return {"above_200d": s.c[k] > sma, "from_52w_high": s.c[k] / hi - 1, "date": p.dates[s.day[k]].isoformat()}


def flag(sym, etf, rank, trend, mkt_in):
    reasons = []
    if etf:
        if mkt_in is True:
            return "HOLD", ["market trend rule IN (NIFTYBEES above its 10-month average)"]
        if mkt_in is False:
            return "HOLD", ["market trend rule OUT: the rule would sit in cash; a long-term SIP holder keeps going"]
        return "HOLD", ["market trend not computed"]
    pct = rank[2].get(sym) if rank else None
    if pct is not None:
        reasons.append("model %s ranks it in the top %.0f%% (%s)%s" % (
            rank[0], 100 * (1 - pct) + 0.5, rank[1], "" if rank[3] else ", model unproven"))
    elif rank:
        reasons.append("not among the 500 most traded shares the model ranks")
    if trend:
        reasons.append("%s its 200-day average, %.0f%% from its 52-week high" % (
            "above" if trend["above_200d"] else "below", 100 * trend["from_52w_high"]))
    if mkt_in is not None:
        reasons.append("market trend rule %s" % ("IN" if mkt_in else "OUT (no new buys under that rule)"))
    if (pct is not None and pct <= 0.30) or (trend and not trend["above_200d"] and trend["from_52w_high"] < -0.25):
        return "REVIEW", reasons
    if pct is not None and pct >= 0.90 and trend and trend["above_200d"] and mkt_in:
        return "BUY MORE", reasons
    return "HOLD", reasons


def refresh():
    rows = journal.holdings()
    closes = latest_closes()
    rank = rank_latest()
    mkt_in, mkt_date = market_trend()
    p = None
    if any(r["status"] == "open" for r in rows):
        p = H.panel_cached(first=datetime.date(2002, 1, 1))
    today = datetime.date.today()
    rates = costs.delivery_rates()
    out, lt_gains = [], 0.0
    for r in rows:
        sym = r["symbol"]
        kind = "equity_etf" if H.is_etf(sym) else "stock"
        if sym in ("GOLDBEES", "LIQUIDBEES") or "GOLD" in sym:
            kind = "other_etf"
        cost_value = r["qty"] * r["buy_price"]
        buy_ch = r["charges"] if r["charges"] is not None else costs.delivery_order(cost_value, "buy", kind, r=rates)
        row = dict(r, buy_value=round(cost_value, 2), buy_charges=round(buy_ch, 2))
        if r["status"] == "sold":
            sell_value = r["qty"] * r["sold_price"]
            sell_ch = r["sold_charges"] if r["sold_charges"] is not None else \
                costs.delivery_order(sell_value, "sell", kind, r=rates)
            end = datetime.date.fromisoformat(r["sold_date"])
        else:
            px, d = closes.get(sym, (None, None))
            row.update(close=px, close_date=d)
            if px is None:
                row.update(flag="?", reasons=["no stored close for %s" % sym])
                out.append(row)
                continue
            sell_value = r["qty"] * px
            sell_ch = costs.delivery_order(sell_value, "sell", kind, r=rates)
            end = today
        held = (end - datetime.date.fromisoformat(r["buy_date"])).days
        gain = sell_value - sell_ch - cost_value - buy_ch
        longterm = held > 365
        row.update(value=round(sell_value, 2), sell_charges=round(sell_ch, 2), pnl_after_charges=round(gain, 2),
                   pnl_pct=gain / (cost_value + buy_ch), days_held=held, term="long" if longterm else "short")
        if longterm and gain > 0:
            lt_gains += gain
        row["tax_estimate"] = round(max(0.0, gain) * (STCG if not longterm else LTCG), 2)
        if r["status"] == "open":
            s = p.series.get(sym) if p else None
            f, why = flag(sym, bool(s and s.etf) or kind != "stock", rank, share_trend(p, sym) if p else None, mkt_in)
            row.update(flag=f, reasons=why)
        out.append(row)
    exempt = min(LT_EXEMPT, lt_gains)
    for row in out:                                  # spread the yearly LTCG exemption over long-term gains
        if row.get("term") == "long" and row.get("pnl_after_charges", 0) > 0 and lt_gains > 0:
            share = row["pnl_after_charges"] / lt_gains
            row["tax_estimate"] = round(max(0.0, row["pnl_after_charges"] - exempt * share) * LTCG, 2)
    opened = [x for x in out if x["status"] == "open" and x.get("value") is not None]
    summary = {"open": len(opened), "invested": round(sum(x["buy_value"] + x["buy_charges"] for x in opened), 2),
               "value": round(sum(x["value"] for x in opened), 2),
               "pnl_after_charges": round(sum(x["pnl_after_charges"] for x in opened), 2),
               "tax_if_sold_today": round(sum(x["tax_estimate"] for x in opened), 2),
               "realised_after_charges": round(sum(x["pnl_after_charges"] for x in out if x["status"] == "sold"), 2)}
    doc = {"created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "holdings": out, "summary": summary,
           "market_trend": {"in": mkt_in, "date": mkt_date},
           "model": {"name": rank[0], "date": rank[1], "adopted": rank[3]} if rank else None,
           "source": "NSE/BSE bhavcopy closes (end of day); Upstox delivery charges; tax at today's rules (estimate)"}
    write_json(OUT, doc)
    return doc


def cmd_refresh(a):
    doc = refresh()
    s = doc["summary"]
    _say("%d open holdings: invested %s, worth %s, profit after charges %s, tax if sold today about %s" % (
        s["open"], inr(s["invested"]), inr(s["value"]), inr(s["pnl_after_charges"]), inr(s["tax_if_sold_today"])))
    for h in doc["holdings"]:
        if h["status"] != "open":
            continue
        _say("  [%d] %-12s %s x %s -> %s (%s)  %s%s" % (
            h["id"], h["symbol"], h["qty"], inr(h["buy_price"]), inr(h.get("close") or 0), h.get("close_date"),
            h.get("flag"), (": " + "; ".join(h.get("reasons", []))) if h.get("reasons") else ""))
    _say("saved %s. Rule flags, not advice. %s" % (OUT, DISCLAIMER))
    return 0


def import_file(path=None, raw=None, name=None, default_date=None):
    from ndt import importer
    parsed = importer.parse(path, raw=raw, name=name, default_date=default_date)
    res = importer.apply(parsed, journal)
    res["kind"] = parsed["kind"]
    res["rows"] = len(parsed["rows"])
    return res


def cmd_import(a):
    path = os.path.expanduser(a.file)
    if not os.path.exists(path):
        raise NDTError("no such file: %s" % path)
    gitsync.pull()
    res = import_file(path, default_date=a.date)
    share("imported a %s report" % res["kind"])
    _say("%s report: %d rows read; %d added, %d updated, %d lots sold, %d already imported" % (
        res["kind"], res["rows"], res["added"], res["updated"], res["sold"], res["already"]))
    for n in res["notes"][:20]:
        _say("  note: %s" % n)
    refresh()
    _say("Values and flags refreshed (data/holdings.json). Only share, quantity, price and date were read.")
    return 0


def cmd_list(a):
    for h in journal.holdings():
        _say("[%d] %-12s %-6s bought %s: %s x %s%s" % (h["id"], h["symbol"], h["status"], h["buy_date"], h["qty"],
                                                    inr(h["buy_price"]), "  sold %s at %s" % (
                                                        h["sold_date"], inr(h["sold_price"])) if h["status"] == "sold"
                                                    else ""))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add")
    p.add_argument("symbol")
    p.add_argument("--date", required=True)
    p.add_argument("--qty", type=float)
    p.add_argument("--amount", type=float)
    p.add_argument("--price", type=float, required=True)
    p.add_argument("--charges", type=float)
    p.add_argument("--via")
    p.add_argument("--note")
    p = sub.add_parser("sell")
    p.add_argument("id", type=int)
    p.add_argument("--date", required=True)
    p.add_argument("--price", type=float, required=True)
    p.add_argument("--charges", type=float)
    p = sub.add_parser("remove")
    p.add_argument("id", type=int)
    sub.add_parser("list")
    sub.add_parser("refresh")
    p = sub.add_parser("import")
    p.add_argument("file")
    p.add_argument("--date", help="buy date for a holdings report without dates (default today)")
    a = ap.parse_args()
    return {"add": cmd_add, "sell": cmd_sell, "remove": cmd_remove, "list": cmd_list, "refresh": cmd_refresh,
            "import": cmd_import}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
