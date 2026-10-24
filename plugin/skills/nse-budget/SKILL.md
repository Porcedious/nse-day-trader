---
name: nse-budget
description: >-
  Budget Manager for NSE intraday longs: sizes the planned trade as the smallest of five limits (max loss incl.
  charges and slippage, position cap, max order, cash after the buffer, no margin) and writes one proposed
  intraday order. Refuses when reward:risk after costs is under your minimum. Use when the user says "how many
  shares", "kitne share lu", "size this trade", "position size", "how much to buy", "fit my budget".
argument-hint: "[--write] [--limit [P]] [--budget N]"
---

# nse-budget

```bash
cd ~/nse-day-trader
python3 tools/size.py                                # data/plan.json + config.json
python3 tools/size.py --write                        # write data/orders.json (one proposed trade)
python3 tools/size.py --limit --write                # a limit entry at the plan's entry (no entry slippage)
python3 tools/size.py --budget 50000                 # override the budget for this run
```

## Rules

- Budget Rs 25,000 (config, set by Utkarsh 2026-10-24); max loss Rs 500 a trade is 2% of it. With a small budget
  the 50% position cap often binds and charges then eat the reward: a refusal for reward:risk is the tool working.
- Sizes at the higher of the plan's entry and a fresh price (under 15 minutes old).

## What it never does

Never sizes past a limit, never uses margin, never places the order.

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
