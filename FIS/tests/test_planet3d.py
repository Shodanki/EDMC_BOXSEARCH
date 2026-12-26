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
        self.assertEqual(moon, {"cls": "Rocky body", "main": "Rock", "atmo": None, "locked": True,
                                "key": "rocky", "temp_k": None, "pressure_pa": None,
                                "comp": {"Ice": 0.1, "Rock": 0.7, "Metal": 0.2}})
        self.assertEqual(planet3d.look(self._row("Sys 1"))["atmo"], "Nitrogen")
        self.assertEqual(planet3d.rings(self._row("Sys 1")),
                         [{"name": "A Ring", "cls": "Icy", "inner_m": 9000000.0, "outer_m": 12000000.0, "mass_mt": None,
                           "hotspots": []}])

        class Hot:                                   # P1: the ring's hotspots from the hotspots table
            @staticmethod
            def hotspots_of(id64):
                return [{"body_name": "SYS 1 A Ring", "material": "Tritium", "label": None, "count": 1},
                        {"body_name": "Sys 1 A Ring", "material": "Platinum", "label": "Platinum", "count": 3},
                        {"body_name": "Sys 2 A Ring", "material": "Painite", "label": None, "count": 1}]
        self.assertEqual(planet3d.rings(self._row("Sys 1"), Hot, 1)[0]["hotspots"],
                         [{"material": "Platinum", "count": 3}, {"material": "Tritium", "count": 1}])
        self.assertEqual(planet3d.rings(self._row("Sys 1 a")), [])

    def test_signals(self):
        """P2: the body's signals - bio and geo counts, the genera, the rest as SYSTEM shows them."""
        rows = [{"kind": "biological", "label": None, "count": 3}, {"kind": "geological", "label": None, "count": 2},
                {"kind": "genus:Stratum", "label": "Stratum", "count": 1},
                {"kind": "genus:Bacterium", "label": None, "count": 1},
                {"kind": "mining_location", "label": None, "count": 1}]

        class Sig:
            asked = None

            @classmethod
            def signals_of(cls, id64, body_id):
                cls.asked = (id64, body_id)
                return rows
        got = planet3d.signals(Sig, 1, self._row("Sys 1 a"))
        self.assertEqual(Sig.asked, (1, 3))
        self.assertEqual((got["bio"], got["geo"], got["genera"]), (3, 2, ["Bacterium", "Stratum"]))
        self.assertEqual([o["label"] for o in got["other"]], ["Planetary Mining Location"])
        rows[:] = []
        self.assertIsNone(planet3d.signals(Sig, 1, self._row("Sys 1 a")), "nothing found: no card")
        self.assertIsNone(planet3d.signals(None, 1, self._row("Sys 1 a")))

    def test_colour_keys(self):
        """19.12.2026: gas giants by Sudarsky class, metal rich apart from high metal content - and a
        gas giant with water or ammonia based life is a gas giant, not a water or ammonia world."""
        from fis.model import colour_key

        def key(cls):
            return colour_key({"kind": "Planet", "planet_class": cls, "star_type": None})
        self.assertEqual([key(c) for c in (
            "Sudarsky class I gas giant", "Sudarsky class II gas giant", "Sudarsky class III gas giant",
            "Sudarsky class IV gas giant", "Sudarsky class V gas giant", "Gas giant with water based life",
            "Gas giant with ammonia based life", "Helium rich gas giant", "Helium gas giant", "Water giant")],
            ["gas-1", "gas-2", "gas-3", "gas-4", "gas-5", "gas-water", "gas-ammonia", "gas-helium",
             "gas-helium", "watergiant"])
        self.assertEqual([key(c) for c in ("Metal rich body", "High metal content body", "Rocky body",
                                           "Rocky ice body", "Icy body", "Water world", "Ammonia world",
                                           "Earthlike body", None)],
                         ["metalrich", "metal", "rocky", "rockyice", "icy", "water", "ammonia", "elw", "other"])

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


class TestHiddenViewsDrawNothing(unittest.TestCase):
    def test_system_3d_not_drawn_while_hidden(self):
        """Review 5.6: the SYSTEM 3D loop drew and updated its controls while another page was shown
        (found with the PLANET globe open); now only a shown container draws, and it stays dirty until then."""
        web = pathlib.Path(__file__).resolve().parents[1] / "web" / "js" / "views"
        js = (web / "render3d.js").read_text(encoding="utf-8")
        loop = js[js.index("function loop(t)"):js.index("requestAnimationFrame(loop);\n  }")]
        self.assertIn("container.getClientRects().length > 0", loop)
        self.assertRegex(loop, r"if \(dirty && shown\)")
        self.assertRegex(loop, r"if \(controls && shown\) controls\.update\(\)")
        self.assertNotIn(".offsetParent", loop, "a fixed MFD box has no offsetParent and would never draw")


if __name__ == "__main__":
    unittest.main()


WEB = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "views"
NODE_RUN = r'''
import fs from "node:fs";
const strip = (s) => s.replace(/^import [^;]*;$/gm, "").replace(/^export /gm, "");
const stubs = "const C = {}; const alpha = () => ''; const fmt = (v, d) => Number(v).toFixed(d);"
  + "const t = (s) => s; const N_ = (s) => s; const ICON = {}; const TONE = {};"
  + "const COLOURS = { icy: 'I', rocky: 'R', rockyice: 'RI', metal: 'M', metalrich: 'MR', other: 'O', elw: 'E',"
  + " water: 'W', ammonia: 'A', gas: 'G', 'gas-water': 'GW' };";
const mode = new Function(stubs + strip(fs.readFileSync(process.argv[1], "utf8")) + "; return { autoMode, markName, missionText };")();
const g = new Function(stubs + "const LAYERS = []; const markName = () => null; const missionText = () => '';"
  + strip(fs.readFileSync(process.argv[2], "utf8"))
  + "; return { unit, headingDir, bodyColour, places, clusters, veilColour, heat, ringLabel };")();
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
    g.bodyColour("High metal content body"), g.bodyColour("", "Rock"), g.bodyColour("Metal rich body", "Metal", "metalrich"),
    g.bodyColour("Gas giant with water based life", null, "gas-water"), g.bodyColour("Rocky body", "Rock", "nonsense")],
  veils: [g.veilColour("Methane"), g.veilColour("NeonRich"), g.veilColour("CarbonDioxideRich"), g.veilColour("SulphurDioxide"),
    g.veilColour("AmmoniaOxygen"), g.veilColour("SilicateVapour"), g.veilColour("WaterRich"), g.veilColour("EarthLike"),
    g.veilColour("Oxygen"), g.veilColour("Nitrogen"), g.veilColour("Krypton"), g.veilColour(null)],
  heat: [g.heat(170, "rocky"), g.heat(600, "metal"), g.heat(1500, "metal"), g.heat(9000, "metal"), g.heat(1000, "gas-4"),
    g.heat(null, "rocky")],
  places: g.places({ marks: [{ kind: "settlement", label: "A", lat: 1, lon: 2, mission: "open" },
    { kind: "bio_log", label: "B", lat: 1, lon: 2 }, { kind: "codex", label: "no position", lat: null },
    { kind: "disembark", lat: 1, lon: 1 }], parked: { lat: 3, lon: 4, label: "SRV" } },
    new Set(["places", "vehicles", "codex"])).map((p) => p.kind),
  groups: g.clusters([{ x: 1, y: 1, kind: "touchdown" }, { x: 5, y: 5, kind: "settlement" }, { x: 8, y: 2, kind: "bio_log" },
    { x: 200, y: 200, kind: "codex" }], 22).map((c) => [c.top.kind, c.n]),
  rings: [g.ringLabel({ name: "A Ring", cls: "eRingClass_MetalRich", hotspots: [{ material: "Painite", count: 2 },
    { material: "Monazite", count: 1 }] }), g.ringLabel({ name: "B Ring", cls: "Icy", hotspots: [] }), g.ringLabel({})],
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
        self.assertEqual(got["rings"], ["A Ring · metal-rich · ◆ Painite ×2, Monazite", "B Ring · icy", "Ring"],
                         "P1: each ring with its class and its hotspots")
        for a, b in ((got["north"], [0, 1, 0]), (got["zero"], [1, 0, 0]), (got["east"], [0, 0, -1]),
                     (got["hdgN"], [0, 1, 0]), (got["hdgE"], [0, 0, -1])):
            for x, y in zip(a, b):
                self.assertAlmostEqual(x, y, places=9)
        self.assertEqual(got["colours"], ["I", "RI", "M", "M", "R", "MR", "GW", "R"],
                         "the server's colour key wins; an unknown one falls back to the class")
        self.assertEqual(got["veils"], ["#5FD4D0", "#C9B8FF", "#E8D2A6", "#E8D44A", "#B9C46A", "#FF8A3D", "#D8EEFF",
                                        "#6FB2FF", "#6FB2FF", "#9DB8FF", "#4FA3FF", None],
                         "the atmosphere's rim takes the colour of its gas")
        self.assertEqual(got["heat"], [0, 0, 0.375, 0.45, 0, 0], "solid bodies redden above 600 K, at most 45 %; gas giants never")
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


# ---------------------------------------------------------------- review 19.12.2026 (I-1..I-3, M-1..M-4)
# planet3d.js runs in node against a small stand-in for Three.js and OrbitControls: real vector arithmetic,
# frames pumped by hand, a projection that keeps x and y (so a place at lat 0, lon 0 seen from +x lands
# at the right edge, half way down: 100, 50 on a 100 x 100 box).
GLOBE_RUN = r'''
import fs from "node:fs";
const strip = (s) => s.replace(/^import [^;]*;$/gm, "").replace(/^export /gm, "");
const SRC = strip(fs.readFileSync(process.argv[1], "utf8"));
class V {
  constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
  set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
  copy(v) { return this.set(v.x, v.y, v.z); }
  clone() { return new V(this.x, this.y, this.z); }
  length() { return Math.hypot(this.x, this.y, this.z); }
  multiplyScalar(s) { return this.set(this.x * s, this.y * s, this.z * s); }
  normalize() { return this.multiplyScalar(1 / (this.length() || 1)); }
  setLength(l) { return this.normalize().multiplyScalar(l); }
  dot(v) { return this.x * v.x + this.y * v.y + this.z * v.z; }
  lerp(v, a) { return this.set(this.x + (v.x - this.x) * a, this.y + (v.y - this.y) * a, this.z + (v.z - this.z) * a); }
  angleTo(v) { const d = this.length() * v.length(); return d ? Math.acos(Math.max(-1, Math.min(1, this.dot(v) / d))) : 0; }
  toArray() { return [this.x, this.y, this.z]; }
  getComponent(i) { return [this.x, this.y, this.z][i]; }
  project() { this.z = 0; return this; }
}
class Obj {
  constructor(geometry, material) { this.geometry = geometry; this.material = material; this.position = new V(); this.rotation = {}; this.children = []; }
  add(...o) { this.children.push(...o); }
  remove(o) { this.children = this.children.filter((c) => c !== o); }
  traverse(f) { f(this); }
}
class Res { dispose() {} setAttribute() {} setFromPoints() { return this; } }
const ctx = new Proxy({}, { get(o, k) { if (k === "measureText") return () => ({ width: 10 }); return k in o ? o[k] : () => {}; },
  set(o, k, v) { o[k] = v; return true; } });
function elem() {
  return { ls: {}, style: {}, className: "", clientWidth: 100, clientHeight: 100, offsetParent: {},
    addEventListener(n, f) { (this.ls[n] = this.ls[n] || []).push(f); }, fire(n, e) { for (const f of this.ls[n] || []) f(e); },
    getBoundingClientRect() { return { left: 0, top: 0 }; }, getContext() { return ctx; }, append() {}, remove() {} };
}
function fresh() {
  const w = { queue: [], clock: 0, renders: 0, ctl: null, canvas: null, box: elem() };
  class OrbitControls {
    constructor(cam) { w.ctl = this; w.cam = cam; this.ls = {}; }
    addEventListener(n, f) { (this.ls[n] = this.ls[n] || []).push(f); }
    fire(n) { for (const f of this.ls[n] || []) f(); }
    update() { return false; }
  }
  const THREE = { Vector2: V, Vector3: V, LineSegments: Obj, Float32BufferAttribute: Res, Scene: Obj, Group: Obj, Mesh: Obj, Line: Obj, AmbientLight: Obj, DirectionalLight: Obj,
    PerspectiveCamera: class extends Obj { updateProjectionMatrix() {} },
    WebGLRenderer: class { constructor() { this.domElement = elem(); w.canvas = this.domElement; } setPixelRatio() {} setSize() {}
      render() { w.renders += 1; } dispose() {} forceContextLoss() {} },
    BufferGeometry: Res, SphereGeometry: Res, RingGeometry: Res, LineBasicMaterial: Res, MeshLambertMaterial: Res,
    MeshBasicMaterial: Res, ShaderMaterial: Res, AdditiveBlending: 2,
    Color: class { lerp() { return this; } multiplyScalar() { return this; } }, BackSide: 1, DoubleSide: 2 };
  const env = { THREE, OrbitControls, C: {}, alpha: () => "", fmt: (v, d) => Number(v).toFixed(d), t: (s) => s, N_: (s) => s,
    LAYERS: [["places", "P"], ["vehicles", "V"]], markName: () => null, missionText: () => "", ICON: {}, TONE: {}, COLOURS: {},
    RING_COLOURS: {}, ringClass: () => "",
    document: { hidden: false, createElement: elem, addEventListener() {}, removeEventListener() {} },
    window: { devicePixelRatio: 1 }, matchMedia: () => ({ matches: false }), performance: { now: () => w.clock },
    requestAnimationFrame: (f) => { w.queue.push(f); return w.queue.length; }, cancelAnimationFrame: () => {},
    ResizeObserver: class { observe() {} disconnect() {} } };
  const names = Object.keys(env);
  const mod = new Function(...names, SRC + "; return { createGlobe };")(...names.map((n) => env[n]));
  w.api = mod.createGlobe(w.box);
  w.pump = (n = 50) => {
    for (let i = 0; i < n && w.queue.length; i++) { const q = w.queue; w.queue = []; w.clock += 400; for (const f of q) f(w.clock); }
    return w.queue.length;
  };
  w.dist = () => w.cam.position.length();
  return w;
}
const body = () => ({ id64: 1, body: "B 1", marks: [{ kind: "settlement", label: "A", lat: 0, lon: 0 },
  { kind: "settlement", label: "B", lat: 0, lon: 0 }], globe: { radius_m: 1e6, look: { cls: "Rocky body" }, rings: [],
  me: { lat: 0, lon: 0, alt_m: 1000, centre_m: 1001000, heading: 0, exact: true } } });
const out = {};
const run = (name, f) => { try { out[name] = f(); } catch (e) { out[name] = { error: String(e) }; } };
run("loop", () => {
  const w = fresh();
  w.api.setData(body());
  const left = w.pump(), drew = w.renders;
  w.box.offsetParent = null;                          // 2D, or another view
  w.api.setData(body()); w.api.redraw();
  const hiddenLeft = w.pump();
  const hiddenDrew = w.renders - drew;
  w.box.offsetParent = {};                            // shown again
  w.api.redraw();
  w.pump();
  return { left, drew, hiddenLeft, hiddenDrew, again: w.renders - drew };
});
run("dive", () => {
  const w = fresh();
  w.api.setData(body()); w.pump();
  w.cam.position.setLength(1.5);                      // zoomed in during the approach
  let done = 0;
  w.api.dive(() => { done += 1; }); w.pump();
  const after = w.dist();
  w.api.setData(body()); w.pump();                    // Auto back to 3D, same body
  return { done, after, back: w.dist() };
});
run("cancel", () => {
  const w = fresh();
  w.api.setData(body()); w.pump();
  let done = 0;
  w.api.dive(() => { done += 1; }); w.pump(1);        // part of the way down
  const low = w.dist();
  w.api.cancelDive(); w.pump();
  return { done, low, back: w.dist() };
});
run("follow", () => {
  const w = fresh(), seen = [];
  w.api.onFollow = (on) => seen.push(on);
  w.api.setData(body()); w.pump();
  w.ctl.fire("start"); w.cam.position.setLength(2); w.ctl.fire("end");     // one wheel step
  const zoomed = w.api.follow, calls = seen.length;
  w.api.setData(body());
  const kept = w.dist();
  w.ctl.fire("start"); w.cam.position.set(0, 0, 2); w.ctl.fire("end");     // the globe turned
  return { zoomed, calls, kept, turned: w.api.follow, seen };
});
run("lookAt", () => {
  const w = fresh(), seen = [];
  w.api.onFollow = (on) => seen.push(on);
  w.api.setData(body()); w.pump();
  w.api.lookAt(10, 10);
  return { seen, follow: w.api.follow };
});
run("pick", () => {
  const w = fresh(), picks = [];
  w.api.onPick = (c) => picks.push(c.n);
  w.api.setData(body()); w.pump();
  w.canvas.fire("pointerdown", { clientX: 60, clientY: 50 }); w.canvas.fire("click", { clientX: 100, clientY: 50 });
  const afterDrag = picks.length;
  w.canvas.fire("pointerdown", { clientX: 100, clientY: 50 }); w.canvas.fire("click", { clientX: 101, clientY: 50 });
  const before = w.dist();
  w.api.lookAt(0, 0, true); w.pump();
  const one = w.dist();
  w.api.lookAt(0, 0, true); w.pump();
  return { afterDrag, picks, before, one, two: w.dist() };
});
console.log(JSON.stringify(out));
'''

# surface.js runs in node with a stand-in DOM and a stand-in globe; globemode.js is the real one.
SURFACE_RUN = r'''
import fs from "node:fs";
const strip = (s) => s.replace(/^import [^;]*;$/gm, "").replace(/^export /gm, "");
const MODE = strip(fs.readFileSync(process.argv[1], "utf8"));
const SRC = strip(fs.readFileSync(process.argv[2], "utf8"));
const AsyncFunction = (async () => {}).constructor;
const ctx = new Proxy({}, { get(o, k) { if (k === "measureText") return () => ({ width: 10 }); return k in o ? o[k] : () => {}; },
  set(o, k, v) { o[k] = v; return true; } });
function mk(tag) {
  return { tag, hidden: false, disabled: false, style: {}, textContent: "", className: "", attrs: {}, kids: [], ls: {},
    clientWidth: 200, clientHeight: 100,
    classList: { s: new Set(), add(c) { this.s.add(c); }, toggle(c, on) { if (on) this.s.add(c); else this.s.delete(c); } },
    setAttribute(k, v) { this.attrs[k] = v; if (k === "hidden") this.hidden = true; },
    append(...k) { this.kids.push(...k); }, replaceChildren(...k) { this.kids = k; },
    addEventListener(n, f) { (this.ls[n] = this.ls[n] || []).push(f); }, getContext() { return ctx; } };
}
function el(tag, attrs = {}, ...kids) {
  const n = mk(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "style" && typeof v === "object") Object.assign(n.style, v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...kids.flat());
  return n;
}
const t = (s) => s, N_ = (s) => s;
const mode = new Function("t", "N_", MODE + "; return { autoMode, LAYERS, markName, missionText };")(t, N_);
const at = (alt) => ({ body: "B 1", id64: 1, system: "S", here: true, marks: [], track: [], bio: [], center: { lat: 1, lon: 2 },
  radius_m: 1e6, me: { heading: 0, mode: "ship" }, globe: { auto: { to_2d_below_m: 5000, to_3d_above_m: 8000 }, radius_m: 1e6,
    gravity_g: 0.1, compare: { moon_m: 1.7e6, earth_m: 6.4e6, moon_x: 0.6 }, circumference_m: 6.3e6, km_per_deg: 17.5,
    parent: null, rank: null, me: { lat: 1, lon: 2, alt_m: alt, exact: true } } });
function fakeGlobe() {
  return { layers: new Set(), follow: true, calls: [], pending: null,
    setData() { this.calls.push("setData"); }, redraw() {}, centreMe() { this.calls.push("centreMe"); },
    lookAt(lat, lon, closer) { this.calls.push(closer ? "lookAt+" : "lookAt"); },
    dive(done) { this.calls.push("dive"); this.pending = done; }, cancelDive() { this.calls.push("cancelDive"); } };
}
async function scenario(code, opts) {
  const H = { data: null, webgl: true, timers: [], ls: { m: {} }, loc: { search: (opts && opts.search) || "" }, at, fakeGlobe,
    tick: async () => { for (let i = 0; i < 5; i++) await new Promise((r) => setImmediate(r)); } };
  if (opts && opts.webgl === false) H.webgl = false;
  const env = Object.assign({}, mode, { H, el, t, N_, getJSON: async () => H.data, frame: () => el("div"),
    fmt: (v, d) => Number(v).toFixed(d || 0), C: {}, alpha: () => "", archiveLoading: () => false, journalsLine: () => null,
    rhinoHold: () => null, drawMap: () => {}, COL: {}, ICON: {}, TONE: {}, vehicleLabel: () => "",
    ilsSvg: () => null, profileSvg: () => null, sayOf: () => "", toneOf: () => "", glideEndWords: () => "",
    speedWords: () => null, km: (v) => String(v), PHASE: {}, GATE: {}, hasWebGL: () => H.webgl,
    localStorage: { getItem: (k) => (k in H.ls.m ? H.ls.m[k] : null), setItem: (k, v) => { H.ls.m[k] = String(v); } },
    window: { addEventListener() {}, devicePixelRatio: 1 }, location: H.loc,
    setTimeout: (f) => { H.timers.push(f); return H.timers.length; }, clearTimeout: () => {} });
  const names = Object.keys(env);
  try {
    return await new AsyncFunction(...names, SRC + "\n" + code)(...names.map((n) => env[n]));
  } catch (e) { return { error: String(e && e.stack || e) }; }
}
const LOAD = `mount(el("div")); H.data = H.at(20000); await update(); await H.tick();`;
const STATE = `({ shown, canvas: cv.style.visibility || "", globeHidden: globeBox.hidden, v3off: btn.v3.disabled,
  autoOff: btn.auto.disabled, note: btn.no3d && !btn.no3d.hidden ? btn.no3d.textContent : "", imports })`;
const out = {};
out.failed = await scenario(`let imports = 0; importGlobe = () => { imports += 1; return Promise.reject(new Error("404")); };
  ${LOAD} await update(); await H.tick(); return ${STATE};`);
out.nowebgl = await scenario(`let imports = 0; importGlobe = () => { imports += 1; return Promise.resolve({}); };
  ${LOAD} return ${STATE};`, { webgl: false });
out.forced = await scenario(`let imports = 0; importGlobe = () => { imports += 1; return Promise.resolve({}); };
  ${LOAD} return ${STATE};`, { search: "?2d" });
out.throws = await scenario(`let imports = 0;
  importGlobe = () => { imports += 1; return Promise.resolve({ createGlobe() { throw new Error("Error creating WebGL context"); } }); };
  ${LOAD} return ${STATE};`);
out.hangs = await scenario(`let imports = 0; importGlobe = () => { imports += 1; return new Promise(() => {}); };
  ${LOAD} const loading = ${STATE}; for (const f of H.timers) f(); await H.tick(); return { loading, after: ${STATE} };`);
out.globe = await scenario(`const fg = H.fakeGlobe(); importGlobe = () => Promise.resolve({ createGlobe: () => fg });
  ${LOAD}
  const r = { shown3d: shown, canvas3d: cv.style.visibility, globeShown: !globeBox.hidden };
  fg.onFollow(false);                                  // the globe was turned
  r.saved = H.ls.m["fis.surface.follow"]; r.btnAfterTurn = btn.follow.textContent;
  fg.onPick({ n: 3, top: { lat: 1, lon: 2 } }); r.pick = fg.calls.filter((c) => c.startsWith("lookAt"));
  setFollow(true, false); pickRow({ kind: "settlement", lat: 1, lon: 2, x: 0, y: 0 });
  r.rowFollow = follow; r.rowBtn = btn.follow.textContent;
  H.data = H.at(3000); await update(); r.dove = fg.calls.includes("dive");
  choose("3d"); r.cancelled = fg.calls.includes("cancelDive");
  if (fg.pending) fg.pending();                         // the dive's flight ends anyway
  r.afterHand = shown; r.globeAfterHand = !globeBox.hidden;
  return r;`);
out.flip = await scenario(`const fg = H.fakeGlobe(); importGlobe = () => Promise.resolve({ createGlobe: () => fg });
  ${LOAD}
  H.data = H.at(3000); await update();                // Auto: down to 2D, the dive starts
  H.data = H.at(20000); await update();               // and up again before it ended
  const cancelled = fg.calls.includes("cancelDive");
  if (fg.pending) fg.pending();
  return { cancelled, shown, globeShown: !globeBox.hidden };`);
out.land = await scenario(`const fg = H.fakeGlobe(); importGlobe = () => Promise.resolve({ createGlobe: () => fg });
  ${LOAD}
  setFollow(false, false); view = { zoom: 1, panX: 500, panY: -300 };
  H.data = H.at(2000); await update();
  if (fg.pending) fg.pending();
  return { shown, pan: [view.panX, view.panY] };`);
console.log(JSON.stringify(out));
'''


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestGlobeReview(unittest.TestCase):
    """Review of 19.12.2026 (browser part of PLANET 3D): the globe's camera, its frames and the 3D/2D switch."""

    @classmethod
    def setUpClass(cls):
        def run(script, *files):
            r = subprocess.run(["node", "--input-type=module", "-e", script] + [str(WEB / f) for f in files],
                               capture_output=True, text=True, encoding="utf-8", timeout=120)
            if r.returncode:
                raise AssertionError(r.stderr)
            return json.loads(r.stdout)
        cls.globe = run(GLOBE_RUN, "planet3d.js")
        cls.page = run(SURFACE_RUN, "globemode.js", "surface.js")

    def part(self, src, name):
        got = src[name]
        self.assertNotIn("error", got, got.get("error") if isinstance(got, dict) else got)
        return got

    def test_i1_no_globe_keeps_the_2d_map(self):
        """I-1: Three.js not loaded, no WebGL, ?2d, WebGL failing or a hanging import: the 2D map, 3D off, a note."""
        offline = "2D · offline (Three.js not reachable)"
        no_gl = "2D · no WebGL in this browser"
        for name, note, imports in (("failed", offline, 1), ("nowebgl", no_gl, 0), ("forced", "2D · chosen with ?2d", 0),
                                    ("throws", no_gl, 1)):
            got = self.part(self.page, name)
            self.assertEqual(got, {"shown": "2d", "canvas": "", "globeHidden": True, "v3off": True, "autoOff": True,
                                   "note": note, "imports": imports}, name)
        hang = self.part(self.page, "hangs")
        self.assertEqual((hang["loading"]["canvas"], hang["loading"]["globeHidden"]), ("", True),
                         "while Three.js loads the 2D map stays")
        self.assertEqual((hang["after"]["shown"], hang["after"]["note"], hang["after"]["imports"]), ("2d", offline, 1),
                         "a timeout falls back to 2D, and only one try")

    def test_i2_next_3d_view_opens_on_the_globe(self):
        """I-2: after the dive the camera stands back at the overview; the next 3D phase is not on the ground."""
        got = self.part(self.globe, "dive")
        self.assertEqual(got["done"], 1)
        self.assertAlmostEqual(got["after"], 3.2, places=6)
        self.assertAlmostEqual(got["back"], 3.2, places=6)

    def test_i3_zoom_keeps_follow(self):
        """I-3: a wheel step or pinch keeps following (and its distance); only turning the globe ends it."""
        got = self.part(self.globe, "follow")
        self.assertTrue(got["zoomed"])
        self.assertEqual(got["calls"], 0)
        self.assertAlmostEqual(got["kept"], 2.0, places=6)
        self.assertFalse(got["turned"])
        self.assertEqual(got["seen"], [False])

    def test_i3_follow_saved_and_dive_lands_on_you(self):
        """I-3: the globe's Follow change is saved like the button's; the Auto dive opens the 2D map on you."""
        got = self.part(self.page, "globe")
        self.assertEqual((got["shown3d"], got["canvas3d"], got["globeShown"]), ("3d", "hidden", True))
        self.assertEqual(got["saved"], "0")
        self.assertTrue(got["btnAfterTurn"].startswith("○"))
        land = self.part(self.page, "land")
        self.assertEqual(land, {"shown": "2d", "pan": [0, 0]})

    def test_m1_frames_stop(self):
        """M-1: no frames once the picture stands, none while hidden; shown again it draws."""
        got = self.part(self.globe, "loop")
        self.assertEqual(got["left"], 0, "the loop stops when nothing moves")
        self.assertGreater(got["drew"], 0)
        self.assertEqual((got["hiddenLeft"], got["hiddenDrew"]), (0, 0), "hidden: no frames")
        self.assertGreater(got["again"], 0)

    def test_m2_hand_pick_cancels_the_dive(self):
        """M-2: 3D picked by hand during the dive, or Auto back to 3D: the dive's end does not hide the globe."""
        got = self.part(self.page, "globe")
        self.assertTrue(got["dove"])
        self.assertTrue(got["cancelled"])
        self.assertEqual((got["afterHand"], got["globeAfterHand"]), ("3d", True))
        flip = self.part(self.page, "flip")
        self.assertEqual(flip, {"cancelled": True, "shown": "3d", "globeShown": True})
        cancel = self.part(self.globe, "cancel")
        self.assertEqual(cancel["done"], 0)
        self.assertLess(cancel["low"], 3.2)
        self.assertAlmostEqual(cancel["back"], 3.2, places=6)

    def test_m3_pick_updates_follow_button(self):
        """M-3: looking at a place from the list or a cluster ends following, and the button says so."""
        got = self.part(self.globe, "lookAt")
        self.assertEqual(got, {"seen": [False], "follow": False})
        page = self.part(self.page, "globe")
        self.assertFalse(page["rowFollow"])
        self.assertTrue(page["rowBtn"].startswith("○"))

    def test_m4_cluster_click_zooms_and_drag_is_no_click(self):
        """M-4: a cluster click comes closer each time; a drag that ends on a cluster picks nothing."""
        got = self.part(self.globe, "pick")
        self.assertEqual(got["afterDrag"], 0)
        self.assertEqual(got["picks"], [2])
        self.assertAlmostEqual(got["before"], 3.2, places=6)
        self.assertLess(got["one"], got["before"] - 1)
        self.assertLess(got["two"], got["one"])
        self.assertGreater(got["two"], 1.0)
        self.assertEqual(self.part(self.page, "globe")["pick"], ["lookAt+"])
