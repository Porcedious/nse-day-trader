# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 4 of 20 trading days graded, 413 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2580 |
| morn250 | 0.2542 |
| kronos | 0.2894 |
| adaptive | 0.2522 |

Adaptive against the coin per day: -0.00217, t -1.39, first half -0.00043, second half -0.00391 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 84% (fixed width: 80%), 50% range held 46% (fixed width: 42%).

By group (90% / 50% held): market 83% / 38% (48 forecasts); panel 84% / 48% (245 forecasts); under 83% / 48% (120 forecasts).
Kronos's chance was present in 75% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 68 (net +Rs 817).

Where the numbers stand (updated through 2026-11-20): trust coin 79%, hist250 9%, morn250 9%, kronos 2%; 90% width x market 1.21, panel 1.14, under 1.05; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
