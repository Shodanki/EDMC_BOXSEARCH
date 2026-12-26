# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Audit 20.12.2026 (space): SETTINGS frames are only as high as what they
hold; on the COCKPIT page the display links get the wide column and stand in
columns (name | address | buttons) - they wrapped three lines deep in 520 px
beside a 1044 px COCKPIT frame with four buttons, and the page scrolled. The
"Stored in" path breaks anywhere - unbroken it made a phone page 440 px wide."""

import os
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*p):
    with open(os.path.join(HERE, "web", *p), encoding="utf-8") as fh:
        return fh.read()


class SettingsSpaceTest(unittest.TestCase):
    def test_the_page_names_its_grid(self):
        js = _read("js", "views", "settings.js")
        self.assertIn('el("div", { class: "st-grid scroll st-p-" + page }', js)
        self.assertIn('el("div", { class: "st-url st-dlink" }', js)

    def test_the_links_get_the_wide_column(self):
        css = _read("css", "fis.css")
        self.assertIn(".settings-view .st-grid { align-items: start; }", css)
        self.assertIn(".settings-view .st-grid.st-p-cockpit { grid-template-columns: minmax(320px, 1fr) minmax(300px, 460px); }", css)
        self.assertIn("grid-template-columns: minmax(140px, 21em) minmax(0, 1fr); grid-auto-flow: column;", css)

    def test_a_phone_keeps_one_column(self):
        css = _read("css", "fis.css")
        self.assertIn(".lay-phone .settings-view .st-grid.st-p-cockpit { grid-template-columns: 1fr; }", css)
        self.assertIn(".lay-phone .st-dlink { display: flex; flex-wrap: wrap; }", css)
        self.assertIn(".st-ini { overflow-wrap: anywhere; }", css)


if __name__ == "__main__":
    unittest.main()
