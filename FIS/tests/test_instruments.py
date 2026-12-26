# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6 (user 22.12.2026): the cockpit display's instruments (displaygauge.js)
and the look of a body drawn from its scan (planet3d.js, scene.js)."""

import json
import pathlib
import re
import shutil
import subprocess
import unittest

VIEWS = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "views"

RUN = r"""
import fs from "fs";
const src = (f) => fs.readFileSync(process.argv[2] + "/" + f, "utf8").replace(/^import .*$/gm, "").replace(/^export /gm, "");
const pick = (f, names, env = {}) => new Function(...Object.keys(env), src(f) + "; return {" + names + "};")(...Object.values(env));
const g = pick("displaygauge.js", "arcPath, jumpMarks", { el: () => null });
const s = pick("scene.js", "RING_COLOURS, ringClass", { fixLabel: null, C: {}, alpha: null });
const p = pick("planet3d.js", "surfaceKind, airOf, ringLook",
  { THREE: {}, OrbitControls: null, C: {}, alpha: null, fmt: null, t: (x) => x, N_: (x) => x, LAYERS: [], markName: null,
    missionText: null, ICON: {}, TONE: {}, COLOURS: {}, RING_COLOURS: s.RING_COLOURS, ringClass: s.ringClass });
const ring = (cls, mass) => p.ringLook({ cls, mass_mt: mass, inner_m: 1e8, outer_m: 2e8 });
console.log(JSON.stringify({
  marks: g.jumpMarks(32, 5), none: [g.jumpMarks(32, null), g.jumpMarks(0, 5), g.jumpMarks(1000, 1)], full: g.jumpMarks(10, 5),
  arc: [g.arcPath(0), g.arcPath(25), g.arcPath(75), g.arcPath(100) !== ""],
  kind: [p.surfaceKind({ key: "gas1", comp: {} }), p.surfaceKind({ key: "watergiant" }), p.surfaceKind({ key: "rocky", comp: { Rock: 1 } }),
         p.surfaceKind({ key: "rocky", comp: {} }), p.surfaceKind(null)],
  air: [p.airOf(null), p.airOf(100), p.airOf(9e6)],
  cls: ["eRingClass_Metalic", "eRingClass_MetalRich", "Icy", "Metal Rich", null].map(s.ringClass),
  ring: [ring("eRingClass_Icy", 1e9), ring("Icy", 1e12), ring("Icy", null), ring("Metalic", 1), ring("?", 1)],
  colours: s.RING_COLOURS }));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestInstruments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run(["node", "--input-type=module", "-", str(VIEWS)], input=RUN, capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0, r.stderr
        cls.r = json.loads(r.stdout)

    def test_a_mark_per_full_jump(self):
        self.assertEqual([round(m, 2) for m in self.r["marks"]], [15.62, 31.25, 46.88, 62.5, 78.12, 93.75])
        self.assertEqual(self.r["none"], [[], [], []], "cost unknown, no tank, or too many to read")
        self.assertEqual(self.r["full"], [50], "no mark on the end of the tank")

    def test_the_ring(self):
        nothing, quarter, most, whole = self.r["arc"]
        self.assertEqual(nothing, "")
        self.assertRegex(quarter, r" 0 0 1 110\.00 60\.00$")
        self.assertIn(" 0 1 1 ", most, "more than half: the long way round")
        self.assertTrue(whole)

    def test_a_body_is_drawn_from_its_scan(self):
        self.assertEqual(self.r["kind"], ["bands", "bands", "mottled", "plain", "plain"])
        unknown, thin, thick = self.r["air"]
        self.assertTrue(thin["h"] < unknown["h"] < thick["h"] and thin["k"] < thick["k"], self.r["air"])

    def test_rings_by_class_and_mass(self):
        self.assertEqual(self.r["cls"], ["metallic", "metalrich", "icy", "metalrich", ""])
        light, heavy, unknown, metal, odd = self.r["ring"]
        self.assertLess(light["density"], heavy["density"])
        self.assertTrue(light["density"] < unknown["density"] < heavy["density"])
        self.assertEqual([light["colour"], metal["colour"], odd["colour"]],
                         [self.r["colours"][k] for k in ("icy", "metallic", "other")])


class TestSources(unittest.TestCase):
    def test_every_theme_has_its_own_display(self):
        """The themes differ in shape, not only in colour: each sets the display's page of its own."""
        css = (VIEWS.parent.parent / "css" / "fis.css").read_text(encoding="utf-8")
        for theme in ("standard", "console", "bridge", "industrial", "station", "next"):
            rule = re.search(r'(?s):root\[data-theme="%s"\] \.disp-page \{(.*?)\}' % theme, css)
            self.assertIsNotNone(rule, theme)
            self.assertIn("border", rule.group(1), theme)

    def test_the_tank_gets_the_cost_of_a_full_jump(self):
        from fis import flowdisplay
        page = flowdisplay.page_fuel({"fuel": {"main": 20.0, "capacity": 32.0, "jumps_left": 4, "jump_t": 5.0}})
        self.assertEqual(page["fuel"]["jump_t"], 5.0)
        self.assertIsNone(flowdisplay.page_fuel({"fuel": {}})["fuel"]["jump_t"])


if __name__ == "__main__":
    unittest.main()
