# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 23 of 20 trading days graded, 2378 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2520 |
| morn250 | 0.2523 |
| kronos | 0.2848 |
| adaptive | 0.2503 |

Adaptive against the coin per day: -0.00031, t -0.42, first half -0.00025, second half -0.00036 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 87%), 50% range held 53% (fixed width: 49%).

By group (90% / 50% held): market 93% / 54% (276 forecasts); panel 90% / 52% (1410 forecasts); under 89% / 54% (692 forecasts).
Kronos's chance was present in 77% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 390 (net -Rs 3,429).

Where the numbers stand (updated through 2026-12-18): trust coin 77%, hist250 13%, morn250 10%, kronos 1%; 90% width x market 1.01, panel 1.11, under 1.04; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
