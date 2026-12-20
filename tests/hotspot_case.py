# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
20.12.2026 (Oochoxt CZ-J b56-0 2 B Ring): the game wrote a ring hotspot in
lower case - "tritium" beside the usual "Tritium". Stored as it came, it was
a second material: ATLAS "Tritium" missed the ring in the very system you
were in. The plugin keeps one spelling now; the repair mends the stored rows.

    python tests/hotspot_case.py      (from the plugin folder)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
plugin_pkg.package()
from SHBOXSEARCH.sysdb import REPAIRS, SystemDB, hotspot_material, stored_state  # noqa: E402

fails = 0


def check(ok: bool, what: str) -> None:
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


A = 691623830497
RING = "Oochoxt CZ-J b56-0 2 B Ring"


def mats(db, sid=A):
    return {r["material"]: (r["label"], r["count"]) for r in db.cx.execute(
        "SELECT material, label, count FROM hotspots WHERE sys_id64=? ORDER BY material", (sid,))}


print("one spelling per material")
check(hotspot_material("tritium") == "Tritium", "lower case: first letter up")
check(hotspot_material("LowTemperatureDiamond") == "LowTemperatureDiamond", "mixed case stays")
check(hotspot_material("Opal") == "Opal" and hotspot_material("") == "", "the usual spelling and nothing stay")

with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "shboxsearch.sqlite")
    db = SystemDB(path)
    ev = db.ingest_journal_event
    ev({"event": "LoadGame", "FID": "F1", "Commander": "Main", "timestamp": "2026-12-20T12:00:00Z"})
    ev({"event": "FSDJump", "StarSystem": "Oochoxt CZ-J b56-0", "SystemAddress": A,
        "StarPos": [1543.9, -55.25, -1137.66], "timestamp": "2026-12-20T12:00:10Z"})

    print("the ring scan as the game wrote it")
    ev({"event": "SAASignalsFound", "BodyName": RING, "SystemAddress": A, "BodyID": 9,
        "Signals": [{"Type": "tritium", "Count": 2}, {"Type": "Bromellite", "Count": 2},
                    {"Type": "Opal", "Type_Localised": "Void Opal", "Count": 2}],
        "timestamp": "2026-12-20T12:33:30Z"})
    got = mats(db)
    check(got == {"Bromellite": ("Bromellite", 2), "Opal": ("Void Opal", 2), "Tritium": ("Tritium", 2)},
          "stored as Tritium, the localised name kept %r" % got)

    print("the repair: rows stored before 5.6")
    db.cx.execute("UPDATE hotspots SET material='tritium', label='tritium' WHERE sys_id64=? AND material='Tritium'", (A,))
    # a second ring: both spellings, the lower-case one the newer scan
    db.cx.executemany("INSERT INTO hotspots(sys_id64,body_id,body_name,material,label,count,ring_class,found) "
                      "VALUES (?,?,?,?,?,?,?,?)",
                      [(7, 3, "X 1 A Ring", "Tritium", "Tritium", 1, "Icy", "2026-10-01T00:00:00Z"),
                       (7, 3, "X 1 A Ring", "tritium", "tritium", 4, "Icy", "2026-12-01T00:00:00Z"),
                       (8, 5, "Y 2 A Ring", "Tritium", "Tritium", 3, "Icy", "2026-12-02T00:00:00Z"),
                       (8, 5, "Y 2 A Ring", "tritium", "tritium", 1, "Icy", "2026-09-02T00:00:00Z")])
    db.cx.execute("DELETE FROM meta WHERE k='fix_hotspot_case'")
    db.cx.commit()
    db.close()
    check("fix_hotspot_case" in REPAIRS and "fix_hotspot_case" not in stored_state(path)[1],
          "the repair is due on an older database")
    db = SystemDB(path)
    ev = db.ingest_journal_event
    check(db.backup_path is not None, "a backup first")
    got = mats(db)
    check(got.get("Tritium") == ("Tritium", 2) and "tritium" not in got, "lower case renamed %r" % got)
    check(mats(db, 7) == {"Tritium": ("Tritium", 4)}, "both spellings: the newer scan stays %r" % mats(db, 7))
    check(mats(db, 8) == {"Tritium": ("Tritium", 3)}, "the older lower-case row goes %r" % mats(db, 8))
    check(db.cx.execute("SELECT count(*) FROM hotspots WHERE material <> upper(substr(material,1,1)) || substr(material,2)"
                        ).fetchone()[0] == 0, "no lower-case material left")
    check("fix_hotspot_case" in stored_state(path)[1], "the repair ran once")

    print("signals: the mining locations stay out of 'all'")
    ev({"event": "FSSBodySignals", "BodyName": "Oochoxt CZ-J b56-0 1", "SystemAddress": A, "BodyID": 17,
        "Signals": [{"Type": "$PlanetaryMiningLocation_Name;", "Type_Localised": "Planetary Mining Location", "Count": 15},
                    {"Type": "$SAA_SignalType_Geological;", "Type_Localised": "Geological", "Count": 3}],
        "timestamp": "2026-12-20T12:40:00Z"})
    kinds = {r["kind"] for r in db.find_signals()}
    check("geological" in kinds and "mining_location" not in kinds, "all: the geology, not the mining location %r" % kinds)
    check(len(db.find_signals("mining_location")) == 1, "picked on its own it is there")
    db.close()

print("failures: %d" % fails)
raise SystemExit(1 if fails else 0)
