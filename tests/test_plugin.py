"""tools/build_plugin.py: every skill is nse-*, well-formed, and carries the safety and how-to-run text."""

import re
import unittest

import helpers  # noqa: F401

import build_plugin as BP

EXPECTED = {"nse-scanner", "nse-news", "nse-entry", "nse-exit", "nse-timemachine", "nse-budget", "nse-risk",
            "nse-broker", "nse-alerts", "nse-results", "nse-insider", "nse-ipo", "nse-dashboard"}


class Skills(unittest.TestCase):
    def test_names_and_coverage(self):
        self.assertTrue(EXPECTED <= set(BP.SKILLS))                     # the handoff's 13, plus the new ones
        self.assertTrue(all(n.startswith("nse-") for n in BP.SKILLS))  # never clash with the US trader-* pack

    def test_frontmatter(self):
        for name, s in BP.SKILLS.items():
            fm = BP.frontmatter(name, s)
            self.assertRegex(fm, r"^---\nname: %s\ndescription: >-\n(  .+\n)+argument-hint: \"[^\"\n]*\"\n---\n$" % name)
            self.assertNotIn('"', s["hint"], name)

    def test_shared_sections(self):
        self.assertIn("Never run it in a cloud sandbox", BP.HOW_TO_RUN)
        for phrase in ("No tool in this pack places an order", "static IP", "no F&O, no short selling",
                       "secrets/upstox.json", "scheduled or background task"):
            self.assertIn(phrase, BP.SAFETY)

    def test_broker_passes_the_reply_verbatim(self):
        self.assertIn("VERBATIM", BP.SKILLS["nse-broker"]["body"])
        self.assertIn("Never type a yes he did not write", BP.SKILLS["nse-broker"]["body"])


if __name__ == "__main__":
    unittest.main()
