# EXP-23: the profit league (reward / punish scoreboard)

Written by `python3 tools/league.py run` (do not edit by hand). A separate paper account per model, start Rs Rs 25,000, replaying only that model's own calls (p >= 55%) on forecasts already sealed and graded by EXP-18 or EXP-20b -- the Rs 5,000 whole-share buy, sold at 15:15, after Upstox charges, is the SAME trade already scored there. A losing day is scored at 2.25x (Kahneman-Tversky loss aversion, 1979) to punish it harder than an equal win rewards; a model whose paper account reaches Rs 0 stops taking new trades and its line goes flat from that day.

**What this cannot do:** EXP-2, EXP-18 and EXP-20 all found no skill at calling direction 15-60 minutes ahead (every model scores worse than always saying 50%). This scoreboard can only rank the existing models fairly against each other and stop paper capital following the worse one faster; it cannot create an edge that the underlying forecast does not have. Measurement, never advice; nothing here places, sizes or changes an order.

## EXP-18 (older model), every graded day

Lifetime (continuous, never resets):

| Model | Paper capital | P&L | Trades taken | Win rate | Stopped | Split if pooled today |
|---|---|---|---|---|---|---|
| Coin (always 50%) | Rs 25,000 | Rs 0 | 0 | - | no | 36% |
| Same time of day | Rs 16,105 | -Rs 8,895 | 259 | 32% | no | 32% |
| Same kind of morning | Rs 15,721 | -Rs 9,279 | 373 | 37% | no | 32% |

Rounds (4 trading days each, capital and weight reset to equal at every round start; the 6th-or-later round may be short if it is still open):

| Round | Days | Winner | Coin (always 50%) P&L | Same time of day P&L | Same kind of morning P&L |
|---|---|---|---|---|---|
| 1 | 2026-10-26-2026-10-29 | Coin (always 50%) | Rs 0 | -Rs 1,218 | -Rs 1,121 |
| 2 | 2026-10-30-2026-11-04 | Coin (always 50%) | Rs 0 | -Rs 2,365 | -Rs 2,229 |
| 3 | 2026-11-05-2026-11-11 | Coin (always 50%) | Rs 0 | -Rs 2,018 | -Rs 2,325 |
| 4 | 2026-11-12-2026-11-17 | Coin (always 50%) | Rs 0 | -Rs 1,465 | -Rs 2,934 |
| 5 | 2026-11-18-2026-11-23 | Coin (always 50%) | Rs 0 | -Rs 1,829 | -Rs 670 |

Rounds won so far: Coin (always 50%) 5, Same time of day 0, Same kind of morning 0

20 graded trading days: 2026-10-26, 2026-10-27, 2026-10-28, 2026-10-29, 2026-10-30, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19, 2026-11-20, 2026-11-23

## EXP-20b days, all four models on the same forecasts

Lifetime (continuous, never resets):

| Model | Paper capital | P&L | Trades taken | Win rate | Stopped | Split if pooled today |
|---|---|---|---|---|---|---|
| Coin (always 50%) | Rs 25,000 | Rs 0 | 0 | - | no | 26% |
| Same time of day | Rs 20,735 | -Rs 4,265 | 113 | 23% | no | 25% |
| Same kind of morning | Rs 19,766 | -Rs 5,234 | 179 | 32% | no | 25% |
| Kronos | Rs 17,933 | -Rs 7,067 | 372 | 38% | no | 24% |

Rounds (4 trading days each, capital and weight reset to equal at every round start; the 6th-or-later round may be short if it is still open):

| Round | Days | Winner | Coin (always 50%) P&L | Same time of day P&L | Same kind of morning P&L | Kronos P&L |
|---|---|---|---|---|---|---|
| 1 | 2026-11-09-2026-11-13 | Coin (always 50%) | Rs 0 | -Rs 2,604 | -Rs 3,531 | -Rs 5,102 |
| 2 | 2026-11-16-2026-11-19 | Coin (always 50%) | Rs 0 | -Rs 1,631 | -Rs 2,077 | -Rs 2,787 |
| 3 (open) | 2026-11-20-2026-11-20 | Kronos | Rs 0 | -Rs 30 | +Rs 374 | +Rs 822 |

Rounds won so far: Coin (always 50%) 2, Kronos 1, Same time of day 0, Same kind of morning 0

9 graded trading days: 2026-11-09, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19, 2026-11-20

## EXP-24 (adaptive layer) days: its members and the combined forecast

Lifetime (continuous, never resets):

| Model | Paper capital | P&L | Trades taken | Win rate | Stopped | Split if pooled today |
|---|---|---|---|---|---|---|
| Coin (always 50%) | Rs 25,000 | Rs 0 | 0 | - | no | 20% |
| Adaptive layer | Rs 24,739 | -Rs 261 | 9 | 0% | no | 20% |
| Same time of day (250 days) | Rs 24,639 | -Rs 361 | 4 | 0% | no | 20% |
| Same morning (250 days) | Rs 24,610 | -Rs 390 | 19 | 32% | no | 20% |
| Kronos | Rs 24,361 | -Rs 639 | 128 | 43% | no | 20% |

Rounds (4 trading days each, capital and weight reset to equal at every round start; the 6th-or-later round may be short if it is still open):

| Round | Days | Winner | Coin (always 50%) P&L | Same time of day (250 days) P&L | Same morning (250 days) P&L | Kronos P&L | Adaptive layer P&L |
|---|---|---|---|---|---|---|---|
| 1 | 2026-11-17-2026-11-20 | Coin (always 50%) | Rs 0 | -Rs 361 | -Rs 390 | -Rs 639 | -Rs 261 |

Rounds won so far: Coin (always 50%) 1, Same time of day (250 days) 0, Same morning (250 days) 0, Kronos 0, Adaptive layer 0

4 graded trading days: 2026-11-17, 2026-11-18, 2026-11-19, 2026-11-20

Education and tooling, not financial advice. Most people who day trade lose money.
