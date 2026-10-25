---
name: nse-portfolio
description: >-
  Utkarsh's own holdings: the delivery shares he bought (symbol, date, quantity or amount, price), what they are
  worth at the latest NSE/BSE close, profit after Upstox charges, estimated tax (STCG 20% / LTCG 12.5% above Rs
  1.25 lakh), and a rule flag per holding (BUY MORE / HOLD / REVIEW with reasons). Use when the user says "I
  bought", "maine liya", "add to my portfolio", "my holdings", "mera portfolio", "profit kitna hua", "should I
  sell", "kya bechu", "buy hold sell", or shares a contract note.
argument-hint: "add SYMBOL --date D --qty N | --amount A --price P | sell ID | remove ID | list | refresh"
---

# nse-portfolio

```bash
cd ~/nse-day-trader
python3 tools/holdings.py add RELIANCE --date 2026-10-20 --qty 8 --price 1190.50 [--charges 23.6]
python3 tools/holdings.py add TCS --date 2026-10-21 --amount 10000 --price 3050     # quantity from the amount
python3 tools/holdings.py sell 3 --date 2026-11-02 --price 1250
python3 tools/holdings.py remove 3                  # entered by mistake
python3 tools/holdings.py refresh                   # values, tax estimate and flags -> data/holdings.json
python3 tools/holdings.py import ~/Downloads/holdings.xlsx   # an Upstox holdings report or tradebook (CSV/XLSX)
```

The dashboard's My portfolio tab does the same with a form.

## Rules

1. Store only symbol, date, quantity and prices. Never ask for or store a PAN, client code (UCC), demat or bank detail;
   if a screenshot or contract note shows one, do not repeat it.
2. Flags are rules, not advice: the EXP-13 ranking percentile (say "unproven" unless EXP-13 adopted it), the share's
   200-day trend and fall from its 52-week high, and the EXP-11 market trend rule. Show the reasons with each flag.
3. Prices are end-of-day closes (say the date); tax is an estimate under today's rules, not tax advice.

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
