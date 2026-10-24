---
name: nse-insider
description: >-
  Insider & Deals Tracker for NSE (replaces the US Pelosi tracker): the day's bulk and block deals (same-day
  buy-and-sell round trips flagged), SEBI insider-trading (PIT) disclosures with mode and disclosure delay, and
  SAST Reg. 29 holdings changes. Use when the user says "promoter ne kharida kya", "insider buying", "bulk deals
  today", "block deals", "who bought X", "promoter selling", "big investors buying".
argument-hint: "deals [--min-cr 10] | pit SYMBOL | sast SYMBOL | watch"
---

# nse-insider

```bash
cd ~/nse-day-trader
python3 tools/insider.py deals                       # bulk, block and short deals (NSE)
python3 tools/insider.py deals --min-cr 25
python3 tools/insider.py pit INFY                    # insider trades disclosed, last 120 days
python3 tools/insider.py sast INFY                   # substantial acquisitions (Reg. 29)
python3 tools/insider.py watch                       # deals + insider trades for the watchlist and holdings
```

## Rules

- A client that bought AND sold the same stock the same day is a round trip (market making, arbitrage), not a
  position; only a real net position counts. ESOPs, gifts and off-market transfers are not market signals.
- These are public disclosures filed after the trade: they say what someone did, not what anyone will do.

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
