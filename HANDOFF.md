# HANDOFF PROMPT: nse-day-trader (continue from here)

Paste this whole file to the next agent (Claude Code / Cowork / any coding agent). It is the complete state of the
project as of **Saturday 2026-10-24, ~17:30 IST**. Work in the folder **`/Users/utkarshverma/nse-day-trader`** on
Utkarsh's Mac (macOS, Python 3.13 at /Library/Frameworks/Python.framework, also /usr/bin/python3 3.9; Homebrew
present; `pdftotext` NOT installed). Standard library only (no pip installs) unless Utkarsh agrees.

---

## 1. What Utkarsh asked for (requirements, in his words condensed)

1. Port the US "Day Trader" Claude skill pack to the **Indian market (NSE)**: "make a copy for indian market as well".
2. **Live data of all stocks** (chosen source: **Upstox**). Free delayed data until his Upstox token exists.
3. **IPO intel**: calendar + live subscription (mainboard + SME), **GMP** (grey market premium, unofficial, with
   warnings), **RHP/DRHP breakdown** (financials, use of proceeds, valuation vs peers, risks), **allotment + listing
   tracking**. (All four were selected.)
4. Scope chosen: **all 11 skills ported + a new IPO skill**. Pelosi tracker -> Indian insider/bulk/block deals;
   SEC filings -> NSE announcements/results. Trading style chosen: **long-only intraday, cash segment** (no F&O,
   no shorting).
5. "Manage the whole pipeline correctly and do not miss anything that might give wrong analysis, be very careful,
   100% attention in each step."
6. **A frontend (dashboard)** so he keeps intel about everything, saved permanently, **including which suggestions he
   applied to / traded** (journal). Everything saved on his Mac.
7. Everything lives in one folder on his Mac (`~/nse-day-trader`) so he can use it from anywhere.
8. He asked about REA (github.com/morluto/rea). Answered: REA is a binary/decompiler MCP (Ghidra/Hopper); its own
   SKILL.md says "Skip REA for ordinary source-repository analysis". The day-trader repo is full Python source, so REA
   was not used or installed. Do not install it unless he asks for binary/firmware work.

Preferences (from his profile): call him **Utkarsh**; direct, output-focused, honest assessments over validation.

---

## 2. Reference repos used

| Repo | Use |
|---|---|
| **github.com/Jakeschincariol/day-trader-skill** (MIT, Jake Schincariol, v2.0.0) | The original 11-skill US pack. Every algorithm was read line by line and ported: scanner (universe filter, daily setups, 2-stage ORB), entry timer (closed-bar ORB/level trigger), exit planner (stop/target rules), Time Machine (Monte Carlo + history replay + verdict), budget sizing, risk checks with order fingerprints, broker tickets with explicit-yes parsing, alerts, news, analyst, Pelosi PTR tracker. Keep its MIT notice (LICENSE in project). Already installed for Utkarsh in Cowork as a plugin (`day-trader-skill.plugin`, repackaged with skills under `skills/`). |
| github.com/morluto/rea | Reviewed only (see above). Not used. |
| github.com/Bhala-Srinivash/nse-trading-skills | Seen in research (9 markdown-only NSE skills using Groww MCP). Not used as code. |
| Upstox docs (upstox.com/developer/api-documentation, llms.txt) | Endpoint shapes, analytics token, rate limits, order v3, sandbox, IPO/news/fundamentals APIs. |

---

## 3. Verified facts about the data sources (tested from Utkarsh's Mac on 2026-10-24)

**Network:** The Cowork cloud sandbox is BLOCKED (403 proxy) from NSE, Yahoo, Upstox, Google News. The Cowork
"device_bash" Linux VM also has NO network to these hosts. Only Utkarsh's **native Mac shell** works (Cowork reaches it
via the Desktop Commander plugin `start_process`, or he runs Terminal). So: write files via device_bash (folder mounted
at `$HOME/mnt/nse-day-trader`) or Desktop Commander; RUN network code via Desktop Commander / Terminal.

**Python TLS on his Mac:** python.org Python lacks CA certs; `ndt/net.py ssl_context()` falls back to certifi (installed
in his 3.13) or `/etc/ssl/cert.pem`. Never disable verification.

**NSE website API (www.nseindia.com/api/...)**: works with a cookie session (visit home page first) and an honest UA
`nse-day-trader/1.0 (personal research tool)`; a full Chrome UA string gets 403 (Akamai checks UA vs TLS
fingerprint). `Accept-Encoding: gzip, deflate` only (urllib cannot do brotli). Pace >= 1 s. Working endpoints:
- `ipo-current-issue` (mainboard current; **noOfTime here is NSE-ONLY bids**), `all-upcoming-issues?category=ipo`,
  `public-past-issues` (1,483 rows incl. SME with securityType "SME", listingDate, issuePrice),
  `ipo-detail?symbol=X&series=EQ` -> `issueInfo.dataList` (price band, lot, issue size text, registrar, UPI cut-off,
  **RHP zip** `nsearchives.nseindia.com/content/ipo/RHP_<SYM>.zip`, **RATIOS zip** (newspaper price-band ads ET/MT/TOI
  PDFs, ~8 MB each, contain basis-of-issue-price/peer table), anchor report), `bidDetails` (NSE-only),
  **`activeCat` = consolidated NSE+BSE subscription by category** (same as `ipo-active-category?symbol=X`, which also
  has `updateTime`), `demandGraph` (NSE) vs `demandGraphALL` (all).
  **TRAP:** Jio Platforms (JPL, 21-23 Oct 2026, Rs 1065-1119, lot 12): NSE-only total 12.45x vs consolidated 22.19x.
  Always use consolidated (`activeCat`) and label it.
- SME current issues: `ipo-current-issue?category=sme` returns the same mainboard list; `emerge-current-issue` and
  `sme-current-issue` 404; `all-upcoming-issues?category=sme` returns `{}`. **SME current/upcoming must come from the
  Upstox IPO API (`issue_type=sme`) once the token exists**, or past-issues for listed SME.
- `holiday-master?type=trading` (key "CM" = equity), `marketStatus`,
  `corporate-announcements?index=equities&symbol=X[&from_date=DD-MM-YYYY&to_date=...]` (fields an_dt, desc, attchmntText,
  attchmntFile, sort_date, seq_id; date params not yet verified),
  `event-calendar?index=equities[&symbol=X]` (board meetings: purpose "Financial Results...", date "25-Oct-2026"),
  `corporates-pit?index=equities&symbol=X` (date-range-only query returned empty; per-symbol works; fields acqName,
  personCategory, acqMode, secAcq, secVal, buyValue, sellValue, acqfromDt, acqtoDt, date, afterAcqSharesPer, xbrl),
  `corporate-sast-reg29?index=equities&symbol=X`, `snapshot-capital-market-largedeal` (BULK/BLOCK/SHORT_DEALS_DATA:
  buySell, clientName, date, name, qty, symbol, watp),
  **`integrated-filing-results?index=equities&symbol=X&type=Integrated%20Filing-%20Financials`** (current results; 20
  rows/page with size/page/totalCount; pagination param not yet verified; fields qe_Date, broadcast_Date, consolidated,
  type_Sub Original/Revised, xbrl, ixbrl).
  **TRAPS:** `corporates-financial-results` and `results-comparision` stop at Jan 2025 (stale "latest" results).
  `quote-equity` returns 403 (not needed). `historical/bulk-deals` 503.
- Integrated-filing XBRL (XML) parsed OK: contexts OneD (quarter), FourD (YTD); tags RevenueFromOperations, OtherIncome,
  Income, Expenses, ProfitBeforeTax, ProfitLossForPeriod, Basic/DilutedEarningsLossPerShareFrom...; values in rupees
  (decimals -7). TCS Q2 FY27 (Jul-Sep 2026) consolidated: revenue 73,188 cr, PAT 13,934 cr, EPS 38.37.
- `nsearchives.nseindia.com/content/equities/EQUITY_L.csv` (2,613 rows; series EQ 2,359, BE 221, BZ 33; column names
  have leading spaces), `bulk.csv`, `block.csv` work without cookies.
- BSE API (`api.bseindia.com`) returns 403 Access Denied: not used.

**Upstox public (no auth):** `assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz` (82,013 instruments;
NSE_EQ EQ 2,717 incl. ETFs; **tick_size is in PAISE**: 1/5/10/50/100/500 -> Rs 0.01/0.05/0.10/0.50/1/5; RELIANCE
tick 10 = Rs 0.10; NSE_FO FUT rows give `underlying_symbol` = F&O stocks), `api.upstox.com/v2/market/holidays`
(2026 list incl. SPECIAL_TIMING: 2026-02-01 Budget Sunday 09:15-15:30, **2026-11-08 Muhurat 14:20-15:30**),
`/v2/market/timings/{date}`. TATAMOTORS no longer exists (demerged: TMPV, TMCV).

**Upstox with token (NOT yet tested; Utkarsh's account is "under review", up to 4 working days, expected by ~29 Oct):**
Use the **Analytics Token** (account.upstox.com/developer/apps -> Analytics -> Generate; 1 year; GET only; no static IP
for market data/historical/news/IPO; cannot place orders). Endpoints coded in `ndt/upstox.py`: v2 full quotes (500
keys; response map keyed "NSE_EQ:SYMBOL", use `instrument_token`; prev close = last_price - net_change; circuit
limits), v3 LTP (`cp` = prev close), v3 intraday candles `/v3/historical-candle/intraday/{key}/minutes/{n}`, v3 historical
`/v3/historical-candle/{key}/{unit}/{n}/{to}/{from}` (minutes 1-15: max 1 month per call, data from Jan 2022), v2 news
(30 keys, 7 days), v2 ipos + ipos/{id} (timeline: allotment/refund/listing dates, registrar, rhp/drhp url, listing_price,
**total_subscription only**), v2 fundamentals income-statement (by ISIN, crore). Candle = [ISO ts +05:30 at START,
o,h,l,c,v,oi]; order of list undocumented -> always sort. Rate limits: 50/s, 500/min, 2000/30 min (guard at 1,800 in
`data/state/upstox-usage.json`). Orders: v3 place `api-hft.upstox.com/v3/order/place`; since **1 Apr 2026 SEBI/NSE
require a registered static IP for API orders**; market orders via API need `market_protection`. Decision: **the
toolkit never places live orders**; paper by default; live = user places in Upstox app; tool records results.

**Yahoo (.NS) free, unofficial:** UA `Mozilla/5.0 (compatible; nse-day-trader/1.0)` works; full Chrome UA got 429.
Measured on 60 days of RELIANCE 5m bars: 09:15 bar volume 0 on 58/60 days (treat as None); 15:20 bar empty 57/60;
15:25 bar = official close (VWAP of 15:00-15:30) with the whole closing volume; so **drop bars starting >= 15:15**;
float noise -> round to paisa; `chartPreviousClose` = close before the RANGE (only valid for range=1d). Spark: 20
symbols/request, closes only, `regularMarketVolume` = session volume. Daily close matched Upstox (RELIANCE 1,190.00 on
23 Oct 2026).

**Google News RSS** (`news.google.com/rss/search?q=...&hl=en-IN&gl=IN&ceid=IN:en`) works; titles end " - Source".

**Market facts used:** NSE normal 09:15-15:30 IST (75 five-minute bars), pre-open 09:00-09:08; IST fixed UTC+5:30.
Upstox auto square-off: 15:10 (F&O stocks) / 15:25 (others), fee ~Rs 88.50 -> default flat_by **15:05**.
Upstox equity intraday charges (help article 257381, read 2026-10-24): brokerage min(Rs 20, 0.1%) per executed order;
STT 0.025% sell; NSE txn 0.00307% both sides; SEBI Rs 10/crore; IPFT Rs 0.01/crore; stamp 0.003% buy; GST 18% on
brokerage+txn+SEBI+IPFT. Budget 2026-27 changed only F&O STT. IPO retail cap Rs 2 lakh; UPI mandate cut-off on the last
day (5 PM; 7 PM for JPL).

---

## 4. Architecture (what exists in `~/nse-day-trader`)

```
ndt/                 shared library (stdlib only)
  util.py            paths (ROOT, data/, data/state, data/cache, secrets/), NDTError, atomic JSON, inr() Indian
                     grouping, to_tick()/on_tick() exact Decimal tick rounding, load_config() (config.json over
                     config.example.json)
  net.py             TLS context fix, paced GET with retries, NSE cookie session (nse().api(path, referer),
                     nse().archive(url))
  clock.py           IST clock, NSE sessions (regular/special), holidays from Upstox API cache (weekly) with embedded
                     2026 fallback (verified vs NSE CM list), market_status(), next_session_start()
  instruments.py     universe = Upstox NSE_EQ EQ joined with NSE EQUITY_L (ETFs out) -> data/universe.json
                     (symbol, name, isin, key, tick Rs, lot, freeze_qty, fno); lookup() refuses BE/BZ/SM/ST/ETF with reasons
  upstox.py          token from secrets/upstox.json {"analytics_token": "..."} or env UPSTOX_ANALYTICS_TOKEN; never
                     printed; GET-only client (quotes, ltp, intraday, historical, news, ipos, ipo_detail, income_statement)
  yahoo.py           chart/spark for .NS with the quirks above handled
  bars.py            day_bars() (Upstox if token else Yahoo; closed on-grid bars only; slot 0 = 09:15), history_5m(),
                     full_sessions() (complete through a slot), offline file load/save
  costs.py           Indian intraday round-trip charges (config "charges" can override)
  quotes.py          latest prices (Upstox full quote w/ circuits, else Yahoo) -> data/prices.json (IST times)
  journal.py         SQLite data/journal.db: suggestions (kind, symbol, title, details, as_of, status new/watching/
                     applied/traded/skipped/closed, note, outcome), trades (paper/live, entry/exit/charges/pnl),
                     ipo_applications (category, lots, amount, status planned/applied/allotted/.../sold, listing
                     prices, pnl, gmp_at_apply), notes; stats()
tools/  (each: python3 tools/X.py --help; _boot.py adds ROOT to sys.path)
  scan.py            universe | daily (Yahoo spark 3mo closes: breakout_20d, bull_flag, reclaim_ma20, oversold,
                     oversold_bounce; min price Rs 50, min turnover Rs 10 cr) | orb (stage 1 Yahoo spark 5m, stage 2
                     Upstox/Yahoo candles, top 200 by turnover) -> data/watchlist.json + journal
  entry.py           check/watch/watchlist: first CLOSED bar above OR high (09:15-09:30) or --level; window
                     no_entries_before 09:30 / no_entries_after 14:30; -> data/entry.json + journal
  exit.py            plan/show: stops or-mid/or-low/price/pct/atr rounded DOWN to tick; targets nR/price to nearest
                     tick; refuses risk < 0.05% or < 2 ticks; charges + net reward:risk for the max-loss size;
                     flat_by 15:05 -> data/plan.json
  timemachine.py     run: 10,000 replays (seed 19) from ~60 complete sessions (complete 09:15 -> --until, default
                     flat_by), history replay of the same ORB rule, verdict judged AFTER charges (break-even share =
                     loss/(win+loss) in rupees), Yahoo replays capped at 15:10 -> data/timemachine.json
  size.py            five limits incl. max loss = qty*risk + charges; position cap; max order; cash (no margin);
                     refuses net r:r < min -> data/orders.json (one intraday trade: qty, type, product I, stop_loss,
                     take_profit, instrument_key, plan)
  check.py           risk PASS/BLOCK incl. tick validity, universe/series, charges-inclusive loss, net r:r, daily loss,
                     trades/day, IST window, special sessions, circuit limits (needs Upstox quotes), duplicates;
                     fingerprint over (symbol, side, qty, type, product, validity, limit_price, stop_loss, take_profit)
                     -> data/state/risk.json
  ticket.py          show/approve(explicit yes parser)/decline/paper-fill/paper-check/result/fill/flatten/log.
                     Paper: entry at latest quote; exits by walking 1m (Upstox) or 5m (Yahoo) candles, stop first,
                     gaps fill at the open, flat_by at that bar's open; charges off; journal + data/portfolio.json.
                     Live: shows the 3 Upstox-app orders (BUY MIS, SL-M stop, LIMIT target; cancel the other one).
  alerts.py          clock | quote --write | add (--from-plan, --above/--below/--pct, --at, --opening-bell) | check |
                     list | reset   (rules data/alerts.json, state data/state/alerts.json)
  news.py            NSE announcements (+important flag), Google News, Upstox news (token), NSE event calendar
                     (results inside the trade), moves vs previous close -> data/news.json
  results.py         NSE integrated-filing XBRL per quarter: revenue, profit (owners), EPS, margin, YoY/QoQ; next
                     results date -> data/results/<SYM>.json + journal
  insider.py         deals (bulk/block/short, >= Rs 10 cr or watched) | pit SYMBOL | sast SYMBOL | watch -> data/insider.json
config.example.json  defaults (Rs): budget null (must set), cash_buffer 10%, max_position 50%, max_order 2,00,000,
                     min_order 1,000, max_loss_per_trade 500, max_daily_loss 1,500, 3 trades/day, min_reward_risk 1.0
                     after charges, entries 09:30-14:30, flat_by 15:05, circuit_buffer 2%, paper true, product I
LICENSE              MIT incl. original copyright (Jake Schincariol) + this port
HANDOFF.md           this file
tests/fixtures/probe real NSE/Upstox/Yahoo/Google responses captured 2026-10-24 (use for offline tests)
```

**Status of code:** all modules and tools above are WRITTEN and compile (`python3 -m py_compile`). Tested OK on the Mac
(2026-10-24 17:13 IST): `alerts.py clock` (NSE closed, next open 2026-10-26 09:15), `scan.py universe` (2,361 series-EQ
stocks; 356 ETFs/non-equity dropped; 213 with F&O), `scan.py daily --limit 60` (10 hits; ADANIENT 2,477.00 matches
Upstox's screen). Everything else has **NOT yet been run end-to-end**: expect small bugs.

---

## 5. What is NOT done yet (do these next, in order)

1. **Run and debug every tool on the Mac** (via Desktop Commander `start_process` with `cd ~/nse-day-trader && python3
   tools/...`). Order: `scan.py universe` -> `alerts.py clock` -> `scan.py daily --limit 100` -> `scan.py orb --at 10:00
   --now "2026-10-23 10:00"` (replay Friday) -> `entry.py check RELIANCE --now "2026-10-23 10:00"` -> `exit.py plan
   --write` -> `timemachine.py run` -> set a budget in config.json -> `size.py --write` -> `check.py --now ...` ->
   `ticket.py show` -> `news.py --symbols RELIANCE TCS` -> `results.py TCS` -> `insider.py deals` / `pit INFY`.
   Verify numbers by hand against the probe fixtures (e.g., JPL consolidated 22.19x, TCS Q2 revenue 73,188 cr).
   Check: `corporate-announcements` date params; integrated-filing pagination param; Yahoo `--now` replay of a past day
   uses range=5d.
2. **Build `tools/ipo.py`** (not written yet): `list` (NSE current + upcoming + past; Upstox IPO list incl. SME when
   token; write data/ipo.json; journal kind "ipo"), `detail SYM` (parse issueInfo: price band, lot, min amount, retail
   max lots under Rs 2 lakh, sHNI Rs 2-10 lakh / bHNI > Rs 10 lakh, dates, registrar, links; **consolidated** category
   subscription from `ipo-active-category` with updateTime; Upstox timeline), `rhp SYM` (download RHP/RATIOS zips to
   data/ipo/<SYM>/, extract text with pdftotext if installed (`brew install poppler`), else let Claude read the PDF
   pages; summarise financials, objects of issue, OFS vs fresh, promoter holding pre/post, peer P/E from "Basis for
   Offer Price", key risks), `gmp SYM --gmp N --source "site, time"` (MANUAL record from >= 2 web sources found by the
   agent at run time; store history; est. listing = upper band + GMP; warn: unofficial, unregulated, volatile, not a
   forecast), `apply` (record application to journal: category, lots, amount, via; never store PAN/UPI ID), `allotment
   SYM` (show registrar site link + allotment date; user checks with PAN himself), `listing SYM` (listing-day
   open/close vs issue price from Upstox/Yahoo daily; update journal application P&L). Retail odds note: if retail is
   X times subscribed, with 1-lot applications about 1 in X get a lot (real odds are better when many applied for more lots).
3. **Build the dashboard `app/server.py` + `app/index.html`** (stdlib `http.server`, bind 127.0.0.1:8787 only, random
   session token + Origin check for POSTs, no external JS/CSS so it works offline). Tabs: Today (market clock, token
   status, data freshness), Scanner (watchlist), Trade (entry/plan/timemachine/orders/risk/tickets, paper P&L), IPOs
   (list, consolidated subscription bars, GMP history, RHP notes, **Apply** button -> ipo_applications, allotment/listing
   status), Insider & deals, News, Results, **Journal** (all suggestions with status buttons new/watching/applied/
   traded/skipped + note + outcome; trades table; IPO applications; stats: win rate, net P&L after charges). Buttons that
   run tools must use an allow-list of commands (subprocess, no shell). Rupee sign + Indian grouping. Light/dark.
4. **`tools/setup.py`** (doctor): create config.json from the example (ask budget), create `secrets/upstox.json` with
   `{"analytics_token": "PASTE_YOUR_TOKEN_HERE"}` and chmod 600, test each source (NSE, Upstox public, Upstox token,
   Yahoo, Google), print what works. Add `.gitignore` (secrets/, data/).
5. **Tests** in `tests/` (unittest, offline): clock (holidays, special sessions), to_tick, costs (hand-computed example),
   yahoo quirks (fixture y_reliance_60d5m.json), ORB evaluate, exit compute, timemachine determinism (seed), size limits,
   check fingerprints/blocks, parse_yes, XBRL parse (fixture xbrl_intfil_tcs.xml), IPO consolidated vs NSE-only.
6. **Cowork plugin `nse-day-trader.plugin`** (`plugin/` folder): 12 skills (nse-scanner, nse-news, nse-entry, nse-exit,
   nse-timemachine, nse-budget, nse-risk, nse-broker, nse-alerts, nse-results, nse-insider, nse-ipo) + a "nse-dashboard"
   note. Each SKILL.md: trigger phrases, the exact commands, **run on Utkarsh's Mac via Desktop Commander start_process
   (`cd ~/nse-day-trader && python3 tools/...`) because the cloud and the VM cannot reach NSE/Yahoo/Upstox**, rules
   (never place orders, explicit yes, paper default, data labelled live/delayed, consolidated IPO subscription, GMP is
   unofficial), and the same safety section as the original. Package: `cd plugin && zip -r /tmp/nse-day-trader.plugin .`
   then deliver with SendUserFile.
7. When Utkarsh's Upstox account is approved: he pastes the Analytics Token into `secrets/upstox.json`; then test every
   Upstox path (quotes map keys, candle order, intraday endpoint during market hours, IPO API SME list, news, fundamentals)
   and fix field-name assumptions.

---

## 6. Rules the next agent must keep (accuracy first)

- Never present delayed data as live; every output names its source (Upstox live / Yahoo delayed / NSE) and time (IST).
- IPO subscription: consolidated (NSE+BSE) only, with NSE's update time. GMP is unofficial; never a forecast.
- Results: use integrated filings only; say "derived"/"not available" instead of guessing; banks file interest income.
- All prices on the stock's tick; stops round away from the entry; charges included in max loss and in verdicts.
- No orders are ever placed by the tools; paper by default; live orders only by Utkarsh in the Upstox app after
  nse-risk PASS + his explicit yes. Never ask for, print or store passwords, PAN, UPI IDs or tokens in chat.
- Not financial advice; most day traders lose money; say it once, plainly.
- Utkarsh prefers direct, honest, output-focused updates.

---

## 7. PLAN OF ACTION AND DECISIONS: follow these exactly (do not redesign)

The goal is to continue the same build, not start a different one. Keep every decision below unless Utkarsh changes
it. If something here turns out to be wrong when tested, fix it the smallest way and record the change in section 8.

### 7.1 How to work on this project (environment workflow)

- **Where code lives:** `~/nse-day-trader` on Utkarsh's Mac is the single source of truth. Do not keep a second copy
  that can drift.
- **Editing files:** either (a) the Cowork Linux VM shell (`device_bash`), where the folder is mounted at
  `$HOME/mnt/nse-day-trader` (Python 3.10, NO network, cannot delete files), or (b) Desktop Commander tools
  (`write_file`, `edit_block`, `start_process`) which run natively on macOS. Edit in place with a short Python
  read-modify-write or `sed -i ''` (macOS sed), never by retyping a whole file from earlier tool output.
  The previous session wrote code in its cloud workspace and synced it as a tarball
  (`/mnt/user-data/outputs/x.tgz` -> `device_commit_files` to `~/nse-day-trader/.sync/` -> `tar xzf` via Desktop
  Commander). Use that only for big multi-file writes.
- **Running anything that needs the network:** ONLY via Desktop Commander `start_process` on the Mac:
  `cd ~/nse-day-trader && python3 tools/<tool>.py ...` (Python 3.13). The cloud sandbox and the VM are blocked from
  NSE/Yahoo/Upstox/Google.
- **Offline tests** can run in the VM (`device_bash`, Python 3.10) against `tests/fixtures/probe/`. Set
  `NDT_OFFLINE=1` so clock/instruments do not try the network.
- **Python compatibility:** must run on Python 3.9+ (no `match`, no `X | Y` type hints, no 3.11-only APIs). Standard
  library only. `certifi` is optional (used only if present).
- Time of writing: market closed (Saturday). Next session Monday 2026-10-26 09:15 IST. Live intraday paths (ORB at
  09:35+, entry watch, paper-check) can only be truly tested during market hours; before that use `--now` replays of
  Friday 2026-10-23.

### 7.2 Conventions every tool follows (keep them identical in new tools)

- File header docstring = the user manual: commands, rules, sources, exit codes. `--help` must be enough.
- `import _boot` first; end with `if __name__ == "__main__": _boot.run(main)`. `main()` returns 0/1. Errors are raised
  as `NDTError("plain words")` -> printed as one line `tool.py: message`, exit 1. No tracebacks for expected failures.
- Common flags: `--now "YYYY-MM-DD HH:MM"` (IST, pins the clock), `--json` (machine output), `--write` (save the data
  file), `--source auto|upstox|yahoo` where data is fetched, `--offline PATH` where a saved file can replace the network.
- Time: naive IST `datetime` internally (`ndt.clock`: `now_ist()`, `parse_now()`, `ist_of_ts()`, `ist_of_iso()`).
  Strings: `"YYYY-MM-DD HH:MM:SS"` (+ " IST" in human output). Never use the computer's local time zone.
- Money: float rupees; CLI shows `inr(x)` -> "Rs 12,34,567.89"; the dashboard shows the rupee sign with Indian
  grouping. Prices always via `to_tick(price, tick, "down"|"up"|"nearest")`; `tick` from `instruments.lookup(sym)["tick"]`.
- Every human output names its data source and time ("Upstox, live" / "Yahoo, free, can lag" / "NSE filing").
- Writes are atomic (`util.write_json`). Data files live in `data/`; state in `data/state/`; caches in `data/cache/`.
- **Journal:** every tool that suggests something calls
  `journal.record_suggestion(kind, symbol, title, details_dict, source, as_of)`. `as_of` MUST be the data time the
  suggestion is about (so re-running a tool does not duplicate rows; unique key = kind+symbol+as_of). Kinds in use:
  `scan_daily`, `scan_orb`, `entry`, `results`, `deal`, `insider`; add `ipo` (one row per IPO per status change, as_of =
  "SYMBOL issue-dates") and `news` only for important filings. Status values: new, watching, applied, traded, skipped,
  closed. Paper/live trades go to `journal.add_trade`; IPO applications to `journal.add_ipo_application`.

### 7.3 Data file contracts (producer -> consumers). Keep these shapes.

| File | Producer | Consumers | Key fields |
|---|---|---|---|
| data/universe.json | scan.py universe (auto daily) | all | rows[{symbol,name,isin,key,tick,lot,freeze_qty,fno}], counts, as_of |
| data/watchlist.json | scan.py daily/orb | entry watchlist, news, insider, dashboard | mode, as_of, source, hits[{symbol,setups,price,...}] |
| data/entry.json | entry.py --write | exit.py | symbol, status, time ("9:35 AM"), bar_index, price, opening_range{high,low,minutes}, source |
| data/plan.json | exit.py --write | timemachine, size, alerts, news | symbol,date,entry,entry_time,entry_bar,stop,stop_rule,target,target_r,risk_per_share,reward_risk,tick,flat_by,charges{} |
| data/timemachine.json | timemachine.py --write | dashboard | plan, mc{p_target,p_stop,p_neither,bands...}, net{qty,win_net,loss_net,avg_net_R,break_even_share}, history, verdict |
| data/orders.json | size.py --write / ticket flatten | check, ticket | orders[{symbol,side,qty(str),type,product:"I",validity,limit_price?,stop_loss,take_profit,instrument_key,why,plan}] |
| data/state/risk.json | check.py | ticket | date, results[{fingerprint,verdict,reasons,kind,max_loss...}] |
| data/state/broker.json | ticket.py | check, dashboard | orders[] log: approved/declined/placed/filled with date, fingerprint, reply, fill_price |
| data/portfolio.json | ticket.py fills | check, size, news | cash, positions[{symbol,qty,avg_price}], mode |
| data/prices.json | quotes.write (alerts quote/check) | size, check | prices{SYM:p}, detail{SYM:{time_ist,fetched_ist,prev_close,upper_circuit,lower_circuit,source}} |
| data/alerts.json, data/state/alerts.json | alerts.py | alerts, dashboard | rules[], rung{} |
| data/news.json | news.py | dashboard | moves[], events[], items[], errors[] |
| data/results/<SYM>.json | results.py | dashboard | quarters[{quarter_end,revenue,profit,eps_diluted,*_yoy,*_qoq}], next_results |
| data/insider.json | insider.py | dashboard | deals{as_of,rows}, pit{SYM:{rows}}, sast{} |
| data/ipo.json (TO BUILD) | ipo.py | dashboard | see 7.5 |
| data/journal.db | ndt/journal.py | dashboard, all | tables suggestions, trades, ipo_applications, notes |
| secrets/upstox.json | Utkarsh (by hand) | ndt/upstox.py | {"analytics_token": "..."} chmod 600 |

### 7.4 Decision log (why things are the way they are)

1. **Live data = Upstox Analytics Token** (read-only, 1 year, no static IP for market data). Free fallback = Yahoo
   (+ NSE for filings). `source="auto"` picks Upstox when the token exists.
2. **No tool ever places a live order.** Reasons: Analytics Token cannot trade; SEBI/NSE static-IP rule for API
   orders since 1 Apr 2026; safety. Paper trading is the default (`"paper": true`). Live = Utkarsh places the BUY
   (MIS/Intraday), SL-M stop and LIMIT target in the Upstox app, then records with `ticket.py result/fill`.
3. Three gates before an order counts: nse-risk PASS for that exact fingerprint today, an explicit "yes" for that one
   order (parser refuses "ok/sure/yes to all/other symbol/other numbers"), and (live) Utkarsh placing it himself.
4. **Long-only intraday cash segment**; product I; no shorting, no F&O, no margin/leverage (position <= cash).
5. **Session constants:** opening range 09:15-09:30 (3 x 5m bars); first trigger bar closes 09:35; entries allowed
   09:30-14:30; **flat_by 15:05** (Upstox squares off F&O stocks at 15:10, others at 15:25, with a fee).
6. **Charges are part of risk:** max loss per trade includes round-trip charges; reward:risk is enforced AFTER charges
   (`reward_risk_after_charges: true`); the Time Machine verdict uses the after-charges break-even share.
7. **Ticks:** every price is rounded to the stock's NSE tick (Upstox master, paise -> rupees). Stops round down,
   targets to nearest. A risk under 0.05% of price or under 2 ticks is refused.
8. **Universe = NSE series EQ only** (intraday allowed), Upstox EQ joined with NSE EQUITY_L to drop ETFs. BE/BZ
   (trade-for-trade), SM/ST (SME) are refused with the reason. F&O stocks are flagged.
9. **Special sessions** (Muhurat 2026-11-08 14:20-15:30) are shown by the clock but not traded/planned. Budget-day
   style sessions with 09:15-15:30 hours count as regular.
10. **Yahoo quirks** handled centrally in `ndt/yahoo.py` (drop >= 15:15 bars, 09:15 volume = None, prev close only
    from range=1d). With Yahoo data the Time Machine refuses `--until` later than 15:10.
11. **Scanner:** daily = Yahoo spark closes (min price Rs 50, min turnover Rs 10 crore); ORB stage 1 = Yahoo spark
    5m closes (min turnover Rs 5 crore), stage 2 = Upstox candles (or Yahoo) for the top 200 candidates by turnover.
    Stage-1 lag is reported.
12. **IPO subscription = consolidated NSE+BSE** (`ipo-active-category` / `activeCat`) with NSE's `updateTime`; never
    `ipo-current-issue.noOfTime` (NSE-only). SME current/upcoming comes from the Upstox IPO API.
13. **GMP:** no scraper. The agent searches the web at run time, records each GMP with its source and timestamp via
    `ipo.py gmp`, shows the history, and always labels it "unofficial grey market, unregulated, can swing, not a
    forecast". Use at least two sources; if they disagree, show both.
14. **Results = NSE integrated filings XBRL** only (older endpoints are stale). Profit = attributable to owners when
    present. Banks: say revenue is interest earned.
15. **Insider = SEBI PIT + SAST + bulk/block deals** (replaces the Pelosi tracker). Show the mode (market / off-market
    / ESOP) and disclosure delay; only open-market promoter/director trades go to the journal.
16. **Privacy:** never ask for or store PAN, UPI ID, bank details, passwords or tokens in chat or in the journal.
    Allotment status is checked by Utkarsh on the registrar's site (the tool only gives the link and date).
17. **Skill names use the prefix `nse-`** so they never clash with the already-installed US pack (`trader-*`), and the
    India pack's data lives in `~/nse-day-trader/data`, separate from the US pack's `trader/` folder.
18. **Honest identification:** NSE requests use UA `nse-day-trader/1.0 (personal research tool)`; Yahoo
    `Mozilla/5.0 (compatible; nse-day-trader/1.0)`. Polite pacing (NSE >= 1 s). No BSE API (403).
19. Dashboard is **local only** (127.0.0.1), no external CDNs, no login, no cloud.

### 7.5 Spec: tools/ipo.py (next to build)

Commands and behaviour:
- `ipo.py list [--status current|upcoming|past|all] [--days 30] [--json]`:
  NSE `ipo-current-issue` + `all-upcoming-issues?category=ipo` + `public-past-issues` (past: last `--days`, includes SME
  with securityType "SME"); if token: Upstox `ipos(status=open/upcoming/closed/listed, issue_type=None)` incl. SME, matched
  by symbol (fall back to ISIN/name). For every open/upcoming issue also fetch consolidated subscription
  (`ipo-active-category?symbol=X`). Write `data/ipo.json`:
  `{"created_at","issues":[{"symbol","name","type":"mainboard|sme","status","open","close","price_low","price_high",
  "lot","issue_size_text","registrar","listing_date","allotment_date","refund_date","subscription":{"total","qib",
  "nii","bnii","snii","retail","employee","shareholder","update_time","basis":"consolidated NSE+BSE"},
  "upstox_id","rhp_url","ratios_url","gmp":[...]}]}`. Journal kind `ipo` per issue (as_of = "SYMBOL open..close").
- `ipo.py detail SYMBOL`: parse `ipo-detail` issueInfo (titles: "Price Range", "Bid Lot", "Issue Size", "Issue Period",
  "Cut-off time for UPI Mandate Confirmation", "Name of the Registrar", "Red Herring Prospectus", "Ratios / Basis of
  Issue Price", "Maximum Subscription Amount for Retail Investor", "Discount"), subscription table from `activeCat`
  (skip the header row whose category == "Category"; srNo "1"=QIB, "2"=NII, "2.1"=bNII (> Rs 10 lakh), "2.2"=sNII
  (Rs 2-10 lakh), "3"=Retail, "4"=Employees, "5"=Shareholders, "Total"; values are strings like "1.97525934E8"),
  Upstox timeline if token. Compute at the upper band: one-lot amount = upper x lot; retail max lots =
  floor(200000 / (upper x lot)); sHNI minimum lots = smallest n with n x upper x lot > 2,00,000; bHNI minimum = smallest
  n with amount > 10,00,000. Retail odds note (lottery when oversubscribed): "if every retail application were 1 lot,
  about 1 in X would get a lot; real odds are better if many applied for more lots". Show UPI mandate cut-off.
- `ipo.py rhp SYMBOL [--ratios]`: download `RHP_<SYM>.zip` / `RATIOS_<SYM>.zip` (large, tens of MB) to
  `data/ipo/<SYM>/`, unzip, list PDFs; if `pdftotext` exists extract text and print/locate sections: "Objects of the
  Offer", "Offer for Sale" vs "Fresh Issue", "Basis for Offer Price" (peer P/E, EPS, RoNW, NAV table),
  "Summary of Financial Information"/"Restated", "Risk Factors" (top 10), promoter holding pre/post. If not installed,
  tell Utkarsh `brew install poppler` OR let the agent read the PDF pages directly (stage the PDF and Read pages).
  Save a notes file `data/ipo/<SYM>/notes.json` that the dashboard shows. Never invent numbers not in the document.
- `ipo.py gmp SYMBOL --gmp 45 --source "ipowatch.in" [--at "2026-10-24 11:00"]`: append to `data/ipo/gmp.json`
  {SYM:[{gmp, source, at, recorded}]}; print est. listing = upper band + GMP and % over the band, with the warning.
- `ipo.py apply SYMBOL --category retail|shni|bhni|employee|shareholder --lots N [--price P | --cutoff] [--via "Upstox app"]`:
  `journal.add_ipo_application` with amount, current consolidated subscription and latest GMP snapshot; mark the ipo
  suggestion `applied`.
- `ipo.py status SYMBOL --allotted N | --not-allotted` (updates the application); `ipo.py allotment SYMBOL` prints the
  registrar and its allotment-status page (KFin Technologies, MUFG Intime (formerly Link Intime), Bigshare, Skyline,
  Cameo, Purva...) and the allotment date.
- `ipo.py listing SYMBOL`: on/after listing day, listing-day open/close (Upstox daily candle or Yahoo
  `SYMBOL.NS` 1mo 1d; SME uses NSE Emerge symbols) vs issue price; update applications (listing_open/close, pnl if
  sold) and print gains. Past-issue list gives the final issue price ("issuePrice" has leading spaces).

### 7.6 Spec: dashboard (app/server.py + app/index.html)

- `python3 app/server.py [--port 8787]` -> serves http://127.0.0.1:8787 (bind 127.0.0.1 only). Print the URL.
- On start create a random token; embed it in the served HTML; every POST must send header `X-NDT-Token` and an
  `Origin`/`Referer` of http://127.0.0.1:8787, else 403.
- GET JSON routes (read files, never fetch the network): `/api/status` (market_status, token present yes/no, age of
  each data file, journal stats), `/api/watchlist`, `/api/plan`, `/api/timemachine`, `/api/orders`, `/api/risk`,
  `/api/broker`, `/api/portfolio`, `/api/alerts`, `/api/news`, `/api/results` (all data/results/*.json),
  `/api/insider`, `/api/ipo`, `/api/journal/suggestions?kind=&status=`, `/api/journal/trades`,
  `/api/journal/ipo-applications`, `/api/journal/notes`.
- POST routes: `/api/journal/suggestions/<id>` {status, note}; `/api/journal/ipo-applications` (create/update);
  `/api/journal/notes`; `/api/run` {tool} where tool is from an ALLOW-LIST mapped to fixed argv:
  `scan-daily`, `scan-orb`, `news`, `deals`, `ipo-list`, `alerts-check`, `paper-check`, `quote-plan`,
  `results <SYMBOL>` (symbol validated by `util.clean_symbol`). Run with `subprocess.run([sys.executable, ...],
  cwd=ROOT, timeout=300)`, no shell; return stdout/stderr. Never expose ticket approve/paper-fill via the dashboard
  (the yes stays in chat/terminal).
- One self-contained `index.html` (inline CSS/JS, no CDN). Tabs: **Today** (clock, source status, today's journal
  counts, open paper trades with live P&L, alerts rung), **Scanner** (watchlist table, run buttons, mark
  watching/skipped), **Trade** (entry -> plan -> Time Machine odds bar + verdict -> sizing/charges -> risk verdict ->
  ticket status), **IPOs** (cards: band, lot, one-lot amount, dates, consolidated subscription bars by category with
  update time, GMP history with source/time and the warning, RHP notes, "I applied" form -> application, status
  updates, listing gains), **Insider & deals**, **News** (filings first, important flagged), **Results** (quarter table
  per symbol), **Journal** (every suggestion: kind, symbol, title, as_of, source, status buttons, note; trades table
  with net P&L after charges; IPO applications table; summary: number traded/applied, win rate, net P&L).
  Auto-refresh the Today tab every 60 s (reads files only). Light/dark via prefers-color-scheme. Indian number grouping.

### 7.7 Spec: tools/setup.py (doctor)

`python3 tools/setup.py` -> create config.json from config.example.json if missing (prompt for budget only when run in a
terminal with `--budget` absent; otherwise tell the user to edit it), create `secrets/` (chmod 700) and
`secrets/upstox.json` with `{"analytics_token": "PASTE_YOUR_TOKEN_HERE"}` (chmod 600) if missing, then test and print
OK/FAIL for: Python version, TLS, Upstox public (holidays), Upstox token (one LTP call for RELIANCE) if set, NSE
session (marketStatus), NSE archives (EQUITY_L), Yahoo chart, Google News, journal DB, universe age. Never print the
token.

### 7.8 Spec: tests (tests/test_*.py, unittest, offline with NDT_OFFLINE=1)

clock (2026 holidays, 2026-11-08 special, weekend, market_status phases, next open), util (to_tick down/up/nearest on
0.05/0.10 ticks, inr grouping 12,34,567.89), costs (hand-checked: 100 shares 1000 -> 1010: brokerage 20+20, STT 25.25,
exchange 6.17, SEBI 0.20, stamp 3.00, GST 18% of (40+6.17+0.20+ipft)), yahoo (fixture y_reliance_60d5m.json: tail
dropped, 09:15 vol None, 72 bars/day kept), entry evaluate (synthetic bars: wick-only no trigger, close exactly at the
high no trigger, trigger time = bar close), exit compute (or-mid rounding to tick, refusals), timemachine (same seed same
numbers; break-even share after charges), size (each limit binding), check (fingerprint stable; tick-invalid price
blocked; charges push loss over the limit -> BLOCK), ticket parse_yes table, results parse_xbrl on
`tests/fixtures/probe/xbrl_intfil_tcs.xml` (revenue 731880000000.0, profit 139340000000.0, EPS 38.37, period
2026-07-01..2026-09-30), IPO consolidated (JPL activeCat total 22.19 vs ipo-current 12.45).

### 7.9 Spec: the Cowork plugin (nse-day-trader.plugin)

- Folder `plugin/` with `.claude-plugin/plugin.json` (`name: nse-day-trader`, version 1.0.0, MIT, author Utkarsh,
  description) and `skills/<name>/SKILL.md` for: `nse-scanner`, `nse-news`, `nse-entry`, `nse-exit`,
  `nse-timemachine`, `nse-budget`, `nse-risk`, `nse-broker`, `nse-alerts`, `nse-results`, `nse-insider`, `nse-ipo`,
  `nse-dashboard`. No scripts inside the plugin (the code lives in ~/nse-day-trader).
- Each SKILL.md: YAML frontmatter `name`, `description` (what it does + many trigger phrases, including Hinglish ones
  like "kaunsa IPO apply karu", "aaj ka scan"), `argument-hint`; body sections: what it does; **How to run** (Desktop
  Commander `start_process`: `cd ~/nse-day-trader && python3 tools/X.py ...`; if Desktop Commander is unavailable ask
  Utkarsh to run the command in Terminal and paste the output; never run in the cloud sandbox or the VM: they cannot
  reach NSE); commands; what it reads/writes; rules; example; what it never does; Safety (same text as the original
  pack, adapted: paper default, three gates, Upstox app for live orders, static-IP rule, no F&O/short/margin, keys never
  in chat). nse-ipo additionally: GMP procedure (web search >= 2 sources, record with `ipo.py gmp`), consolidated
  subscription only, never recommend apply/skip as advice: give the facts and the risks, let Utkarsh decide.
- Package: `cd plugin && zip -r /tmp/nse-day-trader.plugin . -x "*.DS_Store"`, deliver with SendUserFile (status
  normal) so he can press install; also keep a copy in ~/nse-day-trader/plugin.

### 7.10 Go-live checklist (when the Upstox account is approved, expected by ~29 Oct 2026)

1. Utkarsh: account.upstox.com/developer/apps -> Analytics -> Generate Token -> paste into
   `~/nse-day-trader/secrets/upstox.json` himself (never in chat). `chmod 600`.
2. Agent: `python3 tools/setup.py` (all OK), then during market hours: `alerts.py quote RELIANCE TCS --write` (check the
   circuit limits appear and the price matches the app), `entry.py check RELIANCE` (Upstox intraday candles; confirm
   candle order/timestamps), `scan.py orb`, `ipo.py list` (Upstox SME issues appear), `news.py` (Upstox news),
   `results.py TCS` vs Upstox fundamentals. Fix any field-name assumption in `ndt/upstox.py` and note it in section 8.
3. Keep `"paper": true` until Utkarsh has watched paper trades for a while and says otherwise.

### 7.11 Known gaps and suspected bugs to check first

- `scan.py usable()` caps the expected bar count at 72 (Yahoo stops at 15:10) for every source; harmless while entries
  stop at 14:30, but make the cap Yahoo-only.
- `ticket.py simulate_exit`: the first 1-minute candle after a paper fill may include seconds before the fill;
  acceptable but note it in output.
- `news.py`: verify `corporate-announcements` honours from_date/to_date (else filter by sort_date locally; it already
  filters by `--hours`). The full history for big companies is ~3 MB.
- `results.py`: verify `integrated-filing-results` pagination (`page` param) and bank/NBFC tags.
- `insider.py pit`: the date-range query may return empty; it falls back to symbol-only (works).
- ASM/GSM (surveillance) lists are not checked yet; brokers restrict intraday in some ASM stages. Add later from NSE if
  an endpoint is verified; until then nse-risk should warn "ASM/GSM status not checked".
- Yahoo's NSE delay is not measured (market closed during build): measure on Monday by comparing
  `regularMarketTime` to the clock.
- 2027 NSE holidays are not published yet: the clock falls back to weekends with a warning until Upstox lists them.

## 8. Change log (append here)

- 2026-10-24: project created; library + 11 tools written; universe/daily/clock tested on the Mac.
- 2026-10-24 ~17:30 IST (Claude Code desktop session, working while the master agent is out of credits):
  - **Environment:** this session runs natively on Utkarsh's Mac with direct network access. NSE API, Yahoo,
    Upstox public and Google News all answered from plain `python3` (tested 17:25 IST). The Desktop Commander/VM
    workflow in 7.1 is only needed from Cowork.
  - The root `HANDOFF.md` was a stale 252-line copy without sections 7-8; it was replaced with the full 498-line
    handoff (same as `~/Downloads/HANDOFF.md` and `Claude outputs/HANDOFF.md`).
  - **Local git** initialised (no remote; Utkarsh approved). Commit 928bd98 = baseline exactly as handed off.
    `.gitignore` also ignores `.DS_Store`, `*.tmp`, `Claude outputs/`, `config.json`.
  - `config.json` created from the example with **budget Rs 25,000** (Utkarsh's choice); other limits unchanged
    (max loss Rs 500 = 2% of budget per trade, Rs 1,500 = 6% per day; position cap Rs 12,500).
  - `brew install poppler` (pdftotext) approved for `ipo.py rhp`.
  - **Verified new NSE endpoints** (17:30 IST, not used in code yet):
    `nsearchives.nseindia.com/content/equities/sec_list.csv` (daily; columns Symbol, Series, Security Name, Band,
    Remarks; Band 2/5/10/20/"No Band"), `api/reportASM` (keys longterm/shortterm -> .data[]),
    `api/reportGSM` (list; symbol, gsmStage, survCode, survDesc), `api/allIndices` (NIFTY 50, INDIA VIX).
    Today's universe (2,361) contains **142 ASM and 28 GSM stocks** and 74 with a 5% band; none is filtered yet.
    Accuracy proposals sent to Utkarsh for approval (see the next entry when decided).
- 2026-10-24 (P1, approved): **tradability gate.** New `ndt/surveillance.py` reads sec_list.csv, reportASM and
  reportGSM once a day into `data/cache/nse-sec-list.json`, `nse-asm.json` and `nse-gsm.json` (wrappers
  {source, fetched_ist, content}). `instruments.lookup()` refuses a universe stock that is not series EQ in today's
  sec_list. `scan.py daily/orb` leave out GSM and non-EQ stocks (counted, doc["surveillance"]) and tag ASM hits
  (`hit["asm"]`). `check.py` BLOCKs GSM and non-EQ entries (an exit only warns) and flags ASM, controlled by the new
  config key `asm_policy` ("warn" by default, or "block"). A list not fetched today or dated before today, or one
  that cannot be read, is a warning. Tests: tests/test_p1_surveillance.py (fixtures nse_sec_list.csv, nse_asm.json,
  nse_gsm.json, saved 2026-10-24). Live: the universe of 2,361 becomes 2,333 after 28 GSM stocks are left out.
- 2026-10-24 (P3, approved): **slippage.** New `ndt/slippage.py` and config key
  `"slippage": {"entry_ticks":1,"entry_bps":2,"stop_ticks":2,"stop_bps":5,"target_ticks":0}`. Per leg the amount is
  the larger of ticks and bps, rounded UP to the tick (exact Decimal math). A limit entry has none; a market exit
  (flat-by, flatten) uses the entry values. `trade_money()`/`max_qty()` are shared by exit.py (charges_view),
  size.py (max-loss limit, loss/win), check.py (max loss, net r:r), timemachine.py (net_view, break-even) and
  ticket.py paper fills (entry + slip; stop/target/flat exits - slip), so their numbers agree (tested). Each prints
  the assumption. With zero slippage every number equals the pre-P3 code (regression test). New fields:
  plan.charges.{slippage_at_stop, slippage_at_target, fills, slippage}, sizing.{fills, slippage_at_*},
  orders[].plan.{slippage_per_share, slippage_at_stop}, timemachine net.{slippage_at_*, slippage}. While editing:
  check.py no longer crashes on a non-number qty in the loss branch, and ticket.py's docstring now says flat-by
  exits at the candle's open (which is what the code did). Tests: tests/test_p3_slippage.py.
  **Finding:** with the Rs 25,000 budget the 50% position cap allows 10 RELIANCE shares; the 2R plan from
  1,196.50 (stop 1,192.30) is then 0.58R after charges and slippage, so size.py refuses it (even at Rs 1 lakh: 0.98R).
- 2026-10-24 (P2, approved): **estimated circuit limits.** `surveillance.estimate_circuits(prev_close, band, tick)`:
  previous close x (1 +- band%), upper rounded DOWN and lower UP to the tick, labelled "estimated". In check.py,
  when data/prices.json has no Upstox limits, the band comes from today's sec_list and the previous close from a
  FRESH quote (under 15 minutes old). A target more than a tick above the estimated upper limit (or a stop more than
  a tick below the lower) is a BLOCK; within a tick it is a warning; circuit_buffer_pct applies to the estimates;
  a band of 5% or less is a warning. "No Band" (F&O, dynamic bands): nothing is computed, only a warning. Upstox
  limits override the estimate (the existing exact rules). New result field `circuits` {upper, lower, source}.
  Tests: tests/test_p2_circuits.py. Live: TECHNVISN previous close 3,678.90, 5% band -> estimated 3,862.80 / 3,495.00.
  Check against Upstox's limits once the token works (go-live checklist 7.10).
- 2026-10-24 (P5, approved): **forward grades.** New table `grades` in data/journal.db (id, suggestion_id, horizon,
  metrics_json, data_source, graded_at; UNIQUE(suggestion_id, horizon); INSERT OR IGNORE, so a rerun never adds or
  changes a row). `suggestions.outcome` (ticket.py's) is not touched. journal.py: add_grade(), graded(), grades().
  New `tools/grade.py run|show`. intraday (scan_orb, entry orb): the default nse-exit rule via exit.compute (or-mid
  stop, 2R, flat_by) walked on the day's bars AFTER the trigger bar, stop first, gaps at the open, flat-by at the
  bar's open, qty = max-loss size, charges and slippage off. Graded only after 15:30 IST that day; a plan the rule
  refuses is graded "refused". 1d/5d (scan_daily): close-to-close and from-next-open returns vs NIFTY 50 (Yahoo
  ^NSEI daily), regular sessions only (Dussehra 2026-10-20 skipped), graded only after 15:45 on the horizon day.
  `show` counts a breakout once across repeated scans/entries. Tests: tests/test_p5_grades.py (fixtures
  y_reliance_3mo1d.json, y_nsei_3mo1d.json, saved 2026-10-24). Live: the real journal's 10 scan_daily rows are
  pending until Mon 26 Oct 15:45 (1d) / Fri 30 Oct 15:45 (5d). A scratch replay of Friday's ORB graded CYIENT
  (9:50 AM trigger at 1,260.30) as a stop at 1,227.00: -1.00R, -Rs 489.74 net.
  Suggested daily habit: `python3 tools/grade.py run` after 15:45 IST.
- 2026-10-24 (P6, approved): **market context label.** New `ndt/market.py` reads NSE `api/allIndices` (NIFTY 50
  last/percentChange/previousClose/open, INDIA VIX last/percentChange, NSE "timestamp"), at most once per run. Stored
  as `market` in every scan_daily/scan_orb hit (and doc["market"] in watchlist.json) and in entry trigger details
  (check and watch) for LIVE runs only; null for --now, --at and --offline replays and when NSE fails (the printed
  line says why). Nothing filters on it. journal.record_suggestion no longer lets a replay's null erase a live run's
  stored market (a newer live value still replaces it). Tests: tests/test_p6_market.py (fixture
  nse_allindices.json). Live: "NIFTY 50 22,600.00 (-0.39%), India VIX 16.76 (+6.32%), NSE 23-Oct-2026 15:30".
- 2026-10-24 (P4, approved): **Time Machine uncertainty.** `wilson()` 95% interval; doc["evidence"] = {history
  {target, hit_a_side, triggered, share, low, high}, mc_rough {share, n_sessions, low, high, label "rough"},
  break_even_share, enough, why}. **Interpretation to confirm:** the spec said history n = "trades actually
  triggered, not sessions". The interval is for the target's share of the triggered trades that HIT A SIDE
  (n = target + stop), because the break-even share it is compared with is defined over outcomes that hit a side
  (replays that hit neither are excluded the same way). Counting the flat-by trades as non-targets would bias the
  check toward "stop". The report prints both counts ("9 of 21 that hit a side; 6 of 27 triggered were still
  open"). Switching to n = triggered is a one-line change in evidence_view() if wanted. Break-even inside the
  interval, or no such trades -> verdict starts "Not enough evidence: ...", then the unchanged replay sentence.
  MC interval: Wilson with n = pool sessions, labelled ROUGH. Optional flags, off by default:
  `--block-bootstrap N` (runs of N consecutive bars from one past session) and `--scale-or` (moves times today's
  OR range / pool median, clamped 0.5-2.0). Default-mode numbers equal the pre-change code (regression test).
  Tests: tests/test_p4_timemachine.py. Live: RELIANCE plan 1,196.50/1,192.30/1,204.90 -> history 24%-63%, break-even
  46% -> "Not enough evidence".
- 2026-10-24 noticed, NOT changed (outside P1-P6): exit.py prints "Wrote data/plan.json." and scan.py prints "Wrote
  data/watchlist.json" even when --write/--out name another path; scan daily prints "... more in
  data/watchlist.json" under --no-write; unused imports in size/timemachine/ticket/scan. All offline tests:
  `python3 -m unittest discover -s tests` (70 tests, Python 3.13 and 3.9, about 10 s, no network).
- 2026-10-24 (step 1, fix): **"&" in symbols broke whole Yahoo batches.** `yahoo.spark()` put M&M, J&KBANK,
  S&SPOWER, ARE&M, GMRP&UI, GVT&D, SURANAT&P, M&MFIN unencoded into `?symbols=`, so the "&" ended the query and
  every symbol in that 20-symbol batch came back "no data" (83 universe stocks silently missing from every scan,
  incl. M&M, HAL, SAIL, GNFC). Now each symbol is URL-encoded (%26): 2,361 of 2,361 fetched. results.py had the same
  bug in `integrated-filing-results` and `event-calendar` (NSE would read symbol=M); fixed with urllib.parse.quote.
  news.py and insider.py already encoded. The chart endpoint accepts a raw "&" in the path (tested), left as is.
  Tests: tests/test_step1_fixes.py.
- 2026-10-24 (step 1, checked OK): scan.py universe 2,361; clock correct for weekend, Dussehra 2026-10-20, pre-open,
  after-close and the 2026-11-08 Muhurat session (14:20-15:30, "OPEN" in the clock, still not planned by the tools);
  daily scan setups re-computed by hand from the chart endpoint for TCS, SWIGGY, CYIENT, INFY, SSWL: all match
  (RSI within 0.1, different warm-up length). SWIGGY -17% on 23 Oct on 137 M shares is a real move (no corporate
  action on NSE).
- 2026-10-24 (step 1, fix, SAFETY): **ticket.parse_yes accepted "yes TCS" for a CYIENT order.** It only refused another
  symbol when that symbol was in the same orders batch, so with one order any other stock name passed. Now any
  universe symbol other than the order's own refuses the yes (checked: no common reply word such as yes, buy, ok,
  stop or shares is a universe symbol). The handoff's parse_yes table (24 replies) is in tests/test_step1_fixes.py.
- 2026-10-24 (step 1, fix): **replay paper fills used today's quote.** `ticket.py paper-fill/flatten --now <past>`
  filled at the live quote (Saturday = Friday's close 1,233.00) while paper-check walked bars from 09:51, so a
  replay booked -Rs 93 instead of -Rs 339. New `ticket.paper_price()`: when --now is more than 15 minutes from the
  real clock, the price is the close of the last 5-minute bar closed by then, labelled "replay: <source> bar closing
  HH:MM". Live fills are unchanged.
- 2026-10-24 (step 1, fix): **Yahoo range for replays came from the pinned --now date.** `bars.day_bars()` used
  range=1d for a --now replay of a past day (on Monday that returns Monday's session, so Friday had no bars), and
  scan.py orb stage 1 hardcoded range=1d. New `bars.yahoo_range(day)` counts from the REAL date (1d / 5d / 1mo /
  60d); both use it. Remaining limit: stage-1 turnover for a replay of an older day uses the latest session's
  volume (spark has no per-bar volume).
- 2026-10-24 (step 1, fix): `scan.usable()` caps the bar count at 72 only for Yahoo data now (7.11 item); the
  stage-1 lag note only looks at stocks that were scanned (illiquid ones that last traded days ago printed "as
  old as 13:52") and prints the date when it is not the scan day. Wording: the ticket's max-loss line now says
  "incl. slippage and charges".
- 2026-10-24 (step 1, checked OK in a sandbox copy, Friday 2026-10-23 replay): orb at 10:00 found 20 breakouts
  (IPCALAB, CYIENT, TINNARUBR re-checked from raw 5m bars: same trigger bars and prices); entry -> exit plan (stop
  1,227.00 = OR mid, 2R 1,326.90) -> Time Machine (pool strictly before the plan day) -> size (9 shares, position cap
  binds) -> check PASS -> ticket show/approve/paper-fill/paper-check: charges hand-checked (brokerage 22.38, STT 2.76,
  exchange 0.69, SEBI 0.02, stamp 0.34, GST 4.16 = 30.35; loss 9 x 34.30 + 30.35 = 339.05).
- 2026-10-24: **poppler cannot be installed**: Homebrew dropped Intel-Mac support (Tier 3, no bottles) and the source
  build fails in gobject-introspection (python3.15 without pip); cmake and other build deps were installed. Plan for
  `ipo.py rhp`: extract PDF text with macOS PDFKit via a small Swift script (Xcode 26.5 present), no new install.
- 2026-10-24 (step 1, fix): **news.py attached other companies' headlines to a stock.** For RELIANCE, TCS and SBIN
  over 72 h, Google News returned "RTNPOWER/Xtranet/Tata Steel share price" pages under TCS, Reliance Power,
  Reliance Infrastructure, Reliance Worldwide (ASX) and the US Reliance Inc (RS) under RELIANCE, State Bank of
  Vietnam/Pakistan under SBIN, and ~80 "NSE/BSE" lines under BSE Ltd. New `headline_filter()`: a headline must name
  the company (short name, symbol, or initials alias RIL/TCS/SBI), and is left out when it carries another listing's
  ticker ("(ASX:RWC)", "(RIGD.IL)", "(TATASTEEL.NS)", "(RS)"), names a longer NSE company name that contains this one
  (full NSE equity list), or looks foreign (USD price, calendar "Q3 2026", Inc, NYSE, Nasdaq, FactSet). Market-word
  names (BSE) need "BSE Ltd/shares/stock". `short_name()` keeps "of India". Counts are printed; `--json` lists what
  was left out and why. NSE filings are never filtered. Known misses: "Reliance Comms", untagged US "Reliance: Q3
  Earnings Snapshot". Tests: tests/test_step1_fixes.py (real titles).
- 2026-10-24 (step 1, checked OK): NSE `corporate-announcements` HONOURS from_date/to_date (TCS 21-24 Oct: 0 rows, a
  2-byte answer, vs 3,382 rows / 2.6 MB without dates); news.py already sends them (7.11 item closed). Real run on the
  top-15 watchlist: 26 filings, 4 upcoming results (ADANIENT and CHOLAFIN 28 Oct, DIXON 30 Oct), 7 movers >= 3%.
- 2026-10-24 (step 1, checked OK in the sandbox): alerts quote/add (from-plan, above, below, pct, at, opening-bell)/
  list/check/reset: each rule rings once, plan-dated rules only on their day, M&M works. Limitation (not changed):
  `alerts.py check --now <past>` compares with today's quote, which can be later than the pinned time.
- 2026-10-24 (step 1, checked OK + fix): results.py TCS Q2 FY27 consolidated: revenue 73,188 cr, profit attributable
  13,884 cr (13,934 is total PAT incl. minority; decision 14 uses owners), EPS 38.37: matches. HDFCBANK labels revenue
  as InterestEarned. Pagination: NSE returns all rows up to 20 (size 20, page -1; TCS/HDFCBANK totalCount 14 since the
  Mar-2025 quarter); page=2 is empty; filings() already stops at totalCount and on repeated rows, so it is safe when a
  company passes 20 filings (page param still untested then). **Fix:** EPS is not adjusted for bonuses/splits
  (HDFCBANK 1:1 bonus, ex 26-Aug-2025: EPS 21.12 -> 12.71 while profit rose); new `share_count_shift()` notes when
  profit/EPS moves > 1.25x between quarters ("compare profit, not EPS"). Tests: tests/test_step1_fixes.py.
- 2026-10-24 (step 1, fix): **insider.py deals showed same-day round trips as deals.** 23-Oct: Graviton bought
  14,230,798 and sold 14,404,126 SWIGGY; Jump Trading bought and sold exactly 139,428,444 PCJEWELLER. New
  `mark_round_trips()`: per (date, symbol, client) with both sides, `net_qty` = bought - sold, and `round_trip` True when
  |net| <= 10% of the bigger side. Round trips are flagged in the output and NOT logged as suggestions; a partly
  offset pair (HRTI: net +28,202,509 sh) is shown with its net and kept. 50 of 23-Oct's large deals were round trips.
  The 56 round-trip "deal" rows my first (pre-fix) run had logged today were set to status "skipped" with a note (not
  deleted). Also: `pit` says "in the last N days" (INFY's newest PIT is 06-Apr-2026, outside 120 days; the date-range
  query returns 0 rows and the symbol-only fallback works); `sast` prints readable lines (sale/acquisition, shares,
  %, mode, holding after, promoter, regulation) instead of raw JSON. Tests: tests/test_step1_fixes.py.
- 2026-10-24 (step 1, fix): `--help` now prints each tool's manual (the file docstring, convention 7.2) in all 12
  tools: `ArgumentParser(description=__doc__, formatter_class=RawDescriptionHelpFormatter)`; before, it printed one line.
- 2026-10-24: **step 1 done.** Every tool run on the Mac (live tools in the real folder; the Friday 2026-10-23 trade
  chain in a throwaway sandbox copy so no replay orders/approvals/paper fills sit in data/). Real data/ now holds a
  fresh universe, the full daily watchlist (289 hits, 23-Oct close) with 289 scan_daily journal rows (graded by
  grade.py from Mon 26 Oct 15:45), news.json, results/TCS.json + HDFCBANK.json, insider.json, 83 deal rows (56
  round trips set "skipped"). Not covered (needs market hours or the token): live intraday paths (orb at 09:35+, entry
  watch, live paper-check), Yahoo's live delay, every Upstox path (7.10).
- 2026-10-24 (NEW, Utkarsh asked for it): **tools/backtest.py** (`orb`, `orb --grid`, `daily`; `--write` ->
  data/backtest/orb.json, orb-grid.json, daily.json; charts cached per day in data/cache/backtest/<date>/).
  orb = the LIVE entry rule (entry.evaluate) on every past session + grade.grade_intraday (now takes
  target_r/stop_rule; defaults unchanged, so grade.py is the same), with context known at the trigger (NIFTY change
  and NIFTY vs its open, gap, range width, trigger time, % over the high, trigger-bar volume) in tercile tables;
  a LEAD needs non-overlapping 95% intervals on AVERAGE R (not target share) and the same direction in both date
  halves. daily = find_setups on each day of a year of daily bars, 1/5-session returns vs NIFTY 50 and vs all
  stock-days. Tests: tests/test_backtest.py. **RESULTS (213 F&O stocks, Yahoo, 2026-07-29..10-23, 60 sessions):**
  6,566 ORB trades, or-mid/2R: target 19.1%, stop 49.6%, flat 31.3%; average -0.047R BEFORE costs, -0.259R after
  (charges + slippage = 0.21R a trade; median stop 0.59% of price); both halves -0.27/-0.25; 24 of 60 sessions
  positive before costs, 2 after. Exit grid (or-mid/or-low x 1/1.5/2/3R): ALL eight negative before (-0.04..-0.07R)
  and after costs (-0.21..-0.28R): the exit is not the problem, the long-breakout ENTRY had no edge in this window
  (a falling market). Only lead: wide opening ranges lose less (-0.20R vs -0.32R; costs are a smaller part of R).
  Trigger counts follow NIFTY's day (11 on 23-Oct, NIFTY -0.63% from the open; 180 on 13-Oct, +1.60%).
  Daily setups, a year, 45,269 stock-days, before costs, 5-session excess vs NIFTY: all stock-days +0.25 (halves
  +0.54/-0.05); bull flag +0.57 (beat NIFTY 56%, halves +0.69/+0.31) and oversold RSI<30 +0.54 (+0.59/+0.44) beat the
  base in both halves; 20-day high and MA20 reclaim did not hold in the second half. These are multi-day returns,
  not intraday. **Implication:** keep "paper": true; the ORB plan as built should not go live on this evidence.
  Next evidence: the Upstox token gives 5-minute history back to 2022 (several market regimes) and P5 grades add a
  forward session every day.
- 2026-10-24 (NEW, Utkarsh asked for a daily learning loop): **tools/routine.py open|close**, ndt/market.py
  `global_cues()` (S&P 500, Nasdaq, Nikkei, Hang Seng, WTI crude, USD/INR from Yahoo daily) and `flows()` (NSE
  fiidiiTradeReact: FII/FPI and DII cash net, provisional), news.py publisher RSS (ET Markets, Business Standard,
  LiveMint, Moneycontrol; same headline_filter; `--no-rss`). `open`: stops on non-trading days; else scan daily ->
  news top 15 -> deals -> context labels -> data/reviews/<date>-open.md/.json. `close`: grade.py run -> today's
  grades with the backtest group of each (range width, % over, NIFTY) -> forward vs backtest -> backtest re-run when
  orb.json is > 7 days old -> proposals: only a backtest LEAD whose outer groups ALSO agree in >= 30 forward trades
  each is "PROPOSE"; never applied automatically -> data/reviews/<date>-close.md/.json. Tested live (open --force,
  close). Tests: tests/test_routine.py (99 tests in all).
- 2026-10-24: **SCHEDULES ARE FOR THE MASTER ACCOUNT TO SET** (Utkarsh's decision; none were created here). The Mac is
  IST (Asia/Kolkata). Monday-Friday:
    08:45 IST  cd ~/nse-day-trader && python3 tools/routine.py open    (exits 0 by itself on NSE holidays)
    16:00 IST  cd ~/nse-day-trader && python3 tools/routine.py close   (grades need the 15:45 daily close)
  If the 16:00 run is an agent task, suggested guardrails: read data/reviews/<date>-close.md and summarise it for
  Utkarsh; the agent MAY fix bugs, add data sources/labels/tests (tests must pass; one git commit each; a HANDOFF
  line each); it MAY NOT change trading rules (entry, exit, filters, sizing, risk limits), "paper", the explicit-yes
  gate or anything that places orders, unless the review shows "PROPOSE" for that change AND Utkarsh approves it.
  Reason: 60 sessions and a few forward trades a day are far too few to tune rules daily without fitting noise.
- 2026-10-24 (NEW, Utkarsh asked for a blind test): **tools/blindtest.py predict|check.** predict uses only data
  known at the cutoff: liquidity from the PREVIOUS session's NSE bhavcopy (sec_bhavdata_full, close >= 50, turnover
  >= 5 cr; the scan's own liquidity filter uses the day's full volume, a look-ahead for replays), bars CLOSED by the
  cutoff (one `upto()` cut), the live entry rule, exit.compute, Time Machine functions on sessions strictly before the
  day, news published by the cutoff; JSON with its own sha256; check refuses an edited file and grades with
  grade.py's rule. **Friday 2026-10-23 at 10:00:** sealed in commit 2ae38db (19:19 IST) BEFORE the check. 12 triggers;
  the toolkit's verdict on all 12 was not to take them (11 lean/strongly toward the stop, 1 close to break-even);
  actual: 9 stop, 1 target, 2 flat, -Rs 3,127 if all were taken (-0.52R a trade). Forecast average stop 43% vs 75%
  actual; price at 15:05 inside the 50% band 4/12, inside the 90% band 8/12; Brier 0.589 vs 0.500 for the backtest
  base rates: the DIRECTION of the verdict was right, the odds and bands were overconfident on a one-way down day.
- 2026-10-24 (fix found by the blind test): news.py one-word company names (Gillette, Bata, Reliance) must appear as
  a company: the full name, an unambiguous market word (IPO, NSE, results, Q2, dividend...) within three words, or
  shares/stock/revenue within two. Left out: "Gillette College board...", "Gillette City Council shares updates",
  "Bata Shoe Museum". Tests in tests/test_step1_fixes.py (102 tests).
- 2026-10-24: **EXPERIMENTS.md** pre-registers every test (hypothesis, development = earlier half / held-out = later
  half, decision rule) before it runs (commit a9e8b02), and results are appended below, never edited.
  **tools/experiments.py** runs EXP-3 (short holds 15/30/60 min after a breakout: REJECTED, all -0.20..-0.26R after
  costs) and EXP-4 (NSE filing in the 24 h before the trigger: NO RULE, same -0.25..-0.28R with or without news).
- 2026-10-24: **poppler replacement: tools/pdftext.swift** (macOS PDFKit for text pages + Vision OCR for image-only
  pages, English, numbers not "corrected"; compile once: `swiftc -O -o data/cache/bin/pdftext tools/pdftext.swift`,
  6 minutes the first time on this Intel Mac). Tested on tests/fixtures/probe/nse_ratios_JPL.zip (scanned newspaper
  ads, no text layer): OCR read the price band Rs 1,065-1,119, P/E 31.71x-33.31x vs peers 22.35x, anchor date
  19-Oct-2026; fine print has OCR errors ("Fioor", "Equily"), so ipo.py must label OCR numbers "verify". 50 s per
  5-page ad; text PDFs about 1 s.
- 2026-10-24: news.py now archives every item once to data/news/archive/<date>.jsonl (id, symbol, source, time,
  title, tags, important, tone, fetched) on each non-dry run (so tools/routine.py open builds it daily), and labels
  headline tone (+1 per positive, -1 per negative market word; a label only, untested). Past headlines cannot be
  fetched by date, so this archive is what a headline/tone experiment will use (EXP-4 note).
- 2026-10-24 (EXP-1 and EXP-10, see EXPERIMENTS.md): the 40-session sealed sweep (2,084 forecasts) shows the Time
  Machine's odds BEAT the earlier-days base rate in both halves (Brier 0.574/0.624, 0.588/0.619); default mode kept
  (block6 / scale_or worse). EXP-10 calibration passed on held-out (Brier 0.579 < 0.588 raw < 0.619 base; 90% band
  84% -> 90.5%): timemachine.py now prints "Calibrated (EXP-10 ...)" odds (0.8 x replays + 0.2 x base) and 1.25x-widened
  bands next to the raw ones (doc["mc_calibrated"]); verdict and rules unchanged. Trades still lose after costs
  (-0.19R; 1,912 of 2,084 had a "toward the stop" verdict, which was right).
- 2026-10-24: **tools/ipo.py** built to spec 7.5 (list, detail, rhp, gmp, apply, status, allotment, listing) with
  tests (tests/test_ipo.py on detail_JPL.json: consolidated 22.19x vs NSE-only 12.45x, one lot Rs 13,428, retail 14
  lots, sHNI 15-74, bHNI 75+, T+3 dates 26/27/28-Oct, employee discount only for employees). Live: 4 upcoming IPOs
  (EDELALTS 26-28 Oct ...), JPL/PARASHLTH closed, TONBO listed +65.7% open / +62.0% close vs Rs 700. The past list keeps
  equity types EQ/BE/SME only (NSE also lists bonds/NCDs: N0, DEBT, Z9 ...) and listings within 30 days of the close.
  Registrar allotment pages (KFin, MUFG Intime, Bigshare, Skyline, Cameo, Purva, Maashitla, NSE, BSE) checked
  reachable 2026-10-24. Bugs caught in review before use: employee discount leaking into retail amounts, "Rs. 2,00,000"
  parsed as 0.2, cross-references matched as RHP section headings.
- 2026-10-24: **dashboard built (spec 7.6): app/server.py + app/index.html.** stdlib http.server bound to 127.0.0.1
  only; a random token per run embedded in the page; every POST needs X-NDT-Token AND an Origin/Referer of
  http://127.0.0.1:<port> or http://localhost:<port> (else 403); GET routes only read data/ files and the journal;
  /api/run runs a fixed allow-list (scan-daily, scan-orb, news, deals, ipo-list, alerts-check, paper-check,
  quote-plan, grade-run, results SYMBOL via clean_symbol, routine-open, routine-close) with subprocess, no shell, one at
  a time; approve/paper-fill are not reachable. Tabs: Today (clock, journal counts, open paper trades, routine
  evidence/proposals, file ages), Scanner, Trade (entry -> plan -> Time Machine raw + calibrated odds bars -> order ->
  risk -> log), IPOs (cards, consolidated subscription bars, lot maths, GMP log with warning, RHP section pages,
  applications), Insider & deals (round trips flagged), News (filings first), Results, Evidence (backtest, exit
  variants, factors, experiments, blind tests, forward grades), Journal (filters, status buttons, notes). No CDN;
  light/dark; rupee sign with Indian grouping; Today refreshes every 60 s. **Port 8787 is taken on this Mac by an
  unrelated "headroom proxy"**: run `python3 app/server.py --port 8790` (a busy port prints that advice). Security
  checked by hand and in tests/test_dashboard.py (live server on a random port). Fixed while testing: ipo.py list
  --status no longer overwrites data/ipo.json with a filtered list (it always saves all issues and keeps details).
- 2026-10-24: **tools/setup.py** (spec 7.7) built and run: creates config.json (budget only if missing), secrets/
  (700) and secrets/upstox.json placeholder (600) only when missing, never overwrites; checks Python, TLS, Upstox
  public, Upstox token LTP (when set), NSE session, NSE archives, Yahoo, Google News, journal, universe age, PDF
  reader, dashboard port. Live run: all OK; notes: token not set, port 8787 busy (use --port 8790). Tests:
  tests/test_setup.py (134 tests in all). **Go-live step 1 for Utkarsh: paste the Analytics Token into
  ~/nse-day-trader/secrets/upstox.json himself, then run python3 tools/setup.py.**
- 2026-10-24: **Cowork plugin built (spec 7.9): plugin/ + nse-day-trader.plugin.** Generated by
  `python3 tools/build_plugin.py [--zip PATH]` from the texts in that file (edit there, not in plugin/). 16 skills:
  the handoff's 13 (nse-scanner, -news, -entry, -exit, -timemachine, -budget, -risk, -broker, -alerts, -results,
  -insider, -ipo, -dashboard) plus nse-evidence (grade/backtest/blindtest/experiments), nse-routine (daily open/close,
  schedule guardrails) and nse-setup (doctor + token go-live). Each SKILL.md: frontmatter (name, description with
  English + Hinglish triggers, argument-hint), the exact commands, reads/writes, rules, what it never does, the shared
  How to run (Mac only: Claude Code shell or Desktop Commander start_process; never the cloud sandbox or VM) and the
  shared Safety (adapted from the US pack: three gates, Upstox app only, static-IP rule, no F&O/short/margin, no
  orders from schedules, token only in secrets/). No code inside the plugin. Verified: all 81 documented commands use
  real subcommands and flags (checked against each tool's --help); tests/test_plugin.py. Package: 19 files, 35 KB,
  /tmp/nse-day-trader.plugin and ~/nse-day-trader/nse-day-trader.plugin (*.plugin is git-ignored).
- 2026-10-25 (Cowork session takes over from the Claude Code session; same rules): **research round** (Utkarsh
  asked for the most-starred, best-reviewed models to be found and replicated). Seven research passes, findings:
  (1) Indian algo repos (marketcalls/openalgo 2.9k stars, zerodha/pykiteconnect, Screeni-py, PKScreener, jugaad-data,
  nsepython) are plumbing or screeners; none publishes an after-cost, survivorship-free NSE result. (2) Momentum:
  NSE's NIFTY200 Momentum 30 formula (R6/R12 over sigma, z-scores, top 30, buffer 15/45, June/Dec) has 18.8% CAGR
  vs 13.6% NIFTY 50 (Apr 2005-Jun 2026, before costs, pre-2020 is NSE's backtest) and -67.7% in 2008; IIMA WML
  +10.65%/yr long-short. (3) Low-vol: NIFTY100 Low Vol 30 edge shrank from ~4.5 pts/yr (backtest) to ~1 pt live;
  Quality 30 live edge ~0 (needs fundamentals; screener.in terms forbid copying). (4) ML: Qlib (49.7k stars) best
  IC 0.045 on China (LightGBM beats LSTM/Transformer); FinRL tunes on test data; huseinzol05/Stock-Prediction-Models
  fits its scaler on the test window; TradingAgents' headline claim fails a recheck; Gu-Kelly-Xiu real edges are
  monthly, cross-sectional, small, and shrink after costs. (5) Swing: Wilcox-Crittenden all-time-high + 10 ATR trail
  is the best-evidenced (survivorship-free US 1983-2004, updated 2025 with a smaller edge); RSI(2) mean reversion
  weak since 2016; no NSE repo backtest includes costs. (6) Method: signal at close / fill next open, raw vs
  adjusted prices, no current-constituent universes, DSR/PBO/t>3, NIFTYBEES 10:1 split ex 19-Dec-2019. (7) Low risk:
  SPIVA India mid-2026 (74-85% of large-cap funds lag over 3-10 yrs), SEBI FY23 intraday 71% losers, F&O FY26
  87.7% losers, tax STCG 20% / LTCG 12.5% above Rs 1.25 lakh, Upstox delivery Rs 20/order + Rs 20+GST DP per sold
  scrip (verified on upstox.com/brokerage-charges 2026-10-25).
- 2026-10-25: **ndt/history.py + tools/history.py (20+ years of NSE daily data).** Probed from the Mac: old bhavcopy
  works back to 2000, UDiFF from 2024-07-08, holidays answer 404 (remembered in status.json), ind_close_all only from
  2012 (earlier 404), corporate actions API back to 2002 (sparse before ~2010), symbolchange.csv. PREVCLOSE is NEVER
  adjusted (RELIANCE 26-Nov-2009 bonus, 20-Jul-2023 JFS demerger, HDFCBANK 26-Aug-2025 bonus all show the plain
  previous close). Sync 2002-01-01 onward: ~6,474 weekday files, about 55 min at the archive pace. Panel rebuilt for
  32 GB but kept compact (arrays, one pass, pickle cache keyed on stored days + CA files): splits/bonuses only when the
  prices confirm (nearest of k-3..k+3 within max(6%, 35% of |ln f|) in log terms; tiny factors on the ex-date),
  dividends 1 - D/prev, rights by TERP, demergers zero-return; `infer_unlisted()` treats an OPENING gap >= 45%
  (impossible under NSE bands) as a missing action (clean ratio within 8%, else the gap itself), a 25-45% gap within
  4% of 2/3 or 3/4 as a bonus, and keeps an ordinary open followed by a crash as real (SATYAMCOMP 7-Jan-2009 type).
  Found while testing: NSE's CA list misses many pre-2010 actions (BERGEPAINT Aug-2004 10:2 split, AMTEKAUTO
  Oct-2004 1:5, ALEMBICLTD Mar-2004 0.307 gap). ETFs flagged by ISIN 'INF' (old files have no ISIN: name pattern).
  NIFTYBEES from 2002-01-08, JUNIORBEES 2003, LIQUIDBEES 2003, BANKBEES 2004, GOLDBEES 2007-03-19.
- 2026-10-25: **ndt/costs.py delivery_order()** (Upstox CNC: Rs 20 brokerage, DP Rs 20 + GST once per scrip per sell
  day, STT 0.1% both sides on shares, equity ETF 0.001% on sale only, gold/debt ETF none, stamp 0.015% buy, NSE
  0.00307%, SEBI Rs 10/cr, GST 18%). Round trips: Rs 10k 0.93%, Rs 25k 0.51%, Rs 1 lakh 0.29%, NIFTYBEES Rs 25k 0.31%.
- 2026-10-25: **EXP-11 registered (commit 3645184) before any result: ndt/lab.py + tools/lab.py Strategy Lab**, 8
  published styles (nifty_hold, index_trend, allocation_60_20_20, lowvol30, momentum30, momentum12_1,
  breakout_trail, trend_template), next-open fills, circuit locks, whole shares, order cap 2% of median value,
  slippage 0.10/0.25/0.05%, cash 6%/yr assumed, development 2003-2014 / held-out 2015+, after-tax variant (today's
  rules every year), Rs 25k / 2 lakh / 10 lakh, SIP study (Rs 10,000 a month, every 5- and 10-year window XIRR).
  Labels are the registered rule (tools/lab.py label). The infer_unlisted data fix (commit 1a143d7) went in after the
  registration but before any result was looked at (only a crash test on 2002-2006 counted trades).
- 2026-10-25: **Dashboard "Strategy Lab" tab** (second tab): disclaimer that no style is safe to trust blindly,
  return-vs-worst-fall scatter (hover tooltips, NIFTYBEES in orange), one table of every style, a card per style in
  three risk tiers (stats, halves vs NIFTYBEES, consistency t, growth-of-1 chart vs NIFTYBEES on a log scale with a
  crosshair, year by year, exact rules and sources, today's holdings in shares for the config budget), "Choose this
  style" (POST /api/style: token + origin, validated against ndt/lab.py BY_ID, saved to data/state/style.json and
  noted in the journal; nothing else changes), run buttons history-sync / lab-run / lab-picks (records the chosen
  style's picks as journal kind "lab", as_of "<style> <date>"). Tests: tests/test_lab.py (19), test_dashboard style test.
- 2026-10-25 07:40 IST: **history sync finished** (0 failures): bhav 6,168 sessions 2002-01-01..2026-10-23 incl. 30
  special/Muhurat sessions found by prev-close mismatch, index files 3,624 days from 2012-02-21, 298 CA months;
  data/history 340 MB (bhav 317 MB). Same-day split + bonus pairs (BAJFINANCE 2016, ONGC/NATIONALUM 2011) are now
  matched as one combined factor (dropped 144 -> 41). **EXP-11 result** (EXPERIMENTS.md table): no style reaches
  t >= 2.7; lowvol30 17.3%/-54%, momentum30 20.5%/-76%, momentum12_1 19.9%/-83% (12 years under water),
  breakout_trail 19.3%/-57%, trend_template 22.9%/-53% (4% a year in costs), index_trend 13.3%/-30%,
  60/20/20 11.2%/-39% (from 2007) vs NIFTYBEES 14.3%/-60%. Clone checks: lowvol30 tracks NSE's index (0.971),
  momentum30 does NOT (0.507: equal weights, liquidity universe). TradingAgents (TauricResearch, 113k stars) reviewed
  at Utkarsh's request: not adopted (paper's buy-and-hold baseline wrong sign per an independent recheck; "The Alpha
  Illusion" 2026: Sharpe 0.43 -> 0.22 after costs, lost to buy-and-hold on 4 of 5 stocks; LLM memorisation of the
  test period); its useful idea (LLM only reads text, rules decide) is how news/results/ipo tools already work.

- 2026-11-10 (NSE holiday, Mac, Claude Code): RESEARCH ONLY, nothing registered or run. Utkarsh asked to use the spare Modal credit to speed up and improve prediction. Findings and five proposals R1-R5 are in PROPOSALS.md (round 2), awaiting his yes. Key facts: Upstox 5-minute history works back to 2022-01 with the Analytics Token (checked: RELIANCE Jan 2022, 20 sessions, 1,500 bars) -> ~1,200 sessions for retro tests; an independent Kronos NSE fine-tune (HF sahil007123/kronos-nse-1d) improved range size but had zero ranking skill; foundation models do not clearly beat Log-HAR on volatility (arXiv 2607.05291). EXP-18 (day 11 next, 11 Nov) and EXP-20b (day 1 graded) untouched.

- 2026-11-10 (Mac, Claude Code): EXP-22 "today's movers" REGISTERED (338c122), RUN and BUILT at Utkarsh's request ("why do I see same stocks everyday"). Cause found: EXP-18's 12 panel shares are fixed by design and the Under list ranks on slow features (SBC on all 11 days). tools/movers.py (test | today | show): top 10 of the 200 most traded by usual range + yesterday's relative volume + range expansion. Result on 4,175 days 2010-2026: list moves 1.56x the universe (both halves, t 102), 7 of 10 names new each day; buying it at the open LOSES 0.51% a day after charges -> shown as a watch list only. Wired in: cloud evening job writes cloud/movers/<date>.json + today.json; phonepage "Likely to move most" section + nav. EXP-18/EXP-20b untouched. tests/test_movers.py (272 tests pass).
- 2026-11-10 (Mac, Claude Code): TELEGRAM updates built at Utkarsh's request (he chose Telegram from the cloud over WhatsApp). tools/telegram.py (auto | morning | evening | preview): morning after the 09:20 forecasts (invest check, top 3 model odds of a profit after charges, movers list, record), evening after the 20:00 job (day's score vs the coin, open paper buys, tomorrow's movers). Sent once a day (cloud/telegram.json). Step added to live.yml and evening.yml; it sends nothing until Utkarsh adds the repo secrets TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID himself (never in the repo or in chat).

- 2026-11-10 (Mac, Claude Code): EXP-22b REGISTERED and built (Utkarsh: the forecast names should change daily). tools/moverslive.py runs the unchanged EXP-18 functions of tools/live.py on the ten shares of cloud/movers/today.json and seals them in forward-movers/<date>/ (its own grade.json and learning.json); a step in live.yml runs it every hour before the Telegram step. EXP-18's folder, shares and scores are untouched. Page: each mover shows price now -> expected 15:15 price and odds. Telegram rewritten shorter at his request: morning = invest check, the model's top 3 of all forecast shares (fixed + movers) with price now, expected 15:15 price, range, shares for Rs 5,000, expected rupees after charges, win odds, and "NO BUY today" when the best odds are under 50%; evening = what those 3 made at 15:15, all paper buys, tomorrow's movers. Telegram connected and tested by hand on 2026-11-10 (Actions > telegram). First live movers forecasts: 2026-11-11.

- 2026-11-16 (Mac, Claude Code): CODE REVIEW of both forecast models at Utkarsh's request ("enhance the working of Kronos and the older model"). Nothing registered, run or changed; EXP-18 (day 15) and EXP-20b (day 5) untouched. Findings F1-F4 and proposals P1-P3 in PROPOSALS.md round 3: ranges too narrow partly by small-sample arithmetic (5-95% of 59 sessions covers ~87%), Kronos weights not pinned to a Hugging Face revision, Yahoo's 60-day ceiling, 09:15 volume passed as 0. Awaiting his yes for P1 (free) and P2 (Modal, under $2).

- 2026-11-16 16:15 IST (Mac, Claude Code): EXP-23 BUILT and RUN (Utkarsh approved P1/P2 and asked for a reward/punish comparison between the models). tools/league.py: a separate paper account per model (coin/history/same_morning, and +kronos on EXP-20b's own rows), start Rs 25,000, replaying only that model's own calls (p >= 55%) on forecasts already sealed and charged by EXP-18/EXP-20b -- no new trade, no new price. A losing day is scored at 2.25x (Kahneman-Tversky loss aversion, 1979, not fit to these days) to punish it harder than an equal win rewards; a model that reaches Rs 0 stops taking new trades. Result as of today (day 15/20 EXP-18, day 5/20 EXP-20b): every model is BELOW its starting Rs 25,000 (coin, which never trades, is therefore ahead of all three); history Rs 18,450 (EXP-18) / Rs 21,767 (EXP-20b rows), same_morning Rs 17,455 / Rs 20,111, Kronos Rs 18,941. Reported plainly: no model has shown skill yet, so the league can only rank them, not make money appear. Wired into `python3 tools/cloud.py run close|evening` (research/league/result.json + LEAGUE.md, committed) and into tools/telegram.py's evening message (today's P&L per model + the same caveat), effective tonight's 20:00 IST run. tests/test_league.py (4 tests); full suite 277 pass. Neither EXP-18 nor EXP-20b is touched. P1 (Upstox history re-test) and P2 (Kronos re-test grid, Modal, under $2) registered the same session, not yet run.

- 2026-11-16 (Mac, Claude Code): P1 RUN (registered 48ef630, amended 24be638; tools/p1history.py; Upstox 5-minute bars 2022-01..2026-11-13 cached in data/upstox5m, 12 EXP-18 shares, ~14,100 forecasts, FIRST RUN OF THE DAY ONLY -- the hourly runs and the HAR range are not in this run). Dev 717 days to 2024-12-31, confirm 461 days. Result (research/p1history/RESULT.md): nothing passes. EXP-18's own 60-session rule is reliably WORSE than the coin on the confirm days (history 0.2530, t -2.44; same_morning 0.2536, t -3.12). Longer look-back removes the harm but adds no skill (120: 0.2509, t -0.96; 250: 0.2496, t +0.59, first half negative). Ranges get honest with more history: 50%/90% ranges held 48%/86% at 60 sessions, 49%/88% at 120, 49%/89% at 250. First run at 09:30/09:40/09:50 instead of 09:20: no better (confirm Brier 0.2537/0.2536/0.2535 vs 0.2530), so a later first run does not help direction. Also this session: Kronos weights pinned to Hugging Face revisions in run_kronos.py and modal_app.py (finding F2; takes effect at the next modal deploy, live app NOT redeployed), --top-p / --max-context plumbing and a p2 entrypoint for the P2 grid (defaults unchanged), tools/p2kronos.py (7,224 cases, 301 sessions 2025-08-25..2026-11-13 in data/p2kronos). P2 Modal run: probe started, no result yet.

- 2026-11-16 ~16:50 IST (Mac, Claude Code): P2 Modal probe done (8-14 s per batch, ~80-140 min and ~$0.80-1.40 per cell); four cells would exceed the $2 limit, so by the registered fallback ONLY topp0.9_ctx240 was started (single-cell partial result). IMPLEMENTATION_PLAN.md written: the advisor spec for the coding session (WP0-WP7: finish P2 grading, intraday archive, P1b, the nightly self-updating EXP-24 layer, Telegram/page, headline archive, monthly paper portfolio, reviews).

- 2026-11-16 ~19:00 IST (Mac, Claude Code, Sonnet 5.5; plan = IMPLEMENTATION_PLAN.md): WP0-WP5 step 1 BUILT. (1) WP1: cloud/intraday/<SYMBOL>.json, 12 shares x ~1,198 sessions (Upstox seed + Yahoo), 7.3 MB, one session per line, never rewritten; Upstox vs Yahoo median gap of the 15:10 close under 0.04% on the 60-day overlap; the evening job appends (tools/intraday.py, ndt/intraday.py). (2) WP5 step 1: cloud/headlines/<date>.json written by the evening job (dated headlines, no text) from tonight. (3) EXP-24 REGISTERED (ce58b43) and amended (Kronos start weight 25%, present only when its slot equals ours) BEFORE any result; built as ndt/rules.py, ndt/adaptive.py (pure maths), tools/adaptive.py (run|predict|grade|update|learn|backtest), tests/test_adaptive.py. Plan deviation: ETA grid {5,20,50,100,200} instead of {1,2,5,10} (registered before any result; Brier gaps are ~0.005/day so the small grid could not move a weight in 20 days). Retro test (research/adaptive/RESULT.md): ETA 20, G 0.2 picked on dev; combined Brier 0.2501 dev / 0.2497 confirm vs coin 0.2500 (t -0.73 / +0.84: coin-level, no skill); 90%/50% ranges 90%/50% dev, 90%/50% confirm; hist250 first-run Brier on confirm 0.24961 matches P1's 0.2496 (archive path verified). The buy bar is STRUCTURALLY unreachable: only 13 of 8,123 dev and 0 of 5,543 confirm first-run forecasts had profit odds >= 50%, so the layer says NO BUY almost every day; every first-run paper buy would have lost Rs 96,400 (dev) / Rs 71,347 (confirm). That is a money-saving answer, not skill. State seeded in forward-adaptive/state.json (through 2026-11-16); FORWARD TEST starts 2026-11-17 (20 trading days). It runs as its own live.yml step (`python3 tools/adaptive.py run`, own commit, pulls first so Kronos's file is there). (4) EXP-23 league gets an `adaptive` view. (5) Telegram rewritten SHORT (morning ~7 lines, evening ~10): adaptive call, records vs coin, today's gain vs coin per model, league capital, what is improving, trust weights; `note` message type for hand-written updates (cloud/note.txt, workflow input what=note). (6) P2 grading now follows the registered pick-on-first-150/confirm-on-rest rule; the single Modal cell is still running (~113 min from 16:50 IST). NOT done: P1b (hourly runs + HAR range), WP6 (monthly paper portfolio, needs an advisor read of EXP-13 first), Modal deploy of the Kronos pin.

- 2026-11-16 ~17:30 IST (Mac, Claude Code): P1b RUN (registered 1ee2e2a; tools/p1b.py; research/p1b/RESULT.md): look-back 60 is reliably worse than a coin at every hourly run (pooled 0.2529, t -3.11); 120 is worse at 13:20/14:20; 250 is coin-level at every run time (pooled 0.2499, t +0.17), nothing passes. HAR-style range vs the plain 250-day range: coverage honest for both (90%: 90.9 vs 89.4, 50%: 51.2 vs 49.6), pinball gain t 3.29 over 462 confirm days but first half -0.000001, second half +0.000030, so it FAILS the registered both-halves rule: the plain 250-day range stays. EXP-25 REGISTERED (monthly ranking, forward paper cohorts, first cohort 30 Nov 2026 close) and tools/rankpaper.py built (record/mark; Mac only, needs `history sync`); dry run on the 30 Oct cohort printed TORNTPHARM, LALPATHLAB, CASTROLIND, AJANTPHARM, ANANDRATHI, SUNPHARMA, AUROPHARMA, COALINDIA, FLUOROCHEM, ARVIND (not recorded, before the first cohort). The new live.yml adaptive step ran clean in the cloud (market closed: nothing forecast). SCHEDULES.md documents what runs where.

## 9. NEXT PLAN (written 2026-10-25 by the Cowork session for the next agent; Utkarsh approved "do it for BSE and NSE")

State at handoff: everything above is committed (last commit 98de950). data/history (NSE 2002-2026, 340 MB),
data/lab/results.json (EXP-11), Strategy Lab tab working (verified by a rendered screenshot, light and dark, no JS
errors). Tests: 160 pass (`python3 -m unittest discover -s tests`). Nothing is running in the background.

Utkarsh's current requests, in order:
1. WORLDWIDE research (not India-only) for the best stock PREDICTION model with real out-of-sample / live /
   competition proof, and the best CAPITAL-PROTECTION rules. He said the motive is "the best model for protection"
   (read: prediction that protects capital). Then train/test the winner on Indian data.
2. Do it for BOTH NSE and BSE.
3. He rejected TradingAgents (TauricResearch) after our review (see change log 2026-10-25); do not add it.

### 9.1 Research (run first; 3 parallel research passes, read-only, primary sources, no invented numbers)
a) Prediction evidence worldwide: M6 forecasting competition (2022-23) results, Numerai (meta-model, era-wise
   validation, feature neutralisation), Kaggle JPX Tokyo Stock Exchange Prediction (2022; live-period vs leaderboard),
   Jane Street, Optiver, Ubiquant, G-Research; international replications of Gu-Kelly-Xiu (China: Leippold-Wang-Zhou
   2021; international: Tobek-Hronec 2021; Europe: Drobetz-Otto; India if any); time-series foundation models
   (Chronos, TimesFM, Moirai, TimeGPT) on stock RETURNS; simple-beats-complex (DeMiguel 1/N, Welch-Goyal).
   Already known (do not repeat): Qlib best = LightGBM IC 0.045 on CSI300; Gu-Kelly-Xiu US monthly R2 ~0.4%;
   Avramov-Cheng-Metzker ML payoff -62..80% ex microcaps/distressed; Chen-Hanauer-Kalsbach 1,056 variants.
b) Protection evidence: volatility targeting (Moreira-Muir 2017 and Cederburg et al. 2020 critique; Harvey et al.
   2018 Man Group), volatility-managed momentum (Barroso & Santa-Clara 2015; Daniel-Moskowitz 2016), trend following
   (Faber 10-month OOS since 2007; Hurst-Ooi-Pedersen century of trend), stop-losses (Kaminski & Lo 2014; Han-Zhou-Zhu
   2016), equity/gold/bond rebalancing incl. 2022, regime models (HMM) out of sample, diversification / Kelly.
c) Live track records: Wiecki et al. 2016 (888 Quantopian algos, backtest vs live), McLean-Pontiff 2016 decay,
   Jensen-Kelly-Pedersen 2023, live factor ETFs (MTUM, USMV, QUAL, AQR funds, QMOM), Indian factor funds since
   launch, SG Trend index. Output: how much to haircut backtests.

### 9.2 BSE data (probed from the Mac 2026-10-25; curl with UA "nse-day-trader/1.0 (personal research tool)" and
Referer https://www.bseindia.com/ works; www.bseindia.com/api returned 403 earlier, the download folder does not)
- UDiFF: https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_YYYYMMDD_F_0000.CSV (plain CSV,
  ~880 KB, 5,150 rows on 2026-10-23; same columns as NSE UDiFF; FinInstrmId = BSE scrip code, TckrSymb, SctySrs =
  BSE group A/B/T/X/XT/M/MT/Z/F(debt)/G..., ISIN). Verify from which date it exists (probably 2024-07-08).
- Old: .../EQDDMMYY_CSV.ZIP (works for 2008-01-03, 2010, 2012, 2016, 2018, 2020, 2022; zip with SC_CODE, SC_NAME,
  SC_GROUP, SC_TYPE, OPEN, HIGH, LOW, CLOSE, LAST, PREVCLOSE, NO_TRADES, NO_OF_SHRS, NET_TURNOV, TDCLOINDI; no ISIN).
  .../EQ_ISINCODE_DDMMYY.zip (adds ISIN) works from about 2018 (2016 and earlier answered HTML).
- A missing day answers HTTP 200 with an HTML page (~14 KB starting "<!"): treat "not PK / not TradDt" as no file.
  2005 dates answered HTML: find the first available year (2007?) by probing.
- Plan: ndt/history.py kind "bse" (pace www.bseindia.com >= 1 s, add to net.MIN_GAP), stored like bhav under
  data/history/bse/YYYY/; key = "BSE:<scrip code>"; keep SC_TYPE Q (equity) and groups A/B/T/X/XT/M/MT/Z (drop F/G
  debt, check others); map scrip code -> ISIN from the ISIN files and UDiFF; ISIN -> NSE symbol from NSE bhav ISINs.
  Panel: a dual-listed company uses NSE prices (deeper liquidity); a BSE-ONLY company enters the panel as
  "BSE:<code>" (survivorship-free too). BSE has no corporate-action feed we can reach (API 403): BSE-only shares rely
  on infer_unlisted (opening-gap inference) and get no dividends: note this bias (BSE-only total returns understated).
  Costs: BSE transaction charge differs from NSE's (look it up on upstox.com/brokerage-charges, BSE row; group-wise
  rates) and BSE circuit/T2T rules (groups T, XT, MT, Z = trade-for-trade, delivery only).
- Re-run EXP-11 as EXP-12 "NSE+BSE universe" (new registration; same styles, universe = shares from both
  exchanges) and report the difference. Most strategies use top-200/500 by traded value, so BSE-only names will
  rarely enter; say so if that is what happens.

### 9.3 Build the best-evidenced prediction model (after 9.1; register in EXPERIMENTS.md BEFORE running)
Working design (from the 2026-10-24/25 research; refine with 9.1): monthly cross-sectional ranking, long-only.
- Universe at each month end: top 500 by 60/126-day median traded value, >= 12 months history, raw price >= Rs 20.
- Features (percentile ranks per month, data up to that close only): 12-1 and 6-1 month momentum, 1-month reversal,
  distance to 52-week high, 60-day volatility, 252-day beta vs NIFTYBEES, log traded value, Amihud illiquidity, max
  daily return last month. Target: rank of next month's return.
- Models: M1 12-1 momentum alone (benchmark); M2 equal-weight blend of feature ranks with signs fixed in advance;
  M3 ridge regression in pure Python (normal equations, lambda fixed), expanding window, refit every January after a
  5-year burn-in, one-month purge between training labels and the prediction date; optional M4 small gradient-
  boosted stumps in pure Python only if 9.1 says trees beat linear (Qlib: LightGBM > linear > LSTM).
- Portfolio: top 10 equal weight, next open, hold while in top 30%; Upstox charges; protection overlay from 9.1
  (e.g. NIFTYBEES 10-month filter or vol targeting) as a separate pre-registered variant.
- Held-out: lock 2019 (or 2023) onward, run once at the end. Adopt M3 only if IC t >= 3, beats M1 after costs in the
  held-out period and in >= 60% of rolling 3-year windows, deflated Sharpe >= 0.95, PBO <= 0.10. Otherwise say so
  plainly and keep the simpler style. Add the result as a style card in the Strategy Lab (tier by its worst fall).

### 9.4 Then
- Upstox token (expected ~29 Oct): section 7.10 go-live checklist; re-run EXP-9 on Upstox history.
- Daily routine: add `tools/history.py sync` (only new days) to routine close so the lab data stays current.
- Keep every rule in sections 6 and 7: no orders, paper true, no F&O/short/margin, pre-register, log here.
- 2026-10-25 (Claude Code session resumes from commit 755564c; section 9 in order): **9.2 BSE data layer.**
  Probed from the Mac: BSE's public folder (www.bseindia.com/download/BhavCopy/Equity/, Referer bseindia.com)
  has files from **March 2006 only** (every 2003-2006 name variant answers BSE's HTML not-found page, HTTP 200;
  Utkarsh asked for 2003/2004: not available); EQDDMMYY_CSV.ZIP to 2024-07-05, EQ_ISINCODE_DDMMYY.zip (adds ISIN)
  from Dec 2016, UDiFF BhavCopy_BSE_CM_0_0_0_YYYYMMDD_F_0000.CSV from 2024-07-08. ndt/history.py kind "bse"
  (parse_bse, bse_url, names book data/history/bse-names.json), pace 1 s (net.MIN_GAP), `tools/history.py sync
  --only bse` (also part of a plain sync). Groups kept as series codes: A/B/B1/B2/S/E -> 69, X/XC/XD -> 88
  (normal trading, BSE charges Rs 10,000 a crore), T/TS/XT/Z -> 66 (trade-for-trade, never in a universe); dropped
  debt F/FC/G/GC, SME M/MT/MS, IF/IT, P/ZP (Rs 1 lakh a crore), others. **BSE charges from BSE's own page**
  (bseindia.com/static/members/tfequity, read 2026-10-25): A/B and non-exclusive Rs 375/crore (0.00375%), exclusive
  E/F/G/I/W Rs 275, M/MT/TS/MS/IF/IT/R Rs 275, X/XT/Z Rs 10,000 (0.1%), P/ZP Rs 1,00,000 (1%); costs.delivery_order
  takes exchange_pct. match_bse(): a BSE share is the same company as an NSE share by ISIN, else by prices (sampled
  every 10th session within 1%, confirmed within 2% on >= 80% of common sessions, >= 20 of them); dual-listed
  companies keep NSE prices, and their BSE sessions before the first NSE session are kept as "BSE:<code>" only
  when >= 252 sessions; BSE shares with < 252 sessions are dropped (no universe can use them). panel_nse_bse()
  caches data/history/panel-nse-bse.pickle. BSE-only shares: no corporate-action feed (BSE API 403) so only the
  opening-gap inference adjusts them and dividends are missing (returns understated); lab slippage SLIP_BSE_ONLY
  0.50% a side. lab.TRADABLE = (69, 88); NSE-only results are unchanged (no code 88 in NSE data). tools/lab.py
  run/show/picks --exchanges nse,bse -> data/lab/results-nse-bse.json; `tools/lab.py compare`. Tests:
  tests/test_bse.py (168 tests in all; the handoff's 160 was 159 when this session started).
- 2026-10-25: **Market falls log + market conditions log** (Utkarsh: "if the market was all over down, search for the
  reason"; "keep all reasons in logs so it can help predict future problems and how much it would affect"; "logs
  of current affairs ... buy/sell/do nothing"). **tools/falls.py find|show** -> data/lab/falls.json: NIFTYBEES
  (dividends included) swings of >= 10%, down-swings merged while no rally beats the starting peak; >= 20% = bear
  market. 17 falls 2002-2026: 7 bear markets (2002-03 -21%, 2004 -29%, 2006 -30%, 2008 -60% with the median top-500
  share -73%, 2010-11 -27%, 2015-16 -22%, 2020 -36%) and 10 corrections, incl. **2026-01-02 -> 2026-03-30 -14.8%, not
  recovered by 2026-10-23**. Each: breadth (top-500 median, share down > 20% / 40%), Midcap/Smallcap 100 (2012+),
  NIFTY P/E-P/B-yield at peak and trough (2012+), each lab style's damage, and causes merged from
  research/market_falls.json (being researched with sources; never guessed). **tools/conditions.py
  build|today|readout**: data/conditions/history.json (daily 2002+: NIFTYBEES, % from high, 10-month and 200-day
  trend, NIFTY P/E/PB/DY/VIX 2012+, weekly breadth = share of top 500 above their 200-day average) and
  data/conditions/log.jsonl (one live snapshot per run: FII/DII net, global cues, ~120 market headlines from the 4
  publisher RSS feeds tagged into 14 categories). Readout: the ONE registered rule (EXP-11 trend) plus context, each
  with what followed in the past (next-12-month NIFTYBEES median / worst / share negative, months and distinct
  years). Found: NSE switched NIFTY P/E to consolidated earnings on 31-Mar-2021 (40.4 -> 33.2 overnight, index flat),
  so valuation percentiles use 2021-03-31 onward only. First readout (close 2026-10-23): trend rule OUT (below the
  10-month average); P/E 19.1 = lowest since the basis change; 13.6% below the high; breadth 38%. Honest record of
  the trend rule's state: next-12-month median after OUT days +16% vs +14% after IN days (it protects only by
  skipping the worst falls, not by timing). research/9.1a and 9.1b hold the prediction and protection passes.
  Tests: tests/test_falls_conditions.py (174 in all).
- 2026-10-25: **9.1 research done** (research/9.1a prediction, 9.1b protection, 9.1c live vs backtest: live factor
  funds kept ~10-25% of their backtested edge; NIFTY200 Momentum 30 ~13% since its 2020 launch; plan as if earning the
  index). **9.3 EXP-13 monthly ranking model** (ndt/rank.py, tools/rank.py dev|heldout|show|picks; registered with
  frozen code at 6d670d1, 70/30 split per Utkarsh: learn 2003-2018, test once 2019+). Result in EXPERIMENTS.md:
  candidate M2 (fixed-sign composite of 7 price signals) held-out IC 0.056 t 3.0, +21.5%/yr, worst fall -31%, Sharpe
  0.98 vs NIFTYBEES +11.0% / -36%; plain momentum +27.3% / -51%; checks 2 of 5 pass -> not adopted as "beat
  momentum"; trend overlay -13% worst fall at +13.4%/yr (fails the registered 2-point cost limit). data/lab/
  rank-dev.json, rank-heldout.json (the held-out command refuses a second run), rank-scores.json (walk-forward scores).
  **My portfolio** (Utkarsh: "tell you which stocks I bought and how much, so you do the maths; buy/hold/sell"):
  journal table holdings (symbol, buy date, qty, buy price, optional charges; never account details);
  tools/holdings.py add|sell|remove|list|refresh -> data/holdings.json: value at the latest stored NSE/BSE close,
  Upstox delivery charges both ways, profit after charges, tax estimate (STCG 20% <= 12 months, LTCG 12.5% above
  Rs 1.25 lakh a year), rule flags BUY MORE / HOLD / REVIEW with reasons (EXP-13 M2 percentile labelled unproven,
  200-day trend and 52-week-high distance, the EXP-11 market trend rule). Dashboard: new tabs **My portfolio** (add /
  mark sold / remove form, totals, flags) and **Market** (conditions readout + falls log with causes and each
  style's damage), and an EXP-13 card on top of the Strategy Lab; server routes GET /api/holdings /api/conditions
  /api/falls /api/rank, POST /api/holdings and /api/holdings/<id> (token + origin), run tools holdings-refresh,
  conditions-today, conditions-build, falls-find. .claude/launch.json now uses port 8790 (8787 is taken).
  Falls log: 7% dips tier (Utkarsh asked for smaller dips): 57 dips, causes for the 17 falls + 2013 in
  research/market_falls.json (research agent, sources at the time; 2026 entries approximate); the 39 other dips are
  being researched. Tests: tests/test_holdings.py, test_rank.py (186 in all). Verified in the browser: Market and
  My portfolio tabs render, no console errors.
- 2026-10-25: falls log complete: all 57 dips of 7% or more now have researched causes (research/market_falls.json
  "dips"; second pass ran out of search budget, so several 2009-2023 legs cite event-level sources such as
  Wikipedia, worth a spot-check; Sep-2003 and Jun-2004 dips have no press trace and may be NIFTYBEES thin-trading
  artefacts). Patterns logged there: FII outflows in 16 of 18 falls; global crises deepest; RBI tightening started
  or deepened ~8 dips and never ended a fall; Budget days started or deepened 5 dips; oil > $100 + record-weak rupee
  + FII exit recurs (2008, 2013, 2018, 2026). Market tab lists every dip with its trigger.
- 2026-10-25: Cowork plugin 1.2.0 (20 skills): added nse-portfolio (tools/holdings.py), nse-market (tools/conditions.py,
  tools/falls.py) and nse-rank (tools/rank.py) in tools/build_plugin.py; nse-day-trader.plugin rebuilt (44 KB).
- 2026-10-25: **EXP-12 done (9.2 complete).** BSE sync finished (5,093 sessions 2006-03-01..2026-10-23, 383 MB, 0
  failures; it stopped once at 2022-02-07 on a malformed line, fixed in parse_bse with a test, logged in EXPERIMENTS).
  Merged panel 7,589 shares (2,573 BSE-only). Result: no change for index/allocation styles; lowvol30 17.3 -> 17.6%;
  breakout/trend_template within 0.3 points; momentum30 20.5 -> 19.1% and momentum12_1 19.9 -> 16.1% (labels -> mixed),
  because momentum bought small BSE-only shares after steep runs that then fell 74-95% (RRIL, TUNI TEXTILE, SVC RES).
  Strategy Lab stays NSE-only; a BSE-only quality/liquidity guard would be a new registration. Dashboard: collapsible
  EXP-12 card in the Strategy Lab (/api/lab_bse = data/lab/results-nse-bse.json).

## 10. NEXT PLAN: "Under Rs 100" funnel + chart-pattern library + current-affairs research (Utkarsh, 2026-10-25)

Utkarsh asked: analyse stocks under about Rs 100 (budget Rs 25,000, so 8-10 names are affordable), use their whole
chart, the known profitable chart patterns, and current affairs of the stock's field to shortlist names he can buy.
Be honest throughout: no model gets "all stocks correct"; target a shortlist that beats NIFTY a bit more often than
not, worst fall shown next to every return. Low price is a RISK factor (operators, penny shares; EXP-12: small BSE-only
runs fell 74-95%), so guards come first.

10.1 Funnel (tools/funnel.py): NSE EQ, raw close Rs 20-100 (Utkarsh to confirm 100 or 150), 126-session median traded
value >= Rs 2 crore, not ASM/GSM/T2T (BE/BZ), locked-circuit days < 10% of the last 126, pump guard (6-month rise >
150% with value below Rs 5 crore -> out), >= 252 sessions. Point-in-time from data/history (survivorship-free).

10.2 Pattern library (ndt/patterns_stock.py), each detector a pure function on adjusted daily OHLC + traded value,
exact definitions written BEFORE testing: 52-week-high breakout, Darvas box breakout, volatility-contraction (VCP:
2-4 shrinking pullbacks + breakout), cup and handle, double bottom (W), inverse head and shoulders, ascending
triangle, bull flag / pennant, 200-day reclaim, golden cross, gap-up hold, NR7 inside-day breakout; bearish ones as
warnings (head and shoulders top, double top, breakdown below 200-day). Sources for definitions: Bulkowski
"Encyclopedia of Chart Patterns" (US stats, before costs), Lo-Mamaysky-Wang (2000) kernel method, Minervini (VCP),
Darvas; BennyThadikaran/stock-pattern (GPL: copy ideas, not code). Add NSE delivery % (sec_bhavdata_full) as a
feature (real buying vs intraday churn).

10.3 Test every pattern (EXP-15, register first): events on the funnel universe AND on the top-500 universe,
signal at close, buy next open, exits fixed in advance (hold 20/60 sessions, or the pattern's own stop/target), after
Upstox charges. Development 2005-2018, held-out 2019+. Keep a pattern only if held-out excess vs same-day universe
average > 0 with t >= 2 and same sign in both halves (expect ~5% false hits: say how many tested). EXP-14 already
found NIFTY-level patterns useless; stock-level is a new question.

10.4 Model: surviving patterns become features in the EXP-13 monthly ranking (plus delivery %, results surprise
from NSE XBRL, sector relative strength), walk-forward, compared with M2 and NIFTY; register as EXP-16.

10.5 Current-affairs layer (research, not a black box): GDELT (free, 15-min updates, 65 languages; check how far its
history goes for a backtest) + NSE filings + Upstox News (when the token works) + the 4 publisher RSS feeds, tagged by
sector and by the 5 outside drivers (USA rates/dollar/FII flows, China demand/stimulus, oil & Middle East, Japan
rates/yen, Europe). When a funnel stock fires a surviving pattern, build a research note: company filings and
results, sector news, the outside drivers that hit that sector (e.g. oil up -> paints/airlines/OMCs), past behaviour
of that pattern on that stock and sector, risks. An LLM may summarise text; it never decides (the Alpha Illusion
lesson). Output a probability band from history (e.g. "this pattern in this universe: 55% beat NIFTY over 60
sessions, median +3%, worst -28%"), never a price promise.

10.6 Dashboard tab "Under Rs 100": daily top 10 with reasons, risks, shares for the budget, suggested stop; every pick
journaled and graded at 1 week / 1 month (tools/grade.py); paper only for >= 3 months before Utkarsh uses money.
- 2026-10-25 (Claude Code, section 10 from commit ed328ee): **10.1 funnel** ndt/funnel.py + tools/funnel.py
  today|why|history. Point-in-time guards: raw close Rs 20 to the cap (config "funnel_max_price", default 100; Utkarsh
  left 100 vs 150 open, so EXP-15 tests both), series EQ, >= 252 sessions and traded in the last 5, 126-session median
  traded value >= Rs 2 cr, locked at one price (high = low) on < 10% of 126 sessions, pump guard (6-month rise > 150%
  with median value < Rs 5 cr); today also GSM/ASM via ndt/surveillance (blocked when listed). Close 2026-10-23:
  110 pass at Rs 20-100 (+10 dropped by GSM/ASM), 195 at Rs 20-150; history 25-120 a year since 2004. NSE only
  (EXP-12: BSE-only cheap runs collapsed). data/funnel/today.json. Tests: tests/test_funnel.py (193 in all).
- 2026-10-25: **10.2 stock pattern library** ndt/patterns_stock.py: 12 bullish detectors (high52_breakout,
  darvas_breakout, vcp_breakout, cup_handle, double_bottom, inverse_hs, ascending_tri, bull_flag, reclaim_200,
  golden_cross, gap_up_hold, nr7_breakout) and 3 bearish warnings (double_top, hs_top, break_200), exact definitions
  in the module docstring written before any test; each fires on the first completion session using sessions <= k
  only (swing points = close extremes of +-5 sessions, usable only 5 sessions later; a 2-session look-ahead in the
  first draft was caught by tests/test_patterns_stock.py and fixed before any run). Delivery % (sec_bhavdata_full)
  exists only from 2020, so it cannot be a development-period feature; noted for 10.4. Cost fact for 10.3: Upstox
  delivery round trip is 3.05% on a Rs 2,500 position (Rs 25k / 10 names), 1.64% on Rs 5,000, 0.51% on Rs 25,000.
- 2026-10-25: **10.3 EXP-15 done** (tools/stockpatterns.py run|show|today; data/lab/stockpatterns.json; registered
  at d485b67 with Utkarsh's path: learn on cheap shares, keep on 2019+, transfer to costly, fallback all500). Kept on
  the Rs 20-100 funnel: high52_breakout (60 sessions: +4.10% dev / +2.60% held-out vs the funnel average, t 3.9;
  transfers to costly shares +1.38% t 4.4), cup_handle (60: +2.46% / +5.44%, cheap shares only), double_top as a
  warning (-2.40% / -2.30%). Not kept: darvas, VCP, bull flag, double bottom, inverse H&S, triangle, NR7, golden
  cross, 200-day reclaim; gap_up_hold LOSES in both halves. Only ~45% of high52 events beat the average (few big
  winners). Costs decide: Rs 2,500 positions (3.05% round trip) kill the high52 edge; Rs 5,000+ keep it.
  ndt/gdelt.py (GDELT DOC 2.0: timestamped headlines, dates back to at least 2020, paced 6 s, cached) added for 10.5.
- 2026-10-25: **10.5 current-affairs layer.** ndt/gdelt.py (GDELT DOC 2.0, free: timestamped headlines from Indian
  and world outlets, dates back to at least 2020, 429 when faster than 1 request / 5 s, paced 6 s, cached in
  data/cache/gdelt/; market_day() = that IST day's Indian market headlines). ndt/drivers.py: NSE industry per share
  from NSE's own constituent lists (ind_niftytotalmarket_list.csv + ind_niftymicrocap250_list.csv, 755 shares;
  only 85 of the 195 Rs 20-150 funnel shares are listed: the rest say "industry not listed"), the five outside
  drivers Utkarsh named (US rates/dollar/FII, China, oil/Middle East, Japan/yen, Europe) plus RBI, rupee, budget/tax,
  monsoon, with GDELT queries and headline tags, and a rule-of-thumb industry-exposure map labelled untested.
  tools/note.py SYMBOL: research note (price + funnel, patterns in the last 20 sessions with their EXP-15 record and
  outcome range, EXP-13 percentile, NSE filings + GDELT company headlines, sector drivers + 3-day driver headlines,
  market trend rule, plain risks) -> data/notes/SYM-date.json/.md. tools/stockpatterns.py dist -> outcome ranges per
  pattern (beat share, median, 10th percentile, worst) from the same EXP-15 events (EXP-15's decision unchanged).
  tools/drops.py proof -> research/raw/gdelt_proof.json: each past-year 1%+ move day's own market headlines with
  times and categories (dated proof for the drops/gains sheet; the narrative research agents hit the usage limit).
  Tests: tests/test_drivers_note.py (206 in all).
- 2026-10-25: **10.6 "Under Rs 100" tab.** tools/under100.py daily|show -> data/under100/<date>.json + today.json:
  funnel (with today's GSM/ASM), shares with a double top in the last 20 sessions excluded (EXP-15 warning), first
  the shares where an EXP-15-kept pattern (high52_breakout, cup_handle) completed in the last 5 sessions, then the
  composite score (EXP-13 M2 signs) ranked within the funnel; top 10 with reasons (pattern + its 2019+ record from
  stockpatterns-dist.json; composite rank, labelled unproven unless EXP-16 passes), risks, shares at budget / 5
  positions (cost reason), a suggested stop = max(close - 2 x ATR20, close x 0.90) on a Rs 0.05 tick (sizing only:
  EXP-15 held without stops). Each pick journaled as kind under100 (as_of = the close date) and graded by
  tools/grade.py at 5d and 20d (new UNDER100_HORIZONS; same Yahoo daily measurement vs NIFTY). Dashboard: new
  "Under ₹100" tab (paper-only banner, what the tests found, today's ten, a Research note button per pick running
  tools/note.py), server FILES under100/stockpatterns/rank2 and run tools under100-daily, funnel-today, note.
  Tests: tests/test_under100.py.
- 2026-10-25: **EXP-16 done (10.4).** Cheap-share ranking: rank skill strong out of sample (2019+ IC t 5.0-6.6), but
  the candidate R3 (stumps + patterns) earned less than the plain composite R1 (top 5 at Rs 25,000: +17.4% / -54% vs
  R1 +23.0% / -43%; NIFTYBEES +11.0% / -36%); PBO 1.0 -> does not pass. Transfer to costly shares IC t 2.0 (marginal).
  Fallback all500: R2 (patterns) +22.8% / -28% vs R1 +23.6% / -38% at Rs 2 lakh. Under Rs 100 tab now says its
  pattern-first order is not the tested winner, shows the outcome ranges (data/lab/stockpatterns-dist.json), and has a
  "How to read this table" box (Utkarsh asked whether these are stocks to buy: no, a paper-tracked research list;
  the stop column is "Stop if held", untested). Today's list journaled (kind under100, as_of 2026-10-23).
- 2026-10-25: **Under Rs 100 tab rewritten in plain language** (Utkarsh: "make it user friendly, I am not able to
  understand how to read this table"). One card per share: name and industry (NSE lists, else universe.json names),
  price, a "watch on paper" tag; "Why it is on the list" in plain sentences; "If you track it on paper" (shares for
  one part of the budget, the exit idea and the rupees lost there, the automatic 1-week and 1-month check dates from
  grade.next_sessions); "How similar picks did before" (10-dot picture: about 6 in 10 made money; typical +5%, 1 in 10
  lost 20%+, worst -73%, from stockpatterns-dist.json; for score-only picks EXP-16 R1's +23%/yr, worst -43% vs NIFTY
  +11%, -36%); "What could go wrong" in plain words; a research-note button. A 3-step "start here" box on top
  (ideas to watch, not to buy; tracked on paper; check the Evidence tab after 3 months); the technical how-it-works
  text moved into a "Details for experts" fold. tools/under100.py adds the plain fields (name, industry, plain_why,
  record, plain_risks, check_dates). Checked in the browser at desktop and phone width: no console errors, no
  sideways scroll.
- 2026-10-25: **Utkarsh chose the Rs 150 cap.** config.json "funnel_max_price": 150 (config.example.json gains the key
  with the default 100). The Under tab's label, the funnel, notes and the list follow the config; the plain record
  uses the matching EXP-15 universe (cheap150: 52-week-high breakouts 2019+ held ~3 months: about 6 in 10 made money,
  typical +5%, 1 in 10 lost 19%+, worst -75%, 2,023 cases); the score-only record says it was tested on Rs 20-100
  (EXP-16). Journal: the 10 Rs 100-cap picks of 2026-10-23 were closed with a note (still graded); the Rs 150 list's
  10 picks are open with details.cap = 150 (6 names were in both lists and were reopened). Funnel at the close of
  2026-10-23: 206 shares at Rs 20-150.
- 2026-10-25: **"Same-day odds" tab** (Utkarsh asked for a tab of "stock names which will give profit in a day from
  market start to market close, even a few rupees"). No such list can honestly exist, so the tab shows the record
  instead: tools/sameday.py build|show -> data/lab/sameday.json. Last 12 months (2025-10-24..2026-10-23), 1,173
  liquid NSE shares (EQ, median value >= Rs 2 cr, close >= Rs 20), 286,755 share-days: open -> close made money on
  43.1% of share-days before charges and 37.3% after Upstox intraday charges (Rs 13.57 per Rs 5,000 round trip;
  slippage not included); average day -0.16%; 0 of 1,173 shares won on 60%+ of days in the last six months; the
  first-half top tenth fell from 47.5% to 38.5% (half-to-half correlation 0.27). Tab: plain answer ("No"), the four
  numbers, the "lucky streaks do not last" table, a lookup box per share, SEBI's 71% intraday-loser figure.
  Tests: tests/test_sameday.py.
- 2026-10-25: **Upcoming IPOs in plain words** (Utkarsh: "a list of all upcoming IPOs which can perform good").
  tools/ipostats.py fetch|measure|show|upcoming. NSE no longer publishes the consolidated subscription after an
  issue closes, but ipo-detail still has each past issue's final NSE-ONLY bids by category (QIB, NII, retail,
  total) and the issue size text: fetch caches 472 mainboard issues listed since 2016 in data/ipo/history/ (NSE
  answers slowly, ~15-20 s each, so the first fetch takes ~2 hours; resumable). EXP-17 registered (commit 362aeda):
  which bidding-time facts went with better listings and first years (Spearman, dev 2016-2022, held-out 2023+), plus
  base rates by QIB bucket. `upcoming` -> data/ipo/upcoming.json: each current/upcoming issue with its facts (dates,
  band, one lot from the live Bid Lot), live NSE-only bids, and a plain headline: "too early to tell" until QIB bids
  exist; then the record of past IPOs with similar QIB bids. Dashboard IPOs tab: the plain section on top, the full
  detail cards below. Upcoming at 2026-10-25: EDELALTS (26-28 Oct), BLSPOLY and SFCTECH (27-29 Oct), MKSONS
  (28-30 Oct); one lot ~Rs 15,000 each. Tests: tests/test_ipostats.py.
- 2026-10-25: **Upstox report import** (Utkarsh: "if I buy/sell using Upstox, can you fetch it?"). Facts checked:
  the Analytics Token reads portfolio/funds only from a registered static IP and not the order book (Upstox API
  overview); the daily OAuth token can read holdings/orders but must be renewed daily. So step one is a file import:
  ndt/importer.py reads an Upstox holdings report or tradebook (CSV, or .xlsx via stdlib zip/XML), finds the table
  by its column names (rows above it, with the client's name and code, are skipped unread), keeps only share (symbol,
  or ISIN -> NSE symbol via universe.json), quantity, price, date and side. Holdings report -> one row per symbol
  (ref holdings:SYM, a newer report updates it); tradebook -> buys as lots, sells close the oldest lots first
  (FIFO, partial lots split); every row has a content ref so a re-import never duplicates (journal holdings gains a
  ref column, migrated in place). tools/holdings.py import FILE; dashboard My portfolio: "Bring in your Upstox
  report" upload (POST /api/holdings/import, base64 JSON, 5 MB cap, bytes never saved; the server's 100 KB body cap
  is raised only for this route). Tests: tests/test_importer.py. Not yet seen: a real Upstox export (column names are
  matched loosely; adjust ndt/importer.py synonyms if a real file is not recognised).
- 2026-10-25: **Hourly plan-of-action check** (Utkarsh: "have an agent work on my portfolio hourly and suggest my
  next plan of action"). tools/hourly.py [--show] [--no-network] -> data/hourly/latest.json + latest.md, appended to
  data/hourly/<date>.jsonl. Re-values open holdings (Upstox live with a token, else Yahoo delayed, else NSE close),
  then per holding: under its exit idea (under100.stop_for: 2 ATR20 under the last close, at most 10%; a rule of
  thumb, not a tested exit), a 5%+ move today, important NSE filings in the last 3 hours, the holdings rule flag
  (REVIEW -> urgent); plus the EXP-11 trend rule, NIFTY/VIX now, the top 3 Under ideas not held, and IPOs bidding or
  closing today (live NSE bids refreshed only when one is bidding or the file is > 6 h old). Headline in plain words
  ("No holdings yet ...", "N things need a look: ...", "Nothing urgent ..."). Dashboard Today tab: "Your plan for
  this hour" card with a Check now button (run tool hourly). **Scheduling belongs to the master account** (Utkarsh's
  2026-10-24 decision): run `cd ~/nse-day-trader && python3 tools/hourly.py` every hour 9:30-15:30 IST on market days;
  it never places or approves orders. Plugin 1.3.0 (21 skills): nse-hourly added, nse-portfolio documents `import`.
  Upload route tested over HTTP (token/origin required, oversize body drained then refused). Tests: test_hourly.py,
  test_dashboard upload test (220 in all).
- 2026-10-25: **Past-year moves with dated proof** (Utkarsh's request: every drop and gain of the year with its news
  and proof, saved for later analysis). tools/drops.py measure (29 down + 23 up days of 1%+, 10 swings of 3%+, with
  sectors, gap, VIX, breadth), proof (GDELT: each day's Indian market headlines with publish times; GDELT throttles
  harder than its stated 1 request / 5 s, so ndt/net.py now paces it at 10 s and the proof run resumes the missing
  days), sheet -> research/past_year_drops.csv (committed) and data/lab/drops.json: per day the headline themes
  (categories with >= 2 headlines), the top 5 headlines as proof, and a drivers summary by direction ("down:oil",
  "up:earnings" ...) over the year and the last 90 days. Market tab: "The past year, day by day" table (day, NIFTY
  move, sectors hit hardest, what the news was about, top headline with more in a fold) and the last-90-days
  drivers line. Themes are counted from headlines, not written analysis; the written research agents hit the usage
  limit and can be resumed later for narrative summaries.
- 2026-10-25: **EXP-17 done.** 470 issue records fetched (data/ipo/history/, 2 without a listing session), 468
  measured (data/ipo/stats.json). QIB demand strongly predicts the listing day (25x+: ~95% listed above the issue
  price, median +30-35%; < 5x: 41%, -2%; rho 0.66 held-out, t 14.4) but has no link to the first year vs NIFTYBEES
  (all buckets beat it 40-47% of the time; overall median -8%). The IPO cards (data/ipo/upcoming.json, refreshed)
  now show the overall record, and during bidding the record of past IPOs with the same QIB demand.
- 2026-10-25: **Private GitHub backup** (Utkarsh: "yes, push it to a new private GitHub repo"):
  https://github.com/Porcedious/nse-day-trader (visibility PRIVATE, branch master, remote "origin"; created with gh,
  the Mac's logged-in account Porcedious). Checked before pushing: no secrets/, config.json, tokens, PAN-style IDs or
  client codes anywhere in history; the only data/ files ever committed are the three sealed blind-test files
  (market predictions, committed on purpose). Largest file: tests/fixtures/probe/nse_ratios_JPL.zip, 24 MB. From now
  on: commit as before, then `git push` (the master agent too).
- 2026-10-25: past-year headline proof finished for 47 of 52 move days (45 with articles; GDELT still answered 429 for
  5 days even at 10 s pacing with 20 s backoff: `python3 tools/drops.py proof` again fills them, then `sheet`).
  research/past_year_drops.csv and research/raw/gdelt_proof.json updated.
- 2026-10-25: past-year headline proof completed as far as the sources allow: GDELT answered for 12 May and 5 March
  on slower retries (60 s apart after a 2-minute cool-down), then kept refusing 13 Mar, 27 Mar and 13 Oct (HTTP 429 /
  timeout). Those three came from web searches instead (source labelled "web search ... GDELT refused these
  dates", titles exactly as the search listed them, themes taken from the reports): 27 Mar -2.09% (US-Iran conflict,
  Brent > $109, rupee record 94.82, FII selling; 2 headlines), 13 Oct +1.60% (IT rally after HCLTech's results,
  firmer rupee; 2 headlines). 13 Mar -2.06%: no report dated that day found, marked as such with only the week's
  context. tools/drops.py themes() accepts a web entry's named themes; the Market tab shows an entry's note.
  Result: 52 of 52 days have an entry, 49 with headlines as proof (13 Mar and two GDELT days with 0 articles have none).
- 2026-10-26 06:35 IST: EXP-18 live forecast-and-learn loop (Utkarsh: "make predictions [on the live market] and learn
  from them ... learning saved so other agents can keep on learning"). tools/live.py: predict (each market hour,
  sealed sha256 file forward/<date>/<HHMM>.json, --commit commits + pushes it), grade (after 15:20, every sealed day
  not graded, up to 55 days back), learn (forward/learning.json + LEARNING.md: scoreboard, by hour/group, reliability,
  day log), note (the day's market reason with a source). forward/ and LEARNING.md ARE committed (no holdings in
  them); data/live/latest.json feeds a new "Live forecasts" card on the Today tab. Registered in EXPERIMENTS.md
  before the first live run; tests/test_live.py (9 tests). Replay check on 23 Oct 11:00 (real Yahoo data, not
  part of the test): 17 forecasts, 88% inside the 90% range, both models worse than the coin that day.
- 2026-10-26 06:40 IST: SCHEDULES NOW LIVE IN THIS ACCOUNT (Utkarsh, 2026-10-26: "put the scheduler in your system";
  this replaces the 2026-10-24 decision that schedules belong to the master account). Claude app scheduled tasks
  (~/.claude/scheduled-tasks/): nse-live-hourly, cron "0 10-15 * * 1-5" (runs `python3 tools/live.py predict
  --commit` then `python3 tools/hourly.py`, reports in plain words); nse-live-close, cron "45 15 * * 1-5" (the app
  adds a few minutes; `python3 tools/live.py grade --commit`, a dated market-reason note with a source via
  `tools/live.py note --commit`, one HANDOFF line, commit + push). Both prompts carry the safety rules (no orders, no
  secrets, frozen models, not advice). They run only while the Claude desktop app is open; a missed run fires at
  the next launch (predict then does nothing after 15:15; grade catches up on any missed day). If the master
  account also schedules hourly.py, the duplicate is harmless (predict keeps one sealed file per hour).
- 2026-10-26 06:45 IST: EXP-18 amended BEFORE any live forecast (Utkarsh: "start scheduler just at time of market
  open so that you can predict and see your suggested stocks made profit or not for that day"): tools/live.py
  VERSION 2 adds a 09:20 open run and a profit check per forecast (whole shares for Rs 5,000 bought at the forecast
  price, sold at 15:15, Upstox intraday charges, no slippage: chance from the same past moves, the price needed to
  cover charges, graded in rupees). The day's first run is reported as "bought at the open" by group in
  LEARNING.md, the close summary and the Today card. Models, shares, target and review rule unchanged. Replay of 23
  Oct (09:21 and 11:00, real data, not part of the test): 0 of 17 open buys made money after charges on a falling
  day (Under list net -Rs 427 on Rs 24,721). Note: app/server.py keeps index.html in memory; restart the dashboard
  after editing it.
- 2026-10-26 06:50 IST: two more Claude app scheduled tasks (Utkarsh asked for a market-open start and an evening
  data refresh): nse-live-open, cron "20 9 * * 1-5" (the app dispatches at 09:21; `tools/live.py predict --commit`,
  one retry after 3 minutes if Yahoo lags, then `tools/hourly.py`; reports the Under-list profit chances; notifies
  this session); nse-evening-refresh, cron "0 20 * * 1-5" (dispatched 20:07; `tools/alerts.py clock`, `history.py
  sync` (~30 s), `history.py status` to confirm today's bhavcopy arrived, `under100.py daily` (~1 min), `grade.py
  run`). nse-live-close's prompt now reports whether the open-run Under-list buys made money after charges. Full
  daily cycle: 09:21 open forecasts -> hourly 10:00-15:00 -> ~15:52 grade + learn + note -> ~20:07 data + new list.
- 2026-10-26 07:10 IST: EVERYTHING SCHEDULED MOVED TO THE CLOUD (Utkarsh: "run all things in cloud ... works even
  when my laptop is off ... run it from mobile"; "save all the data so that i can even run these scheduler with
  master agent so keep log for it as well"). Probe first: a GitHub Actions runner reached Yahoo 5m bars, NSE
  archives, the NSE website API, BSE and Google News (GDELT answered 429 as usual). Built:
  * tools/cloud.py `run open|hourly|close|evening|auto` (every runner uses it: pull, job, cloud/STATUS.md, a line in
    cloud/runs.md, commit only its own files, push), `pull` (Mac: cloud work into data/ and the journal), `backup`
    (Mac: data/ to the private release data-snapshot), `needs-data`. ndt/gitsync.py: pull/commit/push with 3
    rebase retries, runner name (github-actions / $NDT_RUNNER / mac), log_run. .gitattributes: union merge for
    cloud/runs.md and forward/notes.jsonl.
  * .github/workflows/live.yml (09:20, 10:00-15:00 hourly, 15:45 IST) and evening.yml (20:00 IST: NSE sync, Under list
    -> cloud/under100/<date>.json, Actions cache save, Friday refresh of history-nse.tar in the release). TZ
    Asia/Kolkata, concurrency group nse-cloud, contents: write.
  * RULE CHANGE at Utkarsh's request: holdings now live in cloud/holdings.json (committed to the PRIVATE repo; symbol,
    dates, qty, prices, charges, via, note, status, import ref; never account details). ndt/journal.py holdings
    functions read/write that file (old table rows move over once); tools/holdings.py and app/server.py pull
    before a change and commit + push after it. data/ stays uncommitted.
  * DATA SAVED: private release data-snapshot = history-nse.tar (354 MB), history-bse.tar (401 MB), data-rest.tar.gz
    (105 MB: journal, research results, IPO files, caches); scanned first: no tokens or PAN-style IDs.
  * SCHEDULES.md (the cycle, where results are, running from the master agent's account, data restore, limits);
    schedules/claude-app-{open,hourly,close,evening}.md (backup prompts for any Claude account, NDT_RUNNER names
    the runner); schedules/claude-cloud-reason.md (the daily market-reason routine).
  * Under list: tools/under100.py record_picks() (used by cloud.py pull to journal lists the cloud built).
  Tests: tests/test_cloud.py (4); holdings/importer tests point at temp holdings files. 234 tests OK.
- 2026-10-26 07:20 IST: cloud verified on GitHub. `live` (job close, manual) committed and pushed from the runner;
  `evening` (manual) seeded data/ from the release in 14 s, synced NSE, built the Under list (as of 23 Oct: the
  same 10 picks, stops, funnel of 206 and 11 surveillance drops as the Mac's own run) and saved the Actions cache,
  2 min 20 s in all. Claude-app tasks in Utkarsh's account: nse-live-open, nse-live-hourly and nse-evening-refresh
  now carry the schedules/claude-app-*.md backup prompts (`NDT_RUNNER=mac python3 tools/cloud.py run ...`) and are
  switched OFF; nse-live-close became the 16:30 IST daily market-reason job (Mac stand-in). The Claude cloud
  routine for the reason (schedules/claude-cloud-reason.md) is NOT created yet: Utkarsh's Claude account has no
  GitHub connection (claude.ai/connect-github) and only "bridge" environments that run on the Mac; once both exist,
  create it for 11:00 UTC weekdays and switch the Mac task off. Dashboard: pulls the cloud's work at start, "Sync
  with cloud" button (tools/cloud.py pull: Under lists into data/ and the journal, cloud/hourly.json, latest forecast).
- 2026-10-26 (market reason, Mac): EXP-18 day 1 of 20; Brier coin 0.2500 / same time of day 0.2844 / same kind of morning 0.2554; inside the 90% range 68.2%; open-run Under-list buys 1 of 5 made money after charges (net -Rs 683.43); market: Sensex +0.66%, Nifty +0.68% in choppy trade, ending a four-day fall; metals and pharma led, crude and geopolitics capped gains (Business Standard).
- 2026-10-26 21:45 IST: UPSTOX TOKEN LIVE on the Mac (Utkarsh saved his Analytics Token, valid to 24/10/2027, in
  secrets/upstox.json himself, with a clipboard command that never shows it; never committed). tools/setup.py: every
  check OK, Upstox LTP RELIANCE 1201.8. Section 5 item 7 done, every Upstox path tested live: full quotes (data keyed
  "NSE_EQ:RELIANCE", mapped back by instrument_token; circuit limits present), LTP (cp = previous close), intraday 5m
  (75 bars 09:15-15:25, sorted), historical 5m (a week, holidays absent) and daily, news (dict per instrument key;
  heading, summary, published_time in ms, article_link: matches tools/news.py), IPOs (open 5, upcoming 25; issue_type
  "regular"/"sme"), fundamentals (income_statement, full_statement). Fixes: ndt/net.py tries IPv4 first (this
  network's IPv6 does not route: Upstox and Yahoo over IPv6 timed out, IPv4 answered in 0.13 s; Python waited 30 s
  an address, so setup.py hung); tools/ipo.py from_upstox() keeps Upstox's bidding dates and price band (SME issues
  had none) and the list says "dates not announced" when Upstox has none. Static IP not needed (holdings come from
  the report import); no Algo Trading app (orders stay manual). The GitHub cloud jobs keep using Yahoo (the token
  stays on the Mac; EXP-18 is frozen on Yahoo anyway). Test added: tests/test_ipo.py FromUpstox.
- 2026-10-27 13:00 IST: TRIGGER = CRON-JOB.ORG. Utkarsh set up cron-job.org on 2026-10-26 (after GitHub skipped the
  09:20 and 10:00 IST runs) to start the workflows through GitHub's API: `live` at :20 past each hour 09:20-15:20
  IST and 15:50, `evening` at 20:00 IST (first call 12:20 IST on 26 Oct; read back from the workflow_dispatch run
  history). GitHub's own crons (incl. the back-up crons added in 4d750c3) stay as a slow backup: their runs arrived
  22:19-02:06 IST on 26/27 Oct and changed nothing. Forecast slots are therefore 09:20-14:20 (one per hour; the 15:00
  slot is lost because 15:20 is past the 15:15 target), which EXP-18's "a run late in the hour still counts" covers.
  The cron-job.org token is Utkarsh's; it never enters the repo. SCHEDULES.md has a section on it. Day 1 of EXP-18
  (26 Oct, 85 forecasts): Brier coin 0.250 / same time of day 0.284 / same kind of morning 0.255; 68% inside the 90%
  range (scale needed 1.63); "down" calls right 12 of 37 on an up day; DHANBANK -12.7% after results filed 14:02
  (no results warning existed); open-run Under-list buys 1 of 5 made money, net -Rs 683.
- 2026-10-28 (market reason, Mac): EXP-18 day 3 of 20; Brier coin 0.2500 / same time of day 0.2764 / same kind of morning 0.2615 (3-day totals; today alone 0.2899 / 0.2812); inside the 90% range 78.8% (today 75.5%); open-run Under-list buys 4 of 5 made money after charges (net Rs 219.63); market: Sensex -0.48%, Nifty -0.22% to 22,699, IT -3% on AI worries, US-Iran strike reports, crude, Fed caution (Business Standard). Check: NIFTYBEES (Yahoo) rose 0.7% 09:20->15:15 while the report has Nifty down and near 22,700, a level that does not fit NIFTYBEES ~259; worth checking which source is wrong. No note was written for 2026-10-27.
- 2026-10-29 (market reason, Mac): EXP-18 day 4 of 20; Brier coin 0.2500 / same time of day 0.2731 / same kind of morning 0.2623 (4-day totals; today alone 0.2632 / 0.2650); inside the 90% range 80.4% (today 85.3%); open-run Under-list buys 3 of 5 made money after charges (net Rs 140.89); market: Sensex +1.24% to 74,151, Nifty +1.05% to 22,937 on Fed hold, LTCG tax-cut hopes, FII buying (Kotak Neo). NIFTYBEES also rose ~1.0% close-to-close, so direction agrees today; the index level vs NIFTYBEES ~262 mismatch flagged on 2026-10-28 is still unexplained.
- 2026-10-30 16:30 IST: RESULTS / BOARD-MEETING WARNINGS (Utkarsh: "add a results/board-meeting-due warning to the
  Under list cards and the live forecast status, from NSE's event calendar"; the gap was DHANBANK -12.7% after its
  results on 26 Oct with no warning). ndt/events.py: one NSE call event-calendar?index=equities&from_date&to_date
  (today-3 .. today+14; the plain call leaves out TODAY's events, which is why tools/news.py upcoming_events missed
  them; it now uses this module), cached 6 h in data/cache/nse-events.json, offline-safe, fails to an "error" the
  pages show. Under list: event_risks() puts "Results due on <date> (NSE event calendar) ..." first in plain_risks
  for events within 7 days of the session the list is for, a red tag on the card, events_checked/events_error in
  the doc; no pick is dropped for it (a label, not a rule). Live status: every cloud run writes cloud/events.json
  (forecast shares, holdings, Under list; today..+7) and cloud/STATUS.md tags shares due within 3 days; the Today
  card shows the same tag (server FILES "events"). Holdings check: results today = urgent item, within 3 days =
  info. EXP-18 forecasts and sealed files are unchanged. Fix: cloud.py stamps the run log with the run's own time
  (a test had passed on 26 Oct only by date coincidence). Live check 30 Oct: RELIANCE and SUNPHARMA results TODAY;
  BLSE 2 Nov, REDTAPE 4 Nov (Under list); ITC 2 Nov, SBIN 3 Nov, BHARTIARTL 5 Nov. tests/test_events.py (7).
- 2026-10-30 (market reason, Mac): EXP-18 day 5 of 20; Brier coin 0.2500 / same time of day 0.2722 / same kind of morning 0.2637 (5-day totals; today alone 0.2684 / 0.2692); inside the 90% range 81.2% (today 84.3%); open-run Under-list buys 1 of 5 made money after charges (net -Rs 377.04); market: Sensex +0.42% to 74,460, Nifty +0.51% to 23,053 on IT and pharma buying, institutional buying and a firmer rupee (Zee Business, 30 Oct).
- 2026-10-30 17:00 IST: ALL-PRICES LIST (Utkarsh: "another option in the front end with the backend ... where we do
  not cap the stocks by [Rs 150] ... analysed with the only motive of making profit ... according to the pattern and
  the news feeds"). tools/under100.py `daily --cap all` (cap None): the 500 most traded shares of any price from
  Rs 20 (the tested all500 group), same safety checks, double_top removed; order = EXP-15 path B kept pattern
  (high52_breakout: +2.45% / +1.54% excess over 60 sessions, 2005-18 / 2019+) first, then the composite trend score
  (EXP-16 fallback_all500 R1: +23.6% a year 2019-26, worst -38%, NIFTY +11.0% / -36.3%); records from dist
  "all500"; a share above the Rs 5,000 slot says so. NEWS: attach_news() gives each pick its last-3-day news
  (tools/news.py recent_for: NSE filings, Google News kept only when it names the company, Upstox news with a token)
  with the keyword tone, archived to data/news/archive; SHOWN, NOT RANKED (no pre-registered test of news yet; the
  rule stands). Output data/allprices/; journal kind "allprices" graded at 5d/20d like under100 (tools/grade.py).
  Dashboard: new "All prices" tab (shared card renderer pickCards with the Under tab, news box, refresh button
  allprices-daily). Cloud: the evening job builds it too -> cloud/allprices/<date>.json, STATUS.md section,
  events for its picks; cloud.py pull journals it. Headline filter fix: a ticker equal to the name ("ETERNAL") counts
  only when the neighbouring words are not capitals too ("FILTH IS ETERNAL's van was stolen" is a band). First list
  (close 30 Oct): ANANDRATHI, DIVISLAB (1 share Rs 9,780 > slot), ZYDUSLIFE, SBC, LAURUSLABS, NYKAA, KOTAKBANK,
  ETERNAL, ATHERENERG, COFORGE. tests/test_allprices.py (5).
  Utkarsh also proposed (to discuss before building): ~6 keywords per stock for its segment and news exposure, an
  AI step that labels news good/bad with keywords, matched to stocks, then combined with patterns. Not started;
  the deferred headline archive + results-day test (memory: next-headline-archive) is its first step.
- 2026-10-30 17:08 IST: DAY-BY-DAY LOG (Utkarsh: "keep a log of every day ... the present day data is there but the
  past days data is not"). cloud.py day_report()/daily_log(): cloud/daily/<date>.md per graded day (the market move
  and the noted reason with its source, every sealed run and how many past days each forecast used, the scores and
  right/wrong calls per model, ranges, misses, the first-run paper buys in rupees per share, the Under and
  All-prices lists built that evening, every run's log line) and cloud/daily/README.md (one row per day). Rewritten
  for every day by each close and evening run (so a later note shows up) and by `python3 tools/cloud.py
  daily-log`; backfilled for 26-30 Oct. Dashboard Today tab: "Day by day" card (each day expands). Answer to his
  question: each forecast used the last 59 trading days of 5-minute prices (55 for one share on 26 Oct; Yahoo
  keeps about 60, the window rolls forward daily). The GitHub evening run at 17:02 built both lists with news
  from GitHub (no source errors).
- 2026-10-30 17:30 IST: PRICE-DRIVER ANALYSIS (Utkarsh: "a deep analysis of what reasons stock prices depend on,
  hugely"). research/price_drivers/ (README + scripts). Last year, 500 most traded: a share's daily move is ~20%
  the market, ~12% its sector, ~68% its own (incl. noise); results windows move 2.1x a normal 2 days (33% over 5%
  vs the market, normal 8%; 1,973 results, Oct 2025-Aug 2026); the market's 52 biggest days were mostly about
  oil (60%), the rupee (52%), war (44%), results (40%). NSE's ranged event calendar reaches back at least a year
  (about 2,300 results a season), which makes the deferred results-day test possible on history.
- 2026-10-30 17:59 IST: "SHOULD I INVEST TODAY?" CHECK (Utkarsh: an analysis from free sources of whether to invest
  for the day, according to the news, at the top of the front end). tools/newsmood.py `today`: verdict led by the
  tested EXP-11 trend rule (OUT -> WAIT, IN -> OK TO CONSIDER; CAUTION on a bad-news day only if EXP-19 finds a
  direction link), plus yesterday's GDELT tone vs the past 250 days (one call), this morning's publisher-RSS
  headlines by theme with the keyword tone, overnight global cues (Yahoo), FII/DII flows (NSE), results due today
  for followed shares. Dashboard: investCard at the very top of the Today tab (button newsmood-today); cloud: every
  open/hourly run refreshes it, new job `premarket` (GitHub cron 20 3 UTC as a slow backup; Utkarsh to add a
  cron-job.org trigger at 08:50 IST with job=premarket), cloud/newsmood/latest.json + <date>.json (the day's first
  check = the dated headline archive), cloud/trend.json written by the evening run after `conditions.py build`
  (25 s). STATUS.md and the daily reports open with the verdict. EXP-19 registered at bf75422 before any run;
  GDELT history download in progress (HTTP 429 pacing). tests/test_newsmood.py (7). First check: WAIT (trend OUT).
- 2026-10-30 18:10 IST: PHONE PAGE ON CLOUDFLARE PAGES (Utkarsh: host a front end for free; he has a Cloudflare
  account). tools/phonepage.py builds site/index.html (plain HTML, no scripts, phone-first, dark/light, noindex)
  from committed files only: cloud/newsmood/latest.json, cloud/hourly.json + cloud/holdings.json, the latest
  forward/ forecast + forward/learning.json, cloud/under100 and cloud/allprices today.json, cloud/events.json.
  Every cloud run rebuilds it, writing only when content other than the time stamp changed (Cloudflare's free
  plan allows 500 builds a month). functions/_middleware.js: HTTP Basic login against SITE_USER / SITE_PASSWORD
  set in the Pages project; refuses everyone (503) while unset; tested with Node (none / wrong / garbage -> 401,
  right -> 200). Cloudflare Pages settings: production branch master, no build command, output directory site,
  root directory blank (so functions/ is found). The full dashboard stays on the Mac (uploads, run buttons, the
  Upstox token). tests/test_phonepage.py (2).
- 2026-10-30 18:18 IST: PHONE PAGE LIVE at https://nse-day-trader.pages.dev (Utkarsh created the Pages project via
  the legacy Pages flow "Continue to Pages", GitHub access limited to nse-day-trader, output directory site,
  SITE_USER / SITE_PASSWORD set). Checked from the Mac without credentials: /, /index.html, /site/index.html and a
  wrong password all return 401 "Login required" (the middleware runs; the variables are set).
- 2026-10-30 18:33 IST: PREDICTED VS ACTUAL, EVERY DAY (Utkarsh: "is the model learning from last week ... where can I
  see the whole week, each day: what it proposed at the start of the market, where it reached at the close, and the
  predicted price"). cloud.py forecast_vs_actual(grade): the day's first-run forecasts with the price then, the
  predicted 15:15 price (median) and likely range, the chance of ending higher, the 15:15 price and move, inside the
  ranges, and the call (up >= 55%, down <= 45%) right or wrong. Shown in cloud/daily/<date>.md (new table +
  "Direction calls: x right of y"), the phone page ("Each day: predicted vs actual", one tap per day, phone rows) and
  the dashboard's Day by day card (server route /api/dayforecasts?day=). Week so far (first runs): calls right
  6/11, 5/10, 1/9, 2/7, 2/9 (Mon-Fri); inside the 90% range 13-16 of 17 a day. Answer on "learning": the EXP-18 rules
  are frozen by design until day 20; the record is what informs the next, pre-registered model (EXP-20 proposed).
- 2026-10-30 21:30 IST: EXP-19 / EXP-19b RESULTS. GDELT tone 2017-2026 downloaded (cached in data/cache/gdelt/
  tone-<year>.json; 429s needed 75 s retries). EXP-19 (NIFTYBEES open-to-close) found two "linked" results, but
  NIFTYBEES's bhavcopy open is unreliable (2023+: gap +0.49%, open-to-close -0.45%), so EXP-19b (registered at
  4999582 before running) repeated it on the NIFTY 50 index open/close: news mood does NOT predict direction (day or
  5 days), but DOES predict size: worst-news fifth of days moved ~30% more (0.571% vs 0.441% held-out; t -5.0).
  newsmood.today now reads exp19b.json first; on a bad-news day the verdict adds "expect a bigger swing, not in a
  set direction" and stays with the trend rule. research/newsmood/exp19.json and exp19b.json committed (the cloud
  reads them). The open flaw is ETF-specific (2023+ average gap from the previous close: NIFTYBEES +0.49%, BANKBEES
  +0.28%; RELIANCE +0.07%, HDFCBANK -0.02%, INFY +0.03%, SBIN +0.15%, ITC +0.12%). Studies that buy NIFTYBEES at the
  next open (the Strategy Lab, incl. EXP-11 index_trend, whose record the morning verdict quotes) or measure from
  the next open (EXP-14, demeaned per half) are touched: entries priced ~0.5% too high make buy-at-open results,
  if anything, slightly too pessimistic. Correction: an earlier draft of this line said EXP-14 used closes; it used
  next-day opens. A re-check of EXP-11 and EXP-14 with index opens is open.
- 2026-10-30 21:34 IST: EXP-11b / EXP-14b DONE (Utkarsh: "Yes, re-check"). With fair NIFTYBEES opens (previous close
  x the NIFTY 50 index's overnight change, 2012-02-22+; recorded opens were +0.65% too high on average) the trend
  rule is unchanged: 13.3%/yr, worst -30% (2003+), 8.2%/yr, -18% (2012+); next-close fills 12.5% / -30%. The quoted
  record stays. EXP-14: 8 of 42 labels moved, 2 robust ones (below_200/1 +0.37%, golden_cross/5 +1.31% on 6 events)
  vs about 2 by chance: still no reliable NIFTY pattern; its "gain arrives overnight" reading was mostly the open
  flaw. ndt/history.py fair_opens() added; tools/patterns.py uses it; research/opens_recheck/ (script + result.json).
  Not changed: the Strategy Lab still fills NIFTYBEES at the recorded open (the re-check shows no material effect on
  index_trend; allocation_60_20_20 and the SIP study, which also buy NIFTYBEES, were not re-run).
- 2026-10-30 23:30 IST: the cloud invest-today check made sturdier (Utkarsh: "Yes, fix it"). The phone page said
  "No check yet today" because no cloud run had saved cloud/newsmood/latest.json. Now every input (trend rule,
  headlines, GDELT, global cues, FII/DII flows, NSE calendar, results today) fails on its own and is listed in
  doc["errors"]; the verdict (led by the trend rule, which needs no network) always shows; the run log
  (cloud/runs.md) names every input not read, or the full error if the check still fails; the phone page lists
  them in one muted line. The day's "first check" (cloud/newsmood/<date>.json) is now only kept when made before
  15:30. Correction: the first draft of this entry said the check raised on GitHub's runners. It did not: the check
  reached the cloud at 17:59 (4acf978), and the only runs since were evening and close runs, which do not run it.
  The first cloud check (manual premarket run, 23:30) worked: WAIT; GDELT has no tone for 2026-10-29 yet.
- 2026-11-02 (market reason, Mac): EXP-18 day 6 of 20; Brier coin 0.2500 / same time of day 0.2685 / same kind of morning 0.2610 (6-day totals; today alone 0.2500 / 0.2475); inside the 90% range 80.2% (today 75.5%); open-run Under-list buys 2 of 5 made money after charges (net Rs 136.11); market: Sensex +1.66% to 75,693, Nifty ~+1.7% to 23,441, third day up, crude fell on US-Iran talk hopes, Reliance +12% (Business Standard, 2 Nov). The RELIANCE 10:20 forecast landing outside its 90% range fits that jump.
- 2026-11-03 (market reason, Mac): EXP-18 day 7 of 20; Brier coin 0.2500 / same time of day 0.2657 / same kind of morning 0.2585 (7-day totals; today alone 0.2493 / 0.2437); inside the 90% range 79.7% (today 76.5%); open-run Under-list buys 1 of 5 made money after charges (net -Rs 76.16); market: Sensex +1,225 to 76,918, Nifty +370 to 23,811, fourth day up and a two-month high, led by HDFC Bank and FMCG, Marico +9% on Q2 (CNBC-TV18, 3 Nov). SBIN fell outside its 90% range twice (to Rs 969.90) even on an up day.
- 2026-11-03 19:20 IST (Mac): EXP-20 REGISTERED (0e25bda), not run yet. Kronos (pre-trained candlestick model, MIT) tested on the last 40 past sessions it cannot have seen (released Aug 2025), 12 EXP-18 shares, 09:20 and 12:20, 960 cases, scored against the coin and the EXP-18 history model with the EXP-18 pass rule. tools/kronostest.py (stdlib) + research/kronos/run_kronos.py (PyTorch, GitHub only: Actions > kronos, probe 2 first, then probe 0). Bar snapshot research/kronos/bars.json.gz sha256 f13dccb7. EXP-18 untouched.
- 2026-11-04 (market reason, Mac): EXP-18 day 8 of 20; Brier coin 0.2500 / same time of day 0.2642 / same kind of morning 0.2580 (8-day totals; today alone 0.2532 / 0.2545); inside the 90% range 81.2% (today 92.2%); open-run Under-list buys 4 of 5 made money after charges (net Rs 323.89); market: Sensex +384 to 77,301, Nifty +150 to 23,961, fifth day up, FMCG, realty and metal led, IT the only sector down (Business Standard, 4 Nov). NIFTYBEES at 12:20 and SUNPHARMA at 13:20 ended outside their 90% ranges.
- 2026-11-05 (market reason, Mac): EXP-18 day 9 of 20; Brier coin 0.2500 / same time of day 0.2634 / same kind of morning 0.2580 (9-day totals; today alone 0.2571 / 0.2579); inside the 90% range 80.5% (today 74.5%); open-run Under-list buys 2 of 5 made money after charges (net -Rs 71.64); market: Sensex +2,009 to 79,310, Nifty +576 to 24,537, sixth day up, Brent below $95 on US-Iran hopes after Democrats won the US midterms, foreign investors buying (Financial Express, 5 Nov). SUNPHARMA, BANKBEES and ICICIBANK were among those that ended outside their 90% ranges.
- 2026-11-06 (market reason, Mac): EXP-18 day 10 of 20; Brier coin 0.2500 / same time of day 0.2630 / same kind of morning 0.2571 (10-day totals; today alone 0.2594 / 0.2484); inside the 90% range 78.2% (today 57.8%); open-run Under-list buys 2 of 5 made money after charges (net Rs 61.47); market: Sensex +1,718 to 81,028, Nifty +494 to 25,030, seventh day up despite a global tech sell-off, banks and financials led, foreign institutional buying cited (ANI via The Tribune, 6 Nov). NIFTYBEES and BANKBEES at 11:20 and CCAVENUE at 14:20 ended outside their 90% ranges.
- 2026-11-07 (Saturday, Mac + cloud session): KRONOS UPGRADE (Utkarsh: "best prediction model ... use all capability
  of kronos ... run it parallely using cron jobs ... graph in frontend ... analyse the model prediction accuracy").
  * Compute: GitHub's CPU runner needed > 12 min for ONE Kronos-mini batch, so all Kronos work moved to MODAL
    (Utkarsh's account "porcedious", Starter plan, $30 free credit a month, card added, spend limit set by him).
    Modal CLI lives in its own venv on the Mac: ~/.ndt-modal/bin/modal (Python 3.11; cbor2 pinned 5.9.0 because
    the newer one needs Rust). Modal secret "ndt-github" = a WRITE deploy key for this repo only (GitHub deploy key
    "nse-kronos (Modal, write)"); the private key exists only in Modal.
  * research/kronos/modal_app.py: kronos_live / kronos_backtest (T4 GPU, Kronos at the pinned commit, weights baked
    into the image), schedule forecast (Cron "20 9-14 * * 1-5" Asia/Kolkata) and close ("50 15 * * 1-5"), selftest
    (clone + Yahoo + push dry run: OK from Modal), entrypoints probe / backtest / check.
    Deploy: ~/.ndt-modal/bin/modal deploy research/kronos/modal_app.py
  * tools/kronoslive.py (EXP-20b: cases, seal, grade, learn, show, setting), forward-kronos/ (sealed files,
    grade.json, learning.json, settings.json = the FROZEN live model/paths), KRONOS.md (record).
  * tools/kronospage.py -> site/kronos.html (inline SVG, no scripts): headline tiles, running score vs coin and the
    EXP-18 models, latest fans (paths for the rest of the day), calibration, range coverage, by hour, day table,
    past days' fans vs reality, the EXP-20 size table. phonepage.py links it (nav "Kronos" + a Kronos card).
  * EXPERIMENTS.md: "EXP-20 amendment ... EXP-20b" registered (commit 025d332) before any Kronos result.
  * .github/workflows/kronos.yml now takes models/only_run inputs (CPU; kept for reference, too slow to use).
  * Cloudflare: ask Utkarsh to set Pages > Settings > Builds > Build watch paths: include site/* and functions/*,
    so the hourly data commits do not use up the 500 free builds a month.
- 2026-11-13 (market reason, Mac): EXP-18 day 14 of 20; Brier coin 0.2500 / same time of day 0.2589 / same kind of morning 0.2580 (14-day totals; today alone 0.2366 / 0.2519); inside the 90% range 80.0% (today 94.1%); open-run Under-list buys 3 of 5 made money after charges (net -Rs 145.01); market: Sensex -319 to 81,592, Nifty -155 to 25,144, ending a three-day rise, October retail inflation 6.09% (two-year high, above RBI comfort) and a weaker rupee weighed (NDTV, 13 Nov). SUNPHARMA (10:20, 11:20) and PNB (13:20) ended outside their 90% ranges.
- 2026-11-16 (market reason, Mac): EXP-18 day 15 of 20; Brier coin 0.2500 / same time of day 0.2572 / same kind of morning 0.2571 (15-day totals; today alone 0.2348 / 0.2439); inside the 90% range 80.8% (today 92.2%); open-run Under-list buys 32 of 75 made money after charges (net -Rs 813.06); market: Sensex +512 to 82,104.79, Nifty +147 to 25,291.10, lifted by FMCG and bank shares and foreign fund inflows, while auto, metal and pharma lagged (Business Standard, 16 Nov).
- 2026-11-17 (market reason, Mac): EXP-18 day 16 of 20; Brier coin 0.2500 / same time of day 0.2568 / same kind of morning 0.2570 (16-day totals; today alone 0.2503 / 0.2552); inside the 90% range 81.0% (today 83.3%); open-run Under-list buys 4 of 5 made money after charges today (net Rs 99.67; 16-day total 36 of 80, net -Rs 713.39); market: Sensex +427 to 82,532, Nifty +96 to 25,387, third gain in a row, financial/auto/metal/realty bought, lower crude and foreign inflows, Nifty Bank record close (Zee Business, 17 Nov). RELIANCE (10:20, 11:20) and SBC (14:20) ended outside their 90% ranges.
- 2026-11-23 (market reason, Mac): EXP-18 day 20 of 20; Brier coin 0.2500 / same time of day 0.2569 / same kind of morning 0.2555 (20-day totals; today alone 0.2428 / 0.2399); inside the 90% range 79.5% (today 60.8%); open-run Under-list buys 2 of 5 made money after charges today (net Rs 661.46; 20-day total 47 of 100, net Rs 109.02); market: Sensex -1,484 to 82,435.99, Nifty -451 to 25,349.65 after an early gain, banks/financials/metals sold on profit-taking after a sharp rally, global AI-bubble worries, weak foreign mood (Business Today, 23 Nov). 20 graded days reached: review is due, nothing changed by this note.
- 2026-12-03 (market reason, Mac): EXP-18 day 27 of 20 (past the 20-day review; frozen, nothing changed by this note); Brier coin 0.2500 / same time of day 0.2554 / same kind of morning 0.2544 (27-day totals; today alone 0.2359 / 0.2390); inside the 90% range 82.1% (today 94.1%); open-run Under-list buys 0 of 5 made money after charges today (net -Rs 306.03; 27-day total 59 of 134, net -Rs 860.00); market: Sensex -263 to 83,367.37, Nifty -21.5 to 25,648.50, third straight loss, banks led declines ahead of the RBI policy decision on 4 Dec, pharma held firm (Nation Press, 3 Dec). BHARTIARTL (12:20, 13:20) and SUNPHARMA (12:20) ended outside their 90% ranges.
- 2026-12-07 (market reason, Mac): EXP-18 day 29 of 20 (past the 20-day review; frozen, nothing changed by this note); Brier coin 0.2500 / same time of day 0.2557 / same kind of morning 0.2546 (29-day totals; today alone 0.2682 / 0.2678); inside the 90% range 82.6% (today 89.2%); open-run Under-list buys 3 of 5 made money after charges today (net Rs 284.44; 29-day total 64 of 144, net -Rs 553.89); market: Sensex +468, Nifty settled at 25,848, second gain in a row on late buying; IT, pharma, metal and consumer durables rose, realty fell most (Business Standard, 7 Dec). RBA (10:20, 12:20, 13:20) ended outside its 90% range.
- 2026-12-14 (market reason, Mac): EXP-18 day 34 of 20 (past the 20-day review; frozen, nothing changed by this note); Brier coin 0.2500 / same time of day 0.2561 / same kind of morning 0.2556 (34-day totals; today alone 0.2478 / 0.2468); inside the 90% range 83.7% (today 95.1%); open-run Under-list buys 1 of 5 made money after charges today (net Rs 64.26, all from SBC +Rs 281.89; 34-day total 73 of 169, net -Rs 719.44); market: Sensex -3 to 84,602.55, Nifty +10 to 25,931.50, a narrow flat day, FMCG and PSU bank indices fell most, realty and pharma rose, profit booking after the recent rally per a PL Capital analyst (Business Standard, 14 Dec). SBC (10:20, 11:20, 12:20) ended outside its 90% range. No market-reason note for 8-11 Dec.
- 2026-12-21 (market reason, Mac): EXP-18 day 39 of 20 (past the 20-day mark; no rule changes without a registered new experiment); Brier coin 0.2500 / same time of day 0.2521 / same kind of morning 0.2438; inside the 90% range 92.2%; open-run Under-list buys 2 of 5 made money after charges (net Rs -60.37); market: Sensex -0.45%, Nifty -0.65% on higher oil (Middle East tensions) and a 4.3% PSU bank slide (Kotak Neo closing bell, 21 Dec).
- 2026-12-22 (market reason, Mac): EXP-18 day 40 of 20 (past the 20-day mark; no rule changes without a registered new experiment); Brier coin 0.2500 / same time of day 0.2374 / same kind of morning 0.2504; inside the 90% range 81.4%; open-run Under-list buys 1 of 5 made money after charges (net Rs -757.05); market: Sensex -0.57% to 82,806.55, Nifty -0.45% to 25,446.30, second straight fall on Brent near $91.65, weak rupee and US yields near 5%, Airtel and financials dragging (Univest, 22 Dec).
- 2026-12-23 (market reason, Mac; written late on 24 Dec): EXP-18 day 41 of 20 (past the 20-day mark; no rule changes without a registered new experiment); Brier coin 0.2500 / same time of day 0.2646 / same kind of morning 0.2641; inside the 90% range 91.2%; open-run Under-list buys 2 of 5 made money after charges (net Rs -34.86); market: Sensex +0.16% to 82,965.33, Nifty +0.24% to 25,526, banks, autos and FMCG up, IT down, crude fell (Kotak Neo closing bell, 23 Dec). Its implied 22 Dec close (about 25,465) differs from the 22 Dec note (25,446.30).
- 2026-12-24 (market reason, Mac): EXP-18 day 42 of 20 (past the 20-day mark; no rule changes without a registered new experiment); Brier coin 0.2500 / same time of day 0.2591 / same kind of morning 0.2561; inside the 90% range 91.1%; open-run Under-list buys 3 of 5 made money after charges (net Rs 345.72); market: Sensex about -780 points (nearly 1%), Nifty -0.96% to 25,280.40 on inflation worries, US bond yields, crude swings, IT and FMCG down over 2% (BusinessLine, 24 Dec; the page shows two Sensex closes, 82,185.83 and 82,179.20). ITC ended outside its 90% range three times.
- 2026-12-28 (market reason, Mac): EXP-18 day 43 of 20 (past the 20-day mark; no rule changes without a registered new experiment); Brier coin 0.2500 / same time of day 0.2488 / same kind of morning 0.2503; inside the 90% range 88.2%; open-run Under-list buys 4 of 5 made money after charges (net Rs -615.70, ONEPOINT alone -Rs 904.56); market: Sensex +339.88 (0.41%) to 82,519.08, Nifty +110.25 (0.44%) to 25,390.65, recovery led by IT, realty and banks despite US-China chip tensions and high US yields (India Today, 28 Dec). ONEPOINT fell to Rs 75.92, outside its 90% range three times.
- 2026-12-29 (market reason, Mac): EXP-18 day 44 of 20 (past the 20-day mark; no rule changes without a registered new experiment); Brier coin 0.2500 / same time of day 0.2370 / same kind of morning 0.2362; inside the 90% range 95.1%; open-run Under-list buys 1 of 5 made money after charges (net Rs -821.98, ONEPOINT alone -Rs 726.49); market: Sensex -337 (0.41%) to 82,181.98, Nifty -115 (0.46%) to 25,274.85, banks and Reliance dragged; analyst cited crude near USD 91, weaker rupee, F&O expiry and weak global cues (Business Standard, 29 Dec; its closing-auction post shows lower figures, 82,059.60 and 25,223.45). ONEPOINT fell to Rs 62.81, outside its 90% range three times.
