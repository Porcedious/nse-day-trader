"""Monthly stock ranking (EXP-13): the best-evidenced prediction design, rebuilt in plain Python and tested on NSE.

Why this design (research/9.1a): the only prediction edges with out-of-sample and live support are small,
monthly and cross-sectional (which shares beat the others next month), not price or direction forecasts. Simple
models matched complex ones live (Kaggle JPX winner: a linear regression; Qlib: linear ~ LightGBM > LSTM), and an
ensemble of a fixed-sign composite of classic signals with a small tree model is what the emerging-market and
46-country studies support. Nothing here is tuned on the held-out years.

Per month end t (data up to t's close only), universe = ndt/lab.py Market.liquidity(t) (top 500 by 126-session
median traded value, >= 252 sessions, raw close >= Rs 20, tradable series). Features, each turned into a
cross-sectional rank in [-0.5, 0.5]:
  mom12_1   close 21 sessions ago / close 252 sessions ago - 1      (momentum, skipping the last month)
  mom6_1    close 21 sessions ago / close 126 sessions ago - 1
  rev1      close / close 21 sessions ago - 1                        (short-term reversal)
  high52    close / highest close of the last 252 sessions           (52-week-high proximity)
  vol60     std of the last 60 daily log returns                     (low-volatility effect)
  beta      252-session beta of daily log returns on NIFTYBEES's     (betting against beta)
  maxret21  largest daily return of the last 21 sessions             (lottery effect)
  liq       log of the 126-session median traded value               (size/liquidity: no sign assumed)
  amihud    mean of |daily return| / traded value, 126 sessions      (illiquidity: no sign assumed)
Target: the share's return from the next session's open to the next month end's close, ranked the same way.

Models (EXP-13 variants, fixed here):
  M1 momentum      mom12_1 alone (the benchmark the others must beat)
  M2 composite     mean of signed ranks, signs fixed from the literature: +mom12_1 +mom6_1 -rev1 +high52 -vol60
                   -beta -maxret21 (liq and amihud left out: their Indian sign is not settled)
  M3 ridge         ridge regression on all 9 ranks, lambda fixed = RIDGE_LAMBDA x (number of rows), refit every
                   January on all months whose target was known by the previous month end (one-month purge)
  M4 trees         gradient-boosted stumps on all 9 ranks (STUMP_ROUNDS rounds, learning rate STUMP_LR, 20 bins per
                   feature), refit the same way
  M5 ensemble      mean of the M2 and M4 ranks
Burn-in: models that learn (M3, M4, M5) first predict in January of BURN_IN_YEARS after the first scored month.
"""

import bisect
import math

from . import lab as L

FEATURES = ("mom12_1", "mom6_1", "rev1", "high52", "vol60", "beta", "maxret21", "liq", "amihud")
COMPOSITE_SIGNS = {"mom12_1": 1, "mom6_1": 1, "rev1": -1, "high52": 1, "vol60": -1, "beta": -1, "maxret21": -1}
MODELS = ("M1", "M2", "M3", "M4", "M5")
RIDGE_LAMBDA = 0.01
STUMP_ROUNDS = 60
STUMP_LR = 0.05
BINS = 20
BURN_IN_YEARS = 5


def ranks(xs):
    """Cross-sectional ranks in [-0.5, 0.5] (ties share the average rank); None stays None."""
    idx = [i for i, x in enumerate(xs) if x is not None]
    out = [None] * len(xs)
    if len(idx) < 2:
        for i in idx:
            out[i] = 0.0
        return out
    order = sorted(idx, key=lambda i: xs[i])
    n = len(order)
    pos = 0
    while pos < n:
        end = pos
        while end + 1 < n and xs[order[end + 1]] == xs[order[pos]]:
            end += 1
        r = (pos + end) / 2.0 / (n - 1) - 0.5
        for j in range(pos, end + 1):
            out[order[j]] = r
        pos = end + 1
    return out


class Bench:
    """NIFTYBEES daily log returns by panel day index, for betas."""

    def __init__(self, mkt):
        s = mkt.p.series.get(L.NIFTY_ETF)
        self.r = {}
        if s is not None:
            for k in range(1, len(s)):
                self.r[s.day[k]] = math.log(s.c[k] / s.c[k - 1])


def features(s, k, bench):
    """The 9 raw features of Series s at session k (None when the history is too short)."""
    if k < 252:
        return None
    c = s.c
    lr = [math.log(c[j] / c[j - 1]) for j in range(k - 251, k + 1)]
    vol60 = _std(lr[-60:])
    days = [s.day[j] for j in range(k - 251, k + 1)]
    xs, ys = [], []
    for d, r in zip(days, lr):
        b = bench.r.get(d)
        if b is not None:
            xs.append(b)
            ys.append(r)
    beta = None
    if len(xs) > 120:
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        vx = sum((x - mx) ** 2 for x in xs)
        beta = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / vx if vx > 0 else None
    vals = sorted(s.value[k - 125:k + 1])
    med = vals[len(vals) // 2]
    am = [abs(math.exp(lr[j]) - 1) / s.value[k - 251 + j] for j in range(126, 252) if s.value[k - 251 + j] > 0]
    return {"mom12_1": c[k - 21] / c[k - 252] - 1, "mom6_1": c[k - 21] / c[k - 126] - 1, "rev1": c[k] / c[k - 21] - 1,
            "high52": c[k] / max(c[k - 251:k + 1]), "vol60": vol60, "beta": beta,
            "maxret21": max(math.exp(x) - 1 for x in lr[-21:]),
            "liq": math.log(med) if med > 0 else None, "amihud": (sum(am) / len(am) * 1e7) if am else None}


def _std(xs):
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / n
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))


def build_months(mkt, first_i=0, progress=None):
    """[{i, syms, X (ranked features per share), y (ranked target), ret (raw target)}] for every month end."""
    bench = Bench(mkt)
    me = [i for i in mkt.month_ends if i >= first_i]
    out = []
    for n, i in enumerate(me):
        nxt = me[n + 1] if n + 1 < len(me) else None
        syms, raw, ret = [], [], []
        for sym, _ in mkt.liquidity(i):
            s = mkt.p.series[sym]
            k = s.upto(i)
            f = features(s, k, bench)
            if f is None:
                continue
            r = None
            if nxt is not None:
                k1 = s.upto(i + 1) if i + 1 < len(mkt.dates) else None
                k2 = s.upto(nxt)
                if k1 is not None and k2 is not None and k1 > k and s.o[k1] > 0:
                    r = s.c[k2] / s.o[k1] - 1            # next open -> next month end close (adjusted)
                elif k2 is not None and k2 == k:
                    r = None                              # did not trade after t: no label
            syms.append(sym)
            raw.append(f)
            ret.append(r)
        if len(syms) < 30:
            continue
        cols = {f: ranks([x[f] for x in raw]) for f in FEATURES}
        X = [[cols[f][j] if cols[f][j] is not None else 0.0 for f in FEATURES] for j in range(len(syms))]
        y = ranks(ret)
        out.append({"i": i, "date": mkt.dates[i].isoformat(), "syms": syms, "X": X, "y": y, "ret": ret})
        if progress and n % 24 == 0:
            progress("features up to %s (%d shares)" % (mkt.dates[i], len(syms)))
    return out


# ---------------------------------------------------------------- models

def composite(X):
    w = [COMPOSITE_SIGNS.get(f, 0) for f in FEATURES]
    k = float(sum(abs(x) for x in w))
    return [sum(a * b for a, b in zip(row, w)) / k for row in X]


def _solve(A, b):
    """Gaussian elimination with partial pivoting (small dense systems)."""
    n = len(A)
    M = [A[r][:] + [b[r]] for r in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        if abs(M[c][c]) < 1e-15:
            continue
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                if f:
                    for j in range(c, n + 1):
                        M[r][j] -= f * M[c][j]
    return [M[r][n] / M[r][r] if abs(M[r][r]) > 1e-15 else 0.0 for r in range(n)]


def ridge_fit(X, y, lam=RIDGE_LAMBDA):
    """Weights (no intercept: ranks are centred) minimising |y - Xw|^2 + lam * n * |w|^2."""
    p = len(X[0])
    A = [[0.0] * p for _ in range(p)]
    b = [0.0] * p
    for row, t in zip(X, y):
        for a in range(p):
            ra = row[a]
            b[a] += ra * t
            Aa = A[a]
            for c in range(a, p):
                Aa[c] += ra * row[c]
    for a in range(p):
        for c in range(a):
            A[a][c] = A[c][a]
        A[a][a] += lam * len(X)
    return _solve(A, b)


def ridge_predict(w, X):
    return [sum(a * b for a, b in zip(row, w)) for row in X]


def _bin(x):
    return min(BINS - 1, max(0, int((x + 0.5) * BINS)))


def stumps_fit(X, y, rounds=STUMP_ROUNDS, lr=STUMP_LR):
    """Gradient-boosted depth-1 trees on squared error, features pre-binned into BINS equal-width rank bins.
    Returns [(feature, bin threshold, left value, right value)]."""
    n, p = len(X), len(X[0])
    B = [[_bin(row[f]) for f in range(p)] for row in X]
    pred = [0.0] * n
    model = []
    for _ in range(rounds):
        res = [t - q for t, q in zip(y, pred)]
        best = None
        for f in range(p):
            s = [0.0] * BINS
            c = [0] * BINS
            for j in range(n):
                b = B[j][f]
                s[b] += res[j]
                c[b] += 1
            tot_s, tot_c = sum(s), sum(c)
            ls = lc = 0
            for t in range(BINS - 1):
                ls += s[t]
                lc += c[t]
                rc = tot_c - lc
                if lc == 0 or rc == 0:
                    continue
                rs = tot_s - ls
                gain = ls * ls / lc + rs * rs / rc
                if best is None or gain > best[0]:
                    best = (gain, f, t, ls / lc, rs / rc)
        if best is None:
            break
        _, f, t, lv, rv = best
        model.append((f, t, lr * lv, lr * rv))
        for j in range(n):
            pred[j] += lr * (lv if B[j][f] <= t else rv)
    return model


def stumps_predict(model, X):
    out = []
    for row in X:
        v = 0.0
        for f, t, lv, rv in model:
            v += lv if _bin(row[f]) <= t else rv
        out.append(v)
    return out


def scores(months, progress=None):
    """{model: {month index i: {symbol: score}}} with yearly refits (training rows: months whose next-month
    target was known at the previous month end, i.e. strictly before December's month end of the prior year)."""
    out = {m: {} for m in MODELS}
    if not months:
        return out
    first_year = int(months[0]["date"][:4])
    fitted = {}
    for n, mo in enumerate(months):
        year = int(mo["date"][:4])
        X = mo["X"]
        out["M1"][mo["i"]] = dict(zip(mo["syms"], [row[FEATURES.index("mom12_1")] for row in X]))
        out["M2"][mo["i"]] = dict(zip(mo["syms"], composite(X)))
        if year < first_year + BURN_IN_YEARS:
            continue
        if year not in fitted:
            # train on months whose label (next month's return) was complete before this January: their month end
            # is at least one month before the last December, so the purge is one month
            train = [m for m in months if int(m["date"][:4]) < year
                     and m["date"] < "%d-12-01" % (year - 1)]
            Xs, ys = [], []
            for m in train:
                for row, t in zip(m["X"], m["y"]):
                    if t is not None:
                        Xs.append(row)
                        ys.append(t)
            fitted[year] = (ridge_fit(Xs, ys), stumps_fit(Xs, ys))
            if progress:
                progress("refit %d on %d rows (%d months)" % (year, len(Xs), len(train)))
        w, st = fitted[year]
        r3 = ridge_predict(w, X)
        r4 = stumps_predict(st, X)
        out["M3"][mo["i"]] = dict(zip(mo["syms"], r3))
        out["M4"][mo["i"]] = dict(zip(mo["syms"], r4))
        a, b = ranks(composite(X)), ranks(r4)
        out["M5"][mo["i"]] = dict(zip(mo["syms"], [(x + y) / 2.0 for x, y in zip(a, b)]))
    return out


# ---------------------------------------------------------------- evaluation

def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    n = len(ra)
    if n < 3:
        return None
    ma, mb = sum(ra) / n, sum(rb) / n
    va = sum((x - ma) ** 2 for x in ra)
    vb = sum((x - mb) ** 2 for x in rb)
    if va <= 0 or vb <= 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(ra, rb)) / math.sqrt(va * vb)


def monthly_ic(months, sc, first=None, last=None):
    """[(date, rank IC)] of a model's scores against the realised next-month returns."""
    out = []
    for mo in months:
        if (first and mo["date"] < first) or (last and mo["date"] > last):
            continue
        s = sc.get(mo["i"])
        if not s:
            continue
        a, b = [], []
        for sym, r in zip(mo["syms"], mo["ret"]):
            if r is not None and sym in s:
                a.append(s[sym])
                b.append(r)
        ic = spearman(a, b)
        if ic is not None:
            out.append((mo["date"], ic))
    return out


def t_stat(xs):
    n = len(xs)
    if n < 3:
        return None
    m = sum(xs) / n
    sd = _std(xs)
    return m / sd * math.sqrt(n) if sd else None


def deflated_sharpe(sr, n_obs, trials_sr, skew=0.0, kurt=3.0):
    """Bailey & Lopez de Prado (2014): probability that per-period Sharpe `sr` beats the expected maximum of the
    trials' Sharpes (trials_sr, per period), given n_obs observations, skew and raw kurtosis."""
    from statistics import NormalDist
    nd = NormalDist()
    n = len(trials_sr)
    if n < 2 or n_obs < 3:
        return None
    m = sum(trials_sr) / n
    v = sum((x - m) ** 2 for x in trials_sr) / (n - 1)
    g = 0.5772156649
    sr0 = math.sqrt(v) * ((1 - g) * nd.inv_cdf(1 - 1.0 / n) + g * nd.inv_cdf(1 - 1.0 / (n * math.e)))
    den = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4.0 * sr * sr))
    return nd.cdf((sr - sr0) * math.sqrt(n_obs - 1) / den)


def pbo(returns_by_variant, blocks=16):
    """Probability of backtest overfitting by CSCV (Bailey, Borwein, Lopez de Prado & Zhu): rows = months, one
    column per variant. Share of the C(blocks, blocks/2) splits where the in-sample best variant ranks in the
    bottom half out of sample."""
    import itertools
    names = list(returns_by_variant)
    T = min(len(v) for v in returns_by_variant.values())
    if T < blocks * 2 or len(names) < 2:
        return None
    size = T // blocks
    parts = [list(range(b * size, (b + 1) * size)) for b in range(blocks)]

    def sharpe(rows, name):
        xs = [returns_by_variant[name][r] for r in rows]
        sd = _std(xs)
        return (sum(xs) / len(xs)) / sd if sd else 0.0
    bad = total = 0
    for combo in itertools.combinations(range(blocks), blocks // 2):
        ins = [r for b in combo for r in parts[b]]
        oos = [r for b in range(blocks) if b not in combo for r in parts[b]]
        best = max(names, key=lambda nm: sharpe(ins, nm))
        oos_sr = sorted(names, key=lambda nm: sharpe(oos, nm))
        rank = oos_sr.index(best) + 1
        w = rank / (len(names) + 1.0)
        total += 1
        bad += math.log(w / (1 - w)) <= 0
    return bad / float(total)


# ---------------------------------------------------------------- portfolio (simulated with ndt/lab.py Sim)

class RankStyle(L.Strategy):
    """Top N by a model's score at each month end, equal weight, next open; a holding stays while it ranks in the
    top KEEP share of the universe. Optional volatility overlay (Barroso & Santa-Clara 2015): exposure =
    min(1, target / the book's 126-session volatility), target frozen before the held-out years."""
    tier = "higher"
    N, KEEP = 10, 0.30
    published = 2020

    def __init__(self, sc, model, vol_target=None):
        self.sc, self.model, self.vol_target = sc, model, vol_target
        self.id = "rank_%s%s" % (model.lower(), "_vol" if vol_target else "")
        self.name = "Monthly ranking %s%s" % (model, " + volatility overlay" if vol_target else "")
        self._eq = []

    def start_index(self, mkt):
        firsts = sorted(self.sc)
        return firsts[0] if firsts else None

    def exposure(self, sim, i):
        if not self.vol_target or len(self._eq) < 127:
            return 1.0
        e = self._eq[-127:]
        r = [math.log(e[n] / e[n - 1]) for n in range(1, len(e)) if e[n - 1] > 0 and e[n] > 0]
        sd = _std(r)
        if not sd:
            return 1.0
        return min(1.0, self.vol_target / (sd * math.sqrt(252)))

    def on_close(self, sim, i):
        self._eq.append(sim.equity(i))
        s = self.sc.get(i)
        if s is None:
            return
        order = sorted(s, key=lambda x: -s[x])
        rank = {sym: n for n, sym in enumerate(order)}
        keep_n = int(self.KEEP * len(order))
        pick = [sym for sym in sim.units if rank.get(sym, 10 ** 9) < keep_n][:self.N]
        for sym in order:
            if len(pick) >= self.N:
                break
            if sym not in pick:
                pick.append(sym)
        x = self.exposure(sim, i) * 0.995
        sim.target({sym: x / len(pick) for sym in pick}, i, band=0.25)


def book_vol(curve, first=None, last=None, dates=None):
    """Median 126-session annualised volatility of an equity curve over [first, last] (for freezing a target)."""
    vals = []
    e = [x for _, x in curve]
    idx = [i for i, _ in curve]
    for n in range(127, len(e)):
        d = dates[idx[n]].isoformat() if dates else None
        if (first and d < first) or (last and d > last):
            continue
        r = [math.log(e[m] / e[m - 1]) for m in range(n - 125, n + 1) if e[m - 1] > 0 and e[m] > 0]
        sd = _std(r)
        if sd:
            vals.append(sd * math.sqrt(252))
    vals.sort()
    return vals[len(vals) // 2] if vals else None


def monthly_returns(curve, dates):
    me = {}
    for i, e in curve:
        me[(dates[i].year, dates[i].month)] = e
    ks = sorted(me)
    return [(ks[n], me[ks[n]] / me[ks[n - 1]] - 1) for n in range(1, len(ks))]


def first_month_index(months, year):
    for mo in months:
        if int(mo["date"][:4]) >= year:
            return mo["i"]
    return None


def bisect_date(months, date):
    return bisect.bisect_left([m["date"] for m in months], date)
