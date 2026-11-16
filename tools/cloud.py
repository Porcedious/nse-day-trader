#!/usr/bin/env python3
"""Cloud runner (nse-cloud): one command for every scheduled job, the same on GitHub Actions, the Mac, the master
agent's account or a Claude cloud routine. Each run pulls first, does its job, writes the plain status page and a line
in the shared run log, then commits ONLY its own files and pushes.

    python3 tools/cloud.py run open       # 09:20 IST: first forecasts of the day (EXP-18) + holdings check
    python3 tools/cloud.py run hourly     # 10:00-15:00 IST: forecasts + holdings check
    python3 tools/cloud.py run close      # after 15:20 IST: grade the day, rebuild LEARNING.md
    python3 tools/cloud.py run evening    # after ~19:00 IST: sync NSE files, rebuild the Under list for tomorrow
    python3 tools/cloud.py run auto       # pick by the IST clock (for a manual run from the GitHub app)
    python3 tools/cloud.py pull           # Mac: get the cloud's work (git pull, Under lists into data/ and the journal)
    python3 tools/cloud.py backup         # Mac: pack data/ and upload it to the private GitHub release data-snapshot
    python3 tools/cloud.py needs-data     # exit 0 when open holdings need the price history (used by the workflow)

Shared files in the repo (committed): cloud/STATUS.md (latest forecasts, holdings check and learning in plain words,
for reading on the phone), cloud/runs.md (one line per run, any runner), cloud/holdings.json (holdings, the one
copy), cloud/under100/<date>.json (each day's list), cloud/settings.json (the cap and budget the cloud uses when
there is no config.json), forward/ and LEARNING.md (EXP-18). data/ is never committed: the GitHub jobs keep it in
the Actions cache, seeded from the private release data-snapshot (history-nse.tar, data-rest.tar.gz).
Nothing here places an order or changes a rule. Exit code 0 on success, 1 on an error.
"""

import argparse
import contextlib
import datetime
import glob
import io
import json
import os
import shutil
import subprocess
import traceback

import _boot  # noqa: F401
from ndt import gitsync, journal
from ndt.clock import market_status, now_ist, session
from ndt.util import CONFIG, DISCLAIMER, NDTError, ROOT, data_path, inr, load_config, read_json, write_json

CLOUD = os.path.join(ROOT, "cloud")
STATUS = os.path.join(CLOUD, "STATUS.md")
HOURLY = os.path.join(CLOUD, "hourly.json")         # the latest holdings check, for the Mac dashboard after a pull
EVENTS = os.path.join(CLOUD, "events.json")         # results / board meetings due for the shares followed
EVENT_DAYS = 7
SOON_DAYS = 3                                        # the status page flags events within 3 days
SETTINGS = os.path.join(CLOUD, "settings.json")
UNDER = os.path.join(CLOUD, "under100")
LOCAL_UNDER = data_path("under100", "today.json")
ALLP = os.path.join(CLOUD, "allprices")                # each evening's any-price list (the 500 most traded)
DAILY = os.path.join(CLOUD, "daily")                   # one permanent report per market day + README.md index
MOOD = os.path.join(CLOUD, "newsmood")                 # the "should I invest today?" check: latest.json + <date>.json
MOVERS = os.path.join(CLOUD, "movers")                 # each evening's EXP-22 list: likely to move most tomorrow
TREND = os.path.join(CLOUD, "trend.json")              # the EXP-11 trend rule's state, saved by the evening run
LOCAL_ALLP = data_path("allprices", "today.json")
SNAP = "data-snapshot"
HISTORY_KINDS = "renames,ca,bhav,special,index"       # NSE only: the Under list and holdings need no BSE files


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def prepare():
    """Make a fresh checkout runnable: settings when there is no config.json, the latest Under list in data/."""
    if not os.path.exists(CONFIG) and os.path.exists(SETTINGS):
        base = read_json(os.path.join(ROOT, "config.example.json"), "example config")
        base.update(read_json(SETTINGS, "cloud settings"))
        write_json(CONFIG, base)
    for src, dst in ((os.path.join(UNDER, "today.json"), LOCAL_UNDER), (os.path.join(ALLP, "today.json"), LOCAL_ALLP)):
        if os.path.exists(src):
            a = (read_json(src, "cloud list") or {}).get("as_of") or ""
            b = (read_json(dst, "list", required=False) or {}).get("as_of") or ""
            if a > b:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(src, dst)


def open_holdings():
    return [h for h in journal.holdings(status="open")]


def quiet(fn, *a, **k):
    """Run a tool function, keeping its printout. -> (result or None, text, error or None)."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            return fn(*a, **k), buf.getvalue(), None
    except Exception as e:                                         # a failed step is reported, the run goes on
        return None, buf.getvalue(), "%s: %s" % (type(e).__name__, str(e)[:300])


def holdings_check():
    """tools/hourly.py when there are open holdings (it needs the price history), else a one-line note."""
    if not open_holdings():
        return None, "no open holdings in cloud/holdings.json"
    import hourly as HR
    plan, _, err = quiet(HR.run, True)
    if err:
        return None, "holdings check failed: %s" % err
    return plan, plan["headline"]


def events_doc(now, symbols):
    """Results and board meetings (NSE event calendar, ndt/events.py) due today .. 7 days for `symbols`."""
    from ndt import events as EV
    try:
        cal = EV.calendar(now.date())
    except Exception as e:                                         # warnings missing, and the page says so
        cal = {"by_symbol": {}, "error": "NSE event calendar not read: %s" % str(e)[:160]}
    by = {s: EV.due(cal, s, now.date(), EVENT_DAYS) for s in sorted(set(symbols))}
    return {"today": now.date().isoformat(), "fetched_ist": cal.get("fetched_ist"), "error": cal.get("error"),
            "source": "NSE corporate event calendar", "by_symbol": {s: e for s, e in by.items() if e}}


def followed(forecast=None, under=None, allp=None):
    """Every share a run looks at: the forecast shares, open holdings, the latest Under list and All-prices list."""
    syms = [p["symbol"] for p in (forecast or {}).get("predictions", [])]
    syms += [h["symbol"] for h in open_holdings()]
    u = under or read_json(os.path.join(UNDER, "today.json"), "cloud under list", required=False) or {}
    a = allp or read_json(os.path.join(ALLP, "today.json"), "cloud all-prices list", required=False) or {}
    return syms + [r["symbol"] for r in u.get("picks", []) + a.get("picks", [])]


def event_tag(events, sym, today):
    """' [!] Results due TODAY' style tag for the status page, or ''."""
    for e in ((events or {}).get("by_symbol") or {}).get(sym) or []:
        n = (datetime.date.fromisoformat(e["date"]) - today).days
        if 0 <= n <= SOON_DAYS:
            what = "Results" if e["results"] else "Board meeting"
            when = "TODAY" if n == 0 else "tomorrow" if n == 1 else datetime.date.fromisoformat(e["date"]).strftime(
                "%a %d %b")
            return " **[!] %s due %s** (NSE calendar: prices can jump or fall sharply)" % (what, when)
    return ""


def morning_check(now):
    """tools/newsmood.py today: the invest-today check. Keeps cloud/newsmood/latest.json, and the day's FIRST check
    as cloud/newsmood/<date>.json (the forward record for EXP-19), made before the close only.
    -> (doc or None, paths, a note for the run log naming any input it went without)."""
    import newsmood as NM
    doc, _, err = quiet(NM.today)
    if not doc:
        return None, [], "invest-today check failed: %s" % (err or "no result")
    os.makedirs(MOOD, exist_ok=True)
    write_json(os.path.join(MOOD, "latest.json"), doc)
    paths = [os.path.join(MOOD, "latest.json")]
    first = os.path.join(MOOD, "%s.json" % now.date().isoformat())
    if session(now.date()) and now.time() < datetime.time(15, 30) and not os.path.exists(first):
        write_json(first, doc)
        paths.append(first)
    missed = NM.problems(doc)
    note = "invest-today check: %s" % doc["verdict"]
    if missed:
        note += "; not read: " + "; ".join(missed)
    return doc, paths, note[:600]


def check_md(check):
    """The top of the status page: the verdict, then the news and global cues behind it."""
    if not check:
        return []
    L = ["## Should I invest today? %s" % check["verdict"], "", "%s (checked %s IST)" % (check["why"], check["checked_ist"]), ""]
    g = (check.get("mood") or {}).get("gdelt") or {}
    if g.get("tone") is not None:
        L.append("- News mood (GDELT, %s): tone %+.2f, better than %.0f%% of the past 250 days%s." % (
            g["day_utc"], g["tone"], 100 * (g.get("percentile_250d") or 0),
            " **(a bad-news day)**" if g.get("bad_news_day") else ""))
    r = (check.get("mood") or {}).get("rss") or {}
    if r.get("count"):
        L.append("- This morning's headlines: %d (%d good-sounding, %d bad-sounding); themes: %s." % (
            r["count"], r["good"], r["bad"], ", ".join("%s %d" % kv for kv in list(r["themes"].items())[:5]) or "none"))
    cues = ["%s %+.1f%%" % (c["name"], c["pct"]) for c in check.get("global", []) if c.get("pct") is not None]
    if cues:
        L.append("- Overnight: " + ", ".join(cues) + ".")
    e = check.get("exp19") or {}
    L.append("- News tested (EXP-19): %s." % ("not run yet" if not e else "bad-news days were followed by weaker "
                                               "markets" if e.get("direction_signal") else "no reliable link to the "
                                               "next day found" + (" (but bigger swings)" if e.get("risk_signal") else "")))
    return L + ["", "Not advice: the trend rule is tested (EXP-11), the news part only as far as EXP-19 says.", ""]


def status_md(kind, now, forecast=None, plan=None, learning=None, under=None, notes=(), events=None, allp=None,
              check=None):
    import live as L
    L_ = ["# Latest status", "",
          "Updated %s IST by %s (%s run). Measurements and rule checks under test, not tips; nothing here places an "
          "order." % (now.strftime("%Y-%m-%d %H:%M"), gitsync.runner(), kind), ""]
    L_ += check_md(check)
    if events and events.get("error"):
        L_ += ["Results calendar not read this run (%s): no results warnings below." % events["error"], ""]
    if forecast:
        L_ += ["## Forecasts sealed at %s IST (for the price at 15:15)" % forecast["made_ist"][11:16], ""]
        for p in forecast["predictions"]:
            L_.append("- **%s** %s (%+.1f%% since 09:15): %s chance above now at 15:15, likely %s to %s%s.%s" % (
                p["symbol"], inr(p["price"]), 100 * p["move_so_far"], L.pct(p["p"]["history"], 0),
                inr(p["band50"][0]), inr(p["band50"][1]),
                "; Rs 5,000 bought now makes money after charges in %s of past days (needs %s)" % (
                    L.pct(p["p_profit"], 0), inr(p["breakeven"])) if p.get("p_profit") is not None else "",
                event_tag(events, p["symbol"], now.date())))
        L_.append("")
    if plan:
        L_ += ["## Your holdings this hour", "", plan["headline"], ""]
        for x in plan["items"]:
            L_.append("- %s **%s: %s**. %s" % ({1: "[!]", 2: "[i]", 3: "[ ]"}[x["priority"]], x["symbol"], x["action"],
                                               x["why"]))
        L_.append("")
    if under:
        L_ += ["## Under Rs %g list for the next session (close of %s; research on paper, not buys)" % (
            under["cap"], under["as_of"]), ""]
        for n, r in enumerate(under["picks"][:10], 1):
            warn = [w for w in r.get("plain_risks", []) if "NSE event calendar" in w]
            L_.append("%d. **%s** %s: %s%s" % (n, r["symbol"], inr(r["close"]), (r.get("plain_why") or [""])[0],
                                               " **[!] %s**" % warn[0] if warn else ""))
        L_.append("")
    if allp:
        L_ += ["## All prices: the 500 most traded shares, any price (close of %s; research on paper, not buys)" %
               allp["as_of"], ""]
        for n, r in enumerate(allp["picks"][:10], 1):
            warn = [w for w in r.get("plain_risks", []) if "NSE event calendar" in w]
            head = (r.get("news") or [{}])[0].get("title")
            L_.append("%d. **%s** %s: %s%s%s" % (n, r["symbol"], inr(r["close"]), (r.get("plain_why") or [""])[0],
                                                 " **[!] %s**" % warn[0] if warn else "",
                                                 " Latest news: %s" % head if head else ""))
        L_.append("")
    if learning is not None:
        L_ += ["## What the forecasts have learned", "", L.plain_learning(learning), "",
               "Full record: [LEARNING.md](../LEARNING.md). Every run: [runs.md](runs.md).", ""]
    for n in notes:
        L_.append("- note: %s" % n)
    L_ += ["", DISCLAIMER, ""]
    with open(STATUS, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L_))
    return STATUS


HEADLINES = os.path.join(CLOUD, "headlines")


def archive_headlines(now, fetch_feeds=None):
    """cloud/headlines/<date>.json: the day's dated market headlines (title, source, time, themes, tone; no article
    text), kept so a later news test can use headlines collected AS THEY HAPPENED (no look-ahead). One file a day,
    never rewritten with fewer items (a re-run only adds titles not stored yet)."""
    import newsmood as NM
    snap = NM.headlines_now(hours=26, fetch_feeds=fetch_feeds)
    path = os.path.join(HEADLINES, "%s.json" % now.date().isoformat())
    have = read_json(path, "headline archive", required=False) or {"day": now.date().isoformat(), "headlines": []}
    seen = {h["title"].lower() for h in have["headlines"]}
    fresh = [h for h in snap.get("headlines", []) if h["title"].lower() not in seen]
    if not fresh and have["headlines"]:
        return []
    have["headlines"] += [{k: h.get(k) for k in ("time", "source", "title", "link", "themes", "tone")} for h in fresh]
    have["collected_ist"] = now.strftime("%Y-%m-%d %H:%M")
    os.makedirs(HEADLINES, exist_ok=True)
    write_json(path, have)
    return [path]


def run(kind, now=None):
    import live as L
    now = now or now_ist()
    os.makedirs(CLOUD, exist_ok=True)
    notes, paths = [], []
    if kind == "auto":
        t = now.time()
        kind = ("premarket" if t < datetime.time(9, 15) else "open" if t < datetime.time(10, 0) else
                "hourly" if t < datetime.time(15, 20) else "close" if t < datetime.time(19, 0) else "evening")
    pulled = gitsync.pull()
    prepare()
    st = market_status(now)
    learning = read_json(os.path.join(L.OUT, "learning.json"), "learning", required=False)
    if kind == "premarket":
        if not session(now.date()):
            result = "no session today: no invest-today check"
            _say(result)
            return {"kind": kind, "result": result, "git": []}
        check, cpaths, result = morning_check(now)
        paths += cpaths
        paths.append(status_md(kind, now, learning=learning, check=check))
    elif kind in ("open", "hourly"):
        check, cpaths, cnote = morning_check(now) if session(now.date()) else (None, [], None)
        paths += cpaths
        doc, msg = L.predict(now)
        plan, said = holdings_check() if st.get("open") else (None, "market closed: no holdings check")
        if doc:
            L.write_latest(doc)
            paths.append(os.path.join(L.day_dir(doc["day"]), "%s.json" % doc["made_ist"][11:16].replace(":", "")))
        if plan:
            write_json(HOURLY, plan)
            paths.append(HOURLY)
        result = "; ".join(x for x in (msg, said, cnote) if x)
        if not doc and not plan and "market not open" in msg:
            _say(result)
            return {"kind": kind, "result": result, "git": []}     # weekend or holiday: nothing to keep
        shown = doc
        if not shown and L.sealed_files(now.date()):                   # sealed earlier this hour by another runner
            with open(L.sealed_files(now.date())[-1], encoding="utf-8") as fh:
                shown = json.load(fh)
        events = events_doc(now, followed(shown))
        write_json(EVENTS, events)
        paths += [EVENTS, status_md(kind, now, forecast=shown, plan=plan, learning=learning, events=events,
                                    check=check)]
    elif kind == "close":
        done = L.grade(now)
        learning = L.learn()
        L.write_latest(s=learning)
        paths += [os.path.join(L.day_dir(g["day"]), "grade.json") for g in done]
        paths += [os.path.join(L.OUT, "learning.json"), L.LEARNING]
        result = "graded %d day(s): %s" % (len(done), ", ".join("%s %d forecasts" % (g["day"], len(g["rows"]))
                                                              for g in done) or "none due")
        if not done and not session(now.date()):
            _say(result)
            return {"kind": kind, "result": result, "git": []}
        paths.append(status_md(kind, now, learning=learning))
        paths += daily_log(learning)
    elif kind == "evening":
        if not session(now.date()):
            result = "no session today: nothing to refresh"
            _say(result)
            return {"kind": kind, "result": result, "git": []}
        import history as HT
        import under100 as U
        a = argparse.Namespace(only=HISTORY_KINDS, to=None, **{"from": None})
        _, text, err = quiet(HT.cmd_sync, a)
        last = ([x for x in text.splitlines() if x.startswith("bhav:")] or [""])[-1]
        if err:
            notes.append("history sync failed: %s" % err)
        from ndt import history as H
        days = H.stored_days("bhav")
        newest = days[-1].isoformat() if days else None
        if newest != now.date().isoformat():
            notes.append("NSE's file for %s is not stored yet (newest %s): the list stays on that close; the next "
                         "evening run catches up" % (now.date().isoformat(), newest))
        cfg_cap = float(load_config().get("funnel_max_price") or 150)
        lists = None
        try:
            from ndt import surveillance
            lists = surveillance.load()
        except NDTError as e:
            notes.append("NSE surveillance lists not read (%s): GSM/ASM not checked" % e)
        record = gitsync.runner() != "github-actions"          # the Mac's journal records; cloud lists come via pull
        doc, _, err = quiet(U.daily, cfg_cap, 5, 25000.0, record=record, lists=lists)
        if err:
            notes.append("Under list failed: %s" % err)
        if doc:
            os.makedirs(UNDER, exist_ok=True)
            for name in ("%s.json" % doc["as_of"], "today.json"):
                write_json(os.path.join(UNDER, name), doc)
                paths.append(os.path.join(UNDER, name))
        import conditions as CO
        import newsmood as NM
        _, _, err = quiet(CO.cmd_build, None)                       # NIFTY history for the trend rule (~25 s)
        if err:
            notes.append("trend history not rebuilt: %s" % err)
        trend = NM.trend_state()
        if trend.get("state"):
            write_json(TREND, trend)
            paths.append(TREND)
        allp, _, err = quiet(U.daily, None, 5, 25000.0, record=record, lists=lists)
        if err:
            notes.append("All-prices list failed: %s" % err)
        if allp:
            os.makedirs(ALLP, exist_ok=True)
            for name in ("%s.json" % allp["as_of"], "today.json"):
                write_json(os.path.join(ALLP, name), allp)
                paths.append(os.path.join(ALLP, name))
        import movers as MV
        mv, _, err = quiet(MV.build)
        if err:
            notes.append("Movers list failed: %s" % err)
        if mv:
            os.makedirs(MOVERS, exist_ok=True)
            for name in ("%s.json" % mv["as_of"], "today.json"):
                write_json(os.path.join(MOVERS, name), mv)
                paths.append(os.path.join(MOVERS, name))
        result = "sync: %s; Under list %s; All prices %s%s" % (
            last[:120], "as of %s (%d picks)" % (doc["as_of"], len(doc["picks"])) if doc else "not built",
            "as of %s (%d picks)" % (allp["as_of"], len(allp["picks"])) if allp else "not built",
            "; " + "; ".join(notes) if notes else "")
        events = events_doc(now, followed(under=doc, allp=allp))
        write_json(EVENTS, events)
        paths += [EVENTS, status_md(kind, now, under=doc, learning=learning, notes=notes, events=events, allp=allp)]
        paths += daily_log(learning)
    else:
        raise NDTError("unknown job %r (premarket, open, hourly, close, evening, auto)" % kind)
    if kind == "evening":
        try:                                                # WP1: the long intraday archive (Yahoo, finished sessions)
            import intraday as IT
            from ndt import intraday as IA
            added, inotes = IT.append(now=now)
            notes += ["intraday archive: %s" % n for n in inotes]
            paths += [IA.path(sym) for sym in IT.SYMBOLS if os.path.exists(IA.path(sym))]
        except Exception as e:
            notes.append("intraday archive not extended: %s" % str(e)[:160])
        try:                                                # WP5: a dated headline archive, collected as it happens
            paths += archive_headlines(now)
        except Exception as e:
            notes.append("headline archive not written: %s" % str(e)[:160])
    if kind in ("close", "evening"):
        try:
            import league as LG
            LG.run()
            paths += [LG.RESULT, LG.REPORT]
        except Exception as e:
            notes.append("profit league not rebuilt: %s" % str(e)[:160])
    if pulled.startswith("pull failed"):
        notes.append(pulled)
    try:
        import phonepage
        page = phonepage.build(now)                      # the Cloudflare phone page, only when its content changed
        if page:
            paths.append(page)
    except Exception as e:
        notes.append("phone page not rebuilt: %s" % str(e)[:120])
    paths.append(gitsync.log_run(kind, result, now))
    if os.path.exists(journal.HOLDINGS):
        paths.append(journal.HOLDINGS)                    # unchanged unless a step moved it (then it is shared)
    said = gitsync.commit(paths, "Cloud %s run %s IST (%s)" % (kind, now.strftime("%Y-%m-%d %H:%M"), gitsync.runner()))
    _say(result)
    for x in said:
        _say("git:", x)
    return {"kind": kind, "result": result, "git": said}


def _calls(rows, model):
    """(down calls, right, up calls, right) for one model's rows: a call is >= 55% or <= 45%."""
    dn = [r for r in rows if r["p"][model] <= 0.45]
    up = [r for r in rows if r["p"][model] >= 0.55]
    return len(dn), sum(1 - r["up"] for r in dn), len(up), sum(r["up"] for r in up)


def forecast_vs_actual(grade, first_only=True):
    """The day's forecasts against the 15:15 prices: one dict per forecast (the first run only by default), with
    the direction call ("up" at >= 55%, "down" at <= 45%, else none) and whether it came true."""
    out = []
    for r in (grade or {}).get("rows", []):
        if first_only and not r.get("first_run"):
            continue
        ch = r["p"]["history"]
        call = "up" if ch >= 0.55 else "down" if ch <= 0.45 else None
        out.append({"symbol": r["symbol"], "group": r["group"], "made": r["made"], "price": r["price"],
                    "median": r["median"], "band50": r["band50"], "band90": r["band90"], "chance": ch, "call": call,
                    "end": r["end"], "move": r["end"] / r["price"] - 1, "in50": r["in50"], "in90": r["in90"],
                    "right": None if call is None else (r["up"] == 1) == (call == "up")})
    return out


def _pct(x):
    return "-" if x is None else "%.0f%%" % (100 * x)


def day_report(day, entry, learning=None):
    """cloud/daily/<day>.md: everything about one market day in plain words, kept for good (rebuilt from the
    committed record whenever a later run adds to it, e.g. the market-reason note). -> path."""
    import live as L
    grade = read_json(os.path.join(L.day_dir(day), "grade.json"), "grade", required=False) or {}
    sealed = []
    for p in L.sealed_files(day):
        with open(p, encoding="utf-8") as fh:
            sealed.append(json.load(fh))
    ns = sorted(set(x["n"] for d in sealed for x in d["predictions"]))
    rows = grade.get("rows", [])
    wd = datetime.date.fromisoformat(day).strftime("%A %d %B %Y")
    R = ["# %s" % wd, "", "Measurements under test, not tips; nothing here placed an order. Written by "
         "`python3 tools/cloud.py` from the committed record (forward/%s, LEARNING.md, cloud/)." % day, ""]
    chk = read_json(os.path.join(MOOD, "%s.json" % day), "invest-today check", required=False)
    if chk:
        R += ["## Should I invest today? %s (checked %s IST)" % (chk["verdict"], chk["checked_ist"][11:]), "",
              chk["why"], ""]
    R += ["## The market", ""]
    for nb in entry.get("nifty", [])[:1]:
        R.append("- NIFTYBEES: %s at %s -> %s at 15:15 (%+.2f%%)." % (inr(nb["price"]), nb["made"], inr(nb["end"]),
                                                                      100 * (nb["end"] / nb["price"] - 1)))
    for n in entry.get("notes", []):
        R.append("- Why (dated report): %s%s" % (n["text"], " ([source](%s))" % n["source"] if n.get("source") else ""))
    if not entry.get("notes"):
        R.append("- Why: no market-reason note was written for this day.")
    R += ["- %s of the forecast prices ended higher by 15:15." % _pct(entry.get("share_up")), ""]
    R += ["## The forecasts", ""]
    if sealed:
        R.append("- %d sealed runs (%s IST), %d forecasts; each used the last %s trading days of 5-minute prices "
                 "(Yahoo keeps about 60)." % (len(sealed), ", ".join(d["made_ist"][11:16] for d in sealed),
                                              entry.get("forecasts", 0), "-".join(str(x) for x in (ns[0], ns[-1]))
                                              if ns and ns[0] != ns[-1] else (ns[0] if ns else "?")))
    b = entry.get("brier") or {}
    R.append("- Score (0.25 = a coin flip, lower is better): same time of day %.4f, same kind of morning %.4f." % (
        b.get("history", 0), b.get("same_morning", 0)))
    if rows:
        for m, name in (("history", "Same time of day"), ("same_morning", "Same kind of morning")):
            dn, dr, up, ur = _calls(rows, m)
            R.append("- %s: said DOWN %d times (right %d), said UP %d times (right %d)." % (name, dn, dr, up, ur))
    R.append("- Inside the ranges: middle half %s (should be about 50%%), 90%% range %s (should be about 90%%)." % (
        _pct(entry.get("in50")), _pct(entry.get("in90"))))
    for m in entry.get("misses", []):
        R.append("- Outside the 90%% range: %s from %s at %s to %s (range %s-%s)." % (
            m["symbol"], inr(m["price"]), m["made"], inr(m["end"]), inr(m["band90"][0]), inr(m["band90"][1])))
    fva = forecast_vs_actual(grade)
    if fva:
        calls = [x for x in fva if x["call"]]
        R += ["", "## What it predicted at the first run (%s) and where prices were at 15:15" % fva[0]["made"], "",
              "| Share | Price then | Predicted for 15:15 (likely range) | Chance higher | Actual 15:15 | In likely "
              "range | The call |", "|---|---|---|---|---|---|---|"]
        for x in fva:
            R.append("| %s | %s | %s (%s to %s) | %s | %s (%+.1f%%) | %s | %s |" % (
                x["symbol"], inr(x["price"]), inr(x["median"]), inr(x["band50"][0]), inr(x["band50"][1]),
                _pct(x["chance"]), inr(x["end"]), 100 * x["move"], "yes" if x["in50"] else
                "no (inside 90%)" if x["in90"] else "no, outside 90%",
                "no call" if not x["call"] else "said %s: %s" % (x["call"], "right" if x["right"] else "wrong")))
        R += ["", "- Direction calls: %d right of %d; inside the likely range: %d of %d (about half should be); inside "
              "the 90%% range: %d of %d." % (sum(1 for x in calls if x["right"]), len(calls),
                                              sum(1 for x in fva if x["in50"]), len(fva),
                                              sum(1 for x in fva if x["in90"]), len(fva))]
    ov = entry.get("open_run") or {}
    if ov.get("rows"):
        R += ["", "## Bought at the first run (%s), sold at 15:15, after charges (paper)" % ov.get("made"), "",
              "| Share | Group | Bought | 15:15 | Net |", "|---|---|---|---|---|"]
        for r in ov["rows"]:
            R.append("| %s | %s | %s x %s | %s | %s |" % (r["symbol"], r["group"], int(r["qty"]), inr(r["price"]),
                                                       inr(r["end"]), inr(r["net"], sign=True)))
        R.append("")
        for g, v in ov.get("by_group", {}).items():
            R.append("- %s: %d of %d made money, net %s." % (g, v["wins"], v["n"], inr(v["net"], sign=True)))
    for folder, title in ((UNDER, "Under Rs 150 list"), (ALLP, "All-prices list")):
        lst = read_json(os.path.join(folder, "%s.json" % day), "list", required=False)
        if lst:
            R += ["", "## %s built that evening (for the next session; research on paper, not buys)" % title, ""]
            for n, r in enumerate(lst["picks"][:10], 1):
                warn = [w for w in r.get("plain_risks", []) if "NSE event calendar" in w]
                R.append("%d. %s %s: %s%s" % (n, r["symbol"], inr(r["close"]), (r.get("plain_why") or [""])[0],
                                              " [!] %s" % warn[0] if warn else ""))
    if os.path.exists(gitsync.RUNS):
        with open(gitsync.RUNS, encoding="utf-8") as fh:
            runs = [x.strip() for x in fh if x.startswith("- %s " % day)]
        if runs:
            R += ["", "## Every run that day", ""] + runs
    R += ["", "Back to [all days](README.md).", ""]
    os.makedirs(DAILY, exist_ok=True)
    path = os.path.join(DAILY, "%s.md" % day)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(R))
    return path


def daily_log(learning=None):
    """Rewrite every day's report and the index (cloud/daily/README.md) from the record. -> paths written."""
    import live as L
    learning = learning or read_json(os.path.join(L.OUT, "learning.json"), "learning", required=False) or {}
    days = sorted(learning.get("days_log", []), key=lambda d: d["day"], reverse=True)
    paths = [day_report(d["day"], d, learning) for d in days]
    I = ["# Day by day", "", "One report per market day, newest first, kept for good. Scores: 0.25 is what a coin flip "
         "earns; lower is better. \"First-run buys\" = Under-list shares bought at the day's first forecast run and "
         "sold at 15:15, after charges (paper).", "",
         "| Day | Ended higher | Same time of day | Same kind of morning | Inside 90% range | First-run Under buys | "
         "Market |", "|---|---|---|---|---|---|---|"]
    for d in days:
        u = ((d.get("open_run") or {}).get("by_group") or {}).get("under")
        note = (d.get("notes") or [{}])[0].get("text", "")
        I.append("| [%s](%s.md) | %s | %.4f | %.4f | %s | %s | %s |" % (
            d["day"], d["day"], _pct(d.get("share_up")), d["brier"]["history"], d["brier"]["same_morning"],
            _pct(d.get("in90")), "%d of %d, %s" % (u["wins"], u["n"], inr(u["net"], sign=True)) if u else "-",
            (note[:90] + "...") if len(note) > 90 else note or "-"))
    I += ["", "Running totals: [LEARNING.md](../../LEARNING.md). Every run: [runs.md](../runs.md).", ""]
    os.makedirs(DAILY, exist_ok=True)
    index = os.path.join(DAILY, "README.md")
    with open(index, "w", encoding="utf-8") as fh:
        fh.write("\n".join(I))
    return paths + [index]


def pull():
    """Mac: fetch the cloud's work and fold it into the local data/ and journal."""
    _say(gitsync.pull())
    prepare()
    import under100 as U
    n = 0
    for folder, local_dir in ((UNDER, "under100"), (ALLP, "allprices")):
        for p in sorted(glob.glob(os.path.join(folder, "2*.json"))):
            doc = read_json(p, "cloud list")
            local = data_path(local_dir, os.path.basename(p))
            if not os.path.exists(local):
                write_json(local, doc)
            U.record_picks(doc)
            n += 1
    import live as L
    files = sorted(glob.glob(os.path.join(L.OUT, "2*", "[0-9][0-9][0-9][0-9].json")))
    learning = read_json(os.path.join(L.OUT, "learning.json"), "learning", required=False)
    if files:
        with open(files[-1], encoding="utf-8") as fh:
            L.write_latest(json.load(fh), learning)
    mood = read_json(os.path.join(MOOD, "latest.json"), "cloud invest-today check", required=False)
    local_mood = data_path("newsmood", "today.json")
    if mood and mood.get("checked_ist", "") > (read_json(local_mood, "check", required=False) or {}).get("checked_ist", ""):
        write_json(local_mood, mood)
    plan = read_json(HOURLY, "cloud hourly check", required=False)
    local = data_path("hourly", "latest.json")
    if plan and plan.get("checked_at", "") > (read_json(local, "hourly", required=False) or {}).get("checked_at", ""):
        write_json(local, plan)
    _say("Under lists from the cloud recorded for grading: %d day file(s); latest forecast for the dashboard: %s" % (
        n, os.path.relpath(files[-1], ROOT) if files else "none"))
    return 0


def backup():
    """Mac: pack data/ (no rebuildable pickles) and replace the assets of the private release data-snapshot."""
    tmp = os.path.join(data_path("cache"), "snapshot")
    os.makedirs(tmp, exist_ok=True)
    env = dict(os.environ, COPYFILE_DISABLE="1")
    jobs = [("history-nse.tar", ["-cf", None, "--exclude=.DS_Store", "data/history/bhav", "data/history/ca",
                                 "data/history/index", "data/history/status.json", "data/history/symbolchange.csv"]),
            ("history-bse.tar", ["-cf", None, "--exclude=.DS_Store", "data/history/bse",
                                 "data/history/bse-names.json"]),
            ("data-rest.tar.gz", ["-czf", None, "--exclude=.DS_Store", "--exclude=data/history",
                                  "--exclude=data/cache/snapshot", "data"])]
    for name, args in jobs:
        out = os.path.join(tmp, name)
        args[1] = out
        subprocess.run(["tar"] + args, cwd=ROOT, check=True, env=env)
        r = subprocess.run(["gh", "release", "upload", SNAP, out, "--clobber"], cwd=ROOT, capture_output=True,
                           text=True)
        _say("%s (%.0f MB): %s" % (name, os.path.getsize(out) / 1e6, "uploaded" if r.returncode == 0 else
                                   "upload failed: %s" % (r.stderr.strip()[-200:])))
        os.remove(out)
    _say("Data snapshot saved to the private release %s (restore: gh release download %s, then tar -xf each file in "
         "~/nse-day-trader)." % (SNAP, SNAP))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("job", choices=("premarket", "open", "hourly", "close", "evening", "auto"))
    sub.add_parser("pull")
    sub.add_parser("backup")
    sub.add_parser("needs-data")
    sub.add_parser("daily-log", help="rewrite cloud/daily/<day>.md for every graded day and the index")
    a = ap.parse_args()
    if a.cmd == "daily-log":
        for p in daily_log():
            _say("wrote", os.path.relpath(p, ROOT))
        return 0
    if a.cmd == "needs-data":
        return 0 if open_holdings() else 3
    if a.cmd == "pull":
        return pull()
    if a.cmd == "backup":
        return backup()
    try:
        run(a.job)
    except Exception:
        msg = traceback.format_exc().strip().splitlines()[-1]
        gitsync.commit([gitsync.log_run(a.job, "FAILED: %s" % msg)], "Cloud %s run failed" % a.job)
        raise
    _say(DISCLAIMER)
    return 0


if __name__ == "__main__":
    _boot.run(main)
