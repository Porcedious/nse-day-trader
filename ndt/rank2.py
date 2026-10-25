"""Monthly ranking on cheap shares with chart-pattern features (EXP-16, HANDOFF 10.4). ndt/rank.py (EXP-13) is left
unchanged; this module reuses its features, ranks and models.

Universe at each month end: the Under-Rs-100 funnel (ndt/funnel.py, point in time), as Utkarsh asked ("learn on
low-budget stocks"). Shares are scored up to HOLD_CAP (Rs 200) so a holding that rises past Rs 100 is not sold just for
rising; only shares at or below Rs 100 can be BOUGHT, and only they are used for learning and for measuring skill
(month["buy"] marks them). The costly universe (500 most traded shares priced above Rs 100) is only used to test whether a
model learned on cheap shares transfers; all500 is the registered fallback.
Features: EXP-13's nine (ndt/rank.py FEATURES) plus three pattern flags from EXP-15's kept patterns, each 1 when the
pattern completed in the 20 sessions up to the month end (ndt/patterns_stock.py), else 0, then ranked like the rest:
  p_high52 (52-week-high breakout), p_cup (cup and handle), p_dtop (double top, a warning).
Not available for the 2005-2018 learning years, so left out (said plainly): NSE delivery % (files from 2020), results
surprises (NSE's older results endpoints stop in Jan 2025), sector relative strength (no free point-in-time sector map).
Models:
  R1  EXP-13's M2 composite on this universe (the benchmark)
  R2  composite with the pattern flags added, signs fixed in advance: +p_high52 +p_cup -p_dtop
  R3  boosted stumps (ndt/rank.py stumps_fit) on all 12 ranked features, refit every January, one-month purge
"""

from . import funnel as FN
from . import patterns_stock as PS
from . import rank as R

PATTERN_FEATURES = ("p_high52", "p_cup", "p_dtop")
PATTERN_OF = {"p_high52": "high52_breakout", "p_cup": "cup_handle", "p_dtop": "double_top"}
FEATURES = R.FEATURES + PATTERN_FEATURES
SIGNS = dict(R.COMPOSITE_SIGNS, p_high52=1, p_cup=1, p_dtop=-1)
MODELS = ("R1", "R2", "R3")
LOOKBACK = 20
HOLD_CAP = 200.0


def universe_cheap(mkt, i, cap=HOLD_CAP):
    """The funnel up to HOLD_CAP (scored); month["buy"] then marks the ones at or below FN.CAP."""
    return [sym for sym, _ in FN.members(mkt.p, i, FN.FLOOR, cap)]


def universe_costly(mkt, i, cap=FN.CAP):
    p = mkt.p
    return [sym for sym, _ in mkt.liquidity(i) if p.series[sym].raw[p.series[sym].upto(i)] > cap]


def universe_all(mkt, i):
    return [sym for sym, _ in mkt.liquidity(i)]


class PatternCache:
    """Per share: sessions at which each pattern completed (computed once)."""

    def __init__(self, p):
        self.p = p
        self.done = {}

    def fired_within(self, sym, k, pattern, lookback=LOOKBACK):
        hits = self.done.get(sym)
        if hits is None:
            s = self.p.series[sym]
            A = PS.Arr(s)
            hits = {name: [] for name in PATTERN_OF.values()}
            for kk in range(260, len(s)):
                for name in PS.fired(A, kk, tuple(PATTERN_OF.values())):
                    hits[name].append(kk)
            self.done[sym] = hits
        import bisect
        lst = hits[pattern]
        j = bisect.bisect_right(lst, k) - 1
        return 1.0 if j >= 0 and k - lst[j] < lookback else 0.0


def build_months(mkt, universe_fn, pc, first_i=0, progress=None, buy_cap=None):
    """Like ndt/rank.py build_months, for any universe, with the pattern flags added. buy_cap: shares with a raw close
    above it are scored but marked not buyable (month["buy"])."""
    bench = R.Bench(mkt)
    me = [i for i in mkt.month_ends if i >= first_i]
    out = []
    for n, i in enumerate(me):
        nxt = me[n + 1] if n + 1 < len(me) else None
        syms, raw, ret, buy = [], [], [], []
        for sym in universe_fn(mkt, i):
            s = mkt.p.series[sym]
            k = s.upto(i)
            f = R.features(s, k, bench)
            if f is None:
                continue
            for name, pat in PATTERN_OF.items():
                f[name] = pc.fired_within(sym, k, pat)
            r = None
            if nxt is not None:
                k1 = s.upto(i + 1) if i + 1 < len(mkt.dates) else None
                k2 = s.upto(nxt)
                if k1 is not None and k2 is not None and k1 > k and s.o[k1] > 0:
                    r = s.c[k2] / s.o[k1] - 1
            syms.append(sym)
            raw.append(f)
            ret.append(r)
            buy.append(buy_cap is None or s.raw[k] <= buy_cap)
        if sum(buy) < 15:
            continue
        cols = {f: R.ranks([x[f] for x in raw]) for f in FEATURES}
        X = [[cols[f][j] if cols[f][j] is not None else 0.0 for f in FEATURES] for j in range(len(syms))]
        out.append({"i": i, "date": mkt.dates[i].isoformat(), "syms": syms, "X": X, "y": R.ranks(ret), "ret": ret,
                    "buy": buy})
        if progress and n % 24 == 0:
            progress("features up to %s (%d shares)" % (mkt.dates[i], len(syms)))
    return out


def composite(X, signs):
    w = [signs.get(f, 0) for f in FEATURES]
    k = float(sum(abs(x) for x in w))
    return [sum(a * b for a, b in zip(row, w)) / k for row in X]


def fit_year(months, year):
    """Boosted stumps trained on months whose label was complete before 1 December of the previous year."""
    Xs, ys = [], []
    for m in months:
        if int(m["date"][:4]) < year and m["date"] < "%d-12-01" % (year - 1):
            for row, t, b in zip(m["X"], m["y"], m.get("buy") or [True] * len(m["X"])):
                if t is not None and b:
                    Xs.append(row)
                    ys.append(t)
    return R.stumps_fit(Xs, ys) if Xs else None


def scores(months, burn_in_years=R.BURN_IN_YEARS, models=None, progress=None):
    """{model: {month index i: {symbol: score}}}; models = fitted stumps by year (reused for transfer tests)."""
    out = {m: {} for m in MODELS}
    if not months:
        return out, models or {}
    first_year = int(months[0]["date"][:4])
    models = {} if models is None else models
    base_signs = dict(R.COMPOSITE_SIGNS)
    for mo in months:
        year = int(mo["date"][:4])
        X = mo["X"]
        out["R1"][mo["i"]] = dict(zip(mo["syms"], composite(X, base_signs)))
        out["R2"][mo["i"]] = dict(zip(mo["syms"], composite(X, SIGNS)))
        if year < first_year + burn_in_years and year not in models:
            continue
        if year not in models:
            models[year] = fit_year(months, year)
            if progress:
                progress("refit %d" % year)
        if models[year]:
            out["R3"][mo["i"]] = dict(zip(mo["syms"], R.stumps_predict(models[year], X)))
    return out, models


def buyable_only(months):
    """The months restricted to buyable shares (for skill measurement)."""
    out = []
    for m in months:
        keep = [j for j, b in enumerate(m.get("buy") or [True] * len(m["syms"])) if b]
        out.append({"i": m["i"], "date": m["date"], "syms": [m["syms"][j] for j in keep],
                    "ret": [m["ret"][j] for j in keep]})
    return out


def buy_sets(months):
    return {m["i"]: set(s for s, b in zip(m["syms"], m.get("buy") or [True] * len(m["syms"])) if b) for m in months}
