"""NSE's daily security list and surveillance lists: can a stock be day traded TODAY?

Sources (public, fetched once a day, cached in data/cache/):
  sec_list.csv  https://nsearchives.nseindia.com/content/equities/sec_list.csv
                every security NSE lists today: Symbol, Series, Security Name, Band
                (price band %: 2, 5, 10, 20, 40 or "No Band"), Remarks ("GSM STAGE - 0").
                Its series overrides data/universe.json: a stock moved from EQ to BE
                (trade-for-trade) overnight shows here first. A symbol can have more
                than one row (ELECTCAST: EQ and W1); it is day-tradable if one is EQ.
  reportASM     https://www.nseindia.com/api/reportASM
                {"longterm": {"data": [...]}, "shortterm": {"data": [...]}}; a row has
                symbol, asmSurvIndicator ("Stage I"), survCode, survDesc, asmTime ("23-Oct-2026")
  reportGSM     https://www.nseindia.com/api/reportGSM
                [{symbol, gsmStage, survCode, survDesc, gsmTime ("23-Oct-2026 08:07:02")}]
                gsmStage is a code ("LXII"); survDesc says the stage in words.
Checked 2026-10-24 from Utkarsh's Mac: 2,716 EQ rows, 139 long-term + 56 short-term ASM
rows, 77 GSM rows.

Rules the tools apply:
  not series EQ in today's sec_list  blocked (BE/BZ trade-for-trade, SM/ST SME: no intraday)
  on the GSM list                    blocked
  on an ASM list                     flagged; config "asm_policy": "warn" (default) or "block"
  a list not fetched today, or dated before today: a warning naming the dates
  a list that could not be read      a warning: that check was not done
  estimate_circuits(): circuit limits from the sec_list Band and the previous close,
  labelled "estimated", for check.py when there are no Upstox quotes
Brokers restrict intraday trading in surveillance stocks in their own ways; these
lists are NSE's, so a PASS here does not promise the broker allows the trade.
"""

import csv
import datetime
import io
import os

from . import net
from .clock import now_ist
from .util import D, NDTError, cache_path, read_json, to_tick, write_json

SEC_LIST_URL = "https://nsearchives.nseindia.com/content/equities/sec_list.csv"
ASM_PATH = "reportASM"
GSM_PATH = "reportGSM"
FILES = {"sec_list": cache_path("nse-sec-list.json"), "asm": cache_path("nse-asm.json"),
         "gsm": cache_path("nse-gsm.json")}
LABELS = {"sec_list": "NSE security list (sec_list.csv)", "asm": "NSE ASM list", "gsm": "NSE GSM list"}
ASM_LISTS = {"longterm": "long-term", "shortterm": "short-term"}
POLICIES = ("warn", "block")
SERIES_WORDS = {
    "BE": "trade-for-trade (BE): delivery only, no intraday",
    "BZ": "trade-for-trade (BZ, non-compliant company): delivery only, no intraday",
    "SM": "SME platform (SM): traded in lots, most brokers allow no intraday",
    "ST": "SME platform (ST): traded in lots, most brokers allow no intraday",
}

_lists = None


def _stamp():
    return now_ist().strftime("%Y-%m-%d %H:%M:%S")


def _fetch(name):
    if name == "sec_list":
        return net.nse().archive(SEC_LIST_URL).decode("utf-8", "replace")
    if name == "asm":
        return net.nse().api(ASM_PATH, referer="https://www.nseindia.com/reports/asm")
    return net.nse().api(GSM_PATH, referer="https://www.nseindia.com/reports/gsm")


def _refresh(name):
    """The cached wrapper for one list, fetched again unless it was fetched today (IST).
    -> (wrapper or None, error text or None)."""
    path = FILES[name]
    old = read_json(path, LABELS[name], required=False)
    fresh = bool(old and str(old.get("fetched_ist", ""))[:10] == now_ist().date().isoformat())
    if fresh or os.environ.get("NDT_OFFLINE"):
        return old, None
    try:
        payload = _fetch(name)
    except NDTError as e:
        return old, "%s could not be refreshed (%s)" % (LABELS[name], e)
    doc = {"source": SEC_LIST_URL if name == "sec_list" else "https://www.nseindia.com/api/" + (
        ASM_PATH if name == "asm" else GSM_PATH), "fetched_ist": _stamp(), "content": payload}
    try:
        write_json(path, doc, indent=None)
    except OSError:
        pass
    return doc, None


def _date(text):
    """'23-Oct-2026' or '23-Oct-2026 08:07:02' -> date, else None."""
    try:
        return datetime.datetime.strptime(str(text).strip()[:11], "%d-%b-%Y").date()
    except (TypeError, ValueError):
        return None


def parse_sec_list(text):
    """sec_list.csv text -> {SYMBOL: {"series": [..], "band": band of the EQ row (else the first),
    "remarks": [..]}}."""
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        sym = r.get("Symbol", "").upper()
        if not sym:
            continue
        e = out.setdefault(sym, {"series": [], "band": None, "remarks": []})
        ser = r.get("Series", "")
        e["series"].append(ser)
        if ser == "EQ" or e["band"] is None:
            e["band"] = r.get("Band") or None
        rem = r.get("Remarks", "")
        if rem and rem != "-" and rem not in e["remarks"]:
            e["remarks"].append(rem)
    return out


def parse_asm(doc):
    """reportASM JSON -> ({SYMBOL: [{"list", "stage", "code", "desc", "date"}]}, latest date)."""
    out, latest = {}, None
    for key, words in ASM_LISTS.items():
        for x in ((doc or {}).get(key) or {}).get("data") or []:
            sym = str(x.get("symbol") or "").strip().upper()
            if not sym:
                continue
            d = _date(x.get("asmTime"))
            latest = d if (d and (latest is None or d > latest)) else latest
            out.setdefault(sym, []).append({"list": words, "stage": x.get("asmSurvIndicator"),
                                            "code": x.get("survCode"), "desc": x.get("survDesc"),
                                            "date": d.isoformat() if d else None})
    return out, latest


def parse_gsm(doc):
    """reportGSM JSON -> ({SYMBOL: {"stage", "code", "desc", "date"}}, latest date)."""
    out, latest = {}, None
    for x in doc if isinstance(doc, list) else []:
        sym = str(x.get("symbol") or "").strip().upper()
        if not sym:
            continue
        d = _date(x.get("gsmTime"))
        latest = d if (d and (latest is None or d > latest)) else latest
        out[sym] = {"stage": x.get("gsmStage"), "code": x.get("survCode"), "desc": x.get("survDesc"),
                    "date": d.isoformat() if d else None}
    return out, latest


def from_wrappers(sec=None, asm=None, gsm=None, errors=()):
    """Parsed lists from the cache wrappers {"fetched_ist", "content"} (any can be None)."""
    lists = {"sec": None, "asm": None, "gsm": None, "meta": {}, "errors": list(errors)}
    for name, w in (("sec_list", sec), ("asm", asm), ("gsm", gsm)):
        if not w or w.get("content") is None:
            continue
        try:
            if name == "sec_list":
                lists["sec"], dated = parse_sec_list(w["content"]), None
            elif name == "asm":
                lists["asm"], dated = parse_asm(w["content"])
            else:
                lists["gsm"], dated = parse_gsm(w["content"])
        except (ValueError, TypeError, AttributeError, csv.Error) as e:
            lists["errors"].append("%s is unreadable (%s)" % (LABELS[name], e))
            continue
        lists["meta"][name] = {"fetched_ist": w.get("fetched_ist"), "dated": dated.isoformat() if dated else None}
    return lists


def from_files(sec_path=None, asm_path=None, gsm_path=None, fetched_ist=None):
    """Lists from saved raw files (tests and offline runs): sec_list.csv, reportASM and reportGSM JSON."""
    import json
    w = {}
    if sec_path:
        with open(sec_path, encoding="utf-8", errors="replace") as fh:
            w["sec"] = {"fetched_ist": fetched_ist, "content": fh.read()}
    for k, p in (("asm", asm_path), ("gsm", gsm_path)):
        if p:
            with open(p, encoding="utf-8") as fh:
                w[k] = {"fetched_ist": fetched_ist, "content": json.load(fh)}
    return from_wrappers(w.get("sec"), w.get("asm"), w.get("gsm"))


def load():
    """Today's lists (cached in this process; each file fetched again unless fetched today)."""
    global _lists
    if _lists is not None:
        return _lists
    got, errors = {}, []
    for name in FILES:
        w, err = _refresh(name)
        got[name] = w
        if err:
            errors.append(err)
    _lists = from_wrappers(got["sec_list"], got["asm"], got["gsm"], errors)
    return _lists


def freshness_warnings(lists, today):
    """One warning per list that is missing, was not fetched today, or is dated before today."""
    out = list(lists.get("errors") or [])
    for name, key in (("sec_list", "sec"), ("asm", "asm"), ("gsm", "gsm")):
        if lists.get(key) is None:
            out.append("%s not available: %s not checked" % (
                LABELS[name], {"sec_list": "today's series", "asm": "ASM status", "gsm": "GSM status"}[name]))
            continue
        m = lists["meta"].get(name) or {}
        off = []
        fetched = str(m.get("fetched_ist") or "")[:10]
        if fetched != today.isoformat():
            off.append("fetched %s" % (fetched or "at an unknown time"))
        if m.get("dated") and m["dated"] != today.isoformat():
            off.append("dated %s" % m["dated"])
        if off:
            out.append("%s is not from today (%s): %s" % (LABELS[name], today.isoformat(), ", ".join(off)))
    return out


def asm_policy(cfg):
    p = str((cfg or {}).get("asm_policy") or "warn").lower()
    if p not in POLICIES:
        raise NDTError("config asm_policy must be \"warn\" or \"block\", not %r" % (cfg or {}).get("asm_policy"))
    return p


def asm_text(entries):
    return "; ".join("%s ASM %s" % (e["list"], e.get("stage") or "") for e in entries).strip()


def status(sym, lists, policy="warn"):
    """Facts and verdict parts for one symbol: {series, band, asm, gsm, blocks[], flags[]}.
    blocks: reasons it must not be day traded; flags: what to show next to it."""
    sym = str(sym).upper()
    sec, asm, gsm = lists.get("sec"), lists.get("asm"), lists.get("gsm")
    row = (sec or {}).get(sym)
    st = {"symbol": sym, "series": row["series"] if row else None, "band": row["band"] if row else None,
          "asm": (asm or {}).get(sym), "gsm": (gsm or {}).get(sym), "blocks": [], "flags": []}
    if sec is not None:
        if row is None:
            st["blocks"].append("series: %s is not in today's NSE security list (sec_list.csv)" % sym)
        elif "EQ" not in row["series"]:
            ser = row["series"][0]
            st["blocks"].append("series: %s is in series %s today (NSE sec_list.csv): %s" % (
                sym, "/".join(row["series"]), SERIES_WORDS.get(ser, "not series EQ, so no intraday")))
    if st["gsm"]:
        g = st["gsm"]
        st["blocks"].append("surveillance: %s is on NSE's GSM list (%s)" % (sym, g.get("desc") or g.get("code") or
                                                                            "stage %s" % g.get("stage")))
    if st["asm"]:
        text = "surveillance: %s is on NSE's %s list" % (sym, asm_text(st["asm"]))
        if policy == "block":
            st["blocks"].append(text + " (asm_policy: block)")
        else:
            st["flags"].append(text + ": brokers often restrict intraday in ASM stocks")
    return st


def estimate_circuits(prev_close, band, tick):
    """ESTIMATED circuit limits from today's price band (sec_list Band, %) and the previous
    close, on the tick: the upper rounded down, the lower rounded up, so the estimate never
    gives more room than the band does. NSE's own rounding can differ by a tick, so check.py
    treats a price within a tick of an estimate as a warning. None for "No Band" (F&O stocks:
    NSE uses dynamic bands, nothing is computed) or a missing band or previous close.
    Upstox quotes carry the exchange's real limits; those replace this estimate."""
    try:
        b = float(band)
        pc = float(prev_close)
    except (TypeError, ValueError):
        return None
    if b <= 0 or pc <= 0 or not tick:
        return None
    up = to_tick(D(pc) * (1 + D(b) / 100), tick, "down")
    lo = to_tick(D(pc) * (1 - D(b) / 100), tick, "up")
    return {"upper": up, "lower": lo, "band_pct": b, "prev_close": round(pc, 2), "source": "estimated"}


def series_block(sym):
    """The series reason if today's sec_list says sym is not in EQ, else None (no list: None)."""
    lists = load()
    if lists.get("sec") is None:
        return None
    for b in status(sym, lists)["blocks"]:
        if b.startswith("series:"):
            return b[len("series: "):]
    return None
