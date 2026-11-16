"""A compact, committed archive of 5-minute slot closes (cloud/intraday/<SYMBOL>.json), one session per line.

Why: GitHub's runners have no Upstox token and Yahoo gives only 60 days, so the long look-back that makes the
forecast ranges honest (P1, 2026-11-16) cannot run in the cloud without this. The Mac seeds it once from the Upstox
cache; the cloud extends it every evening from Yahoo. A stored day is NEVER rewritten (history must not change under a
sealed forecast). Everything the forecasts use is a ratio INSIDE one session, so splits and bonuses do not matter.

File shape (valid JSON, one day per line so git diffs stay tiny):
  {"symbol": "RELIANCE", "step_s": 300, "slots": 72, "days": {
  "2026-11-13": {"o": 1327.0, "c": [1330.1, 1331.0, null, ...72 values...]},
  ...}}
"o" = the session's open, "c[k]" = close of slot k (slot 0 = the 09:15 bar, 71 = the 15:10 bar), null = no bar.
"""

import datetime
import json
import os

from .util import ROOT, NDTError

DIR = os.path.join(ROOT, "cloud", "intraday")
SLOTS = 72
STEP_S = 300


def path(symbol, folder=None):
    return os.path.join(folder or DIR, "%s.json" % symbol)


def load(symbol, folder=None):
    """{datetime.date: {"o": float, "c": [72 floats or None]}}; {} when there is no file."""
    p = path(symbol, folder)
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        doc = json.load(fh)
    return {datetime.date.fromisoformat(d): v for d, v in (doc.get("days") or {}).items()}


def save(symbol, days, folder=None):
    """Atomic write, one session per line, oldest first."""
    p = path(symbol, folder)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    lines = ['{"symbol": %s, "step_s": %d, "slots": %d, "days": {' % (json.dumps(symbol), STEP_S, SLOTS)]
    keys = sorted(days)
    for i, d in enumerate(keys):
        lines.append('%s: %s%s' % (json.dumps(d.isoformat()), json.dumps(days[d], separators=(",", ":")),
                                   "," if i < len(keys) - 1 else ""))
    lines.append("}}")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    os.replace(tmp, p)


def merge(symbol, new_days, folder=None):
    """Add days not stored yet; never rewrite a stored day. -> number added."""
    have = load(symbol, folder)
    added = {d: v for d, v in new_days.items() if d not in have}
    if added:
        have.update(added)
        save(symbol, have, folder)
    return len(added)


def from_slots(day):
    """{slot: bar} (bars with "o" and "c") -> {"o": open, "c": [72]} or None when there is no usable open."""
    op = None
    for k in (0, 1, 2):
        if k in day:
            op = day[k]["o"]
            break
    if op is None:
        return None
    return {"o": round(op, 2), "c": [round(day[k]["c"], 2) if k in day else None for k in range(SLOTS)]}


def as_days(days):
    """The shape tools/live.py's price_at/open_of read: {date: {slot: {"o","c"}}}. Only closes are stored, so
    every slot gets o = c, except slot 0 (or the first present slot) which carries the true open."""
    out = {}
    for d, v in days.items():
        slots = {}
        for k, c in enumerate(v["c"]):
            if c is not None:
                slots[k] = {"o": c, "c": c}
        first = min(slots) if slots else None
        if first is not None and first <= 2:
            slots[first] = {"o": v["o"], "c": slots[first]["c"]}
        out[d] = slots
    return out
