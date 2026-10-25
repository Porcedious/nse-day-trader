#!/usr/bin/env python3
"""IPO track record (nse-ipostats, EXP-17): how NSE mainboard IPOs actually did after listing, and which facts known
by the close of bidding went with better listings.

    python3 tools/ipostats.py fetch         # NSE past issues + each issue's final bids -> data/ipo/history/ (cached)
    python3 tools/ipostats.py measure       # listing-day and later returns from NSE bhavcopy -> data/ipo/stats.json
    python3 tools/ipostats.py show
    python3 tools/ipostats.py upcoming      # every current/upcoming issue in data/ipo.json, in plain words, with the
                                            #   record of past IPOs like it -> data/ipo/upcoming.json

Data (all NSE, public):
  public-past-issues      every past issue: symbol, issue price, listing date, security type (EQ = mainboard)
  ipo-detail?symbol=X     issueInfo (issue size text: fresh issue and/or offer for sale) and bidDetails = the FINAL
                          NSE-ONLY bids by category (QIB, NII, retail, total). NSE drops the consolidated NSE+BSE
                          figure after an issue closes, so the history uses NSE-only bids: a consistent measure for
                          comparing issues, NOT the subscription figure shown for a live issue.
  bhavcopy                the listing-day open and close and later closes (raw prices; NIFTYBEES for the market)
Outcomes: listing-day open and close vs the issue price; the return from the listing-day close over 126 sessions
(about 6 months) and 252 sessions (about 1 year), and the same for NIFTYBEES (excess = IPO minus NIFTYBEES).
Mainboard only (SME issues are a different market and need the Upstox token). Not advice: a past pattern, not a
forecast for any issue. Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import math
import os
import re

import _boot  # noqa: F401
from ndt import history as H
from ndt import net
from ndt.util import NDTError, data_path, write_json

HIST = data_path("ipo", "history")
STATS = data_path("ipo", "stats.json")
FIRST_LISTING = datetime.date(2016, 1, 1)
CATS = {"1": "qib", "2": "nii", "3": "retail", None: "total"}


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _date(s):
    try:
        return datetime.datetime.strptime((s or "").strip(), "%d-%b-%Y").date()
    except ValueError:
        return None


def past_issues(fetch=None):
    rows = (fetch or net.nse().api)("public-past-issues")
    out = []
    for r in rows if isinstance(rows, list) else []:
        if (r.get("securityType") or "").strip() != "EQ":
            continue
        ld = _date(r.get("listingDate"))
        price = _num(r.get("issuePrice"))
        if not ld or not price or ld < FIRST_LISTING:
            continue
        out.append({"symbol": (r.get("symbol") or "").strip(), "company": r.get("company"), "listing_date": ld.isoformat(),
                    "issue_price": price, "close_date": (_date(r.get("ipoEndDate")) or ld).isoformat()})
    return out


def bids(doc):
    """{qib, nii, retail, total: times subscribed on NSE} from ipo-detail bidDetails."""
    out = {}
    for r in (doc or {}).get("bidDetails") or []:
        key = CATS.get(r.get("srNo"))
        if key is None and (r.get("category") or "").strip().lower() == "total":
            key = "total"
        if key and key not in out:
            v = _num(r.get("noOfTime"))
            if v is not None:
                out[key] = v
    return out


def cmd_fetch(a):
    os.makedirs(HIST, exist_ok=True)
    issues = past_issues()
    _say("%d mainboard issues listed since %s" % (len(issues), FIRST_LISTING))
    done = 0
    for n, it in enumerate(issues, 1):
        path = os.path.join(HIST, "%s.json" % it["symbol"])
        if os.path.exists(path):
            continue
        try:
            doc = net.nse().api("ipo-detail?symbol=%s&series=EQ" % it["symbol"])
        except NDTError as e:
            doc = {"error": str(e)}
        info = {x.get("title"): x.get("value") for x in ((doc.get("issueInfo") or {}).get("dataList") or [])} \
            if isinstance(doc, dict) else {}
        rec = dict(it, bids=bids(doc) if isinstance(doc, dict) else {}, issue_size=info.get("Issue Size"),
                   industry=((doc.get("metaInfo") or {}).get("industry") if isinstance(doc, dict) else None),
                   error=doc.get("error") if isinstance(doc, dict) else None)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(rec, fh)
        done += 1
        if n % 50 == 0:
            _say("  %d of %d" % (n, len(issues)))
    _say("fetched %d new issue records into %s" % (done, HIST))
    return 0


def load_records():
    out = []
    if not os.path.isdir(HIST):
        return out
    for f in sorted(os.listdir(HIST)):
        if f.endswith(".json"):
            with open(os.path.join(HIST, f), encoding="utf-8") as fh:
                out.append(json.load(fh))
    return out


def outcomes(p, rec, renames):
    """Listing-day and later returns for one issue from the panel (None when NSE has no listing session)."""
    sym = renames.get(rec["symbol"], rec["symbol"])
    s = p.series.get(sym)
    if s is None:
        return None
    ld = datetime.date.fromisoformat(rec["listing_date"])
    i = p.day_index(ld)
    if i < 0 or p.dates[i] != ld:
        i = p.day_index(ld + datetime.timedelta(days=3))
    k = None
    for kk in range(len(s)):
        if p.dates[s.day[kk]] >= ld:
            k = kk
            break
    if k is None or (p.dates[s.day[k]] - ld).days > 5:
        return None
    m = s.mult(k)
    o, c = s.o[k] / m, s.raw[k]
    price = rec["issue_price"]
    out = {"listing_open": o, "listing_close": c, "listing_open_gain": o / price - 1, "listing_close_gain": c / price - 1}
    nb = p.series.get("NIFTYBEES")
    for name, n in (("6m", 126), ("1y", 252)):
        if k + n < len(s):
            r = s.c[k + n] / s.c[k] - 1
            out["ret_" + name] = r
            if nb is not None:
                a, b = nb.upto(s.day[k]), nb.upto(s.day[k + n])
                if a is not None and b is not None:
                    out["excess_" + name] = r - (nb.c[b] / nb.c[a] - 1)
    return out


DEV_END = "2022-12-31"
PREDICTORS = ("qib", "total", "retail", "mood_21d", "crowding_30d", "ofs_only", "issue_price")
OUTCOMES = ("listing_close_gain", "excess_6m", "excess_1y")
QIB_BUCKETS = ((0, 5), (5, 25), (25, 100), (100, 1e9))


def _ranks(xs):
    order = sorted(range(len(xs)), key=lambda j: xs[j])
    r = [0.0] * len(xs)
    pos = 0
    while pos < len(order):
        end = pos
        while end + 1 < len(order) and xs[order[end + 1]] == xs[order[pos]]:
            end += 1
        for j in range(pos, end + 1):
            r[order[j]] = (pos + end) / 2.0
        pos = end + 1
    return r


def spearman_t(xs, ys):
    """(rho, t) for Spearman's rank correlation (t = rho * sqrt((n-2)/(1-rho^2)))."""
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    n = len(pairs)
    if n < 10:
        return None, None, n
    a, b = _ranks([p[0] for p in pairs]), _ranks([p[1] for p in pairs])
    ma, mb = sum(a) / n, sum(b) / n
    va, vb = sum((x - ma) ** 2 for x in a), sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return None, None, n
    rho = sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb)
    t = rho * math.sqrt((n - 2) / max(1e-12, 1 - rho * rho))
    return rho, t, n


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    return xs[len(xs) // 2] if xs else None


def base_rates(rows):
    def share(f):
        xs = [f(r) for r in rows]
        xs = [x for x in xs if x is not None]
        return (sum(1 for x in xs if x) / float(len(xs))) if xs else None
    return {"issues": len(rows),
            "listed_above_issue": share(lambda r: r["listing_close_gain"] > 0),
            "median_listing_gain": _median([r["listing_close_gain"] for r in rows]),
            "above_issue_after_1y": share(lambda r: (r["listing_close_gain"] + 1) * (1 + r["ret_1y"]) - 1 > 0
                                          if r.get("ret_1y") is not None else None),
            "median_excess_6m": _median([r.get("excess_6m") for r in rows]),
            "median_excess_1y": _median([r.get("excess_1y") for r in rows]),
            "beat_nifty_1y": share(lambda r: r["excess_1y"] > 0 if r.get("excess_1y") is not None else None),
            "worst_listing": min((r["listing_close_gain"] for r in rows), default=None),
            "best_listing": max((r["listing_close_gain"] for r in rows), default=None)}


def cmd_measure(a):
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    renames = H._resolve_renames(H.load_renames())
    recs = load_records()
    nb = p.series.get("NIFTYBEES")
    listings = sorted(datetime.date.fromisoformat(r["listing_date"]) for r in recs)
    rows, missing = [], []
    for r in recs:
        o = outcomes(p, r, renames)
        if o is None or not r.get("bids"):
            missing.append(r["symbol"])
            continue
        ld = datetime.date.fromisoformat(r["listing_date"])
        mood = None
        if nb is not None:
            k = nb.upto(p.day_index(ld) - 1)
            if k is not None and k >= 21:
                mood = nb.c[k] / nb.c[k - 21] - 1
        size = (r.get("issue_size") or "").lower()
        row = dict(o, symbol=r["symbol"], listing_date=r["listing_date"], issue_price=r["issue_price"],
                   qib=r["bids"].get("qib"), total=r["bids"].get("total"), retail=r["bids"].get("retail"),
                   mood_21d=mood, crowding_30d=sum(1 for d in listings if ld - datetime.timedelta(days=30) <= d < ld),
                   ofs_only=(1.0 if ("offer for sale" in size and "fresh" not in size) else 0.0) if size else None,
                   industry=r.get("industry"))
        rows.append(row)
    dev = [r for r in rows if r["listing_date"] <= DEV_END]
    held = [r for r in rows if r["listing_date"] > DEV_END]
    tests = {}
    for pr in PREDICTORS:
        for oc in OUTCOMES:
            res = {}
            for half, rr in (("dev", dev), ("held", held)):
                rho, t, n = spearman_t([x.get(pr) for x in rr], [x.get(oc) for x in rr])
                res[half] = {"rho": rho, "t": t, "n": n}
            d, h = res["dev"], res["held"]
            if d["rho"] is None or h["rho"] is None:
                label = "too few"
            elif (d["rho"] > 0) != (h["rho"] > 0):
                label = "no link"
            elif abs(h["t"]) >= 2:
                label = "higher goes with better" if h["rho"] > 0 else "higher goes with worse"
            else:
                label = "weak"
            res["label"] = label
            tests["%s|%s" % (pr, oc)] = res
    buckets = []
    for lo, hi in QIB_BUCKETS:
        sel = [r for r in rows if r["qib"] is not None and lo <= r["qib"] < hi]
        buckets.append(dict(base_rates(sel), qib_from=lo, qib_to=hi if hi < 1e8 else None,
                            dev=base_rates([r for r in sel if r["listing_date"] <= DEV_END]),
                            held=base_rates([r for r in sel if r["listing_date"] > DEV_END])))
    doc = {"registration": "EXP-17", "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "dev_end": DEV_END, "issues": len(rows), "missing": missing, "all": base_rates(rows),
           "dev": base_rates(dev), "held": base_rates(held), "tests": tests, "qib_buckets": buckets, "rows": rows,
           "note": "NSE-only final bids (consistent across issues); live issues show the consolidated figure",
           "source": "NSE public-past-issues, ipo-detail bidDetails, bhavcopy"}
    write_json(STATS, doc)
    _print(doc)
    return 0


def _pc(x, nd=0):
    return "n/a" if x is None else "%+.*f%%" % (nd, 100 * x)


def _sh(x):
    return "n/a" if x is None else "%.0f%%" % (100 * x)


def _print(doc):
    a = doc["all"]
    _say("EXP-17: %d NSE mainboard IPOs listed since 2016 (%d without a listing session or bids)" % (
        doc["issues"], len(doc["missing"])))
    _say("  listed above the issue price: %s; median listing-day gain %s; above the issue price a year later: %s; "
         "beat NIFTYBEES over the first year: %s (median excess %s)" % (
             _sh(a["listed_above_issue"]), _pc(a["median_listing_gain"]), _sh(a["above_issue_after_1y"]),
             _sh(a["beat_nifty_1y"]), _pc(a["median_excess_1y"])))
    for b in doc["qib_buckets"]:
        _say("  QIBs bid %s-%s times: %3d issues, listed above issue %s, median listing gain %s, beat NIFTY over a year "
             "%s (dev %s / held-out %s)" % (b["qib_from"], b["qib_to"] or "+", b["issues"], _sh(b["listed_above_issue"]),
                                            _pc(b["median_listing_gain"]), _sh(b["beat_nifty_1y"]),
                                            _pc(b["dev"]["median_listing_gain"]), _pc(b["held"]["median_listing_gain"])))
    for k, v in doc["tests"].items():
        d, h = v["dev"], v["held"]
        _say("  %-34s dev rho %5s (n %3s) | held rho %5s t %5s (n %3s) -> %s" % (
            k, "%.2f" % d["rho"] if d["rho"] is not None else "n/a", d["n"],
            "%.2f" % h["rho"] if h["rho"] is not None else "n/a", "%.1f" % h["t"] if h["t"] is not None else "n/a",
            h["n"], v["label"]))


UPCOMING = data_path("ipo", "upcoming.json")


def bucket_for(stats, qib):
    for b in (stats or {}).get("qib_buckets", []):
        hi = b["qib_to"] if b["qib_to"] is not None else 1e18
        if b["qib_from"] <= qib < hi:
            return b
    return None


def _days(a, b):
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days


def plain_issue(it, live_bids, stats, today, gmp=None, lot=None):
    """Plain-language summary of one current/upcoming issue."""
    out = {"symbol": it["symbol"], "name": it.get("name"), "type": it.get("type"), "status": it.get("status"),
           "open": it.get("open"), "close": it.get("close"), "price_low": it.get("price_low"),
           "price_high": it.get("price_high"), "lot": lot, "one_lot": (lot * it["price_high"]) if lot and
           it.get("price_high") else None, "bids_nse": live_bids or {}, "gmp": (gmp or [])[-3:]}
    status = it.get("status")
    if it.get("type") == "sme":
        out["stage"] = "sme"
        out["headline"] = ("An SME issue: a separate, smaller market with thin trading. The track record here covers "
                           "mainboard IPOs only.")
    elif status == "upcoming" or (status == "open" and not (live_bids or {}).get("qib")):
        out["stage"] = "too_early"
        out["headline"] = ("Too early to tell. The most useful fact, how much big institutions (QIBs) bid, is known only "
                           "near the end of bidding on %s." % it.get("close"))
    else:
        q = (live_bids or {}).get("qib")
        b = bucket_for(stats, q) if q is not None else None
        out["stage"] = "bidding" if status == "open" else "closed"
        out["qib"] = q
        out["bucket"] = b
        if b:
            out["headline"] = ("Big institutions (QIBs) bid %.1f times the shares offered to them (NSE bids%s). Past IPOs "
                               "with QIB bids of %s-%s times: %s listed above the issue price, middle listing gain %s; "
                               "%s beat NIFTY over their first year." % (
                                   q, ", still bidding" if status == "open" else ", final", b["qib_from"],
                                   b["qib_to"] or "more", _sh(b["listed_above_issue"]), _pc(b["median_listing_gain"]),
                                   _sh(b["beat_nifty_1y"])))
        else:
            out["headline"] = "QIBs bid %.1f times (NSE). The past record is not measured yet." % q if q else ""
    out["overall"] = (stats or {}).get("all")
    return out


def cmd_upcoming(a):
    from ndt.util import read_json
    doc = read_json(data_path("ipo.json"), "ipo", required=False) or {}
    stats = read_json(STATS, "ipo stats", required=False)
    gmp = read_json(data_path("ipo", "gmp.json"), "gmp", required=False) or {}
    det = doc.get("details") or {}
    today = datetime.date.today().isoformat()
    out = []
    for it in doc.get("issues", []):
        if it.get("status") == "listed":
            continue
        live, lot = {}, (det.get(it["symbol"]) or {}).get("lot")
        try:
            d = net.nse().api("ipo-detail?symbol=%s&series=%s" % (it["symbol"], it.get("series") or "EQ"))
            live = bids(d)
            info = {x.get("title"): x.get("value") for x in ((d.get("issueInfo") or {}).get("dataList") or [])}
            m = re.search(r"(\d[\d,]*)\s*Equity", info.get("Bid Lot") or "")
            if m and not lot:
                lot = int(m.group(1).replace(",", ""))
        except NDTError:
            pass
        out.append(plain_issue(it, live, stats, today, gmp.get(it["symbol"]), lot))
    res = {"created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "issues": out,
           "overall": (stats or {}).get("all"), "stats_issues": (stats or {}).get("issues"),
           "buckets": [{k: b.get(k) for k in ("qib_from", "qib_to", "issues", "listed_above_issue",
                                              "median_listing_gain", "beat_nifty_1y", "above_issue_after_1y")}
                       for b in (stats or {}).get("qib_buckets", [])],
           "tests": {k: v["label"] for k, v in ((stats or {}).get("tests") or {}).items()},
           "source": "NSE (current/upcoming issues, live NSE bids), EXP-17 track record of mainboard IPOs since 2016"}
    write_json(UPCOMING, res)
    for x in out:
        _say("%-10s %-9s %s to %s  Rs %s-%s  one lot %s\n   %s" % (
            x["symbol"], x["status"], x["open"], x["close"], x["price_low"], x["price_high"],
            "Rs %.0f" % x["one_lot"] if x["one_lot"] else "n/a", x["headline"]))
    return 0


def cmd_show(a):
    if not os.path.exists(STATS):
        raise NDTError("run tools/ipostats.py measure first")
    with open(STATS, encoding="utf-8") as fh:
        _print(json.load(fh))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch")
    sub.add_parser("measure")
    sub.add_parser("show")
    sub.add_parser("upcoming")
    a = ap.parse_args()
    return {"fetch": cmd_fetch, "measure": cmd_measure, "show": cmd_show, "upcoming": cmd_upcoming}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
