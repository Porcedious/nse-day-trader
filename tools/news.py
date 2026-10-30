#!/usr/bin/env python3
"""News Monitor (nse-news): what is new on the stocks you watch, and what moves them.

    python3 tools/news.py                          # watchlist + plan + holdings
    python3 tools/news.py --symbols RELIANCE TCS --hours 24
    python3 tools/news.py --all --json             # include items already shown

Sources, newest first, in IST, each item shown once:
  NSE corporate announcements   the company's own filings to the exchange (results,
                                board meetings, acquisitions, resignations, credit
                                ratings, orders from regulators...): the official record
  Upstox news (with a token)    headlines for each stock, last 7 days
  Google News (no token needed) headlines from Indian publishers for the company name
  Publisher RSS (no token)      ET Markets, Business Standard, LiveMint and Moneycontrol market
                                feeds: a headline counts for a stock only when it names it
  NSE event calendar            board meetings coming up (results, dividends, fund
                                raising): a result inside your trade can gap the price
  Price move                    the change from the previous close (Upstox live or
                                Yahoo delayed); MOVING at 3% or more

Rules: headlines are leads, not facts; a filing beats a headline; never act on a
headline alone. Items marked ! are filings that often move a price.
"""

import argparse
import datetime
import email.utils
import hashlib
import json
import os
import re
import urllib.parse
import xml.etree.ElementTree as ET

import _boot  # noqa: F401
from ndt import net, quotes, upstox
from ndt.clock import ist_of_ts, now_ist, parse_now
from ndt.instruments import equity_list, lookup, universe
from ndt.util import NDTError, data_path, read_json, state_path, write_json

STATE = state_path("news.json")
OUT = data_path("news.json")
KEEP_DAYS = 30
MOVE_PCT = 3.0
IMPORTANT = re.compile(r"Financial Result|Outcome of Board Meeting|Acquisition|Amalgamation|Scheme of Arrangement|"
                       r"Resignation|Change in (Director|Management|Auditor)|Credit Rating|Buyback|Bonus|Split|"
                       r"Insolvency|Default|Fraud|Action\(s\)|Pledge|Delisting|Fund Raising|Allotment of Securities|"
                       r"Disclosure under SEBI Takeover|Change in Key Managerial|Statement of deviation|Clarification",
                       re.I)
KEYWORDS = [
    ("results", r"\bresults?\b|\bQ[1-4]\b|\bprofit\b|\brevenue\b|\bEBITDA\b|\bmargins?\b|\bearnings\b|\bguidance\b"),
    ("analyst", r"\bupgrades?\b|\bdowngrades?\b|target price|\bbuy rating\b|\bsell rating\b|\boutperform\b|\bunderperform\b|brokerage"),
    ("corporate action", r"\bdividend\b|\bbonus\b|\bsplit\b|\bbuyback\b|\brights issue\b|\bQIP\b|\bOFS\b|\brecord date\b"),
    ("deal", r"\bacqui(?:re|res|red|sition)\b|\bmerger\b|\bdemerger\b|\bstake\b|\btakeover\b|\border win\b|\bbags?\b.*\border\b|\bcontract\b"),
    ("block/bulk", r"\bblock deal\b|\bbulk deal\b|\bpromoter\b.*\b(sell|buy|offload|pledge)|\bpledge\b"),
    ("people", r"\bCEO\b|\bMD\b|\bCFO\b|\bresign|\bsteps down\b|\bappoint"),
    ("regulatory", r"\bSEBI\b|\bRBI\b|\bCCI\b|\bNCLT\b|\bincome tax\b|\bGST\b.*\bnotice\b|\bshow[- ]cause\b|\bpenalty\b|\braid\b|\bprobe\b"),
    ("risk", r"\bdefault\b|\bdowngrade\b|\bfraud\b|\binsolvency\b|\bASM\b|\bGSM\b|\bcircuit\b|\bsurveillance\b|\bdelist"),
    ("IPO", r"\bIPO\b|\blisting\b|\bGMP\b|\bsubscri"),
    ("macro", r"\bFII\b|\bFPI\b|\bDII\b|\bNifty\b|\bSensex\b|\brupee\b|\binflation\b|\brepo rate\b|\bbudget\b|\bcrude\b|\btariffs?\b"),
]


def watch_list(a):
    if a.symbols:
        return [s.upper() for s in a.symbols]
    out = []
    for h in (read_json(data_path("watchlist.json"), "watchlist", required=False) or {}).get("hits", [])[:a.max]:
        out.append(h["symbol"].upper())
    p = read_json(data_path("plan.json"), "plan", required=False) or {}
    if p.get("symbol"):
        out.append(p["symbol"].upper())
    for pos in (read_json(data_path("portfolio.json"), "portfolio", required=False) or {}).get("positions", []):
        out.append(str(pos.get("symbol")).upper())
    out = list(dict.fromkeys(s for s in out if s))
    if not out:
        raise NDTError("nothing to watch: give --symbols, or run nse-scanner first")
    return out


def short_name(name, sym):
    # "of India" stays: "State Bank of India", not "State Bank of" (which matches State Bank of Vietnam)
    n = re.sub(r"\b(Limited|Ltd\.?|LTD|Pvt|Private|(?<!of )India|\(India\)|Industries|Services|Company|Co\.?)\b", "",
               name or "", flags=re.I)
    n = re.sub(r"[^A-Za-z0-9& ]+", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    return n if len(n) >= 3 else sym


def nse_announcements(sym, days):
    to = now_ist().date()
    fr = to - datetime.timedelta(days=days)
    path = "corporate-announcements?index=equities&symbol=%s&from_date=%s&to_date=%s" % (
        urllib.parse.quote(sym), fr.strftime("%d-%m-%Y"), to.strftime("%d-%m-%Y"))
    data = net.nse().api(path, "https://www.nseindia.com/companies-listing/corporate-filings-announcements")
    out = []
    for x in data if isinstance(data, list) else []:
        try:
            t = datetime.datetime.strptime(x.get("sort_date") or "", "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        desc = x.get("desc") or ""
        text = re.sub(r"\s+", " ", x.get("attchmntText") or "").strip()
        out.append({"id": "nse:%s" % (x.get("seq_id") or x.get("dt")), "source": "NSE filing", "kind": "filing",
                    "symbol": sym, "title": "%s: %s" % (desc, text[:300]) if text else desc, "category": desc,
                    "link": x.get("attchmntFile"), "time": t, "important": bool(IMPORTANT.search(desc + " " + text))})
    return out


TICKER_WORDS = {"IPO", "FPO", "OFS", "QIP", "NCD", "GMP", "AGM", "EGM", "ESOP", "NFO", "ETF", "SME", "PSU", "MNC",
                "NSE", "BSE", "SEBI", "RBI", "NCLT", "CCI", "US", "UK", "UAE", "EU", "AI", "EV", "IT", "PAT", "EBITDA",
                "YOY", "QOQ", "CEO", "CFO", "MD", "GST", "FDI", "FII", "DII", "PLI", "UPI"}
PAREN = re.compile(r"\(([^()]{1,30})\)")
# a foreign company sharing the name: a USD price, a calendar quarter ("Q3 2026"; Indian results say Q2 FY27), "Inc"
STRONG_WORDS = r"(?:share price|NSE|BSE|Sensex|Nifty|Q[1-4](?:FY\d\d)?|FY\d\d|IPO|dividend|results?|earnings|profit|target price)"
VERBISH_WORDS = r"(?:shares?|stocks?|revenue)"      # "shares" is also a verb ("City Council shares updates")


def near_market_word(title, short, full):
    """A one-word name used as a COMPANY: the full name ("Gillette India"); or an unambiguous market word (IPO, NSE,
    results, Q2, dividend...) within three words of it ("Reliance Jio Platforms IPO"); or shares/stock/revenue within
    two ("Reliance shares", "shares of Bata"). "Gillette City Council shares updates" does not count."""
    if full and " " in full and re.search(r"\b%s\b" % re.escape(full), title, re.I):
        return True
    n = re.escape(short)
    for words, gap in ((STRONG_WORDS, 2), (VERBISH_WORDS, 1)):
        between = r"(?:\w+\W+){0,%d}" % gap
        if re.search(r"\b%s\b\W+%s%s\b|\b%s\W+(?:of\W+)?%s%s\b" % (n, between, words, words, between, n), title, re.I):
            return True
    return False


FOREIGN = re.compile(r"\bUSD\s?\d|\d\s?USD\b|\bQ[1-4] 20\d\d\b|\bInc\b|\bNYSE\b|\bNasdaq\b|\bFactSet\b")


def initials(name):
    """'Reliance Industries Limited' -> {'RIL', 'RI'}; 'State Bank of India' -> {'SBI'}: the short forms
    headlines use. Only 3+ letters count as an alias."""
    words = [w for w in re.findall(r"[A-Za-z]+", name or "") if w.lower() not in ("of", "and", "the")]
    out = set()
    if len(words) >= 2:
        full = "".join(w[0] for w in words).upper()
        out.add(full)
        if words[-1].lower() in ("limited", "ltd"):
            out.add(full[:-1])
    return {x for x in out if len(x) >= 3}


def other_listing(title, sym, aliases=()):
    """The parenthetical in a headline that names ANOTHER listing, or None:
    (ASX:RWC), (NYSE:X), (RIGD.IL), (TATASTEEL.NS), (RS), (RTNPOWER). (NSE:TCS), (TCS), (RIL), (IPO), (Q2 FY27) pass."""
    for m in PAREN.finditer(title or ""):
        inner = m.group(1).strip()
        if " " in inner.replace(": ", ":") or inner != inner.upper() or not re.search(r"[A-Z]", inner):
            continue
        exch, _, tick = inner.replace(" ", "").rpartition(":")
        base = re.sub(r"\.[A-Z]{1,3}$", "", tick)
        if exch and exch not in ("NSE", "BSE"):
            return inner
        if base == sym or base in aliases or base in TICKER_WORDS or re.match(r"^(FY|Q[1-4]|H[12])\d*$", base):
            continue
        return inner
    return None


def headline_filter(sym, name, universe_names):
    """-> keep(title) for Google headlines: it must name this company (short name, symbol or initials) and must
    not be about another listing (a foreign ticker, or another NSE company with a longer name that contains this
    one: 'Reliance Power' under RELIANCE)."""
    short = short_name(name, sym)
    aliases = initials(name)
    words = [re.compile(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(w), 0 if w.isupper() else re.I)
             for w in [short, sym] + sorted(aliases)]
    if sym in TICKER_WORDS or short.upper() in TICKER_WORDS:
        # BSE Ltd: "BSE" alone is in every market headline ("BSE Sensex", "NSE/BSE"); ask for the company
        words = [re.compile(r"(?<![A-Za-z0-9/])%s(?:'s)? (?:Ltd|Limited|share|shares|stock|stocks)\b" % re.escape(sym))]
    rivals = sorted({n for n in universe_names if n != short and n.lower().startswith(short.lower() + " ")})
    full = re.sub(r"\s+", " ", re.sub(r"\b(Limited|Ltd\.?)\b", "", name or "", flags=re.I)).strip()

    single = " " not in short           # one-word names ("Gillette", "Bata", "Reliance") are also places, people, things
    # the ticker in capitals counts as naming the company; when the ticker is just the name in capitals, only when the
    # words next to it are not capitals too ("FILTH IS ETERNAL's van was stolen" is a band, not ETERNAL)
    sym_rx = re.compile(r"\b%s\b" % re.escape(sym))
    name_is_ticker = sym.lower() == short.lower()

    def ticker_named(title):
        for m in sym_rx.finditer(title):
            near = re.findall(r"[A-Za-z]{2,}", title[:m.start()])[-1:] + re.findall(r"[A-Za-z]{2,}", title[m.end():])[:1]
            if not name_is_ticker or not any(w.isupper() for w in near):
                return True
        return False

    def keep(title):
        if not any(w.search(title) for w in words):
            return False, "does not name %s" % sym
        if single and not near_market_word(title, short, full) and not ticker_named(title):
            # one-word names are also towns, colleges, museums and people ("Gillette", "Bata")
            return False, "names %s but not as a listed company" % short
        o = other_listing(title, sym, aliases)
        if o:
            return False, "about another listing (%s)" % o
        f = FOREIGN.search(title)
        if f:
            return False, "looks like a foreign company (%s)" % f.group(0)
        hit = next((r for r in rivals if re.search(r"(?<![A-Za-z])%s(?![A-Za-z])" % re.escape(r), title, re.I)), None)
        if hit and not (full and full.lower() in title.lower()) and not re.search(r"\b%s\b" % re.escape(sym), title):
            return False, "about %s" % hit
        return True, ""
    return keep


def recent_for(symbols, hours=72, now=None):
    """({SYMBOL: [items, newest first]}, [errors]) from NSE filings, Google News (kept only when the headline names
    the company: headline_filter) and, with an Upstox token, Upstox news; tagged, deduplicated and archived in
    data/news/archive/ (the dated record a later headline test needs)."""
    now = now or now_ist()
    rows, errors = {}, []
    for s in symbols:
        try:
            rows[s] = lookup(s, need_intraday=False)
        except NDTError as e:
            errors.append(str(e))
    try:
        names = {short_name(e.get("name"), e.get("symbol")) for e in (equity_list() or {}).values()}
        names |= {short_name(r.get("name"), k) for k, r in universe().items()}
    except NDTError:
        names = set()
    items, days = [], max(1, (hours + 23) // 24)
    for s, r in rows.items():
        try:
            items += nse_announcements(s, days)
        except NDTError as e:
            errors.append("NSE filings for %s: %s" % (s, e))
        try:
            items += google_news(s, r.get("name"), hours, headline_filter(s, r.get("name"), names))
        except NDTError as e:
            errors.append("Google News for %s: %s" % (s, e))
    if upstox.has_token() and rows:
        try:
            items += upstox_news({r["key"]: s for s, r in rows.items()})
        except NDTError as e:
            errors.append("Upstox news: %s" % e)
    cutoff = now - datetime.timedelta(hours=hours)
    items = [it for it in dedupe(tag(items)) if it.get("time") and it["time"] >= cutoff]
    archive(items, now)
    out = {}
    for it in sorted(items, key=lambda x: x["time"], reverse=True):
        out.setdefault(it["symbol"], []).append(it)
    return out, errors


FEEDS = (("ET Markets", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
         ("Business Standard", "https://www.business-standard.com/rss/markets-106.rss"),
         ("LiveMint", "https://www.livemint.com/rss/markets"),
         ("Moneycontrol", "https://www.moneycontrol.com/rss/marketreports.xml"))


def parse_rss(raw, publisher):
    """RSS bytes -> [{source, kind, title, link, time, summary}] (a feed that is not XML raises)."""
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise NDTError("%s RSS is not valid XML: %s" % (publisher, e))
    out = []
    for it in root.iter("item"):
        title = re.sub(r"\s+", " ", it.findtext("title") or "").strip()
        if not title:
            continue
        try:
            t = ist_of_ts(email.utils.parsedate_to_datetime(it.findtext("pubDate") or "").timestamp())
        except (TypeError, ValueError):
            t = None
        summary = re.sub(r"<[^>]+>", " ", it.findtext("description") or "")
        out.append({"source": publisher, "kind": "headline", "title": title, "link": (it.findtext("link") or "").strip(),
                    "time": t, "summary": re.sub(r"\s+", " ", summary).strip()[:300], "important": False})
    return out


def publisher_feeds():
    """Every publisher feed once per run. -> (items, errors)."""
    items, errors = [], []
    for publisher, url in FEEDS:
        try:
            items += parse_rss(net.get(url, {"User-Agent": net.YAHOO_UA,
                                             "Accept": "application/rss+xml, application/xml"}), publisher)
        except NDTError as e:
            errors.append("%s RSS: %s" % (publisher, e))
    return items, errors


def google_news(sym, name, hours, keep=None, dropped=None):
    q = '"%s" (share OR stock OR shares) when:%dd' % (short_name(name, sym), max(1, (hours + 23) // 24))
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    raw = net.get(url, {"Accept": "application/rss+xml, application/xml"})
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise NDTError("Google News RSS for %s is not valid XML: %s" % (sym, e))
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src = (it.findtext("source") or "").strip()
        if src and title.endswith(" - " + src):
            title = title[:-len(src) - 3]
        if keep:
            ok, why = keep(title)
            if not ok:
                if dropped is not None:
                    dropped.append((sym, title, why))
                continue
        try:
            d = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "")
            t = ist_of_ts(d.timestamp())
        except (TypeError, ValueError):
            t = None
        out.append({"id": "gn:" + (it.findtext("guid") or it.findtext("link") or title), "source": src or "Google News",
                    "kind": "headline", "symbol": sym, "title": title, "link": it.findtext("link"), "time": t,
                    "important": False})
    return out


def upstox_news(keys_to_sym):
    out = []
    got = upstox.news(list(keys_to_sym))
    for k, items in got.items():
        sym = keys_to_sym.get(k) or keys_to_sym.get(k.replace(":", "|"))
        for x in items:
            t = ist_of_ts(int(x["published_time"]) // 1000) if x.get("published_time") else None
            out.append({"id": "up:" + (x.get("article_link") or x.get("heading") or ""), "source": "Upstox news",
                        "kind": "headline", "symbol": sym, "title": x.get("heading") or "", "summary": x.get("summary"),
                        "link": x.get("article_link"), "time": t, "important": False})
    return out


def upcoming_events(syms, days=10):
    """Results and board meetings today .. `days` ahead (ndt/events.py: the ranged NSE call, which includes today)."""
    from ndt import events as EV
    cal = EV.calendar(days=max(days, 14))
    if cal.get("error"):
        raise NDTError(cal["error"])
    today = now_ist().date()
    out = []
    for sym in syms:
        for e in EV.due(cal, sym, today, days):
            out.append({"symbol": str(sym).upper(), "date": e["date"], "purpose": e["purpose"], "detail": e["detail"]})
    return sorted(out, key=lambda e: e["date"])


def tag(items):
    for it in items:
        hay = "%s %s" % (it["title"], it.get("summary") or "")
        it["tags"] = [label for label, rx in KEYWORDS if re.search(rx, hay, re.I)]
        if it["kind"] == "filing" and re.search(r"Financial Result|Outcome of Board", it.get("category") or "", re.I) \
                and "results" not in it["tags"]:
            it["tags"].insert(0, "results")
    return items


def dedupe(items):
    seen, out = set(), []
    for it in items:
        k2 = "%s|%s" % (re.sub(r"\W+", " ", it["title"].lower()).strip()[:90], it["symbol"])
        if it["id"] in seen or k2 in seen:
            continue
        seen.update([it["id"], k2])
        out.append(it)
    return out


POSITIVE = re.compile(r"\b(surges?|soars?|jumps?|rall(?:y|ies)|gains?|climbs?|record high|all-time high|upgrades?|"
                      r"beats?|outperforms?|bags?|wins?|order win|raises? target|target raised|buy rating|profit (?:rises|"
                      r"jumps|surges|up)|strong demand|oversubscribed|approval|approves?)\b", re.I)
NEGATIVE = re.compile(r"\b(slumps?|plunges?|crash(?:es)?|tumbles?|sinks?|falls?|drops?|slides?|record low|52-week low|"
                      r"downgrades?|misses?|underperforms?|cuts? target|target cut|sell rating|loss(?:es)? widen|probe|"
                      r"raids?|fraud|default|resigns?|resignation|penalty|ban|lower circuit|weak demand|data leak|"
                      r"cyberattack|breach)\b", re.I)


def tone(title):
    """A plain word-count label: +1 per positive market word, -1 per negative one. Not used to decide anything
    until a pre-registered test (EXPERIMENTS.md) on the archived headlines says it helps."""
    return len(POSITIVE.findall(title or "")) - len(NEGATIVE.findall(title or ""))


ARCHIVE = data_path("news", "archive")


def archive(items, now):
    """Append every item once (by id) to data/news/archive/<date>.jsonl: the record a headline test will need,
    since past headlines cannot be fetched again by date."""
    os.makedirs(ARCHIVE, exist_ok=True)
    path = os.path.join(ARCHIVE, "%s.jsonl" % now.date().isoformat())
    have = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    have.add(json.loads(line)["id"])
                except (ValueError, KeyError):
                    continue
    with open(path, "a", encoding="utf-8") as fh:
        for it in items:
            if it.get("id") in have:
                continue
            fh.write(json.dumps({"id": it.get("id"), "symbol": it.get("symbol"), "source": it.get("source"),
                                 "kind": it.get("kind"), "time": it.get("time"), "title": it.get("title"),
                                 "tags": it.get("tags"), "important": it.get("important"), "tone": tone(it.get("title")),
                                 "fetched_ist": now.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False,
                                default=lambda t: t.strftime("%Y-%m-%d %H:%M:%S") if hasattr(t, "strftime") else str(t))
                     + "\n")
            have.add(it.get("id"))


def fp(it):
    return hashlib.sha1(it["id"].encode("utf-8")).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--symbols", nargs="*")
    ap.add_argument("--hours", type=int, default=48)
    ap.add_argument("--max", type=int, default=15, help="watchlist hits to cover (default 15)")
    ap.add_argument("--all", action="store_true", help="show items already seen")
    ap.add_argument("--no-google", action="store_true")
    ap.add_argument("--no-rss", action="store_true", help="skip the publisher RSS feeds")
    ap.add_argument("--no-nse", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--now")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    now = parse_now(a.now)
    syms = watch_list(a)
    rows = {}
    errors = []
    for s in syms:
        try:
            rows[s] = lookup(s, need_intraday=False)
        except NDTError as e:
            errors.append(str(e))
    items, dropped = [], []
    days = max(1, (a.hours + 23) // 24)
    try:       # every NSE-listed company (not only the EQ universe), to spot "Reliance Infrastructure" under RELIANCE
        names = {short_name(e.get("name"), e.get("symbol")) for e in (equity_list() or {}).values()}
        names |= {short_name(r.get("name"), k) for k, r in universe().items()}
    except NDTError:
        names = set()
    for s, r in rows.items():
        if not a.no_nse:
            try:
                items += nse_announcements(s, days)
            except NDTError as e:
                errors.append("NSE filings for %s: %s" % (s, e))
        if not a.no_google:
            try:
                items += google_news(s, r.get("name"), a.hours, headline_filter(s, r.get("name"), names), dropped)
            except NDTError as e:
                errors.append("Google News for %s: %s" % (s, e))
    if not a.no_rss and rows:
        feed_items, ferr = publisher_feeds()
        errors += ferr
        for s, r in rows.items():
            keep = headline_filter(s, r.get("name"), names)
            for f in feed_items:
                if keep(f["title"])[0]:
                    items.append(dict(f, id="rss:%s|%s" % (f["link"] or f["title"], s), symbol=s))
    if upstox.has_token() and rows:
        try:
            items += upstox_news({r["key"]: s for s, r in rows.items()})
        except NDTError as e:
            errors.append("Upstox news: %s" % e)
    events = []
    if not a.no_nse:
        try:
            events = upcoming_events(set(rows))
        except NDTError as e:
            errors.append("NSE event calendar: %s" % e)
    qs, qerr = quotes.get(list(rows))
    errors += qerr
    moves = []
    for s in rows:
        q = qs.get(s)
        if q and q.get("prev_close"):
            moves.append({"symbol": s, "price": q["price"], "prev_close": q["prev_close"], "source": q["source"],
                          "pct": round(100 * (q["price"] / q["prev_close"] - 1), 2), "time": q.get("time_ist")})
    state = read_json(STATE, "news state", required=False) or {}
    seen = state.setdefault("seen", {})
    cutoff = now - datetime.timedelta(hours=a.hours)
    items = dedupe(tag(items))
    shown = []
    for it in items:
        if it["time"] is not None and (it["time"] < cutoff or it["time"] > now + datetime.timedelta(minutes=10)):
            continue
        it["new"] = fp(it) not in seen
        if it["new"] or a.all:
            shown.append(it)
    shown.sort(key=lambda i: i["time"] or now, reverse=True)
    if not a.dry_run:
        stamp = now.isoformat()
        for it in shown:
            seen.setdefault(fp(it), stamp)
        old = (now - datetime.timedelta(days=KEEP_DAYS)).isoformat()
        state["seen"] = {k: v for k, v in seen.items() if v >= old}
        write_json(STATE, state)
        doc_items = [dict(i, time=i["time"].strftime("%Y-%m-%d %H:%M") if i["time"] else None) for i in items
                     if i["time"] is None or i["time"] >= cutoff]
        write_json(OUT, {"created_at": now.strftime("%Y-%m-%d %H:%M IST"), "symbols": list(rows), "hours": a.hours,
                         "moves": moves, "events": events, "items": sorted(doc_items, key=lambda i: i["time"] or "",
                                                                           reverse=True), "errors": errors})
        archive(doc_items, now)
    if a.json:
        print(json.dumps({"moves": moves, "events": events, "items": shown, "errors": errors,
                          "left_out": [{"symbol": d[0], "title": d[1], "why": d[2]} for d in dropped]},
                         indent=2, default=str))
        return 0 if shown else 1
    for m in moves:
        print("%-12s %10.2f %+6.2f%% vs previous close %.2f  [%s%s]%s" % (
            m["symbol"], m["price"], m["pct"], m["prev_close"], m["source"],
            (" " + m["time"][11:16]) if m.get("time") else "", "  MOVING" if abs(m["pct"]) >= MOVE_PCT else ""))
    if events:
        print("")
        for e in events:
            print("UPCOMING %s %s: %s. %s" % (e["date"], e["symbol"], e["purpose"],
                                              "A result can gap the price past any stop." if "Result" in (e["purpose"] or "") else ""))
    print("")
    if not shown:
        print("Nothing new in the last %d hours." % a.hours)
    for it in shown:
        when = it["time"].strftime("%Y-%m-%d %H:%M") if it["time"] else "time unknown"
        print("%s %s IST  %-12s %-14s %s" % ("!" if it.get("important") else " ", when, it["symbol"], it["source"][:14],
                                             it["title"][:160]))
        print("      %s%s" % (("tags: " + ", ".join(it["tags"]) + "  ") if it["tags"] else "", it.get("link") or ""))
    if dropped:
        print("Left out %d Google headline(s) that did not name the company or were about another listing "
              "(--json shows them)." % len(dropped))
    for e in errors:
        print("note: %s" % e)
    print("Checked %s IST. Headlines are leads, not facts: open the filing or story before acting. Not financial advice."
          % now.strftime("%Y-%m-%d %H:%M"))
    return 0 if shown else 1


if __name__ == "__main__":
    _boot.run(main)
