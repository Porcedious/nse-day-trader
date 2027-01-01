#!/usr/bin/env python3
"""EXP-29: a broad record of the morning, for the 400 most traded NSE shares, and the test that uses it.

    python3 tools/broad.py collect [--force]   # after the close: store each finished day's snapshots (first run backfills ~60 days)
    python3 tools/broad.py test                # do the gap and the first-minutes move predict the move to 15:15, at 09:20 / 09:35 / 09:40 / 09:45?
    python3 tools/broad.py show

Why: the live forecasts cover about 17 shares a day, which is far too few forecasts to see a small edge. This records the same
kind of morning snapshot for 400 shares. Measurement only: it places no order and touches no forecast file.

What is stored (cloud/broad/<day>.json, one file per finished session, never rewritten): for each share
    [open, previous close, price at 09:20, 09:35, 09:40, 09:45, 10:20, price at 15:15, volume 09:20-09:45]
taken from Yahoo's 5-minute bars AFTER the close. Reading the 09:35 price from a bar that closed at 09:35 uses nothing that
happened later, so a signal computed from those numbers is as honest as one made live. (The previous close is the last on-grid
bar of the day before, about 15:10, not the official close. Good enough for a gap to within about 0.05%.)

The test (same standard as EXP-19/26): each day, rank the shares by a signal measured at a snapshot time and correlate the ranks
with the move from that time to 15:15, minus the day's average. A signal counts as linked only if its average daily correlation has
the same sign in the first and second half of the days AND |t| >= 2 over the HELD-OUT (second) half alone. '2nd-half net' picks the side (buy high or buy
low scores) from the FIRST half only, then measures that buy-only fifth in the SECOND half, after 0.26% charges.
Not advice. Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import _boot  # noqa: F401
import live as L
from ndt import gitsync, sizing, yahoo
from ndt.clock import now_ist
from ndt.util import NDTError, ROOT, read_json, write_json

OUT = os.path.join(ROOT, "cloud", "broad")
RESEARCH = os.path.join(ROOT, "research", "broad")
UNIVERSE = os.path.join(OUT, "universe.json")
TIMES = ("0920", "0935", "0940", "0945", "1020")
SLOTS = (0, 3, 4, 5, 12)                       # slot 0 is the 09:15 bar, which closes at 09:20
FIELDS = ["open", "prev_close", "c0920", "c0935", "c0940", "c0945", "c1020", "end", "vol_0920_0945"]
AFTER = datetime.time(15, 40)
CHARGES = 0.0026                                 # about Rs 13 per Rs 5,000 round trip
MAX_GAP = 0.15                                   # a bigger 'gap' is a split/bonus/demerger (BOSCHLTD -75% on 23 Dec) or a circuit-locked share: not a tradable move
COST = CHARGES + 2 * sizing.PLAN["slippage_pct"] / 100.0   # plus slippage on both sides: the same fills the paper plan uses (~0.40%)


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def day_path(day):
    return os.path.join(OUT, "%s.json" % day)


def stored_days():
    if not os.path.isdir(OUT):
        return []
    return sorted(n[:-5] for n in os.listdir(OUT) if n[:4].isdigit() and n.endswith(".json"))


def symbols():
    u = read_json(UNIVERSE, "broad universe", required=False) or {}
    return list(u.get("symbols") or [])


def one_share(sym, rng):
    """{date: (open, last on-grid close, [prices at the snapshot slots], price at 15:15, volume 09:20-09:45)}, or None."""
    try:
        bars = yahoo.chart(sym, rng, "5m")["bars"]
    except NDTError:
        return None
    out = {}
    for d, slots in L.by_day(bars).items():
        op = (slots.get(0) or {}).get("o")
        end = None
        for k in range(L.END_SLOT, L.END_SLOT - 3, -1):           # the 15:15 price: the 15:10 bar, else the two before it
            if k in slots:
                end = slots[k]["c"]
                break
        if not op or end is None:
            continue
        snaps = [L.price_at(slots, k, 1) for k in SLOTS]           # exactly that bar (stale=1 means no older bar)
        vols = [slots[k].get("v") for k in range(1, 6) if k in slots and slots[k].get("v")]
        out[d] = (op, slots[max(slots)]["c"], snaps, end, sum(vols) if vols else None)
    return out


def collect(force=False, now=None, fetch=one_share):
    now = now or now_ist()
    if not force and now.time() < AFTER:
        _say("before 15:40 IST: the day is not finished, nothing collected")
        return []
    syms = symbols()
    if not syms:
        _say("no share list (cloud/broad/universe.json)")
        return []
    have = set(stored_days())
    rng = "60d" if len(have) < 10 else "5d"
    _say("fetching %d shares, range %s, %d days already stored" % (len(syms), rng, len(have)))
    with ThreadPoolExecutor(max_workers=6) as ex:
        got = list(ex.map(lambda s: (s, fetch(s, rng)), syms))
    failed = [s for s, r in got if not r]
    days = {}                                                      # date -> symbol -> row
    for s, r in got:
        if not r:
            continue
        dates = sorted(r)
        for i, d in enumerate(dates):
            if d.isoformat() in have or d > now.date():
                continue
            prev = r[dates[i - 1]][1] if i else None
            op, _last, snaps, end, v = r[d]
            if prev is None or any(x is None for x in snaps[:4]):
                continue
            days.setdefault(d, {})[s] = [op, prev] + snaps + [end, v]
    paths = []
    for d in sorted(days):
        rows = days[d]
        if len(rows) < 0.5 * len(syms):                            # a half-empty day (a holiday, or a Yahoo outage): skip it
            _say("skip", d, "only %d shares" % len(rows))
            continue
        write_json(day_path(d.isoformat()), {"experiment": "EXP-29", "day": d.isoformat(), "fields": FIELDS,
                                              "made_ist": now.strftime("%Y-%m-%d %H:%M:%S"), "rows": rows})
        paths.append(day_path(d.isoformat()))
    _say("stored %d new days; %d shares failed" % (len(paths), len(failed)))
    if paths:
        for line in gitsync.commit(paths, "Broad morning record %s" % ", ".join(os.path.basename(p)[:-5] for p in paths[-3:])):
            _say(line)
    return paths


# ---- the test ---------------------------------------------------------------------------------------------------

def _rank(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    for pos, i in enumerate(order):
        r[i] = float(pos)
    return r


def _corr(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    sa = math.sqrt(sum((x - ma) ** 2 for x in a))
    sb = math.sqrt(sum((x - mb) ** 2 for x in b))
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb) if sa and sb else None


def _t(xs):
    xs = [x for x in xs if x is not None]
    if len(xs) < 5:
        return 0.0
    m = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))
    return m / (sd / math.sqrt(len(xs))) if sd else 0.0


def load_all():
    out = []
    for d in stored_days():
        doc = read_json(day_path(d), "broad day", required=False)
        if doc:
            out.append((d, doc["rows"]))
    return out


def test(days=None, min_shares=15, min_price=50.0):
    days = days if days is not None else load_all()
    res = {"days": len(days), "tests": []}
    if len(days) < 8:
        _say("only %d stored days: too few to test (needs about 8, and 40+ for a verdict)" % len(days))
        return res
    half = len(days) // 2
    for gname, lo, hi in (("under Rs 150", min_price, 150.0), ("above Rs 150", 150.0, 1e9)):
        for ti, tname in enumerate(TIMES[:4]):
            for sname in ("gap", "move_since_open"):
                ics, fifth = [], []
                for _d, rows in days:
                    xs, ys = [], []
                    for r in rows.values():
                        c = r[2 + ti]
                        if c is None or r[7] is None or not r[0] or not r[1] or not (lo < c <= hi):
                            continue
                        if abs(r[0] / r[1] - 1) > MAX_GAP:
                            continue
                        xs.append(r[0] / r[1] - 1 if sname == "gap" else c / r[0] - 1)
                        ys.append(r[7] / c - 1)
                    if len(xs) < min_shares:
                        ics.append(None)
                        fifth.append(None)
                        continue
                    m = sum(ys) / len(ys)
                    ics.append(_corr(_rank(xs), _rank([y - m for y in ys])))
                    k = max(3, len(xs) // 5)
                    order = sorted(range(len(xs)), key=lambda i: xs[i])
                    fifth.append((sum(ys[i] for i in order[:k]) / k, sum(ys[i] for i in order[-k:]) / k,
                                  sum(ys[i] for i in order[:3]) / 3, sum(ys[i] for i in order[-3:]) / 3, m))
                a = [x for x in ics[:half] if x is not None]
                b = [x for x in ics[half:] if x is not None]
                al = [x for x in ics if x is not None]
                if len(a) < 3 or len(b) < 3:
                    continue
                ma, mb = sum(a) / len(a), sum(b) / len(b)
                side = 0 if ma < 0 else 1                           # chosen from the FIRST half only: 0 = buy the lowest fifth
                later = [f[side] for f in fifth[half:] if f]
                net = (sum(later) / len(later) - COST) * 100 if later else None
                top3 = [f[2 + side] for f in fifth[half:] if f]                  # the best 3 on the chosen side, each day
                rand = [f[4] for f in fifth[half:] if f]                         # a random 3 earns the day's average on average
                exc = [t - r for t, r in zip(top3, rand)]
                top3_net = (sum(top3) / len(top3) - COST) * 100 if top3 else None
                res["tests"].append({"group": gname, "time": tname, "signal": sname, "days": len(al),
                                     "ic_first_half": round(ma, 4), "ic_second_half": round(mb, 4), "t_all": round(_t(al), 2),
                                     "buy_side": "lowest fifth" if side == 0 else "highest fifth",
                                     "second_half_net_pct": None if net is None else round(net, 3),
                                     "top3_net_pct": None if top3_net is None else round(top3_net, 3),
                                     "top3_minus_random_t": round(_t(exc), 2),
                                     "t_held_out": round(_t(b), 2),
                                     "linked": bool(ma * mb > 0 and abs(_t(b)) >= 2)})
    for r in res["tests"]:
        _say("%-12s %s %-16s IC %+.3f / %+.3f  t_all %+5.1f  held-out t %+5.1f  buy %-13s 2nd-half net %s%%  top3 net %s%% (vs random t %+.1f)  %s" % (
            r["group"], r["time"], r["signal"], r["ic_first_half"], r["ic_second_half"], r["t_all"], r["t_held_out"], r["buy_side"],
            "n/a" if r["second_half_net_pct"] is None else "%+.2f" % r["second_half_net_pct"],
            "n/a" if r["top3_net_pct"] is None else "%+.2f" % r["top3_net_pct"], r["top3_minus_random_t"], "LINKED" if r["linked"] else ""))
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("collect", "test", "show"))
    ap.add_argument("--force", action="store_true", help="collect even before 15:40 IST")
    a = ap.parse_args()
    try:
        if a.what == "collect":
            collect(force=a.force)
        elif a.what == "test":
            res = test()
            os.makedirs(RESEARCH, exist_ok=True)
            write_json(os.path.join(RESEARCH, "result.json"), res)
        else:
            d = stored_days()
            _say("%d days stored%s" % (len(d), ": %s .. %s" % (d[0], d[-1]) if d else ""), "| %d shares listed" % len(symbols()))
        return 0
    except NDTError as e:
        _say("error:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
