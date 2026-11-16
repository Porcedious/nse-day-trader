# Kronos live forecasts (EXP-20b)

Written by `python3 tools/kronoslive.py learn` (do not edit by hand). Measurements, not advice.

Kronos (NeoQuasar/Kronos-mini, 50 sample paths, 240 bars of context) forecasts the same shares at the same times as EXP-18: the chance the 15:15 price ends above the price now, its ranges, and a fan of the rest of the day.

5 graded trading days, 503 forecasts (503 with all four models on the same row).

| Model | Brier (lower is better) | Better than the coin per day | t over days | Verdict |
|---|---|---|---|---|
| Coin (always 50%) | 0.2500 | - | - | baseline |
| Same time of day (EXP-18) | 0.2477 | +0.0022 | 0.36 | too early: 5 of 20 trading days graded |
| Same kind of morning (EXP-18) | 0.2581 | -0.0082 | -1.17 | too early: 5 of 20 trading days graded |
| Kronos | 0.2639 | -0.0140 | -1.41 | too early: 5 of 20 trading days graded |

Ranges: 39.6% of 15:15 prices inside Kronos's middle half (should be ~50%) and 82.3% inside its 90% range (should be ~90%); EXP-18's 90% range held 85.9% on the same rows.

First run of the day, Rs 5,000 paper buys sold at 15:15 after charges: all 78 -> 26 made money, net -Rs 1,281.86.
Only where Kronos said 55% or more up: 34 -> 16 made money, net -Rs 92.27.

| Day | Forecasts | Coin | Same time of day | Same morning | Kronos | Kronos inside 90% |
|---|---|---|---|---|---|---|
| 2026-11-16 | 100 | 0.2500 | 0.2390 | 0.2471 | 0.2944 | 86% |
| 2026-11-13 | 102 | 0.2500 | 0.2368 | 0.2519 | 0.2594 | 86% |
| 2026-11-12 | 102 | 0.2500 | 0.2466 | 0.2432 | 0.2340 | 90% |
| 2026-11-11 | 101 | 0.2500 | 0.2464 | 0.2684 | 0.2744 | 69% |
| 2026-11-09 | 98 | 0.2500 | 0.2705 | 0.2806 | 0.2579 | 80% |

Education and tooling, not financial advice. Most people who day trade lose money.
