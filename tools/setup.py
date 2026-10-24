#!/usr/bin/env python3
"""Setup and doctor (nse-setup): prepares config and secrets, then tests every data source.

    python3 tools/setup.py                 # create what is missing, then test everything (OK / FAIL lines)
    python3 tools/setup.py --budget 25000  # also set the budget in a NEW config.json
    python3 tools/setup.py --no-network    # local checks only

Creates, only if missing: config.json (a copy of config.example.json; the budget is asked for only when run in a
terminal without --budget, otherwise edit it), secrets/ (chmod 700) and secrets/upstox.json with
{"analytics_token": "PASTE_YOUR_TOKEN_HERE"} (chmod 600). Paste your Upstox Analytics Token into that file
yourself (Upstox Developer Apps > Analytics > Generate); never into a chat. The token is never printed.
Tests: Python, TLS, Upstox public holidays, Upstox token (one LTP for RELIANCE) when set, NSE session
(marketStatus), NSE archives (EQUITY_L), Yahoo chart, Google News, the journal database, the universe's age, the
PDF reader, the dashboard port. Exit code 0 when every check passes (a missing token is a note, not a failure).
"""

import argparse
import json
import os
import shutil
import socket
import stat
import sys

import _boot  # noqa: F401
from ndt import journal, net, upstox
from ndt.util import CONFIG, CONFIG_EXAMPLE, NDTError, ROOT, SECRETS, cache_path, data_path, read_json, write_json

PLACEHOLDER = {"analytics_token": "PASTE_YOUR_TOKEN_HERE"}


def prepare(a):
    notes = []
    if not os.path.exists(CONFIG):
        cfg = read_json(CONFIG_EXAMPLE, "example config")
        budget = a.budget
        if budget is None and sys.stdin.isatty():
            ans = input("Day-trading budget in rupees (money you can afford to lose), or Enter to set it later: ").strip()
            budget = float(ans.replace(",", "")) if ans else None
        cfg["budget"] = budget
        write_json(CONFIG, cfg)
        notes.append("created config.json%s" % (" with budget Rs %s" % budget if budget else " (budget not set: edit it)"))
    os.makedirs(SECRETS, exist_ok=True)
    os.chmod(SECRETS, stat.S_IRWXU)
    path = os.path.join(SECRETS, "upstox.json")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(PLACEHOLDER, fh)
            fh.write("\n")
        notes.append("created secrets/upstox.json (paste your Analytics Token there yourself)")
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    return notes


def checks(network=True, port=8787):
    out = []

    def check(name, fn, optional=False):
        try:
            msg = fn()
            out.append(("OK", name, msg or ""))
        except Exception as e:                       # every failure becomes one line
            out.append(("NOTE" if optional else "FAIL", name, str(e)[:160]))
    check("Python %s" % sys.version.split()[0],
          lambda: "" if sys.version_info >= (3, 9) else (_ for _ in ()).throw(NDTError("needs Python 3.9+")))
    check("TLS context", lambda: "verified certificates (%s)" % ("certifi" if "certifi" in sys.modules else "system"))
    if network:
        check("Upstox public (holidays)", lambda: "%d days listed" % len(net.get_json(
            "https://api.upstox.com/v2/market/holidays")["data"]))
        if upstox.has_token():
            def ltp():
                from ndt.instruments import lookup
                k = lookup("RELIANCE", need_intraday=False)["key"]
                q = upstox.ltp([k])
                return "RELIANCE %s" % (list(q.values())[0]["price"] if q else "no quote")
            check("Upstox token (LTP)", ltp)
        else:
            out.append(("NOTE", "Upstox token", "not set yet: free delayed data (Yahoo) is used until it is"))
        check("NSE session (marketStatus)", lambda: ", ".join("%s %s" % (m.get("market"), m.get("marketStatus"))
                                                             for m in net.nse().api("marketStatus")["marketState"][:1]))
        check("NSE archives (EQUITY_L)", lambda: "%d rows" % (len(net.nse().archive(
            "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv").splitlines()) - 1))
        check("Yahoo chart", lambda: "RELIANCE %s" % net.get_json(
            "https://query1.finance.yahoo.com/v8/finance/chart/RELIANCE.NS?range=1d&interval=1d",
            {"User-Agent": net.YAHOO_UA})["chart"]["result"][0]["meta"]["regularMarketPrice"])
        check("Google News RSS", lambda: "%d bytes" % len(net.get(
            "https://news.google.com/rss/search?q=Infosys&hl=en-IN&gl=IN&ceid=IN:en")))
    warn = upstox.secret_file_warning()
    if warn:
        out.append(("FAIL", "secrets/upstox.json permissions", warn))
    check("journal database", lambda: "%s" % journal.stats())
    uni = data_path("universe.json")
    check("universe", lambda: "%d stocks, %s" % (len((read_json(uni, "universe") or {}).get("rows", [])),
                                                 read_json(uni, "universe").get("as_of")))
    check("PDF reader (tools/pdftext.swift)", lambda: "compiled" if os.path.exists(cache_path("bin", "pdftext")) else
          ("swiftc found: compiles on first ipo.py rhp" if shutil.which("swiftc") else
           (_ for _ in ()).throw(NDTError("no swiftc: xcode-select --install"))), optional=True)

    def port_free():
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port))
            return "port %d free" % port
        except OSError:
            raise NDTError("port %d is in use by another program: run the dashboard with --port %d" % (port, port + 3))
        finally:
            s.close()
    check("dashboard port", port_free, optional=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--budget", type=float)
    ap.add_argument("--no-network", action="store_true")
    ap.add_argument("--port", type=int, default=8787)
    a = ap.parse_args()
    for n in prepare(a):
        print("setup: " + n)
    rows = checks(not a.no_network, a.port)
    for status, name, msg in rows:
        print("%-4s  %-34s %s" % (status, name, msg))
    bad = sum(1 for r in rows if r[0] == "FAIL")
    print("%d check(s) failed." % bad if bad else "Everything needed works.")
    return 1 if bad else 0


if __name__ == "__main__":
    _boot.run(main)
