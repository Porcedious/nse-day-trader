---
name: nse-scanner
description: >-
  Chart Scanner for NSE (India). Scans every NSE series-EQ stock for daily setups (20-day closing high, bull
  flag, reclaimed 20-day average, RSI oversold, oversold bounce) before the open, or for opening-range breakouts
  after 09:35 IST, with NSE's GSM/ASM/series gate and NIFTY/VIX context. Writes data/watchlist.json and logs
  every hit in the journal. Use when the user says "scan the market", "aaj ka scan", "what is setting up today",
  "which stocks broke out", "opening range breakouts", "kaunsa stock dekhu", "pre-market scan", "NSE breakouts",
  "scan F&O stocks".
argument-hint: "[daily | orb | universe] [--symbols A,B]"
---

# nse-scanner

The first step of the day: a list of charts that match a rule. It is not a list of stocks to buy.

```bash
cd ~/nse-day-trader
python3 tools/scan.py universe                       # rebuild data/universe.json (NSE series EQ, ~2,360 stocks)
python3 tools/scan.py daily                          # before the open: daily setups on closes -> data/watchlist.json
python3 tools/scan.py daily --symbols RELIANCE,TCS --no-write
python3 tools/scan.py orb                            # after 09:35 IST: 15-minute opening-range breakouts so far
python3 tools/scan.py orb --at 10:00                 # cut the clock at 10:00 IST today
python3 tools/scan.py orb --now "2026-10-23 10:00" --at 10:00   # replay a past morning
```

## What it reads and writes

| file | what |
|---|---|
| data/universe.json | NSE series-EQ stocks with instrument key, tick size, F&O flag |
| data/cache/nse-sec-list.json, nse-asm.json, nse-gsm.json | NSE's daily lists (refreshed once a day) |
| data/watchlist.json | the hits, the filters, the NSE-list counts, NIFTY/VIX at the scan (live runs only) |
| data/journal.db | one `scan_daily` / `scan_orb` suggestion per hit |

## Rules

- GSM stocks and stocks not in series EQ in today's sec_list are left out (counted); ASM stocks stay in, flagged
  with their stage (`asm_policy` in config).
- Liquidity: price >= Rs 50 and turnover >= Rs 10 crore (daily) / Rs 5 crore (orb).
- Yahoo data is free and delayed; the orb scan says when its stage-1 data lags. With an Upstox token stage 2 uses
  exchange candles.
- Evidence so far (data/backtest, EXPERIMENTS.md): the opening-range breakout lost -0.26R a trade after costs over 60
  sessions of F&O stocks; say so when presenting hits. Present them as a watchlist to study, never as calls.

## Example

User: "aaj ka scan dikhao" -> run `scan.py daily`, show the top hits with their setup, price, turnover and any ASM
flag, name the source ("Yahoo daily closes through 23-Oct") and offer nse-news for the one they pick.

## What it never does

Never ranks a hit as a buy, never hides the left-out count, never mixes a replay with live market context.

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
