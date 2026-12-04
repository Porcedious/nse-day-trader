# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 13 of 20 trading days graded, 1356 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2523 |
| morn250 | 0.2508 |
| kronos | 0.2724 |
| adaptive | 0.2502 |

Adaptive against the coin per day: -0.00022, t -0.21, first half -0.00066, second half 0.00016 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 89% (fixed width: 86%), 50% range held 52% (fixed width: 46%).

By group (90% / 50% held): market 90% / 47% (156 forecasts); panel 89% / 52% (810 forecasts); under 89% / 53% (390 forecasts).
Kronos's chance was present in 80% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 220 (net -Rs 1,667).

Where the numbers stand (updated through 2026-12-04): trust coin 74%, hist250 11%, morn250 13%, kronos 2%; 90% width x market 1.14, panel 1.11, under 1.02; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
