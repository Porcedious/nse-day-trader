"""The pure update maths of the adaptive layer (EXP-24; EXPERIMENTS.md has the registered recipe). No file or
network access here: tools/adaptive.py does the reading, sealing and grading, and calls these.

Everything that "learns" is a number in a state dict; the rules that move the numbers are these functions and are
frozen. State shape: {"weights": {member: w}, "m90": {group: M}, "m50": {group: M}, "threshold": float|None,
"ledger": [{"day", "p", "net"}, ...]}."""

import math

from .rules import quantile, tick_round

MEMBERS = ("coin", "hist250", "morn250", "kronos")
FIXED_SHARE = 0.02
M_MIN, M_MAX = 0.5, 3.0
TARGET_MISS = {"m90": 0.10, "m50": 0.50}
MIN_GROUP_FORECASTS = 5
CANDIDATES = (0.50, 0.55, 0.60, 0.65, 0.70)
LEDGER_DAYS = 60
MIN_BUYS = 30
MIN_T = 1.0
DEFAULT_THRESHOLD = 0.60
GROUPS = ("market", "panel", "under")


def combine(p_members, weights):
    """Weighted chance over the members PRESENT (a missing member's weight is shared out pro rata)."""
    have = [m for m in p_members if p_members[m] is not None and m in weights]
    tot = sum(weights[m] for m in have)
    if not have or tot <= 0:
        return 0.5
    return sum(weights[m] * p_members[m] for m in have) / tot


def hedge_update(weights, losses, eta, share=FIXED_SHARE):
    """w *= exp(-eta * loss) for members with a loss today, normalise, then the fixed share keeps every weight
    at least share / N so a member can recover after a bad spell."""
    w = {m: weights[m] * (math.exp(-eta * losses[m]) if losses.get(m) is not None else 1.0) for m in weights}
    tot = sum(w.values()) or 1.0
    n = len(w)
    return {m: (1 - share) * (w[m] / tot) + share / n for m in w}


def range_multiplier_update(m, miss, kind, g, n):
    """M *= exp(G * (miss - target)), clipped; unchanged when the group had fewer than MIN_GROUP_FORECASTS."""
    if n < MIN_GROUP_FORECASTS:
        return m
    return min(M_MAX, max(M_MIN, m * math.exp(g * (miss - TARGET_MISS[kind]))))


def apply_range(price, logs, m90, m50):
    """-> (median, band50, band90) prices, rounded to the tick. Widths scale around the median in log space."""
    med = quantile(logs, 0.5)

    def band(q_lo, q_hi, m):
        lo, hi = quantile(logs, q_lo), quantile(logs, q_hi)
        return [tick_round(price * math.exp(med + m * (lo - med))), tick_round(price * math.exp(med + m * (hi - med)))]
    return tick_round(price * math.exp(med)), band(0.25, 0.75, m50), band(0.05, 0.95, m90)


def _t(xs):
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / n
    sd = (sum((x - m) ** 2 for x in xs) / (n - 1)) ** 0.5
    return m / (sd / n ** 0.5) if sd else None


def choose_threshold(ledger):
    """The lowest candidate c with >= MIN_BUYS forecasts at or above it, positive net rupees and t >= MIN_T over
    days; None (NO BUY for everyone) when no candidate qualifies. `ledger` = the last LEDGER_DAYS days' first-run
    rows [{"day", "p", "net"}]."""
    days = sorted({r["day"] for r in ledger})[-LEDGER_DAYS:]
    keep = set(days)
    rows = [r for r in ledger if r["day"] in keep]
    for c in CANDIDATES:
        sel = [r for r in rows if r["p"] >= c]
        if len(sel) < MIN_BUYS:
            continue
        by_day = {}
        for r in sel:
            by_day[r["day"]] = by_day.get(r["day"], 0.0) + r["net"]
        t = _t(list(by_day.values()))
        if sum(r["net"] for r in sel) > 0 and t is not None and t >= MIN_T:
            return c
    return None


def trim_ledger(ledger):
    days = sorted({r["day"] for r in ledger})[-LEDGER_DAYS:]
    keep = set(days)
    return [r for r in ledger if r["day"] in keep]


def update_state(state, day_rows, eta, g):
    """One evening's update from the day's graded rows (each: group, p {member: chance}, brier {member: x},
    in50, in90, first_run, p_profit_adj, net). Returns the new state (the input is not changed) and a record of what
    moved. Used by the live `update` AND by the backtest, so the two cannot drift apart."""
    new = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in state.items()}
    losses = {}
    for m in new["weights"]:
        xs = [r["brier"][m] for r in day_rows if r["brier"].get(m) is not None]
        losses[m] = sum(xs) / len(xs) if xs else None
    new["weights"] = hedge_update(state["weights"], losses, eta)
    miss = {"m90": {}, "m50": {}}
    for grp in GROUPS:
        rows = [r for r in day_rows if r["group"] == grp]
        for kind, flag in (("m90", "in90"), ("m50", "in50")):
            if rows:
                miss[kind][grp] = sum(1 for r in rows if not r[flag]) / len(rows)
                new[kind][grp] = range_multiplier_update(state[kind][grp], miss[kind][grp], kind, g, len(rows))
    day = day_rows[0]["day"] if day_rows and "day" in day_rows[0] else None
    first = [{"day": r["day"], "p": r["p_profit_adj"], "net": r["net"]} for r in day_rows
             if r.get("first_run") and r.get("net") is not None]
    new["ledger"] = trim_ledger(list(state.get("ledger", [])) + first)
    new["threshold"] = choose_threshold(new["ledger"])
    record = {"day": day, "weights": new["weights"], "m90": new["m90"], "m50": new["m50"],
              "threshold": new["threshold"], "losses": losses, "miss": miss}
    return new, record


def fresh_state(settings):
    return {"experiment": "EXP-24", "version": 1, "settings": settings,
            "weights": {m: 1.0 / len(MEMBERS) for m in MEMBERS},
            "m90": {g: 1.0 for g in GROUPS}, "m50": {g: 1.0 for g in GROUPS},
            "threshold": DEFAULT_THRESHOLD, "ledger": [], "updated_through": None, "history": []}
