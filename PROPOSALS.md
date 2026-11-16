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

# Proposals, round 3 (2026-11-16, Claude Code session) — NOT approved yet, nothing registered, built or run

Asked by Utkarsh: "analyse the whole source code ... enhance the working of Kronos and the older model". Read for
this: tools/live.py (forecast, predict, grade, summarise), tools/kronoslive.py, tools/kronostest.py,
research/kronos/run_kronos.py, research/kronos/modal_app.py, tools/moverslive.py, tools/cloud.py (outline),
.github/workflows/live.yml and kronos.yml. Not read line by line: the rest of tools/ and ndt/ (not part of the two
models). Tests: 273 pass offline. Both live tests ran every hour on every day so far (no missed runs).

**Where they stand (2026-11-16 close; measurements on the FROZEN days, used to diagnose only, never to pick settings)**
- EXP-18 (older model), 15 of 20 days, 1,530 forecasts: history 0.2572, same-morning 0.2571, coin 0.2500. The
  forecasts leaned down (average chance of up 47%) while 57% of prices ended up: the last 60 sessions' afternoons
  were weaker than these weeks'. Ranges too narrow: 80.8% inside the 90% range, 40.6% inside the 50% range.
- EXP-20b (Kronos-mini live), 5 of 20 days, 503 forecasts: Kronos 0.2639 (worse than coin), EXP-18 history 0.2477 on
  the same rows. 82.3% inside its 90% range. Ordering skill within a day is a coin-flip (AUC per day 0.37-0.71,
  mean 0.54; 0.507 on the 960 past cases of EXP-20); pooled AUC 0.60 is mostly whole-day market moves, not skill.
- Most of each day's score is the market's own direction that day (19% to 80% of prices ended up). Neither model
  knows that in advance, so neither can beat the coin by much on direction. This matches EXP-2, EXP-20 and the
  outside research (round 2).

**What the code review found**
- F1 (arithmetic, explains part of the narrow ranges). A 5-95% range read off n past values covers about
  0.9 x (n-1)/(n+1) of new outcomes: 87% for EXP-18 (n = 59 sessions in every forecast) and 86% for Kronos
  (50 paths). So about 3 of the ~9 missing points are small-sample arithmetic, fixable by a rule set in advance.
  It does NOT explain the 50% range (40% held), which points to the market's calm/busy spells changing (R2).
- F2 (reproducibility). Kronos's code is pinned (commit 67b630e), but its weights are not: modal_app.py downloads
  NeoQuasar/Kronos-mini without a revision, so the frozen model is whatever Hugging Face served when the Modal
  image was built. Fix: record and pin the revision hashes of the model and tokenizer (no change to forecasts if
  the hash matches the one in the built image). Safe to do now; it changes no model.
- F3 (data ceiling). EXP-18 uses Yahoo's 60-day 5-minute window, so it can never look back more than ~59 sessions;
  Kronos-era tests had only 40 past days. Upstox gives 5-minute bars back to 2022 for free (round 2).
- F4 (Kronos input). The 09:15 bar has no volume from Yahoo and is passed as 0 three times in each 240-bar context,
  and the context crosses overnight gaps. Possible small distortion of Kronos's scaling; testable in R3.
- No bug found that changes any sealed forecast or grade.

**Proposed (each needs Utkarsh's yes, then a registration in EXPERIMENTS.md BEFORE any run)**
- P1 = round-2 R1 + R2 (free, Mac only, first). Upstox 5-minute history 2022-01..2026-10 for the 12 EXP-18 shares.
  Re-run the EXP-18 models on ~1,200 sessions, plus pre-declared variants: (a) longer look-back (120 / 250
  sessions); (b) probabilities shrunk toward 50% by one factor; (c) ranges from a volatility model (recent 1-day,
  5-day, 22-day realised movement + time of day, HAR-style) and the small-sample widening of F1. Pick on
  2022-2024, confirm on 2025-2026. Goal: honest ranges (90% range holds 85-95%, 50% holds 40-60%) at the
  narrowest width; direction only if t >= 2 in both halves.
- P2 = round-2 R3 (Modal, under $2). Kronos-mini on the ~310 clean sessions after its August 2025 release, small
  fixed grid: top_p 0.9 vs 1.0, context 240 vs 480 bars, 09:15 volume filled vs zero (F4); one range-width
  multiplier and one probability shrink chosen on the first half, confirmed on the second.
- P3. Winners from P1/P2 run as NEW shadow forward tests in their own folders (like forward-movers/), from the first
  trading day after registration, beside the unchanged EXP-18 and EXP-20b. The frozen tests finish their 20 days
  (EXP-18 about 2026-11-23, EXP-20b about 2026-12-04) and are reviewed by their own rules.
- Fine-tuning Kronos (round-2 R4) stays last: only if P2 shows the ranges are the problem and P1's simple model does
  not already fix them.
