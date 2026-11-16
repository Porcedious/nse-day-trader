import datetime
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intraday as IT  # noqa: E402
import live as L  # noqa: E402
from ndt import intraday as IA  # noqa: E402


def day_row(base):
    return {"o": base, "c": [round(base + 0.1 * k, 2) for k in range(72)]}


class Archive(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_round_trip_one_session_per_line(self):
        d = {datetime.date(2026, 1, 5): day_row(100.0), datetime.date(2026, 1, 6): day_row(101.0)}
        IA.save("AAA", d, self.dir)
        with open(IA.path("AAA", self.dir), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        self.assertEqual(len(lines), 4)                                 # header, 2 days, footer
        self.assertEqual(IA.load("AAA", self.dir), d)

    def test_merge_never_rewrites_a_stored_day(self):
        IA.merge("AAA", {datetime.date(2026, 1, 5): day_row(100.0)}, self.dir)
        n = IA.merge("AAA", {datetime.date(2026, 1, 5): day_row(999.0), datetime.date(2026, 1, 6): day_row(101.0)},
                     self.dir)
        self.assertEqual(n, 1)
        self.assertEqual(IA.load("AAA", self.dir)[datetime.date(2026, 1, 5)]["o"], 100.0)

    def test_as_days_matches_what_live_reads(self):
        d = {datetime.date(2026, 1, 5): day_row(100.0)}
        day = IA.as_days(d)[datetime.date(2026, 1, 5)]
        self.assertEqual(L.open_of(day), 100.0)
        self.assertEqual(L.price_at(day, L.END_SLOT, L.END_STALE), d[datetime.date(2026, 1, 5)]["c"][71])

    def test_missing_slot_is_null_and_stale_lookup_still_works(self):
        row = day_row(100.0)
        row["c"][71] = None
        day = IA.as_days({datetime.date(2026, 1, 5): row})[datetime.date(2026, 1, 5)]
        self.assertEqual(L.price_at(day, L.END_SLOT, L.END_STALE), row["c"][70])

    def test_append_skips_todays_unfinished_session(self):
        from test_kronostest import fake_bars, sessions
        d1, d2 = sessions(2)
        rows = fake_bars([d1, d2])
        bars = [{"t": datetime.datetime.fromisoformat(r[0]), "o": r[1], "h": r[2], "l": r[3], "c": r[4], "v": r[5]}
                for r in rows]
        now = datetime.datetime.combine(d2, datetime.time(12, 0))
        got = IT.days_from_bars(bars, now=now)
        self.assertIn(d1, got)
        self.assertNotIn(d2, got)
        later = IT.days_from_bars(bars, now=datetime.datetime.combine(d2, datetime.time(16, 0)))
        self.assertIn(d2, later)

    def test_append_adds_days_and_survives_one_share_failing(self):
        from ndt.util import NDTError
        from test_kronostest import fake_bars, sessions
        ds = sessions(3)
        rows = fake_bars(ds)
        bars = [{"t": datetime.datetime.fromisoformat(r[0]), "o": r[1], "h": r[2], "l": r[3], "c": r[4], "v": r[5]}
                for r in rows]

        def fetch(sym):
            if sym == "BAD":
                raise NDTError("no data")
            return bars, None
        now = datetime.datetime.combine(ds[-1], datetime.time(18, 0))
        n, notes = IT.append(now=now, fetch=fetch, folder=self.dir, symbols=("GOOD", "BAD"))
        self.assertEqual(n, 3)
        self.assertEqual(len(notes), 1)
        n2, _ = IT.append(now=now, fetch=fetch, folder=self.dir, symbols=("GOOD",))
        self.assertEqual(n2, 0)                                              # nothing new, nothing rewritten


if __name__ == "__main__":
    unittest.main()
