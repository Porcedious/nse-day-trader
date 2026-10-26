#!/usr/bin/env python3
"""IPO Intel (nse-ipo): calendar, consolidated subscription, lot maths, RHP sections, GMP log, your applications.

    python3 tools/ipo.py list                          # open + upcoming + listed in the last 30 days -> data/ipo.json
    python3 tools/ipo.py list --status past --days 90
    python3 tools/ipo.py detail JPL                    # price band, lots per category, dates, consolidated subscription
    python3 tools/ipo.py rhp JPL [--ratios]            # download the RHP (or the price-band ads), find the key sections
    python3 tools/ipo.py gmp JPL --gmp 45 --source "site name, 24-Oct 11:00"     # record one GMP reading
    python3 tools/ipo.py apply JPL --category retail --lots 1 --cutoff --via "Upstox app"
    python3 tools/ipo.py status JPL --allotted 12      # or --not-allotted
    python3 tools/ipo.py allotment JPL                 # registrar, its allotment-status page, the dates
    python3 tools/ipo.py listing TONBO                 # listing-day open/close vs the issue price; updates your P&L

Sources (public): www.nseindia.com/api ipo-current-issue, all-upcoming-issues?category=ipo, public-past-issues,
ipo-detail?symbol=X&series=EQ (issueInfo; activeCat = CONSOLIDATED NSE+BSE subscription by category, with NSE's
update time), nsearchives RHP_<SYM>.zip and RATIOS_<SYM>.zip; Upstox IPO API with a token (SME issues, timeline).
Rules:
  * Subscription is always the CONSOLIDATED NSE+BSE figure (activeCat). ipo-current-issue's noOfTime is NSE-only
    (JPL: 12.45x NSE-only vs 22.19x consolidated) and is never shown as the subscription.
  * GMP is the unofficial grey market: unregulated, can swing, not a forecast. It is recorded by hand from at least
    two sources found at the time (the agent searches; this tool never scrapes), each with its source and time.
  * Categories at the upper band: retail up to Rs 2 lakh; small NII (sHNI) above Rs 2 lakh up to Rs 10 lakh; big NII
    (bHNI) above Rs 10 lakh. Oversubscribed retail is a lottery: at X times, if every application were one lot,
    about 1 in X would get a lot (real odds are better when many applied for more lots).
  * Allotment status is checked by Utkarsh on the registrar's page with his PAN: this tool only gives the link and
    the date. It never asks for, prints or stores a PAN, UPI ID or bank detail.
  * SEBI's T+3 timeline: allotment on T+1, refunds and demat credit T+2, listing T+3 (working days after the close);
    Upstox's timeline replaces these estimates when a token exists.
  * RHP text: tools/pdftext.swift (macOS PDFKit, Vision OCR for image pages); numbers from an OCR page are marked
    "OCR: verify". The tool finds sections and quotes them; it never invents a number.
Not advice: the facts and the risks, never "apply" or "skip".
"""

import argparse
import datetime
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import zipfile

import _boot  # noqa: F401
from ndt import journal, net, upstox, yahoo
from ndt.clock import now_ist, session
from ndt.util import DISCLAIMER, NDTError, ROOT, cache_path, clean_symbol, data_path, inr, read_json, write_json

OUT = data_path("ipo.json")
IPO_DIR = data_path("ipo")
GMP = data_path("ipo", "gmp.json")
REF = "https://www.nseindia.com/market-data/all-upcoming-issues-ipo"
RETAIL_MAX, SHNI_MAX = 200000.0, 1000000.0
GMP_WARNING = ("GMP is the unofficial grey market: unregulated, thinly traded, can swing a lot in a day, and is NOT "
               "a forecast of the listing price.")
REGISTRARS = (("kfin", "KFin Technologies", "https://ipostatus.kfintech.com/"),
              ("link intime", "MUFG Intime (formerly Link Intime)", "https://in.mpms.mufg.com/Initial_Offer/public-issues.html"),
              ("mufg", "MUFG Intime (formerly Link Intime)", "https://in.mpms.mufg.com/Initial_Offer/public-issues.html"),
              ("bigshare", "Bigshare Services", "https://ipo.bigshareonline.com/IPO_Status.html"),
              ("skyline", "Skyline Financial Services", "https://www.skylinerta.com/ipo.php"),
              ("cameo", "Cameo Corporate Services", "https://ipostatus1.cameoindia.com/"),
              ("purva", "Purva Sharegistry", "https://www.purvashare.com/investor-service/ipo-query"),
              ("maashitla", "Maashitla Securities", "https://maashitla.com/allotment-status/public-issues"))
EXCHANGE_CHECKS = ("NSE: https://www.nseindia.com/invest/check-trades-bids-verify-ipo-bids",
                   "BSE: https://www.bseindia.com/investors/appli_check.aspx")
# headings must stand on their own line: "see Risk Factors on page 30" is a cross-reference, not the section
SECTIONS = (("objects", r"(?m)^\s*OBJECTS OF THE (?:OFFER|ISSUE)\s*$"),
            ("basis_price", r"(?m)^\s*BASIS FOR (?:THE )?(?:OFFER|ISSUE) PRICE\s*$"),
            ("financials", r"(?m)^\s*(?:SUMMARY (?:OF )?(?:THE )?(?:RESTATED )?(?:CONSOLIDATED )?FINANCIAL (?:INFORMATION|STATEMENTS)|"
                           r"RESTATED (?:CONSOLIDATED |STANDALONE )?FINANCIAL (?:INFORMATION|STATEMENTS))\s*$"),
            ("risks", r"(?m)^\s*(?:SECTION [IVX]+\W+)?RISK FACTORS\s*$"),
            ("offer_structure", r"(?m)^\s*(?:THE (?:OFFER|ISSUE)|(?:OFFER|ISSUE) STRUCTURE|STRUCTURE OF THE (?:OFFER|ISSUE))\s*$"),
            ("shareholding", r"(?m)^\s*(?:CAPITAL STRUCTURE|SHAREHOLDING PATTERN)\s*$"))
EQUITY_TYPES = ("EQ", "BE", "SME")       # NSE public-past-issues securityType of equity IPOs (BE: trade-for-trade)
MON = {m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), 1)}


# ---------------------------------------------------------------- parsing

def _date(text):
    """'21-Oct-2026' / '21-OCT-2026' -> date, else None."""
    m = re.search(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})", str(text or ""))
    if not m or m.group(2).upper() not in MON:
        return None
    return datetime.date(int(m.group(3)), MON[m.group(2).upper()], int(m.group(1)))


def first_number(text):
    """The first number in a text: 'Rs. 2,00,000' -> 200000.0 (the dot of 'Rs.' is not a decimal point)."""
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)", str(text or ""))
    return float(m.group(1).replace(",", "")) if m else None


def _num(text):
    try:
        return float(str(text).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def price_band(text):
    """'Rs. 1065 to Rs. 1119 per Equity Share' / 'Rs.665 to Rs.700' -> (1065.0, 1119.0); a fixed price -> (p, p)."""
    nums = [float(x.replace(",", "")) for x in re.findall(r"(\d[\d,]*(?:\.\d+)?)", str(text or ""))]
    nums = [n for n in nums if n > 0]
    if not nums:
        return None, None
    return (nums[0], nums[1]) if len(nums) > 1 else (nums[0], nums[0])


def parse_issue_info(doc):
    """ipo-detail issueInfo.dataList (title/value rows; None titles continue the previous row) -> dict."""
    rows, last = {}, None
    for x in ((doc or {}).get("issueInfo") or {}).get("dataList") or []:
        t, v = x.get("title"), str(x.get("value") or "").strip().strip('"').strip()
        if t:
            last = t.strip()
            rows[last] = v
        elif last:
            rows[last] = (rows[last] + "; " + v) if rows[last] else v
    lo, hi = price_band(rows.get("Price Range"))
    lot = first_number(rows.get("Bid Lot"))
    period = rows.get("Issue Period") or ""
    dates = re.findall(r"\d{1,2}-[A-Za-z]{3}-\d{4}", period)
    disc = re.search(r"Rs\.?\s*(\d+(?:\.\d+)?)", rows.get("Discount") or "")
    return {"symbol": rows.get("Symbol") or (doc or {}).get("issueInfo", {}).get("symbol"),
            "name": (doc or {}).get("companyName"), "price_low": lo, "price_high": hi,
            "lot": int(lot) if lot else None, "open": _date(dates[0]).isoformat() if dates else None,
            "close": _date(dates[-1]).isoformat() if dates else None, "issue_type": rows.get("Issue Type"),
            "issue_size_text": (rows.get("Issue Size") or "")[:400], "face_value": rows.get("Face Value"),
            "tick": rows.get("Tick Size"), "employee_discount": float(disc.group(1)) if disc else None,
            "upi_cutoff": (rows.get("Cut-off time for UPI Mandate Confirmation") or "")[:160],
            "registrar": (rows.get("Name of the Registrar") or "").strip(), "rhp_url": rows.get("Red Herring Prospectus"),
            "ratios_url": rows.get("Ratios / Basis of Issue Price"), "anchor_url": rows.get("Anchor Allocation Report"),
            "retail_max": first_number(rows.get("Maximum Subscription Amount for Retail Investor")),
            "employee_max": first_number(rows.get("Maximum Subscription Amount for Eligible Employee")),
            "shareholder_max": first_number(rows.get("Maximum Subscription Amount for Shareholders")),
            "lead_managers": (rows.get("Book Running Lead Managers") or "")[:600]}


SR = {"1": "qib", "2": "nii", "2.1": "bnii", "2.2": "snii", "3": "retail", "4": "employee", "5": "shareholder"}


def parse_subscription(active):
    """activeCat (or ipo-active-category) -> consolidated times subscribed by category, with NSE's update time."""
    out = {"basis": "consolidated NSE+BSE (NSE activeCat)", "update_time": None}
    for x in (active or {}).get("dataList") or []:
        if str(x.get("category", "")).strip() == "Category":
            continue                                       # the header row
        sr = str(x.get("srNo") or "").strip()
        times = _num(x.get("noOfTotalMeant"))
        if sr in SR and times is not None:
            out[SR[sr]] = round(times, 2)
            out[SR[sr] + "_offered"] = _num(x.get("noOfShareOffered"))
            out[SR[sr] + "_bid"] = _num(x.get("noOfSharesBid"))
        elif str(x.get("category", "")).strip().lower() == "total" and times is not None:
            out["total"] = round(times, 2)
            out["total_offered"], out["total_bid"] = _num(x.get("noOfShareOffered")), _num(x.get("noOfSharesBid"))
    ut = str((active or {}).get("updateTime") or "")
    m = re.search(r"(\d{1,2}-[A-Za-z]{3}-\d{4}\s+\d{2}:\d{2}(?::\d{2})?)", ut)
    out["update_time"] = m.group(1) if m else (ut or None)
    return out


def lot_maths(upper, lot, retail_max=RETAIL_MAX):
    """Amounts and lot limits at the upper band (bids at cut-off are blocked at the upper band)."""
    if not upper or not lot:
        return None
    one = upper * lot
    retail = int((retail_max or RETAIL_MAX) // one)
    shni_min = int(math.floor(RETAIL_MAX / one)) + 1          # the smallest bid above Rs 2 lakh
    shni_max = int(SHNI_MAX // one)
    bhni_min = int(math.floor(SHNI_MAX / one)) + 1            # the smallest bid above Rs 10 lakh
    return {"one_lot_amount": round(one, 2), "retail_max_lots": retail, "retail_max_amount": round(retail * one, 2),
            "shni_min_lots": shni_min, "shni_min_amount": round(shni_min * one, 2), "shni_max_lots": shni_max,
            "bhni_min_lots": bhni_min, "bhni_min_amount": round(bhni_min * one, 2)}


def retail_odds(times):
    if not times or times <= 1:
        return "Retail is not oversubscribed (%.2fx): every valid retail bid can expect at least what it bid for." % (times or 0)
    return ("Retail %.2fx: if every retail application were one lot, about 1 in %.0f would get a lot (a lottery); the "
            "real odds are better when many applied for more lots." % (times, times))


def registrar_page(name):
    low = (name or "").lower()
    for key, label, url in REGISTRARS:
        if key in low:
            return label, url
    return name or "the registrar", None


def t_plus(close, n):
    """The n-th NSE working day after the close (SEBI T+3 timeline)."""
    d, k = close, 0
    for _ in range(30):
        d += datetime.timedelta(days=1)
        if session(d):
            k += 1
            if k == n:
                return d
    return None


# ---------------------------------------------------------------- fetching

def nse_detail(sym):
    return net.nse().api("ipo-detail?symbol=%s&series=EQ" % urllib.parse.quote(sym), REF)


def listings(status, days):
    """NSE current + upcoming + recent past issues -> list of issue dicts (mainboard; SME past by securityType)."""
    n = net.nse()
    issues, errors = {}, []
    today = now_ist().date()
    if status in ("current", "all", "upcoming"):
        for path, st in (("ipo-current-issue", "open"), ("all-upcoming-issues?category=ipo", "upcoming")):
            try:
                rows = n.api(path, REF)
            except NDTError as e:
                errors.append("%s: %s" % (path.split("?")[0], e))
                continue
            for x in rows if isinstance(rows, list) else []:
                sym = str(x.get("symbol") or "").upper()
                if not sym:
                    continue
                o, c = _date(x.get("issueStartDate")), _date(x.get("issueEndDate"))
                state = "upcoming" if o and o > today else "open" if (o and c and o <= today <= c) else \
                    "closed" if c and c < today else st
                lo, hi = price_band(x.get("issuePrice"))
                issues.setdefault(sym, {"symbol": sym, "name": x.get("companyName"), "type": "mainboard", "status": state,
                                        "open": o.isoformat() if o else None, "close": c.isoformat() if c else None,
                                        "price_low": lo, "price_high": hi, "series": x.get("series"),
                                        "source": "NSE " + path.split("?")[0]})
    if status in ("past", "all"):
        try:
            rows = n.api("public-past-issues", REF)
        except NDTError as e:
            rows = []
            errors.append("public-past-issues: %s" % e)
        for x in rows if isinstance(rows, list) else []:
            ld = _date(x.get("listingDate"))
            if not ld or (today - ld).days > days or ld > today:
                continue
            if str(x.get("securityType") or "").upper() not in EQUITY_TYPES:
                continue                                   # bonds/NCDs (N0, DEBT, Z9, ...) are not equity IPOs
            end = _date(x.get("ipoEndDate"))
            if end and (ld - end).days > 30:
                continue                                   # a migration or relisting, not this issue's listing
            sym = str(x.get("symbol") or "").upper()
            lo, hi = price_band(x.get("priceRange"))
            issues.setdefault(sym, {"symbol": sym, "name": x.get("company"), "status": "listed",
                                    "type": "sme" if str(x.get("securityType") or "").upper() == "SME" else "mainboard",
                                    "open": (_date(x.get("ipoStartDate")) or ld).isoformat(),
                                    "close": (_date(x.get("ipoEndDate")) or ld).isoformat(), "price_low": lo,
                                    "price_high": hi, "issue_price": _num(x.get("issuePrice")),
                                    "listing_date": ld.isoformat(), "source": "NSE public-past-issues"})
    if upstox.has_token():
        for st in ("open", "upcoming"):
            try:
                for x in upstox.ipos(st):
                    it = from_upstox(x, st)
                    if it and it["symbol"] not in issues:
                        issues[it["symbol"]] = it
            except NDTError as e:
                errors.append("Upstox IPOs: %s" % e)
    else:
        errors.append("SME open/upcoming issues need the Upstox token (NSE's SME endpoints return the mainboard list)")
    return list(issues.values()), errors


def from_upstox(x, status):
    """One Upstox IPO API row -> an issue: name, SME or mainboard, bidding dates and price band (fields checked against
    the live API on 2026-10-26: bidding_start_date / bidding_end_date as YYYY-MM-DD, minimum_price / maximum_price in
    rupees, issue_type "regular" or "sme"). None when Upstox has not given it a symbol yet."""
    sym = str(x.get("symbol") or x.get("trading_symbol") or "").upper()
    if not sym or sym == "NONE":
        return None

    def day(k):
        try:
            return datetime.date.fromisoformat(str(x.get(k))[:10]).isoformat()
        except ValueError:
            return None

    it = {"symbol": sym, "name": x.get("name"), "status": status,
          "type": "sme" if "sme" in str(x.get("issue_type") or "").lower() else "mainboard",
          "open": day("bidding_start_date"), "close": day("bidding_end_date"),
          "price_low": _num(x.get("minimum_price")), "price_high": _num(x.get("maximum_price")),
          "upstox_id": x.get("id"), "source": "Upstox IPO API"}
    return {k: v for k, v in it.items() if v is not None}


def subscription(sym):
    try:
        return parse_subscription(net.nse().api("ipo-active-category?symbol=%s" % urllib.parse.quote(sym), REF))
    except NDTError:
        return None


# ---------------------------------------------------------------- commands

def cmd_list(a):
    now = now_ist()
    issues, errors = listings("all", a.days)          # always save the full picture; --status filters the print
    for it in issues:
        if it["status"] in ("open", "upcoming", "closed") and it["type"] == "mainboard":
            it["subscription"] = subscription(it["symbol"])
        it["gmp"] = (read_json(GMP, "gmp", required=False) or {}).get(it["symbol"], [])
        if it["status"] in ("open", "upcoming"):
            journal.record_suggestion("ipo", it["symbol"], "%s IPO %s (%s to %s, Rs %s-%s)" % (
                it["symbol"], it["status"], it.get("open"), it.get("close"), it.get("price_low"), it.get("price_high")),
                it, it.get("source"), "%s %s..%s" % (it["symbol"], it.get("open"), it.get("close")))
    order = {"open": 0, "upcoming": 1, "closed": 2, "listed": 3}
    issues.sort(key=lambda i: (order.get(i["status"], 9), i.get("close") or "", i["symbol"]))
    old = read_json(OUT, "ipo", required=False) or {}
    doc = {"created_at": now.strftime("%Y-%m-%d %H:%M IST"), "issues": issues, "errors": errors,
           "details": old.get("details") or {}}               # ipo.py detail results are kept
    write_json(OUT, doc)
    keep = {"current": ("open", "closed"), "upcoming": ("upcoming",), "past": ("listed",)}.get(a.status)
    if keep:
        issues = [i for i in issues if i["status"] in keep]
    if a.json:
        print(json.dumps(doc, indent=2, default=str))
        return 0
    print("IPOs at %s IST (NSE; subscription = consolidated NSE+BSE):" % now.strftime("%Y-%m-%d %H:%M"))
    for it in issues:
        sub = it.get("subscription") or {}
        when = "%s to %s" % (it["open"], it["close"]) if it.get("open") and it.get("close") else "dates not announced"
        print("  %-9s %-11s %-9s %-24s  Rs %s-%s%s%s" % (
            it["status"].upper(), it["symbol"], it["type"], when,
            _p(it.get("price_low")), _p(it.get("price_high")),
            ("  subscribed %.2fx (retail %s, NSE %s)" % (sub["total"], _x(sub.get("retail")), sub.get("update_time")))
            if sub.get("total") else "", ("  listed %s" % it["listing_date"]) if it.get("listing_date") else ""))
    for e in errors:
        print("note: " + e)
    print("Wrote data/ipo.json. Not advice: the facts and the risks, your decision.")
    return 0


def _p(x):
    return "-" if x is None else ("%g" % x)


def _x(x):
    return "-" if x is None else "%.2fx" % x


def detail_doc(sym):
    raw = nse_detail(sym)
    info = parse_issue_info(raw)
    sub = parse_subscription(raw.get("activeCat")) if raw.get("activeCat") else subscription(sym)
    info["subscription"] = sub
    info["lots"] = lot_maths(info["price_high"], info["lot"], info.get("retail_max"))
    if info.get("close"):
        c = datetime.date.fromisoformat(info["close"])
        info["timeline_estimate"] = {"allotment": str(t_plus(c, 1)), "refund_and_credit": str(t_plus(c, 2)),
                                     "listing": str(t_plus(c, 3)), "basis": "SEBI T+3 (working days after the close)"}
    info["gmp"] = (read_json(GMP, "gmp", required=False) or {}).get(sym, [])
    return info


def cmd_detail(a):
    sym = clean_symbol(a.symbol)
    info = detail_doc(sym)
    store = read_json(OUT, "ipo", required=False) or {"issues": []}
    store.setdefault("details", {})[sym] = dict(info, fetched=now_ist().strftime("%Y-%m-%d %H:%M IST"))
    write_json(OUT, store)
    if a.json:
        print(json.dumps(info, indent=2, default=str))
        return 0
    L = info["lots"] or {}
    print("%s (%s): %s, Rs %s to Rs %s, lot %s shares. Bidding %s to %s." % (
        info.get("name"), sym, info.get("issue_type"), _p(info["price_low"]), _p(info["price_high"]), info.get("lot"),
        info.get("open"), info.get("close")))
    if L:
        print("At the upper band: one lot = %s. Retail up to %d lots (%s). Small NII from %d lots (%s) to %d lots; big "
              "NII from %d lots (%s)." % (inr(L["one_lot_amount"]), L["retail_max_lots"], inr(L["retail_max_amount"]),
                                         L["shni_min_lots"], inr(L["shni_min_amount"]), L["shni_max_lots"],
                                         L["bhni_min_lots"], inr(L["bhni_min_amount"])))
    if info.get("employee_discount"):
        print("Employee discount Rs %g a share (employee bids up to %s)." % (info["employee_discount"],
                                                                         inr(info.get("employee_max") or 0, 0)))
    if info.get("upi_cutoff"):
        print("UPI mandate cut-off: %s" % info["upi_cutoff"])
    s = info.get("subscription") or {}
    if s.get("total"):
        print("Subscription, consolidated NSE+BSE (%s): total %.2fx | QIB %s | NII %s (big %s, small %s) | retail %s | "
              "employees %s | shareholders %s." % (s.get("update_time"), s["total"], _x(s.get("qib")), _x(s.get("nii")),
                                                   _x(s.get("bnii")), _x(s.get("snii")), _x(s.get("retail")),
                                                   _x(s.get("employee")), _x(s.get("shareholder"))))
        print(retail_odds(s.get("retail")))
    t = info.get("timeline_estimate")
    if t:
        print("Timeline (estimate, %s): allotment %s, refund/credit %s, listing %s." % (
            t["basis"], t["allotment"], t["refund_and_credit"], t["listing"]))
    label, url = registrar_page(info.get("registrar"))
    print("Registrar: %s%s." % (label, (" (allotment status: %s)" % url) if url else ""))
    for k in ("rhp_url", "ratios_url"):
        if info.get(k):
            print("%s: %s" % ({"rhp_url": "RHP", "ratios_url": "Basis of price / ads"}[k], info[k]))
    if info["gmp"]:
        g = info["gmp"][-1]
        print("Latest GMP you recorded: Rs %g (%s, %s). %s" % (g["gmp"], g["source"], g["at"], GMP_WARNING))
    print(DISCLAIMER)
    return 0


def pdftext_bin():
    b = cache_path("bin", "pdftext")
    if os.path.exists(b):
        return b
    src = os.path.join(ROOT, "tools", "pdftext.swift")
    if shutil.which("swiftc"):
        print("Compiling the PDF reader once (macOS PDFKit + Vision; a few minutes the first time)...", file=sys.stderr)
        os.makedirs(os.path.dirname(b), exist_ok=True)
        subprocess.run(["swiftc", "-O", "-o", b, src], check=False, timeout=1800)
        if os.path.exists(b):
            return b
    raise NDTError("no PDF reader: install Xcode command line tools (xcode-select --install), then run "
                   "swiftc -O -o data/cache/bin/pdftext tools/pdftext.swift")


def find_sections(pages):
    """[(page_no, how, text)] -> {section: {page, how, excerpt}}: the first page that STARTS a section, skipping
    contents pages (a page naming three or more of the headings is a table of contents)."""
    out = {}
    for no, how, text in pages:
        up = text.upper()
        hits = [k for k, rx in SECTIONS if re.search(rx, up)]
        if len(hits) >= 3:
            continue
        for k in hits:
            if k not in out:
                m = re.search(dict(SECTIONS)[k], up)
                out[k] = {"page": no, "how": how, "excerpt": text[m.start():m.start() + 1500].strip()}
    return out


def split_pages(text):
    pages = []
    for m in re.finditer(r"=== page (\d+) of \d+ \((\w+)\) ===\n(.*?)(?=\n=== page \d+ of \d+ \(|\Z)", text, re.S):
        pages.append((int(m.group(1)), m.group(2), m.group(3)))
    return pages


def safe_extract(zf, dest):
    """Extract only PDFs, by their base name (no path from the archive is trusted)."""
    out = []
    for name in zf.namelist():
        base = os.path.basename(name)
        if not base.lower().endswith(".pdf") or base.startswith("."):
            continue
        path = os.path.join(dest, base)
        with zf.open(name) as src, open(path, "wb") as dst:
            shutil.copyfileobj(src, dst)
        out.append(path)
    return out


def cmd_rhp(a):
    sym = clean_symbol(a.symbol)
    info = parse_issue_info(nse_detail(sym))
    url = info.get("ratios_url") if a.ratios else info.get("rhp_url")
    if not url:
        raise NDTError("NSE lists no %s for %s" % ("price-band ads (RATIOS)" if a.ratios else "RHP", sym))
    folder = os.path.join(IPO_DIR, sym)
    os.makedirs(folder, exist_ok=True)
    zpath = os.path.join(folder, os.path.basename(url))
    if not os.path.exists(zpath):
        print("Downloading %s (can be tens of MB)..." % url, file=sys.stderr)
        with open(zpath + ".tmp", "wb") as fh:
            fh.write(net.nse().archive(url))
        os.replace(zpath + ".tmp", zpath)
    try:
        with zipfile.ZipFile(zpath) as zf:
            pdfs = safe_extract(zf, folder)
    except zipfile.BadZipFile:
        raise NDTError("%s is not a valid zip" % os.path.relpath(zpath, ROOT))
    if not pdfs:
        raise NDTError("no PDF inside %s" % os.path.basename(zpath))
    reader = pdftext_bin()
    notes = {"symbol": sym, "source": url, "created_at": now_ist().strftime("%Y-%m-%d %H:%M IST"), "files": {}}
    for p in sorted(pdfs):
        txt = p[:-4] + ".txt"
        if not os.path.exists(txt):
            r = subprocess.run([reader, p], capture_output=True, text=True, timeout=3600)
            if r.returncode != 0:
                notes["files"][os.path.basename(p)] = {"error": r.stderr.strip()[:200]}
                continue
            with open(txt, "w", encoding="utf-8") as fh:
                fh.write(r.stdout)
        with open(txt, encoding="utf-8") as fh:
            pages = split_pages(fh.read())
        notes["files"][os.path.basename(p)] = {
            "pages": len(pages), "ocr_pages": sum(1 for _, how, _ in pages if how == "ocr"),
            "empty_pages": sum(1 for _, how, _ in pages if how == "empty"), "sections": find_sections(pages)}
    write_json(os.path.join(folder, "notes.json"), notes)
    print("%s %s: %d PDF(s) in %s" % (sym, "price-band ads" if a.ratios else "RHP", len(pdfs), os.path.relpath(folder, ROOT)))
    for f, v in notes["files"].items():
        if v.get("error"):
            print("  %s: %s" % (f, v["error"]))
            continue
        print("  %s: %d pages (%d by OCR, %d empty)" % (f, v["pages"], v["ocr_pages"], v["empty_pages"]))
        for k, s in v["sections"].items():
            print("    %-16s page %-4d%s %s" % (k, s["page"], " [OCR: verify numbers]" if s["how"] == "ocr" else "",
                                               re.sub(r"\s+", " ", s["excerpt"])[:110]))
    print("Wrote %s. Read the sections in the .txt files before quoting any number; nothing is inferred." %
          os.path.relpath(os.path.join(folder, "notes.json"), ROOT))
    return 0


def cmd_gmp(a):
    sym = clean_symbol(a.symbol)
    if not a.source or len(a.source.strip()) < 3:
        raise NDTError("--source is required: where the GMP was read, and when")
    at = a.at or now_ist().strftime("%Y-%m-%d %H:%M")
    book = read_json(GMP, "gmp", required=False) or {}
    book.setdefault(sym, []).append({"gmp": a.gmp, "source": a.source.strip(), "at": at,
                                     "recorded": now_ist().strftime("%Y-%m-%d %H:%M:%S")})
    write_json(GMP, book)
    store = read_json(OUT, "ipo", required=False) or {}
    upper = None
    for it in store.get("issues", []) + list((store.get("details") or {}).values()):
        if str(it.get("symbol", "")).upper() == sym and it.get("price_high"):
            upper = it["price_high"]
    rows = book[sym]
    print("%s GMP readings (%d):" % (sym, len(rows)))
    for r in rows[-8:]:
        print("  %s  Rs %g  (%s)" % (r["at"], r["gmp"], r["source"]))
    if upper:
        est = upper + a.gmp
        print("Upper band Rs %g + GMP Rs %g = Rs %g (%+.1f%% over the band) if the grey market were right." % (
            upper, a.gmp, est, 100 * a.gmp / upper))
    srcs = {r["source"].split(",")[0].strip().lower() for r in rows[-6:]}
    if len(srcs) < 2:
        print("Only one source so far: record a second one before reading anything into it.")
    print(GMP_WARNING)
    return 0


CATEGORY_LIMITS = {"retail": (0, RETAIL_MAX), "shni": (RETAIL_MAX, SHNI_MAX), "bhni": (SHNI_MAX, float("inf")),
                   "employee": (0, 500000.0), "shareholder": (0, RETAIL_MAX)}


def cmd_apply(a):
    sym = clean_symbol(a.symbol)
    info = detail_doc(sym)
    lot, upper = info.get("lot"), info.get("price_high")
    if not lot or not upper:
        raise NDTError("no price band or lot for %s yet" % sym)
    price = upper if a.cutoff or a.price is None else float(a.price)
    if not (info["price_low"] or 0) <= price <= upper:
        raise NDTError("bid price %g is outside the band %g-%g" % (price, info["price_low"], upper))
    if a.category in ("shni", "bhni") and a.cutoff:
        raise NDTError("NII bids cannot be at cut-off: give --price")
    disc = (info.get("employee_discount") or 0) if a.category == "employee" else 0
    amount = round(a.lots * lot * (price - disc), 2)
    lo, hi = CATEGORY_LIMITS[a.category]
    if not lo < amount <= hi:
        raise NDTError("%s for %s is outside the %s range (%s to %s)" % (inr(amount), sym, a.category, inr(lo, 0),
                                                                         "no limit" if hi == float("inf") else inr(hi, 0)))
    gmp = info["gmp"][-1]["gmp"] if info["gmp"] else None
    aid = journal.add_ipo_application(symbol=sym, name=info.get("name"), issue_type="mainboard", category=a.category,
                                      lots=a.lots, lot_size=lot, shares=a.lots * lot, bid_price=price,
                                      cutoff=1 if a.cutoff else 0, amount=amount, via=a.via, status="applied",
                                      gmp_at_apply=gmp, subscription_at_apply=json.dumps(info.get("subscription")),
                                      note=a.note)
    for s in journal.suggestions(kind="ipo", symbol=sym, limit=5):
        journal.decide(s["id"], status="applied", note="application #%d" % aid)
    print("Recorded application #%d: %s %s, %d lot(s) = %d shares at %s%s, %s blocked, via %s." % (
        aid, sym, a.category, a.lots, a.lots * lot, ("cut-off (Rs %g)" % price) if a.cutoff else ("Rs %g" % price),
        (" less Rs %g discount" % disc) if disc else "", inr(amount), a.via or "not given"))
    print("No PAN, UPI ID or bank detail is stored. Check allotment on %s: ipo.py allotment %s." % (
        (info.get("timeline_estimate") or {}).get("allotment", "the allotment date"), sym))
    return 0


def cmd_status(a):
    sym = clean_symbol(a.symbol)
    apps = journal.ipo_applications(sym)
    if not apps:
        raise NDTError("no application recorded for %s (ipo.py apply)" % sym)
    app = apps[0]
    if a.not_allotted:
        journal.update_ipo_application(app["id"], status="not_allotted", allotted_shares=0)
        print("Recorded: %s not allotted (application #%d). The blocked %s is released by the bank." % (
            sym, app["id"], inr(app["amount"])))
    else:
        n = int(a.allotted)
        st = "allotted" if n >= (app.get("shares") or 0) else "partly_allotted"
        journal.update_ipo_application(app["id"], status=st, allotted_shares=n)
        print("Recorded: %d %s shares allotted (application #%d, %s)." % (n, sym, app["id"], st.replace("_", " ")))
    return 0


def cmd_allotment(a):
    sym = clean_symbol(a.symbol)
    info = detail_doc(sym)
    label, url = registrar_page(info.get("registrar"))
    t = info.get("timeline_estimate") or {}
    print("%s: registrar %s." % (sym, label))
    print("Allotment status: %s (enter your PAN there yourself; this tool never asks for it)." % (url or "the registrar's site"))
    print("Or: " + "; ".join(EXCHANGE_CHECKS))
    if t:
        print("Dates (%s): allotment %s, refunds and demat credit %s, listing %s." % (
            t["basis"], t["allotment"], t["refund_and_credit"], t["listing"]))
    print("Then record it: ipo.py status %s --allotted N  (or --not-allotted)." % sym)
    return 0


def cmd_listing(a):
    sym = clean_symbol(a.symbol)
    store = read_json(OUT, "ipo", required=False) or {}
    issue = next((i for i in store.get("issues", []) if i["symbol"] == sym and i.get("listing_date")), None)
    if issue is None:
        issues, _ = listings("past", 120)
        issue = next((i for i in issues if i["symbol"] == sym), None)
    if not issue or not issue.get("listing_date"):
        raise NDTError("%s is not in NSE's list of issues listed in the last 120 days" % sym)
    ld = datetime.date.fromisoformat(issue["listing_date"])
    bars = {b["t"].date(): b for b in yahoo.chart(sym, "3mo", "1d")["bars"]}
    b = bars.get(ld)
    if not b:
        raise NDTError("no daily bar for %s on its listing day %s yet (Yahoo, free, can lag)" % (sym, ld))
    ip = issue.get("issue_price") or issue.get("price_high")
    print("%s listed %s: issue price Rs %g; listing day open Rs %.2f (%+.1f%%), close Rs %.2f (%+.1f%%) [Yahoo daily]." % (
        sym, ld, ip, b["o"], 100 * (b["o"] / ip - 1), b["c"], 100 * (b["c"] / ip - 1)))
    for app in journal.ipo_applications(sym):
        n = app.get("allotted_shares") or 0
        upd = {"listing_date": ld.isoformat(), "listing_open": b["o"], "listing_close": b["c"], "issue_price": ip}
        if n and app.get("status") in ("allotted", "partly_allotted", "listed"):
            upd["status"] = "listed"
            print("  your %d shares: %s at the open, %s at the close (before any selling charges)." % (
                n, inr(n * (b["o"] - ip), sign=True), inr(n * (b["c"] - ip), sign=True)))
        journal.update_ipo_application(app["id"], **upd)
    print(DISCLAIMER)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("list")
    p.add_argument("--status", default="all", choices=["current", "upcoming", "past", "all"])
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--json", action="store_true")
    for name in ("detail", "rhp", "allotment", "listing"):
        p = sub.add_parser(name)
        p.add_argument("symbol")
        if name == "detail":
            p.add_argument("--json", action="store_true")
        if name == "rhp":
            p.add_argument("--ratios", action="store_true", help="the price-band newspaper ads instead of the RHP")
    p = sub.add_parser("gmp")
    p.add_argument("symbol")
    p.add_argument("--gmp", type=float, required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--at")
    p = sub.add_parser("apply")
    p.add_argument("symbol")
    p.add_argument("--category", required=True, choices=sorted(CATEGORY_LIMITS))
    p.add_argument("--lots", type=int, required=True)
    p.add_argument("--price", type=float)
    p.add_argument("--cutoff", action="store_true")
    p.add_argument("--via")
    p.add_argument("--note")
    p = sub.add_parser("status")
    p.add_argument("symbol")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--allotted", type=int)
    g.add_argument("--not-allotted", action="store_true")
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    return {"list": cmd_list, "detail": cmd_detail, "rhp": cmd_rhp, "gmp": cmd_gmp, "apply": cmd_apply,
            "status": cmd_status, "allotment": cmd_allotment, "listing": cmd_listing}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
