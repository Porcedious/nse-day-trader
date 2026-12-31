# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 31 of 20 trading days graded, 3194 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2523 |
| morn250 | 0.2524 |
| kronos | 0.2929 |
| adaptive | 0.2504 |

Adaptive against the coin per day: -0.00036, t -0.59, first half -0.0005, second half -0.00023 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 88%), 50% range held 52% (fixed width: 48%).

By group (90% / 50% held): market 92% / 51% (372 forecasts); panel 91% / 53% (1890 forecasts); under 86% / 49% (932 forecasts).
Kronos's chance was present in 77% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 526 (net -Rs 8,376).

Where the numbers stand (updated through 2026-12-31): trust coin 79%, hist250 11%, morn250 9%, kronos 1%; 90% width x market 0.98, panel 1.01, under 1.25; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
