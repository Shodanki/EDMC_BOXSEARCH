# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4: a cockpit display window (?solo=display) is one FIS page in solo mode.
The big FIS's auto view (BRIEFING on a new jump target, SYSTEM after the
jump, PLANET on the surface) must never switch such a window to another
view - the display's own situation layer decides its page (user 12.12.:
after a jump the display window showed the full SYSTEM view).
"""

import os
import re
import unittest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js", "app.js")


def _src() -> str:
    with open(APP, encoding="utf-8") as fh:
        return fh.read()


class SoloAutoView(unittest.TestCase):
    def test_auto_view_is_off_in_a_solo_window(self):
        m = re.search(r"const autoView = \(\) => (.+);", _src())
        self.assertIsNotNone(m)
        self.assertRegex(m.group(1), r"^!SOLO && ", "autoView() must be false in a solo window")

    def test_every_automatic_switch_asks_auto_view(self):
        src = _src()
        hub = src[src.index("jump() {"):src.index("later(\"status-sys\"")]
        lines = hub.splitlines()
        shows = [i for i, ln in enumerate(lines) if "show(" in ln]
        self.assertTrue(shows)
        for i in shows:
            # the switch itself or the if line right above it asks autoView()
            guard = lines[i] if "autoView()" in lines[i] else lines[i - 1]
            self.assertIn("autoView()", guard, lines[i].strip())


if __name__ == "__main__":
    unittest.main()
