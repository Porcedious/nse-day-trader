"""How much more shares move around results: 2-day move vs the market (meeting day + next day, since many companies
report after hours), against the same share's normal 2-day moves. Four results seasons, Oct 2025 - Aug 2026."""
import sys, json, glob, statistics, datetime, bisect
sys.path.insert(0, "tools")
import _boot  # noqa
from ndt import history as H, funnel as FN, events as EV

S = "data/cache/"     # the four seasons' NSE event-calendar JSON, saved as cal-<from>.json
by = {}
for f in glob.glob(S + "cal-*.json"):
    for sym, evs in EV.parse(json.load(open(f))).items():
        by.setdefault(sym, []).extend(e["date"] for e in evs if e["results"])
p = H.panel_cached(first=datetime.date(2002, 1, 1))
dates = [d.isoformat() for d in p.dates]
last = len(dates) - 1
members = [s for s, _ in FN.members(p, last, FN.FLOOR, 1e12)][:500]
mk = p.series["NIFTYBEES"]


def ret2(s, i):          # close of i+1 over close of i-1
    a, b = s.at(i - 1), s.at(i + 1)
    return s.c[b] / s.c[a] - 1 if a is not None and b is not None and s.c[a] > 0 else None

start = bisect.bisect_left(dates, "2025-10-01")
res, norm_med, ratios, big_res, big_norm = [], [], [], 0, 0
n_norm_total = 0
for sym in members:
    s = p.series[sym]
    ev_idx = set()
    for d in by.get(sym, []):
        i0 = bisect.bisect_left(dates, d)
        if start < i0 < last:
            ev_idx.add(i0)
    if not ev_idx:
        continue
    near = {j for i0 in ev_idx for j in range(i0 - 3, i0 + 4)}
    normal = []
    for i in range(start + 1, last):
        if i in near:
            continue
        x, m = ret2(s, i), ret2(mk, i)
        if x is not None and m is not None:
            normal.append(abs(x - m))
    if len(normal) < 100:
        continue
    nm = statistics.median(normal)
    norm_med.append(nm)
    big_norm += sum(1 for v in normal if v > 0.05); n_norm_total += len(normal)
    for i0 in ev_idx:
        x, m = ret2(s, i0), ret2(mk, i0)
        if x is None or m is None:
            continue
        e = abs(x - m)
        res.append(e); ratios.append(e / nm if nm > 0 else None)
        big_res += e > 0.05
ratios = [r for r in ratios if r]
print("results windows:", len(res), "shares:", len(norm_med))
print("median 2-day move vs market: results %.1f%%, normal days %.1f%% -> %.1fx" % (
    100 * statistics.median(res), 100 * statistics.median(norm_med), statistics.median(ratios)))
print("moves over 5%% vs market: results %.0f%% of windows, normal %.0f%%" % (100 * big_res / len(res), 100 * big_norm / n_norm_total))
print("results windows over 10%%: %.0f%%" % (100 * sum(1 for v in res if v > 0.10) / len(res)))
