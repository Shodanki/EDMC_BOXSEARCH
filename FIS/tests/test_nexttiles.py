# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6 (user 22.12.2026): BRIEFING without a target shows the three best hops
(nexttiles.js), ATLAS stands side by side on a wide screen, and the SYSTEM
overview looks at the bodies, not at the arrival star (scene.js)."""
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"
NODE = shutil.which("node")

TILES = r"""
import fs from "fs";
const src = fs.readFileSync(process.argv[2] + "/nexttiles.js", "utf8").replace(/^import .*$/gm, "").replace(/^export /gm, "");
const calls = [];
let answer = null, fail = false;
const pre = `const {el, fmt, frame, hbar, copyText, t, N_, getJSON} = globalThis.X;`;
const node = (cls, kids) => ({ cls, kids: kids.flat().filter(Boolean) });
const text = (n) => typeof n === "string" ? n : (n.text || "") + (n.kids || []).map(text).join("|");
globalThis.X = { fmt: (v, d) => Number(v).toFixed(d), t: (s, p) => s.replace(/\{(\w+)\}/g, (_, k) => p[k]), N_: (s) => s,
  copyText: () => 0, hbar: (l, v) => ({ text: l + Math.round(v) }), frame: (title, tag, kids) => ({ text: title + "|" + tag + "|", ...node("frame", kids) }),
  el: (tag, a = {}, ...k) => ({ text: a.text, ...node(a.class, k) }),
  getJSON: (u) => { calls.push(u); return fail ? Promise.reject(new Error("x")) : Promise.resolve(answer); } };
const m = new Function(pre + src + "; return { hopKey, loadHops, topHops, hopTiles, forgetHops };")();
const row = (n, x) => ({ name: n, ly: 10, level: "known", odds: { p: 30 }, ...x });
const out = {};
const ans = { from: "Here", range_ly: 18.45, rows: [row("Dead", { dead_end: true }), row("A"), row("Far", { beyond_panel: true }), row("B"), row("C"), row("D")] };
out.top = m.topHops(ans, "Here").map((h) => h.name);
out.other = m.topHops(ans, "Elsewhere");
out.none = [m.topHops(null, "Here"), m.topHops(ans, null)];
const live = { system: { name: "Here" }, fuel: { main: 31.2 }, status: { cargo: 12 } };
const k = m.hopKey(live, { visited: 3 }, false);
out.same = k === m.hopKey({ ...live, fuel: { main: 31.4 }, status: { cargo: 14 } }, { visited: 3 }, false);
out.differs = [m.hopKey({ ...live, system: { name: "B" } }, { visited: 3 }, false), m.hopKey(live, { visited: 4 }, false), m.hopKey(live, { visited: 3 }, true),
  m.hopKey({ ...live, status: { cargo: 322 } }, { visited: 3 }, false), m.hopKey({ ...live, fuel: { main: 8 } }, { visited: 3 }, false)].every((x) => x !== k);
out.empty = m.hopKey(null, null, false).length > 0;
const swept = (o) => m.hopKey(live, { visited: 3 }, false, { due: 4, selected: 0, last: null, next: null, ...o });
out.sweep = [swept({}) === swept({ selected: 2 }), swept({}) !== swept({ due: 0, last: { here: true } })];
const tick = () => new Promise((r) => setTimeout(r, 0));
let done = 0;
answer = ans;
m.loadHops("1", () => done++); m.loadHops("1", () => done++); await tick();
out.once = [calls.length, done];
out.frame = text(m.hopTiles("Here", () => "why", false));
out.gone = m.hopTiles("Elsewhere", () => "why", false);
answer = { ...ans, fuel_stop: { name: "Scoop", dist: 7.04 } };
m.loadHops("2", () => done++); await tick();
out.fuel = text(m.hopTiles("Here", () => "why", false));
fail = true; m.loadHops("3", () => done++); await tick();
fail = false; m.loadHops("3", () => done++); await tick();
out.again = [calls.length, done];
m.forgetHops(); m.loadHops("3", () => done++); await tick();
out.marked = [calls.length, done];
answer = { from: "Here", range_ly: 18, rows: [row("Dead", { dead_end: true })], fuel_stop: { name: "Port", dist: 6, station: "Hub", pad: "L" } };
m.loadHops("4", () => done++); await tick();
out.stopOnly = text(m.hopTiles("Here", () => "why", false));
out.stopGone = m.hopTiles("Elsewhere", () => "why", false);
console.log(JSON.stringify(out));
"""

SCENE = r"""
import fs from "fs";
const code = fs.readFileSync(process.argv[2] + "/scene.js", "utf8").replace(/^import .*ui\.js";$/m, 'const fixLabel = (x) => x, C = {}, alpha = () => "";');
fs.writeFileSync(process.argv[3] + "/scene.mjs", code);
const { buildScene } = await import(new URL("file:///" + (process.argv[3] + "/scene.mjs").replace(/\\/g, "/")).href);
const b = (id, kind, pos, r) => ({ body_id: id, short: "b" + id, name: "b" + id, kind, pos, ppos: id ? [0, 0, 0] : null, parent_id: id ? 0 : null,
  radius_km: r, group: id ? "b" + id : null, moon: false, rings: [], colour: "metal", orbit: null, pole: null, flags: {} });
const len = (p) => Math.hypot(...p), out = {};
for (const mode of ["log", "lin"]) {
  const s = buildScene({ bodies: [b(0, "Star", [0, 0, 0], 4e5), b(1, "Planet", [-1100, 10, 300], 6000), b(2, "Planet", [-2700, -20, 500], 9000)] }, mode);
  const far = Math.max(...s.bodies.map((x) => len(x.p.map((v, k) => v - s.whole.c[k]))));
  out[mode] = { centre: s.whole.c, r: s.whole.r, far, extent: s.extent };
}
out.empty = buildScene({ bodies: [] }, "log").whole;
console.log(JSON.stringify(out));
"""


def run(script):
    with tempfile.TemporaryDirectory() as d:
        js = pathlib.Path(d, "run.mjs")
        js.write_text(script, encoding="utf-8")
        res = subprocess.run([NODE, str(js), str(WEB / "js" / "views"), d], capture_output=True, text=True, encoding="utf-8", timeout=60)
        if res.returncode:
            raise AssertionError(res.stderr)
        return json.loads(res.stdout)


@unittest.skipUnless(NODE, "Node not installed")
class NextTiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run(TILES)

    def test_the_three_best_hops_with_a_way_on(self):
        self.assertEqual(self.out["top"], ["A", "B", "C"])

    def test_never_the_hops_of_another_system(self):
        self.assertEqual((self.out["other"], self.out["none"], self.out["gone"]), ([], [[], []], None))

    def test_asked_once_until_something_changes(self):
        self.assertEqual(self.out["once"], [1, 1])
        self.assertTrue(self.out["same"], "a little fuel or a few limpets are no new question")
        self.assertTrue(self.out["differs"], "place, visits, journals, hold and tank are")
        self.assertTrue(self.out["empty"])

    def test_a_sweep_and_a_permit_mark_ask_again(self):
        self.assertEqual(self.out["sweep"], [True, True], "a selection is no sweep; a sweep changes what is left")
        self.assertEqual(self.out["marked"], [5, 4], "after an own permit mark")

    def test_the_fuel_stop_shows_without_a_hop(self):
        self.assertIn("FUEL STOP Port · 6.0 ly · Hub · L pad", self.out["stopOnly"])
        self.assertIsNone(self.out["stopGone"], "never the one of another system")

    def test_a_failed_answer_is_asked_again(self):
        self.assertEqual(self.out["again"], [4, 3])

    def test_the_fuel_stop_comes_first(self):
        self.assertNotIn("FUEL STOP", self.out["frame"])
        self.assertIn("NEXT HOP|within", self.out["frame"])
        self.assertLess(self.out["fuel"].index("FUEL STOP Scoop"), self.out["fuel"].index("A|10.0 ly"))


@unittest.skipUnless(NODE, "Node not installed")
class SystemOverview(unittest.TestCase):
    """All planets on one side of the star: the map's middle is theirs and the star's together."""

    @classmethod
    def setUpClass(cls):
        cls.out = run(SCENE)

    def test_the_middle_of_the_bodies(self):
        for mode in ("log", "lin"):
            o = self.out[mode]
            self.assertLess(o["centre"][0], 0, mode)
            self.assertLess(o["r"], o["extent"], mode + ": closer than from the star")
            self.assertGreaterEqual(o["r"] + 1e-9, o["far"], mode + ": every body inside")

    def test_no_body_no_error(self):
        self.assertEqual(self.out["empty"], {"c": [0, 0, 0], "r": 6})


class Wiring(unittest.TestCase):
    def read(self, *parts):
        return WEB.joinpath(*parts).read_text(encoding="utf-8")

    def test_the_briefing_asks_only_when_open_and_without_a_target(self):
        self.assertIn("if (!tg && !root.hidden) loadHops(", self.read("js", "views", "briefing.js"))

    def test_the_room_has_the_chart_of_here_and_ends_in_2d(self):
        js = self.read("js", "views", "galaxy.js")
        room = js[js.index("async function goRoom()"):js.index("async function setMode(m)")]
        self.assertIn("\n  await loadChart();", room, "also with the layer off: you may have jumped since")
        self.assertIn('if (m !== "3d" && g3 && g3.inRoom()) g3.room(false);', js)

    def test_the_milky_way_shader_has_no_power_of_a_negative(self):
        self.assertNotIn("pow(", self.read("js", "views", "starchart3d.js"))

    def test_a_called_page_shows_its_colour_in_every_theme(self):
        """Audit 24.12.2026: the themes' own page frames won over the alarm colour."""
        import re
        css = re.sub(r"/\*.*?\*/", "", self.read("css", "fis.css"), flags=re.S)

        def weight(sel):
            return sel.count(":root") + sel.count("[") + len(re.findall(r"\.[a-z]", sel))
        frames, calls = [], []
        for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            for sel in (s.strip() for s in m[1].split(",")):
                if sel.endswith((".disp-page", ".disp-called")) and re.search(r"(^|[; ])(border(-color)?|box-shadow) *:", m[2]):
                    (calls if sel.endswith(".disp-page.disp-called") else frames).append((sel, m[2]))
        self.assertGreater(len(frames), 5)
        top = max(weight(s) for s, _b in frames)
        self.assertEqual([s for s, b in calls if "border-color: var(--call)" in b and "data-theme" not in s], [":root:root .disp-page.disp-called"])
        self.assertTrue(all(weight(s) > top for s, _b in calls), (top, calls))
        for theme in [t for t in ("console", "next") if any(t in s and "border: 0" in b for s, b in frames)]:
            self.assertTrue([1 for s, b in calls if theme in s and "box-shadow" in b and "var(--call)" in b], theme + " has no border")

    def test_a_map_page_of_the_cockpit_display_never_scrolls(self):
        """24.12.2026: PLANET CLOSE was as high as its canvas, 77 px more than the page had (1000x700)."""
        css = self.read("css", "fis.css")
        grow = css.index(".disp-body > :first-child { flex: 1 0 auto; }")
        fit = css.index(".disp-body > :is(.disp-surface, .disp-sysmap, .disp-pad) { flex: 1 1 0; }")
        self.assertGreater(fit, grow, "of equal weight: the later rule counts")

    def test_the_labels_lie_on_the_map_with_two_pixels_per_dot(self):
        """24.12.2026: on a tablet the SYSTEM page's labels stood at twice their place."""
        self.assertIn(".disp-sysmap .tac-overlay { width: 100%; height: 100%; }", self.read("css", "fis.css"))

    def test_a_camera_moved_while_drawing_is_drawn(self):
        """24.12.2026: a cockpit display turned to portrait kept the labels of the landscape picture -
        the loop forgot that the frame it had just drawn had asked for another one."""
        js = self.read("js", "views", "render3d.js")
        draw = js[js.index("if (dirty && shown) {"):]
        self.assertLess(draw.index("dirty = false;"), draw.index("api.onFrame()"))

    def test_both_maps_use_the_middle(self):
        for name in ("render3d.js", "render2d.js"):
            self.assertIn("const w = scene.whole || { c: [0, 0, 0], r: scene.extent }", self.read("js", "views", name))

    def test_a_leg_shorter_than_its_label_has_none(self):
        self.assertIn('< 12 + 7.3 * (l.label || "").length && !l.isNext) continue;', self.read("js", "views", "scene.js"))

    def test_the_atlas_stands_side_by_side_only_on_a_wide_desktop(self):
        css = self.read("css", "fis.css")
        rule = css[css.index("/* 5.6 ATLAS on a wide screen"):]
        rule = rule[:rule.index("\n}\n")]
        self.assertIn("@media (min-width: 1400px)", rule)
        self.assertIn("body:not(.lay-tablet):not(.lay-phone)", rule, "AT1: never on tablet or phone (layout.js marks the body)")
        self.assertIn("const b = document.body;", self.read("js", "layout.js"))


if __name__ == "__main__":
    unittest.main()
