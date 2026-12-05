# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""HZ2 (user 05.12.): the SYSTEM map marks the stars with jet cones -
neutron stars and white dwarfs only - with a hazard ring and draws NO
direction: which way the cones point is not in the game data (checked in
the game at Col 132 Sector UT-Z d12, nothing to compare a direction with)."""

import os
import unittest

from fis import jetcone

FIS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(FIS, *parts), encoding="utf-8") as f:
        return f.read()


class Row(dict):
    def keys(self):
        return list(super().keys())


class JetMark(unittest.TestCase):
    def test_only_neutron_stars_and_white_dwarfs(self):
        self.assertEqual((jetcone.jet("neutron"), jetcone.jet("white_dwarf")), ("neutron", "white_dwarf"))
        for k in (None, "black_hole", "", "G"):
            self.assertIsNone(jetcone.jet(k))

    def test_payload_per_star_class(self):
        from fis import model
        got = {cls: model._jet(Row(kind="Star", star_type=cls))
               for cls in ("N", "DA", "DAV", "D", "H", "SupermassiveBlackHole", "K", "A_BlueWhiteSuperGiant")}
        self.assertEqual(got, {"N": "neutron", "DA": "white_dwarf", "DAV": "white_dwarf", "D": "white_dwarf",
                               "H": None, "SupermassiveBlackHole": None, "K": None,
                               "A_BlueWhiteSuperGiant": None})
        self.assertIsNone(model._jet(Row(kind="Planet", star_type="N")))
        self.assertIn('"jet": _jet(r)', _read("fis", "model.py"))

    def test_no_direction_is_drawn(self):
        js = _read("web", "js", "views", "scene.js")
        self.assertIn("drawJets(ctx2d, scene, screen)", js)
        for gone in ("axis", "jetCones", "toScene(b.jet"):
            self.assertNotIn(gone, js.split("function drawJets")[1].split("export function drawOverlay")[0])
            self.assertNotIn("b.jet." + gone, js)
        self.assertIn('jet: b.jet === "neutron" || b.jet === "white_dwarf" ? b.jet : null', js)
        self.assertNotIn(".kind", js.split("function drawJets")[1].split("export function drawOverlay")[0])
        self.assertIn("if (j !== kind", _read("web", "js", "views", "tactical.js"))
        self.assertNotIn("i18n.js", js)     # test_scene runs scene.js under Node with ui.js only
        tac = _read("web", "js", "views", "tactical.js")
        self.assertIn("jet cones – direction not in the game data", tac)
        self.assertNotIn("spin axis", tac)


if __name__ == "__main__":
    unittest.main()
