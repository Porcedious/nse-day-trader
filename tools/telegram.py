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


def _conf(c):
    return "high" if c >= 0.55 else "medium" if c >= 0.45 else "low"


def _guess(x, price=None):
    if not x:
        return "n/a"
    t = "Rs " + _r(x)
    if price:
        d = 100 * (x / price - 1)
        t += " (%s %.1f%%)" % ("up" if d >= 0 else "down", abs(d))
    return t


def sizing_settings(cfg):
    from ndt import sizing
    return sizing.settings(cfg)


def morning_text(today, write=False):
    """Plain-English morning message: which shares, how many, the model's price guess. No jargon."""
    preds, made = first_runs(today)
    if not preds:
        return None
    PLANTOOL.DRY = not write                   # only deliver() may seal a plan; builders and tests write nothing
    doc = PLANTOOL.make(today, _cfg())
    L = ["GOOD MORNING - %s, 9:20 AM" % _day(today), "PRACTICE ONLY: pretend money, nothing is really bought.", ""]
    if doc is None:
        L.append("No predictions are ready today.")
        return "\n".join(L)
    picks, watch = doc["picks"], doc.get("watch") or []
    if picks:
        L.append("BEST-LOOKING SHARES TODAY (best odds the model found):")
        for i, p in enumerate(picks, 1):
            L += ["%d) %s" % (i, p["symbol"]),
                  "   Price now: Rs %s" % _r(p["price"]),
                  "   Guess 1 (its own history) for 3:15 PM: %s" % _guess(p.get("predicted"), p["price"]),
                  "   Guess 2 (from today's odds): %s" % _guess(p.get("guess_chance"), p["price"]),
                  "   Chance of profit: %d%% (%s confidence)" % (round(100 * p["chance"]), _conf(p["chance"])),
                  "   I buy: %s = %s" % (_sh(p["units"]), _inr(p["amount"])), ""]
        used = sum(p["amount"] for p in picks)
        L.append("TOTAL TO INVEST: %s (of %s)" % (_inr(used), _inr(doc["account_before"])))
        L.append("More confident = more shares. I sell everything at 3:15 PM.")
    else:
        L.append("NO TRADE TODAY. I invest Rs 0.")
        me = sizing_settings(_cfg())["min_edge"]
        L.append("Rule: I buy only when the chance of profit is 45%% or more AND the model's guess is %s." % (
            "above today's price by more than the charges (about 0.3%)" if me > 0 else "not more than %.1f%% below today's price (practice mode)" % (-100 * me)))
        best = (doc.get("info") or {}).get("best_symbol")
        bp = next((x for x in preds if x["symbol"] == best), None)
        if bp and bp.get("median"):
            L.append("Closest was %s: guess %s, chance %d%%. Not enough." % (best, _guess(bp["median"], bp["price"]), round(100 * ((doc.get("info") or {}).get("best_chance") or 0))))
    if watch:
        L += ["", "BEST OF THE REST (not bought):"]
        for w in watch:
            L.append("- %s: now Rs %s, guess Rs %s, chance %d%%" % (w["symbol"], _r(w["price"]), _r(w["predicted"]) if w.get("predicted") else "n/a", round(100 * w["chance"])))
    L += ["", "Honest note: the model is only slightly better than guessing. A chance under 50% means it loses more often than it wins. Results come tonight."]
    return "\n".join(L)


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
    """Plain-English evening message: per share invested, model guess vs actual price, profit or loss, and the total."""
    PLANTOOL.DRY = not write
    res = PLANTOOL.grade(today, _cfg())
    L = ["EVENING RESULT - %s" % _day(today), "PRACTICE ONLY: pretend money.", ""]
    if res is None:
        L.append("No results yet today.")
        return "\n".join(L)
    rows = res["rows"]
    if not rows:
        L += ["I bought nothing today, so I risked Rs 0 and lost Rs 0.", ""]
    else:
        inv = 0.0
        for r in rows:
            inv += r["amount"]
            L.append(r["symbol"])
            L.append("  Invested: %s (%s at Rs %s)" % (_inr(r["amount"]), _sh(r["units"]), _r(r["price"])))
            L.append("  Guess 1 (history): %s | Guess 2 (odds): %s" % (_guess(r.get("predicted"), r["price"]), _guess(r.get("guess_chance"), r["price"])))
            if r.get("net") is None:
                L += ["  Actual: not available yet", ""]
                continue
            L.append("  Actual price at 3:15 PM: Rs %s" % _r(r["end"]))
            L.append("  Result: %s %s (after %s charges)" % (_signed(r["net"]), "PROFIT" if r["net"] > 0 else "LOSS", _inr(r["charges"])))
            L.append("")
        wins = sum(1 for r in rows if (r.get("net") or 0) > 0)
        L += ["TOTAL", "  Invested: %s" % _inr(inv),
              "  Profit or loss: %s" % _signed(res["net"]),
              "  Shares that made money: %d of %d" % (wins, len(rows)),
              "  Practice account now: %s" % _inr(res["balance"]), ""]
    watch = [w for w in (res.get("watch") or []) if w.get("end")]
    if watch:
        L.append("THE NOT-BOUGHT PICKS (for learning, no money used):")
        for w in watch:
            L.append("- %s: guess Rs %s, actual Rs %s (%s)" % (w["symbol"], _r(w["predicted"]) if w.get("predicted") else "n/a", _r(w["end"]), "went up" if w["end"] > w["price"] else "went down"))
    ctl = res.get("control") or {}
    if ctl.get("rows"):
        L += ["", "RANDOM-PICK TEST (3 shares picked by dice, same money each):",
              "  Dice picks: %s -> %s" % (", ".join(c["symbol"] for c in ctl["rows"]), _signed(ctl["net"])),
              "  Model's picks: %s" % _signed(res["net"]),
              "  If the model cannot beat the dice over many days, it has no skill."]
    L += ["", "Charges (about 0.26% per trade) eat most small gains. Paper money only. Not advice."]
    return "\n".join(L)


def weekly_text(today):
    """Plain-English summary of every graded paper day so far: money, win rate, model vs dice, direction hits, verdict."""
    rec = PLANTOOL.record(_cfg())
    days = rec["days"]
    if not days:
        return None
    wk = [d for d in days if d["day"] > (datetime.date.fromisoformat(today) - datetime.timedelta(days=7)).isoformat()]
    L = ["WEEKLY SUMMARY - week to %s" % _day(today), "PRACTICE ONLY: pretend money.", ""]
    w_net, w_ctl = sum(d["net"] for d in wk), sum(d["control"] or 0 for d in wk)
    L += ["THIS WEEK (%d trading days)" % len(wk), "  Profit or loss: %s" % _signed(w_net),
          "  Days with no trade: %d" % sum(1 for d in wk if d["trades"] == 0),
          "  Dice picks over the same days: %s" % _signed(w_ctl), ""]
    L += ["SINCE THE START (%d days)" % len(days), "  Profit or loss: %s" % _signed(rec["model"]),
          "  Trades that made money: %d of %d" % (rec["wins"], rec["trades"]),
          "  Dice picks: %s" % _signed(rec["control"])]
    if rec["dir_n"]:
        L.append("  Price guess pointed the right way: %d of %d (%d%%; coin flip is 50%%)" % (rec["dir_hits"], rec["dir_n"], round(100 * rec["dir_hits"] / rec["dir_n"])))
    sb = PLANTOOL.scoreboard()
    if sb["n"]:
        L += ["", "WHICH PRICE GUESS IS BETTER? (%d forecasts over %d days)" % (sb["n"], sb["days"]),
              "  Guess 1 (share's own history): right direction %d%%, average miss %.2f%%" % (round(100 * sb["hit_a"] / sb["n"]), 100 * sb["err_a"] / sb["n"]),
              "  Guess 2 (from today's odds):   right direction %d%%, average miss %.2f%%" % (round(100 * sb["hit_b"] / sb["n"]), 100 * sb["err_b"] / sb["n"]),
              "  (coin flip = 50%; smaller miss = closer)"]
    if len(days) < 20:
        verdict = "TOO EARLY to judge (need about 20 days with trades; have %d days)." % len(days)
    elif rec["model"] > rec["control"] and rec["dir_n"] and rec["dir_hits"] / rec["dir_n"] > 0.52:
        verdict = "MODEL IS AHEAD of the dice and its guesses lean right. Keep going, still paper only."
    else:
        verdict = "NO SKILL SHOWN: the model is not clearly beating the dice. Do not use real money."
    L += ["", "VERDICT: " + verdict, "Paper money only. Not advice."]
    return "\n".join(L)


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


def deliver_weekly(today, force=False):
    sent = _load("cloud", "telegram.json") or {}
    if sent.get("weekly") == today and not force:
        return 0
    text = weekly_text(today)
    if text and send(text):
        sent["weekly"] = today
        write_json(SENT, sent)
        gitsync.commit([SENT], "Telegram weekly summary sent %s" % today)
        _say("sent the weekly summary")
    return 0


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
        if kind == "evening" and datetime.date.fromisoformat(today).weekday() == 4:     # Friday: add the weekly summary
            deliver_weekly(today)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=("auto", "morning", "evening", "weekly", "note", "preview"))
    ap.add_argument("--day", help="YYYY-MM-DD (default today, IST)")
    a = ap.parse_args()
    now = now_ist()
    today = a.day or now.date().isoformat()
    try:
        if a.what == "preview":
            _say(morning_text(today) or "(no morning message: no forecasts for %s)" % today)
            _say("\n" + "-" * 30 + "\n")
            _say(evening_text(today))
            _say("\n" + "-" * 30 + "\n")
            _say(weekly_text(today) or "(no weekly summary yet)")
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
        if a.what == "weekly":
            return deliver_weekly(today, force=True)
        return deliver(a.what, today, force=True)
    except NDTError as e:
        _say("error:", e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
