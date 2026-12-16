# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 21 of 20 trading days graded, 2172 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2516 |
| morn250 | 0.2520 |
| kronos | 0.2804 |
| adaptive | 0.2502 |

Adaptive against the coin per day: -0.00023, t -0.29, first half -0.00018, second half -0.00028 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 87%), 50% range held 53% (fixed width: 48%).

By group (90% / 50% held): market 92% / 53% (252 forecasts); panel 90% / 53% (1290 forecasts); under 88% / 52% (630 forecasts).
Kronos's chance was present in 78% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 356 (net -Rs 3,731).

Where the numbers stand (updated through 2026-12-16): trust coin 73%, hist250 15%, morn250 11%, kronos 1%; 90% width x market 1.05, panel 1.08, under 1.08; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
