# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""PoC B3: the landing pad granted, from DockingGranted until down."""

import tempfile
import unittest

from fis import live, pads

GRANT = {"event": "DockingGranted", "timestamp": "2026-09-07T14:12:11Z", "LandingPad": 23,
         "MarketID": 1, "StationName": "Jameson Memorial", "StationType": "Orbis"}


class TestPads(unittest.TestCase):
    def tearDown(self):
        pads.LAYOUT.clear()

    def test_feed(self):
        s = {"pad": None}
        self.assertTrue(pads.feed(s, "DockingGranted", GRANT, 1.0))
        self.assertEqual(s["pad"]["pad"], 23)
        self.assertEqual(s["pad"]["station"], "Jameson Memorial")
        self.assertIsNone(s["pad"]["where"], "no layout yet")
        self.assertFalse(pads.feed(s, "FSSDiscoveryScan", {}, 2.0))
        self.assertTrue(pads.feed(s, "Docked", {}, 3.0))
        self.assertIsNone(s["pad"])
        self.assertFalse(pads.feed(s, "Docked", {}, 4.0), "nothing to clear")

    def test_damaged_lines(self):
        s = {"pad": None}
        for bad in ("abc", None, -3, 0, 10 ** 30, [1], {"x": 1}):
            self.assertFalse(pads.feed(s, "DockingGranted", dict(GRANT, LandingPad=bad), 1.0), repr(bad))
        self.assertTrue(pads.feed(s, "DockingGranted", dict(GRANT, StationName=7, StationType=["x"]), 1.0))
        self.assertIsNone(s["pad"]["station"])
        self.assertIsNone(pads.where(["x"], 3))

    def test_layout_shared_by_starports(self):
        pads.LAYOUT["Coriolis"] = {23: (6, "back")}
        self.assertEqual(pads.where("Orbis", 23), (6, "back"))
        self.assertEqual(pads.where("Coriolis", "23"), (6, "back"))
        self.assertIsNone(pads.where("FleetCarrier", 23))
        self.assertIsNone(pads.where(None, 23))

    def test_live_tracker(self):
        lt = live.LiveTracker(tempfile.mkdtemp())
        lt._emit = lambda *a, **k: None
        lt.feed(dict(GRANT))
        self.assertEqual(lt.state["pad"]["pad"], 23)
        lt.feed({"event": "Docked", "timestamp": "2026-09-07T14:13:00Z"})
        self.assertIsNone(lt.state["pad"])


if __name__ == "__main__":
    unittest.main()
