"""P1: NSE sec_list series, GSM block, ASM flag (asm_policy), freshness warnings."""

import datetime
import unittest

import helpers
from ndt import instruments, surveillance
from ndt.util import NDTError

import check as CK
import scan as SC

FRI = datetime.date(2026, 10, 23)


def pick(lists):
    """Symbols from the saved lists: a clean EQ stock, a GSM one, an ASM-only one, a BE-only one."""
    sec, asm, gsm = lists["sec"], lists["asm"], lists["gsm"]
    g = sorted(s for s in gsm if s in sec and "EQ" in sec[s]["series"])[0]
    a = sorted(s for s in asm if s in sec and "EQ" in sec[s]["series"] and s not in gsm)[0]
    b = sorted(s for s, r in sec.items() if r["series"] == ["BE"] and s not in gsm and s not in asm)[0]
    return {"clean": "RELIANCE", "gsm": g, "asm": a, "be": b}


def order(sym, qty=50, entry=100.0, stop=99.0, target=103.0):
    return {"symbol": sym, "side": "buy", "qty": str(qty), "type": "market", "product": "I", "validity": "DAY",
            "stop_loss": "%.2f" % stop, "take_profit": "%.2f" % target,
            "plan": {"entry": entry, "stop": stop, "target": target}}


class Parse(unittest.TestCase):
    def setUp(self):
        self.lists = helpers.fixture_lists()

    def test_sec_list(self):
        sec = self.lists["sec"]
        self.assertEqual(sum(1 for r in sec.values() if "EQ" in r["series"]), 2716)
        self.assertEqual(sorted(sec["ELECTCAST"]["series"]), ["EQ", "W1"])
        self.assertEqual(sec["ABAN"]["series"], ["BE"])
        self.assertEqual(sec["ABAN"]["band"], "2")
        self.assertIn("RELIANCE", sec)

    def test_asm_gsm(self):
        asm, gsm = self.lists["asm"], self.lists["gsm"]
        self.assertEqual(sum(len(v) for v in asm.values()), 139 + 56)
        self.assertEqual(asm["21STCENMGM"][0]["stage"], "Stage I")
        self.assertEqual(asm["21STCENMGM"][0]["list"], "long-term")
        self.assertEqual(len(gsm), 77)
        self.assertIn("AGSTRA", gsm)
        self.assertEqual(self.lists["meta"]["asm"]["dated"], "2026-10-23")
        self.assertEqual(self.lists["meta"]["gsm"]["dated"], "2026-10-23")


class Status(unittest.TestCase):
    def setUp(self):
        self.lists = helpers.fixture_lists()
        self.s = pick(self.lists)

    def test_clean(self):
        st = surveillance.status(self.s["clean"], self.lists)
        self.assertEqual((st["blocks"], st["flags"]), ([], []))

    def test_gsm_blocks(self):
        st = surveillance.status(self.s["gsm"], self.lists)
        self.assertTrue(any("GSM" in b for b in st["blocks"]))

    def test_not_eq_blocks(self):
        st = surveillance.status(self.s["be"], self.lists)
        self.assertTrue(st["blocks"][0].startswith("series:"))
        self.assertIn("series BE", st["blocks"][0])

    def test_asm_policy(self):
        warn = surveillance.status(self.s["asm"], self.lists, "warn")
        self.assertEqual(warn["blocks"], [])
        self.assertTrue(warn["flags"] and "ASM" in warn["flags"][0])
        block = surveillance.status(self.s["asm"], self.lists, "block")
        self.assertTrue(block["blocks"] and "asm_policy: block" in block["blocks"][0])
        self.assertEqual(surveillance.asm_policy({}), "warn")
        with self.assertRaises(NDTError):
            surveillance.asm_policy({"asm_policy": "maybe"})

    def test_missing_lists_warn_not_block(self):
        empty = surveillance.from_wrappers()
        st = surveillance.status(self.s["gsm"], empty)
        self.assertEqual(st["blocks"], [])
        w = surveillance.freshness_warnings(empty, FRI)
        self.assertEqual(len(w), 3)
        self.assertTrue(all("not checked" in x for x in w))

    def test_freshness(self):
        self.assertEqual(surveillance.freshness_warnings(self.lists, FRI), [])
        mon = surveillance.freshness_warnings(self.lists, datetime.date(2026, 10, 26))
        self.assertEqual(len(mon), 3)
        self.assertIn("fetched 2026-10-23", mon[0])
        self.assertTrue(any("dated 2026-10-23" in x for x in mon))
        sat = surveillance.freshness_warnings(helpers.fixture_lists("2026-10-24 17:30:00"), datetime.date(2026, 10, 24))
        self.assertEqual(len(sat), 2)                       # sec_list has no date of its own; ASM and GSM do
        self.assertTrue(all("dated 2026-10-23" in x for x in sat))


class Wiring(unittest.TestCase):
    def setUp(self):
        self.lists = helpers.fixture_lists()
        self.s = pick(self.lists)
        helpers.use_universe([helpers.urow(x) for x in self.s.values()])
        surveillance._lists = self.lists

    def tearDown(self):
        helpers.reset_globals()

    def test_lookup_series_override(self):
        with self.assertRaises(NDTError) as e:
            instruments.lookup(self.s["be"])
        self.assertIn("series BE", str(e.exception))
        self.assertEqual(instruments.lookup(self.s["be"], need_intraday=False)["symbol"], self.s["be"])
        self.assertEqual(instruments.lookup("RELIANCE")["symbol"], "RELIANCE")

    def test_scan_gate(self):
        syms = [self.s[k] for k in ("clean", "gsm", "asm", "be")]
        kept, left, asm, warns, meta = SC.surveillance_gate(syms, helpers.base_cfg(), FRI, self.lists)
        self.assertEqual(kept, [self.s["clean"], self.s["asm"]])
        self.assertEqual(left, {"GSM": [self.s["gsm"]], "not series EQ today": [self.s["be"]]})
        self.assertIn(self.s["asm"], asm)
        self.assertEqual(warns, [])
        kept, left, _, _, _ = SC.surveillance_gate(syms, helpers.base_cfg(asm_policy="block"), FRI, self.lists)
        self.assertEqual(kept, [self.s["clean"]])
        self.assertEqual(left["ASM (asm_policy block)"], [self.s["asm"]])

    def run_check(self, orders, cfg=None, today=FRI):
        now = datetime.datetime.combine(today, datetime.time(10, 0))
        return CK.check(orders, cfg or helpers.base_cfg(), None, {}, None, now, self.lists)

    def test_check_blocks_and_flags(self):
        res = self.run_check([order(self.s["clean"])])
        self.assertEqual(res["results"][0]["verdict"], "PASS", res["results"][0]["reasons"])
        res = self.run_check([order(self.s["gsm"])])
        self.assertEqual(res["results"][0]["verdict"], "BLOCK")
        self.assertTrue(any("GSM" in r for r in res["results"][0]["reasons"]))
        res = self.run_check([order(self.s["be"])])
        self.assertTrue(any(r.startswith("series:") for r in res["results"][0]["reasons"]))
        res = self.run_check([order(self.s["asm"])])
        r = res["results"][0]
        self.assertEqual(r["verdict"], "PASS", r["reasons"])
        self.assertTrue(any("ASM" in w for w in r["warnings"]))
        res = self.run_check([order(self.s["asm"])], helpers.base_cfg(asm_policy="block"))
        self.assertEqual(res["results"][0]["verdict"], "BLOCK")

    def test_check_freshness_warning(self):
        res = self.run_check([order(self.s["clean"])], today=datetime.date(2026, 10, 26))
        self.assertTrue(any("not from today" in w for w in res["warnings"]))

    def test_exit_never_blocked_by_gsm(self):
        o = {"symbol": self.s["gsm"], "side": "sell", "qty": "10", "type": "market", "product": "I", "validity": "DAY"}
        pf = {"cash": 20000, "positions": [{"symbol": self.s["gsm"], "qty": 10, "avg_price": 100}]}
        now = datetime.datetime.combine(FRI, datetime.time(10, 0))
        res = CK.check([o], helpers.base_cfg(), pf, {}, None, now, self.lists)
        r = res["results"][0]
        self.assertEqual((r["kind"], r["verdict"]), ("exit", "PASS"))
        self.assertTrue(any("GSM" in w for w in r["warnings"]))


if __name__ == "__main__":
    unittest.main()
