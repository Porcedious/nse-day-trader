# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 6 of 20 trading days graded, 623 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2522 |
| morn250 | 0.2501 |
| kronos | 0.2869 |
| adaptive | 0.2506 |

Adaptive against the coin per day: -0.00066, t -0.48, first half -0.00237, second half 0.00105 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 84% (fixed width: 79%), 50% range held 45% (fixed width: 40%).

By group (90% / 50% held): market 81% / 35% (72 forecasts); panel 85% / 46% (371 forecasts); under 84% / 47% (180 forecasts).
Kronos's chance was present in 80% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 102 (net +Rs 283).

Where the numbers stand (updated through 2026-11-25): trust coin 73%, hist250 13%, morn250 13%, kronos 1%; 90% width x market 1.28, panel 1.16, under 1.07; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
