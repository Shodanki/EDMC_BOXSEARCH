# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""B3: the landing pad granted and where it lies, from DockingGranted until down."""

import os
import sys
import tempfile
import unittest

from fis import live, pads

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GRANT = {"event": "DockingGranted", "timestamp": "2026-09-07T14:12:11Z", "LandingPad": 23,
         "MarketID": 128666762, "StationName": "Jameson Memorial", "StationType": "Orbis"}


def setUpModule():
    if PLUGIN_DIR not in sys.path:          # as Config.use_plugin_path does
        sys.path.append(PLUGIN_DIR)
    pads._layouts = None


class TestPads(unittest.TestCase):
    def test_feed(self):
        s = {"pad": None}
        self.assertTrue(pads.feed(s, "DockingGranted", GRANT, 1.0))
        self.assertEqual(s["pad"]["pad"], 23)
        self.assertEqual(s["pad"]["station"], "Jameson Memorial")
        self.assertEqual(s["pad"]["where"], {"kind": "starport", "clock": 11, "row": "back"})
        self.assertFalse(pads.feed(s, "FSSDiscoveryScan", {}, 2.0))
        self.assertTrue(pads.feed(s, "Docked", {}, 3.0))
        self.assertIsNone(s["pad"])
        self.assertFalse(pads.feed(s, "Docked", {}, 4.0), "nothing to clear")

    def test_starports(self):
        self.assertEqual(pads.where("orbis", "x", 1, "23")["clock"], 11)
        self.assertEqual(pads.where("Dodec", "x", 1, 1), {"kind": "starport", "clock": 6, "row": "front"})
        self.assertEqual(pads.where("AsteroidBase", "x", 1, 31)["clock"], 2)
        self.assertIsNone(pads.where("Coriolis", "x", 1, 46), "a starport has 45 pads")

    def test_carriers(self):
        w = pads.where("FleetCarrier", "V2L-07J", 3712967680, 7)
        self.assertEqual((w["kind"], w["index"], len(w["deck"]), w["box"]), ("fleet", 6, 16, [48, 76]))
        sq = pads.where("FleetCarrier", "ABCD", 5, 20)
        self.assertEqual((sq["kind"], sq["index"], len(sq["deck"])), ("squadron", 19, 32))
        self.assertLess(sq["deck"][19][0], 0, "pad 20 lies on the second deck")
        col = pads.where("SurfaceStation", "Trailblazer Dream", 129032183, 3)
        self.assertEqual(col["kind"], "colonisation")
        self.assertIsNone(pads.where("FleetCarrier", "V2L-07J", 1, 17))

    def test_unknown_layout(self):
        s = {"pad": None}
        self.assertTrue(pads.feed(s, "DockingGranted", dict(GRANT, StationType="Outpost", LandingPad=2), 1.0))
        self.assertEqual(s["pad"]["pad"], 2)
        self.assertIsNone(s["pad"]["where"], "outposts: the number alone")
        self.assertFalse(s["pad"]["surface"], "an outpost in space: not on the ground")

    def test_surface_ports_leave_it_to_the_approach(self):
        """18.12.2026: on the ground the approach leads - the pad says so; a colonisation
        ship on the ground keeps its deck."""
        for kind in ("CraterOutpost", "craterport", "OnFootSettlement", "SurfaceStation", "PlanetaryConstructionDepot"):
            s = {"pad": None}
            pads.feed(s, "DockingGranted", dict(GRANT, StationType=kind, StationName="Demolition Unlimited",
                                                MarketID=128675975, LandingPad=3), 1.0)
            self.assertTrue(s["pad"]["surface"], kind)
        s = {"pad": None}
        pads.feed(s, "DockingGranted", dict(GRANT, StationType="SurfaceStation", StationName="Trailblazer Dream",
                                            MarketID=129032183, LandingPad=3), 1.0)
        self.assertEqual((s["pad"]["where"]["kind"], s["pad"]["surface"]), ("colonisation", False))

    def test_same_ground_types_as_the_plugin(self):
        """The plugin's approach.py names the same station types on the ground."""
        import ast
        src = open(os.path.join(PLUGIN_DIR, "approach.py"), encoding="utf-8").read()
        node = next(n for n in ast.parse(src).body if isinstance(n, ast.Assign)
                    and getattr(n.targets[0], "id", "") == "SURFACE_PORTS")
        self.assertEqual(ast.literal_eval(node.value), pads.SURFACE_PORTS)

    def test_without_plugin_folder(self):
        keep = pads._layouts
        pads._layouts = False
        try:
            s = {"pad": None}
            self.assertTrue(pads.feed(s, "DockingGranted", GRANT, 1.0))
            self.assertIsNone(s["pad"]["where"], "no landingpad: the number alone")
        finally:
            pads._layouts = keep

    def test_damaged_lines(self):
        s = {"pad": None}
        for bad in ("abc", None, -3, 0, 10 ** 30, [1], {"x": 1}):
            self.assertFalse(pads.feed(s, "DockingGranted", dict(GRANT, LandingPad=bad), 1.0), repr(bad))
        self.assertTrue(pads.feed(s, "DockingGranted", dict(GRANT, StationName=7, StationType=["x"], MarketID="?"), 1.0))
        self.assertIsNone(s["pad"]["station"])
        self.assertIsNone(s["pad"]["where"])
        self.assertIsNone(pads.where(["x"], None, None, 3))

    def test_localised_name(self):
        s = {"pad": None}
        pads.feed(s, "DockingGranted", dict(GRANT, StationType="SurfaceStation", MarketID=129032183, LandingPad=3,
                                            StationName="$EXT_PANEL_ColonisationShip; Hauser",
                                            StationName_Localised="System Colonisation Ship"), 1.0)
        self.assertEqual(s["pad"]["station"], "System Colonisation Ship")
        self.assertEqual(s["pad"]["where"]["kind"], "colonisation")

    def test_live_tracker(self):
        lt = live.LiveTracker(tempfile.mkdtemp())
        lt._emit = lambda *a, **k: None
        lt.feed(dict(GRANT))
        self.assertEqual(lt.state["pad"]["where"]["clock"], 11)
        lt.feed({"event": "Docked", "timestamp": "2026-09-07T14:13:00Z"})
        self.assertIsNone(lt.state["pad"])


if __name__ == "__main__":
    unittest.main()
