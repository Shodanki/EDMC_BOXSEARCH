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

    def test_no_scoop_fitted(self):
        """NS1 (10.12.2026): a Panther Mk II without a fuel scoop is never
        sent to a scoop star - not in NEXT HOP, the checklist, the flight plan
        check or the task flow; it is told to dock."""
        from fis import emergency, flowdisplay, flowfacts, model
        lo = {"event": "Loadout", "Ship": "panthermkii", "Modules": [
            {"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size7_class5"}]}
        live = dict(_live(9.0), loadout=lo)
        self.assertIs(model._fuel_state(live).scoop, False)
        fs = fuel_safety(self.db, live)
        self.assertIs(fs["scoop"], False)
        self.assertIsNone(fs["near"])
        self.assertIsNone(fs["stop"])
        self.assertEqual(fs["level"], "critical")
        out = nexthop.build_nexthop(self.db, live)
        self.assertNotIn("fuel_stop", out)
        self.assertIs(out["fuel"]["scoop"], False)
        chk = emergency._fuel_checks(fs)["scoop"]
        self.assertEqual((chk["state"], chk["text"]), ("bad", emergency.NO_SCOOP))
        pj = flowfacts.prejump({"name": "Next", "remaining": 2, "star_class": "G"},
                               {"jumps_left": 1, "capacity": 32.0, "pct": 30.0, "scoop": False}, [], None,
                               lambda c: True)
        self.assertIs(pj["scoop"]["fitted"], False)
        self.assertEqual(flowdisplay.page_fuel({"fuel": {"jumps_left": 1, "scoop": False}})["fuel"]["scoop"], False)
        # with the scoop fitted, everything as before
        lo2 = dict(lo, Modules=lo["Modules"] + [{"Slot": "Slot01_Size5", "Item": "int_fuelscoop_size5_class5"}])
        fs2 = fuel_safety(self.db, dict(_live(9.0), loadout=lo2))
        self.assertIs(fs2["scoop"], True)
        self.assertEqual(fs2["near"]["name"], "Kay Station")

    def test_no_scoop_texts_in_both_languages(self):
        """NS1: the new texts are in the German dictionary and the views."""
        web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js")
        with open(os.path.join(web, "i18n.js"), encoding="utf-8") as fh:
            de = fh.read()
        views = ""
        for v in ("briefing.js", "display.js", "galaxy.js", "ship.js"):
            with open(os.path.join(web, "views", v), encoding="utf-8") as fh:
                views += fh.read()
        for key in ("Fuel runs out at jump {n} – no fuel scoop: refuel at a station or carrier before",
                    "Fuel runs low at jump {n} – no fuel scoop: refuel at a station or carrier before",
                    "FUEL CRITICAL - no fuel scoop: dock now",
                    "Fuel low - no fuel scoop: refuel at a station or carrier",
                    "No fuel scoop: refuel at a station or carrier",
                    "no fuel scoop fitted - refuel at a station or carrier"):
            self.assertIn('"%s":' % key, de, key)
            self.assertIn('"%s"' % key, views, key)


if __name__ == "__main__":
    unittest.main()
