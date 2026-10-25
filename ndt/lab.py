"""Strategy Lab: slower investing styles tested on NSE's own daily history (ndt/history.py panel).

Every style here is a published rule (sources in STRATEGIES), registered in EXPERIMENTS.md (EXP-11) before it was
run, and simulated the same honest way:

  data        NSE bhavcopy, every EQ share that traded each day, delisted ones included (no survivorship bias);
              prices adjusted for splits, bonuses, rights and dividends (total return); ETFs (NIFTYBEES 2002+,
              GOLDBEES 2007+) for the index and gold.
  universe    rebuilt every month from data known then: shares (not ETFs) in the EQ series, at least 252
              sessions of history, raw close >= Rs 20, ranked by their median daily traded value over the last 126
              sessions ("top 200" is a stand-in for NIFTY 200: NSE's past index lists are not free).
  timing      signals at the CLOSE of day t, orders filled at the OPEN of the next session the share trades
              (never the same bar). A share locked at its upper circuit (open = high = low, up on the day) cannot
              be bought that day, locked at the lower circuit cannot be sold: the order waits (buys up to 5 days).
  costs       Upstox delivery charges per order (ndt/costs.py delivery_order: Rs 20 brokerage, Rs 20 + GST DP
              charge per scrip on a sell day, STT 0.1% both sides on shares, stamp, exchange, SEBI, GST) plus
              slippage 0.10% a side (liquidity rank <= 200), 0.25% (other shares), 0.05% (ETFs). Whole shares only.
              Orders are capped at 2% of the share's median daily traded value. Today's charges are applied to
              every past year (they were higher before ~2015, so early results are, if anything, flattering).
  cash        idle cash earns CASH_RATE a year (an assumption: a liquid fund / LIQUIDBEES; T-bills averaged
              roughly 6-7% over 2003-2026). Stated next to every result.
  tax         optional (tax=True): today's rules applied to every year (they were different before 2018 and
              2024): listed shares and equity ETFs STCG 20% (held <= 12 months), LTCG 12.5% above Rs 1.25 lakh per
              financial year; gold ETF short-term gains at a 30% slab assumption, long-term 12.5%; interest on cash
              at 30%. Losses offset gains within the year and carry forward. Tax is paid at each 31 March (selling
              holdings pro rata if cash is short), and the final value is after selling everything and paying tax.

Nothing here predicts prices or places orders. A style's numbers are what its rules would have done; the past
does not promise the future, and every style here has fallen 30-70% at some point.
"""

import bisect
import datetime
import math

from . import costs

CASH_RATE = 0.06
RF = 0.06                        # risk-free rate for Sharpe (same assumption as cash)
START = datetime.date(2003, 1, 1)
DEV_END = datetime.date(2014, 12, 31)     # development half: 2003-2014; held-out: 2015 onward
TOP_LIQ = 500
LIQ_WINDOW = 126
MIN_HISTORY = 252
MIN_PRICE = 20.0
ORDER_CAP_OF_VALUE = 0.02
BUY_WAIT_DAYS = 5
SLIP_TOP = 0.0010
SLIP_OTHER = 0.0025
SLIP_ETF = 0.0005
SLIP_BSE_ONLY = 0.0050           # BSE-only shares (EXP-12): thin order books, so a wider spread is assumed
BSE_EXCH_AB = 0.00375            # % per side, BSE groups A/B (BSE fee page, notice 20221109-7, read 2026-10-25)
BSE_EXCH_X = 0.1                 # % per side, BSE groups X/XT/Z (Rs 10,000 a crore, same page)
TRADABLE = (69, 88)              # series codes a universe may use: NSE EQ / BSE A,B (69), BSE X (88)
STCG, LTCG, LTCG_EXEMPT = 0.20, 0.125, 125000.0
SLAB = 0.30
NIFTY_ETF, GOLD_ETF = "NIFTYBEES", "GOLDBEES"


# ---------------------------------------------------------------- per-share indicators (computed once, lazily)

class Ind:
    """Rolling indicators for one Series, in O(n) once. All on adjusted prices."""

    def __init__(self, s):
        self.s = s
        n = len(s)
        c = s.c
        self.pc = array_prefix(c)
        self.pv = array_prefix(s.value)
        lr = [0.0] * n
        for k in range(1, n):
            lr[k] = math.log(c[k] / c[k - 1]) if c[k - 1] > 0 and c[k] > 0 else 0.0
        self.lr = lr
        self.p1 = array_prefix(lr)
        self.p2 = array_prefix([x * x for x in lr])
        self._cache = {}

    def sma(self, k, n):
        if k + 1 < n:
            return None
        return (self.pc[k + 1] - self.pc[k + 1 - n]) / n

    def mean_value(self, k, n):
        if k + 1 < n:
            return None
        return (self.pv[k + 1] - self.pv[k + 1 - n]) / n

    def vol(self, k, n=252):
        """Annualised std of the last n daily log returns ending at k (needs n+1 sessions)."""
        if k < n:
            return None
        a = self.p1[k + 1] - self.p1[k + 1 - n]
        b = self.p2[k + 1] - self.p2[k + 1 - n]
        var = (b - a * a / n) / (n - 1)
        return math.sqrt(max(var, 0.0) * 252.0)

    def roll(self, name):
        if name in self._cache:
            return self._cache[name]
        s = self.s
        if name == "maxc252":
            v = rolling_extreme(s.c, 252, max)
        elif name == "minl252":
            v = rolling_extreme(s.l, 252, min)
        elif name == "maxh252":
            v = rolling_extreme(s.h, 252, max)
        elif name == "maxc20prev":
            m = rolling_extreme(s.c, 20, max)
            v = [None] + m[:-1]
        elif name == "atr42":
            tr = [s.h[0] - s.l[0]]
            for k in range(1, len(s)):
                pc = s.c[k - 1]
                tr.append(max(s.h[k] - s.l[k], abs(s.h[k] - pc), abs(s.l[k] - pc)))
            p = array_prefix(tr)
            v = [None if k < 41 else (p[k + 1] - p[k - 41]) / 42.0 for k in range(len(s))]
        else:
            raise KeyError(name)
        self._cache[name] = v
        return v


def array_prefix(xs):
    out = [0.0]
    t = 0.0
    for x in xs:
        t += x
        out.append(t)
    return out


def rolling_extreme(xs, n, fn):
    """fn (max or min) over the last n values ending at each k (fewer at the start)."""
    from collections import deque
    dq = deque()
    out = []
    better = (lambda a, b: a >= b) if fn is max else (lambda a, b: a <= b)
    for k, x in enumerate(xs):
        while dq and better(x, xs[dq[-1]]):
            dq.pop()
        dq.append(k)
        if dq[0] <= k - n:
            dq.popleft()
        out.append(xs[dq[0]])
    return out


# ---------------------------------------------------------------- market context shared by strategies

class Market:
    def __init__(self, panel):
        self.p = panel
        self.dates = panel.dates
        self._ind = {}
        self._liq = {}
        self.month_ends = [i for i in range(len(self.dates) - 1) if self.dates[i].month != self.dates[i + 1].month]
        self._me_set = set(self.month_ends)
        self.stocks = [s for s in panel.series.values() if not s.etf]

    def ind(self, s):
        x = self._ind.get(s.symbol)
        if x is None:
            x = self._ind[s.symbol] = Ind(s)
        return x

    def is_month_end(self, i):
        return i in self._me_set

    def month_end_before(self, i, months_back):
        """Panel index of the last trading day of the month `months_back` months before day i's month."""
        d = self.dates[i]
        y, m = d.year, d.month - months_back
        while m <= 0:
            y, m = y - 1, m + 12
        nxt = datetime.date(y + (m == 12), m % 12 + 1, 1)
        return self.p.day_index(nxt - datetime.timedelta(days=1))

    def liquidity(self, i):
        """[(symbol, median value)] ranked, for the universe rule, as known at the close of day i.
        Computed for month-end days (and day i itself when asked for a day that is not one)."""
        if i in self._liq:
            return self._liq[i]
        rows = []
        for s in self.stocks:
            k = s.upto(i)
            if k is None or k < MIN_HISTORY or i - s.day[k] > 5:
                continue
            if s.raw[k] < MIN_PRICE or s.series[k] not in TRADABLE:
                continue
            vals = sorted(s.value[k - LIQ_WINDOW + 1:k + 1])
            rows.append((s.symbol, vals[len(vals) // 2]))
        rows.sort(key=lambda r: -r[1])
        rows = rows[:TOP_LIQ]
        self._liq[i] = rows
        return rows

    def table_for(self, i):
        """The latest month-end liquidity table on or before day i."""
        j = bisect.bisect_right(self.month_ends, i) - 1
        return self.liquidity(self.month_ends[j]) if j >= 0 else []

    def universe(self, i, top):
        """The top `top` symbols of the latest month-end liquidity table on or before day i."""
        return [sym for sym, _ in self.table_for(i)[:top]]

    def rank(self, i):
        j = bisect.bisect_right(self.month_ends, i) - 1
        if j < 0:
            return {}
        key = ("rank", self.month_ends[j])
        r = self._liq.get(key)
        if r is None:
            r = self._liq[key] = {sym: n + 1 for n, (sym, _) in enumerate(self.liquidity(self.month_ends[j]))}
        return r

    def median_value(self, i, sym):
        for s_, v in self.table_for(i):
            if s_ == sym:
                return v
        return None


# ---------------------------------------------------------------- the simulator

class Sim:
    """A long-only cash account trading delivery at the next open."""

    def __init__(self, mkt, capital, tax=False, cfg=None, cash_rate=CASH_RATE):
        self.m = mkt
        self.p = mkt.p
        self.cash = float(capital)
        self.capital = float(capital)
        self.units = {}                   # symbol -> adjusted units
        self.lots = {}                    # symbol -> [[day index, units, cost per unit (rupees)]]
        self.entry = {}                   # symbol -> dict(day, price_adj, high_adj, stop)
        self.orders = {}                  # symbol -> ("buy", rupees, day placed) | ("sell", None, day) | ("resize", rupees, day)
        self.tax = tax
        self.rates = costs.delivery_rates(cfg)
        self.cash_rate = cash_rate
        self.curve = []                   # (day index, equity)
        self.log = {"buys": 0, "sells": 0, "costs": 0.0, "slippage": 0.0, "turnover": 0.0, "unaffordable": 0,
                    "circuit_waits": 0, "capped": 0, "stopped_trading": [], "round_trips": [], "taxes": 0.0,
                    "cancelled": 0}
        self.ledger = {"st": 0.0, "lt": 0.0, "lt_gold": 0.0, "st_gold": 0.0, "interest": 0.0}
        self.carry = {"st": 0.0, "lt": 0.0}
        self.last_price = {}

    # ---- prices
    def series(self, sym):
        return self.p.series.get(sym)

    def price_adj(self, sym, i):
        s = self.series(sym)
        k = s.upto(i) if s else None
        if k is None:
            return self.last_price.get(sym)
        return s.c[k]

    def equity(self, i):
        e = self.cash
        for sym, u in self.units.items():
            px = self.price_adj(sym, i)
            if px is not None:
                e += u * px
        return e

    def weight(self, sym, i, eq=None):
        eq = eq or self.equity(i)
        px = self.price_adj(sym, i)
        return (self.units.get(sym, 0.0) * px / eq) if (px and eq > 0) else 0.0

    def kind(self, sym):
        s = self.series(sym)
        if s is not None and s.etf:
            return "other_etf" if sym in (GOLD_ETF, "LIQUIDBEES") or "GOLD" in sym or "SILVER" in sym else "equity_etf"
        return "stock"

    def slip(self, sym, i):
        if self.kind(sym) != "stock":
            return SLIP_ETF
        if sym.startswith("BSE:"):
            return SLIP_BSE_ONLY
        r = self.m.rank(i).get(sym)
        return SLIP_TOP if (r is not None and r <= 200) else SLIP_OTHER

    def exch(self, sym, s, k):
        """Exchange transaction charge (% per side) for this share's session, or None for NSE's default."""
        if not sym.startswith("BSE:"):
            return None
        return BSE_EXCH_X if s.series[k] in (88, 66) else BSE_EXCH_AB

    # ---- orders (placed at the close of day i, filled at the next session's open)
    def buy(self, sym, rupees, i):
        if rupees > 0:
            self.orders[sym] = ("buy", float(rupees), i)

    def sell(self, sym, i):
        if self.units.get(sym, 0) > 0:
            self.orders[sym] = ("sell", None, i)

    def resize(self, sym, rupees, i):
        self.orders[sym] = ("resize", float(rupees), i)

    def target(self, weights, i, band=0.20):
        """Rebalance to weights {symbol: fraction of equity} at the next open: sell what is not in it, buy what is
        new, resize a holding only when it is more than `band` (relative) away from its target."""
        eq = self.equity(i)
        for sym in list(self.units):
            if sym not in weights:
                self.sell(sym, i)
        for sym, w in weights.items():
            want = w * eq
            have = self.units.get(sym, 0.0) * (self.price_adj(sym, i) or 0.0)
            if have <= 0:
                self.buy(sym, want, i)
            elif abs(have - want) > band * want:
                self.resize(sym, want, i)
            elif sym in self.orders:
                del self.orders[sym]

    # ---- execution
    def _fill_ok(self, s, k, side):
        """False when the share is locked at a circuit in the direction we need to trade."""
        o, h, l = s.o[k], s.h[k], s.l[k]
        if abs(h - l) > 1e-9 * max(h, 1.0) or abs(o - h) > 1e-9 * max(h, 1.0):
            return True
        prev = s.c[k - 1] if k > 0 else o
        up = s.c[k] >= prev
        return not ((side == "buy" and up) or (side == "sell" and not up))

    def _sell_units(self, sym, units, i, s, k, dp_done):
        if units <= 0:
            return 0.0, dp_done
        mult = s.mult(k)
        raw_open = s.o[k] / mult
        slip = self.slip(sym, i)
        px_raw = raw_open * (1 - slip)
        value = units * s.o[k] * (1 - slip)
        ch = costs.delivery_order(value, "sell", self.kind(sym), r=self.rates, dp=not dp_done,
                                  exchange_pct=self.exch(sym, s, k))
        self.cash += value - ch
        self.log["costs"] += ch
        self.log["slippage"] += units * s.o[k] * slip
        self.log["turnover"] += value
        self.log["sells"] += 1
        self._realise(sym, units, (value - ch) / units, i)
        self.units[sym] = self.units.get(sym, 0.0) - units
        if self.units[sym] <= 1e-9:
            self.units.pop(sym, None)
            e = self.entry.pop(sym, None)
            if e:
                self.log["round_trips"].append((e["day"], i, sym, s.o[k] * (1 - slip) / e["price_adj"] - 1.0))
        return value - ch, True

    def _buy_rupees(self, sym, rupees, i, s, k):
        mult = s.mult(k)
        raw_open = s.o[k] / mult
        slip = self.slip(sym, i)
        px_raw = raw_open * (1 + slip)
        mv = self.m.median_value(i, sym) if self.kind(sym) == "stock" else None
        if mv and rupees > ORDER_CAP_OF_VALUE * mv:
            rupees = ORDER_CAP_OF_VALUE * mv
            self.log["capped"] += 1
        rupees = min(rupees, self.cash)
        est = 1.0 + (0.0013 if self.kind(sym) == "stock" else 0.0003)
        shares = int(max(rupees - 24.0, 0.0) / (px_raw * est))
        while shares > 0:
            value = shares * px_raw
            ch = costs.delivery_order(value, "buy", self.kind(sym), r=self.rates, exchange_pct=self.exch(sym, s, k))
            if value + ch <= self.cash + 1e-6:
                break
            shares -= 1
        if shares <= 0:
            self.log["unaffordable"] += 1
            return False
        value = shares * px_raw
        ch = costs.delivery_order(value, "buy", self.kind(sym), r=self.rates, exchange_pct=self.exch(sym, s, k))
        units = shares / mult
        self.cash -= value + ch
        self.log["costs"] += ch
        self.log["slippage"] += shares * raw_open * slip
        self.log["turnover"] += value
        self.log["buys"] += 1
        if sym.startswith("BSE:"):
            self.log["bse_buys"] = self.log.get("bse_buys", 0) + 1
            self.log["bse_turnover"] = self.log.get("bse_turnover", 0.0) + value
        self.units[sym] = self.units.get(sym, 0.0) + units
        self.lots.setdefault(sym, []).append([i, units, (value + ch) / units])
        if sym not in self.entry:
            self.entry[sym] = {"day": i, "price_raw": px_raw, "price_adj": px_raw * mult, "high": s.c[k], "stop": None}
        return True

    def execute(self, i):
        if not self.orders:
            return
        sells = [x for x in self.orders.items() if x[1][0] == "sell"]
        resizes = [x for x in self.orders.items() if x[1][0] == "resize"]
        buys = [x for x in self.orders.items() if x[1][0] == "buy"]
        dp = set()
        done = []
        for sym, (_, _, placed) in sells:
            s = self.series(sym)
            k = s.at(i) if s else None
            if k is None:
                if s is None or s.day[-1] < i:
                    self._stopped_trading(sym, i)
                    done.append(sym)
                continue
            if not self._fill_ok(s, k, "sell"):
                self.log["circuit_waits"] += 1
                continue
            _, d = self._sell_units(sym, self.units.get(sym, 0.0), i, s, k, sym in dp)
            dp.add(sym)
            done.append(sym)
        for sym, (_, rupees, placed) in resizes:
            s = self.series(sym)
            k = s.at(i) if s else None
            if k is None:
                continue
            have = self.units.get(sym, 0.0) * s.o[k]
            if have > rupees:
                if self._fill_ok(s, k, "sell"):
                    self._sell_units(sym, (have - rupees) / s.o[k], i, s, k, sym in dp)
                    dp.add(sym)
                    done.append(sym)
            else:
                buys.append((sym, ("buy", rupees - have, placed)))
                done.append(sym)
        for sym, (_, rupees, placed) in buys:
            s = self.series(sym)
            k = s.at(i) if s else None
            if k is None or not self._fill_ok(s, k, "buy"):
                if k is not None:
                    self.log["circuit_waits"] += 1
                if i - placed > BUY_WAIT_DAYS:
                    self.log["cancelled"] += 1
                    done.append(sym)
                continue
            self._buy_rupees(sym, rupees, i, s, k)
            done.append(sym)
        for sym in done:
            self.orders.pop(sym, None)

    def _stopped_trading(self, sym, i):
        """A holding with no more sessions (merger, delisting, long suspension): valued at its last close and
        turned into cash (the log lists every case so a result that depends on it can be checked)."""
        u = self.units.pop(sym, 0.0)
        s = self.series(sym)
        px = s.c[-1] if s is not None else self.last_price.get(sym, 0.0)
        value = u * px
        self.cash += value
        self._realise(sym, u, px if u else 0.0, i)
        self.entry.pop(sym, None)
        self.log["stopped_trading"].append((self.p.dates[i].isoformat(), sym, round(value, 2)))

    # ---- tax
    def _realise(self, sym, units, proceeds_per_unit, i):
        lots = self.lots.get(sym, [])
        left = units
        gold = self.kind(sym) == "other_etf"
        while left > 1e-12 and lots:
            lot = lots[0]
            take = min(left, lot[1])
            gain = take * (proceeds_per_unit - lot[2])
            long = (self.p.dates[i] - self.p.dates[lot[0]]).days > 365
            if gold:
                self.ledger["lt_gold" if long else "st_gold"] += gain
            else:
                self.ledger["lt" if long else "st"] += gain
            lot[1] -= take
            left -= take
            if lot[1] <= 1e-12:
                lots.pop(0)

    def _tax_due(self, final=False):
        st = self.ledger["st"] + self.carry["st"]
        lt = self.ledger["lt"] + self.carry["lt"]
        if st < 0:                       # short-term losses may also offset long-term gains
            lt += st
            st = 0.0
            if lt < 0:
                self.carry["st"], self.carry["lt"] = lt, 0.0
                lt = 0.0
            else:
                self.carry["st"] = 0.0
        else:
            self.carry["st"] = 0.0
        if lt < 0:
            self.carry["lt"] = lt
            lt = 0.0
        elif st >= 0:
            self.carry["lt"] = 0.0
        tax = STCG * st + LTCG * max(0.0, lt - LTCG_EXEMPT)
        tax += SLAB * max(0.0, self.ledger["st_gold"]) + LTCG * max(0.0, self.ledger["lt_gold"])
        tax += SLAB * max(0.0, self.ledger["interest"])
        for k in self.ledger:
            self.ledger[k] = 0.0
        return tax

    def pay_tax(self, i):
        tax = self._tax_due()
        if tax <= 0:
            return
        self.log["taxes"] += tax
        if self.cash < tax:
            short = tax - self.cash
            eq = self.equity(i) - self.cash
            if eq > 0:
                f = min(1.0, short / eq)
                for sym in list(self.units):
                    px = self.price_adj(sym, i)
                    u = self.units[sym] * f
                    self._realise(sym, u, px, i)
                    self.units[sym] -= u
                    self.cash += u * px
        self.cash -= tax

    def liquidate_after_tax(self, i):
        """Value after selling everything at day i's close (with charges) and paying the remaining tax."""
        cash = self.cash
        saved = (dict(self.ledger), dict(self.carry), {k: [l[:] for l in v] for k, v in self.lots.items()})
        for sym, u in list(self.units.items()):
            px = self.price_adj(sym, i)
            if not px:
                continue
            value = u * px * (1 - self.slip(sym, i))
            s = self.series(sym)
            k = s.upto(i) if s else None
            ch = costs.delivery_order(value, "sell", self.kind(sym), r=self.rates,
                                      exchange_pct=self.exch(sym, s, k) if k is not None else None)
            cash += value - ch
            self._realise(sym, u, (value - ch) / u, i)
        cash -= self._tax_due() if self.tax else 0.0
        self.ledger, self.carry, self.lots = saved
        return cash

    # ---- the daily loop
    def run(self, strategy, start_i, end_i):
        prev_i = None
        for i in range(start_i, end_i + 1):
            if prev_i is not None and self.cash > 0:
                days = (self.p.dates[i] - self.p.dates[prev_i]).days
                interest = self.cash * ((1 + self.cash_rate) ** (days / 365.0) - 1)
                self.cash += interest
                self.ledger["interest"] += interest
            self.execute(i)
            for sym in list(self.units):
                s = self.series(sym)
                if s is not None and s.day[-1] < i - 10:
                    self._stopped_trading(sym, i)
                    self.orders.pop(sym, None)
            for sym in self.units:
                px = self.price_adj(sym, i)
                if px is not None:
                    self.last_price[sym] = px
            strategy.on_close(self, i)
            self.curve.append((i, self.equity(i)))
            if self.tax and i + 1 <= end_i:
                d, nd = self.p.dates[i], self.p.dates[i + 1]
                fy_end = datetime.date(d.year if d.month <= 3 else d.year + 1, 3, 31)
                if d <= fy_end < nd:
                    self.pay_tax(i)
            prev_i = i
        return self


# ---------------------------------------------------------------- strategies

class Strategy:
    id = name = tier = ""
    summary = rules = ""
    sources = ()
    needs = ()                       # symbols that must exist (ETFs)
    first_year = START.year
    published = None                 # year the rule (or its index) went public: results after it are the cleanest

    def start_index(self, mkt):
        i = mkt.p.day_index(max(START, datetime.date(self.first_year, 1, 1)))
        for sym in self.needs:
            s = mkt.p.series.get(sym)
            if s is None:
                return None
            i = max(i, s.day[0] + (260 if self.first_year == START.year else 0))
        return max(i, 0)

    def on_close(self, sim, i):
        raise NotImplementedError


class NiftyHold(Strategy):
    id, name, tier = "nifty_hold", "NIFTY 50 index (buy and hold)", "low"
    summary = "Buy NIFTYBEES (the NIFTY 50 ETF) once and hold. The yardstick every other style must beat."
    rules = "Day 1: put all cash into NIFTYBEES at the next open. Never sell."
    sources = ("SPIVA India Mid-Year 2026: 74-85% of large-cap funds lag the index over 3-10 years",)
    needs = (NIFTY_ETF,)
    published = 2002

    def on_close(self, sim, i):
        if not sim.units and NIFTY_ETF not in sim.orders and sim.cash > 1000:
            sim.buy(NIFTY_ETF, sim.cash, i)


class IndexTrend(Strategy):
    id, name, tier = "index_trend", "NIFTY 50 + 10-month trend filter", "low"
    summary = ("Hold NIFTYBEES while it is above its 10-month average; otherwise sit in cash (liquid fund). "
               "Built to soften crashes, not to earn more.")
    rules = ("On the last trading day of each month: if NIFTYBEES' close is above the average of its last 10 "
             "month-end closes (this one included), hold NIFTYBEES from the next open; otherwise sell and hold cash.")
    sources = ("Faber, A Quantitative Approach to Tactical Asset Allocation (2007)",
               "Capitalmind (2020): timing reduced drawdowns but buy-and-hold won 12 of 16 years (before costs)")
    needs = (NIFTY_ETF,)
    published = 2007

    def on_close(self, sim, i):
        m = sim.m
        if not m.is_month_end(i):
            return
        s = sim.series(NIFTY_ETF)
        closes = []
        for back in range(10):
            j = i if back == 0 else m.month_end_before(i, back)
            k = s.upto(j)
            if k is None:
                return
            closes.append(s.c[k])
        if closes[0] > sum(closes) / 10.0:
            sim.target({NIFTY_ETF: 0.995}, i, band=0.5)
        else:
            sim.target({}, i)


class Allocation(Strategy):
    id, name, tier = "allocation_60_20_20", "60% NIFTY / 20% gold / 20% cash", "low"
    summary = ("Spread across NIFTYBEES, GOLDBEES and cash (liquid fund), rebalanced when a part drifts 5 points "
               "or once a year. The calmest option here.")
    rules = ("Targets 60% NIFTYBEES, 20% GOLDBEES, 20% cash. At each month end, rebalance all three back to target "
             "if any part is more than 5 percentage points away, and at every December month end.")
    sources = ("FundsIndia (Oct 2026): 70/15/15 equity/debt/gold 12.3% a year vs 11.0% all-equity over 20 years, "
               "max drawdown 29.2% vs 59.5%",)
    needs = (NIFTY_ETF, GOLD_ETF)
    first_year = 2007
    published = 2007

    def on_close(self, sim, i):
        m = sim.m
        if not m.is_month_end(i) and sim.units:
            return
        tgt = {NIFTY_ETF: 0.60, GOLD_ETF: 0.20}
        eq = sim.equity(i)
        drift = any(abs(sim.weight(s, i, eq) - w) > 0.05 for s, w in tgt.items())
        if not sim.units or drift or (m.is_month_end(i) and sim.p.dates[i].month == 12):
            sim.target(tgt, i, band=0.02)


class LowVol(Strategy):
    id, name, tier = "lowvol30", "Low volatility 30 (NIFTY100 Low Vol 30 rules)", "medium"
    summary = ("Every quarter, hold the 30 calmest of the 100 most traded shares, weighted toward the calmest. "
               "Falls less in crashes, lags in strong rallies.")
    rules = ("Last trading day of Feb/May/Aug/Nov: universe = top 100 by median traded value (126 sessions). "
             "Volatility = std of 252 daily log returns. Hold the 30 lowest; a holding stays while it ranks in the "
             "lowest 60. Weights = 1/volatility, normalised (max 10%). Trade at the next open; resize only when "
             "a weight is 20% off target.")
    sources = ("NSE methodology: NIFTY100 Low Volatility 30 (launched Jul 2016, history from 2005)",
               "Joshipura & Joshipura (2016), low-volatility anomaly in Indian equities")
    published = 2016
    TOP, N, KEEP = 100, 30, 60
    MONTHS = (2, 5, 8, 11)

    def on_close(self, sim, i):
        m = sim.m
        if not (m.is_month_end(i) and sim.p.dates[i].month in self.MONTHS) and (sim.units or sim.orders):
            return
        if not m.is_month_end(i):
            return
        vols = []
        for sym in m.universe(i, self.TOP):
            s = sim.series(sym)
            k = s.upto(i)
            v = m.ind(s).vol(k, 252)
            if v:
                vols.append((v, sym))
        vols.sort()
        rank = {sym: n + 1 for n, (_, sym) in enumerate(vols)}
        keep = [sym for sym in sim.units if rank.get(sym, 999) <= self.KEEP]
        pick = keep[:]
        for _, sym in vols:
            if len(pick) >= self.N:
                break
            if sym not in pick:
                pick.append(sym)
        vol_of = {sym: v for v, sym in vols}
        inv = {sym: 1.0 / vol_of[sym] for sym in pick}
        tot = sum(inv.values())
        w = {sym: min(0.10, x / tot) * 0.995 for sym, x in inv.items()}
        sim.target(w, i, band=0.20)


def _zscores(xs):
    n = len(xs)
    mu = sum(xs) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (n - 1)) if n > 1 else 0.0
    return [(x - mu) / sd if sd > 0 else 0.0 for x in xs]


class Momentum30(Strategy):
    id, name, tier = "momentum30", "Momentum 30 (NIFTY200 Momentum 30 rules)", "higher"
    summary = ("Twice a year, hold the 30 strongest of the 200 most traded shares, strength measured by 6- and "
               "12-month returns per unit of risk. Big gains in trends, deep falls when trends reverse.")
    rules = ("Last trading day of May and November: universe = top 200 by median traded value. R12 and R6 = "
             "returns from the month ends 12 and 6 months back; sigma = annualised std of 252 daily log returns; "
             "z-scores of R12/sigma and R6/sigma across the universe, averaged 50/50. Hold the top 30: the top 15 "
             "always, a holding stays while it ranks in the top 45. Equal weights (NSE weights by free-float "
             "market cap x score, which is not in the free data). Trade at the next open.")
    sources = ("NSE methodology: NIFTY200 Momentum 30 (launched Aug 2020, history from 2005)",
               "IIM Ahmedabad Indian four-factor data library (momentum WML +10.65% a year since 1994, long-short)")
    published = 2020
    TOP, N, CORE, KEEP = 200, 30, 15, 45
    MONTHS = (5, 11)

    def score(self, sim, i, universe):
        m = sim.m
        j12, j6 = m.month_end_before(i, 12), m.month_end_before(i, 6)
        rows = []
        for sym in universe:
            s = sim.series(sym)
            k = s.upto(i)
            k12, k6 = s.upto(j12), s.upto(j6)
            if k is None or k12 is None or k6 is None or k - k12 < 200:
                continue
            sig = m.ind(s).vol(k, 252)
            if not sig:
                continue
            rows.append((sym, (s.c[k] / s.c[k12] - 1) / sig, (s.c[k] / s.c[k6] - 1) / sig))
        if len(rows) < 10:
            return []
        z12 = _zscores([r[1] for r in rows])
        z6 = _zscores([r[2] for r in rows])
        out = [(0.5 * a + 0.5 * b, r[0]) for r, a, b in zip(rows, z12, z6)]
        out.sort(reverse=True)
        return [sym for _, sym in out]

    def on_close(self, sim, i):
        m = sim.m
        if not m.is_month_end(i):
            return
        if sim.p.dates[i].month not in self.MONTHS and (sim.units or sim.orders):
            return
        ranked = self.score(sim, i, m.universe(i, self.TOP))
        if not ranked:
            return
        rank = {sym: n + 1 for n, sym in enumerate(ranked)}
        pick = ranked[:self.CORE]
        for sym in sim.units:
            if rank.get(sym, 999) <= self.KEEP and sym not in pick:
                pick.append(sym)
        for sym in ranked:
            if len(pick) >= self.N:
                break
            if sym not in pick:
                pick.append(sym)
        pick = pick[:self.N]
        sim.target({sym: 0.995 / len(pick) for sym in pick}, i, band=0.20)


class Momentum12(Strategy):
    id, name, tier = "momentum12_1", "Monthly momentum, top 12 (12-1 month returns)", "higher"
    summary = ("Every month, hold the 12 shares with the best returns over the past year (skipping the latest "
               "month) among the 200 most traded. The classic academic momentum rule.")
    rules = ("Last trading day of each month: universe = top 200 by median traded value. Score = return from the "
             "month end 12 months back to the month end 1 month back. Hold the top 12, equal weight; a holding "
             "stays while it ranks in the top 24. Trade at the next open.")
    sources = ("Jegadeesh & Titman (1993); Zerodha Varsity Module 10 ch. 16 (momentum portfolio, top 12 monthly)",
               "IIM Ahmedabad four-factor library (WML uses t-12..t-1)")
    published = 1993
    TOP, N, KEEP = 200, 12, 24

    def on_close(self, sim, i):
        m = sim.m
        if not m.is_month_end(i):
            return
        j1, j12 = m.month_end_before(i, 1), m.month_end_before(i, 12)
        rows = []
        for sym in m.universe(i, self.TOP):
            s = sim.series(sym)
            k1, k12 = s.upto(j1), s.upto(j12)
            if k1 is None or k12 is None or k1 - k12 < 180:
                continue
            rows.append((s.c[k1] / s.c[k12] - 1, sym))
        if len(rows) < 20:
            return
        rows.sort(reverse=True)
        rank = {sym: n + 1 for n, (_, sym) in enumerate(rows)}
        pick = [sym for sym in sim.units if rank.get(sym, 999) <= self.KEEP]
        for _, sym in rows:
            if len(pick) >= self.N:
                break
            if sym not in pick:
                pick.append(sym)
        sim.target({sym: 0.995 / len(pick) for sym in pick}, i, band=0.25)


class Breakout(Strategy):
    id, name, tier = "breakout_trail", "52-week-high breakout, wide trailing stop", "higher"
    summary = ("Buy a share the day it closes at a 1-year high; hold until it falls about 10 average daily ranges "
               "below its best close. Many small losses, a few large winners.")
    rules = ("Daily, universe = top 500 by median traded value (latest month end). Entry: today's close is the "
             "highest close of the last 252 sessions; buy at the next open, 10 slots of 10% of equity each, "
             "calmest first (lowest ATR(42)/close) when there are more signals than free slots. Stop: highest "
             "close since entry x (1 - 10 x ATR(42)/close), only ever raised; sell at the next open after a close "
             "below it. No target, no time limit.")
    sources = ("Wilcox & Crittenden, Does Trend Following Work on Stocks? (2005): all-time highs, 10 ATR stop",
               "Zarattini, Pagani & Wilcox (2025): 1950-2024 update, edge shrank after publication",
               "George & Hwang (2004), the 52-week high and momentum")
    published = 2005
    SLOTS, TOP, MULT = 10, 500, 10.0

    def on_close(self, sim, i):
        m = sim.m
        for sym in list(sim.units):
            s = sim.series(sym)
            k = s.at(i)
            if k is None or sym in sim.orders:
                continue
            e = sim.entry.get(sym)
            if e is None:
                continue
            ind = m.ind(s)
            atr = ind.roll("atr42")[k]
            e["high"] = max(e["high"], s.c[k])
            if atr:
                stop = e["high"] * max(0.0, 1 - self.MULT * atr / s.c[k])
                e["stop"] = stop if e["stop"] is None else max(e["stop"], stop)
            if e["stop"] is not None and s.c[k] < e["stop"]:
                sim.sell(sym, i)
        free = self.SLOTS - len([u for u in sim.units if sim.orders.get(u, ("",))[0] != "sell"]) - \
            len([o for o in sim.orders.values() if o[0] == "buy"])
        if free <= 0:
            return
        cands = []
        for sym in m.universe(i, self.TOP):
            if sym in sim.units or sym in sim.orders:
                continue
            s = sim.series(sym)
            k = s.at(i)
            if k is None or k < 252 or s.raw[k] < MIN_PRICE or s.series[k] not in TRADABLE:
                continue
            ind = m.ind(s)
            if s.c[k] >= ind.roll("maxc252")[k] and s.c[k] > s.c[k - 1]:
                atr = ind.roll("atr42")[k]
                if atr:
                    cands.append((atr / s.c[k], sym))
        cands.sort()
        eq = sim.equity(i)
        for _, sym in cands[:free]:
            sim.buy(sym, eq / self.SLOTS, i)


class TrendTemplate(Strategy):
    id, name, tier = "trend_template", "Trend template breakout (Minervini price rules)", "higher"
    summary = ("Buy strong, rising shares (above their 50/150/200-day averages, near 1-year highs, top-30% "
               "strength) when they break a 20-day high on heavy trading; sell 8% below entry or under the 50-day "
               "average.")
    rules = ("Daily, universe = top 500 by median traded value. All of: close > SMA150 and SMA200; SMA150 > SMA200; "
             "SMA200 above its value 21 sessions ago; SMA50 > SMA150 and SMA200; close > SMA50; close >= 1.30 x "
             "252-session low; close >= 0.75 x 252-session high; strength (0.4 x 63-day + 0.2 x 126 + 0.2 x 189 + "
             "0.2 x 252-day return) in the top 30% of the universe. Trigger: close above the highest close of the "
             "prior 20 sessions but not more than 5% above it, and traded value >= 1.5 x its 50-day average (value "
             "stands in for volume). 10 slots of 10%, strongest first. Exit at the next open after a close below "
             "0.92 x entry or below SMA50.")
    sources = ("Minervini, Trade Like a Stock Market Wizard (2013): trend template",
               "Chui et al. (2023, Pacific-Basin Finance Journal): Indian momentum strongest in liquid shares")
    published = 2013
    SLOTS, TOP = 10, 500

    def strength(self, s, k):
        if k < 252:
            return None
        c = s.c
        return 0.4 * (c[k] / c[k - 63] - 1) + 0.2 * (c[k] / c[k - 126] - 1) + 0.2 * (c[k] / c[k - 189] - 1) + \
            0.2 * (c[k] / c[k - 252] - 1)

    def on_close(self, sim, i):
        m = sim.m
        for sym in list(sim.units):
            s = sim.series(sym)
            k = s.at(i)
            e = sim.entry.get(sym)
            if k is None or e is None or sym in sim.orders:
                continue
            sma50 = m.ind(s).sma(k, 50)
            if s.c[k] < 0.92 * e["price_adj"] or (sma50 and s.c[k] < sma50):
                sim.sell(sym, i)
        free = self.SLOTS - len([u for u in sim.units if sim.orders.get(u, ("",))[0] != "sell"]) - \
            len([o for o in sim.orders.values() if o[0] == "buy"])
        if free <= 0:
            return
        uni = m.universe(i, self.TOP)
        strengths = []
        for sym in uni:
            s = sim.series(sym)
            k = s.at(i)
            if k is None:
                continue
            st = self.strength(s, k)
            if st is not None:
                strengths.append((st, sym, s, k))
        if len(strengths) < 20:
            return
        strengths.sort()
        n = len(strengths)
        cands = []
        for pos, (st, sym, s, k) in enumerate(strengths):
            if (pos + 1) / float(n) < 0.70 or sym in sim.units or sym in sim.orders:
                continue
            if s.raw[k] < MIN_PRICE or s.series[k] not in TRADABLE:
                continue
            ind = m.ind(s)
            c = s.c[k]
            s50, s150, s200 = ind.sma(k, 50), ind.sma(k, 150), ind.sma(k, 200)
            s200b = ind.sma(k - 21, 200) if k >= 221 else None
            if None in (s50, s150, s200, s200b):
                continue
            if not (c > s150 and c > s200 and s150 > s200 and s200 > s200b and s50 > s150 and s50 > s200 and c > s50):
                continue
            if c < 1.30 * ind.roll("minl252")[k] or c < 0.75 * ind.roll("maxh252")[k]:
                continue
            hi20 = ind.roll("maxc20prev")[k]
            if hi20 is None or not (hi20 < c <= 1.05 * hi20):
                continue
            v50 = ind.mean_value(k - 1, 50) if k >= 51 else None
            if not v50 or s.value[k] < 1.5 * v50:
                continue
            cands.append((-st, sym))
        cands.sort()
        eq = sim.equity(i)
        for _, sym in cands[:free]:
            sim.buy(sym, eq / self.SLOTS, i)


STRATEGIES = [NiftyHold, IndexTrend, Allocation, LowVol, Momentum30, Momentum12, Breakout, TrendTemplate]
BY_ID = {c.id: c for c in STRATEGIES}

# Tested earlier (EXPERIMENTS.md EXP-1..EXP-10), shown in the lab as rejected styles, not re-simulated here.
REJECTED = [
    {"id": "orb_intraday", "name": "Intraday opening-range breakout (the original day-trading plan)", "tier": "rejected",
     "summary": "Buy the first 5-minute close above the 09:15-09:30 range, stop at its middle, 2R target, out by 15:05.",
     "evidence": "6,566 back-tested trades -0.26R each after costs; sealed 40-session blind sweep 2,084 trades -0.19R; "
                 "short holds, news filters, confluence, relative strength and shorts all negative (EXP-3..EXP-8).",
     "sources": ["EXPERIMENTS.md EXP-1, EXP-3..EXP-8", "SEBI (Jul 2024): 71% of individual intraday traders lost money in FY23"]},
    {"id": "daily_setups_5d", "name": "Bull flag / oversold, 5-day delivery trades", "tier": "rejected",
     "summary": "Buy at the next open after a daily bull flag or oversold close, sell at the 5th close.",
     "evidence": "EXP-7: -0.25% / -0.48% a trade after 0.30% costs in development; unstable in held-out.",
     "sources": ["EXPERIMENTS.md EXP-7"]},
    {"id": "price_prediction", "name": "Price-prediction models (LSTM / Monte-Carlo direction forecasts)", "tier": "rejected",
     "summary": "Forecast whether the price is higher in 15-60 minutes, or tomorrow's price.",
     "evidence": "EXP-2: 15,993 sealed forecasts, Brier 0.250 = a coin flip. Popular LSTM repos leak test data or "
                 "predict price levels (which only copies yesterday's price).",
     "sources": ["EXPERIMENTS.md EXP-2", "Gu, Kelly & Xiu (2020): real ML edges are small, monthly, cross-sectional"]},
]


# ---------------------------------------------------------------- metrics

def _cagr(e0, e1, days):
    if e0 <= 0 or e1 <= 0 or days <= 0:
        return None
    return (e1 / e0) ** (365.25 / days) - 1


def drawdown(curve, dates):
    peak, peak_i, worst = -1.0, None, (0.0, None, None)
    under_start, longest = None, 0
    for i, e in curve:
        if e > peak:
            if under_start is not None:
                longest = max(longest, (dates[i] - dates[under_start]).days)
            peak, peak_i, under_start = e, i, None
        else:
            if under_start is None:
                under_start = peak_i
            dd = e / peak - 1
            if dd < worst[0]:
                worst = (dd, peak_i, i)
    if under_start is not None:
        longest = max(longest, (dates[curve[-1][0]] - dates[under_start]).days)
    rec = None
    if worst[2] is not None:
        level = dict(curve)[worst[1]]
        for i, e in curve:
            if i > worst[2] and e >= level:
                rec = dates[i].isoformat()
                break
    return {"max_dd": worst[0], "peak": dates[worst[1]].isoformat() if worst[1] is not None else None,
            "trough": dates[worst[2]].isoformat() if worst[2] is not None else None, "recovered": rec,
            "longest_underwater_days": longest}


def period(curve, dates, first=None, last=None):
    pts = [(i, e) for i, e in curve if (first is None or dates[i] >= first) and (last is None or dates[i] <= last)]
    if len(pts) < 20:
        return None
    rets = [pts[n][1] / pts[n - 1][1] - 1 for n in range(1, len(pts))]
    mu = sum(rets) / len(rets)
    sd = math.sqrt(sum((r - mu) ** 2 for r in rets) / (len(rets) - 1))
    vol = sd * math.sqrt(252)
    days = (dates[pts[-1][0]] - dates[pts[0][0]]).days
    cagr = _cagr(pts[0][1], pts[-1][1], days)
    dd = drawdown(pts, dates)
    return {"from": dates[pts[0][0]].isoformat(), "to": dates[pts[-1][0]].isoformat(), "cagr": cagr, "vol": vol,
            "sharpe": ((mu * 252 - RF) / vol) if vol > 0 else None, "max_dd": dd["max_dd"], "dd": dd,
            "multiple": pts[-1][1] / pts[0][1]}


def yearly(curve, dates):
    out, by = [], {}
    for i, e in curve:
        by.setdefault(dates[i].year, []).append(e)
    prev = None
    for y in sorted(by):
        es = by[y]
        base = prev if prev is not None else es[0]
        out.append((y, es[-1] / base - 1))
        prev = es[-1]
    return out


def monthly_excess_t(curve, bench, dates):
    def month_ends(c):
        out = {}
        for i, e in c:
            out[(dates[i].year, dates[i].month)] = e
        return out
    a, b = month_ends(curve), month_ends(bench)
    keys = sorted(set(a) & set(b))
    xs = []
    for n in range(1, len(keys)):
        k0, k1 = keys[n - 1], keys[n]
        xs.append((a[k1] / a[k0] - 1) - (b[k1] / b[k0] - 1))
    if len(xs) < 24:
        return None, None
    mu = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (len(xs) - 1))
    return mu * 12, (mu / sd * math.sqrt(len(xs))) if sd > 0 else None


def rolling_beat(curve, bench, dates, years=3):
    """Share of all `years`-year windows (ending on each day) in which the curve beat the benchmark, and the
    worst annualised return over such a window."""
    b = dict(bench)
    pts = [(i, e) for i, e in curve if i in b]
    if not pts:
        return None, None
    ds = [dates[i] for i, _ in pts]
    win = beat = 0
    worst = None
    for n, (i1, e1) in enumerate(pts):
        target = ds[n] - datetime.timedelta(days=int(round(365.25 * years)))
        if target < ds[0]:
            continue
        j = bisect.bisect_left(ds, target)
        i0, e0 = pts[j]
        r = (e1 / e0) ** (1.0 / years) - 1
        rb = (b[i1] / b[i0]) ** (1.0 / years) - 1
        win += 1
        beat += r > rb
        worst = r if worst is None else min(worst, r)
    return (beat / float(win) if win else None), worst


def downsample(curve, dates, bench=None, every=5):
    b = dict(bench or [])
    out = []
    for n, (i, e) in enumerate(curve):
        if n % every == 0 or n == len(curve) - 1:
            out.append([dates[i].isoformat(), round(e, 2), round(b[i], 2) if i in b else None])
    return out


def summarize(sim, bench_sim, strategy, dates):
    curve = sim.curve
    bench = bench_sim.curve if bench_sim is not None else None
    full = period(curve, dates)
    dev = period(curve, dates, last=DEV_END)
    held = period(curve, dates, first=DEV_END + datetime.timedelta(days=1))
    pub = period(curve, dates, first=datetime.date(strategy.published + 1, 1, 1)) if strategy.published else None
    out = {"full": full, "development": dev, "held_out": held, "after_publication": pub}
    if bench:
        s0, s1 = dates[curve[0][0]], dates[curve[-1][0]]
        bc = [(i, e) for i, e in bench if s0 <= dates[i] <= s1]
        out["bench_full"] = period(bc, dates)
        out["bench_development"] = period(bc, dates, last=DEV_END)
        out["bench_held_out"] = period(bc, dates, first=DEV_END + datetime.timedelta(days=1))
        out["bench_after_publication"] = period(bc, dates, first=datetime.date(strategy.published + 1, 1, 1)) \
            if strategy.published else None
        ex, t = monthly_excess_t(curve, bc, dates)
        out["excess_per_year"], out["excess_t"] = ex, t
        out["beat_3y_share"], out["worst_3y_cagr"] = rolling_beat(curve, bc, dates, 3)
        yb = dict(yearly(bc, dates))
    else:
        yb = {}
    ys = yearly(curve, dates)
    out["years"] = [[y, r, yb.get(y)] for y, r in ys]
    out["positive_years"] = sum(1 for _, r in ys if r > 0) / float(len(ys)) if ys else None
    out["worst_year"] = min(ys, key=lambda x: x[1]) if ys else None
    out["best_year"] = max(ys, key=lambda x: x[1]) if ys else None
    yrs = max((dates[curve[-1][0]] - dates[curve[0][0]]).days / 365.25, 1e-9)
    avg_eq = sum(e for _, e in curve) / len(curve)
    rt = sim.log["round_trips"]
    out["trades"] = {"buys": sim.log["buys"], "sells": sim.log["sells"], "round_trips": len(rt),
                     "win_rate": (sum(1 for x in rt if x[3] > 0) / float(len(rt))) if rt else None,
                     "avg_hold_days": (sum((dates[x[1]] - dates[x[0]]).days for x in rt) / float(len(rt))) if rt else None,
                     "costs": round(sim.log["costs"], 2), "slippage": round(sim.log["slippage"], 2),
                     "cost_drag_per_year": (sim.log["costs"] + sim.log["slippage"]) / avg_eq / yrs,
                     "turnover_per_year": sim.log["turnover"] / avg_eq / yrs,
                     "unaffordable": sim.log["unaffordable"], "circuit_waits": sim.log["circuit_waits"],
                     "capped": sim.log["capped"], "cancelled": sim.log["cancelled"],
                     "stopped_trading": sim.log["stopped_trading"][:50],
                     "stopped_trading_count": len(sim.log["stopped_trading"]), "taxes": round(sim.log["taxes"], 2),
                     "bse_buys": sim.log.get("bse_buys", 0), "bse_turnover": round(sim.log.get("bse_turnover", 0.0), 2)}
    return out


def holdings(sim, i, capital=None):
    """What the style holds at the close of day i, and what it would trade at the next open."""
    eq = sim.equity(i)
    rows = []
    for sym, u in sorted(sim.units.items(), key=lambda x: -x[1] * (sim.price_adj(x[0], i) or 0)):
        s = sim.series(sym)
        k = s.upto(i)
        px_raw = s.raw[k]
        w = u * s.c[k] / eq
        row = {"symbol": sym, "weight": w, "close": px_raw, "since": sim.p.dates[sim.entry[sym]["day"]].isoformat()
               if sym in sim.entry else None, "order": sim.orders.get(sym, (None,))[0]}
        if capital:
            row["shares_at_capital"] = int(w * capital // px_raw) if px_raw else 0
        if sim.entry.get(sym, {}).get("stop"):
            row["stop_close"] = sim.entry[sym]["stop"] / s.mult(k)
        rows.append(row)
    new = []
    for sym, (kind, rupees, placed) in sim.orders.items():
        if kind == "buy":
            s = sim.series(sym)
            k = s.upto(i)
            w = rupees / eq if eq else 0
            new.append({"symbol": sym, "weight": w, "close": s.raw[k],
                        "shares_at_capital": int(w * capital // s.raw[k]) if capital and s.raw[k] else None})
    return {"cash_weight": sim.cash / eq if eq else None, "hold": rows, "buy_next_open": new,
            "sell_next_open": [s for s, o in sim.orders.items() if o[0] == "sell"]}


def run_one(mkt, strategy_cls, capital, tax=False, end_i=None, start_i=None):
    st = strategy_cls()
    si = st.start_index(mkt) if start_i is None else start_i
    if si is None:
        return None, None
    ei = len(mkt.dates) - 1 if end_i is None else end_i
    sim = Sim(mkt, capital, tax=tax)
    sim.run(st, si, ei)
    return st, sim


# ---------------------------------------------------------------- SIP study (monthly investing in NIFTYBEES)

def xirr(flows):
    """Annual rate r with sum(cf / (1+r)^(days/365)) = 0 for flows [(date, amount)], by bisection; None if none."""
    if not flows:
        return None
    d0 = flows[0][0]

    def npv(r):
        return sum(cf / (1.0 + r) ** ((d - d0).days / 365.0) for d, cf in flows)
    lo, hi = -0.99, 3.0
    flo, fhi = npv(lo), npv(hi)
    if flo * fhi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        fm = npv(mid)
        if flo * fm <= 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2


def sip_study(mkt, monthly=10000.0, years=5, start=START):
    """Rs `monthly` into NIFTYBEES at the first session of every month (bought at that day's open with delivery
    charges and ETF slippage), valued at the last close. Returns the whole-period XIRR and the spread of XIRRs over
    every `years`-year SIP window (one per starting month)."""
    s = mkt.p.series.get(NIFTY_ETF)
    if s is None:
        return None
    dates = mkt.dates
    firsts = []
    for k in range(1, len(s)):
        d0, d1 = dates[s.day[k - 1]], dates[s.day[k]]
        if d1.month != d0.month and d1 >= start:
            firsts.append(k)
    rates = costs.delivery_rates()
    buys = []                               # (k, units)
    for k in firsts:
        px = s.o[k] * (1 + SLIP_ETF)
        ch = costs.delivery_order(monthly, "buy", "equity_etf", r=rates)
        buys.append((k, (monthly - ch) / px))
    last = len(s) - 1

    def value_at(k_end, sel):
        return sum(u for _, u in sel) * s.c[k_end]

    whole = [(dates[s.day[k]], -monthly) for k, _ in buys] + [(dates[s.day[last]], value_at(last, buys))]
    out = {"monthly": monthly, "from": dates[s.day[firsts[0]]].isoformat() if firsts else None,
           "invested": monthly * len(buys), "value": round(value_at(last, buys), 2), "xirr": xirr(whole)}
    n = years * 12
    win = []
    for a in range(0, len(buys) - n):
        sel = buys[a:a + n]
        k_end = buys[a + n][0] - 1          # the session before the next contribution: the window's last close
        flows = [(dates[s.day[k]], -monthly) for k, _ in sel] + [(dates[s.day[k_end]], value_at(k_end, sel))]
        r = xirr(flows)
        if r is not None:
            win.append((dates[s.day[sel[0][0]]].isoformat(), r))
    if win:
        rs = sorted(r for _, r in win)
        out["windows"] = {"years": years, "count": len(rs), "min": rs[0], "median": rs[len(rs) // 2], "max": rs[-1],
                          "below_zero": sum(1 for r in rs if r < 0) / float(len(rs)),
                          "below_8pct": sum(1 for r in rs if r < 0.08) / float(len(rs)),
                          "worst_start": min(win, key=lambda x: x[1])[0], "best_start": max(win, key=lambda x: x[1])[0]}
    return out
