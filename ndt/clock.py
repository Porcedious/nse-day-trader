"""India Standard Time and the NSE calendar.

IST is UTC+5:30 all year (India has no daylight saving), so the clock needs no
time-zone files and ignores the computer's own zone.

NSE equity (capital market) sessions:
  pre-open   09:00 to 09:08 order entry, matching by about 09:12, then a buffer
  normal     09:15 to 15:30   (75 five-minute bars, 09:15 ... 15:25)
  closing    the official close is the volume-weighted price of 15:00-15:30;
             15:40-16:00 is a closing-price session (not traded by these tools)

Holidays and special sessions, in this order:
  1. data/cache/holidays-<year>.json, refreshed weekly from Upstox's public
     market-holidays API (api.upstox.com/v2/market/holidays, no login), which
     lists trading holidays and special sessions (Budget day, Muhurat trading)
     with exact NSE hours;
  2. the 2026 list below, checked on 2026-10-24 against NSE's own holiday API
     (www.nseindia.com/api/holiday-master?type=trading, segment CM) and Upstox.
For a year with neither, the tools say the holiday list is unknown.
"""

import datetime
import json
import os
import re

from .util import NDTError, cache_path, write_json

IST_OFFSET = datetime.timedelta(hours=5, minutes=30)
EPOCH = datetime.datetime(1970, 1, 1)
OPEN = datetime.time(9, 15)
CLOSE = datetime.time(15, 30)
PREOPEN = datetime.time(9, 0)
BARS_5M = 75

# Weekday trading holidays, NSE capital market segment, 2026 (weekend holidays omitted: closed anyway).
HOLIDAYS_2026 = {
    "2026-01-15": "Municipal Corporation Election (Maharashtra)",
    "2026-01-26": "Republic Day",
    "2026-03-03": "Holi",
    "2026-03-26": "Shri Ram Navami",
    "2026-03-31": "Shri Mahavir Jayanti",
    "2026-04-03": "Good Friday",
    "2026-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day",
    "2026-05-28": "Bakri Id",
    "2026-06-26": "Muharram",
    "2026-09-14": "Ganesh Chaturthi",
    "2026-10-02": "Mahatma Gandhi Jayanti",
    "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali Balipratipada",
    "2026-11-24": "Prakash Gurpurb Sri Guru Nanak Dev",
    "2026-12-25": "Christmas",
}
# Special sessions (date -> (open, close, name)): NSE hours from Upstox's holiday API.
SPECIAL_2026 = {
    "2026-02-01": ("09:15", "15:30", "Union Budget day session (Sunday)"),
    "2026-11-08": ("14:20", "15:30", "Diwali Laxmi Pujan: Muhurat trading (Sunday)"),
}

UPSTOX_HOLIDAYS = "https://api.upstox.com/v2/market/holidays"
REFRESH_DAYS = 7
_years = {}


# ---------------------------------------------------------------- time

def utcnow():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)


def now_ist():
    return utcnow() + IST_OFFSET


def ist_of_ts(ts):
    """Unix seconds -> naive IST."""
    return EPOCH + datetime.timedelta(seconds=int(ts)) + IST_OFFSET


def ts_of_ist(dt):
    return int((dt - IST_OFFSET - EPOCH).total_seconds())


def ist_of_iso(text):
    """'2026-10-23T09:15:00+05:30' or ...Z -> naive IST."""
    t = str(text).strip().replace("Z", "+00:00")
    dt = datetime.datetime.fromisoformat(t)
    if dt.tzinfo is None:
        return dt
    return (dt - dt.utcoffset()).replace(tzinfo=None) + IST_OFFSET


def utc_iso(dt_ist=None):
    dt = dt_ist or now_ist()
    return (dt - IST_OFFSET).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_now(text):
    """--now -> naive IST. '2026-10-23 10:15' (IST), '10:15' (today, IST), or ISO with an offset/Z."""
    if not text:
        return now_ist()
    t = str(text).strip()
    if t.upper().endswith(" IST"):
        t = t[:-4].strip()
    if re.match(r"^\d{1,2}:\d{2}$", t):
        t = "%s %s" % (now_ist().date().isoformat(), t.zfill(5))
    try:
        return ist_of_iso(t)
    except ValueError:
        raise NDTError('--now wants an IST time like "2026-10-23 10:15" (or ISO with Z for UTC)')


def parse_hhmm(text, what="time"):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(text or ""))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise NDTError("%s wants an IST time like 15:05, not %r" % (what, text))
    return datetime.time(int(m.group(1)), int(m.group(2)))


def parse_clock(text, what="time"):
    """'10:15 AM', '10:15', '3:05 PM' -> time."""
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*([AaPp])?\.?\s*[Mm]?\.?\s*$", str(text or ""))
    if not m:
        raise NDTError("%s wants a time like 10:15 AM or 14:05, not %r" % (what, text))
    h, mi, ap = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower()
    if ap:
        if not 1 <= h <= 12:
            raise NDTError("%s wants a time like 10:15 AM, not %r" % (what, text))
        h = h % 12 + (12 if ap == "p" else 0)
    if h > 23 or mi > 59:
        raise NDTError("%s %r is not a clock time" % (what, text))
    return datetime.time(h, mi)


def hm(t):
    return "%02d:%02d" % (t.hour, t.minute)


def clock12(t):
    h = t.hour % 12 or 12
    return "%d:%02d %s" % (h, t.minute, "AM" if t.hour < 12 else "PM")


# ---------------------------------------------------------------- calendar

def _cache_file(year):
    return cache_path("holidays-%d.json" % year)


def _from_upstox(doc):
    """Upstox holidays JSON -> {date: {...}} for NSE."""
    out = {}
    for x in (doc or {}).get("data") or []:
        d = x.get("date")
        if not d:
            continue
        nse_open = None
        for o in x.get("open_exchanges") or []:
            if o.get("exchange") == "NSE":
                s = ist_of_ts(int(o["start_time"]) // 1000)
                e = ist_of_ts(int(o["end_time"]) // 1000)
                nse_open = (hm(s), hm(e))
        closed = "NSE" in (x.get("closed_exchanges") or [])
        out[d] = {"type": x.get("holiday_type"), "name": x.get("description"),
                  "nse_closed": closed, "nse_hours": nse_open}
    return out


def _fetch_year(year):
    """Refresh the cache from Upstox (public, no login). Network errors are not fatal."""
    if os.environ.get("NDT_OFFLINE"):
        return None
    try:
        from . import net
        doc = net.get_json(UPSTOX_HOLIDAYS, {"Accept": "application/json"})
    except Exception:
        return None
    days = _from_upstox(doc)
    by_year = {}
    for d, v in days.items():
        by_year.setdefault(int(d[:4]), {})[d] = v
    stamp = utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    for y, v in by_year.items():
        try:
            write_json(_cache_file(y), {"source": UPSTOX_HOLIDAYS, "fetched": stamp, "year": y, "days": v})
        except OSError:
            pass
    return by_year.get(year)


def year_calendar(year):
    """{date: {...}} for a year, or None when unknown."""
    if year in _years:
        return _years[year]
    cal = None
    path = _cache_file(year)
    stale = True
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
            cal = doc.get("days")
            fetched = datetime.datetime.strptime(doc.get("fetched", "")[:19], "%Y-%m-%dT%H:%M:%S")
            stale = (utcnow() - fetched).days >= REFRESH_DAYS
        except (ValueError, OSError, TypeError):
            cal = None
    if cal is None or stale:
        fresh = _fetch_year(year) if year >= now_ist().year - 1 else None
        if fresh:
            cal = fresh
    if cal is None and year == 2026:
        cal = {d: {"type": "TRADING_HOLIDAY", "name": n, "nse_closed": True, "nse_hours": None}
               for d, n in HOLIDAYS_2026.items()}
        for d, (o, c, n) in SPECIAL_2026.items():
            cal[d] = {"type": "SPECIAL_TIMING", "name": n, "nse_closed": False, "nse_hours": (o, c)}
    _years[year] = cal
    return cal


def calendar_known(d):
    return year_calendar(d.year) is not None


def session(d):
    """The NSE session on date d: dict(open, close, kind, name) or None if closed.

    kind: 'regular' (09:15-15:30) or 'special' (Budget-day or Muhurat session,
    which the trading tools treat as not plannable unless its hours are regular)."""
    cal = year_calendar(d.year) or {}
    x = cal.get(d.isoformat())
    if x and x.get("nse_closed"):
        return None
    if x and x.get("type") == "SPECIAL_TIMING" and x.get("nse_hours"):
        o, c = (parse_hhmm(t) for t in x["nse_hours"])
        kind = "regular" if (o, c) == (OPEN, CLOSE) else "special"
        return {"open": o, "close": c, "kind": kind, "name": x.get("name") or "special session"}
    if d.weekday() >= 5:
        return None
    return {"open": OPEN, "close": CLOSE, "kind": "regular", "name": ""}


def trading_day(d):
    """(is_trading_day, reason)."""
    cal = year_calendar(d.year) or {}
    x = cal.get(d.isoformat())
    if session(d):
        return True, ""
    if x and x.get("nse_closed"):
        return False, "NSE holiday: %s" % (x.get("name") or "holiday")
    return False, "weekend"


def regular_day(d):
    s = session(d)
    return bool(s and s["kind"] == "regular")


def next_session_start(after):
    """The next regular-or-special session open strictly after `after` (naive IST)."""
    d = after.date()
    for _ in range(20):
        s = session(d)
        if s:
            start = datetime.datetime.combine(d, s["open"])
            if start > after:
                return start
        d += datetime.timedelta(days=1)
    return None


def prev_trading_day(d):
    x = d - datetime.timedelta(days=1)
    for _ in range(20):
        if session(x):
            return x
        x -= datetime.timedelta(days=1)
    return None


def trading_days_back(d, n):
    """The last n trading days up to and including d, newest first."""
    out, x = [], d
    for _ in range(n * 3 + 15):
        if session(x):
            out.append(x)
            if len(out) == n:
                break
        x -= datetime.timedelta(days=1)
    return out


def market_status(now):
    """Plain facts about the NSE clock at `now` (naive IST)."""
    d = now.date()
    s = session(d)
    ok, why = trading_day(d)
    st = {"now_ist": now.strftime("%Y-%m-%d %H:%M"), "date": d.isoformat(), "weekday": now.strftime("%A"),
          "calendar_known": calendar_known(d), "open": False, "phase": "closed", "reason": why or "",
          "session": None}
    if s:
        o, c = s["open"], s["close"]
        st["session"] = {"open": hm(o), "close": hm(c), "kind": s["kind"], "name": s["name"]}
        t = now.time()
        if s["kind"] == "regular" and PREOPEN <= t < o:
            st.update(phase="pre-open", reason="pre-open (orders 09:00-09:08, trading from 09:15)")
        elif o <= t < c:
            st.update(open=True, phase="open", reason="normal market" if s["kind"] == "regular" else s["name"])
        elif t < o:
            st.update(phase="before-open", reason="before the open")
        else:
            st.update(phase="after-close", reason="after the close")
    nxt = next_session_start(now)
    if nxt:
        st["next_open"] = nxt.strftime("%Y-%m-%d %H:%M")
    return st
