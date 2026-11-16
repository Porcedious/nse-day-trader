# EXP-24 retro test (cloud/intraday archive, no Kronos member)

Settings picked on dev (<= 2024-12-31): ETA 20 (lowest combined Brier), G 0.2 (ranges closest to 90% / 50%). Confirm = later days. Registered pass marks are for the FORWARD test; this only seeds the state.

| Window | Days | Brier coin | Brier adaptive | Gain/day | t | 1st half | 2nd half | 90% range | 50% range |
|---|---|---|---|---|---|---|---|---|---|
| dev | 677 | 0.2500 | 0.2501 | -0.00011 | -0.73 | -0.00016 | -6e-05 | 90% (fixed 90%) | 50% (fixed 52%) |
| confirm | 462 | 0.2500 | 0.2497 | 0.00033 | 0.84 | 0.00016 | 0.0005 | 90% (fixed 89%) | 50% (fixed 50%) |

dev: every first-run paper buy: 8123 forecasts, net -Rs 96,400; the layer said BUY on 0 (net Rs 0); NO BUY bar on 100% of days.
confirm: every first-run paper buy: 5543 forecasts, net -Rs 71,347; the layer said BUY on 0 (net Rs 0); NO BUY bar on 100% of days.
dev: hist250 Brier on the first-run rows alone 0.25101 (P1 on confirm: 0.2496); first-run forecasts with profit odds of 50% or more: 13 of 8123 (the buy bar needs 30 at or above one bar).
confirm: hist250 Brier on the first-run rows alone 0.24961 (P1 on confirm: 0.2496); first-run forecasts with profit odds of 50% or more: 0 of 5543 (the buy bar needs 30 at or above one bar).

Reading: the buy bar is structurally out of reach, not learned. With Rs 5,000 positions the charges need about a 0.27% move, and almost no forecast has 50% odds of clearing that (see the counts above), so NO BUY is the expected call on nearly every day. That is the honest, money-saving answer here, not evidence of skill. What this layer can show is honest ranges, a combined score near the coin, and no losing buys.

State it ended in: {"weights": {"coin": 0.757034181758936, "hist250": 0.13731615271437003, "morn250": 0.10564966552669398}, "m90": {"market": 1.1464459361764336, "panel": 1.0856970490350748, "under": 1.0}, "m50": {"market": 1.2298015555784758, "panel": 1.1945598339964205, "under": 1.0}, "threshold": null, "updated_through": "2026-11-16"}

Education and tooling, not financial advice.
