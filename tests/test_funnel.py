"""ndt/funnel.py guards (offline, synthetic panel)."""

import unittest

import helpers  # noqa: F401  (paths, offline)
from ndt import funnel as FN
from ndt import history as H

from test_lab import weekdays


def panel(series, n=300, value=5e7, series_code="EQ", ohl=None):
    days = weekdays(n)
    docs = {}
    for k, d in enumerate(days):
        rows = {}
        for sym, cl in series.items():
            c = cl[k]
            o, h, l = (ohl or {}).get(sym, {}).get(k, (c, c * 1.01, c * 0.99))
            v = value(sym, k) if callable(value) else value
            rows[sym] = [o, h, l, c, cl[k - 1] if k else c, 1000, v, series_code]
        docs[d] = {"rows": rows, "isin": {}}
    return H.panel(days=days, loader=lambda d: docs[d], actions={}, renames=[])


class Guards(unittest.TestCase):
    def test_pass_and_price_band(self):
        p = panel({"OK": [50.0] * 300, "DEAR": [300.0] * 300, "CHEAP": [12.0] * 300})
        names = [s for s, _ in FN.members(p, 299)]
        self.assertEqual(names, ["OK"])
        self.assertTrue(FN.check(p.series["DEAR"], 299, cap=400)[0])

    def test_liquidity_history_and_series(self):
        p = panel({"THIN": [50.0] * 300}, value=1e6)
        ok, why, _ = FN.check(p.series["THIN"], 299)
        self.assertFalse(ok)
        self.assertIn("median traded value", why[0])
        p = panel({"NEW": [50.0] * 200}, n=200)
        self.assertIn("fewer than 252 sessions", FN.check(p.series["NEW"], 199)[1][0])
        p = panel({"T2T": [50.0] * 300}, series_code="BE")
        self.assertIn("not series EQ", " ".join(FN.check(p.series["T2T"], 299)[1]))

    def test_locked_and_pump(self):
        locked = {k: (50.0, 50.0, 50.0) for k in range(250, 300)}
        p = panel({"LOCK": [50.0] * 300}, ohl={"LOCK": locked})
        self.assertIn("locked at one price", " ".join(FN.check(p.series["LOCK"], 299)[1]))
        rise = [20.0] * 174 + [20.0 * (1.01 ** k) for k in range(126)]    # +250% in 126 sessions
        p = panel({"PUMP": rise}, value=3e7)
        self.assertIn("pump guard", " ".join(FN.check(p.series["PUMP"], 299)[1]))
        p = panel({"BIG": rise}, value=9e7)                                  # same rise, deep trading: allowed
        self.assertTrue(FN.check(p.series["BIG"], 299)[0])


if __name__ == "__main__":
    unittest.main()
