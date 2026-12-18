# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""EN1 (5.2.0): STATISTICS > LEARNING STATUS counts what "EDSM by name"
brought - requests, names, known with coordinates, name-only hits (flight
targets) and the last hit - from the plugin's table, read only; an older
table without the answer per name counts as unknown."""

import os
import sqlite3
import tempfile
import unittest

from fis import learn
from fis.data import Database

FIS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def make(path, new=True):
    cx = sqlite3.connect(path)
    if new:
        cx.execute("CREATE TABLE edsm_names (name TEXT PRIMARY KEY, expires_at REAL NOT NULL, "
                   "asked_at REAL, result TEXT)")
        rows = [("Demo A", 2000.0, 1000.0, "pos"), ("Demo B", 2000.0, 1000.0, "no"),
                ("Demo C", 3000.0, 2000.0, "name"), ("Demo D", 3000.0, 2000.0, "no"),
                ("Demo E", 1500.0, None, None)]
        cx.executemany("INSERT INTO edsm_names VALUES (?,?,?,?)", rows)
    else:
        cx.execute("CREATE TABLE edsm_names (name TEXT PRIMARY KEY, expires_at REAL NOT NULL)")
        cx.executemany("INSERT INTO edsm_names VALUES (?,?)", [("Demo A", 2000.0), ("Demo B", 2000.0)])
    cx.commit()
    cx.close()
    return Database(path)


class EdsmNames(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fis-en1-")

    def test_counts(self):
        out = learn.edsm_names(make(os.path.join(self.tmp, "a.sqlite")))
        self.assertEqual(out, {"requests": 3, "names": 5, "pos": 1, "name_only": 1, "no": 2, "unknown": 1,
                               "last_hit": 2000.0})

    def test_older_table_counts_as_unknown(self):
        out = learn.edsm_names(make(os.path.join(self.tmp, "b.sqlite"), new=False))
        self.assertEqual((out["requests"], out["names"], out["name_only"], out["unknown"], out["last_hit"]),
                         (1, 2, 0, 2, None))

    def test_no_table_no_row(self):
        path = os.path.join(self.tmp, "c.sqlite")
        sqlite3.connect(path).close()
        self.assertIsNone(learn.edsm_names(Database(path)))

    def test_wired(self):
        with open(os.path.join(FIS, "fis", "server.py"), encoding="utf-8") as f:
            src = f.read()                  # F6c (5.4): kept with STATISTICS' cached part
        self.assertIn('return learn.edsm_names(self.app.db)', src)
        self.assertIn('L["edsm_names"] = kept("edsm_names")', src)
        with open(os.path.join(FIS, "web", "js", "views", "statistics.js"), encoding="utf-8") as f:
            self.assertIn("edsmNameRows(L.edsm_names, head)", f.read())


if __name__ == "__main__":
    unittest.main()
