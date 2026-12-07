# Kronos live forecasts (EXP-20b)

Written by `python3 tools/kronoslive.py learn` (do not edit by hand). Measurements, not advice.

Kronos (NeoQuasar/Kronos-mini, 50 sample paths, 240 bars of context) forecasts the same shares at the same times as EXP-18: the chance the 15:15 price ends above the price now, its ranges, and a fan of the rest of the day.

19 graded trading days, 1909 forecasts (1908 with all four models on the same row).

| Model | Brier (lower is better) | Better than the coin per day | t over days | Verdict |
|---|---|---|---|---|
| Coin (always 50%) | 0.2500 | - | - | baseline |
| Same time of day (EXP-18) | 0.2520 | -0.0020 | -0.74 | too early: 19 of 20 trading days graded |
| Same kind of morning (EXP-18) | 0.2534 | -0.0035 | -1.36 | too early: 19 of 20 trading days graded |
| Kronos | 0.2762 | -0.0264 | -3.54 | too early: 19 of 20 trading days graded |

Ranges: 36.5% of 15:15 prices inside Kronos's middle half (should be ~50%) and 73.3% inside its 90% range (should be ~90%); EXP-18's 90% range held 84.8% on the same rows.

First run of the day, Rs 5,000 paper buys sold at 15:15 after charges: all 294 -> 114 made money, net -Rs 2,771.74.
Only where Kronos said 55% or more up: 107 -> 46 made money, net -Rs 538.53.

| Day | Forecasts | Coin | Same time of day | Same morning | Kronos | Kronos inside 90% |
|---|---|---|---|---|---|---|
| 2026-12-07 | 102 | 0.2500 | 0.2682 | 0.2678 | 0.3230 | 69% |
| 2026-12-04 | 102 | 0.2500 | 0.2485 | 0.2476 | 0.2739 | 79% |
| 2026-12-03 | 102 | 0.2500 | 0.2362 | 0.2408 | 0.3018 | 83% |
| 2026-12-02 | 102 | 0.2500 | 0.2557 | 0.2642 | 0.2920 | 84% |
| 2026-12-01 | 102 | 0.2500 | 0.2627 | 0.2605 | 0.1973 | 64% |
| 2026-11-30 | 99 | 0.2500 | 0.2726 | 0.2568 | 0.2310 | 81% |
| 2026-11-27 | 101 | 0.2500 | 0.2401 | 0.2459 | 0.2674 | 81% |
| 2026-11-26 | 100 | 0.2500 | 0.2419 | 0.2382 | 0.2828 | 61% |
| 2026-11-25 | 102 | 0.2500 | 0.2470 | 0.2531 | 0.2770 | 85% |
| 2026-11-23 | 100 | 0.2500 | 0.2418 | 0.2386 | 0.2970 | 56% |
| 2026-11-20 | 99 | 0.2500 | 0.2598 | 0.2516 | 0.2842 | 54% |
| 2026-11-19 | 101 | 0.2500 | 0.2686 | 0.2518 | 0.2619 | 51% |
| 2026-11-18 | 95 | 0.2500 | 0.2540 | 0.2513 | 0.3161 | 68% |
| 2026-11-17 | 99 | 0.2500 | 0.2524 | 0.2565 | 0.3254 | 63% |
| 2026-11-16 | 100 | 0.2500 | 0.2390 | 0.2471 | 0.2944 | 86% |
| 2026-11-13 | 102 | 0.2500 | 0.2368 | 0.2519 | 0.2594 | 86% |
| 2026-11-12 | 102 | 0.2500 | 0.2466 | 0.2432 | 0.2340 | 90% |
| 2026-11-11 | 101 | 0.2500 | 0.2464 | 0.2684 | 0.2744 | 69% |
| 2026-11-09 | 98 | 0.2500 | 0.2705 | 0.2806 | 0.2579 | 80% |

Education and tooling, not financial advice. Most people who day trade lose money.
