# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6 PLANET 3D: the globe's data (planet3d) and its place in the PLANET answer."""

import os
import sqlite3
import tempfile
import unittest

from tests import fixtures as fx

from fis import planet3d
from fis.config import Config
from fis.data import Database


def _db(path, missions=True):
    cx = sqlite3.connect(path)
    cx.executescript("""
    CREATE TABLE systems (name TEXT, id64 INTEGER, x REAL, y REAL, z REAL, quality INTEGER,
        source TEXT, sources TEXT, star_class TEXT, visited INTEGER, visited_ts TEXT,
        body_count INTEGER, nonbody_count INTEGER, fss_complete INTEGER, first_seen TEXT, updated TEXT);
    CREATE TABLE bodies (sys_id64 INTEGER, body_id INTEGER, name TEXT, kind TEXT, planet_class TEXT,
        landable INTEGER, parent_id INTEGER, radius REAL, gravity REAL, star_type TEXT,
        composition TEXT, atmo_type TEXT, tidal_lock INTEGER, rings_json TEXT);
    CREATE TABLE surface_track (sys_id64 INTEGER, body_name TEXT, ts REAL, lat REAL, lon REAL,
        alt REAL, heading REAL, mode TEXT);
    CREATE TABLE surface_marks (ts TEXT, sys_id64 INTEGER, body_name TEXT, kind TEXT, label TEXT,
        detail TEXT, lat REAL, lon REAL);
    """)
    if missions:
        cx.execute("CREATE TABLE missions (mission_id INTEGER PRIMARY KEY, name TEXT, settlement TEXT,"
                   " system TEXT, accepted_ts TEXT, state TEXT, end_ts TEXT)")
        cx.execute("INSERT INTO missions VALUES (1,'Mission_A','Camp One','Sys','2026-12-01T10:00:00Z','done',NULL)")
        cx.execute("INSERT INTO missions VALUES (2,'Mission_B','Camp One','Sys','2026-12-02T10:00:00Z','open',NULL)")
        cx.execute("INSERT INTO missions VALUES (3,'Mission_C','Camp Two','Sys','2026-12-03T10:00:00Z','failed',NULL)")
    cx.execute("INSERT INTO systems(name,id64,quality,visited) VALUES ('Sys',1,40,1)")
    cx.execute("INSERT INTO bodies VALUES (1,1,'Sys A','Star',NULL,0,NULL,700000000,NULL,'K',NULL,NULL,0,NULL)")
    cx.execute("INSERT INTO bodies VALUES (1,2,'Sys 1','Planet','Icy body',0,1,6000000,9.0,NULL,NULL,'Nitrogen',0,"
               "'[{\"name\":\"Sys 1 A Ring\",\"cls\":\"Icy\",\"inner\":9000000,\"outer\":12000000}]')")
    cx.execute("INSERT INTO bodies VALUES (1,3,'Sys 1 a','Planet','Rocky body',1,2,1000000,2.0,NULL,"
               "'{\"Ice\":0.1,\"Rock\":0.7,\"Metal\":0.2}','None',1,NULL)")
    # nine more landable bodies: radii 500 .. 4500 km, so 1000 km is larger than 1 of 9 others
    for i, r in enumerate((500, 1500, 2000, 2500, 3000, 3500, 4000, 4500, 5000)):
        cx.execute("INSERT INTO bodies(sys_id64,body_id,name,kind,landable,radius) VALUES (2,?,?,'Planet',1,?)",
                   (i, "X %d" % i, r * 1000.0))
    cx.execute("INSERT INTO surface_marks VALUES ('2026-12-14T19:59:00Z',1,'Sys 1 a','settlement',"
               "'Camp One',NULL,10.0,20.0)")
    cx.execute("INSERT INTO surface_marks VALUES ('2026-12-14T20:10:00Z',1,'Sys 1 a','material',"
               "'Unidentified Scan Archives','Encoded',10.01,20.02)")
    cx.execute("INSERT INTO surface_marks VALUES ('2026-12-14T20:20:00Z',1,'Sys 1 a','bio_sample',"
               "'Bacterium Cerbrus','Bacterium',NULL,NULL)")
    cx.commit()
    cx.close()


class Planet3DTest(unittest.TestCase):
    def setUp(self):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        from fis import model
        self.model = model
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "s.sqlite")
        _db(self.path)
        self.db = Database(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def _row(self, name):
        return self.db.body_by_name(1, name)

    def test_size_rank_among_own_landable_bodies(self):
        rank = planet3d.size_rank(self.db, 1000000.0)
        self.assertEqual(rank["n"], 10)                # the moon itself + nine others
        self.assertEqual(rank["pct"], 10)              # only the 500 km body is smaller
        self.assertEqual(rank["tier"], 0)              # very small
        self.assertEqual(planet3d.size_rank(self.db, 4800000.0)["tier"], 4)
        self.assertIsNone(planet3d.size_rank(self.db, None))

    def test_size_rank_needs_enough_bodies(self):
        cx = sqlite3.connect(self.path)
        cx.execute("DELETE FROM bodies WHERE sys_id64=2")
        cx.commit()
        cx.close()
        self.assertIsNone(planet3d.size_rank(Database(self.path), 1000000.0))

    def test_parent_moon_planet_barycentre(self):
        moon = planet3d.parent_of(self.db, 1, self._row("Sys 1 a"))
        self.assertEqual(moon, {"kind": "planet", "name": "Sys 1", "radius_m": 6000000})
        planet = planet3d.parent_of(self.db, 1, self._row("Sys 1"))
        self.assertEqual((planet["kind"], planet["star_type"]), ("star", "K"))
        self.assertIsNone(planet3d.parent_of(self.db, 1, self._row("Sys A")))

    def test_altitude_reference_flag_29(self):
        st = {"lat": 1.0, "lon": 2.0, "alt": 12000.0, "heading": 90, "flags": 1 << 29}
        p = planet3d.position(st, 1000000.0)
        self.assertTrue(p["exact"])
        self.assertEqual(p["alt_from"], "mean")
        self.assertEqual(p["centre_m"], 1012000.0)
        self.assertAlmostEqual(p["horizon_m"], (2 * 1e6 * 12000 + 12000 ** 2) ** 0.5, delta=1)
        low = planet3d.position(dict(st, flags=0, alt=300.0), 1000000.0)
        self.assertFalse(low["exact"])
        self.assertEqual(low["alt_from"], "ground")
        self.assertIsNone(planet3d.position({"lat": None, "lon": 2.0}, 1e6))
        below = planet3d.position(dict(st, alt=-500.0), 1000000.0)     # deep ground under the mean radius
        self.assertEqual(below["centre_m"], 999500.0)
        self.assertNotIn("horizon_m", below)

    def test_look_and_rings(self):
        moon = planet3d.look(self._row("Sys 1 a"))
        self.assertEqual(moon, {"cls": "Rocky body", "main": "Rock", "atmo": None, "locked": True})
        self.assertEqual(planet3d.look(self._row("Sys 1"))["atmo"], "Nitrogen")
        self.assertEqual(planet3d.rings(self._row("Sys 1")),
                         [{"cls": "Icy", "inner_m": 9000000.0, "outer_m": 12000000.0}])
        self.assertEqual(planet3d.rings(self._row("Sys 1 a")), [])

    def test_missions_open_wins(self):
        self.assertEqual(planet3d.missions_at(self.db, ["Camp One", "Camp Two", "Camp Three"]),
                         {"Camp One": "open", "Camp Two": "failed"})
        self.assertEqual(planet3d.missions_at(self.db, []), {})

    def test_missions_older_plugin_database(self):
        path = os.path.join(self.tmp.name, "old.sqlite")
        _db(path, missions=False)
        self.assertEqual(planet3d.missions_at(Database(path), ["Camp One"]), {})

    def test_globe_in_planet_answer_with_lat_lon(self):
        live = {"system": {"id64": 1}, "status": {"body_name": "Sys 1 a", "lat": 10.02, "lon": 20.0,
                "radius": 1000000.0, "heading": 45, "alt": 9000.0, "flags": 1 << 29, "flags2": 0}}
        s = self.model.build_surface(self.db, live)
        g = s["globe"]
        self.assertEqual(g["radius_m"], 1000000)
        self.assertEqual(g["parent"]["kind"], "planet")
        self.assertEqual(g["rank"]["tier"], 0)
        self.assertAlmostEqual(g["gravity_g"], 2.0 / 9.80665, places=3)
        self.assertEqual(g["me"]["alt_m"], 9000.0)
        self.assertTrue(g["me"]["exact"])
        self.assertEqual(g["auto"], {"to_2d_below_m": 5000.0, "to_3d_above_m": 8000.0})
        camp = [m for m in s["marks"] if m["kind"] == "settlement"][0]
        self.assertEqual((camp["lat"], camp["lon"], camp["mission"]), (10.0, 20.0, "open"))
        data = [m for m in s["marks"] if m["kind"] == "material"][0]
        self.assertEqual((data["detail"], data["lat"]), ("Encoded", 10.01))
        bio = [m for m in s["marks"] if m["kind"] == "bio_sample"][0]
        self.assertNotIn("lat", bio)                  # no position: listed, not placed

    def test_globe_away_from_the_body(self):
        s = self.model.build_surface(self.db, {"system": {"id64": 1}, "status": {}}, 1, "Sys 1 a")
        self.assertFalse(s["here"])
        self.assertIsNone(s["globe"]["me"])
        self.assertEqual(s["globe"]["compare"]["moon_x"], round(1e6 / planet3d.MOON_R_M, 3))

    def test_no_radius_no_globe(self):
        self.assertIsNone(planet3d.globe(self.db, 1, None, None, {}, False))


if __name__ == "__main__":
    unittest.main()
