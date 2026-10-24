"""Bugs found while running every tool (HANDOFF section 5 step 1), each pinned by a test."""

import unittest

import helpers
from ndt import net, yahoo

import results as RS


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
