# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6.0 (user 21.12.2026: "the whole picture"): MINING STATUS's balance
from the prospectors' shares from the first rock on, and LIMPET LOAD for the
field you are at - the plugin's calibration (minecal), per ship and tool."""

import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest

from tests import fixtures as fx
from fis import fleet, mining
from fis.live import parse_ts

if fx.PLUGIN_DIR not in sys.path:
    sys.path.append(fx.PLUGIN_DIR)          # as Config.use_plugin_path: the plugin's pure modules

RING = "Oochoxt CZ-J b56-0 3 B Ring"
SYSTEM = "Oochoxt CZ-J b56-0"
VOLLEY = [{"Item": "hpt_miningtoolv2_fixed_large"}, {"Item": "int_refinery_size3_class5"}]


def at(s):
    t = datetime.datetime(2026, 12, 21, 8, 0, tzinfo=datetime.timezone.utc) + datetime.timedelta(seconds=s)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class Clock:
    def __init__(self, start):
        self.s = start
        self.out = []

    def add(self, name, step=5, **kw):
        self.s += step
        self.out.append(dict({"timestamp": at(self.s), "event": name}, **kw))

    def rock(self, share, collectors, tonnes):
        self.add("LaunchDrone", Type="Prospector")
        self.add("ProspectedAsteroid", Materials=[{"Name": "Tritium", "Proportion": share}],
                 Content="$AsteroidMaterialContent_Medium;")
        for _ in range(collectors):
            self.add("LaunchDrone", Type="Collection")
        for _ in range(tonnes):
            self.add("MiningRefined", Type="$tritium_name;", Type_Localised="Tritium")


def history():
    """30 rocks a Type-11 with the volley repeater mined in the ring, then docked."""
    c = Clock(0)
    c.add("Loadout", Ship="LakonMiner", ShipName="MINER", CargoCapacity=322, Modules=VOLLEY)
    c.add("SupercruiseExit", Body=RING, BodyType="PlanetaryRing", StarSystem=SYSTEM)
    for i in range(30):
        share = (6.0, 14.0, 22.0)[i % 3]
        c.rock(share, 3, int(share * 0.7))
    c.add("Docked", StationName="carrier")
    return c


class Archive:
    def __init__(self, evs):
        self.evs = evs

    def refresh(self, force=False):
        pass

    def events(self, *_a):
        return self.evs


class LiveCalibration(unittest.TestCase):
    def setUp(self):
        mining._CAL["key"] = None
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _cargo(self, drones, tritium=0):
        inv = [{"Name": "drones", "Count": drones}] + ([{"Name": "tritium", "Count": tritium}] if tritium else [])
        with open(os.path.join(self.tmp, "Cargo.json"), "w", encoding="utf-8") as fh:
            json.dump({"Vessel": "Ship", "Inventory": inv}, fh)

    def _session(self, rocks):
        c = history()
        c.add("Undocked", step=600)
        c.add("SupercruiseExit", BodyType="PlanetaryRing", Body=RING, StarSystem=SYSTEM)
        for share, cols, t in rocks:
            c.rock(share, cols, t)
        return c

    def test_balance_from_the_first_rock(self):
        """One rich rock prospected: the balance shows at once, at the rate its share predicts."""
        c = self._session([(25.0, 2, 0)])
        self._cargo(150)
        live = {"loadout": None, "system": {"name": SYSTEM}}
        out = mining.build_live(Archive(c.out), live, self.tmp, parse_ts(at(c.s + 10)))
        self.assertNotEqual(out["balance"]["state"], "learning", out["balance"])
        self.assertIsNotNone(out["session_ratio"])
        cal = out["calib"]
        self.assertEqual((cal["setup"], cal["rocks"], cal["mined"]), ("lakonminer|volley", 30, 0))
        self.assertAlmostEqual(cal["ratio"], (1.0 + 3.0) / 9.33, delta=0.01, msg="the learnt yield and habit")

    def test_a_poor_first_rock_does_not_swing_the_balance(self):
        """22.12.2026: one 1 % rock left alone read thousands of limpets short on a hold of 322 t."""
        seen = []
        for rocks in ([(14.0, 0, 0)], [(1.0, 0, 0)], [(1.0, 0, 0), (2.0, 1, 1), (14.0, 3, 9)]):
            c = self._session(rocks)
            self._cargo(150)
            out = mining.build_live(Archive(c.out), {"loadout": None, "system": {"name": SYSTEM}}, self.tmp,
                                    parse_ts(at(c.s + 600)))
            seen.append(out["balance"]["n"])
        self.assertLess(max(seen) - min(seen), 60, seen)

    def test_the_hotspot_you_target_names_its_ring(self):
        """The destination only says "Tritium Hotspot"; its body id leads to the ring."""
        c = history()
        c.add("Undocked")
        c.add("SupercruiseExit", Body="Oochoxt CZ-J b56-0 2 A Ring", BodyType="PlanetaryRing", StarSystem=SYSTEM)
        for _ in range(12):
            c.rock(6.0, 3, 4)
        c.add("Docked")

        class Db:
            def query(self, _sql, args=()):
                return [{"body_name": RING}] if tuple(args) == (7, 38) else []

        live = {"system": {"name": SYSTEM}, "status": {"destination": {
            "system": 7, "body": 38, "name": "$SAA_RingHotspot:#type=$Tritium_name;:"}}}
        fl = mining._field_for(c.out, c.out[0], live, 322, "tritium", Db())
        self.assertEqual(fl["ring"], RING)
        live["status"]["destination"] = {}
        self.assertEqual(mining._field_for(c.out, c.out[0], live, 322, "tritium", Db())["ring"],
                         "Oochoxt CZ-J b56-0 2 A Ring", "no target: the one mined last")

    def test_relog_in_the_ring_keeps_the_field(self):
        slim = fleet._slim_position({"event": "Location", "timestamp": at(5), "StarSystem": SYSTEM,
                                     "Body": RING, "BodyType": "PlanetaryRing", "BodyID": 38})
        self.assertEqual((slim["Body"], slim["BodyType"]), (RING, "PlanetaryRing"))
        self.assertNotIn("Body", fleet._slim_position({"event": "Location", "Body": "X 1", "BodyType": "Planet"}))

    def test_material_followed_as_in_the_overlay(self):
        rock = {"materials": [{"key": "bromellite", "pct": 22.0}, {"key": "tritium", "pct": 14.0}]}
        self.assertEqual(mining._followed({}, {"main": None, "rocks": [rock]}), "bromellite")
        self.assertEqual(mining._followed({}, {"main": "tritium", "rocks": [rock]}), "tritium")
        self.assertIsNone(mining._followed({}, None))

    def test_beyond_the_habit(self):
        """More collectors per rock than you ever send would be needed: say how many fewer to load."""
        c = self._session([(25.0, 3, 17), (27.0, 3, 18), (26.0, 3, 18)])
        self._cargo(250, 53)
        out = mining.build_live(Archive(c.out), {"loadout": None, "system": {"name": SYSTEM}}, self.tmp,
                                parse_ts(at(c.s + 600)))
        b = out["balance"]
        self.assertEqual(b["state"], "over", b)
        self.assertEqual(b["cap"], 3.0, "the most collectors per rock you sent (90 %)")
        self.assertGreater(b["fewer"], 100)
        self.assertLessEqual(b["fewer"], 250)

    def test_no_calibration_no_change(self):
        """A ship without a mining tool in its Loadout: the balance waits for three rocks as before."""
        c = self._session([(25.0, 2, 0)])
        for e in c.out:
            if e["event"] == "Loadout":
                e["Modules"] = []
        self._cargo(150)
        out = mining.build_live(Archive(c.out), {"loadout": None}, self.tmp, parse_ts(at(c.s + 10)))
        self.assertEqual(out["balance"]["state"], "learning")
        self.assertIsNone(out["calib"])

    def test_field_load(self):
        """In the system of a field this ship mined: the plan is that field's."""
        evs = history().out
        lo = evs[0]
        fl = mining._field_for(evs, lo, {"system": {"name": SYSTEM}}, 322, "tritium")
        self.assertEqual((fl["ring"], fl["rocks"]), (RING, 30))
        self.assertIsNone(mining._field_for(evs, lo, {"system": {"name": "Sol"}}, 322, "tritium"))
        p = {"cargo": 322, "current": True, "on_board": 100, "limpets": 0, "ore": 0}
        mining._with_field(p, fl, 0, 100)
        self.assertEqual((p["ratio"], p["field"]["rocks"]), (fl["ratio"], 30))
        self.assertEqual(p["diff"], p["limpets"] - 100)
        out = mining.build_live(Archive(evs), {"loadout": None, "system": {"name": SYSTEM}}, None,
                                parse_ts(at(99999)))
        self.assertEqual(out["advice"]["limpets"], mining.limpet_load(322, fl["ratio"], 0.0)["limpets"],
                         "the hold bar's mark is the field's plan too")


class LearningStatus(unittest.TestCase):
    def setUp(self):
        mining._CAL["key"] = None

    def test_calibration_in_learning_status(self):
        """LEARNING STATUS shows what the calibration learnt per ship, tool and material."""
        from fis import learn
        cal = learn.limpet_calibration(history().out)
        self.assertEqual(len(cal), 1, cal)
        c = cal[0]
        self.assertEqual((c["ship"], c["tool"], c["mat"], c["mined"], c["learnt"]),
                         ("Type-11 Prospector", "volley", "tritium", 30, True))
        self.assertEqual([f["ring"] for f in c["fields"]], [RING])
        self.assertGreater(c["fields"][0]["ratio"], 0)
        self.assertEqual(learn.limpet_calibration([]), [])


if __name__ == "__main__":
    unittest.main()
