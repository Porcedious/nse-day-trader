# Accuracy proposals (2026-10-24, Claude Code session) — APPROVED and built

Approved with changes and built in order P1 -> P3 -> P2 -> P5 -> P6 -> P4 (one commit each; details and the
exact rules as built are in HANDOFF.md section 8). The text below is the original proposal.

Every proposal adds to the existing pipeline; none changes its design. Endpoints were tested from Utkarsh's Mac at
17:30 IST on 2026-10-24.

**P1. Tradability gate: ASM/GSM lists and NSE's daily series file.** Today's universe of 2,361 stocks includes **142
ASM and 28 GSM stocks**, and nothing filters them. Brokers often restrict intraday trading in these stocks, so the
scanner can suggest stocks Utkarsh cannot trade intraday. EQUITY_L is a listing file, so it does not catch a stock
moved from EQ to BE (trade-for-trade) overnight; `sec_list.csv` does, because NSE updates it daily.
Fix: fetch `nsearchives.nseindia.com/content/equities/sec_list.csv` (Symbol, Series, Band), `api/reportASM`
(longterm/shortterm -> .data[]) and `api/reportGSM` (list: symbol, gsmStage, survDesc) once a day into data/cache.
scan.py flags or drops these stocks. check.py BLOCKs a GSM stock or a series other than EQ, and flags ASM with its
stage. This replaces the "ASM/GSM not checked" warning in 7.11.

**P2. Circuit limits without the Upstox token.** check.py can check circuits only with Upstox quotes. `sec_list`
Band (2/5/10/20/"No Band") plus the previous close gives the upper and lower circuit, rounded to the tick. 74
universe stocks have a 5% band, so a 2R target can sit above the upper circuit. Block when target > upper circuit −
buffer. F&O stocks are "No Band" (their bands are dynamic): label them, don't compute. Check the computed limits
against Upstox's circuit fields once the token works.

**P3. Slippage in max loss and verdicts.** Today max loss = qty × risk + charges, the Time Machine counts a gap through
the stop as −1R, and paper fills happen exactly at the stop. SL-M stops fill at market, often a few ticks worse.
Fix: add a config `slippage` setting (e.g. entry 1 tick, stop 2 ticks) and apply it in exit.py net r:r, size.py max
loss, check.py, Time Machine net outcomes and ticket paper fills. Without it, real losses come out larger than the
limit says.

**P4. Time Machine: show how uncertain the history is.** With about 60 sessions, the history hit rate is uncertain by
about ±12.6 points (95% Wilson interval, n=60), and by more on days the rule did not trigger. The verdict's "leans"
band (5–15 points over break-even) sits inside that noise. Fix: print the Wilson 95% interval and say "not enough
evidence" when break-even falls inside it. Use more history once the Upstox token exists (candles go back to 2022).
Optional: in the Monte Carlo, draw runs of consecutive bars from one past session (a block bootstrap) and scale them
by today's opening-range size. Drawing each bar on its own loses intraday momentum and today's volatility. Keep the
seed determinism.

**P5. Grade every suggestion automatically (a forward test).** The journal has an `outcome` column, but nothing fills
it unless Utkarsh trades. Fix: `tools/grade.py` after 15:30. For each of today's scan_orb and entry suggestions,
re-run the plan rule on the day's bars (target, stop or flat by 15:05, after charges and slippage) and store the
result in `outcome`. For daily-scan hits, store the 1-day and 5-day return against NIFTY 50. The dashboard then shows
hit rate by setup. This is the only way to measure, on real forward data, whether the suggestions work.

**P6. Market context on every suggestion (a label, not a filter).** `api/allIndices` gives NIFTY 50 and INDIA VIX
(Friday: NIFTY −0.39%, VIX 16.76, +6.32%). Store the NIFTY % change and VIX in each scan/entry suggestion's details
and show them. Long-only breakouts on a falling index are a known weak spot. After a few weeks of P5 grades, use the
data to decide whether to filter on it.
