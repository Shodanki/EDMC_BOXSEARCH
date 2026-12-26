# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6.0: a star class is more than its first letter - "TTS" (T Tauri) is no T
dwarf, "AeBe" (Herbig) and "MS" cannot be scooped like an A or an M star."""

import json
import pathlib
import shutil
import subprocess
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from fis import colony, flowdisplay, model  # noqa: E402
from tests.fixtures import PLUGIN_DIR  # noqa: E402

if PLUGIN_DIR not in sys.path:          # as Config.use_plugin_path does: the scoop rule is the plugin's
    sys.path.append(PLUGIN_DIR)

CHART = HERE.parent / "web" / "js" / "views" / "starchart3d.js"
SCENE = HERE.parent / "web" / "js" / "views" / "scene.js"
NODE = """
const m = await import("data:text/javascript;base64," + (await import("node:fs")).readFileSync(%s).toString("base64"));
process.stdout.write(JSON.stringify(Object.fromEntries(
  ["TTS", "T", "AeBe", "A", "MS", "S", "M", "M_RedGiant", "C", "DA", "N", "H", ""].map((c) => [c, m.starOf(c)]))));
"""


def key(star_type):
    """The colour class SYSTEM draws a star in."""
    return model.colour_key({"kind": "Star", "star_type": star_type})


class StarColour(unittest.TestCase):
    def test_system_draws_a_t_tauri_star_as_a_star(self):
        self.assertEqual((key("TTS"), key("T")), ("star-tts", "star-t"))
        self.assertEqual((key("AeBe"), key("A")), ("star-aebe", "star-a"))
        self.assertEqual([key(c) for c in ("M_RedGiant", "K_OrangeGiant", "A_BlueWhiteSuperGiant")],
                         ["star-m", "star-k", "star-a"])
        self.assertEqual([key(c) for c in ("MS", "S", "CN", "W", None)], ["star-c"] * 3 + ["star-x"] * 2)
        self.assertEqual([key(c) for c in ("DA", "N", "H", "SupermassiveBlackHole")], ["star-remnant"] * 4)

    def test_every_star_class_has_a_colour(self):
        js = SCENE.read_text(encoding="utf-8")
        for c in "O B A F G K M L T Y TTS AeBe C W DA".split():
            self.assertIn('"%s":' % key(c), js)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_star_chart_knows_them_apart(self):
        r = subprocess.run(["node", "--input-type=module", "-e", NODE % json.dumps(str(CHART))],
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        s = json.loads(r.stdout)
        self.assertNotEqual(s["TTS"], s["T"], "a T Tauri star drawn as a brown dwarf")
        self.assertEqual(s["TTS"], s["AeBe"])
        self.assertNotEqual(s["AeBe"], s["A"])
        self.assertEqual((s["MS"], s["C"]), (s["S"], s["S"]))
        self.assertNotEqual(s["MS"], s["M"])
        self.assertEqual(s["M_RedGiant"], s["M"])


class Scoopable(unittest.TestCase):
    CASES = (("M", True), ("M_RedGiant", True), ("AeBe", False), ("MS", False), ("TTS", False), ("DA", False), (None, False))

    def test_next_jump_says_scoopable_only_where_a_scoop_works(self):
        for cls, want in self.CASES:
            page = flowdisplay.page_jump({"jump": {"name": "X", "star_class": cls}}, {})
            self.assertIs(page["jump"]["scoop"], want, cls)

    def test_a_colony_counts_a_scoopable_star_the_same_way(self):
        for cls, want in self.CASES:
            self.assertIs(colony.scoops(cls), want, cls)


if __name__ == "__main__":
    unittest.main()
