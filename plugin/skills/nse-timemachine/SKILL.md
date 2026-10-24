---
name: nse-timemachine
description: >-
  Time Machine for a planned NSE day trade: replays the rest of the session 10,000 times from the stock's own
  last ~60 sessions, gives the chances of target first / stop first / neither, the price range at flat_by, the
  same rule's real history with a 95% interval, and a verdict judged after charges and slippage, with calibrated
  odds next to the raw ones. Use when the user says "replay this trade", "what are the odds", "will it hit
  target", "backtest this plan", "time machine", "kitna chance hai", "is this worth taking".
argument-hint: "run [--write] [--seed 19] [--block-bootstrap N] [--scale-or]"
---

# nse-timemachine

```bash
cd ~/nse-day-trader
python3 tools/timemachine.py run --write             # data/plan.json, 10,000 replays, seed 19
python3 tools/timemachine.py run --seed 7 --replays 20000 --json
python3 tools/timemachine.py run --symbol RELIANCE --date 2026-10-23 --entry 1196.50 --stop 1188.00 \
    --target 1213.50 --entry-time "9:35 AM"
python3 tools/timemachine.py run --block-bootstrap 6 --scale-or    # optional modes (not the default)
```

## Rules

- The pool uses only sessions BEFORE the plan's day. Same plan, data and seed: the same numbers.
- The verdict compares the target's share with the after-costs break-even share. When break-even sits inside the
  history's 95% interval (n = real trades that hit a side), it starts "Not enough evidence"; say that first.
- Show the calibrated odds and range (EXP-10, adopted 2026-10-24: 80% replays + 20% base rate, bands widened x1.25)
  next to the raw ones. The default mode stays (EXP-1: block6 / scale_or were worse).
- With Yahoo data the replay ends by 15:10. A simulation is not a prediction: results, news and halts can do things
  those sessions never did.

## What it never does

Never calls the replay a forecast, never hides "Not enough evidence", never reruns with other seeds to fish for a
better verdict.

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
