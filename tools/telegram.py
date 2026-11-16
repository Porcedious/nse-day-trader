#!/usr/bin/env python3
"""Telegram updates (nse-telegram): a short morning and evening message from the cloud's committed results.

    python3 tools/telegram.py auto        # by the clock: morning after the 09:20 forecasts, evening after 20:00
    python3 tools/telegram.py morning     # send now (also: evening)
    python3 tools/telegram.py preview     # print both messages, send nothing

Needs two environment variables, set by Utkarsh as GitHub Actions secrets (never in the repo):
TELEGRAM_BOT_TOKEN (from @BotFather) and TELEGRAM_CHAT_ID. Without them it prints the message and sends nothing.
Each message is sent once a day (cloud/telegram.json remembers). The text only repeats tested numbers: the invest
check, the EXP-22 movers list (size of move, not direction) and the EXP-18 forecasts with their record. Not advice;
nothing here places an order. Exit code 0 on success or nothing to do, 1 on an error.
"""

import argparse
import datetime
import glob
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

import _boot  # noqa: F401
from ndt import gitsync
from ndt.clock import now_ist
from ndt.util import NDTError, write_json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SENT = os.path.join(ROOT, "cloud", "telegram.json")
TOP = 3


def _say(*a):
    print(" ".join(str(x) for x in a), flush=True)


def _load(*parts):
    try:
        with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _day(d):
    return datetime.date.fromisoformat(d).strftime("%a %-d %b")


def _r(x):
    return ("%.2f" % x).rstrip("0").rstrip(".") if x < 1000 else "%.0f" % x


def invest_line(nm, today):
    if not nm or (nm.get("checked_ist") or "")[:10] != today:
        return "Invest check: not run today"
    line = "Invest check: %s (trend %s)" % (nm.get("verdict"), (nm.get("trend") or {}).get("state") or "?")
    if nm.get("results_today"):
        line += "\nResults today: %s" % ", ".join(nm["results_today"][:6])
    return line


def movers_line(mv, when):
    if not mv or not mv.get("picks"):
        return None
    return "Big movers %s (size, NOT direction):\n%s" % (when, ", ".join(r["symbol"] for r in mv["picks"][:5]))


def record_line(L):
    if not L:
        return None
    gain = ((L.get("models") or {}).get("history") or {}).get("gain_vs_coin_per_day")
    return "History model record: day %s/%s, %s a coin flip." % (
        L.get("days"), L.get("review_at_days"), "ahead of" if (gain or 0) > 0 else "no better than")


FOLDERS = ("forward", "forward-movers")                    # EXP-18's fixed shares and EXP-22b's daily movers


def top_picks(rows):
    """The three shares with the best model odds of a profit after charges."""
    rows = [p for p in rows if p.get("p_profit") is not None and p.get("qty")]
    return sorted(rows, key=lambda p: -p["p_profit"])[:TOP]


def first_runs(today):
    """The day's first sealed forecasts from both folders. -> (predictions, time made)"""
    preds, made = [], None
    for folder in FOLDERS:
        files = sorted(glob.glob(os.path.join(ROOT, folder, today, "[0-9][0-9][0-9][0-9].json")))
        if files:
            with open(files[0], encoding="utf-8") as fh:
                doc = json.load(fh)
            preds += doc.get("predictions", [])
            made = made or doc["made_ist"][11:16]
    return preds, made


def graded_first_runs(today):
    rows = []
    for folder in FOLDERS:
        g = _load(folder, today, "grade.json")
        rows += [r for r in (g or {}).get("rows", []) if r.get("first_run")]
    return rows


PLAIN = {"coin": "Coin", "history": "Old model", "same_morning": "Old morning", "kronos": "Kronos",
         "hist250": "Old 250d", "morn250": "Morning 250d", "adaptive": "Adaptive"}


def _first_file(folder, today):
    files = sorted(glob.glob(os.path.join(ROOT, folder, today, "[0-9][0-9][0-9][0-9].json")))
    if not files:
        return None
    with open(files[0], encoding="utf-8") as fh:
        return json.load(fh)


def adaptive_call(today):
    """The adaptive layer's own call from its first sealed file: NO BUY, or the shares at or over its buy bar."""
    doc = _first_file("forward-adaptive", today)
    if not doc or not doc.get("predictions"):
        return None
    preds = doc["predictions"]
    buys = sorted((p for p in preds if p["call"] == "buy"), key=lambda p: -p["p_profit_adj"])[:3]
    best = max(preds, key=lambda p: p["p_profit_adj"])
    th = preds[0].get("threshold_used")
    if not buys:
        return "Adaptive call: NO BUY today (best profit odds %d%%, %s; bar %s)." % (
            round(100 * best["p_profit_adj"]), best["symbol"], "none qualifies" if th is None else "%d%%" % round(100 * th))
    return "Adaptive call: bar %d%% met by %s." % (round(100 * th), "; ".join(
        "%s %s->%s (%d%%)" % (p["symbol"], _r(p["price"]), _r(p["median"]), round(100 * p["p_profit_adj"])) for p in buys))


def record_short(today):
    bits = []
    for label, folder, model in (("Old", "forward", "history"), ("Kronos", "forward-kronos", "kronos")):
        L_ = _load(folder, "learning.json") or {}
        gain = ((L_.get("models") or {}).get(model) or {}).get("gain_vs_coin_per_day")
        if L_.get("days"):
            bits.append("%s day %s/20 %s" % (label, L_["days"], "ahead of" if (gain or 0) > 0 else "behind"))
    A_ = _load("forward-adaptive", "learning.json") or {}
    if A_.get("days"):
        g = (A_.get("adaptive_vs_coin") or {}).get("gain_per_day") or 0
        bits.append("Adaptive day %s/20 %s" % (A_["days"], "ahead of" if g > 0 else "behind"))
    return ("Records vs a coin: " + ", ".join(bits) + ".") if bits else None


def morning_text(today):
    preds, made = first_runs(today)
    if not preds:
        return None
    L = ["NSE %s %s" % (_day(today), made), invest_line(_load("cloud", "newsmood", "latest.json"), today)]
    call = adaptive_call(today)
    if not call:                                       # before the adaptive layer exists for this day
        best = top_picks(preds)
        top = best[0]["p_profit"] if best else 0
        call = "Old model's call: %s." % (
            "NO BUY today, best odds %d%%" % round(100 * top) if top < 0.55 else
            "odds of 55%% or more on %s" % ", ".join(p["symbol"] for p in best if p["p_profit"] >= 0.55))
    L += [call, movers_line(_load("cloud", "movers", "today.json"), "today"), record_short(today), "Not advice."]
    return "\n".join(x for x in L if x)


def _gain(rows, model):
    xs = [r["brier"][model] for r in rows if (r.get("brier") or {}).get(model) is not None]
    return None if not xs else 0.25 - sum(xs) / len(xs)


def _fmt_gain(g):
    return "n/a" if g is None else "%+.3f" % g


def league_line():
    doc = _load("research", "league", "result.json")
    if not doc:
        return None
    caps = []
    for key, model in (("exp18", "history"), ("kronos", "kronos"), ("adaptive", "adaptive")):
        v = (doc.get("views") or {}).get(key)
        row = next((r for r in (v or {}).get("table", []) if r["model"] == model), None)
        if row:
            caps.append("%s Rs %s" % (PLAIN[model], "{:,.0f}".format(row["capital"])))
    return ("League (paper, start Rs 25,000, losses count 2.25x): Coin Rs 25,000 | " + " | ".join(caps)) if caps else None


def improving_line():
    A_ = _load("forward-adaptive", "learning.json") or {}
    if not A_.get("coverage"):
        return None
    c, k = A_["coverage"], A_.get("calls") or {}
    bits = ["ranges: adaptive held %d%% of 90%% (fixed width %d%%)" % (round(100 * c["in90"]), round(100 * c["in90_base"]))]
    if k.get("nobuy_n"):
        bits.append("its NO BUY days avoided Rs %s of paper losses" % _r(-k["nobuy_net"]) if k["nobuy_net"] < 0 else
                    "its NO BUY days missed Rs %s of paper gains" % _r(k["nobuy_net"]))
    return "Improving: " + "; ".join(bits) + "."


def evening_text(today):
    L = ["NSE %s close" % _day(today)]
    rows = [r for r in graded_first_runs(today) if r.get("net") is not None]
    if rows:
        L.append("9:20 paper buys (%d, Rs 5,000 each): %d won, net Rs %+.0f." % (
            len(rows), sum(1 for r in rows if r["net"] > 0), sum(r["net"] for r in rows)))
    else:
        L.append("Today's forecasts are not graded yet.")
    old = (_load("forward", today, "grade.json") or {}).get("rows", [])
    kr = (_load("forward-kronos", today, "grade.json") or {}).get("rows", [])
    ad = (_load("forward-adaptive", today, "grade.json") or {}).get("rows", [])
    if old or kr or ad:
        L.append("Today vs a coin (+ is better): Old %s | Kronos %s | Adaptive %s." % (
            _fmt_gain(_gain(old, "history")), _fmt_gain(_gain(kr, "kronos")), _fmt_gain(_gain(ad, "adaptive"))))
    first_ad = [r for r in ad if r.get("first_run")]
    if first_ad:
        buys = [r for r in first_ad if r["call"] == "buy"]
        L.append("Adaptive said BUY on %d (net Rs %+.0f), NO BUY on %d (they would have netted Rs %+.0f)." % (
            len(buys), sum(r["net"] for r in buys), len(first_ad) - len(buys),
            sum(r["net"] for r in first_ad if r["call"] != "buy")))
    st = _load("forward-adaptive", "state.json")
    trust = ("Trust now: " + ", ".join("%s %d%%" % (PLAIN.get(m, m), round(100 * w))
                                       for m, w in st["weights"].items())) if st else None
    L += [league_line(), improving_line(), trust, movers_line(_load("cloud", "movers", "today.json"), "tomorrow"),
          "Not advice."]
    return "\n".join(x for x in L if x)


def send(text):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        _say("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set: nothing sent. The message would be:\n" + text)
        return False
    data = urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen("https://api.telegram.org/bot%s/sendMessage" % token, data=data, timeout=30) as r:
            ok = json.load(r).get("ok")
    except urllib.error.HTTPError as e:                        # never print the URL: it holds the token
        try:
            why = json.loads(e.read().decode("utf-8", "replace")).get("description", "")
        except ValueError:
            why = ""
        raise NDTError("Telegram refused the message: HTTP %s %s" % (e.code, why.replace(token, "***")[:200]))
    except Exception as e:
        raise NDTError("Telegram could not be reached (%s)" % type(e).__name__)
    if not ok:
        raise NDTError("Telegram answered not ok")
    return True


def deliver(kind, today, force=False):
    sent = _load("cloud", "telegram.json") or {}
    if sent.get(kind) == today and not force:
        _say("%s message for %s was already sent" % (kind, today))
        return 0
    text = morning_text(today) if kind == "morning" else evening_text(today)
    if not text:
        _say("no %s message: today's first forecasts are not sealed yet" % kind)
        return 0
    if send(text):
        sent[kind] = today
        write_json(SENT, sent)
        gitsync.commit([SENT], "Telegram %s message sent %s" % (kind, today))
        _say("sent the %s message" % kind)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("auto", "morning", "evening", "note", "preview"))
    ap.add_argument("--day", help="YYYY-MM-DD (default today, IST)")
    a = ap.parse_args()
    now = now_ist()
    today = a.day or now.date().isoformat()
    try:
        if a.what == "preview":
            _say(morning_text(today) or "(no morning message: no forecasts for %s)" % today)
            _say("\n" + "-" * 30 + "\n")
            _say(evening_text(today))
            return 0
        if a.what == "auto":
            gitsync.pull()                                   # Kronos (Modal) commits its 09:20 file separately
            if not first_runs(today)[0]:
                _say("no forecasts today (holiday or before the open): nothing to send")
                return 0
            t = now.time()
            kind = "morning" if t < datetime.time(12, 0) else "evening" if t >= datetime.time(19, 30) else None
            if not kind:
                _say("between the morning and evening messages: nothing to send")
                return 0
            return deliver(kind, today)
        if a.what == "note":                                 # a hand-written update, committed as cloud/note.txt
            with open(os.path.join(ROOT, "cloud", "note.txt"), encoding="utf-8") as fh:
                text = fh.read().strip()
            send(text)
            _say("sent the note (%d characters)" % len(text))
            return 0
        return deliver(a.what, today, force=True)
    except NDTError as e:
        _say("error:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
