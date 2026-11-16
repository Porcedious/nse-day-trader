# P1b: every hourly run, and a movement-size range

Written by `python3 tools/p1b.py run`. Archive cloud/intraday/ (12 shares), dev <= 2024-12-31, confirm later. Brier is for the history rule; 0.2500 is a coin; pass = t >= 2.0 over confirm days and a gain in both halves.

## (a) Look-back by run time (confirm window, history rule)

| Look-back | Run | Confirm Brier | t | 1st half | 2nd half | Passes |
|---|---|---|---|---|---|---|
| 60 | 09:20 | 0.2530 | -2.4 | -0.00407 | -0.00189 | no |
| 60 | 10:20 | 0.2526 | -2.19 | -0.00433 | -0.00086 | no |
| 60 | 11:20 | 0.2521 | -1.49 | -0.00384 | -0.00038 | no |
| 60 | 12:20 | 0.2530 | -2.1 | -0.00323 | -0.00267 | no |
| 60 | 13:20 | 0.2530 | -2.22 | -0.00297 | -0.00301 | no |
| 60 | 14:20 | 0.2537 | -2.6 | -0.00455 | -0.00284 | no |
| 60 | all | 0.2529 | -3.11 | -0.00383 | -0.00194 | no |
| 120 | 09:20 | 0.2508 | -0.88 | -0.0023 | 0.00062 | no |
| 120 | 10:20 | 0.2504 | -0.38 | -0.00102 | 0.0003 | no |
| 120 | 11:20 | 0.2501 | -0.05 | -0.00033 | 0.00021 | no |
| 120 | 12:20 | 0.2509 | -0.76 | -0.00059 | -0.00119 | no |
| 120 | 13:20 | 0.2521 | -2.08 | -0.00193 | -0.00221 | no |
| 120 | 14:20 | 0.2529 | -2.83 | -0.00233 | -0.00344 | no |
| 120 | all | 0.2512 | -1.58 | -0.00141 | -0.00095 | no |
| 250 | 09:20 | 0.2496 | 0.61 | -0.00051 | 0.00128 | no |
| 250 | 10:20 | 0.2501 | -0.2 | -0.00015 | -9e-05 | no |
| 250 | 11:20 | 0.2490 | 1.2 | 0.00113 | 0.00085 | no |
| 250 | 12:20 | 0.2497 | 0.34 | -2e-05 | 0.00062 | no |
| 250 | 13:20 | 0.2504 | -0.54 | 2e-05 | -0.00081 | no |
| 250 | 14:20 | 0.2506 | -0.8 | -0.00081 | -0.00044 | no |
| 250 | all | 0.2499 | 0.17 | -6e-05 | 0.00024 | no |

## (b) HAR-style movement-size range against the plain 250-day range (confirm window)

Pinball-loss gain per day (positive = HAR better): 0.000015, t 3.29 over 462 days, first half -0.000001, second half 0.000030.
90% range held: HAR 90.9%, plain 89.4%. 50% range held: HAR 51.2%, plain 49.6%.
Registered verdict: HAR does NOT beat the plain 250-day range.

Education and tooling, not financial advice.
