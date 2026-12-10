#!/usr/bin/env python3
"""EXP-26 (research): do cheap, new inputs predict the move from now to 15:15 on the 12-share archive?

Rules fixed before looking (same standard as EXP-19): dev = days up to 2024-12-31, held = later days. A signal is
'linked' only if its daily cross-sectional rank correlation (IC) has the SAME sign in both periods and |t| >= 2 on held.
Outcome: return from the forecast time to 15:15, minus that day's average over the shares (so the market's own
direction is not what is being predicted). Charges are about 0.26% a round trip, so the 'spread' column (top
quartile minus bottom quartile, per trade) says whether a signal could even pay for itself.
Uses only cloud/intraday (closes of 5-minute slots; slot 0 = 09:15 bar, forecast time 09:20) and numpy.
"""
import datetime, json, math, os, sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from ndt import intraday as IA  # noqa: E402

SYMS = ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "SBIN", "ITC", "LT", "BHARTIARTL", "SUNPHARMA", "NIFTYBEES", "BANKBEES"]
SPLIT = datetime.date(2024, 12, 31)
COST = 0.0026


def load():
    data = {s: IA.load(s) for s in SYMS}
    days = sorted(set.intersection(*[set(d) for d in data.values()]))
    return data, days


def last(c):
    xs = [x for x in c if x is not None]
    return xs[-1] if xs else None


def build(data, days, t):
    """-> dict feature name -> array [day, share]; y [day, share]; dates"""
    n, m = len(days), len(SYMS)
    F = {k: np.full((n, m), np.nan) for k in ("rel_gap", "gap", "first_bar", "prev_ret", "ret5", "prev_range", "rel_move_t", "move_t")}
    y = np.full((n, m), np.nan)
    for j, s in enumerate(SYMS):
        d = data[s]
        closes = [last(d[x]["c"]) for x in days]
        for i, day in enumerate(days):
            if i < 6:
                continue
            row = d[day]; c = row["c"]; o = row["o"]
            pc = closes[i - 1]
            if not (o and pc and c[t] and c[71]):
                continue
            F["gap"][i, j] = o / pc - 1
            F["first_bar"][i, j] = (c[0] / o - 1) if c[0] else np.nan
            F["move_t"][i, j] = c[t] / o - 1
            if closes[i - 2]:
                F["prev_ret"][i, j] = pc / closes[i - 2] - 1
            if closes[i - 6]:
                F["ret5"][i, j] = pc / closes[i - 6] - 1
            pcs = [x for x in d[days[i - 1]]["c"] if x is not None]
            if pcs and d[days[i - 1]]["o"]:
                F["prev_range"][i, j] = (max(pcs) - min(pcs)) / d[days[i - 1]]["o"]
            y[i, j] = c[71] / c[t] - 1
    nifty = SYMS.index("NIFTYBEES")
    F["rel_gap"] = F["gap"] - F["gap"][:, [nifty]]
    F["rel_move_t"] = F["move_t"] - F["move_t"][:, [nifty]]
    return F, y


def rank(a):
    r = np.empty_like(a); r[np.argsort(a)] = np.arange(len(a)); return r


def ic_series(x, y):
    out, spr = [], []
    for i in range(len(x)):
        ok = ~np.isnan(x[i]) & ~np.isnan(y[i])
        if ok.sum() < 8:
            out.append(np.nan); spr.append(np.nan); continue
        xi, yi = x[i][ok], y[i][ok] - y[i][ok].mean()
        out.append(np.corrcoef(rank(xi), rank(yi))[0, 1])
        k = max(1, ok.sum() // 4)
        o = np.argsort(xi)
        spr.append(yi[o[-k:]].mean() - yi[o[:k]].mean())
    return np.array(out), np.array(spr)


def tstat(v):
    v = v[~np.isnan(v)]
    return (v.mean() / (v.std(ddof=1) / math.sqrt(len(v)))) if len(v) > 5 and v.std() > 0 else 0.0


def main():
    data, days = load()
    print("shares", len(SYMS), "days", len(days), days[0], days[-1])
    dev = np.array([d <= SPLIT for d in days])
    res = {"days": len(days), "first": str(days[0]), "last": str(days[-1]), "tests": []}
    for t, label in ((0, "09:20 -> 15:15"), (12, "10:15 -> 15:15")):
        F, y = build(data, days, t)
        names = ["rel_gap", "gap", "first_bar", "prev_ret", "ret5", "prev_range"] if t == 0 else ["rel_move_t", "move_t", "gap", "prev_ret", "prev_range"]
        for k in names:
            ic, spr = ic_series(F[k], y)
            row = {"time": label, "signal": k}
            for name, mask in (("dev", dev), ("held", ~dev)):
                row[name] = {"ic": float(np.nanmean(ic[mask])), "t": float(tstat(ic[mask])), "spread_pct": float(np.nanmean(spr[mask]) * 100)}
            same = np.sign(row["dev"]["ic"]) == np.sign(row["held"]["ic"])
            row["linked"] = bool(same and abs(row["held"]["t"]) >= 2)
            row["spread_beats_charges"] = bool(abs(row["held"]["spread_pct"]) / 100 > COST)
            res["tests"].append(row)
            print("%-15s %-11s dev IC %+.3f t %+5.1f | held IC %+.3f t %+5.1f | held spread %+.3f%% | %s%s" % (
                label, k, row["dev"]["ic"], row["dev"]["t"], row["held"]["ic"], row["held"]["t"], row["held"]["spread_pct"],
                "LINKED" if row["linked"] else "no link", "  (beats 0.26% charges)" if row["spread_beats_charges"] else ""))
    # market intraday momentum on NIFTYBEES: first 30 minutes (slots 0-5) vs last 30 minutes (slots 65-71)
    d = data["NIFTYBEES"]; xs, ys, dts = [], [], []
    for i, day in enumerate(days[1:], 1):
        pc = last(d[days[i - 1]]["c"]); c = d[day]["c"]
        if pc and c[5] and c[65] and c[71]:
            xs.append(c[5] / pc - 1); ys.append(c[71] / c[65] - 1); dts.append(day)
    xs, ys = np.array(xs), np.array(ys); dv = np.array([x <= SPLIT for x in dts])
    mi = {}
    for name, mk in (("dev", dv), ("held", ~dv)):
        r = float(np.corrcoef(xs[mk], ys[mk])[0, 1]); n = int(mk.sum())
        hit = float(np.mean(np.sign(xs[mk]) == np.sign(ys[mk])))
        mi[name] = {"n": n, "corr": r, "t": r * math.sqrt((n - 2) / (1 - r * r)), "same_direction_share": hit,
                    "avg_gain_following_pct": float(np.mean(np.sign(xs[mk]) * ys[mk]) * 100)}
    res["market_intraday_momentum"] = mi
    print("MARKET intraday momentum (first 30 min -> last 30 min, NIFTYBEES):", json.dumps(mi))
    json.dump(res, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "result.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
