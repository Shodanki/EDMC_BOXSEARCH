# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""ATLAS check of 20.12.2026: a ring hotspot the game wrote in lower case
("tritium") was a material of its own - "Tritium" missed the ring of the
system you were in; and since the game update of 07.09.2026 the planetary
mining locations (889 of 1524 signals) buried every other signal in "all"."""

import os
import sqlite3
import tempfile
import unittest

from tests import fixtures as fx


class AtlasSignalsTest(unittest.TestCase):
    def setUp(self):
        from fis.data import Database
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        path = fx.make_db(os.path.join(self.tmp.name, "db.sqlite"))
        cx = sqlite3.connect(path)
        sid = cx.execute("SELECT id64 FROM systems LIMIT 1").fetchone()[0]
        cx.execute("CREATE TABLE IF NOT EXISTS hotspots (sys_id64 INTEGER NOT NULL, body_id INTEGER NOT NULL, "
                   "body_name TEXT, material TEXT NOT NULL, label TEXT, count INTEGER NOT NULL, ring_class TEXT, "
                   "found TEXT, PRIMARY KEY (sys_id64, body_id, material))")
        cx.execute("CREATE TABLE IF NOT EXISTS signals (sys_id64 INTEGER NOT NULL, body_id INTEGER NOT NULL, "
                   "body_name TEXT, kind TEXT NOT NULL, label TEXT, count INTEGER, found TEXT, "
                   "PRIMARY KEY (sys_id64, body_id, kind))")
        cx.execute("DELETE FROM hotspots")
        cx.execute("DELETE FROM signals")
        cx.executemany("INSERT INTO hotspots(sys_id64,body_id,body_name,material,label,count,ring_class,found) "
                       "VALUES (?,?,?,?,?,?,?,?)",
                       [(sid, 9, "R 2 B Ring", "tritium", "tritium", 2, "Icy", "2026-12-20"),
                        (sid, 8, "R 2 A Ring", "Tritium", "Tritium", 1, "Icy", "2026-12-01"),
                        (sid, 8, "R 2 A Ring", "Platinum", "Platinum", 1, "Icy", "2026-12-01")])
        cx.executemany("INSERT INTO signals(sys_id64,body_id,body_name,kind,label,count,found) VALUES (?,?,?,?,?,?,?)",
                       [(sid, 1, "R 1", "mining_location", "Planetary Mining Location", 15, "2026-12-20"),
                        (sid, 2, "R 3", "mining_location", "Planetary Mining Location", 9, "2026-12-20"),
                        (sid, 1, "R 1", "biological", "Biological", 2, "2026-12-20"),
                        (sid, 3, "R 4", "geological", "Geological", 4, "2026-12-20")])
        cx.commit()
        cx.close()
        self.db = Database(path)

    def tearDown(self):
        self.db = None
        self.tmp.cleanup()

    def test_a_material_whatever_its_case(self):
        rows = self.db.atlas_rings("Tritium")
        self.assertEqual(sorted(r["body_name"] for r in rows), ["R 2 A Ring", "R 2 B Ring"])
        kinds = {r["key"]: r["n"] for r in self.db.atlas_kinds("rings")}
        self.assertEqual(kinds, {"Tritium": 2, "Platinum": 1})

    def test_mining_locations_stay_out_of_all(self):
        every = {r["kind"] for r in self.db.atlas_signals()}
        self.assertEqual(every, {"biological", "geological"})
        self.assertEqual(len(self.db.atlas_signals("mining_location")), 2)      # picked on their own
        kinds = {r["key"] for r in self.db.atlas_kinds("signals")}
        self.assertIn("mining_location", kinds)
        from fis.model import build_atlas_kinds
        keys = [k["key"] for k in build_atlas_kinds(self.db, "signals")]
        self.assertEqual(keys[-1], "mining_location")       # most rows, yet last in the picker


if __name__ == "__main__":
    unittest.main()
