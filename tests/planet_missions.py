# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.6 (PLANET 3D): what the plugin records new for the globe.

* missions that send you to a settlement (MissionAccepted with
  DestinationSettlement) and how they end - stored once, also on a replay;
* the altitude's reference in the surface track: Status.json flag 29 means
  the altitude is above the mean radius (B8), and an older database gets
  the column added.

    python tests/planet_missions.py      (from the plugin folder)
"""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
plugin_pkg.import_plugin()
from SHBOXSEARCH import maintenance  # noqa: E402
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        fails += 1


def accepted(mid, place=None, ts="2026-12-18T10:00:00Z"):
    e = {"timestamp": ts, "event": "MissionAccepted", "MissionID": mid, "Name": "Mission_OnFoot_Salvage",
         "LocalisedName": "Recover the data", "DestinationSystem": "Sys"}
    if place:
        e["DestinationSettlement"] = place
    return e


print("missions")
db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
check(db.ingest_journal_event(accepted(1, "Camp One")) >= 1, "a mission to a settlement is kept")
check(db.ingest_journal_event(accepted(1, "Camp One")) == 0, "the same mission again (replay) changes nothing")
db.ingest_journal_event(accepted(2))
db.ingest_journal_event(accepted(3, "Camp Two"))
db.ingest_journal_event(accepted(4, "Camp Two"))
rows = [tuple(r) for r in db.cx.execute("SELECT mission_id, settlement, state FROM missions ORDER BY mission_id").fetchall()]
check(rows == [(1, "Camp One", "open"), (3, "Camp Two", "open"), (4, "Camp Two", "open")],
      "missions without a settlement are not kept: %s" % rows)
db.ingest_journal_event({"timestamp": "2026-12-18T11:00:00Z", "event": "MissionCompleted", "MissionID": 1})
db.ingest_journal_event({"timestamp": "2026-12-18T11:05:00Z", "event": "MissionFailed", "MissionID": 3})
db.ingest_journal_event({"timestamp": "2026-12-18T11:06:00Z", "event": "MissionAbandoned", "MissionID": 4})
check(db.ingest_journal_event({"timestamp": "2026-12-18T12:00:00Z", "event": "MissionFailed",
                               "MissionID": 1}) == 0, "an end only closes a mission still open")
check(db.ingest_journal_event({"timestamp": "2026-12-18T12:00:00Z", "event": "MissionCompleted",
                               "MissionID": 99}) == 0, "the end of an unknown mission is ignored")
check(db.ingest_journal_event({"event": "MissionAccepted", "MissionID": True,
                               "DestinationSettlement": "X"}) == 0, "a MissionID that is no number is ignored")
rows = [tuple(r) for r in db.cx.execute("SELECT mission_id, state, end_ts FROM missions ORDER BY mission_id").fetchall()]
check(rows == [(1, "done", "2026-12-18T11:00:00Z"), (3, "failed", "2026-12-18T11:05:00Z"),
               (4, "abandoned", "2026-12-18T11:06:00Z")], "how each ended: %s" % rows)
check("upgrade_56_missions" in maintenance.REPLAY_TAGS, "one replay fills the missions of older journals")
db.set_commander("F7", "Tester")
db.ingest_journal_event(dict(accepted(5, "Camp Five"), Expiry="2026-12-25T10:00:00Z"))
row = tuple(db.cx.execute("SELECT fid, expiry FROM missions WHERE mission_id=5").fetchone())
check(row == ("F7", "2026-12-25T10:00:00Z"), "the commander and the expiry are kept (5.6 review): %s" % (row,))
early = os.path.join(tempfile.mkdtemp(), "early56.sqlite")
cx = sqlite3.connect(early)
cx.execute("CREATE TABLE missions (mission_id INTEGER PRIMARY KEY, name TEXT, settlement TEXT NOT NULL, system TEXT,"
           " accepted_ts TEXT, state TEXT NOT NULL DEFAULT 'open', end_ts TEXT)")
cx.execute("INSERT INTO missions VALUES (1, 'M', 'Camp', 'Sys', '2026-12-18T10:00:00Z', 'open', NULL)")
cx.commit()
cx.close()
edb = SystemDB(early)
cols = [r[1] for r in edb.cx.execute("PRAGMA table_info(missions)")]
check("fid" in cols and "expiry" in cols and edb.cx.execute("SELECT count(*) FROM missions").fetchone()[0] == 1,
      "a 5.6 test build's missions table gets the new columns, its row kept: %s" % cols)

print("altitude reference (B8)")
st = {"timestamp": "2026-12-18T10:00:00Z", "event": "Status", "Flags": (1 << 29) | (1 << 21),
      "Latitude": 1.0, "Longitude": 2.0, "Altitude": 12000, "Heading": 90, "BodyName": "Sys 1 a",
      "PlanetRadius": 1000000.0}
pos = db.note_status(st)
check(pos["alt_mean"] is True, "flag 29: above the mean radius")
db.add_track_point(1, pos, 100.0)
low = db.note_status(dict(st, Flags=1 << 21, Altitude=300))
check(low["alt_mean"] is False, "without flag 29: above the ground")
db.add_track_point(1, low, 101.0)
rows = [tuple(r) for r in db.cx.execute("SELECT alt, alt_mean FROM surface_track ORDER BY ts").fetchall()]
check(rows == [(12000.0, 1), (300.0, 0)], "stored with the track: %s" % rows)
old = os.path.join(tempfile.mkdtemp(), "old.sqlite")
cx = sqlite3.connect(old)
cx.execute("CREATE TABLE surface_track (sys_id64 INTEGER NOT NULL, body_name TEXT NOT NULL, ts REAL NOT NULL,"
           " lat REAL NOT NULL, lon REAL NOT NULL, alt REAL, heading REAL, mode TEXT,"
           " PRIMARY KEY (sys_id64, body_name, ts))")
cx.execute("INSERT INTO surface_track VALUES (1, 'Sys 1 a', 5.0, 0, 0, 10, 0, 'ship')")
cx.commit()
cx.close()
odb = SystemDB(old)
cols = [r[1] for r in odb.cx.execute("PRAGMA table_info(surface_track)")]
kept = [tuple(r) for r in odb.cx.execute("SELECT alt, alt_mean FROM surface_track").fetchall()]
check("alt_mean" in cols and kept == [(10.0, None)], "an older track gets the column, old points unknown: %s" % kept)

from SHBOXSEARCH import approach, shipstate  # noqa: E402
check(SystemDB.FLAG_ALT_MEAN == shipstate.ALT_FROM_AVERAGE == 1 << 29 and approach.GLIDE_BIT == shipstate.GLIDE == 1 << 12,
      "the status bits come from shipstate, the plugin's one list of Status.json flags (audit E13)")

print("planet missions: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
