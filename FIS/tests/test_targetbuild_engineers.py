# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""TARGET BUILD (5.4): the engineers for the open steps, from invented journal events only."""

import unittest

from fis import engineers as en
from fis import targetbuild as tb
from tests import test_engineers as te

PP = "int_powerplant_size5_class5"


def _e(t, ev, **kw):
    return dict({"timestamp": "2026-12-11T%sZ" % t, "event": ev}, **kw)


def _craft(t, eid, name, bp, level, exp=None):
    e = _e(t, "EngineerCraft", EngineerID=eid, Engineer=name, BlueprintName=bp, Level=level, Module=PP,
           Slot="PowerPlant")
    if exp:
        e["ApplyExperimentalEffect"] = exp
    return e


def _prog(a="Unlocked", b="Invited"):
    return _e("08:00:00", "EngineerProgress", Engineers=[
        {"Engineer": "Test Engineer A", "EngineerID": 300100, "Progress": a, "Rank": 4},
        {"Engineer": "Test Engineer B", "EngineerID": 300200, "Progress": b, "Rank": 1}])


def _step(bp="PowerPlant_Boosted", exp=None, label="Power Plant 5A"):
    return {"blueprint": bp, "from_grade": 0, "quality": None, "to_grade": 5, "exp": exp, "grades": {},
            "exp_components": {}, "label": label}


CRAFTS = [_prog(),
          _craft("08:10:00", 300100, "Test Engineer A", "powerplant_boosted", 3),
          _craft("08:11:00", 300200, "Test Engineer B", "PowerPlant_Boosted", 5)]
CARRIER = [te._jump("08:20:00", "Home", [0.0, 0.0, 0.0]),
           te._dock("08:21:00", "Home", "Test Carrier", "FleetCarrier", 77),
           _craft("08:22:00", 300100, "Test Engineer A", "PowerPlant_Boosted", 3),
           _e("08:23:00", "Undocked", StationName="Test Carrier")]


class TestScanRefactor(unittest.TestCase):
    def test_build_unchanged_after_scan_refactor(self):
        evs = te.BASE + [te._loadout("09:20:00", 3)]
        sc = en._Scan()                                  # the old inline loop of build()
        for e in evs:
            sc.feed(e)
        en._remote_crafts(sc)
        mods = en.ship_modules(sc.loadout, sc.eng, sc.exp_kinds)
        lo = sc.loadout or {}
        order = sorted(sc.eng.values(), key=lambda e: (e["progress"] != "Unlocked", e["name"] or ""))
        ref = {"engineers": [en._public(e) for e in order],
               "ship": {"type": lo.get("Ship"), "name": lo.get("ShipName"), "modules": mods} if lo else None,
               "trip": en._trip(mods, sc.eng, sc.pos), "start": sc.system, "stop_ly": en.STOP_LY}
        self.assertEqual(en.build(evs), ref)
        self.assertEqual(en.build([]), {"engineers": [], "ship": None, "start": None, "stop_ly": en.STOP_LY,
                                        "trip": {"stops": [], "ly": 0.0, "open": [], "exact": True,
                                                 "legs": []}})
        self.assertIs(en._legs, en.legs)


class TestEngineersFor(unittest.TestCase):
    def test_lower_bound_mapping(self):
        sc = en.scan(CRAFTS)
        out = tb.engineers_for([_step(), _step("Sensors_Lightweight", label="Sensors 1D")], sc)
        who = {w["id"]: w for w in out[0]["who"]}
        self.assertEqual(who[300100]["grade"], 3)
        self.assertTrue(who[300100]["unlocked"])
        self.assertEqual(who[300100]["name"], "Test Engineer A")
        self.assertEqual(who[300200]["grade"], 5)
        self.assertFalse(who[300200]["unlocked"])
        self.assertTrue(out[0]["known"])
        self.assertEqual((out[0]["label"], out[0]["blueprint"], out[0]["to_grade"]),
                         ("Power Plant 5A", "PowerPlant_Boosted", 5))
        self.assertEqual(out[1]["who"], [])
        self.assertIs(out[1]["known"], False)
        self.assertIs(out[1]["in_person"], True)

    def test_remote_workshop_vs_in_person(self):
        sc = en.scan(CRAFTS + CARRIER)
        plain, exp, other = tb.engineers_for(
            [_step(), _step(exp="special_powerplant_cooled"), _step("PowerPlant_Armoured")], sc)
        self.assertTrue(next(w for w in plain["who"] if w["id"] == 300100)["remote"])
        self.assertIs(plain["in_person"], False)
        self.assertIs(exp["in_person"], True)
        self.assertIs(other["in_person"], True)


class TestTargetTrip(unittest.TestCase):
    def test_target_trip_reuses_planner(self):
        evs = [_prog("Invited", "Invited"),
               te._jump("08:01:00", "Deciat", [6.6, -60.0, 50.0]),
               te._dock("08:02:00", "Deciat", "Test Base", "CraterOutpost", 10),
               _e("08:03:00", "EngineerProgress", Engineer="Test Engineer A", EngineerID=300100,
                  Progress="Unlocked", Rank=1),
               _craft("08:04:00", 300100, "Test Engineer A", "PowerPlant_Boosted", 3),
               _e("08:05:00", "Undocked", StationName="Test Base"),
               te._jump("08:10:00", "Home", [0.0, 0.0, 0.0])]
        sc = en.scan(evs)
        trip = en.target_trip([_step(), _step("Sensors_Lightweight", label="Sensors 1D")], sc)
        self.assertEqual(trip["legs"][0]["engineer"], 300100)
        self.assertEqual(trip["legs"][0]["system"], "Deciat")
        self.assertEqual(trip["legs"][0]["work"], ["Power Plant 5A"])
        self.assertEqual(trip["open"], ["Sensors 1D"])


if __name__ == "__main__":
    unittest.main()
