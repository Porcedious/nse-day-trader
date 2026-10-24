---
name: nse-entry
description: >-
  Entry Timer for NSE intraday longs: watches a setup bar by bar and says the moment the rule triggers: the
  first CLOSED 5-minute bar after the 15-minute opening range that closes above the range high (or above a level
  you give), between 09:30 and 14:30 IST. Use when the user says "when do I enter", "kab entry lu", "has
  RELIANCE broken out", "is it triggered", "watch TCS for a breakout", "entry signal", "opening range breakout
  on X", "check my watchlist for triggers".
argument-hint: "check SYMBOL [--setup level --level P] | watch SYMBOL | watchlist"
---

# nse-entry

```bash
cd ~/nse-day-trader
python3 tools/entry.py check RELIANCE                # opening-range breakout on 5-minute bars
python3 tools/entry.py check RELIANCE --write        # also save data/entry.json for nse-exit
python3 tools/entry.py check TCS --setup level --level 2545.50
python3 tools/entry.py check INFY --interval 1m --min-volume-x 1.5
python3 tools/entry.py watch RELIANCE --until 14:30  # one line per closed bar, stops on the trigger
python3 tools/entry.py watchlist                     # every hit in data/watchlist.json
python3 tools/entry.py check CYIENT --now "2026-10-23 09:51"   # replay
```

## Rules

- A bar counts only once it has closed; a wick above the high is not a trigger; the trigger time is the bar's close
  (the 09:30 bar closes at 09:35) and the price is that close.
- Entries only 09:30-14:30 IST (config). Long side only. A triggered check is logged as an `entry` suggestion with
  NIFTY/VIX context (live runs only).
- A trigger that happened minutes ago is a different trade now: say how long ago and what the price is now.

## What it never does

Never places an order, never calls a wick a breakout, never times an entry on a forming bar.

## How to run

All code lives in `~/nse-day-trader` on Utkarsh's Mac (Python 3.9+, standard library only). Run every command
there, on the Mac:

- Claude Code (or any agent with a Mac shell): `cd ~/nse-day-trader && python3 tools/...`
- Cowork: Desktop Commander `start_process` with the same command.
- Neither available: ask Utkarsh to run it in Terminal and paste the output back.

Never run it in a cloud sandbox or the Cowork Linux VM: NSE, Yahoo and Upstox refuse them (HTTP 403) or are
unreachable, and a failed fetch must never be replaced by guessed numbers. `--help` on any tool prints its manual.

## Safety

- Education and tooling, not financial advice. A PASS is a rules check, not a recommendation. Most people who day
  trade lose money; say it once, plainly.
- Paper trading by default (`"paper": true` in `~/nse-day-trader/config.json`). Going live is Utkarsh's own
  decision, made by him in his own config.
- No tool in this pack places an order. A live order is placed only by Utkarsh in the Upstox app, and only after all
  three gates: nse-risk passed that exact order today (fingerprint), Utkarsh typed an explicit yes for that one order
  in the chat (`ticket.py approve` checks the words: "ok", "sure", "yes to all" or a yes naming another stock is
  refused), and he places it himself. The Analytics Token is read-only, and since 1 April 2026 SEBI/NSE require a
  registered static IP for API orders.
- Long only, intraday, cash segment (product I): no F&O, no short selling, no margin or leverage.
- Never place or approve anything from a scheduled or background task: nobody is there to say yes.
- The Upstox token lives only in `~/nse-day-trader/secrets/upstox.json` (chmod 600), pasted there by Utkarsh. Never
  ask for, print, store or repeat a token, password, PAN, UPI ID or bank detail, and never put one in the chat.
- Every number names its source and time: Upstox (live), Yahoo (free, delayed), NSE (filings, lists). Never present
  delayed data as live, and never invent a number the tools did not produce.
