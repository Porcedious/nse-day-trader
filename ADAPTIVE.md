# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 2 of 20 trading days graded, 206 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2436 |
| morn250 | 0.2438 |
| kronos | 0.3084 |
| adaptive | 0.2504 |

Adaptive against the coin per day: -0.00043, t -0.25, first half -0.00215, second half 0.00129 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 84% (fixed width: 84%), 50% range held 55% (fixed width: 50%).

By group (90% / 50% held): market 100% / 62% (24 forecasts); panel 85% / 56% (122 forecasts); under 77% / 50% (60 forecasts).
Kronos's chance was present in 70% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 34 (net -Rs 92).

Where the numbers stand (updated through 2026-11-18): trust coin 67%, hist250 17%, morn250 13%, kronos 3%; 90% width x market 1.10, panel 1.11, under 1.05; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
