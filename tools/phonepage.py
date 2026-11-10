#!/usr/bin/env python3
"""Phone page (nse-phonepage): one read-only page from the cloud's committed results, hosted free on Cloudflare Pages.

    python3 tools/phonepage.py       # write site/index.html (only when something other than the time changed)

Reads only committed files: cloud/newsmood/latest.json (should I invest today?), cloud/hourly.json and
cloud/holdings.json (your holdings check), the latest sealed forecast in forward/ with forward/learning.json,
cloud/under100/today.json and cloud/allprices/today.json (the lists), cloud/events.json (results due).
The page is plain HTML (no scripts, no outside links but the news sources), dark or light with the phone.
Cloudflare Pages serves the site/ folder; functions/_middleware.js asks for the username and password set in the
Pages project (SITE_USER, SITE_PASSWORD) and refuses everyone while they are not set. Not advice; nothing here
places an order.
"""

import datetime
import glob
import hashlib
import html
import json
import os

import _boot  # noqa: F401
from ndt.clock import now_ist
from ndt.util import DISCLAIMER, ROOT, inr, read_json

SITE = os.path.join(ROOT, "site")
PAGE = os.path.join(SITE, "index.html")
CLOUD = os.path.join(ROOT, "cloud")
FORWARD = os.path.join(ROOT, "forward")
STAMP = "<!--stamp-->"

CSS = """
:root { --bg:#f6f7f9; --panel:#fff; --ink:#16181d; --muted:#5d6573; --line:#e3e6eb; --good:#0f7b3f; --bad:#b42318;
        --warn:#9a6700; --chip:#eef1f5; }
@media (prefers-color-scheme: dark) { :root { --bg:#0f1115; --panel:#171a21; --ink:#e8eaee; --muted:#9aa3b2;
        --line:#2a2f39; --good:#4ade80; --bad:#f87171; --warn:#fbbf24; --chip:#222733; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.45 -apple-system, system-ui, Segoe UI, Roboto, sans-serif; }
header { position:sticky; top:0; background:var(--panel); border-bottom:1px solid var(--line); padding:10px 16px; z-index:2; }
header b { font-size:16px; } nav { display:flex; gap:14px; overflow-x:auto; margin-top:6px; font-size:14px; }
nav a { color:var(--muted); text-decoration:none; white-space:nowrap; }
main { max-width:760px; margin:0 auto; padding:12px 16px 40px; }
section { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:14px 16px; margin:12px 0; }
h2 { font-size:17px; margin:0 0 8px; } h3 { font-size:14px; margin:12px 0 4px; color:var(--muted); }
.muted { color:var(--muted); } .small { font-size:13px; } .good { color:var(--good); } .bad { color:var(--bad); }
.warn { color:var(--warn); }
.verdict { display:inline-block; padding:2px 12px; border-radius:8px; background:var(--chip); font-size:20px; font-weight:700; }
.pill { display:inline-block; padding:1px 8px; border-radius:999px; background:var(--chip); font-size:12px; margin:2px 2px 0 0; }
ul { padding-left:18px; margin:6px 0; } li { margin:4px 0; }
.row { padding:8px 0; border-top:1px solid var(--line); } .row:first-of-type { border-top:0; }
.row b { font-size:15px; } a { color:inherit; }
details { border-top:1px solid var(--line); padding:8px 0; } summary { cursor:pointer; }
table { width:100%; border-collapse:collapse; font-size:13px; } td, th { padding:5px 4px; border-top:1px solid var(--line); text-align:left; }
th { color:var(--muted); font-weight:600; }
"""


def e(x):
    return html.escape("" if x is None else str(x))


def rs(x):
    """Rupees for the phone page: the rupee sign and Indian grouping."""
    return inr(x).replace("Rs ", "₹")


def pct(x, d=0):
    return "-" if x is None else ("%." + str(d) + "f%%") % (100 * x)


def _load(*parts):
    return read_json(os.path.join(ROOT, *parts), parts[-1], required=False)


def invest(nm):
    if not nm:
        return "<section id='today'><h2>Should I invest today?</h2><p class='muted'>No check yet today.</p></section>"
    col = {"WAIT": "bad", "CAUTION": "warn", "OK TO CONSIDER": "good"}.get(nm.get("verdict"), "")
    g = (nm.get("mood") or {}).get("gdelt") or {}
    r = (nm.get("mood") or {}).get("rss") or {}
    items = ["<li><b>Market trend (tested):</b> %s</li>" % e((nm.get("trend") or {}).get("detail"))]
    if g.get("tone") is not None:
        items.append("<li><b>News mood:</b> yesterday's Indian market news %s of the past year (GDELT).</li>" % (
            "was <b class='bad'>among the worst fifth</b>" if g.get("bad_news_day") else
            "was better than %s" % pct(g.get("percentile_250d"))))
    if r.get("count"):
        themes = ", ".join("%s (%d)" % (e(k.replace("_", " ")), v) for k, v in list(r.get("themes", {}).items())[:4])
        items.append("<li><b>This morning:</b> %d headlines, %d good-sounding, %d bad-sounding%s.</li>" % (
            r["count"], r.get("good", 0), r.get("bad", 0), "; about " + themes if themes else ""))
    cues = " ".join("<span class='pill %s'>%s %+.1f%%</span>" % ("good" if c["pct"] >= 0 else "bad", e(c["name"]), c["pct"])
                    for c in nm.get("global", []) if c.get("pct") is not None)
    if cues:
        items.append("<li><b>Overnight:</b> %s</li>" % cues)
    if nm.get("results_today"):
        items.append("<li class='bad'><b>Results today:</b> %s</li>" % e(", ".join(nm["results_today"])))
    if nm.get("errors"):
        items.append("<li class='small muted'>Not read this time: %s</li>" % e("; ".join(
            x.split(":")[0] for x in nm["errors"])))
    heads = "".join("<li><span class='muted small'>%s %s</span> %s</li>" % (
        e((h.get("time") or "")[11:]), e(h.get("source")), "<a href='%s' rel='noopener noreferrer'>%s</a>" % (
            e(h["link"]), e(h["title"])) if h.get("link") else e(h["title"])) for h in (r.get("headlines") or [])[:5])
    return ("<section id='today'><h2>Should I invest today? <span class='verdict %s'>%s</span></h2>"
            "<p><b>%s</b></p><ul>%s</ul>%s<p class='small muted'>Checked %s IST. %s</p></section>" % (
                col, e(nm.get("verdict")), e(nm.get("why")), "".join(items),
                "<h3>Headlines</h3><ul>%s</ul>" % heads if heads else "", e(nm.get("checked_ist")), e(nm.get("note"))))


def holdings(plan, hold):
    open_ = [h for h in (hold or {}).get("holdings", []) if h.get("status") == "open"]
    if not open_:
        return ("<section id='holdings'><h2>Your holdings</h2><p class='muted'>No holdings recorded. Import your "
                "Upstox report in the Mac dashboard's My portfolio tab.</p></section>")
    rows = "".join("<li>%s %s x %s, bought %s</li>" % (e(h["symbol"]), e(h["qty"]), inr(h["buy_price"]), e(h["buy_date"]))
                   for h in open_)
    items = "".join("<li class='%s'><b>%s: %s.</b> %s</li>" % ("bad" if x["priority"] == 1 else "", e(x["symbol"]),
                                                               e(x["action"]), e(x["why"]))
                    for x in (plan or {}).get("items", []))
    return ("<section id='holdings'><h2>Your holdings</h2><p><b>%s</b></p><ul>%s</ul><h3>What you hold</h3><ul>%s</ul>"
            "<p class='small muted'>Checked %s IST.</p></section>" % (
                e((plan or {}).get("headline") or "No check yet."), items, rows, e((plan or {}).get("checked_at"))))


def forecasts(doc, learning, events):
    if not doc:
        return ""
    ev = (events or {}).get("by_symbol") or {}
    today = doc["day"]
    rows = []
    for p in doc["predictions"]:
        due = [x for x in ev.get(p["symbol"], []) if x["date"] == today and x["results"]]
        rows.append("<div class='row'><b>%s</b> %s <span class='muted small'>(%+.1f%% since 09:15)</span>%s<br>"
                    "<span class='small'>%s chance above now at 15:15 · likely %s to %s%s</span></div>" % (
                        e(p["symbol"]), inr(p["price"]), 100 * p["move_so_far"],
                        " <span class='pill bad'>results today</span>" if due else "", pct(p["p"]["history"]),
                        inr(p["band50"][0]), inr(p["band50"][1]),
                        " · ₹5,000 makes money after charges in %s of past days" % pct(p["p_profit"])
                        if p.get("p_profit") is not None else ""))
    s = learning or {}
    score = ""
    if s.get("forecasts"):
        m = s["models"]
        score = ("<p class='small'><b>Track record (%d of 20 test days):</b> score %.3f / %.3f (0.250 is a coin flip; "
                 "lower is better); %s of closing prices landed inside the 90%% range.</p>" % (
                     s["days"], m["history"]["brier"], m["same_morning"]["brier"], pct(s["bands"]["in90"])))
    return ("<section id='forecasts'><h2>Live forecasts <span class='muted small'>sealed %s IST</span></h2>%s%s"
            "<p class='small muted'>A test (EXP-18), not tips: so far no better than a coin flip.</p></section>" % (
                e(doc["made_ist"][11:16]), score, "".join(rows)))


def pick_list(doc, title, anchor):
    if not doc or not doc.get("picks"):
        return ""
    rows = []
    for n, r in enumerate(doc["picks"][:10], 1):
        warn = [w for w in r.get("plain_risks", []) if "NSE event calendar" in w]
        news = (r.get("news") or [{}])[0]
        rows.append("<div class='row'><b>%d. %s</b> %s%s<br><span class='small'>%s</span><br>"
                    "<span class='small muted'>%s · exit idea below %s</span>%s</div>" % (
                        n, e(r["symbol"]), inr(r["close"]),
                        " <span class='pill bad'>%s</span>" % e(warn[0].split(" (")[0]) if warn else "",
                        e((r.get("plain_why") or [""])[0]),
                        "%d shares ≈ %s" % (r["shares"], inr(r["shares"] * r["close"], 0)) if r.get("shares") else
                        "1 share costs more than your slot", inr(r.get("stop")),
                        "<br><span class='small'>News: %s</span>" % (
                            "<a href='%s' rel='noopener noreferrer'>%s</a>" % (e(news["link"]), e(news["title"]))
                            if news.get("link") else e(news["title"])) if news.get("title") else ""))
    return ("<section id='%s'><h2>%s <span class='muted small'>close of %s</span></h2><p class='small muted'>Ideas to "
            "watch on paper, not buys.</p>%s</section>" % (anchor, e(title), e(doc["as_of"]), "".join(rows)))


def latest_movers():
    files = sorted(glob.glob(os.path.join(ROOT, "forward-movers", "2*", "[0-9][0-9][0-9][0-9].json")))
    if not files:
        return None
    with open(files[-1], encoding="utf-8") as fh:
        return json.load(fh)


def movers_list(doc, live=None, record=None):
    """EXP-22: the shares likely to move most in the next session, rebuilt every evening; with EXP-22b's latest
    live forecast for each (price now -> expected 15:15 price) once the market is open."""
    if not doc or not doc.get("picks"):
        return ""
    fc = {}
    if live and live.get("movers_as_of") == doc.get("as_of"):
        fc = {p["symbol"]: p for p in live.get("predictions", [])}
    rows = []
    for n, r in enumerate(doc["picks"][:10], 1):
        f = fc.get(r["symbol"])
        rows.append(
            "<div class='row'><b>%d. %s</b> %s%s<br><span class='small muted'>Usually moves %.1f%% in a day · last "
            "session's trading %.1f× normal · its range %.1f× normal</span></div>" % (
                n, e(r["symbol"]), inr(f["price"] if f else r["close"]),
                "<br><span class='small'>At %s: expects %s by 15:15 (likely %s–%s) · %s chance higher · %s chance "
                "of a profit after charges</span>" % (
                    e(f["price_time"]), inr(f["median"]), inr(f["band90"][0]), inr(f["band90"][1]),
                    pct(f["p"]["history"]), pct(f["p_profit"])) if f else "",
                r["usual_range_pct"], r["relative_volume"], r["range_expansion"]))
    rec = ""
    if record and record.get("days"):
        m = (record.get("models") or {}).get("history") or {}
        rec = " Live record on this list (EXP-22b): day %s of 20, score %.3f against the coin's 0.250." % (
            record["days"], m.get("brier") or 0)
    return ("<section id='movers'><h2>Likely to move most <span class='muted small'>after the close of %s</span></h2>"
            "<p class='small muted'>Changes every day. It says how MUCH a share may move, not which way. Not buys.</p>"
            "%s<p class='small muted'>%s%s</p></section>" % (e(doc["as_of"]), "".join(rows),
                                                             e(doc.get("record", "")), e(rec)))


def week(learning, max_days=10):
    """Each graded day: what it predicted at the first run against where prices were at 15:15 (newest first)."""
    import cloud as CL
    out = []
    for d in (learning or {}).get("days_log", [])[:max_days]:
        fva = CL.forecast_vs_actual(_load("forward", d["day"], "grade.json"))
        if not fva:
            continue
        calls = [x for x in fva if x["call"]]
        rows = "".join(
            "<div class='row'><b>%s</b> %s → <b class='%s'>%s</b> (%+.1f%%)<br><span class='small'>Predicted %s "
            "(likely %s–%s) · %s chance higher · %s</span></div>" % (
                e(x["symbol"]), rs(x["price"]), "good" if x["move"] > 0 else "bad" if x["move"] < 0 else "",
                rs(x["end"]), 100 * x["move"], rs(x["median"]), rs(x["band50"][0]), rs(x["band50"][1]),
                pct(x["chance"]), "no call" if not x["call"] else "said %s: %s" % (
                    x["call"], "<span class='good'>right</span>" if x["right"] else "<span class='bad'>wrong</span>"))
            for x in fva)
        when = datetime.date.fromisoformat(d["day"]).strftime("%a %d %b")
        out.append("<details><summary><b>%s</b> · calls right %d of %d · %d of %d inside the 90%% range</summary>"
                   "<p class='small muted'>Price at %s → price at 15:15.</p>%s</details>" % (
                       e(when), sum(1 for x in calls if x["right"]), len(calls), sum(1 for x in fva if x["in90"]),
                       len(fva), e(fva[0]["made"]), rows))
    if not out:
        return ""
    return ("<section id='week'><h2>Each day: predicted vs actual</h2><p class='small muted'>The first run of each day "
            "(about 09:20): the price then, the predicted 15:15 price with its likely range, the chance of ending "
            "higher, and where it really was at 15:15. A call is made at 55%% or more (up) or 45%% or less (down). "
            "Tap a day to open it.</p>%s</section>" % "".join(out))


def days(learning):
    rows = []
    for d in (learning or {}).get("days_log", []):
        u = ((d.get("open_run") or {}).get("by_group") or {}).get("under")
        rows.append("<tr><td>%s</td><td>%s</td><td>%.3f</td><td>%s</td><td>%s</td></tr>" % (
            e(d["day"][5:]), pct(d.get("share_up")), d["brier"]["history"], pct(d.get("in90")),
            "%d/%d %s" % (u["wins"], u["n"], inr(u["net"], 0, sign=True)) if u else "-"))
    if not rows:
        return ""
    return ("<section id='days'><h2>Day by day</h2><table><tr><th>Day</th><th>Ended higher</th><th>Score</th>"
            "<th>In 90%%</th><th>Under-list buys</th></tr>%s</table><p class='small muted'>Score: 0.250 is a coin flip; "
            "lower is better. Under-list buys: bought at the first run, sold at 15:15, after charges (paper).</p>"
            "</section>" % "".join(rows))


def kronos_card(s):
    """A short Kronos line with a link to its chart page (site/kronos.html, tools/kronospage.py)."""
    if not s or not s.get("days"):
        line = "Kronos (a pre-trained candlestick model) forecasts the same shares every market hour; graded after 15:20."
    else:
        k = (s.get("models") or {}).get("kronos") or {}
        line = ("%d of 20 test days: Kronos score %s (coin 0.250, lower is better); %s of 15:15 prices inside its 90%% "
                "range." % (s["days"], "%.3f" % k["brier"] if k.get("brier") is not None else "-",
                            pct((s.get("inside_90") or {}).get("kronos"))))
    return ("<section id='kronos'><h2>Kronos</h2><p class='small'>%s</p><p><a href='kronos.html'><b>Open the Kronos "
            "charts →</b></a></p></section>" % e(line))


def render(now=None):
    now = now or now_ist()
    nm = _load("cloud", "newsmood", "latest.json") or _load("data", "newsmood", "today.json")   # Mac preview
    learning = _load("forward", "learning.json")
    files = sorted(glob.glob(os.path.join(FORWARD, "2*", "[0-9][0-9][0-9][0-9].json")))
    doc = None
    if files:
        with open(files[-1], encoding="utf-8") as fh:
            doc = json.load(fh)
    body = "".join([invest(nm), holdings(_load("cloud", "hourly.json"), _load("cloud", "holdings.json")),
                    forecasts(doc, learning, _load("cloud", "events.json")),
                    kronos_card(_load("forward-kronos", "learning.json")),
                    movers_list(_load("cloud", "movers", "today.json"), latest_movers(),
                                _load("forward-movers", "learning.json")),
                    pick_list(_load("cloud", "under100", "today.json"), "Under ₹150", "under"),
                    pick_list(_load("cloud", "allprices", "today.json"), "All prices", "all"), days(learning),
                    week(learning)])
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            "content='width=device-width, initial-scale=1'><meta name='robots' content='noindex, nofollow'>"
            "<title>NSE research</title><style>%s</style></head><body><header><b>NSE research</b> "
            "<span class='muted small'>%supdated %s IST%s</span><nav><a href='#today'>Today</a>"
            "<a href='#holdings'>Holdings</a><a href='#forecasts'>Forecasts</a><a href='kronos.html'>Kronos</a><a href='#movers'>Movers</a><a href='#under'>Under ₹150</a>"
            "<a href='#all'>All prices</a><a href='#days'>Days</a><a href='#week'>Each day</a></nav></header><main>%s<p class='small muted'>"
            "Built from the cloud runs (GitHub). %s Nothing here places an order.</p></main></body></html>\n" % (
                CSS, STAMP, now.strftime("%d %b %H:%M"), STAMP, body, e(DISCLAIMER)))


def _content_key(page):
    """The page without its time stamp: a rebuild that changes only the time is not worth a Cloudflare build."""
    a = page.find(STAMP)
    b = page.find(STAMP, a + 1)
    return hashlib.sha256((page[:a] + page[b:] if a >= 0 and b > a else page).encode()).hexdigest()


def build(now=None):
    """Write site/index.html when its content changed. -> the path, or None when nothing changed."""
    page = render(now)
    if os.path.exists(PAGE):
        with open(PAGE, encoding="utf-8") as fh:
            if _content_key(fh.read()) == _content_key(page):
                return None
    os.makedirs(SITE, exist_ok=True)
    with open(PAGE, "w", encoding="utf-8") as fh:
        fh.write(page)
    return PAGE


def main():
    path = build()
    print("wrote %s" % os.path.relpath(path, ROOT) if path else "site/index.html unchanged")
    return 0


if __name__ == "__main__":
    _boot.run(main)
