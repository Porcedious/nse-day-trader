"""Conviction-proportional position sizing for the paper plan (EXP-25). Pure functions, no I/O.

Rule (all numbers in PLAN below, every one overridable in config.json under "plan"):
  1. How much of the account to put at risk today depends on how much the layer trusts REAL models (not the coin):
        deploy = account * clamp(base + slope * (1 - coin_weight), 0, max_deploy)
     coin trust 83% -> about a quarter of the account; coin trust 50% -> about half (never above max_deploy).
  2. Candidates: a share must pass ALL of these, otherwise the honest answer is NO TRADE (invest Rs 0):
        - the model's own price guess is above today's price by more than `min_edge` (charges are about 0.26%), AND
        - the chance of profit after charges is at least `probe_floor`  (guess and chance must agree), AND
        - enough rupees trade in it every day (`min_value_cr`, when the list says), AND
        - it was not already picked `max_repeat` days in a row, unless today's signal is clearly stronger.
     Of those, the adaptive BUY calls if there are any, else the best by chance; at most `max_picks`.
  3. Each candidate's share of `deploy` is proportional to (chance - conviction_zero): more confidence, more shares;
     low confidence, few shares. No single share may exceed `max_one` of the account.
  4. Units = whole shares; a pick under `min_order` rupees is dropped. Selling is at 15:15, as every graded forecast.

The chance used is p_profit_adj: the layer's own estimate that a Rs 5,000 buy now ends in profit AFTER charges.
Measurement and paper practice only. Nothing here places an order. Not advice.
"""

import math

PLAN = {
    "account": 25000.0,        # paper account at the start
    "base": 0.10,              # fraction deployed even with all trust on the coin
    "slope": 0.90,             # extra fraction per unit of trust in real models
    "max_deploy": 0.50,        # never more than half the account in one day
    "max_one": 0.20,           # never more than a fifth of the account in one share
    "max_picks": 3,           # fewer trades: every trade costs about Rs 13 for sure
    "probe_floor": 0.45,       # below this chance of profit: no trade at all (was 0.40)
    "min_edge": -0.004,        # LEARNING MODE (paper money): guess may be at most 0.4% below the price. Strict profit rule = 0.003 (guess beats the ~0.26% charges)
    "max_repeat": 2,           # same share picked this many days in a row: skip it unless the signal is clearly stronger
    "repeat_chance": 0.55,     # ... "clearly stronger" = chance at least this ...
    "repeat_edge": 0.006,      # ... AND guess at least this far above the price
    "min_value_cr": 5.0,       # median daily traded value, Rs crore; thinner shares are skipped (when the list tells)
    "max_adverse": 0.03,       # paper loss guard: assume a bad day moves a pick 3% against us ...
    "conviction_zero": 0.30,   # chance at which a pick would get zero weight
    "min_order": 1000.0,
    "min_price": 50.0,
    "max_daily_loss": 1500.0,  # ... and scale the plan down so that bad day costs no more than this (config.json)
    "slippage_pct": 0.07,      # paper fills are worse than the screen price by this % on each side (buy higher, sell lower)
}


def settings(cfg=None):
    s = dict(PLAN)
    if (cfg or {}).get("max_daily_loss_inr"):
        s["max_daily_loss"] = float(cfg["max_daily_loss_inr"])      # the one daily-loss number the owner already set
    s.update((cfg or {}).get("plan") or {})
    return s


def label(p):
    return "High" if p >= 0.55 else "Medium" if p >= 0.45 else "Low"


def deploy_fraction(coin_weight, s):
    return max(0.0, min(s["max_deploy"], s["base"] + s["slope"] * (1.0 - coin_weight)))


def edge(p):
    """How far the model's own price guess is above today's price (0.01 = 1% up). None when there is no guess."""
    m, px = p.get("median"), p.get("price")
    return (m / px - 1.0) if (m and px) else None


def size_picks(preds, coin_weight, account, cfg=None, streaks=None, liquidity=None):
    """preds: the adaptive layer's first sealed predictions of the day. -> (picks, info).
    streaks: {symbol: days in a row it was picked up to yesterday}; liquidity: {symbol: median daily value, Rs crore}.
    Each pick: symbol, price, units, amount, chance, label, tier, leaning (models up of 3), share_of_deploy."""
    s = settings(cfg)
    streaks, liquidity = streaks or {}, liquidity or {}
    rows = [p for p in preds if p.get("price") and p.get("p_profit_adj") is not None
            and p["price"] >= s["min_price"] and p.get("group") != "market"]
    best = max(rows, key=lambda p: p["p_profit_adj"]) if rows else None
    why = {}

    def ok(p):
        e = edge(p)
        sym = p["symbol"]
        if p["p_profit_adj"] < s["probe_floor"]:
            why[sym] = "chance below %.0f%%" % (100 * s["probe_floor"])
        elif e is None or e <= s["min_edge"]:
            why[sym] = "model's own guess is not above the price by enough (charges ~0.26%)"
        elif sym in liquidity and liquidity[sym] < s["min_value_cr"]:
            why[sym] = "too thinly traded"
        elif streaks.get(sym, 0) >= s["max_repeat"] and not (p["p_profit_adj"] >= s["repeat_chance"] and e >= s["repeat_edge"]):
            why[sym] = "already picked %d days in a row" % streaks[sym]
        else:
            return True
        return False

    good = sorted((p for p in rows if ok(p)), key=lambda p: -p["p_profit_adj"])
    buys = [p for p in good if p.get("call") == "buy"]
    tier = "BUY" if buys else "TEST"
    cand = (buys or good)[:s["max_picks"]]
    deploy = account * deploy_fraction(coin_weight, s)
    info = {"tier": tier, "deploy_rupees": round(deploy, 2), "deploy_fraction": round(deploy / account, 4) if account else 0,
            "coin_weight": round(coin_weight, 4), "best_symbol": best["symbol"] if best else None,
            "best_chance": round(best["p_profit_adj"], 4) if best else None, "skipped": why}
    wts = [max(0.0, p["p_profit_adj"] - s["conviction_zero"]) for p in cand]
    tot = sum(wts)
    picks = []
    if tot <= 0:
        return picks, info
    for p, w in zip(cand, wts):
        amt = min(deploy * w / tot, account * s["max_one"])
        units = int(math.floor(amt / p["price"]))
        if units < 1 or units * p["price"] < s["min_order"]:
            continue
        m = p.get("members") or {}
        lean = sum(1 for k in ("hist250", "morn250", "kronos") if (m.get(k) or 0.5) > 0.5)
        picks.append({"symbol": p["symbol"], "group": p.get("group"), "price": p["price"], "units": units,
                      "amount": round(units * p["price"], 2), "predicted": p.get("median"), "guess_chance": p.get("guess_chance"), "chance": round(p["p_profit_adj"], 4),
                      "label": label(p["p_profit_adj"]), "tier": tier, "leaning_up_of_3": lean,
                      "share_of_deploy": round(w / tot, 4)})
    risk = sum(p["amount"] for p in picks) * s["max_adverse"]
    if picks and risk > s["max_daily_loss"]:
        k = s["max_daily_loss"] / risk
        for p in picks:
            p["units"] = int(math.floor(p["units"] * k))
            p["amount"] = round(p["units"] * p["price"], 2)
        picks = [p for p in picks if p["units"] >= 1]
        info["loss_guard"] = "scaled down to %.0f%% so a bad day (-%.0f%%) costs at most Rs %d" % (100 * k, 100 * s["max_adverse"], s["max_daily_loss"])
    return picks, info


def random_control(preds, n, day, cfg=None, liquidity=None):
    """n random shares (same price/liquidity rules, no model signal), picked the same way every time for a given day.
    Used as a yardstick: the model's picks must beat these to mean anything."""
    import hashlib
    import random
    s = settings(cfg)
    liquidity = liquidity or {}
    rows = sorted((p for p in preds if p.get("price") and p["price"] >= s["min_price"] and p.get("group") != "market"
                   and liquidity.get(p["symbol"], s["min_value_cr"]) >= s["min_value_cr"]), key=lambda p: p["symbol"])
    rnd = random.Random(int(hashlib.sha256(("control-" + day).encode()).hexdigest()[:12], 16))
    return rnd.sample(rows, min(n, len(rows)))


def watch_list(preds, exclude, n=3, cfg=None):
    """The n shares the layer likes best (by chance of profit) that were NOT bought, for the plain-English message."""
    s = settings(cfg)
    rows = [p for p in preds if p.get("price") and p.get("p_profit_adj") is not None and p["price"] >= s["min_price"]
            and p.get("group") != "market" and p["symbol"] not in set(exclude)]
    rows.sort(key=lambda p: -p["p_profit_adj"])
    return [{"symbol": p["symbol"], "price": p["price"], "predicted": p.get("median"), "guess_chance": p.get("guess_chance"), "chance": round(p["p_profit_adj"], 4)} for p in rows[:n]]
