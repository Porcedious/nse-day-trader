# P1: the EXP-18 rule re-tested on Upstox's longer history

Written by `python3 tools/p1history.py run`. 12 shares, 5-minute Upstox bars 2022-01-01 onward. Pick on 2024-12-31 or earlier (dev), confirm on later days (confirm) -- same pass rule as EXP-18: t >= 2.0 over days AND a gain in both halves of the CONFIRM window. This never changes EXP-18 itself.

## Look-back: 60 (EXP-18's own setting) vs 120 vs 250 sessions, first run 09:20

| Look-back | Model | Dev Brier | Dev days | Confirm Brier | Confirm t | 1st half | 2nd half | Pass? |
|---|---|---|---|---|---|---|---|---|
| 60 | coin | 0.2500 | 717 | 0.2500 | None | 0.0 | 0.0 | no |
| 60 | history | 0.2542 | 717 | 0.2530 | -2.44 | -0.00395 | -0.00213 | no |
| 60 | same_morning | 0.2538 | 717 | 0.2536 | -3.12 | -0.00462 | -0.00267 | no |
| 120 | coin | 0.2500 | 717 | 0.2500 | None | 0.0 | 0.0 | no |
| 120 | history | 0.2521 | 717 | 0.2509 | -0.96 | -0.0023 | 0.00047 | no |
| 120 | same_morning | 0.2521 | 717 | 0.2516 | -1.5 | -0.00293 | -0.00021 | no |
| 250 | coin | 0.2500 | 717 | 0.2500 | None | 0.0 | 0.0 | no |
| 250 | history | 0.2514 | 717 | 0.2496 | 0.59 | -0.00049 | 0.00124 | no |
| 250 | same_morning | 0.2517 | 717 | 0.2503 | -0.36 | -0.00153 | 0.00098 | no |

Confirm-window range coverage (should be ~50%% / ~90%%): look-back 60: 48% / 86%; look-back 120: 49% / 88%; look-back 250: 49% / 89%

## Does the first run's minute matter? 09:20 vs 09:30 vs 09:40 vs 09:50 (Utkarsh, 2026-11-16: "a lot of fluctuation... at 9:20")

| First run | Median |move| to 15:15 | Dev Brier (history) | Confirm Brier | Confirm t | 1st half | 2nd half | Pass? |
|---|---|---|---|---|---|---|---|
| 09:20 | 0.576% | 0.2542 | 0.2530 | -2.44 | -0.00395 | -0.00213 | no |
| 09:30 | 0.538% | 0.2542 | 0.2537 | -3.16 | -0.00427 | -0.00305 | no |
| 09:40 | 0.524% | 0.2540 | 0.2536 | -3.46 | -0.00414 | -0.00308 | no |
| 09:50 | 0.500% | 0.2545 | 0.2535 | -2.82 | -0.00461 | -0.00234 | no |

Not run yet (round-2 R2, queued next): the HAR-style volatility range and the small-sample width correction. Education and tooling, not financial advice.
