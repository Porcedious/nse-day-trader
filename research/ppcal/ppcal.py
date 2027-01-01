#!/usr/bin/env python3
"""EXP-30a: is the bot's 'chance a buy ends in profit' (p_profit_adj) any better than a plain base rate?

Uses only graded live rows (forward-adaptive/*/grade.json, first run of each share-time). Outcome = the paper buy made
money after charges (net > 0). Days are split in time: fit on the first half, score on the second half.
Compared on the second half by Brier score (lower is better):
  bot      p_profit_adj as sealed
  base     the first half's win rate, the same number for every row
  platt    logistic fit of the outcome on logit(p_profit_adj), fitted on the first half only
Pass: bot beats base on the second half with a day-level t >= 2. Otherwise the chance number adds nothing.
Measurement only. Not advice.
"""
import glob
import json
import math
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def load():
    rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, "forward-adaptive", "*", "grade.json"))):
        try:
            g = json.load(open(f))
        except (OSError, ValueError):
            continue
        for r in g.get("rows", []):
            if r.get("first_run") and r.get("p_profit_adj") is not None and r.get("net") is not None:
                rows.append({"day": r["day"], "p": float(r["p_profit_adj"]), "y": 1 if r["net"] > 0 else 0})
    return rows


def logit(p):
    p = min(0.999, max(0.001, p))
    return math.log(p / (1 - p))


def fit_platt(xs, ys, iters=2000, lr=0.05, l2=0.01):
    a, b = 1.0, 0.0
    n = len(xs)
    for _ in range(iters):
        ga = gb = 0.0
        for x, y in zip(xs, ys):
            q = 1 / (1 + math.exp(-(a * x + b)))
            ga += (q - y) * x
            gb += (q - y)
        a -= lr * (ga / n + l2 * (a - 1.0))
        b -= lr * (gb / n)
    return a, b


def tstat(xs):
    n = len(xs)
    if n < 5:
        return 0.0
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return m / (sd / math.sqrt(n)) if sd else 0.0


def main():
    rows = load()
    days = sorted({r["day"] for r in rows})
    if len(days) < 10:
        print("only %d graded days: too few" % len(days))
        return 1
    cut = days[len(days) // 2]
    fit = [r for r in rows if r["day"] < cut]
    test = [r for r in rows if r["day"] >= cut]
    base = sum(r["y"] for r in fit) / len(fit)
    a, b = fit_platt([logit(r["p"]) for r in fit], [r["y"] for r in fit])
    per_day = {}
    for r in test:
        q = 1 / (1 + math.exp(-(a * logit(r["p"]) + b)))
        d = per_day.setdefault(r["day"], [0.0, 0.0, 0.0, 0])
        d[0] += (r["p"] - r["y"]) ** 2
        d[1] += (base - r["y"]) ** 2
        d[2] += (q - r["y"]) ** 2
        d[3] += 1
    bot = sum(d[0] for d in per_day.values()) / len(test)
    bas = sum(d[1] for d in per_day.values()) / len(test)
    pla = sum(d[2] for d in per_day.values()) / len(test)
    diff = [(d[1] - d[0]) / d[3] for d in per_day.values()]      # positive = bot better than base, per day
    bins = {}
    for r in rows:
        k = min(4, int(r["p"] * 5))
        bins.setdefault(k, []).append(r)
    out = {"rows": len(rows), "days": len(days), "split_day": cut, "fit_rows": len(fit), "test_rows": len(test),
           "base_rate_fit": round(base, 4), "brier_bot": round(bot, 5), "brier_base": round(bas, 5), "brier_platt": round(pla, 5),
           "bot_minus_base_t": round(tstat(diff), 2), "platt_a_b": [round(a, 3), round(b, 3)],
           "calibration": [{"said": "%d-%d%%" % (k * 20, k * 20 + 20), "n": len(v), "really_won": round(sum(x["y"] for x in v) / len(v), 3),
                            "mean_said": round(sum(x["p"] for x in v) / len(v), 3)} for k, v in sorted(bins.items())]}
    out["verdict"] = ("bot chance beats the plain base rate" if bot < bas and tstat(diff) >= 2 else
                      "no better than a plain base rate: the chance number adds nothing yet")
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.path.join(os.path.dirname(__file__), "result.json"), "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
