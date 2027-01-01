# What the live forecasts have learned (EXP-18)

Written by `python3 tools/live.py learn` from `forward/` (do not edit by hand: add the day's market reason with `python3 tools/live.py note`). Updated 2027-01-01 15:50 IST.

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

47 graded trading days, 4790 forecasts; 51.6% of the 15:15 prices ended above the price at forecast time.

| Model | Brier (lower is better) | Better than the coin per day | t over days | Calls "up" right | Calls "down" right | Verdict |
|---|---|---|---|---|---|---|
| Coin (always 50%) | 0.2500 | - | - | - | - | baseline |
| Same time of day, last 60 sessions | 0.2546 | -0.0047 | -2.57 | 53% of 835 | 50% of 1351 | no edge over the coin (t -2.57 over 47 days) |
| Same kind of morning | 0.2547 | -0.0048 | -3.04 | 53% of 1042 | 48% of 1391 | no edge over the coin (t -3.04 over 47 days) |

Ranges: 47.3% of 15:15 prices landed inside the middle-half range (should be about 50%) and 84.8% inside the 90% range (should be about 90%). To hold 90%, the 90% ranges would have needed to be 1.21x as wide (1.0 = right; measurement only). Verdict: not honest.

### By hour of the forecast

| Hour | Forecasts | Coin | Same time of day | Same kind of morning | Inside 90% range | Ended above |
|---|---|---|---|---|---|---|
| 9:00 | 780 | 0.2500 | 0.2561 | 0.2549 | 86.2% | 50.8% |
| 10:00 | 799 | 0.2500 | 0.2554 | 0.2559 | 83.7% | 49.8% |
| 11:00 | 799 | 0.2500 | 0.2555 | 0.2569 | 84.5% | 48.8% |
| 12:00 | 799 | 0.2500 | 0.2554 | 0.2557 | 82.4% | 52.8% |
| 13:00 | 799 | 0.2500 | 0.2562 | 0.2553 | 84.5% | 54.3% |
| 14:00 | 797 | 0.2500 | 0.2482 | 0.2497 | 87.8% | 53.3% |
| 15:00 | 17 | 0.2500 | 0.2996 | 0.2532 | 76.5% | 52.9% |

### By group

| Group | Forecasts | Coin | Same time of day | Same kind of morning | Inside 90% range | Ended above |
|---|---|---|---|---|---|---|
| market | 563 | 0.2500 | 0.2561 | 0.2541 | 81.9% | 59.9% |
| panel | 2820 | 0.2500 | 0.2552 | 0.2557 | 84.8% | 52.8% |
| under | 1407 | 0.2500 | 0.2528 | 0.2530 | 86.0% | 46.0% |

### Would the shares have made money the same day?

Paper check, not a trade: at the day's FIRST run (just after the open), buy whole shares for about Rs 5,000 of each, sell at the 15:15 price, after Upstox's intraday charges (slippage not included).

- Under-list shares: 95 of 233 buys made money (41%); net -Rs 3,996.24 on Rs 11,53,646.40 bought in all.
- Large companies: 184 of 470 buys made money (39%); net -Rs 3,844.45 on Rs 20,15,174.30 bought in all.
- Market ETFs: 43 of 94 buys made money (46%); net -Rs 478.28 on Rs 4,44,191.96 bought in all.
- Over every forecast (all hours): the forecasts gave 31.4% on average for a profit after charges; 34.3% made one.

| Profit chance said | Forecasts | Average said | Actually made money |
|---|---|---|---|
| 0% to 20% | 400 | 14.5% | 31.5% |
| 20% to 35% | 2638 | 28.1% | 32.8% |
| 35% to 50% | 1733 | 40.0% | 37.3% |
| 50% to 65% | 19 | 52.0% | 31.6% |

### Does "x% chance" come true x% of the time? (same-time-of-day model)

| Chance said | Forecasts | Average said | Actually ended above |
|---|---|---|---|
| 0% to 35% | 142 | 32.1% | 48.6% |
| 35% to 45% | 1209 | 41.0% | 50.1% |
| 45% to 55% | 2604 | 49.9% | 52.0% |
| 55% to 65% | 783 | 58.4% | 53.6% |
| 65% to 100% | 52 | 67.7% | 46.2% |

## Day log (newest first)

### 2027-01-01 (Friday)

- 102 forecasts from 6 sealed runs; 55.9% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2514, same kind of morning 0.2591. Inside ranges: middle half 67.6%, 90% 93.1%.
- NIFTYBEES: at 09:20 Rs 287.41 -> Rs 289.26 at 15:15 (said 58% up); at 10:20 Rs 288.42 -> Rs 289.26 at 15:15 (said 61% up); at 11:20 Rs 289.09 -> Rs 289.26 at 15:15 (said 53% up); at 12:20 Rs 289.15 -> Rs 289.26 at 15:15 (said 58% up); at 13:20 Rs 289.29 -> Rs 289.26 at 15:15 (said 68% up); at 14:20 Rs 288.60 -> Rs 289.26 at 15:15 (said 63% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 3 of 5 made money after charges, net Rs 555.46 (IOC -Rs 15.10; SYNCOMF +Rs 376.89; SOUTHBANK +Rs 26.74; BEPL -Rs 19.70; GHCLTEXTIL +Rs 186.63).
- Outside the 90% range: SYNCOMF from Rs 29.47 at 11:20 to Rs 31.04 (90% range Rs 28.85-Rs 29.95); SYNCOMF from Rs 29.56 at 12:20 to Rs 31.04 (90% range Rs 29.05-Rs 30.15); SUNPHARMA from Rs 2,123.90 at 13:20 to Rs 2,147.90 (90% range Rs 2,109.80-Rs 2,141.80).

### 2026-12-31 (Thursday)

- 102 forecasts from 6 sealed runs; 78.4% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2407, same kind of morning 0.2456. Inside ranges: middle half 53.9%, 90% 91.2%.
- NIFTYBEES: at 09:20 Rs 285.72 -> Rs 288.10 at 15:15 (said 56% up); at 10:20 Rs 286.60 -> Rs 288.10 at 15:15 (said 59% up); at 11:20 Rs 286.45 -> Rs 288.10 at 15:15 (said 53% up); at 12:20 Rs 286.35 -> Rs 288.10 at 15:15 (said 58% up); at 13:20 Rs 288.07 -> Rs 288.10 at 15:15 (said 68% up); at 14:20 Rs 287.61 -> Rs 288.10 at 15:15 (said 61% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net Rs 50.01 (ONEPOINT -Rs 89.86; GHCLTEXTIL +Rs 146.33; SOUTHBANK -Rs 63.70; CANHLIFE +Rs 122.95; IRISDOREME -Rs 65.71).
- Outside the 90% range: ONEPOINT from Rs 52.59 at 14:20 to Rs 50.07 (90% range Rs 51.85-Rs 53.95); ONEPOINT from Rs 51.60 at 13:20 to Rs 50.07 (90% range Rs 50.85-Rs 53.35); GHCLTEXTIL from Rs 125.60 at 13:20 to Rs 130.04 (90% range Rs 123.05-Rs 128.35).

### 2026-12-30 (Wednesday)

- 101 forecasts from 6 sealed runs; 17.8% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2736, same kind of morning 0.2703. Inside ranges: middle half 33.7%, 90% 71.3%.
- NIFTYBEES: at 09:20 Rs 289.54 -> Rs 285.96 at 15:15 (said 56% up); at 10:20 Rs 290.07 -> Rs 285.96 at 15:15 (said 59% up); at 11:20 Rs 288.14 -> Rs 285.96 at 15:15 (said 53% up); at 12:20 Rs 287.75 -> Rs 285.96 at 15:15 (said 58% up); at 13:20 Rs 286.49 -> Rs 285.96 at 15:15 (said 69% up); at 14:20 Rs 286.24 -> Rs 285.96 at 15:15 (said 63% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 0 of 4 made money after charges, net -Rs 777.44 (ONEPOINT -Rs 251.07; SOUTHBANK -Rs 262.01; GHCLTEXTIL -Rs 169.79; BEPL -Rs 94.57).
- Outside the 90% range: SOUTHBANK from Rs 48.48 at 10:20 to Rs 46.31 (90% range Rs 47.40-Rs 49.70); SOUTHBANK from Rs 47.12 at 14:20 to Rs 46.31 (90% range Rs 46.70-Rs 47.60); SOUTHBANK from Rs 48.75 at 09:20 to Rs 46.31 (90% range Rs 47.35-Rs 50.50).

### 2026-12-29 (Tuesday)

- 102 forecasts from 6 sealed runs; 27.5% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2370, same kind of morning 0.2362. Inside ranges: middle half 59.8%, 90% 95.1%.
- NIFTYBEES: at 09:20 Rs 288.92 -> Rs 287.44 at 15:15 (said 56% up); at 10:20 Rs 288.90 -> Rs 287.44 at 15:15 (said 59% up); at 11:20 Rs 288.40 -> Rs 287.44 at 15:15 (said 53% up); at 12:20 Rs 287.70 -> Rs 287.44 at 15:15 (said 58% up); at 13:20 Rs 287.15 -> Rs 287.44 at 15:15 (said 68% up); at 14:20 Rs 287.08 -> Rs 287.44 at 15:15 (said 61% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 821.98 (ONEPOINT -Rs 726.49; SOUTHBANK +Rs 57.40; TNPETRO -Rs 65.39; GHCLTEXTIL -Rs 27.28; SAIL -Rs 60.22).
- Outside the 90% range: ONEPOINT from Rs 69.67 at 10:20 to Rs 62.81 (90% range Rs 67.90-Rs 72.20); ONEPOINT from Rs 73.31 at 09:20 to Rs 62.81 (90% range Rs 70.20-Rs 76.25); ONEPOINT from Rs 64.19 at 14:20 to Rs 62.81 (90% range Rs 63.35-Rs 65.85).
- Market reason (noted 2026-12-29 16:42): Sensex fell 337 points (0.41%) to 82,181.98 and Nifty 115 (0.46%) to 25,274.85; banks and Reliance dragged. An analyst cited crude near USD 91, a weaker rupee, monthly F&O expiry swings and weak global cues. (source: https://www.business-standard.com/amp/markets/news/stock-market-live-december-29-nse-bse-sensex-today-nifty50-gift-nifty-us-cuba-deal-ipo-today-126122900058_1.html)

### 2026-12-28 (Monday)

- 102 forecasts from 6 sealed runs; 64.7% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2488, same kind of morning 0.2503. Inside ranges: middle half 57.8%, 90% 88.2%.
- NIFTYBEES: at 09:20 Rs 287.78 -> Rs 289.08 at 15:15 (said 56% up); at 10:20 Rs 288.95 -> Rs 289.08 at 15:15 (said 59% up); at 11:20 Rs 289.48 -> Rs 289.08 at 15:15 (said 54% up); at 12:20 Rs 288.79 -> Rs 289.08 at 15:15 (said 56% up); at 13:20 Rs 289.00 -> Rs 289.08 at 15:15 (said 68% up); at 14:20 Rs 288.50 -> Rs 289.08 at 15:15 (said 61% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 4 of 5 made money after charges, net -Rs 615.70 (ONEPOINT -Rs 904.56; ARFIN +Rs 114.46; SOUTHBANK +Rs 58.13; IDFCFIRSTB +Rs 100.97; CANHLIFE +Rs 15.30).
- Outside the 90% range: ONEPOINT from Rs 92.75 at 12:20 to Rs 75.92 (90% range Rs 91.60-Rs 96.25); ONEPOINT from Rs 92.52 at 13:20 to Rs 75.92 (90% range Rs 91.25-Rs 95.60); ONEPOINT from Rs 90.33 at 14:20 to Rs 75.92 (90% range Rs 89.15-Rs 92.70).
- Market reason (noted 2026-12-28 18:22): Sensex rose 339.88 points (0.41%) to 82,519.08 and Nifty 110.25 (0.44%) to 25,390.65, recovering from early losses as IT, realty and banking shares gained, despite US-China chip-export tensions and high US bond yields; smallcaps lagged. (source: https://www.indiatoday.in/business/market/story/closing-bell-sensex-ends-296-points-higher-nifty-above-25300-yes-bank-up-8-3070072-2026-12-28)

### 2026-12-24 (Thursday)

- 101 forecasts from 6 sealed runs; 48.5% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2591, same kind of morning 0.2561. Inside ranges: middle half 49.5%, 90% 91.1%.
- NIFTYBEES: at 09:20 Rs 290.21 -> Rs 288.40 at 15:15 (said 56% up); at 10:20 Rs 289.32 -> Rs 288.40 at 15:15 (said 59% up); at 11:20 Rs 289.37 -> Rs 288.40 at 15:15 (said 54% up); at 12:20 Rs 289.16 -> Rs 288.40 at 15:15 (said 56% up); at 13:20 Rs 289.25 -> Rs 288.40 at 15:15 (said 68% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 3 of 5 made money after charges, net Rs 345.72 (ONEPOINT -Rs 48.98; MANAKCOAT +Rs 296.82; ARFIN -Rs 0.72; SOUTHBANK +Rs 3.47; ESAFSFB +Rs 95.13).
- Outside the 90% range: ITC from Rs 298.15 at 13:20 to Rs 295.75 (90% range Rs 296.55-Rs 303.35); ITC from Rs 301.70 at 09:20 to Rs 295.75 (90% range Rs 296.95-Rs 309.20); ITC from Rs 299.40 at 11:20 to Rs 295.75 (90% range Rs 296.40-Rs 305.25).
- Market reason (noted 2026-12-24 17:51): Sensex fell about 780 points (nearly 1%) and Nifty 245.60 (0.96%) to 25,280.40; inflation worries, high US bond yields, crude swings and IT and FMCG losses of over 2% each drove broad selling. (source: https://www.thehindubusinessline.com/markets/sensex-nifty50-today-stock-market-live-updates-24th-december-2026/article71849509.ece)

### 2026-12-23 (Wednesday)

- 102 forecasts from 6 sealed runs; 48.0% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2646, same kind of morning 0.2641. Inside ranges: middle half 53.9%, 90% 91.2%.
- NIFTYBEES: at 09:20 Rs 290.25 -> Rs 290.40 at 15:15 (said 56% up); at 10:20 Rs 289.66 -> Rs 290.40 at 15:15 (said 59% up); at 11:20 Rs 289.55 -> Rs 290.40 at 15:15 (said 54% up); at 12:20 Rs 289.44 -> Rs 290.40 at 15:15 (said 56% up); at 13:20 Rs 290.45 -> Rs 290.40 at 15:15 (said 69% up); at 14:20 Rs 290.99 -> Rs 290.40 at 15:15 (said 63% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net -Rs 34.86 (ARFIN -Rs 87.25; ESAFSFB +Rs 121.51; SOUTHBANK -Rs 105.90; PNB -Rs 15.60; BEPL +Rs 52.38).
- Outside the 90% range: ITC from Rs 305.10 at 14:20 to Rs 302.60 (90% range Rs 303.80-Rs 307.25); ARFIN from Rs 118.92 at 13:20 to Rs 116.09 (90% range Rs 117.30-Rs 121.10); ARFIN from Rs 118.53 at 14:20 to Rs 116.09 (90% range Rs 117.10-Rs 121.05).
- Market reason (noted 2026-12-24 13:40): Sensex rose 133.77 points (0.16%) to 82,965.33 and Nifty 60.80 (0.24%) to 25,526 after a volatile day, ending two falls; banks, autos and FMCG supported the market, IT stocks fell and crude oil dropped over 3%. (source: https://www.kotakneo.com/news/market-news/closing-bell-23-december-2026-sensex-snaps-two-day-losing-streak-gains-134-points-nifty-above-25500/)

### 2026-12-22 (Tuesday)

- 102 forecasts from 6 sealed runs; 62.7% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2374, same kind of morning 0.2504. Inside ranges: middle half 43.1%, 90% 81.4%.
- NIFTYBEES: at 09:20 Rs 291.26 -> Rs 290.56 at 15:15 (said 56% up); at 10:20 Rs 290.44 -> Rs 290.56 at 15:15 (said 58% up); at 11:20 Rs 290.21 -> Rs 290.56 at 15:15 (said 53% up); at 12:20 Rs 289.55 -> Rs 290.56 at 15:15 (said 54% up); at 13:20 Rs 288.99 -> Rs 290.56 at 15:15 (said 68% up); at 14:20 Rs 289.62 -> Rs 290.56 at 15:15 (said 63% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 757.05 (SALSTEEL -Rs 175.66; ARFIN -Rs 240.22; ESAFSFB -Rs 127.61; SOUTHBANK -Rs 230.24; PNB +Rs 16.68).
- Outside the 90% range: PNB from Rs 139.14 at 14:20 to Rs 141.64 (90% range Rs 138.05-Rs 140.30); BANKBEES from Rs 646.34 at 14:20 to Rs 650.40 (90% range Rs 643.75-Rs 648.60); PNB from Rs 138.28 at 12:20 to Rs 141.64 (90% range Rs 136.30-Rs 140.15).
- Market reason (noted 2026-12-22 18:35): Sensex fell about 471 points (0.57%) to 82,806.55 and Nifty about 116 points (0.45%) to 25,446.30, a second straight loss; Brent crude near $91.65, a weak rupee and a US 10-year yield near 5% weighed, with Bharti Airtel and financials dragging and smallcaps down 1.15%. (source: https://univest.in/blogs/sensex-today-22-december-2026-sensex-nifty-close-lower-airtel-financials-drag)

### 2026-12-21 (Monday)

- 102 forecasts from 6 sealed runs; 29.4% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2521, same kind of morning 0.2438. Inside ranges: middle half 57.8%, 90% 92.2%.
- NIFTYBEES: at 09:20 Rs 292.54 -> Rs 291.80 at 15:15 (said 58% up); at 10:20 Rs 292.00 -> Rs 291.80 at 15:15 (said 59% up); at 11:20 Rs 292.33 -> Rs 291.80 at 15:15 (said 54% up); at 12:20 Rs 291.87 -> Rs 291.80 at 15:15 (said 54% up); at 13:20 Rs 292.10 -> Rs 291.80 at 15:15 (said 68% up); at 14:20 Rs 291.90 -> Rs 291.80 at 15:15 (said 63% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net -Rs 60.37 (SALSTEEL -Rs 37.56; ONEPOINT -Rs 18.30; ROTO +Rs 53.59; ARFIN +Rs 27.78; ESAFSFB -Rs 85.88).
- Outside the 90% range: ONEPOINT from Rs 97.75 at 11:20 to Rs 94.00 (90% range Rs 95.90-Rs 101.40); ONEPOINT from Rs 97.06 at 10:20 to Rs 94.00 (90% range Rs 95.25-Rs 100.80); ESAFSFB from Rs 39.81 at 13:20 to Rs 39.16 (90% range Rs 39.35-Rs 40.80).
- Market reason (noted 2026-12-21 18:01): Sensex fell about 377 points (0.45%) to 83,277.82 and Nifty about 166 points (0.65%) to 25,562.55; rising oil prices on Middle East tensions and a 4.3% slide in PSU bank stocks led the fall, with midcaps and smallcaps also lower. (source: https://www.kotakneo.com/news/market-news/closing-bell-21-december-2026-domestic-and-global-headwinds-pull-down-bse-sensex-and-nifty-50-in-todays-trade/)

### 2026-12-18 (Friday)

- 102 forecasts from 6 sealed runs; 69.6% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2435, same kind of morning 0.2499. Inside ranges: middle half 59.8%, 90% 92.2%.
- NIFTYBEES: at 09:20 Rs 292.17 -> Rs 294.38 at 15:15 (said 56% up); at 10:20 Rs 292.80 -> Rs 294.38 at 15:15 (said 58% up); at 11:20 Rs 293.84 -> Rs 294.38 at 15:15 (said 53% up); at 12:20 Rs 293.42 -> Rs 294.38 at 15:15 (said 53% up); at 13:20 Rs 293.60 -> Rs 294.38 at 15:15 (said 68% up); at 14:20 Rs 293.81 -> Rs 294.38 at 15:15 (said 61% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 0 of 5 made money after charges, net -Rs 233.48 (SALSTEEL -Rs 44.71; ONEPOINT -Rs 46.56; MAHABANK -Rs 5.51; ROTO -Rs 91.52; ESAFSFB -Rs 45.18).
- Outside the 90% range: SUNPHARMA from Rs 2,077.50 at 09:20 to Rs 2,166.20 (90% range Rs 2,049.00-Rs 2,120.85); SUNPHARMA from Rs 2,113.60 at 10:20 to Rs 2,166.20 (90% range Rs 2,086.55-Rs 2,140.20); SBIN from Rs 1,079.90 at 10:20 to Rs 1,104.80 (90% range Rs 1,065.75-Rs 1,094.40).

### 2026-12-17 (Thursday)

- 102 forecasts from 6 sealed runs; 57.8% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2484, same kind of morning 0.2500. Inside ranges: middle half 57.8%, 90% 87.3%.
- NIFTYBEES: at 09:20 Rs 291.60 -> Rs 292.60 at 15:15 (said 56% up); at 10:20 Rs 291.90 -> Rs 292.60 at 15:15 (said 58% up); at 11:20 Rs 291.95 -> Rs 292.60 at 15:15 (said 53% up); at 12:20 Rs 292.60 -> Rs 292.60 at 15:15 (said 54% up); at 13:20 Rs 292.38 -> Rs 292.60 at 15:15 (said 68% up); at 14:20 Rs 292.80 -> Rs 292.60 at 15:15 (said 61% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net -Rs 78.25 (SALSTEEL -Rs 61.53; GHCLTEXTIL +Rs 64.03; ONEPOINT +Rs 6.65; MAHABANK -Rs 22.54; ROTO -Rs 64.86).
- Outside the 90% range: ITC from Rs 300.00 at 14:20 to Rs 303.20 (90% range Rs 298.65-Rs 301.35); ITC from Rs 297.65 at 13:20 to Rs 303.20 (90% range Rs 296.05-Rs 300.30); ITC from Rs 293.10 at 11:20 to Rs 303.20 (90% range Rs 290.15-Rs 298.35).

### 2026-12-16 (Wednesday)

- 102 forecasts from 6 sealed runs; 31.4% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2439, same kind of morning 0.2489. Inside ranges: middle half 41.2%, 90% 79.4%.
- NIFTYBEES: at 09:20 Rs 294.76 -> Rs 293.33 at 15:15 (said 58% up); at 10:20 Rs 294.16 -> Rs 293.33 at 15:15 (said 59% up); at 11:20 Rs 294.20 -> Rs 293.33 at 15:15 (said 54% up); at 12:20 Rs 293.36 -> Rs 293.33 at 15:15 (said 56% up); at 13:20 Rs 293.85 -> Rs 293.33 at 15:15 (said 69% up); at 14:20 Rs 293.08 -> Rs 293.33 at 15:15 (said 61% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 597.30 (SBC +Rs 43.70; SALSTEEL -Rs 237.42; ONEPOINT -Rs 45.02; MAHABANK -Rs 199.10; ROTO -Rs 159.46).
- Outside the 90% range: SBIN from Rs 1,114.50 at 09:20 to Rs 1,076.80 (90% range Rs 1,098.80-Rs 1,133.75); SBIN from Rs 1,100.40 at 10:20 to Rs 1,076.80 (90% range Rs 1,087.70-Rs 1,115.15); LT from Rs 4,344.60 at 12:20 to Rs 4,290.00 (90% range Rs 4,311.45-Rs 4,385.85).

### 2026-12-15 (Tuesday)

- 102 forecasts from 6 sealed runs; 38.2% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2596, same kind of morning 0.2582. Inside ranges: middle half 60.8%, 90% 85.3%.
- NIFTYBEES: at 09:20 Rs 296.41 -> Rs 295.71 at 15:15 (said 59% up); at 10:20 Rs 295.10 -> Rs 295.71 at 15:15 (said 58% up); at 11:20 Rs 295.23 -> Rs 295.71 at 15:15 (said 54% up); at 12:20 Rs 295.40 -> Rs 295.71 at 15:15 (said 54% up); at 13:20 Rs 296.52 -> Rs 295.71 at 15:15 (said 69% up); at 14:20 Rs 295.96 -> Rs 295.71 at 15:15 (said 63% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 251.56 (SBC -Rs 123.80; ONEPOINT +Rs 23.05; MAHABANK -Rs 29.33; ROTO -Rs 117.69; SOUTHBANK -Rs 3.79).
- Outside the 90% range: SUNPHARMA from Rs 2,002.30 at 12:20 to Rs 2,037.60 (90% range Rs 1,986.95-Rs 2,016.90); SUNPHARMA from Rs 1,999.90 at 11:20 to Rs 2,037.60 (90% range Rs 1,976.85-Rs 2,017.90); SUNPHARMA from Rs 1,994.60 at 10:20 to Rs 2,037.60 (90% range Rs 1,969.10-Rs 2,016.50).

### 2026-12-14 (Monday)

- 102 forecasts from 6 sealed runs; 50.0% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2478, same kind of morning 0.2468. Inside ranges: middle half 61.8%, 90% 95.1%.
- NIFTYBEES: at 09:20 Rs 296.10 -> Rs 294.93 at 15:15 (said 59% up); at 10:20 Rs 296.07 -> Rs 294.93 at 15:15 (said 59% up); at 11:20 Rs 295.33 -> Rs 294.93 at 15:15 (said 54% up); at 12:20 Rs 294.49 -> Rs 294.93 at 15:15 (said 53% up); at 13:20 Rs 294.85 -> Rs 294.93 at 15:15 (said 68% up); at 14:20 Rs 294.65 -> Rs 294.93 at 15:15 (said 63% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net Rs 64.26 (IOC -Rs 72.19; MAHABANK -Rs 45.70; LEMONTREE -Rs 81.08; SBC +Rs 281.89; RBA -Rs 18.66).
- Outside the 90% range: SBC from Rs 77.58 at 12:20 to Rs 80.64 (90% range Rs 76.60-Rs 78.90); SBC from Rs 76.74 at 11:20 to Rs 80.64 (90% range Rs 75.50-Rs 78.45); SBC from Rs 76.73 at 10:20 to Rs 80.64 (90% range Rs 75.55-Rs 78.50).
- Market reason (noted 2026-12-14 16:38): Sensex settled flat at 84,602.55 (-3) and Nifty at 25,931.50 (+10) after a narrow session, having been lower near the close; FMCG and PSU bank indices fell most, realty and pharma rose. A PL Capital analyst cited profit booking after the recent rally. (source: https://www.business-standard.com/markets/news/stock-market-live-december-14-nse-bse-sensex-today-nifty50-gift-nifty-crude-oil-prices-oyo-ipo-today-126121400075_1.html)

### 2026-12-11 (Friday)

- 102 forecasts from 6 sealed runs; 72.5% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2631, same kind of morning 0.2521. Inside ranges: middle half 41.2%, 90% 83.3%.
- NIFTYBEES: at 09:20 Rs 292.64 -> Rs 295.81 at 15:15 (said 58% up); at 10:20 Rs 293.41 -> Rs 295.81 at 15:15 (said 58% up); at 11:20 Rs 293.05 -> Rs 295.81 at 15:15 (said 53% up); at 12:20 Rs 293.80 -> Rs 295.81 at 15:15 (said 51% up); at 13:20 Rs 295.45 -> Rs 295.81 at 15:15 (said 66% up); at 14:20 Rs 296.07 -> Rs 295.81 at 15:15 (said 63% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net -Rs 6.70 (IOC -Rs 24.44; MAHABANK +Rs 69.68; LEMONTREE -Rs 21.48; SBC +Rs 30.74; RBA -Rs 61.20).
- Outside the 90% range: MAHABANK from Rs 103.77 at 12:20 to Rs 106.71 (90% range Rs 102.75-Rs 105.05); MAHABANK from Rs 102.97 at 11:20 to Rs 106.71 (90% range Rs 101.60-Rs 105.00); MAHABANK from Rs 102.63 at 10:20 to Rs 106.71 (90% range Rs 100.85-Rs 105.00).

### 2026-12-10 (Thursday)

- 102 forecasts from 6 sealed runs; 20.6% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2668, same kind of morning 0.2756. Inside ranges: middle half 49.0%, 90% 86.3%.
- NIFTYBEES: at 09:20 Rs 296.00 -> Rs 294.10 at 15:15 (said 59% up); at 10:20 Rs 295.25 -> Rs 294.10 at 15:15 (said 59% up); at 11:20 Rs 295.22 -> Rs 294.10 at 15:15 (said 54% up); at 12:20 Rs 295.16 -> Rs 294.10 at 15:15 (said 53% up); at 13:20 Rs 294.69 -> Rs 294.10 at 15:15 (said 68% up); at 14:20 Rs 293.94 -> Rs 294.10 at 15:15 (said 63% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 244.24 (IOC -Rs 128.35; MAHABANK -Rs 10.17; LEMONTREE -Rs 49.46; SBC +Rs 6.56; RBA -Rs 62.82).
- Outside the 90% range: RELIANCE from Rs 1,298.70 at 13:20 to Rs 1,278.80 (90% range Rs 1,289.85-Rs 1,315.10); RELIANCE from Rs 1,303.20 at 12:20 to Rs 1,278.80 (90% range Rs 1,291.25-Rs 1,320.05); RELIANCE from Rs 1,309.40 at 10:20 to Rs 1,278.80 (90% range Rs 1,292.00-Rs 1,327.55).

### 2026-12-09 (Wednesday)

- 102 forecasts from 6 sealed runs; 58.8% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2631, same kind of morning 0.2643. Inside ranges: middle half 47.1%, 90% 95.1%.
- NIFTYBEES: at 09:20 Rs 296.24 -> Rs 296.02 at 15:15 (said 59% up); at 10:20 Rs 296.28 -> Rs 296.02 at 15:15 (said 59% up); at 11:20 Rs 296.00 -> Rs 296.02 at 15:15 (said 53% up); at 12:20 Rs 295.81 -> Rs 296.02 at 15:15 (said 51% up); at 13:20 Rs 295.61 -> Rs 296.02 at 15:15 (said 66% up); at 14:20 Rs 295.40 -> Rs 296.02 at 15:15 (said 61% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 4 of 5 made money after charges, net Rs 208.60 (IOC +Rs 33.61; MAHABANK +Rs 111.18; LEMONTREE -Rs 25.79; SBC +Rs 8.63; RBA +Rs 80.97).
- Outside the 90% range: BHARTIARTL from Rs 2,057.40 at 10:20 to Rs 2,013.00 (90% range Rs 2,034.25-Rs 2,078.50); TCS from Rs 2,729.80 at 14:20 to Rs 2,708.00 (90% range Rs 2,715.35-Rs 2,752.75); IOC from Rs 147.53 at 14:20 to Rs 148.50 (90% range Rs 146.90-Rs 148.25).

### 2026-12-08 (Tuesday)

- 102 forecasts from 6 sealed runs; 25.5% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2503, same kind of morning 0.2668. Inside ranges: middle half 60.8%, 90% 90.2%.
- NIFTYBEES: at 09:20 Rs 295.77 -> Rs 296.32 at 15:15 (said 58% up); at 10:20 Rs 297.20 -> Rs 296.32 at 15:15 (said 59% up); at 11:20 Rs 298.07 -> Rs 296.32 at 15:15 (said 53% up); at 12:20 Rs 297.16 -> Rs 296.32 at 15:15 (said 51% up); at 13:20 Rs 296.90 -> Rs 296.32 at 15:15 (said 66% up); at 14:20 Rs 296.73 -> Rs 296.32 at 15:15 (said 61% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 187.47 (IOC -Rs 28.36; MAHABANK +Rs 25.77; LEMONTREE -Rs 74.38; SBC -Rs 29.48; RBA -Rs 81.02).
- Outside the 90% range: INFY from Rs 1,251.80 at 13:20 to Rs 1,238.50 (90% range Rs 1,244.90-Rs 1,269.45); INFY from Rs 1,247.60 at 14:20 to Rs 1,238.50 (90% range Rs 1,241.40-Rs 1,258.85); ITC from Rs 306.20 at 11:20 to Rs 302.90 (90% range Rs 303.50-Rs 310.80).

### 2026-12-07 (Monday)

- 102 forecasts from 6 sealed runs; 81.4% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2682, same kind of morning 0.2678. Inside ranges: middle half 54.9%, 90% 89.2%.
- NIFTYBEES: at 09:20 Rs 294.15 -> Rs 295.10 at 15:15 (said 56% up); at 10:20 Rs 293.64 -> Rs 295.10 at 15:15 (said 58% up); at 11:20 Rs 294.36 -> Rs 295.10 at 15:15 (said 51% up); at 12:20 Rs 293.40 -> Rs 295.10 at 15:15 (said 51% up); at 13:20 Rs 293.94 -> Rs 295.10 at 15:15 (said 64% up); at 14:20 Rs 293.82 -> Rs 295.10 at 15:15 (said 59% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 3 of 5 made money after charges, net Rs 284.44 (IOC +Rs 4.34; MAHABANK -Rs 60.78; LEMONTREE -Rs 11.98; SBC +Rs 96.73; RBA +Rs 256.13).
- Outside the 90% range: RBA from Rs 92.50 at 13:20 to Rs 95.51 (90% range Rs 91.35-Rs 93.80); RBA from Rs 91.88 at 10:20 to Rs 95.51 (90% range Rs 89.10-Rs 93.30); RBA from Rs 92.71 at 12:20 to Rs 95.51 (90% range Rs 90.20-Rs 93.95).
- Market reason (noted 2026-12-07 15:35): Sensex ended a choppy session 468 points up on late buying and Nifty settled at 25,848, a second straight gain; IT, pharma, metal and consumer durables shares rose, while realty fell the most. (source: https://www.business-standard.com/markets/news/stock-market-live-december-7-nse-bse-sensex-today-nifty50-gift-nifty-crude-oil-prices-ipo-today-126120700064_1.html)

### 2026-12-04 (Friday)

- 102 forecasts from 6 sealed runs; 67.6% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2527, same kind of morning 0.2469. Inside ranges: middle half 51.0%, 90% 91.2%.
- NIFTYBEES: at 09:20 Rs 292.07 -> Rs 294.14 at 15:15 (said 54% up); at 10:19 Rs 293.00 -> Rs 294.14 at 15:15 (said 54% up); at 11:05 Rs 293.70 -> Rs 294.14 at 15:15 (said 49% up); at 12:20 Rs 293.34 -> Rs 294.14 at 15:15 (said 49% up); at 13:20 Rs 293.61 -> Rs 294.14 at 15:15 (said 64% up); at 14:20 Rs 293.70 -> Rs 294.14 at 15:15 (said 58% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net Rs 21.67 (IOC +Rs 64.08; MAHABANK +Rs 95.45; LEMONTREE -Rs 65.06; SBC -Rs 58.22; RBA -Rs 14.58).
- Outside the 90% range: SBC from Rs 72.08 at 14:20 to Rs 71.08 (90% range Rs 71.50-Rs 72.85); BANKBEES from Rs 652.09 at 09:20 to Rs 666.00 (90% range Rs 644.60-Rs 661.05); SBC from Rs 72.05 at 13:20 to Rs 71.08 (90% range Rs 71.25-Rs 73.30).

### 2026-12-03 (Thursday)

- 102 forecasts from 6 sealed runs; 43.1% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2359, same kind of morning 0.2390. Inside ranges: middle half 67.6%, 90% 94.1%.
- NIFTYBEES: at 09:20 Rs 294.35 -> Rs 292.75 at 15:15 (said 56% up); at 10:20 Rs 292.54 -> Rs 292.75 at 15:15 (said 54% up); at 11:20 Rs 293.00 -> Rs 292.75 at 15:15 (said 51% up); at 12:20 Rs 291.70 -> Rs 292.75 at 15:15 (said 49% up); at 13:20 Rs 292.07 -> Rs 292.75 at 15:15 (said 63% up); at 14:20 Rs 292.40 -> Rs 292.75 at 15:15 (said 58% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 0 of 5 made money after charges, net -Rs 306.03 (IOC -Rs 18.70; MAHABANK -Rs 115.39; LEMONTREE -Rs 21.09; SBC -Rs 67.94; RBA -Rs 82.91).
- Outside the 90% range: BHARTIARTL from Rs 2,015.90 at 12:20 to Rs 2,046.30 (90% range Rs 1,995.65-Rs 2,034.35); BHARTIARTL from Rs 2,024.70 at 13:20 to Rs 2,046.30 (90% range Rs 2,012.45-Rs 2,041.00); SUNPHARMA from Rs 1,886.20 at 12:20 to Rs 1,903.50 (90% range Rs 1,871.75-Rs 1,899.40).
- Market reason (noted 2026-12-03 16:37): Sensex fell 263 points (0.31%) to 83,367.37 and Nifty 21.5 points (0.08%) to 25,648.50, a third straight loss; banks led declines as investors turned cautious ahead of the RBI policy decision due Dec 4, while pharma held firm. (source: https://www.nationpress.com/business/sensex-slips-263-points-ahead-of-rbi-verdict)

### 2026-12-02 (Wednesday)

- 102 forecasts from 6 sealed runs; 48.0% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2585, same kind of morning 0.2672. Inside ranges: middle half 68.6%, 90% 100.0%.
- NIFTYBEES: at 09:20 Rs 293.44 -> Rs 292.69 at 15:15 (said 56% up); at 10:20 Rs 292.68 -> Rs 292.69 at 15:15 (said 53% up); at 11:20 Rs 292.40 -> Rs 292.69 at 15:15 (said 49% up); at 12:20 Rs 292.00 -> Rs 292.69 at 15:15 (said 47% up); at 13:20 Rs 293.20 -> Rs 292.69 at 15:15 (said 63% up); at 14:20 Rs 292.50 -> Rs 292.69 at 15:15 (said 56% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net -Rs 67.22 (IOC -Rs 51.96; MAHABANK +Rs 17.98; LEMONTREE -Rs 53.22; SBC -Rs 9.39; RBA +Rs 29.37).

### 2026-12-01 (Tuesday)

- 102 forecasts from 6 sealed runs; 69.6% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2622, same kind of morning 0.2610. Inside ranges: middle half 47.1%, 90% 86.3%.
- NIFTYBEES: at 09:20 Rs 296.16 -> Rs 296.70 at 15:15 (said 56% up); at 10:20 Rs 296.11 -> Rs 296.70 at 15:15 (said 53% up); at 11:20 Rs 295.42 -> Rs 296.70 at 15:15 (said 49% up); at 12:20 Rs 296.15 -> Rs 296.70 at 15:15 (said 47% up); at 13:20 Rs 295.60 -> Rs 296.70 at 15:15 (said 63% up); at 14:20 Rs 295.64 -> Rs 296.70 at 15:15 (said 54% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 4 of 5 made money after charges, net Rs 135.73 (IOC +Rs 23.70; MAHABANK +Rs 65.47; LEMONTREE +Rs 58.70; SBC +Rs 47.42; RBA -Rs 59.56).
- Outside the 90% range: TCS from Rs 2,577.10 at 13:20 to Rs 2,622.10 (90% range Rs 2,550.95-Rs 2,597.70); TCS from Rs 2,595.50 at 14:20 to Rs 2,622.10 (90% range Rs 2,581.75-Rs 2,610.85); INFY from Rs 1,163.00 at 12:20 to Rs 1,183.10 (90% range Rs 1,152.50-Rs 1,175.95).

### 2026-11-30 (Monday)

- 101 forecasts from 6 sealed runs; 68.3% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2716, same kind of morning 0.2558. Inside ranges: middle half 51.5%, 90% 97.0%.
- NIFTYBEES: at 09:20 Rs 294.03 -> Rs 296.05 at 15:15 (said 54% up); at 10:20 Rs 294.24 -> Rs 296.05 at 15:15 (said 51% up); at 11:20 Rs 294.70 -> Rs 296.05 at 15:15 (said 47% up); at 12:20 Rs 294.94 -> Rs 296.05 at 15:15 (said 46% up); at 13:20 Rs 295.78 -> Rs 296.05 at 15:15 (said 61% up); at 14:20 Rs 295.95 -> Rs 296.05 at 15:15 (said 53% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net Rs 54.74 (IOC -Rs 20.72; MAHABANK -Rs 6.43; LEMONTREE +Rs 50.46; SBC +Rs 82.89; RBA -Rs 51.46).
- Outside the 90% range: TCS from Rs 2,563.60 at 10:20 to Rs 2,604.00 (90% range Rs 2,515.05-Rs 2,592.75); TCS from Rs 2,551.50 at 09:20 to Rs 2,604.00 (90% range Rs 2,492.05-Rs 2,596.50); SBIN from Rs 1,137.55 at 14:20 to Rs 1,144.90 (90% range Rs 1,132.70-Rs 1,144.60).

### 2026-11-27 (Friday)

- 101 forecasts from 6 sealed runs; 8.9% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2430, same kind of morning 0.2461. Inside ranges: middle half 38.6%, 90% 88.1%.
- NIFTYBEES: at 09:20 Rs 294.80 -> Rs 291.90 at 15:15 (said 56% up); at 10:20 Rs 294.70 -> Rs 291.90 at 15:15 (said 53% up); at 11:20 Rs 293.17 -> Rs 291.90 at 15:15 (said 49% up); at 12:20 Rs 293.50 -> Rs 291.90 at 15:15 (said 47% up); at 13:20 Rs 292.80 -> Rs 291.90 at 15:15 (said 61% up); at 14:20 Rs 292.89 -> Rs 291.90 at 15:15 (said 54% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 4 made money after charges, net -Rs 162.64 (IOC -Rs 37.75; PNB -Rs 61.66; MAHABANK +Rs 2.64; LEMONTREE -Rs 65.87).
- Outside the 90% range: PNB from Rs 149.79 at 10:20 to Rs 146.06 (90% range Rs 147.50-Rs 153.15); INFY from Rs 1,163.80 at 14:20 to Rs 1,154.00 (90% range Rs 1,158.30-Rs 1,174.10); TCS from Rs 2,595.00 at 14:20 to Rs 2,574.60 (90% range Rs 2,581.90-Rs 2,616.80).

### 2026-11-26 (Thursday)

- 102 forecasts from 6 sealed runs; 36.3% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2418, same kind of morning 0.2380. Inside ranges: middle half 36.3%, 90% 71.6%.
- NIFTYBEES: at 09:20 Rs 294.33 -> Rs 295.32 at 15:15 (said 56% up); at 10:20 Rs 294.80 -> Rs 295.32 at 15:15 (said 51% up); at 11:20 Rs 295.24 -> Rs 295.32 at 15:15 (said 47% up); at 12:20 Rs 295.41 -> Rs 295.32 at 15:15 (said 49% up); at 13:20 Rs 295.09 -> Rs 295.32 at 15:15 (said 61% up); at 14:20 Rs 294.52 -> Rs 295.32 at 15:15 (said 54% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 0 of 5 made money after charges, net -Rs 536.57 (IOC -Rs 26.98; PNB -Rs 47.60; GHCLTEXTIL -Rs 110.19; LEMONTREE -Rs 91.16; MAHABANK -Rs 260.64).
- Outside the 90% range: TCS from Rs 2,566.80 at 13:20 to Rs 2,625.00 (90% range Rs 2,540.75-Rs 2,587.30); MAHABANK from Rs 96.27 at 14:20 to Rs 94.51 (90% range Rs 95.65-Rs 97.05); TCS from Rs 2,560.60 at 12:20 to Rs 2,625.00 (90% range Rs 2,525.85-Rs 2,582.15).

### 2026-11-25 (Wednesday)

- 102 forecasts from 6 sealed runs; 51.0% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2455, same kind of morning 0.2521. Inside ranges: middle half 46.1%, 90% 90.2%.
- NIFTYBEES: at 09:20 Rs 293.05 -> Rs 294.10 at 15:15 (said 54% up); at 10:20 Rs 294.02 -> Rs 294.10 at 15:15 (said 49% up); at 11:20 Rs 295.65 -> Rs 294.10 at 15:15 (said 49% up); at 12:20 Rs 295.18 -> Rs 294.10 at 15:15 (said 49% up); at 13:20 Rs 292.52 -> Rs 294.10 at 15:15 (said 59% up); at 14:20 Rs 293.79 -> Rs 294.10 at 15:15 (said 54% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 3 of 5 made money after charges, net -Rs 87.03 (ESAFSFB -Rs 43.03; IOC +Rs 3.79; PNB +Rs 14.49; GHCLTEXTIL +Rs 116.47; LEMONTREE -Rs 178.75).
- Outside the 90% range: SUNPHARMA from Rs 1,882.40 at 14:20 to Rs 1,896.10 (90% range Rs 1,875.60-Rs 1,891.35); LEMONTREE from Rs 129.01 at 09:20 to Rs 124.65 (90% range Rs 126.20-Rs 132.00); LEMONTREE from Rs 127.62 at 10:20 to Rs 124.65 (90% range Rs 125.50-Rs 129.70).

### 2026-11-23 (Monday)

- 102 forecasts from 6 sealed runs; 18.6% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2428, same kind of morning 0.2399. Inside ranges: middle half 28.4%, 90% 60.8%.
- NIFTYBEES: at 09:20 Rs 294.84 -> Rs 289.45 at 15:15 (said 54% up); at 10:20 Rs 292.40 -> Rs 289.45 at 15:15 (said 49% up); at 11:20 Rs 291.93 -> Rs 289.45 at 15:15 (said 49% up); at 12:20 Rs 291.38 -> Rs 289.45 at 15:15 (said 51% up); at 13:20 Rs 290.59 -> Rs 289.45 at 15:15 (said 61% up); at 14:20 Rs 290.34 -> Rs 289.45 at 15:15 (said 56% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net Rs 661.46 (GHCLTEXTIL +Rs 100.19; LEMONTREE -Rs 85.83; MAHABANK -Rs 53.81; HMAAGRO +Rs 755.32; SBC -Rs 54.41).
- Outside the 90% range: ICICIBANK from Rs 1,638.00 at 09:20 to Rs 1,588.10 (90% range Rs 1,618.90-Rs 1,666.95); BANKBEES from Rs 668.01 at 09:20 to Rs 649.36 (90% range Rs 661.80-Rs 677.20); SUNPHARMA from Rs 1,886.80 at 12:20 to Rs 1,855.00 (90% range Rs 1,874.20-Rs 1,900.00).
- Market reason (noted 2026-11-23 18:02): Sensex fell 1,484 points (1.77%) to 82,435.99 and Nifty 451 points (1.75%) to 25,349.65, reversing an early gain; banks, financials and metals led profit-taking after a sharp rally, with global AI-bubble worries and weak foreign investor mood weighing. (source: https://www.businesstoday.in/markets/stocks/story/bt-closing-bell-sensex-tumbles-1484-points-nifty-slips-below-25350-investors-lose-rs-5-24-lakh-crore-569088-2026-11-23)

### 2026-11-20 (Friday)

- 102 forecasts from 6 sealed runs; 64.7% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2622, same kind of morning 0.2525. Inside ranges: middle half 34.3%, 90% 68.6%.
- NIFTYBEES: at 09:20 Rs 290.05 -> Rs 294.14 at 15:15 (said 54% up); at 10:20 Rs 290.95 -> Rs 294.14 at 15:15 (said 49% up); at 11:20 Rs 291.17 -> Rs 294.14 at 15:15 (said 49% up); at 12:20 Rs 292.33 -> Rs 294.14 at 15:15 (said 51% up); at 13:20 Rs 293.15 -> Rs 294.14 at 15:15 (said 61% up); at 14:20 Rs 293.67 -> Rs 294.14 at 15:15 (said 56% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 4 of 5 made money after charges, net Rs 186.17 (GHCLTEXTIL +Rs 51.21; MAHABANK +Rs 112.94; SBC +Rs 6.14; BLSE +Rs 24.95; MUFIN -Rs 9.07).
- Outside the 90% range: BANKBEES from Rs 653.50 at 10:20 to Rs 669.22 (90% range Rs 649.10-Rs 659.50); BANKBEES from Rs 655.66 at 11:20 to Rs 669.22 (90% range Rs 651.25-Rs 661.15); BANKBEES from Rs 651.34 at 09:20 to Rs 669.22 (90% range Rs 645.30-Rs 660.20).

### 2026-11-19 (Thursday)

- 102 forecasts from 6 sealed runs; 79.4% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2710, same kind of morning 0.2548. Inside ranges: middle half 35.3%, 90% 83.3%.
- NIFTYBEES: at 09:20 Rs 287.52 -> Rs 290.93 at 15:15 (said 53% up); at 10:20 Rs 288.55 -> Rs 290.93 at 15:15 (said 47% up); at 11:20 Rs 288.66 -> Rs 290.93 at 15:15 (said 47% up); at 12:20 Rs 289.21 -> Rs 290.93 at 15:15 (said 49% up); at 13:20 Rs 289.41 -> Rs 290.93 at 15:15 (said 61% up); at 14:20 Rs 290.54 -> Rs 290.93 at 15:15 (said 56% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 4 of 5 made money after charges, net -Rs 8.41 (SBC +Rs 15.66; MAHABANK +Rs 45.17; ROTO -Rs 120.09; MUFIN +Rs 17.17; CCAVENUE +Rs 33.68).
- Outside the 90% range: INFY from Rs 1,074.40 at 13:20 to Rs 1,091.90 (90% range Rs 1,067.95-Rs 1,086.20); NIFTYBEES from Rs 288.66 at 11:20 to Rs 290.93 (90% range Rs 286.65-Rs 290.10); LT from Rs 4,143.70 at 10:20 to Rs 4,205.70 (90% range Rs 4,088.55-Rs 4,188.20).

### 2026-11-18 (Wednesday)

- 102 forecasts from 6 sealed runs; 40.2% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2524, same kind of morning 0.2521. Inside ranges: middle half 44.1%, 90% 80.4%.
- NIFTYBEES: at 09:20 Rs 288.86 -> Rs 287.78 at 15:15 (said 54% up); at 10:20 Rs 288.01 -> Rs 287.78 at 15:15 (said 47% up); at 11:20 Rs 288.05 -> Rs 287.78 at 15:15 (said 47% up); at 12:20 Rs 287.76 -> Rs 287.78 at 15:15 (said 47% up); at 13:20 Rs 287.40 -> Rs 287.78 at 15:15 (said 59% up); at 14:20 Rs 288.23 -> Rs 287.78 at 15:15 (said 56% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 16.81 (SBC -Rs 84.64; MAHABANK -Rs 35.28; ALEMBICLTD -Rs 82.04; ROTO +Rs 219.28; BLSE -Rs 34.13).
- Outside the 90% range: ROTO from Rs 69.91 at 12:20 to Rs 74.26 (90% range Rs 68.45-Rs 71.05); ROTO from Rs 69.68 at 13:20 to Rs 74.26 (90% range Rs 68.85-Rs 70.85); ITC from Rs 290.60 at 13:20 to Rs 297.65 (90% range Rs 289.05-Rs 292.55).

### 2026-11-17 (Tuesday)

- 102 forecasts from 6 sealed runs; 38.2% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2503, same kind of morning 0.2552. Inside ranges: middle half 52.0%, 90% 83.3%.
- NIFTYBEES: at 09:20 Rs 288.79 -> Rs 289.66 at 15:15 (said 54% up); at 10:20 Rs 289.50 -> Rs 289.66 at 15:15 (said 47% up); at 11:20 Rs 289.99 -> Rs 289.66 at 15:15 (said 49% up); at 12:20 Rs 290.45 -> Rs 289.66 at 15:15 (said 49% up); at 13:20 Rs 289.34 -> Rs 289.66 at 15:15 (said 58% up); at 14:20 Rs 290.01 -> Rs 289.66 at 15:15 (said 56% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 4 of 5 made money after charges, net Rs 99.67 (SBC -Rs 128.72; PNB +Rs 60.58; DHANBANK +Rs 137.36; ROTO +Rs 30.40; ALEMBICLTD +Rs 0.05).
- Outside the 90% range: RELIANCE from Rs 1,339.80 at 10:20 to Rs 1,368.50 (90% range Rs 1,322.00-Rs 1,354.00); RELIANCE from Rs 1,343.40 at 11:20 to Rs 1,368.50 (90% range Rs 1,324.85-Rs 1,359.75); SBC from Rs 69.60 at 14:20 to Rs 68.82 (90% range Rs 69.05-Rs 70.50).
- Market reason (noted 2026-11-17 19:19): Sensex rose 427 points (0.5%) to 82,532 and Nifty 96 points (0.4%) to 25,387, a third straight gain; financial, auto, metal and realty shares were bought, with lower crude oil and steady foreign fund inflows helping, and Nifty Bank closed at a record 62,273. (source: https://www.zeebiz.com/market-news/news-sensex-nifty50-niftybank-rise-for-3rd-day-in-a-row-share-market-highlights-405667)

### 2026-11-16 (Monday)

- 102 forecasts from 6 sealed runs; 29.4% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2348, same kind of morning 0.2439. Inside ranges: middle half 56.9%, 90% 92.2%.
- NIFTYBEES: at 09:20 Rs 287.88 -> Rs 287.40 at 15:15 (said 54% up); at 10:20 Rs 288.45 -> Rs 287.40 at 15:15 (said 47% up); at 11:20 Rs 287.50 -> Rs 287.40 at 15:15 (said 49% up); at 12:20 Rs 288.12 -> Rs 287.40 at 15:15 (said 49% up); at 13:20 Rs 287.92 -> Rs 287.40 at 15:15 (said 59% up); at 14:20 Rs 287.25 -> Rs 287.40 at 15:15 (said 56% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 243.64 (SBC -Rs 8.52; PNB -Rs 75.93; DHANBANK +Rs 2.75; ROTO -Rs 145.15; ALEMBICLTD -Rs 16.79).
- Outside the 90% range: SUNPHARMA from Rs 1,879.00 at 13:20 to Rs 1,864.50 (90% range Rs 1,870.60-Rs 1,890.90); ITC from Rs 285.30 at 09:20 to Rs 294.55 (90% range Rs 280.75-Rs 290.95); ICICIBANK from Rs 1,590.20 at 12:20 to Rs 1,578.90 (90% range Rs 1,582.20-Rs 1,607.70).
- Market reason (noted 2026-11-16 16:38): Sensex rose 512 points (0.63%) to 82,104.79 and Nifty 147 points (0.58%) to 25,291.10, lifted by FMCG and bank shares and continued foreign fund inflows, while auto, metal and pharma stocks lagged. (source: https://www.business-standard.com/markets/news/stock-market-live-nse-bse-sensex-today-nifty50-gift-nifty-crude-oil-prices-november-16-126111600051_1.html)

### 2026-11-13 (Friday)

- 102 forecasts from 6 sealed runs; 54.9% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2366, same kind of morning 0.2519. Inside ranges: middle half 60.8%, 90% 94.1%.
- NIFTYBEES: at 09:20 Rs 286.57 -> Rs 286.75 at 15:15 (said 53% up); at 10:20 Rs 287.20 -> Rs 286.75 at 15:15 (said 47% up); at 11:20 Rs 287.00 -> Rs 286.75 at 15:15 (said 49% up); at 12:20 Rs 286.08 -> Rs 286.75 at 15:15 (said 47% up); at 13:20 Rs 286.69 -> Rs 286.75 at 15:15 (said 58% up); at 14:20 Rs 286.10 -> Rs 286.75 at 15:15 (said 56% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 3 of 5 made money after charges, net -Rs 145.01 (SBC +Rs 61.24; PNB +Rs 19.33; SOUTHBANK +Rs 8.30; ROTO -Rs 110.40; ALEMBICLTD -Rs 123.48).
- Outside the 90% range: SUNPHARMA from Rs 1,910.00 at 10:20 to Rs 1,877.70 (90% range Rs 1,889.55-Rs 1,930.65); PNB from Rs 144.84 at 13:20 to Rs 143.29 (90% range Rs 143.60-Rs 146.05); SUNPHARMA from Rs 1,899.40 at 11:20 to Rs 1,877.70 (90% range Rs 1,882.10-Rs 1,916.50).
- Market reason (noted 2026-11-13 18:00): Sensex fell about 319 points to 81,592 and Nifty 155 to 25,144, ending a three-day rise; October retail inflation of 6.09%, a two-year high above the RBI's comfort limit, and a weaker rupee on higher oil weighed on shares. (source: https://www.ndtv.com/business-news/stock-market-sensex-share-market-nifty-live-updates-today-13-november-us-iran-war-oil-price-12320329)

### 2026-11-12 (Thursday)

- 102 forecasts from 6 sealed runs; 57.8% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2449, same kind of morning 0.2429. Inside ranges: middle half 55.9%, 90% 89.2%.
- NIFTYBEES: at 09:20 Rs 288.25 -> Rs 288.03 at 15:15 (said 54% up); at 10:20 Rs 288.92 -> Rs 288.03 at 15:15 (said 49% up); at 11:20 Rs 288.33 -> Rs 288.03 at 15:15 (said 51% up); at 12:20 Rs 287.59 -> Rs 288.03 at 15:15 (said 47% up); at 13:20 Rs 287.51 -> Rs 288.03 at 15:15 (said 58% up); at 14:20 Rs 288.07 -> Rs 288.03 at 15:15 (said 58% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net Rs 48.77 (SBC +Rs 65.88; MUFIN -Rs 91.83; SOUTHBANK -Rs 27.27; PNB +Rs 116.22; ALEMBICLTD -Rs 14.23).
- Outside the 90% range: PNB from Rs 139.76 at 12:20 to Rs 142.25 (90% range Rs 138.40-Rs 141.20); SBIN from Rs 1,075.65 at 12:20 to Rs 1,087.95 (90% range Rs 1,064.55-Rs 1,084.30); PNB from Rs 139.56 at 11:20 to Rs 142.25 (90% range Rs 138.05-Rs 141.70).

### 2026-11-11 (Wednesday)

- 102 forecasts from 6 sealed runs; 18.6% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2455, same kind of morning 0.2680. Inside ranges: middle half 31.4%, 90% 67.6%.
- NIFTYBEES: at 09:20 Rs 288.98 -> Rs 286.41 at 15:15 (said 56% up); at 10:20 Rs 288.95 -> Rs 286.41 at 15:15 (said 51% up); at 11:20 Rs 289.20 -> Rs 286.41 at 15:15 (said 53% up); at 12:20 Rs 288.84 -> Rs 286.41 at 15:15 (said 49% up); at 13:20 Rs 288.42 -> Rs 286.41 at 15:15 (said 59% up); at 14:20 Rs 287.35 -> Rs 286.41 at 15:15 (said 59% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 14.22 (SBC -Rs 54.48; MUFIN -Rs 53.34; PNB +Rs 105.09; SOUTHBANK -Rs 10.18; CCAVENUE -Rs 1.31).
- Outside the 90% range: ICICIBANK from Rs 1,599.40 at 11:20 to Rs 1,567.00 (90% range Rs 1,588.50-Rs 1,622.25); HDFCBANK from Rs 812.85 at 12:20 to Rs 802.00 (90% range Rs 809.25-Rs 820.70); ICICIBANK from Rs 1,610.90 at 09:20 to Rs 1,567.00 (90% range Rs 1,593.10-Rs 1,636.90).

### 2026-11-09 (Monday)

- 102 forecasts from 6 sealed runs; 71.6% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2671, same kind of morning 0.2789. Inside ranges: middle half 37.3%, 90% 87.3%.
- NIFTYBEES: at 09:20 Rs 283.79 -> Rs 284.99 at 15:15 (said 56% up); at 10:20 Rs 284.13 -> Rs 284.99 at 15:15 (said 51% up); at 11:20 Rs 283.74 -> Rs 284.99 at 15:15 (said 53% up); at 12:20 Rs 283.93 -> Rs 284.99 at 15:15 (said 47% up); at 13:20 Rs 283.64 -> Rs 284.99 at 15:15 (said 59% up); at 14:20 Rs 284.92 -> Rs 284.99 at 15:15 (said 59% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 329.36 (SBC -Rs 85.75; MUFIN -Rs 21.54; SOUTHBANK +Rs 4.33; CCAVENUE -Rs 96.05; CANHLIFE -Rs 130.35).
- Outside the 90% range: LT from Rs 4,123.80 at 13:20 to Rs 4,187.00 (90% range Rs 4,090.80-Rs 4,153.60); LT from Rs 4,125.90 at 11:20 to Rs 4,187.00 (90% range Rs 4,081.80-Rs 4,165.65); LT from Rs 4,117.80 at 10:20 to Rs 4,187.00 (90% range Rs 4,062.95-Rs 4,165.80).

### 2026-11-06 (Friday)

- 102 forecasts from 6 sealed runs; 78.4% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2594, same kind of morning 0.2484. Inside ranges: middle half 22.5%, 90% 57.8%.
- NIFTYBEES: at 09:20 Rs 279.25 -> Rs 284.05 at 15:15 (said 54% up); at 10:20 Rs 280.95 -> Rs 284.05 at 15:15 (said 49% up); at 11:20 Rs 280.30 -> Rs 284.05 at 15:15 (said 53% up); at 12:20 Rs 280.97 -> Rs 284.05 at 15:15 (said 47% up); at 13:20 Rs 281.95 -> Rs 284.05 at 15:15 (said 59% up); at 14:20 Rs 282.65 -> Rs 284.05 at 15:15 (said 59% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net Rs 61.47 (SBC +Rs 104.00; MUFIN -Rs 18.04; CCAVENUE -Rs 82.96; CANHLIFE -Rs 60.47; BLSE +Rs 118.94).
- Outside the 90% range: NIFTYBEES from Rs 280.30 at 11:20 to Rs 284.05 (90% range Rs 278.55-Rs 281.65); BANKBEES from Rs 598.15 at 11:20 to Rs 609.50 (90% range Rs 594.60-Rs 602.05); CCAVENUE from Rs 127.57 at 14:20 to Rs 129.23 (90% range Rs 126.35-Rs 128.15).
- Market reason (noted 2026-11-06 17:08): Sensex rose 1,718 points (2.17%) to 81,028 and Nifty 494 points (2.01%) to 25,030, a seventh day of gains despite a global tech sell-off; banks and financial shares led, and continued foreign institutional buying was cited as support. (source: https://www.tribuneindia.com/news/business/dhanteras-bonanza-on-d-street-sensex-jumps-1718-points-nifty-tops-25000/)

### 2026-11-05 (Thursday)

- 102 forecasts from 6 sealed runs; 69.6% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2571, same kind of morning 0.2579. Inside ranges: middle half 49.0%, 90% 74.5%.
- NIFTYBEES: at 09:20 Rs 277.49 -> Rs 279.59 at 15:15 (said 53% up); at 10:20 Rs 277.98 -> Rs 279.59 at 15:15 (said 49% up); at 11:20 Rs 277.75 -> Rs 279.59 at 15:15 (said 53% up); at 12:20 Rs 278.17 -> Rs 279.59 at 15:15 (said 47% up); at 13:20 Rs 278.80 -> Rs 279.59 at 15:15 (said 59% up); at 14:20 Rs 279.40 -> Rs 279.59 at 15:15 (said 59% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net -Rs 71.64 (SBC -Rs 43.06; SOUTHBANK -Rs 37.23; CANHLIFE +Rs 10.47; BLSE -Rs 54.49; IDFCFIRSTB +Rs 52.67).
- Outside the 90% range: SUNPHARMA from Rs 1,788.40 at 09:20 to Rs 1,836.00 (90% range Rs 1,760.40-Rs 1,808.30); BANKBEES from Rs 590.69 at 11:20 to Rs 597.90 (90% range Rs 587.15-Rs 593.80); ICICIBANK from Rs 1,473.80 at 12:20 to Rs 1,498.30 (90% range Rs 1,466.60-Rs 1,485.75).
- Market reason (noted 2026-11-05 16:48): Sensex rose about 2,009 points (2.6%) to 79,310 and Nifty 576 points (2.4%) to 24,537, a sixth day of gains, as Brent crude fell below $95 on hopes of a US-Iran resolution after Democrats won the US midterms, and foreign investors kept buying. (source: https://www.financialexpress.com/market/share-market-today-live-stock-market-sensex-nifty-gold-silver-rate-crude-5th-november-2026-bse-us-midterm-election-result-q2fy27-ipo-news-4377402/)

### 2026-11-04 (Wednesday)

- 102 forecasts from 6 sealed runs; 57.8% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2532, same kind of morning 0.2545. Inside ranges: middle half 44.1%, 90% 92.2%.
- NIFTYBEES: at 09:20 Rs 271.92 -> Rs 272.74 at 15:15 (said 53% up); at 10:20 Rs 272.03 -> Rs 272.74 at 15:15 (said 49% up); at 11:20 Rs 271.60 -> Rs 272.74 at 15:15 (said 51% up); at 12:20 Rs 270.93 -> Rs 272.74 at 15:15 (said 46% up); at 13:20 Rs 271.95 -> Rs 272.74 at 15:15 (said 59% up); at 14:20 Rs 272.39 -> Rs 272.74 at 15:15 (said 59% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 4 of 5 made money after charges, net Rs 323.89 (SBC -Rs 21.67; SOUTHBANK +Rs 197.28; CANHLIFE +Rs 80.32; BLSE +Rs 51.32; IDFCFIRSTB +Rs 16.64).
- Outside the 90% range: SUNPHARMA from Rs 1,794.10 at 13:20 to Rs 1,778.00 (90% range Rs 1,786.05-Rs 1,806.90); SOUTHBANK from Rs 54.15 at 11:20 to Rs 55.83 (90% range Rs 53.30-Rs 55.00); NIFTYBEES from Rs 270.93 at 12:20 to Rs 272.74 (90% range Rs 269.75-Rs 272.05).
- Market reason (noted 2026-11-04 20:30): Sensex rose about 384 points (0.50%) to 77,301 and Nifty about 150 points (0.63%) to 23,961, a fifth day of gains; FMCG, realty and metal shares and broad buying led, while IT was the only sector to fall. (source: https://www.business-standard.com/markets/news/stock-market-live-november-4-nse-bse-sensex-today-nifty50-gift-nifty-crude-oil-prices-q2-results-ipo-today-126110400107_1.html)

### 2026-11-03 (Tuesday)

- 102 forecasts from 6 sealed runs; 50.0% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2493, same kind of morning 0.2437. Inside ranges: middle half 32.4%, 90% 76.5%.
- NIFTYBEES: at 09:20 Rs 268.45 -> Rs 270.07 at 15:15 (said 51% up); at 10:20 Rs 269.40 -> Rs 270.07 at 15:15 (said 49% up); at 11:20 Rs 269.43 -> Rs 270.07 at 15:15 (said 51% up); at 12:20 Rs 269.45 -> Rs 270.07 at 15:15 (said 46% up); at 13:20 Rs 270.20 -> Rs 270.07 at 15:15 (said 61% up); at 14:20 Rs 269.90 -> Rs 270.07 at 15:15 (said 59% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 76.16 (SBC +Rs 63.85; SOUTHBANK -Rs 48.47; CANHLIFE -Rs 18.80; IDFCFIRSTB -Rs 29.15; MUFIN -Rs 43.59).
- Outside the 90% range: SBIN from Rs 998.50 at 13:20 to Rs 969.90 (90% range Rs 992.90-Rs 1,006.55); ITC from Rs 268.30 at 14:20 to Rs 272.80 (90% range Rs 266.85-Rs 269.35); SBIN from Rs 995.40 at 12:20 to Rs 969.90 (90% range Rs 988.25-Rs 1,002.10).
- Market reason (noted 2026-11-03 16:47): Sensex rose about 1,225 points to 76,918 and Nifty about 370 points to 23,811, a fourth day of gains and a two-month high; HDFC Bank and FMCG shares led, Marico jumped about 9% on Q2 results and Reliance recovered. (source: https://www.cnbctv18.com/market/market-at-2-month-high-what-drove-sensex-nifty-higher-for-a-fourth-day-20026011.htm)

### 2026-11-02 (Monday)

- 102 forecasts from 6 sealed runs; 53.9% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2500, same kind of morning 0.2475. Inside ranges: middle half 40.2%, 90% 75.5%.
- NIFTYBEES: at 09:20 Rs 265.02 -> Rs 265.94 at 15:15 (said 51% up); at 10:20 Rs 265.48 -> Rs 265.94 at 15:15 (said 49% up); at 11:20 Rs 265.75 -> Rs 265.94 at 15:15 (said 49% up); at 12:20 Rs 266.05 -> Rs 265.94 at 15:15 (said 47% up); at 13:20 Rs 264.91 -> Rs 265.94 at 15:15 (said 61% up); at 14:20 Rs 265.25 -> Rs 265.94 at 15:15 (said 58% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 2 of 5 made money after charges, net Rs 136.11 (SBC -Rs 71.15; SOUTHBANK -Rs 101.61; CANHLIFE -Rs 42.61; BLSE +Rs 176.94; GEOJITFSL +Rs 174.54).
- Outside the 90% range: BLSE from Rs 147.38 at 12:20 to Rs 153.00 (90% range Rs 143.85-Rs 149.30); RELIANCE from Rs 1,235.50 at 10:20 to Rs 1,274.60 (90% range Rs 1,219.05-Rs 1,250.10); BLSE from Rs 146.69 at 11:20 to Rs 153.00 (90% range Rs 143.55-Rs 149.05).
- Market reason (noted 2026-11-02 16:36): Sensex rose about 1,233 points (1.66%) to 75,693 and Nifty about 388 points to 23,441, a third day of gains, as crude oil fell on hopes of progress in US-Iran talks; Reliance jumped about 12%. (source: https://www.business-standard.com/markets/news/stock-market-live-november-2-nse-bse-sensex-today-nifty50-gift-nifty-crude-oil-prices-q2-results-jio-share-price-ipo-today-126110200053_1.html)

### 2026-10-30 (Friday)

- 102 forecasts from 6 sealed runs; 36.3% ended above the price at forecast time.
- Brier: coin 0.2500, same time of day 0.2684, same kind of morning 0.2692. Inside ranges: middle half 37.3%, 90% 84.3%.
- NIFTYBEES: at 09:20 Rs 261.73 -> Rs 262.74 at 15:15 (said 49% up); at 10:20 Rs 261.31 -> Rs 262.74 at 15:15 (said 47% up); at 11:20 Rs 262.25 -> Rs 262.74 at 15:15 (said 47% up); at 12:20 Rs 263.19 -> Rs 262.74 at 15:15 (said 49% up); at 13:20 Rs 263.00 -> Rs 262.74 at 15:15 (said 63% up); at 14:20 Rs 262.90 -> Rs 262.74 at 15:15 (said 59% up).
- Under-list shares bought at the 09:20 run and sold at 15:15: 1 of 5 made money after charges, net -Rs 377.04 (SBC -Rs 49.50; SOUTHBANK -Rs 86.39; CANHLIFE -Rs 96.89; BLSE +Rs 1.79; GEOJITFSL -Rs 146.05).
- Outside the 90% range: BLSE from Rs 150.25 at 13:20 to Rs 146.55 (90% range Rs 148.15-Rs 151.65); HDFCBANK from Rs 694.65 at 13:20 to Rs 690.20 (90% range Rs 692.00-Rs 699.45); BLSE from Rs 150.30 at 11:20 to Rs 146.55 (90% range Rs 147.60-Rs 152.95).
- Market reason (noted 2026-10-30 16:38): Sensex rose about 308 points (0.42%) to 74,460 and Nifty 0.51% to 23,053, back above 23,000; IT and pharma shares led, helped by foreign and domestic institutional buying and a firmer rupee. (source: https://www.zeebiz.com/market-news/news-closing-bell-sensex-rises-308-points-nifty-reclaims-23000-it-pharma-stocks-lead-recovery-anil-singhvi-advises-caution-404856)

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
