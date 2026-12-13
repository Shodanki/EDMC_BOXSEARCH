# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""TARGET BUILD T4: comparing a target with the ship's Loadout."""
import copy
import random
import unittest

from fis import targetbuild as tb
from tests import targetbuild_fixture as fx

TARGET = tb.parse(fx.text())


def _lo(**changes):
    """The fixture Loadout with some slots replaced: slot -> item (None removes it) or a module dict."""
    lo = copy.deepcopy(fx.LOADOUT)
    mods = {m["Slot"]: m for m in lo["Modules"]}
    for slot, v in changes.items():
        if v is None:
            mods.pop(slot, None)
        else:
            mods[slot] = fx._mod(slot, v) if isinstance(v, str) else dict(v, Slot=slot)
    lo["Modules"] = list(mods.values())
    return lo


def _rows(res, group, label=None):
    return [r for r in res["rows"] if r["group"] == group and (label is None or r["target"] == label)]


def _eng(**kw):
    return dict({"EngineerID": 300100, "Engineer": "Test Engineer A", "BlueprintName": "PowerPlant_Boosted",
                 "Level": 4, "Quality": 0.5, "ExperimentalEffect": "special_powerplant_highcharge"}, **kw)


class CompareTest(unittest.TestCase):
    def test_multiset_ignores_slot_order(self):
        base = tb.compare(TARGET, fx.LOADOUT, [])
        lo = copy.deepcopy(fx.LOADOUT)
        hp = [m for m in lo["Modules"] if "Hardpoint" in m["Slot"] and not m["Slot"].startswith("Tiny")]
        slots = [m["Slot"] for m in hp]
        for m, s in zip(hp, reversed(slots)):
            m["Slot"] = s
        res = tb.compare(TARGET, lo, [])
        plasma = _rows(res, "hardpoint", "Plasma Accelerator 3B Fixed")[0]
        self.assertEqual(plasma["state"], "fit")
        self.assertEqual(res["counts"], base["counts"])
        ut = _rows(res, "utility")
        self.assertEqual({r["target"]: r["state"] for r in ut},
                         {"Shield Booster 0A": "fit", "Point Defence 0I": "fit", "Heat Sink Launcher": "fit"})
        for seed in (1, 2, 3):
            lo2 = copy.deepcopy(fx.LOADOUT)
            random.Random(seed).shuffle(lo2["Modules"])
            self.assertEqual(tb.compare(TARGET, lo2, [])["counts"], base["counts"])

    def test_fixture_counts(self):
        res = tb.compare(TARGET, fx.LOADOUT, [])
        c = res["counts"]
        self.assertEqual(set(c), {"fit", "eng", "wrong", "missing", "stored", "unchecked", "remove"})
        self.assertEqual(c["unchecked"], 1)
        self.assertEqual(c["remove"], 1)                      # the second fitted plasma
        self.assertEqual(c["eng"], 1)                         # the power plant: G3 of G4 + experimental
        self.assertEqual(c["wrong"], 0)
        self.assertEqual(c["missing"], 0)
        pp = _rows(res, "core", "powerPlant 5A")[0] if _rows(res, "core", "powerPlant 5A") else None
        self.assertIsNotNone(pp)
        self.assertEqual((pp["state"], pp["missing"], pp["grade_now"]), ("eng", ["grade", "experimental"], 3))

    def test_wrong_rating_and_size(self):
        for item in ("int_shieldcellbank_size3_class4", "int_shieldcellbank_size2_class5"):
            res = tb.compare(TARGET, _lo(Slot02_Size3=item), [])
            row = _rows(res, "optional", "Shield Cell Bank 3A")[0]
            self.assertEqual(row["state"], "wrong", item)
            self.assertTrue(row["now"])
            self.assertEqual(res["counts"]["wrong"], 1)

    def test_size_does_not_fit(self):
        t = copy.deepcopy(fx.EXPORT)
        t["components"]["internal"].append(fx._item("Shield Cell Bank", 6, "A"))
        res = tb.compare(tb.parse(fx.text(t)), fx.LOADOUT, [])
        row = _rows(res, "optional", "Shield Cell Bank 6A")[0]
        self.assertEqual(row["state"], "missing")
        self.assertIs(row["fits_known"], False)
        self.assertIs(_rows(res, "optional", "Shield Cell Bank 3A")[0]["fits_known"], True)

    def test_engineering_grade_case_quality_and_experimental(self):
        want = TARGET["modules"][0]["eng"]
        self.assertEqual(want["grade"], 4)
        self.assertEqual(tb.eng_state(want, _eng(Level=3, ExperimentalEffect=None)),
                         ("eng", ["grade", "experimental"]))
        self.assertEqual(tb.eng_state(want, _eng(Level=3, ExperimentalEffect="special_powerplant_highcharge")),
                         ("eng", ["grade"]))
        self.assertEqual(tb.eng_state(want, _eng(BlueprintName="powerplant_boosted",
                                                 ExperimentalEffect="SPECIAL_POWERPLANT_HIGHCHARGE")), ("fit", []))
        self.assertEqual(tb.eng_state(want, _eng(Level=5, Quality=0.4)), ("fit", []))
        self.assertEqual(tb.eng_state(want, _eng(ExperimentalEffect=None)), ("eng", ["experimental"]))
        self.assertEqual(tb.eng_state(want, _eng(BlueprintName="PowerPlant_LowEmissions")), ("eng", ["blueprint"]))
        self.assertEqual(tb.eng_state(want, None), ("eng", ["blueprint"]))
        self.assertEqual(tb.eng_state(want, {}), ("eng", ["blueprint"]))
        self.assertEqual(tb.eng_state(want, _eng(EngineerID=399999, Engineer=None)), ("fit", []))
        self.assertEqual(tb.eng_state(None, None), ("fit", []))
        self.assertEqual(tb.eng_state(None, _eng()), ("fit", []))

    def test_engineering_through_compare(self):
        res = tb.compare(TARGET, _lo(PowerPlant=dict(fx._mod("PowerPlant", "int_powerplant_size5_class5"),
                                                     Engineering=_eng())), [])
        self.assertEqual(_rows(res, "core", "powerPlant 5A")[0]["state"], "fit")

    def test_unchecked_and_remove(self):
        res = tb.compare(TARGET, _lo(LargeHardpoint3="hpt_multicannon_gimbal_large"), [])
        unc = _rows(res, "hardpoint", "Mk II Test Variant")[0]
        self.assertEqual((unc["state"], unc["now"]), ("unchecked", None))
        rem = [r for r in res["rows"] if r["state"] == "remove"]
        names = sorted(r["now"] for r in rem)
        self.assertEqual(len(rem), 2)                           # the spare plasma and the gimballed cannon
        self.assertTrue(any("ulti" in n for n in names))
        self.assertTrue(all(r["target"] is None for r in rem))
        self.assertEqual(res["counts"]["remove"], 2)

    def test_stored_module_found(self):
        st = {"item": "hpt_shieldbooster_size0_class5", "eng": None, "level": None, "market": 42,
              "system": "Testia AB-C d1-5", "name": "Shield Booster"}
        lo = _lo(TinyHardpoint1=None)
        res = tb.compare(TARGET, lo, [st])
        row = _rows(res, "utility", "Shield Booster 0A")[0]
        self.assertEqual(row["state"], "missing")
        self.assertEqual((row["stored"]["count"], row["stored"]["system"], row["stored"]["market"],
                          row["stored"]["where"]), (1, "Testia AB-C d1-5", 42, "station"))
        self.assertEqual(res["counts"]["stored"], 1)
        eng = dict(st, eng="ShieldBooster_Resistive", level=3, market=43, system="Other Sys")
        res = tb.compare(TARGET, lo, [st, eng])
        self.assertEqual(_rows(res, "utility", "Shield Booster 0A")[0]["stored"]["market"], 43)
        res = tb.compare(TARGET, lo, [dict(st, place="carrier")])
        self.assertEqual(_rows(res, "utility", "Shield Booster 0A")[0]["stored"]["where"], "carrier")
        res = tb.compare(TARGET, fx.LOADOUT, [st])                # fitted: nothing to look up
        self.assertEqual(res["counts"]["stored"], 0)

    def test_step_ranges(self):
        res = tb.compare(TARGET, fx.LOADOUT, [])
        step = _rows(res, "core", "powerPlant 5A")[0]["step"]
        self.assertEqual({k: step[k] for k in ("blueprint", "from_grade", "quality", "to_grade", "exp")},
                         {"blueprint": "PowerPlant_Boosted", "from_grade": 3, "quality": 1.0, "to_grade": 4,
                          "exp": "special_powerplant_highcharge"})
        self.assertEqual(sorted(step["grades"]), [1, 2, 3, 4])
        self.assertEqual(step["exp_components"], {"Grid Resistors": 5, "Vanadium": 3})
        self.assertTrue(step["label"])
        bare = tb.compare(TARGET, _lo(PowerPlant="int_powerplant_size5_class5"), [])
        self.assertEqual(_rows(bare, "core", "powerPlant 5A")[0]["step"]["from_grade"], 0)
        other = dict(fx._mod("PowerPlant", "int_powerplant_size5_class5"),
                     Engineering=_eng(BlueprintName="PowerPlant_LowEmissions"))
        self.assertEqual(_rows(tb.compare(TARGET, _lo(PowerPlant=other), []), "core",
                               "powerPlant 5A")[0]["step"]["from_grade"], 0)
        self.assertIsNone(_rows(res, "core", "thrusters 5A")[0]["step"] if _rows(res, "core", "thrusters 5A")
                          else None)

    def test_missing_module_and_family_aliases(self):
        res = tb.compare(TARGET, _lo(Slot03_Size2=None), [])
        row = _rows(res, "optional", "Cargo Rack 2E")[0]
        self.assertEqual(row["state"], "missing")
        t = copy.deepcopy(fx.EXPORT)
        t["components"]["internal"] = [fx._item("Planetary Approach Suite", 1, "I"),
                                       fx._item("Guardian FSD Booster", 5, "A")]
        lo = _lo(Slot04_Size1="int_planetapproachsuite_advanced", Slot05_Size5="int_guardianfsdbooster_size5")
        res = tb.compare(tb.parse(fx.text(t)), lo, [])
        self.assertEqual([r["state"] for r in res["rows"] if r["group"] == "optional" and r["target"]],
                         ["fit", "fit"])

    def test_core_wrong_and_armour(self):
        res = tb.compare(TARGET, _lo(Radar="int_sensors_size3_class5", Armour="smallcombat01_nx_armour_grade2"), [])
        self.assertEqual(_rows(res, "core", "sensors 2A")[0]["state"], "wrong")
        self.assertEqual(_rows(res, "armour")[0]["state"], "wrong")
        res = tb.compare(TARGET, _lo(Radar=None, Armour=None), [])
        self.assertEqual(_rows(res, "core", "sensors 2A")[0]["state"], "missing")
        self.assertEqual(_rows(res, "armour")[0]["state"], "missing")


if __name__ == "__main__":
    unittest.main()
