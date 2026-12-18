# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.4.0 PLANET CLOSE: the cockpit display page `surface` (server page and
lines, the display view) and the surface drawing PLANET and the page share."""

import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import types
import unittest

from tests import fixtures as fx
from tests.test_surface import _db

from fis.config import Config
from fis.data import Database

WEB = pathlib.Path(__file__).resolve().parent.parent / "web" / "js"
ON_BODY = {"system": {"id64": 1},
           "status": {"body_name": "Sys 1 a", "lat": 0.0, "lon": 0.0337, "radius": 1000000.0, "heading": 90,
                      "alt": 2, "flags": 1 << 26, "flags2": 0}}


class FakeApp:
    """The App's database, model and cache, as the page uses them; counts the builds."""

    def __init__(self, db, model):
        self.db = db
        self.builds = 0

        def build(db_, live, *a, **kw):
            self.builds += 1
            return model.build_surface(db_, live, *a, **kw)
        self.model = types.SimpleNamespace(build_surface=build)
        self._cache = {}

    def cached(self, key, sig, build):
        hit = self._cache.get(key)
        if hit is None or hit[0] != sig:
            hit = self._cache[key] = (sig, build())
        return hit[1]


class NoDb:
    def __getattr__(self, name):
        raise AssertionError("no database read off a body: %s" % name)


class TestSurfacePage(unittest.TestCase):
    def setUp(self):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        from fis import displaysurface, flowdisplay, model
        self.ds, self.fd, self.model = displaysurface, flowdisplay, model
        self.tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self.tmp.name, "s.sqlite")
        _db(path)
        self.db = Database(path)
        self.app = FakeApp(self.db, model)

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_body(self):
        app = FakeApp(NoDb(), self.model)
        for live in ({}, {"status": {}}, {"status": {"body_name": "Sys 1 a"}}, None):
            p = self.ds.page_surface(app, live)
            self.assertEqual((p["id"], p["level"], p["here"], p["near"]), ("surface", 0, False, None))
            self.assertEqual(self.ds.lines(p), [("na", "No body below you.")])
        self.assertEqual(app.builds, 0)

    def test_nearest_open_bio(self):
        p = self.ds.page_surface(self.app, ON_BODY)
        self.assertEqual((p["here"], p["body"], p["heading"]), (True, "1 a", 90), "the body as PLANET names it")
        near = p["near"]
        self.assertEqual((near["species"], near["range_m"], near["ok"]), ("Bacterium Cerbrus", 500, True))
        self.assertAlmostEqual(near["dist_m"], 588, delta=3)
        self.assertEqual(near["bearing"], 270, "the log lies west of you")
        lines = self.ds.lines(p)
        self.assertEqual(lines[0], ("active", "1 a · heading 90°"))
        self.assertEqual(lines[1][0], "active")
        self.assertTrue(lines[1][1].startswith("BIO · Bacterium Cerbrus 1/3 · 588 m · 270°"), lines[1][1])
        self.assertIn("far enough", lines[1][1])

    def test_too_close_and_done(self):
        live = json.loads(json.dumps(ON_BODY))
        live["status"]["lon"] = 0.01               # ~175 m east of the log: too close
        near = self.ds.page_surface(self.app, live)["near"]
        self.assertFalse(near["ok"])
        ln = self.ds.lines(self.ds.page_surface(self.app, live))[1]
        self.assertEqual(ln[0], "open")
        self.assertIn("too close (500 m)", ln[1])
        import sqlite3
        cx = sqlite3.connect(self.db.path)
        cx.execute("INSERT INTO surface_marks VALUES ('2026-11-05T10:09:00Z',1,'Sys 1 a','bio_analyse',"
                   "'Bacterium Cerbrus','Bacterium',0,0.03)")
        cx.commit()
        cx.close()
        p = self.ds.page_surface(FakeApp(self.db, self.model), live)
        self.assertIsNone(p["near"], "an analysed species is no open mark")
        self.assertEqual(self.ds.lines(p)[1], ("na", "No open bio mark."))

    def test_page_signature(self):
        """The page carries what the display compares before it fetches the map again."""
        p = self.ds.page_surface(self.app, ON_BODY)
        self.assertEqual(p["sig"][:4], [1, "Sys 1 a", 0.0, 0.0337])
        self.assertIsNone(self.ds.page_surface(self.app, {})["sig"])

    def test_endpoint_cached(self):
        """Review: /api/surface once per state - a burst of requests builds it once."""
        self.app.archive = types.SimpleNamespace(rev=1, events=lambda: [])
        a = self.ds.surface_answer(self.app, ON_BODY)
        b = self.ds.surface_answer(self.app, ON_BODY)
        self.assertIs(a, b)
        self.assertEqual(self.app.builds, 1, "unchanged inputs: the cache")
        self.ds.surface_answer(self.app, dict(ON_BODY, status=dict(ON_BODY["status"], heading=91)))
        self.assertEqual(self.app.builds, 2, "turned: the answer has the heading")
        self.app.archive.rev = 2
        self.ds.surface_answer(self.app, ON_BODY)
        self.assertEqual(self.app.builds, 3, "the archive moved")
        self.ds.surface_answer(self.app, ON_BODY, 1, "Sys 1 a")
        self.assertEqual(self.app.builds, 4, "another body asked for: its own key")

    def test_cached_by_position(self):
        self.ds.page_surface(self.app, ON_BODY)
        self.ds.page_surface(self.app, ON_BODY)
        self.assertEqual(self.app.builds, 1, "the same place and database: built once")
        live = json.loads(json.dumps(ON_BODY))
        live["status"]["lon"] = 0.0338
        self.ds.page_surface(self.app, live)
        self.assertEqual(self.app.builds, 2, "moved: built again")

    def test_in_the_display(self):
        self.assertIn("surface", self.fd.PAGES)
        self.assertEqual(self.fd.TITLES["surface"], ("PLANET CLOSE", "PLANET NAH"))
        p = self.fd._surface(self.app, ON_BODY)
        self.assertEqual(p["id"], "surface")
        self.assertEqual([x["state"] for x in self.fd.lines(None, p)], ["active", "active"])

    def test_errors_logged(self):
        def broken(*a, **kw):
            raise ValueError("bad body")
        app = FakeApp(self.db, self.model)
        app.model = types.SimpleNamespace(build_surface=broken)
        with self.assertLogs("fis.display", "ERROR") as cm:
            p = self.fd._surface(app, ON_BODY)
        self.assertEqual((p["id"], p["level"], p["near"]), ("surface", 0, None))
        self.assertIn("PLANET CLOSE", cm.output[0])


# the surface drawing with a canvas that writes down every call: PLANET's
# draw() (surface.js) on a fixture, and drawMap heading up
DRAW_RUN = r"""
import fs from "node:fs";
const [surfaceJs, drawJs, mode] = JSON.parse(process.argv[1]);
const strip = (s) => s.replace(/^import [^;]*;$/gm, "").replace(/^export /gm, "");
const stubs = "const C = { cyan: '#c', amber: '#a', green: '#g', violet: '#v', red: '#r', text: '#t', dim: '#d', gold: '#o', white: '#w' };"
  + " const alpha = (n, a) => n + '@' + a; const fmt = (v, d) => Number(v).toFixed(d);"
  + " const t = (s, a) => s + (a ? JSON.stringify(a) : ''); const N_ = (s) => s;"
  + " const el = () => ({}); const frame = () => ({}); const getJSON = async () => null; const rhinoHold = () => null;"
  + " globalThis.window = { devicePixelRatio: 2, addEventListener() {} };"
  + " globalThis.localStorage = { getItem: () => null, setItem() {} };";
const calls = [];
globalThis.__calls = calls;
const r3 = (v) => typeof v === "number" ? Math.round(v * 1000) / 1000 : v;
globalThis.__rec = new Proxy({}, {
  get(o, k) {
    if (k === "measureText") return (s) => ({ width: String(s).length * 7 });
    return (...a) => { calls.push([k, ...a.map(r3)]); };
  },
  set(o, k, v) { calls.push(["=" + String(k), r3(v)]); return true; },
});
const FIX = {
  body: "Sys 1 a", center: { lat: 1, lon: 2 }, radius_m: 1000000,
  track: [{ mode: "ship", pts: [[0, 0], [120, 80], [300, 150]] }, { mode: "srv", pts: [[300, 150], [260, -90], [10, -40]] }],
  marks: [{ kind: "touchdown", x: 300, y: 150, label: "" }, { kind: "bio_log", x: 250, y: -60, label: "Bacterium Cerbrus" },
    { kind: "bio_sample", x: 40, y: -30, label: "Bacterium Cerbrus" }, { kind: "codex", x: 45, y: -28, label: "Bacterium Cerbrus - Teal" },
    { kind: "material", x: -120, y: 60, label: "Iron" }, { kind: "bio_log", x: -200, y: -150, label: "Stratum Tectonicas" },
    { kind: "settlement", x: null, y: null, label: "Far Camp" }, { kind: "rig", x: 90, y: 90, label: "Rig 1 · 4 t Gold" }],
  bio: [{ species: "Bacterium Cerbrus", range_m: 500, points: [[250, -60], [40, -30]], active: true, done: false },
    { species: "Stratum Tectonicas", range_m: 500, points: [[-200, -150]], active: false, done: false },
    { species: "Osseus Discus", range_m: 800, points: [[60, 200]], active: false, done: true }],
  active: { species: "Bacterium Cerbrus", genus: "Bacterium" },
  parked: { x: 260, y: -90, label: "SRV Scarab" }, ship: { x: 300, y: 150, label: "ship" },
  me: { x: 0, y: 0, heading: 135, mode: "srv" },
};
let src;
if (mode === "planet") {
  src = stubs + "\n" + (drawJs ? strip(fs.readFileSync(drawJs, "utf8")) : "") + "\n" + strip(fs.readFileSync(surfaceJs, "utf8"))
    + "\ng = globalThis.__rec; cv = { clientWidth: 600, clientHeight: 400 }; follow = true;"
    + " data = " + JSON.stringify(FIX) + "; view = { zoom: null, panX: 0, panY: 0 }; draw();"
    + " follow = false; view = { zoom: 0.8, panX: 30, panY: -20 }; draw();"
    + " view = { zoom: 0.01, panX: 0, panY: 0 }; draw();"
    + " data = { body: 'X', center: null, track: [], marks: [], bio: [] }; draw();";
} else if (mode === "planet-nome") {
  const away = Object.assign({}, FIX, { me: null });
  src = stubs + "\n" + (drawJs ? strip(fs.readFileSync(drawJs, "utf8")) : "") + "\n" + strip(fs.readFileSync(surfaceJs, "utf8"))
    + "\ng = globalThis.__rec; cv = { clientWidth: 600, clientHeight: 400 }; follow = true;"
    + " data = " + JSON.stringify(away) + "; view = { zoom: null, panX: 0, panY: 0 }; draw();";
} else if (mode === "north0") {
  src = stubs + "\n" + strip(fs.readFileSync(drawJs, "utf8"))
    + "\nconst fix = " + JSON.stringify(FIX) + "; fix.me.heading = 0;"
    + " drawMap(globalThis.__rec, fix, { zoom: 1, panX: 0, panY: 0 }, 400, 300, { headingUp: true, rot: 0 });";
} else if (mode === "pads") {
  src = stubs + "\n" + strip(fs.readFileSync(drawJs, "utf8"))
    + "\nconst fix = " + JSON.stringify(FIX) + ";"
    + " fix.marks.push({ kind: 'pad', x: 300, y: 150, label: 'Pad 3' }, { kind: 'pad', x: -100, y: 100, label: 'Pad 7' });"
    + " drawMap(globalThis.__rec, fix, { zoom: 1, panX: 0, panY: 0 }, 800, 600, {});";
} else {
  src = stubs + "\n" + strip(fs.readFileSync(drawJs, "utf8"))
    + "\nconst W = 400, H = 300, fix = " + JSON.stringify(FIX) + ";"
    + " fix.marks.push({ kind: 'settlement', x: 100, y: 0, label: 'Ahead' }); fix.me.heading = 90;"
    + " drawMap(globalThis.__rec, fix, { zoom: 1, panX: 0, panY: 0 }, W, H, { headingUp: true, rot: Math.PI / 2 });";
}
await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"));
process.stdout.write(JSON.stringify(calls));
"""

# the call list of PLANET's draw() before the drawing moved out (surface.js
# of 5.3, the fixture above): the move changed nothing PLANET draws
PLANET_CALLS_SHA256 = "e5ea9d4a940b519b45449d561df298282382d7bc644bb94419eac3e46a9fdb4a"
# the same for a body you are not on (no "me", the last visit), also from the 5.3 code
PLANET_AWAY_SHA256 = "dd15e02ef9ce2d9686b2166c3db48d07c4e703f42d78831dcec732b9bf8fd7f2"


def run_draw(surface_js, draw_js, mode):
    r = subprocess.run(["node", "--input-type=module", "-e", DRAW_RUN, json.dumps([surface_js, draw_js, mode])],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def calls_sha(calls):
    return hashlib.sha256(json.dumps(calls, ensure_ascii=False).encode("utf-8")).hexdigest()


class TestSurfaceDraw(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_planet_draws_as_before(self):
        calls = run_draw(str(WEB / "views" / "surface.js"), str(WEB / "surfacedraw.js"), "planet")
        self.assertGreater(len(calls), 200)
        self.assertEqual(calls_sha(calls), PLANET_CALLS_SHA256, "PLANET draws the same calls as before the move")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_planet_away_as_before(self):
        calls = run_draw(str(WEB / "views" / "surface.js"), str(WEB / "surfacedraw.js"), "planet-nome")
        self.assertFalse(any(c[0] == "rotate" for c in calls), "no you, no arrow")
        self.assertEqual(calls_sha(calls), PLANET_AWAY_SHA256)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_north_mark_at_zero(self):
        """Review: heading 0 is a heading - the north mark and the turned grid stay."""
        texts = [c[1] for c in run_draw("", str(WEB / "surfacedraw.js"), "north0") if c[0] == "fillText"]
        self.assertIn("N", texts)
        self.assertFalse(any("N ↑" in str(x) for x in texts))

    def test_imports_exported(self):
        """What PLANET and the display page import from surfacedraw.js, it exports."""
        import re
        src = (WEB / "surfacedraw.js").read_text(encoding="utf-8")
        exported = set(re.findall(r"^export (?:const|function) (\w+)", src, re.M))
        for view in ("surface.js", "display.js"):
            js = (WEB / "views" / view).read_text(encoding="utf-8")
            names = re.search(r'import \{([^}]*)\} from "\.\./surfacedraw\.js";', js).group(1)
            self.assertLessEqual({n.strip() for n in names.split(",")}, exported, view)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_heading_up(self):
        calls = run_draw("", str(WEB / "surfacedraw.js"), "close")
        texts = [c for c in calls if c[0] == "fillText"]
        ahead = next(c for c in texts if c[1] == "⌂")
        self.assertAlmostEqual(ahead[2] + 4, 200, delta=1, msg="a mark straight ahead sits on the middle line")
        self.assertLess(ahead[3], 150, "and above you: heading up")
        rot = [c for c in calls if c[0] == "rotate"]
        self.assertEqual(rot, [["rotate", 0]], "you point up")
        self.assertIn("N", [c[1] for c in texts], "a north mark")
        self.assertFalse(any("N ↑" in str(c[1]) for c in texts), "no 'north up' in the scale")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_pads_numbered_over_the_paths(self):
        """18.12.2026: a learnt pad is a box with its number, drawn over the
        track, labelled "Pad N" clear of the ship's label on the same spot."""
        calls = run_draw("", str(WEB / "surfacedraw.js"), "pads")
        texts = [c for c in calls if c[0] == "fillText"]
        self.assertIn("3", [c[1] for c in texts], "the number inside the box")
        self.assertIn("7", [c[1] for c in texts])
        self.assertFalse(any(c[1] in ("▣",) for c in texts), "no small icon any more")
        boxes = [c for c in calls if c[0] == "strokeRect"]
        self.assertEqual(len(boxes), 2)
        first_box = next(i for i, c in enumerate(calls) if c[0] == "fillRect")
        track_end = next(i for i, c in enumerate(calls) if c[0] == "stroke" and i > 0)
        self.assertGreater(first_box, track_end, "the pads come after the track: on top")
        pad3 = next(c for c in texts if str(c[1]) == 'Pad {n}{"n":"3"}')   # the test stub of t() shows its args
        ship = next(c for c in texts if "SHIP" in str(c[1]))
        ship_w = len(ship[1]) * 7
        overlap = (pad3[2] < ship[2] + ship_w and ship[2] < pad3[2] + len(pad3[1]) * 7
                   and abs(pad3[3] - ship[3]) < 13)
        self.assertFalse(overlap, "Pad 3's label does not sit on the ship label: %r %r" % (pad3, ship))


if __name__ == "__main__":
    unittest.main()
