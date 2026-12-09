# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 16 of 20 trading days graded, 1662 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2536 |
| morn250 | 0.2531 |
| kronos | 0.2782 |
| adaptive | 0.2506 |

Adaptive against the coin per day: -0.00063, t -0.64, first half 0.00078, second half -0.00205 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 87%), 50% range held 52% (fixed width: 47%).

By group (90% / 50% held): market 92% / 51% (192 forecasts); panel 90% / 52% (990 forecasts); under 90% / 53% (480 forecasts).
Kronos's chance was present in 81% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 271 (net -Rs 1,526).

Where the numbers stand (updated through 2026-12-09): trust coin 83%, hist250 9%, morn250 8%, kronos 1%; 90% width x market 1.07, panel 1.07, under 1.01; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
