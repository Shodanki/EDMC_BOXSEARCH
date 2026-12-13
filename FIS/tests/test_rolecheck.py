# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Role check rules and the check of one fitting (invented Loadouts)."""
import unittest

from fis import equipment, fleet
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


class SaleSeen(unittest.TestCase):
    NOW = 1_800_000_000.0

    @staticmethod
    def lst(market, iso, items=("int_fuelscoop_size4_class5",)):
        return {"market": market, "station": "Port %s" % market, "system": "Testia", "iso": iso, "items": list(items)}

    def reset_cache(self):
        rc._EDD_OUTFIT.update(path=None, t=0.0, sig=None, lists=[])
        self.addCleanup(rc._EDD_OUTFIT.update, path=None, t=0.0, sig=None, lists=[])

    def iso(self, days):
        import time
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.NOW - days * 86400))

    def test_sighting_stale_after_30_days(self):
        old = rc.sale_index([self.lst(1, self.iso(31))], self.NOW)["int_fuelscoop_size4_class5"][0]
        new = rc.sale_index([self.lst(1, self.iso(29))], self.NOW)["int_fuelscoop_size4_class5"][0]
        self.assertTrue(old["stale"])
        self.assertFalse(new["stale"])

    def test_sale_index_newest_per_market(self):
        idx = rc.sale_index([self.lst(1, self.iso(5)), self.lst(1, self.iso(2)), self.lst(2, self.iso(9))], self.NOW)
        got = idx["int_fuelscoop_size4_class5"]
        self.assertEqual([g["market"] for g in got], [1, 2])
        self.assertEqual(got[0]["ts"], self.NOW - 2 * 86400)
        self.assertEqual(len(got), 2)
        self.assertGreater(got[0]["ts"], got[1]["ts"])

    def test_edd_unreadable_is_empty(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "EDDUser.sqlite")
            with open(p, "w") as fh:
                fh.write("not a database")
            self.reset_cache()
            self.assertEqual(rc.edd_outfitting(p), [])
        self.assertEqual(rc.edd_outfitting(None), [])

    def test_edd_cached(self):
        import os
        import tempfile
        from unittest import mock
        from fis import eddarchive
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "EDDUser.sqlite")
            with open(p, "w") as fh:
                fh.write("x")
            self.reset_cache()
            with mock.patch.object(eddarchive, "outfitting_lists", return_value=[{"market": 1}]) as m:
                self.assertEqual(rc.edd_outfitting(p), [{"market": 1}])
                self.assertEqual(rc.edd_outfitting(p), [{"market": 1}])
                self.assertEqual(m.call_count, 1)

    def test_live_outfitting_missing_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(rc.live_outfitting(d))
        self.assertIsNone(rc.live_outfitting(None))

    def test_live_outfitting_slim_shape(self):
        import json
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "Outfitting.json"), "w", encoding="utf-8") as fh:
                json.dump({"timestamp": "2026-01-02T10:00:00Z", "MarketID": 5, "StationName": "Testport",
                           "StarSystem": "Testia", "Items": [{"Name": "int_repairer_size3_class5", "BuyPrice": 9}]}, fh)
            got = rc.live_outfitting(d)
        self.assertEqual(got["items"], ["int_repairer_size3_class5"])
        self.assertEqual((got["market"], got["station"], got["system"]), (5, "Testport", "Testia"))

    def test_edd_nested_error_is_empty_and_retried(self):
        import os
        import tempfile
        from unittest import mock
        from fis import eddarchive
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "EDDUser.sqlite")
            with open(p, "w") as fh:
                fh.write("x")
            self.reset_cache()
            with mock.patch.object(eddarchive, "outfitting_lists", side_effect=RecursionError) as m:
                self.assertEqual(rc.edd_outfitting(p), [])
                self.assertEqual(rc.edd_outfitting(p), [])      # a failure is not cached for 6 h
                self.assertEqual(m.call_count, 2)

    def test_odd_place_types_do_not_break_the_index(self):
        odd = {"market": [1], "station": 5, "system": {"a": 1}, "iso": self.iso(1), "items": ["k"]}
        idx = rc.sale_index([odd], self.NOW)
        self.assertEqual(len(idx["k"]), 1)

    def test_live_outfitting_cleans_place_fields(self):
        import json
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "Outfitting.json"), "w", encoding="utf-8") as fh:
                json.dump({"timestamp": "2026-01-02T10:00:00Z", "MarketID": [5], "StationName": "S" * 500,
                           "StarSystem": 7, "Items": [{"Name": "int_repairer_size3_class5"}]}, fh)
            got = rc.live_outfitting(d)
        self.assertEqual((got["market"], len(got["station"]), got["system"]), (None, 120, None))

    def test_sightings_without_market_keep_their_station(self):
        a = {"market": None, "station": "A", "system": "X", "iso": self.iso(1), "items": ["k"]}
        b = {"market": None, "station": "B", "system": "X", "iso": self.iso(2), "items": ["k"]}
        got = rc.sale_index([a, b], self.NOW)["k"]
        self.assertEqual([g["station"] for g in got], ["A", "B"])


class FindMissing(unittest.TestCase):
    NOW = 1_800_000_000.0

    @staticmethod
    def ship(*mods, sid=1, name="Test Ship"):
        loadout = {"Modules": [{"Slot": s, "Item": i} for s, i in mods]}
        return {"id": sid, "name": name, "type": "python", "slots": equipment.ship_slots(loadout),
                "eng": {}, "loadout": loadout}

    @staticmethod
    def stored(item, system="Testia", transit_until=None):
        return {"item": item, "name": item, "system": system, "market": 7, "eng": None, "level": None,
                "quality": None, "hot": False, "price": None, "slot_no": None, "transit_until": transit_until}

    def rule(self, rid):
        return next(r for rs in rc.RULES.values() for r in rs if r.id == rid)

    def find(self, rid, ship, stored=(), others=(), sales=None, here=None, positions=None):
        return rc.find_missing(self.rule(rid), ship, list(stored), list(others), sales or {}, here,
                               positions or {}, self.NOW)

    def test_stored_fit_uses_fits_slot(self):
        ship = self.ship(("Military01", "int_hullreinforcement_size1_class1"))
        got = self.find("combat.hullreinf", ship, [self.stored("int_hullreinforcement_size4_class2")])
        self.assertEqual([s["fits"] for s in got["stored"]], [True])
        only_mil = self.ship(("Military01", "int_hullreinforcement_size1_class1"))
        got = self.find("exploration.scoop", only_mil, [self.stored("int_fuelscoop_size4_class5")])
        self.assertEqual([s["fits"] for s in got["stored"]], [False])
        got = self.find("combat.hullreinf", ship, [self.stored("python_armour_grade3")])
        self.assertEqual(got["stored"], [])

    def test_stored_row_and_transit(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        got = self.find("exploration.scoop", ship,
                        [self.stored("int_fuelscoop_size4_class5", transit_until=self.NOW + 90)])
        self.assertEqual(got["stored"][0]["where"], "Testia")
        self.assertEqual(got["stored"][0]["transit_s"], 90)
        self.assertEqual(got["stored"][0]["name"], "int_fuelscoop_size4_class5")

    def test_from_other_ship(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        other = self.ship(("Slot01_Size1", "int_detailedsurfacescanner_tiny"), sid=2, name="Other")
        same = self.ship(("Slot01_Size1", "int_detailedsurfacescanner_tiny"), sid=1, name="Itself")
        got = self.find("exploration.dss", ship, others=[same, other])
        self.assertEqual([s["name"] for s in got["ships"]], ["Other"])
        self.assertEqual(got["ships"][0]["module"], fleet.module_name("int_detailedsurfacescanner_tiny"))
        self.assertEqual(other["loadout"]["Modules"][0]["Item"], "int_detailedsurfacescanner_tiny")

    def test_seen_sorted_and_capped(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        item = "int_fuelscoop_size4_class5"
        day = 86400

        def s(market, system, days):
            return {"market": market, "station": "P%s" % market, "system": system,
                    "ts": self.NOW - days * day, "stale": days > 30}
        sales = {item: [s(1, "Far", 1), s(2, "Near", 2), s(3, "Nowhere", 3), s(4, "Mid", 4), s(5, "Near", 40)]}
        pos = {"Far": [100.0, 0.0, 0.0], "Near": [3.0, 4.0, 0.0], "Mid": [10.0, 0.0, 0.0]}
        got = self.find("exploration.scoop", ship, sales=sales, here=[0.0, 0.0, 0.0], positions=pos)["seen"]
        self.assertEqual([g["station"] for g in got], ["P2", "P4", "P1"])
        self.assertEqual(got[0]["ly"], 5.0)
        self.assertEqual([g["stale"] for g in got], [False, False, False])
        sales[item] = sales[item][2:]
        got = self.find("exploration.scoop", ship, sales=sales, here=[0.0, 0.0, 0.0], positions=pos)["seen"]
        self.assertEqual([g["station"] for g in got], ["P4", "P3", "P5"])
        self.assertIsNone(got[1]["ly"])
        self.assertTrue(got[2]["stale"])
        self.assertEqual(got[0]["items"], [fleet.module_name(item)])
        self.assertLessEqual(rc.MAX_SEEN, 3)

    def test_seen_without_own_position(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        item = "int_fuelscoop_size4_class5"
        sales = {item: [{"market": 1, "station": "P", "system": "Far", "ts": self.NOW, "stale": False}]}
        got = self.find("exploration.scoop", ship, sales=sales, here=None, positions={"Far": [1.0, 2.0, 3.0]})
        self.assertIsNone(got["seen"][0]["ly"])

    def test_limpet_rule_finds_controllers(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        got = self.find("mining.collector", ship, [self.stored("int_dronecontrol_collection_size1_class1"),
                                                   self.stored("int_dronecontrol_repair_size1_class1")])
        self.assertEqual([s["name"] for s in got["stored"]], ["int_dronecontrol_collection_size1_class1"])

    def test_cargo_rule_has_no_finder(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        item = "int_cargorack_size4_class1"
        sales = {item: [{"market": 1, "station": "P", "system": "S", "ts": self.NOW, "stale": False}]}
        got = self.find("transport.cargo", ship, [self.stored(item)], [ship], sales)
        self.assertEqual(got, {"stored": [], "ships": [], "seen": []})
        self.assertEqual(self.find("combat.weapon", ship, [self.stored(item)]), {"stored": [], "ships": [], "seen": []})

    def test_find_does_not_mutate_loadout(self):
        import copy
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        other = self.ship(("Slot01_Size1", "int_detailedsurfacescanner_tiny"), sid=2)
        before = copy.deepcopy(other)
        self.find("exploration.dss", ship, others=[other])
        self.assertEqual(other, before)

    def test_seen_place_takes_newest_sighting(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        a, b = "int_fuelscoop_size4_class5", "int_fuelscoop_size3_class5"

        def sg(days):
            return {"market": 1, "station": "P", "system": "S", "ts": self.NOW - days * 86400, "stale": days > 30}
        for order in ((a, b), (b, a)):
            sales = {order[0]: [sg(40 if order[0] == a else 1)], order[1]: [sg(1 if order[1] == b else 40)]}
            got = self.find("exploration.scoop", ship, sales=sales)["seen"]
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0]["ts"], self.NOW - 86400)
            self.assertFalse(got[0]["stale"])
            self.assertEqual(sorted(got[0]["items"]), sorted(fleet.module_name(k) for k in (a, b)))

    def test_seen_stale_place_after_fresh(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        item = "int_fuelscoop_size4_class5"
        old = {"market": 1, "station": "Old", "system": "Near", "ts": self.NOW - 50 * 86400, "stale": True}
        new = {"market": 2, "station": "New", "system": "Far", "ts": self.NOW - 86400, "stale": False}
        pos = {"Near": [1.0, 0.0, 0.0], "Far": [50.0, 0.0, 0.0]}
        got = self.find("exploration.scoop", ship, sales={item: [old, new]}, here=[0.0, 0.0, 0.0], positions=pos)
        self.assertEqual([g["station"] for g in got["seen"]], ["New", "Old"])
        self.assertTrue(got["seen"][1]["stale"])

    def test_other_ship_fits_flag_not_filter(self):
        ship = self.ship(("Slot01_Size3", "int_cargorack_size3_class1"))
        big = self.ship(("Slot01_Size4", "int_fuelscoop_size4_class5"), sid=2, name="Big")
        small = self.ship(("Slot01_Size3", "int_fuelscoop_size3_class5"), sid=3, name="Small")
        got = self.find("exploration.scoop", ship, others=[big, small])["ships"]
        self.assertEqual([(s["name"], s["fits"]) for s in got], [("Big", False), ("Small", True)])

    def test_other_ship_without_id_is_not_skipped(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"), sid=None)
        other = self.ship(("Slot01_Size1", "int_detailedsurfacescanner_tiny"), sid=None, name="Other")
        got = self.find("exploration.dss", ship, others=[other])
        self.assertEqual([s["name"] for s in got["ships"]], ["Other"])

    def test_transit_already_arrived_is_zero(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        got = self.find("exploration.scoop", ship,
                        [self.stored("int_fuelscoop_size4_class5", transit_until=self.NOW - 5)])
        self.assertEqual(got["stored"][0]["transit_s"], 0)

    def test_limpet_rule_controller_elsewhere(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        item = "int_multidronecontrol_mining_size3_class3"
        other = self.ship(("Slot01_Size3", item), sid=2, name="Miner")
        self.assertEqual([s["name"] for s in self.find("mining.collector", ship, others=[other])["ships"]], ["Miner"])
        sales = {item: [{"market": 1, "station": "P", "system": "S", "ts": self.NOW, "stale": False}]}
        self.assertEqual(len(self.find("mining.prospector", ship, sales=sales)["seen"]), 1)


if __name__ == "__main__":
    unittest.main()
