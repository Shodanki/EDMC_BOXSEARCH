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
        self.assertEqual(c["remove"], 0)                      # the spare plasma sits beside an unchecked target
        self.assertEqual(c["eng"], 1)                         # the power plant: G3 of G4 + experimental
        self.assertEqual(c["wrong"], 0)
        self.assertEqual(c["missing"], 0)
        pp = _rows(res, "core", "Power Plant 5A")[0]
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
        self.assertEqual(tb.eng_state(want, _eng(BlueprintName="PowerPlant_LowEmissions")),
                         ("eng", ["blueprint", "grade", "experimental"]))
        self.assertEqual(tb.eng_state(want, None), ("eng", ["blueprint", "grade", "experimental"]))
        self.assertEqual(tb.eng_state(want, {}), ("eng", ["blueprint", "grade", "experimental"]))
        self.assertEqual(tb.eng_state(dict(want, exp=None), None), ("eng", ["blueprint", "grade"]))
        self.assertEqual(tb.eng_state(dict(want, grade=0, exp=None), None), ("eng", ["blueprint"]))
        self.assertEqual(tb.eng_state(want, _eng(EngineerID=399999, Engineer=None)), ("fit", []))
        self.assertEqual(tb.eng_state(None, None), ("fit", []))
        self.assertEqual(tb.eng_state(None, _eng()), ("fit", []))

    def test_engineering_through_compare(self):
        res = tb.compare(TARGET, _lo(PowerPlant=dict(fx._mod("PowerPlant", "int_powerplant_size5_class5"),
                                                     Engineering=_eng())), [])
        self.assertEqual(_rows(res, "core", "Power Plant 5A")[0]["state"], "fit")

    def test_unchecked_and_remove(self):
        res = tb.compare(TARGET, _lo(LargeHardpoint3="hpt_multicannon_gimbal_large",
                                     TinyHardpoint3="hpt_chafflauncher_tiny"), [])
        unc = _rows(res, "hardpoint", "Mk II Test Variant")[0]
        self.assertEqual((unc["state"], unc["now"]), ("unchecked", None))
        rem = [r for r in res["rows"] if r["state"] == "remove"]
        self.assertEqual(len(rem), 1)                           # hardpoint leftovers sit beside an unchecked row
        self.assertEqual((rem[0]["group"], rem[0]["target"]), ("utility", None))
        self.assertTrue(rem[0]["now"])
        self.assertEqual(res["counts"]["remove"], 1)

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
        step = _rows(res, "core", "Power Plant 5A")[0]["step"]
        self.assertEqual({k: step[k] for k in ("blueprint", "from_grade", "quality", "to_grade", "exp")},
                         {"blueprint": "PowerPlant_Boosted", "from_grade": 3, "quality": 1.0, "to_grade": 4,
                          "exp": "special_powerplant_highcharge"})
        self.assertEqual(sorted(step["grades"]), [1, 2, 3, 4])
        self.assertEqual(step["exp_components"], {"Grid Resistors": 5, "Vanadium": 3})
        self.assertTrue(step["label"])
        bare = tb.compare(TARGET, _lo(PowerPlant="int_powerplant_size5_class5"), [])
        self.assertEqual(_rows(bare, "core", "Power Plant 5A")[0]["step"]["from_grade"], 0)
        other = dict(fx._mod("PowerPlant", "int_powerplant_size5_class5"),
                     Engineering=_eng(BlueprintName="PowerPlant_LowEmissions"))
        self.assertEqual(_rows(tb.compare(TARGET, _lo(PowerPlant=other), []), "core",
                               "Power Plant 5A")[0]["step"]["from_grade"], 0)
        self.assertIsNone(_rows(res, "core", "MkII Agile Boost Thrusters")[0]["step"])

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
        self.assertEqual(_rows(res, "core", "Sensors 2A")[0]["state"], "wrong")
        self.assertEqual(_rows(res, "armour")[0]["state"], "wrong")
        res = tb.compare(TARGET, _lo(Radar=None, Armour=None), [])
        self.assertEqual(_rows(res, "core", "Sensors 2A")[0]["state"], "missing")
        self.assertEqual(_rows(res, "armour")[0]["state"], "missing")

    def test_duplicate_engineered_modules_in_any_order(self):
        def booster(grade, exp, name):
            return fx._item("Shield Booster", 0, "A", blueprint={
                "fdname": "ShieldBooster_Resistive", "grade": grade, "grades": {},
                "special": {"edname": exp, "name": name, "components": {}} if exp else {}})

        def fitted(slot, level, exp):
            return dict(fx._mod(slot, "hpt_shieldbooster_size0_class5"), Engineering={
                "EngineerID": 300100, "BlueprintName": "ShieldBooster_Resistive", "Level": level, "Quality": 1.0,
                "ExperimentalEffect": exp})

        for pairs in ((("5", "special_kinetic"), ("5", "special_explosive")),
                      (("5", None), ("3", None))):
            t = copy.deepcopy(fx.EXPORT)
            t["components"]["utility"] = [booster(int(g), e, "x") for g, e in pairs]
            tgt = tb.parse(fx.text(t))
            lo = _lo(TinyHardpoint1=None, TinyHardpoint2=None, TinyHardpoint3=None, TinyHardpoint4=None)
            lo["Modules"] += [fitted("TinyHardpoint1", int(g), e) for g, e in reversed(pairs)]
            res = tb.compare(tgt, lo, [])
            self.assertEqual([r["state"] for r in res["rows"] if r["group"] == "utility"], ["fit", "fit"], pairs)

    def test_passenger_cabin_class_compared(self):
        t = copy.deepcopy(fx.EXPORT)
        t["components"]["internal"] = [fx._item("Business Class Passenger Cabin", 3, "E")]
        tgt = tb.parse(fx.text(t))
        for item, state in (("int_passengercabin_size3_class2", "fit"), ("int_passengercabin_size3_class1", "wrong")):
            res = tb.compare(tgt, _lo(Slot04_Size3=item), [])
            self.assertEqual([r["state"] for r in res["rows"] if r["group"] == "optional" and r["target"]], [state])

    def test_mkii_passenger_cabin_fits_target(self):
        t = copy.deepcopy(fx.EXPORT)
        t["components"]["internal"] = [fx._item("Business Class Passenger Cabin", 3, "E")]
        tgt = tb.parse(fx.text(t))
        for item, state in (("int_mkii_passengercabin_size3_class2", "fit"),
                            ("int_mkii_passengercabin_size3_class1", "wrong")):
            res = tb.compare(tgt, _lo(Slot04_Size3=item), [])
            self.assertEqual([r["state"] for r in res["rows"] if r["group"] == "optional" and r["target"]], [state])

    def test_stored_prefers_plain_for_plain_target_and_counts_once(self):
        plain = {"item": "int_cargorack_size2_class1", "eng": None, "market": 1, "system": "A"}
        engd = dict(plain, eng="CargoRack_Whatever", level=1, market=2, system="B")
        res = tb.compare(TARGET, _lo(Slot03_Size2=None), [engd, plain])
        self.assertEqual(_rows(res, "optional", "Cargo Rack 2E")[0]["stored"]["market"], 1)
        t = copy.deepcopy(fx.EXPORT)
        t["components"]["internal"] = [fx._item("Cargo Rack", 2, "E"), fx._item("Cargo Rack", 2, "E")]
        lo = _lo(Slot03_Size2=None, Slot01_Size5=None, Slot02_Size3=None, Military01=None)
        res = tb.compare(tb.parse(fx.text(t)), lo, [plain, dict(plain)])
        self.assertEqual([r["stored"]["count"] for r in res["rows"] if r["group"] == "optional"], [1, 1])

    def test_named_weapon_variants_are_never_the_plain_module(self):
        for label, slot, item in (("Multi-cannon 1F Turret", "SmallHardpoint1", "hpt_multicannon_turret_small_strong"),
                                  ("Multi-cannon 1F Turret", "SmallHardpoint1",
                                   "hpt_multicannon_turret_small_advanced"),
                                  ("Plasma Accelerator 3B Fixed", "LargeHardpoint1",
                                   "hpt_plasmaaccelerator_fixed_large_advanced")):
            res = tb.compare(TARGET, _lo(**{slot: item, "LargeHardpoint2": item}), [])
            self.assertNotEqual(_rows(res, "hardpoint", label)[0]["state"], "fit", item)
        t = copy.deepcopy(fx.EXPORT)
        t["components"]["hardpoints"] = [fx._hp("Railgun", 2, "B", "Fixed")]
        lo = _lo(SmallHardpoint1=None, LargeHardpoint1=None, LargeHardpoint2=None,
                 MediumHardpoint1="hpt_railgun_fixed_medium_burst")
        res = tb.compare(tb.parse(fx.text(t)), lo, [])
        self.assertEqual([r["state"] for r in res["rows"] if r["group"] == "hardpoint"], ["wrong"])

    def test_mixed_plain_and_engineered_in_both_orders(self):
        t = copy.deepcopy(fx.EXPORT)
        t["components"]["utility"] = [
            fx._item("Shield Booster", 0, "A"),
            fx._item("Shield Booster", 0, "A", blueprint={"fdname": "ShieldBooster_Resistive", "grade": 5,
                                                          "grades": {}, "special": {}})]
        tgt = tb.parse(fx.text(t))
        eng = dict(fx._mod("X", "hpt_shieldbooster_size0_class5"), Engineering={
            "EngineerID": 300100, "BlueprintName": "ShieldBooster_Resistive", "Level": 5, "Quality": 1.0})
        plain = fx._mod("X", "hpt_shieldbooster_size0_class5")
        for order in ((eng, plain), (plain, eng)):
            lo = _lo(TinyHardpoint1=None, TinyHardpoint2=None, TinyHardpoint3=None, TinyHardpoint4=None)
            lo["Modules"] += [dict(m, Slot="TinyHardpoint%d" % (i + 1)) for i, m in enumerate(order)]
            res = tb.compare(tgt, lo, [])
            self.assertEqual([r["state"] for r in res["rows"] if r["group"] == "utility"], ["fit", "fit"])

    def test_step_carries_the_open_items(self):
        res = tb.compare(TARGET, fx.LOADOUT, [])
        self.assertEqual(_rows(res, "core", "Power Plant 5A")[0]["step"]["missing"], ["grade", "experimental"])
        eng = dict(fx._mod("PowerPlant", "int_powerplant_size5_class5"), Engineering=_eng(Level=3))
        res = tb.compare(TARGET, _lo(PowerPlant=eng), [])
        self.assertEqual(_rows(res, "core", "Power Plant 5A")[0]["step"]["missing"], ["grade"])
        bare = tb.compare(TARGET, _lo(PowerPlant=None), [])
        self.assertEqual(_rows(bare, "core", "Power Plant 5A")[0]["step"]["missing"],
                         ["blueprint", "grade", "experimental"])

    def _weapons(self):
        t = copy.deepcopy(fx.EXPORT)
        t["components"]["hardpoints"] = [fx._hp("Multi-cannon", 3, "C", "Gimballed"),
                                         fx._hp("Multi-cannon", 3, "C", "Gimballed"),
                                         fx._hp("Multi-cannon", 2, "F", "Gimballed"),
                                         fx._hp("Multi-cannon", 1, "G", "Gimballed")]
        t["components"]["utility"] = [fx._item("Shield Booster", 0, "A"), fx._item("Kill Warrant Scanner", 0, "A")]
        lo = _lo(SmallHardpoint1="hpt_slugshot_gimbal_small", LargeHardpoint1="hpt_multicannon_gimbal_large",
                 LargeHardpoint2="hpt_beamlaser_turret_large", MediumHardpoint1="hpt_multicannon_turret_medium",
                 TinyHardpoint1="hpt_shieldbooster_size0_class5", TinyHardpoint2="hpt_plasmapointdefence_turret_tiny",
                 TinyHardpoint4=None)
        return tb.parse(fx.text(t)), lo

    def test_replacement_stays_in_its_slot_size(self):
        # a large target is never paired with a weapon in a medium slot; what sits in a slot of the
        # target's size is its replacement ("wrong"), not a "missing" row plus a "remove" row
        tgt, lo = self._weapons()
        for seed in (None, 1, 2, 3):
            if seed is not None:
                random.Random(seed).shuffle(lo["Modules"])
            res = tb.compare(tgt, lo, [])
            hp = [(r["target"], r["now"], r["state"]) for r in _rows(res, "hardpoint")]
            self.assertEqual(hp, [("Multi-cannon 3C Gimballed", "Multi-cannon (G) L", "fit"),
                                  ("Multi-cannon 3C Gimballed", "Beam Laser (T) L", "wrong"),
                                  ("Multi-cannon 2F Gimballed", "Multi-cannon (T) M", "wrong"),
                                  ("Multi-cannon 1G Gimballed", "Fragment Cannon (G) S", "wrong")], seed)
            ut = [(r["target"], r["now"], r["state"]) for r in _rows(res, "utility")]
            self.assertEqual(ut, [("Shield Booster 0A", "Shield Booster 0A", "fit"),
                                  ("Kill Warrant Scanner 0A", "Point Defence (T)", "wrong")], seed)
            self.assertEqual((res["counts"]["missing"], res["counts"]["remove"]), (0, 0), seed)

    def test_a_too_small_slot_is_no_replacement(self):
        tgt, lo = self._weapons()
        lo = _lo(SmallHardpoint1=None, LargeHardpoint1=None, LargeHardpoint2=None,
                 MediumHardpoint1="hpt_multicannon_turret_medium")
        res = tb.compare(tgt, lo, [])
        hp = [(r["target"], r["now"], r["state"]) for r in _rows(res, "hardpoint")]
        self.assertEqual(hp, [("Multi-cannon 3C Gimballed", None, "missing"),
                              ("Multi-cannon 3C Gimballed", None, "missing"),
                              ("Multi-cannon 2F Gimballed", "Multi-cannon (T) M", "wrong"),
                              ("Multi-cannon 1G Gimballed", None, "missing")])
        # one free large slot: the largest target gets it first, the smaller ones stay missing
        res = tb.compare(tgt, _lo(SmallHardpoint1=None, LargeHardpoint2=None,
                                  LargeHardpoint1="hpt_beamlaser_turret_large"), [])
        self.assertEqual([(r["target"], r["now"]) for r in _rows(res, "hardpoint")],
                         [("Multi-cannon 3C Gimballed", "Beam Laser (T) L"), ("Multi-cannon 3C Gimballed", None),
                          ("Multi-cannon 2F Gimballed", None), ("Multi-cannon 1G Gimballed", None)])

    def test_vessel_hangar_is_the_fighter_hangar(self):
        # newer Coriolis exports call the fighter hangar "Vessel Hangar"; unknown, it would hide every
        # optional module that the target no longer has
        t = copy.deepcopy(fx.EXPORT)
        t["components"]["internal"].append(fx._item("Vessel Hangar", 5, "D"))
        res = tb.compare(tb.parse(fx.text(t)), _lo(Slot04_Size5="int_fighterbay_size5_class1",
                                                   Slot05_Size4="int_repairer_size4_class5"), [])
        self.assertEqual(_rows(res, "optional", "Vessel Hangar 5D")[0]["state"], "fit")
        self.assertEqual(res["counts"]["unchecked"], 1)                    # only the Mk II plasma
        self.assertEqual([r["state"] for r in _rows(res, "optional") if r["target"] is None], ["remove"])


if __name__ == "__main__":
    unittest.main()
