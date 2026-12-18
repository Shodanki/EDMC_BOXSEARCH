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
import time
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


class ShipMismatchTest(unittest.TestCase):
    """H3 (5.4): the overlay's ship (meta plugin_ship) against the FIS's Loadout."""
    NOW = 1_000_000.0

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "t.sqlite")
        cx = sqlite3.connect(self.path)
        cx.execute("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)")
        cx.commit()
        cx.close()
        self.db = Database(self.path)

    def tearDown(self):
        self.dir.cleanup()

    def _plugin(self, doc):
        cx = sqlite3.connect(self.path)
        cx.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)",
                   (edmcnote.SHIP_KEY, doc if isinstance(doc, str) else json.dumps(doc)))
        cx.commit()
        cx.close()

    def _mtime(self, t):
        os.utime(self.path, (t, t))
        self.db.mtime = lambda: t

    def _lo(self, ship_id, ship, name="", age=60.0):
        return {"event": "Loadout", "ShipID": ship_id, "Ship": ship, "ShipName": name,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.NOW - age))}

    def _panther(self):
        self._plugin({"id": 1, "type": "panthermkii", "name": "Hauler", "ts": self.NOW - 100})
        self._mtime(self.NOW)

    def test_same_ship_no_note(self):
        self._panther()
        lo = self._lo(1, "PantherMkII", "Hauler")
        self.assertIsNone(edmcnote.ship_mismatch(self.db, lo, now=self.NOW))

    def test_other_ship_named(self):
        self._panther()
        got = edmcnote.ship_mismatch(self.db, self._lo(2, "Eagle"), now=self.NOW)
        self.assertEqual(got, {"overlay": "Hauler", "fis": "Eagle"})

    def test_ship_named_by_type_when_nameless(self):
        self._plugin({"id": 1, "type": "panthermkii", "name": "", "ts": self.NOW - 100})
        self._mtime(self.NOW)
        got = edmcnote.ship_mismatch(self.db, self._lo(2, "eagle", "x" * 60), now=self.NOW)
        self.assertEqual(got, {"overlay": "Panthermkii", "fis": "x" * 40})

    def test_within_grace_no_note(self):
        self._panther()
        self.assertIsNone(edmcnote.ship_mismatch(self.db, self._lo(2, "Eagle", age=5.0), now=self.NOW))

    def test_plugin_not_running_no_note(self):
        self._panther()
        self._mtime(self.NOW - 60 - edmcnote.GRACE_S - 1)       # the database is older than Loadout + grace
        self.assertIsNone(edmcnote.ship_mismatch(self.db, self._lo(2, "Eagle"), now=self.NOW))

    def test_bad_or_missing_meta_no_note(self):
        lo = self._lo(2, "Eagle")
        self._mtime(self.NOW)
        self.assertIsNone(edmcnote.ship_mismatch(self.db, lo, now=self.NOW))           # never set
        for bad in ("", "{broken", "[1]", {"id": 1}, {"id": "x", "type": "t"}, {"id": 1, "type": 5}):
            self._plugin(bad)
            self.assertIsNone(edmcnote.ship_mismatch(self.db, lo, now=self.NOW), bad)
        self._panther()
        for bad in (None, {}, {"ShipID": 2}, {"ShipID": 2, "Ship": "Eagle", "timestamp": "nonsense"}):
            self.assertIsNone(edmcnote.ship_mismatch(self.db, bad, now=self.NOW), bad)

    def test_no_meta_table(self):
        path = os.path.join(self.dir.name, "old.sqlite")
        sqlite3.connect(path).close()
        self.assertIsNone(edmcnote.ship_mismatch(Database(path), self._lo(2, "Eagle"), now=self.NOW))

    def test_notes_endpoint(self):
        from fis.server import Handler
        seen = []
        outer = self

        class App:
            db = outer.db

            def __init__(self, loading):
                self.loading = loading

            def archive_loading(self):
                return self.loading

            def live_state(self):
                return {"loadout": outer._lo(2, "Eagle")}

        h = type("H", (), {"_json": lambda self, o: seen.append(o)})()
        self.NOW = time.time()
        self._panther()
        h.app = App(False)
        Handler._get_notes(h, {})
        self.assertEqual(seen[-1]["ship"], {"overlay": "Hauler", "fis": "Eagle"})
        self.assertIn("loadout", seen[-1])
        h.app = App(True)
        Handler._get_notes(h, {})
        self.assertIn("ship", seen[-1])
        self.assertIsNone(seen[-1]["ship"])

    def test_banner_text(self):
        from tests.test_i18n import german
        en = "Overlay sees {o} - FIS sees {f}. The plugin's ship is out of date - see the EDMC note above or relog."
        de = ("Overlay zeigt {o} - FIS zeigt {f}. Das Schiff des Plugins ist veraltet - "
              "siehe den EDMC-Hinweis oben oder neu einloggen.")
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "..", "web", "js", "app.js"), encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn('t("%s"' % en, src)
        self.assertIn('id: "ship-banner"', src)
        # the ship line points up to the EDMC note: below it on first load and on later updates
        self.assertIn("edmc.after(b)", src)
        self.assertIn('getElementById("ship-banner").before(b)', src)
        self.assertEqual(german()[en], de)


if __name__ == "__main__":
    unittest.main()
