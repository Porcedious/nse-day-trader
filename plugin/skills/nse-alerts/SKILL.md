---
name: nse-alerts
description: >-
  Price alerts and the NSE clock: market open or closed (holidays, Muhurat and Budget sessions, next open in
  IST), alert rules (the plan's stop, target and flat-by; above/below a price; a % move; a time; the opening
  bell), checks that ring once each, and fresh quotes with circuit limits. Use when the user says "is the market
  open", "market khula hai kya", "alert me if X falls below", "set my stop alert", "check alerts", "price of X",
  "next trading day".
argument-hint: "clock | add --from-plan | check | quote SYMBOL --write"
---

# nse-alerts

```bash
cd ~/nse-day-trader
python3 tools/alerts.py clock                        # NSE open or closed, next open (IST)
python3 tools/alerts.py add --from-plan              # stop, target and flat-by from data/plan.json
python3 tools/alerts.py add --symbol RELIANCE --below 1188
python3 tools/alerts.py add --symbol INFY --pct 3
python3 tools/alerts.py check                        # rings what hit, once each
python3 tools/alerts.py quote RELIANCE TCS --write   # -> data/prices.json
python3 tools/alerts.py list
python3 tools/alerts.py reset <rule id>
```

## Rules

- An alert is information, never an order. A check reads the latest price: a price can pass a level between checks.
- Yahoo quotes are delayed; Upstox quotes are live and carry circuit limits.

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
