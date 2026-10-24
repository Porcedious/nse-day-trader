---
name: nse-news
description: >-
  News Monitor for NSE stocks: the company's own NSE filings first (results, orders, acquisitions, ratings,
  resignations), then headlines from Google News and ET Markets / Business Standard / LiveMint / Moneycontrol
  feeds that name the company, Upstox news with a token, results coming up inside the trade, and the move from
  the previous close. Leaves out headlines about other companies or listings. Use when the user says "any news
  on X", "kya news hai", "why is X moving", "results date", "filings today", "news check before entry", "is
  there anything on TCS", "headline", "khabar".
argument-hint: "[--symbols A B] [--hours 48]"
---

# nse-news

Run it on the stock before an entry: a result inside a day trade can gap the price past any stop.

```bash
cd ~/nse-day-trader
python3 tools/news.py                                # watchlist top 15 + the plan + holdings
python3 tools/news.py --symbols RELIANCE TCS --hours 24
python3 tools/news.py --all --json                   # include items already shown
python3 tools/news.py --symbols INFY --dry-run       # look without marking items seen or archiving
```

## What it reads and writes

| file | what |
|---|---|
| data/news.json | moves, upcoming events, items, errors |
| data/news/archive/<date>.jsonl | every item once, with a tone label (for a future test) |
| data/state/news.json | which items were already shown |

## Rules

- A filing beats a headline; headlines are leads, not facts. Items marked ! are filings that often move a price.
- Headlines must name the company; ones about another listing (Reliance Power under RELIANCE, a US "Reliance Inc
  (RS)", "State Bank of Vietnam") are left out and counted (`--json` lists them and why).
- The tone label (+/- market words) is a label only: EXPERIMENTS.md has not shown it to predict anything yet. NSE
  filings in the 24 h before a breakout did not change its outcome (EXP-4).

## What it never does

Never trades on a headline, never presents a headline as confirmed, never hides that a result is due.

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
