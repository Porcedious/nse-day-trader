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
import plan as PLANTOOL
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


NAMES = {"coin": "coin flip", "hist250": "time-of-day history", "morn250": "morning pattern", "kronos": "Kronos AI"}


def _inr(x):
    return "Rs {:,.0f}".format(abs(x))


def _signed(x):
    return ("+" if x >= 0 else "-") + _inr(x)


def _sh(n):
    return "%d share%s" % (n, "" if n == 1 else "s")


def _trust_line(weights):
    if not weights:
        return None
    return "Who I listen to: " + ", ".join("%s %d%%" % (NAMES.get(k, k), round(100 * v)) for k, v in weights.items()) + "."


def morning_text(today, write=False):
    preds, made = first_runs(today)
    if not preds:
        return None
    PLANTOOL.DRY = not write                   # only deliver() may seal a plan; builders and tests write nothing
    doc = PLANTOOL.make(today, _cfg())
    L = ["NSE %s, %s" % (_day(today), made), invest_line(_load("cloud", "newsmood", "latest.json"), today), ""]
    if doc is None:                                    # adaptive layer missing for this day: the old short call
        call = adaptive_call(today) or "No call today."
        L += [call]
    else:
        info, picks = doc["info"], doc["picks"]
        L.append("PRACTICE PLAN (paper money, account %s):" % _inr(doc["account_before"]))
        if not picks:
            best = ("%s %d%%" % (info["best_symbol"], round(100 * info["best_chance"]))) if info.get("best_symbol") else "none"
            L.append("NO BUY today. Best chance of a profit after charges: %s. A trade needs 40%% or more to be worth testing, 50%% to be a real buy." % best)
        else:
            if info["tier"] == "BUY":
                L.append("BUYS (each passed my profit-chance bar):")
            else:
                L.append("No share passed my 50%% bar (best %d%%). These are small TEST buys so the model gets real trade feedback:" % round(100 * info["best_chance"]))
            for i, p in enumerate(picks, 1):
                L.append("%d. %s: buy %s at Rs %s = %s | profit chance %d%% (%s trust) | %d of 3 models lean up | sell 3:15 PM" % (
                    i, p["symbol"], _sh(p["units"]), _r(p["price"]), _inr(p["amount"]), round(100 * p["chance"]),
                    p["label"].lower(), p["leaning_up_of_3"]))
            used = sum(p["amount"] for p in picks)
            L.append("Total %s of %s (%d%%). More shares go to the picks with the higher chance; the total is small because I mostly trust the coin flip (%d%%)." % (
                _inr(used), _inr(doc["account_before"]), round(100 * used / doc["account_before"]), round(100 * info["coin_weight"])))
        L.append(_trust_line(doc.get("weights")))
    L += ["", movers_line(_load("cloud", "movers", "today.json"), "today"), "",
          "How to read: profit chance = my estimate that the trade makes money AFTER about 0.26% charges. Under 50% means it more likely loses. 'Coin flip' = guessing 50/50. Paper money only. Not advice."]
    return "\n".join(x for x in L if x is not None)


def _gain(rows, model):
    xs = [r["brier"][model] for r in rows if (r.get("brier") or {}).get(model) is not None]
    return None if not xs else 0.25 - sum(xs) / len(xs)


def _fmt_gain(g):
    return "n/a" if g is None else "%+.3f" % g


def _cfg():
    try:
        from ndt.util import load_config
        return load_config()
    except Exception:
        return None


def evening_text(today, write=False):
    L = ["NSE %s, market closed" % _day(today), ""]
    PLANTOOL.DRY = not write
    res = PLANTOOL.grade(today, _cfg())
    if res and res["rows"]:
        L.append("YOUR PRACTICE TRADES TODAY:")
        for r in res["rows"]:
            if r.get("net") is None:
                L.append("- %s: %s bought at Rs %s, result not graded yet" % (r["symbol"], _sh(r["units"]), _r(r["price"])))
                continue
            L.append("- %s: %s, bought Rs %s, sold Rs %s -> %s after charges (%s)" % (
                r["symbol"], _sh(r["units"]), _r(r["price"]), _r(r["end"]), _signed(r["net"]), "WIN" if r["net"] > 0 else "LOSS"))
        wins = sum(1 for r in res["rows"] if (r.get("net") or 0) > 0)
        L.append("Day total: %s (%d of %d won). Practice account now %s." % (_signed(res["net"]), wins, len(res["rows"]), _inr(res["balance"])))
    elif res is not None or PLANTOOL.read_json(PLANTOOL.plan_path(today), "plan", required=False):
        L.append("No practice trades today (nothing reached the bar), so I risked nothing.")
    rows = [r for r in graded_first_runs(today) if r.get("net") is not None]
    ad = (_load("forward-adaptive", today, "grade.json") or {}).get("rows", [])
    first_ad = [r for r in ad if r.get("first_run")]
    L.append("")
    if rows:
        L.append("Benchmark: if I had blindly bought all %d shares at 9:20 (Rs 5,000 each), %d would have won, net %s. That is the 'buy everything' test, not my picks." % (
            len(rows), sum(1 for r in rows if r["net"] > 0), _signed(sum(r["net"] for r in rows))))
    if first_ad:
        taken = {r["symbol"] for r in (res or {}).get("rows", [])}
        nb = [r for r in first_ad if r["call"] != "buy" and r["symbol"] not in taken]
        saved = sum(r["net"] for r in nb)
        L.append("The other %d shares I skipped would have netted %s at Rs 5,000 each, so skipping %s %s." % (
            len(nb), _signed(saved), "saved" if saved < 0 else "cost me", _inr(saved)))
    old = (_load("forward", today, "grade.json") or {}).get("rows", [])
    kr = (_load("forward-kronos", today, "grade.json") or {}).get("rows", [])
    if old or kr or ad:
        L.append("Prediction score today (+ beats a coin flip, - loses to it): old model %s | Kronos %s | adaptive %s." % (
            _fmt_gain(_gain(old, "history")), _fmt_gain(_gain(kr, "kronos")), _fmt_gain(_gain(ad, "adaptive"))))
    A_ = _load("forward-adaptive", "learning.json") or {}
    g = (A_.get("adaptive_vs_coin") or {}).get("gain_per_day")
    if A_.get("days") and g is not None:
        L.append("Learning check after %s days: adaptive is %s a coin flip (%+.4f a day; it needs about +0.002 to count as a real edge)." % (
            A_["days"], "slightly ahead of" if g > 0 else "level with or just behind", g))
    c = A_.get("coverage")
    if c:
        L.append("Price ranges are honest: my '90%% range' held %d%% of the time (fixed-width ranges: %d%%)." % (round(100 * c["in90"]), round(100 * c["in90_base"])))
    st = _load("forward-adaptive", "state.json")
    L += [_trust_line(st["weights"]) if st else None, "", movers_line(_load("cloud", "movers", "today.json"), "tomorrow"), "",
          "Why so cautious: charges cost about 0.26% per trade, and no model has yet predicted 15 to 60 minute moves better than a coin flip. Paper money only. Not advice."]
    return "\n".join(x for x in L if x is not None)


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
    text = morning_text(today, write=True) if kind == "morning" else evening_text(today, write=True)
    if not text:
        _say("no %s message: today's first forecasts are not sealed yet" % kind)
        return 0
    if send(text):
        sent[kind] = today
        write_json(SENT, sent)
        extra = [os.path.join(ROOT, "forward-plan")] if os.path.isdir(os.path.join(ROOT, "forward-plan")) else []
        gitsync.commit([SENT] + extra, "Telegram %s message sent %s" % (kind, today))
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
