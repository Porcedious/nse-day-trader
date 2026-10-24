"""Market context for a suggestion: NIFTY 50 and India VIX when it was made. A label, not a filter.

Source: https://www.nseindia.com/api/allIndices (NSE's index snapshot). Its "timestamp" is
NSE's time for the numbers ("23-Oct-2026 15:30"). Rows used: "NIFTY 50" (last,
percentChange, previousClose, open) and "INDIA VIX" (last, percentChange).
Checked 2026-10-24: NIFTY 50 22,600.00 (-0.39%), India VIX 16.76 (+6.32%) at 23-Oct-2026 15:30.

Stored only for LIVE suggestions: a --now or --at replay, or an --offline run, stores null,
because the index numbers now say nothing about a replayed moment. One fetch per run.
Nothing filters on it. Once tools/grade.py has a few weeks of grades, the data can show
whether long breakouts do worse on falling-NIFTY or high-VIX days; decide a filter then.

Daily context for tools/routine.py (labels too, stored in data/reviews/ so they can be tested later):
  global_cues()  Yahoo daily closes: S&P 500 (^GSPC), Nasdaq (^IXIC), Nikkei 225 (^N225), Hang Seng
                 (^HSI), WTI crude (CL=F), USD/INR (USDINR=X): last close and % vs the one before
  flows()        NSE /api/fiidiiTradeReact: FII/FPI and DII cash-market buy, sell and net (Rs crore),
                 for the latest day NSE has (provisional figures)
"""

import os

from . import net
from .clock import now_ist
from .util import NDTError

ALL_INDICES = "allIndices"
_ctx = {}
last_error = None


def parse(doc, fetched_ist=None):
    """allIndices JSON -> {nifty, nifty_pct, nifty_prev_close, nifty_open, vix, vix_pct, nse_time, ...} or None."""
    rows = {str(x.get("index") or "").upper(): x for x in (doc or {}).get("data") or [] if isinstance(x, dict)}
    n, v = rows.get("NIFTY 50"), rows.get("INDIA VIX")
    if not n or n.get("last") is None:
        return None
    return {"nifty": n.get("last"), "nifty_pct": n.get("percentChange"), "nifty_prev_close": n.get("previousClose"),
            "nifty_open": n.get("open"), "vix": (v or {}).get("last"), "vix_pct": (v or {}).get("percentChange"),
            "nse_time": (doc or {}).get("timestamp"), "fetched_ist": fetched_ist, "source": "NSE allIndices"}


def context(live=True, fetch=None):
    """The context now, or None for a replay or when NSE does not answer (last_error says why)."""
    global last_error
    if not live:
        return None
    if fetch is None and os.environ.get("NDT_OFFLINE"):
        last_error = "offline"
        return None
    if "now" in _ctx and fetch is None:
        return _ctx["now"]
    try:
        doc = fetch() if fetch else net.nse().api(ALL_INDICES)
        ctx = parse(doc, now_ist().strftime("%Y-%m-%d %H:%M:%S"))
        last_error = None if ctx else "NSE allIndices had no NIFTY 50 row"
    except NDTError as e:
        ctx, last_error = None, str(e)
    if fetch is None:
        _ctx["now"] = ctx
    return ctx


def for_run(now_flag=None, offline=None, at=None, fetch=None):
    """Context for a tool run: live only with no --now, no --offline and no --at."""
    return context(not (now_flag or offline or at), fetch)


def label(ctx, replay=False):
    if ctx:
        return "Market: NIFTY 50 %s (%s), India VIX %s (%s), NSE %s. A label, not a filter." % (
            _num(ctx["nifty"]), _pct(ctx.get("nifty_pct")), _num(ctx.get("vix")), _pct(ctx.get("vix_pct")),
            ctx.get("nse_time") or "time unknown")
    if replay:
        return "Market context not stored: this is a replay (--now/--at/--offline)."
    return "Market context not stored: %s." % (last_error or "NSE allIndices unavailable")


def _num(x):
    return "n/a" if x is None else "{:,.2f}".format(float(x))


def _pct(x):
    return "n/a" if x is None else "%+.2f%%" % float(x)


GLOBAL = (("S&P 500", "^GSPC"), ("Nasdaq", "^IXIC"), ("Nikkei 225", "^N225"), ("Hang Seng", "^HSI"),
          ("WTI crude", "CL=F"), ("USD/INR", "USDINR=X"))


def _quote(x):
    import urllib.parse
    return urllib.parse.quote(x, safe="")


def global_cues(fetch=None):
    """[{name, symbol, last, prev, pct, date}] from Yahoo daily bars (free, unofficial). Errors are skipped."""
    from . import yahoo
    from .clock import ist_of_ts
    import json
    out = []
    for name, ys in GLOBAL:
        try:
            raw = fetch(ys) if fetch else yahoo._get("/v8/finance/chart/%s?range=5d&interval=1d" % _quote(ys))
            r = json.loads(raw)["chart"]["result"][0]
            closes = [c for c in (r["indicators"]["quote"][0].get("close") or []) if c is not None]
            ts = [t for t, c in zip(r.get("timestamp") or [], r["indicators"]["quote"][0].get("close") or []) if c is not None]
            if len(closes) < 2:
                continue
            out.append({"name": name, "symbol": ys, "last": round(closes[-1], 4), "prev": round(closes[-2], 4),
                        "pct": round(100 * (closes[-1] / closes[-2] - 1), 2),
                        "date": ist_of_ts(ts[-1]).date().isoformat() if ts else None})
        except (NDTError, ValueError, KeyError, IndexError, TypeError):
            continue
    return out


def flows(fetch=None):
    """FII/FPI and DII cash flows from NSE: [{category, date, buy, sell, net}] in Rs crore, or [] on failure."""
    try:
        doc = fetch() if fetch else net.nse().api("fiidiiTradeReact", "https://www.nseindia.com/reports/fii-dii")
    except NDTError:
        return []
    out = []
    for x in doc if isinstance(doc, list) else []:
        try:
            out.append({"category": x.get("category"), "date": x.get("date"), "buy": float(x["buyValue"]),
                        "sell": float(x["sellValue"]), "net": float(x["netValue"])})
        except (KeyError, TypeError, ValueError):
            continue
    return out
