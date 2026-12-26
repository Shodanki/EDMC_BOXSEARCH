# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
19.12.2026 (Muang): a system the game knew before the discovery tags -
its bodies say WasDiscovered false although others mapped them (WasMapped
true), and nobody gets a first discovery there. The route showed "first"
on all of them. One such body marks the whole system (its star and belts
are never mapped); the repair marks the systems already stored.

    python tests/prediscovered.py      (from the plugin folder)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
plugin_pkg.package()
from SHBOXSEARCH import bodyvalue  # noqa: E402
from SHBOXSEARCH.sysdb import REPAIRS, SystemDB, stored_state  # noqa: E402

fails = 0


def check(ok: bool, what: str) -> None:
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


def scan(a, name, bid, d, m, **kw):
    e = {"event": "Scan", "ScanType": "Detailed", "StarSystem": name.rsplit(" ", 1)[0] if bid else name,
         "SystemAddress": a, "BodyName": name, "BodyID": bid, "DistanceFromArrivalLS": 10.0 * bid,
         "WasDiscovered": d, "WasMapped": m}
    e.update(kw)
    return e


def flags(db, a, fid="F1"):
    return {r["name"]: r["was_discovered"] for r in db.bodies_for(a, fid)}


with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "shboxsearch.sqlite")
    db = SystemDB(path)
    ev = db.ingest_journal_event
    ev({"event": "LoadGame", "FID": "F1", "Commander": "Main", "timestamp": "2026-12-19T16:00:00Z"})
    ev({"event": "FSDJump", "StarSystem": "Muang", "SystemAddress": 448, "StarPos": [17.0, -172.8, -3.5],
        "Population": 1000, "timestamp": "2026-12-19T16:23:14Z"})

    print("a system the game knew before: one mapped-but-undiscovered body marks all")
    ev(scan(448, "Muang", 0, False, False, StarType="K"))
    check(flags(db, 448)["Muang"] == 0, "the star alone: no sign yet (stars are never mapped)")
    ev(scan(448, "Muang 5 a", 13, False, True, PlanetClass="Rocky body", ScanType="NavBeaconDetail"))
    ev(scan(448, "Muang 5", 12, False, True, PlanetClass="High metal content body"))
    ev(scan(448, "Muang A Belt Cluster 1", 20, False, False))
    got = flags(db, 448)
    check(got == {"Muang": 1, "Muang 5 a": 1, "Muang 5": 1, "Muang A Belt Cluster 1": 1},
          "mapped by others but 'undiscovered': the system is known - no first discovery on any body %r" % got)
    shared = {r["name"]: r["was_discovered"] for r in db.bodies_of(448)}
    check(set(shared.values()) == {1}, "the shared rows too %r" % shared)
    planet = [r for r in db.bodies_for(448, "F1") if r["name"] == "Muang 5"][0]
    check(bodyvalue.body_values(planet)["first"] is False
          and bodyvalue.scan_value(planet) < bodyvalue.scan_value(dict(planet, was_discovered=0)),
          "no first discovery bonus in the body value")

    print("a system nobody tagged: undiscovered stays undiscovered")
    ev({"event": "FSDJump", "StarSystem": "Lonely", "SystemAddress": 900, "StarPos": [500.0, 0.0, 0.0],
        "timestamp": "2026-12-19T17:00:00Z"})
    ev(scan(900, "Lonely", 0, False, False, StarType="M"))
    ev(scan(900, "Lonely 1", 1, False, False, PlanetClass="Icy body"))
    ev(scan(900, "Lonely 2", 2, True, True, PlanetClass="Icy body"))
    got = flags(db, 900)
    check(got == {"Lonely": 0, "Lonely 1": 0, "Lonely 2": 1}, "first discoveries stay first %r" % got)

    print("the repair: systems stored before 5.6")
    db.cx.execute("UPDATE systems SET prediscovered=NULL")
    db.cx.execute("UPDATE bodies SET was_discovered=0 WHERE sys_id64=448")
    db.cx.execute("UPDATE cmdr_bodies SET was_discovered=0 WHERE sys_id64=448")
    db.cx.execute("UPDATE bodies SET was_mapped=0 WHERE sys_id64=448 AND body_id=12")
    db.cx.execute("DELETE FROM meta WHERE k='fix_prediscovered'")
    db.cx.commit()
    db.close()
    check("fix_prediscovered" in REPAIRS and "fix_prediscovered" not in stored_state(path)[1],
          "the repair is due on an older database")
    db = SystemDB(path)
    db.ingest_journal_event({"event": "LoadGame", "FID": "F1", "Commander": "Main",
                             "timestamp": "2026-12-19T18:00:00Z"})
    got, lonely = flags(db, 448), flags(db, 900)
    check(db.backup_path is not None and set(got.values()) == {1} and lonely["Lonely 1"] == 0,
          "after the backup the repair marks Muang (one mapped-undiscovered body), not Lonely %r %r"
          % (got, lonely))
    check("fix_prediscovered" in stored_state(path)[1], "the repair ran once")
    db.close()

print("failures: %d" % fails)
raise SystemExit(1 if fails else 0)
