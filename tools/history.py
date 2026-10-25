#!/usr/bin/env python3
"""Long daily history (nse-history): NSE's own end-of-day files, every share that traded, delisted ones included.

    python3 tools/history.py sync                      # everything missing, 2002 to today (resumable)
    python3 tools/history.py sync --only bhav --from 2020-01-01 --to 2020-12-31
    python3 tools/history.py status                    # what is stored, first/last day, gaps
    python3 tools/history.py check RELIANCE            # raw vs adjusted closes around each corporate action
    python3 tools/history.py notes [--from 2005-01-01]  # build the adjusted panel and list what was used/dropped

What is fetched (ndt/history.py has the URLs and file formats):
  renames  NSE symbolchange.csv (old -> new symbol), one file
  ca       corporate actions (splits, bonuses, dividends, rights, demergers), one NSE API call per month
  bhav     the cash-market bhavcopy for every weekday (NSE answers 404 on holidays; those are remembered),
           2002-01-01 onward by default (NIFTYBEES, the benchmark before 2012, starts in 2002)
  index    NSE's index closing file (NIFTY 50 and the factor indices with P/E, P/B, dividend yield); NSE's
           archive has it from 2012 only (earlier dates answer 404)
  special  Muhurat and Saturday sessions the weekday sweep skips, found where a day's PREVCLOSE does not match
           the stored previous close for most shares
  bse      BSE's equity bhavcopy for every weekday from March 2006 (BSE's public folder has nothing older) plus the
           NSE special sessions; scrip code, group, ISIN (Dec 2016 onward); names in data/history/bse-names.json.
           BSE answers a missing day with an HTML page, remembered like NSE's holidays. Pace 1 s per file.

Prices in the files are NOT adjusted (NSE's PREVCLOSE is the unadjusted previous close even on ex-dates:
RELIANCE 26-Nov-2009 prev 2194.70 close 1063.75; HDFCBANK 26-Aug-2025 prev 1964.10 close 973.40). The panel
(ndt/history.py panel) applies corporate actions only when the prices confirm them; `check` shows the result.

Pacing: NSE archives 0.5 s between files, the API 1 s between calls (ndt/net.py). BSE 1 s. A full first sync is about
12,000 files, roughly 3-4 hours; re-runs fetch only what is missing. Run it on the Mac (NSE blocks cloud servers).
Exit code 0 when the command finished, 1 on an error.
"""

import argparse
import datetime
import os
import sys
import time

import _boot  # noqa: F401
from ndt import history as H
from ndt.util import NDTError

BHAV_FROM = datetime.date(2002, 1, 1)
INDEX_FROM = datetime.date(2012, 1, 1)


def _date(s):
    try:
        return datetime.date.fromisoformat(s)
    except ValueError:
        raise argparse.ArgumentTypeError("dates are YYYY-MM-DD, got %r" % s)


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _progress(kind, i, n, d):
    _say("  %s %s/%s up to %s (%s)" % (kind, i, n if n is not None else "?", d,
                                         datetime.datetime.now().strftime("%H:%M:%S")))


def cmd_sync(args):
    today = datetime.date.today()
    last = args.to or today
    kinds = args.only.split(",") if args.only else ["renames", "ca", "bhav", "special", "index", "bse"]
    for k in kinds:
        t0 = time.time()
        if k == "renames":
            _say("renames:", H.sync_renames())
        elif k == "ca":
            n = H.sync_actions(args.__dict__["from"] or BHAV_FROM, last, progress=_progress)
            _say("ca: %d month files fetched" % n)
        elif k == "bhav":
            r = H.sync("bhav", args.__dict__["from"] or BHAV_FROM, last, today=today, progress=_progress)
            _say("bhav: %d to fetch, %d stored, %d no file (holidays), %d failed" % (r["todo"], r["ok"], r["none"],
                                                                                    len(r["failed"])))
            for f in r["failed"][:10]:
                _say("  failed", f)
        elif k == "special":
            extra = H.missing_sessions()
            r = H.sync("bhav", BHAV_FROM, last, today=today, extra_days=extra) if extra else {"ok": 0, "none": 0}
            _say("special sessions: %d candidate days, %d found" % (len(extra), r["ok"]))
        elif k == "index":
            first = max(args.__dict__["from"] or INDEX_FROM, INDEX_FROM)
            days = set(H.stored_days("bhav"))
            r = H.sync("index", first, last, today=today, progress=_progress,
                       extra_days=[d for d in days if d >= first and d.weekday() >= 5])
            _say("index: %d to fetch, %d stored, %d no file, %d failed" % (r["todo"], r["ok"], r["none"],
                                                                          len(r["failed"])))
        elif k == "bse":
            first = max(args.__dict__["from"] or H.BSE_FROM, H.BSE_FROM)
            special = [d for d in H.stored_days("bhav") if d >= first and d.weekday() >= 5]
            r = H.sync("bse", first, last, today=today, progress=_progress, extra_days=special)
            _say("bse: %d to fetch, %d stored, %d no file, %d failed" % (r["todo"], r["ok"], r["none"],
                                                                        len(r["failed"])))
            for f in r["failed"][:10]:
                _say("  failed", f)
        else:
            raise NDTError("unknown kind %r (use renames, ca, bhav, special, index, bse)" % k)
        _say("  (%s took %.0f s)" % (k, time.time() - t0))
    return 0


def cmd_status(args):
    st = H._status()
    for kind in ("bhav", "index", "bse"):
        days = H.stored_days(kind)
        nones = len(st.get(kind, {}))
        if days:
            _say("%-6s %5d days  %s .. %s   (%d weekdays NSE has no file for)" % (kind, len(days), days[0],
                                                                                days[-1], nones))
        else:
            _say("%-6s none stored" % kind)
    ca_dir = os.path.join(H.HIST, "ca")
    n_ca = len([f for f in os.listdir(ca_dir) if f.endswith(".json")]) if os.path.isdir(ca_dir) else 0
    _say("ca     %d months" % n_ca)
    _say("renames", "yes" if os.path.exists(os.path.join(H.HIST, "symbolchange.csv")) else "no")
    return 0


def cmd_check(args):
    sym = args.symbol.upper()
    p = H.panel(first=args.__dict__["from"], last=args.to, keep=lambda s: s == sym)
    s = p.series.get(sym)
    if s is None:
        raise NDTError("%s is not in the stored files for those dates" % sym)
    acts = H.load_actions().get(sym, {})
    _say("%s: %d sessions %s .. %s  isin %s%s" % (sym, len(s), p.dates[s.day[0]], p.dates[s.day[-1]], s.isin,
                                                 "  (ETF)" if s.etf else ""))
    for ex, lst in sorted(acts.items()):
        k0 = H._first_session(s, p.dates, ex, 30)
        _say("action %s %s" % (ex, lst))
        if k0 is None:
            _say("   (no session within 30 days of the ex-date)")
            continue
        for k in range(max(0, k0 - 2), min(len(s), k0 + 3)):
            _say("   %s raw %10.2f  adjusted %10.2f" % (p.dates[s.day[k]], s.raw[k], s.c[k]))
    for k in ("splits_dropped", "events", "inferred_splits", "suspect_moves"):
        for x in p.notes[k]:
            _say("note %s: %s" % (k, x))
    return 0


def cmd_notes(args):
    p = H.panel(first=args.__dict__["from"], last=args.to)
    n = p.notes
    _say("panel: %d sessions, %d shares" % (len(p.dates), len(p.series)))
    _say("splits/bonuses confirmed %d, small (applied on the ex-date) %d, dropped (prices did not confirm) %d, "
         "demergers/schemes %d, inferred splits %d, inferred gaps %d, inferred bonuses %d, dividends %d (skipped %d), "
         "rights %d, suspect moves %d"
         % (n["splits_used"], n["splits_small"], len(n["splits_dropped"]), len(n["events"]),
            len(n["inferred_splits"]), len(n["inferred_gaps"]), len(n["inferred_bonus"]), n["dividends"], n["dividends_skipped"], n["rights"], len(n["suspect_moves"])))
    for k in ("splits_dropped", "events", "inferred_splits", "inferred_gaps", "inferred_bonus", "suspect_moves"):
        for x in n[k][:args.limit]:
            _say("  %s: %s" % (k, x))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sync")
    p.add_argument("--only", help="comma list of renames,ca,bhav,special,index,bse")
    p.add_argument("--from", type=_date)
    p.add_argument("--to", type=_date)
    sub.add_parser("status")
    p = sub.add_parser("check")
    p.add_argument("symbol")
    p.add_argument("--from", type=_date)
    p.add_argument("--to", type=_date)
    p = sub.add_parser("notes")
    p.add_argument("--from", type=_date)
    p.add_argument("--to", type=_date)
    p.add_argument("--limit", type=int, default=40)
    args = ap.parse_args()
    return {"sync": cmd_sync, "status": cmd_status, "check": cmd_check, "notes": cmd_notes}[args.cmd](args)


if __name__ == "__main__":
    _boot.run(main)
