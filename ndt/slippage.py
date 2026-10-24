"""Slippage: a market order fills worse than the price you planned at.

config "slippage", per share and per order leg: the LARGER of N ticks and N basis
points (1 bp = 0.01%) of that leg's price, rounded UP to a whole tick (fills are on
the tick). Defaults:
  entry   entry_ticks 1, entry_bps 2    a MARKET buy fills above the plan's entry
  stop    stop_ticks 2, stop_bps 5      the SL-M stop sells at market, below the stop
  target  target_ticks 0                the LIMIT target sells at its price or better
A LIMIT entry fills at its limit or better: no entry slippage. A market exit (flat-by,
flatten) uses the entry values: it is an ordinary market order.
Example: RELIANCE at 1,196.50 (tick 0.10): entry max(0.10, 0.24) -> 0.30;
stop at 1,192.30: max(0.20, 0.60) -> 0.60.

The tools that use it (exit, size, check, timemachine, ticket paper fills) all
call trade_money()/max_qty() here, so their max-loss numbers agree, and each prints
assumption() where it uses it. A gap through the stop can fill far worse still.
"""

from decimal import Decimal, ROUND_CEILING

from . import costs
from .util import D, NDTError

DEFAULT = {"entry_ticks": 1, "entry_bps": 2, "stop_ticks": 2, "stop_bps": 5, "target_ticks": 0}
LEGS = ("entry", "stop", "target")


def rates(cfg=None):
    r = dict(DEFAULT)
    r.update((cfg or {}).get("slippage") or {})
    for k, v in r.items():
        try:
            if float(v) < 0:
                raise ValueError
        except (TypeError, ValueError):
            raise NDTError("config slippage %s must be a number 0 or above, not %r" % (k, v))
    return r


def amount(price, tick, leg, cfg=None):
    """Rupees per share for one leg: max(ticks x tick, bps x price), rounded up to the tick."""
    r = rates(cfg)
    t = D(tick)
    if t <= 0:
        raise NDTError("tick size must be above 0, got %s" % tick)
    raw = max(D(r.get(leg + "_ticks", 0)) * t, D(price) * D(r.get(leg + "_bps", 0)) / Decimal(10000))
    n = (raw / t).quantize(Decimal(1), rounding=ROUND_CEILING)
    return float(n * t)


def fills(entry, stop, target, tick, cfg=None, market_entry=True):
    """Expected fill prices: entry (+ slippage if market), stop (- slippage), target (- slippage)."""
    e = amount(entry, tick, "entry", cfg) if market_entry else 0.0
    s = amount(stop, tick, "stop", cfg)
    t = amount(target, tick, "target", cfg) if target else 0.0
    return {"entry": round(entry + e, 2), "stop": round(stop - s, 2), "target": round(target - t, 2) if target else None,
            "per_share": {"entry": e, "stop": s, "target": t}, "market_entry": bool(market_entry)}


def exit_fill(price, tick, cfg=None, leg="entry"):
    """A market sell at `price` (flat-by, flatten): price minus that leg's slippage
    (with zero slippage the price comes back unchanged)."""
    a = amount(price, tick, leg, cfg)
    return round(price - a, 2) if a else price


def trade_money(qty, entry, stop, target, tick, cfg=None, market_entry=True):
    """Rupees for qty shares at the stop and at the target, after charges AND slippage."""
    f = fills(entry, stop, target, tick, cfg, market_entry)
    q = float(qty)
    ch_s = costs.round_trip(qty, f["entry"], f["stop"], cfg)["total"] if q else 0.0
    out = {"qty": qty, "fills": f, "charges_at_stop": ch_s,
           "slippage_at_stop": round(q * (f["per_share"]["entry"] + f["per_share"]["stop"]), 2),
           "loss_net": round(q * (f["entry"] - f["stop"]) + ch_s, 2)}
    if target:
        ch_t = costs.round_trip(qty, f["entry"], f["target"], cfg)["total"] if q else 0.0
        out.update(charges_at_target=ch_t,
                   slippage_at_target=round(q * (f["per_share"]["entry"] + f["per_share"]["target"]), 2),
                   win_net=round(q * (f["target"] - f["entry"]) - ch_t, 2))
    return out


def max_qty(max_loss, entry, stop, tick, cfg=None, market_entry=True):
    """The most whole shares whose loss at the stop, with charges and slippage, fits max_loss."""
    f = fills(entry, stop, None, tick, cfg, market_entry)
    risk = f["entry"] - f["stop"]
    if risk <= 0:
        return 0
    q = int(float(max_loss) // risk)
    while q > 0 and trade_money(q, entry, stop, None, tick, cfg, market_entry)["loss_net"] > float(max_loss) + 1e-9:
        q -= 1
    return max(q, 0)


def assumption(cfg=None, f=None):
    """One line: the rule, and the per-share amounts when fills are given."""
    r = rates(cfg)
    rule = ("slippage assumed: market entry max(%s tick, %s bp), SL-M stop max(%s ticks, %s bp), target %s ticks, "
            "flat-by exit as a market order" % (_n(r["entry_ticks"]), _n(r["entry_bps"]), _n(r["stop_ticks"]),
                                                _n(r["stop_bps"]), _n(r["target_ticks"])))
    if f:
        p = f["per_share"]
        rule += " = %s +%.2f, stop -%.2f, target -%.2f a share" % (
            "entry" if f.get("market_entry", True) else "limit entry (none)", p["entry"], p["stop"], p["target"])
    return rule


def _n(x):
    x = float(x)
    return str(int(x)) if x == int(x) else ("%.2f" % x).rstrip("0").rstrip(".")
