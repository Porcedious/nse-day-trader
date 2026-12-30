# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 30 of 20 trading days graded, 3092 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2517 |
| morn250 | 0.2520 |
| kronos | 0.2905 |
| adaptive | 0.2502 |

Adaptive against the coin per day: -0.00023, t -0.38, first half -0.0005, second half 3e-05 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 88%), 50% range held 52% (fixed width: 48%).

By group (90% / 50% held): market 92% / 52% (360 forecasts); panel 91% / 53% (1830 forecasts); under 87% / 49% (902 forecasts).
Kronos's chance was present in 77% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 509 (net -Rs 8,499).

Where the numbers stand (updated through 2026-12-30): trust coin 73%, hist250 14%, morn250 11%, kronos 1%; 90% width x market 1.00, panel 1.03, under 1.22; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
