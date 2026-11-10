#!/usr/bin/env python3
"""Live forecasts for the day's movers (nse-moverslive, EXP-22b): the EXP-18 forecasts, made for the list that
changes every day (cloud/movers/today.json) instead of the fixed panel. Sealed in forward-movers/<date>/.

    python3 tools/moverslive.py run          # this hour's forecasts (market open) and any grading that is due
    python3 tools/moverslive.py show

It calls tools/live.py's functions unchanged and only points them at another folder and share list, so EXP-18's own
files and scores are never touched. Measurements under test, not tips. Exit code 0 on success, 1 on an error.
"""

import argparse
import contextlib
import json
import os
import sys

import _boot  # noqa: F401
import live as L
from ndt import gitsync
from ndt.clock import now_ist
from ndt.util import NDTError, ROOT, write_json

EXPERIMENT = "EXP-22b"
OUT = os.path.join(ROOT, "forward-movers")
LIST = os.path.join(ROOT, "cloud", "movers", "today.json")
LEARNING = os.path.join(OUT, "learning.json")


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


@contextlib.contextmanager
def movers_folder():
    """Point live.py at forward-movers/ for the length of one call."""
    old = L.OUT, L.EXPERIMENT
    L.OUT, L.EXPERIMENT = OUT, EXPERIMENT
    try:
        yield
    finally:
        L.OUT, L.EXPERIMENT = old


def symbols():
    try:
        with open(LIST, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return [], None
    return [(p["symbol"], "movers") for p in doc.get("picks", [])], doc.get("as_of")


def predict(now=None, fetch=L.yahoo_bars):
    plan, as_of = symbols()
    if not plan:
        return None, "no movers list (cloud/movers/today.json): nothing forecast"
    with movers_folder():
        doc, msg = L.predict(now=now, fetch=fetch, symbols=plan)
        if doc:                                             # note which evening's list was used, then seal again
            doc["movers_as_of"] = as_of
            path = os.path.join(L.day_dir(doc["day"]), "%s.json" % doc["made_ist"][11:16].replace(":", ""))
            write_json(path, L.seal(doc))
    return doc, msg


def grade(now=None, fetch=L.yahoo_bars):
    with movers_folder():
        return L.grade(now=now, fetch=fetch)


def load_grades():
    out = []
    if os.path.isdir(OUT):
        for name in sorted(os.listdir(OUT)):
            p = os.path.join(OUT, name, "grade.json")
            if os.path.exists(p):
                with open(p, encoding="utf-8") as fh:
                    out.append(json.load(fh))
    return out


def learn():
    """The EXP-18 summary, computed on the movers' grades only -> forward-movers/learning.json."""
    grades = load_grades()
    if not grades:
        return None
    s = L.summarise(grades)
    s["experiment"] = EXPERIMENT
    write_json(LEARNING, s)
    return s


def run(now=None, fetch=L.yahoo_bars, commit=True):
    now = now or now_ist()
    doc, msg = predict(now, fetch)
    _say(msg)
    done = grade(now, fetch)
    s = learn() if done else None
    for g in done:
        _say("graded %s: %d forecasts" % (g["day"], len(g["rows"])))
    paths = [OUT]
    if doc or done:
        try:
            import phonepage
            page = phonepage.build(now)
            if page:
                paths.append(page)
        except Exception as e:                               # the page is a convenience; the sealed files matter
            _say("page not rebuilt: %s" % type(e).__name__)
    if commit and (doc or done) and os.path.isdir(OUT):
        for line in gitsync.commit(paths, "Movers forecasts (EXP-22b) %s" % now.strftime("%Y-%m-%d %H:%M IST")):
            _say(line)
    return doc, done, s


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("run", "show"))
    ap.add_argument("--no-commit", action="store_true")
    a = ap.parse_args()
    try:
        if a.what == "run":
            run(commit=not a.no_commit)
        else:
            s = learn()
            if not s:
                _say("no graded movers days yet")
            else:
                m = s["models"]["history"]
                _say("EXP-22b: %d days, %d forecasts; history model Brier %.4f against the coin's 0.2500 (%s)" % (
                    s["days"], s["forecasts"], m["brier"], m["verdict"]))
        return 0
    except NDTError as e:
        _say("error:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
