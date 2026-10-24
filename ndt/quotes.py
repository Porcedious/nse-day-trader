"""Latest prices for a few stocks, from Upstox (live) or Yahoo (delayed), and data/prices.json.

data/prices.json: {"as_of": IST, "prices": {SYM: price}, "detail": {SYM: {prev_close, time_ist,
fetched_ist, upper_circuit, lower_circuit, source}}}. nse-budget and nse-risk only use a price
whose time is under 15 minutes old.
"""

from . import upstox, yahoo
from .clock import now_ist
from .instruments import lookup
from .util import NDTError, data_path, read_json, write_json

PRICES = data_path("prices.json")


def get(symbols, source="auto"):
    """({SYM: quote}, [errors])."""
    symbols = [s.upper() for s in symbols if s]
    quotes, errors = {}, []
    use_upstox = (source == "upstox") or (source == "auto" and upstox.has_token())
    if use_upstox:
        keys = {}
        for s in symbols:
            try:
                keys[lookup(s, need_intraday=False)["key"]] = s
            except NDTError as e:
                errors.append(str(e))
        if keys:
            try:
                got = upstox.full_quotes(list(keys))
                for k, q in got.items():
                    s = keys.get(k)
                    if s and q.get("price") is not None:
                        quotes[s] = dict(q, symbol=s)
                for k, s in keys.items():
                    if s not in quotes:
                        errors.append("Upstox returned no quote for %s" % s)
            except NDTError as e:
                errors.append("Upstox quotes: %s (falling back to Yahoo)" % e)
                use_upstox = False
    if not use_upstox:
        for s in symbols:
            if s in quotes:
                continue
            try:
                c = yahoo.chart(s, "1d", "5m")
                if c.get("price") is None:
                    raise NDTError("Yahoo has no price for %s" % s)
                quotes[s] = {"symbol": s, "price": round(float(c["price"]), 2), "prev_close": c.get("prev_close"),
                             "time_ist": c["data_time"].strftime("%Y-%m-%d %H:%M:%S") if c.get("data_time") else None,
                             "upper_circuit": None, "lower_circuit": None, "source": "yahoo"}
            except NDTError as e:
                errors.append(str(e))
    return quotes, errors


def write(quotes):
    old = read_json(PRICES, "prices", required=False, default={}) or {}
    prices, detail = dict(old.get("prices", {})), dict(old.get("detail", {}))
    stamp = now_ist().strftime("%Y-%m-%d %H:%M:%S")
    for s, q in quotes.items():
        prices[s] = q["price"]
        detail[s] = {"prev_close": q.get("prev_close"), "time_ist": q.get("time_ist"), "fetched_ist": stamp,
                     "upper_circuit": q.get("upper_circuit"), "lower_circuit": q.get("lower_circuit"),
                     "source": q.get("source")}
    doc = {"as_of": stamp + " IST", "note": "Latest prices for alerts and size checks. The broker's price is the one "
                                            "that fills. Yahoo prices are delayed.", "prices": prices, "detail": detail}
    write_json(PRICES, doc)
    return doc
