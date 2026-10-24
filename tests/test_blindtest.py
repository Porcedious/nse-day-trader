"""tools/blindtest.py: the one cut (closed bars only) and the seal (an edited file is refused)."""

import datetime
import hashlib
import unittest

import helpers

import blindtest as BL


class Cut(unittest.TestCase):
    def test_upto_keeps_only_closed_bars(self):
        t = datetime.datetime(2026, 10, 23, 9, 50)
        bars = [{"t": t - datetime.timedelta(minutes=5)}, {"t": t}, {"t": t + datetime.timedelta(minutes=5)}]
        kept = BL.upto(bars, datetime.datetime(2026, 10, 23, 10, 0))
        self.assertEqual([b["t"].strftime("%H:%M") for b in kept], ["09:45", "09:50", "09:55"])  # 09:55 bar closes 10:00
        kept = BL.upto(bars, datetime.datetime(2026, 10, 23, 9, 59))
        self.assertEqual([b["t"].strftime("%H:%M") for b in kept], ["09:45", "09:50"])           # still forming: out

    def test_seal(self):
        doc = {"day": "2026-10-23", "predictions": [{"symbol": "X", "p": 0.1}]}
        doc["sha256"] = hashlib.sha256(BL.canonical(doc)).hexdigest()
        self.assertEqual(hashlib.sha256(BL.canonical(doc)).hexdigest(), doc["sha256"])
        doc["predictions"][0]["p"] = 0.2
        self.assertNotEqual(hashlib.sha256(BL.canonical(doc)).hexdigest(), doc["sha256"])


if __name__ == "__main__":
    unittest.main()
