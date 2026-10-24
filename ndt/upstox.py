"""Upstox market data with your Analytics Token (read-only, valid a year).

The token goes in secrets/upstox.json as {"analytics_token": "..."} (or the
environment variable UPSTOX_ANALYTICS_TOKEN). It is read from there only, never
printed, logged or written anywhere else. The Analytics Token cannot place
orders; this module only ever sends GET requests.

Endpoints (docs: upstox.com/developer/api-documentation):
  GET /v2/market-quote/quotes?instrument_key=K1,K2   full quote, up to 500 keys
  GET /v3/market-quote/ltp?instrument_key=...         last price + previous close (cp)
  GET /v3/historical-candle/intraday/{key}/minutes/{n}            today's candles
  GET /v3/historical-candle/{key}/{unit}/{n}/{to}/{from}          past candles
        minutes 1-15: at most one month per request, data from January 2022
  GET /v2/news?category=instrument_keys&instrument_keys=...        last 7 days, 30 keys
  GET /v2/ipos?status=...&issue_type=...    and   GET /v2/ipos/{id}
  GET /v2/fundamentals/{isin}/income-statement?time_period=quarterly
Candles are [timestamp, open, high, low, close, volume, open interest] with an
ISO timestamp (+05:30) at the START of the candle. The order of the list is not
documented, so this module always sorts oldest first.

Rate limits (Upstox, standard APIs): 50 a second, 500 a minute, 2,000 per 30
minutes per user. This module paces itself and keeps a count in
data/state/upstox-usage.json, stopping at 1,800 in 30 minutes.
"""

import datetime
import json
import os
import stat
import time
import urllib.parse

from . import net
from .clock import ist_of_iso, now_ist, utcnow
from .util import NDTError, SECRETS, read_json, state_path, write_json

BASE = "https://api.upstox.com"
SECRET_FILE = os.path.join(SECRETS, "upstox.json")
USAGE = state_path("upstox-usage.json")
WINDOW_MAX = 1800


class TokenMissing(NDTError):
    pass


def token():
    t = os.environ.get("UPSTOX_ANALYTICS_TOKEN") or os.environ.get("UPSTOX_TOKEN")
    if t:
        return t.strip()
    doc = read_json(SECRET_FILE, "Upstox secrets", required=False)
    t = (doc or {}).get("analytics_token") or (doc or {}).get("access_token")
    if not t or "PASTE" in str(t).upper():
        raise TokenMissing("no Upstox token: put your Analytics Token in secrets/upstox.json "
                           "({\"analytics_token\": \"...\"}). Until then the tools use free delayed data.")
    return str(t).strip()


def has_token():
    try:
        token()
        return True
    except NDTError:
        return False


def secret_file_warning():
    """A warning if the secrets file can be read by other users on this computer."""
    if os.path.exists(SECRET_FILE):
        mode = os.stat(SECRET_FILE).st_mode
        if mode & (stat.S_IRGRP | stat.S_IROTH):
            return "secrets/upstox.json can be read by other users on this computer: run chmod 600 on it"
    return None


def _count():
    doc = read_json(USAGE, "usage", required=False, default={}) or {}
    now = time.time()
    calls = [t for t in doc.get("calls", []) if now - t < 1800]
    if len(calls) >= WINDOW_MAX:
        raise NDTError("Upstox limit guard: %d calls in the last 30 minutes (Upstox allows 2,000). "
                       "Wait a few minutes." % len(calls))
    calls.append(now)
    try:
        write_json(USAGE, {"calls": calls[-2000:]}, indent=None)
    except OSError:
        pass


def call(path, params=None):
    """GET BASE+path with the token -> parsed JSON 'data'."""
    tok = token()
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params, safe="|,")
    _count()
    hdr = {"Accept": "application/json", "Authorization": "Bearer " + tok}
    for attempt in (0, 1, 2):
        try:
            raw = net.request(url, hdr)[1]
            break
        except net.HTTPError as e:
            if e.code == 429 and attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            if e.code in (500, 502, 503, 504) and attempt < 1:
                time.sleep(2.0)
                continue
            msg = _error_text(e.body)
            if e.code == 401:
                raise NDTError("Upstox refused the token (HTTP 401%s): it may have expired (Analytics Tokens "
                               "last a year) or be mistyped. Generate a new one in Upstox Developer Apps > "
                               "Analytics." % (": " + msg if msg else ""))
            raise NDTError("Upstox answered HTTP %s for %s%s" % (e.code, path.split("?")[0], (": " + msg) if msg else ""))
    try:
        doc = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise NDTError("Upstox sent something that is not JSON for %s" % path)
    if doc.get("status") != "success":
        raise NDTError("Upstox: %s" % (_error_text(raw) or "request failed"))
    return doc


def _error_text(body):
    try:
        d = json.loads(body.decode("utf-8", "replace") if isinstance(body, bytes) else body)
        errs = d.get("errors") or []
        return "; ".join("%s" % (e.get("message") or e.get("errorCode")) for e in errs)[:200]
    except Exception:
        return ""


# ---------------------------------------------------------------- quotes

def _chunks(xs, n):
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def full_quotes(keys):
    """{instrument_key: quote} for up to any number of keys (500 a request).
    The response map is keyed 'NSE_EQ:SYMBOL'; this re-keys by instrument_token."""
    out = {}
    for batch in _chunks(list(keys), 500):
        doc = call("/v2/market-quote/quotes", {"instrument_key": ",".join(batch)})
        for _, q in (doc.get("data") or {}).items():
            k = q.get("instrument_token")
            if not k:
                continue
            last = q.get("last_price")
            chg = q.get("net_change")
            prev = round(last - chg, 2) if last is not None and chg is not None else None
            ltt = q.get("last_trade_time")
            when = None
            try:
                if ltt:
                    when = (datetime.datetime(1970, 1, 1) + datetime.timedelta(milliseconds=int(ltt)) +
                            datetime.timedelta(hours=5, minutes=30))
            except (TypeError, ValueError):
                when = None
            ohlc = q.get("ohlc") or {}
            out[k] = {"price": last, "prev_close": prev, "open": ohlc.get("open"), "high": ohlc.get("high"),
                      "low": ohlc.get("low"), "volume": q.get("volume"), "avg_price": q.get("average_price"),
                      "upper_circuit": q.get("upper_circuit_limit"), "lower_circuit": q.get("lower_circuit_limit"),
                      "time_ist": when.strftime("%Y-%m-%d %H:%M:%S") if when else None,
                      "symbol": q.get("symbol"), "source": "upstox"}
    return out


def ltp(keys):
    """{instrument_key: {price, prev_close, volume}} (500 a request)."""
    out = {}
    for batch in _chunks(list(keys), 500):
        doc = call("/v3/market-quote/ltp", {"instrument_key": ",".join(batch)})
        for _, q in (doc.get("data") or {}).items():
            k = q.get("instrument_token")
            if k:
                out[k] = {"price": q.get("last_price"), "prev_close": q.get("cp"), "volume": q.get("volume"),
                          "source": "upstox"}
    return out


# ---------------------------------------------------------------- candles

def _parse_candles(doc):
    bars = []
    for c in ((doc.get("data") or {}).get("candles") or []):
        try:
            t = ist_of_iso(c[0])
            o, h, l, cl = (float(x) for x in c[1:5])
        except (TypeError, ValueError, IndexError):
            continue
        bars.append({"t": t, "o": o, "h": h, "l": l, "c": cl, "v": int(c[5] or 0)})
    bars.sort(key=lambda b: b["t"])
    dedup = {}
    for b in bars:
        dedup[b["t"]] = b
    return [dedup[k] for k in sorted(dedup)]


def intraday(key, minutes=5):
    """Today's candles (oldest first). The last one may still be forming."""
    path = "/v3/historical-candle/intraday/%s/minutes/%d" % (urllib.parse.quote(key, safe=""), minutes)
    return _parse_candles(call(path))


def historical(key, unit, interval, to_date, from_date):
    """Past candles between two dates (inclusive), oldest first. Splits minute
    requests into month-sized pieces (the API's limit for 1-15 minute candles)."""
    if isinstance(to_date, str):
        to_date = datetime.date.fromisoformat(to_date)
    if isinstance(from_date, str):
        from_date = datetime.date.fromisoformat(from_date)
    if from_date > to_date:
        raise NDTError("from_date is after to_date")
    pieces = []
    if unit == "minutes" and interval <= 15:
        end = to_date
        while end >= from_date:
            start = max(from_date, end - datetime.timedelta(days=27))
            pieces.append((start, end))
            end = start - datetime.timedelta(days=1)
    else:
        pieces.append((from_date, to_date))
    bars = []
    for start, end in pieces:
        path = "/v3/historical-candle/%s/%s/%d/%s/%s" % (urllib.parse.quote(key, safe=""), unit, interval,
                                                        end.isoformat(), start.isoformat())
        bars.extend(_parse_candles(call(path)))
    dedup = {b["t"]: b for b in bars}
    return [dedup[k] for k in sorted(dedup)]


# ---------------------------------------------------------------- news, IPOs, fundamentals

def news(keys, page_size=50):
    """{instrument_key: [items]} for the last 7 days (30 keys a request)."""
    out = {}
    for batch in _chunks(list(keys), 30):
        doc = call("/v2/news", {"category": "instrument_keys", "instrument_keys": ",".join(batch),
                                "page_number": 1, "page_size": page_size})
        for k, items in (doc.get("data") or {}).items():
            out.setdefault(k.replace(":", "|") if "|" not in k else k, []).extend(items or [])
    return out


def ipos(status="open", issue_type=None, pages=3):
    out = []
    for p in range(1, pages + 1):
        params = {"status": status, "page_number": p, "records": 30}
        if issue_type:
            params["issue_type"] = issue_type
        doc = call("/v2/ipos", params)
        out.extend(doc.get("data") or [])
        meta = ((doc.get("meta_data") or {}).get("page") or {})
        if p >= int(meta.get("total_pages") or 1):
            break
    return out


def ipo_detail(ipo_id):
    return call("/v2/ipos/%s" % urllib.parse.quote(ipo_id, safe="")).get("data") or {}


def income_statement(isin, quarterly=True, consolidated=True):
    return call("/v2/fundamentals/%s/income-statement" % isin,
                {"time_period": "quarterly" if quarterly else "yearly",
                 "type": "consolidated" if consolidated else "standalone"}).get("data") or {}
