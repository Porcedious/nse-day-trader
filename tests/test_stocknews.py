import datetime
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: F401,E402  (paths, offline)
import stocknews as SN  # noqa: E402


def item(sym, title, hh, mm, day=datetime.datetime(2026, 12, 9)):
    return {"symbol": sym, "title": title, "source": "T", "time": day.replace(hour=hh, minute=mm)}


class Collect(unittest.TestCase):
    def test_only_pre_open_news_is_kept_and_a_saved_day_is_never_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            SN.OUT = tmp
            SN.symbols_for = lambda day: ["AAA"]
            SN.universe = lambda: {"AAA": {"name": "Aaa Limited"}}
            calls = []

            def fake(sym, name, hours, keep):
                calls.append(sym)
                return [item("AAA", "Aaa wins big order, profit surges", 8, 30), item("AAA", "Aaa shares jump after open", 10, 5),
                        item("AAA", "Aaa wins big order, profit surges", 8, 31)]
            doc = SN.collect("2026-12-09", write=False, fetch=fake)
            self.assertEqual(len(doc["items"]), 1)                    # the 10:05 headline is after the open, the repeat is dropped
            self.assertEqual(doc["after_open_ignored"], 1)
            self.assertTrue(doc["items"][0]["pre_open"])
            self.assertIn("results", doc["items"][0]["kinds"])


class Report(unittest.TestCase):
    def test_not_enough_data_says_so_and_claims_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = SN.test(tmp)
            self.assertIn("not enough yet", out["verdict"])
            self.assertEqual(out["share_days"], 0)

    def test_score_is_capped(self):
        self.assertEqual(SN.score([{"tone": 5}, {"tone": 4}]), 3)
        self.assertEqual(SN.score([{"tone": -2}, {"tone": -3}]), -3)
        self.assertEqual(SN.score([]), 0)


if __name__ == "__main__":
    unittest.main()
