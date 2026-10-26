"""The journal: every suggestion the tools make, and what you did with it.

One SQLite file, data/journal.db, kept on your computer. The tools add rows as
they work (scan hits, entry triggers, IPOs, insider and bulk-deal flags); the
dashboard lets you mark each one (applied, traded, watching, skipped) with a
note, and records IPO applications and trades with their outcomes.
tools/grade.py adds a grades table: what each suggestion's rule would have done
(kept apart from suggestions.outcome, which ticket.py writes for real trades).
"""

import datetime
import json
import os
import sqlite3

from .clock import now_ist
from .util import NDTError, ROOT, data_path

DB = data_path("journal.db")
# Holdings live in a file in the repo (Utkarsh, 2026-10-26: "store holdings in the repo") so the GitHub cloud jobs,
# the Mac and the master agent share one copy. Only symbol, dates, quantities, prices, charges, via, note, status and
# the import ref: never account details. Callers that change holdings commit it (tools/holdings.py, app/server.py).
HOLDINGS = os.path.join(ROOT, "cloud", "holdings.json")
STATUSES = ("new", "watching", "applied", "traded", "skipped", "closed")
HOLDING_STATUSES = ("open", "sold", "removed")
HOLDING_FIELDS = ("symbol", "buy_date", "qty", "buy_price", "charges", "via", "note", "status", "sold_date",
                  "sold_price", "sold_charges", "ref")
IPO_STATUSES = ("planned", "applied", "allotted", "partly_allotted", "not_allotted", "withdrawn", "listed", "sold")

SCHEMA = """
CREATE TABLE IF NOT EXISTS suggestions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL,
  kind TEXT NOT NULL,            -- scan_daily, scan_orb, entry, ipo, insider, deal, news, results
  symbol TEXT NOT NULL,
  title TEXT NOT NULL,
  details TEXT,                  -- JSON: the numbers behind the suggestion
  source TEXT,
  as_of TEXT NOT NULL,           -- the data time the suggestion is about
  status TEXT NOT NULL DEFAULT 'new',
  decided_at TEXT,
  note TEXT,
  outcome TEXT,                  -- JSON
  UNIQUE(kind, symbol, as_of)
);
CREATE TABLE IF NOT EXISTS trades (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL,
  suggestion_id INTEGER,
  mode TEXT NOT NULL DEFAULT 'paper',     -- paper or live
  symbol TEXT NOT NULL,
  side TEXT NOT NULL DEFAULT 'buy',
  qty INTEGER NOT NULL,
  entry_price REAL, entry_time TEXT,
  stop REAL, target REAL, flat_by TEXT,
  exit_price REAL, exit_time TEXT, exit_reason TEXT,
  charges REAL, pnl_gross REAL, pnl_net REAL,
  status TEXT NOT NULL DEFAULT 'open',    -- open, closed, cancelled
  plan TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS ipo_applications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL,
  suggestion_id INTEGER,
  symbol TEXT NOT NULL, name TEXT, issue_type TEXT,
  category TEXT,                 -- retail, shni, bhni, employee, shareholder
  lots INTEGER, lot_size INTEGER, shares INTEGER,
  bid_price REAL, cutoff INTEGER DEFAULT 1, amount REAL,
  applied_on TEXT, via TEXT,     -- e.g. Upstox app / bank ASBA (never a UPI ID or PAN)
  status TEXT NOT NULL DEFAULT 'applied',
  allotted_shares INTEGER, issue_price REAL,
  listing_date TEXT, listing_open REAL, listing_close REAL,
  sold_price REAL, sold_date TEXT, pnl REAL,
  gmp_at_apply REAL, subscription_at_apply TEXT,
  note TEXT,
  UNIQUE(symbol, category, applied_on)
);
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL,
  symbol TEXT, text TEXT NOT NULL, tags TEXT
);
CREATE TABLE IF NOT EXISTS holdings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL,
  symbol TEXT NOT NULL,          -- NSE symbol, or BSE:<scrip code>
  buy_date TEXT NOT NULL,
  qty REAL NOT NULL,
  buy_price REAL NOT NULL,       -- rupees a share, as filled (contract note)
  charges REAL,                  -- buy-side charges if known (else estimated in the view)
  via TEXT, note TEXT,
  status TEXT NOT NULL DEFAULT 'open',   -- open, sold, removed
  sold_date TEXT, sold_price REAL, sold_charges REAL,
  ref TEXT                       -- import reference (ndt/importer.py): the same file never adds a row twice
);
CREATE TABLE IF NOT EXISTS grades (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  suggestion_id INTEGER NOT NULL,
  horizon TEXT NOT NULL,         -- intraday, 1d, 5d (tools/grade.py)
  metrics_json TEXT NOT NULL,    -- JSON: what the rule would have done, after charges and slippage
  data_source TEXT,
  graded_at TEXT NOT NULL,
  UNIQUE(suggestion_id, horizon)
);
"""


def connect():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    cols = [r[1] for r in con.execute("PRAGMA table_info(holdings)")]
    if "ref" not in cols:                          # databases created before imports existed
        con.execute("ALTER TABLE holdings ADD COLUMN ref TEXT")
        con.commit()
    return con


def _now():
    return now_ist().strftime("%Y-%m-%d %H:%M:%S")


def _row(r):
    d = dict(r)
    for k in ("details", "outcome", "plan"):
        if d.get(k):
            try:
                d[k] = json.loads(d[k])
            except ValueError:
                pass
    return d


def record_suggestion(kind, symbol, title, details=None, source=None, as_of=None):
    """Add a suggestion once (same kind, symbol and as_of is not added twice). -> id."""
    as_of = as_of or now_ist().strftime("%Y-%m-%d %H:%M")
    con = connect()
    try:
        cur = con.execute("INSERT OR IGNORE INTO suggestions(created_at, kind, symbol, title, details, source, as_of) "
                          "VALUES (?,?,?,?,?,?,?)",
                          (_now(), kind, symbol.upper(), title, json.dumps(details or {}, default=str), source, as_of))
        con.commit()
        if cur.rowcount:
            return cur.lastrowid
        r = con.execute("SELECT id, details FROM suggestions WHERE kind=? AND symbol=? AND as_of=?",
                        (kind, symbol.upper(), as_of)).fetchone()
        if r and details is not None:
            details = _keep_market(details, r["details"])
            con.execute("UPDATE suggestions SET details=?, title=? WHERE id=?",
                        (json.dumps(details, default=str), title, r["id"]))
            con.commit()
        return r["id"] if r else None
    finally:
        con.close()


def _keep_market(new, old_json):
    """A replay stores market null (ndt/market.py); it must not erase the context a live run stored."""
    if not isinstance(new, dict) or new.get("market") is not None or "market" not in new:
        return new
    try:
        old = json.loads(old_json or "{}")
    except ValueError:
        return new
    if isinstance(old, dict) and old.get("market"):
        return dict(new, market=old["market"])
    return new


def record_many(kind, rows, source, as_of):
    """rows: [(symbol, title, details)] -> number added."""
    n = 0
    for sym, title, det in rows:
        try:
            record_suggestion(kind, sym, title, det, source, as_of)
            n += 1
        except sqlite3.Error:
            pass
    return n


def suggestions(kind=None, status=None, symbol=None, limit=300):
    q, args = "SELECT * FROM suggestions WHERE 1=1", []
    if kind:
        q += " AND kind=?"
        args.append(kind)
    if status:
        q += " AND status=?"
        args.append(status)
    if symbol:
        q += " AND symbol=?"
        args.append(symbol.upper())
    q += " ORDER BY id DESC LIMIT ?"
    args.append(int(limit))
    con = connect()
    try:
        return [_row(r) for r in con.execute(q, args).fetchall()]
    finally:
        con.close()


def decide(sid, status=None, note=None, outcome=None):
    if status and status not in STATUSES:
        raise NDTError("status must be one of %s" % ", ".join(STATUSES))
    con = connect()
    try:
        r = con.execute("SELECT * FROM suggestions WHERE id=?", (sid,)).fetchone()
        if not r:
            raise NDTError("no suggestion %s" % sid)
        con.execute("UPDATE suggestions SET status=COALESCE(?, status), note=COALESCE(?, note), "
                    "outcome=COALESCE(?, outcome), decided_at=? WHERE id=?",
                    (status, note, json.dumps(outcome) if outcome is not None else None, _now(), sid))
        con.commit()
        return _row(con.execute("SELECT * FROM suggestions WHERE id=?", (sid,)).fetchone())
    finally:
        con.close()


# ---------------------------------------------------------------- trades

TRADE_FIELDS = ("suggestion_id", "mode", "symbol", "side", "qty", "entry_price", "entry_time", "stop", "target",
                "flat_by", "exit_price", "exit_time", "exit_reason", "charges", "pnl_gross", "pnl_net", "status",
                "plan", "note")


def add_trade(**kw):
    kw = {k: v for k, v in kw.items() if k in TRADE_FIELDS}
    if "plan" in kw and not isinstance(kw["plan"], str):
        kw["plan"] = json.dumps(kw["plan"], default=str)
    cols = ["created_at"] + list(kw)
    con = connect()
    try:
        cur = con.execute("INSERT INTO trades(%s) VALUES (%s)" % (",".join(cols), ",".join("?" * len(cols))),
                          [_now()] + list(kw.values()))
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def update_trade(tid, **kw):
    kw = {k: v for k, v in kw.items() if k in TRADE_FIELDS}
    if not kw:
        return
    con = connect()
    try:
        con.execute("UPDATE trades SET %s WHERE id=?" % ",".join("%s=?" % k for k in kw), list(kw.values()) + [tid])
        con.commit()
    finally:
        con.close()


def trades(status=None, limit=500):
    con = connect()
    try:
        if status:
            rows = con.execute("SELECT * FROM trades WHERE status=? ORDER BY id DESC LIMIT ?", (status, limit))
        else:
            rows = con.execute("SELECT * FROM trades ORDER BY id DESC LIMIT ?", (limit,))
        return [_row(r) for r in rows.fetchall()]
    finally:
        con.close()


# ---------------------------------------------------------------- IPO applications

IPO_FIELDS = ("suggestion_id", "symbol", "name", "issue_type", "category", "lots", "lot_size", "shares", "bid_price",
              "cutoff", "amount", "applied_on", "via", "status", "allotted_shares", "issue_price", "listing_date",
              "listing_open", "listing_close", "sold_price", "sold_date", "pnl", "gmp_at_apply",
              "subscription_at_apply", "note")


def add_ipo_application(**kw):
    kw = {k: v for k, v in kw.items() if k in IPO_FIELDS and v is not None}
    if kw.get("status") and kw["status"] not in IPO_STATUSES:
        raise NDTError("IPO status must be one of %s" % ", ".join(IPO_STATUSES))
    kw.setdefault("applied_on", now_ist().date().isoformat())
    kw["symbol"] = str(kw.get("symbol", "")).upper()
    cols = ["created_at"] + list(kw)
    con = connect()
    try:
        cur = con.execute("INSERT OR REPLACE INTO ipo_applications(%s) VALUES (%s)" % (
            ",".join(cols), ",".join("?" * len(cols))), [_now()] + list(kw.values()))
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def update_ipo_application(aid, **kw):
    kw = {k: v for k, v in kw.items() if k in IPO_FIELDS}
    if kw.get("status") and kw["status"] not in IPO_STATUSES:
        raise NDTError("IPO status must be one of %s" % ", ".join(IPO_STATUSES))
    if not kw:
        return
    con = connect()
    try:
        con.execute("UPDATE ipo_applications SET %s WHERE id=?" % ",".join("%s=?" % k for k in kw),
                    list(kw.values()) + [aid])
        con.commit()
    finally:
        con.close()


def ipo_applications(symbol=None):
    con = connect()
    try:
        if symbol:
            rows = con.execute("SELECT * FROM ipo_applications WHERE symbol=? ORDER BY id DESC", (symbol.upper(),))
        else:
            rows = con.execute("SELECT * FROM ipo_applications ORDER BY id DESC")
        return [_row(r) for r in rows.fetchall()]
    finally:
        con.close()


def _holding_values(kw):
    kw = {k: v for k, v in kw.items() if k in HOLDING_FIELDS and v is not None}
    if kw.get("status") and kw["status"] not in HOLDING_STATUSES:
        raise NDTError("holding status must be one of %s" % ", ".join(HOLDING_STATUSES))
    for k in ("qty", "buy_price", "charges", "sold_price", "sold_charges"):
        if k in kw:
            try:
                kw[k] = float(kw[k])
            except (TypeError, ValueError):
                raise NDTError("%s must be a number" % k)
            if kw[k] < 0 or (k in ("qty", "buy_price") and kw[k] <= 0):
                raise NDTError("%s must be above zero" % k)
    for k in ("buy_date", "sold_date"):
        if k in kw:
            try:
                datetime.date.fromisoformat(str(kw[k]))
            except ValueError:
                raise NDTError("%s must be YYYY-MM-DD" % k)
    return kw


def _load_holdings():
    """{"next_id", "updated_ist", "holdings": [...]}; the first time, rows from the old journal table move over."""
    if os.path.exists(HOLDINGS):
        with open(HOLDINGS, encoding="utf-8") as fh:
            return json.load(fh)
    doc = {"next_id": 1, "updated_ist": None, "holdings": []}
    if os.path.exists(DB):
        con = connect()
        try:
            rows = [dict(r) for r in con.execute("SELECT * FROM holdings ORDER BY id").fetchall()]
        finally:
            con.close()
        if rows:
            doc["holdings"] = rows
            doc["next_id"] = max(r["id"] for r in rows) + 1
            _save_holdings(doc)
    return doc


def _save_holdings(doc):
    doc["updated_ist"] = _now()
    d = os.path.dirname(HOLDINGS)
    os.makedirs(d, exist_ok=True)
    tmp = HOLDINGS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, HOLDINGS)


def add_holding(**kw):
    """A share Utkarsh bought (delivery). Only the symbol, date, quantity and prices: never account details."""
    kw = _holding_values(kw)
    for k in ("symbol", "buy_date", "qty", "buy_price"):
        if k not in kw:
            raise NDTError("a holding needs %s" % k)
    kw["symbol"] = str(kw["symbol"]).upper().strip()
    doc = _load_holdings()
    row = {k: None for k in HOLDING_FIELDS}
    row.update(kw)
    row.update(id=doc["next_id"], created_at=_now(), status=kw.get("status") or "open")
    doc["holdings"].append(row)
    doc["next_id"] += 1
    _save_holdings(doc)
    return row["id"]


def update_holding(hid, **kw):
    kw = _holding_values(kw)
    if kw.get("status") == "sold" and ("sold_price" not in kw or "sold_date" not in kw):
        raise NDTError("a sale needs sold_price and sold_date")
    if not kw:
        return
    doc = _load_holdings()
    for h in doc["holdings"]:
        if h["id"] == int(hid):
            h.update(kw)
            _save_holdings(doc)
            return
    raise NDTError("no holding with id %s" % hid)


def holdings(status=None, include_removed=False):
    rows = sorted(_load_holdings()["holdings"], key=lambda h: (h["buy_date"], h["id"]))
    if status:
        return [dict(h) for h in rows if h["status"] == status]
    return [dict(h) for h in rows if include_removed or h["status"] != "removed"]


def add_note(text, symbol=None, tags=None):
    con = connect()
    try:
        cur = con.execute("INSERT INTO notes(created_at, symbol, text, tags) VALUES (?,?,?,?)",
                          (_now(), (symbol or "").upper() or None, text, tags))
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def notes(symbol=None, limit=200):
    con = connect()
    try:
        if symbol:
            rows = con.execute("SELECT * FROM notes WHERE symbol=? ORDER BY id DESC LIMIT ?", (symbol.upper(), limit))
        else:
            rows = con.execute("SELECT * FROM notes ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows.fetchall()]
    finally:
        con.close()


# ---------------------------------------------------------------- grades (tools/grade.py)

def add_grade(suggestion_id, horizon, metrics, data_source=None):
    """Store one grade once. A rerun never adds a second row and never changes the first. -> True if added."""
    con = connect()
    try:
        cur = con.execute("INSERT OR IGNORE INTO grades(suggestion_id, horizon, metrics_json, data_source, graded_at) "
                          "VALUES (?,?,?,?,?)", (int(suggestion_id), str(horizon), json.dumps(metrics, default=str),
                                                 data_source, _now()))
        con.commit()
        return bool(cur.rowcount)
    finally:
        con.close()


def graded(suggestion_id, horizon):
    con = connect()
    try:
        return con.execute("SELECT 1 FROM grades WHERE suggestion_id=? AND horizon=?",
                           (int(suggestion_id), str(horizon))).fetchone() is not None
    finally:
        con.close()


def grades(kind=None, horizon=None, limit=5000):
    """Grades joined with their suggestion (kind, symbol, as_of, details), newest first."""
    q = ("SELECT g.*, s.kind, s.symbol, s.as_of, s.details, s.title FROM grades g "
         "JOIN suggestions s ON s.id = g.suggestion_id WHERE 1=1")
    args = []
    if kind:
        q += " AND s.kind=?"
        args.append(kind)
    if horizon:
        q += " AND g.horizon=?"
        args.append(horizon)
    q += " ORDER BY g.id DESC LIMIT ?"
    args.append(int(limit))
    con = connect()
    try:
        out = []
        for r in con.execute(q, args).fetchall():
            d = _row(r)
            try:
                d["metrics"] = json.loads(d.pop("metrics_json"))
            except (ValueError, TypeError):
                d["metrics"] = {}
            out.append(d)
        return out
    finally:
        con.close()


def stats():
    """Counts for the dashboard header."""
    con = connect()
    try:
        out = {}
        for r in con.execute("SELECT status, COUNT(*) n FROM suggestions GROUP BY status"):
            out["suggestions_" + r["status"]] = r["n"]
        r = con.execute("SELECT COUNT(*) n, COALESCE(SUM(pnl_net),0) p, "
                        "SUM(CASE WHEN pnl_net>0 THEN 1 ELSE 0 END) w FROM trades WHERE status='closed'").fetchone()
        out.update(trades_closed=r["n"], trades_pnl_net=round(r["p"] or 0, 2), trades_won=r["w"] or 0)
        r = con.execute("SELECT COUNT(*) n, COALESCE(SUM(pnl),0) p FROM ipo_applications").fetchone()
        out.update(ipo_applications=r["n"], ipo_pnl=round(r["p"] or 0, 2))
        return out
    finally:
        con.close()
