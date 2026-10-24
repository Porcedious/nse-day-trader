#!/usr/bin/env python3
"""Time Machine (nse-timemachine): replays a planned day trade before you risk a rupee.

    python3 tools/timemachine.py run                    # data/plan.json, 10,000 replays, seed 19
    python3 tools/timemachine.py run --write            # also save data/timemachine.json
    python3 tools/timemachine.py run --seed 7 --replays 20000 --json
    python3 tools/timemachine.py run --symbol RELIANCE --date 2026-10-23 --entry 1196.50 \\
        --stop 1188.00 --target 1213.50 --entry-time "9:35 AM"

How it works (the original day-trader-skill algorithm, on NSE sessions):
  1. About 60 sessions of 5-minute bars before the plan's date: Upstox candles
     with a token, else Yahoo (range=60d). A session goes in the pool only if it
     has EVERY bar from 09:15 to the replay's end (--until, default your flat_by,
     15:05). Special sessions (Muhurat) and sessions with gaps are left out and
     listed.
  2. The pool: for every bar slot, each past session's bar as ratios to the
     previous bar's close: (open, high, low, close) / previous close.
  3. One replay starts at the entry price and walks the rest of the day. For
     bar i it draws a past bar from slot i +- 2 (--window) at random and scales
     it to the current price. The stop is checked before the target in every
     bar, so a bar touching both counts as the stop.
  4. Outcomes: target first, stop first, or neither (still open at --until).
     R = the target's R at the target, -1 at the stop, else (price at --until -
     entry) / risk. A gap through the stop still counts -1R here; a real fill can
     be worse.
  5. Charges and slippage: Indian intraday charges (ndt/costs.py) and slippage
     (config "slippage", ndt/slippage.py: entry fills above the plan, the SL-M stop
     below its price, a flat-by exit as a market order) for the share count your
     max loss allows are taken off every outcome. The verdict is judged AFTER
     both: the share of replays (that hit a side) needed to break even is
     loss / (reward + loss) in rupees, which is above 1/(1+R).
  6. History: the plan's own rule re-run on every one of those real sessions.

Verdict, from the replays that hit a side: the target's share minus the
break-even share, in points: under 5 = "close to break-even" ("a coin flip" at
1R), 5 to 15 = "leans toward the target/stop", 15+ = "strongly toward".

How sure (doc["evidence"]): a Wilson 95% interval for the target's share of the
HISTORY trades that hit a side (n = those trades, not sessions; a trade still
open at the end is left out, like a replay that hits neither). When the
break-even share is inside it, or there are no such trades, the verdict starts
"Not enough evidence". The replays get a ROUGH interval with n = the pool's
sessions (10,000 replays redraw the same few sessions, so their count is not n).
About 60 sessions give roughly +-12 points at best: most plans will say so.

Optional modes (off by default; compare them with tools/grade.py before trusting one):
  --block-bootstrap N  draw runs of N consecutive bars from one random past session
                       at the same slots (keeps intraday momentum; --window unused)
  --scale-or           scale every bar's move by today's opening range (high/low - 1)
                       over the pool sessions' median, clamped to 0.5-2.0; needs the
                       plan day's range bars in the data
A simulation built from the stock's own recent bars is not a prediction:
results, news, circuits and halts can do what those sessions never did.
Same plan, same data, same --seed: the same numbers.
"""

import argparse
import datetime
import math
import random
import statistics

import _boot  # noqa: F401
from ndt import bars as B
from ndt import costs, slippage
from ndt.clock import OPEN, clock12, hm, now_ist, parse_clock, parse_now, session
from ndt.instruments import lookup
from ndt.util import NDTError, data_path, inr, load_config, read_json, to_tick, write_json

PLAN = data_path("plan.json")
OUT = data_path("timemachine.json")
OPEN_MIN = OPEN.hour * 60 + OPEN.minute
MIN_SESSIONS = 20
SAMPLE_PATHS = 120
BAND_PATHS = 2000
BAND_Q = (0.05, 0.25, 0.5, 0.75, 0.95)
HIST_BINS = 24
COIN_FLIP = 0.05
STRONG = 0.15
MANY_NEITHER = 0.40
YAHOO_LAST_UNTIL = 15 * 60 + 10       # Yahoo's NSE bars from 15:15 are not trades
Z95 = 1.96
SCALE_MIN, SCALE_MAX = 0.5, 2.0


# EXP-10 (EXPERIMENTS.md, adopted 2026-10-24): picked on development days of the sealed 40-session sweep, confirmed
# on held-out days. Shown next to the raw numbers; the verdict does not use them.
CALIBRATION = {"w": 0.8, "k": 1.25, "base": {"target": 0.242, "stop": 0.520, "neither": 0.238},
               "source": "EXP-10: 2,084 sealed 10:00 forecasts on F&O stocks, 2026-08-26..2026-10-23"}


def calibrated(mc, entry, cal=CALIBRATION):
    """The raw replay odds pulled toward the base rate, and the bands at the end widened (in log terms) by k."""
    w, k, b = cal["w"], cal["k"], cal["base"]
    out = {"p_target": round(w * mc["p_target"] + (1 - w) * b["target"], 4),
           "p_stop": round(w * mc["p_stop"] + (1 - w) * b["stop"], 4),
           "p_neither": round(w * mc["p_neither"] + (1 - w) * b["neither"], 4), "w": w, "k": k, "source": cal["source"]}
    band = (mc.get("bands") or [[mc["p5_close"], None, mc["median_close"], None, mc["p95_close"]]])[-1]
    for name, q in (("p5", mc["p5_close"]), ("p25", band[1]), ("p75", band[3]), ("p95", mc["p95_close"])):
        out[name] = round(entry * (q / entry) ** k, 2) if q else None
    return out


def wilson(k, n, z=Z95):
    """Wilson score interval for k successes in n trials -> (low, high), or None for n = 0."""
    if n <= 0:
        return None
    p = float(k) / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4.0 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def evidence_view(mc, nv, history):
    """How sure the numbers are. The history interval (Wilson 95%) is for the target's share of
    the real trades that hit a side (n = those trades, not sessions: a trade still open at the end
    is left out, as the replays that hit neither are); the verdict says "not enough evidence" when
    the break-even share is inside it, or when there are no such trades. The replays' interval is
    ROUGH: it uses n = the pool's sessions, because 10,000 replays redraw the same few sessions."""
    lv = lean(mc, nv)
    even = lv[2] if lv else None
    out = {"break_even_share": round(even, 4) if even is not None else None, "z": Z95}
    k = history.get("target", 0) or 0
    n = k + (history.get("stop", 0) or 0)
    iv = wilson(k, n)
    out["history"] = {"target": k, "hit_a_side": n, "triggered": history.get("triggered", 0) or 0,
                      "share": round(k / float(n), 4) if n else None,
                      "low": round(iv[0], 4) if iv else None, "high": round(iv[1], 4) if iv else None}
    ns = mc.get("pool_sessions") or 0
    if lv and ns:
        lo, hi = wilson(lv[1] * ns, ns)
        out["mc_rough"] = {"share": round(lv[1], 4), "n_sessions": ns, "low": round(lo, 4), "high": round(hi, 4),
                           "label": "rough"}
    else:
        out["mc_rough"] = None
    if even is None:
        out["enough"], out["why"] = False, "no replay hit the target or the stop"
    elif not iv:
        out["enough"], out["why"] = False, "no real trade in the history hit the target or the stop"
    else:
        out["enough"] = not (iv[0] <= even <= iv[1])
        out["why"] = "the break-even share %.0f %% is %s the history's 95 %% interval, %.0f %% to %.0f %% (%d of %d " \
                     "trades that hit a side)" % (100 * even, "outside" if out["enough"] else "inside", 100 * iv[0],
                                                  100 * iv[1], k, n)
    return out


def build_pool(sessions, last):
    pool = [[] for _ in range(last + 1)]
    for _, D in sessions:
        for i in range(1, last + 1):
            pc = D[i - 1]["c"]
            pool[i].append((D[i]["o"] / pc, D[i]["h"] / pc, D[i]["l"] / pc, D[i]["c"] / pc))
    return pool


def pct(a, q):
    return a[min(len(a) - 1, int(q * len(a)))]


def scale_pool(pool, factor):
    """Every bar's move from the previous close times `factor` (opening-range scaling)."""
    return [[tuple(1.0 + (x - 1.0) * factor for x in bar) for bar in slot] for slot in pool]


def or_scale(sessions, entry_day, n_or):
    """Today's opening range (high - low) / low over the pool sessions' median, clamped to 0.5-2.0.
    -> (factor, today, median, clamped) or raises when today's range bars are missing."""
    if not all(i in entry_day for i in range(n_or)):
        raise NDTError("--scale-or needs the plan day's opening-range bars (09:15 to %s) in the data"
                       % hm(_t(OPEN_MIN + 5 * n_or)))
    today = max(entry_day[i]["h"] for i in range(n_or)) / min(entry_day[i]["l"] for i in range(n_or)) - 1
    past = sorted(max(b["h"] for b in D[:n_or]) / min(b["l"] for b in D[:n_or]) - 1 for _, D in sessions)
    med = statistics.median(past)
    raw = today / med if med > 0 else 1.0
    f = min(SCALE_MAX, max(SCALE_MIN, raw))
    return round(f, 4), round(today, 6), round(med, 6), f != raw


def simulate(pool, entry, stop, target, k, last, replays=10000, seed=19, window=2, block=0):
    """block 0 (default): each bar drawn on its own from slot i +- window. block N: runs of N
    consecutive bars from one random past session at the same slots (a block bootstrap)."""
    risk = entry - stop
    r_target = round((target - entry) / risk, 4)
    n_sess = len(pool[min(last, k + 1)]) if block else 0

    def slot(rng, i):
        return i if window == 0 else min(last, max(1, i + rng.randint(-window, window)))

    def blocked(rng, i, st):
        if (i - (k + 1)) % block == 0:
            st[0] = rng.randrange(n_sess)
        return pool[i][st[0]]

    rng = random.Random(seed)
    choice = rng.choice
    outcomes, closes, paths = [], [], []
    for n in range(replays):
        p = entry
        outcome = None
        keep = n < SAMPLE_PATHS
        path = [entry]
        st = [0]
        for i in range(k + 1, last + 1):
            o, h, l, c = blocked(rng, i, st) if block else choice(pool[slot(rng, i)])
            hi, lo, cl = p * h, p * l, p * c
            if outcome is None:
                if lo <= stop:
                    outcome = "stop"
                elif hi >= target:
                    outcome = "target"
            p = cl
            if keep:
                path.append(round(p, 2))
        outcomes.append(outcome or "close")
        closes.append(p)
        if keep:
            paths.append(path)
    cnt = {x: outcomes.count(x) for x in ("target", "stop", "close")}
    green = sum(1 for o, p in zip(outcomes, closes) if o == "target" or (o == "close" and p > entry))
    Rs = [r_target if o == "target" else -1.0 if o == "stop" else (p - entry) / risk for o, p in zip(outcomes, closes)]
    srt = sorted(closes)
    rng = random.Random(seed)
    choice = rng.choice
    allp = []
    for n in range(BAND_PATHS):
        p = entry
        path = [entry]
        st = [0]
        for i in range(k + 1, last + 1):
            o, h, l, c = blocked(rng, i, st) if block else choice(pool[slot(rng, i)])
            p = p * c
            path.append(p)
        allp.append(path)
    bands = []
    for j in range(last - k + 1):
        col = sorted(pp[j] for pp in allp)
        bands.append([round(pct(col, q), 2) for q in BAND_Q])
    lo_, hi_ = pct(srt, 0.01), pct(srt, 0.99)
    W = (hi_ - lo_) / HIST_BINS
    bins = [0] * HIST_BINS
    for c in srt:
        b = int((c - lo_) / W) if W > 0 else 0
        if 0 <= b < HIST_BINS:
            bins[b] += 1
    return {"replays": replays, "seed": seed, "window": window, "block": block, "bars_left": last - k,
            "p_target": round(cnt["target"] / replays, 4), "p_stop": round(cnt["stop"] / replays, 4),
            "p_neither": round(cnt["close"] / replays, 4), "p_green": round(green / replays, 4),
            "median_close": round(pct(srt, 0.5), 2), "p5_close": round(pct(srt, 0.05), 2),
            "p95_close": round(pct(srt, 0.95), 2), "avg_R": round(statistics.mean(Rs), 3), "r_at_target": r_target,
            "bands": bands, "sample_paths": paths, "hist": {"lo": round(lo_, 2), "hi": round(hi_, 2), "bins": bins},
            "_outcomes": outcomes, "_closes": closes}


def net_view(mc, plan, cfg, tick=0.05):
    """Rupees after charges and slippage (ndt/slippage.py), for the share count your max loss allows."""
    entry, stop, target = plan["entry"], plan["stop"], plan["target"]
    try:
        max_loss = float(cfg.get("max_loss_per_trade_inr"))
    except (TypeError, ValueError):
        return None
    qty = slippage.max_qty(max_loss, entry, stop, tick, cfg)
    if qty <= 0:
        return {"qty": 0, "slippage": slippage.assumption(cfg)}
    m = slippage.trade_money(qty, entry, stop, target, tick, cfg)
    fe = m["fills"]["entry"]
    win, loss = m["win_net"], m["loss_net"]
    nets = []
    for o, p in zip(mc["_outcomes"], mc["_closes"]):
        if o == "target":
            nets.append(win)
        elif o == "stop":
            nets.append(-loss)
        else:
            px = slippage.exit_fill(p, tick, cfg)
            nets.append(qty * (px - fe) - costs.round_trip(qty, fe, px, cfg)["total"])
    return {"qty": qty, "win_net": round(win, 2), "loss_net": round(loss, 2),
            "charges_at_target": m["charges_at_target"], "charges_at_stop": m["charges_at_stop"],
            "slippage_at_target": m["slippage_at_target"], "slippage_at_stop": m["slippage_at_stop"],
            "slippage": slippage.assumption(cfg, m["fills"]), "avg_net_inr": round(statistics.mean(nets), 2),
            "avg_net_R": round(statistics.mean(nets) / loss, 3), "r_net_at_target": round(win / loss, 3),
            "break_even_share": round(loss / (win + loss), 4) if win > 0 else 1.0}


def lean(mc, nv):
    pt, ps = mc["p_target"], mc["p_stop"]
    if pt + ps <= 0:
        return None
    share = pt / (pt + ps)
    even = nv["break_even_share"] if nv and nv.get("qty") else 1.0 / (1.0 + (mc.get("r_at_target") or 1.0))
    return share - even, share, even


def verdict(mc, nv, until, evidence=None):
    text = verdict_replays(mc, nv, until)
    if evidence and not evidence.get("enough"):
        return "Not enough evidence: %s. Replays: %s" % (evidence["why"], text)
    return text


def verdict_replays(mc, nv, until):
    lv = lean(mc, nv)
    if lv is None:
        return "No replay reached the target or the stop by %s: the price at %s decides every one." % (until, until)
    d, share, even = lv
    r = mc.get("r_at_target") or 1.0
    one_r = abs(r - 1.0) < 0.005 and not (nv and nv.get("qty"))
    if abs(d) < COIN_FLIP:
        head = "Close to a coin flip" if one_r else "Close to break-even"
    elif abs(d) < STRONG:
        head = "Leans toward the target" if d > 0 else "Leans toward the stop"
    else:
        head = "Strongly toward the target" if d > 0 else "Strongly toward the stop"
    odds = "target first %.1f %% vs stop first %.1f %%" % (100 * mc["p_target"], 100 * mc["p_stop"])
    basis = ("after charges and slippage (%gR before, %gR after)" % (round(r, 2), nv["r_net_at_target"])) \
        if nv and nv.get("qty") else "at %gR" % round(r, 2)
    return ("%s: %s the target has to come first in %.0f %% of the replays that hit a side to break even; it did "
            "in %.0f %% (%s)." % (head, basis, 100 * even, 100 * share, odds))


def verdict_notes(mc, nv, until):
    notes = []
    lv = lean(mc, nv)
    if mc.get("p_neither", 0) > MANY_NEITHER and lv is not None:
        notes.append("%.1f %% of the replays hit neither by %s; the price at %s decides those."
                     % (100 * mc["p_neither"], until, until))
    avg = nv.get("avg_net_R") if nv and nv.get("qty") else mc.get("avg_R")
    if lv and abs(lv[0]) >= COIN_FLIP and avg and (avg > 0) != (lv[0] > 0):
        notes.append("Average R is %+.3f all the same: the replays that hit neither pull it the other way." % avg)
    return notes


def resolve_rule(plan, entry_day, tick):
    if str(plan.get("setup") or "orb").lower() != "orb":
        return None
    n = plan["or_minutes"] // 5
    rule = {"setup": "orb", "or_minutes": plan["or_minutes"], "stop_rule": plan.get("stop_rule") or "auto",
            "target_r": plan["target_r"], "stop_pct": round(100.0 * (plan["entry"] - plan["stop"]) / plan["entry"], 4)}
    if rule["stop_rule"] == "auto":
        rule["stop_rule"] = "pct"
        if all(i in entry_day for i in range(n)):
            oh = max(entry_day[i]["h"] for i in range(n))
            ol = min(entry_day[i]["l"] for i in range(n))
            if abs(to_tick((oh + ol) / 2, tick, "down") - plan["stop"]) < 0.005:
                rule["stop_rule"] = "or_mid"
            elif abs(to_tick(ol, tick, "down") - plan["stop"]) < 0.005:
                rule["stop_rule"] = "or_low"
    elif rule["stop_rule"] not in ("or_mid", "or_low"):
        rule["stop_rule"] = "pct"
    if rule["stop_rule"] != "pct":
        del rule["stop_pct"]
    return rule


def history_replay(sessions, rule, last, tick):
    n = rule["or_minutes"] // 5
    trades = []
    for d, D in sessions:
        oh = max(b["h"] for b in D[:n])
        ol = min(b["l"] for b in D[:n])
        kk = next((i for i in range(n, last + 1) if D[i]["c"] > oh), None)
        if kk is None:
            continue
        e = round(D[kk]["c"], 2)
        if rule["stop_rule"] == "or_mid":
            s = to_tick((oh + ol) / 2, tick, "down")
        elif rule["stop_rule"] == "or_low":
            s = to_tick(ol, tick, "down")
        else:
            s = to_tick(e * (1 - rule["stop_pct"] / 100.0), tick, "down")
        risk = e - s
        if risk <= 0:
            continue
        t = to_tick(e + rule["target_r"] * risk, tick, "nearest")
        oc = None
        for b in D[kk + 1:last + 1]:
            if b["l"] <= s:
                oc = "stop"
                break
            if b["h"] >= t:
                oc = "target"
                break
        cl = D[last]["c"]
        R = (t - e) / risk if oc == "target" else -1.0 if oc == "stop" else (cl - e) / risk
        trades.append({"date": d.isoformat(), "time": clock12(_t(OPEN_MIN + 5 * (kk + 1))), "entry": e, "stop": s,
                       "target": t, "outcome": oc or "close", "R": round(R, 2)})
    return {"sessions": len(sessions), "triggered": len(trades),
            "target": sum(1 for x in trades if x["outcome"] == "target"),
            "stop": sum(1 for x in trades if x["outcome"] == "stop"),
            "close": sum(1 for x in trades if x["outcome"] == "close"),
            "avg_R": round(statistics.mean(x["R"] for x in trades), 3) if trades else None,
            "rule": rule, "trades": trades}


def _t(minutes):
    return datetime.time(minutes // 60, minutes % 60)


def load_plan(a, now):
    if a.symbol:
        missing = [f for f in ("entry", "stop", "target", "entry_time") if getattr(a, f) is None]
        if missing:
            raise NDTError("with --symbol also give %s" % ", ".join("--" + m.replace("_", "-") for m in missing))
        raw = {"symbol": a.symbol.upper(), "date": a.date or now.date().isoformat(), "entry": a.entry, "stop": a.stop,
               "target": a.target, "entry_time": a.entry_time, "setup": a.setup,
               "opening_range": {"minutes": a.or_minutes}, "stop_rule": a.stop_rule}
    else:
        raw = read_json(a.plan, "plan (run nse-exit first, or pass --symbol --entry --stop --target --entry-time)")
    sym = str(raw.get("symbol") or "").upper()
    entry, stop, target = float(raw["entry"]), float(raw["stop"]), float(raw["target"])
    if not stop < entry < target:
        raise NDTError("a buy needs stop < entry < target (got %s, %s, %s)" % (stop, entry, target))
    if not raw.get("entry_time"):
        raise NDTError("the plan needs entry_time (the entry bar's close, e.g. 9:35 AM)")
    t = parse_clock(raw["entry_time"], "entry_time")
    close_min = t.hour * 60 + t.minute
    if (close_min - OPEN_MIN) % 5 or close_min <= OPEN_MIN:
        raise NDTError("entry_time %s is not a 5-minute bar close after 09:15 (e.g. 9:35 AM)" % raw["entry_time"])
    k = (close_min - OPEN_MIN) // 5 - 1
    orng = raw.get("opening_range") or {}
    return {"symbol": sym, "date": str(raw.get("date")), "setup": str(raw.get("setup") or "orb"), "entry": entry,
            "stop": stop, "target": target, "entry_time": clock12(t), "entry_bar": k,
            "or_minutes": int((orng or {}).get("minutes") or 15), "stop_rule": raw.get("stop_rule") or "auto",
            "target_r": round((target - entry) / (entry - stop), 2), "risk_per_share": round(entry - stop, 2),
            "flat_by": raw.get("flat_by")}


def run(a):
    now = parse_now(a.now)
    cfg = load_config()
    plan = load_plan(a, now)
    day = datetime.date.fromisoformat(plan["date"])
    s = session(day)
    if not s or s["kind"] != "regular":
        raise NDTError("%s is not a regular NSE session day" % plan["date"])
    row = lookup(plan["symbol"], need_intraday=False)
    tick = float(row["tick"])
    until = a.until or plan.get("flat_by") or cfg.get("flat_by") or "15:05"
    ut = parse_clock(until, "--until")
    until_min = ut.hour * 60 + ut.minute
    if (until_min - OPEN_MIN) % 5 or until_min > 15 * 60 + 30:
        raise NDTError("--until must be a 5-minute bar close no later than 15:30")
    raw, src, data_time = B.history_5m(plan["symbol"], day, 60, a.source, a.offline, now)
    if src.endswith("yahoo") and until_min > YAHOO_LAST_UNTIL:
        raise NDTError("with Yahoo data the replay must end by 15:10: Yahoo's NSE bars from 15:15 are not real "
                       "trades (use --until 15:05, or an Upstox token)")
    last = (until_min - OPEN_MIN) // 5 - 1
    k = plan["entry_bar"]
    if last <= k:
        raise NDTError("--until %s leaves nothing to replay after the %s entry" % (clock12(ut), plan["entry_time"]))
    # the entry day's own bars (for the stop rule and a sanity check)
    entry_day = {}
    for b in raw:
        if b["t"].date() == day and B.on_grid(b, 300):
            slot = int((b["t"] - datetime.datetime.combine(day, OPEN)).total_seconds()) // 300
            entry_day[slot] = b
    warn = []
    if k in entry_day:
        eb = entry_day[k]
        if not eb["l"] - tick <= plan["entry"] <= eb["h"] + tick:
            warn.append("the plan's entry %.2f is outside that bar's range %.2f to %.2f" % (plan["entry"], eb["l"], eb["h"]))
    else:
        warn.append("the entry bar (%s) is not in the data: the replay starts from the plan's numbers alone"
                    % hm(_t(OPEN_MIN + 5 * k)))
    sessions, short = B.full_sessions(raw, day, last)
    sessions = sessions[-a.sessions:] if a.sessions else sessions
    if len(sessions) < MIN_SESSIONS:
        raise NDTError("only %d complete session(s) of %s before %s in the %s data; the time machine needs at least %d"
                       % (len(sessions), plan["symbol"], plan["date"], src, MIN_SESSIONS))
    pool = build_pool(sessions, last)
    block = int(getattr(a, "block_bootstrap", 0) or 0)
    mode = {"block": block, "or_scale": None}
    if getattr(a, "scale_or", False):
        f, today, med, clamped = or_scale(sessions, entry_day, plan["or_minutes"] // 5)
        pool = scale_pool(pool, f)
        mode["or_scale"] = {"factor": f, "today_range": today, "pool_median_range": med, "clamped": clamped}
    mc = simulate(pool, plan["entry"], plan["stop"], plan["target"], k, last, a.replays, a.seed, a.window, block)
    nv = net_view(mc, plan, cfg, tick)
    u12 = clock12(ut)
    mc.update(until=hm(ut), pool_sessions=len(sessions), pool_from=sessions[0][0].isoformat(),
              pool_to=sessions[-1][0].isoformat(), band_times=[hm(_t(OPEN_MIN + 5 * (j + 1))) for j in range(k, last + 1)],
              mode=mode)
    rule = resolve_rule(plan, entry_day, tick)
    if rule:
        plan["stop_rule"] = rule["stop_rule"]
        history = history_replay(sessions, rule, last, tick)
    else:
        history = {"sessions": len(sessions), "triggered": 0, "rule": None, "trades": [],
                   "note": "skipped: the history replay knows the opening-range breakout (orb) only"}
    evidence = evidence_view(mc, nv, history)
    cal = calibrated(mc, plan["entry"])
    doc = {"created_by": "nse-timemachine", "created_at": now.strftime("%Y-%m-%d %H:%M:%S IST"), "source": src,
           "data": {"symbol": plan["symbol"], "interval": "5m", "short_sessions_left_out": short,
                    "data_time": data_time.strftime("%Y-%m-%d %H:%M") if data_time else None},
           "plan": plan, "mc": {k2: v for k2, v in mc.items() if not k2.startswith("_")}, "mc_calibrated": cal, "net": nv,
           "history": history, "evidence": evidence, "verdict": verdict(mc, nv, u12, evidence),
           "verdict_notes": verdict_notes(mc, nv, u12),
           "warnings": warn,
           "note": ("A simulation built from %s's own last %d complete sessions (%s data). It is not a prediction: "
                    "results, news, circuits and halts can do things those sessions never did."
                    % (plan["symbol"], len(sessions), src))}
    return doc


def pc(x):
    return "%.1f %%" % (100.0 * x)


def report(doc):
    p, m, h, nv = doc["plan"], doc["mc"], doc["history"], doc.get("net") or {}
    c = doc.get("mc_calibrated")
    until = clock12(_t(int(m["until"][:2]) * 60 + int(m["until"][3:])))
    wd = datetime.date.fromisoformat(p["date"]).strftime("%A")
    lines = [
        "%s buy, %s %s: entry %.2f at %s (bar %d), stop %.2f, target %.2f (%gR, risk %.2f a share)."
        % (p["symbol"], wd, p["date"], p["entry"], p["entry_time"], p["entry_bar"], p["stop"], p["target"],
           p["target_r"], p["risk_per_share"]),
        "%s replays of the rest of the session, %s to %s (%d five-minute bars), seed %d, %s data."
        % ("{:,}".format(m["replays"]), p["entry_time"], until, m["bars_left"], m["seed"], doc["source"]),
        (("Runs of %d consecutive bars are drawn from one of %s's last %d complete sessions at the same times "
          "(block bootstrap; %s to %s)." % (m["block"], p["symbol"], m["pool_sessions"], m["pool_from"], m["pool_to"]))
         if m.get("block") else
         ("Each bar is drawn from %s's own 5-minute bars at the same time of day (+-%d bars) over its last %d complete "
          "sessions (%s to %s)." % (p["symbol"], m["window"], m["pool_sessions"], m["pool_from"], m["pool_to"]))),
    ]
    sc = (m.get("mode") or {}).get("or_scale")
    if sc:
        lines.append("Every move is scaled x%.2f: today's opening range is %.2f %% vs the pool's median %.2f %%%s."
                     % (sc["factor"], 100 * sc["today_range"], 100 * sc["pool_median_range"],
                        " (clamped to %.1f-%.1f)" % (SCALE_MIN, SCALE_MAX) if sc["clamped"] else ""))
    lines += [
        "",
        "  target first   %s" % pc(m["p_target"]),
        "  stop first     %s" % pc(m["p_stop"]),
        "  neither        %-8s still open at %s" % (pc(m["p_neither"]), until),
        "  green          %-8s target first, or above the entry at %s (before charges)" % (pc(m["p_green"]), until),
        "",
        "  Price at %s: median %.2f, 90 %% of replays between %.2f and %.2f." % (until, m["median_close"],
                                                                              m["p5_close"], m["p95_close"]),
        ("  Calibrated (EXP-10: %.0f%% replays + %.0f%% base rate; bands widened x%.2f): target first %s, stop first %s, "
         "neither %s; 90 %% range %.2f to %.2f." % (100 * c["w"], 100 * (1 - c["w"]), c["k"], pc(c["p_target"]),
                                                   pc(c["p_stop"]), pc(c["p_neither"]), c["p5"], c["p95"]))
        if c else "",
        "  Average R before charges: %+.3f." % m["avg_R"],
    ]
    if nv.get("qty"):
        lines.append("  After charges and slippage, for %d shares (your max loss): win %s, loss %s, average %s a trade "
                     "(%+.3f R)." % (nv["qty"], inr(nv["win_net"], sign=True), inr(-nv["loss_net"]),
                                     inr(nv["avg_net_inr"], sign=True), nv["avg_net_R"]))
    if nv.get("slippage"):
        lines.append("  " + nv["slippage"][0].upper() + nv["slippage"][1:] + ".")
    lines.append("")
    if h.get("rule"):
        ru = h["rule"]
        words = {"or_mid": "opening-range midpoint", "or_low": "opening-range low"}.get(
            ru["stop_rule"], "%.2f %% under the entry" % ru.get("stop_pct", 0))
        if h["triggered"]:
            lines.append("History: the same rule (%d-min opening range, stop at the %s, %gR target) on those %d real "
                         "sessions fired %d times: %d target, %d stop, %d neither. Average R %+.3f (before charges)."
                         % (ru["or_minutes"], words, ru["target_r"], h["sessions"], h["triggered"], h["target"],
                            h["stop"], h["close"], h["avg_R"]))
        else:
            lines.append("History: the same rule never fired in those %d sessions." % h["sessions"])
    else:
        lines.append("History: " + h.get("note", "skipped."))
    ev = doc.get("evidence") or {}
    hv, mr = ev.get("history") or {}, ev.get("mc_rough")
    if hv.get("hit_a_side"):
        lines.append("  95 %% interval for the target's share of those trades: %.0f %% to %.0f %% (%d of %d that hit a "
                     "side; %d of %d triggered were still open at %s and are left out)."
                     % (100 * hv["low"], 100 * hv["high"], hv["target"], hv["hit_a_side"],
                        hv["triggered"] - hv["hit_a_side"], hv["triggered"], until))
    if mr:
        lines.append("  Replays: the target came first in %.0f %% of those that hit a side; a ROUGH 95 %% interval is "
                     "%.0f %% to %.0f %% (n = %d pool sessions, not %s replays)."
                     % (100 * mr["share"], 100 * mr["low"], 100 * mr["high"], mr["n_sessions"], "{:,}".format(m["replays"])))
    lines += ["", doc["verdict"]] + list(doc.get("verdict_notes") or []) + [""]
    for w in doc.get("warnings") or []:
        lines.append("Note: " + w + ".")
    short = doc["data"]["short_sessions_left_out"]
    if short:
        lines.append("Left out %d incomplete session(s): %s." % (len(short), ", ".join(x["date"] for x in short[-8:])))
    lines.append(doc["note"] + " Repeat this run with --seed %d." % m["seed"])
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("run")
    p.add_argument("--plan", default=PLAN)
    p.add_argument("--symbol")
    p.add_argument("--date")
    p.add_argument("--entry", type=float)
    p.add_argument("--stop", type=float)
    p.add_argument("--target", type=float)
    p.add_argument("--entry-time")
    p.add_argument("--setup", default="orb")
    p.add_argument("--or-minutes", type=int, default=15)
    p.add_argument("--stop-rule", default="auto", choices=["auto", "or_mid", "or_low", "pct"])
    p.add_argument("--replays", type=int, default=10000)
    p.add_argument("--seed", type=int, default=19)
    p.add_argument("--window", type=int, default=2)
    p.add_argument("--sessions", type=int, default=0, help="use only the last N complete sessions")
    p.add_argument("--block-bootstrap", type=int, default=0, metavar="N",
                   help="draw runs of N consecutive bars from one past session (default 0: off)")
    p.add_argument("--scale-or", action="store_true",
                   help="scale every move by today's opening range vs the pool's median (clamped 0.5-2.0)")
    p.add_argument("--until", help="end each replay here (default: flat_by, 15:05)")
    p.add_argument("--source", default="auto", choices=["auto", "upstox", "yahoo"])
    p.add_argument("--offline")
    p.add_argument("--now")
    p.add_argument("--json", action="store_true")
    p.add_argument("--write", nargs="?", const=OUT)
    a = ap.parse_args()
    if a.cmd != "run":
        ap.print_help()
        return 1
    if not 1 <= a.replays <= 1000000 or not 0 <= a.window <= 10:
        raise NDTError("--replays 1 to 1,000,000 and --window 0 to 10")
    if not 0 <= a.block_bootstrap <= 75:
        raise NDTError("--block-bootstrap wants a block length of 1 to 75 bars (0 = off)")
    doc = run(a)
    if a.write:
        write_json(a.write, doc)
    if a.json:
        import json
        slim = dict(doc, mc={k: v for k, v in doc["mc"].items() if k not in ("sample_paths",)})
        print(json.dumps(slim, indent=2, default=str))
    else:
        print("\n".join(report(doc)))
        if a.write:
            print("Wrote data/timemachine.json.")
        print("Next: nse-budget sizes it to your budget and max loss.")
    return 0


if __name__ == "__main__":
    _boot.run(main)
