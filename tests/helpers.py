"""Shared setup for the offline tests: python3 -m unittest discover -s tests

No network (NDT_OFFLINE=1), no reads of data/ (the universe, the surveillance lists
and the journal are injected or pointed at temporary files), fixed config.
"""

import json
import os
import sys
import tempfile

os.environ["NDT_OFFLINE"] = "1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)
FIX = os.path.join(ROOT, "tests", "fixtures", "probe")


def fix(name):
    return os.path.join(FIX, name)


def base_cfg(**over):
    """config.example.json with a Rs 25,000 budget, plus overrides."""
    with open(os.path.join(ROOT, "config.example.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    cfg["budget"] = 25000
    cfg.update(over)
    return cfg


def fixture_lists(fetched_ist="2026-10-23 08:30:00"):
    from ndt import surveillance
    return surveillance.from_files(fix("nse_sec_list.csv"), fix("nse_asm.json"), fix("nse_gsm.json"), fetched_ist)


def urow(symbol, tick=0.05, fno=False):
    return {"symbol": symbol, "name": symbol, "isin": "TEST" + symbol, "key": "NSE_EQ|TEST" + symbol, "tick": tick,
            "lot": 1, "freeze_qty": None, "fno": fno, "security_type": "NORMAL"}


def use_universe(rows):
    from ndt import instruments
    instruments._universe = {r["symbol"]: r for r in rows}


def temp_journal(test):
    """Point the journal at a temporary file for one test."""
    from ndt import journal
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    old, old_h = journal.DB, journal.HOLDINGS
    journal.DB = path
    journal.HOLDINGS = path + ".holdings.json"

    def undo():
        journal.DB, journal.HOLDINGS = old, old_h
        for p in (path, path + "-wal", path + "-shm", path + ".holdings.json"):
            if os.path.exists(p):
                os.remove(p)
    test.addCleanup(undo)
    return path


def reset_globals():
    from ndt import instruments, surveillance
    instruments._universe = None
    surveillance._lists = None
