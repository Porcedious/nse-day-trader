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
