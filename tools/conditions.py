#!/usr/bin/env python3
"""Market conditions log and readout (nse-conditions): where the Indian market stands today, what is moving it,
and what the tested rules say: hold the index, wait in cash, or do nothing new.

    python3 tools/conditions.py build       # daily history 2002+ from stored NSE data -> data/conditions/history.json
    python3 tools/conditions.py today       # append today's snapshot (live: FII/DII flows, global cues, market
                                            #   headlines tagged by category) -> data/conditions/log.jsonl
    python3 tools/conditions.py readout     # the Buy / Hold / Wait panel with each rule's historical record
    python3 tools/conditions.py readout --json

What a row holds (each field names its source):
  NIFTYBEES      adjusted close (NSE bhavcopy, dividends included), % below its all-time high, above or below its
                 10-month average (month-end closes) and its 200-session average
  NIFTY 50       close, P/E, P/B, dividend yield (NSE index file, 2012 onward), India VIX (NSE, when listed)
  breadth        share of the 500 most traded shares closing above their own 200-session average (weekly)
  today only     FII/FPI and DII net cash flows (NSE, provisional), S&P 500 / Nasdaq / Nikkei / Hang Seng / crude /
                 USD-INR (Yahoo, free, can lag), and market headlines from ET Markets, Business Standard, LiveMint
                 and Moneycontrol RSS, each tagged with categories (rbi_rates, inflation, budget_tax, election,
                 oil, rupee, fii_flows, war_geopolitics, tariffs_trade, global_markets, credit_default, regulation,
                 earnings, pandemic) by keywords: a label for later tests, not a prediction

The readout separates the ONE registered rule from context:
  trend rule     EXP-11 index_trend (NIFTYBEES above its 10-month average = hold the index, below = cash). Its
                 record 2003-2026 after costs: 13.3% a year with a worst fall of -30%, against 14.3% and -60% for
                 always holding; it lagged since 2015. It is the only market-timing rule here with a registered test.
  context        valuation percentile, VIX, breadth, the fall from the high compared with the falls log
                 (tools/falls.py), flows and headline categories: shown with what followed similar readings in
                 the past (next-12-month NIFTYBEES return, non-overlapping years counted), NOT as signals. Market-
                 timing signals mostly fail out of sample (Welch & Goyal 2008, Goyal-Welch-Zafirov 2024); any of
                 these becomes a rule only after a pre-registered test in EXPERIMENTS.md.
Nothing here places orders or is financial advice. Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import os
import re

import _boot  # noqa: F401
from ndt import history as H
from ndt import market
from ndt.clock import now_ist
from ndt.util import DISCLAIMER, NDTError, data_path, write_json

OUT_DIR = data_path("conditions")
HISTORY = os.path.join(OUT_DIR, "history.json")
LOG = os.path.join(OUT_DIR, "log.jsonl")
FALLS = data_path("lab", "falls.json")
PE_BASIS_FROM = "2021-03-31"      # NSE's NIFTY P/E uses consolidated earnings from here (40.4 -> 33.2 that day)

CATEGORIES = (
    ("rbi_rates", r"\brbi\b|repo rate|rate cut|rate hike|monetary policy|\bmpc\b|fed\b|federal reserve|bond yield"),
    ("inflation", r"inflation|\bcpi\b|\bwpi\b|price rise"),
    ("budget_tax", r"budget|\btax\b|\bgst\b|\bstt\b|capital gains|fiscal deficit"),
    ("election", r"election|poll result|exit poll|lok sabha|assembly poll|vote count"),
    ("oil", r"crude|\boil price|brent|opec"),
    ("rupee", r"rupee|\binr\b|forex|dollar index"),
    ("fii_flows", r"\bfii|\bfpi|foreign investor|foreign fund|outflow|inflow"),
    ("war_geopolitics", r"\bwar\b|missile|attack|border|sanction|geopolitic|conflict|terror"),
    ("tariffs_trade", r"tariff|trade war|trade deal|export curb|import duty"),
    ("global_markets", r"wall street|nasdaq|dow jones|s&p 500|global market|asian market|nikkei|china market|recession"),
    ("credit_default", r"default|\bnpa\b|bad loan|credit crunch|liquidity crisis|downgrade"),
    ("regulation", r"\bsebi\b|regulator|new rule|ban on|circular"),
    ("earnings", r"\bq[1-4]\b|quarterly result|earnings|profit falls|profit rises|net profit"),
    ("pandemic", r"covid|pandemic|lockdown|virus"),
)
_CAT = [(c, re.compile(p, re.I)) for c, p in CATEGORIES]


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def categories(title):
    return [c for c, rx in _CAT if rx.search(title or "")]


def _index_rows():
    out = {}
    for d in H.stored_days("index"):
        try:
            rows = H.load_day("index", d)["rows"]
        except Exception:
            continue
        n = rows.get("Nifty 50")
        v = rows.get("India VIX")
        out[d] = {"nifty": n[3] if n else None, "pe": n[4] if n else None, "pb": n[5] if n else None,
                  "dy": n[6] if n else None, "vix": v[3] if v else None}
    return out


def _breadth(p, i, cache):
    """Share of the 500 most traded shares (126-session median value) closing above their 200-session average."""
    rows = []
    for s in p.series.values():
        if s.etf:
            continue
        k = s.upto(i)
        if k is None or k < 200 or i - s.day[k] > 5:
            continue
        vals = sorted(s.value[k - 125:k + 1])
        rows.append((vals[len(vals) // 2], s, k))
    rows.sort(key=lambda r: -r[0])
    above = n = 0
    for _, s, k in rows[:500]:
        pre = cache.get(s.symbol)
        if pre is None:
            pre = cache[s.symbol] = [0.0]
            t = 0.0
            for x in s.c:
                t += x
                pre.append(t)
        sma = (pre[k + 1] - pre[k + 1 - 200]) / 200.0
        n += 1
        above += s.c[k] > sma
    return above / float(n) if n else None


def build_rows():
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    s = p.series.get("NIFTYBEES")
    if s is None:
        raise NDTError("NIFTYBEES is not in the stored data: python3 tools/history.py sync")
    idx = _index_rows()
    rows = []
    peak = 0.0
    month_closes = []
    pre = [0.0]
    for x in s.c:
        pre.append(pre[-1] + x)
    cache = {}
    n = len(s)
    for k in range(n):
        d = p.dates[s.day[k]]
        c = s.c[k]
        peak = max(peak, c)
        last_of_month = k == n - 1 or p.dates[s.day[k + 1]].month != d.month
        ma10 = None
        if len(month_closes) >= 9:
            ma10 = (sum(month_closes[-9:]) + c) / 10.0
        row = {"date": d.isoformat(), "niftybees": round(c, 4), "from_high": round(c / peak - 1, 4),
               "above_10m": (c > ma10) if ma10 else None,
               "above_200d": (c > (pre[k + 1] - pre[k + 1 - 200]) / 200.0) if k >= 199 else None}
        x = idx.get(d)
        if x:
            row.update({kk: x[kk] for kk in ("nifty", "pe", "pb", "dy", "vix") if x[kk] is not None})
        if k % 5 == 0 or k == n - 1:
            b = _breadth(p, s.day[k], cache)
            if b is not None:
                row["breadth_200d"] = round(b, 3)
        rows.append(row)
        if last_of_month:
            month_closes.append(c)
    return rows


def cmd_build(args):
    rows = build_rows()
    doc = {"created_at": now_ist().strftime("%Y-%m-%d %H:%M:%S"), "source": "NSE bhavcopy (NIFTYBEES adjusted), NSE index files (2012+)",
           "rows": rows}
    write_json(HISTORY, doc)
    _say("saved %s: %d days %s .. %s" % (HISTORY, len(rows), rows[0]["date"], rows[-1]["date"]))
    return 0


def _history():
    if not os.path.exists(HISTORY):
        raise NDTError("no conditions history yet: python3 tools/conditions.py build")
    with open(HISTORY, encoding="utf-8") as fh:
        return json.load(fh)["rows"]


def cmd_today(args):
    import news as N
    rows = _history()
    last = rows[-1]
    items, errors = N.publisher_feeds()
    heads = []
    seen = set()
    for it in items:
        key = it["title"].lower()
        if key in seen:
            continue
        seen.add(key)
        heads.append({"source": it["source"], "time": it["time"].strftime("%Y-%m-%d %H:%M") if it.get("time") else None,
                      "title": it["title"], "link": it.get("link"), "categories": categories(it["title"])})
    counts = {}
    for h in heads:
        for c in h["categories"]:
            counts[c] = counts.get(c, 0) + 1
    snap = {"recorded_ist": now_ist().strftime("%Y-%m-%d %H:%M:%S"), "market_close_used": last["date"],
            "nifty": {k: last.get(k) for k in ("niftybees", "from_high", "above_10m", "above_200d", "nifty", "pe",
                                                "pb", "dy", "vix", "breadth_200d")},
            "flows": market.flows(), "global": market.global_cues(), "headline_categories": counts,
            "headlines": heads[:80], "errors": errors,
            "sources": "NSE (index file, flows, provisional), Yahoo (global cues, free, can lag), publisher RSS"}
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(snap, default=str) + "\n")
    _say("appended %s: market close %s, %d headlines (%s), flows %d rows, global %d" % (
        LOG, last["date"], len(heads), ", ".join("%s %d" % kv for kv in sorted(counts.items(), key=lambda x: -x[1])),
        len(snap["flows"]), len(snap["global"])))
    for e in errors:
        _say("  note:", e)
    return 0


def forward(rows, months=12):
    """For each row, NIFTYBEES' return over the next `months` (None near the end)."""
    ds = [datetime.date.fromisoformat(r["date"]) for r in rows]
    out = []
    j = 0
    for n, d in enumerate(ds):
        target = d + datetime.timedelta(days=int(30.44 * months))
        while j < len(ds) and ds[j] < target:
            j += 1
        out.append(rows[j]["niftybees"] / rows[n]["niftybees"] - 1 if j < len(ds) else None)
        j = max(j, n + 1)
        j = min(j, len(ds))
    return out


def evidence(rows, fwd, pick):
    """What followed rows where pick(row) is true: one sample per calendar year-month at most (monthly), with the
    number of distinct years (overlapping 12-month windows are not independent: years are the honest count)."""
    seen = set()
    xs = []
    years = set()
    for r, f in zip(rows, fwd):
        if f is None or not pick(r):
            continue
        ym = r["date"][:7]
        if ym in seen:
            continue
        seen.add(ym)
        xs.append(f)
        years.add(r["date"][:4])
    if not xs:
        return None
    xs.sort()
    return {"months": len(xs), "years": len(years), "median_12m": xs[len(xs) // 2], "worst_12m": xs[0],
            "share_negative": sum(1 for x in xs if x < 0) / float(len(xs))}


def percentile(values, x):
    vs = sorted(v for v in values if v is not None)
    if not vs or x is None:
        return None
    return sum(1 for v in vs if v <= x) / float(len(vs))


def readout():
    rows = _history()
    fwd = forward(rows)
    last = rows[-1]
    out = {"as_of": last["date"], "source": "NSE end-of-day data (tools/conditions.py build)", "rules": [],
           "context": []}
    trend_in = last.get("above_10m")
    out["rules"].append({
        "name": "Trend rule (EXP-11 index_trend, registered)",
        "state": "IN: hold the index" if trend_in else ("OUT: wait in cash" if trend_in is False else "n/a"),
        "detail": "NIFTYBEES %s its 10-month average (month-end closes)." % ("above" if trend_in else "below"),
        "record": "2003-2026 after costs: 13.3%/yr, worst fall -30% (always holding: 14.3%, -60%); lagged since 2015.",
        "after_in": evidence(rows, fwd, lambda r: r.get("above_10m") is True),
        "after_out": evidence(rows, fwd, lambda r: r.get("above_10m") is False)})
    pe = last.get("pe")
    same_basis = [r for r in rows if r.get("pe") and r["date"] >= PE_BASIS_FROM]
    pe_hist = [r["pe"] for r in same_basis]
    pct = percentile(pe_hist, pe)
    if pe is not None and pct is not None:
        lo, hi = sorted(pe_hist)[len(pe_hist) // 5], sorted(pe_hist)[4 * len(pe_hist) // 5]
        out["context"].append({
            "name": "Valuation: NIFTY 50 P/E", "value": pe, "percentile_same_basis": pct,
            "detail": "P/E %.1f is higher than %.0f%% of days since %s (NSE moved P/E to consolidated earnings on "
                      "31-Mar-2021: 40.4 -> 33.2 overnight, so earlier P/Es are not comparable)." % (
                          pe, 100 * pct, PE_BASIS_FROM),
            "after_cheap": evidence(same_basis, forward(same_basis), lambda r: r["pe"] <= lo),
            "after_dear": evidence(same_basis, forward(same_basis), lambda r: r["pe"] >= hi),
            "note": "cheapest / dearest fifth of days since the basis change: about 5 years, very few samples"})
    vix = last.get("vix")
    if vix is not None:
        vh = [r.get("vix") for r in rows if r.get("vix")]
        hi = sorted(vh)[4 * len(vh) // 5]
        out["context"].append({
            "name": "India VIX (expected volatility)", "value": vix, "percentile": percentile(vh, vix),
            "detail": "VIX %.1f; high-VIX days (top fifth) are often near falls, and sometimes near bottoms." % vix,
            "after_high_vix": evidence(rows, fwd, lambda r: r.get("vix") is not None and r["vix"] >= hi)})
    fh = last.get("from_high")
    falls = None
    if os.path.exists(FALLS):
        with open(FALLS, encoding="utf-8") as f:
            falls = json.load(f)["falls"]
    depth = {"value": fh, "name": "Fall from the all-time high (NIFTYBEES, dividends included)",
             "detail": "%.1f%% below the high." % (100 * fh),
             "after_20pct_down": evidence(rows, fwd, lambda r: r["from_high"] <= -0.20),
             "after_10pct_down": evidence(rows, fwd, lambda r: -0.20 < r["from_high"] <= -0.10)}
    if falls:
        corr = sorted(e["fall"] for e in falls if e["kind"] == "correction")
        bear = sorted(e["fall"] for e in falls if e["kind"] == "bear market")
        depth["past_falls"] = {"corrections": len(corr), "median_correction": corr[len(corr) // 2] if corr else None,
                               "bear_markets": len(bear), "median_bear": bear[len(bear) // 2] if bear else None,
                               "deepest": min(e["fall"] for e in falls)}
    out["context"].append(depth)
    b = next((r["breadth_200d"] for r in reversed(rows) if r.get("breadth_200d") is not None), None)
    if b is not None:
        out["context"].append({"name": "Breadth: share of the 500 most traded shares above their 200-day average",
                               "value": b, "detail": "%.0f%% of shares are in their own uptrend." % (100 * b),
                               "after_weak": evidence(rows, fwd, lambda r: r.get("breadth_200d") is not None and
                                                      r["breadth_200d"] <= 0.25)})
    if os.path.exists(LOG):
        with open(LOG, encoding="utf-8") as f:
            lines = [json.loads(x) for x in f if x.strip()]
        if lines:
            snap = lines[-1]
            fii = [x for x in snap.get("flows", []) if "FII" in str(x.get("category", "")).upper()
                   or "FPI" in str(x.get("category", "")).upper()]
            out["context"].append({"name": "Latest live snapshot (%s)" % snap["recorded_ist"],
                                   "fii_net_crore": fii[0]["net"] if fii else None,
                                   "headline_categories": snap.get("headline_categories"),
                                   "global": [(g["name"], g["pct"]) for g in snap.get("global", [])],
                                   "detail": "flows and headline themes: context for later tests, not signals"})
    return out


def _ev(e):
    if not e:
        return "no past cases"
    return "next 12 months: median %+.0f%%, worst %+.0f%%, negative %.0f%% of the time (%d months in %d years)" % (
        100 * e["median_12m"], 100 * e["worst_12m"], 100 * e["share_negative"], e["months"], e["years"])


def cmd_readout(args):
    doc = readout()
    if args.json:
        print(json.dumps(doc, indent=1, default=str))
        return 0
    _say("Market readout as of the close of %s (%s)" % (doc["as_of"], doc["source"]))
    for r in doc["rules"]:
        _say("")
        _say("RULE  %s: %s" % (r["name"], r["state"]))
        _say("      %s %s" % (r["detail"], r["record"]))
        _say("      after IN days:  %s" % _ev(r["after_in"]))
        _say("      after OUT days: %s" % _ev(r["after_out"]))
    for c in doc["context"]:
        _say("")
        _say("CONTEXT  %s: %s" % (c["name"], c.get("detail")))
        for k, v in c.items():
            if k.startswith("after_"):
                _say("         %s: %s" % (k.replace("_", " "), _ev(v)))
        if c.get("past_falls"):
            pf = c["past_falls"]
            _say("         falls log: %d corrections (median %+.0f%%), %d bear markets (median %+.0f%%), deepest %+.0f%%"
                 % (pf["corrections"], 100 * (pf["median_correction"] or 0), pf["bear_markets"],
                    100 * (pf["median_bear"] or 0), 100 * pf["deepest"]))
        if c.get("headline_categories") is not None:
            _say("         FII net %s cr; headline themes %s; global %s" % (
                c.get("fii_net_crore"), c["headline_categories"], c.get("global")))
    _say("")
    _say("Only the trend rule has a registered test. The rest is context with its past record, not a forecast. "
         + DISCLAIMER)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    sub.add_parser("today")
    p = sub.add_parser("readout")
    p.add_argument("--json", action="store_true")
    args = ap.parse_args()
    return {"build": cmd_build, "today": cmd_today, "readout": cmd_readout}[args.cmd](args)


if __name__ == "__main__":
    _boot.run(main)
