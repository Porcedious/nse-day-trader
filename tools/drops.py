#!/usr/bin/env python3
"""Drops and gains data sheet (nse-drops): every NIFTY drop and gain of the past year, measured from NSE's files, with its researched
cause and proof, saved so the market readout (tools/conditions.py) and future tests can read what is moving the
market now.

    python3 tools/drops.py measure                 # last 12 months -> data/lab/drops-measured.json
    python3 tools/drops.py measure --from 2025-10-24 --to 2026-10-23 --day 1.0 --swing 3
    python3 tools/drops.py sheet                   # merge research/past_year_drops.json -> research/past_year_drops.csv
                                                   #   and data/lab/drops.json (the drivers summary)
    python3 tools/drops.py show [--date 2026-03-19]
    python3 tools/drops.py proof                   # GDELT: that day's Indian market headlines (timestamped) for
                                                   #   every measured day -> research/raw/gdelt_proof.json

What is measured (descriptive):
  days        NIFTY 50 close-to-close falls AND gains of --day % or more (NSE index file), with the opening gap, India VIX
              change, the three weakest and strongest sector indices that day, and breadth (share of the 500 most
              traded shares that closed lower, NSE bhavcopy)
  swings      NIFTY down- and up-swings of --swing % or more (closes; reversals of the same size), start -> end
Causes come ONLY from research/past_year_drops.json (each with dated sources); a drop without a sourced cause says so.
The drivers summary counts each cause category over the year and the last 90 days, with the total and average
NIFTY fall on those days. It is a log of what moved the market, not a forecast. Exit code 0 on success, 1 on error.
"""

import argparse
import csv
import re
import datetime
import json
import os

import _boot  # noqa: F401
from ndt import history as H
from ndt.util import NDTError, ROOT, data_path, write_json

MEASURED = data_path("lab", "drops-measured.json")
SHEET_JSON = data_path("lab", "drops.json")
RESEARCH = os.path.join(ROOT, "research", "past_year_drops.json")
PROOF = os.path.join(ROOT, "research", "raw", "gdelt_proof.json")
MOVE_WORDS = re.compile(r"crash|plunge|tank|slump|fall|fell|drop|slide|tumble|sink|bleed|lose|lower|red|sell-?off|"
                        r"rall|surge|jump|soar|gain|rise|rose|climb|zoom|higher|green|rebound|recover", re.I)
SHEET_CSV = os.path.join(ROOT, "research", "past_year_drops.csv")
SECTORS = ("Nifty Bank", "Nifty Financial Services", "Nifty IT", "Nifty Metal", "Nifty Auto", "Nifty Pharma",
           "Nifty FMCG", "Nifty Realty", "Nifty Energy", "Nifty Oil & Gas", "Nifty PSU Bank", "Nifty Media",
           "Nifty Midcap 150", "Nifty Smallcap 250")


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _date(s):
    return datetime.date.fromisoformat(s)


def _breadth(day, prev):
    """Share of the 500 most traded (that day) NSE EQ shares that closed below the previous close."""
    try:
        rows = H.load_day("bhav", day)["rows"]
    except (OSError, ValueError):
        return None
    eq = [(r[6], r[3], r[4]) for s, r in rows.items() if r[7] == "EQ" and r[4] and not H.is_etf(s)]
    eq.sort(key=lambda x: -x[0])
    top = eq[:500]
    if not top:
        return None
    return sum(1 for _, c, p in top if c < p) / float(len(top))


def measure(first, last, day_pct, swing_pct):
    days = [d for d in H.stored_days("index") if first - datetime.timedelta(days=10) <= d <= last]
    rows = {}
    for d in days:
        try:
            rows[d] = H.load_day("index", d)["rows"]
        except (OSError, ValueError):
            continue
    ds = sorted(rows)
    out_days, closes = [], []
    for n, d in enumerate(ds):
        cur = rows[d].get("Nifty 50")
        if cur is None:
            continue
        if d >= first:
            closes.append((d, cur[3]))
        if n == 0 or d < first:
            continue
        prev = rows[ds[n - 1]].get("Nifty 50")
        if not prev:
            continue
        ch = cur[3] / prev[3] - 1
        if abs(ch) < day_pct / 100.0:
            continue
        sec = []
        for name in SECTORS:
            a, b = rows[d].get(name), rows[ds[n - 1]].get(name)
            if a and b and b[3]:
                sec.append((a[3] / b[3] - 1, name))
        sec.sort()
        v, vp = rows[d].get("India VIX"), rows[ds[n - 1]].get("India VIX")
        out_days.append({"date": d.isoformat(), "kind": "day", "direction": "down" if ch < 0 else "up",
                         "nifty_close": cur[3], "change": ch,
                         "open_gap": (cur[0] / prev[3] - 1) if cur[0] else None,
                         "vix": v[3] if v else None, "vix_change": (v[3] / vp[3] - 1) if v and vp and vp[3] else None,
                         "weakest_sectors": [[nm, c] for c, nm in sec[:3]],
                         "strongest_sectors": [[nm, c] for c, nm in sec[-3:][::-1]],
                         "breadth_down": _breadth(d, ds[n - 1])})
    # swings on NIFTY closes
    import falls as F
    pts = [c for _, c in closes]
    piv = F.swings(pts, swing_pct / 100.0)
    swings = []
    for a, b in zip(piv, piv[1:]):
        swings.append({"date": closes[a[0]][0].isoformat(), "kind": "swing",
                       "direction": "down" if b[1] < a[1] else "up", "peak": closes[a[0]][0].isoformat(),
                       "trough": closes[b[0]][0].isoformat(), "change": b[1] / a[1] - 1, "sessions": b[0] - a[0]})
    return {"created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "from": first.isoformat(),
            "to": last.isoformat(), "rule": "NIFTY 50 daily moves (falls and gains) >= %.1f%%; swings >= %.1f%% "
                                            "(start -> end in the fields peak -> trough)" % (day_pct, swing_pct),
            "source": "NSE ind_close_all (index closes), NSE bhavcopy (breadth)", "days": out_days, "swings": swings}


def cmd_measure(a):
    last = a.to or H.stored_days("index")[-1]
    first = a.__dict__["from"] or (last - datetime.timedelta(days=365))
    doc = measure(first, last, a.day, a.swing)
    write_json(MEASURED, doc)
    for d in doc["days"]:
        _say("%-4s %s  NIFTY %+.2f%%  gap %+.2f%%  VIX %s  weakest %s  down %s" % (
            d["direction"], d["date"], 100 * d["change"], 100 * (d["open_gap"] or 0),
            "%+.0f%%" % (100 * d["vix_change"]) if d["vix_change"] is not None else "n/a",
            ", ".join("%s %+.1f%%" % (n.replace("Nifty ", ""), 100 * c) for n, c in d["weakest_sectors"]),
            "%.0f%%" % (100 * d["breadth_down"]) if d["breadth_down"] is not None else "n/a"))

    for s in doc["swings"]:
        _say("swing %-4s %s -> %s  %+.1f%% (%d sessions)" % (s["direction"], s["peak"], s["trough"], 100 * s["change"],
                                                          s["sessions"]))
    _say("saved %s: %d down days, %d up days, %d swings" % (
        MEASURED, sum(1 for d in doc["days"] if d["direction"] == "down"),
        sum(1 for d in doc["days"] if d["direction"] == "up"), len(doc["swings"])))
    return 0


def _research():
    if not os.path.exists(RESEARCH):
        return {}
    with open(RESEARCH, encoding="utf-8") as fh:
        doc = json.load(fh)
    return {(r.get("kind", "day"), r["date"]): r for r in doc.get("drops", []) + doc.get("gains", [])}


THEME_WORDS = {"rbi_rates": "RBI / interest rates", "inflation": "inflation", "budget_tax": "budget and tax",
               "election": "elections", "oil": "oil prices", "rupee": "the rupee", "fii_flows": "foreign investors' money",
               "war_geopolitics": "war and geopolitics", "tariffs_trade": "tariffs and trade",
               "global_markets": "global markets", "credit_default": "credit and defaults", "regulation": "SEBI and rules",
               "earnings": "company results", "pandemic": "pandemic"}


def themes(proof, top=3, min_count=2):
    """The day's main headline themes from GDELT categories (count >= min_count), most frequent first."""
    if (proof or {}).get("themes") is not None:          # a web-search entry names its themes from the reports
        return list(proof["themes"])[:top]
    cats = (proof or {}).get("categories") or {}
    return [c for c, n in sorted(cats.items(), key=lambda kv: -kv[1]) if n >= min_count][:top]


def drivers(entries, asof, recent_days=90):
    """Per cause category: count, total and average NIFTY change, over the year and the last `recent_days`.
    A researched cause is used when there is one, else the day's headline themes (GDELT), labelled by source."""
    out = {}
    cut = (asof - datetime.timedelta(days=recent_days)).isoformat()
    for e in entries:
        if e["kind"] != "day":
            continue
        cats = (e.get("cause") or {}).get("category") or e.get("themes") or ["not researched"]
        for c in cats:
            c = "%s:%s" % (e.get("direction", "down"), c)
            x = out.setdefault(c, {"days": 0, "sum_change": 0.0, "recent_days": 0, "last_seen": None})
            x["days"] += 1
            x["sum_change"] += e["change"]
            if e["date"] >= cut:
                x["recent_days"] += 1
            x["last_seen"] = max(x["last_seen"] or "", e["date"])
    for x in out.values():
        x["avg_change"] = x["sum_change"] / x["days"]
    return dict(sorted(out.items(), key=lambda kv: (-kv[1]["recent_days"], -kv[1]["days"])))


def cmd_sheet(a):
    if not os.path.exists(MEASURED):
        raise NDTError("run tools/drops.py measure first")
    with open(MEASURED, encoding="utf-8") as fh:
        m = json.load(fh)
    res = _research()
    proof = {}
    if os.path.exists(PROOF):
        with open(PROOF, encoding="utf-8") as fh:
            proof = json.load(fh)
    entries = []
    for e in m["days"] + m["swings"]:
        c = res.get((e["kind"], e["date"]))
        p = proof.get(e["date"]) if e["kind"] == "day" else None
        extra = {}
        if p:
            th = themes(p)
            extra = {"themes": th, "theme_words": [THEME_WORDS.get(t, t) for t in th],
                     "proof": [{k: h.get(k) for k in ("time", "domain", "title", "url")} for h in p["headlines"][:5]],
                     "proof_articles": p.get("articles"), "proof_source": p.get("source"),
                     "proof_note": p.get("note")}
        entries.append(dict(e, cause=c, **extra))
    asof = _date(m["to"])
    drv = drivers(entries, asof)
    doc = {"created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "from": m["from"], "to": m["to"],
           "rule": m["rule"], "source": m["source"] + "; causes: research/past_year_drops.json", "entries": entries,
           "drivers": drv, "researched": sum(1 for e in entries if e["cause"]), "total": len(entries)}
    write_json(SHEET_JSON, doc)
    with open(SHEET_CSV, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["direction", "kind", "date", "end", "nifty_change_pct", "open_gap_pct", "vix_change_pct", "breadth_down_pct",
                    "weakest_sectors", "categories", "cause", "triggers", "sources"])
        for e in entries:
            c = e["cause"] or {}
            w.writerow([e.get("direction", "down"), e["kind"], e["date"], e.get("trough", ""), "%.2f" % (100 * e["change"]),
                        "%.2f" % (100 * e["open_gap"]) if e.get("open_gap") is not None else "",
                        "%.0f" % (100 * e["vix_change"]) if e.get("vix_change") is not None else "",
                        "%.0f" % (100 * e["breadth_down"]) if e.get("breadth_down") is not None else "",
                        "; ".join("%s %.1f%%" % (n, 100 * x) for n, x in e.get("weakest_sectors") or []),
                        ", ".join(c.get("category") or e.get("themes") or []),
                        c.get("summary") or ("Headlines that day were mostly about: %s" % ", ".join(e["theme_words"])
                                             if e.get("theme_words") else "NOT RESEARCHED"),
                        " | ".join(c.get("triggers") or [h["title"] for h in e.get("proof", [])[:3]]),
                        " ".join(c.get("sources") or [h["url"] for h in e.get("proof", [])[:3] if h.get("url")])])
    _say("sheet: %d of %d moves have researched causes, %d have that day's headlines as proof -> %s and %s" % (
        doc["researched"], doc["total"], sum(1 for e in entries if e.get("proof")), SHEET_CSV, SHEET_JSON))
    for k, x in drv.items():
        _say("  %-22s %2d days (%d in the last 90), avg NIFTY %+.2f%% that day, last %s" % (
            k, x["days"], x["recent_days"], 100 * x["avg_change"], x["last_seen"]))
    return 0


def _rank_headlines(arts, direction):
    """Headlines that describe the market's move first (Sensex/Nifty + a move word), then the rest."""
    def score(t):
        t = t or ""
        mk = bool(re.search(r"sensex|nifty|market|dalal", t, re.I))
        mv = bool(MOVE_WORDS.search(t))
        return (mk and mv) * 2 + mk + mv
    return sorted(arts, key=lambda a: -score(a.get("title")))


def cmd_proof(a):
    from ndt import gdelt
    import conditions as CO
    if not os.path.exists(MEASURED):
        raise NDTError("run tools/drops.py measure first")
    with open(MEASURED, encoding="utf-8") as fh:
        m = json.load(fh)
    out = {}
    if os.path.exists(PROOF):
        with open(PROOF, encoding="utf-8") as fh:
            out = json.load(fh)
    for e in m["days"]:
        if e["date"] in out:
            continue
        try:
            arts = gdelt.market_day(_date(e["date"]))
        except NDTError as err:
            _say("  %s: %s" % (e["date"], err))
            continue
        top = _rank_headlines(arts, e["direction"])[:12]
        cats = {}
        for x in arts:
            for c in CO.categories(x.get("title")):
                cats[c] = cats.get(c, 0) + 1
        out[e["date"]] = {"direction": e["direction"], "change": e["change"], "headlines": top,
                          "categories": dict(sorted(cats.items(), key=lambda kv: -kv[1])), "articles": len(arts),
                          "source": "GDELT DOC 2.0 (headlines seen that day, UTC times), query: Indian market"}
        os.makedirs(os.path.dirname(PROOF), exist_ok=True)
        with open(PROOF, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1, ensure_ascii=False)
        _say("  %s %+.2f%%: %d headlines; top: %s" % (e["date"], 100 * e["change"], len(arts),
                                                     (top[0]["title"][:90] if top else "-")))
    _say("saved %s (%d days)" % (PROOF, len(out)))
    return 0


def cmd_show(a):
    if not os.path.exists(SHEET_JSON):
        raise NDTError("run tools/drops.py sheet first")
    with open(SHEET_JSON, encoding="utf-8") as fh:
        doc = json.load(fh)
    for e in doc["entries"]:
        if a.date and e["date"] != a.date:
            continue
        c = e.get("cause") or {}
        _say("%s %-5s NIFTY %+.2f%%  %s" % (e["date"], e["kind"], 100 * e["change"], c.get("summary", "NOT RESEARCHED")))
        for s in (c.get("sources") or [])[:3]:
            _say("      source: %s" % s)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("measure")
    p.add_argument("--from", type=_date)
    p.add_argument("--to", type=_date)
    p.add_argument("--day", type=float, default=1.0)
    p.add_argument("--swing", type=float, default=3.0)
    sub.add_parser("sheet")
    sub.add_parser("proof")
    p = sub.add_parser("show")
    p.add_argument("--date")
    a = ap.parse_args()
    return {"measure": cmd_measure, "sheet": cmd_sheet, "show": cmd_show, "proof": cmd_proof}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
