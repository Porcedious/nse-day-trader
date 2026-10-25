---
name: nse-lab
description: >-
  Strategy Lab for Utkarsh's day-to-day investing choice: slower published styles (NIFTY index hold, index +
  trend filter, NIFTY/gold/cash mix, low volatility 30, momentum 30, monthly momentum, 52-week-high breakout,
  trend template) replayed on 20+ years of NSE's own daily data with Upstox delivery charges, compared with
  holding NIFTYBEES, plus the SIP study. Use when the user says "which strategy is best", "low risk investing",
  "kam risk wala option", "long term", "SIP", "momentum", "low volatility", "swing trading", "kaunsa style
  choose karun", "strategy lab", "best model", "trust karne layak", or wants today's holdings of a style.
argument-hint: "history sync | lab run | show | picks [--style ID] [--record] | check"
---

# nse-lab

```bash
cd ~/nse-day-trader
python3 tools/history.py sync                       # NSE bhavcopy 2002+ (first time ~1 hour; later only new days)
python3 tools/history.py status
python3 tools/history.py check RELIANCE             # raw vs adjusted closes around each corporate action
python3 tools/history.py notes                      # adjustments used, dropped, inferred; suspect moves
python3 tools/lab.py run                            # every style, ~10-20 min -> data/lab/results.json
python3 tools/lab.py show [--style momentum30]
python3 tools/lab.py picks [--style lowvol30] [--record]    # holdings now, shares for the config budget
python3 tools/lab.py check                          # our NIFTYBEES and clones vs NSE's official index closes
```

## How to talk about it

1. Lead with the registered label (EXPERIMENTS.md EXP-11) and the WORST FALL next to the return, every time.
2. Compare with NIFTYBEES over the same dates; say which half (2003-2014 / 2015+) a style won or lost.
3. Never call any style safe, guaranteed, or something to trust blindly. Every style here fell 30-70% at some point.
4. At Rs 25,000 a 30-share style is impractical (whole shares, Rs 20 brokerage + Rs 23.60 DP per sale): say so and
   point to the ETF version (NIFTYBEES; low-vol and momentum index funds/ETFs exist) where one exists.
5. A new variant (other lookback, cap, filter) is a NEW registration in EXPERIMENTS.md before it runs; never tune on
   the results.

## What the evidence says (EXP-11, 2026-10-25; Rs 2 lakh, after charges, 2003-2026)

NIFTYBEES 14.3% a year, worst fall -60%. index_trend 13.3% / -30%; 60/20/20 11.2% / -39% (2007+); lowvol30 17.3% / -54%;
momentum30 20.5% / -76%; momentum12_1 19.9% / -83%; breakout_trail 19.3% / -57%; trend_template 22.9% / -53% (costs 4% a
year). Every active style beat NIFTYBEES in both halves but none passed t >= 2.7: "beat it, with caveats", not proof.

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
