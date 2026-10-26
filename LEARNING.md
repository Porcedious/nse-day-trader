# What the live forecasts have learned (EXP-18)

Written by `python3 tools/live.py learn` from `forward/` (do not edit by hand: add the day's market reason with `python3 tools/live.py note`). Updated 2026-10-26 06:44 IST.

## How any agent continues this

1. Just after the open (09:20 IST) and every market hour 10:00 to 15:00 IST, Monday to Friday: `cd ~/nse-day-trader && python3 tools/live.py predict --commit && python3 tools/hourly.py`. It does nothing on holidays or outside market hours.
2. After 15:20 IST: `python3 tools/live.py grade --commit`. It grades every sealed day not graded yet (also days missed while the Mac was off, up to 55 days back), rebuilds this file, commits and pushes.
3. Every evening after NSE publishes the day's files (about 20:00 IST): `python3 tools/history.py sync && python3 tools/under100.py daily && python3 tools/grade.py run`, so the next morning forecasts the fresh Under list.
4. Find the day's main market reason in dated news (NSE, Reuters, Economic Times, GDELT) and add it: `python3 tools/live.py note --text "..." --source URL --commit`.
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
