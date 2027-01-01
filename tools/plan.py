#!/usr/bin/env python3
"""EXP-25, the paper plan: which shares, how many units, and how each one did. Reads sealed EXP-24 files only.

    python3 tools/plan.py make  [--day YYYY-MM-DD]   # seal forward-plan/<day>/plan.json from the 09:2x adaptive file
    python3 tools/plan.py grade [--day YYYY-MM-DD]   # grade the plan with EXP-24's graded rows, update the account
    python3 tools/plan.py show  [--day YYYY-MM-DD]
    python3 tools/plan.py whatif                      # replay the sizing rule over every already-graded day

The plan is written ONCE per day and never edited (a second `make` reads the sealed file). It never writes into
forward/, forward-kronos/, forward-movers/ or forward-adaptive/. Paper money only; nothing places an order.
Not advice. Exit code 0 on success, 1 on an error.
"""

import argparse
import glob
import hashlib
import json
import os
import sys

import _boot  # noqa: F401
from ndt import costs, sizing
from ndt.clock import now_ist
from ndt.util import NDTError, ROOT, load_config, read_json, write_json

OUT = os.path.join(ROOT, "forward-plan")
ACCOUNT = os.path.join(OUT, "account.json")
DRY = False                      # True (telegram preview): compute and show, write nothing


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def plan_path(day):
    return os.path.join(OUT, day, "plan.json")


def account_state(cfg=None):
    st = read_json(ACCOUNT, "plan account", required=False)
    if not st:
        st = {"start": sizing.settings(cfg)["account"], "balance": sizing.settings(cfg)["account"], "days": {}}
    return st


def run_lengths(history):
    """history: list of sets of symbols picked, oldest first. -> {symbol: days in a row up to the latest entry}."""
    out, alive = {}, None
    for syms in reversed(history):
        alive = set(syms) if alive is None else alive & set(syms)
        if not alive:
            break
        for sym in alive:
            out[sym] = out.get(sym, 0) + 1
    return out


def streaks(day):
    """{symbol: how many days in a row it was picked, counting back from the day before `day`}."""
    days = sorted(d for d in (os.path.basename(os.path.dirname(f)) for f in glob.glob(os.path.join(OUT, "*", "plan.json")))
                  if d < day)
    return run_lengths([{x["symbol"] for x in (read_json(plan_path(d), "plan", required=False) or {}).get("picks", [])}
                        for d in days])


def liquidity():
    """{symbol: median daily traded value, Rs crore} from today's under-Rs-100 list (the panel shares are all big)."""
    u = read_json(os.path.join(ROOT, "cloud", "under100", "today.json"), "under list", required=False) or {}
    return {p["symbol"]: p["median_value_cr"] for p in u.get("picks", []) if p.get("median_value_cr") is not None}


def net_after_slippage(units, buy, sell, cfg=None):
    """(gross, charges, net) with realistic fills: we buy a little above and sell a little below the screen price."""
    sl = sizing.settings(cfg)["slippage_pct"] / 100.0
    return costs.net_pnl(units, buy * (1 + sl), sell * (1 - sl), cfg)


def first_adaptive(day):
    files = sorted(glob.glob(os.path.join(ROOT, "forward-adaptive", day, "[0-9][0-9][0-9][0-9].json")))
    if not files:
        return None
    with open(files[0], encoding="utf-8") as fh:
        return json.load(fh)


def _seal(doc):
    body = json.dumps({k: v for k, v in doc.items() if k != "sha256"}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


def make(day, cfg=None):
    path = plan_path(day)
    if os.path.exists(path):
        return read_json(path, "plan")
    src = first_adaptive(day)
    if not src or not src.get("predictions"):
        return None
    st = account_state(cfg)
    # the trust in the coin that THIS file used (state before today's grading, no look-ahead)
    wts = src["predictions"][0].get("weights_used") or {}
    coin = wts.get("coin", 1.0)
    liq = liquidity()
    picks, info = sizing.size_picks(src["predictions"], coin, st["balance"], cfg, streaks(day), liq)
    each = (sum(x["amount"] for x in picks) / len(picks)) if picks else min(info["deploy_rupees"] / 3.0, st["balance"] * sizing.settings(cfg)["max_one"])
    control = [{"symbol": p["symbol"], "price": p["price"], "units": max(1, int(each // p["price"]))}
               for p in sizing.random_control(src["predictions"], 3, day, cfg, liq)]
    doc = {"experiment": "EXP-25b", "kind": "paper plan", "day": day, "made_ist": now_ist().strftime("%Y-%m-%d %H:%M:%S"),
           "source": "forward-adaptive/%s first file (made %s)" % (day, src.get("made_ist")), "account_before": st["balance"],
           "weights": wts, "info": info, "picks": picks, "control": control,
           "watch": sizing.watch_list(src["predictions"], [x["symbol"] for x in picks], 3, cfg), "sell_at": "15:15"}
    doc["sha256"] = _seal(doc)
    if not DRY:
        write_json(path, doc)
    return doc


def grade(day, cfg=None):
    path = plan_path(day)
    doc = read_json(path, "plan", required=False) or make(day, cfg)
    g = read_json(os.path.join(ROOT, "forward-adaptive", day, "grade.json"), "adaptive grade", required=False)
    if not doc or not g:
        return None
    ends = {r["symbol"]: r for r in g.get("rows", []) if r.get("first_run")}
    out, total = [], 0.0
    for p in doc["picks"]:
        r = ends.get(p["symbol"])
        if not r or r.get("end") is None:
            out.append(dict(p, end=None, net=None))
            continue
        gross, ch, net = net_after_slippage(p["units"], p["price"], r["end"], cfg)
        out.append(dict(p, end=r["end"], gross=gross, charges=ch, net=net))
        total += net
    graded = [o for o in out if o.get("net") is not None]
    res = {"day": day, "rows": out, "net": round(total, 2), "all_graded": len(graded) == len(out)}
    cout, ctot = [], 0.0
    for c in doc.get("control") or []:
        r = ends.get(c["symbol"])
        if r and r.get("end") is not None:
            n = net_after_slippage(c["units"], c["price"], r["end"], cfg)[2]
            cout.append(dict(c, end=r["end"], net=n))
            ctot += n
    res["control"] = {"rows": cout, "net": round(ctot, 2)}
    res["direction"] = direction_day(g)
    res["watch"] = [dict(w, end=(ends.get(w["symbol"]) or {}).get("end")) for w in (doc.get("watch") or [])]
    st = account_state(cfg)
    if res["all_graded"] and day not in st["days"] and not DRY:
        st["days"][day] = {"net": res["net"], "trades": len(out), "wins": sum(1 for o in out if o["net"] > 0)}
        st["balance"] = round(st["start"] + sum(d["net"] for d in st["days"].values()), 2)
        write_json(ACCOUNT, st)
    res["balance"] = st["balance"] + (res["net"] if DRY and day not in st["days"] else 0)
    if not DRY:
        write_json(os.path.join(OUT, day, "grade.json"), res)
    return res


def direction_day(g):
    """How often the model's price guess pointed the right way (up/down vs the price at forecast time), all shares."""
    n = hit = 0
    for r in g.get("rows", []):
        if r.get("first_run") and r.get("median") and r.get("end") is not None and r.get("group") != "market" and r["end"] != r["price"]:
            n += 1
            hit += (r["median"] >= r["price"]) == (r["end"] > r["price"])
    return {"n": n, "hits": hit}


def scoreboard():
    """Guess A (share's own history median) vs guess B (implied by the combined models' chance): over every graded
    non-market forecast that carries both, how often each pointed the right way and how far each was from the real 15:15 price."""
    out = {"n": 0, "hit_a": 0, "hit_b": 0, "err_a": 0.0, "err_b": 0.0, "days": 0}
    for f in sorted(glob.glob(os.path.join(ROOT, "forward-adaptive", "*", "grade.json"))):
        g = read_json(f, "adaptive grade", required=False) or {}
        used = False
        for r in g.get("rows", []):
            a, b, px, end = r.get("median"), r.get("guess_chance"), r.get("price"), r.get("end")
            if not (r.get("first_run") and a and b and px and end) or r.get("group") == "market" or end == px:
                continue
            out["n"] += 1
            used = True
            out["hit_a"] += (a >= px) == (end > px)
            out["hit_b"] += (b >= px) == (end > px)
            out["err_a"] += abs(a - end) / px
            out["err_b"] += abs(b - end) / px
        out["days"] += used
    return out


def record(cfg=None):
    """Everything the weekly message needs, from the graded plan files: days, model vs random, direction hit rate."""
    out = {"days": [], "model": 0.0, "control": 0.0, "trades": 0, "wins": 0, "dir_n": 0, "dir_hits": 0}
    for f in sorted(glob.glob(os.path.join(OUT, "*", "grade.json"))):
        g = read_json(f, "plan grade", required=False) or {}
        if not g.get("all_graded"):
            continue
        d = {"day": g["day"], "net": g["net"], "control": (g.get("control") or {}).get("net"), "trades": len(g["rows"]),
             "wins": sum(1 for x in g["rows"] if (x.get("net") or 0) > 0)}
        out["days"].append(d)
        out["model"] += d["net"]
        out["control"] += d["control"] or 0.0
        out["trades"] += d["trades"]
        out["wins"] += d["wins"]
    for f in sorted(glob.glob(os.path.join(ROOT, "forward-adaptive", "*", "grade.json"))):     # direction: every graded day
        d = direction_day(read_json(f, "adaptive grade", required=False) or {})
        out["dir_n"] += d["n"]
        out["dir_hits"] += d["hits"]
    return out


def whatif(cfg=None):
    """Replay the rule on every graded day with a fixed Rs 25,000 start, compounding. Honest: uses only each
    day's own sealed weights and chances."""
    days = sorted(os.path.basename(os.path.dirname(f)) for f in glob.glob(os.path.join(ROOT, "forward-adaptive", "*", "grade.json")))
    bal, tot_n, wins, rows, hist = sizing.settings(cfg)["account"], 0, 0, [], []
    for day in days:
        src = first_adaptive(day)
        g = read_json(os.path.join(ROOT, "forward-adaptive", day, "grade.json"), "g", required=False)
        if not src or not g:
            continue
        coin = (src["predictions"][0].get("weights_used") or {}).get("coin", 1.0)
        picks, info = sizing.size_picks(src["predictions"], coin, bal, cfg, run_lengths(hist))
        hist.append({x["symbol"] for x in picks})
        ends = {r["symbol"]: r for r in g["rows"] if r.get("first_run")}
        net = 0.0
        for p in picks:
            r = ends.get(p["symbol"])
            if r and r.get("end") is not None:
                n = net_after_slippage(p["units"], p["price"], r["end"], cfg)[2]
                net += n
                tot_n += 1
                wins += n > 0
        bal += net
        rows.append((day, len(picks), round(net, 1), round(bal, 1), info["best_chance"]))
    return rows, tot_n, wins


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("make", "grade", "show", "whatif"))
    ap.add_argument("--day")
    a = ap.parse_args()
    day = a.day or now_ist().date().isoformat()
    cfg = load_config()
    try:
        if a.what == "whatif":
            rows, n, w = whatif(cfg)
            _say("day         picks  net Rs   balance  best chance")
            for r in rows:
                _say("%s %5d %8.1f %9.1f   %s" % (r[0], r[1], r[2], r[3], r[4]))
            _say("%d trades, %d made money, ending balance Rs %.0f" % (n, w, rows[-1][3] if rows else 0))
            return 0
        res = make(day, cfg) if a.what in ("make", "show") else grade(day, cfg)
        _say(json.dumps(res, indent=1) if res else "nothing to do for %s (no sealed adaptive file / grade yet)" % day)
        return 0
    except NDTError as e:
        _say("error:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
