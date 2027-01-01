#!/usr/bin/env python3
"""EXP-28 (research): teach-and-test on years of past days, many shares. Walk-forward by construction: every signal for day
D uses only sessions BEFORE D plus D's own opening price ("the morning price"); the outcome is D's close vs D's open ("the close").

Population: liquid shares (prior-20-day average traded value >= Rs 5 crore, previous raw close >= Rs 50), NSE daily archive
(data/history panel, adjusted for splits/bonuses). Two groups: 'under' (previous close <= Rs 150, the kind of share the bot
trades) and 'big' (above Rs 150). Rules fixed before looking (same as EXP-19/26): dev = days up to 2024-12-31, held = later.
A signal is 'linked' only if its daily cross-sectional rank correlation (IC) with the day's relative open->close return has the SAME
sign in dev and held and held |t| >= 2. 'top' = long-only mean open->close of the best-scored fifth of the day minus charges (0.26%).
Proxy note: the open print is not the 09:20 price; the real 09:20 bot sees a slightly different entry. Not advice.
"""
import datetime, json, math, os, sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "tools"))
import _boot  # noqa: F401,E402
from ndt import history as H  # noqa: E402

SPLIT = datetime.date(2024, 12, 31)
COST = 0.0026


def rank(a):
    r = np.empty_like(a); r[np.argsort(a)] = np.arange(len(a)); return r


def tstat(v):
    v = v[~np.isnan(v)]
    return (v.mean() / (v.std(ddof=1) / math.sqrt(len(v)))) if len(v) > 5 and v.std() > 0 else 0.0


def main():
    p = H.panel_cached(first=datetime.date(2019, 1, 1))
    dates = p.dates; n = len(dates)
    syms = [s for s, se in p.series.items() if not se.etf and len(se.day) >= 300]
    m = len(syms)
    O, C, Hh, Lw, V, RAW = (np.full((n, m), np.nan) for _ in range(6))
    for j, s in enumerate(syms):
        se = p.series[s]; idx = np.array(se.day, dtype=int)
        O[idx, j] = np.array(se.o); C[idx, j] = np.array(se.c); Hh[idx, j] = np.array(se.h); Lw[idx, j] = np.array(se.l)
        V[idx, j] = np.array(se.value); RAW[idx, j] = np.array(se.raw)
    print("days", n, dates[0], dates[-1], "shares", m, flush=True)
    Vf = np.nan_to_num(V); cs = np.cumsum(Vf, axis=0)
    avg20 = np.full((n, m), np.nan); avg20[21:] = (cs[20:-1] - cs[:-21]) / 20.0          # mean of days i-20..i-1 (excludes i)
    def lag(a, k):
        out = np.full_like(a, np.nan); out[k:] = a[:-k] if k else a; return out
    c1, c2, c6, c21 = lag(C, 1), lag(C, 2), lag(C, 6), lag(C, 21)
    F = {"gap": O / c1 - 1, "prev_ret": c1 / c2 - 1, "ret5": c1 / c6 - 1, "ret20": c1 / c21 - 1,
         "prev_range": (lag(Hh, 1) - lag(Lw, 1)) / c1, "prev_intraday": c1 / lag(O, 1) - 1,
         "vol_ratio": lag(V, 1) / avg20, "gap_x_prev": (O / c1 - 1) * -1 * (c1 / c2 - 1)}
    y = C / O - 1
    elig = (avg20 >= 5e7) & (lag(RAW, 1) >= 50) & np.isfinite(y) & (np.abs(y) < 0.25) & (np.abs(F["gap"]) < 0.20)
    under = elig & (lag(RAW, 1) <= 150); big = elig & ~under
    dev = np.array([d <= SPLIT for d in dates]); res = {"first": str(dates[0]), "last": str(dates[-1]), "tests": []}
    for gname, mask in (("under", under), ("big", big)):
        print("\n== %s shares: %d share-days, ~%.0f a day" % (gname, mask.sum(), mask.sum() / max(1, (mask.sum(1) > 0).sum())), flush=True)
        for name, X in F.items():
            ics, tops, alls = [], [], []
            for i in range(n):
                ok = mask[i] & np.isfinite(X[i])
                if ok.sum() < 15:
                    ics.append(np.nan); tops.append(np.nan); alls.append(np.nan); continue
                xi, yi = X[i][ok], y[i][ok]
                ics.append(np.corrcoef(rank(xi), rank(yi - yi.mean()))[0, 1])
                k = max(3, ok.sum() // 5); o = np.argsort(xi)
                tops.append(yi[o[-k:]].mean()); alls.append(yi.mean())
            ics, tops, alls = map(np.array, (ics, tops, alls))
            row = {"group": gname, "signal": name}
            for nm, mk in (("dev", dev), ("held", ~dev)):
                row[nm] = {"ic": float(np.nanmean(ics[mk])), "t": float(tstat(ics[mk])),
                           "top_minus_all_pct": float(np.nanmean((tops - alls)[mk]) * 100), "top_net_pct": float(np.nanmean(tops[mk]) * 100 - COST * 100)}
            row["linked"] = bool(np.sign(row["dev"]["ic"]) == np.sign(row["held"]["ic"]) and abs(row["held"]["t"]) >= 2)
            row["top_pays"] = bool(row["dev"]["top_net_pct"] > 0 and row["held"]["top_net_pct"] > 0)
            res["tests"].append(row)
            print("%-14s dev IC %+.3f t %+5.1f | held IC %+.3f t %+5.1f | top-fifth net of charges dev %+.2f%% held %+.2f%% | %s%s" % (
                name, row["dev"]["ic"], row["dev"]["t"], row["held"]["ic"], row["held"]["t"], row["dev"]["top_net_pct"], row["held"]["top_net_pct"],
                "LINKED" if row["linked"] else "no link", "  PAYS" if row["top_pays"] and row["linked"] else ""), flush=True)
    json.dump(res, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "result.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
