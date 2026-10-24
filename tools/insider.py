#!/usr/bin/env python3
"""Insider & Deals Tracker (nse-insider): who is buying and selling, from NSE's public disclosures.

    python3 tools/insider.py deals                 # today's bulk, block and short deals (NSE)
    python3 tools/insider.py deals --min-cr 25     # only deals worth Rs 25 crore or more
    python3 tools/insider.py pit RELIANCE          # insider trades (SEBI PIT) disclosed for a company
    python3 tools/insider.py sast RELIANCE         # substantial acquisitions (SEBI SAST Reg. 29)
    python3 tools/insider.py watch                 # deals + insider trades for your watchlist and holdings

Sources (www.nseindia.com, public):
  deals  /api/snapshot-capital-market-largedeal: the latest day's bulk deals (a
         client traded more than 0.5% of the company's shares in a day), block
         deals (one trade of Rs 10 crore or more in the block window) and short
         sells reported. Prices are the weighted average traded price.
  pit    /api/corporates-pit: SEBI (Prohibition of Insider Trading) disclosures:
         promoters, directors and key staff must disclose trades within 2 trading
         days. Shows who, their category, buy or sell, shares, value, how (market,
         off-market, ESOP...), the trade dates and the disclosure date.
  sast   /api/corporate-sast-reg29: holdings crossing 5% and changes of 2% after.
A client that bought AND sold the same stock the same day is flagged "round trip"
(market making, arbitrage) with its net shares, and not logged as a suggestion.

These are PUBLIC disclosures, filed after the trade. They are not inside
information and say what someone did, not what anyone will do next. An ESOP
allotment or an off-market transfer between family members is not a market
buy: the tool shows the mode so you can tell.
"""

import argparse
import datetime
import json
import urllib.parse

import _boot  # noqa: F401
from ndt import journal, net
from ndt.clock import now_ist
from ndt.util import NDTError, crore, data_path, inr, read_json, write_json

OUT = data_path("insider.json")
ROUND_TRIP_NET = 0.10


def _f(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def deals():
    doc = net.nse().api("snapshot-capital-market-largedeal", "https://www.nseindia.com/market-data/large-deals")
    rows = []
    for kind, key in (("bulk", "BULK_DEALS_DATA"), ("block", "BLOCK_DEALS_DATA"), ("short", "SHORT_DEALS_DATA")):
        for x in doc.get(key) or []:
            q, p = _f(x.get("qty")), _f(x.get("watp"))
            rows.append({"kind": kind, "date": x.get("date"), "symbol": str(x.get("symbol") or "").upper(),
                         "name": x.get("name"), "client": x.get("clientName"), "side": (x.get("buySell") or "").upper() or None,
                         "qty": int(q) if q else None, "price": p, "value": round(q * p, 2) if (q and p) else None,
                         "remarks": x.get("remarks")})
    mark_round_trips(rows)
    return doc.get("as_on_date"), rows


def mark_round_trips(rows):
    """A client that BOTH bought and sold the same stock the same day (HFT, market makers, arbitrage desks): each row
    gets net_qty (the client's net shares that day), and round_trip True when that net is under 10% of the bigger
    side, i.e. no real position was built. A larger net (HRTI: bought 8.1 crore, sold 5.3 crore shares) is kept."""
    def key(r):
        return (r["date"], r["symbol"], " ".join(str(r["client"] or "").upper().split()))
    sides = {}
    for r in rows:
        if r["kind"] != "short" and r["side"] in ("BUY", "SELL"):
            sides.setdefault(key(r), []).append(r)
    for group in sides.values():
        if {"BUY", "SELL"} <= {r["side"] for r in group}:
            bought = sum(r["qty"] or 0 for r in group if r["side"] == "BUY")
            sold = sum(r["qty"] or 0 for r in group if r["side"] == "SELL")
            for r in group:
                r["net_qty"] = bought - sold
                r["round_trip"] = abs(bought - sold) <= ROUND_TRIP_NET * max(bought, sold)
    return rows


def pit(sym, days=120):
    to = now_ist().date()
    fr = to - datetime.timedelta(days=days)
    doc = net.nse().api("corporates-pit?index=equities&symbol=%s&from_date=%s&to_date=%s" % (
        urllib.parse.quote(sym), fr.strftime("%d-%m-%Y"), to.strftime("%d-%m-%Y")),
        "https://www.nseindia.com/companies-listing/corporate-filings-insider-trading")
    data = doc.get("data") if isinstance(doc, dict) else doc
    if not data:      # some symbols answer only without dates
        doc = net.nse().api("corporates-pit?index=equities&symbol=%s" % urllib.parse.quote(sym),
                            "https://www.nseindia.com/companies-listing/corporate-filings-insider-trading")
        data = doc.get("data") if isinstance(doc, dict) else doc
    out = []
    for x in data or []:
        bq, sq = _f(x.get("buyQuantity")) or 0, _f(x.get("sellquantity")) or 0
        bv, sv = _f(x.get("buyValue")) or 0, _f(x.get("sellValue")) or 0
        acq = x.get("tdpTransactionType") or ""
        sec_acq, sec_val = _f(x.get("secAcq")), _f(x.get("secVal"))
        side = "buy" if bq > 0 or (acq.lower().startswith("buy")) else "sell" if sq > 0 or acq.lower().startswith("sell") else \
            (acq.lower() or "acquisition/disposal")
        try:
            disclosed = datetime.datetime.strptime(x.get("date") or "", "%d-%b-%Y %H:%M")
        except ValueError:
            disclosed = None
        try:
            traded_to = datetime.datetime.strptime(x.get("acqtoDt") or "", "%d-%b-%Y")
        except ValueError:
            traded_to = None
        if disclosed and disclosed.date() < now_ist().date() - datetime.timedelta(days=days):
            continue
        out.append({"symbol": sym, "who": x.get("acqName"), "category": x.get("personCategory"),
                    "side": side, "mode": x.get("acqMode"), "security": x.get("secType"),
                    "shares": int(sec_acq) if sec_acq else None, "value": sec_val,
                    "traded_from": x.get("acqfromDt"), "traded_to": x.get("acqtoDt"),
                    "disclosed": disclosed.strftime("%Y-%m-%d %H:%M") if disclosed else x.get("date"),
                    "days_to_disclose": (disclosed.date() - traded_to.date()).days if (disclosed and traded_to) else None,
                    "holding_after_pct": _f(x.get("afterAcqSharesPer")), "xbrl": x.get("xbrl")})
    return out


def sast(sym):
    doc = net.nse().api("corporate-sast-reg29?index=equities&symbol=%s" % urllib.parse.quote(sym),
                        "https://www.nseindia.com/companies-listing/corporate-filings-regulation-29")
    data = doc.get("data") if isinstance(doc, dict) else doc
    return data or []


def sast_line(x):
    """One SAST Reg. 29 disclosure in words."""
    sale = str(x.get("acqSaleType") or "").lower().startswith("sale")
    n = _f(x.get("noOfShareSale") if sale else x.get("noOfShareAcq"))
    pct_ = _f(x.get("totSaleShare") if sale else x.get("totAcqShare"))
    after_n, after_p = _f(x.get("noOfShareAft")), _f(x.get("totAftShare"))
    return "%-17s %-34s %-11s %13s sh%s  %-12s holding after %s%s  %s%s" % (
        x.get("timestamp") or x.get("sysTime") or "", (x.get("acquirerName") or "")[:34],
        "Sale" if sale else (x.get("acqSaleType") or "?"), "{:,}".format(int(n)) if n else "n/a",
        (" (%.2f%%)" % pct_) if pct_ else "", (x.get("acquisitionMode") or "")[:12],
        ("%.2f%%" % after_p) if after_p is not None else "n/a",
        (" (%s sh)" % "{:,}".format(int(after_n))) if after_n else "",
        "promoter " if str(x.get("promoterType") or "").upper() == "Y" else "", x.get("regType") or "")


def watched():
    out = []
    for h in (read_json(data_path("watchlist.json"), "watchlist", required=False) or {}).get("hits", [])[:30]:
        out.append(h["symbol"].upper())
    for p in (read_json(data_path("portfolio.json"), "portfolio", required=False) or {}).get("positions", []):
        out.append(str(p.get("symbol")).upper())
    for r in journal.suggestions(status="watching", limit=50):
        out.append(r["symbol"])
    return list(dict.fromkeys(out))


def print_deals(as_of, rows, min_cr, watch):
    sel = [r for r in rows if r["kind"] != "short" and (r["value"] or 0) >= min_cr * 1e7]
    sel.sort(key=lambda r: -(r["value"] or 0))
    print("NSE large deals for %s: %d bulk, %d block, %d short-sell reports." % (
        as_of, sum(1 for r in rows if r["kind"] == "bulk"), sum(1 for r in rows if r["kind"] == "block"),
        sum(1 for r in rows if r["kind"] == "short")))
    print("Deals of %s or more (largest first)%s:" % (crore(min_cr * 1e7), "" if sel else ": none"))
    for r in sel[:40]:
        print("  %-5s %-4s %-12s %14s  %12s sh at %9.2f  %s%s%s" % (
            r["kind"], r["side"] or "", r["symbol"], crore(r["value"]), "{:,}".format(r["qty"] or 0), r["price"] or 0,
            (r["client"] or "")[:40], ("  [round trip, net %+d sh]" if r.get("round_trip") else "  [bought and sold, net %+d sh]")
            % r["net_qty"] if r.get("net_qty") is not None else "",
            "  <- WATCHED" if r["symbol"] in watch else ""))
    rt = sum(1 for r in sel if r.get("round_trip"))
    if rt:
        print("%d of these are round trips: the same client bought AND sold that stock that day (market making or "
              "arbitrage), not a position. They are not logged as suggestions." % rt)
    hits = [r for r in rows if r["symbol"] in watch and r["kind"] != "short"]
    if hits and not any(r in sel for r in hits):
        print("Your watched stocks in the deals:")
        for r in hits:
            print("  %-5s %-4s %-12s %s  %s" % (r["kind"], r["side"] or "", r["symbol"], crore(r["value"]), r["client"]))
    print("Bulk and block deals are public reports of trades already done; they say who traded, not what comes next.")


def print_pit(sym, rows, days=None):
    if not rows:
        print("%s: no insider-trading (PIT) disclosures%s." % (sym, (" in the last %d days" % days) if days else
                                                                 " in the period"))
        return
    print("%s insider trades disclosed (SEBI PIT), newest first:" % sym)
    for r in sorted(rows, key=lambda r: r["disclosed"] or "", reverse=True)[:25]:
        print("  %s  %-28s %-20s %-4s %12s sh %14s  %-14s traded %s%s" % (
            (r["disclosed"] or "")[:10], (r["who"] or "")[:28], (r["category"] or "")[:20], r["side"][:4],
            "{:,}".format(r["shares"] or 0), crore(r["value"]) if r["value"] else "n/a", (r["mode"] or "")[:14],
            r["traded_to"] or "?", (" (disclosed after %d days)" % r["days_to_disclose"]) if r["days_to_disclose"] and
            r["days_to_disclose"] > 2 else ""))
    mk = [r for r in rows if (r["mode"] or "").lower().startswith("market")]
    b = sum((r["value"] or 0) for r in mk if r["side"] == "buy")
    s = sum((r["value"] or 0) for r in mk if r["side"] == "sell")
    print("Open-market trades only: bought %s, sold %s. ESOPs, gifts and off-market transfers are not market signals."
          % (crore(b), crore(s)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("deals")
    p.add_argument("--min-cr", type=float, default=10.0)
    p.add_argument("--json", action="store_true")
    for name in ("pit", "sast"):
        p = sub.add_parser(name)
        p.add_argument("symbol")
        p.add_argument("--days", type=int, default=120)
        p.add_argument("--json", action="store_true")
    p = sub.add_parser("watch")
    p.add_argument("--days", type=int, default=30)
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    now = now_ist()
    store = read_json(OUT, "insider", required=False) or {}
    if a.cmd == "deals":
        as_of, rows = deals()
        watch = set(watched())
        store["deals"] = {"as_of": as_of, "fetched": now.strftime("%Y-%m-%d %H:%M"), "rows": rows}
        write_json(OUT, store)
        big = [r for r in rows if r["kind"] != "short" and not r.get("round_trip") and
               ((r["value"] or 0) >= a.min_cr * 1e7 or r["symbol"] in watch)]
        for r in big:
            journal.record_suggestion("deal", r["symbol"], "%s %s %s deal %s (%s at %.2f) by %s" % (
                r["symbol"], r["kind"], r["side"], crore(r["value"]), "{:,}".format(r["qty"] or 0), r["price"] or 0,
                r["client"]), r, "NSE large deals", "%s %s %s %s" % (as_of, r["kind"], r["client"], r["side"]))
        if a.json:
            print(json.dumps({"as_of": as_of, "rows": rows}, indent=2))
        else:
            print_deals(as_of, rows, a.min_cr, watch)
        return 0
    if a.cmd == "pit":
        sym = a.symbol.upper()
        rows = pit(sym, a.days)
        store.setdefault("pit", {})[sym] = {"fetched": now.strftime("%Y-%m-%d %H:%M"), "rows": rows}
        write_json(OUT, store)
        for r in rows:
            if (r["mode"] or "").lower().startswith("market") and (r["category"] or "").lower().startswith(("promoter", "director", "key")):
                journal.record_suggestion("insider", sym, "%s: %s (%s) %s %s on market" % (
                    sym, r["who"], r["category"], r["side"], crore(r["value"]) if r["value"] else ""), r,
                    "NSE PIT disclosures", "%s %s" % (r["disclosed"], r["who"]))
        if a.json:
            print(json.dumps(rows, indent=2))
        else:
            print_pit(sym, rows, a.days)
        return 0
    if a.cmd == "sast":
        sym = a.symbol.upper()
        rows = sast(sym)
        store.setdefault("sast", {})[sym] = {"fetched": now.strftime("%Y-%m-%d %H:%M"), "rows": rows[:50]}
        write_json(OUT, store)
        if a.json:
            print(json.dumps(rows[:50], indent=2))
        else:
            print("%s SAST Reg. 29 disclosures (newest first):" % sym)
            for x in rows[:20]:
                print("  " + sast_line(x))
            print("Reg. 29: holdings crossing 5%, then every 2% change. 'Others' or off-market modes are often "
                  "transfers, pledges or inheritances, not market buying.")
        return 0
    # watch
    syms = watched()
    if not syms:
        raise NDTError("nothing watched: run nse-scanner, hold a position, or mark a suggestion 'watching'")
    as_of, rows = deals()
    hits = [r for r in rows if r["symbol"] in syms and r["kind"] != "short"]
    print("Deals on %s for your %d watched stocks: %s" % (as_of, len(syms), "none" if not hits else ""))
    for r in hits:
        print("  %-5s %-4s %-12s %s  %s" % (r["kind"], r["side"], r["symbol"], crore(r["value"]), r["client"]))
    for s in syms[:15]:
        try:
            print_pit(s, pit(s, a.days), a.days)
        except NDTError as e:
            print("%s: %s" % (s, e))
    return 0


if __name__ == "__main__":
    _boot.run(main)
