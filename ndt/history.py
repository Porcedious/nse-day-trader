"""Long daily history from NSE's own archives: every share that traded, delisted ones included.

Why not Yahoo: Yahoo keeps only today's listed shares (a backtest on them never holds a stock that later
collapsed or delisted: survivorship bias) and its NSE history has gaps. NSE's daily bhavcopy lists every
share that traded that day, so a strategy can only choose from what existed then.

Sources (public files; formats read 2026-10-24):
  bhavcopy   to 2024-07-05: nsearchives.nseindia.com/content/historical/EQUITIES/YYYY/MON/cmDDMONYYYYbhav.csv.zip
             from 2024-07-08: nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip
  indices    nsearchives.nseindia.com/content/indices/ind_close_all_DDMMYYYY.csv (NIFTY 50, factor indices, P/E,
             dividend yield)
  actions    www.nseindia.com/api/corporates-corporateActions (splits, bonuses, dividends, rights, demergers)
  renames    nsearchives.nseindia.com/content/equities/symbolchange.csv

Bhavcopy prices are NOT adjusted. On RELIANCE's 1:1 bonus (ex-date 28 Oct 2024) PREVCLOSE was 2655.70 and
CLOSE 1334.35. factors() turns the corporate actions into price factors, and panel() checks each one against
the prices themselves (see its docstring).

Stored under data/history/: bhav/YYYY/YYYY-MM-DD.json.gz {"date", "rows": {SYMBOL: [open, high, low, close,
prev_close, qty, value_rs, series]}, "isin": {SYMBOL: isin}}; index/YYYY/YYYY-MM-DD.json.gz {"rows": {name:
[open, high, low, close, pe, pb, div_yield]}}; ca/YYYY-MM.json; status.json (days NSE has no file for).
"""

import bisect
import csv
import datetime
import gzip
import io
import json
import math
import os
import re
import zipfile
from array import array

from . import net
from .util import NDTError, data_path

HIST = data_path("history")
KEEP_SERIES = ("EQ", "BE", "BZ")          # main board shares and ETFs (BE/BZ: trade-for-trade, still deliverable)
UDIFF_FROM = datetime.date(2024, 7, 8)
OLD_URL = "https://nsearchives.nseindia.com/content/historical/EQUITIES/%Y/%b/cm%d%b%Ybhav.csv.zip"
UDIFF_URL = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_%Y%m%d_F_0000.csv.zip"
INDEX_URL = "https://nsearchives.nseindia.com/content/indices/ind_close_all_%d%m%Y.csv"
RENAMES_URL = "https://nsearchives.nseindia.com/content/equities/symbolchange.csv"
FRESH_DAYS = 3                            # a missing file this recent may just not be published yet

# BSE (probed from the Mac 2026-10-25): the public download folder has files from March 2006 only (2003-2006
# dates answer BSE's HTML "not found" page with HTTP 200). Old CSV zips to 2024-07-05, with ISIN from Dec 2016;
# UDiFF from 2024-07-08 (same columns as NSE's; FinInstrmId = BSE scrip code, SctySrs = BSE group).
BSE_BASE = "https://www.bseindia.com/download/BhavCopy/Equity/"
BSE_OLD = "EQ%d%m%y_CSV.ZIP"
BSE_ISIN = "EQ_ISINCODE_%d%m%y.zip"
BSE_UDIFF = "BhavCopy_BSE_CM_0_0_0_%Y%m%d_F_0000.CSV"
BSE_ISIN_FROM = datetime.date(2016, 12, 1)
BSE_FROM = datetime.date(2006, 3, 1)
BSE_REFERER = {"Referer": "https://www.bseindia.com/"}
# Groups kept, as the panel's series code: 69 = normal trading (A, B and the old B1/B2/S, ETFs in E),
# 88 = group X (normal trading, but BSE charges Rs 10,000 a crore), 66 = trade-for-trade or restricted (T, XT, Z
# and the old TS). Dropped: debt (F, FC, G, GC), SME (M, MT, MS), institutional platforms (IF, IT), P/ZP (Rs 1 lakh
# a crore charges), and anything not listed (W, R, I ...).
BSE_GROUP_CODE = {"A": 69, "B": 69, "B1": 69, "B2": 69, "S": 69, "E": 69, "X": 88, "XC": 88, "XD": 88,
                  "T": 66, "TS": 66, "XT": 66, "Z": 66}


# ---------------------------------------------------------------- files

def _day_path(kind, day):
    return os.path.join(HIST, kind, "%04d" % day.year, day.isoformat() + ".json.gz")


def _save(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    os.replace(tmp, path)


def _load(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _status():
    p = os.path.join(HIST, "status.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return {"bhav": {}, "index": {}}


def _save_status(st):
    os.makedirs(HIST, exist_ok=True)
    p = os.path.join(HIST, "status.json")
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(st, fh, sort_keys=True)
    os.replace(p + ".tmp", p)


def _num(x):
    x = (x or "").strip()
    if x in ("", "-"):
        return None
    try:
        return float(x)
    except ValueError:
        return None


def _unzip(raw):
    z = zipfile.ZipFile(io.BytesIO(raw))
    return z.read(z.namelist()[0]).decode("utf-8", "replace")


# ---------------------------------------------------------------- parsing

def parse_bhav(text):
    """Either bhavcopy format -> ({SYMBOL: [o, h, l, c, prev, qty, value_rs, series]}, {SYMBOL: isin})."""
    rows, isin = {}, {}
    for r in csv.DictReader(io.StringIO(text)):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        if "TckrSymb" in r:                                   # UDiFF
            if r.get("FinInstrmTp") not in ("STK", ""):
                continue
            sym, ser = r["TckrSymb"], r.get("SctySrs", "")
            vals = [r.get("OpnPric"), r.get("HghPric"), r.get("LwPric"), r.get("ClsPric"), r.get("PrvsClsgPric"),
                    r.get("TtlTradgVol"), r.get("TtlTrfVal")]
        else:
            sym, ser = r.get("SYMBOL", ""), r.get("SERIES", "")
            vals = [r.get("OPEN"), r.get("HIGH"), r.get("LOW"), r.get("CLOSE"), r.get("PREVCLOSE"),
                    r.get("TOTTRDQTY"), r.get("TOTTRDVAL")]
        if ser not in KEEP_SERIES or not sym:
            continue
        v = [_num(x) for x in vals]
        if v[3] is None or v[3] <= 0:
            continue
        o, h, l, c = (v[i] if v[i] and v[i] > 0 else v[3] for i in range(4))
        rows[sym] = [o, h, l, c, v[4], int(v[5] or 0), round(v[6] or 0.0, 2), ser]
        if r.get("ISIN"):
            isin[sym] = r["ISIN"]
    return rows, isin


def parse_bse(text):
    """Either BSE format -> ({scrip code: [o, h, l, c, prev, qty, value_rs, group]}, {code: isin}, {code: name}).
    Equity lines only (old files: SC_TYPE Q), groups in BSE_GROUP_CODE."""
    rows, isin, names = {}, {}, {}
    for r in csv.DictReader(io.StringIO(text)):
        # a line with extra commas puts the surplus under the key None as a list: ignore it
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items() if k is not None and isinstance(v, (str, type(None)))}
        if "FinInstrmId" in r:                                # UDiFF
            if r.get("FinInstrmTp") not in ("STK", ""):
                continue
            code, grp, name, isn = r["FinInstrmId"], r.get("SctySrs", ""), r.get("FinInstrmNm", ""), r.get("ISIN")
            vals = [r.get("OpnPric"), r.get("HghPric"), r.get("LwPric"), r.get("ClsPric"), r.get("PrvsClsgPric"),
                    r.get("TtlTradgVol"), r.get("TtlTrfVal")]
        else:
            if r.get("SC_TYPE", "Q") != "Q":
                continue
            code, grp, name, isn = r.get("SC_CODE", ""), r.get("SC_GROUP", ""), r.get("SC_NAME", ""), r.get("ISIN_CODE")
            vals = [r.get("OPEN"), r.get("HIGH"), r.get("LOW"), r.get("CLOSE"), r.get("PREVCLOSE"),
                    r.get("NO_OF_SHRS"), r.get("NET_TURNOV")]
        if grp not in BSE_GROUP_CODE or not code:
            continue
        v = [_num(x) for x in vals]
        if v[3] is None or v[3] <= 0:
            continue
        o, h, l, c = (v[i] if v[i] and v[i] > 0 else v[3] for i in range(4))
        rows[code] = [o, h, l, c, v[4], int(v[5] or 0), round(v[6] or 0.0, 2), grp]
        if isn:
            isin[code] = isn
        if name:
            names[code] = name
    return rows, isin, names


def bse_url(day):
    if day >= UDIFF_FROM:
        return BSE_BASE + day.strftime(BSE_UDIFF)
    return BSE_BASE + day.strftime(BSE_ISIN if day >= BSE_ISIN_FROM else BSE_OLD)


def _bse_text(raw):
    """The CSV text of a BSE download, or None for BSE's HTML 'no file' page."""
    if raw[:2] == b"PK":
        return _unzip(raw)
    head = raw[:20].lstrip()
    if head.startswith(b"TradDt") or head.startswith(b"SC_CODE"):
        return raw.decode("utf-8", "replace")
    return None


def bse_names_path():
    return os.path.join(HIST, "bse-names.json")


def load_bse_names():
    """{scrip code: [latest name, first date seen, last date seen, latest ISIN or None]}."""
    p = bse_names_path()
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def _note_bse_names(book, day, names, isin):
    d = day.isoformat()
    for code, name in names.items():
        e = book.get(code)
        if e is None:
            book[code] = [name, d, d, isin.get(code)]
            continue
        if d >= e[2]:
            e[0], e[2] = name, d
            if isin.get(code):
                e[3] = isin[code]
        if d < e[1]:
            e[1] = d
        if not e[3] and isin.get(code):
            e[3] = isin[code]


def parse_index(text):
    """ind_close_all -> {index name: [open, high, low, close, pe, pb, div_yield]}."""
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        name = r.get("Index Name")
        close = _num(r.get("Closing Index Value"))
        if not name or close is None:
            continue
        out[name] = [_num(r.get("Open Index Value")), _num(r.get("High Index Value")),
                     _num(r.get("Low Index Value")), close, _num(r.get("P/E")), _num(r.get("P/B")),
                     _num(r.get("Div Yield"))]
    return out


# ---------------------------------------------------------------- download

def bhav_url(day):
    if day >= UDIFF_FROM:
        return day.strftime(UDIFF_URL)
    mon = day.strftime("%b").upper()                 # the archive wants JAN, not Jan
    return OLD_URL.replace("%Y", "%04d" % day.year).replace("%b", mon).replace("%d", "%02d" % day.day)


def fetch_day(kind, day, fetch=None):
    """Download and store one day's file. Returns "ok", or "none" when NSE has no file for that day."""
    if kind == "bse":
        return _fetch_bse(day, fetch)
    fetch = fetch or net.nse().archive
    url = bhav_url(day) if kind == "bhav" else day.strftime(INDEX_URL)
    try:
        raw = fetch(url)
    except NDTError as e:
        if "404" in str(e):
            return "none"
        raise
    if kind == "bhav":
        rows, isin = parse_bhav(_unzip(raw) if raw[:2] == b"PK" else raw.decode("utf-8", "replace"))
        if not rows:
            return "none"
        _save(_day_path("bhav", day), {"date": day.isoformat(), "rows": rows, "isin": isin})
    else:
        rows = parse_index(raw.decode("utf-8", "replace"))
        if not rows:
            return "none"
        _save(_day_path("index", day), {"date": day.isoformat(), "rows": rows})
    return "ok"


_bse_book = None


def _fetch_bse(day, fetch=None):
    """One BSE day: the ISIN file (Dec 2016 onward) or the plain CSV before it, UDiFF from 2024-07-08. BSE answers
    a missing day with an HTML page (HTTP 200), so "not a zip and not a CSV header" means no file."""
    global _bse_book
    fetch = fetch or (lambda u: net.get(u, BSE_REFERER))
    urls = [bse_url(day)]
    if BSE_ISIN_FROM <= day < UDIFF_FROM:
        urls.append(BSE_BASE + day.strftime(BSE_OLD))       # ISIN file missing: the plain one still has prices
    text = None
    for u in urls:
        try:
            raw = fetch(u)
        except net.HTTPError as e:
            if e.code == 404:
                continue
            raise NDTError("www.bseindia.com: %s for %s" % (e, u.rsplit("/", 1)[-1]))
        text = _bse_text(raw)
        if text is not None:
            break
    if text is None:
        return "none"
    rows, isin, names = parse_bse(text)
    if not rows:
        return "none"
    _save(_day_path("bse", day), {"date": day.isoformat(), "rows": rows, "isin": isin})
    if _bse_book is None:
        _bse_book = load_bse_names()
    _note_bse_names(_bse_book, day, names, isin)
    return "ok"


def save_bse_names():
    if _bse_book is not None:
        os.makedirs(HIST, exist_ok=True)
        p = bse_names_path()
        with open(p + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(_bse_book, fh, sort_keys=True)
        os.replace(p + ".tmp", p)


def weekdays(first, last):
    d = first
    while d <= last:
        if d.weekday() < 5:
            yield d
        d += datetime.timedelta(days=1)


def have(kind, day):
    return os.path.exists(_day_path(kind, day))


def sync(kind, first, last, today=None, fetch=None, progress=None, extra_days=()):
    """Fetch every weekday (plus extra_days) from first to last that is not stored yet. Resumable."""
    today = today or datetime.date.today()
    st = _status()
    none = st.setdefault(kind, {})
    todo = [d for d in sorted(set(weekdays(first, last)) | set(extra_days))
            if not have(kind, d) and (none.get(d.isoformat()) != "none" or (today - d).days <= FRESH_DAYS)]
    done = {"ok": 0, "none": 0, "failed": []}
    for i, d in enumerate(todo, 1):
        try:
            res = fetch_day(kind, d, fetch)
        except NDTError as e:
            done["failed"].append("%s: %s" % (d, e))
            if len(done["failed"]) >= 25 and len(done["failed"]) > i // 2:
                _save_status(st)
                raise NDTError("NSE refused too many %s files in a row (last: %s)" % (kind, e))
            continue
        done[res] += 1
        if res == "none" and (today - d).days > FRESH_DAYS:
            none[d.isoformat()] = "none"
        if i % 25 == 0:
            _save_status(st)
            if kind == "bse":
                save_bse_names()
            if progress:
                progress(kind, i, len(todo), d)
    _save_status(st)
    if kind == "bse":
        save_bse_names()
    done["todo"] = len(todo)
    return done


def stored_days(kind):
    out = []
    base = os.path.join(HIST, kind)
    if not os.path.isdir(base):
        return out
    for y in sorted(os.listdir(base)):
        ydir = os.path.join(base, y)
        if os.path.isdir(ydir):
            out.extend(datetime.date.fromisoformat(f[:10]) for f in sorted(os.listdir(ydir)) if f.endswith(".json.gz"))
    return out


def load_day(kind, day):
    return _load(_day_path(kind, day))


def missing_sessions(days=None, loader=None, min_match=0.5):
    """Weekend or special sessions (Muhurat, budget Saturdays) the weekday sweep skipped: between two stored days
    whose prev_close does not match the earlier day's close for most shares, the days in between to try."""
    days = days if days is not None else stored_days("bhav")
    loader = loader or (lambda d: load_day("bhav", d)["rows"])
    out = []
    prev_day, prev = None, None
    for d in days:
        rows = loader(d)
        if prev is not None:
            common = [s for s in rows if s in prev and rows[s][4]]
            if common:
                match = sum(1 for s in common if abs(rows[s][4] - prev[s][3]) <= 0.011) / float(len(common))
                if match < min_match and (d - prev_day).days > 1:
                    out.extend(prev_day + datetime.timedelta(days=k) for k in range(1, (d - prev_day).days))
        prev_day, prev = d, rows
    return out


def sync_actions(first, last, fetch=None, progress=None):
    """Corporate actions, one NSE API call a month (stored as returned, minus noise fields)."""
    api = fetch or net.nse().api
    y, m = first.year, first.month
    n = 0
    while (y, m) <= (last.year, last.month):
        path = os.path.join(HIST, "ca", "%04d-%02d.json" % (y, m))
        end = (datetime.date(y + (m == 12), m % 12 + 1, 1) - datetime.timedelta(days=1))
        current = end >= datetime.date.today() - datetime.timedelta(days=FRESH_DAYS)
        if not os.path.exists(path) or current:
            rows = api("corporates-corporateActions?index=equities&from_date=01-%02d-%04d&to_date=%s"
                       % (m, y, end.strftime("%d-%m-%Y")))
            keep = [{k: r.get(k) for k in ("symbol", "series", "exDate", "subject", "faceVal", "isin")}
                    for r in (rows or []) if isinstance(r, dict)]
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(keep, fh)
            os.replace(path + ".tmp", path)
            n += 1
            if progress and n % 12 == 0:
                progress("ca", n, None, end)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return n


def sync_renames(fetch=None):
    raw = (fetch or net.nse().archive)(RENAMES_URL)
    path = os.path.join(HIST, "symbolchange.csv")
    os.makedirs(HIST, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(raw)
    return path


# ---------------------------------------------------------------- corporate actions -> price factors

_MONEY = r"(?:rs|re|inr)\.?\s*([\d]+(?:\.\d+)?)"


def parse_action(subject, face_value=None):
    """One corporate-action subject -> a list of (kind, value):
    ("split", price factor) for sub-divisions and consolidations, ("bonus", factor), ("dividend", rupees a share),
    ("rights", (a, b, subscription price)), ("event", name) for demergers, capital reductions and schemes of
    arrangement (no clean factor exists), or [] when the action does not move the price (AGM, interest...)."""
    s = (subject or "").lower().replace("rs.", "rs ").replace("re.", "re ")
    out = []
    if re.search(r"split|sub-?division|consolidat", s):
        vals = [float(x) for x in re.findall(_MONEY, s)]
        if len(vals) >= 2 and vals[0] > 0 and vals[1] > 0:
            out.append(("split", vals[1] / vals[0]))
    for a, b in re.findall(r"bonus\s*(\d+)\s*:\s*(\d+)", s):
        a, b = float(a), float(b)
        if a > 0 and b > 0:
            out.append(("bonus", b / (a + b)))
    if "dividend" in s:
        total = 0.0
        for part in re.split(r"/|\band\b", s):
            if "dividend" not in part:
                continue
            m = re.search(_MONEY, part)
            if m:
                total += float(m.group(1))
                continue
            m = re.search(r"([\d]+(?:\.\d+)?)\s*%", part)
            fv = _num(str(face_value)) if face_value is not None else None
            if m and fv:
                total += float(m.group(1)) / 100.0 * fv
        if total > 0:
            out.append(("dividend", total))
    m = re.search(r"rights\s*(\d+)\s*:\s*(\d+)\s*@\s*(premium|par)?\s*(?:" + _MONEY + r")?", s)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        fv = _num(str(face_value)) if face_value is not None else None
        prem = float(m.group(4)) if m.group(4) else 0.0
        if fv is not None and a > 0 and b > 0:
            out.append(("rights", (a, b, fv + prem)))
    if re.search(r"demerger|capital reduction|reduction of capital|scheme of arrangement|amalgamation", s):
        out.append(("event", s.split("-")[0].strip()[:40]))
    return out


def load_actions():
    """{SYMBOL: {date: [(kind, value), ...]}} from data/history/ca/*.json."""
    out = {}
    base = os.path.join(HIST, "ca")
    if not os.path.isdir(base):
        return out
    for f in sorted(os.listdir(base)):
        if not f.endswith(".json"):
            continue
        with open(os.path.join(base, f), encoding="utf-8") as fh:
            rows = json.load(fh)
        for r in rows:
            try:
                ex = datetime.datetime.strptime(r.get("exDate") or "", "%d-%b-%Y").date()
            except ValueError:
                continue
            acts = parse_action(r.get("subject"), r.get("faceVal"))
            if acts:
                day = out.setdefault(r.get("symbol") or "", {}).setdefault(ex, [])
                for a in acts:
                    if a not in day:                      # NSE lists some actions twice
                        day.append(a)
    return out


def load_renames(path=None):
    """[(old, new, effective date)] from NSE's symbolchange.csv."""
    path = path or os.path.join(HIST, "symbolchange.csv")
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for r in csv.reader(fh):
            if len(r) < 4 or r[1].strip().upper() == "OLD SYMBOL":
                continue
            try:
                d = datetime.datetime.strptime(r[3].strip(), "%d-%b-%Y").date()
            except ValueError:
                continue
            out.append((r[1].strip(), r[2].strip(), d))
    return out


# ---------------------------------------------------------------- the panel

ETF_NAME = re.compile(r"(BEES|ETF|IETF|BETA|NIFTY1|GOLD1|SILVER1)$|^(LIQUID|GILT|SETF|ICICI[A-Z]*ETF|MON100|MAFANG|N100)")


def is_etf(symbol, isin=None):
    """Exchange-traded fund units (not a company's shares): ISIN 'INF...' (mutual fund units), else the name."""
    if isin:
        return isin.startswith("INF")
    return bool(ETF_NAME.search(symbol or ""))


class Series:
    """One share's sessions in the panel. day[k] is the panel day index of its k-th session (only days it traded).
    o, h, l, c are adjusted for splits, bonuses, rights and (dividends=True) dividends, so returns from them are
    total returns; raw is the close actually printed that day, value the rupees traded. mult(k) = c[k] / raw[k]
    turns any adjusted price of that session back into rupees (raw open = o[k] / mult(k))."""

    __slots__ = ("symbol", "day", "o", "h", "l", "c", "raw", "value", "series", "isin", "etf", "pos")

    def __init__(self, symbol):
        self.symbol = symbol
        self.day = array("i")
        self.o, self.h, self.l, self.c, self.raw, self.value = (array("d") for _ in range(6))
        self.series = bytearray()           # b"E", b"B" or b"Z" per session
        self.isin = None
        self.etf = False
        self.pos = None                     # panel day index -> k, built on first use

    def __len__(self):
        return len(self.c)

    def mult(self, k):
        return self.c[k] / self.raw[k] if self.raw[k] else 1.0

    def at(self, i):
        """k for panel day i, or None when the share did not trade that day."""
        if self.pos is None:
            self.pos = {d: k for k, d in enumerate(self.day)}
        return self.pos.get(i)

    def upto(self, i):
        """k of the last session on or before panel day i (None before its first session)."""
        lo, hi = 0, len(self.day)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.day[mid] <= i:
                lo = mid + 1
            else:
                hi = mid
        return lo - 1 if lo > 0 else None

    def __getstate__(self):
        return {k: getattr(self, k) for k in self.__slots__ if k != "pos"}

    def __setstate__(self, st):
        for k, v in st.items():
            setattr(self, k, v)
        self.pos = None


class Panel:
    def __init__(self, dates, series, notes):
        self.dates = dates
        self.index = {d: i for i, d in enumerate(dates)}
        self.series = series
        self.notes = notes

    def day_index(self, d):
        """Index of the last panel day on or before date d."""
        lo, hi = 0, len(self.dates)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.dates[mid] <= d:
                lo = mid + 1
            else:
                hi = mid
        return lo - 1


SUSPECT_MOVE = 0.45       # a raw one-day change this large with no corporate action is examined (infer_unlisted)
CLEAN_RATIOS = (1 / 2., 1 / 3., 1 / 4., 1 / 5., 1 / 10., 2 / 5., 1 / 20., 1 / 6., 2., 5., 10.)
BONUS_RATIOS = (2 / 3., 3 / 4.)   # 1:2 and 1:3 bonuses (4/5 is left out: it is also a 20% lower circuit)
GAP_ACTION = 0.45         # an OPENING gap this large is not a market move: NSE bands are 2-20% and F&O shares
                          # almost never gap 45% overnight; it is a split/bonus/demerger missing from NSE's list


def _near(x, ratios, tol):
    best = min(ratios, key=lambda cr: abs(math.log(x / cr)))
    return best if abs(math.log(x / best)) <= tol else None


def infer_unlisted(prev_close, open_, close, consecutive):
    """A day with no listed corporate action: is its price change a hidden one? (kind, factor):
      ("inferred_splits", clean ratio)  open gap within 8% of a clean split ratio and the close within 25% of it;
      ("inferred_gaps", open gap)       opening gap over 45% that matches no clean ratio (the day's own move from the
                                        open stays a real return);
      ("inferred_bonus", 2/3 or 3/4)    a 25-45% opening gap within 4% of a common bonus ratio, close within 15%;
      ("suspect", None)                 a close-to-close move over 45% between consecutive sessions with an ordinary
                                        open (a real crash or spike, e.g. SATYAMCOMP 7-Jan-2009): kept as real;
      (None, None)                      nothing unusual.
    Moves across a gap of several sessions (suspension, relisting) are kept as real."""
    if not prev_close or not close or not consecutive:
        return None, None
    g = open_ / prev_close if open_ else close / prev_close
    r = close / prev_close
    if abs(math.log(g)) >= -math.log(1 - GAP_ACTION):
        cr = _near(g, CLEAN_RATIOS, 0.08)
        if cr is not None and abs(math.log(r / cr)) <= 0.25:
            return "inferred_splits", cr
        return "inferred_gaps", g
    cr = _near(g, BONUS_RATIOS, 0.04)
    if cr is not None and abs(math.log(r / cr)) <= 0.15:
        return "inferred_bonus", cr
    if abs(r - 1) > SUSPECT_MOVE:
        return "suspect", None
    return None, None
SMALL_FACTOR = 0.06       # |ln factor| below this cannot be told apart from a normal day: applied on the ex-date
SPLIT_SEARCH_DAYS = 30    # a suspended share's first session after the ex-date may come weeks later


def _resolve_renames(renames):
    final = {}
    for old, new, d in sorted(renames, key=lambda r: r[2]):
        final[old] = new

    def chase(s):
        seen = set()
        while s in final and s not in seen:
            seen.add(s)
            s = final[s]
        return s
    return {old: chase(old) for old in final}


def _first_session(s, days, ex, max_days):
    """k of the share's first session on or after ex, within max_days calendar days."""
    i0 = bisect.bisect_left(days, ex)
    k = bisect.bisect_left(s.day, i0)
    if k >= len(s.day):
        return None
    return k if (days[s.day[k]] - ex).days <= max_days else None


def match_split(closes, k, val, taken=()):
    """Which session (k-3..k+3, nearest first) shows the price change a split/bonus factor `val` predicts.
    Returns (k_used, how) or (None, why). The raw close ratio must be within max(6%, 35% of |ln val|) of val
    in log terms; the closest match wins. Factors too small to see (|ln val| < SMALL_FACTOR) go on the
    ex-date session itself."""
    if abs(math.log(val)) < SMALL_FACTOR:
        return (k, "small") if 0 < k < len(closes) and k not in taken else (None, "no session")
    tol = max(0.06, 0.35 * abs(math.log(val)))
    best = None
    for off in (0, 1, -1, 2, -2, 3, -3):
        kk = k + off
        if kk < 1 or kk >= len(closes) or kk in taken or not closes[kk - 1] or not closes[kk]:
            continue
        err = abs(math.log(closes[kk] / closes[kk - 1] / val))
        if err <= tol and (best is None or err < best[0] - 1e-12):
            best = (err, kk)
    if best is None:
        return None, "prices do not show it"
    return best[1], "confirmed"


def panel(first=None, last=None, dividends=True, keep=None, loader=None, days=None, actions=None, renames=None,
          min_value=0.0, isins=None, series_codes=None):
    """Build the adjusted daily panel (one pass over the stored days, compact arrays).

    Each corporate action becomes a factor applied to every price BEFORE the session it takes effect:
      split / bonus   used only when the raw close ratio near the ex-date confirms it (match_split); otherwise
                      dropped and noted. NSE's ex-dates are sometimes a session off; the nearest match is used.
      dividend        factor 1 - D / previous raw close, on the first session on or after the ex-date.
      rights          factor TERP / previous close when the rights price is below it.
      demerger etc.   ("event") that session's adjusted return is set to zero (the value that moved to the new
                      share cannot be priced from this file) and noted.
    A session with no listed action goes through infer_unlisted(): NSE's corporate-action list misses many actions
    before about 2010, and an opening gap of 45% or more cannot be a normal market move, so it is treated as a
    hidden split/bonus/demerger; an ordinary open followed by a huge close is a real crash and is kept (noted).
    keep(symbol) -> bool limits the shares; min_value drops shares that never traded Rs min_value in a day.
    series_codes maps the file's series/group to the stored code (default NSE: EQ 69, BE 66, BZ 90)."""
    days = days if days is not None else stored_days("bhav")
    days = [d for d in days if (first is None or d >= first) and (last is None or d <= last)]
    loader = loader or (lambda d: load_day("bhav", d))
    actions = actions if actions is not None else load_actions()
    rename = _resolve_renames(renames if renames is not None else load_renames())
    out = {}
    isin_seen = {}
    code = series_codes or {"EQ": 69, "BE": 66, "BZ": 90}
    for i, d in enumerate(days):
        doc = loader(d)
        rows = doc["rows"] if isinstance(doc, dict) and "rows" in doc else doc
        isin = doc.get("isin", {}) if isinstance(doc, dict) and "rows" in doc else {}
        for sym0, row in rows.items():
            sym = rename.get(sym0, sym0)
            if keep and not keep(sym):
                continue
            s = out.get(sym)
            if s is None:
                s = out[sym] = Series(sym)
            elif s.day and s.day[-1] == i:          # old and new symbol both printed that day: keep the first
                continue
            s.day.append(i)
            s.o.append(row[0])
            s.h.append(row[1])
            s.l.append(row[2])
            s.c.append(row[3])
            s.raw.append(row[3])
            s.value.append(row[6])
            s.series.append(code.get(row[7], 69))
            if sym0 in isin:
                isin_seen[sym] = isin[sym0]
    notes = {"splits_used": 0, "splits_small": 0, "splits_dropped": [], "events": [], "inferred_splits": [],
             "inferred_gaps": [], "inferred_bonus": [], "dividends": 0, "dividends_skipped": 0, "rights": 0,
             "suspect_moves": []}
    for sym in list(out):
        s = out[sym]
        if min_value and max(s.value) < min_value:
            del out[sym]
            continue
        s.isin = (isins or {}).get(sym) or isin_seen.get(sym)
        s.etf = is_etf(sym, s.isin)
        n = len(s.c)
        factor_on = {}
        for ex, lst in sorted(actions.get(sym, {}).items()):
            sb = [(kind, val) for kind, val in lst if kind in ("split", "bonus")]
            if len(sb) > 1:                   # a split and a bonus on the same day (BAJFINANCE 2016: 1/5 x 1/2)
                k = _first_session(s, days, ex, SPLIT_SEARCH_DAYS)
                both = 1.0
                for _, val in sb:
                    both *= val
                if k:
                    kk, how = match_split(s.raw, k, both, taken=factor_on)
                    if kk is not None:
                        factor_on[kk] = factor_on.get(kk, 1.0) * both
                        notes["splits_small" if how == "small" else "splits_used"] += len(sb)
                        lst = [a for a in lst if a[0] not in ("split", "bonus")]
            for kind, val in lst:
                if kind in ("split", "bonus"):
                    k = _first_session(s, days, ex, SPLIT_SEARCH_DAYS)
                    if k is None or k == 0:
                        continue
                    kk, how = match_split(s.raw, k, val, taken=factor_on)
                    if kk is None:
                        notes["splits_dropped"].append("%s %s %s %.4f (%s)" % (sym, ex, kind, val, how))
                        continue
                    factor_on[kk] = factor_on.get(kk, 1.0) * val
                    notes["splits_small" if how == "small" else "splits_used"] += 1
                    continue
                k = _first_session(s, days, ex, 5)
                if k is None or k == 0:
                    continue
                prev_raw = s.raw[k - 1]
                if kind == "dividend" and dividends and prev_raw:
                    f = 1.0 - val / prev_raw
                    if 0.5 < f < 1.0:
                        factor_on[k] = factor_on.get(k, 1.0) * f
                        notes["dividends"] += 1
                    else:
                        notes["dividends_skipped"] += 1
                elif kind == "rights" and prev_raw:
                    a, b, price = val
                    if price < prev_raw:
                        terp = (b * prev_raw + a * price) / (a + b)
                        factor_on[k] = factor_on.get(k, 1.0) * terp / prev_raw
                        notes["rights"] += 1
                elif kind == "event" and prev_raw and s.raw[k]:
                    factor_on[k] = s.raw[k] / prev_raw            # that session's adjusted return becomes zero
                    notes["events"].append("%s %s %s" % (sym, ex, val))
        for k in range(1, n):
            if k in factor_on:
                continue
            kind, f = infer_unlisted(s.raw[k - 1], s.o[k], s.raw[k], s.day[k] - s.day[k - 1] == 1)
            if kind in ("inferred_splits", "inferred_gaps", "inferred_bonus"):
                factor_on[k] = f
                notes[kind].append("%s %s %.3f (open %.3f, close %.3f of previous close)" % (
                    sym, days[s.day[k]], f, s.o[k] / s.raw[k - 1], s.raw[k] / s.raw[k - 1]))
            elif kind == "suspect":
                notes["suspect_moves"].append("%s %s %+.0f%% (open %+.0f%%)" % (
                    sym, days[s.day[k]], (s.raw[k] / s.raw[k - 1] - 1) * 100, (s.o[k] / s.raw[k - 1] - 1) * 100))
        if factor_on:
            cum = 1.0
            mult = [1.0] * n
            for k in range(n - 1, -1, -1):
                mult[k] = cum
                if k in factor_on:
                    cum *= factor_on[k]
            for k in range(n):
                m = mult[k]
                if m != 1.0:
                    s.o[k] *= m
                    s.h[k] *= m
                    s.l[k] *= m
                    s.c[k] *= m
    return Panel(days, out, notes)


FAIR_OPEN_FROM = datetime.date(2012, 2, 22)


def fair_opens(p, symbol="NIFTYBEES", index="Nifty 50"):
    """{session date: fair adjusted open} for an index ETF: its previous close moved by the index's own overnight
    change (NSE index closing files, 2012-02-22 onward). NIFTYBEES's bhavcopy open is unreliable in recent years
    (average gap from the previous close 2020 +1.71%, 2021 +3.02%, 2022 +1.14%; about +0.1% before 2019; EXP-11b /
    EXP-14b), while its closes are sound."""
    s = p.series.get(symbol)
    if s is None:
        return {}
    idx = {}
    for d in stored_days("index"):
        n = (load_day("index", d).get("rows") or {}).get(index)
        if n and n[0] and n[3]:
            idx[d] = (float(n[0]), float(n[3]))
    days = sorted(idx)
    prev_of = {days[i]: days[i - 1] for i in range(1, len(days))}
    out = {}
    for k in range(1, len(s)):
        d = p.dates[s.day[k]]
        if d >= FAIR_OPEN_FROM and d in idx and d in prev_of:
            out[d] = s.c[k - 1] * idx[d][0] / idx[prev_of[d]][1]
    return out


def panel_cached(first=None, dividends=True, refresh=False):
    """panel() for every stored day from `first`, cached in data/history/panel.pickle and rebuilt when the stored
    days, corporate actions or renames change (the cache key lists them)."""
    import hashlib
    import pickle
    days = [d for d in stored_days("bhav") if first is None or d >= first]
    h = hashlib.sha256()
    h.update(("%s|%s|%d|%s|%s|v4" % (first, dividends, len(days), days[0] if days else "", days[-1] if days else ""))
             .encode())
    for sub in ("ca", ):
        base = os.path.join(HIST, sub)
        if os.path.isdir(base):
            for f in sorted(os.listdir(base)):
                st = os.stat(os.path.join(base, f))
                h.update(("%s%d%d" % (f, st.st_size, int(st.st_mtime))).encode())
    rp = os.path.join(HIST, "symbolchange.csv")
    if os.path.exists(rp):
        h.update(str(os.path.getsize(rp)).encode())
    key = h.hexdigest()[:16]
    path = os.path.join(HIST, "panel.pickle")
    if not refresh and os.path.exists(path):
        try:
            with open(path, "rb") as fh:
                k, p = pickle.load(fh)
            if k == key:
                return p
        except Exception:
            pass
    p = panel(first=first, dividends=dividends, days=days)
    with open(path + ".tmp", "wb") as fh:
        pickle.dump((key, p), fh, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(path + ".tmp", path)
    return p


# ---------------------------------------------------------------- NSE + BSE

BSE_PREFIX = "BSE:"
BSE_ETF_NAME = re.compile(r"ETF|BEES|\bGOLD (BEES|ETF)|LIQUID|GILT")
MATCH_GRID = 10           # sample the panel every 10th session when matching a BSE share to an NSE share
MATCH_PRICE = 0.01        # a sampled day matches when the two raw closes are within 1%
MATCH_VERIFY = 0.02       # verification: within 2% on at least 80% of the sessions both traded
MIN_SESSIONS = 252        # a BSE share with fewer sessions can never enter a Strategy Lab universe


def match_bse(nse, bse, names=None, grid=MATCH_GRID, min_sessions=MIN_SESSIONS):
    """Which BSE shares are the same company as an NSE share. A dual-listed company keeps its NSE prices (deeper
    liquidity and NSE's corporate actions); only the BSE sessions BEFORE its first NSE session are kept, and only
    when they alone have min_sessions. Matching: (1) the same ISIN (BSE files carry ISINs from Dec 2016, NSE's
    from about 2011); (2) otherwise the prices: on sampled sessions an NSE share's raw close within 1% of the BSE
    close, confirmed when the closes agree within 2% on >= 80% of all sessions both traded (>= 20 of them).
    Returns {code: (how, nse symbol or None, k_cut)}; how is "isin", "price", "bse_only", "etf" or "short";
    k_cut = number of the BSE share's sessions to keep (None: keep all)."""
    names = names if names is not None else {}
    by_isin = {}
    for sym, s in nse.series.items():
        if s.isin:
            by_isin.setdefault(s.isin, sym)
    grid_days = set(range(0, len(nse.dates), grid))
    on_day = {}                                   # grid day -> sorted [(raw close, symbol)]
    for sym, s in nse.series.items():
        for k, i in enumerate(s.day):
            if i in grid_days:
                on_day.setdefault(i, []).append((s.raw[k], sym))
    for v in on_day.values():
        v.sort()
    traded = {i: set(sym for _, sym in v) for i, v in on_day.items()}

    def first_session(sym):
        return nse.series[sym].day[0]

    out = {}
    for code, s in bse.series.items():
        book = names.get(code) or [None, None, None, None]
        isin = s.isin or book[3]
        if (isin and isin.startswith("INF")) or (book[0] and BSE_ETF_NAME.search(book[0].upper())):
            out[code] = ("etf", None, 0)
            continue
        if len(s) < min_sessions:
            out[code] = ("short", None, 0)
            continue
        sym = by_isin.get(isin) if isin else None
        how = "isin" if sym else None
        if sym is None:
            votes = {}
            sampled = []
            for k, i in enumerate(s.day):
                if i not in grid_days or i not in on_day:
                    continue
                sampled.append(i)
                px = s.raw[k]
                lst = on_day[i]
                j = bisect.bisect_left(lst, (px * (1 - MATCH_PRICE), ""))
                while j < len(lst) and lst[j][0] <= px * (1 + MATCH_PRICE):
                    votes[lst[j][1]] = votes.get(lst[j][1], 0) + 1
                    j += 1
            if votes:
                best = max(votes, key=lambda x: votes[x])
                n = sum(1 for i in sampled if best in traded[i])      # samples on which that share traded
                if votes[best] >= max(3, 0.6 * n):
                    ns = nse.series[best]
                    both = agree = 0
                    for k, i in enumerate(s.day):
                        kk = ns.at(i)
                        if kk is None:
                            continue
                        both += 1
                        agree += abs(math.log(s.raw[k] / ns.raw[kk])) <= MATCH_VERIFY
                    ns.pos = None                     # free the lookup built for this check
                    if both >= 20 and agree >= 0.8 * both:
                        sym, how = best, "price"
        if sym is None:
            out[code] = ("bse_only", None, None)
            continue
        k_cut = bisect.bisect_left(s.day, first_session(sym))
        out[code] = (how, sym, k_cut if k_cut >= min_sessions else 0)
    return out


def _truncate(s, n, symbol):
    t = Series(symbol)
    t.day = s.day[:n]
    t.o, t.h, t.l, t.c, t.raw, t.value = s.o[:n], s.h[:n], s.l[:n], s.c[:n], s.raw[:n], s.value[:n]
    t.series = s.series[:n]
    t.isin, t.etf = s.isin, False
    return t


def bse_panel(dates, loader=None):
    """BSE shares on the NSE panel's dates (so day indices line up). No corporate-action feed is reachable for BSE
    (its API answers 403): only the opening-gap inference of panel() adjusts splits/bonuses, and dividends are
    missing, so BSE-only total returns are understated a little."""
    have = set(stored_days("bse"))
    loader = loader or (lambda d: load_day("bse", d) if d in have else {"rows": {}, "isin": {}})
    return panel(days=list(dates), loader=loader, actions={}, renames=[], series_codes=BSE_GROUP_CODE)


def merge_bse(nse, bse, matches):
    """The NSE panel plus every BSE-only share (and the pre-NSE years of dual-listed ones) as "BSE:<code>"."""
    counts = {}
    for code, (how, sym, k_cut) in matches.items():
        counts[how] = counts.get(how, 0) + 1
        s = bse.series.get(code)
        if s is None:
            continue
        if how == "bse_only":
            t = _truncate(s, len(s), BSE_PREFIX + code)
        elif how in ("isin", "price") and k_cut:
            t = _truncate(s, k_cut, BSE_PREFIX + code)
            counts["pre_nse_kept"] = counts.get("pre_nse_kept", 0) + 1
        else:
            continue
        nse.series[t.symbol] = t
    for k in ("inferred_splits", "inferred_gaps", "inferred_bonus", "suspect_moves"):
        nse.notes["bse_" + k] = bse.notes.get(k, [])
    nse.notes["bse_matches"] = counts
    return nse


def panel_nse_bse(first=None, refresh=False, progress=None):
    """panel_cached() for NSE plus the BSE-only shares, cached in data/history/panel-nse-bse.pickle (rebuilt when
    the NSE cache key or the stored BSE days change)."""
    import hashlib
    import pickle
    bdays = stored_days("bse")
    if not bdays:
        raise NDTError("no BSE history stored yet: python3 tools/history.py sync --only bse")
    nse = panel_cached(first=first, refresh=refresh)
    h = hashlib.sha256(("%s|%d|%s|%s|%d|bse-v1" % (first, len(bdays), bdays[0], bdays[-1], len(nse.dates)))
                       .encode())
    key = h.hexdigest()[:16]
    path = os.path.join(HIST, "panel-nse-bse.pickle")
    if not refresh and os.path.exists(path):
        try:
            with open(path, "rb") as fh:
                k, p = pickle.load(fh)
            if k == key:
                return p
        except Exception:
            pass
    if progress:
        progress("building the BSE panel (%d sessions)" % len(bdays))
    bse = bse_panel(nse.dates)
    matches = match_bse(nse, bse, load_bse_names())
    p = merge_bse(nse, bse, matches)
    with open(path + ".tmp", "wb") as fh:
        pickle.dump((key, p), fh, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(path + ".tmp", path)
    return p
