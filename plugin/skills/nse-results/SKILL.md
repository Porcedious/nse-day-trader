---
name: nse-results
description: >-
  Results Analyst for NSE companies: what the company actually filed, quarter by quarter, from NSE integrated
  filings (XBRL): revenue (interest earned for banks), profit attributable to owners, EPS, margin, YoY and QoQ,
  the filing date, the next results board meeting, and a warning when a bonus or split makes EPS incomparable.
  Use when the user says "results kaise aaye", "TCS Q2 results", "quarterly numbers", "profit growth",
  "earnings", "when are results", "revenue of X".
argument-hint: "SYMBOL [SYMBOL ...] [--standalone]"
---

# nse-results

```bash
cd ~/nse-day-trader
python3 tools/results.py TCS                         # last 6 quarters, consolidated
python3 tools/results.py HDFCBANK --standalone
python3 tools/results.py TCS INFY --json
```

## Rules

- Integrated filings only (older NSE endpoints stop at Jan 2025). Say "not available" rather than estimate.
- Banks and NBFCs file interest income, not plain revenue: say so. When EPS crosses a bonus or split (HDFCBANK 1:1,
  Aug 2025), compare profit, not EPS.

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
