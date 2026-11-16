import datetime
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import cloud as C  # noqa: E402


class HeadlineArchive(unittest.TestCase):
    def test_archive_adds_only_new_titles_and_never_shrinks(self):
        now = datetime.datetime(2026, 11, 16, 20, 0)
        feed1 = lambda: ([{"title": "Sensex rises", "time": now, "source": "x", "link": "u1"}], [])      # noqa: E731
        feed2 = lambda: ([{"title": "Sensex rises", "time": now, "source": "x", "link": "u1"},
                          {"title": "RBI holds rates", "time": now, "source": "y", "link": "u2"}], [])   # noqa: E731
        old = C.HEADLINES
        C.HEADLINES = tempfile.mkdtemp()
        try:
            self.assertEqual(len(C.archive_headlines(now, feed1)), 1)
            self.assertEqual(len(C.archive_headlines(now, feed2)), 1)
            self.assertEqual(C.archive_headlines(now, feed2), [])                   # nothing new: no rewrite
            import json
            doc = json.load(open(os.path.join(C.HEADLINES, "2026-11-16.json")))
            self.assertEqual([h["title"] for h in doc["headlines"]], ["Sensex rises", "RBI holds rates"])
            self.assertNotIn("text", doc["headlines"][0])
        finally:
            C.HEADLINES = old


if __name__ == "__main__":
    unittest.main()
