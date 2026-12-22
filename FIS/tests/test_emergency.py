# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""SG3/SG4 (5.2.0): the QRH emergency checklists in FIS > SHIP and the Fuel
Rats card - which emergency is on, the answers from our own data, Life
Support Basic as a confirmed recipe, the card only when truly stranded."""

import unittest

from fis import emergency as em
from fis import synthesis
from fis.config import Config
from tests import fixtures as fx

LO = {"Modules": [
    {"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_size5_class5", "On": True, "Health": 0.71},
    {"Slot": "LifeSupport", "Item": "int_lifesupport_size4_class2", "On": True, "Health": 0.93},
    {"Slot": "Slot04_Size3", "Item": "int_repairer_size3_class5", "On": True, "Health": 1.0, "AmmoInClip": 1100},
    {"Slot": "Slot05_Size2", "Item": "int_dronecontrol_repair_size1_class1", "On": True, "Health": 1.0}]}


def _ship(lamps=(), hull=0.9, limpets=4):
    return {"ship": {"hull": hull}, "panel": [{"key": k, "on": True} for k in lamps],
            "logistics": {"limpets": limpets}}


def _fs(jl, near=None, level=None):
    return {"jumps_left": jl, "near": near, "level": level, "reach_ly": 40.0,
            "est": {"p": 0.3, "n": 40, "mc": 0}}


LIVE = {"system": {"name": "Demo Drift 5", "pos": [0.0, 0.0, 0.0]}, "fuel": {"main": 0.4, "reservoir": 0.3}}


class EmergencyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = Config()
        cfg.plugin_dir = fx.PLUGIN_DIR
        cfg.use_plugin_path()

    def test_life_support_is_a_confirmed_recipe(self):
        r = synthesis.with_confirmed({})
        self.assertEqual(r["life support basic"]["materials"], [("iron", 2), ("nickel", 1)])
        self.assertTrue(r["life support basic"]["confirmed"])
        own = {"life support basic": {"name": "Life Support Basic", "materials": [("iron", 2), ("nickel", 1)],
                                      "made": 3, "kind": None, "tier": None, "last": "x", "vehicles": []}}
        self.assertEqual(synthesis.with_confirmed(own)["life support basic"]["made"], 3)   # the journal's wins
        p = synthesis.plan(synthesis.with_confirmed({}), {"iron": 5, "nickel": 1})
        ls = next(x for x in p["recipes"] if x["name"] == "Life Support Basic")
        self.assertEqual((ls["can"], ls["confirmed"]), (1, True))
        # the ship's synthesis table names it even when the commander never made it here
        rows = em.synth_rows([], {"iron": 4, "nickel": 3})
        self.assertEqual(rows[0]["name"], "Life Support Basic")
        self.assertEqual(rows[0]["can"], 2)

    def test_quiet_ship_has_no_active_list(self):
        out = em.build(_ship(), LIVE, _fs(8), {"Modules": []}, [], {}, {"state": "ok", "text": "x"})
        self.assertEqual(out["active"], [])
        self.assertFalse(out["stranded"])
        self.assertNotIn("rats", out)
        self.assertEqual([x["key"] for x in out["lists"]], list(em.LISTS))

    def test_fuel_low_and_life_support(self):
        near = {"name": "Kay", "dist": 30.0, "star_class": "K"}
        out = em.build(_ship(lamps=("life_support",)), LIVE, _fs(3, near, "low"), LO, [], {"iron": 2, "nickel": 1},
                       {"state": "bad", "text": "nothing known nearby"})
        self.assertEqual(out["active"], ["fuel", "life", "fsd"])           # FSD at 71 %
        self.assertEqual([x["key"] for x in out["lists"][:3]], ["fuel", "life", "fsd"])   # active first
        fuel = out["lists"][0]
        by = {s["id"]: s for s in fuel["steps"]}
        self.assertEqual(by["fuel.2"]["answer"], {"state": "ok", "text": "3 full-range jumps, reach 40 ly"})
        self.assertEqual(by["fuel.3"]["answer"]["text"], "Kay (K) 30.0 ly")
        life = {s["id"]: s for s in out["lists"][1]["steps"]}
        self.assertEqual(life["life.2"]["answer"], {"state": "ok", "text": "Life Support Basic ×1"})
        self.assertEqual(life["life.3"]["answer"]["text"], "AFMU on, ammo 1100, health 100 %")
        self.assertIsNone(life["life.1"]["answer"])                       # a pure check, no query

    def test_oxygen_help_only_here(self):
        """22.12.2026: a carrier 480 ly away is no help within the oxygen time."""
        def life4(helpn):
            out = em.build(_ship(lamps=("life_support",)), LIVE, _fs(8), LO, [], {}, helpn)
            return {s["id"]: s for s in next(x for x in out["lists"] if x["key"] == "life")["steps"]}["life.4"]["answer"]
        self.assertEqual(life4({"state": "ok", "text": "carrier 480 ly", "carrier_ly": 480.0})["state"], "bad")
        self.assertEqual(life4({"state": "ok", "text": "carrier 0 ly", "carrier_ly": 0.0})["state"], "ok")
        self.assertEqual(life4({"state": "bad", "text": "?", "carrier_ly": None, "station": None})["state"], "bad")

    def test_hull_limit_as_in_the_tasks(self):
        from fis.model import plugin
        self.assertEqual(em.HULL_LOW, plugin().systasks.HULL_LOW)

    def test_damage_answers(self):
        out = em.build(_ship(hull=0.3, limpets=0), LIVE, _fs(8), LO, [], {}, {"state": "ok", "text": "x"})
        self.assertIn("damage", out["active"])
        d = {s["id"]: s for s in next(x for x in out["lists"] if x["key"] == "damage")["steps"]}
        self.assertEqual(d["damage.3"]["answer"], {"state": "bad", "text": "repair controller fitted, 0 limpets"})
        self.assertEqual(em.afmu({"Modules": []})["text"], "no AFMU fitted")
        self.assertEqual(em.limpets({"Modules": []}, 9)["state"], "bad")

    def test_afmu_ammo_not_in_the_journal(self):
        # test list 05.12. (sg4-ask): the game's Loadout carries no ammunition for an
        # AFMU - a full one read as "ammo 0" and failed. Unknown is not empty.
        lo = {"Modules": [{"Slot": "Slot03_Size4", "Item": "int_repairer_size4_class5", "On": True, "Health": 0.995}]}
        a = em.afmu(lo)
        self.assertEqual((a["state"], a["text"]), ("open", "AFMU on, health 100 %, ammo not in the journal"))
        refill = [{"name": "Module Repair Basic", "can": 2, "materials": []}]     # the journal's name for AFM Refill
        a = em.afmu(lo, refill)
        self.assertEqual((a["state"], a["text"]),
                         ("ok", "AFMU on, health 100 %, ammo not in the journal · AFMU refill by synthesis ×2"))
        self.assertEqual(em.afmu(lo, [dict(refill[0], can=0)])["state"], "open")
        off = {"Modules": [dict(lo["Modules"][0], On=False)]}
        self.assertEqual(em.afmu(off, refill)["state"], "bad")
        self.assertEqual(em.afmu(LO)["text"], "AFMU on, ammo 1100, health 100 %")    # reported: as before
        out = em.build(_ship(hull=0.3), LIVE, _fs(8), lo, [{"name": "Module Repair Basic", "can": 1}], {},
                       {"state": "ok", "text": "x"})
        d = {s["id"]: s for s in next(x for x in out["lists"] if x["key"] == "damage")["steps"]}
        self.assertEqual(d["damage.2"]["answer"]["state"], "ok", "build passes the recipes on")

    def test_multi_limpet_controllers_repair(self):
        # sg4-ask: the Rescue Multi-Limpet Controller has repair and fuel transfer
        # the combinations checked online (Elite Dangerous Wiki, 05.12.): rescue, xeno and
        # universal carry repair; mining (Mk II too) and operations do not
        for item in ("int_multidronecontrol_rescue_size3_class3", "int_multidronecontrol_xeno_size3_class4",
                     "int_multidronecontrol_universal_size7_class5"):
            r = em.limpets({"Modules": [{"Slot": "Slot06_Size3", "Item": item, "On": True}]}, 4)
            self.assertEqual((r["state"], r["text"]), ("ok", "multi-limpet controller (repair) fitted, 4 limpets"))
        for item in ("int_multidronecontrol_mining_size3_class3", "int_multidronecontrol_miningv2_size5_class5",
                     "int_multidronecontrol_operations_size3_class4"):
            self.assertEqual(em.limpets({"Modules": [{"Item": item}]}, 4)["state"], "bad")

    def test_rats_card_only_when_stranded(self):
        helpn = {"state": "bad", "text": "-", "carrier_ly": 640.0}
        out = em.build(_ship(), LIVE, _fs(1), LO, [], {}, helpn, "DEMO", 12.5)
        self.assertNotIn("rats", out)                                     # one jump left: not stranded
        out = em.build(_ship(), LIVE, _fs(0, {"name": "Here", "dist": 0.0, "star_class": "K"}), LO, [], {}, helpn)
        self.assertNotIn("rats", out)                                     # at a scoop star
        out = em.build(_ship(), LIVE, _fs(0, None, "critical"), LO, [], {}, helpn, "DEMO", 12.5)
        self.assertTrue(out["stranded"])
        self.assertEqual(out["lists"][0]["key"], "fuel")
        r = out["rats"]
        self.assertEqual(r["url"], "https://fuelrats.com/i-need-fuel")
        self.assertEqual((r["cmdr"], r["system"], r["platform"]), ("DEMO", "Demo Drift 5", "PC"))
        self.assertEqual((r["fuel_t"], r["nearest_system_ly"], r["carrier_ly"]), (0.4, 12.5, 640.0))
        self.assertIn("stranded", out["active"])

    def test_help_nearby_from_the_journal(self):
        evs = [{"event": "Location", "StarSystem": "Port", "SystemAddress": 5, "StarPos": [30.0, 0.0, 40.0]},
               {"event": "Docked", "StationType": "Coriolis", "StarSystem": "Port", "SystemAddress": 5,
                "StationServices": ["dock", "refuel", "repair", "rearm"]},
               {"event": "Location", "StarSystem": "Far Port", "SystemAddress": 6, "StarPos": [900.0, 0.0, 0.0]},
               {"event": "Docked", "StationType": "Outpost", "StarSystem": "Far Port", "SystemAddress": 6,
                "StationServices": ["refuel"]}]
        h = em.help_nearby(evs, [0.0, 0.0, 0.0], (0.0, 300.0, 400.0))
        self.assertEqual(h["station"], {"system": "Port", "ly": 50.0, "services": ["repair", "refuel", "rearm"]})
        self.assertEqual(h["carrier_ly"], 500.0)
        self.assertEqual(h["state"], "ok")
        self.assertEqual(em.help_nearby([], [0.0, 0.0, 0.0], None)["text"], "nothing known nearby - ask online")


if __name__ == "__main__":
    unittest.main()
