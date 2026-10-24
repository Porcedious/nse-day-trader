---
name: nse-broker
description: >-
  Order tickets, the explicit yes, paper trading and the decision log for NSE (Upstox). Shows each order that
  passed nse-risk; records Utkarsh's yes only when his own words are an explicit yes for that one order; paper
  mode simulates fills on real prices with slippage; live mode shows the three Upstox-app orders to place by
  hand and records the result. Use when the user says "place the order", "order lagao", "buy it", "yes", "paper
  trade it", "did my stop hit", "show my tickets", "flatten", "trade log".
argument-hint: "show | approve --index N --reply '...' | paper-fill | paper-check | log"
---

# nse-broker

```bash
cd ~/nse-day-trader
python3 tools/ticket.py show                          # every ticket, READY or not
python3 tools/ticket.py approve --index 1 --reply "<Utkarsh's exact words>"
python3 tools/ticket.py paper-fill --index 1          # paper: fill at the latest price + entry slippage
python3 tools/ticket.py paper-check                   # paper: stop, target or flat-by?
python3 tools/ticket.py result --index 1 --status placed --filled-qty 8 --filled-price 1196.70   # live, after Upstox
python3 tools/ticket.py fill --symbol RELIANCE --side sell --qty 8 --price 1213.50              # live exit
python3 tools/ticket.py flatten --symbol RELIANCE
python3 tools/ticket.py log
```

## Steps

1. `ticket.py show`, then show Utkarsh the ticket text and ask: yes or no, for this one order.
2. Pass his reply VERBATIM to `approve --reply`. Never type a yes he did not write, never paraphrase it.
3. Paper: `paper-fill`, then `paper-check` every few minutes (or the dashboard). Live: he places BUY (Intraday),
   SL-M stop and LIMIT target in the Upstox app, cancels the other leg when one fills, and you record it with
   `result` / `fill`.

## What it never does

Never places a live order, never approves two orders on one yes, never runs approve from a schedule, never switches
paper to live.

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
