"""Candles for one stock from the best available source, cleaned the same way.

source "auto": Upstox when a token is set (exchange candles, live), else Yahoo
(free, unofficial, can lag, with its NSE quirks removed: see ndt/yahoo.py).

Every bar: {"t": naive IST start, "o","h","l","c": rupees, "v": int or None}.
A bar counts only once it has CLOSED (start + interval <= now) and only when it
sits on the interval grid inside the session (09:15 to the close).
"""

import datetime
import gzip
import json
import os

from . import upstox, yahoo
from .clock import BARS_5M, OPEN, ist_of_iso, now_ist, session
from .instruments import lookup
from .util import NDTError

STEP = {"1m": 60, "5m": 300}
GRACE_S = 3        # seconds after a bar's close before it is treated as final (live feeds)


def pick_source(source="auto"):
    if source == "auto":
        return "upstox" if upstox.has_token() else "yahoo"
    if source == "upstox" and not upstox.has_token():
        raise NDTError("--source upstox needs your Upstox token in secrets/upstox.json")
    return source


def _read_offline(path):
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return fh.read()


def load_offline(path, symbol, interval="5m"):
    """A saved Yahoo chart JSON or a saved candle file ({"bars": [[iso,o,h,l,c,v], ...]})."""
    if os.path.isdir(path):
        for name in ("%s.json" % symbol, "%s.json.gz" % symbol, "%s-%s.json" % (symbol, interval),
                     "%s-%s.json.gz" % (symbol, interval)):
            p = os.path.join(path, name)
            if os.path.exists(p):
                path = p
                break
        else:
            raise NDTError("no offline file for %s in %s" % (symbol, path))
    text = _read_offline(path)
    doc = json.loads(text)
    if "chart" in doc:
        s = yahoo.chart(symbol, "60d", interval, text=text)
        return s["bars"], "offline-yahoo", s.get("data_time"), s.get("prev_close")
    bars = []
    for row in doc.get("bars", []):
        t = ist_of_iso(row[0])
        bars.append({"t": t, "o": float(row[1]), "h": float(row[2]), "l": float(row[3]), "c": float(row[4]),
                     "v": None if row[5] is None else int(row[5])})
    bars.sort(key=lambda b: b["t"])
    dt = ist_of_iso(doc["data_time"]) if doc.get("data_time") else None
    return bars, "offline-" + str(doc.get("source") or "file"), dt, doc.get("prev_close")


def save_bars(path, symbol, bars, source, data_time=None, prev_close=None):
    doc = {"symbol": symbol, "source": source, "data_time": data_time.isoformat() if data_time else None,
           "prev_close": prev_close,
           "bars": [[b["t"].isoformat(), b["o"], b["h"], b["l"], b["c"], b["v"]] for b in bars]}
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "wt", encoding="utf-8") as fh:
        json.dump(doc, fh)


def on_grid(b, step):
    t = b["t"]
    return t.second == 0 and (t.hour * 3600 + t.minute * 60) % step == 0


def session_slice(bars, day, interval="5m", now=None, live_lag_s=0):
    """Closed, on-grid bars of `day` inside the session, keyed by slot (0 = 09:15)."""
    step = STEP[interval]
    s = session(day)
    if not s:
        return [], None
    open_dt = datetime.datetime.combine(day, s["open"])
    close_dt = datetime.datetime.combine(day, s["close"])
    closed, forming = [], None
    for b in bars:
        t = b["t"]
        if t.date() != day or not on_grid(b, step) or not (open_dt <= t < close_dt):
            continue
        end = t + datetime.timedelta(seconds=step)
        if now is not None and end + datetime.timedelta(seconds=live_lag_s) > now:
            if t <= now:
                forming = dict(b, slot=int((t - open_dt).total_seconds()) // step, end=end)
            continue
        closed.append(dict(b, slot=int((t - open_dt).total_seconds()) // step, end=end))
    return closed, forming


def yahoo_range(day):
    """(days back, Yahoo range) for a session. Yahoo counts its range back from the REAL date,
    so a --now replay of a past day must not ask for range=1d (that is today's session)."""
    back = (now_ist().date() - day).days
    return back, ("1d" if back <= 0 else "5d" if back <= 6 else "1mo" if back <= 28 else "60d")


def day_bars(symbol, day, interval="5m", now=None, source="auto", offline=None):
    """One session's bars. -> dict(symbol, source, day, bars, forming, data_time, prev_close, notes)."""
    explicit_now = now
    notes = []
    data_time = prev_close = None
    if offline:
        raw, src, data_time, prev_close = load_offline(offline, symbol, interval)
        now = explicit_now or data_time or now_ist()
    else:
        now = explicit_now or now_ist()
        src = pick_source(source)
        if src == "upstox":
            row = lookup(symbol, need_intraday=False)
            minutes = STEP[interval] // 60
            if day == now.date():
                raw = upstox.intraday(row["key"], minutes)
            else:
                raw = upstox.historical(row["key"], "minutes", minutes, day, day)
            data_time = now
        else:
            back, rng = yahoo_range(day)
            if interval == "1m" and back > 6:
                raise NDTError("Yahoo keeps 1-minute bars for about a week: use 5m for %s" % day)
            if back > 58:
                raise NDTError("Yahoo keeps 5-minute bars for about 60 days: %s is too far back "
                               "(an Upstox token reaches back to 2022)" % day)
            s = yahoo.chart(symbol, rng, interval)
            raw, data_time, prev_close = s["bars"], s.get("data_time"), s.get("prev_close")
            notes.append("Yahoo data: free and unofficial, can lag; bars from 15:15 are dropped (not real trades)")
    # a bar is final only when the clock has passed its close AND the data has caught up to it
    cutoff = now
    if src.endswith("yahoo") and data_time and data_time < now:
        cutoff = max(data_time, now - datetime.timedelta(seconds=60))
    closed, forming = session_slice(raw, day, interval, cutoff, GRACE_S if src == "upstox" else 0)
    return {"symbol": symbol, "source": src, "day": day, "interval": interval, "bars": closed,
            "forming": forming, "data_time": data_time, "prev_close": prev_close, "notes": notes}


def history_5m(symbol, before_day, days=60, source="auto", offline=None, now=None):
    """5-minute bars for roughly the last `days` calendar-trading days BEFORE `before_day`
    (plus that day if present), oldest first, with the source name."""
    now = now or now_ist()
    if offline:
        raw, src, data_time, _ = load_offline(offline, symbol, "5m")
        return raw, src, data_time
    src = pick_source(source)
    if src == "upstox":
        row = lookup(symbol, need_intraday=False)
        start = before_day - datetime.timedelta(days=int(days * 1.5) + 7)
        raw = upstox.historical(row["key"], "minutes", 5, before_day, start)
        if before_day == now.date():
            try:
                raw = raw + upstox.intraday(row["key"], 5)
            except NDTError:
                pass
        return raw, "upstox", now
    s = yahoo.chart(symbol, "60d", "5m")
    return s["bars"], "yahoo", s.get("data_time")


def full_sessions(bars, before, last_slot, interval="5m"):
    """Sessions strictly before `before` (a date) that have EVERY bar from 09:15
    through `last_slot`, as (date, [bar0..bar_last]) oldest first, plus the ones
    left out with the reason. Special (non-09:15) sessions are left out."""
    step = STEP[interval]
    by_day = {}
    for b in bars:
        d = b["t"].date()
        if d >= before or not on_grid(b, step):
            continue
        s = session(d)
        if not s or s["kind"] != "regular":
            continue
        slot = int((b["t"] - datetime.datetime.combine(d, OPEN)).total_seconds()) // step
        if 0 <= slot <= last_slot:
            by_day.setdefault(d, {})[slot] = b
    full, short = [], []
    for d in sorted(by_day):
        got = by_day[d]
        missing = [i for i in range(last_slot + 1) if i not in got]
        if missing:
            short.append({"date": d.isoformat(), "bars": len(got), "missing_first": missing[0]})
        else:
            full.append((d, [got[i] for i in range(last_slot + 1)]))
    return full, short


SESSION_BARS = BARS_5M
