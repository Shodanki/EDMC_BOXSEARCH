# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""GALAXY stacked (phone, tablet portrait, narrow window): the side column
under the map must not scroll on its own - in the 'auto' grid row a
scrolling column shrank to 0 px and hid WAYFINDER, RETURN POINTS and the
rest (found in the 5.3 browser check at 375 px)."""

import os
import re
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


class TestGalaxyStacked(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(WEB, "css", "fis.css"), encoding="utf-8") as fh:
            self.css = fh.read()

    def test_side_column_grows_with_its_content(self):
        self.assertIn(".lay-tablet.orient-portrait .gal-side, .lay-phone .gal-side { overflow: visible; min-height: auto; }",
                      self.css)
        self.assertIn("@media (max-width: 1100px) { .lay-desktop .gal-side { overflow: visible; min-height: auto; } }",
                      self.css)

    def test_rules_come_after_the_column_rule(self):
        base = self.css.index(".gal-side { display: flex;")
        for m in re.finditer(r"\.lay-[a-z.-]+ \.gal-side \{ overflow: visible", self.css):
            self.assertGreater(m.start(), base, "the stacked rule must win over the base rule")


if __name__ == "__main__":
    unittest.main()
