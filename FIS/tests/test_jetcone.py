# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""HZ2 (user 05.12.): the jet-cone axis of a neutron star / white dwarf in
the SYSTEM map - the orbit normal when the axial tilt is 0, no direction
for any other tilt. Fixture: the journal's star A (N) of a real system,
BodyID 1, around barycentre 0."""

import math
import os
import unittest

from tests import fixtures as fx

from fis.config import Config
from fis import jetcone

FIS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Scan of 05.12.: AxialTilt 0.0, OrbitalInclination -38.527, AscendingNode
# -146.462, Periapsis 13.43, Parents [{"Null": 0}]
INC, NODE, PERI = -38.527, -146.462, 13.43


def _sysroute():
    cfg = Config()
    cfg.plugin_dir = fx.PLUGIN_DIR
    cfg.use_plugin_path()
    from fis import model
    return model.plugin().sysroute


def _expected_normal(inc, node):
    """Rz(-node) * Rx(inc) * (0, 0, 1), by hand."""
    i, n = math.radians(inc), math.radians(-node)
    y, z = -math.sin(i), math.cos(i)
    return (-math.sin(n) * y, math.cos(n) * y, z)


class JetAxis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sr = _sysroute()

    def system(self, tilt=0.0, orbit=True):
        sr = self.sr
        bary = sr.Body(0, "Demo Neutron", kind="BaryCentre")
        star = sr.Body(1, "Demo Neutron A", kind="Star", parent_id=0, tilt=tilt,
                       orbit=(2.0e9, 0.1, INC, PERI, NODE, 0.0, None, 0.0) if orbit else None)
        bodies = {0: bary, 1: star}
        sr.resolve_positions(bodies)
        return star

    def test_tilt_zero_takes_the_orbit_normal(self):
        star = self.system()
        j = jetcone.jet(self.sr, star, "neutron", 0.0)
        self.assertEqual(j["from"], "orbit")
        self.assertTrue(j["approx"])
        for got, want in zip(j["axis"], _expected_normal(INC, NODE)):
            self.assertAlmostEqual(got, want, places=3)
        # the periapsis turns in the plane, never the normal
        self.assertAlmostEqual(math.hypot(*j["axis"]), 1.0, places=3)

    def test_tilt_known_but_not_zero_draws_no_direction(self):
        star = self.system(tilt=0.4)
        j = jetcone.jet(self.sr, star, "neutron", 0.4)
        self.assertIsNone(j["axis"])
        self.assertEqual(j["why"], "tilt")

    def test_no_tilt_in_the_scan(self):
        j = jetcone.jet(self.sr, self.system(), "white_dwarf", None)
        self.assertIsNone(j["axis"])
        self.assertEqual(j["why"], "no_tilt")

    def test_star_without_own_orbit_takes_the_reference_normal(self):
        star = self.system(orbit=False)
        j = jetcone.jet(self.sr, star, "white_dwarf", 0.0)
        self.assertEqual((j["axis"], j["from"]), ([0.0, 0.0, 1.0], "reference"))

    def test_only_neutron_stars_and_white_dwarfs(self):
        star = self.system()
        self.assertIsNone(jetcone.jet(self.sr, star, None, 0.0))
        self.assertIsNone(jetcone.jet(self.sr, star, "black_hole", 0.0))

    def test_payload_and_view_wiring(self):
        from fis import model
        star = self.system()
        row = {"kind": "Star", "star_type": "N", "axial_tilt": 0.0}

        class Row(dict):
            def keys(self):
                return list(super().keys())
        self.assertEqual(model._jet(self.sr, star, Row(row))["kind"], "neutron")
        self.assertIsNone(model._jet(self.sr, star, Row(row, star_type="G")))
        self.assertIsNone(model._jet(self.sr, star, Row(row, kind="Planet")))
        with open(os.path.join(FIS, "fis", "model.py"), encoding="utf-8") as f:
            self.assertIn('"jet": _jet(sr, b, r)', f.read())
        with open(os.path.join(FIS, "web", "js", "views", "scene.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("drawJets(ctx2d, scene, screen, project)", js)
        self.assertIn('"~"', js)
        self.assertNotIn("i18n.js", js)     # test_scene runs scene.js under Node with ui.js only
        with open(os.path.join(FIS, "web", "js", "views", "tactical.js"), encoding="utf-8") as f:
            self.assertIn("jetLines(sys, f.id.slice(4), rows, jetSeen)", f.read())


if __name__ == "__main__":
    unittest.main()
