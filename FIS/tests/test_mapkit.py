# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6 (user 22.12.2026): the shared drawing parts of the GALAXY maps
(mapkit.js) - names that lie neither on each other nor on a line, the outline
of a survey - and the next hops on the map."""

import json
import pathlib
import re
import shutil
import subprocess
import unittest

VIEWS = pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "views"

RUN = r"""
import fs from "fs";
const src = fs.readFileSync(process.argv[2] + "/mapkit.js", "utf8").replace(/^import .*$/gm, "").replace(/^export /gm, "");
const m = new Function("C", "alpha", src + "; return { labels, crosses, boxelEdges };")({ dim: "dim" }, () => "");
// a canvas that notes where a name is written: 6 px a letter
const put = (fill, W = 400, H = 300) => {
  const out = {}, g = new Proxy({}, { get: (o, k) => k === "measureText" ? (s) => ({ width: s.length * 6 })
    : k === "fillText" ? (s, x, y) => { out[s] = [x, y, x + s.length * 6, y]; } : () => {}, set: () => true });
  const lab = m.labels(g, W, H); fill(lab); return { n: lab.draw(), out };
};
const cube = (x, status = "open") => ({ x, y: 0, z: 0, status }), count = (o) => Object.values(o).reduce((n, p) => n + p.length / 6, 0);
const one = m.boxelEdges([cube(0)], 10), two = m.boxelEdges([cube(0), cube(10, "closed")], 10);
const block = []; for (const x of [0, 10]) for (const y of [0, 10]) for (const z of [0, 10]) block.push({ x, y, z, status: "open" });
const eight = m.boxelEdges(block, 10);
console.log(JSON.stringify({
  plain: put((l) => l.add(100, 100, "abc")),
  same: put((l) => { l.add(100, 100, "low", { rank: 1 }); l.add(100, 100, "high", { rank: 5 }); }),
  line: put((l) => { l.line(100, 100, 300, 100); l.add(100, 100, "abc"); }),
  star: put((l) => { for (const [x, y] of [[1, 0], [-1, 0], [0, -1], [0, 1]]) l.line(200, 150, 200 + 300 * x, 150 + 300 * y); l.add(200, 150, "abc"); }),
  edge: put((l) => l.add(395, 100, "abc")),
  outside: put((l) => l.add(900, 100, "abc")),
  full: put((l) => { l.block(0, 0, 400, 300); l.add(100, 100, "no"); l.add(100, 100, "yes", { must: true }); }),
  empty: put((l) => { l.add(100, 100, null); l.add(100, 100, ""); }),
  crosses: [m.crosses([0, 5, 20, 5], [5, 0, 10, 10]), m.crosses([0, 20, 20, 20], [5, 0, 10, 10]), m.crosses([0, 0, 4, 4], [5, 0, 10, 10]),
            m.crosses([7, 5, 7, 5], [5, 0, 10, 10])],
  edges: [count(one.hull), count(one.inner), count(two.hull), count(two.inner), count(eight.hull), count(eight.inner)],
  status: Object.keys(two.inner) }));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class MapkitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run(["node", "--input-type=module", "-", str(VIEWS)], input=RUN, capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
        assert r.returncode == 0, r.stderr
        cls.r = json.loads(r.stdout)

    def test_a_free_name_stands_right_of_its_point(self):
        self.assertEqual(self.r["plain"]["out"]["abc"], [109, 100, 127, 100])

    def test_two_names_at_one_point_both_readable(self):
        out = self.r["same"]["out"]
        self.assertEqual(self.r["same"]["n"], 2)
        self.assertGreater(out["high"][0], 100, "the higher rank takes the first place")
        self.assertLess(out["low"][2], 100, "the other one steps aside")

    def test_a_name_leaves_the_line(self):
        self.assertLess(self.r["line"]["out"]["abc"][2], 100, "the line goes right, the name left")
        x0, y, x1, _ = self.r["star"]["out"]["abc"]
        self.assertTrue(x0 > 200 or x1 < 200, "between the lines of a cross")
        self.assertNotEqual(y, 150)

    def test_the_edge_and_a_full_map(self):
        self.assertLess(self.r["edge"]["out"]["abc"][2], 395, "never past the edge")
        self.assertEqual(self.r["outside"]["n"], 0)
        self.assertEqual(list(self.r["full"]["out"]), ["yes"], "only the best hop is written over things")
        self.assertEqual(self.r["empty"]["n"], 0)

    def test_line_meets_box(self):
        self.assertEqual(self.r["crosses"], [True, False, False, True])

    def test_only_the_outline_of_a_survey(self):
        """One cube 12 edges; two side by side 16 outside and 4 on flat faces; 2x2x2: its 6 inner
        edges are gone, 24 outside, 24 on flat faces."""
        self.assertEqual(self.r["edges"], [12, 0, 16, 4, 24, 24])
        self.assertEqual(self.r["status"], ["closed"], "a shared edge shows the further state")


class HopsOnTheMapTest(unittest.TestCase):
    def setUp(self):
        self.g2 = (VIEWS / "galaxy.js").read_text(encoding="utf-8")
        self.g3 = (VIEWS / "galaxy3d.js").read_text(encoding="utf-8")

    def test_the_layer_draws_in_2d_and_3d(self):
        self.assertIn("if (on.nexthop !== false && view.scale > 1.2) for (const h of hopRows()", self.g2)
        self.assertIn("hopsOverlay(g, lab, label, add);", self.g3)
        self.assertIn("i < HOP_TOP ? el(\"b\", { class: \"hop-no\", text: String(i + 1) })", self.g2,
                      "the list carries the map's numbers")

    def test_the_room_looks_at_the_first_hop(self):
        body = self.g3[self.g3.index("function firstLook()"):self.g3.index("function roomLook(")]
        self.assertIn("hooks.hops()[0]", body)
        self.assertIn(": chart.centroid;", body, "without one: where the known systems are")
        self.assertIn("ui.room = el(\"button\"", self.g2)

    def test_the_whole_corridor_sentence_only_in_the_tooltip(self):
        self.assertEqual(len(re.findall(r"corridorText\(", self.g2)), 2)            # its definition and label()
        self.assertIn('if (p.kind === "corridor") return corridorText(p.tg);', self.g2)

    def test_the_chart_follows_the_jump_range(self):
        self.assertIn("JSON.stringify([chartData, hop && hop.range_ly])", self.g2)


if __name__ == "__main__":
    unittest.main()
