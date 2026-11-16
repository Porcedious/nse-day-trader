#!/usr/bin/env python3
"""P1b (EXPERIMENTS.md, registered 2026-11-16 before any result): (a) EXP-18's rules at every hourly run time with
look-backs 60 / 120 / 250, (b) a HAR-style movement-size range against the plain 250-day range. Uses the committed
archive cloud/intraday/ (ndt/intraday.py) and the shared maths in ndt/rules.py. Changes nothing live.

    python3 tools/p1b.py run     # writes research/p1b/result.json and RESULT.md
"""

import datetime
import math
import os
import sys

import _boot  # noqa: F401
import live as L
import p1history as P1
from ndt import intraday as IA
from ndt import rules as R
from ndt.util import ROOT, write_json

SHARES = L.MARKET + L.PANEL
RUN_SLOTS = {"09:20": 0, "10:20": 12, "11:20": 24, "12:20": 36, "13:20": 48, "14:20": 60}
LOOKBACKS = (60, 120, 250)
DEV_END = datetime.date(2024, 12, 31)
OUT = os.path.join(ROOT, "research", "p1b")
LEVELS = (0.05, 0.25, 0.75, 0.95)


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def solve(a, b):
    """Gaussian elimination with partial pivoting: x with a x = b (a: n x n lists)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[piv][c]) < 1e-12:
            raise ValueError("singular")
        m[c], m[piv] = m[piv], m[c]
        for r in range(c + 1, n):
            f = m[r][c] / m[c][c]
            for k in range(c, n + 1):
                m[r][k] -= f * m[c][k]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (m[i][n] - sum(m[i][j] * x[j] for j in range(i + 1, n))) / m[i][i]
    return x


def ols(rows, ys):
    """Least squares y ~ rows (each row already includes the intercept column) via the normal equations."""
    k = len(rows[0])
    xtx = [[sum(r[i] * r[j] for r in rows) for j in range(k)] for i in range(k)]
    xty = [sum(r[i] * y for r, y in zip(rows, ys)) for i in range(k)]
    return solve(xtx, xty)


def pinball(y, qs):
    tot = 0.0
    for q, v in zip(LEVELS, qs):
        tot += (y - v) * q if y >= v else (v - y) * (1 - q)
    return tot / len(LEVELS)


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def build():
    """One record per (share, session, run time): the rule outputs at each look-back, the 250-day log moves, the HAR
    features and the realised log move."""
    recs = []
    for sym in SHARES:
        days = IA.load(sym)
        dates = sorted(days)
        rows = [days[d] for d in dates]
        end_px = [R.px_at(r["c"], R.END_SLOT, R.END_STALE) for r in rows]
        for rt, k in RUN_SLOTS.items():
            at = [R.px_at(r["c"], k) for r in rows]
            ratio = [(end_px[j] / at[j]) if at[j] and end_px[j] else None for j in range(len(rows))]
            sgn = [R.sign(at[j] - rows[j]["o"]) if at[j] and rows[j]["o"] else 0 for j in range(len(rows))]
            a = [abs(math.log(x)) if x else None for x in ratio]
            for idx in range(60, len(rows)):
                price, end, op = at[idx], end_px[idx], rows[idx]["o"]
                if not price or not end or not op:
                    continue
                rec = {"day": dates[idx], "rt": rt, "m": math.log(end / price), "up": 1 if end > price else 0, "lb": {}}
                for lb in LOOKBACKS:
                    pairs = [(ratio[j], sgn[j]) for j in range(max(0, idx - lb), idx) if ratio[j] is not None]
                    f = R.hist_from_pairs(pairs, price, op)
                    if not f:
                        break
                    rec["lb"][lb] = (f["p_hist"], f["p_morn"])
                    if lb == 250:
                        rec["logs"] = f["logs"]
                else:
                    last22 = [x for x in a[max(0, idx - 22):idx] if x is not None]
                    last5 = [x for x in a[max(0, idx - 5):idx] if x is not None]
                    if idx >= 22 and a[idx - 1] is not None and last22 and last5:
                        rec["har"] = (a[idx - 1], mean(last5), mean(last22))
                    recs.append(rec)
    return recs


def by_day(recs, pred):
    out = {}
    for r in recs:
        out.setdefault(r["day"].isoformat(), []).append(r)
    return out


def lookback_table(recs):
    res = {}
    for lb in LOOKBACKS:
        res[str(lb)] = {}
        for rt in list(RUN_SLOTS) + ["all"]:
            sel = [r for r in recs if rt == "all" or r["rt"] == rt]
            cell = {}
            for name, lo, hi in (("dev", None, DEV_END), ("confirm", DEV_END, None)):
                rows_by_day = {}
                for r in sel:
                    if (lo is None or r["day"] > lo) and (hi is None or r["day"] <= hi):
                        ph, pm = r["lb"][lb]
                        up = r["up"]
                        rows_by_day.setdefault(r["day"].isoformat(), []).append(
                            {"up": up, "p": {"history": ph, "same_morning": pm},
                             "brier": {"coin": 0.25, "history": (ph - up) ** 2, "same_morning": (pm - up) ** 2}})
                cell[name] = {m: P1.score_variant(rows_by_day, m) for m in ("history", "same_morning")}
            res[str(lb)][rt] = cell
    return res


def har_fit(recs):
    fits = {}
    for rt in RUN_SLOTS:
        sel = [r for r in recs if r["rt"] == rt and "har" in r and r["day"] <= DEV_END]
        X = [[1.0, *r["har"]] for r in sel]
        y = [abs(r["m"]) for r in sel]
        fits[rt] = ols(X, y)
    return fits


def har_ranges(r, coefs):
    """(plain quantiles, har quantiles) of the log move, from the 250-day moves."""
    logs = r["logs"]
    med = R.quantile(logs, 0.5)
    plain = [R.quantile(logs, q) for q in LEVELS]
    a1, a5, a22 = r["har"]
    pred = min(4 * a22, max(0.25 * a22, coefs[0] + coefs[1] * a1 + coefs[2] * a5 + coefs[3] * a22))
    abar = mean(abs(x) for x in logs) or 1e-9
    s = pred / abar
    return med, plain, [med + s * (R.quantile(logs, q) - med) for q in LEVELS]


def har_table(recs, fits):
    per_day = {}
    cover = {"plain": [0, 0, 0], "har": [0, 0, 0]}
    for r in recs:
        if "har" not in r or r["day"] <= DEV_END:
            continue
        med, plain, har = har_ranges(r, fits[r["rt"]])
        d = r["day"].isoformat()
        per_day.setdefault(d, []).append(pinball(r["m"], plain) - pinball(r["m"], har))     # + = HAR better
        for name, qs in (("plain", plain), ("har", har)):
            cover[name][0] += 1
            cover[name][1] += qs[0] <= r["m"] <= qs[3]
            cover[name][2] += qs[1] <= r["m"] <= qs[2]
    days = sorted(per_day)
    gains = [mean(per_day[d]) for d in days]
    half = len(gains) // 2
    t = P1._t(gains)
    out = {"days": len(days), "gain_per_day": mean(gains), "t": t, "first_half": mean(gains[:half]),
           "second_half": mean(gains[half:])}
    for name, (n, c90, c50) in cover.items():
        out["cover_%s" % name] = {"in90": c90 / n, "in50": c50 / n}
    h = out["cover_har"]
    out["passes"] = bool(t and t >= 2.0 and out["first_half"] > 0 and out["second_half"] > 0
                         and 0.85 <= h["in90"] <= 0.95 and 0.40 <= h["in50"] <= 0.60)
    return out


def run():
    _say("building records from the archive...")
    recs = build()
    _say("%d records; scoring look-backs..." % len(recs))
    lbt = lookback_table(recs)
    fits = har_fit(recs)
    har = har_table(recs, fits)
    doc = {"experiment": "P1b", "records": len(recs), "lookbacks": lbt, "har_fits": fits, "har": har}
    os.makedirs(OUT, exist_ok=True)
    write_json(os.path.join(OUT, "result.json"), doc)
    with open(os.path.join(OUT, "RESULT.md"), "w", encoding="utf-8") as fh:
        fh.write(result_md(doc))
    _say("wrote research/p1b/RESULT.md")
    return doc


def _passes(c):
    return (c["t_over_days"] or 0) >= 2.0 and (c["first_half_gain"] or 0) > 0 and (c["second_half_gain"] or 0) > 0


def result_md(doc):
    L_ = ["# P1b: every hourly run, and a movement-size range", "",
          "Written by `python3 tools/p1b.py run`. Archive cloud/intraday/ (12 shares), dev <= %s, confirm later. "
          "Brier is for the history rule; 0.2500 is a coin; pass = t >= 2.0 over confirm days and a gain in both "
          "halves." % DEV_END, "", "## (a) Look-back by run time (confirm window, history rule)", "",
          "| Look-back | Run | Confirm Brier | t | 1st half | 2nd half | Passes |", "|---|---|---|---|---|---|---|"]
    for lb, cells in doc["lookbacks"].items():
        for rt, cell in cells.items():
            c = cell["confirm"]["history"]
            L_.append("| %s | %s | %.4f | %s | %s | %s | %s |" % (lb, rt, c["brier"], c["t_over_days"],
                                                                  c["first_half_gain"], c["second_half_gain"],
                                                                  "YES" if _passes(c) else "no"))
    h = doc["har"]
    L_ += ["", "## (b) HAR-style movement-size range against the plain 250-day range (confirm window)", "",
           "Pinball-loss gain per day (positive = HAR better): %.6f, t %.2f over %d days, first half %.6f, second half "
           "%.6f." % (h["gain_per_day"], h["t"] or 0, h["days"], h["first_half"], h["second_half"]),
           "90%% range held: HAR %.1f%%, plain %.1f%%. 50%% range held: HAR %.1f%%, plain %.1f%%." % (
               100 * h["cover_har"]["in90"], 100 * h["cover_plain"]["in90"], 100 * h["cover_har"]["in50"],
               100 * h["cover_plain"]["in50"]),
           "Registered verdict: HAR %s the plain 250-day range." % ("BEATS" if h["passes"] else "does NOT beat"), "",
           "Education and tooling, not financial advice."]
    return "\n".join(L_) + "\n"


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd != "run":
        _say("usage: p1b.py run")
        return 2
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
