#!/usr/bin/env python3
"""Grader (nse-grade): what each suggestion's rule would have done, measured the same way every day.

    python3 tools/grade.py run                          # grade every suggestion whose horizon has finished
    python3 tools/grade.py run --kind scan_orb --since 2026-10-01
    python3 tools/grade.py run --now "2026-10-23 16:00" --source yahoo
    python3 tools/grade.py show                         # hit rates and averages by kind and setup
    python3 tools/grade.py show --kind scan_daily --json

Grades go to the journal's grades table (data/journal.db): one row per suggestion and
horizon, unique on (suggestion_id, horizon). A rerun never adds a second row and never
changes one. They measure the RULE, not your trades (ticket.py records those).

Horizons:
  intraday  scan_orb and entry (orb) suggestions. The plan rule nse-exit uses by
            default (tools/exit.py compute, same rounding and refusals): entry at the
            trigger close, stop at the opening-range midpoint (rounded down to the
            tick), target 2R (nearest tick), out at flat_by (config, 15:05) as a market
            order. It walks that day's bars starting AFTER the trigger bar closed: stop
            before target in every bar (a bar touching both is a stop), a bar that opens
            past a level fills at its open, a bar starting at flat_by exits at its open.
            Shares = what max_loss_per_trade_inr allows; charges (ndt/costs.py) and
            slippage (ndt/slippage.py) come off. A plan the rule refuses (risk under
            0.05% or two ticks) is graded "refused". Graded only once the session has
            closed (15:30 IST). Bars: Upstox with a token, else Yahoo (5-minute bars
            reach back about 60 days).
  5d, 20d   under100 picks (tools/under100.py): the same measurement over 5 and 20 sessions (one week, one month).
  1d, 5d    scan_daily suggestions: the close 1 and 5 regular sessions after the scan's
            close date (NSE holidays and special sessions skipped) against the scan-day
            close, NIFTY 50 over the same days, the return from the next session's open
            (you cannot buy at the close you scanned), and the highest high and lowest
            low on the way. Yahoo daily bars (SYMBOL.NS and ^NSEI; free, unofficial).
            Graded only after 15:45 IST on the horizon day, when its close is final.
No look-ahead: a grade uses bars up to its horizon only, and only once they are complete.
Entry suggestions with setup "level" are skipped (no default stop rule).
`show` counts a breakout once even if several scans and an entry logged it (same
symbol, day and trigger time). Fewer than 30 graded trades is not evidence of anything.
Exit code 0 when something was graded (run) or shown (show), else 1.
"""

import argparse
import datetime
import json

import _boot  # noqa: F401
from ndt import bars as B
from ndt import costs, journal, slippage, yahoo
from ndt.clock import parse_clock, parse_hhmm, parse_now, session
from ndt.instruments import lookup
from ndt.util import DISCLAIMER, NDTError, inr, load_config

import exit as EX     # the plan rule nse-exit uses

KINDS = ("scan_orb", "entry", "scan_daily", "under100", "allprices")
INTRADAY = "intraday"
DAILY_HORIZONS = (("1d", 1), ("5d", 5))
UNDER100_HORIZONS = (("5d", 5), ("20d", 20))    # tools/under100.py picks: one week and one month
SESSIONS = dict(DAILY_HORIZONS + UNDER100_HORIZONS)
TARGET_R = 2.0
DAILY_FINAL = datetime.time(15, 45)
RULE = "orb: entry at the trigger close, stop at the opening-range midpoint, 2R target, flat by %s"
MIN_EVIDENCE = 30


# ---------------------------------------------------------------- intraday

def intraday_setup(sug):
    """A scan_orb / entry suggestion -> ({date, entry, trigger_end, or_high, or_low, interval}, None) or (None, why)."""
    d = sug.get("details") or {}
    try:
        if sug["kind"] == "scan_orb":
            return {"date": datetime.date.fromisoformat(str(sug["as_of"])[:10]), "entry": float(d["price"]),
                    "trigger_end": parse_clock(d["at"], "trigger time"), "or_high": float(d["or_high"]),
                    "or_low": float(d["or_low"]), "interval": "5m"}, None
        if (d.get("setup") or "orb") != "orb":
            return None, "a %s setup has no default stop rule" % d.get("setup")
        trig, orr = d.get("trigger") or {}, d.get("opening_range") or {}
        return {"date": datetime.date.fromisoformat(str(d["date"])), "entry": float(trig["price"]),
                "trigger_end": parse_hhmm(trig["close_time"], "trigger time"), "or_high": float(orr["high"]),
                "or_low": float(orr["low"]), "interval": d.get("interval") or "5m"}, None
    except (KeyError, TypeError, ValueError, NDTError) as e:
        return None, "the suggestion's details are incomplete (%s)" % e


def grade_intraday(setup, bars, tick, cfg, target_r=TARGET_R, stop_rule="or_mid"):
    """Pure: the plan rule on one session's closed bars (default: or-mid stop, 2R; tools/backtest.py tries others).
    -> (metrics, None) or (None, why)."""
    flat = parse_hhmm(cfg.get("flat_by") or "15:05", "flat_by")
    rule = RULE % flat.strftime("%H:%M")
    if (stop_rule, target_r) != ("or_mid", TARGET_R):
        rule = "orb: entry at the trigger close, stop at the %s, %gR target, flat by %s" % (
            {"or_mid": "opening-range midpoint", "or_low": "opening-range low"}[stop_rule], target_r, flat.strftime("%H:%M"))
    try:
        p = EX.compute(setup["entry"], tick, stop_rule, None, "r", target_r, setup["or_high"], setup["or_low"])
    except NDTError as e:
        return {"rule": rule, "outcome": "refused", "why": str(e)}, None
    e, stop, target, risk = p["entry"], p["stop"], p["target"], p["risk"]
    start = datetime.datetime.combine(setup["date"], setup["trigger_end"])
    after = sorted((b for b in bars if b["t"] >= start and b["t"].date() == setup["date"]), key=lambda b: b["t"])
    if not after:
        return None, "no bars after the trigger at %s" % setup["trigger_end"].strftime("%H:%M")
    hit, hi, lo, n = None, None, None, 0
    for b in after:
        if b["t"].time() >= flat:
            hit = ("flat", b["o"], b["t"], "entry")
            break
        n += 1
        hi = b["h"] if hi is None else max(hi, b["h"])
        lo = b["l"] if lo is None else min(lo, b["l"])
        if b["l"] <= stop:
            hit = ("stop", min(stop, b["o"]), b["t"], "stop")
            break
        if b["h"] >= target:
            hit = ("target", max(target, b["o"]), b["t"], "target")
            break
    if hit is None:
        last = after[-1]
        if last["end"].time() < flat:
            return None, "the bars stop at %s, before flat_by %s" % (last["end"].strftime("%H:%M"), flat.strftime("%H:%M"))
        hit = ("flat", last["c"], last["end"], "entry")
    outcome, px, when, leg = hit
    f = slippage.fills(e, stop, target, tick, cfg)
    xfill = slippage.exit_fill(px, tick, cfg, leg)
    try:
        max_loss = float(cfg.get("max_loss_per_trade_inr"))
    except (TypeError, ValueError):
        max_loss = None
    qty = slippage.max_qty(max_loss, e, stop, tick, cfg) if max_loss else 0
    ch = costs.round_trip(qty, f["entry"], xfill, cfg)["total"] if qty else None
    pnl = round(qty * (xfill - f["entry"]) - ch, 2) if qty else None
    loss_at_stop = slippage.trade_money(qty, e, stop, None, tick, cfg)["loss_net"] if qty else None
    m = {"rule": rule, "outcome": outcome, "gap": bool((outcome == "stop" and px < stop) or
                                                        (outcome == "target" and px > target)),
         "entry": e, "entry_fill": f["entry"], "stop": stop, "target": target, "risk_per_share": risk,
         "exit_price": round(px, 2), "exit_fill": xfill, "exit_time": when.strftime("%H:%M"),
         "r_gross": round((px - e) / risk, 3), "qty": qty, "charges": ch, "pnl_net": pnl,
         "r_net": round(pnl / loss_at_stop, 3) if (qty and loss_at_stop) else None,
         "mfe_r": round((hi - e) / risk, 3) if hi is not None else None,
         "mae_r": round((lo - e) / risk, 3) if lo is not None else None, "bars_held": n,
         "trigger_end": setup["trigger_end"].strftime("%H:%M"), "slippage": slippage.assumption(cfg, f)}
    return m, None


# ---------------------------------------------------------------- daily

def next_sessions(day, n):
    """The next n REGULAR sessions after `day` (holidays, weekends and special sessions skipped)."""
    out, x = [], day
    for _ in range(n * 4 + 20):
        x += datetime.timedelta(days=1)
        s = session(x)
        if s and s["kind"] == "regular":
            out.append(x)
            if len(out) == n:
                return out
    raise NDTError("the NSE calendar after %s is not known far enough ahead" % day)


def grade_daily(sug, stock, nifty, n):
    """Pure: returns over n sessions after the scan's close date. stock/nifty: daily bars.
    -> (metrics, None) or (None, why). The caller checks the horizon has finished."""
    d = sug.get("details") or {}
    try:
        t0 = datetime.date.fromisoformat(str(d["close_date"]))
    except (KeyError, TypeError, ValueError):
        return None, "the suggestion has no close_date"
    days = next_sessions(t0, n)
    sb = {b["t"].date(): b for b in stock}
    nb = {b["t"].date(): b for b in nifty}
    for name, book, need in (("the stock", sb, [t0] + days), ("NIFTY 50", nb, [t0, days[-1]])):
        miss = [x.isoformat() for x in need if x not in book]
        if miss:
            return None, "no daily bar for %s on %s" % (name, ", ".join(miss))
    c0, cn, o1 = sb[t0]["c"], sb[days[-1]]["c"], sb[days[0]]["o"]
    n0, nn = nb[t0]["c"], nb[days[-1]]["c"]
    ret, nret = 100.0 * (cn / c0 - 1), 100.0 * (nn / n0 - 1)
    m = {"close_date": t0.isoformat(), "horizon_date": days[-1].isoformat(), "sessions": n,
         "setups": d.get("setups"), "scan_price": d.get("price"), "close": c0, "close_n": cn,
         "ret_pct": round(ret, 3), "next_open": o1, "ret_from_next_open_pct": round(100.0 * (cn / o1 - 1), 3),
         "nifty_close": n0, "nifty_close_n": nn, "nifty_ret_pct": round(nret, 3), "excess_pct": round(ret - nret, 3),
         "beat_nifty": ret > nret,
         "max_up_pct": round(100.0 * (max(sb[x]["h"] for x in days) / c0 - 1), 3),
         "max_down_pct": round(100.0 * (min(sb[x]["l"] for x in days) / c0 - 1), 3)}
    sp = d.get("price")
    if sp and abs(float(sp) / c0 - 1) > 0.005:
        m["note"] = ("the scan's close %.2f differs from Yahoo's daily close %.2f now (a split or bonus adjusts past "
                     "closes); both closes here are from the same download" % (float(sp), c0))
    return m, None


# ---------------------------------------------------------------- data (cached per run)

class Data(object):
    def __init__(self, source="auto", now=None):
        self.source, self.now, self._c = source, now, {}

    def intraday(self, sym, day, interval):
        k = ("i", sym, day, interval)
        if k not in self._c:
            doc = B.day_bars(sym, day, interval, now=self.now, source=self.source)
            self._c[k] = (doc["bars"], doc["source"])
        return self._c[k]

    @staticmethod
    def _rng(day, now):
        back = (now.date() - day).days + 10
        return "3mo" if back <= 85 else "6mo" if back <= 175 else "1y" if back <= 360 else "2y"

    def daily(self, sym, since):
        rng = self._rng(since, self.now)
        k = ("d", sym, rng)
        if k not in self._c:
            self._c[k] = yahoo.chart(sym, rng, "1d")["bars"]
        return self._c[k]

    def nifty(self, since):
        rng = self._rng(since, self.now)
        k = ("n", rng)
        if k not in self._c:
            # yahoo.chart() adds ".NS" to a symbol: fetch the index (^NSEI) and parse the same way
            raw = yahoo._get("/v8/finance/chart/%%5ENSEI?range=%s&interval=1d" % rng)
            self._c[k] = yahoo.chart("NIFTY 50", rng, "1d", text=raw)["bars"]
        return self._c[k]


def horizons(sug):
    if sug["kind"] in ("scan_orb", "entry"):
        return [INTRADAY]
    if sug["kind"] in ("under100", "allprices"):
        return [h for h, _ in UNDER100_HORIZONS]
    return [h for h, _ in DAILY_HORIZONS]


def grade_one(sug, horizon, data, cfg, now):
    """-> ("graded", metrics, source) | ("pending", why, None) | ("skipped", why, None)."""
    if horizon == INTRADAY:
        setup, why = intraday_setup(sug)
        if not setup:
            return "skipped", why, None
        s = session(setup["date"])
        if not s:
            return "skipped", "%s was not a trading day" % setup["date"], None
        if now < datetime.datetime.combine(setup["date"], s["close"]):
            return "pending", "the %s session has not closed" % setup["date"], None
        tick = float(lookup(sug["symbol"], need_intraday=False)["tick"])
        bars, src = data.intraday(sug["symbol"], setup["date"], setup["interval"])
        m, why = grade_intraday(setup, bars, tick, cfg)
        return ("graded", m, "%s %s bars" % (src, setup["interval"])) if m else ("skipped", why, None)
    n = SESSIONS[horizon]
    d = sug.get("details") or {}
    try:
        t0 = datetime.date.fromisoformat(str(d["close_date"]))
    except (KeyError, TypeError, ValueError):
        return "skipped", "the suggestion has no close_date", None
    last = next_sessions(t0, n)[-1]
    if now < datetime.datetime.combine(last, DAILY_FINAL):
        return "pending", "the %s horizon ends with the %s close" % (horizon, last), None
    m, why = grade_daily(sug, data.daily(sug["symbol"], t0), data.nifty(t0), n)
    return ("graded", m, "yahoo daily (%s.NS, ^NSEI)" % sug["symbol"]) if m else ("skipped", why, None)


def run_grades(sugs, data, cfg, now, store=True):
    """Grade every (suggestion, horizon) not graded yet. -> (counts, lines)."""
    counts = {"graded": 0, "already": 0, "pending": 0, "skipped": 0, "failed": 0}
    lines = []
    for s in sorted(sugs, key=lambda x: x["id"]):
        for h in horizons(s):
            if journal.graded(s["id"], h):
                counts["already"] += 1
                continue
            try:
                status, payload, src = grade_one(s, h, data, cfg, now)
            except NDTError as e:
                counts["failed"] += 1
                lines.append("  could not grade #%d %s %s (%s): %s" % (s["id"], s["kind"], s["symbol"], h, e))
                continue
            counts[status] += 1
            if status == "graded":
                if store:
                    journal.add_grade(s["id"], h, payload, src)
                lines.append("  " + describe(s, h, payload))
            elif status == "skipped":
                lines.append("  skipped #%d %s %s (%s): %s" % (s["id"], s["kind"], s["symbol"], h, payload))
    return counts, lines


def describe(s, h, m):
    head = "#%d %s %s %s, %s:" % (s["id"], s["kind"], s["symbol"], s["as_of"], h)
    if h == INTRADAY:
        if m["outcome"] == "refused":
            return "%s the plan rule refuses it (%s)" % (head, m["why"])
        money = (", %s net for %d shares (%+.2fR)" % (inr(m["pnl_net"], sign=True), m["qty"], m["r_net"])) \
            if m.get("qty") else ""
        return "%s %s at %s (%.2f, %+.2fR before costs)%s" % (head, m["outcome"] + (" (gap)" if m.get("gap") else ""),
                                                            m["exit_time"], m["exit_price"], m["r_gross"], money)
    return "%s %+.2f%% to %s vs NIFTY 50 %+.2f%% (excess %+.2f points; from the next open %+.2f%%)" % (
        head, m["ret_pct"], m["horizon_date"], m["nifty_ret_pct"], m["excess_pct"], m["ret_from_next_open_pct"])


# ---------------------------------------------------------------- summary

def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 3) if xs else None


def summarise(rows):
    """Aggregates for `show`. Intraday breakouts are counted once per (symbol, day, trigger time, entry)."""
    out = {"intraday": {}, "daily": {}}
    seen = set()
    for r in sorted(rows, key=lambda x: x["id"]):
        m = r["metrics"]
        if r["horizon"] == INTRADAY:
            key = (r["symbol"], str(r["as_of"])[:10], m.get("trigger_end"), m.get("entry"))
            if key in seen:
                continue
            seen.add(key)
            g = out["intraday"].setdefault("orb", {"n": 0, "refused": 0, "target": 0, "stop": 0, "flat": 0,
                                                   "_r": [], "_rg": [], "_pnl": []})
            if m.get("outcome") == "refused":
                g["refused"] += 1
                continue
            g["n"] += 1
            g[m["outcome"]] = g.get(m["outcome"], 0) + 1
            g["_r"].append(m.get("r_net"))
            g["_rg"].append(m.get("r_gross"))
            g["_pnl"].append(m.get("pnl_net"))
        else:
            for tag in m.get("setups") or ["?"]:
                g = out["daily"].setdefault("%s %s" % (tag, r["horizon"]),
                                            {"n": 0, "beat": 0, "_ret": [], "_ex": [], "_open": []})
                g["n"] += 1
                g["beat"] += 1 if m.get("beat_nifty") else 0
                g["_ret"].append(m.get("ret_pct"))
                g["_ex"].append(m.get("excess_pct"))
                g["_open"].append(m.get("ret_from_next_open_pct"))
    for g in out["intraday"].values():
        g.update(hit_rate=round(g["target"] / g["n"], 3) if g["n"] else None, avg_r_net=_mean(g.pop("_r")),
                 avg_r_gross=_mean(g.pop("_rg")), pnl_net=round(sum(x for x in g.pop("_pnl") if x is not None), 2))
    for g in out["daily"].values():
        g.update(beat_share=round(g["beat"] / g["n"], 3) if g["n"] else None, avg_ret_pct=_mean(g.pop("_ret")),
                 avg_excess_pct=_mean(g.pop("_ex")), avg_from_next_open_pct=_mean(g.pop("_open")))
    return out


def cmd_run(a):
    now = parse_now(a.now)
    cfg = load_config()
    sugs = []
    for k in ([a.kind] if a.kind else KINDS):
        sugs += journal.suggestions(kind=k, limit=1000000)
    if a.since:
        sugs = [s for s in sugs if str(s["as_of"])[:10] >= a.since]
    counts, lines = run_grades(sugs, Data(a.source, now), cfg, now)
    if a.json:
        print(json.dumps({"now_ist": now.strftime("%Y-%m-%d %H:%M"), "counts": counts, "lines": lines}, indent=2))
        return 0 if counts["graded"] else 1
    print("Grading %d suggestions at %s IST (%s)." % (len(sugs), now.strftime("%a %Y-%m-%d %H:%M"),
                                                     ", ".join("%d %s" % (v, k) for k, v in counts.items())))
    for line in lines:
        print(line)
    if counts["pending"]:
        print("%d not graded yet: their horizon has not finished (no look-ahead)." % counts["pending"])
    print("Grades measure the rule, not your trades. Next: grade.py show. " + DISCLAIMER)
    return 0 if counts["graded"] else 1


def cmd_show(a):
    rows = journal.grades(kind=a.kind)
    if not rows:
        print("No grades yet: run grade.py run after the close.")
        return 1
    s = summarise(rows)
    if a.json:
        print(json.dumps(s, indent=2))
        return 0
    for k, g in sorted(s["intraday"].items()):
        print("Intraday %s breakouts (each counted once): %d graded, %d refused by the plan rule. Target %d, stop %d, "
              "flat %d: hit rate %s. Average %sR after charges and slippage (%sR before); total %s."
              % (k, g["n"], g["refused"], g["target"], g["stop"], g["flat"],
                 "%.0f%%" % (100 * g["hit_rate"]) if g["hit_rate"] is not None else "n/a",
                 _fmt(g["avg_r_net"]), _fmt(g["avg_r_gross"]), inr(g["pnl_net"], sign=True)))
    for k, g in sorted(s["daily"].items()):
        print("Daily %-24s n=%-4d avg %s%% (from the next open %s%%), vs NIFTY 50 %s points, beat NIFTY %s"
              % (k, g["n"], _fmt(g["avg_ret_pct"]), _fmt(g["avg_from_next_open_pct"]), _fmt(g["avg_excess_pct"]),
                 "%.0f%%" % (100 * g["beat_share"]) if g["beat_share"] is not None else "n/a"))
    small = [k for k, g in list(s["intraday"].items()) + list(s["daily"].items()) if g["n"] < MIN_EVIDENCE]
    if small:
        print("Under %d graded: %s. That is not evidence either way yet." % (MIN_EVIDENCE, ", ".join(sorted(small))))
    print(DISCLAIMER)
    return 0


def _fmt(x):
    return "n/a" if x is None else "%+.2f" % x


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("run")
    p.add_argument("--kind", choices=KINDS)
    p.add_argument("--since", help="only suggestions on or after YYYY-MM-DD")
    p.add_argument("--source", default="auto", choices=["auto", "upstox", "yahoo"])
    p.add_argument("--now", help='pretend it is this IST time, e.g. "2026-10-23 16:00"')
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("show")
    p.add_argument("--kind", choices=KINDS)
    p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if not a.cmd:
        ap.print_help()
        return 1
    return {"run": cmd_run, "show": cmd_show}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
