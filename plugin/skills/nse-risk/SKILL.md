---
name: nse-risk
description: >-
  Risk Manager for NSE orders: PASS or BLOCK for every proposed order: tick validity, series EQ in today's NSE
  list, GSM block (ASM per config), max loss incl. charges and slippage, reward:risk after costs, daily loss,
  trades per day, the entry window, special sessions, circuit limits (Upstox, or ESTIMATED from NSE's price
  band), duplicates. Records a fingerprint so nse-broker only shows an order that passed. Use when the user says
  "check my order", "risk check karo", "is this safe", "does this break my rules", "can I take this trade", or
  before nse-broker, always.
argument-hint: "[--now 'YYYY-MM-DD HH:MM'] [--json]"
---

# nse-risk

```bash
cd ~/nse-day-trader
python3 tools/check.py                               # data/orders.json -> data/state/risk.json
python3 tools/check.py --now "2026-10-23 09:40"
python3 tools/check.py --no-write --json
```

## Rules

- A BLOCK is final for that order. An exit (selling what you hold) is never blocked by a day limit.
- Estimated circuits: a target more than a tick past the estimate is a block, within a tick a warning; "No Band"
  (F&O) stocks get no estimate. Upstox's limits replace the estimate.
- "ASM/GSM list not from today" and similar warnings must be shown, not dropped.

## What it never does

Never edits an order to make it pass, never loosens a limit, never treats a PASS as Utkarsh's yes.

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
