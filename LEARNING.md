# What the live forecasts have learned (EXP-18)

Written by `python3 tools/live.py learn` from `forward/` (do not edit by hand: add the day's market reason with `python3 tools/live.py note`). Updated 2026-10-26 07:09 IST.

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

No graded day yet. The first forecasts are sealed during market hours and graded after 15:20.

## Day log (newest first)

---

Education and tooling, not financial advice. Most people who day trade lose money.
