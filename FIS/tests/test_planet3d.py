# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6 PLANET 3D: the globe's data (planet3d) and its place in the PLANET answer."""

import os
import sqlite3
import tempfile
import json
import shutil
import subprocess
import pathlib
import math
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
                   " system TEXT, accepted_ts TEXT, state TEXT, end_ts TEXT, fid TEXT, expiry TEXT)")
        cx.execute("INSERT INTO missions VALUES (1,'Mission_A','Camp One','Sys','2026-12-01T10:00:00Z','done',NULL,"
                   "NULL,NULL)")
        cx.execute("INSERT INTO missions VALUES (2,'Mission_B','Camp One','Sys','2026-12-02T10:00:00Z','open',NULL,"
                   "NULL,NULL)")
        cx.execute("INSERT INTO missions VALUES (3,'Mission_C','Camp Two','Sys','2026-12-03T10:00:00Z','failed',NULL,"
                   "NULL,NULL)")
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
        self.assertFalse(low["down"])
        self.assertTrue(planet3d.position(dict(st, flags=2, alt=0.0), 1e6)["down"])     # landed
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


WEB = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "views"
NODE_RUN = r'''
import fs from "node:fs";
const strip = (s) => s.replace(/^import [^;]*;$/gm, "").replace(/^export /gm, "");
const stubs = "const C = {}; const alpha = () => ''; const fmt = (v, d) => Number(v).toFixed(d);"
  + "const t = (s) => s; const N_ = (s) => s; const ICON = {}; const TONE = {};"
  + "const COLOURS = { icy: 'I', rocky: 'R', rockyice: 'RI', metal: 'M', other: 'O', elw: 'E', water: 'W', ammonia: 'A', gas: 'G' };";
const mode = new Function(stubs + strip(fs.readFileSync(process.argv[1], "utf8")) + "; return { autoMode, markName, missionText };")();
const g = new Function(stubs + "const LAYERS = []; const markName = () => null; const missionText = () => '';"
  + strip(fs.readFileSync(process.argv[2], "utf8")) + "; return { unit, headingDir, bodyColour, places, clusters };")();
const auto = { to_2d_below_m: 5000, to_3d_above_m: 8000 };
const at = (alt, extra) => Object.assign({ here: true, globe: { auto, me: { alt_m: alt } } }, extra || {});
console.log(JSON.stringify({
  modes: [mode.autoMode(null), mode.autoMode({ globe: { auto } }), mode.autoMode(at(20000)), mode.autoMode(at(3000)),
    mode.autoMode(at(6500), "2d"), mode.autoMode(at(6500), "3d"), mode.autoMode(at(9000), "2d"),
    mode.autoMode(at(20000, { me: { mode: "srv" } })),
    mode.autoMode({ here: true, globe: { auto, me: { alt_m: 20000, down: true } } }),
    mode.autoMode(Object.assign(at(3000), { here: false }))],
  names: [mode.markName({ kind: "material", detail: "Encoded" }), mode.markName({ kind: "material", detail: "Raw" }),
    mode.missionText("open"), mode.missionText("completed"), mode.missionText(null)],
  north: g.unit(90, 0), east: g.unit(0, 90), zero: g.unit(0, 0),
  hdgN: g.headingDir(0, 0, 0), hdgE: g.headingDir(0, 0, 90),
  colours: [g.bodyColour("Icy body"), g.bodyColour("Rocky ice body"), g.bodyColour("Metal rich body"),
    g.bodyColour("High metal content body"), g.bodyColour("", "Rock")],
  places: g.places({ marks: [{ kind: "settlement", label: "A", lat: 1, lon: 2, mission: "open" },
    { kind: "bio_log", label: "B", lat: 1, lon: 2 }, { kind: "codex", label: "no position", lat: null },
    { kind: "disembark", lat: 1, lon: 1 }], parked: { lat: 3, lon: 4, label: "SRV" } },
    new Set(["places", "vehicles", "codex"])).map((p) => p.kind),
  groups: g.clusters([{ x: 1, y: 1, kind: "touchdown" }, { x: 5, y: 5, kind: "settlement" }, { x: 8, y: 2, kind: "bio_log" },
    { x: 200, y: 200, kind: "codex" }], 22).map((c) => [c.top.kind, c.n]),
}));
'''


class TestGlobeScript(unittest.TestCase):
    """globemode.js and planet3d.js: when Auto shows 3D, and the sphere's arithmetic (the WebGL drawing is
    checked in the browser pane)."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_modes_and_sphere(self):
        r = subprocess.run(["node", "--input-type=module", "-e", NODE_RUN, str(WEB / "globemode.js"),
                            str(WEB / "planet3d.js")], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertEqual(got["modes"], ["2d", "3d", "3d", "2d", "2d", "3d", "3d", "2d", "2d", "3d"],
                         "2D below 5 km, 3D above 8 km, between the view holds; SRV and landed go 2D; away is 3D")
        self.assertEqual(got["names"], ["Data point", None, "MISSION", "mission ended", ""])
        for a, b in ((got["north"], [0, 1, 0]), (got["zero"], [1, 0, 0]), (got["east"], [0, 0, -1]),
                     (got["hdgN"], [0, 1, 0]), (got["hdgE"], [0, 0, -1])):
            for x, y in zip(a, b):
                self.assertAlmostEqual(x, y, places=9)
        self.assertEqual(got["colours"], ["I", "RI", "M", "M", "R"])
        self.assertEqual(got["places"], ["settlement", "srv"], "unpositioned, hidden and unknown kinds stay off")
        self.assertEqual(got["groups"], [["settlement", 3], ["codex", 1]], "a crowd shows its most telling mark")
        self.assertTrue(math.isfinite(sum(got["north"])))


class TestPlanetLayout(unittest.TestCase):
    """18.12.2026: the map box took 100 % of the frame and the frame's title on top, so its bottom ran out
    of the frame - the layer chips of the globe and the 2D scale sat below it, cut off."""

    def test_map_stays_in_its_frame(self):
        css = (pathlib.Path(__file__).resolve().parent.parent / "web" / "css" / "fis.css").read_text(encoding="utf-8")
        self.assertIn(".surface-view .sf-frame > .frame-in { display: flex; flex-direction: column; }", css)
        wrap = next(line for line in css.splitlines() if line.startswith(".sf-wrap {"))
        self.assertIn("flex: 1 1 auto", wrap)
        self.assertNotIn("height: 100%", wrap)


B1_RUN = r'''
import fs from "node:fs";
const strip = (s) => s.replace(/^import [^;]*;$/gm, "").replace(/^export /gm, "");
const stubs = "const C = { bg: '#000', amber: 'a', cyan: 'c', green: 'g', violet: 'v', text: 't', dim: 'd', red: 'r' };"
  + "const alpha = () => 'x'; const fmt = (v, d) => Number(v).toFixed(d);"
  + "const t = (s, o) => o ? s.replace(/\\{(\\w+)\\}/g, (_, k) => o[k]) : s;";
const drawMap = new Function(stubs + strip(fs.readFileSync(process.argv[1], "utf8")) + "; return drawMap;")();
const texts = [];
const g = new Proxy({ font: "12px monospace" }, {
  get(o, k) {
    if (k === "fillText") return (s, x, y) => texts.push({ s: String(s), x, y, size: parseInt(/(\d+)px/.exec(o.font)[1], 10) });
    if (k === "measureText") return (s) => ({ width: String(s).length * parseInt(/(\d+)px/.exec(o.font)[1], 10) * 0.6 });
    if (k in o) return o[k];
    return () => {};
  },
  set(o, k, v) { o[k] = v; return true; },
});
const data = { marks: [{ kind: "settlement", label: "Fixture Camp", x: 0, y: 100 },
  { kind: "pad", label: "Pad 5", x: 30, y: 100 }], track: [], bio: [], active: null,
  me: { heading: 0, mode: "ship" }, approach: { name: "Fixture Camp", x: 0, y: 100, state: "on" } };
drawMap(g, data, { zoom: 1, panX: 0, panY: 0 }, 800, 600);
console.log(JSON.stringify(texts));
'''


class TestB1Labels(unittest.TestCase):
    """B1 (5.6, user 18.12.): in PLANET 2D the settlement's name and "APPROACH name" printed over each other."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_approach_label_stands_alone(self):
        js = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "surfacedraw.js"
        r = subprocess.run(["node", "--input-type=module", "-e", B1_RUN, str(js)],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        texts = json.loads(r.stdout)
        words = [x["s"] for x in texts]
        self.assertIn("APPROACH Fixture Camp", words)
        self.assertNotIn("Fixture Camp", words, "the approach label already names the settlement")

        def box(x):
            return (x["x"], x["y"] - x["size"], x["x"] + len(x["s"]) * x["size"] * 0.6, x["y"])

        ap = box(next(x for x in texts if x["s"].startswith("APPROACH")))
        pad = box(next(x for x in texts if x["s"] == "Pad 5"))
        apart = pad[2] <= ap[0] or ap[2] <= pad[0] or pad[3] <= ap[1] or ap[3] <= pad[1]
        self.assertTrue(apart, "the pad's label keeps clear of the approach label: %r %r" % (pad, ap))
