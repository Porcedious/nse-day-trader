# Experiments register (pre-registered before any result is seen)

Rules for every experiment, so the system is neither over- nor under-trained:

1. Write the hypothesis, data, split, metric and decision rule HERE and commit BEFORE running.
2. Code is frozen at that commit; nothing is tuned on the days being judged.
3. Split by date: DEVELOPMENT = the earlier half of the sessions, HELD-OUT = the later half. Choices (which variant,
   which threshold) are made on development only; the held-out half is looked at once, for the decision.
4. A change is ADOPTED only if, on the held-out half, it beats the current rule by more than its 95% interval
   and after costs; then it still waits for forward grades (tools/grade.py, tools/routine.py) before going live.
   A result that fails is logged and the rule stays as it is (no re-trying variants until one passes).
5. Few, fixed variants per experiment (each extra variant makes a lucky winner more likely).

Data: Yahoo 5-minute bars, 2026-07-29..2026-10-23 (60 sessions), 213 F&O stocks traded in the CASH segment
(F&O stocks = the liquid set; the toolkit does not trade futures or options). Costs: ndt/costs.py + ndt/slippage.py.

---

## EXP-1 Time Machine calibration modes (blind sweep)  [registered 2026-10-24 19:30, commit 3cc8e4a]

- Question: which Time Machine mode gives the most honest odds? default / block6 / scale_or / block6+scale_or.
- Data: blindtest.py sweep, 10:00 IST cutoff, 40 sessions 2026-08-26..2026-10-23 (20 earlier sessions = history).
- Metric: 3-outcome Brier vs a baseline of EARLIER days' outcome mix; 50%/90% band coverage at 15:05.
- Decision: pick the lowest Brier on development; adopt as the default only if it also beats the default on held-out.

## EXP-2 Short time slots: how good are the price forecasts 15 / 30 / 60 minutes ahead?  [registered 2026-10-24]

- Question (Utkarsh): forecasts at many times of the day give many more predictions to judge. Are the Time Machine's
  short-horizon forecasts (chance the price is higher in H minutes; median; 50%/90% bands) well calibrated?
- Data: cutoffs 09:45, 10:15, 10:45, 11:15, 11:45, 12:15, 12:45, 13:15, 13:45, 14:15 IST; horizons 15, 30, 60 min;
  per (day, cutoff) 40 stocks drawn at random from the F&O set with seed 7 (fixed now); pool = the stock's sessions
  strictly before the day; 1,000 replays per forecast; modes default and block6 (from EXP-1).
- Metric: Brier for "higher in H minutes" vs (a) 0.5 and (b) the share of ups on EARLIER days at that horizon;
  band coverage; reliability table.
- Decision: a mode/horizon counts as useful only if its held-out Brier is below both baselines.

## EXP-3 Short holds after a breakout  [registered 2026-10-24]

- Question: does the opening-range breakout do better with a short, fixed hold instead of stop/2R/15:05?
- Variants (fixed): exit 15, 30 or 60 minutes after the trigger (the or-mid stop still applies), vs the current plan.
- Metric: average R after charges and slippage, 95% interval, per half.
- Decision: adopt only if a variant is positive after costs on held-out with the interval above zero AND beats the
  current plan there.

## EXP-4 News before the cutoff (NSE filings)  [registered 2026-10-24]

- Question (Utkarsh: "it depends on news heavily"): do breakouts with company news just before them behave
  differently? News = an NSE corporate filing with its exchange timestamp in the 24 hours before the trigger bar
  closed (no look-ahead); "important" = results, outcome of a board meeting, orders/contracts, acquisitions,
  credit ratings, fund raising, resignations (news.py IMPORTANT).
- Data: the EXP-3/backtest triggers on development and held-out halves; filings fetched per stock with from/to dates.
- Metric: average R after costs: no filing vs any filing vs important filing; target/stop shares.
- Decision: a news rule (prefer or avoid) is proposed only if the difference holds in both halves with
  non-overlapping 95% intervals. Headlines (not filings) cannot be rebuilt for past dates; they are archived daily
  from 2026-10-26 (data/news/archive) and tested when 30+ sessions exist.

---

# Results (appended after each run; the registrations above were not edited)

## EXP-3 result (run 2026-10-24 19:50, tools/experiments.py exp3): REJECTED
6,566 triggers, split 2026-09-09. Average R after costs, development / held-out:
current plan -0.269 / -0.249; exit 15 min -0.223 / -0.205; 30 min -0.247 / -0.203; 60 min -0.259 / -0.221.
Every short hold is negative after costs in both halves (intervals all below zero). A short hold still pays the full
round trip on a smaller move. The current plan stays.

## EXP-4 result (run 2026-10-24 19:55, tools/experiments.py exp4): NO NEWS RULE
1,764 of 6,566 triggers had an NSE filing in the 24 h before the trigger (376 important). Development / held-out:
no filing -0.268 / -0.246 (n 2,342 / 2,454); any filing -0.272 / -0.258 (908 / 853); important -0.277 / -0.247
(220 / 156). No difference in either half. Company filings alone do not change a long breakout's odds here.
Not tested yet: headline tone (no past archive; daily archive from 2026-10-26).

---

# Registrations, round 2 (2026-10-24, before any of these results is seen)

Multiple testing: EXP-1..7 all use the same 60 sessions. Each extra test raises the chance that one passes by luck,
so a pass here only earns a FORWARD paper test (tools/grade.py), never a direct switch to the live rule.

## EXP-5 Confluence: breakouts on stocks the daily scan flagged the evening before  [registered 2026-10-24 19:52, commit a03c333]
- Groups: ORB triggers (data/backtest/orb.json) whose stock had a daily setup at the PREVIOUS close
  (tools/scan.py find_setups on daily closes up to the day before: no look-ahead): (a) any setup, (b) bull flag or
  oversold (the two that held in both halves of the daily backtest), vs (c) no setup.
- Metric: average R after costs with 95% intervals, development / held-out (split 2026-09-09).
- Decision: propose for forward testing only if (b) or (a) beats (c) with separate intervals in BOTH halves and is
  positive after costs in held-out.

## EXP-6 Relative strength at the trigger  [registered 2026-10-24 19:52, commit a03c333]
- Factor: (trigger price / previous close - 1) - (NIFTY at the trigger bar / NIFTY previous close - 1), in points.
- Groups: terciles with boundaries from DEVELOPMENT trades only, applied unchanged to held-out.
- Decision: as EXP-5 (top vs bottom tercile, separate intervals in both halves, held-out top tercile positive).

## EXP-7 Daily setups as 5-day delivery trades (information for Utkarsh; a different style, not a rule change)
- Trades: bull flag or oversold at close t (F&O stocks, a year of Yahoo daily bars); buy at the open of t+1, sell at
  the close of t+5. Costs: a flat 0.30% of the trade value round trip (STT 0.1% each side, stamp, exchange, GST, DP
  charge, brokerage and slippage, rounded up), stated as an assumption.
- Metric: average net return per trade and vs NIFTY over the same days, 95% intervals, development / held-out halves
  of the year (split at the median date).
- Decision: reported as evidence; switching style is Utkarsh's call.

## EXP-5 result (run 2026-10-24 19:54): REJECTED
Average R after costs, development / held-out (held-out by day): no setup -0.255 / -0.250 (-0.322);
any setup -0.320 / -0.247 (-0.313); bull flag or oversold -0.302 / -0.140 (-0.275). No group beats "no setup" with
separate day-clustered intervals in both halves, and none is positive.

## EXP-6 result (run 2026-10-24 19:55): REJECTED
Boundaries from development: +0.34 / +0.94 points vs NIFTY. Held-out by day: weak -0.358, middle -0.349,
strong -0.258 (intervals overlap; all negative).

## EXP-7 result (run 2026-10-24 19:56): NO EDGE AFTER REALISTIC EXECUTION
Buying at the next open and selling at the 5th close with 0.30% costs: bull flag -0.252% / -0.238% a trade
(held-out by day -0.371%, interval -0.99..+0.25); oversold -0.479% / +0.254% (unstable; by day -0.208%). The +0.5
point "edge" in the close-to-close daily backtest does not survive the close-to-next-open gap and costs.

## Status after EXP-3..7 (2026-10-24 20:00)
Nothing tested has a positive edge after costs on held-out days. More variants on the SAME 60 sessions would
mostly find luck (data snooping), so the loop now waits for NEW data: forward grades every day (tools/routine.py
close), the Upstox token's history back to 2022 (several market regimes), and the headline archive.

## EXP-8 Mirror diagnostic: breakdowns short (information only; the toolkit stays long-only)  [registered 2026-10-24]
- Rule: the first 5-minute bar after the 15-minute range that CLOSES below the range low, closing 09:30-14:30;
  stop at the range midpoint rounded UP to the tick, target 2R below, out at 15:05; same charges and slippage
  model mirrored (market sell entry, SL-M buy stop, limit buy target); same max-loss sizing.
- Question: is the long breakout's loss a property of breakouts after costs (then shorts lose too), or of going long
  in a falling market (then shorts win in this window, which would be a regime effect, not a durable rule)?
- Metric: average R after costs, development / held-out, trade-level and day-clustered intervals.
- Decision: none; reported as evidence for Utkarsh. A short side would need his decision and its own forward test.

## EXP-8 result (run 2026-10-24 19:57): SHORTS LOSE TOO
8,021 breakdown shorts (target 1,672, stop 3,591, flat 2,758): development -0.237R (by day -0.244R), held-out
-0.017R (by day -0.131R, interval -0.298..+0.035). Breakouts in EITHER direction do not pay after costs here: the
long side's loss is mostly structural (costs vs the size of opening-range moves), not only the falling market.

## EXP-9 Results-day breakouts (news-driven; Utkarsh: "it depends on news heavily")  [registered 2026-10-24]
- Event: an NSE filing matching "Financial Result" or "Outcome of Board Meeting" timestamped after 15:30 on the
  previous session and before 09:15 on the day (results announced overnight; exchange timestamps, no look-ahead).
- Groups (ORB triggers of data/backtest/orb.json): (a) event day and opening gap >= +1%; (b) event day and gap
  <= -1%; (c) event day, gap between; (d) no event (baseline). Gap = the day's 09:15 open / previous close - 1.
- Prior: post-results drift is a documented effect (prices keep moving in the direction of a results surprise);
  the hypothesis comes from that, not from these 60 sessions.
- Decision: propose (a) for a forward paper test only if it beats (d) with separate day-clustered intervals in BOTH
  halves and is positive after costs in held-out. Small samples are expected (one results season per quarter);
  if a half has fewer than 30 event trades in (a), the answer is "not enough data", not yes or no.

## EXP-9 result (run 2026-10-24 19:58): NOT ENOUGH DATA
225 overnight results filings; ORB triggers on those days: gap >= +1%: 13 development / 6 held-out (-0.451R /
+0.073R); gap <= -1%: 10 / 4; in between: 47 / 18; baseline no results: -0.271R / -0.250R. Below the registered 30
per half, so no verdict. Re-run on the Upstox history (2022 onward, ~16 results seasons) when the token works.

## EXP-10 Calibrating the Time Machine's odds and bands  [registered 2026-10-24, before the EXP-1 sweep result]
- Data: the sealed EXP-1 sweep (10:00 cutoff, 40 sessions, F&O) and its check; the default mode only.
- Odds: p' = w x p_TimeMachine + (1 - w) x base, base = outcome mix of EARLIER days (as the EXP-1 baseline);
  w from {0, 0.1, ..., 1.0} picked by the lowest Brier on DEVELOPMENT days.
- Bands: price at 15:05 = start x (band_quantile / start) ^ k, k from {1.0, 1.25, ..., 3.0} picked on development as
  the smallest k whose 90% band holds >= 90% of development outcomes (the 50% band uses the same k).
- Decision: adopt w and k in the Time Machine's printed odds/bands (as "calibrated", next to the raw numbers) only if
  on HELD-OUT days the calibrated Brier is below both the raw Brier and the baseline, and the 90% band holds
  85-95%. Otherwise report and keep the raw numbers.

## EXP-2 result (run 2026-10-24 19:58-20:04): DIRECTION NO SKILL; RANGES ROUGHLY HONEST
15,993 forecasts (40 sessions, 10 cutoffs, 40 F&O stocks each; split 2026-09-24). "Higher in H minutes", held-out
Brier: 15 min 0.2507 (default) / 0.2534 (block6); 30 min 0.2500 / 0.2518; 60 min 0.2502 / 0.2494; coin 0.2500;
earlier-days base rate 0.2484 / 0.2472 / 0.2460. No mode beats either baseline: no directional skill at 15-60 minutes
from price patterns. Bands (default): 90% band 90.4-90.9% on development, 84.6-85.1% on held-out; 50% band 54-55% /
45-47%. block6 is narrower and worse (81-82% held-out). Reliability (30 min default, held-out): almost every forecast
sits at 40-60% up and 44% went up. Decision: no short-horizon direction forecast is shown as a prediction; the
default mode's ranges are usable as risk estimates (slightly narrow: EXP-10 tests a widening factor).

## EXP-1 result (sealed 2026-10-24 20:31, commit 6f6a096; checked 22:13): DEFAULT MODE KEPT; ODDS HAVE SKILL
2,084 predictions, 39 sessions with triggers (F&O, 10:00; 23-Oct had none among F&O). Outcomes: target 504,
stop 1,084, flat 496; -0.191R a trade after costs. Brier vs earlier-days baseline: first half default 0.574 / 0.624,
second half 0.588 / 0.619 (block6 0.577 / 0.594, scale_or 0.633 / 0.620, both 0.635 / 0.622). Picked on the first
half: default; it stays the default (no mode adopted). Bands (default): 90% band 89.4% / 84.1%, 50% band 50.9% /
44.6%. Reliability of "stop first": 0-20% -> 32% actual, 20-40% -> 38%, 40-60% -> 52%, 60-80% -> 58%: overconfident at
the extremes (EXP-10). Verdict groups: strongly toward the stop -0.240R (1,124), leans toward the stop -0.108R (788),
close to break-even -0.269R (159), toward the target +0.055R (13: too few).

## EXP-10 result (run 2026-10-24 22:14): ADOPTED (display only)
On development (split 2026-09-23): w = 0.8, k = 1.25. Held-out: Brier raw 0.5877, base rate 0.6185, calibrated
0.5786 (below both); 90% band raw 84.1% -> calibrated 90.5% (inside 85-95%); 50% band calibrated 54.5%.
Adopted as registered: the Time Machine prints calibrated odds (0.8 x replays + 0.2 x base rate; base = EXP-1's
outcome mix, target 24.2% / stop 52.0% / flat 23.8%, 10:00 F&O triggers) and bands widened by k = 1.25 NEXT TO the raw
numbers. The verdict and every trading rule are unchanged. Re-estimate w and k when new sealed sweeps exist.

---

# Registrations, round 3 (2026-10-25, before any of these results is seen)

Why: every intraday and 1-5 day rule tested so far loses after costs. Utkarsh asked for lower-risk, day-to-day
investing options and for the best-reviewed published models to be replicated. Seven research passes (GitHub,
papers, NSE index methodologies, SEBI studies; summary in HANDOFF section 8, 2026-10-25) found no repo with credible
after-cost, survivorship-free NSE evidence; the published rules below are the ones with real long-run evidence.

## EXP-11 Strategy Lab: published slower styles on 20+ years of NSE data  [registered 2026-10-25]
- Question: what return, worst fall and consistency would each published style have delivered on NSE after Upstox
  delivery charges, and does any beat simply holding NIFTYBEES?
- Data: NSE bhavcopy 2002-01-01 to the latest stored day (tools/history.py sync): every EQ/BE/BZ line, delisted shares
  included; adjusted by ndt/history.py panel (splits/bonuses only when the prices confirm them, dividends, rights,
  demergers as a zero-return day; every dropped or inferred adjustment listed by `tools/history.py notes`).
  NIFTYBEES 2002+ (index), GOLDBEES 2007+ (gold).
- Styles: exactly the rules in ndt/lab.py STRATEGIES at the commit of this registration; parameters come from the
  cited sources and are NOT tuned here: nifty_hold (yardstick), index_trend (10-month average), allocation_60_20_20,
  lowvol30 (NIFTY100 Low Vol 30 rules), momentum30 (NIFTY200 Momentum 30 rules, equal weights), momentum12_1 (monthly
  top 12), breakout_trail (252-session closing high, 10 x ATR(42) trailing stop), trend_template (Minervini price
  rules; traded value stands in for volume).
- Simulation: signals at the close, fills at the next open; locked circuits block fills; whole shares; Upstox
  delivery charges (ndt/costs.py delivery_order) + slippage 0.10% (liquidity rank <= 200) / 0.25% / 0.05% (ETFs);
  orders capped at 2% of median daily traded value; idle cash 6% a year (assumption, stated); universe = shares
  ranked by 126-session median traded value at each month end (a stand-in for NSE's index lists).
- Capital: Rs 2,00,000 (main), also Rs 25,000 and Rs 10,00,000 (pre-tax); main also after tax under today's rules.
- Split: development 2003-2014, held-out 2015 onward; also "after publication" (from the year after the rule or its
  index went public).
- Metrics: CAGR, volatility, Sharpe (rf 6%), worst fall and recovery, worst year, share of positive years, excess
  return vs NIFTYBEES per year with its monthly t-statistic, share of 3-year windows beating NIFTYBEES, worst 3-year
  CAGR, trades, win rate, cost drag, turnover, after-tax CAGR, results at Rs 25,000 and Rs 10 lakh.
- Labels (decision rule, tools/lab.py label): "beat the index" only if CAGR > NIFTYBEES (same dates, same costs) in
  BOTH halves AND the monthly excess t-statistic >= 2.7 (about a 5% bar after allowing for 8 styles) AND it did not
  lag NIFTYBEES after publication; "beat it, with caveats" if it beat in both halves but fails the t or publication
  test; "mixed" if it beat in one half; "did not beat" otherwise. Low-risk styles are also judged on worst fall and
  worst year.
- Decision: evidence for Utkarsh's choice in the dashboard (Strategy Lab tab); nothing places orders, nothing is
  changed after the results are seen; a variant (other lookback, cap, buffer) is a new registration.
- Checks reported with the result (`tools/lab.py check`): NIFTYBEES vs NSE's NIFTY 50 closes, and the lowvol30 /
  momentum30 clones vs NSE's official NIFTY100 Low Volatility 30 / NIFTY200 Momentum 30 closes (2012 onward;
  correlation of monthly returns and CAGR gap). A clone that tracks badly is reported as such, not tuned.

## EXP-11 result (run 2026-10-25 07:39 IST, tools/lab.py run, code at commit 1a143d7 + same-day split/bonus fix)
Data: 6,168 sessions 2002-01-01..2026-10-23, 4,220 shares (delisted included), 340 MB. Adjustments: 1,351 listed
splits/bonuses confirmed by prices, 41 dropped, 631 + 468 + 576 inferred from opening gaps (NSE's list misses many
pre-2010 actions, e.g. INFY's 3:1 bonus of Jul-2004, TATASTEEL 1:2 Aug-2004, ITC split+bonus Sep-2005), 23,381
dividends, 312 rights, 231 demergers; 908 suspect moves kept as real (mostly penny shares; SATYAMCOMP 7-Jan-2009).
Rs 2 lakh, after Upstox delivery charges and slippage, cash 6%; NIFTYBEES same dates in brackets:

| style | CAGR | worst fall | 2003-14 | 2015+ | excess t | after tax | label |
|---|---|---|---|---|---|---|---|
| nifty_hold | 14.3% | -60% | 18.7% | 10.0% | - | 13.7% | yardstick |
| index_trend | 13.3% | -30% | 19.2% (18.7) | 7.7% (10.0) | -0.7 | 11.9% (13.7) | mixed |
| allocation_60_20_20 (2007+) | 11.2% (10.4) | -39% | 11.7% (11.0) | 10.9% (10.0) | -0.2 | 10.3% (9.8) | beat it, with caveats |
| lowvol30 | 17.3% | -54% | 23.6% (18.3) | 11.2% (10.0) | 1.7 | 16.5% (13.5) | beat it, with caveats |
| momentum30 | 20.5% | -76% | 20.9% (18.3) | 20.1% (10.0) | 2.2 | 18.2% | beat it, with caveats |
| momentum12_1 | 19.9% | -83% (recovered 2020) | 20.0% | 19.7% | 1.8 | 17.3% | beat it, with caveats |
| breakout_trail | 19.3% | -57% | 26.0% | 12.9% | 1.3 | 17.8% | beat it, with caveats |
| trend_template | 22.9% | -53% (2021-23) | 30.4% | 15.6% | 1.8 | 20.2% | beat it, with caveats |

No style reaches the registered t >= 2.7, so none is labelled "beat the index": every margin could still be luck
(8 styles tested). Low-risk styles: the trend filter halved the worst fall (-30% vs -60%) but cost 1 point a year
(2.3 after tax) and lagged since 2015; the 60/20/20 mix cut the worst fall to -39% at about the index's return.
SIP Rs 10,000/month into NIFTYBEES since 2003: XIRR 11.7%; of all 5-year SIPs, 1% ended below zero, 21% below 8%.
Checks (tools/lab.py check): NIFTYBEES vs NSE's NIFTY 50 monthly correlation 0.998 (+11.2% vs +10.1% price index,
the gap is dividends); lowvol30 clone vs official NIFTY100 Low Vol 30 correlation 0.971 (11.7% vs 10.2%, price
index, no costs); momentum30 clone vs official NIFTY200 Momentum 30 correlation only 0.507 since Aug-2020 (equal
weights and a liquidity universe instead of free-float caps and NIFTY 200): it is a momentum style, NOT a copy of
that index. Decision as registered: evidence only; Utkarsh chooses in the dashboard; nothing changes automatically.

---

# Registrations, round 4 (2026-10-25, before any of these results is seen)

## EXP-12 Strategy Lab on NSE + BSE  [registered 2026-10-25]
- Question (Utkarsh: "do it for BSE and NSE"): do the EXP-11 styles change when shares listed only on BSE can be
  chosen too?
- Data: EXP-11's NSE panel plus BSE bhavcopies March 2006 onward (BSE's public folder has nothing older), merged
  by ndt/history.py panel_nse_bse at commit d69fe9d: a company on both exchanges keeps its NSE prices; BSE-only
  shares (and a company's BSE years before its NSE listing, when >= 252 sessions) join as "BSE:<code>". BSE-only
  prices are adjusted only by the opening-gap inference and get no dividends (no reachable BSE corporate-action
  feed): a bias AGAINST them, stated with the result.
- Styles, parameters, universe rule, simulation, capital, split (development 2003-2014, held-out 2015+), metrics
  and labels: exactly EXP-11's (ndt/lab.py STRATEGIES unchanged). The universe now ranks NSE and BSE-only shares
  together by median traded value (each on its own exchange); BSE group X counts as tradable, trade-for-trade
  groups do not (as NSE's BE/BZ).
- BSE-only costs: BSE's exchange charge by group (A/B 0.00375%, X/XT/Z 0.1% a side; BSE fee page), slippage 0.50%
  a side (assumption: thin order books); everything else as EXP-11.
- Reported: each style's CAGR, worst fall, halves, t and label under EXP-12 next to EXP-11 (tools/lab.py compare),
  the number and share of BSE-only buys, and the match counts (ISIN / price / BSE-only / ETF / short).
- Decision: evidence only. If a style's label differs between EXP-11 and EXP-12, both are shown and the difference
  is explained (which BSE-only shares drove it). Nothing is tuned; nothing changes automatically.

## EXP-13 Monthly stock ranking model (the best-evidenced prediction design)  [registered 2026-10-25]
- Question (Utkarsh: "the best prediction model", "70/30 split", "protection"): does a monthly cross-sectional
  ranking of NSE shares, built the way the out-of-sample and live evidence supports (research/9.1a), beat plain
  12-1 momentum and NIFTYBEES after costs on years it never learned from, and which protection overlay cuts its
  worst fall?
- Code: ndt/rank.py + tools/rank.py at the commit of this registration; nothing is changed after a result is seen
  (a bug fix that forces a re-run is logged in HANDOFF section 8 with its reason).
- Data: EXP-11's NSE panel (2002-2026, delisted included, adjusted). Universe each month end: Market.liquidity
  (top 500 by 126-session median traded value, >= 252 sessions, raw close >= Rs 20).
- Features (ranked across shares, data to that close only): mom12_1, mom6_1, rev1, high52, vol60, beta (vs
  NIFTYBEES, 252 sessions), maxret21, liq, amihud. Target: next open -> next month-end close, ranked.
- Variants (5, fixed): M1 mom12_1 alone (benchmark); M2 fixed-sign composite (+mom12_1 +mom6_1 -rev1 +high52 -vol60
  -beta -maxret21); M3 ridge (lambda 0.01 x rows); M4 boosted stumps (60 rounds, rate 0.05, 20 bins); M5 = mean of
  M2 and M4 ranks. Learners refit every January on months ending before 1 December of the previous year (one-month
  purge), first prediction January 2008 (5-year burn-in from 2003).
- Portfolio: top 10 equal weight at the next open after each month end; a holding stays while in the top 30% of the
  universe; ndt/lab.py Sim (Upstox delivery charges, slippage, whole shares, order cap, Rs 2 lakh, cash 6%).
- Split (70/30): DEVELOPMENT 2008-01..2018-12 for every choice; HELD-OUT 2019-01..latest, run ONCE by
  `tools/rank.py heldout` (refuses a second run).
- Choice on development only: candidate = the model among M2-M5 with the highest development rank-IC t. Volatility
  target for the overlay = the candidate's median 126-session book volatility over 2008-2018 (frozen).
- Protection overlays on the candidate (3, fixed; research/9.1b): vol (exposure = min(1, target / book vol)),
  trend (exposure = share of NIFTYBEES' 1/3/12-month returns beating cash), panic (hold NIFTYBEES while its 504-
  session return < 0 and 126-session volatility > its running median).
- Decision on HELD-OUT: the candidate is labelled "beat momentum" only if ALL hold: mean monthly rank-IC t >= 3;
  top-10 CAGR after costs > M1's; beats M1 in >= 60% of rolling 3-year windows of monthly returns; deflated Sharpe
  >= 0.95 (5 trials); PBO (CSCV, 16 blocks, the 5 variants) <= 0.10. An overlay counts as protection only if its
  held-out worst fall is at least one third smaller than the candidate's and its CAGR is at most 2 points a year
  lower. Otherwise the result is reported plainly and the simpler styles stay. Either way it becomes a Strategy Lab
  card with its real numbers, and a backtest haircut is shown (research: tuned models' live Sharpe ~73% lower).

## EXP-13 result (dev run 2026-10-25 08:26, held-out run 08:29; code unchanged since registration commit 6d670d1:
## `git diff 6d670d1 -- ndt/rank.py tools/rank.py ndt/lab.py ndt/history.py` is empty; the files record HEAD bd68c76,
## a research-notes commit made while dev ran)
Development 2008-01..2018-12 (132 months), Rs 2 lakh, top 10, after charges and slippage (NIFTYBEES +5.7%/yr):

| model | rank IC (t) | CAGR | worst fall |
|---|---|---|---|
| M1 momentum | 0.050 (3.1) | +1.7% | -82% |
| M2 composite | 0.097 (5.0) | +13.1% | -47% |
| M3 ridge | 0.100 (4.7) | +4.1% | -64% |
| M4 stumps | 0.093 (4.8) | +8.6% | -69% |
| M5 ensemble | 0.100 (5.0) | +9.8% | -54% |
Candidate (highest development IC t among M2-M5): **M2**; volatility target 13.3%. Overlays on M2 (dev): vol +12.9%
/ -41%, trend +13.1% / -18%, panic +17.4% / -47%.

HELD-OUT 2019-01..2026-10 (92 months; NIFTYBEES +11.0%/yr, worst fall -36%, COVID 2020):

| model | rank IC (t) | CAGR | worst fall | volatility | Sharpe (rf 6%) | excess t vs NIFTYBEES |
|---|---|---|---|---|---|---|
| M1 momentum | 0.044 (2.7) | +27.3% | -51% | 28% | 0.80 | 2.2 |
| **M2 composite** | **0.056 (3.0)** | **+21.5%** | **-31%** | **15%** | **0.98** | **2.1** |
| M3 ridge | 0.058 (2.7) | +16.7% | -28% | 15% | 0.73 | 1.1 |
| M4 stumps | 0.060 (3.0) | +18.9% | -31% | 19% | 0.71 | 1.6 |
| M5 ensemble | 0.061 (3.0) | +24.2% | -28% | 16% | 1.08 | 2.5 |
Overlays on M2 (held-out): vol +18.5% / -33%; **trend +13.4% / -13%**; panic +23.8% / -30%.

Registered checks for M2: IC t >= 3 PASS (3.0); CAGR > M1 FAIL (21.5% < 27.3%); beats M1 in >= 60% of 3-year
windows FAIL (2%); deflated Sharpe >= 0.95 PASS (0.998); PBO <= 0.10 FAIL (0.66). **Not adopted as "beat momentum".**
Protection rule (worst fall cut by >= 1/3 AND CAGR loss <= 2 points): trend cut the fall from -31% to -13% but cost 8.1
points a year -> fails; vol and panic did not cut the fall by a third -> fail. **No overlay passes as registered.**
Plain reading: the ranking skill is real and held up out of sample (IC t 3.0, positive in both periods), and M2 earned
about 10 points a year more than NIFTYBEES with a smaller worst fall (-31% vs -36%) and half of momentum's volatility;
but plain 12-1 momentum earned more in 2019-2026 (with a -51% fall), the margin over NIFTYBEES is not significant
(t 2.1 < 2.7), and the in-sample winner is unstable across variants (PBO 0.66). The trend overlay is the strongest
protection measured (worst fall -13% in both COVID 2020 and the 2024-26 falls) at a large cost in return. Live
expectation after the research haircut (research/9.1c: 10-25% of the backtest excess kept): roughly the index's return
plus 1-3 points, worst fall worse than -31%. Shown as a Strategy Lab card with these numbers; nothing changes
automatically.

## EXP-12 result (run 2026-10-25 09:44, tools/lab.py run --exchanges nse,bse; code as registered at d69fe9d plus
## one data fix made before any result: parse_bse ignores surplus fields on a malformed 2022-02-07 BSE line)
Data: NSE 2002-2026 plus BSE 5,093 sessions 2006-03-01..2026-10-23 -> 7,589 shares (NSE 4,220). BSE shares matched:
2,703 by ISIN and 147 by prices to an NSE share (796 of those keep their pre-NSE years), 2,573 BSE-only, 451 ETFs and
918 with < 252 sessions dropped. Rs 2 lakh, after charges; NSE-only (EXP-11) -> NSE + BSE:

| style | CAGR | worst fall | label | BSE-only buys (share of buys) |
|---|---|---|---|---|
| nifty_hold / index_trend / allocation_60_20_20 | unchanged | unchanged | unchanged | 0 |
| lowvol30 | 17.3% -> 17.6% | -54% -> -54% | beat it, with caveats (same) | 2 (0.5%) |
| momentum30 | 20.5% -> 19.1% | -76% -> -78% | beat it, with caveats -> **mixed** | 19 (2.0%) |
| momentum12_1 | 19.9% -> 16.1% | -83% -> -83% | beat it, with caveats -> **mixed** | 41 (5.2%) |
| breakout_trail | 19.3% -> 19.0% | -57% -> -59% | beat it, with caveats (same) | 11 (6.3%) |
| trend_template | 22.9% -> 22.6% | -53% -> -53% | beat it, with caveats (same) | 95 (5.5%) |

Why the momentum styles lost (registered explanation): the BSE-only shares they bought were small companies whose
traded value briefly put them in the top 200 after steep rises, then collapsed: momentum12_1's 25 BSE-only round trips
averaged -28% (all its trips +12%), momentum30's 15 averaged -40% (all +22%); worst: RRIL -92% (Dec-2013..Jun-2014),
TUNI TEXTILE -89%/-95% (2012-13), SVC RES -87% (2010-11), ESSAR SHIP -81% (2008), RADGLOBAL -78% (2013). Plain reading:
BSE-only names add almost nothing to the non-momentum styles and hurt momentum, which chases exactly these runs; the
NSE-only universe stays the default in the Strategy Lab, and BSE-only shares need a stricter liquidity/quality guard
before any style uses them (a new registration). BSE-only returns also lack dividends (bias against them, small).

## EXP-14 NIFTY price patterns: bounce or continuation?  [registered 2026-10-25]
- Question (Utkarsh: "see the pattern of the trends ... if it will have gain or a drop"): after each of 14 fixed
  NIFTY patterns, is the return over the next 1, 5 and 20 sessions different from an ordinary day's?
- Code: tools/patterns.py at the commit of this registration (patterns, thresholds, horizons and labels in its
  docstring); nothing is tuned after a result is seen.
- Data: NIFTYBEES adjusted daily closes and opens (NSE bhavcopy) 2005-01-01 onward; India VIX from NSE's index files
  where present. Signal at day t's close; outcome from t+1's open to t+h's close, minus the average of that return
  over all days of the same half; events of a pattern closer than h sessions count once.
- Split: development 2005-2018, held-out 2019 onward.
- Labels: "bounce"/"continuation" = same sign in both halves and held-out |t| >= 2; "weak" = same sign, held-out
  |t| < 2; "no pattern" = signs differ; "too few events" < 5 per half. "Worth trading" = a bounce with held-out excess
  > 0.25% (NIFTYBEES costs). 42 tests: about two false "bounce/continuation" labels are expected by chance.
- Decision: evidence only, shown in the Market tab next to today's fired patterns; no rule changes automatically; a
  pattern becomes part of any style only through a new registration.

## EXP-14 result (run 2026-10-25, code at registration commit 60a321c; NIFTYBEES 2005-01-03..2026-10-23)
Of 42 pattern x horizon tests: 1 "bounce" (golden_cross, 5 sessions: held-out +1.39% vs an ordinary 5 days, t 2.0,
only 6 events per half; development +0.12%), 0 "continuation", 22 "weak", 15 "no pattern", 4 "too few events".
About two false labels were expected by chance, so the single hit is not evidence. Plain reading:
- "Buy the dip" did not hold: after big_down (2%+ falls), streak3_down and gap_down the next 1-20 sessions were
  slightly WORSE than an ordinary day in both halves (e.g. big_down 5 sessions: dev -0.52%, held-out -1.12%), but
  never significantly (|t| <= 1.6).
- rsi_oversold: small bounce in development, further falls in held-out -> no pattern. 52-week highs: slightly worse
  next week in both halves (weak). Crossing above/below the 200-day average: weak bounce at 5 sessions only.
- Next-day returns measured open-to-close are below average after almost every pattern, matching the known Indian
  overnight-vs-intraday gap (most of NIFTY's gain arrives overnight; research note 2026-10-24).
Decision as registered: evidence only; no pattern becomes a rule. Shown in the Market tab next to today's patterns.

## EXP-15 Stock chart patterns, learned on cheap shares first  [registered 2026-10-25]
- Question (Utkarsh, HANDOFF 10.3: "known profitable chart patterns" for shares under about Rs 100; and "make the model
  learn on low-budget stocks; if it passes, use it for costly stocks; if not, revert to all stocks"): do the 15
  patterns of ndt/patterns_stock.py pick shares that beat the other shares of their universe?
- Code: ndt/patterns_stock.py (definitions fixed at commit c78dae2), ndt/funnel.py, tools/stockpatterns.py at the
  commit of this registration. Nothing is changed after a result is seen; a bug fix forcing a re-run is logged.
- Data: NSE panel 2005-01-01..latest (delisted included, adjusted). Universes at the latest month end: cheap100 /
  cheap150 (the funnel with a Rs 100 / Rs 150 cap; Utkarsh left the cap open, so both are tested), costly100 /
  costly150 (top 500 by traded value with raw close above that cap), all500.
- Event: the pattern's first completion session; repeats of the same pattern on the same share within 20 sessions
  are ignored. Outcome: next open to the close 20 and 60 sessions later, minus the same-day equal-weight universe
  average ("excess"); t over day-averaged excess (same-day events are not independent).
- Split: development 2005-2018, held-out 2019 onward.
- Decision path: A (per cap) CHOOSE a bullish pattern when its development excess on cheap shares is > 0 with
  t >= 2 (bearish: < 0, t <= -2); KEEP it when its held-out excess on cheap shares has the same sign with |t| >= 2;
  it TRANSFERS when its held-out excess on costly shares has the same sign with |t| >= 2. B: if nothing is kept in A
  with the Rs 100 cap, the same choose/keep on all500 is the result (otherwise B is information only). Worth trading
  at a size: kept and held-out excess minus that size's Upstox round trip (3.05% at Rs 2,500, 1.64% at Rs 5,000,
  0.51% at Rs 25,000) and 0.50% slippage > 0.
- About 150 choose/keep tests in all (15 patterns x 2 horizons x 5 checks): roughly 1 in 20 can pass by chance; the
  count is reported with the result. Decision: evidence only; kept patterns become candidate features for EXP-16
  (10.4) and research triggers for the funnel (10.5/10.6); nothing trades automatically.

## EXP-15 result (run 2026-10-25, code at registration commit d485b67; 167,191 events 2005-01-01..2026-10-23)
Excess = return from the next open over 20/60 sessions minus the same-day universe average; t over day-averages.
Path A, Rs 100 cap (cheap100 = the funnel), as registered:
| pattern / sessions | cheap 2005-18 | cheap 2019+ | costly 2019+ (transfer) | share of events beating, 2019+ cheap |
|---|---|---|---|---|
| high52_breakout / 20 | +1.95% t 3.8 | **+1.21% t 3.4** | +0.44% t 1.9 (no) | 46% |
| high52_breakout / 60 | +4.10% t 5.1 | **+2.60% t 3.9** | **+1.38% t 4.4 (transfers)** | 45% |
| cup_handle / 60 | +2.46% t 2.2 | **+5.44% t 3.4** | -0.30% t -1.5 (no) | 47% |
| double_top / 20 (warning) | -1.08% t -2.7 | **-1.68% t -4.4** | **-0.64% t -3.4 (transfers)** | - |
| double_top / 60 (warning) | -2.40% t -4.0 | **-2.30% t -3.7** | -0.67% t -1.8 (no) | - |
Chosen in development but NOT kept in 2019+: darvas_breakout/60 (+6.50% -> +2.61% t 1.1), vcp_breakout/20 and /60
(+4.04% -> -0.79%). Never chosen: double_bottom, inverse_hs, ascending_tri, bull_flag (dev -4.93% t -3.0 at 20),
reclaim_200, golden_cross, nr7_breakout, hs_top, break_200. gap_up_hold is a bullish pattern that LOST in both halves
(cheap: -2.15% t -2.6 / -1.43% t -2.4 at 20 sessions): gap-ups that hold their gap tended to fade.
Rs 150 cap (A150): the same three plus cup_handle/20 kept; high52_breakout/60 and double_top/20 transfer.
Path B (all500) is information only (A kept patterns): high52_breakout 60 +2.45% t 9.4 / +1.54% t 4.8; double_top
and break_200 kept as warnings; cup_handle not kept there (+1.68% -> +0.18%).
After costs (2019+ cheap100 excess minus round trip and 0.50% slippage): high52_breakout/60 +0.46% at Rs 5,000,
+1.59% at Rs 25,000, NEGATIVE at Rs 2,500 (-0.95%); high52_breakout/20 only at Rs 25,000; cup_handle/60 +1.89% at
Rs 2,500. 90 choose/keep tests in all.
Plain reading: (1) the 52-week-high breakout is the one pattern that held in both periods, on cheap AND costly shares
(matches George & Hwang 2004); it beats the funnel average on only ~45% of events: the gain comes from a minority of
big winners, so single trades disappoint more often than not. (2) Cup-and-handle works on cheap shares only. (3)
Double top is a reliable warning. (4) The popular VCP, bull flag, double bottom and inverse H&S did not survive.
(5) With Rs 25,000 split ten ways, Upstox's flat charges eat the edge: 4-5 positions of Rs 5,000+ are the minimum.
Decision as registered: high52_breakout, cup_handle (cheap shares only) and double_top (warning) are candidate
features for EXP-16 and research triggers for the funnel; nothing trades automatically. Live expectation: research
9.1c says expect 10-25% of a backtested edge.

## EXP-16 Cheap-share ranking with chart-pattern features  [registered 2026-10-25]
- Question (HANDOFF 10.4; Utkarsh: "make the model learn on low-budget stocks; if it passes, use it for costly
  stocks; if not, revert to all stocks"): does adding EXP-15's kept patterns to the monthly ranking pick better
  Rs 20-100 shares than EXP-13's composite alone, on years it never learned from?
- Code: ndt/rank2.py + tools/rank2.py at the commit of this registration (ndt/rank.py untouched).
- Universe: the funnel at each month end scored up to Rs 200; only shares at or below Rs 100 can be bought, and only
  they are used for learning and for measuring skill; a holding is kept while in the top 30% of all scored shares.
- Features: EXP-13's nine + p_high52, p_cup, p_dtop (completed in the last 20 sessions). Left out because they do not
  exist for 2005-2018: delivery % (NSE files from 2020), results surprises, sector relative strength.
- Variants (3): R1 = M2 composite (benchmark), R2 = composite + pattern flags (+high52 +cup -double top, fixed signs),
  R3 = boosted stumps on 12 features (60 rounds, rate 0.05), refit each January with a one-month purge, first used
  in 2010 (5-year burn-in from 2005).
- Portfolio: top 5 equal weight (Rs 5,000 each from Rs 25,000: EXP-15 showed Rs 2,500 positions lose 3.05% a round
  trip), next open, ndt/lab.py Sim at Rs 25,000 (Upstox charges, slippage, whole shares, cash 6%).
- Split: development 2008-2018 for the choice; held-out 2019 onward, run once.
- Choice: candidate = R2 or R3, whichever has the higher development rank-IC t.
- Decision on held-out (cheap shares): PASSES only if ALL: mean monthly rank-IC t >= 3; top-5 CAGR after costs >
  R1's; deflated Sharpe >= 0.95 (3 trials); PBO (CSCV, 8 blocks) <= 0.10. TRANSFER: the cheap-trained candidate
  applied to costly shares (top 500 above Rs 100) in 2019+ has mean IC > 0 with t >= 2. FALLBACK: if the cheap test
  fails, the same three models on all500 are reported (dev and held-out IC, top-5 at Rs 2 lakh) as the result.
- Either way: worst fall next to every return; a backtest haircut stated (research/9.1c); nothing trades.

## EXP-16 result (run 2026-10-25 14:23, code at registration commit c8d9357)
Cheap shares (funnel Rs 20-100, scored to Rs 200, buys at <= Rs 100), top 5 at Rs 25,000 after Upstox charges:
| model | dev 2008-18 IC (t) | dev CAGR / worst fall | 2019+ IC (t) | 2019+ CAGR / worst fall |
|---|---|---|---|---|
| R1 composite (benchmark) | 0.075 (3.9) | +7.0% / -66% | 0.093 (5.0) | **+23.0% / -43%** |
| R2 composite + patterns | 0.079 (4.1) | +10.3% / -68% | 0.095 (5.1) | +18.3% / -50% |
| R3 stumps, 12 features (candidate) | 0.077 (4.6) | +7.3% / -60% | **0.110 (6.6)** | +17.4% / -54% |
NIFTYBEES same dates: dev +5.7% / -60%; 2019+ +11.0% / -36% (at Rs 25,000).
Checks for R3: IC t >= 3 PASS (6.6); beats R1 after costs FAIL (17.4% < 23.0%); deflated Sharpe >= 0.95 PASS (0.974);
PBO <= 0.10 FAIL (1.0: across the three variants the in-sample winner always lost out of sample). **Does not pass on
cheap shares.** Transfer (cheap-trained R3 on costly shares 2019+): IC 0.036, t 2.006 -> "transfers" by the rule, at
the margin. Registered fallback, all500 (top 5 at Rs 2 lakh, 2019+): R1 IC 0.056 (t 3.0) +23.6% / -38%; R2 0.059
(3.1) +22.8% / -28%; R3 0.058 (2.9) +22.5% / -27%.
Plain reading: on cheap shares the ranking skill is real and strong out of sample (every variant IC t >= 5 in 2019+,
higher than on the 500 most traded shares), but turning it into a 5-share portfolio is noisy: the plain composite
(R1) earned the most (+23.0% a year at Rs 25,000 with real charges, worst fall -43%, vs NIFTYBEES +11.0% / -36%),
and adding pattern flags or trees raised the rank skill without raising the portfolio's return. On all 500 shares
the pattern flags cut the worst fall from -38% to -28% at the same return. Nothing changes automatically; the Under
Rs 100 list's pattern-first ordering is NOT the tested winner (R1 composite-only was) and says so. A composite-only
cheap-share list would be a new registration, judged on forward paper grades. Live haircut (research/9.1c): expect
10-25% of a backtested edge; plan for a worse fall than -43%.

## EXP-17 IPO track record: what known at the close of bidding went with better results?  [registered 2026-10-25]
- Question (Utkarsh: "a list of all upcoming IPOs which can perform good"): for NSE mainboard IPOs, which facts known
  by the close of bidding went with a better listing day and a better first year?
- Code: tools/ipostats.py at the commit of this registration.
- Data: NSE public-past-issues (security type EQ, listed 2016-01-01 onward), each issue's ipo-detail record (final
  NSE-ONLY bids by category: NSE no longer publishes the consolidated figure after the close; issue size text), NSE
  bhavcopy for prices (listing-day open/close in rupees; later closes adjusted), NIFTYBEES for the market.
- Predictors (fixed): QIB times bid, total times bid, retail times bid (NSE-only), market mood (NIFTYBEES return over
  the 21 sessions before listing), crowding (mainboard listings in the previous 30 days), offer-for-sale only (no
  fresh issue, from the issue size text), issue price.
- Outcomes: listing-day close vs the issue price; excess over NIFTYBEES 126 and 252 sessions after listing (from the
  listing-day close).
- Split: development = listings 2016-2022; held-out = 2023 onward.
- Labels per predictor x outcome (Spearman rank correlation, t = rho sqrt((n-2)/(1-rho^2))): "higher goes with
  better/worse" when the sign agrees in both halves and held-out |t| >= 2; "weak" when the sign agrees but |t| < 2;
  "no link" when the signs differ. 21 tests: about one false label is expected by chance.
- Also reported: base rates (share listing above the issue price, median listing gain, share above the issue price a
  year later, share beating NIFTYBEES over the first year) overall and by QIB bucket (<5x, 5-25x, 25-100x, >=100x).
- Decision: evidence only, shown on the IPO cards; never "apply" or "skip". GMP (unofficial) is not part of the test.

## EXP-17 result (run 2026-10-25, code at registration commit 362aeda; 468 NSE mainboard IPOs listed 2016-2026)
Overall: 71% listed above the issue price (median listing-day close +11%, worst and best in data/ipo/stats.json); a
year after listing 64% were still above the issue price, but only 43% beat NIFTYBEES over that year (median -8%).
By final NSE-only QIB bids:
| QIB bids | issues | listed above issue | median listing gain (dev / held-out) | beat NIFTYBEES over year 1 |
|---|---|---|---|---|
| < 5x | 157 | 41% | -2% (-3% / -1%) | 46% |
| 5-25x | 94 | 70% | +9% (+10% / +8%) | 41% |
| 25-100x | 151 | 95% | +35% (+41% / +29%) | 40% |
| >= 100x | 48 | 96% | +30% (+65% / +29%) | 47% |
Tests (Spearman, dev 2016-22 / held-out 2023+): QIB bids -> listing gain rho 0.74 / 0.66 (t 14.4): "higher goes with
better"; total bids 0.68 / 0.65 (t 14.4) and retail bids 0.55 / 0.53 (t 10.4) the same; market mood (NIFTYBEES' prior
21 sessions) 0.18 / 0.26 (t 4.4) the same, weaker. NO link from any bid level to the 6-month or 1-year excess over
NIFTYBEES (|t| <= 1.3). Crowding, offer-for-sale-only and issue price: no link or weak.
Plain reading: strong institutional demand has been a reliable sign of a good LISTING DAY (in 2023+ about 19 in 20
issues with 25x+ QIB bids listed above the issue price, median +29%), but says nothing about holding the share: after
the first day, hot and cold IPOs alike beat NIFTY in under half of years. The QIB figure is only final on the last
bidding day, and hot issues are heavily oversubscribed, so retail allotment is a lottery. Decision as registered:
evidence on the IPO cards; never "apply" or "skip".

## EXP-18 Live forecasts every market hour, graded at the close (forward test)  [registered 2026-10-26 06:35 IST]
- Question (Utkarsh, 2026-10-26: "do the analysis over live stock market, make predictions and learn from them"): on
  NEW live days, do simple history-based forecasts of the rest of the session beat a coin, and are their ranges honest?
- Code: tools/live.py at the commit of this registration (VERSION 1). Frozen until the review; any change to the
  models, shares, target or thresholds is a new experiment.
- When: just after the open (09:20 IST, task nse-live-open) and each market hour 10:00-15:00 IST on regular
  sessions (scheduled in the Claude app; a run late in the hour still counts, one file per hour; a run after 15:15
  forecasts nothing). Grading after 15:20 IST.
- Shares: NIFTYBEES, BANKBEES (market); RELIANCE, HDFCBANK, ICICIBANK, INFY, TCS, SBIN, ITC, LT, BHARTIARTL,
  SUNPHARMA (panel); the first five shares of the latest Under list (data/under100/today.json). Holdings are left
  out (forward/ is committed to git).
- Data: Yahoo 5-minute bars (range 60d), used only once CLOSED by the run time (and by Yahoo's own data time); the
  same source grades. Target: the price at 15:15 IST (close of the 15:10 bar, Yahoo's last real bar), y = 1 when it
  is ABOVE the price at forecast time.
- Models (fixed): coin 50%; history = share of the last 60 sessions (at least 20 usable) whose 15:15 price was above
  their price at the same slot; same_morning = the same over past sessions whose morning (price at the slot vs the
  09:15 open) went the same way as today's, shrunk toward 50% by 10 sessions. Ranges: 25-75% and 5-95% of the past
  sessions' slot-to-15:15 moves, applied to the price now.
- Profit check (Utkarsh: "see your suggested stocks made profit or not for that day"): each forecast also gives
  the chance that whole shares for Rs 5,000 (at least one share) bought at the forecast price and sold at 15:15 make
  money after Upstox's intraday charges (ndt/costs.round_trip; slippage NOT included), from the same past moves,
  and the price needed to cover the charges. Graded: did that paper buy make money (rupees after charges)? The
  day's FIRST sealed run is reported as "bought at the open" by group (Under list, large companies, market ETFs);
  the profit chances get a reliability table (said vs happened). Measurement only, no pass mark.
- Sealing: each file in forward/<date>/<HHMM>.json carries a sha256 of its content and is committed and pushed at
  once (git timestamps prove it came before the close); grade refuses edited files.
- Scores: Brier per model; skill = the coin's Brier minus the model's, averaged per day; t over days (forecasts
  within a day are not independent); call hit rates (up at >= 55%, down at <= 45%); share of 15:15 prices inside the
  50% and 90% ranges; by hour, by group, and a reliability table.
- Review at 20 graded trading days (not earlier): a model "beats the coin" only with t >= 2.0 over days AND a positive
  gain in both the first and the second half of the days. Ranges are "honest" if the 90% range holds 85-95% and the
  50% range 40-60%. Expected from EXP-2 (no direction skill at 15-60 minutes): "no edge"; that is a valid result.
- Amendment (2026-10-26 06:45 IST, BEFORE any live forecast was sealed; tools/live.py VERSION 2, the code at the
  amendment commit): the 09:20 open run and the profit check were added at Utkarsh's request. The three models,
  the shares, the 15:15 target, the scores and the review rule are unchanged.
- Runner (2026-10-26 07:10 IST, still before any live forecast): the jobs run on GitHub Actions (tools/cloud.py,
  SCHEDULES.md) so they work with the Mac off; the Claude-app tasks are backups. Same code, data source and times.
- Decision: measurement only. Forecasts are shown on the Today tab and in LEARNING.md as tested numbers, never as
  tips; no trading rule, size or order follows from them. A model that passes is proposed for display (with its
  record), never adopted automatically.

## EXP-19 Does the news mood say anything about the next market day?  [registered 2026-10-30 17:52 IST]
- Question (Utkarsh, 2026-10-30: "make an analysis ... if I should invest ... according to the news ... on the top of
  the front end, so that I can see if I should invest for the day or no"): does the tone of Indian market news on
  one day go with how the market does the next session?
- Code: tools/newsmood.py at the commit of this registration (build_rows, one_test, run_test).
- News: GDELT DOC 2.0 `timelinetone` (free; average tone of matching articles per UTC day), frozen query
  '(Sensex OR Nifty OR "stock market" OR "Dalal Street") sourcecountry:IN sourcelang:english', 2017-01-01 onward.
  No look-ahead: the tone of UTC day D-1 ends 05:30 IST on day D, before the 09:15 open.
- Market: NIFTYBEES adjusted open and close (NSE bhavcopy panel).
- Signals: tone (the D-1 value) and surprise (tone minus the average of the 20 UTC days before D-1).
- Outcomes: r1 = open-to-close on D; abs1 = |r1| (does news mood say how big the day will be); r5 = open of D to
  close of D+4, taken every 5th row so windows do not overlap.
- Split: development 2017-2022, held-out 2023 onward. Spearman rank correlation, t = rho sqrt((n-2)/(1-rho^2)).
  Label per signal x outcome: "linked" when the sign agrees in both periods and held-out |t| >= 2; "weak" when it
  agrees with |t| < 2; "no link" when it flips. 6 tests: about one false "linked" in 3 such studies by chance.
- Also reported: the worst fifth of days by the signal against the rest (mean outcome, share of down days).
- Decision: direction "linked" on r1 or r5 (tone or surprise) -> the morning check may say CAUTION on bad-news days
  when the trend rule is IN; abs1 "linked" only -> news mood is shown as a sign of a bigger-swing day, not
  direction; nothing linked -> news mood is shown as context labelled "no reliable link found". The trend rule
  (EXP-11) stays the base of the morning verdict either way; nothing becomes an order.
- Forward record: each morning check is kept in cloud/newsmood/<date>.json (headlines, themes, GDELT tone, verdict)
  for a later forward check of the same rule.

## EXP-19 result (run 2026-10-30, code: registration bf75422; the test functions unchanged since, only fetch/display edits)
2,406 sessions 2017-01-02 .. 2026-10-28 (NIFTYBEES open-to-close; development 2017-2022, held-out 2023+, n 920):
tone -> r1 / abs1 / r5: "no link" (the sign flipped each time). surprise -> r1: "linked" (dev rho +0.065 t 2.5,
held +0.085 t 2.6); surprise -> abs1: "linked" (dev -0.121 t -4.7, held -0.130 t -4.0: worse-than-usual news went
with bigger moves); surprise -> r5: no link.
DATA FLAW FOUND AFTER THE RUN: NIFTYBEES's bhavcopy open is unreliable (2023+: average gap from the previous close
+0.49%, open-to-close -0.45%, close-to-close +0.03%; the open often equals the previous close). Both "linked"
results use that open, so EXP-19 is not relied on; EXP-19b repeats it on the index.

## EXP-19b The same test on the NIFTY 50 index's own open and close  [registered 2026-10-30 21:25 IST, after EXP-19]
- Why: the data flaw above. Everything is EXP-19's (frozen query, tone and surprise signals, r1 / abs1 / r5, the
  2017-2022 / 2023+ split, Spearman labels, the decision rule) except the market prices: the NIFTY 50 index open
  and close from NSE's index closing files (tools/newsmood.py build_index_rows; 2023+ sanity: gap +0.07%,
  open-to-close -0.04%, close-to-close +0.03%). Code: tools/newsmood.py at this registration commit.
- Honesty note: registered after seeing EXP-19's result, so it is not blind to which signal looked best; its rules
  are fixed in advance all the same, and its result supersedes EXP-19 for the morning check.

## EXP-19b result (run 2026-10-30 21:27 IST, code at registration commit 4999582)
2,406 sessions 2017-01-02 .. 2026-10-28, NIFTY 50 index open-to-close (development 2017-2022, held-out 2023+, n 920):
- Direction: NO link. tone -> r1 no link (dev rho +0.043, held -0.020); surprise -> r1 no link (+0.046 / -0.003);
  tone -> r5 "weak" at rho -0.007 (nothing); surprise -> r5 no link.
- Size of the day: LINKED. tone -> abs1 dev rho -0.213 (t -8.4), held -0.163 (t -5.0): on the worst-news fifth of
  days NIFTY moved 0.571% open-to-close on average against 0.441% (held-out), about 30% more; surprise -> abs1
  dev -0.131 (t -5.1), held -0.078 (t -2.4).
- Decision as registered (abs1 linked, direction not): the morning check shows a bad-news day as "expect a bigger
  swing than usual, not in a set direction"; the verdict stays with the EXP-11 trend rule; nothing becomes an order.
  Plain reading: free news mood says how rough a day may be, not which way it goes.


## EXP-11b / EXP-14b Re-check with fair NIFTYBEES opening prices  [registered 2026-10-30 21:32 IST, before the run]
- Why (Utkarsh: "Yes, re-check"): NIFTYBEES's bhavcopy open is unreliable in recent years (average gap from the
  previous close 2020 +1.71%, 2021 +3.02%, 2022 +1.14%, 2023-26 +0.3-0.9%, about +0.1% before 2019; close-to-close
  normal). EXP-11's Strategy Lab buys NIFTYBEES at the next open, and EXP-14 measures from the next open.
- Fair open: the previous NIFTYBEES close moved by the NIFTY 50 index's overnight change (NSE index files,
  2012-02-22 onward; earlier sessions keep the recorded open). Code: research/opens_recheck/recheck.py at this commit.
- Trend rule (EXP-11 index_trend, Rs 2,00,000 pre-tax as EXP-11's main setting) and NIFTY buy-and-hold, three fill
  variants: recorded open, fair open, next close; windows 2003+ (EXP-11's) and 2012-02-22+ (fair open throughout).
- EXP-14: the same signals and evaluation with the fair open; count labels that change.
- Decision: the record the morning check quotes for the trend rule ("13.3%/yr, worst fall -30%") is replaced if the
  fair-open result differs by more than 1 point a year or 5 points of worst fall; EXP-14's conclusion note is
  updated if any label changes. No trading rule changes either way.

## EXP-11b / EXP-14b result (run 2026-10-30 21:33 IST, code at registration commit 9caf729)
Fair opens replaced 2,715 NIFTYBEES opens from 2012-02-22; the recorded open was +0.65% above fair on average.
Trend rule (Rs 2,00,000 pre-tax): recorded open 13.3%/yr, worst -30% (2003+) and 8.2%/yr, -19% (2012+); FAIR OPEN
13.3%/yr, -30% and 8.2%/yr, -18%; next-close fills 12.5%/yr, -30% and 7.9%/yr, -17%. NIFTY buy-and-hold 14.3%/yr,
-60% and 11.1%/yr, -36% under every fill. The rule trades a few times a year, so the bad opens barely moved it:
by the registered rule (more than 1 point a year or 5 points of worst fall) the quoted record STAYS ("13.3%/yr,
worst fall -30%; lagged since 2015": 8.2% vs 11.1% a year since 2012).
EXP-14 with fair opens: 8 of 42 labels changed; robust labels 2 (below_200 1 session: held-out +0.37%, t 2.3;
golden_cross 5 sessions: +1.31%, t 2.7 on 6 events per half) against 1 before (golden_cross 5). About two false
labels are expected by chance in 42 tests, so the conclusion stands: no reliable NIFTY pattern. Correction to the
EXP-14 note: "most of NIFTY's gain arrives overnight" was mostly the open flaw; on the index the 2023+ average
overnight gap is +0.07% and open-to-close -0.04% (NIFTYBEES showed +0.49% / -0.45%).
tools/patterns.py now uses the fair opens (ndt/history.py fair_opens); data/lab/patterns.json was rebuilt.


## EXP-20 Kronos (a pre-trained candlestick model) against the coin, on past days it cannot have seen  [registered 2026-11-03 19:20 IST]
- Question (Utkarsh, 2026-11-03: "read about kronos pattern analysis and how can I use it into my system"): does
  Kronos (github.com/shiyu-coder/Kronos, MIT; arXiv 2508.02739, AAAI 2026; a decoder-only model pre-trained on
  candlesticks from 45+ exchanges) forecast the 15:15 IST price better than a coin and better than the EXP-18
  history model? EXP-18 itself is untouched (frozen until day 20); this is a separate, retrospective test.
- Why the past can be used: Kronos was released in August 2025, so its training data ends before then. Every test
  day here is in Yahoo's last 60 sessions of 5-minute bars (August-November 2026), which it cannot have seen.
- Code: tools/kronostest.py (standard library: snapshot, cases, grade) and research/kronos/run_kronos.py (needs
  PyTorch; runs only on GitHub, .github/workflows/kronos.yml), at the commit of this registration. Kronos code
  pinned at 67b630e67f6a18c9e9be918d9b4337c960db1e9a; model NeoQuasar/Kronos-mini (4.1M parameters, context
  2048) with NeoQuasar/Kronos-Tokenizer-2k, chosen for CPU time (the runner has no GPU), not for results.
- Data: one Yahoo snapshot of the EXP-18 market and panel shares (NIFTYBEES, BANKBEES, RELIANCE, HDFCBANK,
  ICICIBANK, INFY, TCS, SBIN, ITC, LT, BHARTIARTL, SUNPHARMA), committed as research/kronos/bars.json.gz with its
  sha256 before any Kronos run. The Under list is left out (it changes every day).
- Cases: every session from the 21st in the snapshot (the history model needs 20 past sessions), run times 09:20
  and 12:20, the EXP-18 rules for "price now" (latest closed bar within 30 minutes) and the 15:15 target. Kronos
  gets the last 240 closed bars (about 3.3 sessions; the 09:15 bar's unknown volume as 0) and the timestamps of the
  bars still to come; it never sees the answer (the case file has none).
- Kronos forecast: 20 sample paths (T 1.0, top_p 0.9, seed 20; separate rows, because sample_count averages the
  paths). Chance of up = (paths ending above the price now + half the ties + 0.5) / 21; ranges = the 25-75% and
  5-95% points of the paths' 15:15 prices.
- Scores (as EXP-18): Brier per model; gain over the coin per day; t over days; first and second half of the days.
  Kronos "beats the coin" only with t >= 2.0 over days AND a positive gain in both halves. Also Kronos against the
  history model on the same rows (same rule), the share of 15:15 prices inside each model's 50% and 90% ranges,
  and the 09:20 paper buys (Rs 5,000, sold at 15:15, Upstox charges, no slippage) where Kronos said >= 55% up.
- Sizing rule, decided before any result: a probe run (2 batches) times the job. If the full run would not fit in
  5 hours on GitHub's runner, the 12:20 run is dropped (09:20 only); nothing else changes. Timing is not an outcome.
- Decision: measurement only. If Kronos beats the coin here, it is proposed as a fourth model for a NEW forward
  test (EXP-20b, registered first, 20 new trading days, the same pass rule) and shown only with its record. If it
  does not, that is recorded and Kronos is not used. It never places, sizes or changes an order or a rule.


## EXP-20 amendment: three Kronos sizes, and EXP-20b (live, in parallel)  [registered 2026-11-07 13:35 IST, before any Kronos result]
- Why (Utkarsh, 2026-11-07: "best prediction model ... use all capability of kronos ... run it parallely using cron
  jobs ... graph in frontend ... analyse the model prediction accuracy"): EXP-20 as registered tested only
  Kronos-mini, chosen for CPU time. This amendment tests every open Kronos size and runs the chosen one live.
  No Kronos forecast had been run when this was written (the only run so far is a timing probe, 1 batch per size,
  which commits nothing).
- EXP-20 past days, three sizes: NeoQuasar/Kronos-mini (4.1M, tokenizer 2k, context 2048), Kronos-small (24.7M) and
  Kronos-base (102.3M), both with Kronos-Tokenizer-base and context 512, at the pinned Kronos commit, on the same
  960 cases (the committed snapshot, sha256 f13dccb7), 20 paths, T 1.0, top_p 0.9, seed 20, the same grading
  (tools/kronostest.py grade --out research/kronos/<size>). A size that cannot finish within GitHub's 6-hour job
  limit runs the 09:20 cases only, and then all sizes are compared on the 09:20 cases. Results are reported for
  every size, good or bad.
- Which size goes live (decided now): the lowest Brier on the past days among the sizes whose one-hour live batch
  (17 shares) takes at most 25 minutes on GitHub's runner (timing from the probe, not from results); a size within
  0.002 of the best counts as tied and the smaller, faster one is taken. Paths for the live run: the most of 20, 30
  or 50 that keeps the batch within 25 minutes (more paths only make the chances finer; the model is unchanged).
- Change to the EXP-20 decision rule, by Utkarsh's request: the chosen size goes live as EXP-20b WHATEVER the
  past-days verdict, as a measurement shown with its record, never as advice. If EXP-20 says "no edge", the page says
  so beside the live record.
- EXP-20b (forward test, frozen): from the first trading day after its settings are committed to
  forward-kronos/settings.json, for 20 trading days. Same shares, run times (09:20 and each hour to 14:20), 15:15
  target, "price now" rule and grading as EXP-18; 240 context bars. Code: tools/kronoslive.py (cases, seal, grade,
  learn), research/kronos/run_kronos.py --full, research/kronos/modal_app.py (Modal's scheduler, in parallel with
  GitHub's live.yml; it never touches forward/ or LEARNING.md). Sealed files forward-kronos/<date>/<HHMM>.json with sha256.
- Scores: Brier against the coin and against EXP-18's history and same-morning models on the SAME rows (EXP-18's
  forecast of the same share in the same hour); pass rule unchanged (t >= 2.0 over days and a gain in both halves);
  share of 15:15 prices inside the 50% and 90% ranges (Kronos and EXP-18 on the same rows); calibration buckets;
  by hour; the first-run Rs 5,000 paper buys where Kronos said >= 55% up. Also shown, not scored: the fan of paths
  for the rest of the day and the likely day high/low.
- Fine-tuning Kronos on NSE history is NOT part of this; it would be a new experiment (EXP-21) registered first, with
  training data ending before its test days.
- Display: site/kronos.html (tools/kronospage.py, inline SVG charts, no scripts) on the Cloudflare page, linked from
  the home page. Nothing here places, sizes or changes an order or a rule.
- Compute note (2026-11-07 14:20 IST, timing only, no result seen): GitHub's CPU runner needed more than 12 minutes
  for ONE Kronos-mini batch (240 rows x 71 steps), so the timing probe was cancelled and every Kronos run moved to
  Modal (T4 GPU, Utkarsh's account, $30 free credit a month, spend limit set by him). T4 timing per past-days batch
  (240 rows): mini ~8-17 s, small ~37-77 s, base ~320 s for a 09:20 batch. Base is run as two jobs (09:20 cases and
  12:20 cases) so each fits Modal's 6-hour limit; all 960 cases are still run for every size.

## EXP-20 result, three sizes (run 2026-11-07 on Modal T4; code at registration 025d332; graded 17:55 IST)
960 forecasts per size, 40 sessions 2026-09-04..2026-11-03, 12 shares, 09:20 and 12:20; 45.4% of 15:15 prices ended
above. Coin 0.2500; EXP-18 history 0.2562 (t -1.12).
| Size | Brier | t vs coin | Inside 50% / 90% | Paper buys where it said >= 55% up |
|---|---|---|---|---|
| Kronos-mini | 0.3034 | -5.51 | 30.8% / 60.1% | 43 of 147 made money, net Rs -2,625.65 |
| Kronos-small | 0.3565 | -6.27 | 20.0% / 44.5% | 58 of 163, net Rs -1,770.09 |
| Kronos-base | 0.3477 | -5.89 | 23.4% / 49.5% | 52 of 153, net Rs -2,047.62 |
Verdict: every size is reliably WORSE than the coin; no direction skill (mini AUC 0.507, calls right 51.3%). The
paths are off-centre, not just narrow: mini's 90% range is ~1.27% of the price wide (median actual move to 15:15
0.44%), but its middle path leans down by about -0.14% on average against an actual average of -0.04%.
By the registered rule Kronos-mini goes live (EXP-20b, forward-kronos/settings.json: 50 paths), shown with this
record. Proposed next (not registered yet): EXP-21, fine-tune Kronos on NSE 5-minute history ending before its test
days, and/or sample without top-p truncation, tested on new days against the coin.

## EXP-22 Today's movers: a watch list that changes with the market  [registered 2026-11-10, before any result]
- Question (Utkarsh, 2026-11-10: "why do I see same stocks everyday ... model should analyse the market then decide
  which stocks to watch for in that specific day"): the EXP-18 panel is 12 fixed shares by design, and the Under list
  ranks on slow features (12-month momentum, low volatility), so it barely changes (SBC on all 11 days so far). Can a
  list built fresh each morning find the shares that will actually MOVE most that day, and is there any direction
  edge in it after charges? (EXP-21 stays reserved for the Kronos fine-tune.)
- Code: tools/movers.py at the commit of this registration. Data: the NSE bhavcopy panel (ndt/history.py, adjusted),
  2010-01-01 to the latest stored day. Standard library, Mac only, free.
- Universe, refreshed at each month's first session from earlier days only: series EQ, not an ETF, raw close >= Rs 50,
  the 200 highest by median traded value over the previous 126 sessions.
- Score before the open (yesterday's data only), each ranked across the universe, then averaged: usual daily range
  (mean (high-low)/close, 20 sessions), relative volume (yesterday's traded value / median of the 20 before),
  range expansion (yesterday's range / mean of the 20 before). List A = top 10. List B (known at 09:15) adds the
  rank of the opening gap size (|open / previous close - 1| / usual range). Days with a gap above 20% are dropped
  for that share (missed corporate action).
- Outcomes that day: range (high-low)/open, |close/open - 1|, and close/open - 1. Compared, per day: List A, List B,
  the whole universe, and the 10 fixed EXP-18 panel shares.
- Pass rules (fixed; no variant is chosen after the result). Days split in two halves by count.
  "Finds the movers": the list's mean range is at least 1.25x the universe's in BOTH halves, and the daily
  difference has t >= 2. "Direction edge": buying every share on the list at the open and selling at the close makes
  money after Upstox intraday charges on Rs 5,000 (ndt/costs, no slippage) with t >= 2 over days AND a gain in both
  halves; also reported for List B's gap-up shares only and gap-down shares only. Expected from EXP-2, EXP-5..9 and
  the ORB backtest: movers yes, direction no.
- Decision: if "finds the movers" passes, the list is shown each day as "likely to move most today (size, not
  direction)", with this record, beside the frozen EXP-18 panel, which is unchanged. It is shown as a buy list only if
  "direction edge" passes. Nothing places, sizes or changes an order or a rule.

## EXP-22 result (run 2026-11-10, code at registration commit 338c122; 4,175 days 2010-01-04..2026-10-30, split 2018-05-29)
Usual day's range (high-low over the open): the 200 most traded shares 3.36%, the 10 fixed EXP-18 panel shares 2.33%.
| List | Range that day | vs universe (halves) | t | New names a day | Buy all 10 at open, sell at close, after charges |
|---|---|---|---|---|---|
| A (before the open) | 5.23% | 1.56x (1.52x / 1.59x) | 102 | 7.0 of 10 | -0.511% a day (halves -0.533% / -0.488%; t -17.9; up on 37% of days) |
| B (with the opening gap) | 5.07% | 1.51x (1.48x / 1.54x) | 96 | 7.8 of 10 | -0.513% a day (t -18.1; up on 37% of days) |
List B's gap-up shares only: -0.825% a day (t -25.7). Gap-down shares only: +0.147% (t 2.7) but +0.425% in the first
half and -0.138% in the second -> fails the both-halves rule. Charges 0.27% a round trip on Rs 5,000; the universe's
own open-to-close move averaged -0.13% before charges.
Verdict as registered: "finds the movers" PASSES for both lists; "direction edge" FAILS for every variant. Plain
reading: the list reliably finds the shares that will move about one and a half times as much as the rest, and it
changes about 7 names in 10 every day, but buying them at the open loses money (busy shares tend to open high and
fade). List A is shown each day as "likely to move most (size, not direction)", never as a buy list:
cloud/movers/today.json (evening job), the phone page and the Telegram messages. EXP-18's panel is unchanged.

## EXP-22b Live forecasts for the day's movers (forward test)  [registered 2026-11-10, before any such forecast]
- Question (Utkarsh, 2026-11-10: "it should be dynamic ... the stock that would be performing good on that specific
  day"): EXP-18 forecasts the same 12 shares every day. Do the same forecasts, made for a list that changes daily
  (EXP-22 List A: the ten shares likely to move most), beat the coin, and do their Rs 5,000 paper buys make money?
- Code: tools/moverslive.py at the commit of this registration. It calls the EXP-18 functions in tools/live.py
  unchanged (the same three models, ranges, 15:15 target, "price now" rule, profit check, sealing and grading) with
  the shares of cloud/movers/today.json (group "movers") and writes to forward-movers/<date>/. EXP-18's files,
  shares, scores and LEARNING.md are not touched.
- When: every run of the live workflow on a regular session (09:20 and each hour to 14:20 IST), one sealed file an
  hour; graded after 15:20. From the first trading day after this commit, for 20 graded trading days.
- Scores: as EXP-18 (Brier against the coin per day, t over days, both halves; share of 15:15 prices inside the 50%
  and 90% ranges; first-run paper buys after charges). Pass rule unchanged: t >= 2.0 over days AND a gain in both
  halves. Also reported: the three shares with the best profit odds in each day's first run, and what they made.
- Expected (EXP-22 past days, EXP-2): these shares move more, direction no better than a coin, paper buys lose
  after charges. Decision: measurement only, shown with its record on the page and in the Telegram messages, never
  as tips. Nothing places, sizes or changes an order or a rule.

# Registrations, round 5 (2026-11-16, before any result; Utkarsh approved P1 and P2 from PROPOSALS.md round 3, and
# asked for a reward/punish capital league between the models and daily Telegram updates with full analysis)

## EXP-23 Profit league: paper capital scoreboard between the models, reward/punish  [registered 2026-11-16, before any result]
- Question (Utkarsh, 2026-11-16: "have a comparison between both models and reward which then makes better profit,
  punishment should be harsh enough so it does not make mistakes"): a NEW measurement layer on top of the already
  sealed, already frozen EXP-18 and EXP-20b forecasts, never changing them. It tracks what each model's own calls
  would have done to a paper account, and ranks the models by that. It is not a new forecasting model and places no
  order; "harsh punishment" is an asymmetric scorekeeping weight, not a bigger real loss.
- Universe: EXP-18 rows (forward/, coin + history + same_morning, all 15 graded days so far) scored on their own;
  EXP-20b rows (forward-kronos/, all four models on the same rows, 5 graded days) scored separately, because only
  there are all four models compared on identical forecasts (price, symbol, hour). The two views are never mixed.
- A model "takes" a forecast when it says p >= 0.55 (EXP-18's own CALL threshold); the trade is the EXISTING
  Rs 5,000 whole-share paper buy at the forecast price, sold at 15:15, after Upstox charges (net_pnl, already
  computed and sealed in every graded row) -- no new price data, no re-pricing. Every forecast is used (not just
  the day's first run), matching the "over every forecast" profit table already in LEARNING.md.
- Capital: each model starts a separate paper account at Rs 25,000 (Utkarsh's budget). A day's taken trades are
  summed and applied once: capital += sum(net) if the sum is >= 0, else capital += PUNISH * sum(net), PUNISH = 2.25
  (Kahneman-Tversky's loss-aversion coefficient from prospect theory, Econometrica 1979 -- a published number, not
  one fit to these 15/5 days, so it is not data-snooping). A model that runs out of paper capital stops taking new
  trades for the rest of its account's history (shown, not hidden).
- Display: a Hedge-style weight too, w_model = exp(eta * cumulative scored return), eta chosen so day-1 weights
  are near-equal and the spread stays readable at today's sample size (eta = 1 / (3 * Rs 25,000); shown only as "if
  you split one account between the models today, this is the split their own record would suggest" -- a
  measurement, never executed, never advice, and resets to equal weights at every new review point.
- Code: tools/league.py (coin/history/same_morning + coin/history/same_morning/kronos tables, capital curve, Hedge
  weights), reading only committed grade.json files, writing research/league/result.json + a short markdown report.
  Review: shown from the first day it has data, re-shown every EXP-18/EXP-20b close; no pass/fail bar of its own
  (it inherits whichever underlying model it is scoring). If every model's capital ends the review below Rs 25,000,
  the honest report is "neither model makes money here", not a forced pick.
- What this cannot do, said once and then not repeated: EXP-2, EXP-18 (0.257 vs coin's 0.250) and EXP-20 (every
  Kronos size worse than the coin, AUC ~0.50-0.60) all found no 15-60 minute direction skill. A reward/punish
  scorekeeper can only rank two models fairly and stop paper capital following the worse one faster; it cannot
  create edge that is not there. Said in LEARNING.md/KRONOS.md/Telegram every time this table is shown.

## P1 (round-2 R1 + R2, PROPOSALS.md round 3) Upstox 5-minute history re-test of the EXP-18 models  [registered 2026-11-16]
- Upstox 5-minute candles for the 12 EXP-18 shares (NIFTYBEES, BANKBEES, RELIANCE, HDFCBANK, ICICIBANK, INFY, TCS,
  SBIN, ITC, LT, BHARTIARTL, SUNPHARMA), 2022-01-01 to the day before this registration (Utkarsh's Analytics
  Token, already in secrets/upstox.json; free, read-only, no trading scope). Re-run EXP-18's exact rule (history,
  same_morning, coin) on every regular session and hourly run -> ~1,200 sessions instead of 60.
- Pre-declared variants, same data, fixed BEFORE any result is seen: (a) look-back 60 (current) / 120 / 250
  sessions; (b) a volatility-scaled range (yesterday's, last 5 and last 22 sessions' realised slot-to-15:15 move,
  HAR-style, widened by the small-sample factor 0.9*(n-1)/(n+1) found in the 2026-11-16 code review) in place of
  the raw sample quantile; (c) each probability shrunk toward 50% by one fixed factor (1/2) as a check only (EXP-20
  showed shrinking cannot help a model with no ranking skill, so this is expected to do nothing here either).
- Pick: 2022-01-01..2024-12-31 (development), confirm on 2025-01-01..2026-10-23 (held out), same scores and pass
  rule as EXP-18 (t >= 2.0, gain in both halves of the CONFIRM window only). Code: tools/p1history.py. This result
  never changes EXP-18 itself; a variant that passes is proposed as a NEW forward test, registered first.

## P2 (round-2 R3, PROPOSALS.md round 3) Kronos re-test on clean post-release sessions  [registered 2026-11-16, before any result]
- Kronos-mini on every regular session from 2025-08-25 (one month after the 2025-08 release cited in EXPERIMENTS.md
  EXP-20) to the day before this registration, Yahoo 5-minute bars (same source as EXP-20/EXP-18), 09:20 and 12:20
  runs, the EXP-18 panel + market shares, 20 paths (matching EXP-20) -> about 310 sessions instead of 40.
- Small fixed grid, decided now, not after any result: top_p 0.9 (EXP-20's setting) vs 1.0 (no nucleus truncation);
  context 240 bars (EXP-20b's live setting) vs 480 bars; the 09:15 bar's volume filled from the prior day's 09:15
  bar vs left at 0 (current code). 2x2x2 = 8 runs. Pick the lowest-Brier cell on the first half of the 310 sessions,
  confirm on the second half, same pass rule as EXP-20 (t >= 2.0, positive gain in both halves vs the coin).
- Cost control (Utkarsh approved "under $2"): a --probe run on one cell first; if 8 full cells would exceed $2 on
  Modal's T4 pricing from the probe's timing, the grid drops to the single most-promising cell by the probe
  (context 240, top_p 0.9, as EXP-20) run alone, reported as a partial result, not silently expanded later.
- Code: research/kronos/run_kronos.py (unchanged, --top-p and a --fill-open-volume flag added, both off by default
  so EXP-20/EXP-20b's own runs are bit-for-bit unchanged), tools/p2kronos.py (cases + grade). This result never
  changes EXP-20b itself; a cell that passes is proposed as a NEW forward test, registered first.

## Amendments, before any result of EXP-23 or P1 was re-looked-at (2026-11-16, Utkarsh: rounds, and does 09:20 have
## too much open-minute noise)
- EXP-23 amendment -- ROUNDS: the league now runs in rounds instead of one continuous score. A round = the next 4
  newly graded trading days (5 rounds inside the existing 20-day review, matching EXP-18/EXP-20b's own review
  point; a 6th, shorter round covers any extra days before the review). Each model's capital and Hedge weight
  RESET to the round's start values (Rs 25,000, equal weights) at every round boundary; a round's winner is
  whichever model ends that round with the higher capital (coin included, so "nobody beat doing nothing" is a
  valid round result and is reported as such). A running tally of rounds won is kept across rounds. What a harsh
  punishment can and cannot do, said plainly because Utkarsh asked for it in human terms ("create trauma", "work
  more diligently"): history, same_morning and Kronos are fixed formulas with NO parameter that a reward or
  punishment can change -- they give the identical forecast tomorrow whatever happened today (that is also the
  freeze rule in [[no-auto-rule-changes]]: Utkarsh does not want them silently re-tuning on their own results).
  What the harsh punishment actually changes is this league's bookkeeping: a model that loses badly in a round
  starts the next round with its capital and Hedge weight already reset to equal, so it carries no debt forward,
  but a model that is BENCHED (hits Rs 0 and stops trading, see EXP-23's main entry) inside a round is shown as
  benched for the rest of that round, not quietly revived. Real improvement comes only from P1/P2 (a variant that
  passes becomes a new forward test) or from EXP-18/EXP-20b's own 20-day review -- never from this league.
- P1 amendment -- OPEN-MINUTE NOISE: Utkarsh noticed 09:20 (5 minutes after the open) may be noisier than later.
  Added as a fourth pre-declared P1 variant, same Upstox data, same pick-on-dev/confirm-on-held-out split: the
  day's FIRST run at 09:20 (current), 09:30, 09:40 and 09:50, each scored on its own forecasts only (Brier,
  coverage, and the realised move's size at that minute vs at 09:20, to see directly whether the early minutes
  are noisier). The later hourly runs (10:00-15:00) are unchanged in every arm. A time that passes becomes a new
  forward test proposed next to EXP-18, never a silent change to EXP-18's own 09:20 run.

## EXP-24 The adaptive layer: a recipe frozen once, whose numbers re-learn every evening  [registered 2026-11-16, before any result]
- Question (Utkarsh, 2026-11-16: "keeps on improving day by day and we don't have to implement new coding changes"):
  does a forecast whose trust in each model, range widths and buy bar update every evening by FIXED rules stay
  honest on its ranges, never fall far behind the coin, and avoid the losing paper buys, on NEW days? The recipe
  below is frozen at this commit; only its numbers move, by these rules. A new rule is a new experiment.
- Members (chance the 15:15 price ends above the price now): coin 0.5; hist250 = EXP-18's history rule with a
  250-session look-back (P1: honest ranges, coin-level score); morn250 = the same-morning rule, 250 sessions;
  kronos = EXP-20b's own sealed chance for the same share and hour (absent when that file is missing: the
  others' weights are used pro rata, a missing member is never treated as 0.5). Past sessions come from
  cloud/intraday/ (Upstox to 2026-11-13, Yahoo after) and Yahoo's 60 days for shares with no archive (flagged
  short_history). Same shares as EXP-18 that hour.
- Trust: Hedge with a fixed share. Each evening, for each member present that day, loss = its mean Brier over the
  day's forecasts; w *= exp(-ETA * loss); normalise; then w = (1 - 0.02) * w + 0.02 / N. Combined p = sum(w * p)
  over present members / sum(w).
- Ranges: base = the 5/25/50/75/95% points of the 250 past log moves (slot to 15:15). Width multipliers M90 and
  M50, per group (market, panel, under), start 1.0: lo = med + M * (q_lo - med), hi = med + M * (q_hi - med).
  Each evening, per group with at least 5 forecasts that day: M *= exp(G * (miss - target)), target 0.10 for the
  90% range and 0.50 for the 50% range, miss = share of that day's 15:15 prices outside the range used, M clipped
  to [0.5, 3.0] (the multiplier form of adaptive conformal inference, Gibbs and Candes 2021).
- Buy bar: p_profit = share of the 250 past moves that clear Upstox intraday charges for whole shares of about
  Rs 5,000 (ndt.costs); p_profit_adj = clip(p_profit + (combined p - hist250 p), 0, 1). Each evening, over the
  last 60 graded days of THIS layer's own first-run forecasts, the bar TH is the lowest c in {0.50, 0.55, 0.60,
  0.65, 0.70} with at least 30 forecasts at or above c, positive net rupees after charges and t >= 1.0 over days;
  if none, TH = None and the call is NO BUY for every share. A forecast at or above TH says "buy", else "no buy".
- Settings picked on the retro test (Upstox/Yahoo archive 2022-01..2026-11-16, 12 EXP-18 shares, run times 09:20
  to 14:20, no Kronos member): ETA from {5, 20, 50, 100, 200} by lowest combined Brier on dev (<= 2024-12-31);
  G from {0.05, 0.1, 0.2} by smallest mean |coverage - target| on dev; both reported on confirm (2025-01-01 on).
  (The plan's first grid {1, 2, 5, 10} was replaced before any result: daily Brier gaps are about 0.005, so those
  values could not move a weight in 20 days. Both grids are bigger than the data can separate; dev picks.)
  The state the retro run ends in (weights, M, bar, last 60 days' ledger) seeds forward-adaptive/state.json.
- Forward test: from the first trading day after state.json is committed, 20 trading days, own folder
  forward-adaptive/, sealed like EXP-18. Pass marks: (1) 90% range holds 85-95% and 50% range 40-60%; (2) combined
  Brier not worse than the coin by more than 0.002; "beats the coin" needs t >= 2.0 and a gain in both halves, as
  everywhere; (3) the "buy" calls' net rupees after charges, with their count, beside the "no buy" ones.
  Nothing here is a trading rule; EXP-18, EXP-20b and EXP-22b are untouched. Implementation: IMPLEMENTATION_PLAN.md WP3.

## EXP-24 amendment: the Kronos member  [2026-11-16, before the retro run was re-read and before any forward forecast; no EXP-24 result exists yet]
- Start trust: the retro test has no Kronos member, so the forward state starts with Kronos at 25% (an equal share for
  a fourth member) and the three retro-learned weights scaled by 0.75. Fixed now; never set from forward-kronos grades.
- Kronos counts as PRESENT for a forecast only when its sealed file for that hour exists, passes its sha256 check, and
  its `slot` for that share equals the adaptive forecast's own slot (its chance refers to its own price now);
  otherwise it is absent and the others' weights are shared out pro rata. The adaptive layer runs as its own
  workflow step (`python3 tools/adaptive.py run`, after EXP-18's and the movers' steps, its own commit) and pulls
  first, because Kronos seals on Modal a minute or two after EXP-18. ADAPTIVE.md reports how often Kronos was present.

## P1b The EXP-18 rule on every hourly run, and a movement-size range  [registered 2026-11-16, before any result]
- Data: cloud/intraday/ (Upstox to 2026-11-13, Yahoo after), the 12 EXP-18 shares, run times 09:20, 10:20, 11:20,
  12:20, 13:20, 14:20; dev <= 2024-12-31, confirm after. Walk-forward only (earlier sessions feed a forecast).
- (a) EXP-18's history and same-morning rules with look-back 60 / 120 / 250, scored per run time and pooled (P1
  covered 09:20 only). Same pass rule as P1: t >= 2.0 over confirm days and a gain in both halves of them.
- (b) A HAR-style range: for share i, session d, slot k: a = |ln(15:15 price / price at slot k)|; features known
  before d: a1 (previous session), a5 (mean of the previous 5), a22 (mean of the previous 22; at least a1 present,
  means over the sessions that have a value). One least-squares fit per run time, pooled over shares, on dev only:
  a = b0 + b1*a1 + b5*a5 + b22*a22; the prediction is clipped to [0.25*a22, 4*a22]. Range: the look-back-250 past log
  moves rescaled around their median by s = predicted a / the window's mean |move|; the 5/25/75/95% points of the
  rescaled moves are the range. Scored on confirm against the plain look-back-250 range by mean pinball loss at those
  four levels (log units) and by coverage. "Better" = lower pinball loss with t >= 2.0 over confirm days and in both
  halves, AND coverage inside 85-95% (90% range) and 40-60% (50% range). Otherwise the plain 250-day range stays.
- Measurement only; changes nothing live. A winner may be proposed as an amendment to EXP-24 for NEW days, registered first.

## EXP-25 Monthly ranking, forward paper cohorts  [registered 2026-11-16, before any cohort exists]
- Question: does EXP-13's M2 composite ranking (the only result here that held on unseen years: held-out rank-IC t 3.0)
  keep ranking shares on NEW months? Forward, paper, delivery, monthly. It never touches intraday work or any order.
- Rule, frozen: at each month-end close from 30 Nov 2026, the top 10 of the EXP-13 candidate model (M2, as chosen on
  development in data/lab/rank-dev.json, same universe and features as EXP-13) are recorded and sealed
  (forward-rank/<month-end>.json, sha256) BEFORE the next session. The cohort is bought at the next session's open and
  valued at the next month-end close (adjusted prices), equal weight, Rs 2,00,000 paper capital (EXP-13's size: at
  Rs 25,000 the flat Rs 20 brokerage alone would cost about 1.6% a round trip per name), Upstox delivery charges
  (ndt/costs.delivery_order), no slippage. The same Rs 2,00,000 in NIFTYBEES over the same dates is the comparison.
- Scores (tools/rankpaper.py mark): per cohort net return and excess over NIFTYBEES; after >= 12 cohorts the mean
  monthly excess with its t and the share of cohorts that beat NIFTYBEES. Review at 12 cohorts (about December 2027).
  Before then the table is shown with its size and no verdict. Expectation from EXP-13 after the research haircut:
  about the index return plus 1-3 points a year, with falls worse than -31%; a negative result is reported plainly.
- Run on the Mac after `python3 tools/history.py sync` (the cloud cache has no panel): `rankpaper.py record` on the
  first trading day after a month end, `rankpaper.py mark` any time.
