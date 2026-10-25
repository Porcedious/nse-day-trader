---
name: nse-hourly
description: >-
  The hourly plan-of-action check: re-values Utkarsh's holdings with the latest prices, checks each one against
  its rule flags, exit idea, big moves and new NSE filings, and adds the market trend rule, today's Under-Rs-150
  ideas and IPOs bidding today, as a short plain "plan for this hour" (dashboard Today tab). Use when the user
  says "hourly check", "what should I do now", "abhi kya karu", "plan of action", "check my portfolio", or when
  a schedule runs it (every hour on market days, 9:30-15:30 IST, from the master account).
argument-hint: "(no arguments) | --show | --no-network"
---

# nse-hourly

```bash
cd ~/nse-day-trader
python3 tools/hourly.py               # one check -> data/hourly/latest.json and .md (+ the day's log)
python3 tools/hourly.py --show        # the latest plan without a new check
```

## Rules

1. Read the plan back in plain words: urgent items first (below the exit idea, a big move, a new filing, a rule
   review), then market, ideas and IPOs. Give each item's reason as the tool states it.
2. Signals are rules with past records, not advice. Never say "buy now" or "sell now"; say what the rule says and
   why. Nothing here places orders, and a schedule never approves or places anything.
3. Holdings come from My portfolio (typed in, or `python3 tools/holdings.py import FILE` for an Upstox report).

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
