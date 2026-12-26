# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6.0: SHIP on a window of 1600 pixels - the module lists keep a readable
width, the readings under the lamps fit their column, and the jump line does
not claim to have learnt from nothing."""

import os
import re
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def read(*parts):
    with open(os.path.join(WEB, *parts), encoding="utf-8") as fh:
        return fh.read()


class ShipFit(unittest.TestCase):
    def test_the_module_lists_keep_their_width(self):
        css = read("css", "fis.css")
        cols = re.search(r"\n\.cut-sheet \{[^}]*grid-template-columns: ([^;]+);", css).group(1)
        sides = re.findall(r"minmax\((\d+)(?:px)?, 1fr\)", cols)
        self.assertEqual(len(sides), 2, cols)
        self.assertTrue(all(int(s) >= 150 for s in sides), cols)

    def test_a_reading_fits_its_column(self):
        css = read("css", "fis.css")
        col = int(re.search(r"\.ann-mid \.ann-read \{ grid-template-columns: repeat\(auto-fit, minmax\((\d+)px", css).group(1))
        rule = re.search(r"\.ann-mid \.ann-r \{ grid-template-columns: (\d+)px minmax\((\d+)px, 1fr\) (\d+)px", css)
        self.assertIsNotNone(rule, "the reading keeps the wide columns of the old annunciator")
        self.assertLessEqual(sum(map(int, rule.groups())) + 2 * 8, col)

    def test_no_jumps_learnt_is_not_said(self):
        js = read("js", "views", "ship.js")
        self.assertIn('(f.jumps.n ? " · " + t("learned from {n}"', js)


if __name__ == "__main__":
    unittest.main()
