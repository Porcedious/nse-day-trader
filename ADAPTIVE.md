# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 10 of 20 trading days graded, 1039 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2522 |
| morn250 | 0.2501 |
| kronos | 0.2679 |
| adaptive | 0.2502 |

Adaptive against the coin per day: -0.00018, t -0.13, first half -0.00115, second half 0.0008 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 87% (fixed width: 82%), 50% range held 47% (fixed width: 42%).

By group (90% / 50% held): market 88% / 40% (120 forecasts); panel 86% / 47% (620 forecasts); under 88% / 52% (299 forecasts).
Kronos's chance was present in 83% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 169 (net -Rs 508).

Where the numbers stand (updated through 2026-12-01): trust coin 68%, hist250 11%, morn250 13%, kronos 8%; 90% width x market 1.19, panel 1.17, under 1.05; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
