#!/usr/bin/env python3
"""Entry Timer (nse-entry): watches a setup bar by bar and says the moment to get in.
Long side only. It never places an order.

    python3 tools/entry.py check RELIANCE                  # opening-range breakout, 5-minute bars
    python3 tools/entry.py check RELIANCE --write          # also save data/entry.json
    python3 tools/entry.py check TCS --setup level --level 2545.50
    python3 tools/entry.py check INFY --interval 1m --min-volume-x 1.5
    python3 tools/entry.py watch RELIANCE --until 14:30    # one line per closed bar, stops on the trigger
    python3 tools/entry.py watchlist                       # every hit in data/watchlist.json

Setups:
  orb    opening-range breakout. The range is the high and low of the first
         --or-minutes (default 15: the 09:15, 09:20 and 09:25 five-minute bars).
         It triggers on the first COMPLETED bar after the range that CLOSES
         above the range high. A wick above the high is not a trigger.
  level  the first completed bar that closes above --level (e.g. a 20-day high).
  --min-volume-x X   the trigger bar also needs X times the average volume of
         the range bars. Yahoo's 09:15 bar has no volume, so with Yahoo data the
         average uses the range bars that have one, and says so.

A trigger's time is the trigger bar's CLOSE time (the 09:30 bar closes at
09:35) and its price is that close. A bar counts only once it has closed.
A LIVE check or watch (no --now, no --offline) stores NIFTY 50 and India VIX from
NSE with a trigger (res["market"], ndt/market.py) and prints them; a replay stores null.
A label, not a filter.
Statuses: triggered, waiting, expired (none by no_entries_after, default
14:30 IST), no-data. Data: Upstox candles with a token (live), else Yahoo
(free, can lag). config.json: no_entries_before (09:30), no_entries_after (14:30).
Exit codes: check 0 = triggered, else 1. watch 0 on a trigger. watchlist 0 if any triggered.
"""

import argparse
import datetime
import sys
import time

import _boot  # noqa: F401
from ndt import bars as B
from ndt import journal, market
from ndt.clock import clock12, hm, market_status, now_ist, parse_hhmm, parse_now, session
from ndt.instruments import lookup
from ndt.util import NDTError, data_path, load_config, r2, read_json, write_json

ENTRY = data_path("entry.json")
INTERVALS = {"1m": 60, "5m": 300}


def evaluate(day_doc, now, setup="orb", or_minutes=15, interval="5m", level=None, min_volume_x=None, cfg=None):
    """Pure: the setup's status at `now` from one session's closed bars."""
    cfg = cfg or {}
    step = INTERVALS[interval]
    if or_minutes <= 0 or (or_minutes * 60) % step:
        raise NDTError("--or-minutes must be a whole number of %s bars" % interval)
    if setup == "level" and level is None:
        raise NDTError("--setup level needs --level PRICE (e.g. a 20-day high)")
    n_or = or_minutes * 60 // step
    day = now.date()
    res = {"symbol": day_doc["symbol"], "setup": setup, "side": "buy", "date": day.isoformat(), "interval": interval,
           "or_minutes": or_minutes, "now": now.strftime("%Y-%m-%d %H:%M:%S"), "status": "waiting", "phase": "",
           "reason": "", "opening_range": None, "level": None, "trigger": None, "last": None,
           "forming": None, "min_volume_x": min_volume_x, "source": day_doc["source"],
           "prev_close": day_doc.get("prev_close"), "notes": list(day_doc.get("notes") or []), "_bars": []}
    dt = day_doc.get("data_time")
    res["data_time"] = dt.strftime("%Y-%m-%d %H:%M:%S") if dt else None
    s = session(day)
    if not s:
        st = market_status(now)
        res.update(status="no-data", phase="closed", reason="NSE is closed today (%s)" % st["reason"],
                   next_open=st.get("next_open"))
        return res
    if s["kind"] != "regular":
        res.update(status="no-data", phase="closed", reason="special session today (%s): not a 09:15 session"
                   % s["name"])
        return res
    open_dt = datetime.datetime.combine(day, s["open"])
    close_dt = datetime.datetime.combine(day, s["close"])
    before = datetime.datetime.combine(day, parse_hhmm(cfg.get("no_entries_before") or "09:30", "no_entries_before"))
    cutoff = datetime.datetime.combine(day, parse_hhmm(cfg.get("no_entries_after") or "14:30", "no_entries_after"))
    or_end = open_dt + datetime.timedelta(minutes=or_minutes)
    res.update(opens=hm(s["open"]), closes=hm(s["close"]), no_entries_before=hm(before.time()),
               no_entries_after=hm(cutoff.time()))
    bars = day_doc["bars"]
    res["_bars"] = bars
    res["bars_closed"] = len(bars)
    f = day_doc.get("forming")
    if f:
        res["forming"] = {"bar_start": hm(f["t"].time()), "closes": clock12(f["end"].time()), "price": r2(f["c"])}
    if now < open_dt:
        res.update(phase="pre-open", reason="NSE opens at 09:15%s" % (
            " and the %d-minute range is set at %s" % (or_minutes, hm(or_end.time())) if setup == "orb" else ""))
        return res
    or_bars = [b for b in bars if b["slot"] < n_or]
    vols = [b["v"] for b in or_bars if b.get("v")]
    avg_vol = (sum(vols) / float(len(vols))) if vols else None
    if or_bars:
        res["opening_range"] = {"high": r2(max(b["h"] for b in or_bars)), "low": r2(min(b["l"] for b in or_bars)),
                                "minutes": or_minutes, "bars": len(or_bars), "of": n_or,
                                "complete": now >= or_end and len(or_bars) == n_or,
                                "avg_volume": int(round(avg_vol)) if avg_vol else None,
                                "volume_bars": len(vols)}
        if min_volume_x and len(vols) < len(or_bars):
            res["notes"].append("range volume averaged over %d of %d bars (the data has no volume for the rest)"
                                % (len(vols), len(or_bars)))
    if setup == "orb":
        if now < or_end:
            res.update(phase="forming", reason="%d of %d range bars closed; the range is set at %s" % (
                len(or_bars), n_or, hm(or_end.time())))
            return res
        if len(or_bars) < n_or:
            res.update(status="no-data", phase="open", reason="the data has %d of the %d opening-range bars "
                       "(a missing bar: halt or no trades)" % (len(or_bars), n_or))
            return res
        lvl = max(b["h"] for b in or_bars)
    else:
        lvl = float(level)
    res["level"] = r2(lvl)
    first_slot = n_or if setup == "orb" else 0
    trig, thin = None, []
    for b in bars:
        if b["slot"] < first_slot or b["end"] < before or b["end"] > cutoff:
            continue
        if b["c"] > lvl:
            vx = (b["v"] / avg_vol) if (avg_vol and b.get("v") is not None) else None
            if min_volume_x and (vx is None or vx < min_volume_x):
                thin.append(b)
                continue
            trig = b
            break
    last = bars[-1] if bars else None
    if last:
        res["last"] = {"bar_start": hm(last["t"].time()), "close": r2(last["c"]),
                       "vs_level_pct": r2(100.0 * (last["c"] / lvl - 1))}
    if trig:
        vx = (trig["v"] / avg_vol) if (avg_vol and trig.get("v") is not None) else None
        res.update(status="triggered", phase="open" if now < close_dt else "after-close",
                   reason="the %s bar closed above %s" % (hm(trig["t"].time()),
                                                         "the range high" if setup == "orb" else "the level"))
        res["trigger"] = {"time": clock12(trig["end"].time()), "close_time": hm(trig["end"].time()),
                          "bar_start": hm(trig["t"].time()), "bar_index": trig["slot"], "price": r2(trig["c"]),
                          "volume": trig.get("v"), "volume_x": r2(vx), "pct_over": r2(100.0 * (trig["c"] / lvl - 1))}
        res["minutes_since"] = int((now - trig["end"]).total_seconds() // 60)
        return res
    if not bars:
        res.update(status="no-data", phase="open", reason="no closed bars for %s yet" % day.isoformat())
        return res
    what = "close above the range high %.2f" % lvl if setup == "orb" else "close above %.2f" % lvl
    if now >= cutoff:
        res.update(status="expired", phase="after-close" if now >= close_dt else "after-cutoff",
                   reason="no %s by %s, the last time for a new entry" % (what, hm(cutoff.time())))
        return res
    res["phase"] = "open"
    if last["c"] > lvl and last in thin:
        res["reason"] = "the %s bar closed above at %.2f but its volume is under %.2fx the range's" % (
            hm(last["t"].time()), last["c"], min_volume_x)
    elif last["c"] > lvl and last["end"] < before:
        res["reason"] = "the %s bar closed above at %.2f, but no entries before %s (config)" % (
            hm(last["t"].time()), last["c"], hm(before.time()))
    else:
        gap = lvl - last["c"]
        res["reason"] = "last close %.2f (%s bar), %.2f %s %s (%+.2f%%)" % (
            last["c"], hm(last["t"].time()), abs(gap), "under" if gap >= 0 else "over",
            "the range high %.2f" % lvl if setup == "orb" else "the level %.2f" % lvl, 100.0 * (last["c"] / lvl - 1))
    return res


def public(res):
    return {k: v for k, v in res.items() if not k.startswith("_")}


def entry_doc(res, now):
    t = res.get("trigger") or {}
    orr = res.get("opening_range")
    return {"created_by": "nse-entry", "symbol": res["symbol"], "setup": res["setup"], "side": "buy",
            "date": res["date"], "status": res["status"], "time": t.get("time"), "bar_start": t.get("bar_start"),
            "bar_index": t.get("bar_index"), "price": t.get("price"), "level": res.get("level"),
            "interval": res["interval"],
            "opening_range": {"high": orr["high"], "low": orr["low"], "minutes": orr["minutes"]} if orr else None,
            "source": res["source"], "checked_at": now.strftime("%Y-%m-%d %H:%M:%S IST"), "reason": res.get("reason")}


def describe(res):
    when = datetime.datetime.strptime(res["now"], "%Y-%m-%d %H:%M:%S")
    bars = "5-minute" if res["interval"] == "5m" else "1-minute"
    setup = ("opening-range breakout (%d-minute range)" % res["or_minutes"]) if res["setup"] == "orb" else \
        ("close above %.2f" % res["level"] if res["level"] is not None else "close above a level")
    src = {"upstox": "Upstox, live", "yahoo": "Yahoo, free, can lag"}.get(res["source"], res["source"])
    out = ["%s  %s %s IST  %s on %s bars (%s)" % (res["symbol"], when.strftime("%a %Y-%m-%d"), when.strftime("%H:%M"),
                                                   setup, bars, src)]
    orr = res.get("opening_range")
    if orr:
        out.append("Opening range 09:15-%s: high %.2f, low %.2f (%d of %d bars%s)." % (
            (datetime.datetime(2000, 1, 1, 9, 15) + datetime.timedelta(minutes=orr["minutes"])).strftime("%H:%M"),
            orr["high"], orr["low"], orr["bars"], orr["of"], "" if orr["complete"] else ", still forming"))
    t = res.get("trigger")
    if t:
        out.append("TRIGGERED %s at %.2f: the %s bar (bar %d) closed above %s %.2f (%+.2f%%%s)." % (
            t["time"], t["price"], t["bar_start"], t["bar_index"],
            "the range high" if res["setup"] == "orb" else "the level", res["level"], t["pct_over"],
            (", %.2fx the range's volume" % t["volume_x"]) if res.get("min_volume_x") and t.get("volume_x") else ""))
        step = INTERVALS[res["interval"]] // 60
        if res.get("minutes_since", 0) > step and res.get("last"):
            out.append("That was %d minutes ago; the last close is %.2f (%s bar). A late entry is a different trade: "
                       "the price, the stop distance and the odds have moved." % (
                           res["minutes_since"], res["last"]["close"], res["last"]["bar_start"]))
            out.append("Nothing was placed.")
        else:
            out.append("This is the moment to get in, if you take the trade. Nothing was placed.")
        out.append("Next: set the stop and target BEFORE you buy: nse-exit (tools/exit.py plan).")
    else:
        label = {"pre-open": "NOT OPEN YET", "forming": "RANGE FORMING", "closed": "MARKET CLOSED"}.get(
            res["phase"]) or res["status"].upper().replace("-", " ")
        out.append("%s  %s." % (label, res["reason"]))
        f = res.get("forming")
        if f and res["status"] == "waiting" and res["phase"] in ("open", "forming"):
            out.append("The %s bar is still forming (%.2f so far, closes %s); it does not count until it closes." % (
                f["bar_start"], f["price"], f["closes"]))
        if res["status"] == "expired":
            out.append("No entry on this setup today. Nothing was placed.")
        if res.get("next_open"):
            out.append("Next open: %s IST." % res["next_open"])
    for n in res.get("notes") or []:
        out.append("Note: %s." % n)
    return out


def _cfg(a):
    cfg = load_config()
    if a.side in ("sell", "short"):
        raise NDTError("this pack plans longs only: no short entries")
    if a.setup == "orb" and a.level is not None:
        raise NDTError("--level is for --setup level (an orb's level is its range high)")
    return cfg


def _opts(a, cfg, level=None):
    return {"setup": a.setup, "or_minutes": a.or_minutes, "interval": a.interval,
            "level": level if level is not None else a.level, "min_volume_x": a.min_volume_x, "cfg": cfg}


def _load(a, sym, now):
    lookup(sym)        # refuses BE/SME/ETF symbols with the reason
    return B.day_bars(sym, now.date(), a.interval, now=now, source=a.source, offline=a.offline)


def cmd_check(a):
    cfg = _cfg(a)
    sym = a.symbol.upper()
    now = parse_now(a.now)
    doc = _load(a, sym, now)
    if a.offline and not a.now and doc.get("data_time"):
        now = doc["data_time"]
    res = evaluate(doc, now, **_opts(a, cfg))
    if a.write:
        write_json(a.write, entry_doc(res, now))
    if res["status"] == "triggered":
        t = res["trigger"]
        res["market"] = market.for_run(a.now, a.offline)
        journal.record_suggestion("entry", sym, "%s triggered %s at %.2f (%s)" % (sym, t["time"], t["price"], a.setup),
                                  public(res), res["source"], "%s %s" % (res["date"], t["close_time"]))
    if a.json:
        import json
        print(json.dumps(public(res), indent=2, default=str))
    else:
        for line in describe(res):
            print(line)
        if res["status"] == "triggered":
            print(market.label(res["market"], replay=bool(a.now or a.offline)))
        if a.write:
            print("Wrote data/entry.json (status %s)." % res["status"])
    return 0 if res["status"] == "triggered" else 1


def cmd_watch(a):
    cfg = _cfg(a)
    sym = a.symbol.upper()
    lookup(sym)
    until = parse_hhmm(a.until, "--until") if a.until else None
    printed = -1
    errors = 0
    while True:
        now = now_ist()
        day = now.date()
        s = session(day)
        if not s or s["kind"] != "regular":
            print("%s: no regular NSE session today. Nothing to watch." % day.isoformat(), flush=True)
            return 1
        close_dt = datetime.datetime.combine(day, s["close"])
        first_close = datetime.datetime.combine(day, s["open"]) + datetime.timedelta(seconds=INTERVALS[a.interval])
        if now < first_close:
            wait = (first_close - now).total_seconds() + 3
            print("%s IST  not open yet / no bar closed: waiting %.0f s." % (now.strftime("%H:%M"), wait), flush=True)
            time.sleep(min(wait, 600))
            continue
        try:
            doc = B.day_bars(sym, day, a.interval, now=now, source=a.source)
            errors = 0
        except NDTError as e:
            errors += 1
            print("%s IST  could not read bars: %s" % (now.strftime("%H:%M:%S"), e), flush=True)
            if errors >= 5:
                print("Stopping after 5 failed reads in a row.")
                return 1
            time.sleep(a.every)
            continue
        res = evaluate(doc, now, **_opts(a, cfg))
        for b in res["_bars"]:
            if b["slot"] > printed:
                lvl = res.get("level")
                note = ("above %.2f" % lvl) if (lvl is not None and b["c"] > lvl) else \
                    ("%.2f under %.2f" % (lvl - b["c"], lvl) if lvl is not None else "range forming")
                print("%5s bar  closed %.2f  %s" % (hm(b["t"].time()), b["c"], note), flush=True)
                printed = b["slot"]
        if res["status"] == "triggered":
            for line in describe(res)[1:]:
                print(line, flush=True)
            res["market"] = market.context(True)
            print(market.label(res["market"]), flush=True)
            write_json(a.out, entry_doc(res, now))
            journal.record_suggestion("entry", sym, "%s triggered %s at %.2f" % (
                sym, res["trigger"]["time"], res["trigger"]["price"]), public(res), res["source"],
                "%s %s" % (res["date"], res["trigger"]["close_time"]))
            print("Wrote data/entry.json.", flush=True)
            return 0
        if res["status"] == "expired" or now >= close_dt:
            print("EXPIRED  %s." % (res["reason"] or "the market closed without a trigger"), flush=True)
            return 1
        if until and now.time() >= until:
            print("Stopped at --until %s without a trigger. %s." % (until.strftime("%H:%M"), res["reason"]), flush=True)
            return 1
        step = INTERVALS[a.interval]
        nxt = datetime.datetime.combine(day, s["open"]) + datetime.timedelta(
            seconds=((int((now - datetime.datetime.combine(day, s["open"])).total_seconds()) // step) + 1) * step + 4)
        time.sleep(max(1, min(a.every if res["source"] != "upstox" else 600, (nxt - now_ist()).total_seconds())))


def cmd_watchlist(a):
    cfg = _cfg(a)
    doc = read_json(a.watchlist, "watchlist (run nse-scanner first)")
    hits = [h for h in (doc.get("hits") or []) if isinstance(h, dict) and h.get("symbol")]
    if not hits:
        raise NDTError("no hits in the watchlist: the scanner found nothing to watch")
    now = parse_now(a.now)
    rows = []
    for h in hits[:a.limit]:
        sym = str(h["symbol"]).upper()
        lvl = a.level if a.level is not None else (h.get("high20") if a.setup == "level" else None)
        try:
            d = _load(a, sym, now)
            rows.append((sym, evaluate(d, now, **_opts(a, cfg, lvl)), None))
        except NDTError as e:
            rows.append((sym, None, str(e)))
    print("%-12s  %-9s  %-8s  %-9s  %-9s  %-9s  %s" % ("SYMBOL", "STATUS", "TIME", "PRICE", "LEVEL", "LAST", "VS LEVEL"))
    for s, r, e in rows:
        if e:
            print("%-12s  error: %s" % (s, e))
            continue
        t = r.get("trigger") or {}
        last = r.get("last") or {}
        st = "triggered" if r["status"] == "triggered" else {"pre-open": "not open", "forming": "forming",
                                                              "closed": "closed"}.get(r["phase"], r["status"])
        print("%-12s  %-9s  %-8s  %-9s  %-9s  %-9s  %s" % (
            s, st[:9], t.get("time") or "-", ("%.2f" % t["price"]) if t else "-",
            ("%.2f" % r["level"]) if r.get("level") is not None else "-",
            ("%.2f" % last["close"]) if last else "-",
            ("%+.2f%%" % last["vs_level_pct"]) if last.get("vs_level_pct") is not None else "-"))
    n = sum(1 for _, r, _ in rows if r and r["status"] == "triggered")
    print("%d of %d triggered. Pick one: entry.py check <SYMBOL> --write, then nse-exit. Nothing was placed." % (n, len(rows)))
    return 0 if n else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("--setup", choices=["orb", "level"], default="orb")
        p.add_argument("--or-minutes", type=int, default=15)
        p.add_argument("--interval", choices=["5m", "1m"], default="5m")
        p.add_argument("--level", type=float)
        p.add_argument("--min-volume-x", type=float)
        p.add_argument("--side", default="buy", choices=["buy", "long", "sell", "short"])
        p.add_argument("--source", default="auto", choices=["auto", "upstox", "yahoo"])
        p.add_argument("--now", help='pretend it is this IST time, e.g. "2026-10-23 10:15"')
        p.add_argument("--offline", metavar="PATH", help="saved chart JSON or a folder of <SYMBOL>.json")

    p = sub.add_parser("check")
    p.add_argument("symbol")
    common(p)
    p.add_argument("--write", nargs="?", const=ENTRY, metavar="PATH")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("watch")
    p.add_argument("symbol")
    common(p)
    p.add_argument("--every", type=float, default=30)
    p.add_argument("--until")
    p.add_argument("--out", default=ENTRY)
    p = sub.add_parser("watchlist")
    common(p)
    p.add_argument("--watchlist", default=data_path("watchlist.json"))
    p.add_argument("--limit", type=int, default=50)
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    return {"check": cmd_check, "watch": cmd_watch, "watchlist": cmd_watchlist}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
