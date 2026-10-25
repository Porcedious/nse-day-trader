"""GDELT DOC 2.0 news search (free, no key): timestamped headlines from news sites worldwide, used as dated proof
for market moves and as the current-affairs feed (HANDOFF 10.5).

    articles(query, start, end, max_records=75) -> [{time (UTC "YYYY-MM-DD HH:MM"), domain, title, url, language,
                                                     country}]

Endpoint: https://api.gdeltproject.org/api/v2/doc/doc?query=...&mode=artlist&format=json&startdatetime=...
&enddatetime=...&maxrecords=... (checked from the Mac 2026-10-25: Indian outlets, Hindi and English, dates back to at
least 2020; HTTP 429 when asked faster than one request every 5 seconds, and still at 6 s, so ndt/net.py paces it at
10 s). GDELT
lists what it SAW (seendate, UTC), not what is true: a headline is evidence of what was reported, and every use
names the outlet and time. Results are cached in data/cache/gdelt/ (a past window never changes).
"""

import datetime
import hashlib
import json
import os
import urllib.parse

from . import net
from .util import NDTError, cache_path

URL = "https://api.gdeltproject.org/api/v2/doc/doc"
MARKET_QUERY = '(Sensex OR Nifty OR "stock market" OR "Dalal Street") sourcecountry:IN sourcelang:english'


def _stamp(d):
    return d.strftime("%Y%m%d%H%M%S")


def articles(query, start, end, max_records=75, fetch=None):
    """Articles matching `query` seen between `start` and `end` (datetimes, UTC)."""
    params = {"query": query, "mode": "artlist", "format": "json", "maxrecords": str(max_records),
              "startdatetime": _stamp(start), "enddatetime": _stamp(end), "sort": "hybridrel"}
    url = URL + "?" + urllib.parse.urlencode(params)
    key = hashlib.sha256(url.encode()).hexdigest()[:24]
    path = cache_path("gdelt", key + ".json")
    if os.path.exists(path) and end < datetime.datetime.utcnow() - datetime.timedelta(days=1):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    try:
        raw = (fetch or (lambda u: net.get(u, {"User-Agent": net.UA}, retries=3, backoff=20.0)))(url)
    except net.HTTPError as e:
        raise NDTError("GDELT: %s" % e)
    text = raw.decode("utf-8", "replace").strip()
    if not text.startswith("{"):
        raise NDTError("GDELT answered something that is not JSON: %s" % text[:120])
    out = []
    for a in json.loads(text).get("articles", []):
        try:
            t = datetime.datetime.strptime(a.get("seendate", ""), "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%d %H:%M")
        except ValueError:
            t = None
        out.append({"time": t, "domain": a.get("domain"), "title": (a.get("title") or "").strip(),
                    "url": a.get("url"), "language": a.get("language"), "country": a.get("sourcecountry")})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh)
    return out


def market_day(day, fetch=None, max_records=75):
    """Indian market headlines seen on an IST trading day (03:30 to 18:30 UTC covers the pre-open to the evening
    wraps)."""
    start = datetime.datetime(day.year, day.month, day.day, 0, 30)
    end = datetime.datetime(day.year, day.month, day.day, 18, 30)
    return articles(MARKET_QUERY, start, end, max_records, fetch)
