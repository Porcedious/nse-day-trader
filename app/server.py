#!/usr/bin/env python3
"""Dashboard server (nse-dashboard): your intel, plans, journal and evidence on one local page.

    python3 app/server.py               # http://127.0.0.1:8787  (this computer only)
    python3 app/server.py --port 8790

Local only: it binds to 127.0.0.1, so nothing on your network or the internet can reach it. GET routes read the
files the tools wrote (data/ and data/journal.db); they never fetch the network. Changes (POST) need the random
token this run puts into the page (header X-NDT-Token) and an Origin/Referer of this server, else 403: another
website open in your browser cannot use it. "Run" buttons start a tool from a fixed allow-list (no shell, no
free text except a validated NSE symbol); approving an order or a paper fill is never possible here: your yes
stays in the terminal or the chat.

GET  /api/status /api/lab /api/style /api/watchlist /api/entry /api/plan /api/timemachine /api/orders /api/risk /api/broker /api/portfolio
     /api/alerts /api/news /api/results /api/insider /api/ipo /api/grades /api/backtest /api/reviews
     /api/blindtest /api/journal/suggestions?kind=&status= /api/journal/trades /api/journal/ipo-applications
     /api/journal/notes /api/holdings /api/conditions /api/falls /api/rank /api/lab_bse
POST /api/journal/suggestions/<id>  {status, note}      /api/journal/notes  {text, symbol}
     /api/holdings  {symbol, buy_date, qty | amount, buy_price, charges?, note?}   (a share you bought: symbol,
                    date, quantity and prices only; no account details)
     /api/holdings/<id>  {status: sold, sold_date, sold_price} | {status: removed}
     /api/holdings/import  {filename, content_b64}   (an Upstox holdings or tradebook report, CSV or .xlsx, up to
                    5 MB: only share, quantity, price and date are read; the uploaded bytes are never saved)
     /api/style  {style}     (your chosen investing style from the Strategy Lab; saved in data/state/style.json and
                             noted in the journal; it changes nothing else and places nothing)
     /api/journal/ipo-applications/<id>  {status, allotted_shares, note}
     /api/run  {tool, symbol?}   tools: scan-daily, scan-orb, news, deals, ipo-list, alerts-check, paper-check,
                                 quote-plan, grade-run, results (needs symbol), routine-open, routine-close,
                                 history-sync, lab-run, lab-picks (records your chosen style's picks),
                                 holdings-refresh, conditions-today, conditions-build, falls-find, under100-daily,
                                 funnel-today, note (needs symbol), sameday-build, ipo-upcoming, hourly
"""

import argparse
import datetime
import glob
import http.server
import json
import os
import secrets
import subprocess
import sys
import threading
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from ndt import gitsync, journal, upstox  # noqa: E402
from ndt.clock import market_status, now_ist  # noqa: E402
from ndt.util import NDTError, clean_symbol, data_path, read_json, state_path, write_json  # noqa: E402

TOKEN = secrets.token_urlsafe(24)
HTML = os.path.join(ROOT, "app", "index.html")
FILES = {"watchlist": data_path("watchlist.json"), "entry": data_path("entry.json"), "plan": data_path("plan.json"),
         "timemachine": data_path("timemachine.json"), "orders": data_path("orders.json"),
         "risk": state_path("risk.json"), "broker": state_path("broker.json"), "portfolio": data_path("portfolio.json"),
         "alerts": data_path("alerts.json"), "news": data_path("news.json"), "insider": data_path("insider.json"),
         "ipo": data_path("ipo.json"), "lab": data_path("lab", "results.json"),
         "lab_bse": data_path("lab", "results-nse-bse.json"), "under100": data_path("under100", "today.json"),
         "stockpatterns": data_path("lab", "stockpatterns.json"), "rank2": data_path("lab", "rank2.json"),
         "sameday": data_path("lab", "sameday.json"), "ipo_upcoming": data_path("ipo", "upcoming.json"),
         "ipo_stats": data_path("ipo", "stats.json"), "hourly": data_path("hourly", "latest.json"),
         "live": data_path("live", "latest.json"),
         "events": os.path.join(ROOT, "cloud", "events.json"),
         "allprices": data_path("allprices", "today.json"),
         "newsmood": data_path("newsmood", "today.json"),
         "drops": data_path("lab", "drops.json")}
RUN = {"scan-daily": ["scan.py", "daily"], "scan-orb": ["scan.py", "orb"], "news": ["news.py"],
       "deals": ["insider.py", "deals"], "ipo-list": ["ipo.py", "list"], "alerts-check": ["alerts.py", "check"],
       "paper-check": ["ticket.py", "paper-check"], "quote-plan": ["alerts.py", "quote", "--plan", "--write"],
       "grade-run": ["grade.py", "run"], "results": ["results.py"], "routine-open": ["routine.py", "open"],
       "routine-close": ["routine.py", "close", "--no-backtest"], "history-sync": ["history.py", "sync"],
       "lab-run": ["lab.py", "run"], "lab-picks": ["lab.py", "picks", "--record"],
       "holdings-refresh": ["holdings.py", "refresh"], "conditions-today": ["conditions.py", "today"],
       "conditions-build": ["conditions.py", "build"], "falls-find": ["falls.py", "find"],
       "under100-daily": ["under100.py", "daily"], "funnel-today": ["funnel.py", "today"], "note": ["note.py"],
       "sameday-build": ["sameday.py", "build"], "ipo-upcoming": ["ipostats.py", "upcoming"],
       "hourly": ["hourly.py"], "drops-sheet": ["drops.py", "sheet"], "cloud-pull": ["cloud.py", "pull"],
       "allprices-daily": ["under100.py", "daily", "--cap", "all"], "newsmood-today": ["newsmood.py", "today"]}
NEEDS_SYMBOL = {"results", "note"}
NEEDS_STYLE = {"lab-picks"}
RUN_TIMEOUT = 900
UPLOAD_MAX = 7 * 1024 * 1024      # a 5 MB report as base64 JSON (POST /api/holdings/import only)
LONG_TIMEOUT = {"history-sync": 7200, "lab-run": 3600, "note": 900, "under100-daily": 900, "allprices-daily": 900, "hourly": 900}
STYLE_FILE = state_path("style.json")
_running = threading.Lock()


def file_age(path):
    if not os.path.exists(path):
        return None
    return round((datetime.datetime.now().timestamp() - os.path.getmtime(path)) / 60.0, 1)


def status():
    st = market_status(now_ist())
    return {"market": st, "now_ist": now_ist().strftime("%Y-%m-%d %H:%M:%S"),
            "upstox_token": upstox.has_token(), "files": {k: file_age(p) for k, p in FILES.items()},
            "journal": journal.stats(), "paper": (read_json(os.path.join(ROOT, "config.json"), "config", required=False)
                                                  or {}).get("paper", True),
            "budget": (read_json(os.path.join(ROOT, "config.json"), "config", required=False) or {}).get("budget")}


def results_all():
    out = {}
    for p in sorted(glob.glob(data_path("results", "*.json"))):
        doc = read_json(p, "results", required=False)
        if doc:
            out[os.path.basename(p)[:-5]] = doc
    return out


def grades():
    import grade as G
    rows = journal.grades()
    return {"summary": G.summarise(rows), "rows": rows[:300]}


def latest_reviews():
    out = {}
    for kind in ("open", "close"):
        files = sorted(glob.glob(data_path("reviews", "*-%s.json" % kind)))
        out[kind] = read_json(files[-1], "review", required=False) if files else None
    return out


def backtest():
    out = {}
    for name in ("orb", "orb-grid", "daily"):
        doc = read_json(data_path("backtest", "%s.json" % name), "backtest", required=False)
        if doc:
            doc = {k: v for k, v in doc.items() if k != "trades"}
            out[name] = doc
    exp = {}
    for p in sorted(glob.glob(data_path("experiments", "*.json"))):
        doc = read_json(p, "experiment", required=False)
        if doc:
            exp[os.path.basename(p)[:-5]] = {k: v for k, v in doc.items() if k != "rows"}
    out["experiments"] = exp
    return out


def blindtest():
    out = []
    for p in sorted(glob.glob(data_path("blindtest", "*-check.json"))):
        doc = read_json(p, "blind check", required=False)
        if doc:
            out.append({"file": os.path.basename(p), "summary": doc.get("summary"), "day": doc.get("day"),
                        "cutoff": doc.get("cutoff_ist"), "days": doc.get("days"), "trades": doc.get("trades"),
                        "outcomes": doc.get("outcomes"), "avg_r_net": doc.get("avg_r_net"),
                        "picked": doc.get("picked_on_first_half"), "rows": (doc.get("rows") or [])[:60]})
    return out


def ipo_all():
    doc = read_json(FILES["ipo"], "ipo", required=False) or {}
    gmp = read_json(data_path("ipo", "gmp.json"), "gmp", required=False) or {}
    notes = {}
    for p in glob.glob(data_path("ipo", "*", "notes.json")):
        n = read_json(p, "notes", required=False)
        if n:
            notes[os.path.basename(os.path.dirname(p))] = n
    return dict(doc, gmp=gmp, notes=notes)


def day_forecasts(day):
    """One graded day's first-run forecasts against the 15:15 prices (tools/cloud.py forecast_vs_actual)."""
    try:
        datetime.date.fromisoformat(day)
    except ValueError:
        raise NDTError("day must be YYYY-MM-DD")
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import cloud as CL
    grade = read_json(os.path.join(ROOT, "forward", day, "grade.json"), "grade", required=False)
    return {"day": day, "rows": CL.forecast_vs_actual(grade)}


def get_route(path, query):
    if path == "/api/status":
        return status()
    if path == "/api/ipo":
        return ipo_all()
    if path.startswith("/api/") and path[5:] in FILES:
        return read_json(FILES[path[5:]], path[5:], required=False) or {}
    if path == "/api/dayforecasts":
        return day_forecasts(query.get("day") or "")
    if path == "/api/results":
        return results_all()
    if path == "/api/grades":
        return grades()
    if path == "/api/reviews":
        return latest_reviews()
    if path == "/api/backtest":
        return backtest()
    if path == "/api/blindtest":
        return blindtest()
    if path == "/api/style":
        return read_json(STYLE_FILE, "style", required=False) or {}
    if path == "/api/journal/suggestions":
        return journal.suggestions(kind=query.get("kind") or None, status=query.get("status") or None, limit=500)
    if path == "/api/journal/trades":
        return journal.trades()
    if path == "/api/journal/ipo-applications":
        return journal.ipo_applications()
    if path == "/api/journal/notes":
        return journal.notes()
    if path == "/api/holdings":
        doc = read_json(data_path("holdings.json"), "holdings", required=False) or {}
        doc["journal"] = journal.holdings()
        return doc
    if path == "/api/conditions":
        return conditions()
    if path == "/api/falls":
        return read_json(data_path("lab", "falls.json"), "falls", required=False) or {}
    if path == "/api/rank":
        return {k: read_json(data_path("lab", "rank-%s.json" % k), "rank", required=False)
                for k in ("dev", "heldout")}
    return None


def conditions():
    """The readout (tools/conditions.py) from the stored history and the latest live snapshot."""
    import conditions as C
    try:
        return C.readout()
    except NDTError as e:
        return {"error": str(e)}


def import_holdings(body):
    import base64
    import holdings as HO
    name = str(body.get("filename") or "")[:200]
    try:
        raw = base64.b64decode(str(body.get("content_b64") or ""), validate=True)
    except (ValueError, TypeError):
        raise NDTError("the file could not be read")
    if not raw:
        raise NDTError("the file is empty")
    if len(raw) > 5 * 1024 * 1024:
        raise NDTError("the file is larger than 5 MB: export a shorter period")
    res = HO.import_file(raw=raw, name=name, default_date=body.get("date") or None)
    HO.refresh()
    return res


def add_holding(body):
    try:
        price = float(body.get("buy_price"))
    except (TypeError, ValueError):
        raise NDTError("buy_price must be a number")
    qty = body.get("qty")
    if qty in (None, "") and body.get("amount") not in (None, ""):
        qty = int(float(body["amount"]) // price)
    sym = str(body.get("symbol") or "").strip().upper()
    sym = sym if (sym.startswith("BSE:") and sym[4:].isdigit()) else clean_symbol(sym)
    hid = journal.add_holding(symbol=sym, buy_date=body.get("buy_date"), qty=qty, buy_price=price,
                              charges=body.get("charges") or None, note=(str(body.get("note") or "")[:500] or None))
    return {"id": hid}


def run_tool(body):
    tool = str(body.get("tool") or "")
    if tool not in RUN:
        raise NDTError("not an allowed tool: %r" % tool)
    argv = list(RUN[tool])
    if tool in NEEDS_SYMBOL:
        argv.append(clean_symbol(body.get("symbol")))
    if tool in NEEDS_STYLE:
        chosen = (read_json(STYLE_FILE, "style", required=False) or {}).get("style")
        if chosen not in lab_ids():
            raise NDTError("choose a style in the Strategy Lab first")
        argv += ["--style", chosen]
    if not _running.acquire(blocking=False):
        raise NDTError("another tool is still running: wait for it to finish")
    try:
        p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", argv[0])] + argv[1:], cwd=ROOT,
                           capture_output=True, text=True, timeout=LONG_TIMEOUT.get(tool, RUN_TIMEOUT))
        return {"tool": tool, "argv": argv, "code": p.returncode, "stdout": p.stdout[-20000:], "stderr": p.stderr[-4000:]}
    except subprocess.TimeoutExpired:
        return {"tool": tool, "argv": argv, "code": None, "stdout": "",
                "stderr": "timed out after %d s" % LONG_TIMEOUT.get(tool, RUN_TIMEOUT)}
    finally:
        _running.release()


def lab_ids():
    from ndt import lab
    return set(lab.BY_ID)


def choose_style(body):
    style = str(body.get("style") or "")
    if style not in lab_ids():
        raise NDTError("not a Strategy Lab style: %r" % style)
    doc = {"style": style, "chosen_at": now_ist().strftime("%Y-%m-%d %H:%M:%S")}
    write_json(STYLE_FILE, doc)
    journal.add_note("Chose investing style in the Strategy Lab: %s" % style, None, "style")
    return doc


def post_route(path, body):
    parts = path.strip("/").split("/")
    if parts[:3] == ["api", "journal", "suggestions"] and len(parts) == 4 and parts[3].isdigit():
        return journal.decide(int(parts[3]), status=body.get("status") or None, note=body.get("note"))
    if path == "/api/journal/notes":
        text = str(body.get("text") or "").strip()
        if not text:
            raise NDTError("a note needs text")
        return {"id": journal.add_note(text[:4000], body.get("symbol") or None, body.get("tags"))}
    if parts[:3] == ["api", "journal", "ipo-applications"] and len(parts) == 4 and parts[3].isdigit():
        upd = {k: body[k] for k in ("status", "allotted_shares", "note", "sold_price", "sold_date", "pnl") if k in body}
        journal.update_ipo_application(int(parts[3]), **upd)
        return {"ok": True}
    if path == "/api/run":
        return run_tool(body)
    if path == "/api/style":
        return choose_style(body)
    if path == "/api/holdings/import":
        gitsync.pull()
        return share_holdings(import_holdings(body), "imported a report from the dashboard")
    if path == "/api/holdings":
        gitsync.pull()
        return share_holdings(add_holding(body), "added %s from the dashboard" % str(body.get("symbol") or "")[:20])
    if parts[:2] == ["api", "holdings"] and len(parts) == 3 and parts[2].isdigit():
        upd = {k: body[k] for k in ("status", "sold_date", "sold_price", "sold_charges", "note") if k in body}
        gitsync.pull()
        journal.update_holding(int(parts[2]), **upd)
        return share_holdings({"ok": True}, "holding %s changed from the dashboard" % parts[2])
    return None


def share_holdings(result, what):
    """Push cloud/holdings.json in the background so the GitHub cloud jobs see the change (a failure only logs)."""
    def push():
        for x in gitsync.commit([journal.HOLDINGS], "Holdings: %s" % what):
            sys.stderr.write("holdings git: %s\n" % x)
    threading.Thread(target=push, daemon=True).start()
    return result


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "nse-dashboard"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (now_ist().strftime("%H:%M:%S"), fmt % args))

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                                                    "style-src 'self' 'unsafe-inline'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path in ("/", "/index.html"):
            with open(HTML, encoding="utf-8") as fh:
                page = fh.read().replace("__NDT_TOKEN__", TOKEN)
            return self._send(200, page.encode("utf-8"), "text/html")
        try:
            out = get_route(u.path, {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()})
        except (NDTError, ValueError) as e:
            return self._send(400, {"error": str(e)})
        if out is None:
            return self._send(404, {"error": "no such route"})
        return self._send(200, out)

    def _allowed(self):
        if self.headers.get("X-NDT-Token") != TOKEN:
            return False
        origin = self.headers.get("Origin") or self.headers.get("Referer") or ""
        port = self.server.server_address[1]
        for host in ("http://127.0.0.1:%d" % port, "http://localhost:%d" % port):   # both name this computer
            if origin == host or origin.startswith(host + "/"):
                return True
        return False

    def do_HEAD(self):
        self.send_response(200 if urllib.parse.urlparse(self.path).path in ("/", "/index.html") else 404)
        self.end_headers()

    def do_POST(self):
        if not self._allowed():
            return self._send(403, {"error": "forbidden: token or origin missing"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            route = urllib.parse.urlparse(self.path).path
            cap = UPLOAD_MAX if route == "/api/holdings/import" else 100000
            if n > cap:
                left = min(n, 64 * 1024 * 1024)       # read and drop it, so the browser gets a clean answer
                while left > 0:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        break
                    left -= len(chunk)
                raise NDTError("the request is too large (a report must be under 5 MB)")
            body = json.loads(self.rfile.read(n) or b"{}")
            out = post_route(route, body if isinstance(body, dict) else {})
        except (NDTError, ValueError) as e:
            return self._send(400, {"error": str(e)})
        if out is None:
            return self._send(404, {"error": "no such route"})
        return self._send(200, out)


def pull_cloud():
    """At start: bring in what the GitHub cloud jobs did while this Mac was off (tools/cloud.py pull)."""
    if not gitsync.enabled():
        return
    p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "cloud.py"), "pull"], cwd=ROOT,
                       capture_output=True, text=True, timeout=300)
    sys.stderr.write("cloud pull: %s\n" % ((p.stdout or p.stderr).strip().splitlines() or ["done"])[0][:200])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8787)
    a = ap.parse_args()
    try:
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    except OSError as e:
        print("Port %d on 127.0.0.1 is busy (%s). Another program uses it; try: python3 app/server.py --port %d"
              % (a.port, e.strerror, a.port + 3), file=sys.stderr)
        return 1
    print("NSE day-trader dashboard: http://127.0.0.1:%d  (this computer only; Ctrl+C stops it)" % a.port, flush=True)
    threading.Thread(target=pull_cloud, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
