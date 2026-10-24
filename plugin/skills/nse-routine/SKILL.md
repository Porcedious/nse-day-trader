---
name: nse-routine
description: >-
  The daily NSE routine: the pre-open brief (scan, news, deals, global cues, FII/DII flows) and the after-close
  review (grades, what went wrong with context, forward vs backtest, weekly backtest refresh, proposals that
  need Utkarsh's decision). Use when the user says "morning brief", "subah ka brief", "pre-market", "end of day
  review", "kal ka review", "what went wrong today", "daily report", or when a schedule runs it.
argument-hint: "open | close [--force] [--no-backtest]"
---

# nse-routine

```bash
cd ~/nse-day-trader
python3 tools/routine.py open                        # about 08:45 IST; stops by itself on NSE holidays
python3 tools/routine.py close                       # after 15:45 IST (16:00 is a good schedule time)
python3 tools/routine.py open --force                # run on a non-trading day too
```

Writes data/reviews/<date>-open.md / -close.md (+ .json). The schedules are set up in the master account (Utkarsh's
decision): Monday-Friday 08:45 and 16:00 IST.

## When run by a schedule

- Summarise the review for Utkarsh in plain words: what was suggested, what the rule would have done, the
  evidence so far, and any proposal (with its sample sizes).
- Never place, approve or paper-fill anything.
- Code changes: bug fixes, data sources, labels and tests are fine (tests pass, one git commit each, a line in
  HANDOFF.md section 8). Trading rules (entry, exit, filters, sizing, limits), "paper" and the yes gate change only
  when the review shows "PROPOSE" for that change AND Utkarsh approves it.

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
