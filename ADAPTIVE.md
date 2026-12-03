# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 12 of 20 trading days graded, 1250 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2514 |
| morn250 | 0.2501 |
| kronos | 0.2729 |
| adaptive | 0.2500 |

Adaptive against the coin per day: -0.00004, t -0.04, first half -0.00066, second half 0.00057 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 89% (fixed width: 85%), 50% range held 51% (fixed width: 45%).

By group (90% / 50% held): market 90% / 46% (144 forecasts); panel 88% / 51% (746 forecasts); under 90% / 54% (360 forecasts).
Kronos's chance was present in 82% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 203 (net -Rs 1,948).

Where the numbers stand (updated through 2026-12-03): trust coin 70%, hist250 13%, morn250 14%, kronos 2%; 90% width x market 1.14, panel 1.13, under 1.01; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
