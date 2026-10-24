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


class HeadlineFilter(unittest.TestCase):
    """Real Google News titles from 2026-10-24: wrong-company headlines must not be shown as a stock's news."""

    def setUp(self):
        import news as NW
        self.NW = NW
        names = {NW.short_name(n, "X") for n in ("Reliance Industries Limited", "Reliance Power Limited",
                                                 "Reliance Infrastructure Limited", "Tata Consultancy Services Limited",
                                                 "State Bank of India", "Tata Steel Limited")}
        self.rel = NW.headline_filter("RELIANCE", "Reliance Industries Limited", names)
        self.tcs = NW.headline_filter("TCS", "Tata Consultancy Services Limited", names)
        self.sbi = NW.headline_filter("SBIN", "State Bank of India", names)

    def test_names(self):
        self.assertEqual(self.NW.short_name("State Bank of India", "SBIN"), "State Bank of India")
        self.assertEqual(self.NW.short_name("Reliance Industries Limited", "RELIANCE"), "Reliance")
        self.assertEqual(self.NW.initials("Reliance Industries Limited"), {"RIL"})
        self.assertIn("SBI", self.NW.initials("State Bank of India"))
        self.assertIn("TCS", self.NW.initials("Tata Consultancy Services Limited"))

    def test_kept(self):
        for keep, title in ((self.rel, "Reliance Jio Platforms IPO allotment status check online"),
                            (self.rel, "Reliance Jio IPO subscription status day 1: QIB, NII, Retail, RIL Shareholders"),
                            (self.rel, "Reliance Industries Limited (RELIANCE.NS) Stock Price, News, Quote & History"),
                            (self.tcs, "Do Tata Consultancy Services Limited (NSE:TCS) Q2FY27 Results Show About AI Demand?"),
                            (self.tcs, "TCS share price surges 28% in October, hits over 7-month high"),
                            (self.sbi, "SBI data leak: Bank contacts affected customers"),
                            (self.sbi, "Cyberattack hits India's top lender State Bank of India")):
            self.assertTrue(keep(title)[0], title)

    def test_left_out(self):
        for keep, title in ((self.tcs, "RTNPOWER.NS (RTNPOWER) Share Price Today, Live Chart & News"),
                            (self.tcs, "Tata Steel Limited (TATASTEEL.NS) Stock Price, News, Quote & History"),
                            (self.tcs, "Xtranet Technologies Ltd (XTRANET) Share Price"),
                            (self.rel, "Is Reliance (RS) Trading At A Premium Even After Record Earnings?"),
                            (self.rel, "Reliance Worldwide Corporation (ASX:RWC) Share Price, Forecast & Analysis"),
                            (self.rel, "Reliance Industries Limited (RIGD.IL) Stock Price, News, Quote & History"),
                            (self.rel, "Reliance Power IPO in 2008 vs Jio Platforms IPO in 2026"),
                            (self.rel, "Reliance Infrastructure Lower Circuit Today: Price, Data and Peers"),
                            (self.rel, "Reliance stock hits all-time high at 433.93 USD"),
                            (self.rel, "Earnings call transcript: Reliance tops Q3 2026 estimates on record sales"),
                            (self.sbi, "The State Bank of Vietnam will continue to manage monetary policy flexibly"),
                            (self.sbi, "State Bank of Pakistan's reserves rise by $19m")):
            self.assertFalse(keep(title)[0], title)

    def test_market_word_company(self):
        bse = self.NW.headline_filter("BSE", "BSE Limited", set())
        self.assertFalse(bse("HDFCBANK Share Price Today - HDFC Bank on NSE/BSE")[0])
        self.assertFalse(bse("Asian Stock Markets Today: Nikkei 225 Rebounds While BSE SENSEX Fall")[0])
        self.assertTrue(bse("BSE shares jump 6% after record September quarter profit")[0])
        self.assertTrue(bse("BSE Ltd Q2 results: profit doubles")[0])


class EpsShareCount(unittest.TestCase):
    def test_bonus_flagged(self):
        q = [{"quarter_end": "2025-09-30", "profit": 196.1e9, "eps_diluted": 12.71},
             {"quarter_end": "2025-06-30", "profit": 170.9e9, "eps_diluted": 21.12}]
        self.assertIn("2025-06-30 -> 2025-09-30", RS.share_count_shift(q))

    def test_steady_count_quiet(self):
        q = [{"quarter_end": "2026-09-30", "profit": 138.84e9, "eps_diluted": 38.37},
             {"quarter_end": "2026-06-30", "profit": 133.49e9, "eps_diluted": 36.90},
             {"quarter_end": "2026-03-31", "profit": None, "eps_diluted": 37.92}]
        self.assertIsNone(RS.share_count_shift(q))


class Deals(unittest.TestCase):
    def rows(self, *spec):
        return [{"kind": k, "date": "23-Oct-2026", "symbol": s, "client": c, "side": side, "qty": q}
                for k, s, c, side, q in spec]

    def test_round_trips(self):
        import insider as IN
        rows = IN.mark_round_trips(self.rows(
            ("bulk", "PCJEWELLER", "JUMP TRADING", "BUY", 139428444), ("bulk", "PCJEWELLER", "JUMP  trading", "SELL", 139428444),
            ("bulk", "PCJEWELLER", "HRTI", "BUY", 80995881), ("bulk", "PCJEWELLER", "HRTI", "SELL", 52793372),
            ("bulk", "TONBO", "HDFC MUTUAL FUND", "BUY", 500000),
            ("block", "GALLANTT", "SURYALAXMI", "BUY", 2651975), ("block", "GALLANTT", "GALLANTT INDUSTRY", "SELL", 2651975)))
        self.assertEqual([r.get("round_trip") for r in rows], [True, True, False, False, None, None, None])
        self.assertEqual(rows[2]["net_qty"], 28202509)
        self.assertEqual(rows[0]["net_qty"], 0)

    def test_sast_line(self):
        import insider as IN
        x = {"acqSaleType": "Sale", "acquirerName": "Shreyas Shibulal", "acquisitionMode": "Open Market",
             "noOfShareSale": "1992860", "totSaleShare": "0.05", "noOfShareAft": "17937000", "totAftShare": "0.44",
             "promoterType": "Y", "regType": "Reg29(2)", "timestamp": "19-Dec-2025 11:50"}
        line = IN.sast_line(x)
        for part in ("Sale", "1,992,860 sh (0.05%)", "Open Market", "holding after 0.44%", "promoter", "Reg29(2)"):
            self.assertIn(part, line)


class OneWordNames(unittest.TestCase):
    def test_one_word_names_need_a_market_word(self):
        import news as NW
        gil = NW.headline_filter("GILLETTE", "Gillette India Limited", set())
        bata = NW.headline_filter("BATAINDIA", "Bata India Limited", set())
        self.assertFalse(gil("Gillette Happenings (10/23, 10/24): Downtown Pumpkin Fest")[0])
        self.assertFalse(gil("Inside the Locker Room and Warm-Ups ahead of the Week 8 game at Gillette")[0])
        self.assertFalse(bata("Shoe fetishist alert: the Bata Shoe Museum's newest exhibit")[0])
        self.assertFalse(gil("Gillette College board gets clean audit, updates on construction")[0])
        self.assertFalse(gil("Gillette City Council shares updates on Downtown events")[0])
        self.assertTrue(gil("Gillette India shares rise 3% after Q2 profit jumps")[0])
        rel = NW.headline_filter("RELIANCE", "Reliance Industries Limited", set())
        self.assertTrue(rel("Reliance Jio IPO subscription status day 2")[0])
        self.assertTrue(rel("Jio IPO Boosts Reliance Shares Too")[0])
        self.assertTrue(bata("Bata India Q2 results: profit falls 12%")[0])


class NewsArchiveAndTone(unittest.TestCase):
    def test_tone(self):
        import news as NW
        self.assertEqual(NW.tone("Swiggy sinks 16% to record low as quick-commerce losses widen"), -3)
        self.assertEqual(NW.tone("TCS share price surges 28% in October"), 1)
        self.assertEqual(NW.tone("Infosys Q2 results today"), 0)

    def test_archive_appends_once(self):
        import os, tempfile, json
        import news as NW
        d = tempfile.mkdtemp()
        old = NW.ARCHIVE
        self.addCleanup(setattr, NW, "ARCHIVE", old)
        NW.ARCHIVE = d
        now = datetime.datetime(2026, 10, 26, 8, 45)
        item = {"id": "gn:1", "symbol": "TCS", "source": "X", "kind": "headline", "time": "2026-10-26 08:00",
                "title": "TCS jumps", "tags": [], "important": False}
        NW.archive([item], now)
        NW.archive([item, dict(item, id="gn:2")], now)
        lines = open(os.path.join(d, "2026-10-26.jsonl")).read().splitlines()
        self.assertEqual([json.loads(x)["id"] for x in lines], ["gn:1", "gn:2"])
        self.assertEqual(json.loads(lines[0])["tone"], 1)
