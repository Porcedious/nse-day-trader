# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 3 of 20 trading days graded, 309 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2558 |
| morn250 | 0.2530 |
| kronos | 0.2935 |
| adaptive | 0.2524 |

Adaptive against the coin per day: -0.00237, t -1.09, first half -0.00215, second half -0.00249 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 88% (fixed width: 84%), 50% range held 49% (fixed width: 45%).

By group (90% / 50% held): market 97% / 44% (36 forecasts); panel 88% / 48% (183 forecasts); under 83% / 52% (90 forecasts).
Kronos's chance was present in 71% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 51 (net +Rs 235).

Where the numbers stand (updated through 2026-11-19): trust coin 76%, hist250 11%, morn250 10%, kronos 3%; 90% width x market 1.10, panel 1.10, under 1.04; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
