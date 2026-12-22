# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""PLANET INFO situation scan (user 20.12.2026): a small globe in the middle
that turns by itself and takes no input, with every known point; the figures
left and right of it. Stars keep their datasheet."""

import os
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js", "views")


def _read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as fh:
        return fh.read()


class PlanetScanTest(unittest.TestCase):
    def test_the_globe_turns_and_takes_no_input(self):
        js = _read("planet3d.js")
        self.assertIn("export function createGlobe(box, opts = {}) {", js)
        self.assertIn('if (opts.spin) renderer.domElement.style.pointerEvents = "none";', js)
        self.assertIn("if (opts.spin) controls.enabled = false;", js)
        self.assertIn('const spin = !!opts.spin && !matchMedia("(prefers-reduced-motion: reduce)").matches;', js)
        self.assertIn("const SPIN = (2 * Math.PI) / 40000", js)            # one turn in 40 s
        self.assertIn("if (flying || moved || spun) kick();", js)
        self.assertIn("if (!seen) { spinAt = 0; return; }", js)            # hidden: no frames

    def test_planets_get_the_scan_stars_the_datasheet(self):
        js = _read("planet.js")
        self.assertIn('const scan = b.kind !== "Star" && !noGround(b);', js)            # 5.6: a ring has no globe
        self.assertIn('frame(scan ? t("SITUATION SCAN") : t("DATASHEET")', js)
        self.assertIn("scan ? [head, scanFrame(ctx, b, [...tiles.children], extra, seen)] : [head, tiles, ...extra, ...seen]", js)
        self.assertIn("if (scan) { root.append(sec.datasheet); delete sec.datasheet; }", js)

    def test_the_scan_keeps_to_a_third_of_the_screen(self):
        """User 20.12.2026: the scan wasted room - a 340 px globe with the tiles
        in its top third and the orbit, DSS, visit and data lines below it all.
        Now the lines stand under the tiles in the side columns, the globe is
        at most 210 px and its caption folds behind "?"."""
        js = _read("planet.js")
        self.assertIn('side(tiles.slice(0, half), notesLeft, "left")', js)
        self.assertIn('side(tiles.slice(half), notesRight, "right")', js)
        self.assertIn('el("div", { class: "tiles" }, ...list), ...notes);', js)
        self.assertIn(': helpText(t("known points: your landings, finds and marks - positions only from the ground"))', js)
        with open(os.path.join(os.path.dirname(WEB), "..", "css", "fis.css"), encoding="utf-8") as fh:
            css = fh.read()
        self.assertIn("minmax(0, 1fr) minmax(150px, 210px) minmax(0, 1fr)", css)
        self.assertIn("aspect-ratio: 1 / 1; max-width: 210px;", css)
        self.assertNotIn(".pl-scan-side.tiles", css)

    def test_one_globe_for_the_page(self):
        js = _read("planet.js")
        self.assertIn("scanGlobe = mod.createGlobe(scanGlobeBox(), { spin: true });", js)
        self.assertIn("if (key === scanKey) { scanGlobe.redraw(); return; }", js)   # the same body: no new fetch
        self.assertIn("if (scanKey === key) scanGlobe.setData(d);", js)              # a late answer is dropped
        self.assertIn('new URLSearchParams(location.search).has("2d") || !hasWebGL()', js)


if __name__ == "__main__":
    unittest.main()
