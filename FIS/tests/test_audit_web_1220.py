# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Web findings of the audit of 20.12.2026, each pinned in the source it fixed."""

import os
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def src(rel):
    with open(os.path.join(WEB, rel), encoding="utf-8") as fh:
        return fh.read()


class StaleSystemAnswer(unittest.TestCase):
    """W-1: refresh("system") stored the answer before checking that the pin had not changed."""

    def test_the_answer_is_stored_only_after_the_pin_check(self):
        js = src("js/app.js")
        body = js[js.index("async function refresh(what)"):]
        body = body[:body.index('if (what === "briefing"')]
        self.assertNotRegex(body, r"store\.system = await getJSON")
        check, store = body.index("if (pid !== pinnedId()) return;"), body.index("store.system = sys;")
        self.assertLess(check, store)


class SpinGlobeRingLabels(unittest.TestCase):
    """W-7: the ring names were drawn on the small PLANET INFO scan globe and cut off at its edge."""

    def test_no_ring_names_on_the_spinning_globe(self):
        js = src("js/views/planet3d.js")
        self.assertIn("if (!opts.spin) ringLabels();", js)
        self.assertEqual(js.count("ringLabels();"), 1)


if __name__ == "__main__":
    unittest.main()
