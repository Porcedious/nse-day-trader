"""Conviction-proportional position sizing for the paper plan (EXP-25). Pure functions, no I/O.

Rule (all numbers in PLAN below, every one overridable in config.json under "plan"):
  1. How much of the account to put at risk today depends on how much the layer trusts REAL models (not the coin):
        deploy = account * clamp(base + slope * (1 - coin_weight), 0, max_deploy)
     coin trust 83% -> about a quarter of the account; coin trust 50% -> about half (never above max_deploy).
  2. Candidates: every share the adaptive layer said BUY on; if none, the best `max_picks` by chance of profit after
     charges, but only if that chance is at least `probe_floor` (below it the honest answer is NO TRADE).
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
    "conviction_zero": 0.30,   # chance at which a pick would get zero weight
    "min_order": 1000.0,
    "min_price": 50.0,
}


def settings(cfg=None):
    s = dict(PLAN)
    s.update((cfg or {}).get("plan") or {})
    return s


def label(p):
    return "High" if p >= 0.55 else "Medium" if p >= 0.45 else "Low"


def deploy_fraction(coin_weight, s):
    return max(0.0, min(s["max_deploy"], s["base"] + s["slope"] * (1.0 - coin_weight)))


def size_picks(preds, coin_weight, account, cfg=None):
    """preds: the adaptive layer's first sealed predictions of the day. -> (picks, info).
    Each pick: symbol, price, units, amount, chance, label, tier, leaning (models up of 3), share_of_deploy."""
    s = settings(cfg)
    rows = [p for p in preds if p.get("price") and p.get("p_profit_adj") is not None
            and p["price"] >= s["min_price"] and p.get("group") != "market"]
    buys = sorted((p for p in rows if p.get("call") == "buy"), key=lambda p: -p["p_profit_adj"])
    best = max(rows, key=lambda p: p["p_profit_adj"]) if rows else None
    tier = "BUY" if buys else "TEST"
    if buys:
        cand = buys[:s["max_picks"]]
    else:
        cand = [p for p in sorted(rows, key=lambda p: -p["p_profit_adj"])[:s["max_picks"]]
                if p["p_profit_adj"] >= s["probe_floor"]]
    deploy = account * deploy_fraction(coin_weight, s)
    info = {"tier": tier, "deploy_rupees": round(deploy, 2), "deploy_fraction": round(deploy / account, 4) if account else 0,
            "coin_weight": round(coin_weight, 4), "best_symbol": best["symbol"] if best else None,
            "best_chance": round(best["p_profit_adj"], 4) if best else None}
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
                      "amount": round(units * p["price"], 2), "predicted": p.get("median"), "chance": round(p["p_profit_adj"], 4),
                      "label": label(p["p_profit_adj"]), "tier": tier, "leaning_up_of_3": lean,
                      "share_of_deploy": round(w / tot, 4)})
    return picks, info


def watch_list(preds, exclude, n=3, cfg=None):
    """The n shares the layer likes best (by chance of profit) that were NOT bought, for the plain-English message."""
    s = settings(cfg)
    rows = [p for p in preds if p.get("price") and p.get("p_profit_adj") is not None and p["price"] >= s["min_price"]
            and p.get("group") != "market" and p["symbol"] not in set(exclude)]
    rows.sort(key=lambda p: -p["p_profit_adj"])
    return [{"symbol": p["symbol"], "price": p["price"], "predicted": p.get("median"), "chance": round(p["p_profit_adj"], 4)} for p in rows[:n]]
