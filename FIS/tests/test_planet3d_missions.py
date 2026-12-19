# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6 review: the mission marks on the globe - only the commander's own, only in
the right system, and an open mission past its expiry no longer "open"."""

import os
import sqlite3
import tempfile
import unittest

from fis import planet3d
from fis.data import Database

T0 = 1_797_000_000.0          # 2026-12-12; the missions below expire before or after it


def _db(path):
    cx = sqlite3.connect(path)
    cx.execute("CREATE TABLE missions (mission_id INTEGER PRIMARY KEY, name TEXT, settlement TEXT, system TEXT,"
               " accepted_ts TEXT, state TEXT, end_ts TEXT, fid TEXT, expiry TEXT)")
    rows = [(1, "Camp One", "Sys", "2026-12-01T10:00:00Z", "open", "F1", "2027-01-01T00:00:00Z"),
            (2, "Camp Two", "Other", "2026-12-01T10:00:00Z", "open", "F1", None),
            (3, "Camp Three", "Sys", "2026-12-01T10:00:00Z", "open", "F2", None),
            (4, "Camp Four", "Sys", "2026-12-01T10:00:00Z", "open", "F1", "2026-12-05T00:00:00Z"),
            (5, "Camp Five", "Sys", "2026-12-01T10:00:00Z", "open", None, None)]
    for mid, place, system, ts, state, fid, exp in rows:
        cx.execute("INSERT INTO missions VALUES (?,?,?,?,?,?,NULL,?,?)", (mid, "M", place, system, ts, state, fid, exp))
    cx.commit()
    cx.close()


class TestGlobeMissions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self.tmp.name, "m.sqlite")
        _db(path)
        self.db = Database(path)
        self.names = ["Camp One", "Camp Two", "Camp Three", "Camp Four", "Camp Five"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_this_system_and_commander(self):
        got = planet3d.missions_at(self.db, self.names, "Sys", "F1", now=T0)
        self.assertNotIn("Camp Two", got, "a settlement of the same name in another system")
        self.assertNotIn("Camp Three", got, "another commander's mission")
        self.assertEqual(got.get("Camp One"), "open")
        self.assertEqual(got.get("Camp Five"), "open", "a row without a commander counts for everyone")

    def test_expired_is_no_longer_open(self):
        got = planet3d.missions_at(self.db, self.names, "Sys", "F1", now=T0)
        self.assertEqual(got.get("Camp Four"), "expired", "the game writes no end for a mission that ran out")
        later = planet3d.missions_at(self.db, ["Camp One"], "Sys", "F1", now=T0 + 40 * 86400)
        self.assertEqual(later, {"Camp One": "expired"})

    def test_without_system_or_commander_as_before(self):
        got = planet3d.missions_at(self.db, ["Camp Two", "Camp Three"], now=T0)
        self.assertEqual(got, {"Camp Two": "open", "Camp Three": "open"})


class TestRankCache(unittest.TestCase):
    def test_rank_is_kept_a_while(self):
        """5.6 review: PLANET is rebuilt on almost every Status.json change; the rank's scan of every
        landable body runs once per database and radius for RANK_TTL_S."""
        class CountingDb:
            path = "counting-db"
            calls = 0

            def one(self, sql, args=()):
                CountingDb.calls += 1
                return {"n": 100, "smaller": 40}
        db = CountingDb()
        planet3d._RANKS.clear()
        first = planet3d.size_rank(db, 2150000.0)
        self.assertEqual(planet3d.size_rank(db, 2150000.0), first)
        self.assertEqual(CountingDb.calls, 1)
        self.assertEqual(first["pct"], 40)
        planet3d.size_rank(db, 3000000.0)
        self.assertEqual(CountingDb.calls, 2, "another radius asks again")


if __name__ == "__main__":
    unittest.main()
