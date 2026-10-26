# What the live forecasts have learned (EXP-18)

Written by `python3 tools/live.py learn` from `forward/` (do not edit by hand: add the day's market reason with `python3 tools/live.py note`). Updated 2026-10-26 22:39 IST.

## How any agent continues this

The jobs run on GitHub Actions (works with every laptop off; SCHEDULES.md has the times, the backup prompts for the Mac or the master agent's account, and the data snapshot). Every runner uses the same commands:
1. 09:20 IST, then every market hour 10:00 to 15:00, Monday to Friday: `python3 tools/cloud.py run open` / `run hourly` (forecasts and the holdings check). Nothing happens on holidays or outside market hours.
2. After 15:20 IST: `python3 tools/cloud.py run close`. It grades every sealed day not graded yet (up to 55 days back) and rebuilds this file.
3. About 20:00 IST: `python3 tools/cloud.py run evening` (NSE's end-of-day files, then the Under list the next morning forecasts).
4. The day's main market reason from a dated report (a Claude routine: schedules/claude-cloud-reason.md): `python3 tools/live.py note --text "..." --source URL --commit`. Every run is logged in cloud/runs.md.
5. The models, the shares and the 15:15 target are FROZEN until the review at 20 graded trading days. Do not tune them on these days. A change (wider ranges, a market term, other shares) is a NEW experiment registered in EXPERIMENTS.md first, then tested on new days.
6. Never place orders from these forecasts; they are measurements, not advice.

## What is forecast

Just after the open and each market hour, for NIFTYBEES and BANKBEES (the market), ten large companies (RELIANCE, HDFCBANK, ICICIBANK, INFY, TCS, SBIN, ITC, LT, BHARTIARTL, SUNPHARMA) and the first five shares of the latest Under list: the chance the price at 15:15 IST ends ABOVE the price now, the range it should land in, and the chance that whole shares for Rs 5,000 bought now and sold at 15:15 make money after Upstox's intraday charges. Prices: Yahoo 5-minute bars (free, can lag). Three fixed models: Coin (always 50%); Same time of day, last 60 sessions; Same kind of morning.

A Brier score measures a chance forecast: 0 is perfect, 0.25 is what always saying 50% earns. Lower is better. Earlier tests (EXP-2) found no skill at calling the direction 15 to 60 minutes ahead, so the expected result here is also "no edge"; the ranges were roughly honest there.

## Scoreboard

1 graded trading day, 85 forecasts; 64.7% of the 15:15 prices ended above the price at forecast time.

| Model | Brier (lower is better) | Better than the coin per day | t over days | Calls "up" right | Calls "down" right | Verdict |
|---|---|---|---|---|---|---|
| Coin (always 50%) | 0.2500 | - | - | - | - | baseline |
| Same time of day, last 60 sessions | 0.2844 | -0.0344 | - | 62% of 8 | 32% of 37 | too early: 1 of 20 trading days graded |
| Same kind of morning | 0.2554 | -0.0054 | - | 64% of 11 | 38% of 26 | too early: 1 of 20 trading days graded |

Ranges: 28.2% of 15:15 prices landed inside the middle-half range (should be about 50%) and 68.2% inside the 90% range (should be about 90%). To hold 90%, the 90% ranges would have needed to be 1.63x as wide (1.0 = right; measurement only). Verdict: too early.

### By hour of the forecast

| Hour | Forecasts | Coin | Same time of day | Same kind of morning | Inside 90% range | Ended above |
|---|---|---|---|---|---|---|
| 10:00 | 17 | 0.2500 | 0.2741 | 0.2458 | 76.5% | 52.9% |
| 11:00 | 17 | 0.2500 | 0.3106 | 0.2735 | 58.8% | 82.4% |
| 12:00 | 17 | 0.2500 | 0.3080 | 0.2697 | 47.1% | 76.5% |
| 13:00 | 17 | 0.2500 | 0.2713 | 0.2406 | 76.5% | 64.7% |
| 14:00 | 17 | 0.2500 | 0.2581 | 0.2472 | 82.4% | 47.1% |

### By group

| Group | Forecasts | Coin | Same time of day | Same kind of morning | Inside 90% range | Ended above |
|---|---|---|---|---|---|---|
| market | 10 | 0.2500 | 0.2434 | 0.1994 | 80.0% | 80.0% |
| panel | 50 | 0.2500 | 0.2766 | 0.2583 | 64.0% | 70.0% |
| under | 25 | 0.2500 | 0.3166 | 0.2719 | 72.0% | 48.0% |

### Would the shares have made money the same day?

Paper check, not a trade: at the day's FIRST run (just after the open), buy whole shares for about Rs 5,000 of each, sell at the 15:15 price, after Upstox's intraday charges (slippage not included).

- Under-list shares: 1 of 5 buys made money (20%); net -Rs 683.43 on Rs 24,837.60 bought in all.
- Large companies: 6 of 10 buys made money (60%); net Rs 21.40 on Rs 41,565.75 bought in all.
- Market ETFs: 1 of 2 buys made money (50%); net -Rs 16.87 on Rs 9,419.81 bought in all.
- Over every forecast (all hours): the forecasts gave 25.5% on average for a profit after charges; 49.4% made one.

| Profit chance said | Forecasts | Average said | Actually made money |
|---|---|---|---|
| 0% to 20% | 22 | 14.1% | 45.5% |
| 20% to 35% | 48 | 26.6% | 60.4% |
| 35% to 50% | 15 | 39.0% | 20.0% |

### Does "x% chance" come true x% of the time? (same-time-of-day model)

| Chance said | Forecasts | Average said | Actually ended above |
|---|---|---|---|
| 0% to 35% | 11 | 30.5% | 81.8% |
| 35% to 45% | 26 | 41.5% | 61.5% |
| 45% to 55% | 40 | 49.4% | 62.5% |
| 55% to 65% | 8 | 58.1% | 62.5% |

## Day log (newest first)

### 2026-10-26 (Monday)

- 85 forecasts from 5 sealed runs; 64.7% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2844, same kind of morning 0.2554. Inside ranges: middle half 28.2%, 90% 68.2%.
- NIFTYBEES: at 10:03 Rs 258.63 -> Rs 259.40 at 15:15 (said 47% up); at 11:40 Rs 257.62 -> Rs 259.40 at 15:15 (said 44% up); at 12:20 Rs 258.02 -> Rs 259.40 at 15:15 (said 47% up); at 13:20 Rs 258.67 -> Rs 259.40 at 15:15 (said 61% up); at 14:20 Rs 259.17 -> Rs 259.40 at 15:15 (said 59% up).
- Under-list shares bought at the 10:03 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 683.43 (MUFIN -Rs 29.64; SBC -Rs 4.92; SOUTHBANK -Rs 26.64; DHANBANK -Rs 646.84; CCAVENUE +Rs 24.61).
- Outside the 90% range: DHANBANK from Rs 34.71 at 13:20 to Rs 31.17 (90% range Rs 34.45-Rs 35.30); DHANBANK from Rs 33.62 at 14:20 to Rs 31.17 (90% range Rs 33.35-Rs 34.15); DHANBANK from Rs 34.74 at 11:40 to Rs 31.17 (90% range Rs 34.30-Rs 35.80).
- Market reason (noted 2026-10-26 17:07): Sensex rose about 483 points (0.66%) and Nifty about 0.68% in a choppy session, ending a four-day losing streak; metal and pharma shares led, while high crude prices and geopolitical worries kept gains measured. (source: https://www.business-standard.com/markets/news/stock-market-live-october-26-nse-bse-sensex-today-nifty50-gift-nifty-brent-crude-oil-prices-eaa-india-ipo-126102600053_1.html)

---

Education and tooling, not financial advice. Most people who day trade lose money.
