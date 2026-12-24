# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 27 of 20 trading days graded, 2786 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2524 |
| morn250 | 0.2525 |
| kronos | 0.2889 |
| adaptive | 0.2504 |

Adaptive against the coin per day: -0.00037, t -0.56, first half -0.00022, second half -0.0005 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 88%), 50% range held 53% (fixed width: 49%).

By group (90% / 50% held): market 93% / 53% (324 forecasts); panel 90% / 54% (1650 forecasts); under 88% / 50% (812 forecasts).
Kronos's chance was present in 78% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 458 (net -Rs 5,144).

Where the numbers stand (updated through 2026-12-24): trust coin 79%, hist250 11%, morn250 9%, kronos 1%; 90% width x market 1.00, panel 1.06, under 1.11; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
