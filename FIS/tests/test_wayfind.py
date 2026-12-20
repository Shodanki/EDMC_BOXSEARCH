# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""WAYFINDER in the BRIEFING (NH2, 5.2.0): the region from panel picks
without a route (live.py counts them), the pick rated by id64 against the
nearest neutron star, the next pick by name; nothing outside the region.
Geometry of the 05.12. flight, demo names."""

import math
import os
import unittest

from tests import fixtures as fx

from fis.config import Config
from fis import wayfind
from fis.live import LiveTracker

FIS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START = (1458.69, 9.59, -991.25)
GOAL = (1438.69, -10.22, -998.16)


def frame(px, py):
    u = [GOAL[i] - START[i] for i in range(3)]
    n = math.hypot(*u)
    u = [c / n for c in u]
    v = [u[2], 0.0, -u[0]]
    m = math.hypot(*v)
    v = [c / m for c in v]
    return tuple(START[i] + u[i] * px + v[i] * py for i in range(3))


def rows():
    w1, w2 = frame(9.907, 10.312), frame(28.539, 11.889)
    return [{"name": "Demo W1", "x": w1[0], "y": w1[1], "z": w1[2], "id64": 11, "info": 7},
            {"name": "Demo W2", "x": w2[0], "y": w2[1], "z": w2[2], "id64": 12, "info": 6},
            {"name": "Demo Goal", "x": GOAL[0], "y": GOAL[1], "z": GOAL[2], "id64": 13, "info": 40}]


class Src:
    def fetch_stars(self, center, radius):
        return [r for r in rows() if math.dist(center, (r["x"], r["y"], r["z"])) <= radius]

    def lookup_id64(self, ids):
        return [r for r in rows() if r["id64"] in ids]


class Edd:
    source = Src()


class Wayfind(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()

    def setUp(self):
        wayfind._CACHE.update(key=None, out=None)

    def live(self, n, on=True):
        # WF3: WAYFINDER works while switched on (GALAXY); the picks alone never switch it on
        return {"unrouted": n, "wayfinder": {"active": on}, "system": {"pos": list(START)},
                "target": {"name": "Demo W1", "id64": 11, "star_class": "M"}}

    def test_outside_the_region_nothing(self):
        self.assertEqual(wayfind.build(self.live(1, on=False), Edd()), {"active": False})
        self.assertEqual(wayfind.build(self.live(5, on=False), Edd()), {"active": False})   # picks: no switch

    def test_pick_rated_and_next_named(self):
        out = wayfind.build(self.live(2), Edd())
        self.assertTrue(out["active"])
        self.assertEqual(out["goal"], "Demo Goal")
        self.assertEqual(out["rating"], {"name": "Demo W1", "dist": 14.3, "in_panel": True, "approx": False,
                                         "star_class": "M", "scoop": True, "closer": 7.3, "left": 21.7,
                                         "panel": 20.0})
        self.assertEqual(out["next"], {"name": "Demo W1", "dist": 14.3, "hops": 3})

    def test_without_edd_only_the_mark(self):
        self.assertEqual(wayfind.build(self.live(3), None),
                         {"active": True, "rating": None, "next": None, "goal": None})

    def test_reach_in_the_region(self):
        self.assertEqual(wayfind.reach(self.live(2), 45.0), 20.0)
        self.assertEqual(wayfind.reach(self.live(2), 12.0), 12.0)
        self.assertEqual(wayfind.reach(self.live(1, on=False), 45.0), 45.0)
        self.assertEqual(wayfind.reach(self.live(3, on=False), 45.0), 45.0)       # WF3: off - the normal range
        with open(os.path.join(FIS, "fis", "fuelsafety.py"), encoding="utf-8") as f:
            self.assertIn("reach = wayfind.reach(live, fsm.safe_range(fs))", f.read())   # the fuel stop too

    def test_live_counts_picks_and_a_route_resets(self):
        t = LiveTracker.__new__(LiveTracker)
        t._replaying = True
        s = {"unrouted": 0}
        t._on_fsd_target(s, {"Name": "a"}, None, None)
        t._on_fsd_target(s, {"Name": "b"}, None, None)
        self.assertEqual(s["unrouted"], 2)
        t._hops = lambda route: route
        t._on_navroute(s, {"Route": [{}]}, None, None)
        self.assertEqual(s["unrouted"], 2)
        t._on_navroute(s, {"Route": [{}, {}]}, None, None)
        self.assertEqual(s["unrouted"], 0)

    def test_the_games_navroute_event_resets_too(self):
        """20.12.2026: the game's NavRoute event never carries the route (all 153 of
        December's journals: only timestamp and event; the hops are in NavRoute.json).
        The event itself says a route was plotted - the map works here. Before, the
        count of picks never went back to 0 and BRIEFING kept offering WAYFINDER."""
        t = LiveTracker.__new__(LiveTracker)
        t._replaying = True
        s = {"unrouted": 0}
        t._on_fsd_target(s, {"Name": "a"}, None, None)
        self.assertEqual(s["unrouted"], 1)
        t._on_navroute(s, {"event": "NavRoute"}, None, 1800000000.0)
        self.assertEqual(s["unrouted"], 0)
        self.assertEqual(s["route_ts"], 1800000000.0)
        read = []
        t._replaying = False
        t._read_navroute = lambda force=False: read.append(force)
        t._on_fsd_target(s, {"Name": "b"}, None, None)
        t._on_navroute(s, {"event": "NavRoute"}, None, 1800000060.0)
        self.assertEqual((s["unrouted"], read), (0, [True]))     # live: the hops from NavRoute.json

    def test_wired_into_the_briefing(self):
        with open(os.path.join(FIS, "fis", "server.py"), encoding="utf-8") as f:
            self.assertIn("edd=app.edd_stars()", f.read())
        with open(os.path.join(FIS, "web", "js", "views", "briefing.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("wayfinderRow(b.wayfinder, b.wayfinder_offer, ctx)", js)
        for key in ("{a}{c} ly closer ({l} to go)", "leads away {a}{c} ly", "class {c}, scoopable",
                    "beyond the panel's {p} ly"):
            self.assertIn('t("%s"' % key, js, key)   # worded in the FIS language, not the plugin's English


if __name__ == "__main__":
    unittest.main()
