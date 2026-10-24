#!/usr/bin/env python3
"""Results Analyst (nse-results): what a company actually filed, quarter by quarter.

    python3 tools/results.py TCS                    # last 6 quarters, consolidated
    python3 tools/results.py HDFCBANK --standalone
    python3 tools/results.py TCS INFY --json

Source: NSE's "Integrated Filing - Financials" (the format SEBI made compulsory
from the quarter ended December 2024): www.nseindia.com/api/integrated-filing-results,
and the XBRL file the company filed for each quarter (values in rupees, the
company's own tags: RevenueFromOperations, ProfitBeforeTax, ProfitLossForPeriod,
earnings per share...). Quarters before December 2024 are in an older format
and are not read here.

NOTE: NSE's older endpoints (corporates-financial-results, results-comparision)
stop at early 2025 and would silently show stale "latest" results; this tool
does not use them.

Growth is against the same quarter a year earlier (YoY) and the quarter before
(QoQ; many businesses are seasonal). Profit is the profit attributable to the
owners of the company when the filing has it (consolidated), else the profit for
the period. Banks and NBFCs file different line items (interest earned): the
tool says when revenue is not a plain 'revenue from operations'.
The next board meeting for results comes from NSE's event calendar.
"""

import argparse
import datetime
import json
import re
import urllib.parse
import xml.etree.ElementTree as ET

import _boot  # noqa: F401
from ndt import journal, net
from ndt.clock import now_ist
from ndt.instruments import lookup
from ndt.util import NDTError, crore, data_path, pct, read_json, write_json

REF = "https://www.nseindia.com/companies-listing/corporate-filings-financial-results"
TAGS = {
    "revenue": ["RevenueFromOperations", "InterestEarned", "TotalRevenueFromOperations"],
    "other_income": ["OtherIncome"],
    "total_income": ["Income", "TotalIncome"],
    "expenses": ["Expenses", "TotalExpenses"],
    "pbt": ["ProfitBeforeTax", "ProfitLossBeforeTax", "ProfitLossFromOrdinaryActivitiesBeforeTax"],
    "pat": ["ProfitLossForPeriod", "ProfitLossForThePeriod", "NetProfitLossForThePeriod"],
    "pat_owners": ["ProfitOrLossAttributableToOwnersOfParent", "ProfitLossAttributableToOwnersOfParent"],
    "eps_diluted": ["DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
                    "DilutedEarningsLossPerShareFromContinuingOperations", "DilutedEarningsPerShareAfterExtraordinaryItems",
                    "DilutedEarningsLossPerShare"],
    "eps_basic": ["BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
                  "BasicEarningsLossPerShareFromContinuingOperations", "BasicEarningsLossPerShare"],
}


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def parse_xbrl(raw):
    """XBRL XML -> {period_end, period_start, nature, audited, values{...}} for the 3-month context."""
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise NDTError("the XBRL file is not valid XML: %s" % e)
    ctx = {}
    for c in root.iter():
        if _local(c.tag) != "context":
            continue
        per = {_local(x.tag): (x.text or "").strip() for x in c.iter() if _local(x.tag) in ("startDate", "endDate", "instant")}
        has_dim = any(_local(x.tag) == "explicitMember" for x in c.iter())
        ctx[c.get("id")] = (per, has_dim)
    facts = {}
    meta = {}
    for el in root:
        name = _local(el.tag)
        cref = el.get("contextRef")
        if cref not in ctx:
            continue
        per, has_dim = ctx[cref]
        if has_dim:
            continue
        text = (el.text or "").strip()
        if name in ("DateOfStartOfReportingPeriod", "DateOfEndOfReportingPeriod", "NatureOfReportStandaloneConsolidated",
                    "WhetherResultsAreAuditedOrUnaudited", "LevelOfRounding"):
            meta.setdefault((name, per.get("startDate"), per.get("endDate")), text)
        facts.setdefault(name, []).append((per.get("startDate"), per.get("endDate"), text))
    # the quarter: the shortest duration context ending on the reporting period's end
    ends = [v for (n, s, e), v in meta.items() if n == "DateOfEndOfReportingPeriod"]
    starts = [(s, e, v) for (n, s, e), v in meta.items() if n == "DateOfStartOfReportingPeriod"]
    if not ends:
        raise NDTError("the XBRL has no reporting period")
    q_end = max(ends)
    cands = []
    for s, e, v in starts:
        try:
            d0, d1 = datetime.date.fromisoformat(v), datetime.date.fromisoformat(q_end)
        except ValueError:
            continue
        if e == q_end:
            cands.append(((d1 - d0).days, v))
    if not cands:
        raise NDTError("the XBRL has no quarter context")
    q_start = min(cands)[1]
    if (datetime.date.fromisoformat(q_end) - datetime.date.fromisoformat(q_start)).days > 100:
        raise NDTError("the filing has no 3-month figures (only %s to %s)" % (q_start, q_end))
    values, used = {}, {}
    for key, names in TAGS.items():
        for n in names:
            for s, e, text in facts.get(n, []):
                if s == q_start and e == q_end:
                    try:
                        values[key] = float(text)
                        used[key] = n
                    except ValueError:
                        pass
                    break
            if key in values:
                break
    nature = next((v for (n, s, e), v in meta.items() if n == "NatureOfReportStandaloneConsolidated"), None)
    audited = next((v for (n, s, e), v in meta.items() if n == "WhetherResultsAreAuditedOrUnaudited"), None)
    return {"period_start": q_start, "period_end": q_end, "nature": nature, "audited": audited, "values": values,
            "tags": used}


def filings(sym, pages=3):
    out = []
    for page in range(1, pages + 1):
        path = ("integrated-filing-results?index=equities&symbol=%s&type=Integrated%%20Filing-%%20Financials"
                % urllib.parse.quote(sym))
        if page > 1:
            path += "&page=%d" % page
        doc = net.nse().api(path, REF)
        rows = doc.get("data") if isinstance(doc, dict) else doc
        if not rows:
            break
        new = [r for r in rows if r not in out]
        if not new:
            break
        out += new
        total = int((doc.get("totalCount") or 0)) if isinstance(doc, dict) else 0
        if total and len(out) >= total:
            break
    return [r for r in out if "Financial" in str(r.get("type") or "") and r.get("xbrl")]


def pick_quarters(rows, consolidated, n):
    want = "Consolidated" if consolidated else "Standalone"
    by_q = {}
    for r in rows:
        nature = r.get("consolidated") or ""
        if nature != want:
            continue
        try:
            qe = datetime.datetime.strptime(r.get("qe_Date") or "", "%d-%b-%Y").date()
            bd = datetime.datetime.strptime(r.get("broadcast_Date") or "", "%d-%b-%Y %H:%M:%S")
        except ValueError:
            continue
        prev = by_q.get(qe)
        if prev is None or bd > prev[0]:      # a revised filing replaces the original
            by_q[qe] = (bd, r)
    qs = sorted(by_q.items(), reverse=True)[:n]
    return [(qe, bd, r) for qe, (bd, r) in qs]


def growth(a, b):
    if a is None or b is None or b == 0:
        return None
    return round(100.0 * (a - b) / abs(b), 1)


def analyse(sym, quarters=6, consolidated=True):
    rows = filings(sym)
    if not rows:
        raise NDTError("NSE has no integrated financial filings for %s" % sym)
    nat = "Consolidated"
    picked = pick_quarters(rows, consolidated, quarters + 4)
    if not picked and consolidated:
        picked = pick_quarters(rows, False, quarters + 4)
        nat = "Standalone (no consolidated filings)"
    elif not consolidated:
        nat = "Standalone"
    out = []
    notes = []
    for qe, bd, r in picked:
        try:
            raw = net.nse().archive(r["xbrl"])
            x = parse_xbrl(raw)
        except NDTError as e:
            notes.append("%s: %s" % (qe.isoformat(), e))
            continue
        v = x["values"]
        profit = v.get("pat_owners", v.get("pat"))
        rev = v.get("revenue")
        out.append({"quarter_end": x["period_end"], "filed": bd.strftime("%Y-%m-%d %H:%M"), "audited": x["audited"],
                    "nature": x["nature"], "revenue": rev, "other_income": v.get("other_income"),
                    "total_income": v.get("total_income"), "pbt": v.get("pbt"), "profit": profit,
                    "eps_diluted": v.get("eps_diluted", v.get("eps_basic")),
                    "net_margin_pct": round(100.0 * profit / rev, 1) if (profit is not None and rev) else None,
                    "revenue_tag": x["tags"].get("revenue"), "profit_tag": x["tags"].get("pat_owners", x["tags"].get("pat")),
                    "xbrl": r["xbrl"], "type_sub": r.get("type_Sub")})
    by_end = {q["quarter_end"]: q for q in out}
    for q in out:
        d = datetime.date.fromisoformat(q["quarter_end"])
        ya = by_end.get(_shift_quarter(d, -4))
        qa = by_end.get(_shift_quarter(d, -1))
        for k in ("revenue", "profit", "eps_diluted"):
            q[k + "_yoy"] = growth(q.get(k), (ya or {}).get(k))
            q[k + "_qoq"] = growth(q.get(k), (qa or {}).get(k))
    out = out[:quarters]
    if out and out[0].get("revenue_tag") and out[0]["revenue_tag"] != "RevenueFromOperations":
        notes.append("revenue here is %s (a bank or NBFC files interest income, not plain revenue)" % out[0]["revenue_tag"])
    shift = share_count_shift(out)
    if shift:
        notes.append(shift)
    return {"symbol": sym, "nature": nat, "quarters": out, "notes": notes, "source": "NSE integrated filings (XBRL)"}


def share_count_shift(quarters, limit=1.25):
    """A warning when profit / EPS (the implied share count) moves by more than `limit` between quarters:
    a bonus, split or big issue makes EPS incomparable across that line (HDFCBANK 1:1 bonus, Aug 2025)."""
    pts = [(q["quarter_end"], q["profit"] / q["eps_diluted"]) for q in quarters
           if q.get("profit") and q.get("eps_diluted") and q["eps_diluted"] > 0 and q["profit"] > 0]
    for (newer, a), (older, b) in zip(pts, pts[1:]):
        r = a / b
        if r > limit or r < 1 / limit:
            return ("EPS is not comparable across %s -> %s: the share count implied by profit / EPS changed about "
                    "%.2fx (a bonus, split or new shares). Compare profit, not EPS, across that line."
                    % (older, newer, r))
    return None


def _shift_quarter(d, n):
    m = d.month + 3 * n
    y = d.year + (m - 1) // 12
    m = (m - 1) % 12 + 1
    last = {1: 31, 2: 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28, 3: 31, 4: 30, 5: 31, 6: 30,
            7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}[m]
    return datetime.date(y, m, last).isoformat()


def next_results(sym):
    try:
        data = net.nse().api("event-calendar?index=equities&symbol=%s" % urllib.parse.quote(sym),
                             "https://www.nseindia.com/companies-listing/corporate-filings-event-calendar")
    except NDTError:
        return None
    today = now_ist().date()
    best = None
    for x in data if isinstance(data, list) else []:
        try:
            d = datetime.datetime.strptime(x.get("date") or "", "%d-%b-%Y").date()
        except ValueError:
            continue
        if d >= today and "Result" in (x.get("purpose") or "") and (best is None or d < best[0]):
            best = (d, x)
    if not best:
        return None
    return {"date": best[0].isoformat(), "purpose": best[1].get("purpose"),
            "detail": re.sub(r"\s+", " ", best[1].get("bm_desc") or "")[:240]}


def report(doc):
    lines = ["%s results (%s, %s), rupees in crore:" % (doc["symbol"], doc["nature"], doc["source"])]
    lines.append("  %-10s %12s %8s %8s %12s %8s %8s %9s %7s %s" % (
        "quarter", "revenue", "YoY", "QoQ", "profit", "YoY", "QoQ", "EPS", "margin", "filed"))
    for q in doc["quarters"]:
        lines.append("  %-10s %12s %8s %8s %12s %8s %8s %9s %7s %s%s" % (
            q["quarter_end"], _cr(q["revenue"]), pct(q["revenue_yoy"], 1), pct(q["revenue_qoq"], 1),
            _cr(q["profit"]), pct(q["profit_yoy"], 1), pct(q["profit_qoq"], 1),
            ("%.2f" % q["eps_diluted"]) if q["eps_diluted"] is not None else "n/a",
            ("%.1f%%" % q["net_margin_pct"]) if q["net_margin_pct"] is not None else "n/a", q["filed"][:10],
            "" if (q.get("audited") or "").lower().startswith("audit") else " (unaudited)"))
    nr = doc.get("next_results")
    if nr:
        lines.append("Next results board meeting: %s (%s). A day trade held into it can gap past any stop." % (
            nr["date"], nr["purpose"]))
    for n in doc["notes"]:
        lines.append("Note: " + n)
    if doc["quarters"]:
        lines.append("Filed XBRL of the latest quarter: %s" % doc["quarters"][0]["xbrl"])
    lines.append("Numbers as the company filed them; growth is against the same quarter a year earlier. Not advice.")
    return "\n".join(lines)


def _cr(x):
    return "n/a" if x is None else "{:,.0f}".format(x / 1e7) if abs(x) >= 1e9 else "{:,.2f}".format(x / 1e7)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("symbols", nargs="+")
    ap.add_argument("--quarters", type=int, default=6)
    ap.add_argument("--standalone", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    docs = []
    for s in a.symbols:
        sym = s.upper()
        lookup(sym, need_intraday=False)
        doc = analyse(sym, a.quarters, not a.standalone)
        doc["next_results"] = next_results(sym)
        doc["created_at"] = now_ist().strftime("%Y-%m-%d %H:%M IST")
        write_json(data_path("results", "%s.json" % sym), doc)
        if doc["quarters"]:
            q = doc["quarters"][0]
            journal.record_suggestion("results", sym, "%s %s: revenue %s cr (%s YoY), profit %s cr (%s YoY)" % (
                sym, q["quarter_end"], _cr(q["revenue"]), pct(q["revenue_yoy"], 1), _cr(q["profit"]),
                pct(q["profit_yoy"], 1)), q, doc["source"], q["quarter_end"])
        docs.append(doc)
    if a.json:
        print(json.dumps(docs, indent=2, default=str))
    else:
        print("\n\n".join(report(d) for d in docs))
    return 0


if __name__ == "__main__":
    _boot.run(main)
