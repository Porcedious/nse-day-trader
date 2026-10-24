---
name: nse-exit
description: >-
  Exit Planner for NSE intraday longs: sets the stop and the target BEFORE the entry, on the stock's tick size,
  with Indian charges and slippage for the size your max loss allows, and the reward:risk after both; out by
  flat_by (15:05 IST, before Upstox's 15:10 square-off). Use when the user says "where do I put my stop", "stop
  loss kahan rakhu", "target kya ho", "plan the exit", "risk reward", "how much will I lose at the stop", "exit
  plan for X".
argument-hint: "plan [--stop or-mid|or-low|price:X|pct:X|atr:K] [--target 2R] | show"
---

# nse-exit

```bash
cd ~/nse-day-trader
python3 tools/exit.py plan --write                   # from data/entry.json: or-mid stop, 2R target
python3 tools/exit.py plan --stop or-low --target 1.5R --write
python3 tools/exit.py plan --symbol RELIANCE --entry 1196.50 --or-high 1201.60 --or-low 1183.00 --time "9:35 AM"
python3 tools/exit.py plan --stop atr:1.5
python3 tools/exit.py show
```

## Rules

- Stops round DOWN to the tick (away from the entry), targets to the nearest tick. A risk under 0.05% of the price
  or under two ticks is refused.
- Charges (brokerage, STT, exchange, SEBI, stamp, GST: ndt/costs.py) and slippage (config `slippage`: market entry
  +max(1 tick, 2 bp), SL-M stop -max(2 ticks, 5 bp)) are in every net number; the assumption is printed.
- A stop is a plan, not a guarantee: a gap or a fast market can fill past it.

## What it never does

Never moves a stop further away, never plans an overnight hold, never places an order.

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
