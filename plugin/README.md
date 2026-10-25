# nse-day-trader plugin

21 skills (nse-*). Built by tools/build_plugin.py from the texts in that file; do not edit here. The code they run lives in ~/nse-day-trader.

- nse-scanner: Chart Scanner for NSE (India). Scans every NSE series-EQ stock for daily setups (20-day closing high, bull fla
- nse-news: News Monitor for NSE stocks: the company's own NSE filings first (results, orders, acquisitions, ratings, resi
- nse-entry: Entry Timer for NSE intraday longs: watches a setup bar by bar and says the moment the rule triggers: the firs
- nse-exit: Exit Planner for NSE intraday longs: sets the stop and the target BEFORE the entry, on the stock's tick size, 
- nse-timemachine: Time Machine for a planned NSE day trade: replays the rest of the session 10,000 times from the stock's own la
- nse-budget: Budget Manager for NSE intraday longs: sizes the planned trade as the smallest of five limits (max loss incl. 
- nse-risk: Risk Manager for NSE orders: PASS or BLOCK for every proposed order: tick validity, series EQ in today's NSE l
- nse-broker: Order tickets, the explicit yes, paper trading and the decision log for NSE (Upstox). Shows each order that pa
- nse-alerts: Price alerts and the NSE clock: market open or closed (holidays, Muhurat and Budget sessions, next open in IST
- nse-results: Results Analyst for NSE companies: what the company actually filed, quarter by quarter, from NSE integrated fi
- nse-insider: Insider & Deals Tracker for NSE (replaces the US Pelosi tracker): the day's bulk and block deals (same-day buy
- nse-ipo: IPO Intel for NSE (mainboard and SME): the calendar, CONSOLIDATED NSE+BSE subscription by category with NSE's 
- nse-dashboard: The local dashboard for the NSE toolkit: one page on Utkarsh's Mac with Today, Scanner, Trade, IPOs, Insider &
- nse-evidence: Evidence for the NSE toolkit: is the prediction working? Forward grades of every suggestion (intraday plan rul
- nse-lab: Strategy Lab for Utkarsh's day-to-day investing choice: slower published styles (NIFTY index hold, index + tre
- nse-portfolio: Utkarsh's own holdings: the delivery shares he bought (symbol, date, quantity or amount, price), what they are
- nse-market: Where the Indian market stands and why it fell before: the market readout (the registered trend rule plus valu
- nse-rank: The monthly stock ranking model (EXP-13): 9 price signals ranked across the 500 most traded NSE shares, five f
- nse-hourly: The hourly plan-of-action check: re-values Utkarsh's holdings with the latest prices, checks each one against 
- nse-routine: The daily NSE routine: the pre-open brief (scan, news, deals, global cues, FII/DII flows) and the after-close 
- nse-setup: Setup and doctor for the NSE toolkit: creates config.json and the locked-down Upstox token file if missing, th
