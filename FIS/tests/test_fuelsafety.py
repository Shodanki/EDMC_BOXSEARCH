# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""SG2 (5.2.0): fuel safety in the FIS - NEXT HOP puts the fuel stop first at
2 jumps or fewer, names the nearest scoop star at 5 or fewer, and says
nothing while the tank is fine."""

import os
import sqlite3
import tempfile
import unittest

from fis import nexthop
from fis.config import Config
from fis.data import Database
from fis.fuelsafety import fuel_safety
from tests import fixtures as fx


def _live(level, pos=(100.0, -20.0, 120.0)):
    """50 ly range, 32 t tank, 5 t per full jump (prior power from 5 equal jumps)."""
    return {"system": {"name": "Open Space", "id64": 2000009, "pos": list(pos)},
            "ship": {"max_jump": 50.0, "fuel_capacity": 32.0},
            "fuel": {"main": level}, "jumps": [[50.0, 5.0]] * 5}


class FuelSafetyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        cls.tmp = tempfile.mkdtemp(prefix="fis-fuel-")
        path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cx = sqlite3.connect(path)
        cx.executemany("INSERT INTO systems (name,id64,x,y,z,quality,star_class,visited,sources) VALUES "
                       "(?,?,?,?,?,?,?,?,?)",
                       [("Brown Dwarf Near", 2000001, 100.0, -20.0, 60.0, 30, "T", 0, "journal"),
                        ("Kay Station", 2000002, 100.0, -20.0, 85.0, 30, "K", 1, "journal"),
                        ("Gee Far", 2000003, 100.0, -20.0, 400.0, 30, "G", 0, "journal")])
        cx.commit()
        cx.close()
        cls.db = Database(path)

    def test_fine_tank_says_nothing(self):
        fs = fuel_safety(self.db, _live(32.0))
        self.assertIsNone(fs["level"])
        self.assertEqual(fs["jumps_left"], 6)
        out = nexthop.build_nexthop(self.db, _live(32.0))
        self.assertNotIn("fuel_stop", out)
        self.assertNotIn("fuel", out)

    def test_low_names_the_nearest_scoop_star(self):
        fs = fuel_safety(self.db, _live(22.0))
        self.assertEqual((fs["level"], fs["jumps_left"], fs["reach_ly"]), ("low", 4, 200.0))
        self.assertEqual(fs["near"]["name"], "Kay Station")           # the T dwarf is nearer, not scoopable
        self.assertEqual(fs["near"]["dist"], 35.0)
        self.assertIsNone(fs["stop"])
        out = nexthop.build_nexthop(self.db, _live(22.0))
        self.assertEqual(out["fuel"]["near"]["name"], "Kay Station")
        self.assertNotIn("fuel_stop", out)

    def test_critical_puts_the_fuel_stop_first(self):
        out = nexthop.build_nexthop(self.db, _live(9.0))
        self.assertEqual(out["fuel_stop"]["name"], "Kay Station")
        self.assertIn("1 full-range jump left", out["fuel_stop"]["reason"])
        self.assertEqual(out["fuel"]["level"], "critical")

    def test_out_of_reach_gives_the_learnt_share(self):
        fs = fuel_safety(self.db, _live(1.0))           # less than one full jump: ~28 ly
        self.assertIsNone(fs["near"])
        self.assertIsNone(fs["stop"])
        self.assertLess(fs["reach_ly"], 30.0)
        self.assertIsNotNone(fs["est"])                 # learnt from the arrival stars we know
        self.assertGreater(fs["est"]["n"], 0)


if __name__ == "__main__":
    unittest.main()
