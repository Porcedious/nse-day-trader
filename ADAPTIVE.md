# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 14 of 20 trading days graded, 1458 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2541 |
| morn250 | 0.2530 |
| kronos | 0.2759 |
| adaptive | 0.2507 |

Adaptive against the coin per day: -0.00070, t -0.64, first half -0.0002, second half -0.00121 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 86%), 50% range held 52% (fixed width: 46%).

By group (90% / 50% held): market 91% / 46% (168 forecasts); panel 90% / 53% (870 forecasts); under 89% / 52% (420 forecasts).
Kronos's chance was present in 80% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 237 (net -Rs 1,359).

Where the numbers stand (updated through 2026-12-07): trust coin 83%, hist250 8%, morn250 8%, kronos 1%; 90% width x market 1.11, panel 1.09, under 1.04; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
