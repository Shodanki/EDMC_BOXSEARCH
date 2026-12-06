# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""SYSTEM map hint (5.3): the map stays empty while no body is scanned.

User 06.12.2026: an inhabited system, visited eleven times since 2020 and
honked nine times, had no map. The journals held no Scan of it at all - the
discovery scan only counts bodies, and after a carrier jump not even the
arrival star is scanned. The view now says so, and names the nav beacon
when the system has one that was not scanned."""

import os
import sqlite3
import unittest

from fis import model
from tests import fixtures as fx
from tests.test_api import _Base

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")

BEACON = [{"kind": "station", "name": "Port"}, {"kind": "beacon", "name": "Nav Beacon"}]


class MapNoteTest(unittest.TestCase):
    def test_no_body_scanned_counts_the_honk(self):
        # one row from a signal event, no kind: like the user's system
        n = model.map_note([{"body_id": 1, "kind": None}], 6, [], None)
        self.assertEqual(n, {"scanned": 0, "known": 6, "beacon": False})

    def test_unscanned_beacon_is_named(self):
        self.assertTrue(model.map_note([], 6, BEACON, None)["beacon"])
        # the beacon was scanned already: no point in sending the commander there
        self.assertFalse(model.map_note([], 6, BEACON, {"ts": "x", "bodies": 6})["beacon"])

    def test_one_scanned_body_ends_the_note(self):
        self.assertIsNone(model.map_note([{"kind": "Star"}, {"kind": None}], 6, BEACON, None))

    def test_nothing_known(self):
        self.assertEqual(model.map_note([], None, None, None), {"scanned": 0, "known": 0, "beacon": False})
        self.assertEqual(model.map_note([], "junk", [], None)["known"], 0)


class MapNoteSystemTest(_Base):
    def test_scanned_fixture_system_has_no_note(self):
        self.assertIsNone(self.model.build_system(self.db, fx.SYS_ID, None)["map_note"])

    def test_system_without_body_rows(self):
        cx = sqlite3.connect(self.db.path)
        cx.execute("INSERT INTO systems (name,id64,x,y,z,quality,sources,body_count,visited) "
                   "VALUES ('Honked',611,1.0,2.0,3.0,40,'journal',6,1)")
        cx.commit()
        cx.close()
        try:
            sysv = self.model.build_system(self.db, 611, None)
            self.assertEqual(sysv["map_note"], {"scanned": 0, "known": 6, "beacon": False})
        finally:
            cx = sqlite3.connect(self.db.path)
            cx.execute("DELETE FROM systems WHERE id64 = 611")
            cx.commit()
            cx.close()


def _src(*parts):
    with open(os.path.join(WEB, *parts), encoding="utf-8") as fh:
        return fh.read()


class MapNoteViewTest(unittest.TestCase):
    def test_view_shows_the_note_on_the_map_and_in_the_side(self):
        js = _src("js", "views", "tactical.js")
        self.assertIn('id: "tac-note", class: "tac-note", hidden: true', js)
        self.assertIn("syncNote(sys);", js)
        self.assertIn("if (sys.map_note) head.push(", js)
        self.assertIn("Scan the nav beacon here", js)
        css = _src("css", "fis.css")
        self.assertIn(".tac-note[hidden] { display: none; }", css)
        # browser check 06.12.: left: 50% halved the box on a phone (183 of 367 px)
        self.assertIn("width: max-content; max-width: min(520px, 86%);", css)


if __name__ == "__main__":
    unittest.main()
