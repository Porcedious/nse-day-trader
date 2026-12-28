# Kronos live forecasts (EXP-20b)

Written by `python3 tools/kronoslive.py learn` (do not edit by hand). Measurements, not advice.

Kronos (NeoQuasar/Kronos-mini, 50 sample paths, 240 bars of context) forecasts the same shares at the same times as EXP-18: the chance the 15:15 price ends above the price now, its ranges, and a fan of the rest of the day.

33 graded trading days, 3327 forecasts (3325 with all four models on the same row).

| Model | Brier (lower is better) | Better than the coin per day | t over days | Verdict |
|---|---|---|---|---|
| Coin (always 50%) | 0.2500 | - | - | baseline |
| Same time of day (EXP-18) | 0.2526 | -0.0026 | -1.39 | no edge over the coin (t -1.39 over 33 days) |
| Same kind of morning (EXP-18) | 0.2543 | -0.0043 | -2.42 | no edge over the coin (t -2.42 over 33 days) |
| Kronos | 0.2851 | -0.0352 | -4.86 | no edge over the coin (t -4.86 over 33 days) |

Ranges: 34.4% of 15:15 prices inside Kronos's middle half (should be ~50%) and 71.1% inside its 90% range (should be ~90%); EXP-18's 90% range held 86.4% on the same rows.

First run of the day, Rs 5,000 paper buys sold at 15:15 after charges: all 522 -> 191 made money, net -Rs 7,106.19.
Only where Kronos said 55% or more up: 192 -> 81 made money, net -Rs 1,665.28.

| Day | Forecasts | Coin | Same time of day | Same morning | Kronos | Kronos inside 90% |
|---|---|---|---|---|---|---|
| 2026-12-28 | 100 | 0.2500 | 0.2491 | 0.2510 | 0.3542 | 49% |
| 2026-12-24 | 101 | 0.2500 | 0.2593 | 0.2565 | 0.3550 | 66% |
| 2026-12-23 | 102 | 0.2500 | 0.2647 | 0.2644 | 0.3812 | 59% |
| 2026-12-22 | 100 | 0.2500 | 0.2387 | 0.2496 | 0.2462 | 60% |
| 2026-12-21 | 102 | 0.2500 | 0.2521 | 0.2438 | 0.2303 | 77% |
| 2026-12-18 | 101 | 0.2500 | 0.2429 | 0.2484 | 0.3712 | 67% |
| 2026-12-17 | 101 | 0.2500 | 0.2473 | 0.2490 | 0.2708 | 68% |
| 2026-12-16 | 100 | 0.2500 | 0.2432 | 0.2488 | 0.3041 | 72% |
| 2026-12-15 | 102 | 0.2500 | 0.2596 | 0.2582 | 0.2506 | 77% |
| 2026-12-14 | 101 | 0.2500 | 0.2476 | 0.2474 | 0.2376 | 85% |
| 2026-12-11 | 102 | 0.2500 | 0.2631 | 0.2521 | 0.2911 | 52% |
| 2026-12-10 | 102 | 0.2500 | 0.2640 | 0.2738 | 0.2909 | 72% |
| 2026-12-09 | 102 | 0.2500 | 0.2649 | 0.2650 | 0.2902 | 75% |
| 2026-12-08 | 102 | 0.2500 | 0.2503 | 0.2668 | 0.2868 | 73% |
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
