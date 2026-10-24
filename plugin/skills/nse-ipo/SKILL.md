---
name: nse-ipo
description: >-
  IPO Intel for NSE (mainboard and SME): the calendar, CONSOLIDATED NSE+BSE subscription by category with NSE's
  update time, lot maths per category (retail, small and big NII), the T+3 dates, the RHP read section by
  section (PDFKit + OCR), a GMP log recorded from at least two sources with their times, your applications,
  allotment links and listing-day gains. Use when the user says "kaunsa IPO apply karu", "IPO calendar", "GMP
  kya chal raha hai", "subscription status", "allotment hua kya", "listing gain", "RHP summary", "upcoming
  IPOs", "should I apply" (give facts and risks, not a yes or no).
argument-hint: "list | detail SYMBOL | rhp SYMBOL | gmp SYMBOL --gmp N --source '...' | apply | allotment | listing"
---

# nse-ipo

```bash
cd ~/nse-day-trader
python3 tools/ipo.py list                            # open + upcoming + listed in the last 30 days -> data/ipo.json
python3 tools/ipo.py detail JPL                      # band, lots per category, dates, consolidated subscription
python3 tools/ipo.py rhp JPL                         # download the RHP, find objects/basis of price/financials/risks
python3 tools/ipo.py rhp JPL --ratios                # the newspaper price-band ads (OCR)
python3 tools/ipo.py gmp JPL --gmp 45 --source "site name, 24-Oct 11:00"
python3 tools/ipo.py apply JPL --category retail --lots 1 --cutoff --via "Upstox app"
python3 tools/ipo.py status JPL --allotted 12        # or --not-allotted
python3 tools/ipo.py allotment JPL                   # registrar page and dates
python3 tools/ipo.py listing JPL                     # listing-day open/close vs the issue price
```

## GMP procedure

1. Search the web at that moment for the IPO's grey market premium on at least two independent sites.
2. Record each with `ipo.py gmp SYMBOL --gmp N --source "site, date time"`; if they disagree, record both.
3. Always say: GMP is unofficial, unregulated, thinly traded, can swing in a day, and is NOT a forecast.

## Rules

- Subscription is the CONSOLIDATED figure only (JPL: 22.19x; NSE-only 12.45x is never shown as the subscription).
- Retail lottery: at X times oversubscribed, if every application were one lot about 1 in X gets a lot.
- RHP numbers come only from the document; OCR pages are marked "verify". Read the section text before quoting.
- Allotment is checked by Utkarsh on the registrar's site with his PAN; the tool only gives the link.
- Never recommend apply or skip: give the facts (valuation vs peers, objects, OFS vs fresh, risks) and let him decide.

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
