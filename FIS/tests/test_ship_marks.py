# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""SHIP (5.6): what must be seen in every theme - lit lamps, the open sub-tab."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def src(rel):
    with open(os.path.join(ROOT, "web", *rel.split("/")), encoding="utf-8") as f:
        return f.read()


class LitLamps(unittest.TestCase):
    """The bridge and industrial themes painted every lamp dark, the lit ones too."""

    def test_no_theme_paints_over_a_lit_lamp(self):
        css = re.sub(r"/\*.*?\*/", "", src("css/fis.css"), flags=re.S)
        bad = []
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            for one in sel.split(","):
                if "data-theme" in one and re.search(r"\.lamp\s*$", one) and re.search(r"(?:^|;|\s)(?:background|color)\s*:", body):
                    bad.append(one.strip())
        self.assertEqual(bad, [])


class OpenTab(unittest.TestCase):
    """In the bridge theme the pill colour hid the open sub-tab and the map view in use."""

    def test_the_bridge_theme_marks_the_open_one(self):
        self.assertIn(':root[data-theme="bridge"] :is(.kc-tabs, .gal-seg) button:is(.on, [aria-pressed="true"]) '
                      "{ background: var(--amber); color: var(--ink); }", src("css/fis.css"))


if __name__ == "__main__":
    unittest.main()
