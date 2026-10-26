"""ndt/importer.py: Upstox-style holdings and tradebook reports into the holdings journal (offline, temp journal)."""

import io
import os
import tempfile
import unittest
import zipfile

import helpers  # noqa: F401  (paths, offline)
from ndt import importer as IM
from ndt import journal

HOLDINGS_CSV = (b"Client Name,Some Person\nClient Code,AB1234\n\n"
                b"Scrip Name,ISIN,Net Qty,Avg. Price,LTP\n"
                b"SUZLON,INE040H01021,100,38.50,37.40\nNSE:SBC-EQ,,81,\"60.10\",61.05\nTotal,,181,,\n")
TRADEBOOK_CSV = (b"Trade Date,Symbol,Exchange,Side,Quantity,Price\n"
                 b"2026-10-01,SBC,NSE,BUY,50,58.00\n2026-10-05,SBC,NSE,BUY,50,60.00\n"
                 b"2026-10-20,SBC,NSE,SELL,70,63.00\n")


def xlsx(rows):
    """A minimal .xlsx with inline strings (what Excel and Upstox exports contain, simplified)."""
    def cell(j, v):
        col = chr(65 + j)
        return '<c r="%s1" t="inlineStr"><is><t>%s</t></is></c>' % (col, v) if isinstance(v, str) else \
            '<c r="%s1"><v>%s</v></c>' % (col, v)
    body = "".join("<row>%s</row>" % "".join(cell(j, v) for j, v in enumerate(r)) for r in rows)
    sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>%s'
             '</sheetData></worksheet>' % body)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


class Import(unittest.TestCase):
    def setUp(self):
        self.old = (journal.DB, journal.HOLDINGS)
        d = tempfile.mkdtemp()
        journal.DB = os.path.join(d, "j.db")
        journal.HOLDINGS = os.path.join(d, "holdings.json")

    def tearDown(self):
        journal.DB, journal.HOLDINGS = self.old

    def test_holdings_csv_skips_client_rows(self):
        p = IM.parse(raw=HOLDINGS_CSV, name="h.csv", default_date="2026-10-20", isins={"INE040H01021": "SUZLON"})
        self.assertEqual(p["kind"], "holdings")
        self.assertEqual([(r["symbol"], r["qty"], r["price"]) for r in p["rows"]],
                         [("SUZLON", 100.0, 38.5), ("SBC", 81.0, 60.1)])
        res = IM.apply(p, journal)
        self.assertEqual(res["added"], 2)
        again = IM.apply(p, journal)                       # the same report again: nothing added
        self.assertEqual((again["added"], again["already"]), (0, 2))
        rows = journal.holdings()
        self.assertNotIn("AB1234", repr(rows))             # client details are never stored

    def test_xlsx(self):
        raw = xlsx([["Instrument", "Qty.", "Avg. cost", "LTP"], ["IDFCFIRSTB", 69, 72.3, 72.3]])
        p = IM.parse(raw=raw, name="holdings.xlsx", default_date="2026-10-23", isins={})
        self.assertEqual(p["rows"][0]["symbol"], "IDFCFIRSTB")
        self.assertEqual(p["rows"][0]["qty"], 69.0)

    def test_tradebook_fifo_and_idempotent(self):
        p = IM.parse(raw=TRADEBOOK_CSV, name="t.csv", isins={})
        self.assertEqual(p["kind"], "tradebook")
        res = IM.apply(p, journal)
        self.assertEqual(res["added"], 2)
        open_ = journal.holdings(status="open")
        sold = journal.holdings(status="sold")
        self.assertEqual([(h["qty"], h["buy_price"]) for h in open_], [(30.0, 60.0)])    # 50 @ 58 sold, 20 of 50 @ 60
        self.assertEqual(sorted((h["qty"], h["buy_price"], h["sold_price"]) for h in sold),
                         [(20.0, 60.0, 63.0), (50.0, 58.0, 63.0)])
        again = IM.apply(IM.parse(raw=TRADEBOOK_CSV, name="t.csv", isins={}), journal)
        self.assertEqual((again["added"], again["sold"], again["already"]), (0, 0, 3))

    def test_dates(self):
        self.assertEqual(IM._date("20-10-2026"), "2026-10-20")
        self.assertEqual(IM._date("20 Oct 2026"), "2026-10-20")
        self.assertEqual(IM._date("46315"), "2026-10-20")       # Excel serial number


if __name__ == "__main__":
    unittest.main()
