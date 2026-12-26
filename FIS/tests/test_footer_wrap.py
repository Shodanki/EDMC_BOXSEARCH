# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Audit 20.12.2026: the footer wraps. With "This page:" (5.6) it no longer
fitted a phone: flex without wrap made it 512 px wide, the whole page grew
past the 375 px screen and lost its right edge, and the note went one word
per line (174 px high)."""

import os
import re
import unittest

CSS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "css", "fis.css")


class FooterWrapTest(unittest.TestCase):
    def setUp(self):
        with open(CSS, encoding="utf-8") as fh:
            self.css = fh.read()

    def test_the_footer_wraps(self):
        rule = re.search(r"#foot \{([^}]*)\}", self.css).group(1)
        self.assertIn("flex-wrap: wrap", rule)

    def test_the_note_keeps_a_readable_width(self):
        self.assertIn("#foot-msg { flex: 1 1 22em; min-width: 0; }", self.css)

    def test_the_source_chips_stay_one_line(self):
        self.assertIn("#foot-src { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; }", self.css)


if __name__ == "__main__":
    unittest.main()
