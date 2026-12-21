# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""User 21.12.2026: the ATLAS radar "AROUND YOU" (standard and station
themes) took 42vh and was mostly empty. Now 30vh: at 1600 x 900 the radar is
270 px instead of 378 px, the list below gets 489 px instead of 381 px."""

import os
import unittest

CSS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "css", "fis.css")
SEL = ':root:is([data-theme="station"], [data-theme="standard"]) .atlas-view'


class AtlasRadarTest(unittest.TestCase):
    def setUp(self):
        with open(CSS, encoding="utf-8") as fh:
            self.css = fh.read()

    def test_the_radar_takes_30vh(self):
        self.assertIn(SEL + " .at-grid { grid-template-columns: 1fr; grid-template-rows: minmax(240px, 30vh) minmax(0, 1fr); }",
                      self.css)
        self.assertNotIn("42vh) minmax(0, 1fr)", self.css)

    def test_the_map_fits_the_smaller_row(self):
        # 240 px row minus the frame's heading: a map of at most ~190 px
        self.assertIn(SEL + " .at-map { min-height: 190px; }", self.css)


if __name__ == "__main__":
    unittest.main()
