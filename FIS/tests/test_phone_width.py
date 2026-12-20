# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Audit 20.12.2026: on a 375 px phone ATLAS (629 px), TRADE (633 px) and
CARRIER (446 px) were wider than the screen - a grid column of 1fr grows with
its widest table or row, the body grid with it, and the right edge was cut.
Now no column grows past the screen: tables scroll inside their frame, tab and
filter bars wrap, ATLAS rows drop the "where" column on a phone."""

import os
import re
import unittest

CSS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "css", "fis.css")


class PhoneWidthTest(unittest.TestCase):
    def setUp(self):
        with open(CSS, encoding="utf-8") as fh:
            self.css = fh.read()

    def test_the_page_column_never_grows_past_the_screen(self):
        body = re.search(r"\nbody \{([^}]*)\}", self.css).group(1)
        self.assertIn("grid-template-columns: minmax(0, 1fr);", body)

    def test_phone_grids_shrink_to_the_screen(self):
        for rule in (".lay-phone .sh-grid, .lay-phone .ns-grid, .lay-phone .sh-left { grid-template-columns: minmax(0, 1fr);",
                     ".lay-phone .stat-grid { grid-template-columns: minmax(0, 1fr); }",
                     ".lay-phone .stat-wrap, .lay-tablet.orient-portrait .stat-wrap { grid-template-columns: minmax(0, 1fr);"):
            self.assertIn(rule, self.css)
        self.assertNotRegex(self.css, r"\.lay-phone \.(stat-grid|ns-grid)[^{]*\{ grid-template-columns: 1fr;")

    def test_bars_wrap_and_atlas_rows_fit(self):
        self.assertIn(".lay-phone .at-tabs, .lay-phone .at-bar, .lay-phone .kc-tabs { flex-wrap: wrap; }", self.css)
        self.assertIn(".lay-phone .at-row { grid-template-columns: 52px minmax(0, 1.3fr) 44px minmax(0, 1.6fr) 22px; }", self.css)
        self.assertIn(".lay-phone .at-row .at-w { display: none; }", self.css)

    def test_galaxy_layer_bar_scrolls_on_a_phone(self):
        """W-2: the layer bar wrapped to 4-5 rows below the fixed 62vh map frame;
        its last switches ("star chart nearby", "?") were cut off by the frame."""
        self.assertIn(".lay-phone .gal-layerbar { flex-wrap: nowrap; overflow-x: auto;", self.css)
        self.assertIn(".lay-phone .gal-layerbar > * { flex: none; }", self.css)
        self.assertIn(".gal-grid { display: grid; grid-template-columns: minmax(0, 1fr) 320px;", self.css)
        self.assertIn(".lay-tablet.orient-portrait .gal-grid, .lay-phone .gal-grid { grid-template-columns: minmax(0, 1fr);", self.css)


if __name__ == "__main__":
    unittest.main()
