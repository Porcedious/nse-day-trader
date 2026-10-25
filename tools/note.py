#!/usr/bin/env python3
"""Research note (nse-note, HANDOFF 10.5): everything known about one share, in one place, for a human decision.

    python3 tools/note.py SUZLON                 # -> data/notes/SUZLON-<date>.json and .md
    python3 tools/note.py SUZLON --cap 150 --days 30 --no-news

Sections (each names its source and date):
  1 price and funnel   latest close, 52-week high/low, 6-month change, 60-day volatility, median traded value, the
                       funnel guards (ndt/funnel.py) and NSE's GSM/ASM lists today
  2 patterns           chart patterns completed in the last 20 sessions (ndt/patterns_stock.py) and, for each, its
                       tested record on cheap shares (EXP-15: kept or not; 2019+ share of events that beat the funnel,
                       median and 10th-percentile outcome, worst outcome; data/lab/stockpatterns-dist.json)
  3 model              the EXP-13 ranking percentile among the 500 most traded shares (labelled unproven)
  4 company news       NSE filings in the last --days (NSE API) and GDELT headlines naming the company (timestamped)
  5 sector drivers     NSE's industry (index constituent lists), the rule-of-thumb outside drivers for it (ndt/drivers:
                       untested links), and GDELT headlines for those drivers in the last 3 days
  6 market             the registered trend rule's state and the fall from the high (tools/conditions.py)
  7 risks              plain list: low price, volatility, thin trading, surveillance, a pattern's failure share
The probability band is history, not a promise: "on cheap shares since 2019 this pattern beat the funnel X% of the
time over 60 sessions; the worst case was Y%". An LLM may summarise the text sections; it never decides.
Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import math
import os

import _boot  # noqa: F401
from ndt import drivers as D
from ndt import funnel as FN
from ndt import history as H
from ndt import patterns_stock as PS
from ndt.util import DISCLAIMER, NDTError, clean_symbol, data_path, inr, load_config, write_json

DIST = data_path("lab", "stockpatterns-dist.json")
EXP15 = data_path("lab", "stockpatterns.json")
NOTES = data_path("notes")


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _pct(x, nd=0):
    return "n/a" if x is None else "%+.*f%%" % (nd, 100 * x)


def price_section(p, s, cap):
    i = len(p.dates) - 1
    k = s.upto(i)
    ok, why, facts = FN.check(s, i, FN.FLOOR, cap)
    lo = max(0, k - 251)
    lr = [math.log(s.c[j] / s.c[j - 1]) for j in range(max(1, k - 59), k + 1)]
    m = sum(lr) / len(lr)
    vol = math.sqrt(sum((x - m) ** 2 for x in lr) / (len(lr) - 1) * 252) if len(lr) > 2 else None
    return {"date": p.dates[s.day[k]].isoformat(), "close": s.raw[k], "high_52w": max(s.c[lo:k + 1]) / s.mult(k),
            "low_52w": min(s.c[lo:k + 1]) / s.mult(k), "change_6m": facts.get("rise_6m"), "volatility_60d": vol,
            "median_value_cr": (facts.get("median_value") or 0) / 1e7, "funnel_pass": ok, "funnel_fails": why,
            "source": "NSE bhavcopy (end of day), adjusted for splits/bonuses/dividends"}


def pattern_section(s, cap):
    A = PS.Arr(s)
    k = len(s) - 1
    hits = []
    for kk in range(max(2, k - 19), k + 1):
        for name in PS.fired(A, kk):
            hits.append((name, kk))
    dist = exp = None
    if os.path.exists(DIST):
        with open(DIST, encoding="utf-8") as fh:
            dist = json.load(fh)["dist"]
    if os.path.exists(EXP15):
        with open(EXP15, encoding="utf-8") as fh:
            exp = json.load(fh)["decision"]
    tag = "%d" % cap
    out = []
    for name, kk in hits:
        row = {"pattern": name, "sessions_ago": k - kk, "bearish": name in PS.BEARISH}
        if exp:
            dec = [r for r in exp.get("A" + tag, []) if r["pattern"] == name]
            row["exp15_kept"] = {str(r["h"]): r["kept"] for r in dec}
            row["exp15_transfers"] = {str(r["h"]): r.get("transfers") for r in dec}
        if dist:
            row["record_2019_on"] = {h: (dist.get("cheap" + tag, {}).get(name, {}).get(h, {}) or {}).get("held")
                                     for h in ("20", "60")}
        out.append(row)
    return out


def model_section(sym):
    try:
        import holdings as HO
        r = HO.rank_latest()
    except Exception:
        r = None
    if not r or sym not in r[2]:
        return {"note": "not among the shares the EXP-13 model ranks (top 500 by traded value)"}
    return {"model": r[0], "month_end": r[1], "percentile": r[2][sym], "adopted": bool(r[3]),
            "label": "EXP-13 percentile (1 = best); the model did not pass every held-out check" if not r[3] else
                     "EXP-13 percentile (1 = best)"}


def news_section(sym, company, days, offline):
    out = {"filings": [], "headlines": [], "errors": []}
    if offline:
        return out
    try:
        import news as N
        for f in N.nse_announcements(sym, days)[:15]:
            out["filings"].append({"time": f["time"].strftime("%Y-%m-%d %H:%M"), "title": f["title"][:200],
                                   "important": f["important"], "link": f.get("link")})
    except Exception as e:
        out["errors"].append("NSE filings: %s" % e)
    try:
        from ndt import gdelt
        end = datetime.datetime.utcnow()
        q = '"%s" sourcecountry:IN' % (company or sym)
        for a in gdelt.articles(q, end - datetime.timedelta(days=days), end, 25):
            out["headlines"].append(dict(a, drivers=D.tag(a["title"])))
    except Exception as e:
        out["errors"].append("GDELT: %s" % e)
    return out


def sector_section(industry, offline):
    exp = D.exposure(industry)
    out = {"industry": industry or "not in NSE's Total Market / Microcap lists", "drivers": exp, "headlines": {},
           "label": "rule-of-thumb links, not tested"}
    if offline or not exp:
        return out
    from ndt import gdelt
    end = datetime.datetime.utcnow()
    for d in list(exp)[:3]:
        try:
            arts = gdelt.articles(D.DRIVERS[d]["query"], end - datetime.timedelta(days=3), end, 8)
            out["headlines"][d] = [{"time": a["time"], "domain": a["domain"], "title": a["title"], "url": a["url"]}
                                   for a in arts[:5]]
        except Exception as e:
            out["headlines"][d] = [{"error": str(e)}]
    return out


def market_section():
    try:
        import conditions as CO
        r = CO.readout()
        rule = r["rules"][0]
        depth = next((c for c in r["context"] if c["name"].startswith("Fall from")), {})
        return {"as_of": r["as_of"], "trend_rule": rule["state"], "from_high": depth.get("value")}
    except Exception as e:
        return {"error": str(e)}


def risks(price, pats, surv):
    out = []
    if price["close"] < 50:
        out.append("price under Rs 50: cheap shares swing harder and attract operators")
    if price["volatility_60d"] and price["volatility_60d"] > 0.45:
        out.append("volatile: %.0f%% a year over 60 sessions" % (100 * price["volatility_60d"]))
    if price["median_value_cr"] < 5:
        out.append("thin trading: median Rs %.1f cr a day" % price["median_value_cr"])
    for s in surv or []:
        out.append(s)
    for p in pats:
        rec = (p.get("record_2019_on") or {}).get("60")
        if rec:
            out.append("%s: on cheap shares since 2019 it beat the funnel %.0f%% of the time over 60 sessions; worst "
                       "outcome %s, 10th percentile %s" % (p["pattern"], 100 * rec["beat_universe"],
                                                           _pct(rec["return_worst"]), _pct(rec["return_p10"])))
        if p["bearish"]:
            out.append("%s (a warning pattern) completed %d sessions ago" % (p["pattern"], p["sessions_ago"]))
    if not price["funnel_pass"]:
        out.append("fails the funnel: " + "; ".join(price["funnel_fails"]))
    return out


def build(sym, cap, days, offline=False):
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    s = p.series.get(sym)
    if s is None:
        raise NDTError("%s is not in the stored NSE data" % sym)
    ind = {}
    try:
        ind = D.industries().get(sym, {})
    except NDTError:
        pass
    price = price_section(p, s, cap)
    surv = []
    if not offline:
        try:
            from ndt import surveillance
            surv = FN.live_guards([sym], surveillance.load()).get(sym, [])
        except Exception as e:
            surv = ["surveillance lists not checked (%s)" % e]
    pats = pattern_section(s, cap)
    doc = {"symbol": sym, "company": ind.get("company"), "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "price": price, "surveillance": surv, "patterns": pats, "model": model_section(sym),
           "news": news_section(sym, ind.get("company"), days, offline),
           "sector": sector_section(ind.get("industry"), offline), "market": market_section()}
    doc["risks"] = risks(price, pats, surv)
    return doc


def markdown(d):
    pr = d["price"]
    L = ["# %s %s" % (d["symbol"], "(%s)" % d["company"] if d["company"] else ""),
         "", "Research note, %s. A rule-based summary for your own decision, not advice." % d["created_at"], "",
         "## Price (%s, %s)" % (pr["date"], pr["source"]),
         "Close %s; 52-week range %s - %s; 6 months %s; volatility %s a year; median traded value Rs %.1f cr; funnel: %s"
         % (inr(pr["close"]), inr(pr["low_52w"]), inr(pr["high_52w"]), _pct(pr["change_6m"]),
            _pct(pr["volatility_60d"]), pr["median_value_cr"], "pass" if pr["funnel_pass"] else "FAIL"), ""]
    L.append("## Patterns in the last 20 sessions")
    if not d["patterns"]:
        L.append("None.")
    for p in d["patterns"]:
        rec = (p.get("record_2019_on") or {}).get("60") or {}
        L.append("- %s (%d sessions ago)%s: EXP-15 kept at 60 sessions: %s; since 2019 beat the funnel %s of the time, "
                 "median excess %s, worst return %s" % (p["pattern"], p["sessions_ago"], " [warning]" if p["bearish"]
                                                        else "", (p.get("exp15_kept") or {}).get("60"),
                 "%.0f%%" % (100 * rec["beat_universe"]) if rec else "n/a", _pct(rec.get("excess_median"), 1),
                 _pct(rec.get("return_worst"))))
    m = d["model"]
    L += ["", "## Model", m.get("label", m.get("note", "")) + (" %.0f%%" % (100 * m["percentile"]) if "percentile" in m
                                                              else "")]
    L += ["", "## Company news (NSE filings, GDELT headlines)"]
    for f in d["news"]["filings"][:8]:
        L.append("- %s NSE: %s%s" % (f["time"], f["title"], " [important]" if f["important"] else ""))
    for h in d["news"]["headlines"][:8]:
        L.append("- %s %s: %s" % (h["time"], h["domain"], h["title"]))
    sec = d["sector"]
    L += ["", "## Sector: %s (%s)" % (sec["industry"], sec["label"])]
    for k, v in sec["drivers"].items():
        L.append("- %s: %s" % (k, v))
        for h in sec["headlines"].get(k, [])[:3]:
            L.append("  - %s %s: %s" % (h.get("time"), h.get("domain"), h.get("title") or h.get("error")))
    mk = d["market"]
    L += ["", "## Market", "Trend rule: %s; NIFTYBEES %s from its high (close of %s)" % (
        mk.get("trend_rule"), _pct(mk.get("from_high"), 1), mk.get("as_of"))]
    L += ["", "## Risks"] + ["- " + r for r in d["risks"]] + ["", DISCLAIMER]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("symbol")
    ap.add_argument("--cap", type=float)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--no-news", action="store_true")
    a = ap.parse_args()
    sym = clean_symbol(a.symbol)
    cap = float(a.cap or load_config().get("funnel_max_price") or FN.CAP)
    d = build(sym, cap, a.days, offline=a.no_news)
    day = d["price"]["date"]
    write_json(os.path.join(NOTES, "%s-%s.json" % (sym, day)), d)
    md = markdown(d)
    with open(os.path.join(NOTES, "%s-%s.md" % (sym, day)), "w", encoding="utf-8") as fh:
        fh.write(md + "\n")
    print(md)
    return 0


if __name__ == "__main__":
    _boot.run(main)
