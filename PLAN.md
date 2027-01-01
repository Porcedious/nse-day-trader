# EXP-25: the paper plan (units per share, sized by confidence)

Code: `ndt/sizing.py` (rule), `tools/plan.py` (seal and grade), `tools/telegram.py` (plain-language messages), `tests/test_sizing.py`.
Reads sealed EXP-24 files only; writes only `forward-plan/`. Paper money (Rs 25,000 start); nothing places an order. Not advice.

## How units are chosen
1. Money at work today = account x (10% + 90% x trust in real models), capped at 50%. Trust in real models = 1 - coin-flip weight, so while the layer mostly trusts the coin (about 80%), about a quarter of the account is used.
2. Candidates: shares the adaptive layer says BUY; if none, the best 5 by chance of profit after charges, but only if that chance is 40% or more (else NO TRADE).
3. Each candidate's share of the money is proportional to (chance - 30%): higher chance, more units. One share never takes more than 20% of the account. Whole shares only; orders under Rs 1,000 are dropped. Sell at 15:15.

## What the data says (2026-12-10 review of 15 to 20 graded days)
- The learning is working as designed: the layer learned that no model beats a coin flip, so it trusts the coin (79-83%) and says NO BUY. Its Brier is 0.2505 against the coin's 0.2500. Retro test on 1,139 older days agrees (gain -0.0001 and +0.0003, t under 1).
- Kronos claims about 4x more confidence than it earns (best shrink factor 0.24). Even after shrinking, walk-forward gain vs the coin is -0.0008 (t -0.4). Top-quartile minus bottom-quartile Kronos picks: +Rs 3 a trade, t 0.19. That is noise.
- Charges are about Rs 13 on a Rs 5,000 round trip (0.26%), while the average gross move is +Rs 3. "27 paper buys" in the old message was the buy-everything benchmark (avg -Rs 9.5 a trade), not the model's choices.
- Replay of this sizing rule over the 15 adaptive days: 61 test trades, 26 won, Rs 25,000 -> Rs 24,670 (-Rs 330, about -Rs 22 a day), versus about -Rs 1,500 a day for buying all 27.
  The rule limits losses and gives trade-level feedback; it does not create an edge.

## Next options (nothing below is built yet)
1. New information, not new weights: add inputs the models do not see (gap at the open vs Nifty, volume surprise, delivery %, results/news day flags, sector move) and test each with the same walk-forward rule.
2. Predict the move, not just the direction: expected move must beat about 0.3% of charges; combine the EXP-22 big-movers list (which has size skill) with direction signals.
3. Rank, do not call: score shares against NIFTYBEES (relative return) to remove the day's market noise (17% of outcomes).
4. Longer holding (next day to 3 days): charges stay about the same while moves grow.
5. Lower cost: bigger orders (brokerage caps at Rs 20), fewer trades, only high-volatility shares.
6. More data before judging: 15 days is too few; use the 1,139-day archive for every new idea first.

## EXP-26 — does any new input beat the charges? (research/features, 12 shares × 1,212 days)

Price-based inputs (gap, first 5-min bar, yesterday's return, 5-day return, range) at 09:20→15:15: none "linked"
(same sign in dev and held-out, held |t| ≥ 2). At 10:15→15:15 only yesterday's return flagged (held IC −0.040, t −2.5,
dev only −0.007; gap far below the 0.26% charges), 1 hit in 11 tests, so treated as chance. Market first-30-min →
last-30-min momentum (NIFTYBEES): dev t −0.17, held t −0.36, nothing. Conclusion: cheap price inputs do not pay for
the charges.

## EXP-26b — per-share news (collecting; nothing claimed yet)

`tools/stocknews.py collect` runs each morning in `live.yml` (before the Telegram step, `continue-on-error`) and saves
pre-09:15 headlines per share to `cloud/stocknews/<day>.json` (tone, kind: results/analyst/deal/regulatory/risk…).
Past headlines cannot be fetched by date, so this record is the only way to test news. `python3 tools/stocknews.py test`
reports good/bad/no-news groups; no claim until 60 good-news and 60 bad-news share-days, then "linked" needs the same
sign in both halves and |t| ≥ 2. Market-level news (EXP-19/19b) already says how big a day may be, not which way.

## EXP-25b — fewer trades (idea 3) and Kronos shrink (idea 4)

Fewer trades: `max_picks` 5 → 3 and `probe_floor` 0.40 → 0.45 (every trade costs about Rs 13 for sure). Replay over the
15 graded days: old rule 69 trades, Rs 25,000 → 24,699; new rule 26 trades, → 24,843. A 15-day difference is inside
noise; the reason for the change is the certain cost, not that the replay "proved" it. Floors of 0.50+ never trade.
Kronos shrink: not needed in the plan. The adaptive layer already gives Kronos about 1% trust (it is the least calibrated
model), which is a stronger shrink than the 0.24 factor found in the calibration test. Kronos' own p stays as sealed.

## EXP-25c — the agent's mistakes, fixed (18 Dec 2026)

Found from the 15-17 Dec messages: the plan bought shares whose own price guess was flat or DOWN (1 of 5 won), kept picking
the same few thin PSU shares, and counted fills at the screen price. Changes (all in `ndt/sizing.py` + `tools/plan.py`):
- Buy rule: guess above today's price by more than 0.3% (`min_edge`; charges are about 0.26%) AND chance >= 45%. Otherwise
  Rs 0 invested and the message says "NO TRADE TODAY" with the closest share. Guess and chance must now agree.
- No repeats: a share picked 2 days in a row is skipped unless chance >= 55% and guess >= 0.6% above the price.
- Liquidity: median daily traded value >= Rs 5 crore (from cloud/under100/today.json; the funnel's own floor is Rs 2 cr).
- Slippage: paper fills 0.07% worse on each side (`slippage_pct`), applied from 18 Dec; earlier days keep their numbers.
- Random control: 3 dice-picked shares, same money each, sealed in plan.json ("control") and graded each evening. The model
  has to beat these to claim any skill. Direction hit rate (guess up/down vs the actual move) is counted over every graded day.
- Daily-loss guard: `max_daily_loss_inr` from config.json (1500) now scales the plan so a -3% day on every pick costs at most that.
- Weekly Telegram summary (Friday evening, or `python3 tools/telegram.py weekly`): week and total profit, win rate, model vs
  dice, direction hit rate, verdict ("too early" until about 20 days).
- `test_headlines_archive` fixed: it used a hard-coded date but the code looks 26 hours back from the real clock.

Result of the replay (`python3 tools/plan.py whatif`): ZERO trades on all 19 graded days. Over 344 forecasts the model's
price guess was never more than +0.23% above the price (p95 +0.04%), so "guess beats charges" never happens; of the 37
forecasts with chance >= 45% only 2 had a guess above the price at all. Direction hit rate is 49% (167/344), a coin flip.
So the median is practically "price stays put" and the chance comes from a different part of the model. The honest reading:
the model has no tradeable edge today. The plan will say NO TRADE until that changes; the not-bought picks and the dice
picks are still graded every night, so the evidence keeps building. To trade anyway for learning, set
`"plan": {"min_edge": 0.0}` in config.json (that restores flat-guess trades; expect it to lose about the charges).

## EXP-25d — practice (learning) mode, 1 Jan 2027

After 9 no-trade days in a row the owner asked for trades to watch. `min_edge` is now -0.004: buy when chance >= 45% and the
guess is not more than 0.4% below the price (strict profit rule = 0.003, set `"plan": {"min_edge": 0.003}` to restore it).
Replay over the 32 graded days (Nov 17 - Jan 1, with slippage): strict 0 trades, Rs 25,000; practice mode 28 trades, 11 wins,
Rs 24,855 (22 of 32 days traded); chance-only 37 trades, Rs 24,805. Expected cost of practice mode is about the charges.
Trades do not teach the model (it learns from all ~17 graded forecasts a day either way); they give results to watch.
Live evidence so far: shares with chance >= 45% averaged +0.43% vs -0.40% for the rest (n 46 vs 113, 95% range -0.03% to +1.7%),
driven by 4 shares; the price guess carries no information (direction hit 49%).

## EXP-28 - morning-to-close replay on ~1,000 shares x 7 years (research/opendaily, 1 Jan 2027)

Daily archive, open -> close, liquid shares (avg traded value >= Rs 5 cr, price >= Rs 50), dev <= 2024-12-31, held later.
Gap (open vs yesterday's close) reverses with a huge, stable link (IC about -0.14 to -0.17, t -27 to -80, same sign in both
periods; small shares 209,709 share-days, big 1,178,164). But it is an opening-print effect: buying the gap-down fifth AT THE
OPEN earns +0.20% raw = -0.05% after the 0.26% charges, so it does not pay, and the bot buys at 09:20, not at the open.
At 09:20 on the bot's own live rows the sign is the OPPOSITE (small shares, n=117: corr +0.29, t +3.3; big shares n=310: -0.07,
t -1.3; 32 days, so not trusted). EXP-26 also found no gap link at 09:20 on the 12 large shares. Conclusion: no tradeable edge
found; the fix for "too little data" is more same-time (09:20) forecasts per day, not more past years.

## EXP-27 — hold 1–5 days instead of until 15:15 (research/multiday, same 12 shares × 1,212 days)

16 tests (4 signals × holds of 1/2/3/5 days). Most consistent finding: 20-day reversal (recent losers beat recent
winners), negative IC in dev AND held at every hold length, strongest at 5 days (held IC −0.075, t −4.2; that t is
inflated by overlapping windows). But it needs a short leg. Buying only the loser quartile (long-only, what a cash
account can do): edge over the average share +0.13% dev (t ≈ 0), +0.29% held (non-overlapping t 1.7), against a
delivery round trip that costs more than the 0.26% intraday one (hurdle used: 0.5%). Not enough, so nothing is
switched on. Worth re-checking as the archive grows; it is the only price-based pattern that kept its sign in both periods.
Not built, on purpose: a "big-move days only" filter (it predicts size, not direction, so it cannot create an edge) and
mid-cap shares (needs a new price archive).

## EXP-29: broad morning record (400 shares) + two price guesses

Why: 17 shares a day is too few forecasts to see a small edge (543 forecasts ~ 32 independent days). `tools/broad.py collect`
runs after the close (live.yml) and stores `cloud/broad/<day>.json` for the 400 most traded shares: open, previous close,
price at 09:20 / 09:35 / 09:40 / 09:45 / 10:20, price at 15:15. First run backfills ~60 days from Yahoo's 5-minute bars.
`tools/broad.py test` checks gap and first-minutes-move signals at 09:20 vs 09:35 vs 09:40 (the "start later, the open is noisy"
idea), split under/above Rs 150, with the same rule as before: same sign in both halves, |t| >= 2, and the buy-side picked on the
first half then measured net of 0.26% charges in the second half. Measurement only; no order, no sealed file touched.

Two price guesses: guess 1 = the share's own history (`median`); guess 2 = `guess_chance`, the price implied by the combined
models' chance. Both are stored in new sealed files; the weekly Telegram shows which is right more often and closer.

## EXP-30: cost-aware checks (after an outside review, 1 Jan 2027)

- 30a `research/ppcal/ppcal.py`: is `p_profit_adj` better than a plain base rate? 543 graded rows, 32 days, fit on the first half, scored on the second. Brier bot 0.2298 vs base rate 0.2296 (t -0.05); Platt scaling 0.2325. Calibration on average is fine (said 37% -> won 38%; said 43% -> won 37%) but it adds nothing over "about 41% of buys make money". Verdict: the chance number is not information yet.
- 30b `tools/broad.py test` now charges 0.26% + 0.07% slippage per side (0.40%), the same fills as the paper plan, and reports the best-3 basket net of cost and its t against a random 3 (the day's average).
- Not done / judged low value: predicting net return as a new target (no new inputs, so no new signal), Nifty-relative gap (cross-sectional ranking already removes the market move), speed-ups (the bot is network-bound).

### EXP-30b first real result (59 days, 2026-10-07 .. 2027-01-01, 400 shares, cost 0.40%)
- Under Rs 150 (~30 shares a day): nothing linked at any time (|t| <= 0.7). Every buy-side basket loses about the cost or more. Too few shares a day to say much.
- Above Rs 150 (~360 a day): the gap reversal is LINKED at 09:20, 09:35, 09:40, 09:45 (IC -0.03 to -0.04, t -2.6 to -3.6, same sign in both halves). It fades with time: best-3 basket net +0.37% at 09:20 (vs random t +1.7), +0.12% at 09:35, +0.04% at 09:40, -0.04% at 09:45. The whole fifth loses 0.43-0.46% net at every time. Not tradable yet: the basket t stays below 2, and 59 days is one market regime (30 Dec alone was -1.8%).
- Momentum after the open (09:20 -> 09:35/40/45) shows no link. Waiting 15-20 minutes removes the gap effect rather than sharpening it.
- Kept for follow-up: re-run as days accumulate; the next check is at ~100 days.

### EXP-30c corrections after a second outside review (1 Jan 2027)
- Confirmed: 2026-12-23 BOSCHLTD shows a -75.3% "gap" (split/bonus), RATNAVEER and CYIENTDLM sit at the 20% circuit. `tools/broad.py` now drops share-days with |gap| > 15%.
- Confirmed: `linked` used the t over all days; the standard is the HELD-OUT half. Fixed (`t_held_out`); `t_all` still printed.
- Re-graded result (59 days): only "above Rs 150, gap, 09:20" stays LINKED (held-out t -2.7, same sign both halves). Every later time fails the held-out t (-1.8 to -1.9). Its buy-lowest-fifth basket still loses 0.45% net; the best-3 basket nets +0.26% at 09:20 (vs random t +1.6, below 2). No pass.
- Still open from that review: corporate-action table (proper prev close), equal-weight vs confidence sizing benchmark, volatility forecast (claimed MAE -2.4%, t 3.48 on 10 shares; not re-run here), per-bar volume recording for relative-volume tests.
