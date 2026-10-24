#!/usr/bin/env python3
"""Chart Scanner (nse-scanner): scan every NSE stock for setups.

    python3 tools/scan.py universe                    # rebuild data/universe.json (NSE series EQ)
    python3 tools/scan.py daily                       # before the open: daily setups -> data/watchlist.json
    python3 tools/scan.py daily --symbols RELIANCE,TCS,INFY
    python3 tools/scan.py orb                         # after 09:35 IST: opening-range breakouts so far
    python3 tools/scan.py orb --at 10:00              # cut the clock at 10:00 IST (today)

universe  NSE series EQ stocks (intraday allowed), from Upstox's instrument list
          joined with NSE's equity list (ETFs left out). See ndt/instruments.py.

daily     Daily CLOSES for every stock (Yahoo spark: 20 stocks a request, 3 months
          of daily bars). Liquidity: last price >= --min-price (Rs 50) and the last
          session's turnover (price x volume) >= --min-turnover-cr (Rs 10 crore).
          Setups, on closes only:
            breakout_20d     the last close is above every close of the 20 before it
            bull_flag        up more than 10% over the 10 sessions before the last 5,
                             then the last 5 closes inside a 5% range
            reclaim_ma20     closed under the 20-day average, then closed above it
            oversold         RSI 14 (Wilder) under 30
            oversold_bounce  RSI 14 was under 30 yesterday and today closed up
          Today's daily bar is left out until the session has closed (15:30 IST).

orb       Opening-range breakouts on 5-minute bars. The range is the first
          --or-minutes (15: the 09:15, 09:20 and 09:25 bars). Stage 1: closes of
          today's 5-minute bars for every stock (Yahoo spark, can lag). A stock is
          a candidate only if a completed bar after the range closed at or above
          the highest close of the range (necessary for a breakout). Stage 2: each
          candidate's real highs and lows (Upstox candles with a token, else Yahoo):
          range high = highest high of the range bars, a hit = the first completed
          bar to CLOSE above it, at that bar's close time. Stage 2 checks at most
          --max-confirm (200) candidates, the most traded first, and says so.
          A chart is usable only if every 5-minute bar from 09:15 to the cutoff is
          there (a missing bar means a halt or no trades).

Surveillance (daily and orb, ndt/surveillance.py): stocks on NSE's GSM list or not
in series EQ in today's sec_list.csv are left out before the scan, and counted;
ASM stocks stay in, flagged with their stage (left out too with config
"asm_policy": "block"). A list that is not from today is named in a note.

Market context (ndt/market.py): NIFTY 50 and India VIX from NSE, stored with every hit
of a LIVE scan (hit["market"]) and printed; null for --now/--at replays. A label only.

A scan is a list of charts that match a rule, not a list of stocks to buy.
Exit code 0 when something matched, 1 when nothing did or the scan could not run.
"""

import argparse
import datetime
import os
import re
import sys
import time

import _boot  # noqa: F401
from ndt import bars as B
from ndt import journal, market, surveillance, yahoo
from ndt.clock import OPEN, clock12, market_status, now_ist, parse_hhmm, parse_now, session
from ndt.instruments import build_universe, universe
from ndt.util import DISCLAIMER, NDTError, data_path, inr, load_config, read_json, write_json

WATCHLIST = data_path("watchlist.json")
NOTE = "A scan is a list of charts that match a rule, not a list of stocks to buy."
SETUPS = [("breakout_20d", "20-day closing high"), ("bull_flag", "bull flag"),
          ("reclaim_ma20", "reclaimed the 20-day average"), ("oversold", "oversold (RSI under 30)"),
          ("oversold_bounce", "oversold bounce")]
LABEL = dict(SETUPS)
MIN_DAILY_BARS = 30
BAR_MIN = 5


def rsi(closes, n=14):
    """Wilder's RSI on closes."""
    if len(closes) < n + 1:
        return None
    g = [max(0.0, closes[i] - closes[i - 1]) for i in range(1, len(closes))]
    lo = [max(0.0, closes[i - 1] - closes[i]) for i in range(1, len(closes))]
    ag, al = sum(g[:n]) / n, sum(lo[:n]) / n
    for i in range(n, len(g)):
        ag = (ag * (n - 1) + g[i]) / n
        al = (al * (n - 1) + lo[i]) / n
    return 100 - 100 / (1 + ag / al) if al else 100.0


def find_setups(c):
    last = c[-1]
    hi20 = max(c[-21:-1])
    ma20 = sum(c[-20:]) / 20.0
    ma20_prev = sum(c[-21:-1]) / 20.0
    run = c[-6] / c[-16] - 1
    rng5 = (max(c[-5:]) - min(c[-5:])) / last
    r, r_prev = rsi(c), rsi(c[:-1])
    tags = []
    if last > hi20:
        tags.append("breakout_20d")
    if run > 0.10 and rng5 < 0.05:
        tags.append("bull_flag")
    if c[-2] < ma20_prev and last > ma20:
        tags.append("reclaim_ma20")
    if r is not None and r < 30:
        tags.append("oversold")
    if r_prev is not None and r_prev < 30 and last > c[-2]:
        tags.append("oversold_bounce")
    return tags, {"rsi": r, "high20": hi20, "ma20": ma20, "run_pct": run * 100, "range5_pct": rng5 * 100}


def daily_closes(s, now):
    """[(date, close)] of COMPLETE daily bars: today's bar only once the session has closed."""
    today = now.date()
    sess = session(today)
    today_done = sess is None or now.time() >= sess["close"]
    out = {}
    for b in s["bars"]:
        d = b["t"].date()
        if d > today or (d == today and not today_done):
            continue
        out[d] = b["c"]
    return sorted(out.items())


def scan_daily(data, symbols, now, min_price, min_turnover):
    hits, dates = [], {}
    counts = {"requested": len(symbols), "fetched": 0, "illiquid": 0, "short": 0, "scanned": 0}
    for sym in symbols:
        s = data.get(sym)
        if not s:
            continue
        counts["fetched"] += 1
        bars = daily_closes(s, now)
        price = s.get("price") or (bars[-1][1] if bars else None)
        vol = s.get("volume")
        turnover = (price or 0) * (vol or 0)
        if price is None or price < min_price or turnover < min_turnover:
            counts["illiquid"] += 1
            continue
        if len(bars) < MIN_DAILY_BARS:
            counts["short"] += 1
            continue
        counts["scanned"] += 1
        d_last = bars[-1][0]
        dates[d_last] = dates.get(d_last, 0) + 1
        closes = [c for _, c in bars]
        tags, nums = find_setups(closes)
        if tags:
            hits.append({"symbol": sym, "setups": tags, "price": round(closes[-1], 2),
                         "close_date": d_last.isoformat(), "rsi": round(nums["rsi"], 1) if nums["rsi"] else None,
                         "high20": round(nums["high20"], 2), "turnover_cr": round(turnover / 1e7, 2),
                         "volume": int(vol) if vol else None})
    hits.sort(key=lambda h: (-(h["turnover_cr"] or 0), h["symbol"]))
    last_date = max(dates, key=lambda d: (dates[d], d)) if dates else None
    counts["hits"] = len(hits)
    return hits, counts, last_date


def slot_time(day, k):
    return datetime.datetime.combine(day, OPEN) + datetime.timedelta(minutes=BAR_MIN * k)


def usable(bars, day, cutoff, n_range, yahoo_data=True):
    """Every slot from 09:15 to the cutoff is there, and at least the whole range."""
    want = int((cutoff - slot_time(day, 0)).total_seconds() // (BAR_MIN * 60))
    s = session(day)
    if s:
        want = min(want, int((datetime.datetime.combine(day, s["close"]) - slot_time(day, 0)).total_seconds()
                             // (BAR_MIN * 60)))
        if yahoo_data:
            want = min(want, 72)     # Yahoo bars stop at 15:10 (see ndt/yahoo.py)
    if want < n_range + 1 or len(bars) != want:
        return False
    return all(b["slot"] == k for k, b in enumerate(bars))


def orb_candidate(bars, n_range):
    top = max(b["c"] for b in bars[:n_range])
    return any(b["c"] >= top for b in bars[n_range:])


def orb_hit(bars, n_range):
    rng = bars[:n_range]
    oh = max(b["h"] for b in rng)
    ol = min(b["l"] for b in rng)
    for k in range(n_range, len(bars)):
        b = bars[k]
        if b["c"] > oh:
            return {"price": round(b["c"], 2), "at": clock12(b["end"].time()), "bar_start": b["t"].strftime("%H:%M"),
                    "bar_index": k, "or_high": round(oh, 2), "or_low": round(ol, 2),
                    "pct_over": round((b["c"] / oh - 1) * 100, 2), "_t": b["end"]}
    return None


def orb_window(now, at, or_minutes, until):
    day = now.date()
    if or_minutes < BAR_MIN or or_minutes % BAR_MIN or or_minutes > 60:
        raise NDTError("--or-minutes wants a multiple of 5 from 5 to 60 (15 is the classic)")
    s = session(day)
    if not s:
        st = market_status(now)
        raise NDTError("No NSE session today (%s): run orb on a trading day after the opening range. Next "
                       "open %s IST." % (st["reason"], st.get("next_open", "unknown")))
    if s["kind"] != "regular":
        raise NDTError("today is a special session (%s, %s-%s): the opening-range scan needs a regular "
                       "09:15 session" % (s["name"], s["open"].strftime("%H:%M"), s["close"].strftime("%H:%M")))
    range_end = slot_time(day, or_minutes // BAR_MIN)
    first_close = range_end + datetime.timedelta(minutes=BAR_MIN)
    close_dt = datetime.datetime.combine(day, s["close"])
    cutoff = datetime.datetime.combine(day, at) if at else now.replace(second=0, microsecond=0)
    if at and cutoff > now + datetime.timedelta(seconds=59):
        raise NDTError("--at %s is later than now (%s IST)" % (at.strftime("%H:%M"), now.strftime("%H:%M")))
    if cutoff >= close_dt:
        cutoff = close_dt
    if cutoff < first_close:
        raise NDTError("It is %s IST: the %d-minute opening range runs 09:15 to %s and the first bar after it "
                       "closes at %s. Run orb again after %s."
                       % (cutoff.strftime("%H:%M"), or_minutes, range_end.strftime("%H:%M"),
                          first_close.strftime("%H:%M"), first_close.strftime("%H:%M")))
    if until and cutoff.time() > until:
        raise NDTError("It is %s IST, after %s (no_entries_after): a breakout found now is already past your "
                       "entry window. Replay the morning with --at 10:00." % (cutoff.strftime("%H:%M"),
                                                                              until.strftime("%H:%M")))
    return day, cutoff


def read_symbols(a):
    if a.symbols:
        syms = [s for s in re.split(r"[,\s]+", a.symbols.upper()) if s]
    elif a.watchlist:
        doc = read_json(a.watchlist, "watchlist")
        syms = [str(h.get("symbol")).upper() for h in doc.get("hits", []) if h.get("symbol")]
    else:
        syms = sorted(universe())
    out = []
    for s in syms:
        s = s[:-3] if s.endswith(".NS") else s
        if s not in out:
            out.append(s)
    if a.limit:
        out = out[:a.limit]
    if not out:
        raise NDTError("no symbols to scan")
    return out


def surveillance_gate(symbols, cfg, today, lists=None):
    """Leave out GSM stocks and stocks not in series EQ today (and ASM ones under asm_policy
    block). -> (kept, left_out {reason: [symbols]}, asm {symbol: text}, warnings, list dates)."""
    lists = lists if lists is not None else surveillance.load()
    policy = surveillance.asm_policy(cfg)
    kept, left, asm = [], {}, {}
    for s in symbols:
        st = surveillance.status(s, lists, policy)
        if st["blocks"]:
            why = "GSM" if st["gsm"] else ("ASM (asm_policy block)" if not any(
                b.startswith("series:") for b in st["blocks"]) else "not series EQ today")
            left.setdefault(why, []).append(s)
            continue
        if st["asm"]:
            asm[s] = surveillance.asm_text(st["asm"])
        kept.append(s)
    return kept, left, asm, surveillance.freshness_warnings(lists, today), lists.get("meta") or {}


def gate_lines(left, warns):
    out = []
    n = sum(len(v) for v in left.values())
    if n:
        out.append("Left out %d stock%s before the scan (NSE lists): %s." % (
            n, "" if n == 1 else "s", ", ".join("%d %s" % (len(v), k) for k, v in sorted(left.items()))))
    out += ["Note: %s." % w for w in warns]
    return out


def fetch_spark(symbols, rng, interval, quiet=False):
    data, failed = {}, {}
    batches = [symbols[i:i + yahoo.SPARK_MAX] for i in range(0, len(symbols), yahoo.SPARK_MAX)]
    for k, batch in enumerate(batches):
        try:
            got = yahoo.spark(batch, rng, interval)
        except NDTError as e:
            for s in batch:
                failed[s] = str(e)
            continue
        for s in batch:
            if s in got:
                data[s] = got[s]
            else:
                failed[s] = "no data from Yahoo"
        if not quiet and len(batches) > 25 and (k + 1) % 25 == 0:
            print("  spark %d of %d requests" % (k + 1, len(batches)), file=sys.stderr)
    return data, failed


def cmd_universe(a):
    doc = build_universe(refresh=True)
    c = doc["counts"]
    if a.json:
        print(_json({k: v for k, v in doc.items() if k != "rows"}))
        return 0
    print("NSE universe, %s: %s stocks in series EQ (intraday allowed)." % (doc["as_of"], "{:,}".format(c["kept"])))
    print("Upstox list had %s EQ instruments; %s left out as ETFs or not in NSE's equity list%s." % (
        "{:,}".format(c["upstox_eq"]), "{:,}".format(c["not_in_nse_equity_list"]),
        "" if doc["etf_filter"] else " (NSE's list could not be read: ETFs may be included)"))
    print("%d of them have F&O (most brokers square those off earlier, Upstox at 3:10 PM)." %
          sum(1 for r in doc["rows"] if r.get("fno")))
    print("Wrote data/universe.json.")
    return 0


def _json(x):
    import json
    return json.dumps(x, indent=2, default=str)


def cmd_daily(a):
    t0 = time.time()
    now = parse_now(a.now)
    symbols = read_symbols(a)
    symbols, left, asm, surv_warn, surv_meta = surveillance_gate(symbols, load_config(), now.date())
    if not symbols:
        raise NDTError("every symbol was left out by NSE's lists (%s)" % ", ".join(sorted(left)))
    mkt = market.for_run(a.now)
    if not a.json:
        print("Fetching daily closes for %s stocks (%d Yahoo spark requests)..." % (
            "{:,}".format(len(symbols)), (len(symbols) + 19) // 20), file=sys.stderr)
    data, failed = fetch_spark(symbols, "3mo", "1d", a.json)
    hits, counts, last_date = scan_daily(data, symbols, now, a.min_price, a.min_turnover_cr * 1e7)
    u = {}
    try:
        u = universe()
    except NDTError:
        pass
    for h in hits:
        r = u.get(h["symbol"]) or {}
        h.update(name=r.get("name"), fno=r.get("fno"), tick=r.get("tick"))
        if h["symbol"] in asm:
            h["asm"] = asm[h["symbol"]]
        h["market"] = mkt
    as_of = ("%s close" % last_date.isoformat()) if last_date else None
    doc = {"created_by": "nse-scanner", "created_at": now.strftime("%Y-%m-%d %H:%M IST"), "mode": "daily",
           "as_of": as_of, "universe": len(symbols), "fetched": counts["fetched"], "scanned": counts["scanned"],
           "failed": len(symbols) - counts["fetched"], "source": "yahoo (free, unofficial, daily closes)",
           "filters": {"min_price": a.min_price, "min_turnover_cr": a.min_turnover_cr},
           "surveillance": {"left_out": left, "asm_flagged": len(asm), "warnings": surv_warn, "lists": surv_meta},
           "market": mkt, "note": NOTE, "hits": hits}
    if not a.no_write:
        write_json(a.out, doc)
        journal.record_many("scan_daily", [(h["symbol"], "%s: %s" % (h["symbol"], ", ".join(LABEL[t] for t in h["setups"])),
                                            h) for h in hits], "yahoo daily closes", as_of or now.strftime("%Y-%m-%d"))
    if a.json:
        print(_json(dict(doc, counts=counts, seconds=round(time.time() - t0, 1))))
        return 0 if hits else 1
    print("Daily scan at %s IST, closes through %s (Yahoo, daily closes only)." % (
        now.strftime("%a %Y-%m-%d %H:%M"), last_date.isoformat() if last_date else "nothing"))
    nf = len(symbols) - counts["fetched"]
    print("Fetched %s of %s charts%s. %s passed the liquidity filter (Rs %s+ and Rs %s crore+ traded); %s scanned%s."
          % ("{:,}".format(counts["fetched"]), "{:,}".format(len(symbols)),
             (" (%s failed or had no data)" % "{:,}".format(nf)) if nf else "",
             "{:,}".format(counts["fetched"] - counts["illiquid"]), _n(a.min_price), _n(a.min_turnover_cr),
             "{:,}".format(counts["scanned"]),
             (", %d with under %d days of history" % (counts["short"], MIN_DAILY_BARS)) if counts["short"] else ""))
    for line in gate_lines(left, surv_warn):
        print(line)
    print(market.label(mkt, replay=bool(a.now)))
    if hits:
        per = [(k, sum(1 for h in hits if k in h["setups"])) for k, _ in SETUPS]
        print("%d stocks matched a setup: %s." % (len(hits), ", ".join("%d %s" % (n, LABEL[k]) for k, n in per if n)))
        print("Most traded first (turnover):")
        for h in hits[:a.show]:
            print("  %-12s %14s  RSI %5s  %6.1f cr  %s%s" % (h["symbol"], inr(h["price"]),
                                                         "%.1f" % h["rsi"] if h["rsi"] is not None else "-",
                                                         h["turnover_cr"], ", ".join(LABEL[t] for t in h["setups"]),
                                                         ("  [%s]" % h["asm"]) if h.get("asm") else ""))
        if len(hits) > a.show:
            print("  ... and %d more in data/watchlist.json (--show N for more)." % (len(hits) - a.show))
    else:
        print("No setups.")
    if not a.no_write:
        print("Wrote data/watchlist.json (daily, %d hits) and logged them in the journal." % len(hits))
    print(NOTE + " Next: pick one, then nse-news for it.")
    return 0 if hits else 1


def _n(x):
    x = float(x)
    return str(int(x)) if x == int(x) else "%.2f" % x


def stage1_bars(s, day, cutoff):
    """Spark closes -> slotted bars complete at the cutoff."""
    bars, _ = B.session_slice(s["bars"], day, "5m", cutoff)
    return bars


def cmd_orb(a):
    t0 = time.time()
    now = parse_now(a.now)
    at = parse_hhmm(a.at, "--at") if a.at else None
    cfg = load_config()
    until = parse_hhmm(a.until or cfg.get("no_entries_after") or "14:30", "--until")
    day, cutoff = orb_window(now, at, a.or_minutes, until)
    symbols = read_symbols(a)
    symbols, left, asm, surv_warn, surv_meta = surveillance_gate(symbols, cfg, day)
    if not symbols:
        raise NDTError("every symbol was left out by NSE's lists (%s)" % ", ".join(sorted(left)))
    mkt = market.for_run(a.now, None, a.at)
    n_range = a.or_minutes // BAR_MIN
    src2 = B.pick_source(a.source)
    if not a.json:
        print("Stage 1: today's 5-minute closes for %s stocks (%d Yahoo spark requests)..." % (
            "{:,}".format(len(symbols)), (len(symbols) + 19) // 20), file=sys.stderr)
    data, failed = fetch_spark(symbols, B.yahoo_range(day)[1], "5m", a.json)
    counts = {"requested": len(symbols), "fetched": 0, "unusable": 0, "illiquid": 0, "scanned": 0,
              "candidates": 0, "confirmed": 0, "unconfirmed": 0}
    cands, lag = [], []
    for sym in symbols:
        s = data.get(sym)
        if not s:
            continue
        counts["fetched"] += 1
        bars = stage1_bars(s, day, cutoff)
        if not usable(bars, day, cutoff, n_range):
            counts["unusable"] += 1
            continue
        last = bars[-1]["c"]
        turnover = (s.get("price") or last) * (s.get("volume") or 0)
        if last < a.min_price or turnover < a.min_turnover_cr * 1e7:
            counts["illiquid"] += 1
            continue
        counts["scanned"] += 1
        if s.get("data_time"):          # lag only matters for the stocks actually scanned
            lag.append(s["data_time"])
        if orb_candidate(bars, n_range):
            cands.append((sym, turnover))
    counts["candidates"] = len(cands)
    cands.sort(key=lambda x: -x[1])
    if a.max_confirm and len(cands) > a.max_confirm:
        counts["unconfirmed"] = len(cands) - a.max_confirm
        cands = cands[:a.max_confirm]
    if not a.json and cands:
        print("Stage 2: real highs and lows for %d candidates (%s)..." % (len(cands), src2), file=sys.stderr)
    hits = []
    u = universe()
    for i, (sym, turnover) in enumerate(cands):
        try:
            got = B.day_bars(sym, day, "5m", now=cutoff, source=src2)
        except NDTError as e:
            failed[sym] = str(e)
            continue
        full = [b for b in got["bars"] if b["end"] <= cutoff]
        if not usable(full, day, cutoff, n_range, got["source"].endswith("yahoo")):
            failed[sym] = "missing 5-minute bar in the %s candles" % got["source"]
            continue
        counts["confirmed"] += 1
        h = orb_hit(full, n_range)
        if h:
            r = u.get(sym) or {}
            hits.append(dict({"symbol": sym, "setups": ["orb"], "name": r.get("name"), "tick": r.get("tick"),
                              "fno": r.get("fno"), "turnover_cr": round(turnover / 1e7, 2),
                              "source": got["source"]}, **h))
            if sym in asm:
                hits[-1]["asm"] = asm[sym]
            hits[-1]["market"] = mkt
        if not a.json and (i + 1) % 50 == 0:
            print("  stage 2: %d of %d" % (i + 1, len(cands)), file=sys.stderr)
    hits.sort(key=lambda x: (x["_t"], x["symbol"]))
    for h in hits:
        del h["_t"]
    oldest = min(lag) if lag else None
    as_of = "%s %s IST" % (day.isoformat(), cutoff.strftime("%H:%M"))
    doc = {"created_by": "nse-scanner", "created_at": now.strftime("%Y-%m-%d %H:%M IST"), "mode": "orb",
           "as_of": as_of, "universe": len(symbols), "scanned": counts["scanned"],
           "failed": len([s for s in symbols if s in failed]), "unconfirmed": counts["unconfirmed"],
           "source": "stage 1 yahoo spark; stage 2 %s" % src2, "or_minutes": a.or_minutes, "interval": "5m",
           "filters": {"min_price": a.min_price, "min_turnover_cr": a.min_turnover_cr},
           "surveillance": {"left_out": left, "asm_flagged": len(asm), "warnings": surv_warn, "lists": surv_meta},
           "market": mkt, "note": NOTE, "hits": hits}
    if oldest and oldest < cutoff - datetime.timedelta(minutes=10):
        doc["stage1_lag_note"] = ("some stage-1 Yahoo data was as old as %s IST: breakouts in the last few "
                                  "minutes may be missing"
                                  % oldest.strftime("%H:%M" if oldest.date() == day else "%Y-%m-%d %H:%M"))
    if not a.no_write:
        write_json(a.out, doc)
        journal.record_many("scan_orb", [(h["symbol"], "%s broke its %d-min opening range at %s (Rs %.2f)" % (
            h["symbol"], a.or_minutes, h["at"], h["price"]), h) for h in hits], doc["source"], as_of)
    if a.json:
        print(_json(dict(doc, counts=counts, seconds=round(time.time() - t0, 1))))
        return 0 if hits else 1
    print("Opening-range breakout scan, %s %s IST: %d-minute range (09:15 to %s), 5-minute bars." % (
        day.strftime("%a %Y-%m-%d"), cutoff.strftime("%H:%M"), a.or_minutes,
        slot_time(day, n_range).strftime("%H:%M")))
    nf = doc["failed"]
    print("Fetched %s of %s charts%s; %s usable and liquid; %s candidates, %s confirmed with real highs and lows (%s)."
          % ("{:,}".format(counts["fetched"]), "{:,}".format(len(symbols)),
             (" (%s failed or had no data)" % "{:,}".format(nf)) if nf else "",
             "{:,}".format(counts["scanned"]), "{:,}".format(counts["candidates"]),
             "{:,}".format(counts["confirmed"]), src2))
    if counts["unconfirmed"]:
        print("PARTIAL: %s more candidates were not checked (the %s most traded were; --max-confirm 0 checks all)."
              % ("{:,}".format(counts["unconfirmed"]), "{:,}".format(a.max_confirm)))
    if doc.get("stage1_lag_note"):
        print("Note: " + doc["stage1_lag_note"] + ".")
    for line in gate_lines(left, surv_warn):
        print(line)
    print(market.label(mkt, replay=bool(a.now or a.at)))
    if hits:
        print("%d stocks closed a 5-minute bar above their opening-range high by %s IST:" % (
            len(hits), cutoff.strftime("%H:%M")))
        for h in hits[:a.show]:
            print("  %8s  %-12s %13s  range %.2f to %.2f  %+.2f%% over%s%s" % (
                h["at"], h["symbol"], inr(h["price"]), h["or_low"], h["or_high"], h["pct_over"],
                "  (F&O)" if h.get("fno") else "", ("  [%s]" % h["asm"]) if h.get("asm") else ""))
        if len(hits) > a.show:
            print("  ... and %d more in data/watchlist.json." % (len(hits) - a.show))
        print("A later hit is closer to the price now; an early one may have moved on. Re-check before acting.")
    else:
        print("No stock closed a bar above its opening-range high by %s IST." % cutoff.strftime("%H:%M"))
    if not a.no_write:
        print("Wrote data/watchlist.json (orb, %d hits) and logged them in the journal." % len(hits))
    print(NOTE + " Next: nse-news for the one you pick, then nse-entry.")
    return 0 if hits else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("universe", help="rebuild the NSE series-EQ universe")
    p.add_argument("--json", action="store_true")

    def common(p, min_turnover):
        p.add_argument("--symbols", help="comma-separated NSE symbols instead of the whole universe")
        p.add_argument("--watchlist", help="scan the symbols in this watchlist JSON")
        p.add_argument("--limit", type=int, help="first N symbols only")
        p.add_argument("--min-price", type=float, default=50.0, help="rupees (default 50)")
        p.add_argument("--min-turnover-cr", type=float, default=min_turnover,
                       help="traded value in crore rupees (default %s)" % min_turnover)
        p.add_argument("--now", help='pretend it is this IST time, e.g. "2026-10-23 10:15"')
        p.add_argument("--out", default=WATCHLIST)
        p.add_argument("--no-write", action="store_true")
        p.add_argument("--show", type=int, default=20)
        p.add_argument("--json", action="store_true")

    p = sub.add_parser("daily", help="pre-market daily setups")
    common(p, 10.0)
    p = sub.add_parser("orb", help="opening-range breakouts so far today")
    common(p, 5.0)
    p.add_argument("--at", help="cut the clock at HH:MM IST (today)")
    p.add_argument("--or-minutes", type=int, default=15)
    p.add_argument("--until", help="last entry time HH:MM (default: config no_entries_after)")
    p.add_argument("--max-confirm", type=int, default=200)
    p.add_argument("--source", default="auto", choices=["auto", "upstox", "yahoo"])
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    return {"universe": cmd_universe, "daily": cmd_daily, "orb": cmd_orb}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
