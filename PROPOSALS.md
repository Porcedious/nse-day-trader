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

---

# Proposals, round 2 (2026-11-10, Claude Code session) — NOT approved yet, nothing built or run

Asked by Utkarsh: "we still have credits, speed it up, make the models predict better, widen the scope". Web research
done 2026-11-10; no experiment registered and no result seen. Each item below needs his yes, then its own
registration in EXPERIMENTS.md before any run. EXP-18 and EXP-20b stay frozen and untouched.

**What the research found**
- No public model gives "almost always correct" intraday direction. An independent Kronos-small fine-tune on NSE
  daily bars (huggingface.co/sahil007123/kronos-nse-1d; ~300 shares, trained 2022-09..2025-06, tested 100 sessions of
  2026) made the forecasts less wild (spread 3.61x -> 1.85x of reality) but ranking skill stayed zero (rank-IC -0.011,
  t -0.50; hit rate 51.6%); plain 12-1 momentum beat it (+0.038). Published by its author as a negative result.
- Volatility (how big the move will be) is the predictable part, not direction. arXiv 2607.05291 (9 zero-shot
  foundation models vs 8 econometric ones, 50 assets): only one small model (TTM) narrowly beat Log-HAR; a plain
  average of TTM and Log-HAR was as good as anything. So a simple HAR-style range model is the right first step,
  and it needs no GPU.
- More data is available for free: Upstox 5-minute candles go back to January 2022 (official docs; checked from the
  Mac on 2026-11-10 with the Analytics Token: RELIANCE Jan 2022 = 20 sessions, 1,500 bars). That is ~1,200 sessions
  against Yahoo's 60. Kronos was released in August 2025, so only days after that are clean for Kronos (~310
  sessions against the 40 used in EXP-20).
- Shrinking Kronos's chances toward 50% cannot beat the coin: its ordering skill is nil (AUC 0.507), so the best a
  shrink can reach is 0.2500. Not worth an experiment for direction; worth one for range WIDTH only.
- Context: SEBI's FY23 study found about 7 in 10 individual intraday traders in the cash segment lost money.

**R1 (free, Mac only, do first). Big past-days test on Upstox history.** The EXP-18 models (history, same morning)
and the coin on every session from 2022 to August 2026, the 12 EXP-18 shares, every hourly run: ~80,000 forecasts
instead of ~1,600. Gives in an hour the answer the live test needs 20 days for, across several market moods. Pick on
2022-2024, confirm on 2025-2026. Does not replace the live test.

**R2 (free, Mac only). Range forecast: how far will the price move by 15:15?** HAR-style model (yesterday's, last
week's and last month's realised movement plus time of day) against the EXP-18 history ranges, on the R1 data.
Scored by how often the 50% and 90% ranges hold the 15:15 price and by range width. Use: stop distance and
position size, not a buy signal.

**R3 (Modal, estimated under $2). Kronos-mini on ~310 clean sessions (Aug 2025 - Aug 2026)** instead of 40, direction
and ranges, with one range-width multiplier chosen on the first half and confirmed on the second. Settles whether
EXP-20's "worse than a coin" was those 40 days or the model.

**R4 (Modal, a few dollars, lowest priority). Fine-tune Kronos-mini on NSE 5-minute bars 2022-01..2025-07,** tested
on the same clean sessions as R3. The independent result above says expect better-sized ranges and no direction
skill. Only worth running if R3 shows the ranges are the problem and R2's simple model does not already fix them.

**R5 (widen the scope to where the evidence is). Forward paper portfolio for the monthly ranking (EXP-13 M2).** It is
the only thing in this project with skill that held on unseen years (rank-IC t 3.0, 2019-2026). Live expectation
after the research haircut: index return plus 1-3 points a year, with falls worse than -31%. Monthly, delivery, paper
first. Not intraday and not "almost always right".

Not proposed: Chronos / TimesFM / Moirai for direction (no evidence they beat a coin on returns; for volatility
they do not clearly beat Log-HAR), and re-running Kronos-base (most of the $4.64 spent so far).
