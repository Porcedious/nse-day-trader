# EXP-23: the profit league (reward / punish scoreboard)

Written by `python3 tools/league.py run` (do not edit by hand). A separate paper account per model, start Rs Rs 25,000, replaying only that model's own calls (p >= 55%) on forecasts already sealed and graded by EXP-18 or EXP-20b -- the Rs 5,000 whole-share buy, sold at 15:15, after Upstox charges, is the SAME trade already scored there. A losing day is scored at 2.25x (Kahneman-Tversky loss aversion, 1979) to punish it harder than an equal win rewards; a model whose paper account reaches Rs 0 stops taking new trades and its line goes flat from that day.

**What this cannot do:** EXP-2, EXP-18 and EXP-20 all found no skill at calling direction 15-60 minutes ahead (every model scores worse than always saying 50%). This scoreboard can only rank the existing models fairly against each other and stop paper capital following the worse one faster; it cannot create an edge that the underlying forecast does not have. Measurement, never advice; nothing here places, sizes or changes an order.

## EXP-18 (older model), every graded day

Lifetime (continuous, never resets):

| Model | Paper capital | P&L | Trades taken | Win rate | Stopped | Split if pooled today |
|---|---|---|---|---|---|---|
| Coin (always 50%) | Rs 25,000 | Rs 0 | 0 | - | no | 43% |
| Same kind of morning | -Rs 4,399 | -Rs 29,399 | 915 | 32% | 2026-12-28 | 29% |
| Same time of day | -Rs 4,427 | -Rs 29,427 | 709 | 29% | 2026-12-28 | 29% |

Rounds (4 trading days each, capital and weight reset to equal at every round start; the 6th-or-later round may be short if it is still open):

| Round | Days | Winner | Coin (always 50%) P&L | Same time of day P&L | Same kind of morning P&L |
|---|---|---|---|---|---|
| 1 | 2026-10-26-2026-10-29 | Coin (always 50%) | Rs 0 | -Rs 1,218 | -Rs 1,121 |
| 2 | 2026-10-30-2026-11-04 | Coin (always 50%) | Rs 0 | -Rs 2,365 | -Rs 2,229 |
| 3 | 2026-11-05-2026-11-11 | Coin (always 50%) | Rs 0 | -Rs 2,018 | -Rs 2,325 |
| 4 | 2026-11-12-2026-11-17 | Coin (always 50%) | Rs 0 | -Rs 1,465 | -Rs 2,934 |
| 5 | 2026-11-18-2026-11-23 | Coin (always 50%) | Rs 0 | -Rs 1,829 | -Rs 670 |
| 6 | 2026-11-25-2026-11-30 | Coin (always 50%) | Rs 0 | -Rs 1,247 | -Rs 2,706 |
| 7 | 2026-12-01-2026-12-04 | Coin (always 50%) | Rs 0 | -Rs 930 | -Rs 1,064 |
| 8 | 2026-12-07-2026-12-10 | Coin (always 50%) | Rs 0 | -Rs 2,104 | -Rs 3,957 |
| 9 | 2026-12-11-2026-12-16 | Coin (always 50%) | Rs 0 | -Rs 1,823 | -Rs 1,848 |
| 10 | 2026-12-17-2026-12-22 | Coin (always 50%) | Rs 0 | -Rs 2,095 | -Rs 2,320 |
| 11 | 2026-12-23-2026-12-29 | Coin (always 50%) | Rs 0 | -Rs 14,220 | -Rs 12,752 |
| 12 (open) | 2026-12-30-2027-01-01 | Coin (always 50%) | Rs 0 | -Rs 3,453 | -Rs 4,320 |

Rounds won so far: Coin (always 50%) 12, Same time of day 0, Same kind of morning 0

47 graded trading days: 2026-10-26, 2026-10-27, 2026-10-28, 2026-10-29, 2026-10-30, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19, 2026-11-20, 2026-11-23, 2026-11-25, 2026-11-26, 2026-11-27, 2026-11-30, 2026-12-01, 2026-12-02, 2026-12-03, 2026-12-04, 2026-12-07, 2026-12-08, 2026-12-09, 2026-12-10, 2026-12-11, 2026-12-14, 2026-12-15, 2026-12-16, 2026-12-17, 2026-12-18, 2026-12-21, 2026-12-22, 2026-12-23, 2026-12-24, 2026-12-28, 2026-12-29, 2026-12-30, 2026-12-31, 2027-01-01

## EXP-20b days, all four models on the same forecasts

Lifetime (continuous, never resets):

| Model | Paper capital | P&L | Trades taken | Win rate | Stopped | Split if pooled today |
|---|---|---|---|---|---|---|
| Coin (always 50%) | Rs 25,000 | Rs 0 | 0 | - | no | 32% |
| Same time of day | -Rs 971 | -Rs 25,971 | 570 | 26% | 2026-12-28 | 23% |
| Kronos | -Rs 1,089 | -Rs 26,089 | 1024 | 35% | 2026-12-16 | 23% |
| Same kind of morning | -Rs 1,848 | -Rs 26,848 | 726 | 29% | 2026-12-28 | 22% |

Rounds (4 trading days each, capital and weight reset to equal at every round start; the 6th-or-later round may be short if it is still open):

| Round | Days | Winner | Coin (always 50%) P&L | Same time of day P&L | Same kind of morning P&L | Kronos P&L |
|---|---|---|---|---|---|---|
| 1 | 2026-11-09-2026-11-13 | Coin (always 50%) | Rs 0 | -Rs 2,604 | -Rs 3,531 | -Rs 5,102 |
| 2 | 2026-11-16-2026-11-19 | Coin (always 50%) | Rs 0 | -Rs 1,631 | -Rs 2,077 | -Rs 2,787 |
| 3 | 2026-11-20-2026-11-26 | Coin (always 50%) | Rs 0 | -Rs 1,488 | -Rs 1,418 | -Rs 5,359 |
| 4 | 2026-11-27-2026-12-02 | Coin (always 50%) | Rs 0 | -Rs 1,344 | -Rs 2,132 | -Rs 2,649 |
| 5 | 2026-12-03-2026-12-08 | Coin (always 50%) | Rs 0 | -Rs 1,304 | -Rs 3,004 | -Rs 3,700 |
| 6 | 2026-12-09-2026-12-14 | Coin (always 50%) | Rs 0 | -Rs 1,958 | -Rs 2,014 | -Rs 2,517 |
| 7 | 2026-12-15-2026-12-18 | Coin (always 50%) | Rs 0 | -Rs 1,746 | -Rs 2,979 | -Rs 3,492 |
| 8 | 2026-12-21-2026-12-24 | Coin (always 50%) | Rs 0 | -Rs 4,164 | -Rs 3,406 | -Rs 5,129 |
| 9 | 2026-12-28-2026-12-31 | Coin (always 50%) | Rs 0 | -Rs 14,333 | -Rs 14,094 | -Rs 11,850 |
| 10 (open) | 2027-01-01-2027-01-01 | Coin (always 50%) | Rs 0 | -Rs 596 | -Rs 916 | -Rs 856 |

Rounds won so far: Coin (always 50%) 10, Same time of day 0, Same kind of morning 0, Kronos 0

37 graded trading days: 2026-11-09, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16, 2026-11-17, 2026-11-18, 2026-11-19, 2026-11-20, 2026-11-23, 2026-11-25, 2026-11-26, 2026-11-27, 2026-11-30, 2026-12-01, 2026-12-02, 2026-12-03, 2026-12-04, 2026-12-07, 2026-12-08, 2026-12-09, 2026-12-10, 2026-12-11, 2026-12-14, 2026-12-15, 2026-12-16, 2026-12-17, 2026-12-18, 2026-12-21, 2026-12-22, 2026-12-23, 2026-12-24, 2026-12-28, 2026-12-29, 2026-12-30, 2026-12-31, 2027-01-01

## EXP-24 (adaptive layer) days: its members and the combined forecast

Lifetime (continuous, never resets):

| Model | Paper capital | P&L | Trades taken | Win rate | Stopped | Split if pooled today |
|---|---|---|---|---|---|---|
| Coin (always 50%) | Rs 25,000 | Rs 0 | 0 | - | no | 23% |
| Adaptive layer | Rs 24,739 | -Rs 261 | 9 | 0% | no | 23% |
| Same time of day (250 days) | Rs 10,812 | -Rs 14,188 | 113 | 33% | no | 19% |
| Same morning (250 days) | Rs 7,887 | -Rs 17,113 | 213 | 29% | no | 18% |
| Kronos | -Rs 100 | -Rs 25,100 | 838 | 34% | 2026-12-29 | 16% |

Rounds (4 trading days each, capital and weight reset to equal at every round start; the 6th-or-later round may be short if it is still open):

| Round | Days | Winner | Coin (always 50%) P&L | Same time of day (250 days) P&L | Same morning (250 days) P&L | Kronos P&L | Adaptive layer P&L |
|---|---|---|---|---|---|---|---|
| 1 | 2026-11-17-2026-11-20 | Coin (always 50%) | Rs 0 | -Rs 361 | -Rs 390 | -Rs 639 | -Rs 261 |
| 2 | 2026-11-23-2026-11-27 | Coin (always 50%) | Rs 0 | -Rs 399 | -Rs 1,332 | -Rs 7,124 | Rs 0 |
| 3 | 2026-11-30-2026-12-03 | Coin (always 50%) | Rs 0 | -Rs 171 | -Rs 575 | -Rs 1,580 | Rs 0 |
| 4 | 2026-12-04-2026-12-09 | Same time of day (250 days) | Rs 0 | +Rs 51 | -Rs 907 | -Rs 1,603 | Rs 0 |
| 5 | 2026-12-10-2026-12-15 | Coin (always 50%) | Rs 0 | -Rs 264 | -Rs 661 | -Rs 2,771 | Rs 0 |
| 6 | 2026-12-16-2026-12-21 | Coin (always 50%) | Rs 0 | -Rs 328 | -Rs 860 | -Rs 2,183 | Rs 0 |
| 7 | 2026-12-22-2026-12-28 | Coin (always 50%) | Rs 0 | -Rs 11,579 | -Rs 7,623 | -Rs 3,991 | Rs 0 |
| 8 | 2026-12-29-2027-01-01 | Coin (always 50%) | Rs 0 | -Rs 1,135 | -Rs 4,765 | -Rs 8,008 | Rs 0 |

Rounds won so far: Coin (always 50%) 7, Same time of day (250 days) 1, Same morning (250 days) 0, Kronos 0, Adaptive layer 0

32 graded trading days: 2026-11-17, 2026-11-18, 2026-11-19, 2026-11-20, 2026-11-23, 2026-11-25, 2026-11-26, 2026-11-27, 2026-11-30, 2026-12-01, 2026-12-02, 2026-12-03, 2026-12-04, 2026-12-07, 2026-12-08, 2026-12-09, 2026-12-10, 2026-12-11, 2026-12-14, 2026-12-15, 2026-12-16, 2026-12-17, 2026-12-18, 2026-12-21, 2026-12-22, 2026-12-23, 2026-12-24, 2026-12-28, 2026-12-29, 2026-12-30, 2026-12-31, 2027-01-01

Education and tooling, not financial advice. Most people who day trade lose money.
