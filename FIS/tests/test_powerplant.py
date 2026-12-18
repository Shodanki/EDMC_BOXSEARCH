# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Stock power plant capacity: the table and its use in SHIP (17.12.2026: an Eagle's 2A plant was "unknown")."""
import tempfile
import unittest

from fis import fleet as fl
from fis import powerplant, shipview


class PowerPlantTest(unittest.TestCase):

    def test_values_seen_as_original_value_in_journals(self):
        # OriginalValue of PowerCapacity on engineered plants in the developer's journals, 17.12.2026
        seen = {"int_powerplant_size3_class2": 9.0, "int_powerplant_size3_class5": 12.0,
                "int_powerplant_size4_class5": 15.6, "int_powerplant_size5_class1": 13.6,
                "int_powerplant_size5_class5": 20.4, "int_powerplant_size6_class5": 25.2,
                "int_powerplant_size7_class5": 30.0, "int_powerplant_size8_class5": 36.0}
        for item, mw in seen.items():
            self.assertEqual(powerplant.stock_capacity(item), mw, item)

    def test_every_symbol(self):
        self.assertEqual(powerplant.stock_capacity("Int_Powerplant_Size2_Class5"), 9.6)
        self.assertEqual(powerplant.stock_capacity("int_powerplant_size8_class1"), 24.0)
        self.assertEqual(powerplant.stock_capacity("Int_PowerPlant_Size2_Class1_free"), 6.4)
        self.assertEqual(powerplant.stock_capacity("Int_GuardianPowerplant_Size5"), 26.9)
        self.assertEqual(powerplant.stock_capacity("int_guardianpowerplant_size8"), 47.5)
        self.assertEqual(len(powerplant.STANDARD) * 5 + len(powerplant.GUARDIAN), 42)
        for bad in ("int_engine_size3_class5", "int_powerplant_size9_class5", "int_powerplant_size2_class6",
                    "", None, "int_missing_powerplant"):
            self.assertIsNone(powerplant.stock_capacity(bad), bad)

    def test_ship_uses_stock_unless_engineered(self):
        with tempfile.TemporaryDirectory() as d:
            ar = fl.Archive(d)
            plain = {"Modules": [{"Slot": "PowerPlant", "Item": "int_powerplant_size2_class5"}]}
            self.assertEqual(shipview._ship_modules(plain, {}, ar)[1], 9.6)
            eng = {"Modules": [{"Slot": "PowerPlant", "Item": "int_powerplant_size2_class5", "Engineering": {
                "BlueprintName": "PowerPlant_Boosted", "Level": 1,
                "Modifiers": [{"Label": "PowerCapacity", "Value": 10.5, "OriginalValue": 9.6}]}}]}
            self.assertEqual(shipview._ship_modules(eng, {}, ar)[1], 10.5)
            self.assertIsNone(shipview._ship_modules({"Modules": []}, {}, ar)[1])

    def test_guardian_plant_has_a_name(self):
        self.assertEqual(fl.module_name("int_guardianpowerplant_size5"), "Guardian Hybrid Power Plant")


if __name__ == "__main__":
    unittest.main()
