# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""SG1 (5.2.0): ONE-WAY? in the FIS BRIEFING and GALAXY - a single jump
beyond the normal range, the known systems around the target, the jumponium
from the journal and the carriers the journal saw."""

import os
import sqlite3
import tempfile
import unittest

from fis.config import Config
from fis.data import Database
from fis.deadendview import build
from tests import fixtures as fx

MATS = {"timestamp": "2026-12-01T09:00:00Z", "event": "Materials",
        "Raw": [{"Name": "carbon", "Count": 4}, {"Name": "vanadium", "Count": 2}, {"Name": "germanium", "Count": 2}]}


def _live(target, pos=(0.0, 0.0, 0.0), jump=50.0, remaining=1, star="K"):
    return {"system": {"name": "Start", "pos": list(pos)}, "ship": {"max_jump": jump},
            "target": {"name": target, "star_class": star, "remaining_jumps": remaining}}


class DeadEndTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        cls.tmp = tempfile.mkdtemp(prefix="fis-dead-")
        path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cx = sqlite3.connect(path)
        cx.executemany("INSERT INTO systems (name,id64,x,y,z,quality,star_class,visited,sources) VALUES "
                       "(?,?,?,?,?,?,?,?,?)",
                       [("Lonely", 3000001, 5000.0, 0.0, 120.0, 30, "K", 0, "journal"),
                        ("Lonely Far", 3000002, 5000.0, 0.0, 250.0, 30, "M", 0, "journal"),
                        ("Busy", 3000003, 5000.0, 2000.0, 60.0, 30, "K", 0, "journal"),
                        ("Busy Near", 3000004, 5000.0, 2000.0, 90.0, 30, "M", 0, "journal"),
                        ("Short", 3000005, 5000.0, 0.0, 40.0, 30, "K", 0, "journal")])
        cx.commit()
        cx.close()
        cls.db = Database(path)

    def test_one_way_with_reasons(self):
        v = build(self.db, _live("Lonely", pos=(5000.0, 0.0, 0.0)), [])
        self.assertTrue(v["boosted"])
        self.assertIs(v["one_way"], True)
        self.assertEqual(v["level"], "alert")
        self.assertEqual(v["dist"], 120.0)
        self.assertIn("no known system in range", v["missing"])
        self.assertIn("jumponium not known yet", v["missing"])      # no Materials event in the journal

    def test_jumponium_and_carrier_from_the_journal(self):
        carrier = {"timestamp": "2026-12-01T08:00:00Z", "event": "FSDJump", "StarSystem": "Carrier Place",
                   "SystemAddress": 77, "StarPos": [5000.0, 0.0, 400.0]}
        dock = {"timestamp": "2026-12-01T08:01:00Z", "event": "Docked", "StationType": "FleetCarrier",
                "StationName": "X9X-9XX", "MarketID": 3700000001, "StarSystem": "Carrier Place", "SystemAddress": 77}
        v = build(self.db, _live("Lonely", pos=(5000.0, 0.0, 0.0)), [MATS, carrier, dock])
        self.assertIn("jumponium basic too weak (needs +140 %)", v["missing"])
        self.assertEqual(v["carrier_ly"], 280.0)
        self.assertEqual(v["level"], "warn")                        # a carrier can fetch you

    def test_way_back_known(self):
        v = build(self.db, _live("Busy", pos=(5000.0, 2000.0, -40.0)), [])
        self.assertTrue(v["boosted"])
        self.assertIs(v["one_way"], False)
        self.assertEqual(v["ok"], ["1 known system in range"])

    def test_no_verdict_for_a_normal_jump_or_a_route(self):
        v = build(self.db, _live("Short", pos=(5000.0, 0.0, 0.0)), [])
        self.assertFalse(v["boosted"])
        self.assertIsNone(build(self.db, _live("Lonely", pos=(5000.0, 0.0, 0.0), remaining=3), []))
        self.assertIsNone(build(self.db, _live("Lonely", jump=0), []))


if __name__ == "__main__":
    unittest.main()
