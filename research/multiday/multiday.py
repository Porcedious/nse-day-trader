#!/usr/bin/env python3
"""EXP-27 (research): does holding 1-5 days instead of until 15:15 give a signal big enough to pay charges?

Same standard as EXP-26: dev = days to 2024-12-31, held = later. 'linked' = same sign of IC in both, held |t| >= 2.
Buy at 09:20 (slot 0 close) of day t, sell at the 15:15 close of day t+k. Outcome is minus the day's average over the
shares. Signals use only data before 09:20: prev_ret (1-day), ret5, ret20 (momentum; negative IC = reversal), ret60.
'spread' = top quartile minus bottom quartile gross return per trade; an overnight delivery round trip costs more than
intraday (taxes ~0.2% + flat brokerage + depository fee), so the hurdle used here is a conservative 0.5%.
"""
import datetime, math, os, sys, json
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "research", "features"))
import features as F  # noqa: E402

HURDLE = 0.005


def rank_ic(x, y):
    ok = ~(np.isnan(x) | np.isnan(y))
    if ok.sum() < 6:
        return np.nan
    rx = x[ok].argsort().argsort(); ry = y[ok].argsort().argsort()
    return float(np.corrcoef(rx, ry)[0, 1])


def tstat(v):
    v = np.array([a for a in v if not np.isnan(a)])
    return 0.0 if len(v) < 3 or v.std(ddof=1) == 0 else float(v.mean() / (v.std(ddof=1) / math.sqrt(len(v))))


def main():
    data, days = F.load()
    n, m = len(days), len(F.SYMS)
    c = np.full((n, m), np.nan); o = np.full((n, m), np.nan)
    for j, s in enumerate(F.SYMS):
        for i, d in enumerate(days):
            r = data[s][d]
            cl = [x for x in r["c"] if x is not None]
            c[i, j] = cl[-1] if cl else np.nan
            o[i, j] = r["c"][0] if r["c"][0] else np.nan
    dates = [datetime.date.fromisoformat(d) if isinstance(d, str) else d for d in days]
    dev = np.array([d <= F.SPLIT for d in dates])
    out = {}
    for k in (1, 2, 3, 5):
        y = np.full((n, m), np.nan)
        for i in range(60, n - k):
            y[i] = c[i + k] / o[i] - 1
        y = y - np.nanmean(y, axis=1, keepdims=True)
        rawm = np.full(n, np.nan)
        sig = {"prev_ret": np.full((n, m), np.nan), "ret5": np.full((n, m), np.nan), "ret20": np.full((n, m), np.nan), "ret60": np.full((n, m), np.nan)}
        for i in range(60, n):
            sig["prev_ret"][i] = c[i - 1] / c[i - 2] - 1
            sig["ret5"][i] = c[i - 1] / c[i - 6] - 1
            sig["ret20"][i] = c[i - 1] / c[i - 21] - 1
            sig["ret60"][i] = c[i - 1] / c[i - 61] - 1
        for name, X in sig.items():
            ics = np.array([rank_ic(X[i], y[i]) for i in range(n)])
            spr = []
            for i in range(n):
                ok = ~(np.isnan(X[i]) | np.isnan(y[i]))
                if ok.sum() >= 8:
                    q = np.argsort(X[i][ok]); yy = y[i][ok][q]; h = max(1, len(yy) // 4)
                    spr.append(yy[-h:].mean() - yy[:h].mean())
                else:
                    spr.append(np.nan)
            spr = np.array(spr)
            a, b = ics[dev], ics[~dev]
            ma, mb = np.nanmean(a), np.nanmean(b)
            linked = (ma > 0) == (mb > 0) and abs(tstat(b)) >= 2
            out["%s_k%d" % (name, k)] = {"dev_ic": round(float(ma), 4), "held_ic": round(float(mb), 4), "held_t": round(tstat(b), 2),
                                         "held_spread_pct": round(100 * float(np.nanmean(spr[~dev])), 3), "linked": bool(linked),
                                         "pays_hurdle": bool(abs(np.nanmean(spr[~dev])) > HURDLE and linked)}
    json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "result.json"), "w"), indent=1)
    print("signal_hold  dev_ic held_ic held_t spread%% linked pays")
    for k, v in out.items():
        print("%-14s %7.3f %7.3f %6.2f %7.3f  %s  %s" % (k, v["dev_ic"], v["held_ic"], v["held_t"], v["held_spread_pct"], "LINKED" if v["linked"] else "-", "YES" if v["pays_hurdle"] else "no"))


main()
