# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 9 of 20 trading days graded, 935 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2504 |
| morn250 | 0.2486 |
| kronos | 0.2770 |
| adaptive | 0.2500 |

Adaptive against the coin per day: +0.00001, t 0.01, first half -0.00217, second half 0.00175 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 87% (fixed width: 82%), 50% range held 47% (fixed width: 42%).

By group (90% / 50% held): market 87% / 37% (108 forecasts); panel 87% / 46% (558 forecasts); under 87% / 52% (269 forecasts).
Kronos's chance was present in 81% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 152 (net -Rs 579).

Where the numbers stand (updated through 2026-11-30): trust coin 66%, hist250 15%, morn250 16%, kronos 3%; 90% width x market 1.21, panel 1.16, under 1.06; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
