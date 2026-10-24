"""The stock universe and per-stock facts: Upstox instrument key, ISIN, tick size.

Sources (both public, no login):
  Upstox instrument master  https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz
      refreshed every trading day: instrument_key, ISIN, series (instrument_type),
      tick_size IN PAISE (10.0 = Rs 0.10), lot size, freeze quantity, and the F&O
      futures (which stocks have F&O: their intraday positions are squared off
      earlier by most brokers).
  NSE equity list           https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv
      every listed equity with its series. It leaves out ETFs, which the Upstox
      master files under EQ too.

The trading universe is NSE series EQ only: the series where intraday trading is
allowed. BE/BZ (trade-for-trade, delivery only) and SME series (SM/ST, traded in
lots) are left out, and a lookup of one of those says why. NSE's daily
sec_list.csv (ndt/surveillance.py) overrides the series here: a universe stock
that is not in series EQ today is refused by lookup() too.
"""

import csv
import datetime
import gzip
import io
import json
import os

from . import net
from .clock import now_ist
from .util import NDTError, cache_path, data_path, read_json, write_json

UPSTOX_MASTER = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
EQUITY_L = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
UNIVERSE = data_path("universe.json")
MASTER_CACHE = cache_path("upstox-nse-master.json.gz")
EQUITY_L_CACHE = cache_path("nse-equity-list.csv")
SERIES_WORDS = {
    "BE": "trade-for-trade (BE): delivery only, no intraday",
    "BZ": "trade-for-trade (BZ, non-compliant company): delivery only, no intraday",
    "SM": "SME platform (SM): traded in lots, most brokers allow no intraday",
    "ST": "SME platform (ST): traded in lots, most brokers allow no intraday",
}

_master = None
_universe = None


def _age_hours(path):
    if not os.path.exists(path):
        return None
    return (datetime.datetime.now().timestamp() - os.path.getmtime(path)) / 3600.0


def master(refresh=False, offline=None):
    """The Upstox NSE master as a list of dicts (cached; refreshed when older than 18 hours)."""
    global _master
    if _master is not None and not refresh:
        return _master
    path = offline or MASTER_CACHE
    age = _age_hours(path)
    if not offline and (refresh or age is None or age > 18) and not os.environ.get("NDT_OFFLINE"):
        try:
            raw = net.get(UPSTOX_MASTER, retries=1, timeout=60)
            os.makedirs(os.path.dirname(MASTER_CACHE), exist_ok=True)
            with open(MASTER_CACHE + ".tmp", "wb") as fh:
                fh.write(raw)
            os.replace(MASTER_CACHE + ".tmp", MASTER_CACHE)
        except NDTError as e:
            if not os.path.exists(path):
                raise NDTError("could not download the Upstox instrument list (%s); it is needed for "
                               "instrument keys and tick sizes" % e)
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            _master = json.load(fh)
    except (OSError, ValueError) as e:
        raise NDTError("the cached instrument list %s is unreadable: %s" % (path, e))
    return _master


def equity_list(refresh=False, offline=None):
    """NSE EQUITY_L.csv -> {isin: {symbol, name, series, listed}} (cached a week)."""
    path = offline or EQUITY_L_CACHE
    age = _age_hours(path)
    if not offline and (refresh or age is None or age > 24 * 7) and not os.environ.get("NDT_OFFLINE"):
        try:
            raw = net.nse().archive(EQUITY_L)
            os.makedirs(os.path.dirname(EQUITY_L_CACHE), exist_ok=True)
            with open(EQUITY_L_CACHE, "wb") as fh:
                fh.write(raw)
        except NDTError:
            if not os.path.exists(path):
                return None
    with open(path, encoding="utf-8", errors="replace") as fh:
        rows = list(csv.DictReader(io.StringIO(fh.read())))
    out = {}
    for r in rows:
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        isin = r.get("ISIN NUMBER")
        if isin:
            out[isin] = {"symbol": r.get("SYMBOL"), "name": r.get("NAME OF COMPANY"),
                         "series": r.get("SERIES"), "listed": r.get("DATE OF LISTING")}
    return out


def build_universe(refresh=False, master_file=None, equity_file=None):
    """Write data/universe.json and return it."""
    m = master(refresh, master_file)
    eql = equity_list(refresh, equity_file)
    fno = set()
    for i in m:
        if i.get("segment") == "NSE_FO" and i.get("instrument_type") == "FUT" and \
                i.get("underlying_type") == "EQUITY" and i.get("underlying_symbol"):
            fno.add(i["underlying_symbol"].upper())
    rows, counts = [], {"upstox_eq": 0, "kept": 0, "not_in_nse_equity_list": 0, "bad_tick": 0}
    for i in m:
        if i.get("segment") != "NSE_EQ" or i.get("instrument_type") != "EQ":
            continue
        counts["upstox_eq"] += 1
        isin = i.get("isin")
        if eql is not None:
            e = eql.get(isin)
            if not e:
                counts["not_in_nse_equity_list"] += 1    # ETFs and other non-equity EQ instruments
                continue
        tick = i.get("tick_size")
        if not isinstance(tick, (int, float)) or tick <= 0:
            counts["bad_tick"] += 1
            continue
        sym = str(i.get("trading_symbol") or "").upper()
        name = (eql or {}).get(isin, {}).get("name") or i.get("name") or ""
        rows.append({"symbol": sym, "name": name, "isin": isin, "key": i.get("instrument_key"),
                     "tick": round(float(tick) / 100.0, 2), "lot": int(i.get("lot_size") or 1),
                     "freeze_qty": i.get("freeze_quantity"), "fno": sym in fno,
                     "security_type": i.get("security_type")})
    rows.sort(key=lambda r: r["symbol"])
    counts["kept"] = len(rows)
    doc = {"created_by": "nse-day-trader", "as_of": now_ist().strftime("%Y-%m-%d %H:%M IST"),
           "sources": [UPSTOX_MASTER, EQUITY_L if eql is not None else None],
           "rule": "NSE series EQ (intraday allowed), in NSE's equity list (no ETFs)",
           "etf_filter": eql is not None, "counts": counts, "rows": rows}
    write_json(UNIVERSE, doc)
    global _universe
    _universe = None
    return doc


def universe(build_if_missing=True):
    """{symbol: row} from data/universe.json (built on first use, rebuilt daily)."""
    global _universe
    if _universe is not None:
        return _universe
    doc = read_json(UNIVERSE, "universe", required=False)
    stale = doc is None or _age_hours(UNIVERSE) is None or _age_hours(UNIVERSE) > 18
    if stale and build_if_missing and not os.environ.get("NDT_OFFLINE"):
        try:
            doc = build_universe()
        except NDTError:
            if doc is None:
                raise
    if doc is None:
        raise NDTError("no universe yet: run tools/scan.py universe")
    _universe = {r["symbol"]: r for r in doc.get("rows", [])}
    return _universe


def lookup(symbol, need_intraday=True):
    """The facts for one symbol. Raises with the reason when it cannot be day traded."""
    sym = symbol.upper()
    u = universe()
    if sym in u:
        if need_intraday:
            from . import surveillance      # today's NSE series overrides the universe file
            why = surveillance.series_block(sym)
            if why:
                raise NDTError(why)
        return u[sym]
    # not in the trading universe: say why, from the full master
    try:
        m = master()
    except NDTError:
        m = []
    for i in m:
        if i.get("segment") == "NSE_EQ" and str(i.get("trading_symbol", "")).upper() == sym:
            series = i.get("instrument_type")
            row = {"symbol": sym, "name": i.get("name"), "isin": i.get("isin"), "key": i.get("instrument_key"),
                   "tick": round(float(i.get("tick_size") or 5) / 100.0, 2), "lot": int(i.get("lot_size") or 1),
                   "series": series, "fno": False}
            if need_intraday and series != "EQ":
                raise NDTError("%s is in series %s: %s" % (sym, series, SERIES_WORDS.get(series, "not series EQ, "
                                                                                     "so no intraday")))
            if need_intraday:
                raise NDTError("%s is an ETF or not in NSE's equity list: this pack day trades listed stocks only" % sym)
            return row
    raise NDTError("%s is not an NSE-listed symbol today (check the spelling; renamed or demerged "
                   "companies get new symbols, e.g. TATAMOTORS became TMPV)" % sym)


def by_key(key):
    for r in universe().values():
        if r["key"] == key:
            return r
    return None
