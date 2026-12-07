# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.3 (H1): the plugin's note that EDMC loses the ship's Loadouts - read
from the meta table for the FIS's banner, gone when the plugin clears it."""

import json
import os
import sqlite3
import tempfile
import unittest

from fis import edmcnote
from fis.data import Database


class LoadoutNoteTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "t.sqlite")
        cx = sqlite3.connect(self.path)
        cx.execute("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)")
        cx.commit()
        cx.close()

    def tearDown(self):
        self.dir.cleanup()

    def _set(self, v):
        cx = sqlite3.connect(self.path)
        cx.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (edmcnote.META_KEY, v))
        cx.commit()
        cx.close()

    def test_note_while_edmc_loses_loadouts(self):
        self._set(json.dumps({"ts": 1000.0, "n": 3, "ship": "Eagle"}))
        self.assertEqual(edmcnote.loadout_note(Database(self.path), now=2000.0),
                         {"n": 3, "ship": "Eagle", "ts": 1000.0})

    def test_cleared_or_stale_or_broken_is_none(self):
        db = Database(self.path)
        self.assertIsNone(edmcnote.loadout_note(db))                      # never set
        self._set("")                                                     # cleared by the plugin
        self.assertIsNone(edmcnote.loadout_note(db))
        self._set(json.dumps({"ts": 1000.0, "n": 1, "ship": "x"}))
        self.assertIsNone(edmcnote.loadout_note(db, now=1000.0 + edmcnote.STALE_S + 1))
        self._set("{broken")
        self.assertIsNone(edmcnote.loadout_note(db))
        self._set(json.dumps({"ts": 1000.0, "n": 0}))
        self.assertIsNone(edmcnote.loadout_note(db, now=1001.0))

    def test_no_meta_table(self):
        path = os.path.join(self.dir.name, "old.sqlite")
        sqlite3.connect(path).close()
        self.assertIsNone(edmcnote.loadout_note(Database(path)))


if __name__ == "__main__":
    unittest.main()
