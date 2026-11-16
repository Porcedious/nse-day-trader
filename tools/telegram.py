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


def morning_text(today):
    from live import net_pnl
    preds, made = first_runs(today)
    if not preds:
        return None
    L = ["NSE %s %s\n%s" % (_day(today), made, invest_line(_load("cloud", "newsmood", "latest.json"), today))]
    best = top_picks(preds)
    if best:
        rows = ["History model's top %d of %d shares (Rs 5,000 each, sell 15:15):" % (len(best), len(preds))]
        for p in best:
            rows.append("%s: now %s -> expects %s (range %s-%s)\n  %d shares, expected Rs %+.0f, win odds %d%%" % (
                p["symbol"], _r(p["price"]), _r(p["median"]), _r(p["band90"][0]), _r(p["band90"][1]), p["qty"],
                net_pnl(p["qty"], p["price"], p["median"]), round(100 * p["p_profit"])))
        L.append("\n".join(rows))
        top = best[0]["p_profit"]
        L.append("Model's call: %s" % (
            "NO BUY today, best odds under 50%" if top < 0.5 else
            "no clear buy, best odds %d%% (%s) is close to a coin flip" % (round(100 * top), best[0]["symbol"])
            if top < 0.55 else
            "odds of 55%% or more on %s" % ", ".join(p["symbol"] for p in best if p["p_profit"] >= 0.55)))
    L += [kronos_line(today), movers_line(_load("cloud", "movers", "today.json"), "today"),
          "%s Not advice." % (record_line(_load("forward", "learning.json")) or "")]
    return "\n\n".join(x for x in L if x)


def kronos_line(today):
    """Kronos's own best pick from its first run of the day (EXP-20b, a separate model on the fixed shares)."""
    files = sorted(glob.glob(os.path.join(ROOT, "forward-kronos", today, "[0-9][0-9][0-9][0-9].json")))
    if not files:
        return None
    with open(files[0], encoding="utf-8") as fh:
        best = top_picks(json.load(fh).get("predictions", []))
    if not best:
        return None
    p, k = best[0], _load("forward-kronos", "learning.json") or {}
    gain = ((k.get("models") or {}).get("kronos") or {}).get("gain_vs_coin_per_day")
    return "Kronos's top (day %s/20, %s a coin): %s now %s -> expects %s, win odds %d%%" % (
        k.get("days", 0), "ahead of" if (gain or 0) > 0 else "no better than", p["symbol"], _r(p["price"]),
        _r(p["median"]), round(100 * p["p_profit"]))


def kronos_evening_line(today):
    """Kronos's own day, same shape as the EXP-18 lines above (EXP-20b, graded separately)."""
    g = _load("forward-kronos", today, "grade.json") or {}
    rows = [r for r in g.get("rows", []) if r.get("net") is not None and r.get("first_run")]
    if not rows:
        return None
    best = top_picks(rows)
    return "Kronos's first run at 15:15:\n%s\nTotal Rs %+.0f" % ("\n".join(
        "%s: %s -> %s, Rs %+.0f" % (r["symbol"], _r(r["price"]), _r(r["end"]), r["net"]) for r in best),
        sum(r["net"] for r in best))


def league_lines(today):
    """EXP-23: each model's own paper account, reward/punish scorekeeping on top of the already-sealed, already-
    charged forecasts above -- never a second real trade. Read from the file tools/league.py just rebuilt this
    run (research/league/result.json), never recomputed here."""
    doc = _load("research", "league", "result.json")
    if not doc or not doc.get("views"):
        return None
    out = ["Profit league (reward/punish paper accounts, start Rs %s each):" % _r(doc["start_capital"])]
    for v in doc["views"].values():
        if today not in v["days"]:
            continue
        parts = []
        for m in v["models"]:
            c = next((x for x in v["curve"][m] if x["day"] == today), None)
            if c:
                parts.append("%s %+.0f today (lifetime capital Rs %s)" % (
                    PLAIN.get(m, m), c["day_net"], _r(next(r["capital"] for r in v["table"] if r["model"] == m))))
        if parts:
            out.append("%s: %s" % (v["title"], "; ".join(parts)))
        rd = v["rounds"][-1] if v["rounds"] else None
        if rd and today in rd["days"]:
            lead = rd["table"][0] if rd["table"] else None
            out.append("Round %d (day %d of %d%s): %s leads, Rs %+.0f. Rounds won so far: %s." % (
                rd["round"], rd["days"].index(today) + 1, v["round_len"], "" if rd["complete"] else " so far",
                lead["plain"] if lead else "-", lead["pnl"] if lead else 0,
                ", ".join("%s %d" % (PLAIN.get(m, m), v["tally"][m])
                          for m in sorted(v["models"], key=lambda m: -v["tally"][m]))))
    if len(out) == 1:
        return None
    out.append("A reward/punish scoreboard can only rank the models fairly; it cannot create skill neither has. "
               "None of history/same_morning/Kronos has a dial a reward or punishment can turn -- they give the "
               "same forecast tomorrow either way (frozen on purpose). Punishing resets that model to equal "
               "footing at the next round, and benches it for the rest of a round if it hits Rs 0.")
    return "\n".join(out)


PLAIN = {"coin": "Coin", "history": "Same time of day", "same_morning": "Same morning", "kronos": "Kronos"}


def evening_text(today):
    L = ["NSE %s close" % _day(today)]
    rows = [r for r in graded_first_runs(today) if r.get("net") is not None]
    if rows:
        best = top_picks(rows)
        L.append("Morning's top %d at 15:15:\n%s\nTotal Rs %+.0f" % (len(best), "\n".join(
            "%s: %s -> %s, Rs %+.0f" % (r["symbol"], _r(r["price"]), _r(r["end"]), r["net"]) for r in best),
            sum(r["net"] for r in best)))
        b = [r["brier"]["history"] for f in FOLDERS for r in (_load(f, today, "grade.json") or {}).get("rows", [])
             if (r.get("brier") or {}).get("history") is not None]       # every forecast of the day, all hours
        L.append("All %d paper buys: %d won, net Rs %+.0f.%s" % (
            len(rows), sum(1 for r in rows if r["net"] > 0), sum(r["net"] for r in rows),
            " The day's %d forecasts %s a coin." % (len(b), "beat" if sum(b) / len(b) < 0.25 else "did worse than") if b else ""))
    else:
        L.append("Today's forecasts are not graded yet.")
    L += [kronos_evening_line(today), league_lines(today),
          movers_line(_load("cloud", "movers", "today.json"), "tomorrow"),
          "%s Not advice." % (record_line(_load("forward", "learning.json")) or "")]
    return "\n\n".join(x for x in L if x)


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
