# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""18.12.2026 APPROACH: the cockpit display page `approach` (server page,
lines, situation), the shared surface cache, and the drawing it shares with
FIS PLANET (approachmap.js) and PLANET's corridor (surfacedraw.js)."""

import json
import math
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unittest

from tests import fixtures as fx
from tests.test_displaysurface import FakeApp, NoDb
from tests.test_surface import _db

from fis.config import Config
from fis.data import Database

WEB = pathlib.Path(__file__).resolve().parent.parent / "web" / "js"
KM = 1000 / (math.pi / 180 * 1e6)                 # 1 km of latitude on R = 1000 km
DEST = {"system": 1, "body": 5, "name": "Demolition Unlimited"}


def _status(d_km, alt, glide=False, **kw):
    st = {"body_name": "Sys 1 a", "lat": 0.1 - d_km * KM, "lon": 0.0, "radius": 1000000.0, "heading": 0,
          "alt": alt, "flags": 1 << 24, "flags2": (1 << 12) if glide else 0, "destination": DEST}
    st.update(kw)
    return st


class TestApproachPage(unittest.TestCase):
    def setUp(self):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        from fis import displayapproach, displaysurface, flowdisplay, model
        self.da, self.ds, self.fd, self.model = displayapproach, displaysurface, flowdisplay, model
        self.tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self.tmp.name, "s.sqlite")
        _db(path)
        cx = sqlite3.connect(path)
        cx.execute("INSERT INTO surface_marks VALUES ('2026-12-14T19:59:00Z',1,'Sys 1 a','settlement',"
                   "'Demolition Unlimited','',0.1,0)")
        cx.commit()
        cx.close()
        self.db = Database(path)
        self.app = FakeApp(self.db, model)

    def tearDown(self):
        self.db = self.app = None
        self.tmp.cleanup()

    def live(self, d_km, alt, glide=False, **kw):
        return {"system": {"id64": 1}, "status": _status(d_km, alt, glide, **kw)}

    def test_title_and_place(self):
        self.assertEqual(self.fd.PAGES[-1], "approach")
        self.assertEqual(self.fd.TITLES["approach"], ("APPROACH", "ANFLUG"))

    def test_no_body_no_target(self):
        app = FakeApp(NoDb(), self.model)
        for live in ({}, {"status": {}}, None):
            p = self.da.page_approach(app, live)
            self.assertEqual((p["id"], p["level"], p["approach"]), ("approach", 0, None))
            self.assertFalse(self.da.active(p))
            self.assertEqual(self.da.lines(p), [("na", "No approach - target a known settlement on this body.")])
        self.assertEqual(app.builds, 0)
        p = self.da.page_approach(self.app, self.live(10, 3000, destination=None))
        self.assertIsNone(p["approach"], "no targeted settlement: no approach")

    def test_in_the_glide(self):
        p = self.da.page_approach(self.app, self.live(20, 11500, glide=True))
        a = p["approach"]
        self.assertEqual((a["phase"], a["state"], a["gate"]), ("glide", "on", "faf"))
        self.assertTrue(self.da.active(p))
        lines = self.da.lines(p)
        self.assertEqual(lines[0], ("active", "Demolition Unlimited · 20.0 km · course 0°"))
        self.assertEqual(lines[1][0], "active")
        self.assertTrue(lines[1][1].startswith("ON PATH · altitude 11.5 km · angle 30°"), lines[1][1])
        self.assertEqual(lines[2], ("active", "next: glide end at 6.1 km · dive 30°"))     # 6.1 km out

    def test_high_and_after_the_glide(self):
        high = self.da.lines(self.da.page_approach(self.app, self.live(20, 18000)))
        self.assertEqual(high[1][0], "warn")
        self.assertTrue(high[1][1].startswith("HIGH – DESCEND"), high[1][1])
        after = self.da.page_approach(self.app, self.live(3, 2500))
        self.assertEqual(after["approach"]["phase"], "approach")
        got = self.da.lines(after)
        self.assertTrue(got[1][1].startswith("DIRECT – FINE · altitude 2.5 km"), got[1][1])
        self.assertTrue(got[2][1].startswith("next: the pads · dive"), got[2][1])
        final = self.da.lines(self.da.page_approach(self.app, self.live(0.5, 300)))
        self.assertEqual(final[1], ("active", "FINAL – DOWN OVER THE PADS"))
        self.assertEqual(len(final), 2)

    def test_docking_computer_flies(self):
        """19.12.2026 (Broo's Legacy): while the docking computer flies (its music) the page gives no
        orders - no "TOO HIGH – CIRCLE", no "slow to" - only that it flies; the cached answer follows the music."""
        now = time.time()
        fix = lambda d, alt, t: {"body": "Sys 1 a", "lat": 0.1 - d * KM, "lon": 0.0, "alt": alt, "t": t}  # noqa: E731
        live = self.live(1, 1900)
        live["approach_fixes"] = [fix(1.24, 2000, now - 2), fix(1, 1900, now)]
        pilot = self.da.page_approach(self.app, live)
        self.assertNotIn("autodock", pilot["approach"])
        self.assertGreater(len(self.da.lines(pilot)), 2, "the pilot flies: the orders")
        live["music"] = "DockingComputer"
        auto = self.da.page_approach(self.app, live)
        self.assertIs(auto["approach"]["autodock"], True)
        got = self.da.lines(auto)
        self.assertEqual(got[0], ("active", "Demolition Unlimited · 1.0 km · course 0°"))
        self.assertEqual(got[1:], [("active", "DOCKING COMPUTER FLIES – no guidance")])
        live["music"] = "NoTrack"
        self.assertNotIn("autodock", self.da.page_approach(self.app, live)["approach"])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_docking_computer_words(self):
        """approachmap.js (FIS PLANET and the display): the same words, no speed or glide-end order."""
        run = r'''
import fs from "node:fs";
const strip = (s) => s.replace(/^import [^;]*;$/gm, "").replace(/^export /gm, "");
const stubs = "const fmt = (v, d) => Number(v).toFixed(d); const t = (s) => s; const N_ = (s) => s;";
const f = new Function(stubs + strip(fs.readFileSync(process.argv[1], "utf8")) + "; return [sayOf, toneOf, speedWords, glideEndWords];")();
const a = { autodock: true, phase: "approach", state: "steep", speed: "slow", gs_ms: 120, speed_want_ms: 56, glide_end: "ok", glide_end_m: 10 };
console.log(JSON.stringify({ say: f[0](a), tone: f[1](a), sp: f[2](a), end: f[3](a), pilot: f[0](Object.assign({}, a, { autodock: false })) }));
'''
        r = subprocess.run(["node", "--input-type=module", "-e", run, str(WEB / "views" / "approachmap.js")],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertEqual(got, {"say": "DOCKING COMPUTER FLIES – no guidance", "tone": "c-cyan", "sp": None,
                               "end": None, "pilot": "TOO HIGH – CIRCLE"})

    def test_where_the_glide_ends(self):
        now = time.time()
        live = self.live(20, 11000, glide=True)
        fix = lambda d, alt, t: {"body": "Sys 1 a", "lat": 0.1 - d * KM, "lon": 0.0, "alt": alt, "t": t}  # noqa: E731
        live["approach_fixes"] = [fix(22, 12100, now - 2), fix(21, 11550, now - 1), fix(20, 11000, now)]
        got = self.da.lines(self.da.page_approach(self.app, live))
        self.assertEqual(got[2], ("active", "glide ends 6.4 km out · about right"))     # 20 - 7.5 x 1000/550
        live["approach_fixes"] = [fix(22, 11300, now - 2), fix(21, 11150, now - 1), fix(20, 11000, now)]
        got = self.da.lines(self.da.page_approach(self.app, live))
        self.assertEqual(got[2][0], "warn")
        self.assertRegex(got[2][1], r"^glide ends [\d.]+ km past · steeper$")

    def test_speed_after_the_glide(self):
        """18.12.2026: after the glide the speed over ground against the one that fits - the sink
        rate to plan with (100 m/s until learnt) times distance over height; slow is amber."""
        now = time.time()
        fix = lambda d, alt, t: {"body": "Sys 1 a", "lat": 0.1 - d * KM, "lon": 0.0, "alt": alt, "t": t}  # noqa: E731
        live = self.live(3, 2500)
        live["approach_fixes"] = [fix(3.4, 2600, now - 2), fix(3, 2500, now)]      # 200 m/s, 50 m/s down
        p = self.da.page_approach(self.app, live)
        a = p["approach"]
        self.assertEqual((a["phase"], a["speed"]), ("approach", "slow"))
        self.assertAlmostEqual(a["speed_want_ms"], 120, delta=1)                  # 100 x 3 / 2.5
        self.assertEqual(self.da.lines(p)[-1], ("warn", "speed 200 m/s · slow to ~120 m/s"))
        live["approach_fixes"] = [fix(3.24, 2600, now - 2), fix(3, 2500, now)]     # 120 m/s
        self.assertEqual(self.da.lines(self.da.page_approach(self.app, live))[-1],
                         ("active", "speed 120 m/s · fits (~120 m/s)"))
        glide = self.live(20, 11000, glide=True)
        glide["approach_fixes"] = [fix(22, 12100, now - 2), fix(21, 11550, now - 1), fix(20, 11000, now)]
        self.assertFalse(any(t_.startswith("speed ") for _s, t_ in self.da.lines(self.da.page_approach(self.app, glide))),
                         "in the glide no speed target")

    def test_one_build_for_both_pages(self):
        """PLANET CLOSE and APPROACH share one surface build per place, height and target."""
        live = self.live(20, 11500, glide=True)
        self.ds.page_surface(self.app, live)
        self.da.page_approach(self.app, live)
        self.assertEqual(self.app.builds, 1)
        self.da.page_approach(self.app, self.live(20, 11000, glide=True))
        self.assertEqual(self.app.builds, 2, "a new height: a new approach")
        live = self.live(20, 11000, glide=True)
        live["approach_leg"] = {"begin": {"body": "Sys 1 a", "lat": 0.0, "lon": 0.0, "alt": 1, "t": 1}, "end": None}
        self.da.page_approach(self.app, live)
        self.assertEqual(self.app.builds, 3, "a new glide leg: a new approach")
        live = dict(live, approach_fixes=[{"body": "Sys 1 a", "lat": 0.0, "lon": 0.0, "alt": 1, "t": 2}])
        self.da.page_approach(self.app, live)
        self.assertEqual(self.app.builds, 4, "new speed fixes: a new approach (ground speed, sink rate)")

    def test_situation(self):
        page = self.da.page_approach(self.app, self.live(20, 11500, glide=True))
        live = self.live(20, 11500, glide=True)
        self.assertIs(self.fd.situation(live, [page], False, "")["approach"], True)
        pad = {"pad": 3, "station": "Demolition Unlimited", "type": "CraterOutpost", "ts": 1.0, "surface": True}
        self.assertIs(self.fd.situation(dict(live, pad=pad), [page], False, "")["approach"], False,
                      "a granted pad: the approach's own pad block takes over")
        far = self.da.page_approach(self.app, self.live(400, 60000))
        self.assertEqual(far["approach"]["state"], "coarse")
        self.assertIs(self.fd.situation(live, [far], False, "")["approach"], False, "coarse: PLANET's card only")
        self.assertIs(self.fd.situation(live, [], False, "")["approach"], False)

    def test_lines_in_german(self):
        """Every template part and every state word has a German entry, and the web's JS names it
        (display.js LINE_TEMPLATES, approachmap.js) - else the i18n check calls the entry unused."""
        from tests.test_i18n import german
        de = german()
        js = "\n".join(f.read_text(encoding="utf-8") for f in WEB.rglob("*.js") if f.name != "i18n.js")
        listed = set(json.loads('"%s"' % k) for k in re.findall(r'N_\("((?:[^"\\]|\\.)*)"\)', js))
        missing = set()
        now = time.time()
        fix = lambda d, alt, t: {"body": "Sys 1 a", "lat": 0.1 - d * KM, "lon": 0.0, "alt": alt, "t": t}  # noqa: E731
        cases = [self.live(20, 11500, True), self.live(20, 18000), self.live(20, 3000), self.live(3, 2500),
                 self.live(3, 9000), self.live(0.5, 300), self.live(400, 60000), {}]
        glide = self.live(20, 11000, True)
        glide["approach_fixes"] = [fix(22, 12100, now - 2), fix(21, 11550, now - 1), fix(20, 11000, now)]
        cases.append(glide)
        for gs_m in (400, 100, 15):                       # after the glide: slow to, fits, speed up
            direct = self.live(3, 2500)
            direct["approach_fixes"] = [fix(3 + 2 * gs_m / 1000, 2600, now - 2), fix(3, 2500, now)]
            cases.append(direct)
        heavy = dict(self.live(3, 2500), ship={"type": "python"})
        heavy["approach_fixes"] = [fix(3.4, 2600, now - 2), fix(3, 2500, now)]
        cx = sqlite3.connect(self.db.path)
        cx.execute("UPDATE bodies SET gravity=22.5 WHERE name='Sys 1 a'")       # 2.3 g: the estimate's words
        cx.commit()
        cx.close()
        cases.append(heavy)
        cases.append(dict(self.live(3, 2500), music="DockingComputer"))     # 19.12.: the docking computer flies
        for live in cases:
            for _state, _text, m in self.da.msg_lines(self.da.page_approach(self.app, live)):
                for seg in m["t"].split(" · "):
                    if re.search(r"[A-Za-z]", re.sub(r"\{\w+\}", "", seg)):
                        if seg not in de:
                            missing.add(seg)
                        if seg not in listed and not re.search(r'[tN_]\("%s"' % re.escape(seg), js):
                            missing.add("web/js: " + seg)
        self.assertEqual(sorted(missing), [])


class TestApproachDrawing(unittest.TestCase):
    """approachmap.js: the scales put the beam where an airliner's display does; surfacedraw's corridor."""

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_scales_and_corridor(self):
        run = r'''
import fs from "node:fs";
const strip = (s) => s.replace(/^import [^;]*;$/gm, "").replace(/^export /gm, "");
const stubs = "const C = {}; const alpha = () => ''; const fmt = (v, d) => Number(v).toFixed(d);";
const corridorPoints = new Function(stubs + strip(fs.readFileSync(process.argv[1], "utf8")) + "; return corridorPoints;")();
const a = { x: 0, y: 0, course_x: 0, course_y: -20000, loc_dot_deg: 5 };
console.log(JSON.stringify({ p: corridorPoints(a), none: corridorPoints({ x: 1, y: 1, course_x: 1, course_y: 1 }) }));
'''
        # the DOM drawing of approachmap.js is checked in the browser pane
        r = subprocess.run(["node", "--input-type=module", "-e", run, str(WEB / "surfacedraw.js")],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        (lx, ly), (tx, ty), (rx, ry) = got["p"]
        self.assertEqual((tx, ty), (0, 0), "the corridor narrows to the settlement")
        self.assertAlmostEqual(abs(lx), 20000 * math.tan(math.radians(5)), delta=1)
        self.assertAlmostEqual(lx, -rx, delta=0.01)
        self.assertAlmostEqual(ly, -20000, delta=0.01)
        self.assertIsNone(got["none"], "no length: no corridor")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_path_alt_is_the_plugins(self):
        """approachmap.pathAlt draws the plugin's path (approach.profile_alt): the body's size counts."""
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        from fis import model
        approach = model.plugin().approach
        run = r'''
import fs from "node:fs";
const strip = (s) => s.replace(/^import [^;]*;$/gm, "").replace(/^export /gm, "");
const stubs = "const fmt = (v, d) => Number(v).toFixed(d); const t = (s) => s; const N_ = (s) => s;";
const f = new Function(stubs + strip(fs.readFileSync(process.argv[1], "utf8")) + "; return [pathAlt, speedWords];")();
console.log(JSON.stringify({ alt: [[43300, 30, 500000], [43300, 30, 0], [200000, 30, 4363548.5], [6000, 15, 1e6]].map((x) => f[0](...x)),
  sp: f[1]({ speed: "slow", gs_ms: 179, speed_want_ms: 129, sink_scaled: true, gravity_g: 2.3 }), none: f[1]({ speed: null }) }));
'''
        r = subprocess.run(["node", "--input-type=module", "-e", run, str(WEB / "views" / "approachmap.js")],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)
        self.assertAlmostEqual(got["alt"][0], approach.profile_alt(43300, 500000), delta=0.01)
        self.assertAlmostEqual(got["alt"][1], approach.profile_alt(43300), delta=0.01)
        self.assertAlmostEqual(got["alt"][2], approach.profile_alt(200000, 4363548.5), delta=0.01)
        self.assertAlmostEqual(got["alt"][3], 1e6 * math.expm1(6000 * math.tan(math.radians(15)) / 1e6), delta=0.01)
        self.assertEqual(got["sp"], {"text": "speed {gs} m/s · slow to ~{v} m/s · {g} g – sink rate estimated",
                                     "tone": "c-amber"})
        self.assertIsNone(got["none"])

    def test_beam_directions(self):
        """The G/S diamond sits below the middle when the ship is high (gs_dots > 0 -> y down), the LOC
        diamond left of it when the ship is right of the course (loc_deg > 0 -> x left)."""
        js = (WEB / "views" / "approachmap.js").read_text(encoding="utf-8")
        self.assertIn("const y = cy + clampDots(a.gs_dots) * dot;", js)
        self.assertIn("const x = lx - clampDots(a.loc_deg / (a.loc_dot_deg || 5)) * dot;", js)
        # the speed tape: faster up, and four digits (right after the glide) in a smaller font inside the box
        self.assertIn("const off = Math.max(-half, Math.min(half, (a.speed_want_ms - gs) * k));", js)
        self.assertIn('class: "appr-gs" + (txt.length > 3 ? " long" : "")', js)
        css = (WEB.parent / "css" / "fis.css").read_text(encoding="utf-8")
        self.assertIn(".appr-ils .appr-gs.long {", css)
        for page in ("display.js", "surface.js"):
            src = (WEB / "views" / page).read_text(encoding="utf-8")
            self.assertIn('from "./approachmap.js"', src, "one renderer: " + page)
            self.assertIn("ilsSvg(a), profileSvg(a)", src, page)


if __name__ == "__main__":
    unittest.main()
