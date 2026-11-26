# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 7 of 20 trading days graded, 725 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2512 |
| morn250 | 0.2487 |
| kronos | 0.2862 |
| adaptive | 0.2502 |

Adaptive against the coin per day: -0.00020, t -0.16, first half -0.00237, second half 0.00144 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 83% (fixed width: 79%), 50% range held 45% (fixed width: 40%).

By group (90% / 50% held): market 83% / 38% (84 forecasts); panel 83% / 44% (431 forecasts); under 84% / 48% (210 forecasts).
Kronos's chance was present in 83% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 119 (net -Rs 209).

Where the numbers stand (updated through 2026-11-26): trust coin 70%, hist250 14%, morn250 15%, kronos 1%; 90% width x market 1.26, panel 1.19, under 1.09; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
