"""Bugs found while running every tool (HANDOFF section 5 step 1), each pinned by a test."""

import datetime
import unittest

import helpers
from ndt import bars as B
from ndt import net, yahoo

import results as RS
import scan as SC
import ticket as TK

ORDER = {"symbol": "CYIENT", "side": "buy", "qty": "9", "type": "market", "product": "I", "validity": "DAY",
         "stop_loss": "1227.00", "take_profit": "1326.90", "plan": {"entry": 1260.3, "max_loss": 339.05}}
YES_TABLE = [
    ("yes", True), ("Yes", True), ("y", True), ("haan", True), ("yes CYIENT", True), ("yes 9 CYIENT", True),
    ("yes, 1260.30", True), ("ok", False), ("sure", False), ("go ahead", False), ("do it", False), ("no", False),
    ("", False), ("yes?", False), ("yes to all", False), ("yes both", False), ("yes all of them", False),
    ("yes but wait", False), ("yes if it dips", False), ("yes, not now", False), ("yes TCS", False),
    ("yes M&M", False), ("yes 10 shares", False), ("yes 1250", False),
]


class YesParser(unittest.TestCase):
    """A yes counts only for this one order: another stock named anywhere in the reply refuses it."""

    def setUp(self):
        helpers.use_universe([helpers.urow(s) for s in ("CYIENT", "TCS", "M&M")])

    def tearDown(self):
        helpers.reset_globals()

    def test_table(self):
        for reply, want in YES_TABLE:
            ok, why = TK.parse_yes(reply, ORDER, ["CYIENT"])
            self.assertEqual(ok, want, "%r -> %s (%s)" % (reply, ok, why))

    def test_other_stock_named_even_alone_in_the_batch(self):
        ok, why = TK.parse_yes("yes TCS", ORDER, ["CYIENT"])
        self.assertIn("names TCS", why)


class ReplayPaperPrice(unittest.TestCase):
    def test_replay_uses_the_bar_close_not_todays_quote(self):
        t = datetime.datetime(2026, 10, 23, 9, 45)
        bar = {"t": t, "o": 1251.0, "h": 1262.0, "l": 1250.0, "c": 1260.3, "v": 1, "end": t + datetime.timedelta(minutes=5)}
        orig = B.day_bars
        self.addCleanup(setattr, B, "day_bars", orig)
        B.day_bars = lambda *a, **k: {"bars": [bar], "source": "yahoo"}
        price, src = TK.paper_price("CYIENT", helpers.base_cfg(), datetime.datetime(2026, 10, 23, 9, 51))
        self.assertEqual((price, src), (1260.3, "replay: yahoo bar closing 09:50"))


class YahooRangeFromTheRealDate(unittest.TestCase):
    def setUp(self):
        orig = B.now_ist
        self.addCleanup(setattr, B, "now_ist", orig)
        B.now_ist = lambda: datetime.datetime(2026, 10, 26, 11, 0)     # the real clock: Monday

    def test_ranges(self):
        fri = datetime.date(2026, 10, 23)
        self.assertEqual(B.yahoo_range(datetime.date(2026, 10, 26)), (0, "1d"))
        self.assertEqual(B.yahoo_range(fri), (3, "5d"))
        self.assertEqual(B.yahoo_range(datetime.date(2026, 10, 6))[1], "1mo")
        self.assertEqual(B.yahoo_range(datetime.date(2026, 9, 10))[1], "60d")

    def test_replay_of_friday_on_monday_asks_for_5d(self):
        seen = []
        orig = B.yahoo.chart
        self.addCleanup(setattr, B.yahoo, "chart", orig)
        B.yahoo.chart = lambda sym, rng, interval: seen.append(rng) or {"bars": [], "data_time": None, "prev_close": None}
        B.day_bars("CYIENT", datetime.date(2026, 10, 23), "5m", now=datetime.datetime(2026, 10, 23, 10, 0),
                   source="yahoo")
        self.assertEqual(seen, ["5d"])                 # before the fix: "1d", which is Monday's session


class UsableCapOnlyForYahoo(unittest.TestCase):
    def bars(self, n):
        day = datetime.date(2026, 10, 23)
        return [{"slot": k, "t": SC.slot_time(day, k)} for k in range(n)], day

    def test_cap(self):
        b75, day = self.bars(75)
        close = datetime.datetime(2026, 10, 23, 15, 30)
        self.assertTrue(SC.usable(b75, day, close, 3, yahoo_data=False))
        self.assertFalse(SC.usable(b75, day, close, 3, yahoo_data=True))
        b72, _ = self.bars(72)
        self.assertTrue(SC.usable(b72, day, close, 3, yahoo_data=True))


class AmpersandSymbols(unittest.TestCase):
    """M&M, J&KBANK, S&SPOWER ...: a raw "&" in a query string ends the parameter."""

    def test_spark_encodes_ampersand(self):
        seen = []
        orig = yahoo._get
        self.addCleanup(setattr, yahoo, "_get", orig)
        yahoo._get = lambda path: seen.append(path) or b'{"spark": {"result": []}}'
        yahoo.spark(["M&M", "TCS", "J&KBANK"], "5d", "1d")
        self.assertIn("symbols=M%26M.NS,TCS.NS,J%26KBANK.NS&range=5d", seen[0])

    def test_results_encodes_ampersand(self):
        seen = []

        class FakeNSE(object):
            def api(self, path, referer=None):
                seen.append(path)
                return {"data": []}
        orig = net._nse
        self.addCleanup(setattr, net, "_nse", orig)
        net._nse = FakeNSE()
        RS.filings("M&M", pages=1)
        RS.next_results("M&M")
        self.assertIn("symbol=M%26M&type=", seen[0])
        self.assertIn("symbol=M%26M", seen[1])
        self.assertNotIn("symbol=M&M", "".join(seen))


if __name__ == "__main__":
    unittest.main()
