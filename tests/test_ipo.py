"""tools/ipo.py on the saved Jio Platforms (JPL) responses: consolidated subscription, lot maths, dates, money."""

import datetime
import json
import os
import tempfile
import unittest

import helpers
from ndt import journal

import ipo as IP


def detail():
    with open(helpers.fix("detail_JPL.json")) as fh:
        return json.load(fh)


class Parse(unittest.TestCase):
    def test_issue_info(self):
        i = IP.parse_issue_info(detail())
        self.assertEqual((i["symbol"], i["price_low"], i["price_high"], i["lot"]), ("JPL", 1065.0, 1119.0, 12))
        self.assertEqual((i["open"], i["close"]), ("2026-10-21", "2026-10-23"))
        self.assertEqual((i["retail_max"], i["employee_max"], i["employee_discount"]), (200000.0, 500000.0, 54.0))
        self.assertTrue(i["registrar"].startswith("Kfin"))
        self.assertTrue(i["rhp_url"].endswith("RHP_JPL.zip"))
        self.assertIn("7:00 PM", i["upi_cutoff"])

    def test_consolidated_not_nse_only(self):
        s = IP.parse_subscription(detail()["activeCat"])
        self.assertEqual(s["total"], 22.19)                       # consolidated NSE+BSE
        self.assertEqual((s["qib"], s["nii"], s["bnii"], s["snii"], s["retail"], s["employee"], s["shareholder"]),
                         (70.55, 14.0, 15.89, 10.22, 2.72, 2.93, 7.6))
        self.assertEqual(s["update_time"], "23-Oct-2026 19:00:00")
        with open(helpers.fix("ipo-current.json")) as fh:
            nse_only = [x for x in json.load(fh) if x.get("symbol") == "JPL"]
        self.assertTrue(nse_only and abs(float(nse_only[-1]["noOfTime"]) - 12.45) < 0.01)   # the trap, never shown

    def test_lot_maths(self):
        m = IP.lot_maths(1119.0, 12)
        self.assertEqual((m["one_lot_amount"], m["retail_max_lots"], m["retail_max_amount"]), (13428.0, 14, 187992.0))
        self.assertEqual((m["shni_min_lots"], m["shni_min_amount"], m["shni_max_lots"], m["bhni_min_lots"]),
                         (15, 201420.0, 74, 75))

    def test_band_and_numbers(self):
        self.assertEqual(IP.price_band("Rs.665 to Rs.700"), (665.0, 700.0))
        self.assertEqual(IP.price_band("Rs. 250 per share"), (250.0, 250.0))
        self.assertEqual(IP.first_number('"Rs. 2,00,000"'), 200000.0)

    def test_timeline_t_plus_3(self):
        c = datetime.date(2026, 10, 23)
        self.assertEqual([str(IP.t_plus(c, n)) for n in (1, 2, 3)], ["2026-10-26", "2026-10-27", "2026-10-28"])

    def test_registrar_and_odds(self):
        self.assertEqual(IP.registrar_page("Kfin Technologies Limited")[1], "https://ipostatus.kfintech.com/")
        self.assertIn("Link Intime", IP.registrar_page("MUFG Intime India Private Limited")[0])
        self.assertIn("1 in 3", IP.retail_odds(2.72))
        self.assertIn("not oversubscribed", IP.retail_odds(0.8))

    def test_sections_skip_contents_and_cross_references(self):
        pages = [(3, "text", "TABLE OF CONTENTS\nRISK FACTORS\nOBJECTS OF THE OFFER\nBASIS FOR OFFER PRICE\n"),
                 (10, "text", "as described in Risk Factors on page 30, the company"),
                 (30, "text", "SECTION II - RISK FACTORS\nAn investment in equity shares involves a high degree of risk."),
                 (90, "ocr", "OBJECTS OF THE OFFER\nThe net proceeds of the Fresh Issue are proposed to be used")]
        s = IP.find_sections(pages)
        self.assertEqual((s["risks"]["page"], s["objects"]["page"], s["objects"]["how"]), (30, 90, "ocr"))
        self.assertNotIn("basis_price", s)

    def test_jpl_headings(self):
        pages = [(72, "text", "SECTION III – INTRODUCTION\nTHE ISSUE\nThe following table summarises the details"),
                 (74, "text", "SUMMARY FINANCIAL INFORMATION\nThe following tables provide"),
                 (320, "text", "SECTION V – FINANCIAL INFORMATION\nRESTATED CONSOLIDATED FINANCIAL INFORMATION\nParticulars")]
        s = IP.find_sections(pages)
        self.assertEqual((s["offer_structure"]["page"], s["financials"]["page"]), (72, 74))


class FromUpstox(unittest.TestCase):
    def test_row_fields(self):            # a row as the live Upstox IPO API sent it on 2026-10-26
        row = {"name": "Wiscon IPO", "symbol": "WISCON", "issue_type": "sme", "status": "open", "id": "x1",
               "bidding_start_date": "2026-10-27", "bidding_end_date": "2026-10-29", "minimum_price": 194.0,
               "maximum_price": 204.0, "issue_size": 110.0, "total_subscription": "0.0"}
        it = IP.from_upstox(row, "open")
        self.assertEqual((it["symbol"], it["type"], it["open"], it["close"], it["price_low"], it["price_high"]),
                         ("WISCON", "sme", "2026-10-27", "2026-10-29", 194.0, 204.0))
        self.assertEqual(IP.from_upstox(dict(row, issue_type="regular"), "open")["type"], "mainboard")
        self.assertIsNone(IP.from_upstox(dict(row, symbol=None), "upcoming"))     # no symbol given yet
        self.assertNotIn("open", IP.from_upstox(dict(row, bidding_start_date=""), "open"))


class Apply(unittest.TestCase):
    def setUp(self):
        import contextlib
        import io
        helpers.temp_journal(self)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        orig = IP.nse_detail
        self.addCleanup(setattr, IP, "nse_detail", orig)
        IP.nse_detail = lambda sym: detail()
        d = tempfile.mkdtemp()
        old = IP.GMP
        self.addCleanup(setattr, IP, "GMP", old)
        IP.GMP = os.path.join(d, "gmp.json")

    def args(self, **kw):
        import argparse
        a = dict(symbol="JPL", category="retail", lots=1, price=None, cutoff=True, via="Upstox app", note=None)
        a.update(kw)
        return argparse.Namespace(**a)

    def test_retail_cutoff_one_lot(self):
        IP.cmd_apply(self.args())
        app = journal.ipo_applications("JPL")[0]
        self.assertEqual((app["amount"], app["shares"], app["bid_price"], app["status"]), (13428.0, 12, 1119.0, "applied"))
        self.assertEqual(json.loads(app["subscription_at_apply"])["total"], 22.19)

    def test_retail_over_two_lakh_refused(self):
        with self.assertRaises(IP.NDTError):
            IP.cmd_apply(self.args(lots=15))

    def test_employee_discount_only_for_employees(self):
        IP.cmd_apply(self.args(category="employee"))
        IP.cmd_apply(self.args(category="shareholder"))
        amounts = {a["category"]: a["amount"] for a in journal.ipo_applications("JPL")}
        self.assertEqual(amounts, {"employee": 12780.0, "shareholder": 13428.0})

    def test_nii_needs_a_price(self):
        with self.assertRaises(IP.NDTError):
            IP.cmd_apply(self.args(category="shni", lots=15))
        IP.cmd_apply(self.args(category="shni", lots=15, cutoff=False, price=1119.0))
        self.assertEqual(journal.ipo_applications("JPL")[0]["amount"], 201420.0)


if __name__ == "__main__":
    unittest.main()
