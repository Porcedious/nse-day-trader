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
            if progress:
                progress(kind, i, len(todo), d)
    _save_status(st)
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
          min_value=0.0, isins=None):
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
    keep(symbol) -> bool limits the shares; min_value drops shares that never traded Rs min_value in a day."""
    days = days if days is not None else stored_days("bhav")
    days = [d for d in days if (first is None or d >= first) and (last is None or d <= last)]
    loader = loader or (lambda d: load_day("bhav", d))
    actions = actions if actions is not None else load_actions()
    rename = _resolve_renames(renames if renames is not None else load_renames())
    out = {}
    isin_seen = {}
    code = {"EQ": 69, "BE": 66, "BZ": 90}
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
