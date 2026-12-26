# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Role check rules and the check of one fitting (invented Loadouts)."""
import glob
import json
import os
import re
import unittest

from fis import equipment, fleet
from fis import rolecheck as rc
from tests import test_i18n

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
PANEL = os.path.join(WEB, "js", "views", "rolecheck.js")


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

    def test_mkii_cabin_counts(self):
        res = rc.check_ship(lo("int_mkii_passengercabin_size4_class1"), None)
        self.assertEqual(status(res, "passengers", "passengers.cabin")["status"], "ok")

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
            with self.assertLogs("fis.rolecheck", "WARNING"):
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

    def test_edd_failure_backs_off_then_retries(self):
        import os
        import tempfile
        from unittest import mock
        from fis import eddarchive
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "EDDUser.sqlite")
            with open(p, "w") as fh:
                fh.write("x")
            self.reset_cache()
            with mock.patch.object(eddarchive, "outfitting_lists", side_effect=RecursionError) as m, \
                    mock.patch.object(rc.time, "time", return_value=1000.0), \
                    self.assertLogs("fis.rolecheck", "WARNING") as cm:
                self.assertEqual(rc.edd_outfitting(p), [])
                self.assertEqual(rc.edd_outfitting(p), [])      # inside the back-off: not asked again
                self.assertEqual(m.call_count, 1)
                self.assertIn("RecursionError", cm.output[0])    # an empty message still names the type
                rc.time.time.return_value = 1000.0 + rc.EDD_RETRY_S + 1
                self.assertEqual(rc.edd_outfitting(p), [])
                self.assertEqual(m.call_count, 2)

    def test_edd_failure_keeps_the_last_good_lists(self):
        import os
        import tempfile
        from unittest import mock
        from fis import eddarchive
        good = [{"market": 1, "station": "S", "system": "X", "iso": "2026-01-01T00:00:00Z", "items": ["k"]}]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "EDDUser.sqlite")
            with open(p, "w") as fh:
                fh.write("x")
            self.reset_cache()
            with mock.patch.object(rc.time, "time", return_value=1000.0):
                with mock.patch.object(eddarchive, "outfitting_lists", return_value=good):
                    self.assertEqual(rc.edd_outfitting(p), good)
                with open(p, "w") as fh:                           # the file changed, the read is due ...
                    fh.write("longer")
                rc.time.time.return_value = 1000.0 + rc.EDD_OUTFIT_S + 1
                with mock.patch.object(eddarchive, "outfitting_lists", side_effect=OSError("locked")) as m, \
                        self.assertLogs("fis.rolecheck", "WARNING"):
                    self.assertEqual(rc.edd_outfitting(p), good)   # ... and fails: the old lists stay
                    self.assertEqual(rc.edd_outfitting(p), good)
                    self.assertEqual(m.call_count, 1)
                rc.time.time.return_value += rc.EDD_RETRY_S + 1
                with mock.patch.object(eddarchive, "outfitting_lists", return_value=[]) as m:
                    self.assertEqual(rc.edd_outfitting(p), [])
                    self.assertEqual(m.call_count, 1)

    def test_edd_other_file_does_not_inherit_old_lists(self):
        import os
        import tempfile
        from unittest import mock
        from fis import eddarchive
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.sqlite"), os.path.join(d, "b.sqlite")
            for q in (a, b):
                with open(q, "w") as fh:
                    fh.write("x")
            self.reset_cache()
            with mock.patch.object(eddarchive, "outfitting_lists", return_value=[{"market": 1}]):
                rc.edd_outfitting(a)
            with mock.patch.object(eddarchive, "outfitting_lists", side_effect=OSError("x")), \
                    self.assertLogs("fis.rolecheck", "WARNING"):
                self.assertEqual(rc.edd_outfitting(b), [])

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

    def test_other_ship_says_whether_it_is_flown_now(self):
        ship = self.ship(("Slot01_Size4", "int_cargorack_size4_class1"))
        flown = dict(self.ship(("Slot01_Size1", "int_detailedsurfacescanner_tiny"), sid=2, name="Flown"), current=True)
        parked = self.ship(("Slot01_Size1", "int_detailedsurfacescanner_tiny"), sid=3, name="Parked")
        got = self.find("exploration.dss", ship, others=[flown, parked])["ships"]
        self.assertEqual([(s["name"], s["current"]) for s in got], [("Flown", True), ("Parked", False)])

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


FILE = "Journal.2026-12-01T090000.01.log"


def _ev(ts, ev, **kw):
    return dict({"timestamp": "2026-12-01T%sZ" % ts, "event": ev}, **kw)


def _loadout(ts, sid, ship, name, mods, **kw):
    return _ev(ts, "Loadout", Ship=ship, ShipID=sid, ShipName=name, ShipIdent="XX-%d" % sid,
               Modules=[{"Slot": s, "Item": i} for s, i in mods], **kw)


# invented: a probe explorer (current, no surface scanner) and an Asp in storage with one
JOURNAL = [
    _ev("08:59:00", "Commander", FID="F1", Name="Tester"),
    _loadout("09:00:00", 7, "asp", "Spare",
             [("FrameShiftDrive", "int_hyperdrive_size5_class5"), ("Slot01_Size3", "int_detailedsurfacescanner_tiny")],
             CargoCapacity=0, MaxJumpRange=30.0),
    _ev("09:01:00", "StoredShips", StationName="Home Port", StarSystem="Testia", MarketID=11,
        ShipsHere=[], ShipsRemote=[{"ShipID": 7, "ShipType": "asp", "Name": "Spare", "Value": 1, "Hot": False,
                                    "StarSystem": "Testia", "InTransit": False}]),
    _ev("09:02:00", "LoadGame", FID="F1", Commander="Tester", Ship="diamondbackxl", ShipID=52, ShipName="Probe"),
    _loadout("09:02:01", 52, "diamondbackxl", "Probe",
             [("FrameShiftDrive", "int_hyperdrive_size5_class5"), ("Slot01_Size4", "int_fuelscoop_size4_class5")],
             CargoCapacity=0, MaxJumpRange=40.0),
    _ev("09:03:00", "StoredModules", MarketID=11, StationName="Home Port", StarSystem="Testia",
        Items=[{"Name": "$int_repairer_size3_class5_name;", "StorageSlot": 1, "StarSystem": "Testia",
                "MarketID": 11, "TransferCost": 0, "TransferTime": 0, "BuyPrice": 10, "Hot": False}]),
    _ev("09:03:30", "FSDJump", StarSystem="Salia", SystemAddress=2, StarPos=[6.0, 8.0, 0.0]),
    _ev("09:04:00", "FSDJump", StarSystem="Testia", SystemAddress=1, StarPos=[0.0, 0.0, 0.0]),
]
OUTFITTING = {"timestamp": "2026-12-01T09:05:00Z", "event": "Outfitting", "MarketID": 21, "StationName": "Sale Port",
              "StarSystem": "Salia", "Items": [{"Name": "int_detailedsurfacescanner_tiny", "BuyPrice": 5}]}


class BuildTest(unittest.TestCase):
    NOW = 1_796_000_000.0

    def setUp(self):
        import json
        import os
        import shutil
        import tempfile
        from fis.fleet import Archive
        self.dir = tempfile.mkdtemp(prefix="fis-rc-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        with open(os.path.join(self.dir, FILE), "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(e) + chr(10) for e in JOURNAL)
        self.ar = Archive(self.dir)
        self.ar.refresh()

    def put(self, name, data):
        import json
        import os
        with open(os.path.join(self.dir, name), "w", encoding="utf-8") as fh:
            json.dump(data, fh)

    def build(self, ship=52, edd=None, live=None):
        return rc.build(self.ar, live, self.dir, edd, ship, self.NOW)

    def test_build_orders_by_dots(self):
        out = self.build()
        self.assertTrue(out["known"])
        self.assertEqual([r["role"] for r in out["roles"]],
                         sorted(rc.ROLES, key=lambda r: (-next(x["dots"] for x in out["roles"] if x["role"] == r),
                                                         rc.ROLES.index(r))))
        self.assertEqual(out["roles"][0]["role"], "exploration")
        self.assertGreater(out["roles"][0]["dots"], 0)
        self.assertEqual((out["ship"]["id"], out["ship"]["name"], out["ship"]["current"]), (52, "Probe", True))
        self.assertIn("edsy.org", out["links"]["edsy"])
        self.assertEqual(out["fsd"]["item"], "int_hyperdrive_size5_class5")

    def test_build_unknown_ship(self):
        out = self.build(ship=999)
        self.assertEqual(out["error"], "unknown ship")
        self.assertEqual(out["generated"], self.NOW)

    def test_missing_check_finds_storage_ship_and_sale(self):
        self.put("Outfitting.json", OUTFITTING)
        out = self.build(live={"system": {"pos": [3.0, 4.0, 0.0]}})
        expl = next(r for r in out["roles"] if r["role"] == "exploration")["checks"]
        dss = next(c for c in expl if c["id"] == "exploration.dss")
        self.assertEqual(dss["status"], "missing")
        self.assertEqual([s["name"] for s in dss["find"]["ships"]], ["Spare"])
        self.assertEqual(dss["find"]["ships"][0]["where"], "Testia")
        self.assertEqual([s["station"] for s in dss["find"]["seen"]], ["Sale Port"])
        self.assertEqual(dss["find"]["seen"][0]["ly"], 5.0)
        afmu = next(c for c in expl if c["id"] == "exploration.afmu")
        self.assertEqual(afmu["status"], "missing")
        self.assertEqual(afmu["find"]["stored"][0]["where"], "Home Port")
        scoop = next(c for c in expl if c["id"] == "exploration.scoop")
        self.assertEqual(scoop["status"], "ok")
        self.assertNotIn("find", scoop)

    def test_sale_distance_needs_the_live_position(self):
        self.put("Outfitting.json", OUTFITTING)
        for live in (None, {}, {"system": {"pos": None}}):
            seen = next(c for r in self.build(live=live)["roles"] for c in r["checks"]
                        if c["id"] == "exploration.dss")["find"]["seen"]
            self.assertIsNone(seen[0]["ly"])

    def test_no_fitting_all_unknown_no_finder(self):
        import json
        import os
        with open(os.path.join(self.dir, FILE), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(_ev("09:10:00", "StoredShips", StationName="Home Port", StarSystem="Testia",
                                    MarketID=11, ShipsHere=[], ShipsRemote=[
                                        {"ShipID": 7, "ShipType": "asp", "Name": "Spare", "Value": 1,
                                         "Hot": False, "StarSystem": "Testia", "InTransit": False},
                                        {"ShipID": 8, "ShipType": "cobramkiii", "Name": "Bare", "Value": 1,
                                         "Hot": False, "StarSystem": "Testia", "InTransit": False}])) + chr(10))
        from fis.fleet import Archive
        self.ar = Archive(self.dir)
        self.ar.refresh()
        from unittest import mock
        with mock.patch.object(rc, "edd_outfitting", side_effect=AssertionError("no finder, no lists")) as m:
            out = self.build(ship=8, edd="x")
        self.assertFalse(m.called)
        self.assertFalse(out["known"])
        self.assertIsNone(out["links"])
        for r in out["roles"]:
            for c in r["checks"]:
                self.assertEqual(c["status"], "unknown")
                self.assertNotIn("find", c)

    def test_edd_off_not_read(self):
        from unittest import mock
        from fis import eddarchive
        with mock.patch.object(eddarchive, "outfitting_lists", side_effect=AssertionError("EDD read")) as m:
            out = self.build(edd=None)
        self.assertFalse(m.called)
        self.assertFalse(out["sources"]["edd"])

    def test_sources_named(self):
        out = self.build()
        self.assertFalse(out["sources"]["outfitting_now"])
        self.assertEqual(out["sources"]["storage_ts"], "2026-12-01T09:03:00Z")
        self.put("Outfitting.json", OUTFITTING)
        self.assertTrue(self.build()["sources"]["outfitting_now"])

    def test_newest_list_per_place_wins(self):
        """A station that dropped an item: the older EDD list must not still offer it."""
        from unittest import mock
        old = {"market": 21, "station": "Sale Port", "system": "Salia", "iso": "2026-11-20T00:00:00Z",
               "items": ["int_detailedsurfacescanner_tiny", "int_repairer_size3_class5"]}
        self.put("Outfitting.json", OUTFITTING)                 # newer, no repairer
        with mock.patch.object(rc, "edd_outfitting", return_value=[old]) as m:
            out = self.build(edd="x")
        self.assertTrue(m.called)
        self.assertTrue(out["sources"]["edd"])
        checks = {c["id"]: c for r in out["roles"] for c in r["checks"]}
        self.assertEqual(checks["exploration.afmu"]["find"]["seen"], [])
        self.assertEqual(len(checks["exploration.dss"]["find"]["seen"]), 1)

    def test_older_live_list_loses_to_newer_edd(self):
        from unittest import mock
        new = {"market": 21, "station": "Sale Port", "system": "Salia", "iso": "2026-12-02T00:00:00Z",
               "items": ["int_repairer_size3_class5"]}
        self.put("Outfitting.json", OUTFITTING)
        with mock.patch.object(rc, "edd_outfitting", return_value=[new]):
            out = self.build(edd="x")
        checks = {c["id"]: c for r in out["roles"] for c in r["checks"]}
        self.assertEqual(checks["exploration.dss"]["find"]["seen"], [])
        self.assertEqual(len(checks["exploration.afmu"]["find"]["seen"]), 1)

    def test_build_does_not_change_the_archive_loadouts(self):
        import copy
        before = copy.deepcopy([e for e in self.ar.events() if e["event"] == "Loadout"])
        self.assertEqual(len(before), 2)
        self.build()
        self.build(ship=7)
        self.assertEqual([e for e in self.ar.events() if e["event"] == "Loadout"], before)

    def test_mutating_check_would_be_caught(self):
        """The guard above is not vacuous: a check that renames the ship's Loadout fails it."""
        import copy
        from unittest import mock
        before = copy.deepcopy([e for e in self.ar.events() if e["event"] == "Loadout"])
        real = rc.check_ship

        def evil(lo, limpets):
            if lo:
                lo["ShipName"] = "Hacked"
            return real(lo, limpets)
        with mock.patch.object(rc, "check_ship", evil):
            self.build()
        self.assertNotEqual([e for e in self.ar.events() if e["event"] == "Loadout"], before)

    def test_findable_only_for_rules_with_a_finder(self):
        out = self.build()
        got = {c["id"]: c["findable"] for r in out["roles"] for c in r["checks"]}
        rules = {r.id: r for rs in rc.RULES.values() for r in rs}
        self.assertEqual(set(got), set(rules))
        for rid, flag in got.items():
            self.assertEqual(flag, rules[rid].kind in ("module", "limpet"), rid)
        self.assertTrue(got["exploration.dss"])
        self.assertFalse(got["transport.cargo"])
        self.assertFalse(got["combat.weapon"])
        self.assertFalse(got["exploration.fsd_a"])
        self.assertFalse(got["mining.limpets"])

    def test_found_ship_is_marked_current(self):
        out = self.build(ship=7)
        dss = next(c for r in out["roles"] for c in r["checks"] if c["id"] == "exploration.scoop")
        self.assertEqual(dss["status"], "missing")
        self.assertEqual([(s["name"], s["current"]) for s in dss["find"]["ships"]], [("Probe", True)])

    def test_limpets_from_cargo_only_for_the_current_ship(self):
        self.put("Cargo.json", {"Vessel": "Ship", "Inventory": [{"Name": "drones", "Count": 4}]})
        for sid, want in ((52, "ok"), (7, "unknown")):
            mining = next(r for r in self.build(ship=sid)["roles"] if r["role"] == "mining")["checks"]
            self.assertEqual(next(c for c in mining if c["id"] == "mining.limpets")["status"], want)

    def test_sources_edd_only_when_lists_were_read(self):
        from unittest import mock
        with mock.patch.object(rc, "edd_outfitting", return_value=[]):
            self.assertFalse(self.build(edd="x")["sources"]["edd"])
        lst = {"market": 1, "station": "S", "system": "X", "iso": "2026-12-01T00:00:00Z", "items": ["k"]}
        with mock.patch.object(rc, "edd_outfitting", return_value=[lst]):
            self.assertTrue(self.build(edd="x")["sources"]["edd"])

    def test_storage_names_are_the_equipment_names(self):
        """The "where" of a stored module is the one EQUIPMENT shows for it."""
        from fis import equipment
        out = self.build()
        afmu = next(c for r in out["roles"] for c in r["checks"] if c["id"] == "exploration.afmu")
        eq = equipment.build_equipment(self.ar, self.dir, self.NOW)
        self.assertEqual(afmu["find"]["stored"][0]["where"], eq["rows"][0]["where"])


class LiveRobust(unittest.TestCase):
    def test_live_outfitting_skips_odd_rows(self):
        import json
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "Outfitting.json"), "w", encoding="utf-8") as fh:
                json.dump({"timestamp": "2026-01-02T10:00:00Z", "MarketID": 5, "StationName": "T", "StarSystem": "S",
                           "Items": [{"Name": 5}, {"Name": ["x"]}, {"Name": "int_repairer_size3_class5"}]}, fh)
            self.assertEqual(rc.live_outfitting(d)["items"], ["int_repairer_size3_class5"])
            with open(os.path.join(d, "Outfitting.json"), "w", encoding="utf-8") as fh:
                json.dump({"timestamp": 5, "MarketID": 5, "StationName": "T", "StarSystem": "S",
                           "Items": [{"Name": "int_repairer_size3_class5"}]}, fh)
            self.assertIsNone(rc.live_outfitting(d))

    def test_live_outfitting_deeply_nested_file(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "Outfitting.json"), "w", encoding="utf-8") as fh:
                fh.write("[" * 100000)
            self.assertIsNone(rc.live_outfitting(d))


class RouteTest(unittest.TestCase):
    def setUp(self):
        import json
        import os
        import shutil
        import tempfile
        import threading
        from fis.data import Database
        from fis.server import App, make_server
        from tests import fixtures as fx
        from tests.test_api import fed_tracker, make_cfg
        self.tmp = tempfile.mkdtemp(prefix="fis-rcapi-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        with open(os.path.join(self.tmp, FILE), "w", encoding="utf-8") as fh:
            fh.writelines(json.dumps(e) + chr(10) for e in JOURNAL)
        db = Database(fx.make_db(os.path.join(self.tmp, "db.sqlite")))
        self.app = App(make_cfg(db.path, self.tmp), live=fed_tracker(self.tmp), db=db)
        srv = make_server(self.app, host="127.0.0.1", port=0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.base = "http://127.0.0.1:%d/api/rolecheck" % srv.server_address[1]

    def get(self, q="?ship=52"):
        import json
        import time
        import urllib.error
        import urllib.request
        for _ in range(100):
            try:
                with urllib.request.urlopen(self.base + q, timeout=5) as r:
                    js = json.loads(r.read())
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, json.loads(e.read() or b"{}")
            if not js.get("pending"):
                return 200, js
            time.sleep(0.1)
        raise AssertionError("still pending")

    def put(self, name, data):
        import json
        import os
        with open(os.path.join(self.tmp, name), "w", encoding="utf-8") as fh:
            json.dump(data, fh)

    def test_route_over_http(self):
        from fis.server import _ARCHIVE_ROUTES, _GET_ROUTES
        self.assertIn("/api/rolecheck", _GET_ROUTES)
        self.assertIn("/api/rolecheck", _ARCHIVE_ROUTES)
        code, js = self.get()
        self.assertEqual(code, 200)
        self.assertTrue(js["known"])
        self.assertEqual(js["ship"]["id"], 52)
        for bad in ("?ship=x", "", "?ship=1.5", "?ship=" + "9" * 5000):
            self.assertEqual(self.get(bad)[0], 400, bad[:20])

    def test_unknown_ship_answers_without_a_cache_entry(self):
        self.get()                                            # the archive is loaded
        before = set(self.app._cache)
        for sid in ("-5", "999", "10" * 40):
            code, js = self.get("?ship=" + sid)
            self.assertEqual((code, js["error"]), (200, "unknown ship"))
        self.assertEqual(set(self.app._cache), before, "arbitrary ids do not fill the cache")

    def test_one_cache_key_for_all_ships(self):
        self.get("?ship=52")
        self.get("?ship=7")
        self.assertEqual([k for k in self.app._cache if k.startswith("rolecheck")], ["rolecheck"])

    def builds(self, change=None):
        """Builds made by two requests, `change` done between a first answer and them."""
        from unittest import mock
        self.get()
        with mock.patch("time.time", return_value=__import__("time").time()), \
                mock.patch("fis.rolecheck.build", wraps=rc.build) as built:
            self.get()
            self.assertEqual(built.call_count, 0, "an unchanged state is answered from the memo")
            if change:
                change()
            self.get()
            self.get()
            return built.call_count

    def test_memo_invalidates_on_outfitting_change(self):
        self.assertEqual(self.builds(lambda: self.put("Outfitting.json", OUTFITTING)), 1)

    def test_memo_invalidates_on_cargo_change(self):
        self.assertEqual(self.builds(lambda: self.put("Cargo.json", {"Vessel": "Ship", "Inventory": []})), 1)

    def test_memo_invalidates_on_commander_switch(self):
        """Another commander has no such ship: the answer of the first one is not served again."""
        import json
        import os
        self.assertTrue(self.get()[1]["known"])
        with open(os.path.join(self.tmp, FILE), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(_ev("10:00:00", "LoadGame", FID="F2", Commander="Other", Ship="cobramkiii", ShipID=3)) + chr(10))
        self.app.archive.refresh(force=True)                  # the poller's job, not the throttled one of a request
        self.assertEqual(self.get()[1]["error"], "unknown ship")

    def test_memo_invalidates_on_edd_toggle(self):
        from unittest import mock
        edd = {"v": None}
        with mock.patch.object(self.app.archive, "edd_source", lambda: edd["v"]), \
                mock.patch.object(rc, "edd_outfitting", return_value=[]):
            self.assertEqual(self.builds(lambda: edd.update(v="x")), 1)

    def test_memo_changes_with_the_ship(self):
        self.get("?ship=52")
        self.assertEqual(self.get("?ship=7")[1]["ship"]["id"], 7)
        self.assertEqual(self.get("?ship=52")[1]["ship"]["id"], 52)


def _panel():
    with open(PANEL, encoding="utf-8") as fh:
        return fh.read()


class Panel(unittest.TestCase):
    """The role check panel (task 6): source checks, like test_targetbuild_page."""

    def test_every_rule_has_a_text(self):
        js = _panel()
        block = js[js.index("const RULE_TEXT"):js.index("const MARK")]
        keys = set(re.findall(r'"([a-z]+\.[a-z_]+)":', block))
        ids = {r.id for rules in rc.RULES.values() for r in rules}
        self.assertEqual(ids - keys, set(), "a rule without a text")
        self.assertEqual(keys - ids, set(), "a text without a rule")

    def test_note_says_without_guarantee(self):
        js = _panel()
        self.assertIn("Without guarantee, as a first help.", js)
        de = test_i18n.german()
        note = next(k for k in de if k.endswith("Without guarantee, as a first help."))
        self.assertTrue(de[note].endswith("Ohne Gewähr, als erste Hilfe."))
        self.assertIn("Rumpf-Sonderregeln und Energie werden nicht geprüft", de[note])

    def test_wired_in_air_wing(self):
        with open(os.path.join(WEB, "js", "views", "carrier.js"), encoding="utf-8") as fh:
            js = fh.read()
        self.assertRegex(js, r'import \{[^}]*\broleCheckRow\b[^}]*\} from "\./rolecheck\.js"')
        self.assertIn("roleCheckBusy", js)
        start = js.index("function airWing()")
        air = js[start:js.index("\nfunction ", start + 10)]
        self.assertIn("roleCheckRow(", air)
        self.assertIn("fis.cag.check", js)
        self.assertIn('"role check"', js)
        de = test_i18n.german()
        self.assertEqual(de[next(k for k in de if k.endswith("role check"))], "Rollen-Check")
        others = []                      # the panel is AIR WING's; SHIP TASK (5.6) takes only the names of the checks
        for p in glob.glob(os.path.join(WEB, "js", "**", "*.js"), recursive=True):
            with open(p, encoding="utf-8") as fh:
                if "rolecheck.js" in fh.read().replace('import { RULE_TEXT } from "./rolecheck.js"', "") and p != PANEL:
                    others.append(p)
        self.assertEqual([os.path.basename(p) for p in others], ["carrier.js"])

    def test_phone_layout_hides_the_role_dots_columns(self):
        """The phone rule hides the six role dots; it must follow the column order of the table head."""
        with open(os.path.join(WEB, "js", "views", "carrier.js"), encoding="utf-8") as fh:
            js = fh.read()
        head = js[js.index("const head = el("):]
        head = head[:head.index("const search")]
        order = [m.group(0) for m in re.finditer(r'el\("th"|th\("\w+"|\.\.\.ROLES\.map', head)]
        self.assertEqual(order[:5], ['el("th"', 'el("th"', 'th("ship"', 'th("where"', "...ROLES.map"],
                         "head order changed: update the phone rule")
        first = 5
        with open(os.path.join(WEB, "css", "fis.css"), encoding="utf-8") as fh:
            css = fh.read()
        for tag in ("td", "th"):
            self.assertIn(".lay-phone .cag %s:nth-child(n+%d):nth-child(-n+%d) { display: none; }"
                          % (tag, first, first + 5), css)

    def test_rerender_keeps_the_open_row(self):
        with open(os.path.join(WEB, "js", "views", "carrier.js"), encoding="utf-8") as fh:
            js = fh.read()
        self.assertIn("checkKept", js)
        self.assertIn('"aria-label": t("role check")', js)

    def test_readme_bullet(self):
        root = os.path.dirname(os.path.dirname(WEB))
        with open(os.path.join(root, "README.md"), encoding="utf-8") as fh:
            text = fh.read()
        sec = text[text.index("## What changed in 5.4"):]
        nxt = sec.find("\n## ", 5)
        sec = sec[:nxt] if nxt > 0 else sec
        bullet = [ln for ln in sec.splitlines() if ln.startswith("* **ROLE CHECK**")]
        self.assertEqual(len(bullet), 1)
        self.assertIn("without guarantee", bullet[0])
        self.assertIn("AIR WING", bullet[0])

    def test_links_open_on_click_only(self):
        js = _panel()
        self.assertIn('target: "_blank", rel: "noopener noreferrer"', js)
        self.assertIn("https://edsy.org/", js)
        self.assertIn("https://coriolis.io/", js)
        self.assertRegex(js, r"startsWith\(prefix\)", "a link of the answer is checked against its planner")
        self.assertNotIn("fetch(", js)
        self.assertNotIn("http://", js)

    def test_answer_goes_into_the_page_as_text(self):
        js = _panel()
        self.assertNotIn("innerHTML", js)
        self.assertNotRegex(js, r"\bhtml:\s")

    def test_german_for_every_text(self):
        de = test_i18n.german()
        keys = [json.loads('"%s"' % m.group(1)) for m in test_i18n._CALL.finditer(_panel())]
        self.assertEqual([k for k in keys if k not in de], [])

    def test_stale_places_marked_and_levels_known(self):
        js = _panel()
        for lv in rc.LEVELS:
            self.assertRegex(js, r"\b%s: N_\(" % lv)
        seen = js[js.index("function seenLine"):js.index("function day")]
        self.assertRegex(seen, r"if \(h\.stale\) bits\.push\(t\(\"older than 30 days\"\)\)", "stale text only on the stale branch")
        self.assertRegex(seen, r"h\.stale \? \"c-dim rc-stale\"", "stale places are grey")

    def test_links_only_with_a_planner_prefix(self):
        js = _panel()
        link = js[js.index("function linkRow"):]
        self.assertEqual(len(re.findall(r"href:", link)), 1, "one href source in the link row")
        self.assertRegex(link, r"typeof url === \"string\" && url\.startsWith\(prefix\)")
        self.assertIn('"https://edsy.org/"', js)
        self.assertIn('"https://coriolis.io/"', js)
        self.assertEqual(len(re.findall(r"href:", js)), 2, "the planner link and the ENGINEERS anchor only")

    def test_not_found_only_for_findable_checks(self):
        js = _panel()
        fb = js[js.index("function findBlock"):js.index("const line")]
        self.assertIn("c.findable", fb)
        self.assertLess(fb.index("c.findable"), fb.index("not found in your storage"))

    def test_retry_is_per_cell_and_loading_is_visible(self):
        js = _panel()
        self.assertNotRegex(js, r'archiveRetry\("rolecheck:" \+ ship\.id,', "a second row of one ship keeps its retry")
        self.assertIn("serial", js)
        self.assertIn("export function roleCheckBusy", js)

    @unittest.skipUnless(__import__("shutil").which("node"), "node not installed")
    def test_busy_only_before_the_first_answer(self):
        """C-m7: while the journals are read the row is no longer busy - it can be closed or switched."""
        from tests.test_targetbuild_page import DOM_STUBS, run_view
        stubs = DOM_STUBS + """
let resolve = null;
const getJSON = () => new Promise((r) => { resolve = r; });
"""
        body = """
const row = roleCheckRow({ id: 7 }, "mining", 3);
const before = roleCheckBusy(row);
resolve({ pending: true, reason: "archive" }); await tick(); await tick();
process.stdout.write(JSON.stringify([before, roleCheckBusy(row), retries.length]));
"""
        self.assertEqual(run_view(PANEL, stubs, body), [True, False, 1])

    def test_open_row_can_always_be_closed(self):
        with open(os.path.join(WEB, "js", "views", "carrier.js"), encoding="utf-8") as fh:
            js = fh.read()
        tog = js[js.index("const toggleCheck"):js.index("const rows = list.flatMap")]
        self.assertIn("checkId !== String(s.id)", tog[:tog.index("return;")], "busy only blocks another ship")

    def test_cell_background_is_a_theme_token(self):
        with open(os.path.join(WEB, "css", "fis.css"), encoding="utf-8") as fh:
            css = fh.read()
        rule = next(ln for ln in css.splitlines() if ln.startswith(".rc-cell {"))
        self.assertNotIn("rgba(0", rule.replace(" ", ""))
        self.assertIn("var(--", rule[rule.index("background"):])

    def test_flown_now_unknown_ship_and_chip(self):
        js = _panel()
        self.assertIn("h.current", js)
        self.assertIn("flown now", js)
        self.assertIn("unknown ship", js)
        self.assertNotIn('"off"', js, "level chips are not the .4 opacity chip")
        self.assertNotIn("export async function", js)
        de = test_i18n.german()
        self.assertEqual(de.get("flown now"), "wird gerade geflogen")


if __name__ == "__main__":
    unittest.main()
