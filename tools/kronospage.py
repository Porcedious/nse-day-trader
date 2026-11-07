#!/usr/bin/env python3
"""Kronos page (nse-kronospage): how the Kronos forecasts are doing, as charts, for the free Cloudflare site.

    python3 tools/kronospage.py      # write site/kronos.html (only when something other than the time changed)

Reads only committed files: forward-kronos/learning.json, the latest sealed forecast in forward-kronos/<day>/, each
day's grade.json (the real path of every share), and research/kronos/<model>/result.json (the past-days test that
chose the model). Plain HTML and inline SVG: no scripts, no outside requests; hover any mark for its value (the
browser shows the SVG <title>). Dark or light with the phone. Measurements, not advice; nothing here places an order.
"""

import datetime
import glob
import hashlib
import html
import json
import os

import _boot  # noqa: F401
from ndt.clock import now_ist
from ndt.util import DISCLAIMER, ROOT, inr

SITE = os.path.join(ROOT, "site")
PAGE = os.path.join(SITE, "kronos.html")
FK = os.path.join(ROOT, "forward-kronos")
RESEARCH = os.path.join(ROOT, "research", "kronos")
STAMP = "<!--stamp-->"
REVIEW_DAYS = 20
MODELS = (("kronos", "Kronos", "s1"), ("history", "Same time of day", "s2"), ("same_morning", "Same morning", "s3"),
          ("coin", "Coin (50%)", "s0"))

CSS = """
:root { color-scheme:light; --bg:#f6f7f9; --panel:#fff; --ink:#16181d; --muted:#5d6573; --line:#e3e6eb;
  --grid:#eceef2; --chip:#eef1f5; --good:#0f7b3f; --bad:#b42318;
  --s1:#2a78d6; --s2:#eb6834; --s3:#1baf7a; --s0:#8a8f98; --fan1:rgba(42,120,214,.16); --fan2:rgba(42,120,214,.34); }
@media (prefers-color-scheme: dark) { :root { color-scheme:dark; --bg:#0f1115; --panel:#171a21; --ink:#e8eaee;
  --muted:#9aa3b2; --line:#2a2f39; --grid:#232833; --chip:#222733; --good:#4ade80; --bad:#f87171;
  --s1:#3987e5; --s2:#d95926; --s3:#199e70; --s0:#7d838e; --fan1:rgba(57,135,229,.20); --fan2:rgba(57,135,229,.42); } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.45 -apple-system, system-ui, Segoe UI, Roboto, sans-serif; }
header { position:sticky; top:0; background:var(--panel); border-bottom:1px solid var(--line); padding:10px 16px; z-index:2; }
header b { font-size:16px; } nav { display:flex; gap:14px; overflow-x:auto; margin-top:6px; font-size:14px; }
nav a { color:var(--muted); text-decoration:none; white-space:nowrap; }
main { max-width:860px; margin:0 auto; padding:12px 16px 40px; }
section { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:14px 16px; margin:12px 0; }
h2 { font-size:17px; margin:0 0 6px; } h3 { font-size:14px; margin:10px 0 4px; }
.muted { color:var(--muted); } .small { font-size:13px; } .good { color:var(--good); } .bad { color:var(--bad); }
.tiles { display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:10px; }
.tile { background:var(--chip); border-radius:10px; padding:10px 12px; }
.tile .v { font-size:22px; font-weight:700; } .tile .l { font-size:12px; color:var(--muted); }
.legend { display:flex; flex-wrap:wrap; gap:12px; font-size:12px; color:var(--muted); margin:4px 0; }
.key { display:inline-block; width:14px; height:3px; border-radius:2px; vertical-align:middle; margin-right:5px; }
svg { width:100%; height:auto; display:block; } svg text { fill:var(--muted); font-size:12px; }
.grid line { stroke:var(--grid); } .axis { stroke:var(--line); }
.fans { display:grid; grid-template-columns:repeat(auto-fit, minmax(240px, 1fr)); gap:10px; }
.fan { border:1px solid var(--line); border-radius:10px; padding:8px 10px; }
table { width:100%; border-collapse:collapse; font-size:13px; } td, th { padding:5px 4px; border-top:1px solid var(--line); text-align:left; }
th { color:var(--muted); font-weight:600; } details { border-top:1px solid var(--line); padding:8px 0; } summary { cursor:pointer; }
a { color:inherit; }
"""


def e(x):
    return html.escape("" if x is None else str(x))


def pct(x, d=0):
    return "-" if x is None else ("%." + str(d) + "f%%") % (100 * x)


def rs(x):
    return "-" if x is None else inr(x).replace("Rs ", "₹")


def _load(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _legend(items):
    return "<div class='legend'>%s</div>" % "".join(
        "<span><span class='key' style='background:var(--%s)%s'></span>%s</span>" % (
            c, ";height:2px;opacity:.8" if c == "s0" else "", e(n)) for n, c in items)


# ---- SVG primitives ---------------------------------------------------------------------------------------------

class Plot:
    """A plot area with one y scale (never two)."""

    def __init__(self, w, h, x0, x1, y0, y1, pad=(8, 44, 22, 8)):
        self.w, self.h, self.x0, self.x1, self.y0, self.y1 = w, h, x0, x1, y0, y1
        self.t, self.r, self.b, self.l = pad[0], pad[1], pad[2], pad[3] + 34
        self.parts = []

    def X(self, x):
        span = (self.x1 - self.x0) or 1
        return self.l + (x - self.x0) / span * (self.w - self.l - self.r)

    def Y(self, y):
        span = (self.y1 - self.y0) or 1
        return self.h - self.b - (y - self.y0) / span * (self.h - self.t - self.b)

    def grid(self, ticks, fmt):
        g = ["<g class='grid'>"]
        for v in ticks:
            y = self.Y(v)
            g.append("<line x1='%.1f' x2='%.1f' y1='%.1f' y2='%.1f'/><text x='%.1f' y='%.1f' text-anchor='end' "
                     "dominant-baseline='middle'>%s</text>" % (self.l, self.w - self.r, y, y, self.l - 6, y, e(fmt(v))))
        g.append("</g>")
        self.parts.append("".join(g))

    def xlabels(self, items):
        self.parts.append("".join("<text x='%.1f' y='%.1f' text-anchor='middle'>%s</text>" % (
            self.X(x), self.h - 6, e(t)) for x, t in items))

    def line(self, pts, color, width=2, dash=None, label=None, tip=None):
        pts = [(x, y) for x, y in pts if y is not None]
        if not pts:
            return
        d = " ".join("%s%.1f,%.1f" % ("M" if i == 0 else "L", self.X(x), self.Y(y)) for i, (x, y) in enumerate(pts))
        self.parts.append("<path d='%s' fill='none' stroke='var(--%s)' stroke-width='%s' stroke-linejoin='round' "
                          "stroke-linecap='round'%s>%s</path>" % (
                              d, color, width, " stroke-dasharray='%s'" % dash if dash else "",
                              "<title>%s</title>" % e(tip) if tip else ""))
        if label:
            x, y = pts[-1]
            self.parts.append("<text x='%.1f' y='%.1f' dominant-baseline='middle' style='fill:var(--ink)'>%s</text>"
                              % (self.X(x) + 6, self.Y(y), e(label)))

    def dots(self, pts, color, r=4, tips=None):
        for i, (x, y) in enumerate(pts):
            self.parts.append("<circle cx='%.1f' cy='%.1f' r='%s' fill='var(--%s)' stroke='var(--panel)' "
                              "stroke-width='2'><title>%s</title></circle>" % (
                                  self.X(x), self.Y(y), r, color, e(tips[i] if tips else "")))

    def band(self, xs, lo, hi, fill):
        top = " ".join("%.1f,%.1f" % (self.X(x), self.Y(y)) for x, y in zip(xs, hi))
        bot = " ".join("%.1f,%.1f" % (self.X(x), self.Y(y)) for x, y in reversed(list(zip(xs, lo))))
        self.parts.append("<polygon points='%s %s' fill='var(--%s)' stroke='none'/>" % (top, bot, fill))

    def raw(self, s):
        self.parts.append(s)

    def svg(self, label):
        return ("<svg viewBox='0 0 %d %d' role='img' aria-label='%s'><line class='axis' x1='%.1f' x2='%.1f' y1='%.1f' "
                "y2='%.1f'/>%s</svg>" % (self.w, self.h, e(label), self.l, self.w - self.r, self.h - self.b,
                                         self.h - self.b, "".join(self.parts)))


def _ticks(lo, hi, n=4):
    step = (hi - lo) / n if hi > lo else 1
    return [lo + i * step for i in range(n + 1)]


# ---- sections ---------------------------------------------------------------------------------------------------

def headline(s, latest):
    if not s or not s.get("days"):
        when = ("first forecast sealed %s IST" % latest["made_ist"][:16]) if latest else "no forecast yet"
        return ("<section id='top'><h2>Kronos, live</h2><p>Kronos forecasts every market hour beside the EXP-18 "
                "models; the first grade arrives after 15:20 IST. <span class='muted'>(%s)</span></p></section>"
                % e(when))
    k = (s["models"].get("kronos") or {})
    gain = k.get("gain_vs_coin_per_day")
    ob = (s.get("open_buys") or {}).get("kronos_said_up")
    tiles = [
        ("%d / %d" % (s["days"], REVIEW_DAYS), "trading days graded (verdict at %d)" % REVIEW_DAYS),
        ("%.4f" % k["brier"] if k.get("brier") is not None else "-", "Kronos score (coin 0.2500; lower is better)"),
        ("%+.4f" % gain if gain is not None else "-", "better than the coin per day (t %s)" % k.get("t_over_days")),
        (pct(s["inside_90"]["kronos"]), "15:15 prices inside Kronos's 90% range (aim 90%)"),
        (pct(s["inside_90"]["exp18"]), "inside EXP-18's 90% range, same rows"),
        (rs(ob["net"]) if ob else "-", "paper buys where Kronos said ≥55%% up (%s)" % (
            "%d of %d made money" % (ob["wins"], ob["n"]) if ob else "none yet")),
    ]
    verdict = (s.get("verdict") or {}).get("kronos", "")
    return ("<section id='top'><h2>Kronos, live <span class='muted small'>%s, %d paths</span></h2><div class='tiles'>%s"
            "</div><p class='small'><b>Verdict:</b> %s</p></section>" % (
                e(s["settings"]["model"].split("/")[-1]), s["settings"]["paths"],
                "".join("<div class='tile'><div class='v'>%s</div><div class='l'>%s</div></div>" % (e(v), e(l))
                        for v, l in tiles), e(verdict)))


def score_chart(s):
    daily = [d for d in (s or {}).get("daily", []) if d["brier"].get("kronos") is not None]
    if not daily:
        return ""
    n = len(daily)
    cum = {}
    for m, _, _ in MODELS:
        tot, cnt, out = 0.0, 0, []
        for i, d in enumerate(daily):
            v = d["brier"].get(m)
            if v is not None:
                tot, cnt = tot + v * d["forecasts"], cnt + d["forecasts"]
            out.append((i, tot / cnt if cnt else None))
        cum[m] = out
    vals = [y for m in cum for _, y in cum[m] if y is not None]
    lo, hi = min(vals + [0.25]) - 0.01, max(vals + [0.25]) + 0.01
    p = Plot(400, 230, 0, max(n - 1, 1), lo, hi, pad=(8, 14, 22, 8))
    p.grid(_ticks(lo, hi), lambda v: "%.3f" % v)
    step = max(1, n // 4)
    p.xlabels([(i, daily[i]["day"][5:]) for i in range(0, n, step)])
    for m, name, c in reversed(MODELS):
        pts = cum[m]
        p.line(pts, c, 2, "5 4" if m == "coin" else None, label=None)
        if m != "coin":
            p.dots([x for x in pts if x[1] is not None], c, 3,
                   ["%s %s: running score %.4f" % (name, daily[x]["day"], y) for x, y in pts if y is not None])
    return ("<section id='score'><h2>Score over the days</h2><p class='small muted'>Running Brier score of the chance "
            "of ending higher at 15:15, on the rows all models forecast. Under the dashed coin line = better than "
            "guessing. Hover a dot for its value.</p>%s%s</section>" % (
                _legend([(n, c) for _, n, c in MODELS]), p.svg("running score by day")))


def calibration_chart(s):
    cal = (s or {}).get("calibration") or {}
    if not cal.get("kronos"):
        return ""
    p = Plot(360, 260, 0, 1, 0, 1, pad=(8, 12, 30, 8))
    p.grid([0, .25, .5, .75, 1], lambda v: "%d%%" % (100 * v))
    p.xlabels([(v, "%d%%" % (100 * v)) for v in (0, .25, .5, .75, 1)])
    p.line([(0, 0), (1, 1)], "s0", 1.5, "4 4")
    for m, name, c in (("kronos", "Kronos", "s1"), ("history", "Same time of day", "s2")):
        b = cal.get(m) or []
        if b:
            pts = [(x["said"], x["came_true"]) for x in b]
            p.line(pts, c, 2)
            p.dots(pts, c, 5, ["%s said %s on average, %s came true (%d forecasts)" % (
                name, pct(x["said"]), pct(x["came_true"]), x["n"]) for x in b])
    return ("<section id='calibration'><h2>Does “x%% chance” come true x%% of the time?</h2><p class='small muted'>"
            "Across: the chance said. Up: how often the 15:15 price really ended higher. On the dashed diagonal = "
            "honest chances.</p>%s<div style='max-width:420px'>%s</div></section>" % (
                _legend([("Kronos", "s1"), ("Same time of day", "s2"), ("Perfect", "s0")]),
                p.svg("calibration")))


def ranges_chart(s):
    i50, i90 = (s or {}).get("inside_50") or {}, (s or {}).get("inside_90") or {}
    if i90.get("kronos") is None:
        return ""
    bars = [("Kronos middle half", i50.get("kronos"), .5, "s1"), ("EXP-18 middle half", i50.get("exp18"), .5, "s2"),
            ("Kronos 90% range", i90.get("kronos"), .9, "s1"), ("EXP-18 90% range", i90.get("exp18"), .9, "s2")]
    rows, y = [], 6
    for name, v, aim, c in bars:
        w = 0 if v is None else 230 * v
        rows.append("<text x='0' y='%d' dominant-baseline='middle' style='fill:var(--ink)'>%s</text>"
                    "<rect x='150' y='%d' width='%.1f' height='14' rx='4' fill='var(--%s)'><title>%s: %s of 15:15 "
                    "prices inside (aim %s)</title></rect><line x1='%.1f' x2='%.1f' y1='%d' y2='%d' "
                    "stroke='var(--ink)' stroke-width='2'/><text x='%.1f' y='%d' dominant-baseline='middle'>%s</text>"
                    % (y + 7, e(name), y, w, c, e(name), pct(v), pct(aim), 150 + 230 * aim, 150 + 230 * aim, y - 2,
                       y + 16, 150 + w + 6, y + 7, pct(v)))
        y += 28
    return ("<section id='ranges'><h2>Are the price ranges honest?</h2><p class='small muted'>Share of 15:15 prices "
            "that landed inside each range. The black tick is where it should be (50%% and 90%%).%s</p>"
            "<svg viewBox='0 0 420 %d' role='img' aria-label='range coverage' style='max-width:560px'>%s</svg></section>" % (
                " To hold 90%%, Kronos's ranges would need to be %.2f× as wide." % s["band_scale_needed"]
                if s.get("band_scale_needed") else "", y, "".join(rows)))


def _fan_svg(p, actual=None):
    fan = p.get("fan")
    if not fan:
        return ""
    so = p.get("so_far") or []
    times = [t for t, _ in so] + fan["times"]
    idx = {t: i for i, t in enumerate(times)}
    q = fan["q"]
    vals = [v for _, v in so] + q[0] + q[-1] + [p["price"]]
    if actual:
        vals += [v for v in actual["closes"] if v]
    lo, hi = min(vals), max(vals)
    padv = (hi - lo) * 0.08 or 1
    pl = Plot(300, 150, 0, max(len(times) - 1, 1), lo - padv, hi + padv, pad=(6, 18, 18, 0))
    pl.grid(_ticks(lo, hi, 2), lambda v: "%.0f" % v if v >= 100 else "%.1f" % v)
    xs = [idx[t] for t in fan["times"]]
    pl.band(xs, q[0], q[4], "fan1")
    pl.band(xs, q[1], q[3], "fan2")
    pl.line(list(zip(xs, q[2])), "s1", 1.5, "4 3", tip="Kronos middle path")
    if so:
        pl.line([(idx[t], v) for t, v in so], "s0", 2, tip="price so far")
    if actual:
        pts = [(idx[t], v) for t, v in zip(actual["times"], actual["closes"]) if t in idx and t >= fan["times"][0]]
        pl.line(pts, "s2", 2, tip="what really happened")
    marks = [(t, l) for t, l in ((times[0], times[0]), (fan["times"][0], fan["times"][0]), (times[-1], "15:15"))]
    pl.xlabels([(idx[t], l) for t, l in marks])
    return pl.svg("Kronos fan for %s" % p["symbol"])


def fans(doc, grade=None, title="Latest forecast", anchor="fans"):
    if not doc:
        return ""
    actual = (grade or {}).get("actual") or {}
    cards = []
    for p in doc["predictions"]:
        hi = p.get("day_high")
        cards.append("<div class='fan'><b>%s</b> %s <span class='small muted'>at %s</span><br><span class='small'>"
                     "%s chance higher at 15:15 · likely %s–%s%s</span>%s</div>" % (
                         e(p["symbol"]), rs(p["price"]), e(p["price_time"]), pct(p["p"]), rs(p["band50"][0]),
                         rs(p["band50"][1]), " · day high ~%s" % rs(hi[1]) if hi else "",
                         _fan_svg(p, actual.get(p["symbol"]))))
    return ("<section id='%s'><h2>%s <span class='muted small'>made %s IST</span></h2><p class='small muted'>Gray: "
            "the price so far. Blue: Kronos's %d sample paths for the rest of the day (light = 90%% of paths, dark = "
            "middle half, dashed = middle path).%s</p>%s<div class='fans'>%s</div></section>" % (
                anchor, e(title), e(doc["made_ist"][:16]), doc["settings"]["paths"],
                " Orange: what really happened." if actual else "",
                _legend([("Price so far", "s0"), ("Kronos middle path", "s1")] +
                        ([("Actual", "s2")] if actual else [])), "".join(cards)))


def hours_chart(s):
    bh = (s or {}).get("by_hour") or []
    if not bh:
        return ""
    lo = min([x["kronos"] for x in bh] + [0.25]) - 0.02
    hi = max([x["kronos"] for x in bh] + [0.25]) + 0.02
    p = Plot(400, 200, -0.5, len(bh) - 0.5, lo, hi, pad=(8, 10, 22, 8))
    p.grid(_ticks(lo, hi, 3), lambda v: "%.2f" % v)
    p.xlabels([(i, "%02d:20" % x["hour"]) for i, x in enumerate(bh)])
    for i, x in enumerate(bh):
        y0, y1 = p.Y(lo), p.Y(x["kronos"])
        p.raw("<rect x='%.1f' y='%.1f' width='%.1f' height='%.1f' rx='4' fill='var(--s1)'><title>%02d:20 run: "
              "score %.4f over %d forecasts, %s inside the 90%% range</title></rect>" % (
                  p.X(i) - 11, y1, 22, max(y0 - y1, 1), x["hour"], x["kronos"], x["n"], pct(x["inside_90"])))
    p.line([(-0.5, .25), (len(bh) - 0.5, .25)], "s0", 1.5, "5 4", tip="coin 0.25")
    return ("<section id='hours'><h2>By time of the forecast</h2><p class='small muted'>Kronos's score for each run "
            "of the day (lower is better; dashed = coin).</p>%s</section>" % p.svg("score by hour"))


def daily_table(s):
    d = (s or {}).get("daily") or []
    if not d:
        return ""
    f = lambda v: "%.3f" % v if v is not None else "-"  # noqa: E731
    rows = "".join("<tr><td>%s</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
        e(x["day"][5:]), x["forecasts"], f(x["brier"].get("kronos")), f(x["brier"].get("history")),
        f(x["brier"].get("same_morning")), pct(x["inside_90"]), pct(x["ended_above"])) for x in reversed(d))
    return ("<section id='table'><h2>Day by day</h2><table><tr><th>Day</th><th>N</th><th>Kronos</th><th>Same time"
            "</th><th>Same morning</th><th>Kronos in 90%%</th><th>Ended higher</th></tr>%s</table></section>" % rows)


def selection(research=RESEARCH):
    rows = []
    for name in ("mini", "small", "base"):
        r = _load(os.path.join(research, name, "result.json"))
        if not r:
            continue
        k, h = r["models"]["kronos"], r["models"]["history"]
        rows.append("<tr><td>Kronos-%s</td><td>%.4f</td><td>%s</td><td>%s / %s</td><td>%.4f</td></tr>" % (
            name, k["brier"], k["t_over_days"], pct(r["inside_50"]["kronos"]), pct(r["inside_90"]["kronos"]),
            h["brier"]))
    if not rows:
        return ""
    return ("<section id='selection'><h2>How the model was chosen (EXP-20, past days)</h2><p class='small muted'>Each "
            "Kronos size forecast the same 40 past sessions it cannot have seen. Coin = 0.2500 (lower is better). All three "
            "sizes did worse than the coin and had no up/down skill; the best (lowest) one is the one forecasting live, "
            "so its live record starts from a known weak base.</p><table><tr><th>Model"
            "</th><th>Score</th><th>t vs coin</th><th>In 50%% / 90%%</th><th>History score</th></tr>%s</table></section>"
            % "".join(rows))


def history_days(max_days=5):
    out = []
    for g in sorted(glob.glob(os.path.join(FK, "2*", "grade.json")), reverse=True)[:max_days]:
        day = os.path.basename(os.path.dirname(g))
        files = sorted(glob.glob(os.path.join(FK, day, "[0-9][0-9][0-9][0-9].json")))
        if not files:
            continue
        first, grade = _load(files[0]), _load(g)
        when = datetime.date.fromisoformat(day).strftime("%a %d %b")
        out.append("<details><summary><b>%s</b> · first run vs what happened</summary>%s</details>" % (
            e(when), fans(first, grade, "Forecast", "d" + day)))
    if not out:
        return ""
    return "<section id='past'><h2>Past days: the fan against reality</h2>%s</section>" % "".join(out)


def render(now=None):
    now = now or now_ist()
    s = _load(os.path.join(FK, "learning.json"))
    files = sorted(glob.glob(os.path.join(FK, "2*", "[0-9][0-9][0-9][0-9].json")))
    latest = _load(files[-1]) if files else None
    body = "".join([headline(s, latest), selection() if not (s or {}).get("days") else "", score_chart(s), fans(latest), calibration_chart(s), ranges_chart(s),
                    hours_chart(s), daily_table(s), history_days(), selection() if (s or {}).get("days") else ""])
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            "content='width=device-width, initial-scale=1'><meta name='robots' content='noindex, nofollow'>"
            "<title>Kronos record</title><style>%s</style></head><body><header><b>Kronos</b> <span class='muted small'>"
            "%supdated %s IST%s</span><nav><a href='index.html'>← Home</a><a href='#score'>Score</a>"
            "<a href='#fans'>Latest</a><a href='#calibration'>Calibration</a><a href='#ranges'>Ranges</a>"
            "<a href='#hours'>By hour</a><a href='#table'>Days</a><a href='#past'>Past days</a></nav></header><main>%s"
            "<p class='small muted'>EXP-20b: a forward test, frozen settings, graded at 15:20 IST. %s Nothing here "
            "places an order.</p></main></body></html>\n" % (
                CSS, STAMP, now.strftime("%d %b %H:%M"), STAMP, body, e(DISCLAIMER)))


def _content_key(page):
    a = page.find(STAMP)
    b = page.find(STAMP, a + 1)
    return hashlib.sha256((page[:a] + page[b:] if a >= 0 and b > a else page).encode()).hexdigest()


def build(now=None):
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
    print("wrote %s" % os.path.relpath(path, ROOT) if path else "site/kronos.html unchanged")
    return 0


if __name__ == "__main__":
    _boot.run(main)
