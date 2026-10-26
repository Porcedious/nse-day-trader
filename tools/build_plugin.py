#!/usr/bin/env python3
"""Build the Cowork plugin (nse-day-trader.plugin): one SKILL.md per tool, the same safety text in each.

    python3 tools/build_plugin.py                              # write plugin/ (manifest + skills/<name>/SKILL.md)
    python3 tools/build_plugin.py --zip /tmp/nse-day-trader.plugin    # also package it for install

The plugin holds no code: every skill runs the tools in ~/nse-day-trader on Utkarsh's Mac. Skill names start with
"nse-" so they never clash with the US pack's "trader-*" skills. Edit the texts here, not in plugin/ (rebuilt).
"""

import argparse
import json
import os
import shutil
import zipfile

import _boot  # noqa: F401
from ndt.util import ROOT

PLUGIN = os.path.join(ROOT, "plugin")
VERSION = "1.3.0"

HOW_TO_RUN = """## How to run

All code lives in `~/nse-day-trader` on Utkarsh's Mac (Python 3.9+, standard library only). Run every command
there, on the Mac:

- Claude Code (or any agent with a Mac shell): `cd ~/nse-day-trader && python3 tools/...`
- Cowork: Desktop Commander `start_process` with the same command.
- Neither available: ask Utkarsh to run it in Terminal and paste the output back.

Never run it in a cloud sandbox or the Cowork Linux VM: NSE, Yahoo and Upstox refuse them (HTTP 403) or are
unreachable, and a failed fetch must never be replaced by guessed numbers. `--help` on any tool prints its manual.
"""

SAFETY = """## Safety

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
"""

SKILLS = {
    "nse-scanner": {
        "hint": "[daily | orb | universe] [--symbols A,B]",
        "desc": """Chart Scanner for NSE (India). Scans every NSE series-EQ stock for daily setups (20-day closing
high, bull flag, reclaimed 20-day average, RSI oversold, oversold bounce) before the open, or for opening-range
breakouts after 09:35 IST, with NSE's GSM/ASM/series gate and NIFTY/VIX context. Writes data/watchlist.json and
logs every hit in the journal. Use when the user says "scan the market", "aaj ka scan", "what is setting up today",
"which stocks broke out", "opening range breakouts", "kaunsa stock dekhu", "pre-market scan", "NSE breakouts",
"scan F&O stocks".""",
        "body": """# nse-scanner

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
""",
    },
    "nse-news": {
        "hint": "[--symbols A B] [--hours 48]",
        "desc": """News Monitor for NSE stocks: the company's own NSE filings first (results, orders, acquisitions,
ratings, resignations), then headlines from Google News and ET Markets / Business Standard / LiveMint /
Moneycontrol feeds that name the company, Upstox news with a token, results coming up inside the trade, and
the move from the previous close. Leaves out headlines about other companies or listings. Use when the user says
"any news on X", "kya news hai", "why is X moving", "results date", "filings today", "news check before entry",
"is there anything on TCS", "headline", "khabar".""",
        "body": """# nse-news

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
""",
    },
    "nse-entry": {
        "hint": "check SYMBOL [--setup level --level P] | watch SYMBOL | watchlist",
        "desc": """Entry Timer for NSE intraday longs: watches a setup bar by bar and says the moment the rule
triggers: the first CLOSED 5-minute bar after the 15-minute opening range that closes above the range high (or
above a level you give), between 09:30 and 14:30 IST. Use when the user says "when do I enter", "kab entry lu",
"has RELIANCE broken out", "is it triggered", "watch TCS for a breakout", "entry signal", "opening range
breakout on X", "check my watchlist for triggers".""",
        "body": """# nse-entry

```bash
cd ~/nse-day-trader
python3 tools/entry.py check RELIANCE                # opening-range breakout on 5-minute bars
python3 tools/entry.py check RELIANCE --write        # also save data/entry.json for nse-exit
python3 tools/entry.py check TCS --setup level --level 2545.50
python3 tools/entry.py check INFY --interval 1m --min-volume-x 1.5
python3 tools/entry.py watch RELIANCE --until 14:30  # one line per closed bar, stops on the trigger
python3 tools/entry.py watchlist                     # every hit in data/watchlist.json
python3 tools/entry.py check CYIENT --now "2026-10-23 09:51"   # replay
```

## Rules

- A bar counts only once it has closed; a wick above the high is not a trigger; the trigger time is the bar's close
  (the 09:30 bar closes at 09:35) and the price is that close.
- Entries only 09:30-14:30 IST (config). Long side only. A triggered check is logged as an `entry` suggestion with
  NIFTY/VIX context (live runs only).
- A trigger that happened minutes ago is a different trade now: say how long ago and what the price is now.

## What it never does

Never places an order, never calls a wick a breakout, never times an entry on a forming bar.
""",
    },
    "nse-exit": {
        "hint": "plan [--stop or-mid|or-low|price:X|pct:X|atr:K] [--target 2R] | show",
        "desc": """Exit Planner for NSE intraday longs: sets the stop and the target BEFORE the entry, on the stock's
tick size, with Indian charges and slippage for the size your max loss allows, and the reward:risk after both;
out by flat_by (15:05 IST, before Upstox's 15:10 square-off). Use when the user says "where do I put my stop",
"stop loss kahan rakhu", "target kya ho", "plan the exit", "risk reward", "how much will I lose at the stop",
"exit plan for X".""",
        "body": """# nse-exit

```bash
cd ~/nse-day-trader
python3 tools/exit.py plan --write                   # from data/entry.json: or-mid stop, 2R target
python3 tools/exit.py plan --stop or-low --target 1.5R --write
python3 tools/exit.py plan --symbol RELIANCE --entry 1196.50 --or-high 1201.60 --or-low 1183.00 --time "9:35 AM"
python3 tools/exit.py plan --stop atr:1.5
python3 tools/exit.py show
```

## Rules

- Stops round DOWN to the tick (away from the entry), targets to the nearest tick. A risk under 0.05% of the price
  or under two ticks is refused.
- Charges (brokerage, STT, exchange, SEBI, stamp, GST: ndt/costs.py) and slippage (config `slippage`: market entry
  +max(1 tick, 2 bp), SL-M stop -max(2 ticks, 5 bp)) are in every net number; the assumption is printed.
- A stop is a plan, not a guarantee: a gap or a fast market can fill past it.

## What it never does

Never moves a stop further away, never plans an overnight hold, never places an order.
""",
    },
    "nse-timemachine": {
        "hint": "run [--write] [--seed 19] [--block-bootstrap N] [--scale-or]",
        "desc": """Time Machine for a planned NSE day trade: replays the rest of the session 10,000 times from the
stock's own last ~60 sessions, gives the chances of target first / stop first / neither, the price range at flat_by,
the same rule's real history with a 95% interval, and a verdict judged after charges and slippage, with calibrated
odds next to the raw ones. Use when the user says "replay this trade", "what are the odds", "will it hit target",
"backtest this plan", "time machine", "kitna chance hai", "is this worth taking".""",
        "body": """# nse-timemachine

```bash
cd ~/nse-day-trader
python3 tools/timemachine.py run --write             # data/plan.json, 10,000 replays, seed 19
python3 tools/timemachine.py run --seed 7 --replays 20000 --json
python3 tools/timemachine.py run --symbol RELIANCE --date 2026-10-23 --entry 1196.50 --stop 1188.00 \\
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
""",
    },
    "nse-budget": {
        "hint": "[--write] [--limit [P]] [--budget N]",
        "desc": """Budget Manager for NSE intraday longs: sizes the planned trade as the smallest of five limits
(max loss incl. charges and slippage, position cap, max order, cash after the buffer, no margin) and writes one
proposed intraday order. Refuses when reward:risk after costs is under your minimum. Use when the user says "how
many shares", "kitne share lu", "size this trade", "position size", "how much to buy", "fit my budget".""",
        "body": """# nse-budget

```bash
cd ~/nse-day-trader
python3 tools/size.py                                # data/plan.json + config.json
python3 tools/size.py --write                        # write data/orders.json (one proposed trade)
python3 tools/size.py --limit --write                # a limit entry at the plan's entry (no entry slippage)
python3 tools/size.py --budget 50000                 # override the budget for this run
```

## Rules

- Budget Rs 25,000 (config, set by Utkarsh 2026-10-24); max loss Rs 500 a trade is 2% of it. With a small budget
  the 50% position cap often binds and charges then eat the reward: a refusal for reward:risk is the tool working.
- Sizes at the higher of the plan's entry and a fresh price (under 15 minutes old).

## What it never does

Never sizes past a limit, never uses margin, never places the order.
""",
    },
    "nse-risk": {
        "hint": "[--now 'YYYY-MM-DD HH:MM'] [--json]",
        "desc": """Risk Manager for NSE orders: PASS or BLOCK for every proposed order: tick validity, series EQ in
today's NSE list, GSM block (ASM per config), max loss incl. charges and slippage, reward:risk after costs, daily
loss, trades per day, the entry window, special sessions, circuit limits (Upstox, or ESTIMATED from NSE's price
band), duplicates. Records a fingerprint so nse-broker only shows an order that passed. Use when the user says
"check my order", "risk check karo", "is this safe", "does this break my rules", "can I take this trade", or
before nse-broker, always.""",
        "body": """# nse-risk

```bash
cd ~/nse-day-trader
python3 tools/check.py                               # data/orders.json -> data/state/risk.json
python3 tools/check.py --now "2026-10-23 09:40"
python3 tools/check.py --no-write --json
```

## Rules

- A BLOCK is final for that order. An exit (selling what you hold) is never blocked by a day limit.
- Estimated circuits: a target more than a tick past the estimate is a block, within a tick a warning; "No Band"
  (F&O) stocks get no estimate. Upstox's limits replace the estimate.
- "ASM/GSM list not from today" and similar warnings must be shown, not dropped.

## What it never does

Never edits an order to make it pass, never loosens a limit, never treats a PASS as Utkarsh's yes.
""",
    },
    "nse-broker": {
        "hint": "show | approve --index N --reply '...' | paper-fill | paper-check | log",
        "desc": """Order tickets, the explicit yes, paper trading and the decision log for NSE (Upstox). Shows each
order that passed nse-risk; records Utkarsh's yes only when his own words are an explicit yes for that one order;
paper mode simulates fills on real prices with slippage; live mode shows the three Upstox-app orders to place by
hand and records the result. Use when the user says "place the order", "order lagao", "buy it", "yes", "paper
trade it", "did my stop hit", "show my tickets", "flatten", "trade log".""",
        "body": """# nse-broker

```bash
cd ~/nse-day-trader
python3 tools/ticket.py show                          # every ticket, READY or not
python3 tools/ticket.py approve --index 1 --reply "<Utkarsh's exact words>"
python3 tools/ticket.py paper-fill --index 1          # paper: fill at the latest price + entry slippage
python3 tools/ticket.py paper-check                   # paper: stop, target or flat-by?
python3 tools/ticket.py result --index 1 --status placed --filled-qty 8 --filled-price 1196.70   # live, after Upstox
python3 tools/ticket.py fill --symbol RELIANCE --side sell --qty 8 --price 1213.50              # live exit
python3 tools/ticket.py flatten --symbol RELIANCE
python3 tools/ticket.py log
```

## Steps

1. `ticket.py show`, then show Utkarsh the ticket text and ask: yes or no, for this one order.
2. Pass his reply VERBATIM to `approve --reply`. Never type a yes he did not write, never paraphrase it.
3. Paper: `paper-fill`, then `paper-check` every few minutes (or the dashboard). Live: he places BUY (Intraday),
   SL-M stop and LIMIT target in the Upstox app, cancels the other leg when one fills, and you record it with
   `result` / `fill`.

## What it never does

Never places a live order, never approves two orders on one yes, never runs approve from a schedule, never switches
paper to live.
""",
    },
    "nse-alerts": {
        "hint": "clock | add --from-plan | check | quote SYMBOL --write",
        "desc": """Price alerts and the NSE clock: market open or closed (holidays, Muhurat and Budget sessions,
next open in IST), alert rules (the plan's stop, target and flat-by; above/below a price; a % move; a time; the
opening bell), checks that ring once each, and fresh quotes with circuit limits. Use when the user says "is the
market open", "market khula hai kya", "alert me if X falls below", "set my stop alert", "check alerts", "price of
X", "next trading day".""",
        "body": """# nse-alerts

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
""",
    },
    "nse-results": {
        "hint": "SYMBOL [SYMBOL ...] [--standalone]",
        "desc": """Results Analyst for NSE companies: what the company actually filed, quarter by quarter, from NSE
integrated filings (XBRL): revenue (interest earned for banks), profit attributable to owners, EPS, margin, YoY
and QoQ, the filing date, the next results board meeting, and a warning when a bonus or split makes EPS
incomparable. Use when the user says "results kaise aaye", "TCS Q2 results", "quarterly numbers", "profit growth",
"earnings", "when are results", "revenue of X".""",
        "body": """# nse-results

```bash
cd ~/nse-day-trader
python3 tools/results.py TCS                         # last 6 quarters, consolidated
python3 tools/results.py HDFCBANK --standalone
python3 tools/results.py TCS INFY --json
```

## Rules

- Integrated filings only (older NSE endpoints stop at Jan 2025). Say "not available" rather than estimate.
- Banks and NBFCs file interest income, not plain revenue: say so. When EPS crosses a bonus or split (HDFCBANK 1:1,
  Aug 2025), compare profit, not EPS.
""",
    },
    "nse-insider": {
        "hint": "deals [--min-cr 10] | pit SYMBOL | sast SYMBOL | watch",
        "desc": """Insider & Deals Tracker for NSE (replaces the US Pelosi tracker): the day's bulk and block deals
(same-day buy-and-sell round trips flagged), SEBI insider-trading (PIT) disclosures with mode and disclosure delay,
and SAST Reg. 29 holdings changes. Use when the user says "promoter ne kharida kya", "insider buying", "bulk
deals today", "block deals", "who bought X", "promoter selling", "big investors buying".""",
        "body": """# nse-insider

```bash
cd ~/nse-day-trader
python3 tools/insider.py deals                       # bulk, block and short deals (NSE)
python3 tools/insider.py deals --min-cr 25
python3 tools/insider.py pit INFY                    # insider trades disclosed, last 120 days
python3 tools/insider.py sast INFY                   # substantial acquisitions (Reg. 29)
python3 tools/insider.py watch                       # deals + insider trades for the watchlist and holdings
```

## Rules

- A client that bought AND sold the same stock the same day is a round trip (market making, arbitrage), not a
  position; only a real net position counts. ESOPs, gifts and off-market transfers are not market signals.
- These are public disclosures filed after the trade: they say what someone did, not what anyone will do.
""",
    },
    "nse-ipo": {
        "hint": "list | detail SYMBOL | rhp SYMBOL | gmp SYMBOL --gmp N --source '...' | apply | allotment | listing",
        "desc": """IPO Intel for NSE (mainboard and SME): the calendar, CONSOLIDATED NSE+BSE subscription by
category with NSE's update time, lot maths per category (retail, small and big NII), the T+3 dates, the RHP read
section by section (PDFKit + OCR), a GMP log recorded from at least two sources with their times, your
applications, allotment links and listing-day gains. Use when the user says "kaunsa IPO apply karu", "IPO
calendar", "GMP kya chal raha hai", "subscription status", "allotment hua kya", "listing gain", "RHP summary",
"upcoming IPOs", "should I apply" (give facts and risks, not a yes or no).""",
        "body": """# nse-ipo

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
""",
    },
    "nse-dashboard": {
        "hint": "[--port 8790]",
        "desc": """The local dashboard for the NSE toolkit: one page on Utkarsh's Mac with Today, Scanner, Trade,
IPOs, Insider & deals, News, Results, Evidence ("is the prediction working") and the Journal (mark suggestions
watching / applied / traded / skipped, notes, trades, IPO applications). Use when the user says "open the
dashboard", "show me everything", "frontend", "journal", "mark it as traded", "show my IPO applications".""",
        "body": """# nse-dashboard

```bash
cd ~/nse-day-trader && python3 app/server.py --port 8790     # then open http://127.0.0.1:8790
```

Port 8787 (the default) is used on this Mac by an unrelated program ("headroom proxy"), so use `--port 8790`;
a busy port prints that advice.

## Rules

- Local only (127.0.0.1); it reads the files the tools wrote and never fetches the network itself.
- Every change needs the page's random token and a same-origin request; buttons run only a fixed allow-list of tools.
- Approving an order or a paper fill is not possible from the dashboard: the yes stays in the chat or terminal.
""",
    },
    "nse-evidence": {
        "hint": "grade | backtest | blindtest | experiments",
        "desc": """Evidence for the NSE toolkit: is the prediction working? Forward grades of every suggestion
(intraday plan rule after 15:30; 1 and 5 sessions vs NIFTY 50), the backtest of the live rules on past sessions
(with exit variants and factor tables), sealed blind tests (predict from data up to a cutoff, commit, then check),
and the pre-registered experiments in EXPERIMENTS.md. Use when the user says "is the prediction working",
"prediction sahi hai kya", "success rate", "how did yesterday's picks do", "backtest", "blind test", "accuracy",
"what did we learn".""",
        "body": """# nse-evidence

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
""",
    },
    "nse-lab": {
        "hint": "history sync | lab run | show | picks [--style ID] [--record] | check",
        "desc": """Strategy Lab for Utkarsh's day-to-day investing choice: slower published styles (NIFTY index hold,
index + trend filter, NIFTY/gold/cash mix, low volatility 30, momentum 30, monthly momentum, 52-week-high breakout,
trend template) replayed on 20+ years of NSE's own daily data with Upstox delivery charges, compared with holding
NIFTYBEES, plus the SIP study. Use when the user says "which strategy is best", "low risk investing", "kam risk wala
option", "long term", "SIP", "momentum", "low volatility", "swing trading", "kaunsa style choose karun", "strategy
lab", "best model", "trust karne layak", or wants today's holdings of a style.""",
        "body": """# nse-lab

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
""",
    },
    "nse-portfolio": {
        "hint": "add SYMBOL --date D --qty N | --amount A --price P | sell ID | remove ID | list | refresh",
        "desc": """Utkarsh's own holdings: the delivery shares he bought (symbol, date, quantity or amount, price), what
they are worth at the latest NSE/BSE close, profit after Upstox charges, estimated tax (STCG 20% / LTCG 12.5% above
Rs 1.25 lakh), and a rule flag per holding (BUY MORE / HOLD / REVIEW with reasons). Use when the user says "I bought",
"maine liya", "add to my portfolio", "my holdings", "mera portfolio", "profit kitna hua", "should I sell", "kya bechu",
"buy hold sell", or shares a contract note.""",
        "body": """# nse-portfolio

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
""",
    },
    "nse-market": {
        "hint": "conditions build | today | readout | falls find | show [--id 2008-01]",
        "desc": """Where the Indian market stands and why it fell before: the market readout (the registered trend rule plus
valuation, VIX, breadth, fall from the high, FII flows and headline themes, each with what followed in the past), the
daily current-affairs log (market headlines tagged rbi_rates, oil, rupee, fii_flows, war, tariffs...), and the falls
log (every NIFTY fall and 7%+ dip since 2002 with researched causes, warning signs, what ended it and how each style
held up). Use when the user says "market kaisa hai", "should I buy now", "abhi invest karu", "is the market cheap",
"why did the market fall", "2008 crash", "what is happening in the market", "current affairs", "FII selling".""",
        "body": """# nse-market

```bash
cd ~/nse-day-trader
python3 tools/conditions.py build       # daily history 2002+ from stored NSE data
python3 tools/conditions.py today       # live snapshot: FII/DII flows, global cues, tagged market headlines
python3 tools/conditions.py readout     # the Buy / Hold / Wait readout with each rule's past record
python3 tools/falls.py find             # measure falls and dips, merge research/market_falls.json causes
python3 tools/falls.py show [--id 2026-01]
```

## How to talk about it

1. Only the trend rule (EXP-11) has a registered test; everything else is context with its past record. Market-timing
   signals mostly fail out of sample (Welch & Goyal): never present a readout as a forecast.
2. NIFTY P/E percentiles use 2021-03-31 onward only (NSE moved to consolidated earnings that day: 40.4 -> 33.2).
3. Causes come from research/market_falls.json with sources; a new fall gets researched (dated sources) before its
   cause is stated. Never invent a cause.
""",
    },
    "nse-rank": {
        "hint": "dev | heldout (once) | show | picks [--top 10]",
        "desc": """The monthly stock ranking model (EXP-13): 9 price signals ranked across the 500 most traded NSE shares,
five fixed variants (momentum, fixed-sign composite, ridge, boosted stumps, ensemble), learned 2003-2018 and tested
once on 2019 onward, with three protection overlays. Use when the user says "prediction model", "best model", "which
stocks to buy this month", "top 10 stocks", "kaunse stock lu", "ranking", "ML model", "machine learning".""",
        "body": """# nse-rank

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
""",
    },
    "nse-hourly": {
        "hint": "(no arguments) | --show | --no-network",
        "desc": """The hourly plan-of-action check: re-values Utkarsh's holdings with the latest prices, checks each one
against its rule flags, exit idea, big moves and new NSE filings, and adds the market trend rule, today's Under-Rs-150
ideas and IPOs bidding today, as a short plain "plan for this hour" (dashboard Today tab). Use when the user says
"hourly check", "what should I do now", "abhi kya karu", "plan of action", "check my portfolio", or when a schedule
runs it (every market hour, 10:00-15:00 IST, task nse-live-hourly in the Claude app).""",
        "body": """# nse-hourly

```bash
cd ~/nse-day-trader
python3 tools/hourly.py               # one check -> data/hourly/latest.json and .md (+ the day's log)
python3 tools/hourly.py --show        # the latest plan without a new check
```

## Rules

1. Read the plan back in plain words: urgent items first (below the exit idea, a big move, a new filing, a rule
   review), then market, ideas and IPOs. Give each item's reason as the tool states it.
2. Signals are rules with past records, not advice. Never say "buy now" or "sell now"; say what the rule says and
   why. Nothing here places orders, and a schedule never approves or places anything.
3. Holdings come from My portfolio (typed in, or `python3 tools/holdings.py import FILE` for an Upstox report).
""",
    },
    "nse-routine": {
        "hint": "open | close [--force] [--no-backtest]",
        "desc": """The daily NSE routine: the pre-open brief (scan, news, deals, global cues, FII/DII flows) and the
after-close review (grades, what went wrong with context, forward vs backtest, weekly backtest refresh, proposals
that need Utkarsh's decision). Use when the user says "morning brief", "subah ka brief", "pre-market", "end of day
review", "kal ka review", "what went wrong today", "daily report", or when a schedule runs it.""",
        "body": """# nse-routine

```bash
cd ~/nse-day-trader
python3 tools/routine.py open                        # about 08:45 IST; stops by itself on NSE holidays
python3 tools/routine.py close                       # after 15:45 IST (16:00 is a good schedule time)
python3 tools/routine.py open --force                # run on a non-trading day too
```

Writes data/reviews/<date>-open.md / -close.md (+ .json). The schedules are set up in the master account (Utkarsh's
decision): Monday-Friday 08:45 and 16:00 IST.

## When run by a schedule

- Summarise the review for Utkarsh in plain words: what was suggested, what the rule would have done, the
  evidence so far, and any proposal (with its sample sizes).
- Never place, approve or paper-fill anything.
- Code changes: bug fixes, data sources, labels and tests are fine (tests pass, one git commit each, a line in
  HANDOFF.md section 8). Trading rules (entry, exit, filters, sizing, limits), "paper" and the yes gate change only
  when the review shows "PROPOSE" for that change AND Utkarsh approves it.
""",
    },
    "nse-setup": {
        "hint": "[--budget N] [--no-network]",
        "desc": """Setup and doctor for the NSE toolkit: creates config.json and the locked-down Upstox token file if
missing, then tests every data source (Upstox public and token, NSE session and archives, Yahoo, Google News),
the journal, the universe, the PDF reader and the dashboard port. Use when the user says "set it up", "check
everything", "is my Upstox token working", "my token is ready", "doctor", "setup karo", "kuch kaam nahi kar
raha".""",
        "body": """# nse-setup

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
""",
    },
}


def frontmatter(name, s):
    desc = " ".join(s["desc"].split())
    return "---\nname: %s\ndescription: >-\n%s\nargument-hint: \"%s\"\n---\n" % (
        name, "\n".join("  " + line for line in wrap(desc, 110)), s["hint"])


def wrap(text, width):
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w) if cur else w
    if cur:
        lines.append(cur)
    return lines


def build():
    if os.path.isdir(PLUGIN):
        shutil.rmtree(PLUGIN)
    os.makedirs(os.path.join(PLUGIN, ".claude-plugin"))
    manifest = {"name": "nse-day-trader", "version": VERSION,
                "description": "NSE (India) day-trading and IPO toolkit for Utkarsh: scanner, news, entry, exit, Time "
                               "Machine, sizing, risk, tickets (paper by default), alerts, results, insider and "
                               "bulk/block deals, IPO intel, the dashboard, daily routine, evidence and the Strategy Lab (slower investing styles on 20+ years of NSE data). Long-only "
                               "intraday, cash segment; no tool places an order. Runs the code in ~/nse-day-trader.",
                "author": {"name": "Utkarsh"}, "license": "MIT",
                "keywords": ["nse", "india", "day-trading", "ipo", "upstox", "paper-trading", "opening-range-breakout"]}
    with open(os.path.join(PLUGIN, ".claude-plugin", "plugin.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
        fh.write("\n")
    for name, s in SKILLS.items():
        d = os.path.join(PLUGIN, "skills", name)
        os.makedirs(d)
        with open(os.path.join(d, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write(frontmatter(name, s) + "\n" + s["body"].rstrip() + "\n\n" + HOW_TO_RUN + "\n" + SAFETY)
    with open(os.path.join(PLUGIN, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("# nse-day-trader plugin\n\n%d skills (nse-*). Built by tools/build_plugin.py from the texts in that "
                 "file; do not edit here. The code they run lives in ~/nse-day-trader.\n\n%s\n" % (
                     len(SKILLS), "\n".join("- %s: %s" % (n, " ".join(s["desc"].split())[:110]) for n, s in SKILLS.items())))
    with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as fh:
        lic = fh.read()
    with open(os.path.join(PLUGIN, "LICENSE"), "w", encoding="utf-8") as fh:
        fh.write(lic)
    return manifest


def package(path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, _, files in os.walk(PLUGIN):
            for f in sorted(files):
                if f == ".DS_Store":
                    continue
                full = os.path.join(base, f)
                zf.write(full, os.path.relpath(full, PLUGIN))
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip", help="also write the installable .plugin archive here")
    a = ap.parse_args()
    m = build()
    print("Wrote plugin/ (%s %s, %d skills)." % (m["name"], m["version"], len(SKILLS)))
    if a.zip:
        print("Packaged %s (%d bytes)." % (package(a.zip), os.path.getsize(a.zip)))
    return 0


if __name__ == "__main__":
    _boot.run(main)
