# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 32 of 20 trading days graded, 3296 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2522 |
| morn250 | 0.2526 |
| kronos | 0.2944 |
| adaptive | 0.2504 |

Adaptive against the coin per day: -0.00036, t -0.61, first half -0.00063, second half -9e-05 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 88%), 50% range held 52% (fixed width: 49%).

By group (90% / 50% held): market 93% / 52% (384 forecasts); panel 91% / 53% (1950 forecasts); under 87% / 49% (962 forecasts).
Kronos's chance was present in 77% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 543 (net -Rs 7,839).

Where the numbers stand (updated through 2027-01-01): trust coin 79%, hist250 12%, morn250 9%, kronos 1%; 90% width x market 0.96, panel 1.00, under 1.24; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
