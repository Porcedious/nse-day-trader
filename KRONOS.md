# Kronos live forecasts (EXP-20b)

Written by `python3 tools/kronoslive.py learn` (do not edit by hand). Measurements, not advice.

Kronos (NeoQuasar/Kronos-mini, 50 sample paths, 240 bars of context) forecasts the same shares at the same times as EXP-18: the chance the 15:15 price ends above the price now, its ranges, and a fan of the rest of the day.

8 graded trading days, 798 forecasts (798 with all four models on the same row).

| Model | Brier (lower is better) | Better than the coin per day | t over days | Verdict |
|---|---|---|---|---|
| Coin (always 50%) | 0.2500 | - | - | baseline |
| Same time of day (EXP-18) | 0.2517 | -0.0018 | -0.4 | too early: 8 of 20 trading days graded |
| Same kind of morning (EXP-18) | 0.2563 | -0.0064 | -1.46 | too early: 8 of 20 trading days graded |
| Kronos | 0.2775 | -0.0279 | -2.51 | too early: 8 of 20 trading days graded |

Ranges: 36.0% of 15:15 prices inside Kronos's middle half (should be ~50%) and 74.3% inside its 90% range (should be ~90%); EXP-18's 90% range held 84.6% on the same rows.

First run of the day, Rs 5,000 paper buys sold at 15:15 after charges: all 118 -> 49 made money, net -Rs 1,145.38.
Only where Kronos said 55% or more up: 47 -> 24 made money, net Rs 20.60.

| Day | Forecasts | Coin | Same time of day | Same morning | Kronos | Kronos inside 90% |
|---|---|---|---|---|---|---|
| 2026-11-19 | 101 | 0.2500 | 0.2686 | 0.2518 | 0.2619 | 51% |
| 2026-11-18 | 95 | 0.2500 | 0.2540 | 0.2513 | 0.3161 | 68% |
| 2026-11-17 | 99 | 0.2500 | 0.2524 | 0.2565 | 0.3254 | 63% |
| 2026-11-16 | 100 | 0.2500 | 0.2390 | 0.2471 | 0.2944 | 86% |
| 2026-11-13 | 102 | 0.2500 | 0.2368 | 0.2519 | 0.2594 | 86% |
| 2026-11-12 | 102 | 0.2500 | 0.2466 | 0.2432 | 0.2340 | 90% |
| 2026-11-11 | 101 | 0.2500 | 0.2464 | 0.2684 | 0.2744 | 69% |
| 2026-11-09 | 98 | 0.2500 | 0.2705 | 0.2806 | 0.2579 | 80% |

Education and tooling, not financial advice. Most people who day trade lose money.
