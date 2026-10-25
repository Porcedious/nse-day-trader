"""Import a broker report (Upstox holdings or tradebook, CSV or Excel .xlsx) into the holdings journal.

Only four facts are read from each row: the share (symbol, or ISIN mapped to the NSE symbol), quantity, price and
date, plus the side (buy/sell) in a tradebook. Everything else in the file is ignored and never stored or printed:
broker reports start with the client's name and code above the table, so rows before the header are skipped unread.

  read_table(path)        -> (header, rows) from a .csv or .xlsx (first sheet), header found by its column names
  parse(path, ...)        -> {"kind": "holdings"|"tradebook", "rows": [...], "skipped": [...]}
  apply(parsed, journal)  -> what was added / updated / sold

Holdings report: each row is a current holding (symbol, quantity, average price); it is stored once per symbol
(ref "holdings:SYMBOL"), so a newer report updates the same row instead of adding a second one.
Tradebook: buys become lots; sells close the oldest open lots of that share first (FIFO, as Indian tax does), a lot
partly sold is split. Each trade has a ref from its own content (date, side, symbol, quantity, price and how many
identical trades came before it), so importing the same or a longer tradebook again never adds a trade twice.
"""

import csv
import datetime
import hashlib
import io
import json
import os
import re
import zipfile
import xml.etree.ElementTree as ET

from .util import NDTError, data_path

SYM = ("symbol", "trading symbol", "tradingsymbol", "scrip", "scrip name", "instrument", "stock", "stock name",
       "security", "security name", "company", "company name", "name")
QTY = ("qty", "qty.", "quantity", "net qty", "net quantity", "holding qty", "available qty", "total qty", "traded qty",
       "trade qty", "free qty", "current qty")
PRICE = ("avg price", "avg. price", "average price", "avg cost", "avg. cost", "average cost", "buy avg", "buy average",
         "buy avg price", "buy price", "price", "trade price", "rate", "traded price", "avg buy price")
DATE = ("date", "trade date", "order date", "buy date", "trade time", "execution date", "order execution time")
SIDE = ("side", "buy/sell", "transaction type", "trade type", "type", "b/s", "action")
ISIN = ("isin", "isin code")
EXCH = ("exchange", "exch", "segment")
MAX_SIZE = 5 * 1024 * 1024


def _norm(h):
    return re.sub(r"\s+", " ", str(h or "").strip().lower().replace("_", " "))


def _col(header, names):
    hs = [_norm(h) for h in header]
    for n in names:
        if n in hs:
            return hs.index(n)
    for n in names:                                     # "Avg. Price (Rs)" style headers
        for j, h in enumerate(hs):
            if h.startswith(n + " ") or h.startswith(n + "("):
                return j
    return None


def _xlsx_rows(raw):
    z = zipfile.ZipFile(io.BytesIO(raw))
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    sheets = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
    if not sheets:
        raise NDTError("the Excel file has no worksheet")
    rows = []
    for row in ET.fromstring(z.read(sheets[0])).iter("{%s}row" % ns["m"]):
        cells = {}
        for c in row.findall("m:c", ns):
            ref = c.get("r") or ""
            col = 0
            for ch in re.match(r"[A-Z]*", ref).group(0):
                col = col * 26 + (ord(ch) - 64)
            v = c.find("m:v", ns)
            if c.get("t") == "s" and v is not None:
                val = shared[int(v.text)]
            elif c.get("t") == "inlineStr":
                val = "".join(t.text or "" for t in c.iter("{%s}t" % ns["m"]))
            else:
                val = v.text if v is not None else ""
            cells[max(col - 1, 0)] = val
        if cells:
            rows.append([cells.get(j, "") for j in range(max(cells) + 1)])
    return rows


def read_table(path=None, raw=None, name=None):
    """(header, rows) from a CSV or XLSX; the header is the first row naming a quantity and a share column."""
    if raw is None:
        if os.path.getsize(path) > MAX_SIZE:
            raise NDTError("the file is larger than 5 MB: export a shorter period")
        with open(path, "rb") as fh:
            raw = fh.read()
    name = (name or path or "").lower()
    if raw[:2] == b"PK" or name.endswith(".xlsx"):
        rows = _xlsx_rows(raw)
    else:
        text = raw.decode("utf-8-sig", "replace")
        rows = list(csv.reader(io.StringIO(text)))
    for n, r in enumerate(rows[:40]):
        if _col(r, QTY) is not None and (_col(r, SYM) is not None or _col(r, ISIN) is not None):
            return r, rows[n + 1:]
    raise NDTError("no table with a quantity and a share/symbol column was found in the first 40 rows (the file is "
                   "read only for those columns)")


def _number(x):
    s = re.sub(r"[^\d.\-]", "", str(x or ""))
    try:
        return float(s) if s not in ("", "-", ".") else None
    except ValueError:
        return None


def _date(x):
    s = str(x or "").strip()
    if not s:
        return None
    if re.fullmatch(r"\d{5}(\.\d+)?", s):                     # Excel serial day number
        return (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(s)))).isoformat()
    s = s.split("T")[0].split(" ")[0] if re.match(r"\d{4}-\d{2}-\d{2}", s) else s
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%d/%m/%y", "%d.%m.%Y",
                "%b %d, %Y", "%d %B %Y", "%d-%m-%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d-%m-%Y %H:%M"):
        try:
            return datetime.datetime.strptime(s.strip(), fmt).date().isoformat()
        except ValueError:
            continue
    m = re.match(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", s)
    if m:
        try:
            return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    return None


def _clean_symbol(s):
    s = str(s or "").strip().upper()
    s = re.sub(r"^(NSE|BSE)[:_ ]", "", s)
    s = re.sub(r"[-_ ](EQ|BE|BZ)$", "", s)
    return s.strip()


def isin_map():
    try:
        with open(data_path("universe.json"), encoding="utf-8") as fh:
            return {r.get("isin"): r["symbol"] for r in json.load(fh).get("rows", []) if r.get("isin")}
    except (OSError, ValueError):
        return {}


def parse(path=None, raw=None, name=None, default_date=None, isins=None):
    header, rows = read_table(path, raw, name)
    c_sym, c_qty, c_px = _col(header, SYM), _col(header, QTY), _col(header, PRICE)
    c_date, c_side, c_isin = _col(header, DATE), _col(header, SIDE), _col(header, ISIN)
    if c_px is None:
        raise NDTError("no price column (average/buy/trade price) was found")
    isins = isin_map() if isins is None else isins
    kind = "tradebook" if c_side is not None else "holdings"
    out, skipped = [], []
    for n, r in enumerate(rows, 1):
        get = (lambda c: r[c] if c is not None and c < len(r) else "")
        sym = _clean_symbol(get(c_sym))
        isin = str(get(c_isin) or "").strip().upper()
        if isin in isins:
            sym = isins[isin]
        qty, px = _number(get(c_qty)), _number(get(c_px))
        if not sym and not qty:
            continue                                         # blank or total line
        if not sym or not qty or not px or sym.upper() in ("TOTAL", "GRAND TOTAL"):
            skipped.append("row %d: missing share, quantity or price" % n)
            continue
        if not re.fullmatch(r"[A-Z0-9&\-]{1,20}", sym):
            skipped.append("row %d: %r is not an NSE symbol (add the ISIN column to map it)" % (n, sym[:30]))
            continue
        d = _date(get(c_date)) or default_date
        row = {"symbol": sym, "qty": abs(qty), "price": px, "date": d}
        if kind == "tradebook":
            side = str(get(c_side) or "").strip().upper()
            row["side"] = "buy" if side.startswith("B") else "sell" if side.startswith("S") else None
            if row["side"] is None:
                skipped.append("row %d: side %r is neither buy nor sell" % (n, side[:10]))
                continue
            if not d:
                skipped.append("row %d: no trade date" % n)
                continue
        out.append(row)
    return {"kind": kind, "rows": out, "skipped": skipped}


def _ref(row, seen):
    base = "%s|%s|%s|%.4f|%.4f" % (row["date"], row.get("side", "hold"), row["symbol"], row["qty"], row["price"])
    seen[base] = seen.get(base, 0) + 1
    return "trade:" + hashlib.sha1(("%s|%d" % (base, seen[base])).encode()).hexdigest()[:16]


def apply(parsed, journal, today=None):
    """Write the parsed rows into the holdings journal. -> {"added", "updated", "sold", "already", "notes"}."""
    today = today or datetime.date.today().isoformat()
    res = {"added": 0, "updated": 0, "sold": 0, "already": 0, "notes": list(parsed.get("skipped", []))}
    existing = {h.get("ref"): h for h in journal.holdings(status=None, include_removed=True) if h.get("ref")}
    if parsed["kind"] == "holdings":
        for r in parsed["rows"]:
            ref = "holdings:" + r["symbol"]
            h = existing.get(ref)
            if h and h["status"] == "open":
                if abs(h["qty"] - r["qty"]) > 1e-9 or abs(h["buy_price"] - r["price"]) > 1e-6:
                    journal.update_holding(h["id"], qty=r["qty"], buy_price=r["price"])
                    res["updated"] += 1
                else:
                    res["already"] += 1
                continue
            journal.add_holding(symbol=r["symbol"], buy_date=r["date"] or today, qty=r["qty"], buy_price=r["price"],
                                via="Upstox import (holdings)", ref=ref)
            res["added"] += 1
        return res
    seen = {}
    for r in sorted(parsed["rows"], key=lambda x: (x["date"], 0 if x["side"] == "buy" else 1)):
        ref = _ref(r, seen)
        if ref in existing:
            res["already"] += 1
            continue
        if r["side"] == "buy":
            journal.add_holding(symbol=r["symbol"], buy_date=r["date"], qty=r["qty"], buy_price=r["price"],
                                via="Upstox import (tradebook)", ref=ref)
            res["added"] += 1
            continue
        left = r["qty"]
        lots = [h for h in journal.holdings(status="open") if h["symbol"] == r["symbol"]]
        lots.sort(key=lambda h: (h["buy_date"], h["id"]))
        for h in lots:
            if left <= 1e-9:
                break
            take = min(left, h["qty"])
            if take >= h["qty"] - 1e-9:
                journal.update_holding(h["id"], status="sold", sold_date=r["date"], sold_price=r["price"])
            else:
                journal.update_holding(h["id"], qty=h["qty"] - take)
                journal.add_holding(symbol=h["symbol"], buy_date=h["buy_date"], qty=take, buy_price=h["buy_price"],
                                    via=h.get("via"), status="sold", sold_date=r["date"], sold_price=r["price"],
                                    ref=ref + ":part%d" % h["id"])
            left -= take
            res["sold"] += 1
        if left > 1e-9:
            res["notes"].append("%s: sold %.0f more shares than the open lots held (bought before the file's period?)"
                                % (r["symbol"], left))
        journal.add_holding(symbol=r["symbol"], buy_date=r["date"], qty=r["qty"], buy_price=r["price"],
                            via="Upstox import (sell marker)", status="removed", ref=ref)
    return res
