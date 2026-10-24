---
name: nse-setup
description: >-
  Setup and doctor for the NSE toolkit: creates config.json and the locked-down Upstox token file if missing,
  then tests every data source (Upstox public and token, NSE session and archives, Yahoo, Google News), the
  journal, the universe, the PDF reader and the dashboard port. Use when the user says "set it up", "check
  everything", "is my Upstox token working", "my token is ready", "doctor", "setup karo", "kuch kaam nahi kar
  raha".
argument-hint: "[--budget N] [--no-network]"
---

# nse-setup

```bash
cd ~/nse-day-trader
python3 tools/setup.py                               # create what is missing, then OK / FAIL per check
python3 tools/setup.py --budget 25000                # set the budget in a NEW config.json
python3 tools/setup.py --no-network
```

## Going live with the Upstox token

1. Utkarsh: account.upstox.com/developer/apps -> Analytics -> Generate token; paste it into
   `~/nse-day-trader/secrets/upstox.json` himself (never in the chat): `{"analytics_token": "..."}`.
2. Run `python3 tools/setup.py`: "Upstox token (LTP)" must say OK.
3. During market hours: `alerts.py quote RELIANCE --write` (circuit limits appear), `entry.py check RELIANCE`,
   `scan.py orb`, `ipo.py list` (SME issues), `news.py`. Report any field that differs from what the code expects.
4. `"paper": true` stays until Utkarsh decides otherwise after a long paper record.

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
