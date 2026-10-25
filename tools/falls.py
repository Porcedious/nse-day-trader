#!/usr/bin/env python3
"""Market falls log (nse-falls): every big fall of the Indian market since 2002, why it happened, how wide and deep
it went, how long it took to recover, and how each Strategy Lab style held up.

    python3 tools/falls.py find            # measure the falls from the stored NSE data -> data/lab/falls.json
    python3 tools/falls.py show            # the log: dates, depth, breadth, recovery, causes with sources
    python3 tools/falls.py show --id 2008-01

How a fall is found (descriptive, not a trading rule): NIFTYBEES' adjusted closes (the NIFTY 50 ETF, dividends
included: what a holder lived through); swing points where the price reverses by 10% or more; consecutive
down-swings are one fall while no rally in between beats the fall's starting peak. A fall of 20% or more is a
"bear market", 10-20% a "correction". For each fall:
  depth / dates     peak and trough close, % fall, sessions down, recovery date (first close back at the peak)
  breadth           the 500 most traded shares at the peak month end: median change peak -> trough, share down
                    more than 20% and 40% (delisted shares included: a share that stopped trading counts at its
                    last close); NSE's Nifty Midcap 100 / Smallcap 100 falls over the same dates (2012 onward)
  valuation         NIFTY 50 P/E, P/B and dividend yield at the peak and the trough (NSE index file, 2012 onward)
  styles            each Strategy Lab style's change from the NIFTY peak to the trough, and its own worst fall
                    between the peak and NIFTY's recovery (data/lab/results.json, run first)
  causes            from research/market_falls.json (written from sources dated at the time, each with links;
                    never guessed). A fall without researched causes says so.

The log is evidence for sizing risk ("a shock like this has meant falls of X% and Y months to recover"). It does
not time the next fall: about ten falls since 2002 is too few to learn reliable warning signals from, and any
warning rule must be pre-registered in EXPERIMENTS.md and pass a held-out test before it is used.
Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import os

import _boot  # noqa: F401
from ndt import history as H
from ndt.util import NDTError, ROOT, data_path, write_json

OUT = data_path("lab", "falls.json")
CAUSES = os.path.join(ROOT, "research", "market_falls.json")
LAB = data_path("lab", "results.json")
REVERSAL = 0.10
DIP = 0.07                 # every down-swing of 7% or more is also listed on its own (Utkarsh: smaller dips too)
BEAR = 0.20
TOP = 500


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def swings(pts, th=REVERSAL):
    """Zigzag pivots [(index, value)] of a price list: alternate peaks and troughs, each reversal >= th."""
    if not pts:
        return []
    piv = [(0, pts[0])]
    hi = lo = (0, pts[0])
    direction = 0
    for n in range(1, len(pts)):
        c = pts[n]
        if direction >= 0:
            if c > hi[1]:
                hi = (n, c)
            if c <= hi[1] * (1 - th):
                piv.append(hi)
                direction, lo = -1, (n, c)
                continue
        if direction < 0:
            if c < lo[1]:
                lo = (n, c)
            if c >= lo[1] * (1 + th):
                piv.append(lo)
                direction, hi = 1, (n, c)
    if direction < 0:
        piv.append(lo)            # still falling at the end of the data: the lowest point so far
    return piv


def episodes(pts, th=REVERSAL):
    """[(peak n, trough n)] falls of >= th, merging down-swings while no rally beats the starting peak."""
    piv = swings(pts, th)
    out = []
    n = 1
    while n < len(piv):
        a, b = piv[n - 1], piv[n]
        if b[1] < a[1]:                               # a down-swing from peak a
            peak, trough = a, b
            m = n + 2
            while m < len(piv) and piv[m - 1][1] <= peak[1]:   # the rally after the trough stayed below the peak
                if piv[m][1] < trough[1]:
                    trough = piv[m]
                m += 2
            if trough[1] <= peak[1] * (1 - th):
                out.append((peak[0], trough[0]))
            n = m - 1 if m - 1 > n else n + 1
        else:
            n += 1
    return out


def _index_closes():
    out = {}
    for d in H.stored_days("index"):
        try:
            rows = H.load_day("index", d)["rows"]
        except Exception:
            continue
        for name in ("Nifty 50", "Nifty Midcap 100", "Nifty Smallcap 100", "NIFTY Midcap 100", "NIFTY Smallcap 100"):
            if name in rows:
                out.setdefault(name.lower(), {})[d] = rows[name]
    return out


def _on_or_after(book, d):
    ks = sorted(k for k in book if k >= d)
    return book[ks[0]] if ks else None


def _on_or_before(book, d):
    ks = sorted(k for k in book if k <= d)
    return book[ks[-1]] if ks else None


def breadth(p, peak_i, trough_i):
    """Median change of the TOP most traded shares (at the peak) from peak to trough, and shares of big losers."""
    rows = []
    for s in p.series.values():
        if s.etf:
            continue
        k = s.upto(peak_i)
        if k is None or k < 126 or peak_i - s.day[k] > 5:
            continue
        vals = sorted(s.value[k - 125:k + 1])
        rows.append((vals[len(vals) // 2], s, k))
    rows.sort(key=lambda r: -r[0])
    ch = []
    for _, s, k in rows[:TOP]:
        k2 = s.upto(trough_i)
        ch.append(s.c[k2] / s.c[k] - 1)
    if not ch:
        return None
    ch.sort()
    return {"shares": len(ch), "median": ch[len(ch) // 2], "down_20": sum(1 for x in ch if x <= -0.20) / len(ch),
            "down_40": sum(1 for x in ch if x <= -0.40) / len(ch)}


def style_damage(lab, peak, trough, recovered):
    out = {}
    for st in (lab or {}).get("styles", []):
        curve = [(datetime.date.fromisoformat(d), e) for d, e, _ in st.get("curve", [])]
        if not curve or curve[0][0] > peak:
            continue
        e0 = [e for d, e in curve if d <= peak]
        e1 = [e for d, e in curve if d <= trough]
        if not e0 or not e1:
            continue
        end = recovered or curve[-1][0]
        win = [e for d, e in curve if peak <= d <= end]
        worst, top = 0.0, None
        for e in win:
            top = e if top is None or e > top else top
            worst = min(worst, e / top - 1)
        out[st["id"]] = {"peak_to_trough": e1[-1] / e0[-1] - 1, "worst_fall_in_window": worst}
    return out


def cmd_find(args):
    p = H.panel_cached(first=datetime.date(2002, 1, 1))
    s = p.series.get("NIFTYBEES")
    if s is None:
        raise NDTError("NIFTYBEES is not in the stored NSE data: python3 tools/history.py sync")
    dates = [p.dates[i] for i in s.day]
    pts = list(s.c)
    idx = _index_closes()
    lab = None
    if os.path.exists(LAB):
        with open(LAB, encoding="utf-8") as fh:
            lab = json.load(fh)
    causes = _causes()
    out = []
    for a, b in episodes(pts):
        peak, trough = dates[a], dates[b]
        rec = next((dates[n] for n in range(b, len(pts)) if pts[n] >= pts[a]), None)
        depth = pts[b] / pts[a] - 1
        e = {"id": peak.strftime("%Y-%m"), "peak": peak.isoformat(), "trough": trough.isoformat(),
             "fall": depth, "kind": "bear market" if depth <= -BEAR else "correction",
             "sessions_down": b - a, "recovered": rec.isoformat() if rec else None,
             "days_to_recover_from_trough": (rec - trough).days if rec else None,
             "days_peak_to_recovery": (rec - peak).days if rec else None,
             "ongoing": rec is None,
             "breadth": breadth(p, s.day[a], s.day[b])}
        for name, key in (("nifty midcap 100", "midcap100"), ("nifty smallcap 100", "smallcap100")):
            book = idx.get(name)
            if book and min(book) <= peak:
                x0, x1 = _on_or_before(book, peak), _on_or_after(book, trough)
                inside = [v[3] for d, v in book.items() if peak <= d <= trough]
                lowest = min(inside) if inside else None
                e[key] = {"peak_to_trough": x1[3] / x0[3] - 1 if x0 and x1 else None,
                          "lowest_in_window": lowest / x0[3] - 1 if (x0 and lowest) else None}
        nifty = idx.get("nifty 50")
        if nifty and min(nifty) <= peak:
            v0, v1 = _on_or_before(nifty, peak), _on_or_after(nifty, trough)
            e["valuation"] = {"peak": {"pe": v0[4], "pb": v0[5], "div_yield": v0[6]} if v0 else None,
                              "trough": {"pe": v1[4], "pb": v1[5], "div_yield": v1[6]} if v1 else None,
                              "source": "NSE ind_close_all (NIFTY 50)"}
        e["styles"] = style_damage(lab, peak, trough, rec)
        c = causes.get(e["id"])
        e["causes"] = c
        out.append(e)
    dips = []
    piv = swings(pts, DIP)
    for a, b in zip(piv, piv[1:]):
        if b[1] >= a[1]:
            continue
        pk, tr = dates[a[0]], dates[b[0]]
        parent = next((e["id"] for e in out if e["peak"] <= pk.isoformat() <= e["trough"]
                       or (e["peak"] <= pk.isoformat() and (e["recovered"] or "9999") >= tr.isoformat())), None)
        did = pk.isoformat()
        dips.append({"id": did, "peak": pk.isoformat(), "trough": tr.isoformat(), "fall": b[1] / a[1] - 1,
                     "sessions_down": b[0] - a[0], "inside_fall": parent,
                     "breadth": breadth(p, s.day[a[0]], s.day[b[0]]),
                     "causes": causes.get(did) or causes.get(pk.strftime("%Y-%m"))})
    doc = {"created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
           "source": "NSE bhavcopy (NIFTYBEES adjusted closes, end of day); NSE index files 2012+; "
                     "research/market_falls.json for causes",
           "rule": "swing reversals >= %d%%, down-swings merged while no rally beats the starting peak; >= %d%% = "
                   "bear market" % (REVERSAL * 100, BEAR * 100),
           "data_last": dates[-1].isoformat(), "falls": out, "dips": dips,
           "dip_rule": "every down-swing of %d%% or more (swing reversals of %d%%), listed even inside a longer fall"
                       % (DIP * 100, DIP * 100)}
    write_json(OUT, doc)
    for e in out:
        _line(e)
    _say("%d dips of %d%% or more; %d have researched causes" % (len(dips), DIP * 100,
                                                            sum(1 for d in dips if d["causes"])))
    _say("saved %s (%d falls)" % (OUT, len(out)))
    return 0


def _causes():
    if not os.path.exists(CAUSES):
        return {}
    with open(CAUSES, encoding="utf-8") as fh:
        doc = json.load(fh)
    return {c["id"]: c for c in doc.get("falls", []) + doc.get("dips", [])}


def _pct(x, nd=0):
    return "n/a" if x is None else "%+.*f%%" % (nd, x * 100)


def _line(e):
    b = e.get("breadth") or {}
    _say("%s  %-11s %s -> %s  NIFTY %s  median share %s (%s of top 500 fell > 40%%)  %s" % (
        e["id"], e["kind"], e["peak"], e["trough"], _pct(e["fall"], 1), _pct(b.get("median")),
        "%.0f%%" % (100 * b["down_40"]) if b else "n/a",
        "recovered %s" % e["recovered"] if e["recovered"] else "NOT RECOVERED YET"))


def cmd_show(args):
    if not os.path.exists(OUT):
        raise NDTError("no falls log yet: python3 tools/falls.py find")
    with open(OUT, encoding="utf-8") as fh:
        doc = json.load(fh)
    for e in doc["falls"]:
        if args.id and e["id"] != args.id:
            continue
        _say("")
        _line(e)
        for k in ("midcap100", "smallcap100"):
            if e.get(k):
                _say("   %s: %s peak to trough, lowest %s" % (k, _pct(e[k]["peak_to_trough"]),
                                                             _pct(e[k]["lowest_in_window"])))
        v = e.get("valuation") or {}
        if v.get("peak"):
            _say("   NIFTY P/E at the peak %s, at the trough %s (dividend yield %s%% -> %s%%)" % (
                v["peak"]["pe"], (v.get("trough") or {}).get("pe"), v["peak"]["div_yield"],
                (v.get("trough") or {}).get("div_yield")))
        for sid, d in sorted((e.get("styles") or {}).items(), key=lambda x: -x[1]["peak_to_trough"]):
            _say("   %-20s %s peak to trough, worst fall in the window %s" % (sid, _pct(d["peak_to_trough"]),
                                                                            _pct(d["worst_fall_in_window"])))
        c = e.get("causes")
        if not c:
            _say("   causes: not researched yet")
            continue
        _say("   what happened: %s" % c.get("summary"))
        for t in c.get("triggers", []):
            _say("     - %s" % t)
        if c.get("warning_signs"):
            _say("   visible before it: %s" % "; ".join(c["warning_signs"]))
        for src in c.get("sources", [])[:6]:
            _say("   source: %s" % src)
    _say("")
    _say("Source: %s. A log of the past, not a forecast." % doc["source"])
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("find")
    p = sub.add_parser("show")
    p.add_argument("--id")
    args = ap.parse_args()
    return {"find": cmd_find, "show": cmd_show}[args.cmd](args)


if __name__ == "__main__":
    _boot.run(main)
