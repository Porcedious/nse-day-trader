#!/usr/bin/env python3
"""Should I invest today? (nse-newsmood): a morning check from FREE sources, and EXP-19, the test of whether the news
mood says anything about the market.

    python3 tools/newsmood.py today        # the check: trend rule (tested), news mood, global cues, risks today
    python3 tools/newsmood.py history      # GDELT's daily tone of Indian market news, 2017 onward (cached per year)
    python3 tools/newsmood.py test         # EXP-19 on that history (registered in EXPERIMENTS.md)

The check, in order of how much it has been tested:
  1 trend rule   NIFTYBEES above / below its 10-month average (EXP-11 index_trend, tested 2003-2026): the only
                 tested answer to "should money be in the market": IN = the trend allows it, OUT = wait in cash
  2 news mood    yesterday's GDELT tone of Indian market news (free; -10..+10, most days 0 to +1.5) against the past
                 year, and this morning's headlines from ET Markets, Business Standard, LiveMint and Moneycontrol by
                 theme (oil, rupee, RBI, war...) with a word count of good- and bad-sounding words; EXP-19 says how
                 much (if anything) it has meant before
  3 global cues  US, Japan and Hong Kong markets overnight, crude oil, the dollar-rupee (Yahoo, free, can lag); FII
                 and DII money (NSE, provisional)
  4 risks today  results or board meetings today for the shares the system follows (NSE event calendar)
The verdict uses 1 and, only as far as EXP-19 allows, 2. Nothing here is advice or certain, and nothing places an order.
Output: data/newsmood/today.json; tools/cloud.py keeps a dated copy in cloud/newsmood/<date>.json (the headline
archive later tests need). Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import json
import math
import os
import statistics
import time
import urllib.parse

import _boot  # noqa: F401
from ndt import gdelt as G
from ndt import net
from ndt.clock import now_ist
from ndt.util import DISCLAIMER, NDTError, ROOT, cache_path, data_path, read_json, write_json

OUT = data_path("newsmood", "today.json")
TONE_DIR = cache_path("gdelt")
QUERY = G.MARKET_QUERY                 # frozen for EXP-19: '(Sensex OR Nifty OR "stock market" OR "Dalal Street")
FIRST_YEAR = 2017                      #  sourcecountry:IN sourcelang:english'
DEV_END = "2022-12-31"
SURPRISE_DAYS = 20
BAD_SHARE = 0.20                       # the bottom fifth of days by tone = "a bad-news day"
PASS_T = 2.0
EXP19 = os.path.join(ROOT, "research", "newsmood", "exp19.json")     # committed: the cloud runs read it
EXP19B = os.path.join(ROOT, "research", "newsmood", "exp19b.json")   # the same test on the NIFTY 50 index (supersedes)


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


# ---- GDELT daily tone ---------------------------------------------------------------------------------------------

def tone_year(year, refresh=False, fetch=None):
    """{"YYYY-MM-DD" (UTC day): tone} for one year of the frozen query (GDELT timelinetone), cached; the current
    year is fetched again when the cache is older than 6 hours."""
    path = os.path.join(TONE_DIR, "tone-%d.json" % year)
    now = time.time()
    if os.path.exists(path) and not refresh and (year < datetime.date.today().year or now - os.path.getmtime(path) < 6 * 3600):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    end = min(datetime.datetime(year, 12, 31, 23, 59, 59), datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None))
    url = G.URL + "?" + urllib.parse.urlencode({"query": QUERY, "mode": "timelinetone", "format": "json",
                                                 "startdatetime": "%d0101000000" % year,
                                                 "enddatetime": end.strftime("%Y%m%d%H%M%S")})
    raw = (fetch or (lambda u: net.get(u, {"User-Agent": "Mozilla/5.0"}, retries=3, backoff=30.0)))(url)
    try:
        data = json.loads(raw)["timeline"][0]["data"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise NDTError("GDELT returned no tone timeline for %d" % year)
    out = {"%s-%s-%s" % (d["date"][:4], d["date"][4:6], d["date"][6:8]): float(d["value"]) for d in data}
    os.makedirs(TONE_DIR, exist_ok=True)
    write_json(path, out)
    return out


def tone_history(first=FIRST_YEAR, last=None, pause=30.0, fetch=None):
    last = last or datetime.date.today().year
    out = {}
    for y in range(first, last + 1):
        cached = os.path.exists(os.path.join(TONE_DIR, "tone-%d.json" % y))
        out.update(tone_year(y, fetch=fetch))
        if not cached and fetch is None and y < last:
            time.sleep(pause)                      # GDELT answers HTTP 429 when asked faster
    return out


# ---- EXP-19 -------------------------------------------------------------------------------------------------------

def ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2.0 + 1
        i = j + 1
    return r


def spearman(xs, ys):
    """(rho, t, n); t = rho * sqrt((n - 2) / (1 - rho^2))."""
    n = len(xs)
    if n < 10:
        return None, None, n
    rx, ry = ranks(xs), ranks(ys)
    mx, my = statistics.mean(rx), statistics.mean(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    sy = math.sqrt(sum((b - my) ** 2 for b in ry))
    rho = sxy / (sx * sy) if sx and sy else 0.0
    t = rho * math.sqrt((n - 2) / max(1 - rho * rho, 1e-12))
    return rho, t, n


def index_sessions():
    """[(date, open, close)] of the NIFTY 50 index from NSE's index closing files (2012 onward). NIFTYBEES's bhavcopy
    open is often the previous close or a premium print (2023+: +0.49% average gap, -0.45% open-to-close), so the
    index's own open, computed from its shares' opening trades, is the cleaner tradeable start (EXP-19b)."""
    from ndt import history as H
    out = []
    for d in H.stored_days("index"):
        n = (H.load_day("index", d).get("rows") or {}).get("Nifty 50")
        if n and n[0] and n[3]:
            out.append((d, float(n[0]), float(n[3])))
    return out


def build_index_rows(tone):
    """build_rows with the NIFTY 50 index's open and close in place of NIFTYBEES (EXP-19b); same signals."""
    days = sorted(tone)
    idx = {d: i for i, d in enumerate(days)}
    sess = index_sessions()
    rows = []
    for i, (d, o, c) in enumerate(sess):
        prev = (d - datetime.timedelta(days=1)).isoformat()
        if prev not in idx or o <= 0:
            continue
        j = idx[prev]
        window = [tone[days[x]] for x in range(max(0, j - SURPRISE_DAYS), j)]
        c5 = sess[i + 4][2] if i + 4 < len(sess) else None
        rows.append({"date": d.isoformat(), "tone": tone[prev],
                     "surprise": tone[prev] - statistics.mean(window) if len(window) >= 10 else None,
                     "r1": c / o - 1, "abs1": abs(c / o - 1), "r5": c5 / o - 1 if c5 else None, "i": i})
    return rows


def build_rows(tone, p):
    """One row per NSE session D: the tone of UTC day D-1 (complete by 05:30 IST on D, before the 09:15 open), its
    surprise (minus the trailing 20-UTC-day average), and NIFTYBEES' open-to-close return on D, |that|, and the
    open-to-close over D..D+4 (5 sessions)."""
    s = p.series["NIFTYBEES"]
    days = sorted(tone)
    idx = {d: i for i, d in enumerate(days)}
    rows = []
    for i, d in enumerate(p.dates):
        k = s.at(i)
        prev = (d - datetime.timedelta(days=1)).isoformat()
        if k is None or prev not in idx or s.o[k] <= 0:
            continue
        j = idx[prev]
        window = [tone[days[x]] for x in range(max(0, j - SURPRISE_DAYS), j)]
        k5 = s.at(i + 4) if i + 4 < len(p.dates) else None
        rows.append({"date": d.isoformat(), "tone": tone[prev],
                     "surprise": tone[prev] - statistics.mean(window) if len(window) >= 10 else None,
                     "r1": s.c[k] / s.o[k] - 1, "abs1": abs(s.c[k] / s.o[k] - 1),
                     "r5": s.c[k5] / s.o[k] - 1 if k5 is not None else None, "i": i})
    return rows


def one_test(rows, signal, outcome):
    rs = [r for r in rows if r.get(signal) is not None and r.get(outcome) is not None]
    if outcome == "r5":                                    # non-overlapping 5-session windows
        rs = rs[::5]
    out = {}
    for name, part in (("dev", [r for r in rs if r["date"] <= DEV_END]), ("held", [r for r in rs if r["date"] > DEV_END])):
        rho, t, n = spearman([r[signal] for r in part], [r[outcome] for r in part])
        cut = sorted(r[signal] for r in part)[int(BAD_SHARE * len(part))] if part else None
        bad = [r[outcome] for r in part if r[signal] <= cut] if part else []
        rest = [r[outcome] for r in part if r[signal] > cut] if part else []
        out[name] = {"n": n, "rho": rho, "t": t, "bad_days": len(bad),
                     "bad_mean": statistics.mean(bad) if bad else None,
                     "rest_mean": statistics.mean(rest) if rest else None,
                     "bad_down_share": sum(1 for v in bad if v < 0) / len(bad) if bad and outcome != "abs1" else None,
                     "rest_down_share": sum(1 for v in rest if v < 0) / len(rest) if rest and outcome != "abs1" else None}
    d, h = out["dev"], out["held"]
    if d["rho"] is None or h["rho"] is None:
        label = "not enough data"
    elif (d["rho"] > 0) == (h["rho"] > 0) and abs(h["t"]) >= PASS_T:
        label = "linked (same sign in both periods, held-out |t| >= %g)" % PASS_T
    elif (d["rho"] > 0) == (h["rho"] > 0):
        label = "weak (same sign, held-out |t| < %g)" % PASS_T
    else:
        label = "no link (the sign flipped)"
    return {"signal": signal, "outcome": outcome, "dev": d, "held": h, "label": label}


def run_test(tone, p, market="niftybees"):
    rows = build_index_rows(tone) if market == "nifty50" else build_rows(tone, p)
    tests = [one_test(rows, sig, outc) for sig in ("tone", "surprise") for outc in ("r1", "abs1", "r5")]
    direction = [t for t in tests if t["outcome"] in ("r1", "r5") and t["label"].startswith("linked")]
    risk = [t for t in tests if t["outcome"] == "abs1" and t["label"].startswith("linked")]
    return {"experiment": "EXP-19b" if market == "nifty50" else "EXP-19", "market": market,
            "run_ist": now_ist().strftime("%Y-%m-%d %H:%M"), "query": QUERY,
            "days": len(rows), "first": rows[0]["date"] if rows else None, "last": rows[-1]["date"] if rows else None,
            "tests": tests, "direction_signal": bool(direction), "risk_signal": bool(risk)}


# ---- the morning check --------------------------------------------------------------------------------------------

def trend_state():
    """The EXP-11 trend rule from tools/conditions.py (needs data/conditions/history.json)."""
    try:
        import conditions as CO
        r = CO.readout()["rules"][0]
        return {"state": "IN" if r["state"].startswith("IN") else "OUT" if r["state"].startswith("OUT") else None,
                "detail": r["detail"], "record": r["record"], "as_of": CO.readout()["as_of"]}
    except Exception as e:
        saved = read_json(os.path.join(ROOT, "cloud", "trend.json"), "saved trend rule", required=False)
        if saved and saved.get("state"):
            return dict(saved, detail=saved["detail"] + " (saved by the evening run of %s)" % saved.get("as_of"))
        return {"state": None, "detail": "trend rule not read (%s)" % str(e)[:120], "record": None, "as_of": None}


def headlines_now(hours=18, fetch_feeds=None):
    """This morning's market headlines from the publisher feeds, by theme, with the keyword tone."""
    import conditions as CO
    import news as N
    items, errors = (fetch_feeds or N.publisher_feeds)()
    cutoff = now_ist() - datetime.timedelta(hours=hours)
    seen, heads = set(), []
    for it in sorted(items, key=lambda x: x.get("time") or datetime.datetime.min, reverse=True):
        key = (it.get("title") or "").lower()
        if not key or key in seen or (it.get("time") and it["time"] < cutoff):
            continue
        seen.add(key)
        heads.append({"time": it["time"].strftime("%Y-%m-%d %H:%M") if it.get("time") else None,
                      "source": it.get("source"), "title": it["title"], "link": it.get("link"),
                      "themes": CO.categories(it["title"]), "tone": N.tone(it["title"])})
    themes = {}
    for h in heads:
        for c in h["themes"]:
            themes[c] = themes.get(c, 0) + 1
    good = sum(1 for h in heads if h["tone"] > 0)
    bad = sum(1 for h in heads if h["tone"] < 0)
    return {"count": len(heads), "good": good, "bad": bad, "themes": dict(sorted(themes.items(), key=lambda x: -x[1])),
            "headlines": heads[:40], "errors": errors}


def gdelt_now(fetch=None):
    """Yesterday's (UTC) GDELT tone and where it sits among the 250 days before it (one call for 260 days)."""
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    try:
        url = G.URL + "?" + urllib.parse.urlencode({"query": QUERY, "mode": "timelinetone", "format": "json",
                                                     "startdatetime": (now - datetime.timedelta(days=260)).strftime("%Y%m%d000000"),
                                                     "enddatetime": now.strftime("%Y%m%d%H%M%S")})
        raw = (fetch or (lambda u: net.get(u, {"User-Agent": "Mozilla/5.0"}, retries=2, backoff=20.0)))(url)
        data = json.loads(raw)["timeline"][0]["data"]
    except Exception as e:
        return {"error": "GDELT tone not read: %s" % str(e)[:120]}
    yday = (now.date() - datetime.timedelta(days=1)).strftime("%Y%m%d")
    pts = {d["date"][:8]: float(d["value"]) for d in data}
    if yday not in pts:
        return {"error": "GDELT has no tone for %s yet" % yday}
    past = [v for d, v in sorted(pts.items()) if d < yday][-250:]
    v = pts[yday]
    pct = sum(1 for x in past if x < v) / len(past) if past else None
    return {"day_utc": "%s-%s-%s" % (yday[:4], yday[4:6], yday[6:]), "tone": v, "percentile_250d": pct,
            "bad_news_day": pct is not None and pct <= BAD_SHARE}


def verdict(trend, mood, exp19, results_today):
    """(word, plain sentence). Led by the tested trend rule; the news mood moves it only as far as EXP-19 allows."""
    bad = (mood.get("gdelt") or {}).get("bad_news_day")
    news_tested = bool(exp19 and exp19.get("direction_signal"))
    if trend["state"] == "OUT":
        word, why = "WAIT", ("The market's trend rule is OUT (NIFTY below its 10-month average): the tested rule says "
                             "stay in cash and do not start new buys.")
    elif trend["state"] == "IN" and bad and news_tested:
        word, why = "CAUTION", ("The trend rule is IN, but yesterday's news was among the worst fifth of the past year, "
                                "and EXP-19 found bad-news days were followed by weaker markets.")
    elif trend["state"] == "IN":
        word, why = "OK TO CONSIDER", ("The market's trend rule is IN (NIFTY above its 10-month average): the tested "
                                       "rule allows investing. That is a monthly trend rule, not a promise for today.")
    else:
        word, why = "UNKNOWN", "The trend rule could not be read today: no basis for a call."
    if results_today:
        why += " Results are due today for %s: those shares can jump or fall sharply." % ", ".join(results_today[:6])
    if bad and not news_tested:
        if exp19 and exp19.get("risk_signal"):
            why += (" Yesterday's news was among the worst fifth of the past year: expect a bigger swing than usual "
                    "(on such days NIFTY moved about 30% more, EXP-19b), but not in a set direction.")
        else:
            why += " Yesterday's news was among the worst fifth of the past year (shown as context: %s)." % (
                "EXP-19 found no reliable link to the next day" if exp19 else "not tested yet")
    return word, why


def _part(errors, name, fn, fallback):
    """One input of the morning check. A source that fails is noted in errors and the check goes on without it."""
    try:
        return fn()
    except Exception as e:
        errors.append("%s: %s: %s" % (name, type(e).__name__, str(e)[:160]))
        return fallback


def problems(doc):
    """Every input the check went without: whole sources that failed, then single feeds, GDELT and NSE's calendar."""
    mood = doc.get("mood") or {}
    out = list(doc.get("errors") or [])
    out += [x for x in (mood.get("rss") or {}).get("errors") or [] if x != "offline"]
    g = (mood.get("gdelt") or {}).get("error")
    if g and g != "offline":
        out.append(g if g.startswith("GDELT") else "GDELT: %s" % g)
    return out


def today(network=None):
    if network is None:
        network = not os.environ.get("NDT_OFFLINE")         # offline tests: no feeds, GDELT, Yahoo or NSE calls
    from ndt import events as EV
    from ndt import market
    now = now_ist()
    errors = []
    exp19 = read_json(EXP19B, "EXP-19b result", required=False) or read_json(EXP19, "EXP-19 result", required=False)
    trend = _part(errors, "trend rule", trend_state, {"state": None, "detail": "trend rule not read", "record": None,
                                                       "as_of": None})
    offline = {"count": 0, "themes": {}, "headlines": [], "errors": ["offline"]}
    mood = {"rss": _part(errors, "headlines", headlines_now, dict(offline, errors=[])) if network else offline}
    mood["gdelt"] = _part(errors, "GDELT", gdelt_now, {}) if network else {"error": "offline"}
    cues = _part(errors, "global cues", market.global_cues, []) if network else []
    flows = _part(errors, "FII/DII flows", market.flows, []) if network else []
    followed = []
    try:
        import cloud as CL
        followed = CL.followed()
    except Exception:
        pass
    cal = _part(errors, "NSE event calendar", lambda: EV.calendar(now.date()), {"by_symbol": {}}) if network else {
        "by_symbol": {}}
    if network and cal.get("error"):
        errors.append(cal["error"])
    results_today = _part(errors, "results today", lambda: sorted(
        s for s in set(followed) if any(e["results"] for e in EV.due(cal, s, now.date(), 0))), [])
    word, why = verdict(trend, mood, exp19, results_today)
    doc = {"checked_ist": now.strftime("%Y-%m-%d %H:%M"), "verdict": word, "why": why, "trend": trend, "mood": mood,
           "global": cues, "flows": flows, "results_today": results_today, "errors": errors,
           "exp19": {"run": exp19.get("run_ist"), "direction_signal": exp19.get("direction_signal"),
                     "risk_signal": exp19.get("risk_signal"),
                     "labels": [(t["signal"], t["outcome"], t["label"]) for t in exp19.get("tests", [])]}
           if exp19 else None,
           "note": "A check from free sources, not advice. The trend rule is tested (EXP-11); the news mood is "
                   "shown with what EXP-19 found. Nothing here places an order."}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    write_json(OUT, doc)
    return doc


def plain(doc):
    L = ["Should I invest today? %s (checked %s IST)" % (doc["verdict"], doc["checked_ist"]), "  " + doc["why"]]
    g = doc["mood"].get("gdelt") or {}
    if g.get("tone") is not None:
        L.append("  News mood (GDELT, %s UTC): tone %+.2f, higher than %.0f%% of the past 250 days%s." % (
            g["day_utc"], g["tone"], 100 * (g.get("percentile_250d") or 0), " (a bad-news day)" if g.get("bad_news_day")
            else ""))
    r = doc["mood"].get("rss") or {}
    if g.get("error"):
        L.append("  News mood (GDELT): %s" % g["error"])
    if r.get("count"):
        L.append("  Headlines this morning: %d (%d good-sounding, %d bad-sounding); themes: %s." % (
            r["count"], r["good"], r["bad"], ", ".join("%s %d" % kv for kv in list(r["themes"].items())[:5]) or "none"))
    cues = ["%s %+.1f%%" % (c["name"], c["pct"]) for c in doc.get("global", []) if c.get("pct") is not None]
    if cues:
        L.append("  Overnight (Yahoo, free, can lag): " + ", ".join(cues))
    if [x for x in doc.get("errors") or [] if not x.startswith("GDELT")]:
        L.append("  Not read this time: " + "; ".join(doc["errors"]))
    L.append("  " + doc["note"])
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("today")
    sub.add_parser("history")
    t = sub.add_parser("test")
    t.add_argument("--market", choices=("niftybees", "nifty50"), default="niftybees",
                   help="nifty50 = EXP-19b: the NIFTY 50 index's own open and close")
    a = ap.parse_args()
    if a.cmd == "history":
        h = tone_history()
        _say("GDELT tone: %d days, %s .. %s" % (len(h), min(h), max(h)))
    elif a.cmd == "test":
        from ndt import history as H
        res = run_test(tone_history(), H.panel_cached(first=datetime.date(2002, 1, 1)) if a.market == "niftybees"
                       else None, a.market)
        out = EXP19B if a.market == "nifty50" else EXP19
        os.makedirs(os.path.dirname(out), exist_ok=True)
        write_json(out, res)
        _say("%s: %d sessions %s .. %s" % (res["experiment"], res["days"], res["first"], res["last"]))
        for t in res["tests"]:
            h = t["held"]
            _say("  %-8s -> %-4s %s | dev rho %+.3f t %+.1f | held rho %+.3f t %+.1f (n %d) | bad fifth %+.3f%% vs "
                 "rest %+.3f%%" % (t["signal"], t["outcome"], t["label"], t["dev"]["rho"] or 0, t["dev"]["t"] or 0,
                                   h["rho"] or 0, h["t"] or 0, h["n"], 100 * (h["bad_mean"] or 0),
                                   100 * (h["rest_mean"] or 0)))
    else:
        _say(plain(today()))
    _say(DISCLAIMER)
    return 0


if __name__ == "__main__":
    _boot.run(main)
