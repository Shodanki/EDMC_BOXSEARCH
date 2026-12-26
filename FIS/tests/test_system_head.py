# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""The head of the SYSTEM page (check of 22.12.2026, Oochoxt CZ-J b56-0):
"37/19 bodies" counted belt clusters and rings against the game's own body
count, and the chip "in no database" stood on every known system - right
under "known: EDDiscovery, Spansh, EDSM". scene.js runs under Node;
skipped without it."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from fis import colony

VIEWS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js", "views")
NODE = shutil.which("node")
SCRIPT = r"""
import fs from "fs";
const code = fs.readFileSync(process.argv[2], "utf8")
  .replace(/^import .*ui\.js";$/m, 'const fixLabel = (x) => x, C = {}, alpha = () => "";');
fs.writeFileSync(process.argv[3], code);
const { bodyCount, dbNote } = await import(new URL("file:///" + process.argv[3].replace(/\\/g, "/")).href);
const { bodies, heads } = JSON.parse(fs.readFileSync(process.argv[4], "utf8"));
console.log(JSON.stringify({ count: bodyCount(bodies), notes: heads.map(dbNote) }));
"""
BODIES = ([{"kind": "Star"}] + [{"kind": "Planet"}] * 18 + [{"kind": "Other"}] * 18)
EDD = ["EDDiscovery", "Spansh", "EDSM"]


def _run(heads):
    with tempfile.TemporaryDirectory() as d:
        paths = [os.path.join(d, n) for n in ("run.mjs", "scene.mjs", "in.json")]
        with open(paths[0], "w", encoding="utf-8") as fh:
            fh.write(SCRIPT)
        with open(paths[2], "w", encoding="utf-8") as fh:
            json.dump({"bodies": BODIES, "heads": heads}, fh)
        r = subprocess.run([NODE, paths[0], os.path.join(VIEWS, "scene.js"), paths[1], paths[2]],
                           capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise AssertionError(r.stderr)
        return json.loads(r.stdout)


@unittest.skipUnless(NODE, "Node is not installed")
class HeadTest(unittest.TestCase):
    def test_only_stars_and_planets_count(self):
        self.assertEqual(_run([])["count"], 19)

    def test_no_database_only_where_none_knows_it(self):
        heads = [{"info_level": lv, "known_sources": src} for lv, src in (
            ("known", EDD), ("stub", ["Spansh"]), ("checked", EDD), ("checked", []), ("unchecked", []),
            ("inhabited", []), ("inhabited", EDD), (None, []), (None, EDD))]
        self.assertEqual(_run(heads)["notes"], ["", "stub", "proven", "none", "unchecked",
                                                "inhabited", "", "none", ""])


class CallerTest(unittest.TestCase):
    def test_the_page_uses_both(self):
        with open(os.path.join(VIEWS, "tactical.js"), encoding="utf-8") as fh:
            js = fh.read()
        self.assertTrue("bodyCount(sys.bodies)" in js and "dbNote(sys)" in js)
        self.assertIsNone(re.search(r"sys\.bodies\.length \+", js))

    def test_colony_rows_count_the_same(self):
        row = {"name": "Col 1", "id64": 5, "x": None, "y": None, "z": None, "quality": 0, "body_count": 19,
               "star_class": "M", "visited": 1}
        full = [dict(b, body_id=i, star_type="M", planet_class="Icy body", terraform="", landable=0, sig_bio=0,
                     sig_geo=0, ring_classes=None) for i, b in enumerate(BODIES)]
        c = colony.candidate(row, full, [])
        self.assertEqual((c["bodies"], c["scanned"]), (19, 19))


if __name__ == "__main__":
    unittest.main()
