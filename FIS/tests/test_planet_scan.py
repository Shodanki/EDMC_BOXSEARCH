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
        self.assertIn('const scan = b.kind !== "Star";', js)
        self.assertIn('frame(scan ? t("SITUATION SCAN") : t("DATASHEET")', js)
        self.assertIn("scan ? [head, scanFrame(ctx, b, [...tiles.children]), ...extra] : [head, tiles, ...extra]", js)
        self.assertIn("if (scan) { root.append(sec.datasheet); delete sec.datasheet; }", js)

    def test_one_globe_for_the_page(self):
        js = _read("planet.js")
        self.assertIn("scanGlobe = mod.createGlobe(scanGlobeBox(), { spin: true });", js)
        self.assertIn("if (key === scanKey) { scanGlobe.redraw(); return; }", js)   # the same body: no new fetch
        self.assertIn("if (scanKey === key) scanGlobe.setData(d);", js)              # a late answer is dropped
        self.assertIn('new URLSearchParams(location.search).has("2d") || !hasWebGL()', js)


if __name__ == "__main__":
    unittest.main()
