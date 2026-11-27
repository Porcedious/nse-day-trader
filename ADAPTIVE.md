# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 8 of 20 trading days graded, 831 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2477 |
| morn250 | 0.2463 |
| kronos | 0.2837 |
| adaptive | 0.2492 |

Adaptive against the coin per day: +0.00078, t 0.53, first half -0.00217, second half 0.00373 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 85% (fixed width: 81%), 50% range held 46% (fixed width: 41%).

By group (90% / 50% held): market 85% / 34% (96 forecasts); panel 85% / 47% (496 forecasts); under 85% / 48% (239 forecasts).
Kronos's chance was present in 80% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 135 (net -Rs 976).

Where the numbers stand (updated through 2026-11-27): trust coin 59%, hist250 20%, morn250 20%, kronos 1%; 90% width x market 1.23, panel 1.18, under 1.08; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
