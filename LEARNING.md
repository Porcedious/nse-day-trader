# What the live forecasts have learned (EXP-18)

Written by `python3 tools/live.py learn` from `forward/` (do not edit by hand: add the day's market reason with `python3 tools/live.py note`). Updated 2026-10-29 22:33 IST.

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

4 graded trading days, 408 forecasts; 68.9% of the 15:15 prices ended above the price at forecast time.

| Model | Brier (lower is better) | Better than the coin per day | t over days | Calls "up" right | Calls "down" right | Verdict |
|---|---|---|---|---|---|---|
| Coin (always 50%) | 0.2500 | - | - | - | - | baseline |
| Same time of day, last 60 sessions | 0.2731 | -0.0242 | -3.16 | 71% of 45 | 32% of 164 | too early: 4 of 20 trading days graded |
| Same kind of morning | 0.2623 | -0.0126 | -1.8 | 73% of 63 | 30% of 155 | too early: 4 of 20 trading days graded |

Ranges: 35.3% of 15:15 prices landed inside the middle-half range (should be about 50%) and 80.4% inside the 90% range (should be about 90%). To hold 90%, the 90% ranges would have needed to be 1.28x as wide (1.0 = right; measurement only). Verdict: too early.

### By hour of the forecast

| Hour | Forecasts | Coin | Same time of day | Same kind of morning | Inside 90% range | Ended above |
|---|---|---|---|---|---|---|
| 9:00 | 51 | 0.2500 | 0.2791 | 0.2743 | 84.3% | 74.5% |
| 10:00 | 68 | 0.2500 | 0.2825 | 0.2747 | 72.1% | 64.7% |
| 11:00 | 68 | 0.2500 | 0.2840 | 0.2711 | 75.0% | 69.1% |
| 12:00 | 68 | 0.2500 | 0.2694 | 0.2547 | 77.9% | 72.1% |
| 13:00 | 68 | 0.2500 | 0.2618 | 0.2515 | 85.3% | 72.1% |
| 14:00 | 68 | 0.2500 | 0.2566 | 0.2529 | 89.7% | 66.2% |
| 15:00 | 17 | 0.2500 | 0.2996 | 0.2532 | 76.5% | 52.9% |

### By group

| Group | Forecasts | Coin | Same time of day | Same kind of morning | Inside 90% range | Ended above |
|---|---|---|---|---|---|---|
| market | 48 | 0.2500 | 0.2651 | 0.2506 | 66.7% | 72.9% |
| panel | 240 | 0.2500 | 0.2759 | 0.2660 | 80.0% | 70.4% |
| under | 120 | 0.2500 | 0.2707 | 0.2597 | 86.7% | 64.2% |

### Would the shares have made money the same day?

Paper check, not a trade: at the day's FIRST run (just after the open), buy whole shares for about Rs 5,000 of each, sell at the 15:15 price, after Upstox's intraday charges (slippage not included).

- Under-list shares: 12 of 20 buys made money (60%); net -Rs 126.23 on Rs 99,228.75 bought in all.
- Large companies: 24 of 40 buys made money (60%); net Rs 318.59 on Rs 1,68,285.05 bought in all.
- Market ETFs: 6 of 8 buys made money (75%); net Rs 87.67 on Rs 37,614.18 bought in all.
- Over every forecast (all hours): the forecasts gave 26.3% on average for a profit after charges; 49.5% made one.

| Profit chance said | Forecasts | Average said | Actually made money |
|---|---|---|---|
| 0% to 20% | 99 | 13.0% | 43.4% |
| 20% to 35% | 226 | 27.2% | 50.4% |
| 35% to 50% | 82 | 39.4% | 53.7% |
| 50% to 65% | 1 | 52.5% | 100.0% |

### Does "x% chance" come true x% of the time? (same-time-of-day model)

| Chance said | Forecasts | Average said | Actually ended above |
|---|---|---|---|
| 0% to 35% | 28 | 31.2% | 75.0% |
| 35% to 45% | 136 | 40.7% | 66.2% |
| 45% to 55% | 199 | 49.2% | 69.3% |
| 55% to 65% | 43 | 59.2% | 74.4% |
| 65% to 100% | 2 | 73.7% | 0.0% |

## Day log (newest first)

### 2026-10-29 (Thursday)

- 102 forecasts from 6 sealed runs; 80.4% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2632, same kind of morning 0.2650. Inside ranges: middle half 37.3%, 90% 85.3%.
- NIFTYBEES: at 09:20 Rs 259.54 -> Rs 262.04 at 15:15 (said 47% up); at 10:20 Rs 260.35 -> Rs 262.04 at 15:15 (said 46% up); at 11:20 Rs 260.90 -> Rs 262.04 at 15:15 (said 46% up); at 12:20 Rs 260.91 -> Rs 262.04 at 15:15 (said 47% up); at 13:20 Rs 260.81 -> Rs 262.04 at 15:15 (said 63% up); at 14:20 Rs 261.14 -> Rs 262.04 at 15:15 (said 59% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 3 of 5 made money after charges, net Rs 140.89 (SBC +Rs 51.72; DHANBANK +Rs 108.76; CANHLIFE +Rs 31.35; IDFCFIRSTB -Rs 10.80; GEOJITFSL -Rs 40.14).
- Outside the 90% range: BANKBEES from Rs 564.70 at 13:20 to Rs 569.12 (90% range Rs 562.60-Rs 566.85); BANKBEES from Rs 561.47 at 09:20 to Rs 569.12 (90% range Rs 556.25-Rs 565.00); BANKBEES from Rs 564.37 at 11:20 to Rs 569.12 (90% range Rs 561.40-Rs 567.10).
- Market reason (noted 2026-10-29 20:15): Sensex rose about 900 points (1.24%) to 74,151 and Nifty 1.05% to 22,937 after the US Fed held rates, hopes of a long-term capital gains tax cut grew, and foreign investors resumed buying. (source: https://www.kotakneo.com/news/market-news/sensex-nifty-50-close-higher-on-positive-developments/)

### 2026-10-28 (Wednesday)

- 102 forecasts from 6 sealed runs; 72.5% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2899, same kind of morning 0.2812. Inside ranges: middle half 30.4%, 90% 75.5%.
- NIFTYBEES: at 09:20 Rs 257.66 -> Rs 259.45 at 15:15 (said 47% up); at 10:20 Rs 257.06 -> Rs 259.45 at 15:15 (said 46% up); at 11:20 Rs 258.22 -> Rs 259.45 at 15:15 (said 46% up); at 12:20 Rs 258.64 -> Rs 259.45 at 15:15 (said 46% up); at 13:20 Rs 259.20 -> Rs 259.45 at 15:15 (said 63% up); at 14:20 Rs 259.45 -> Rs 259.45 at 15:15 (said 61% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 4 of 5 made money after charges, net Rs 219.63 (SBC -Rs 86.18; DHANBANK +Rs 65.35; CANHLIFE +Rs 43.87; IDFCFIRSTB +Rs 69.18; BLSE +Rs 127.41).
- Outside the 90% range: SUNPHARMA from Rs 1,737.10 at 10:20 to Rs 1,762.00 (90% range Rs 1,716.60-Rs 1,748.25); NIFTYBEES from Rs 257.06 at 10:20 to Rs 259.45 (90% range Rs 255.25-Rs 258.25); BANKBEES from Rs 556.80 at 10:20 to Rs 561.71 (90% range Rs 553.05-Rs 559.30).
- Market reason (noted 2026-10-28 16:38): Sensex fell about 353 points (0.48%) and Nifty 0.22% to 22,699 after a volatile day (Sensex down 995 intraday); IT fell over 3% on AI-disruption worries, with reports of possible new US strikes on Iran, higher crude and caution before the US Fed weighing. (source: https://www.business-standard.com/markets/news/stock-market-live-oct-28-nse-bse-sensex-today-nifty-gift-nifty-us-iran-tension-iran-strikes-brent-crude-ipos-jio-listing-jio-share-price-it-stocks-maruti-share-price-q1-result-today-share-market-today-126102800114_1.html)

### 2026-10-27 (Tuesday)

- 119 forecasts from 7 sealed runs; 58.8% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2591, same kind of morning 0.2489. Inside ranges: middle half 42.9%, 90% 89.1%.
- NIFTYBEES: at 09:20 Rs 258.55 -> Rs 259.43 at 15:15 (said 47% up); at 10:20 Rs 259.57 -> Rs 259.43 at 15:15 (said 47% up); at 11:20 Rs 259.53 -> Rs 259.43 at 15:15 (said 47% up); at 12:20 Rs 259.66 -> Rs 259.43 at 15:15 (said 47% up); at 13:20 Rs 259.11 -> Rs 259.43 at 15:15 (said 61% up); at 14:20 Rs 258.67 -> Rs 259.43 at 15:15 (said 59% up); at 15:14 Rs 259.54 -> Rs 259.43 at 15:15 (said 71% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 4 of 5 made money after charges, net Rs 196.68 (MUFIN -Rs 24.32; SBC +Rs 104.90; SOUTHBANK +Rs 27.89; DHANBANK +Rs 49.18; CCAVENUE +Rs 39.03).
- Outside the 90% range: RELIANCE from Rs 1,190.70 at 14:20 to Rs 1,202.10 (90% range Rs 1,186.60-Rs 1,196.70); DHANBANK from Rs 31.55 at 15:14 to Rs 31.31 (90% range Rs 31.40-Rs 31.85); BHARTIARTL from Rs 1,918.70 at 09:20 to Rs 1,972.00 (90% range Rs 1,889.15-Rs 1,952.00).

### 2026-10-26 (Monday)

- 85 forecasts from 5 sealed runs; 64.7% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2844, same kind of morning 0.2554. Inside ranges: middle half 28.2%, 90% 68.2%.
- NIFTYBEES: at 10:03 Rs 258.63 -> Rs 259.40 at 15:15 (said 47% up); at 11:40 Rs 257.62 -> Rs 259.40 at 15:15 (said 44% up); at 12:20 Rs 258.02 -> Rs 259.40 at 15:15 (said 47% up); at 13:20 Rs 258.67 -> Rs 259.40 at 15:15 (said 61% up); at 14:20 Rs 259.17 -> Rs 259.40 at 15:15 (said 59% up).
- Under-list shares bought at the 10:03 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 683.43 (MUFIN -Rs 29.64; SBC -Rs 4.92; SOUTHBANK -Rs 26.64; DHANBANK -Rs 646.84; CCAVENUE +Rs 24.61).
- Outside the 90% range: DHANBANK from Rs 34.71 at 13:20 to Rs 31.17 (90% range Rs 34.45-Rs 35.30); DHANBANK from Rs 33.62 at 14:20 to Rs 31.17 (90% range Rs 33.35-Rs 34.15); DHANBANK from Rs 34.74 at 11:40 to Rs 31.17 (90% range Rs 34.30-Rs 35.80).
- Market reason (noted 2026-10-26 17:07): Sensex rose about 483 points (0.66%) and Nifty about 0.68% in a choppy session, ending a four-day losing streak; metal and pharma shares led, while high crude prices and geopolitical worries kept gains measured. (source: https://www.business-standard.com/markets/news/stock-market-live-october-26-nse-bse-sensex-today-nifty50-gift-nifty-brent-crude-oil-prices-eaa-india-ipo-126102600053_1.html)

---

Education and tooling, not financial advice. Most people who day trade lose money.
