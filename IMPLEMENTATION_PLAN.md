# Implementation plan: the self-improving forecast pipeline

Written 2026-11-16 by the advisor session (Claude Code, Fable) for the coding session that follows. Utkarsh asked
for it on 2026-11-16: "note down everything you propose ... a whole detailed list of how to implement the complete
pipeline, so that the lower model can do the coding without making any mistakes ... navigate them as an advisor."

**How to use this file.** Do the work packages (WP) in order. Each one says what to build, the exact maths, the file
shapes, the tests, and what "done" means. Do not redesign. Where this file and the code disagree, read the code,
fix the smallest thing, and log it in HANDOFF.md section 8. Stop and call the advisor at every line marked
**ADVISOR CHECKPOINT**; do not skip one because the tests pass.

## STATUS (updated 2026-11-16 ~17:30 IST by the coding session)
Done: WP0 (P2 grading rule, tests; P2's single Modal cell is still running, ~18:45 IST), WP1 (cloud/intraday, 1,198
sessions x 12 shares, nightly append), WP2 (P1b run: nothing passes; HAR range does NOT beat the plain 250-day range
under the registered both-halves rule), WP3 (EXP-24 built, retro-tested, state seeded, forward test starts 2026-11-17),
WP4 (short Telegram, league view; the page card is NOT done), WP5 step 1 (headline archive from tonight), WP6 (EXP-25
registered, tools/rankpaper.py built; first cohort 30 Nov 2026). Deviations: ETA grid {5,20,50,100,200}; the adaptive step is
its own live.yml step (advisor), not inside cloud.py. Open: grade P2 when its file is complete (`python3 tools/p2kronos.py grade`),
the phone-page card, WP5 step 2 (results-day test, needs weeks of headlines), WP7 reviews (about 23 Nov and 4 Dec), Modal deploy
of the Kronos pin (after market hours, advisor checkpoint).

---

## 0. Rules that override everything below

1. **Never touch the frozen experiments.** `tools/live.py` (EXP-18), `tools/kronoslive.py` + `forward-kronos/settings.json`
   (EXP-20b), `tools/moverslive.py` (EXP-22b): no change to models, shares, thresholds, targets or scores. Their
   folders `forward/`, `forward-kronos/`, `forward-movers/` are written only by their own tools. New work goes in
   NEW files and NEW folders. Importing their functions read-only (`L.by_day`, `L.price_at`, `L.net_pnl` ...) is fine.
2. **Register before you run.** Every experiment gets its entry in EXPERIMENTS.md, committed and pushed, BEFORE any
   result of it is computed. The registration text for each WP is given below; copy it, fill the date, commit.
   An amendment is allowed only before any result of that experiment has been seen, and says so.
3. **Pick on dev, confirm on held-out.** Dev = sessions up to 2024-12-31. Confirm = 2025-01-01 onward. A free
   parameter is chosen on dev only. The pass rule everywhere: t >= 2.0 over days AND a positive gain in both halves
   of the confirm window. Never choose anything by looking at `forward*/` grades.
4. **Paper only.** Nothing here places, sizes or changes an order. Every report ends with the not-advice line.
5. **Conventions (HANDOFF.md 7.2).** Python 3.9+, standard library only (no numpy/pandas outside `research/kronos`).
   `import _boot` first. Errors are `NDTError("plain words")`. Naive IST datetimes from `ndt.clock`. Atomic writes
   with `ndt.util.write_json`. `data/` and `secrets/` are never committed. Tests are `unittest`, offline
   (`NDT_OFFLINE=1`), no network, no real clock.
6. **One commit per change, then push** (`git pull --rebase` first; the cloud commits every hour). Add one line to
   HANDOFF.md section 8 for every change and every result, good or bad. Results that fail are reported as plainly
   as results that pass.
7. **Telegram and the page only repeat committed numbers.** They never compute a new result.
8. **Performance trap (hit twice on 2026-11-16).** Never call `L.by_day(bars, cutoff)` or scan the whole bar list
   inside a per-session loop: a symbol has ~90,000 bars. Call `L.by_day(bars)` once per symbol; slice today's dict
   with `{s: b for s, b in day.items() if s <= k}`; use `bisect` on a sorted list of bar end-times for a context
   window; keep `sorted_days` and an index instead of re-sorting. See `tools/p1history.py build_rows`.
9. **Running long jobs.** A full test suite takes ~15 s alone and ~200 s while a backtest runs. Run backtests in the
   background and wait for them; do not poll in a tight loop.

---

## 1. Where things stand (2026-11-16 evening)

| Thing | State |
|---|---|
| EXP-18 older model | Frozen, day 15 of 20, review about 2026-11-23. 0.2572 vs coin 0.2500. |
| EXP-20b Kronos-mini live | Frozen, day 5 of 20, review about 2026-12-04. 0.2639. |
| EXP-23 profit league | Built (`tools/league.py`, `LEAGUE.md`, `research/league/result.json`), rounds of 4 days, runs in cloud close and evening jobs, shown in the evening Telegram. Every model is below its starting Rs 25,000. |
| P1 history re-test | Run (`tools/p1history.py`, `research/p1history/RESULT.md`). First run of the day only. Nothing passes. Look-back 250 gives honest ranges (49% / 89%) and a coin-level score (0.2496); the live 60-session rule is reliably worse than a coin (t -2.44). A first run at 09:30/09:40/09:50 is no better than 09:20. |
| P2 Kronos re-test | Tooling built (`tools/p2kronos.py`, `modal_app.py::p2`), 7,224 cases over 301 sessions in `data/p2kronos/`. A Modal probe was started; NO result yet. |
| Kronos weights pin | In `run_kronos.py` and `modal_app.py` (REVISIONS). Takes effect at the next `modal deploy`. Not deployed. |
| Upstox 5-minute cache | `data/upstox5m/<SYM>.json`, 12 shares, 2022-01-03..2026-11-13, rows `[iso, o, h, l, c, v]`. Mac only (needs the token). |

What the evidence says, so nobody builds toward the wrong goal: no model here has skill at calling direction for
the rest of the day. More history fixes the RANGES. So the pipeline's realistic gains are (a) honest ranges that
keep themselves honest, (b) a combined forecast that can never be much worse than its best member, and (c) saying
"no buy" on the many days when the odds do not cover the charges.

---

## WP0. Finish P2 and tidy what was built on 2026-11-16

**0.1 P2 Modal run.** Registered in EXPERIMENTS.md (round 5). Budget: under $2 in total, probe included.
1. Check whether the probe finished: `ls research/kronos/p2/`. If `topp0.9_ctx240.jsonl` holds only 2 batches it
   was the probe; delete that file (it is a timing file, not a result) and do not grade it.
2. Timing: the probe prints "N cases in S s". One batch = one (day, run) = 12 shares x 20 paths = 240 rows. The grid
   is 602 batches per cell (301 sessions x 2 runs), 4 cells. Estimated cost = 4 x 602 x (S / 2) / 3600 x $0.59
   (T4 per hour; check Modal's current price). The image build and model load are in S, so this over-estimates.
3. MEASURED 2026-11-16: the probe took 14 s for batch 1 (model load included) and 8 s for batch 2, so one cell is
   602 x ~8-14 s = about 80-140 min on a T4 (about $0.80-1.40). Four cells would be $3-5, over budget, so the
   registered fallback was applied: ONLY `topp0.9_ctx240` was started on 2026-11-16 ~16:50 IST (output
   `research/kronos/p2/topp0.9_ctx240.jsonl`, log in the scratchpad). The other three cells are NOT run; do not run
   them without Utkarsh's yes to more spend. Report P2 as a single-cell partial result. (Original wording follows.)
   If the estimate is under $1.60, run all four cells, one after the other, in the background:
   `cd research/kronos && ~/.ndt-modal/bin/modal run modal_app.py::p2 --cell topp0.9_ctx240` (then `topp0.9_ctx480`,
   `topp1.0_ctx240`, `topp1.0_ctx480`). If it is over, run ONLY `topp0.9_ctx240` and say so in the result
   (this fallback is in the registration).
4. `python3 tools/p2kronos.py grade` writes `research/kronos/p2/RESULT.md`.
5. **Known gap to fix BEFORE grading (registered rule, not yet in the code):** the registration says "pick the
   lowest-Brier cell on the first half of the sessions, confirm on the second half". `score_cell` currently scores
   the whole window. Change `grade()` so that: first half = the first 150 sessions by date, second half = the rest;
   the picked cell = lowest Kronos Brier on the first half; the verdict table shows, for every cell, first-half Brier
   and second-half Brier, t over the second-half days, and the gain in each half of the SECOND half. Pass = the
   picked cell has t >= 2.0 on the second half and a positive gain in both of its halves. Add a test with fake preds.
6. Commit `research/kronos/p2/` (preds are small: one line of 20 numbers per case), log in HANDOFF section 8.
7. `modal_app.py` changed (new function `kronos_p2`, pinned revisions). `modal run` uses an ephemeral app and does
   not change the deployed live app. Do NOT `modal deploy` during market hours. **ADVISOR CHECKPOINT** before any
   `modal deploy`: confirm the pinned revisions equal what the live image already holds (the first live run after
   a deploy prints "pinned revisions: ..." in the Modal log; the day's forecasts must still seal).

**0.2 Convention fixes (no behaviour change).** `tools/league.py`, `tools/p1history.py`, `tools/p2kronos.py` end
with `raise SystemExit(main())`; change to the project form `_boot.run(main)` (look at how `tools/movers.py` ends).
In `tools/p1history.py` the markdown writer has `%%` inside a plain string (prints "50%% / 90%%"); fix to `%`.
`tools/telegram.py`: move the `PLAIN` dict above its first use. Run the full suite. One commit.

**0.3 Docs.** Add EXP-23, P1 and P2 to SCHEDULES.md (what runs where) and to the plugin skill list only if a skill
already covers forecasts (`plugin/skills/nse-hourly`); run `python3 tools/build_plugin.py` if a skill file changed
(tests/test_plugin.py checks it).

---

## WP1. A long intraday history the cloud can read (needed by everything after it)

**Why.** GitHub's runners have no Upstox token and Yahoo gives 60 days. The 250-session look-back that fixed the
ranges in P1 therefore cannot run in the cloud today. Fix: a compact, committed archive of slot closes that the Mac
seeds once from Upstox and the cloud extends every evening from Yahoo.

**File.** `cloud/intraday/<SYMBOL>.json` (one per share), committed:
```json
{"symbol": "RELIANCE", "step_s": 300, "slots": 72, "source_note": "Upstox to 2026-11-13, Yahoo after",
 "days": {"2022-01-03": {"o": 1127.15, "c": [1135.3, 1136.0, null, ...72 values...]}, ...}}
```
`o` = the session's open (`L.open_of(day)`), `c[k]` = close of slot k (slot 0 = the 09:15 bar, slot 71 = the 15:10
bar), `null` where no bar. Regular sessions only (what `L.by_day` keeps). Prices rounded to 2 decimals. About
1,200 days x 72 numbers x 12 shares; expect roughly 5-6 MB of JSON in total. If one file exceeds 1 MB, write it
with `separators=(",", ":")`. Do not gzip (git diffs and the cloud's plain `json.load` stay simple).

**Code.** New `ndt/intraday.py` (library) and `tools/intraday.py` (CLI):
- `ndt.intraday.load(symbol) -> {date: {"o": float, "c": [..]}}` (dates as `datetime.date`); missing file -> `{}`.
- `ndt.intraday.as_days(doc) -> {date: {slot: {"o":..,"c":..}}}`: the shape `L.price_at` / `L.open_of` read. Only
  `c` is known per slot, so give every slot `{"c": close, "o": close}` and slot 0 `{"c": c[0], "o": doc["o"]}`.
  `L.open_of` reads `day[k]["o"]` for k in 0,1,2, so slot 0's `o` must be the true open. Write a test that
  `L.open_of(as_days(...)[d])` equals the stored `o` and `L.price_at(..., L.END_SLOT, L.END_STALE)` equals `c[71]`
  (or the latest of slots 69-71).
- `ndt.intraday.merge(symbol, new_days)`: adds days not present; NEVER rewrites a stored day (history must not
  change under a sealed forecast). Returns the number added.
- `tools/intraday.py seed` (Mac only): from `data/upstox5m/<SYM>.json` for `L.MARKET + L.PANEL`.
- `tools/intraday.py append` (cloud, evening): for each of the 12 shares, `L.yahoo_bars(sym)`, `L.by_day(bars)`,
  merge every complete regular session not yet stored (a session is complete when `price_at(day, END_SLOT,
  END_STALE)` is not None and the date is before today, or it is today and the clock is past 15:30). This also
  back-fills up to 60 days after a missed evening.
- `tools/intraday.py check`: on the overlap between Upstox and Yahoo days, the median of
  `abs(c_upstox[71] / c_yahoo[71] - 1)`; print it per share. Expect under 0.05%. **ADVISOR CHECKPOINT** if any
  share is over 0.1%: the two sources then disagree and the archive must not mix them silently.
- Wire `append` into `tools/cloud.py run evening` inside the same try/except style as the league block, and add
  the changed files to `paths`.

**Corporate actions.** Every quantity used later is a ratio INSIDE one session (15:15 price / price at the slot),
so splits and bonuses between days do not matter. Do not compute anything across days from this archive.

**Tests** (`tests/test_intraday.py`): round trip, `merge` never overwrites, `as_days` contract above, `append`
skips today's unfinished session (pin the clock with a `now` argument), a special session is left out.

**Done when:** 12 files committed, `check` printed and logged, the evening job appends, suite green.

---

## WP2. P1b: the parts P1 did not cover (register first)

Registration text (EXPERIMENTS.md):
> ## P1b The EXP-18 rule on every hourly run, and a movement-size range  [registered <date>, before any result]
> - Same Upstox data and dev/confirm split as P1. (a) Look-back 60 / 120 / 250 on every run time 09:20, 10:20,
>   11:20, 12:20, 13:20, 14:20 (P1 covered 09:20 only), scored per run time and pooled. (b) A HAR-style range:
>   predicted size of the move to 15:15 from the last 1, 5 and 22 sessions' sizes at the same slot, fitted by least
>   squares on dev only; range = the look-back-250 past moves rescaled to that predicted size. Scored by the share
>   of 15:15 prices inside the 50% and 90% ranges and by the mean pinball loss at the 5/25/75/95% points, against
>   the plain look-back-250 range, on confirm. "Better" = lower pinball loss with t >= 2.0 over confirm days and in
>   both halves, AND coverage inside 85-95% / 40-60%. Otherwise the plain look-back-250 range stays the base.

**(a)** Extend `tools/p1history.py`: loop `RUN_TIMES` (already defined) in the look-back block; report per run time.

**(b) Exact maths.** For share i, session d, slot k: `m = ln(P_1515 / P_k)` (log move), `a = |m|`.
- Features for session d (known before d): `a1` = a of the previous session at slot k; `a5` = mean a over the
  previous 5 sessions; `a22` = mean over the previous 22. Skip a row if fewer than 22 previous sessions.
- Fit on dev rows, pooled over shares, ONE model per run time: `a = b0 + b1*a1 + b5*a5 + b22*a22`, ordinary least
  squares, pure Python (build the 4x4 normal equations, solve by Gaussian elimination with partial pivoting; write
  a test against a hand-solved 2-variable case). Clip the prediction to `[0.25*a22, 4*a22]`.
- Range for a forecast: take the look-back-250 past log moves `m_j` at that slot, and their mean abs `abar`.
  Scale `s = a_hat / abar`. Scaled moves `m_j' = med + s*(m_j - med)` where `med` = the median of the m_j.
  The 5/25/50/75/95% points of `m_j'` (use `L.quantile`), times the price now, are the range.
- Pinball loss at level q for outcome y and predicted quantile v: `(y - v)*q if y >= v else (v - y)*(1 - q)`,
  in log-move units, averaged over the four levels.

**ADVISOR CHECKPOINT** after the run, before writing the verdict into HANDOFF: paste RESULT.md.

---

## WP3. EXP-24: the nightly self-updating layer (the "improves every day, no new code" part)

**The idea in one paragraph.** The recipe is frozen and registered once. Its NUMBERS (range widths, the trust in
each member model, the buy threshold) are re-learned every evening from that day's graded results, by fixed
update rules. Nobody edits code or tunes by hand. It runs beside EXP-18 and EXP-20b as its own forward test, in its
own folder `forward-adaptive/`, and is shown with its own record.

### 3.1 Members (the "experts")

For each forecast (share, hour) the layer has these member probabilities of "15:15 price above the price now":
- `coin`: 0.5.
- `hist250`: EXP-18's history rule with look-back 250 from the WP1 archive (the `forecast_lookback` maths in
  `tools/p1history.py`; move that function into a new shared module `ndt/rules.py` and import it from both, do
  not copy it a third time).
- `morn250`: the same-morning rule, look-back 250, same function.
- `kronos`: Kronos's `p` for the same share in the same hour, read from the sealed `forward-kronos/<day>/<HHMM>.json`
  if that file exists and passes `L.sealed_ok`. When missing, the member is absent for that forecast and its
  weight is shared out pro rata among the others (do not treat a missing member as 0.5).

Shares: the same list EXP-18 forecasts that hour (`L.universe_for_run()`). For a share with no WP1 archive (the
Under list and the movers change daily) use `L.yahoo_bars` and whatever look-back exists (minimum 20 sessions, as
EXP-18); flag the row `"short_history": true`.

### 3.2 Combined probability: Hedge with a fixed share (self-adjusting trust)

State: weights `w_i` over the members, starting equal. Each evening, after grading day d:
- `loss_i` = the mean Brier of member i over day d's forecasts where it was present. No forecasts for it -> no update.
- `w_i <- w_i * exp(-ETA * loss_i)`, then normalise to sum 1.
- Fixed share (lets a member recover after a bad spell): `w_i <- (1 - A) * w_i + A / N`.
- Combined forecast next day: `p = sum(w_i * p_i) / sum(w_i over present members)`.

`ETA` is picked on dev from {1, 2, 5, 10}; `A` is fixed at 0.02. Why this is safe: Hedge's loss is provably close
to the best member's, and `coin` is a member, so the combined Brier cannot drift far above 0.25 however bad the
others are. That bound is the honest promise; "beats the coin" is NOT promised.

### 3.3 Ranges that keep themselves honest: one width number per range, updated nightly

Base range: the look-back-250 past moves at that slot (or the HAR-scaled ones, only if WP2(b) passed).
State: two multipliers `M90`, `M50`, starting at 1.0, kept PER GROUP (`market`, `panel`, `under`), because P1 and
LEARNING.md show the groups miss by different amounts.
- Range from a multiplier M: in log space around the median, `lo = med + M*(q_lo - med)`, `hi = med + M*(q_hi - med)`
  with `q` the 5%/95% points (for M90) or 25%/75% (for M50) of the past log moves. Convert with `price * exp(.)`,
  round to the tick with `L`'s rounding (`round(round(x / 0.05) * 0.05, 2)`).
- Nightly update for group g after grading day d, with `miss` = the share of that group's forecasts that day whose
  15:15 price fell OUTSIDE the range: `M <- M * exp(G * (miss - target))`, target = 0.10 for M90 and 0.50 for M50,
  then clip M to [0.5, 3.0]. A day with fewer than 5 forecasts in the group makes no update.
- `G` is picked on dev from {0.05, 0.1, 0.2}.

This is the multiplier form of adaptive conformal inference (Gibbs and Candes, 2021): when the range misses too
often it widens, when it is too loose it narrows, and the long-run miss rate is pulled to the target whatever the
market does. Updates are per DAY, not per forecast, because one day's forecasts move together.

### 3.4 The buy threshold: "no buy" unless the record says otherwise

For each forecast compute `p_profit` = the share of the (rescaled) past moves for which
`L.net_pnl(qty, price, price * exp(move)) > 0`, with `qty = L.shares_for(price)`, then shift it by the combined
probability: `p_profit_adj = clip(p_profit + (p - p_hist250), 0, 1)`.
State: threshold `TH`, starting at 0.60. Every evening, over the last 60 graded days of THIS layer's own forecasts
(first run of the day only, to match the paper-buy convention), for each candidate c in
{0.50, 0.55, 0.60, 0.65, 0.70}: `n_c` = forecasts with `p_profit_adj >= c`, `net_c` = their summed rupees after
charges, `t_c` = t of the per-day net. `TH` = the lowest c with `n_c >= 30` and `net_c > 0` and `t_c >= 1.0`;
if none qualifies, `TH = None`, which means "NO BUY" for every share the next day.
The morning message says "NO BUY today" or lists the shares at or over `TH` with their record. With today's
evidence the expected state is NO BUY on most days, and that is the correct, money-saving answer. This is a
measurement shown with its record, never an instruction.

### 3.5 Files

- `forward-adaptive/state.json` (committed; the layer's whole memory):
```json
{"experiment": "EXP-24", "version": 1, "settings": {"eta": 2, "a": 0.02, "g": 0.1},
 "weights": {"coin": 0.25, "hist250": 0.25, "morn250": 0.25, "kronos": 0.25},
 "m90": {"market": 1.0, "panel": 1.0, "under": 1.0}, "m50": {"market": 1.0, "panel": 1.0, "under": 1.0},
 "threshold": 0.6, "updated_through": "2026-11-20",
 "history": [{"day": "2026-11-20", "weights": {...}, "m90": {...}, "m50": {...}, "threshold": 0.6,
              "losses": {...}, "miss90": {...}, "miss50": {...}}]}
```
- `forward-adaptive/<date>/<HHMM>.json`: sealed like EXP-18 (`L.seal`), each prediction carrying `price`, `slot`,
  `group`, `p` (combined), `members` (each member's p), `weights_used`, `m90_used`, `m50_used`, `median`, `band50`,
  `band90`, `qty`, `p_profit_adj`, `threshold_used`, `call` ("buy" / "no buy"), `short_history`.
- `forward-adaptive/<date>/grade.json`: rows shaped like EXP-18's grade rows (`p` as a dict of every member plus
  `adaptive`, `brier` the same, `in50`, `in90`, `net`, `first_run`, `group`), so `tools/league.py` can score it by
  adding a third view `{"folder": "forward-adaptive", "models": ("coin", "hist250", "morn250", "kronos", "adaptive")}`.
- `forward-adaptive/learning.json` + `ADAPTIVE.md`: the scoreboard (same tables as KRONOS.md) plus a small table
  of how the weights, M90/M50 and the threshold moved day by day.

### 3.6 Code: `tools/adaptive.py`

Commands: `predict`, `grade`, `update`, `learn`, `backtest`. Functions take `now` and `fetch` arguments like
`tools/live.py` so tests can pin the clock and feed fake bars.
- `predict(now, fetch)`: refuses outside a regular session and after 15:15, one sealed file per hour (same guards
  as `kronoslive.build_cases`). Reads `state.json`; NEVER writes it. Timing: run it AFTER the Kronos file of that
  hour normally exists. Kronos seals at about :20-:25 on Modal; the GitHub hourly job runs at :20-:30. If the
  Kronos file for the hour is not there, forecast without that member (3.1) and record `"kronos": null`.
- `grade(now, fetch)`: like `kronoslive.grade_day`; refuses edited files; writes `grade.json`.
- `update(now)`: applies 3.2, 3.3, 3.4 for every graded day later than `state["updated_through"]`, in date order,
  appends to `history`, sets `updated_through`. **Idempotent:** running it twice changes nothing the second time
  (the cloud runs close, back-up close and evening). Test this explicitly.
- Order in the evening: `grade` -> `update` -> `learn`. A forecast always uses the state as it stood BEFORE that
  day's results (no look-ahead): the sealed file stores `weights_used` etc., and a test asserts that day d's
  forecasts equal what `state.history` held at the end of day d-1.
- `backtest`: runs the whole layer (without the Kronos member) over the WP1 archive to pick `ETA` and `G` on dev
  and report confirm. This is the registered retro test; it writes `research/adaptive/RESULT.md`.

Wiring: in `tools/cloud.py`, call `adaptive.predict` in the open/hourly branch and `grade`/`update`/`learn` in the
close and evening branches, each inside try/except that appends to `notes` (a failure here must never stop EXP-18's
own job). Add `forward-adaptive` paths to the commit list. No workflow file needs a new schedule.

### 3.7 Registration text (EXPERIMENTS.md), commit BEFORE the backtest

> ## EXP-24 The adaptive layer: a recipe frozen once whose numbers re-learn nightly  [registered <date>, before any result]
> - Question (Utkarsh, 2026-11-16: "keeps on improving day by day and we don't have to implement new coding
>   changes"): does a combination whose weights, range widths and buy threshold update every evening by fixed
>   rules stay honest on its ranges and avoid the losing trades, on new days?
> - Members, update rules, state and files: IMPLEMENTATION_PLAN.md WP3 at this commit (copy 3.1-3.4 here in full).
> - Retro test first (Upstox archive, no Kronos member): pick ETA from {1,2,5,10} and G from {0.05,0.1,0.2} on dev
>   (lowest combined Brier for ETA; smallest |coverage - target| for G), confirm on 2025-01-01 onward.
> - Forward test: from the first trading day after the settings are committed to forward-adaptive/state.json, 20
>   trading days, then review. Pass marks, all on the forward days: (1) ranges honest, 90% range holds 85-95% and
>   50% range 40-60%; (2) combined Brier not worse than the coin by more than 0.002 (the Hedge bound); "beats the
>   coin" needs t >= 2.0 and a gain in both halves, as everywhere; (3) the "buy" calls' net rupees after charges
>   reported with their count, and the rupees of the forecasts it said "no buy" to, side by side.
> - Never changes EXP-18, EXP-20b or EXP-22b. Measurement only; nothing places an order.

**ADVISOR CHECKPOINTS in WP3:** (1) after writing `ndt/rules.py` and before deleting the duplicate maths in
`p1history.py`: show that `p1history.py run` reproduces the committed RESULT.md numbers exactly. (2) After the
backtest, before committing `state.json` with the picked settings. (3) After the first live day: paste the first
sealed file, the grade and the state diff.

### 3.8 Tests (`tests/test_adaptive.py`), minimum list

1. Hedge: two members, one always right; its weight rises; weights sum to 1; fixed share keeps every weight >= A/N.
2. A missing member's weight is shared out; the combined p equals the hand-computed value.
3. Range multiplier: a day with every price outside the 90% range raises M90 by exactly `exp(G * 0.9)`; a day with
   none outside lowers it by `exp(-G * 0.1)`; clipping at 0.5 and 3.0; fewer than 5 forecasts -> unchanged.
4. Threshold: built data where only c = 0.65 has n >= 30 and net > 0 -> TH = 0.65; nothing qualifies -> None -> every
   call is "no buy".
5. `update` is idempotent; days are applied in date order even if graded out of order.
6. No look-ahead: a forecast for day d never reads day d's bars after the cutoff (reuse the fake-bars helper in
   `tests/test_kronostest.py`), and uses the state from day d-1.
7. Sealing: an edited file is refused by `grade`.
8. `cloud.py`: a raised error inside the adaptive block leaves EXP-18's result intact (monkeypatch `adaptive.predict`
   to raise).

---

## WP4. Showing it (Telegram, page, league)

- `tools/league.py`: add the `forward-adaptive` view (3.5). No other change.
- `tools/telegram.py`: morning message gets one block from the adaptive layer's first sealed file: "Adaptive call:
  NO BUY today" or up to three shares at or over the threshold (price now, range, odds, the threshold and how
  many of the last 60 days it has been "no buy"). Evening message gets one line: today's weights, M90 per group,
  and tomorrow's threshold, each with yesterday's value ("Kronos 21% -> 18%"). Keep each message under about 25
  lines; Telegram cuts at 4,096 characters (add a test that the built text is shorter).
- `tools/phonepage.py`: a small "Adaptive layer" card reading `forward-adaptive/learning.json`. Follow the existing
  card functions; `tests/test_phonepage.py` shows the pattern.
- Plain language everywhere (Utkarsh finds jargon tables hard): say "trust in each model", "range width",
  "buy bar", not Hedge / conformal / threshold.

---

## WP5. Results days and the headline archive (deferred since 2026-10-30)

1. `tools/cloud.py run evening`: save the day's dated headlines that `tools/conditions.py` already collects into
   `cloud/headlines/<date>.json` (title, source, published time, matched symbols; no article text). Start now: a
   news test later needs an archive collected as it happened.
2. Register, then test on NSE daily bhavcopy history (`ndt/history.py`) with `ndt/events.py`'s results calendar:
   is a share's day range on its results day (and the day after) wider than its usual range, by how much, in both
   halves of the sample? If yes (ratio clearly over 1 in both halves), the adaptive layer may multiply M90/M50 by
   that fixed ratio for that share on those days. That is a NEW registered amendment to EXP-24 for new days only.

---

## WP6. Paper portfolio for the monthly ranking (EXP-13 M2)

The only result in this project that held on unseen years (rank-IC t 3.0, 2019-2026). Register a forward PAPER
portfolio: on the first trading day of each month, the top names by `tools/rank.py`'s M2 score, equal weight,
whole shares, Rs 25,000, delivery charges from `ndt/costs.delivery_order`, next-open fills, held one month,
compared with NIFTYBEES bought the same day. Files in `forward-rank/`. Monthly, delivery, not intraday. Expect the
index return plus 1-3 points a year with falls as deep as the index's. **ADVISOR CHECKPOINT** before registering:
read EXP-13's entry and result in EXPERIMENTS.md and confirm the exact M2 definition and universe.

---

## WP7. Reviews that are coming (do not miss them)

- About 2026-11-23: EXP-18 reaches 20 graded days. Write the review by its registered rule. P1 already says what
  to expect (worse than a coin, ranges narrow). The review may PROPOSE look-back 250 as a new forward test; EXP-24
  already contains it.
- About 2026-12-04: EXP-20b reaches 20 days. Same.
- EXP-24: 20 trading days after it starts.
After each review, update the memory file `live-forecast-loop.md` and HANDOFF section 8.

---

## 9. Things the coding session must not do

- Tune anything on `forward*/` results, or change a threshold because a day went badly.
- Put the Upstox token, Telegram token or anything from `secrets/` into the repo, a log or a workflow file.
- Deploy to Modal or edit a workflow during market hours (09:15-15:30 IST, Monday to Friday).
- Call a result "skill" from pooled forecasts: forecasts inside one day move together, so every t is over DAYS.
- Present any list as shares to buy. Every message says it is not advice.
- Add a dependency. Standard library only outside `research/kronos`.

## 10. Order and size

WP0 (half a day) -> WP1 (half a day) -> WP2 (one day) -> WP3 (two to three days, the main piece) -> WP4 (half a
day) -> WP5 step 1 any time, it is ten lines -> WP6 -> WP7 on their dates. WP5 step 1 should go in with WP1 so the
archive starts collecting at once.
