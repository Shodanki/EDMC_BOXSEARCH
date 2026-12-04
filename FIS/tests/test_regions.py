# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""SC3 (5.1.0) region outlines in GALAXY: the label names match the plugin's
own region lookup at known points (fix 5.2.0: names were one id off, Sol's
Inner Orion Spur showed as "Temple")."""

import importlib.util
import os
import sys
import unittest

from fis import regions

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RM_DIR = os.path.join(ROOT, "regionmap")

# (x, y, z) -> the codex region the game names there
KNOWN = [
    ((0.0, 0.0, 0.0), "Inner Orion Spur"),                                  # Sol
    ((25.21875, -20.90625, 25899.96875), "Galactic Centre"),                # Sagittarius A*
    ((-9530.5, -910.28125, 19808.125), "Inner Scutum-Centaurus Arm"),       # Colonia (as the region map has it)
]


def load_regionmap():
    if "regionmap" in sys.modules:
        return sys.modules["regionmap"]
    spec = importlib.util.spec_from_file_location("regionmap", os.path.join(RM_DIR, "__init__.py"),
                                                  submodule_search_locations=[RM_DIR])
    mod = importlib.util.module_from_spec(spec)
    sys.modules["regionmap"] = mod
    spec.loader.exec_module(mod)
    return mod


@unittest.skipUnless(os.path.isdir(RM_DIR), "plugin regionmap not beside FIS")
class RegionNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rm = load_regionmap()
        regions._CACHE.clear()
        cls.out = regions.cached(cls.rm)

    def test_lookup_knows_the_points(self):
        for (x, y, z), name in KNOWN:
            self.assertEqual(self.rm.find_region(x, y, z)[1], name)

    def test_names_follow_the_region_ids(self):
        for (x, y, z), name in KNOWN:
            rid = self.rm.find_region(x, y, z)[0]
            self.assertEqual(self.out["names"][str(rid)], name)
        self.assertNotIn("0", self.out["names"])
        self.assertEqual(len(self.out["names"]), 42)

    def test_outline_grid_has_the_region_at_the_point(self):
        out = self.out
        for (x, _y, z), name in KNOWN:
            i, j = round((x - out["x0"]) / out["step"]), round((z - out["z0"]) / out["step"])
            row, k, rid = out["rows"][j], 0, None
            for n in range(0, len(row), 2):
                if i < k + row[n + 1]:
                    rid = row[n]
                    break
                k += row[n + 1]
            self.assertEqual(out["names"][str(rid)], name)


if __name__ == "__main__":
    unittest.main()
