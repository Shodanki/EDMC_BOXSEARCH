# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""TARGET BUILD T2: our own name tables."""
import re
import unittest

from fis import fleet
from fis import targetnames as tn


class TargetNamesTest(unittest.TestCase):
    def test_ship_symbols_and_unknown(self):
        self.assertEqual(tn.ship_symbol("Kestrel Mk II", {}), "smallcombat01_nx")
        self.assertEqual(tn.ship_symbol("kestrel_mk_ii", {}), "smallcombat01_nx")
        self.assertIsNone(tn.ship_symbol("Testship Mk IX", {}))
        self.assertEqual(tn.ship_symbol("Testship Mk IX", {"testshipmkix": "testship"}), "testship")
        self.assertEqual(tn.ship_symbol("independant_trader", {}), "independant_trader")
        self.assertIsNone(tn.ship_symbol(None, {}))
        for k, v in (("mandalay", "mandalay"), ("anaconda", "anaconda"), ("pythonmkii", "python_nx"),
                     ("type8transporter", "type8"), ("kraitmkii", "krait_mkii")):
            self.assertEqual(tn.SHIPS[k], v)
        self.assertEqual(tn.norm("Kestrel Mk II"), "kestrelmkii")

    def test_every_group_family_is_known_to_the_fis(self):
        for key, row in tn.GROUPS.items():
            self.assertEqual(key, tn.norm(key))
            self.assertIn(row["slot"], ("hardpoint", "utility", "optional"), key)
            self.assertIsInstance(row["rated"], bool)
            fam = row["family"]
            raw = (fam + "_x").replace("hpt_", "").replace("int_", "").replace("_", " ").strip()
            self.assertNotEqual(fleet.module_name(fam + "_x"), raw, "%s: %s unknown to fleet._NAMES" % (key, fam))
        for _slot, fam in tn.CORE.values():
            self.assertTrue(fam.startswith("int_"))

    def test_variants_and_core_rows(self):
        self.assertEqual(tn.VARIANTS[("frameShiftDrive", "frameshiftdrivesco")], ("int_hyperdrive_overcharge", None))
        self.assertEqual(tn.VARIANTS[("thrusters", "mkiiagileboostthrusters")], ("int_mkiiagileboost_engine", None))
        self.assertEqual(tn.VARIANTS[("thrusters", "enhancedperformancethrusters")], ("int_engine_fast", None))
        self.assertEqual(tn.VARIANTS[("shieldgenerator", "biweaveshieldgenerator")],
                         ("int_shieldgenerator_fast", None))
        self.assertEqual(tn.VARIANTS[("shieldgenerator", "prismaticshieldgenerator")],
                         ("int_shieldgenerator_strong", None))
        self.assertEqual(tn.CORE["powerPlant"], ("PowerPlant", "int_powerplant"))
        self.assertEqual(tn.CORE["sensors"], ("Radar", "int_sensors"))
        self.assertEqual(tn.CORE["fuelTank"], ("FuelTank", "int_fueltank"))
        self.assertEqual(len(tn.CORE), 7)
        self.assertEqual(tn.ARMOUR["lightweightalloy"], "grade1")
        self.assertEqual(tn.ARMOUR["mirroredsurfacecomposite"], "mirrored")
        self.assertEqual(tn.GROUPS["shieldcellbank"], {"family": "int_shieldcellbank", "slot": "optional",
                                                       "rated": True})
        self.assertEqual(tn.GROUPS["plasmaaccelerator"]["slot"], "hardpoint")
        self.assertFalse(tn.GROUPS["plasmaaccelerator"]["rated"])
        self.assertEqual(tn.GROUPS["shieldbooster"], {"family": "hpt_shieldbooster", "slot": "utility",
                                                      "rated": True})
        self.assertEqual(tn.GROUPS["pointdefence"]["family"], "hpt_plasmapointdefence")
        self.assertFalse(tn.GROUPS["heatsinklauncher"]["rated"])
        self.assertEqual(tn.GROUPS["hullreinforcementpackage"]["family"], "int_hullreinforcement")
        self.assertEqual(tn.GROUPS["missilerack"]["family"], "hpt_dumbfiremissilerack")
        self.assertEqual(tn.GROUPS["seekermissilerack"]["family"], "hpt_basicmissilerack")
        self.assertEqual(tn.MATERIAL_EXCEPTIONS["untypicalshieldscans"], "shielddensityreports")
        # family_of strips size, class and mount
        self.assertEqual(tn.family_of("int_shieldgenerator_size5_class3_fast"), "int_shieldgenerator_fast")
        self.assertEqual(tn.family_of("hpt_plasmaaccelerator_fixed_large"), "hpt_plasmaaccelerator")
        self.assertEqual(tn.family_of("int_hyperdrive_overcharge_size4_class5"), "int_hyperdrive_overcharge")
        for fam in {r["family"] for r in tn.GROUPS.values()}:
            self.assertEqual(tn.family_of(fam + "_size3_class4"), fam)
        # utility groups are the ones the FIS does not count as weapons
        for row in tn.GROUPS.values():
            self.assertEqual(row["slot"] == "utility", row["family"].startswith(fleet._UTILITY_NOT_WEAPON))

    # synthetic copies of symbols seen in real journals: family_of must land on the group's row
    REAL = (
        ("planetaryapproachsuite", "int_planetapproachsuite_advanced"),
        ("standarddockingcomputer", "int_dockingcomputer_standard"),
        ("advanceddockingcomputer", "int_dockingcomputer_advanced"),
        ("shutdownfieldneutraliser", "hpt_antiunknownshutdown_tiny_v2"),
        ("guardianfsdbooster", "int_guardianfsdbooster_size5"),
        ("guardianfsdbooster", "int_guardianfsdbooster_size4"),
        ("railgun", "hpt_railgun_fixed_medium"),
        ("fighterhangar", "int_fighterbaymk2_size5_class1_free"),
        ("fighterhangar", "int_fighterbay_size5_class1"),
        ("planetaryvehiclehangar", "int_mkiilargebuggybay_size4_class3_free"),
        ("planetaryvehiclehangar", "int_buggybay_size2_class1"),
        ("cargorack", "int_largecargorack_size7_class1"),
        ("xenoscanner", "hpt_xenoscanner_advanced_tiny"),
        ("xenoscanner", "hpt_xenoscanner_basic_tiny"),
        ("axmulticannon", "hpt_atmulticannon_turret_medium_v2"),
        ("miningmultilimpetcontroller", "int_multidronecontrol_miningv2_size5_class5"),
        ("miningmultilimpetcontroller", "int_multidronecontrol_mining_size3_class3"),
        ("operationsmultilimpetcontroller", "int_multidronecontrol_operations_size3_class4"),
        ("rescuemultilimpetcontroller", "int_multidronecontrol_rescue_size3_class3"),
        ("universalmultilimpetcontroller", "int_multidronecontrol_universal_size7_class3"),
        ("economyclasspassengercabin", "int_passengercabin_size4_class1"),
        ("luxurypassengercabin", "int_passengercabin_size5_class4"),
        ("guardiannanitetorpedopylon", "hpt_atventdisruptorpylon_fixed_medium"),
        ("mininglance", "hpt_miningtoolv2_fixed_large"),
        ("plasmaaccelerator", "hpt_plasmaaccelerator_fixed_large"),
        ("shieldbooster", "hpt_shieldbooster_size0_class3"),
        ("hullreinforcementpackage", "int_hullreinforcement_size2_class2"),
    )

    def test_real_journal_items_land_on_their_group(self):
        for key, item in self.REAL:
            self.assertIn(tn.family_of(item), tn.families(tn.GROUPS[key]), (key, item))

    def test_weapon_variants_land_on_no_row(self):
        for item in ("hpt_railgun_fixed_medium_burst", "hpt_multicannon_turret_small_strong",
                     "hpt_plasmaaccelerator_fixed_large_advanced"):
            fam = tn.family_of(item)
            self.assertFalse(any(fam in tn.families(r) for r in tn.GROUPS.values()), item)

    def test_added_groups_ships_and_variants(self):
        self.assertEqual(tn.SHIPS["cobramkv"], "cobramkv")
        self.assertEqual(tn.SHIPS["lynxhighliner"], "mediumtransport01")
        self.assertFalse(tn.GROUPS["economyclasspassengercabin"]["rated"])
        for k in ("miningmultilimpetcontroller", "miningmultilimpet", "scanjammer", "silentrunningmkii",
                  "guardianhullreinforcementpackage", "manifestscanneutraliser", "fsddestabiliserminelauncher"):
            self.assertIn(k, tn.GROUPS)
        self.assertEqual(tn.GROUPS["fsddestabiliserminelauncher"]["slot"], "hardpoint")
        self.assertEqual(tn.VARIANTS[("thrusters", "mkiigravityoptimisedthrusters")],
                         ("int_engine_gravityoptimised_mkii", None))
        self.assertIn("Mining Lance", fleet.module_name("hpt_miningtoolv2_fixed_large"))

    def test_ratings(self):
        self.assertEqual(tn.RATING["A"], 5)
        self.assertEqual(tn.RATING["E"], 1)
        self.assertNotIn("I", tn.RATING)

    def test_tables_are_our_own_short_rows(self):
        self.assertLessEqual(len(tn.GROUPS), 120)
        self.assertLessEqual(len(tn.SHIPS), 80)
        self.assertLessEqual(len(tn.MATERIAL_EXCEPTIONS), 20)
        rx = re.compile(r"https?:|www\.|inara|edsy|\d{5,}", re.I)
        tables = (tn.SHIPS, tn.ARMOUR, tn.MATERIAL_EXCEPTIONS, tn.RATING, tn.CORE, tn.VARIANTS, tn.GROUPS)
        for table in tables:
            for k, v in table.items():
                self.assertIsNone(rx.search(repr((k, v))), (k, v))


class TargetNamesShownTest(unittest.TestCase):
    """T9 review: no raw journal or Coriolis key reaches the page."""

    def test_ship_names_core_names_and_variants(self):
        self.assertEqual(tn.ship_name("smallcombat01_nx"), "Kestrel Mk II")
        self.assertEqual(tn.ship_name("some_new_ship"), "Some New Ship")
        for sym in tn.SHIPS.values():
            self.assertIn(sym, tn.SHIP_NAMES, sym)
        self.assertEqual(set(tn.CORE_NAMES), set(tn.CORE))
        for fam, _n in ((v[0], k) for k, v in tn.VARIANTS.items()):
            name = fleet.module_name(fam + "_size5_class5")
            self.assertNotIn("_", name, fam)
            self.assertNotIn("size5", name, fam)
        self.assertEqual(fleet.module_name("int_mkiiagileboost_engine_size5_class5"), "Mk II Agile Thrusters 5A")


if __name__ == "__main__":
    unittest.main()
