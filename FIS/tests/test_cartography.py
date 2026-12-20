# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""STAR CHART NEARBY (5.6.0): systems by data level, gaps, unchecked boxels, flight order."""

import json
import os
import sqlite3
import tempfile
import unittest

from tests import fixtures as fx

from fis.config import Config
from fis.data import Database

YOU = (1000.0, -40.0, 1000.0)


class CartographyTest(unittest.TestCase):
    def setUp(self):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        from fis import cartography
        from fis.model import plugin
        self.ca = cartography
        self.pg = plugin().procgen
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "db.sqlite")
        cx = sqlite3.connect(self.path)
        cx.executescript("""
        CREATE TABLE systems (name TEXT, id64 INTEGER, x REAL, y REAL, z REAL, visited INTEGER,
            sources TEXT, star_class TEXT);
        CREATE TABLE bodies (sys_id64 INTEGER, body_id INTEGER, star_type TEXT);
        CREATE TABLE absent (name TEXT);
        CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE boxels (key TEXT);
        """)
        self.cx = cx

    def tearDown(self):
        self.cx.close()
        self.tmp.cleanup()

    def name_at(self, pos, mc, n2):
        """A real procedural name of the boxel at pos (mass code mc), number n2."""
        g = self.pg.boxel_index_of_coords(pos[0], pos[1], pos[2], mc)
        lab = self.pg.boxel_labels(g, mc)
        return self.pg.make_name(lab[0][0], mc, lab[0][1], n2)

    def add(self, name, pos, id64=None, visited=0, sources="edsm", star=None):
        self.cx.execute("INSERT INTO systems VALUES (?,?,?,?,?,?,?,?)",
                        (name, id64, pos[0], pos[1], pos[2], visited, sources, star))

    def test_levels_gaps_unchecked_and_suggestion(self):
        p = (YOU[0] + 3, YOU[1], YOU[2] + 4)                 # 5 ly away, mass code b
        a0, a2 = self.name_at(p, 1, 0), self.name_at(p, 1, 2)
        self.add(a0, p, 11, visited=1)
        self.add(a2, (p[0] + 1, p[1], p[2]), 12, sources="spansh,spansh_stub")
        self.add("Far Away", (YOU[0] + 90, YOU[1], YOU[2]), 13)
        self.cx.execute("INSERT INTO bodies VALUES (11, 0, 'K')")
        self.cx.execute("INSERT INTO absent VALUES (?)", (self.name_at(p, 1, 3),))   # proven absent: no gap
        self.cx.commit()
        out = self.ca.build(Database(self.path), {"name": "Here", "x": YOU[0], "y": YOU[1], "z": YOU[2]})
        self.assertEqual(out["radius"], self.ca.MAX_LY)                 # few known: the full radius
        lv = {s["n"]: (s["level"], s["star"]) for s in out["systems"]}
        self.assertEqual(lv, {a0: ("visited", "K"), a2: ("stub", None)})   # 90 ly away is outside
        gaps = {(g["n"], g["kind"]) for g in out["gaps"]}
        self.assertIn((self.name_at(p, 1, 1), "gap"), gaps)             # between 0 and 2
        self.assertNotIn(self.name_at(p, 1, 3), {g["n"] for g in out["gaps"]})   # absent, not a gap
        g = self.pg.boxel_index_of_coords(p[0], p[1], p[2], 1)
        self.assertFalse(any(u["mc"] == "b" and tuple(self.pg.boxel_index_of_coords(u["x"], u["y"], u["z"], 1)) == tuple(g)
                             for u in out["unchecked"]))                 # the known boxel is not "never checked"
        self.assertTrue(out["unchecked"])
        self.assertTrue(all(u["ly"] <= out["radius"] for u in out["unchecked"]))
        self.assertEqual(out["order"]["source"], "nearest")             # no flight list from the plugin
        self.assertTrue(out["order"]["points"])
        self.assertEqual(out["counts"]["visited"], 1)
        self.assertEqual(out["counts"]["stub"], 1)

    def test_known_siblings_far_off_are_no_gaps(self):
        """Audit 20.12.2026, P-2: an e boxel is 160 ly wide - its known systems beyond the chart's
        query cube were reported as gaps. Gaps of a boxel whose centre lies outside the chart go too."""
        g = self.pg.boxel_index_of_coords(YOU[0], YOU[1], YOU[2], 4)
        c = self.pg.boxel_center(g, 4)
        lab = self.pg.boxel_labels(g, 4)
        nm = [self.pg.make_name(lab[0][0], 4, lab[0][1], n2) for n2 in range(4)]
        self.add(nm[0], (c[0] + 2, c[1], c[2]), 31)
        self.add(nm[1], (c[0] + 75, c[1], c[2]), 32)          # same boxel, 75 ly off: outside the cube
        self.add(nm[3], (c[0] - 75, c[1], c[2]), 33)
        self.cx.commit()
        here = {"name": "Here", "x": c[0], "y": c[1], "z": c[2]}
        out = self.ca.build(Database(self.path), here)
        gaps = {(x["n"], x["kind"]) for x in out["gaps"] if x["mc"] == "e"}
        self.assertEqual(gaps, {(nm[2], "gap"), (self.pg.make_name(lab[0][0], 4, lab[0][1], 4), "after")})
        away = {"name": "Edge", "x": c[0] + 70, "y": c[1], "z": c[2]}    # the boxel centre 70 ly off
        self.add(self.pg.make_name(lab[0][0], 4, lab[0][1], 9), (c[0] + 69, c[1], c[2]), 34)
        self.cx.commit()
        out = self.ca.build(Database(self.path), away)
        self.assertGreater(70, out["radius"] - 0.01)
        self.assertFalse([x for x in out["gaps"] if x["mc"] == "e"], "drawn at a centre outside the chart")

    def test_a_surveyed_boxel_is_not_unchecked(self):
        at = {"name": "Here", "x": YOU[0], "y": YOU[1], "z": YOU[2]}
        before = self.ca.build(Database(self.path), at)["unchecked"]
        key = self.name_at(YOU, 0, 0).rsplit("-", 1)[0]            # the a boxel you are in
        self.cx.execute("INSERT INTO boxels VALUES (?)", (key,))
        self.cx.commit()
        after = self.ca.build(Database(self.path), at)["unchecked"]
        self.assertEqual(len(after), len(before) - 1)
        self.assertNotIn(self.name_at(YOU, 0, 0), {u["n"] for u in after})

    def test_a_surveyed_boxel_without_n1_is_not_unchecked(self):
        """Audit 20.12.2026, P-3: with n1 = 0 the name has no dash before n2 ("Sector ZO-A a0");
        cutting at the last dash gave "Sector ZO" and the surveyed boxel stayed "unchecked"."""
        z = next(z for z in range(-1300, 1300, 10)                  # an a boxel at its sector's z start
                 if self.pg.boxel_labels(self.pg.boxel_index_of_coords(YOU[0], YOU[1], YOU[2] + z, 0), 0)[0][1][2] == 0)
        g = tuple(self.pg.boxel_index_of_coords(YOU[0], YOU[1], YOU[2] + z, 0))
        sec, idx = self.pg.boxel_labels(g, 0)[0]
        self.assertEqual(self.pg.make_name(sec, 0, idx, 0).count("-"), 1)       # "Sector AB-C a0": n1 = 0
        c = self.pg.boxel_center(g, 0)
        at = {"name": "Here", "x": c[0], "y": c[1], "z": c[2]}
        before = self.ca.build(Database(self.path), at)["unchecked"]
        self.assertIn(self.pg.make_name(sec, 0, idx, 0), {u["n"] for u in before})
        self.cx.execute("INSERT INTO boxels VALUES (?)", (self.pg.boxel_key_of(sec, 0, idx),))
        self.cx.commit()
        after = self.ca.build(Database(self.path), at)["unchecked"]
        self.assertNotIn(self.pg.make_name(sec, 0, idx, 0), {u["n"] for u in after})

    def test_plugin_flight_list_wins(self):
        self.add("Somewhere", (YOU[0] + 1, YOU[1], YOU[2]), 21)
        rec = {"ts": "2026-12-20T12:00:00Z", "targets": [
            {"name": "T1", "kind": "new", "p": [1001.0, -40.0, 1002.0]},
            {"name": "No Pos", "kind": "gap", "p": None},
            {"name": "T2", "kind": "gap", "p": [1005.0, -41.0, 1000.0]}]}
        self.cx.execute("INSERT INTO meta VALUES ('flight_order', ?)", (json.dumps(rec),))
        self.cx.commit()
        out = self.ca.build(Database(self.path), {"name": "Here", "x": YOU[0], "y": YOU[1], "z": YOU[2]})
        self.assertEqual(out["order"]["source"], "plugin")
        self.assertEqual([p["n"] for p in out["order"]["points"]], ["T1", "T2"])

    def test_radius_and_no_position(self):
        self.assertEqual(self.ca.radius_for([1.0] * 10), self.ca.MAX_LY)
        self.assertEqual(self.ca.radius_for([5.0] * 200), self.ca.PANEL_LY)          # dense: the panel range
        self.assertEqual(self.ca.radius_for([float(i) for i in range(300)]), self.ca.MAX_LY)       # sparse: at most MAX_LY
        self.assertEqual(self.ca.radius_for([i * 0.3 for i in range(300)]), 44.7)
        self.assertIsNone(self.ca.build(Database(self.path), None)["you"])
        self.assertIsNone(self.ca.plugin_order({"flight_order": "not json"}))


if __name__ == "__main__":
    unittest.main()
