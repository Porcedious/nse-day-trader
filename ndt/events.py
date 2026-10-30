"""NSE's corporate event calendar (results and board meetings), for plain warnings. Never a forecast.

  calendar(today=None, days=14, fetch=None) -> {"fetched_ist", "from", "to", "by_symbol": {SYM: [event, ...]}}
      one NSE call for today - 3 days .. today + `days` (event-calendar WITH from_date/to_date: the plain call leaves
      out today's own events, which is how DHANBANK's results on 26 Oct 2026 went unflagged; the ranged call lists
      them), cached in data/cache/nse-events.json for 6 hours
  due(cal, symbol, start, within=7) -> that share's events dated start .. start + within days, nearest first
  warning(ev, today, absolute=False) -> one plain sentence ("Results due TODAY ...")
Each event: {"date": "YYYY-MM-DD", "purpose": "Financial Results/Dividend", "results": True/False, "detail": "..."}.
When NSE does not answer, calendar() returns no events and an "error": the warnings are then missing, and the pages
say the calendar was not read rather than showing a clean bill.
"""

import datetime
import os
import re

from . import net
from .clock import now_ist
from .util import NDTError, cache_path, read_json, write_json

CACHE_FILE = cache_path("nse-events.json")
REF = "https://www.nseindia.com/companies-listing/corporate-filings-event-calendar"
MAX_AGE_H = 6
BACK_DAYS = 3


def parse(rows):
    """NSE event-calendar rows -> {SYMBOL: [event, ...]} sorted by date (rows without a valid date are skipped)."""
    out = {}
    for x in rows if isinstance(rows, list) else []:
        sym = str(x.get("symbol") or "").upper().strip()
        try:
            d = datetime.datetime.strptime(str(x.get("date") or "").strip(), "%d-%b-%Y").date()
        except ValueError:
            continue
        purpose = re.sub(r"\s+", " ", str(x.get("purpose") or "")).strip()
        ev = {"date": d.isoformat(), "purpose": purpose, "results": "result" in purpose.lower(),
              "detail": re.sub(r"\s+", " ", str(x.get("bm_desc") or "")).strip()[:240]}
        if sym and ev not in out.setdefault(sym, []):
            out[sym].append(ev)
    for evs in out.values():
        evs.sort(key=lambda e: e["date"])
    return out


def _fresh(doc, a, b, now):
    try:
        t = datetime.datetime.strptime(doc["fetched_ist"], "%Y-%m-%d %H:%M:%S")
    except (KeyError, TypeError, ValueError):
        return False
    return (doc.get("from") <= a.isoformat() and doc.get("to") >= b.isoformat() and
            0 <= (now - t).total_seconds() < MAX_AGE_H * 3600)


def calendar(today=None, days=14, fetch=None, refresh=False):
    now = now_ist()
    today = today or now.date()
    a, b = today - datetime.timedelta(days=BACK_DAYS), today + datetime.timedelta(days=days)
    if fetch is None and os.environ.get("NDT_OFFLINE"):               # offline tests: no network, no cache
        return {"fetched_ist": None, "from": a.isoformat(), "to": b.isoformat(), "by_symbol": {},
                "error": "NSE event calendar not read: offline"}
    if fetch is None and not refresh:
        cached = read_json(CACHE_FILE, "NSE event calendar", required=False)
        if cached and not cached.get("error") and _fresh(cached, a, b, now):
            return cached
    get = fetch or (lambda path: net.nse().api(path, REF))
    try:
        rows = get("event-calendar?index=equities&from_date=%s&to_date=%s" % (a.strftime("%d-%m-%Y"),
                                                                             b.strftime("%d-%m-%Y")))
    except NDTError as e:
        return {"fetched_ist": None, "from": a.isoformat(), "to": b.isoformat(), "by_symbol": {},
                "error": "NSE event calendar not read: %s" % str(e)[:200]}
    doc = {"fetched_ist": now.strftime("%Y-%m-%d %H:%M:%S"), "from": a.isoformat(), "to": b.isoformat(),
           "source": "NSE corporate event calendar", "by_symbol": parse(rows)}
    if fetch is None:
        write_json(CACHE_FILE, doc)
    return doc


def due(cal, symbol, start, within=7):
    end = start + datetime.timedelta(days=within)
    return [e for e in (cal or {}).get("by_symbol", {}).get(str(symbol).upper(), [])
            if start.isoformat() <= e["date"] <= end.isoformat()]


def warning(ev, today, absolute=False):
    d = datetime.date.fromisoformat(ev["date"])
    n = (d - today).days
    if absolute or n < 0:
        when = "on %s" % d.strftime("%a %d %b")
    else:
        when = "TODAY" if n == 0 else "tomorrow" if n == 1 else "on %s (in %d days)" % (d.strftime("%a %d %b"), n)
    if ev["results"]:
        return ("Results due %s (NSE event calendar). Prices can jump or fall sharply when results come out, even "
                "good ones." % when)
    return "Board meeting %s (NSE event calendar: %s). News from it can move the price." % (
        when, ev["purpose"] or "other business")
