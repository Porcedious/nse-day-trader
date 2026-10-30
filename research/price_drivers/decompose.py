"""How much of a share's daily move comes from the whole market, its sector, and the company itself.
Last 250 sessions, the 500 most traded shares (adjusted closes), NIFTYBEES as the market, NSE industry peers."""
import sys, statistics, collections
sys.path.insert(0, "/Users/utkarshverma/nse-day-trader/tools")
import _boot  # noqa
import datetime
from ndt import history as H, funnel as FN, drivers as D

p = H.panel_cached(first=datetime.date(2002, 1, 1))
i_last = len(p.dates) - 1
N = 250
members = [s for s, _ in FN.members(p, i_last, FN.FLOOR, 1e12)][:500]
ind = D.industries()


def rets(s):
    out = {}
    for i in range(i_last - N, i_last + 1):
        k, k0 = s.at(i), s.at(i - 1)
        if k is not None and k0 is not None and s.c[k0] > 0:
            out[i] = s.c[k] / s.c[k0] - 1
    return out

mkt = rets(p.series["NIFTYBEES"])
R = {s: rets(p.series[s]) for s in members}
by_ind = collections.defaultdict(list)
for s in members:
    g = (ind.get(s) or {}).get("industry")
    if g:
        by_ind[g].append(s)


def ols_r2(y, xs):
    # least squares with intercept, small k: normal equations
    n = len(y); k = len(xs) + 1
    X = [[1.0] + [x[t] for x in xs] for t in range(n)]
    XtX = [[sum(X[t][a] * X[t][b] for t in range(n)) for b in range(k)] for a in range(k)]
    Xty = [sum(X[t][a] * y[t] for t in range(n)) for a in range(k)]
    # solve
    M = [row[:] + [v] for row, v in zip(XtX, Xty)]
    for c in range(k):
        piv = max(range(c, k), key=lambda r: abs(M[r][c])); M[c], M[piv] = M[piv], M[c]
        if abs(M[c][c]) < 1e-15:
            return None
        for r in range(k):
            if r != c:
                f = M[r][c] / M[c][c]
                M[r] = [a - f * b for a, b in zip(M[r], M[c])]
    beta = [M[a][k] / M[a][a] for a in range(k)]
    fit = [sum(beta[a] * X[t][a] for a in range(k)) for t in range(n)]
    my = sum(y) / n
    ss_tot = sum((v - my) ** 2 for v in y); ss_res = sum((v - f) ** 2 for v, f in zip(y, fit))
    return 1 - ss_res / ss_tot if ss_tot > 0 else None

mk_share, sec_share, own_share, big_own = [], [], [], 0
per_ind = collections.defaultdict(list)
for s in members:
    g = (ind.get(s) or {}).get("industry")
    peers = [q for q in by_ind.get(g, []) if q != s]
    days = [t for t in R[s] if t in mkt]
    if len(days) < 200:
        continue
    y = [R[s][t] for t in days]
    m = [mkt[t] for t in days]
    r2m = ols_r2(y, [m])
    if r2m is None:
        continue
    r2ms = None
    if len(peers) >= 3:
        sec = []
        for t in days:
            v = [R[q][t] for q in peers if t in R[q]]
            sec.append(sum(v) / len(v) if v else 0.0)
        r2ms = ols_r2(y, [m, sec])
    if r2ms is None:
        continue
    mk_share.append(r2m); sec_share.append(max(r2ms - r2m, 0)); own_share.append(1 - r2ms)
    per_ind[g].append((r2m, max(r2ms - r2m, 0), 1 - r2ms))
n = len(mk_share)
print("shares measured:", n, "of", len(members))
print("median share of a day's move explained by: market %.0f%%, sector (on top) %.0f%%, the company itself %.0f%%" % (
    100 * statistics.median(mk_share), 100 * statistics.median(sec_share), 100 * statistics.median(own_share)))
print("average: market %.0f%%, sector %.0f%%, own %.0f%%" % (100 * statistics.mean(mk_share), 100 * statistics.mean(sec_share), 100 * statistics.mean(own_share)))
rows = sorted(((g, len(v), statistics.mean(x[0] for x in v), statistics.mean(x[1] for x in v), statistics.mean(x[2] for x in v)) for g, v in per_ind.items() if len(v) >= 6), key=lambda r: -(r[2] + r[3]))
print("industry (n): market / sector / own")
for g, k, a, b, c in rows:
    print("  %-38s %3d  %3.0f%% / %3.0f%% / %3.0f%%" % (g[:38], k, 100 * a, 100 * b, 100 * c))
