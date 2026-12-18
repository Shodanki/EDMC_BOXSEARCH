# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""The main README's top (user 20.11.2026): a SYSTEM teaser image after the
intro and "What you get" right before Operation - the image only on GitHub,
never in the download (FIS/docs is export-ignore). Since V-01 (audit
05.12.2026) it is named by its GitHub address, so the downloaded README has
no dead link."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class ReadmeTop(unittest.TestCase):
    def setUp(self):
        self.md = _read("README.md")

    def test_teaser_after_the_intro_not_shipped(self):
        m = re.search(r"!\[[^\]]*\]\(https://raw\.githubusercontent\.com/Shodanki/EDMC_BOXSEARCH/main/"
                      r"(FIS/docs/screenshots/demo_system\.png)\)\n\*[^*]+\(demo data\)\.\*", self.md)
        self.assertIsNotNone(m, "image with a one-line caption")
        self.assertLess(self.md.index("Systematic, exhaustive sphere survey"), m.start())
        self.assertLess(m.start(), self.md.index("**SHBOX FIS** (since 4.4)"))
        self.assertTrue(os.path.isfile(os.path.join(ROOT, *m.group(1).split("/"))))
        self.assertIn("FIS/docs export-ignore", _read(".gitattributes"))
        self.assertNotIn("demo_system.png", _read("SHBOXSEARCH.manifest"))

    def test_what_you_get_right_before_operation(self):
        wyg = self.md.index("\n## What you get\n")
        op = self.md.index("\n# Operation\n")
        works = self.md.index("\n## Works well with\n")       # Z5 (5.3): right after it
        self.assertLess(wyg, works)
        self.assertLess(works, op)
        self.assertNotIn("\n## ", self.md[works + 1:op])
        between = self.md[wyg:works]
        self.assertNotIn("\n# ", between)
        self.assertEqual(between.count("\n## "), 1)
        self.assertIn("[What you get](#what-you-get)", self.md[:wyg])
        # every FIS page it names is a page of the FIS
        nav = (_read("FIS", "web", "index.html") + _read("FIS", "web", "js", "app.js")).lower()
        for page in ("BRIEFING", "SYSTEM", "GALAXY", "PLANET INFO", "ATLAS", "SHIP", "VEHICLE",
                     "CARRIER", "STATISTICS", "LEDGER", "TRADE"):
            self.assertIn(page, between)
            self.assertIn(page.lower(), nav, page)

    def test_version_history_oldest_first(self):
        """18.12.2026: "What changed in 5.4" stood before 5.3; the history reads oldest first,
        and every release since 5.3 has a short line at the top that links to its section."""
        found = [tuple(int(x) for x in v.split(".")) for v in re.findall(r"\n## What changed in (\d+\.\d+)\n", self.md)]
        self.assertGreater(len(found), 10)
        self.assertEqual(found, sorted(found))
        self.assertEqual(len(found), len(set(found)))
        head = self.md[:self.md.index("\n## What you get\n")]
        for ver in ("53", "54", "55"):
            self.assertIn("(#what-changed-in-%s)" % ver, head)

    def test_approach_shots_in_the_fis_readme(self):
        fis = _read("FIS", "README.md")
        for name in ("demo54_approach.png", "demo54_approach_display.png"):
            self.assertIn("main/FIS/docs/screenshots/" + name, fis)
            self.assertTrue(os.path.isfile(os.path.join(ROOT, "FIS", "docs", "screenshots", name)))
            self.assertNotIn(name, _read("SHBOXSEARCH.manifest"))


class AuditNotes(unittest.TestCase):
    """Audit 05.12.2026: S-01 - the FIS README says what the token does not
    protect; V-06 - CONTRIBUTING names the FIS's own exceptions."""

    def test_token_limits_in_the_fis_readme(self):
        fis = _read("FIS", "README.md")
        part = fis[fis.index("access token"):fis.index("**Firewall:**")]
        for words in ("plain HTTP", "browser history", "public or shared Wi-Fi", "New access token"):
            self.assertIn(words, part)

    def test_fis_exceptions_in_contributing(self):
        rules = _read("CONTRIBUTING.md")
        for words in ("FIS/fis/online.py", "console program of its own", "use_plugin_path"):
            self.assertIn(words, rules)


if __name__ == "__main__":
    unittest.main()
