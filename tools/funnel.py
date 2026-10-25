#!/usr/bin/env python3
"""Under Rs 100 funnel (nse-funnel): the low-priced NSE shares that pass every safety guard (ndt/funnel.py).

    python3 tools/funnel.py today                  # latest close, Rs 20-100 (config "funnel_max_price") + live
                                                   #   GSM/ASM lists -> data/funnel/today.json
    python3 tools/funnel.py today --cap 150
    python3 tools/funnel.py why SYMBOL [--cap 150] # every guard for one share, passed or failed
    python3 tools/funnel.py history [--cap 100]    # how many shares passed at each year end (point in time)

Guards (point-in-time, survivorship-free from data/history): raw close Rs 20 to the cap, NSE series EQ, >= 252
sessions, median traded value over 126 sessions >= Rs 2 crore, locked at one price on < 10% of those sessions, no
pump (6-month rise > 150% on a median value below Rs 5 crore); today only: not on NSE's GSM or ASM lists.
Passing the funnel is NOT a buy signal: it only means the share is liquid and clean enough to study. A low price is a
risk factor. Source: NSE bhavcopy (end of day) and NSE surveillance lists. Exit code 0 on success, 1 on an error.
"""

import argparse
import datetime

import _boot  # noqa: F401
from ndt import funnel as FN
from ndt import history as H
from ndt.util import NDTError, data_path, inr, load_config, write_json

OUT = data_path("funnel", "today.json")


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def cap_of(a):
    return float(a.cap or load_config().get("funnel_max_price") or FN.CAP)


def _panel():
    return H.panel_cached(first=datetime.date(2002, 1, 1))


def cmd_today(a):
    cap = cap_of(a)
    p = _panel()
    i = len(p.dates) - 1
    rows = FN.members(p, i, FN.FLOOR, cap)
    lists, live_note = None, None
    try:
        from ndt import surveillance
        lists = surveillance.load()
    except NDTError as e:
        live_note = "NSE surveillance lists not read (%s): GSM/ASM not checked" % e
    guards = FN.live_guards([s for s, _ in rows], lists) if lists else {}
    keep, dropped = [], []
    for sym, f in rows:
        g = guards.get(sym) or []
        (dropped if g else keep).append(dict(f, symbol=sym, surveillance=g))
    doc = {"as_of": p.dates[i].isoformat(), "floor": FN.FLOOR, "cap": cap, "passed": keep,
           "dropped_by_surveillance": dropped, "note": live_note,
           "source": "NSE bhavcopy (end of day) and NSE surveillance lists",
           "guards": "Rs %g-%g, series EQ, >= 252 sessions, median value >= Rs 2 cr (126 sessions), locked < 10%%, "
                     "no pump, not GSM/ASM" % (FN.FLOOR, cap)}
    write_json(OUT, doc)
    _say("Funnel Rs %g-%g at the close of %s: %d shares pass (%d more dropped by GSM/ASM)%s" % (
        FN.FLOOR, cap, doc["as_of"], len(keep), len(dropped), "; " + live_note if live_note else ""))
    for r in keep[:40]:
        _say("  %-12s close %s  median value Rs %.1f cr  6-month %+.0f%%  locked %.0f%%" % (
            r["symbol"], inr(r["close"]), r["median_value"] / 1e7, 100 * r["rise_6m"], 100 * r["locked_share"]))
    if len(keep) > 40:
        _say("  ... %d more in %s" % (len(keep) - 40, OUT))
    _say("Passing the funnel is not a buy signal; a low price is a risk factor.")
    return 0


def cmd_why(a):
    cap = cap_of(a)
    p = _panel()
    s = p.series.get(a.symbol.upper())
    if s is None:
        raise NDTError("%s is not in the stored NSE data" % a.symbol.upper())
    ok, why, f = FN.check(s, len(p.dates) - 1, FN.FLOOR, cap)
    _say("%s: %s" % (a.symbol.upper(), "PASSES the funnel" if ok else "out"))
    for k, v in f.items():
        _say("  %s: %s" % (k, round(v, 4) if isinstance(v, float) else v))
    for w in why:
        _say("  fails: %s" % w)
    return 0


def cmd_history(a):
    cap = cap_of(a)
    p = _panel()
    ends = [i for i in range(len(p.dates) - 1) if p.dates[i].year != p.dates[i + 1].year] + [len(p.dates) - 1]
    for i in ends:
        if p.dates[i].year < 2004:
            continue
        _say("%s  %4d shares pass (Rs %g-%g)" % (p.dates[i], len(FN.members(p, i, FN.FLOOR, cap)), FN.FLOOR, cap))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("today")
    p.add_argument("--cap", type=float)
    p = sub.add_parser("why")
    p.add_argument("symbol")
    p.add_argument("--cap", type=float)
    p = sub.add_parser("history")
    p.add_argument("--cap", type=float)
    a = ap.parse_args()
    return {"today": cmd_today, "why": cmd_why, "history": cmd_history}[a.cmd](a)


if __name__ == "__main__":
    _boot.run(main)
