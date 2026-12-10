#!/usr/bin/env python3
"""EXP-26b, per-share news: which of today's shares have good or bad news BEFORE the open, and does it matter?

    python3 tools/stocknews.py collect [--day YYYY-MM-DD]   # once a day, before the 09:20 forecasts (cloud: live.yml)
    python3 tools/stocknews.py test                          # join the saved news with graded outcomes and report
    python3 tools/stocknews.py show [--day YYYY-MM-DD]

collect: for the shares in the day's first adaptive forecast plus the movers list, fetch Google News headlines
(tools/news.py google_news with its own name filter), keep ONLY headlines published before 09:15 IST on that day (so
the signal could have been known), score each with news.tone and tag its kind (results, analyst, deal, ...), and save
cloud/stocknews/<day>.json. Past headlines cannot be fetched by date, so this record is the only way to test news.
A day already saved is never rewritten. A fetch error is logged and never stops the run.

test (rules fixed before any data exists): outcome = return from the 09:20 forecast price to 15:15 minus that day's
average over the shares. Good-news group (score > 0) vs bad-news group (score < 0) vs none. Nothing is claimed until
there are 60 good-news and 60 bad-news share-days; then a signal counts as 'linked' only if the good-minus-bad gap has
the same sign in both halves of the days and |t| >= 2 over the second half (t over days, so one busy day is one vote).
Before that it only reports the counts. Also reports whether news days are BIGGER moves (size, not direction).
Measurement only; nothing places an order. Not advice. Exit code 0 unless a real error.
"""
import argparse
import datetime
import glob
import json
import math
import os
import re
import sys

import _boot  # noqa: F401
import news as N
from ndt import gitsync
from ndt.clock import now_ist
from ndt.instruments import universe
from ndt.util import NDTError, ROOT, read_json, write_json

OUT = os.path.join(ROOT, "cloud", "stocknews")
NEED = 60
MAX_SYMBOLS = 45
KINDS = [(k, re.compile(p, re.I)) for k, p in N.KEYWORDS if k != "macro"]


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def day_file(day):
    return os.path.join(OUT, "%s.json" % day)


def symbols_for(day):
    syms = []
    files = sorted(glob.glob(os.path.join(ROOT, "forward-adaptive", day, "[0-9][0-9][0-9][0-9].json")))
    if files:
        doc = read_json(files[0], "adaptive file")
        syms += [p["symbol"] for p in doc.get("predictions", []) if p.get("group") != "market"]
    mv = read_json(os.path.join(ROOT, "cloud", "movers", "today.json"), "movers", required=False) or {}
    syms += [r["symbol"] for r in mv.get("picks", [])]
    out = []
    for s in syms:
        if s not in out:
            out.append(s)
    return out[:MAX_SYMBOLS]


def kinds_of(title):
    return [k for k, rx in KINDS if rx.search(title or "")]


def collect(day, write=True, fetch=None):
    path = day_file(day)
    if os.path.exists(path):
        return read_json(path, "stock news")
    syms = symbols_for(day)
    if not syms:
        return None
    uni = universe()
    names = {N.short_name(r.get("name"), k) for k, r in uni.items()}
    d = datetime.date.fromisoformat(day)
    fetch = fetch or N.google_news
    items, errors = [], []
    for s in syms:
        name = (uni.get(s) or {}).get("name") or s
        try:
            got = fetch(s, name, 30, N.headline_filter(s, name, names))
        except NDTError as e:
            errors.append("%s: %s" % (s, str(e)[:120]))
            continue
        seen = set()
        for it in got:
            t, title = it.get("time"), (it.get("title") or "").strip()
            if not t or not title or title.lower() in seen:
                continue
            seen.add(title.lower())
            cut = t.replace(year=d.year, month=d.month, day=d.day, hour=9, minute=15, second=0, microsecond=0)
            items.append({"symbol": s, "time": t.strftime("%Y-%m-%d %H:%M"), "source": it.get("source"), "title": title,
                          "tone": N.tone(title), "kinds": kinds_of(title), "pre_open": bool(t < cut)})
    doc = {"experiment": "EXP-26b", "day": day, "collected_ist": now_ist().strftime("%Y-%m-%d %H:%M:%S"),
           "symbols": syms, "items": [i for i in items if i["pre_open"]], "after_open_ignored": sum(1 for i in items if not i["pre_open"]),
           "errors": errors}
    if write:
        write_json(path, doc)
        for line in gitsync.commit([path], "Per-share news %s" % day):
            _say(line)
    return doc


def score(items):
    """Good/bad news score for one share on one day, capped at +-3 so one noisy feed cannot dominate."""
    return max(-3, min(3, sum(i["tone"] for i in items)))


def _t(xs):
    if len(xs) < 3:
        return 0.0
    m = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))
    return 0.0 if sd == 0 else m / (sd / math.sqrt(len(xs)))


def joined(news_dir=None):
    """-> list of (day, symbol, score, has_kind(results), demeaned_ret, abs_demeaned_ret) for every graded share-day."""
    rows = []
    for f in sorted(glob.glob(os.path.join(news_dir or OUT, "*.json"))):
        n = read_json(f, "stock news")
        g = read_json(os.path.join(ROOT, "forward-adaptive", n["day"], "grade.json"), "grade", required=False)
        if not g:
            continue
        gr = [r for r in g["rows"] if r.get("first_run") and r.get("end") and r.get("price") and r.get("group") != "market"]
        if len(gr) < 5:
            continue
        rets = {r["symbol"]: r["end"] / r["price"] - 1 for r in gr}
        m = sum(rets.values()) / len(rets)
        by = {}
        for i in n["items"]:
            by.setdefault(i["symbol"], []).append(i)
        for s, r in rets.items():
            its = by.get(s, [])
            rows.append((n["day"], s, score(its), any("results" in i["kinds"] for i in its), r - m, abs(r - m)))
    return rows


def test(news_dir=None):
    rows = joined(news_dir)
    days = sorted({r[0] for r in rows})
    good = [r for r in rows if r[2] > 0]
    bad = [r for r in rows if r[2] < 0]
    none = [r for r in rows if r[2] == 0]
    out = {"days": len(days), "share_days": len(rows), "good_n": len(good), "bad_n": len(bad), "none_n": len(none)}

    def mean(rs, i=4):
        return (sum(r[i] for r in rs) / len(rs)) if rs else None
    out.update(good_mean_pct=None if not good else round(100 * mean(good), 3), bad_mean_pct=None if not bad else round(100 * mean(bad), 3),
               none_mean_pct=None if not none else round(100 * mean(none), 3),
               size_news_pct=None if not rows else round(100 * (mean([r for r in rows if r[2] != 0], 5) or 0), 3),
               size_none_pct=None if not none else round(100 * mean(none, 5), 3))
    if len(good) < NEED or len(bad) < NEED:
        out["verdict"] = "not enough yet: needs %d good-news and %d bad-news share-days, has %d and %d (%d days saved)" % (NEED, NEED, len(good), len(bad), len(days))
        return out

    def gaps(ds):
        v = []
        for d in ds:
            g = [r[4] for r in good if r[0] == d]; b = [r[4] for r in bad if r[0] == d]
            if g and b:
                v.append(sum(g) / len(g) - sum(b) / len(b))
        return v
    half = len(days) // 2
    a, b = gaps(days[:half]), gaps(days[half:])
    out["first_half_gap_pct"] = round(100 * sum(a) / len(a), 3) if a else None
    out["second_half_gap_pct"] = round(100 * sum(b) / len(b), 3) if b else None
    out["second_half_t"] = round(_t(b), 2)
    linked = bool(a and b and (sum(a) > 0) == (sum(b) > 0) and abs(_t(b)) >= 2)
    out["verdict"] = "linked (same sign in both halves, |t| >= 2)" if linked else "no reliable link found"
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("collect", "test", "show"))
    ap.add_argument("--day")
    a = ap.parse_args()
    day = a.day or now_ist().date().isoformat()
    try:
        if a.what == "test":
            _say(json.dumps(test(), indent=1))
        elif a.what == "show":
            d = read_json(day_file(day), "stock news", required=False)
            _say(json.dumps(d, indent=1, ensure_ascii=False)[:4000] if d else "no news saved for %s" % day)
        else:
            doc = collect(day)
            if doc is None:
                _say("no forecasts for %s yet: nothing collected" % day)
            else:
                _say("%s: %d pre-open headlines for %d shares (%d errors)" % (day, len(doc["items"]), len(doc["symbols"]), len(doc["errors"])))
        return 0
    except NDTError as e:
        _say("error:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
