"""Indian equity INTRADAY charges for one round trip (buy, then sell the same day).

Defaults are Upstox's published equity-intraday charges, read 2026-10-24 from
upstox.com/help-center (article 257381), and the STT rates as unchanged by
Budget 2026-27 (Zerodha's STT page, read 2026-10-24):

  brokerage        Rs 20 or 0.1% of the order value, whichever is LOWER, per executed order
  STT              0.025% of the SELL value
  exchange (NSE)   0.00307% of the value, both sides
  SEBI fee         Rs 10 per crore (0.0001%), both sides
  IPFT (NSE)       Rs 0.01 per crore, both sides (tiny, kept for completeness)
  stamp duty       0.003% of the BUY value
  GST              18% on brokerage + exchange + SEBI + IPFT

Every rate can be changed in config.json under "charges". Brokers round each
line to the paisa; this estimate is within a rupee or two of a contract note.
A stop that fills worse than its price, and the broker's auto square-off fee
(Upstox: Rs 50-75 + GST if you are still in at its cut-off) are NOT included.
"""

DEFAULT = {
    "as_of": "2026-10-24",
    "source": "Upstox equity intraday charges (help-center article 257381); STT per Budget 2026-27",
    "brokerage_flat": 20.0,
    "brokerage_pct": 0.1,
    "stt_sell_pct": 0.025,
    "exchange_pct": 0.00307,
    "sebi_per_crore": 10.0,
    "ipft_per_crore": 0.01,
    "stamp_buy_pct": 0.003,
    "gst_pct": 18.0,
    "auto_square_off_fee": 88.5,
}


def rates(cfg=None):
    r = dict(DEFAULT)
    r.update((cfg or {}).get("charges") or {})
    return r


def brokerage(value, r):
    return min(float(r["brokerage_flat"]), value * float(r["brokerage_pct"]) / 100.0)


def round_trip(qty, buy_price, sell_price, cfg=None):
    """Charges for buying qty at buy_price and selling at sell_price, intraday."""
    r = rates(cfg)
    q = float(qty)
    buy = q * float(buy_price)
    sell = q * float(sell_price)
    turnover = buy + sell
    brk = brokerage(buy, r) + brokerage(sell, r) if q > 0 else 0.0
    stt = sell * float(r["stt_sell_pct"]) / 100.0
    exch = turnover * float(r["exchange_pct"]) / 100.0
    sebi = turnover * float(r["sebi_per_crore"]) / 1e7
    ipft = turnover * float(r["ipft_per_crore"]) / 1e7
    stamp = buy * float(r["stamp_buy_pct"]) / 100.0
    gst = (brk + exch + sebi + ipft) * float(r["gst_pct"]) / 100.0
    total = brk + stt + exch + sebi + ipft + stamp + gst
    return {"brokerage": round(brk, 2), "stt": round(stt, 2), "exchange": round(exch, 2),
            "sebi": round(sebi, 2), "ipft": round(ipft, 4), "stamp": round(stamp, 2), "gst": round(gst, 2),
            "total": round(total, 2), "turnover": round(turnover, 2)}


def net_pnl(qty, buy_price, sell_price, cfg=None):
    gross = float(qty) * (float(sell_price) - float(buy_price))
    ch = round_trip(qty, buy_price, sell_price, cfg)
    return round(gross, 2), ch["total"], round(gross - ch["total"], 2)


def per_share(qty, buy_price, sell_price, cfg=None):
    """Charges per share for this round trip (for R in rupees per share)."""
    if not qty:
        return 0.0
    return round_trip(qty, buy_price, sell_price, cfg)["total"] / float(qty)


# ---------------------------------------------------------------- delivery (CNC) orders

DELIVERY = {
    "as_of": "2026-10-25",
    "source": "upstox.com/brokerage-charges (equity delivery, read 2026-10-25); STT schedule (ETF units: "
              "0.001% on sale only since 1 Jun 2013; gold/debt ETFs: none)",
    "brokerage_flat": 20.0,          # Rs per executed order
    "dp_per_scrip_sell": 20.0,       # Rs per scrip per day, sell days only (CDSL 3.5 + Upstox 16.5), + GST
    "stt_stock_pct": 0.1,            # buy and sell
    "stt_equity_etf_sell_pct": 0.001,
    "stamp_buy_pct": 0.015,
    "exchange_pct": 0.00307,
    "sebi_per_crore": 10.0,
    "ipft_per_crore": 0.01,
    "gst_pct": 18.0,
}


def delivery_rates(cfg=None):
    r = dict(DELIVERY)
    r.update((cfg or {}).get("delivery_charges") or {})
    return r


def delivery_order(value, side, kind="stock", cfg=None, dp=True, r=None, exchange_pct=None):
    """Charges for ONE delivery order of `value` rupees. side "buy" or "sell"; kind "stock", "equity_etf"
    (NIFTYBEES and other equity ETFs) or "other_etf" (gold, silver, debt/liquid ETFs). dp=True adds the
    depository charge on a sell (once per scrip per day: pass dp=False for a second sell of the same scrip that
    day). exchange_pct overrides the exchange transaction charge (% per side; BSE's depends on the scrip group).
    Returns the total in rupees (a float); slippage is not included."""
    r = r or delivery_rates(cfg)
    v = float(value)
    if v <= 0:
        return 0.0
    brk = float(r["brokerage_flat"])
    if kind == "stock":
        stt = v * float(r["stt_stock_pct"]) / 100.0
    elif kind == "equity_etf" and side == "sell":
        stt = v * float(r["stt_equity_etf_sell_pct"]) / 100.0
    else:
        stt = 0.0
    stamp = v * float(r["stamp_buy_pct"]) / 100.0 if side == "buy" else 0.0
    exch = v * float(r["exchange_pct"] if exchange_pct is None else exchange_pct) / 100.0
    sebi = v * float(r["sebi_per_crore"]) / 1e7
    ipft = v * float(r["ipft_per_crore"]) / 1e7
    dpc = float(r["dp_per_scrip_sell"]) if (side == "sell" and dp) else 0.0
    gst = (brk + exch + sebi + ipft + dpc) * float(r["gst_pct"]) / 100.0
    return brk + stt + stamp + exch + sebi + ipft + dpc + gst
