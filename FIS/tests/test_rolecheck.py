# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Role check rules and the check of one fitting (invented Loadouts)."""
import unittest

from fis import fleet
from fis import rolecheck as rc


def lo(*items, cargo=0, eng=None):
    mods = []
    for i, it in enumerate(items):
        slot = "FrameShiftDrive" if it.startswith("int_hyperdrive") else "Slot%02d_Size3" % i
        m = {"Slot": slot, "Item": it}
        if slot == "FrameShiftDrive" and eng:
            m["Engineering"] = {"BlueprintName": "FSD_LongRange", "Level": 5}
        mods.append(m)
    return {"Modules": mods, "CargoCapacity": cargo}


def status(res, role, rid):
    return next(r for r in res["roles"][role] if r["id"] == rid)


class RoleCheck(unittest.TestCase):
    def test_roles_match_rate_loadout(self):
        self.assertEqual(set(rc.ROLES), set(fleet.rate_loadout(lo("int_fuelscoop"))["roles"]))

    def test_explorer_complete(self):
        res = rc.check_ship(lo("int_fuelscoop_size5_class5", "int_detailedsurfacescanner_tiny",
                               "int_hyperdrive_size5_class5", "int_repairer_size3_class5", eng=True), None)
        for r in res["roles"]["exploration"]:
            if r["level"] != "useful":
                self.assertEqual(r["status"], "ok", r["id"])

    def test_explorer_without_dss(self):
        res = rc.check_ship(lo("int_fuelscoop_size5_class5", "int_hyperdrive_size5_class5"), None)
        r = status(res, "exploration", "exploration.dss")
        self.assertEqual((r["status"], r["level"]), ("missing", "required"))

    def test_multi_limpet_counts_as_collector_and_prospector(self):
        for item in ("int_multidronecontrol_mining_size3_class3", "int_multidronecontrol_miningv2_size3_class3"):
            res = rc.check_ship(lo(item), 10)
            self.assertEqual(status(res, "mining", "mining.collector")["status"], "ok", item)
            self.assertEqual(status(res, "mining", "mining.prospector")["status"], "ok", item)

    def test_sco_fsd_is_class_a(self):
        res = rc.check_ship(lo("int_hyperdrive_overcharge_size5_class5"), None)
        self.assertEqual(status(res, "exploration", "exploration.fsd_a")["status"], "ok")
        res = rc.check_ship(lo("int_hyperdrive_size5_class4"), None)
        self.assertEqual(status(res, "exploration", "exploration.fsd_a")["status"], "missing")

    def test_unknown_module_is_not_rated(self):
        res = rc.check_ship(lo("int_future_thing_size2_class1"), None)
        self.assertEqual(res["not_rated"], 1)
        self.assertEqual(status(res, "exploration", "exploration.scoop")["status"], "missing")
        self.assertNotIn("future", str([r for rs in res["roles"].values() for r in rs if r["status"] == "ok"]))

    def test_limpets_unknown_for_other_ship_and_srv(self):
        cargo = {"Vessel": "SRV", "Inventory": [{"Name": "drones", "Count": 5}]}
        self.assertIsNone(rc.limpets_aboard(cargo, True))
        self.assertIsNone(rc.limpets_aboard({"Vessel": "Ship", "Inventory": []}, False))
        res = rc.check_ship(lo("int_refinery_size1_class1"), rc.limpets_aboard(cargo, True))
        self.assertEqual(status(res, "mining", "mining.limpets")["status"], "unknown")

    def test_limpets_counted(self):
        cargo = {"Vessel": "Ship", "Inventory": [{"Name": "drones", "Count": 32}]}
        n = rc.limpets_aboard(cargo, True)
        self.assertEqual(n, 32)
        self.assertEqual(status(rc.check_ship(lo("int_refinery_size1_class1"), n), "mining",
                                "mining.limpets")["status"], "ok")
        n0 = rc.limpets_aboard({"Vessel": "Ship", "Inventory": []}, True)
        self.assertEqual(n0, 0)
        self.assertEqual(status(rc.check_ship(lo("int_refinery_size1_class1"), n0), "mining",
                                "mining.limpets")["status"], "missing")

    def test_no_fitting_all_unknown(self):
        res = rc.check_ship(None, None)
        self.assertFalse(res["known"])
        for rows in res["roles"].values():
            for r in rows:
                self.assertEqual(r["status"], "unknown")

    def test_weapon_and_cargo(self):
        res = rc.check_ship({"Modules": [{"Slot": "SmallHardpoint1", "Item": "hpt_pulselaser_fixed_small"},
                                         {"Slot": "MediumHardpoint1", "Item": "hpt_mininglaser_fixed_medium"}],
                             "CargoCapacity": 4}, None)
        self.assertEqual(status(res, "combat", "combat.weapon")["status"], "ok")
        self.assertEqual(status(res, "transport", "transport.cargo")["status"], "missing")
        self.assertEqual(status(res, "mining", "mining.cargo")["status"], "ok")

    def test_limpets_malformed_cargo(self):
        self.assertIsNone(rc.limpets_aboard({"Vessel": "Ship", "Count": 5}, True))
        self.assertIsNone(rc.limpets_aboard({"Vessel": "Ship", "Inventory": "x"}, True))
        cargo = {"Vessel": "Ship", "Inventory": ["junk", None, {"Name": "drones", "Count": "many"},
                                                 {"Name": "drones", "Count": 3}, {"Name": "gold", "Count": 2}]}
        self.assertEqual(rc.limpets_aboard(cargo, True), 3)

    def test_shield_variants_and_cabin(self):
        for sh in ("int_shieldgenerator_size5_class5_fast", "int_shieldgenerator_size5_class5_strong"):
            res = rc.check_ship(lo(sh, "int_passengercabin_size4_class1"), None)
            self.assertEqual(status(res, "combat", "combat.shield")["status"], "ok", sh)
            self.assertEqual(status(res, "passengers", "passengers.cabin")["status"], "ok")
        self.assertEqual(status(rc.check_ship(lo("int_fuelscoop_size1_class1"), None), "passengers",
                                "passengers.cabin")["status"], "missing")

    def test_cargo_boundary(self):
        for cargo, want in ((7, "missing"), (8, "ok")):
            res = rc.check_ship(lo("int_fuelscoop_size1_class1", cargo=cargo), None)
            self.assertEqual(status(res, "transport", "transport.cargo")["status"], want, cargo)

    def test_sar_rescue_multi_limpet(self):
        res = rc.check_ship(lo("int_multidronecontrol_rescue_size3_class3"), 5)
        self.assertEqual(status(res, "sar", "sar.function")["status"], "ok")
        self.assertEqual(status(res, "sar", "sar.decon")["status"], "ok")

    def test_nomad_hangar_and_fsd_eng_missing(self):
        res = rc.check_ship(lo("int_mkiilargebuggybay_size6_class1", "int_hyperdrive_size5_class5"), None)
        self.assertEqual(status(res, "mining", "mining.hangar")["status"], "ok")
        self.assertEqual(status(res, "exploration", "exploration.hangar")["status"], "ok")
        self.assertEqual(status(res, "exploration", "exploration.fsd_eng")["status"], "missing")

    def test_not_rated_ignores_armour_cosmetic_and_large_rack(self):
        res = rc.check_ship({"Modules": [
            {"Slot": "Armour", "Item": "asp_armour_grade1"},
            {"Slot": "PaintJob", "Item": "paintjob_asp_default"},
            {"Slot": "Slot01_Size7", "Item": "int_largecargorack_size7_class1"}]}, None)
        self.assertEqual(res["not_rated"], 0)
        self.assertEqual(fleet.module_name("int_largecargorack_size7_class1"), "Large Cargo Rack 7E")

    def test_every_level_valid(self):
        ids = []
        for role, rules in rc.RULES.items():
            self.assertIn(role, rc.ROLES)
            for r in rules:
                self.assertIn(r.level, rc.LEVELS)
                self.assertEqual(r.id.split(".")[0], role)
                ids.append(r.id)
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
