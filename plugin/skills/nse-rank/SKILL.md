---
name: nse-rank
description: >-
  The monthly stock ranking model (EXP-13): 9 price signals ranked across the 500 most traded NSE shares, five
  fixed variants (momentum, fixed-sign composite, ridge, boosted stumps, ensemble), learned 2003-2018 and tested
  once on 2019 onward, with three protection overlays. Use when the user says "prediction model", "best model",
  "which stocks to buy this month", "top 10 stocks", "kaunse stock lu", "ranking", "ML model", "machine
  learning".
argument-hint: "dev | heldout (once) | show | picks [--top 10]"
---

# nse-rank

```bash
cd ~/nse-day-trader
python3 tools/rank.py show              # development vs held-out, checks, overlays
python3 tools/rank.py picks [--top 10]  # this month's top shares for the candidate model, shares for the budget
python3 tools/rank.py dev               # only after a NEW registration in EXPERIMENTS.md
```

## What the evidence says (EXP-13, 2026-10-25)

Held-out 2019-2026: candidate M2 (fixed-sign composite) rank IC 0.056 (t 3.0), +21.5% a year, worst fall -31%, vs
NIFTYBEES +11.0% / -36% and plain momentum +27.3% / -51%. Checks passed 2 of 5 (IC and deflated Sharpe; failed: beat
momentum, 3-year windows, PBO 0.66), so it is NOT adopted as "beat momentum". Trend overlay: worst fall -13% at +13.4%
a year. Live factor funds keep about 10-25% of their backtested edge (research/9.1c): plan on roughly the index's
return. `heldout` runs once; a new variant is a new registration. Never call it safe or something to trust blindly.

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
