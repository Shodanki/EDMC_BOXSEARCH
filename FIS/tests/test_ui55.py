# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.5 presentation checks on the stylesheet: rules every theme relies on."""

import os
import re
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def _css():
    with open(os.path.join(WEB, "css", "fis.css"), encoding="utf-8") as fh:
        return fh.read()


class FormFieldsTest(unittest.TestCase):
    """G1: text, number, date fields and selects are dark in every theme, not the browser's white."""

    def test_base_rule_for_form_fields(self):
        css = _css()
        m = re.search(r":where\((input[^{]*)\{([^}]*)\}", css)
        self.assertIsNotNone(m, "no :where() base rule for form fields")
        sel, body = m.group(1), m.group(2)
        for kind in ('input[type="text"]', 'input[type="search"]', 'input[type="number"]',
                     'input[type="date"]', "select", "textarea"):
            self.assertIn(kind, sel)
        self.assertIn("color-scheme: dark", body)
        self.assertIn("color: var(--text)", body)
        self.assertIn("background:", body)

    def test_base_rule_has_no_specificity(self):
        # the class rules (.at-search) and the theme rules in the settings must still win
        css = _css()
        start = css.index(":where(")
        self.assertLess(start, css.index(".at-pick, .at-search"))


if __name__ == "__main__":
    unittest.main()
