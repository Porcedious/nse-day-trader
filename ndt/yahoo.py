"""Yahoo Finance charts for NSE stocks (SYMBOL.NS): free, unofficial, can lag.

Used when there is no Upstox token, and for the whole-market scans (the spark
endpoint returns 20 stocks a request; Upstox candles are one stock a request).

Quirks of Yahoo's NSE intraday data, measured on 60 days of RELIANCE 5-minute
bars (2026-07-29 to 2026-10-23), and how this module handles them:
  * the 09:15 bar has volume 0 on 58 of 60 days (the opening auction volume is
    missing): its volume is reported as unknown (None), never as 0;
  * from 15:15 the bars are not trades: 15:20 was empty on 57 of 60 days and
    the 15:25 bar carries NSE's official closing price (a 15:00-15:30 average)
    with the whole closing volume. Bars starting at or after 15:15 are dropped;
  * the last bar of a live day can be the live tick (off the 5-minute grid):
    dropped;
  * prices carry float noise (1194.300048828125): rounded to the paisa.
Yahoo's meta.chartPreviousClose is the close BEFORE THE RANGE (three months ago
for range=3mo), so a previous close is only taken from a 1-day chart.
"""

import json
import urllib.parse

from . import net
from .clock import ist_of_ts
from .util import NDTError

HOSTS = ("https://query2.finance.yahoo.com", "https://query1.finance.yahoo.com")
SPARK_MAX = 20
TAIL_CUTOFF = (15, 15)     # Yahoo NSE bars from 15:15 on are not real trading bars


def ysym(symbol):
    return symbol.upper() + ".NS"


def _get(path):
    last = None
    for host in HOSTS:
        try:
            return net.get(host + path, {"User-Agent": net.YAHOO_UA, "Accept": "application/json"},
                           retries=1, backoff=4.0)
        except net.HTTPError as e:
            last = e
            if e.code == 404 and e.body.strip().startswith(b"{"):
                return e.body
            if e.code in (429, 500, 502, 503, 504) or e.code is None:
                continue
            raise NDTError("Yahoo answered HTTP %s for %s" % (e.code, path.split("?")[0]))
    raise NDTError("Yahoo did not answer (%s): wait a minute and try again" % last)


def _r(x):
    return None if x is None else round(float(x), 2)


def series(result, interval_s=None, intraday=True):
    """A Yahoo chart result -> {symbol, meta, bars[{t(IST start), o,h,l,c,v}], dropped}."""
    meta = result.get("meta") or {}
    q = ((result.get("indicators") or {}).get("quote") or [{}])[0] or {}
    ts = result.get("timestamp") or []

    def col(k):
        v = q.get(k)
        return v if isinstance(v, list) else [None] * len(ts)
    o, h, l, c, v = col("open"), col("high"), col("low"), col("close"), col("volume")
    bars, dropped = [], {"no_price": 0, "off_grid": 0, "tail": 0}
    for i, t in enumerate(ts):
        cl = c[i] if i < len(c) else None
        if t is None or cl is None:
            dropped["no_price"] += 1
            continue
        when = ist_of_ts(t)
        if intraday:
            if interval_s and int(t) % interval_s:
                dropped["off_grid"] += 1
                continue
            if (when.hour, when.minute) >= TAIL_CUTOFF:
                dropped["tail"] += 1
                continue
        vol = v[i] if i < len(v) else None
        if intraday and when.hour == 9 and when.minute == 15 and not vol:
            vol = None                 # opening-auction volume missing in Yahoo's NSE data
        oo = o[i] if i < len(o) and o[i] is not None else cl
        hh = h[i] if i < len(h) and h[i] is not None else max(cl, oo)
        ll = l[i] if i < len(l) and l[i] is not None else min(cl, oo)
        bars.append({"t": when, "o": _r(oo), "h": _r(hh), "l": _r(ll), "c": _r(cl),
                     "v": None if vol is None else int(vol)})
    dedup = {b["t"]: b for b in bars}
    return {"symbol": str(meta.get("symbol") or "").upper().replace(".NS", ""), "meta": meta,
            "bars": [dedup[k] for k in sorted(dedup)], "dropped": dropped}


def chart(symbol, rng="1d", interval="5m", text=None):
    """One stock's chart. `text` = a saved response (tests/offline)."""
    if text is None:
        text = _get("/v8/finance/chart/%s?range=%s&interval=%s" % (ysym(symbol), rng, interval))
    try:
        doc = json.loads(text.decode("utf-8") if isinstance(text, bytes) else text)
        res = doc["chart"]["result"]
    except (ValueError, KeyError, TypeError):
        raise NDTError("Yahoo returned something unexpected for %s" % symbol)
    if not res:
        err = (doc.get("chart") or {}).get("error") or {}
        raise NDTError("Yahoo has no data for %s: %s" % (symbol, err.get("description") or "unknown symbol"))
    step = {"1m": 60, "5m": 300, "15m": 900}.get(interval)
    s = series(res[0], step, intraday=interval.endswith("m"))
    meta = s["meta"]
    s["data_time"] = ist_of_ts(meta["regularMarketTime"]) if meta.get("regularMarketTime") else None
    s["prev_close"] = meta.get("chartPreviousClose") if rng == "1d" else None
    s["price"] = meta.get("regularMarketPrice")
    s["source"] = "yahoo"
    return s


def spark(symbols, rng="3mo", interval="1d", text=None):
    """{SYMBOL: series} for up to 20 symbols in one request (closes only)."""
    if text is None:
        if len(symbols) > SPARK_MAX:
            raise NDTError("spark takes at most %d symbols" % SPARK_MAX)
        # "&" in a symbol (M&M, J&KBANK) must be %26, or it ends the query and the whole batch fails
        text = _get("/v7/finance/spark?symbols=%s&range=%s&interval=%s" % (
            ",".join(urllib.parse.quote(ysym(s), safe=".") for s in symbols), rng, interval))
    doc = json.loads(text.decode("utf-8") if isinstance(text, bytes) else text)
    sp = doc.get("spark") if isinstance(doc, dict) else None
    if not isinstance(sp, dict):
        raise NDTError("Yahoo's spark answer is not the shape this tool knows")
    out = {}
    step = {"1m": 60, "5m": 300, "15m": 900}.get(interval)
    for item in sp.get("result") or []:
        resp = item.get("response") or []
        if not resp:
            continue
        sym = str(item.get("symbol") or "").upper().replace(".NS", "")
        s = series(resp[0], step, intraday=interval.endswith("m"))
        s["price"] = (resp[0].get("meta") or {}).get("regularMarketPrice")
        s["volume"] = (resp[0].get("meta") or {}).get("regularMarketVolume")
        rmt = (resp[0].get("meta") or {}).get("regularMarketTime")
        s["data_time"] = ist_of_ts(rmt) if rmt else None
        out[sym] = s
    return out
