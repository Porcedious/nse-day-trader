# EXP-23: the profit league (reward / punish scoreboard)

Written by `python3 tools/league.py run` (do not edit by hand). A separate paper account per model, start Rs Rs 25,000, replaying only that model's own calls (p >= 55%) on forecasts already sealed and graded by EXP-18 or EXP-20b -- the Rs 5,000 whole-share buy, sold at 15:15, after Upstox charges, is the SAME trade already scored there. A losing day is scored at 2.25x (Kahneman-Tversky loss aversion, 1979) to punish it harder than an equal win rewards; a model whose paper account reaches Rs 0 stops taking new trades and its line goes flat from that day.

**What this cannot do:** EXP-2, EXP-18 and EXP-20 all found no skill at calling direction 15-60 minutes ahead (every model scores worse than always saying 50%). This scoreboard can only rank the existing models fairly against each other and stop paper capital following the worse one faster; it cannot create an edge that the underlying forecast does not have. Measurement, never advice; nothing here places, sizes or changes an order.

## EXP-18 (older model), every graded day

| Model | Paper capital | P&L | Trades taken | Win rate | Stopped | Split if pooled today |
|---|---|---|---|---|---|---|
| Coin (always 50%) | Rs 25,000 | Rs 0 | 0 | - | no | 35% |
| Same time of day | Rs 18,450 | -Rs 6,550 | 211 | 35% | no | 32% |
| Same kind of morning | Rs 17,455 | -Rs 7,545 | 274 | 37% | no | 32% |

15 graded trading days: 2026-10-26, 2026-10-27, 2026-10-28, 2026-10-29, 2026-10-30, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06, 2026-11-09, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16

## EXP-20b days, all four models on the same forecasts

| Model | Paper capital | P&L | Trades taken | Win rate | Stopped | Split if pooled today |
|---|---|---|---|---|---|---|
| Coin (always 50%) | Rs 25,000 | Rs 0 | 0 | - | no | 26% |
| Same time of day | Rs 21,767 | -Rs 3,233 | 75 | 21% | no | 25% |
| Same kind of morning | Rs 20,111 | -Rs 4,889 | 94 | 19% | no | 25% |
| Kronos | Rs 18,941 | -Rs 6,059 | 225 | 34% | no | 24% |

5 graded trading days: 2026-11-09, 2026-11-11, 2026-11-12, 2026-11-13, 2026-11-16

Education and tooling, not financial advice. Most people who day trade lose money.
