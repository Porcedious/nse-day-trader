import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import movers as MV      # noqa: E402
import telegram as TG    # noqa: E402
from ndt import history as H  # noqa: E402


def series(sym, ranges, values):
    s = H.Series(sym)
    for k, (r, v) in enumerate(zip(ranges, values)):
        s.day.append(k)
        s.o.append(100.0), s.h.append(100.0 + 100 * r), s.l.append(100.0), s.c.append(100.0)
        s.raw.append(100.0), s.value.append(v)
        s.series.extend(b"E")
    return s


class Movers(unittest.TestCase):
    def test_features_use_only_earlier_sessions(self):
        s = series("A", [0.02] * 22 + [0.04, 0.99], [1e7] * 22 + [3e7, 9e9])
        f = MV.features(s, 23)                       # session 23 itself (range 0.99) must not be read
        self.assertAlmostEqual(f["relvol"], 3.0)
        self.assertAlmostEqual(f["expand"], 2.0)
        self.assertAlmostEqual(f["usual"], (0.02 * 19 + 0.04) / 20)
        self.assertIsNone(MV.features(s, 5))

    def test_score_puts_the_busy_share_first(self):
        rows = [{"symbol": "Q", "usual": 0.01, "relvol": 1.0, "expand": 1.0},
                {"symbol": "B", "usual": 0.05, "relvol": 4.0, "expand": 2.0},
                {"symbol": "M", "usual": 0.02, "relvol": 2.0, "expand": 1.5}]
        self.assertEqual([r["symbol"] for r in sorted(MV.score(rows), key=lambda r: -r["a"])], ["B", "M", "Q"])

    def test_telegram_lines_never_promise(self):
        line = TG.movers_line({"picks": [{"symbol": "ABC"}, {"symbol": "XYZ"}]}, "today")
        self.assertIn("NOT which way", line)
        self.assertIn("ABC, XYZ", line)
        self.assertIsNone(TG.movers_line({}, "today"))
        self.assertIn("No check", TG.invest_line({"checked_ist": "2026-11-06 08:50"}, "2026-11-09"))
        self.assertFalse(TG.send.__doc__)            # send() needs the secrets; without them nothing is sent
        os.environ.pop("TELEGRAM_BOT_TOKEN", None)
        self.assertFalse(TG.send("x"))


if __name__ == "__main__":
    unittest.main()
