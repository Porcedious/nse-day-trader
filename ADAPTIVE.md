# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 19 of 20 trading days graded, 1968 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2534 |
| morn250 | 0.2532 |
| kronos | 0.2805 |
| adaptive | 0.2506 |

Adaptive against the coin per day: -0.00057, t -0.68, first half 1e-05, second half -0.00109 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 87%), 50% range held 52% (fixed width: 47%).

By group (90% / 50% held): market 91% / 51% (228 forecasts); panel 91% / 53% (1170 forecasts); under 89% / 52% (570 forecasts).
Kronos's chance was present in 79% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 322 (net -Rs 2,128).

Where the numbers stand (updated through 2026-12-14): trust coin 83%, hist250 8%, morn250 7%, kronos 1%; 90% width x market 1.09, panel 1.06, under 1.04; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
