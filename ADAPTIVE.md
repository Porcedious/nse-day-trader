# EXP-24: the adaptive layer

Written by `python3 tools/adaptive.py learn` (do not edit by hand). Forecasts seal in forward-adaptive/; its trust in each model, range widths and buy bar re-learn each evening by fixed rules (EXPERIMENTS.md). Measurement, not advice. 26 of 20 trading days graded, 2684 forecasts.

| Model | Brier (lower is better) |
|---|---|
| coin | 0.2500 |
| hist250 | 0.2523 |
| morn250 | 0.2526 |
| kronos | 0.2866 |
| adaptive | 0.2504 |

Adaptive against the coin per day: -0.00037, t -0.54, first half -0.00022, second half -0.00051 (a pass needs t >= 2.0 and both halves positive; the registered floor is a Brier no worse than the coin by more than 0.002).

Ranges: 90% range held 90% (fixed width: 87%), 50% range held 52% (fixed width: 49%).

By group (90% / 50% held): market 92% / 53% (312 forecasts); panel 90% / 53% (1590 forecasts); under 88% / 51% (782 forecasts).
Kronos's chance was present in 77% of the forecasts (only when its price-now slot equals ours).

First-run paper buys (Rs 5,000, sold 15:15, after charges): said BUY 0 (net Rs 0, 0 made money); said NO BUY 441 (net -Rs 4,985).

Where the numbers stand (updated through 2026-12-23): trust coin 79%, hist250 12%, morn250 9%, kronos 1%; 90% width x market 1.02, panel 1.07, under 1.11; buy bar NO BUY (none qualifies).

Education and tooling, not financial advice. Most people who day trade lose money.
