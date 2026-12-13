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


if __name__ == "__main__":
    unittest.main()
