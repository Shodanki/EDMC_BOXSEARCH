# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""COLONY CANDIDATES (Z2): score and reasons per scanned system, the 15 ly
rule against the populated systems the plugin knows, inhabited systems
left out, and the route."""

import os
import shutil
import sqlite3
import tempfile
import unittest

from fis import colony
from fis.data import Database

from tests import fixtures as fx

BODY_COLS = "sys_id64,body_id,name,kind,planet_class,terraform,landable,sig_bio,sig_geo,ring_classes,star_type"


def _db(tmp, systems, bodies):
    path = os.path.join(tmp, "db.sqlite")
    cx = sqlite3.connect(path)
    cx.executescript(fx.SCHEMA)
    for s in systems:
        cx.execute("INSERT INTO systems (name,id64,x,y,z,quality,star_class,visited,body_count,sources) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?)", s)
    for b in bodies:
        cx.execute("INSERT INTO bodies (%s) VALUES (?,?,?,?,?,?,?,?,?,?,?)" % BODY_COLS, b)
    cx.commit()
    cx.close()
    return Database(path)


def _row(**kw):
    base = {"kind": "Planet", "planet_class": "Rocky body", "terraform": "", "landable": 0, "sig_bio": 0,
            "sig_geo": 0, "ring_classes": None}
    base.update(kw)
    return base


class ColonyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-colony-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_features_of_one_body(self):
        f = colony.body_features
        self.assertEqual(f(_row(planet_class="Earthlike body", terraform="Terraformed")), ["elw"])
        self.assertEqual(f(_row(planet_class="Water world", terraform="Terraformable")), ["ww", "terra"])
        self.assertEqual(f(_row(planet_class="Ammonia world")), ["aw"])
        self.assertEqual(f(_row(planet_class="Gas giant with water based life", ring_classes="eRingClass_Icy")),
                         ["lifegg", "rings"])
        self.assertEqual(f(_row(kind="Star", planet_class=None, ring_classes="eRingClass_Metalic")), ["belts"])
        self.assertEqual(f(_row(sig_bio=2, sig_geo=1, landable=1)), ["bio", "geo", "land"])
        self.assertEqual(f(_row()), [])

    def test_score_caps_and_order(self):
        pts, reasons = colony.score({"terra": 9, "elw": 1, "land": 3, "near": 1})
        self.assertEqual([r["k"] for r in reasons], ["elw", "terra", "land", "near"])
        self.assertEqual(pts, 30 + 8 * 5 + 3 + 15)                       # terra capped at 5
        self.assertEqual(colony.score({}), (0, []))

    def test_nearest_and_rule(self):
        pop = [("Home", 0.0, 0.0, 0.0), ("Far", 100.0, 0.0, 0.0)]
        self.assertEqual(colony.nearest((10.0, 0.0, 0.0), pop), {"name": "Home", "ly": 10.0})
        self.assertIsNone(colony.nearest(None, pop))
        self.assertIsNone(colony.nearest((1.0, 1.0, 1.0), []))

    def test_build_from_database(self):
        db = _db(self.tmp, [
            ("Home", 1, 0.0, 0.0, 0.0, 40, "G", 1, 5, "journal,inhabited"),
            ("Near Gem", 2, 12.0, 0.0, 0.0, 40, "K", 1, 9, "journal"),
            ("Far Gem", 3, 80.0, 0.0, 0.0, 40, "M", 1, 4, "journal"),
            ("Empty Rock", 4, 5.0, 0.0, 0.0, 40, "L", 1, 1, "journal"),
            ("Guess Only", 5, 1.0, 0.0, 0.0, 10, "TTS", 0, 0, "estimate"),
        ], [
            (1, 1, "Home 1", "Planet", "Earthlike body", "", 1, 0, 0, None, None),   # inhabited: skipped
            (2, 0, "Near Gem A", "Star", None, None, 0, 0, 0, None, "K"),
            (2, 1, "Near Gem 1", "Planet", "Water world", "Terraformable", 0, 0, 0, None, None),
            (2, 2, "Near Gem 2", "Planet", "High metal content body", "", 1, 3, 0, None, None),
            (3, 1, "Far Gem 1", "Planet", "Earthlike body", "", 0, 0, 0, None, None),
            (4, 1, "Empty Rock 1", "Planet", "Icy body", "", 0, 0, 0, None, None),
            (5, 1, "Guess Only 1", "Planet", "Ammonia world", "", 0, 0, 0, None, None),
        ])
        out = colony.build(db)
        by = {r["name"]: r for r in out["rows"]}
        self.assertNotIn("Home", by)
        self.assertNotIn("Empty Rock", by)                                # nothing to score
        self.assertEqual((out["populated_known"], out["inhabited_skipped"]), (1, 1))
        near = by["Near Gem"]
        self.assertTrue(near["within"])
        self.assertEqual(near["near"], {"name": "Home", "ly": 12.0})
        self.assertEqual({r["k"] for r in near["reasons"]}, {"ww", "terra", "bio", "land", "bodies", "scoop", "near"})
        self.assertEqual(near["score"], 15 + 8 + 3 + 1 + 3 + 5 + 15)
        far = by["Far Gem"]
        self.assertFalse(far["within"])                                   # 80 ly: an upper bound only
        self.assertEqual(far["score"], 30 + 1 + 5)                         # ELW, 4 bodies, M star
        guess = by["Guess Only"]                                          # boxel estimate: no distance
        self.assertEqual((guess["pos_known"], guess["near"], guess["within"]), (False, None, False))
        self.assertEqual([r["name"] for r in out["rows"]][:2], ["Near Gem", "Far Gem"])

    def test_missing_database(self):
        out = colony.build(Database(os.path.join(self.tmp, "none.sqlite")))
        self.assertEqual((out["rows"], out["total"]), ([], 0))

    def test_route(self):
        from fis import server
        self.assertIn("/api/colony", server._GET_ROUTES)


class ColonyLookTest(unittest.TestCase):
    """Browser check 06.12.: the name filter was a white browser field in every theme."""

    def test_filter_field_uses_the_theme_style(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js", "views", "colony.js")
        with open(path, encoding="utf-8") as fh:
            self.assertIn('type: "search", class: "lay-pick col-q"', fh.read())


if __name__ == "__main__":
    unittest.main()
