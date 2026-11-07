# EXP-20 result: Kronos against a coin

Written by `python3 tools/kronostest.py grade` (do not edit by hand). Not financial advice; measurements only.

Kronos model NeoQuasar/Kronos-mini, 20 sample paths, 240 bars of context, run times 09:20, 12:20; 12 shares; data 2026-11-03 19:19:37 (sha256 f13dccb7418261a1).

960 forecasts over 40 trading days (2026-09-04 to 2026-11-03); 45.4% of 15:15 prices ended above the price at forecast time.

A Brier score measures a chance forecast: 0 is perfect, 0.25 is what always saying 50% earns. Lower is better.

| Model | Brier | Better than the coin per day | t over days | First half | Second half | Verdict |
|---|---|---|---|---|---|---|
| Coin (always 50%) | 0.2500 | - | - | - | - | baseline |
| Same time of day (EXP-18 history) | 0.2562 | -0.0062 | -1.12 | +0.0007 | -0.0131 | no edge over the coin (t -1.12 over 40 days) |
| Kronos | 0.3034 | -0.0534 | -5.51 | -0.0480 | -0.0587 | no edge over the coin (t -5.51 over 40 days) |

Kronos against the history model, per day: -0.0472 (t -5.06; first half -0.0487, second half -0.0456).

Ranges (should be about 50% and 90%): Kronos 30.8% / 60.1%, history 36.8% / 79.5%.

Paper buys at 09:20 (Rs 5,000 each, sold at 15:15, after Upstox charges, no slippage): all 480 made money in 168 cases, net Rs -6934.61; the 147 where Kronos said 55% or more up made money in 43, net Rs -2625.65.

- 09:20 (480 forecasts): Kronos Brier 0.3256 (t -4.3), history 0.2550 (t -0.72).
- 12:20 (480 forecasts): Kronos Brier 0.2812 (t -2.32), history 0.2574 (t -1.29).

Education and tooling, not financial advice. Most people who day trade lose money.
