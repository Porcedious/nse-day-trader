# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 5 of 20 trading days graded, 515 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2535 |
| morn250 | 0.2512 |
| kronos | 0.2905 |
| adaptive | 0.2512 |

Adaptive against the coin per day: -0.00115, t -0.73, first half -0.00043, second half -0.00163 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 82% (fixed width: 77%), 50% range held 43% (fixed width: 39%).

By group (90% / 50% held): market 77% / 30% (60 forecasts); panel 82% / 44% (305 forecasts); under 84% / 47% (150 forecasts).
Kronos's chance was present in 78% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 85 (net +Rs 390).

Where the numbers stand (updated through 2026-11-23): trust coin 75%, hist250 12%, morn250 11%, kronos 1%; 90% width x market 1.31, panel 1.17, under 1.06; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
