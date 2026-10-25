"""The "Under Rs 100" funnel (HANDOFF section 10.1): which low-priced NSE shares are even worth looking at.

A low share price is a RISK factor, not a bargain: operators favour cheap, thin shares, and EXP-12 found small BSE-only
runs that fell 74-95%. So every guard is applied before any pattern or model sees a share. Point-in-time: at panel day
i only data up to i is used (data/history is survivorship-free), so the same funnel can be replayed for any past date.

A share passes on day i when ALL hold:
  price      raw close between floor and cap (default Rs 20-100; config "funnel_max_price" 100 or 150)
  series     NSE EQ that day (BE/BZ trade-for-trade and SME are out)
  history    at least 252 sessions, and it traded within the last 5 sessions
  liquidity  median daily traded value over the last 126 sessions >= Rs 2 crore
  locks      fewer than 10% of the last 126 sessions locked at one price (high = low: a circuit lock or no trading
             range; such shares cannot be exited when it matters)
  pump       NOT (a 6-month rise above 150% while the median traded value is below Rs 5 crore)
Today only (live lists, not point-in-time): not on NSE's GSM list, not on an ASM list (ndt/surveillance.py).
"""

FLOOR, CAP = 20.0, 100.0
MIN_SESSIONS = 252
WINDOW = 126
MIN_VALUE = 2e7
LOCK_SHARE = 0.10
PUMP_RISE, PUMP_VALUE = 1.50, 5e7
EQ = 69


def check(s, i, floor=FLOOR, cap=CAP):
    """(passes, reasons it fails [], facts {}) for Series s at panel day i."""
    k = s.upto(i)
    if k is None:
        return False, ["no session yet"], {}
    facts = {"close": s.raw[k]}
    why = []
    if i - s.day[k] > 5:
        why.append("not traded in the last 5 sessions")
    if not (floor <= s.raw[k] <= cap):
        why.append("price %.2f outside Rs %g-%g" % (s.raw[k], floor, cap))
    if s.series[k] != EQ:
        why.append("not series EQ (trade-for-trade or other)")
    if k + 1 < MIN_SESSIONS:
        why.append("fewer than %d sessions" % MIN_SESSIONS)
        return False, why, facts
    lo = k - WINDOW + 1
    vals = sorted(s.value[lo:k + 1])
    med = vals[len(vals) // 2]
    locks = sum(1 for j in range(lo, k + 1) if abs(s.h[j] - s.l[j]) <= 1e-9 * max(s.h[j], 1.0))
    rise = s.c[k] / s.c[lo] - 1 if s.c[lo] > 0 else 0.0
    facts.update(median_value=med, locked_share=locks / float(WINDOW), rise_6m=rise)
    if med < MIN_VALUE:
        why.append("median traded value Rs %.2f cr below Rs %g cr" % (med / 1e7, MIN_VALUE / 1e7))
    if locks >= LOCK_SHARE * WINDOW:
        why.append("locked at one price on %d of the last %d sessions" % (locks, WINDOW))
    if rise > PUMP_RISE and med < PUMP_VALUE:
        why.append("pump guard: up %.0f%% in 6 months on thin trading (Rs %.1f cr a day)" % (100 * rise, med / 1e7))
    return not why, why, facts


def members(p, i, floor=FLOOR, cap=CAP, include_etf=False):
    """[(symbol, facts)] that pass on panel day i, sorted by median traded value (largest first)."""
    out = []
    for sym, s in p.series.items():
        if (s.etf and not include_etf) or sym.startswith("BSE:"):
            continue
        k = s.upto(i)
        if k is None or not (floor <= s.raw[k] <= cap):
            continue
        ok, _, facts = check(s, i, floor, cap)
        if ok:
            out.append((sym, facts))
    out.sort(key=lambda x: -x[1]["median_value"])
    return out


def live_guards(symbols, lists):
    """{symbol: [reasons]} for today's GSM/ASM lists (ndt/surveillance.py load()); [] = clear."""
    from . import surveillance
    out = {}
    for sym in symbols:
        st = surveillance.status(sym, lists, policy="block")
        out[sym] = list(st.get("blocks", [])) + list(st.get("flags", []))
    return out
