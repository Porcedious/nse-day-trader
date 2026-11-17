# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 1 of 20 trading days graded, 102 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2439 |
| morn250 | 0.2411 |
| kronos | 0.3174 |
| adaptive | 0.2521 |

Adaptive against the coin per day: -0.00215, t None, first half None, second half -0.00215 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 86% (fixed width: 85%), 50% range held 59% (fixed width: 56%).

By group (90% / 50% held): market 100% / 75% (12 forecasts); panel 90% / 58% (60 forecasts); under 73% / 53% (30 forecasts).
Kronos's chance was present in 61% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 17 (net +Rs 129).

Where the numbers stand (updated through 2026-11-17): trust coin 66%, hist250 14%, morn250 11%, kronos 8%; 90% width x market 1.12, panel 1.09, under 1.03; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
