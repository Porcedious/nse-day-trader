"""BSE history (ndt/history.py parse_bse, match_bse, merge_bse) and BSE costs in ndt/lab.py (offline)."""

import datetime
import unittest

import helpers  # noqa: F401  (paths, offline)
from ndt import costs as C
from ndt import history as H
from ndt import lab as L

from test_lab import weekdays

OLD = ("SC_CODE,SC_NAME,SC_GROUP,SC_TYPE,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,NO_TRADES,NO_OF_SHRS,NET_TURNOV,"
       "TDCLOINDI\n"
       "500325,RELIANCE,A ,Q,1256.00,1291.80,1256.00,1284.80,1284.80,1281.65,7697,487095,625542047.00,\n"
       "999001,SOME DEBT,F ,D,100,100,100,100,100,100,1,10,1000,\n"
       "999002,TINY SME,M ,Q,10,10,10,10,10,10,1,10,100,\n"
       "999003,XCO,X ,Q,50,51,49,50.5,50.5,50,3,100,5050,\n")
UDIFF = ("TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,XpryDt,FininstrmActlXpryDt,StrkPric,"
         "OptnTp,FinInstrmNm,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,UndrlygPric,SttlmPric,OpnIntrst,"
         "ChngInOpnIntrst,TtlTradgVol,TtlTrfVal,TtlNbOfTxsExctd,SsnId,NewBrdLotQty,Rmks,Rsvd1,Rsvd2,Rsvd3,Rsvd4\n"
         "2024-07-05,2024-07-05,CM,BSE,STK,500325,INE002A01018,RELIANCE,A,,,,,RELIANCE INDUSTRIES LTD.,3103.80,"
         "3197.65,3096.10,3180.05,3180.05,3107.90,,3177.65,,,758977,2395994464.00,39223,F1,1,,,,,\n"
         "2024-07-05,2024-07-05,CM,BSE,STK,533244,INF109KC1NT3,GOLDIETF,E,,,,,GOLDIETF,63.2,63.53,62.91,63.39,63.31,"
         "63.2,,63.39,,,51877,3281918.00,603,F1,1,,,,,\n")


def series_panel(prices, days, isin=None, codes=None, groups=None):
    """{symbol: {day index: close}} -> Panel on `days` (BSE codes when codes=True)."""
    docs = {}
    for k, d in enumerate(days):
        rows = {}
        for sym, by in prices.items():
            if k in by:
                c = by[k]
                rows[sym] = [c, c * 1.01, c * 0.99, c, c, 100, 5e6, (groups or {}).get(sym, "A" if codes else "EQ")]
        docs[d] = {"rows": rows, "isin": isin or {}}
    return H.panel(days=days, loader=lambda d: docs[d], actions={}, renames=[],
                   series_codes=H.BSE_GROUP_CODE if codes else None)


class Parse(unittest.TestCase):
    def test_old_format(self):
        rows, isin, names = H.parse_bse(OLD)
        self.assertEqual(sorted(rows), ["500325", "999003"])          # debt (type D) and SME (group M) dropped
        self.assertEqual(rows["500325"][:4], [1256.0, 1291.8, 1256.0, 1284.8])
        self.assertEqual(rows["500325"][6], 625542047.0)               # rupees traded
        self.assertEqual(rows["500325"][7], "A")                       # group, stripped
        self.assertEqual(names["500325"], "RELIANCE")
        self.assertEqual(isin, {})

    def test_extra_fields_ignored(self):
        rows, _, _ = H.parse_bse(OLD.splitlines()[0] + "\n500325,RELIANCE,A ,Q,1,2,1,2,2,1,3,4,5,,extra,more\n")
        self.assertEqual(rows["500325"][3], 2.0)

    def test_udiff(self):
        rows, isin, names = H.parse_bse(UDIFF)
        self.assertEqual(rows["500325"][3], 3180.05)
        self.assertEqual(isin["500325"], "INE002A01018")
        self.assertEqual(names["533244"], "GOLDIETF")

    def test_missing_day_page(self):
        self.assertIsNone(H._bse_text(b"<!DOCTYPE html><html>not found</html>"))
        self.assertTrue(H._bse_text(UDIFF.encode()).startswith("TradDt"))

    def test_urls(self):
        self.assertTrue(H.bse_url(datetime.date(2007, 1, 3)).endswith("EQ030107_CSV.ZIP"))
        self.assertTrue(H.bse_url(datetime.date(2017, 6, 1)).endswith("EQ_ISINCODE_010617.zip"))
        self.assertTrue(H.bse_url(datetime.date(2024, 7, 8)).endswith("BhavCopy_BSE_CM_0_0_0_20240708_F_0000.CSV"))

    def test_group_codes(self):
        p = series_panel({"1": {0: 10.0, 1: 10.0}, "2": {0: 10.0, 1: 10.0}, "3": {0: 10.0, 1: 10.0}},
                         weekdays(2), codes=True, groups={"1": "B", "2": "X", "3": "XT"})
        self.assertEqual([p.series[c].series[0] for c in "123"], [69, 88, 66])


class Matching(unittest.TestCase):
    def setUp(self):
        n = 400
        self.days = weekdays(n, datetime.date(2010, 1, 1))
        rel = {k: 100.0 + k * 0.5 for k in range(n)}
        late = {k: 50.0 + k for k in range(300, n)}                   # lists on NSE at session 300
        self.nse = series_panel({"RELIANCE": rel, "LATECO": late}, self.days, isin={"RELIANCE": "INE002A01018"})
        bse = {"500325": {k: v * 1.002 for k, v in rel.items()},      # same ISIN
               "500001": {k: 100.0 + k * 0.5 for k in range(n)},      # no ISIN, RELIANCE's prices (price match)
               "500002": {k: 50.0 + k for k in range(n)},             # BSE-only for 300 sessions, then NSE too
               "500003": {k: 7.0 + 0.01 * k for k in range(n)},       # BSE-only
               "500004": {k: 9.0 for k in range(100)}}                # too short to enter any universe
        self.bse = series_panel(bse, self.days, isin={"500325": "INE002A01018"}, codes=True)

    def test_match_and_merge(self):
        m = H.match_bse(self.nse, self.bse, {}, min_sessions=252)
        self.assertEqual(m["500325"][:2], ("isin", "RELIANCE"))
        self.assertEqual(m["500001"][:2], ("price", "RELIANCE"))
        self.assertEqual(m["500002"], ("price", "LATECO", 300))       # its 300 pre-NSE sessions are kept
        self.assertEqual(m["500003"][0], "bse_only")
        self.assertEqual(m["500004"][0], "short")
        p = H.merge_bse(self.nse, self.bse, m)
        self.assertIn("BSE:500003", p.series)
        self.assertEqual(len(p.series["BSE:500002"]), 300)
        self.assertNotIn("BSE:500325", p.series)
        self.assertNotIn("BSE:500001", p.series)
        self.assertEqual(p.notes["bse_matches"]["bse_only"], 1)

    def test_etf_dropped(self):
        m = H.match_bse(self.nse, self.bse, {"500003": ["NIPPON GOLD BEES", "2010-01-01", "2011-07-01", None]},
                        min_sessions=252)
        self.assertEqual(m["500003"][0], "etf")


class Costs(unittest.TestCase):
    def test_exchange_override(self):
        a = C.delivery_order(100000, "buy")
        b = C.delivery_order(100000, "buy", exchange_pct=0.1)
        self.assertAlmostEqual(b - a, 100000 * (0.1 - 0.00307) / 100 * 1.18, places=6)   # + 18% GST

    def test_sim_uses_bse_rates(self):
        days = weekdays(5)
        p = series_panel({"500003": {k: 100.0 for k in range(5)}, "500009": {k: 100.0 for k in range(5)}}, days,
                         codes=True, groups={"500003": "B", "500009": "X"})
        p.series = {H.BSE_PREFIX + c: s for c, s in p.series.items()}
        for sym, s in p.series.items():
            s.symbol = sym
        sim = L.Sim(L.Market(p), 100000.0, cash_rate=0.0)
        s1, s2 = p.series["BSE:500003"], p.series["BSE:500009"]
        self.assertEqual(sim.exch("BSE:500003", s1, 0), L.BSE_EXCH_AB)
        self.assertEqual(sim.exch("BSE:500009", s2, 0), L.BSE_EXCH_X)
        self.assertEqual(sim.slip("BSE:500003", 0), L.SLIP_BSE_ONLY)


if __name__ == "__main__":
    unittest.main()
