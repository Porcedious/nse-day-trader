---
name: nse-evidence
description: >-
  Evidence for the NSE toolkit: is the prediction working? Forward grades of every suggestion (intraday plan
  rule after 15:30; 1 and 5 sessions vs NIFTY 50), the backtest of the live rules on past sessions (with exit
  variants and factor tables), sealed blind tests (predict from data up to a cutoff, commit, then check), and
  the pre-registered experiments in EXPERIMENTS.md. Use when the user says "is the prediction working",
  "prediction sahi hai kya", "success rate", "how did yesterday's picks do", "backtest", "blind test",
  "accuracy", "what did we learn".
argument-hint: "grade | backtest | blindtest | experiments"
---

# nse-evidence

```bash
cd ~/nse-day-trader
python3 tools/grade.py run                           # grade every suggestion whose horizon finished (after 15:45)
python3 tools/grade.py show
python3 tools/backtest.py orb --write                # the live ORB rule on ~60 past sessions, F&O stocks
python3 tools/backtest.py orb --grid                 # 8 exit variants on the same triggers
python3 tools/backtest.py daily                      # daily setups over a year vs NIFTY 50
python3 tools/blindtest.py predict --date 2026-10-23 --at 10:00   # then COMMIT the file, then:
python3 tools/blindtest.py check --date 2026-10-23 --at 10:00
python3 tools/experiments.py exp3                    # a pre-registered experiment (see EXPERIMENTS.md)
```

## Rules against over- and under-training

1. Register an experiment in EXPERIMENTS.md (hypothesis, split, decision rule) and commit it BEFORE running.
2. Freeze the code in a commit; seal blind predictions (sha256 + git commit) before checking them.
3. Choose on the earlier half of the days (development), judge once on the later half (held-out).
4. Adopt only what wins on held-out after costs, then still wait for forward grades before anything goes live.
5. Log failures as results; do not keep trying variants on the same data until one passes.

## What the evidence says (2026-10-24)

The ORB plan: -0.26R a trade after costs (6,566 trades); no exit variant, news filter, confluence or relative-strength
filter beat costs on held-out days; shorts lose too. The Time Machine's odds beat the base rate (Brier 0.588 vs
0.619 held-out) and are shown calibrated. Short-horizon direction (15-60 min) has no skill. Keep paper trading.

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
