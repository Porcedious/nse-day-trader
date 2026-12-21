# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 24 of 20 trading days graded, 2480 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2515 |
| morn250 | 0.2516 |
| kronos | 0.2838 |
| adaptive | 0.2501 |

Adaptive against the coin per day: -0.00014, t -0.2, first half -4e-05, second half -0.00024 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 87%), 50% range held 53% (fixed width: 49%).

By group (90% / 50% held): market 93% / 55% (288 forecasts); panel 90% / 53% (1470 forecasts); under 89% / 53% (722 forecasts).
Kronos's chance was present in 76% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 407 (net -Rs 3,831).

Where the numbers stand (updated through 2026-12-21): trust coin 71%, hist250 16%, morn250 13%, kronos 1%; 90% width x market 0.99, panel 1.09, under 1.06; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
