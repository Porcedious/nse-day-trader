"""tools/setup.py: creates config and a locked-down secrets file only when missing; never overwrites."""

import argparse
import json
import os
import stat
import tempfile
import unittest

import helpers

import setup as ST


class Prepare(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        for name, val in (("CONFIG", os.path.join(d, "config.json")), ("SECRETS", os.path.join(d, "secrets"))):
            old = getattr(ST, name)
            self.addCleanup(setattr, ST, name, old)
            setattr(ST, name, val)

    def test_creates_then_leaves_alone(self):
        notes = ST.prepare(argparse.Namespace(budget=25000.0))
        self.assertEqual(len(notes), 2)
        with open(ST.CONFIG) as fh:
            self.assertEqual(json.load(fh)["budget"], 25000.0)
        sec = os.path.join(ST.SECRETS, "upstox.json")
        self.assertEqual(stat.S_IMODE(os.stat(sec).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(ST.SECRETS).st_mode), 0o700)
        with open(sec, "w") as fh:
            json.dump({"analytics_token": "real"}, fh)
        self.assertEqual(ST.prepare(argparse.Namespace(budget=1.0)), [])      # nothing overwritten
        with open(sec) as fh:
            self.assertEqual(json.load(fh)["analytics_token"], "real")
        with open(ST.CONFIG) as fh:
            self.assertEqual(json.load(fh)["budget"], 25000.0)


if __name__ == "__main__":
    unittest.main()
