import datetime
import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: F401,E402  (paths, offline)
import broad  # noqa: E402

DAYS = [datetime.date(2026, 9, 1) + datetime.timedelta(days=i) for i in range(90) if (datetime.date(2026, 9, 1) + datetime.timedelta(days=i)).weekday() < 5]
SYMS = ["S%02d" % i for i in range(60)]


def fake(reversal, seed=7):
    rnd = random.Random(seed)
    data = {s: {} for s in SYMS}
    for s in SYMS:
        pc = 100.0 + rnd.random() * 50
        for d in DAYS:
            g = rnd.gauss(0, 0.01)
            op = pc * (1 + g)
            c0 = op * (1 + rnd.gauss(0, 0.002))
            end = c0 * (1 - (0.5 * g if reversal else 0.0) + rnd.gauss(0, 0.004))
            snaps = [c0, c0, c0, c0, c0]
            data[s][d] = (op, end, snaps, end, 1000)
            pc = end
    return lambda sym, rng: data[sym]


class Broad(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = (broad.OUT, broad.UNIVERSE, broad.symbols)
        broad.OUT = self.tmp
        broad.UNIVERSE = os.path.join(self.tmp, "universe.json")
        broad.symbols = lambda: SYMS

    def tearDown(self):
        broad.OUT, broad.UNIVERSE, broad.symbols = self.old

    def test_collect_stores_each_finished_day_once_and_not_before_the_close(self):
        late = datetime.datetime(2026, 12, 20, 16, 0)
        self.assertEqual(broad.collect(now=datetime.datetime(2026, 12, 20, 10, 0), fetch=fake(False)), [])
        paths = broad.collect(now=late, fetch=fake(False))
        self.assertEqual(len(paths), len(DAYS) - 1)                    # the first day has no previous close
        self.assertEqual(broad.collect(now=late, fetch=fake(False)), [])     # nothing new the second time
        self.assertEqual(len(broad.stored_days()), len(DAYS) - 1)

    def test_a_planted_gap_reversal_is_found_and_pure_noise_is_not(self):
        broad.collect(now=datetime.datetime(2026, 12, 20, 16, 0), fetch=fake(True))
        hit = [r for r in broad.test()["tests"] if r["signal"] == "gap" and r["time"] == "0920" and r["group"] == "above Rs 150" or
               r["signal"] == "gap" and r["time"] == "0920" and r["group"] == "under Rs 150"]
        self.assertTrue(any(r["linked"] and r["ic_first_half"] < 0 for r in hit), hit)
        self.assertTrue(all("top3_net_pct" in r and "top3_minus_random_t" in r for r in broad.test()["tests"]))
        for f in os.listdir(self.tmp):
            if f[:4].isdigit():
                os.remove(os.path.join(self.tmp, f))
        broad.collect(now=datetime.datetime(2026, 12, 20, 16, 0), fetch=fake(False, 11))
        noise = [r for r in broad.test()["tests"] if r["signal"] == "gap" and r["time"] == "0920"]
        self.assertFalse(any(r["linked"] for r in noise), noise)


if __name__ == "__main__":
    unittest.main()
