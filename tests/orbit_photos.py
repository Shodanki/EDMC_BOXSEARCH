# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.6.0 (user 25.12.2026): a screenshot keeps a spot as a waypoint - but not
one taken from space (orbital cruise, surface scanner): its position is the
point below the ship. Such a picture is stored as its own kind and shown
neither by the overlay nor by the FIS.

    python tests/orbit_photos.py      (from the plugin folder)
"""
import calendar
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "FIS")]

import surfacenav  # noqa: E402
from sysdb import ORBIT_PHOTO, SystemDB  # noqa: E402
from fis.data import Database  # noqa: E402

SYS, BODY = 4711, "Test AB-C d1-2 3"
T0 = calendar.timegm((2026, 12, 25, 10, 0, 0))
fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


def stamp(s):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 + s))


def ev(name, s, **kw):
    return dict({"event": name, "timestamp": stamp(s), "SystemAddress": SYS, "Body": BODY}, **kw)


def shot(s, name, **kw):
    e = dict(ev("Screenshot", s, Filename=name, Latitude=10.0, Longitude=20.0, Heading=90), **kw)
    del e["SystemAddress"]                      # the game writes none
    return e


def kinds(db):
    return dict(db.cx.execute("SELECT label, kind FROM surface_marks WHERE kind IN ('screenshot', ?)",
                              (ORBIT_PHOTO,)).fetchall())


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    path = os.path.join(d, "t.sqlite")
    db = SystemDB(path)
    run = db.ingest_journal_event
    # the game's order on a flight to a planet and down
    run(ev("SupercruiseEntry", 0))
    run(ev("ApproachBody", 10))
    run(shot(20, "scanner"))
    run(shot(25, "cruise", Altitude=24000.0))
    run(ev("SupercruiseExit", 30))
    run(shot(40, "low flight", Altitude=5900.0))
    run(ev("Touchdown", 50, Latitude=10.0, Longitude=20.0))
    run(shot(60, "landed", Altitude=0.2))
    run(shot(70, "on foot"))
    run(ev("Liftoff", 80, Latitude=10.0, Longitude=20.0))
    run(ev("SupercruiseEntry", 90))
    run(shot(95, "again"))
    want = {"scanner": ORBIT_PHOTO, "cruise": ORBIT_PHOTO, "low flight": "screenshot", "landed": "screenshot",
            "on foot": "screenshot", "again": ORBIT_PHOTO}
    check(kinds(db) == want, "supercruise tells the pictures apart")

    # EDMC started in flight: nothing told yet
    db._cruise = None
    run(shot(100, "unknown, no altitude"))
    run(shot(101, "unknown, altitude", Altitude=800.0))
    db.note_status({"timestamp": stamp(110), "Latitude": 10.0, "Longitude": 20.0, "BodyName": BODY, "Flags2": 1})
    run(shot(111, "unknown, on foot"))
    got = kinds(db)
    check([got[k] for k in ("unknown, no altitude", "unknown, altitude", "unknown, on foot")]
          == [ORBIT_PHOTO, "screenshot", "screenshot"], "EDMC started in flight: altitude and Status.json tell")

    # what is shown
    db.cx.commit()
    sites = {s["label"] for s in surfacenav.body_state([dict(m) for m in db.marks_of(SYS, BODY)])["sites"]}
    ground = {k for k, v in got.items() if v == "screenshot"}
    check(sites == ground, "overlay: the pictures from the ground, no other")
    fis = Database(path)
    check({m["label"] for m in fis.surface_marks(SYS, BODY) if m["kind"] not in ("touchdown", "liftoff")} == ground,
          "FIS PLANET: the same")
    check({r["label"] for r in fis.atlas_finds("screenshot")} == ground, "FIS ATLAS: the same")

    # a database from before: every picture is a waypoint
    db.cx.execute("UPDATE surface_marks SET kind='screenshot' WHERE kind=?", (ORBIT_PHOTO,))
    db.cx.execute("DELETE FROM surface_marks WHERE label LIKE 'unknown%'")
    track = "INSERT INTO surface_track(sys_id64,body_name,ts,lat,lon,alt,mode,alt_mean) VALUES (?,?,?,10,20,?,?,?)"
    db.cx.executemany(track, [(SYS, BODY, T0 + 15, 24000.0, "ship", 1), (SYS, BODY, T0 + 41, 5900.0, "ship", 0)])
    for s, name in ((-500, "before the first track"), (3000, "long after the start")):
        db.cx.execute("INSERT INTO surface_marks(ts,sys_id64,body_name,kind,label,lat,lon) "
                      "VALUES (?,?,?,'screenshot',?,1,2)", (stamp(s), SYS, BODY, name))
    db.cx.execute("DELETE FROM meta WHERE k='fix_orbit_photos'")
    db.cx.commit()
    n = db.cx.execute("SELECT COUNT(*) FROM surface_marks").fetchone()[0]
    db.close()
    db = SystemDB(path)                         # the start of 5.6.0
    got = kinds(db)
    check(got["scanner"] == got["cruise"] == got["long after the start"] == ORBIT_PHOTO
          and all(got[k] == "screenshot" for k in ("low flight", "landed", "on foot", "before the first track")),
          "an older database is put right once: %r" % got)
    check(db.cx.execute("SELECT COUNT(*) FROM surface_marks").fetchone()[0] == n
          and db.get_meta("fix_orbit_photos"), "nothing is deleted")

    # audit 26.12.2026: on foot while the ship is away, or at a port without a
    # touchdown, standing still (no track): the picture is from the ground
    def mark(s, kind, label="", detail=None):
        db.cx.execute("INSERT INTO surface_marks(ts,sys_id64,body_name,kind,label,detail,lat,lon) "
                      "VALUES (?,?,?,?,?,?,1,2)", (stamp(s), SYS, "Test 7", kind, label, detail))
    for s, kind, label, detail in (
            (4000, "screenshot", "s1 nothing told", None),
            (4100, "disembark", "on foot", None), (4200, "screenshot", "g1 at a port", None),
            (4300, "embark", "ship", None), (4400, "screenshot", "s2 in the ship again", None),
            (5000, "touchdown", "", "ship"), (5100, "disembark", "on foot", None), (5200, "liftoff", "", "auto"),
            (5300, "screenshot", "g2 ship sent away", None), (5350, "embark", "SRV", None),
            (5400, "screenshot", "g3 in the SRV", None), (5500, "touchdown", "", "auto"),
            (5600, "embark", "ship", None), (5700, "screenshot", "g4 in the landed ship", None),
            (5800, "liftoff", "", "ship"), (5900, "screenshot", "s3 in space", None),
            (6000, "touchdown", "", "ship"), (6050, "srv_out", "SRV", None),
            (6100, "liftoff", "", "auto"), (6200, "screenshot", "g5 SRV out, ship away", None),
            (6300, "srv_in", "SRV", None), (6400, "screenshot", "s4 docked in the flying ship", None)):
        mark(s, kind, label, detail)
    db.repair_orbit_photos()
    got = {k: v for k, v in kinds(db).items() if k[0] in "gs" and k[1:2].isdigit()}
    wrong = sorted(k for k, v in got.items() if (v == "screenshot") != (k[0] == "g"))
    check(len(got) == 9 and not wrong, "the ship away, a port, the SRV: ground or space - wrong: %r" % wrong)

    # the journals read again have the last word, without a second entry
    db.ingest_journal_event(ev("Touchdown", 2990, Latitude=10.0, Longitude=20.0))
    db.ingest_journal_event(shot(3000, "long after the start"))
    rows = db.cx.execute("SELECT kind FROM surface_marks WHERE label='long after the start'").fetchall()
    check([r[0] for r in rows] == ["screenshot"], "a replay puts a wrong guess right")
    fis.close() if hasattr(fis, "close") else None
    db.close()

print("\norbit photos: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
