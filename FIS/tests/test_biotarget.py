# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""BZ1 + BZ2 (5.2.0): a targeted search for a species learnt from the
landable planets on this PC, and the BRIEFING's "suited for valuable bio"."""

import json
import os
import sqlite3
import tempfile
import unittest

from fis import biotarget
from fis.config import Config
from fis.data import Database
from tests import fixtures as fx

ST = json.dumps([{"species": "Stratum Tectonicas", "genus": "Stratum"}])
VALUES = {"Stratum Tectonicas": {"value": 19_010_800, "bonus": 0}, "Bacterium Aurasus": {"value": 1_000_000, "bonus": 0}}


def _bodies():
    """Systems 1-4: K stars, HMC thin-oxygen planets - Stratum on 3 of 4;
    systems 5-8: M stars, icy bodies without it; 9: a K system whose HMC
    planet nobody sampled yet; 10: unknown bodies, F star."""
    sys_rows, body_rows = [], []
    for i in range(1, 9):
        k = i <= 4
        sys_rows.append(("Sys %d" % i, 4000000 + i, float(10 * i), 0.0, 0.0, 30, "K" if k else "M", 1, "journal"))
        body_rows.append((4000000 + i, 1, "Sys %d 1" % i, "Planet", "High metal content body" if k else "Icy body",
                          1, 1, "Oxygen" if k else "None", "Stratum" if (k and i != 4) else "",
                          ST if (k and i != 4) else None))
    sys_rows.append(("Sys 9", 4000009, 95.0, 0.0, 0.0, 30, "K", 0, "edsm"))
    body_rows.append((4000009, 2, "Sys 9 2", "Planet", "High metal content body", 1, 0, "Oxygen", "", None))
    sys_rows.append(("Sys 10", 4000010, 300.0, 0.0, 0.0, 30, "F", 0, "edsm"))
    return sys_rows, body_rows


class BioTargetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()
        cls.tmp = tempfile.mkdtemp(prefix="fis-biot-")
        path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        cx = sqlite3.connect(path)
        cx.execute("DELETE FROM bodies")
        sys_rows, body_rows = _bodies()
        cx.executemany("INSERT INTO systems (name,id64,x,y,z,quality,star_class,visited,sources) VALUES "
                       "(?,?,?,?,?,?,?,?,?)", sys_rows)
        cx.executemany("INSERT INTO bodies (sys_id64, body_id, name, kind, planet_class, landable, sig_bio, atmo_type, "
                       "genuses, bio_species) VALUES (?,?,?,?,?,?,?,?,?,?)", body_rows)
        cx.commit()
        cx.close()
        cls.db = Database(path)

    def test_targets_valuable_first(self):
        t = biotarget.targets(self.db, VALUES)
        self.assertEqual(t[0], {"name": "Stratum Tectonicas", "planets": 3, "value": 19_010_800})
        self.assertIn("Bacterium Aurasus", [x["name"] for x in t])          # sold once, never seen here

    def test_search_learns_where_it_fits(self):
        r = biotarget.search(self.db, "Stratum Tectonicas", pos=(0.0, 0.0, 0.0))
        self.assertEqual((r["found"], r["planets"]), (3, 9))
        pair = r["fits"]["pair"][0]
        self.assertEqual((pair["key"], pair["found"], pair["n"]), (["High metal content body", "Oxygen"], 3, 5))
        self.assertEqual(r["fits"]["star"][0]["key"], "K")
        names = [s["system"] for s in r["systems"]]
        self.assertEqual(names[:2], ["Sys 4", "Sys 9"])                    # same chance, nearer first
        s9 = r["systems"][1]
        self.assertEqual((s9["p"], s9["n"], s9["basis"], s9["ly"], s9["visited"]), (60.0, 5, "pair", 95.0, False))
        self.assertNotIn("Sys 5", names)                                   # icy: never found there
        self.assertEqual([s["system"] for s in biotarget.search(self.db, "Stratum", (0.0, 0.0, 0.0), radius=50)["systems"]],
                         ["Sys 4"])                                         # genus works too; radius holds

    def test_briefing_suited_for_valuable_bio(self):
        v = biotarget.briefing(self.db, 4000009, "K", VALUES)
        self.assertEqual((v["p"], v["n"], v["species"]), (60.0, 5, "Stratum Tectonicas"))
        self.assertEqual(v["why"], "Stratum Tectonicas on a Sys 9 2")
        self.assertEqual(biotarget.briefing(self.db, 4000001, "K", VALUES)["why"], "already found there")
        by_star = biotarget.briefing(self.db, 4000099, "K", VALUES)              # no bodies known: by the star
        self.assertEqual((by_star["basis"], by_star["p"], by_star["n"]), ("star", 60.0, 5))
        self.assertEqual(biotarget.briefing(self.db, 4000010, "F", VALUES)["why"], "too little learnt for this star class")
        self.assertIn("no own sale", biotarget.briefing(self.db, 4000009, "K", {})["why"])


if __name__ == "__main__":
    unittest.main()
