# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 25 of 20 trading days graded, 2582 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2519 |
| morn250 | 0.2521 |
| kronos | 0.2821 |
| adaptive | 0.2502 |

Adaptive against the coin per day: -0.00024, t -0.35, first half -4e-05, second half -0.00042 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 87%), 50% range held 52% (fixed width: 48%).

By group (90% / 50% held): market 92% / 54% (300 forecasts); panel 90% / 53% (1530 forecasts); under 88% / 52% (752 forecasts).
Kronos's chance was present in 77% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 424 (net -Rs 4,821).

Where the numbers stand (updated through 2026-12-22): trust coin 75%, hist250 13%, morn250 10%, kronos 2%; 90% width x market 1.04, panel 1.09, under 1.09; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
