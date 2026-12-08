# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 15 of 20 trading days graded, 1560 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2528 |
| morn250 | 0.2522 |
| kronos | 0.2772 |
| adaptive | 0.2505 |

Adaptive against the coin per day: -0.00050, t -0.48, first half -0.0002, second half -0.00076 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 87%), 50% range held 53% (fixed width: 47%).

By group (90% / 50% held): market 92% / 48% (180 forecasts); panel 90% / 53% (930 forecasts); under 89% / 54% (450 forecasts).
Kronos's chance was present in 81% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 254 (net -Rs 1,549).

Where the numbers stand (updated through 2026-12-08): trust coin 79%, hist250 11%, morn250 9%, kronos 1%; 90% width x market 1.09, panel 1.09, under 1.02; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
