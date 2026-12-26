# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""User 21.12.2026: on a 375 x 812 phone the header (196 px) and the footer
(120 px) took ~310 px. Now the brand shares the tab row, clock and full screen
sit beside the system name and the fuel, and the footer options (with the
footer note) fold away behind a "⋯" button - only on a phone. Measured in the
browser: header 109 px, footer 27 px, every page still 375 px wide."""

import os
import re
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def _read(*parts):
    with open(os.path.join(WEB, *parts), encoding="utf-8") as fh:
        return fh.read()


class PhoneCompactTest(unittest.TestCase):
    def setUp(self):
        self.css = _read("css", "fis.css")
        self.html = _read("index.html")
        self.app = _read("js", "app.js")
        self.i18n = _read("js", "i18n.js")

    def test_brand_and_tabs_share_one_row_on_a_phone(self):
        self.assertIn(".lay-phone #top { grid-template-columns: auto minmax(0, 1fr);", self.css)

    def test_clock_and_full_screen_join_the_name_and_fuel_rows(self):
        for rule in (".lay-phone .shipbar .sb-system { order: 0; flex: 1 1 calc(100% - 60px); }",
                     ".lay-phone .shipbar .fs-btn { order: 1;",
                     ".lay-phone .shipbar .sb-fuel { order: 2; }",
                     ".lay-phone .shipbar .sb-link { order: 3; margin-left: auto; }"):
            self.assertIn(rule, self.css)

    def test_footer_options_fold_behind_a_button_only_on_a_phone(self):
        self.assertRegex(self.html, r'<button id="foot-more" type="button" aria-expanded="false"'
                                    r' data-i18n-title="More options"')
        # the button sits outside the options it folds away
        self.assertLess(self.html.index('id="foot-more"'), self.html.index('class="foot-opts"'))
        self.assertRegex(self.css, r"\n#foot-more \{ display: none;")
        self.assertIn(".lay-phone #foot-more { display: inline-block;", self.css)
        self.assertIn(".lay-phone #foot:not(.open) #foot-msg,\n"
                      ".lay-phone #foot:not(.open) .foot-opts > :not(#foot-settings) { display: none; }", self.css)
        self.assertIn('"More options": "Weitere Optionen"', self.i18n)

    def test_the_button_opens_and_says_so(self):
        m = re.search(r'footMore\.addEventListener\("click", \(\) => \{\n(.*?)\n\}\);', self.app, re.S)
        self.assertIsNotNone(m)
        self.assertIn('footMore.setAttribute("aria-expanded", String(document.getElementById("foot")'
                      '.classList.toggle("open")))', m.group(1))


if __name__ == "__main__":
    unittest.main()
