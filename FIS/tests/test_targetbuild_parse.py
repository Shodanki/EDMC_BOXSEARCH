# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""TARGET BUILD T3: reading a Coriolis export into a target."""
import copy
import json
import unittest

from fis import targetbuild as tb
from tests import targetbuild_fixture as fx


def _mods(target, group):
    return [m for m in target["modules"] if m["group"] == group]


class ParseTest(unittest.TestCase):
    def test_core_slots_and_armour(self):
        t = tb.parse(fx.text())
        core = _mods(t, "core")
        self.assertEqual(len(core), 7)
        pp = next(m for m in core if m["slot"] == "PowerPlant")
        self.assertEqual((pp["family"], pp["size"], pp["cls"]), ("int_powerplant", 5, 5))
        self.assertEqual((pp["eng"]["blueprint"], pp["eng"]["grade"], pp["eng"]["exp"]),
                         ("PowerPlant_Boosted", 4, "special_powerplant_highcharge"))
        self.assertEqual(sorted(pp["eng"]["grades"]), [1, 2, 3, 4])
        self.assertEqual(pp["eng"]["grades"][2], {"Conductive Components": 1, "Heat Conduction Wiring": 1})
        self.assertEqual(pp["eng"]["exp_components"], {"Grid Resistors": 5, "Vanadium": 3})
        arm = _mods(t, "armour")
        self.assertEqual(len(arm), 1)
        self.assertEqual(arm[0]["family"], "armour_grade3")
        self.assertEqual(t["name"], "Test Hawk (PvE)")
        self.assertEqual((t["ship_name"], t["ship_ids"]), ("Kestrel Mk II", ["kestrel_mk_ii"]))

    def test_variant_names_mapped_or_unchecked(self):
        t = tb.parse(fx.text())
        core = {m["slot"]: m for m in _mods(t, "core")}
        self.assertEqual(core["MainEngines"]["family"], "int_mkiiagileboost_engine")
        self.assertEqual(core["FrameShiftDrive"]["family"], "int_hyperdrive_overcharge")
        hp = _mods(t, "hardpoint")
        self.assertEqual(len(hp), 3)
        variant = next(m for m in hp if m["label"] == "Mk II Test Variant")
        self.assertIsNone(variant["family"])
        plain = next(m for m in hp if m["family"] == "hpt_plasmaaccelerator")
        self.assertEqual((plain["size"], plain["mount"], plain["cls"]), (3, "fixed", None))
        mc = next(m for m in hp if m["family"] == "hpt_multicannon")
        self.assertEqual((mc["size"], mc["mount"]), (1, "turret"))

    def test_null_slots_and_bad_fields(self):
        e = copy.deepcopy(fx.EXPORT)
        e["components"]["internal"] = [None, {"group": 5, "class": "x"}, {"group": "Test Gizmo", "class": 2, "rating": "D"},
                                       "junk"]
        t = tb.parse(fx.text(e))
        self.assertEqual(len(_mods(t, "optional")), 1)
        gizmo = _mods(t, "optional")[0]
        self.assertIsNone(gizmo["family"])
        self.assertEqual(gizmo["label"], "Test Gizmo 2D")
        self.assertEqual(len(t["unread"]), 2)
        self.assertTrue(any("internal[1]" in u for u in t["unread"]))
        self.assertTrue(any("internal[3]" in u for u in t["unread"]))
        e2 = copy.deepcopy(fx.EXPORT)
        e2["components"]["standard"]["sensors"] = {"class": "big", "rating": "A"}
        t2 = tb.parse(fx.text(e2))
        self.assertEqual(len(_mods(t2, "core")), 6)
        self.assertTrue(any("sensors" in u for u in t2["unread"]))

    def test_utility_ratings(self):
        t = tb.parse(fx.text())
        ut = _mods(t, "utility")
        self.assertEqual(len(ut), 3)
        sb = next(m for m in ut if m["family"] == "hpt_shieldbooster")
        self.assertEqual((sb["cls"], sb["size"]), (5, 0))
        self.assertEqual((sb["eng"]["blueprint"], sb["eng"]["grade"], sb["eng"]["exp"]),
                         ("ShieldBooster_Resistive", 3, None))
        self.assertEqual(sb["eng"]["exp_components"], {})
        for fam in ("hpt_plasmapointdefence", "hpt_heatsinklauncher"):
            m = next(m for m in ut if m["family"] == fam)
            self.assertIsNone(m["cls"])

    def test_bad_json_wrong_schema_too_large(self):
        with self.assertRaises(tb.ParseError) as c:
            tb.parse("{")
        self.assertEqual(c.exception.code, "not_json")
        with self.assertRaises(tb.ParseError) as c:
            tb.parse(json.dumps({"$schema": "https://edsy.org/x"}))
        self.assertEqual(c.exception.code, "not_coriolis")
        with self.assertRaises(tb.ParseError) as c:
            tb.parse("[1, 2]")
        self.assertEqual(c.exception.code, "not_coriolis")
        e = copy.deepcopy(fx.EXPORT)
        e["pad"] = ""
        base = len(fx.text(e).encode("utf-8"))
        e["pad"] = "x" * (tb.MAX_BYTES - base)
        self.assertEqual(len(fx.text(e).encode("utf-8")), tb.MAX_BYTES)
        self.assertEqual(tb.parse(fx.text(e))["name"], "Test Hawk (PvE)")
        e["pad"] += "x"
        with self.assertRaises(tb.ParseError) as c:
            tb.parse(fx.text(e))
        self.assertEqual(c.exception.code, "too_large")
        self.assertEqual(tb.parse("\ufeff  " + fx.text())["name"], "Test Hawk (PvE)")
        e5 = copy.deepcopy(fx.EXPORT)
        e5["$schema"] = "https://coriolis.io/schemas/ship-loadout/5.json#"
        self.assertEqual(tb.parse(fx.text(e5))["ship_name"], "Kestrel Mk II")

    def test_link_only_coriolis_https(self):
        self.assertEqual(tb.parse(fx.text())["link"], "https://coriolis.io/outfit/kestrel_mk_ii?code=TEST")
        for bad in ("javascript:alert(1)", "http://coriolis.io/outfit/x"):
            e = copy.deepcopy(fx.EXPORT)
            e["references"][0]["url"] = bad
            t = tb.parse(fx.text(e))
            self.assertIsNone(t["link"])
            self.assertTrue(any(bad in u for u in t["unread"]), bad)

    def test_stats_numbers_only(self):
        self.assertEqual(tb.parse(fx.text())["stats"],
                         {"unladenMass": 350.0, "fullTankRange": 15.2, "shield": 400.0, "armour": 900.0})
        e = copy.deepcopy(fx.EXPORT)
        e["stats"]["shield"] = "400"
        e["stats"]["armour"] = float("nan")             # cannot be pasted (not_json), but a stored file may hold it
        e["stats"]["ok"] = True
        self.assertEqual(tb.target_of(e)["stats"], {"unladenMass": 350.0, "fullTankRange": 15.2})

    def test_real_export_shapes(self):
        e = copy.deepcopy(fx.EXPORT)
        e["components"]["standard"]["bulkheads"] = {"name": "Reactive Surface Composite"}
        e["components"]["standard"]["powerPlant"]["blueprint"]["grades"] = [
            {"components": {"Sulphur": 1}}, {"components": {"Selenium": 2}}]
        t = tb.parse(fx.text(e))
        self.assertEqual(_mods(t, "armour")[0]["family"], "armour_reactive")
        pp = next(m for m in _mods(t, "core") if m["slot"] == "PowerPlant")
        self.assertEqual(pp["eng"]["grades"], {1: {"Sulphur": 1}, 2: {"Selenium": 2}})
        top = copy.deepcopy(fx.EXPORT)
        top.update(top.pop("components"))
        self.assertEqual(len(tb.parse(fx.text(top))["modules"]), len(tb.parse(fx.text())["modules"]))

    def test_never_raises_anything_but_parse_error(self):
        big = "9" * 5000
        cases = []
        for path, val in (
                (("stats", "shield"), "HUGE"), (("components", "standard", "powerPlant", "class"), "HUGE"),
                (("components", "standard", "powerPlant", "blueprint", "grade"), "HUGE"),
                (("components", "standard", "powerPlant", "blueprint"), [1, None]),
                (("components", "standard", "powerPlant", "blueprint", "special"), "x"),
                (("components", "standard", "powerPlant", "blueprint", "grades"), {"1": [], "x": None, big: {}}),
                (("components", "standard", "powerPlant", "blueprint", "special", "components"), [1]),
                (("components", "hardpoints"), {"a": 1}), (("components", "hardpoints"), [[None], [[]], 5, "x"]),
                (("components", "utility"), [{"group": None}, {"group": "Shield Booster", "class": 10 ** 400}]),
                (("components", "internal"), [{"group": "Cargo Rack", "class": 1, "rating": ["A"], "mount": 7}]),
                (("components", "standard"), []), (("components", "standard", "bulkheads"), [None]),
                (("components", "standard", "sensors"), [None]), (("references",), [None, 3, {"url": None}]),
                (("references",), {"a": 1}), (("name",), 5), (("ship",), None), (("stats",), [1]),
                (("stats", "shield"), float("inf")), (("stats", "armour"), float("nan"))):
            cases.append((path, val))
        for path, val in cases:
            e = copy.deepcopy(fx.EXPORT)
            d = e
            for k in path[:-1]:
                d = d[k]
            d[path[-1]] = 10 ** 400 if val == "HUGE" else val
            try:
                tb.parse(fx.text(e))
            except tb.ParseError:
                pass
        raw = fx.text().replace("350.0", big)             # a 5000-digit number is refused by json itself
        with self.assertRaises(tb.ParseError):
            tb.parse(raw)
        for bad in (None, 5, b"{}", ["x"]):
            with self.assertRaises(tb.ParseError):
                tb.parse(bad)
        with self.assertRaises(tb.ParseError):
            tb.parse('{"$schema": "https://coriolis.io/schemas/ship-loadout/4.json#", "components": {"standard": '
                     + "[" * 100000)

    def test_caps_and_link_shape(self):
        e = copy.deepcopy(fx.EXPORT)
        e["components"]["internal"] = [{"group": 5}] * 120
        t = tb.parse(fx.text(e))
        self.assertEqual(len(t["unread"]), 51)
        self.assertIn("more", t["unread"][-1])
        e["components"]["hardpoints"] = [{"group": "Cannon", "class": 1, "rating": "D", "mount": "Fixed"}] * 500
        self.assertEqual(len(_mods(tb.parse(fx.text(e)), "hardpoint")), 200)
        for bad in ("https://coriolis.io/outfit/x y", "https://coriolis.io/o\nx", "https://coriolis.io/" + "a" * 2000):
            e2 = copy.deepcopy(fx.EXPORT)
            e2["references"][0]["url"] = bad
            t2 = tb.parse(fx.text(e2))
            self.assertIsNone(t2["link"], bad[:30])
            self.assertTrue(t2["unread"], bad[:30])
        e3 = copy.deepcopy(fx.EXPORT)
        e3["components"]["internal"] = [{"group": "Test Gizmo", "class": 2, "rating": ["A"]}]
        self.assertEqual(tb.parse(fx.text(e3))["modules"][-1]["label"], "Test Gizmo 2")


if __name__ == "__main__":
    unittest.main()


class DecodeTest(unittest.TestCase):
    def test_non_finite_numbers_and_lone_surrogates_are_not_json(self):
        base = json.dumps({"$schema": "https://coriolis.io/schemas/ship-loadout/4.json#", "components": {}})[:-1]
        for bad in (', "x": Infinity}', ', "x": -Infinity}', ', "x": NaN}', ', "x": 1e999}', ', "x": -1e999}',
                    ', "x": "\\ud800"}', ', "x": {"\\udc00": 1}}'):
            with self.subTest(bad=bad):
                with self.assertRaises(tb.ParseError) as got:
                    tb.parse(base + bad)
                self.assertEqual(got.exception.code, "not_json")
        with self.assertRaises(tb.ParseError) as got:
            tb.parse("\ud800")
        self.assertEqual(got.exception.code, "not_json")

    def test_labels_and_engineering_names_are_readable(self):
        """T9 review: core labels in words; the export's own blueprint names, else a cleaned symbol."""
        t = tb.parse(fx.text())
        core = {m["slot"]: m for m in _mods(t, "core")}
        self.assertEqual(core["PowerPlant"]["label"], "Power Plant 5A")
        self.assertEqual(core["LifeSupport"]["label"].split(" ")[:2], ["Life", "Support"])
        self.assertEqual(core["Radar"]["label"].split(" ")[0], "Sensors")
        eng = core["PowerPlant"]["eng"]
        self.assertNotIn("_", eng["blueprint_name"])
        self.assertEqual(eng["blueprint_name"], "Power Plant Boosted")
        self.assertEqual(tb._shown("Long-Range", "Weapon_LongRange"), "Long-Range")
        self.assertEqual(tb._shown(None, "special_powerplant_highcharge"), "Powerplant Highcharge")
        self.assertEqual(tb._shown("", "PowerPlant_Boosted"), "Power Plant Boosted")

    def test_read_and_target_are_two_steps(self):
        from tests import targetbuild_fixture as tf
        data = tb.read_export(tf.text())
        self.assertEqual(data["name"], "Test Hawk (PvE)")
        self.assertEqual(tb.target_of(data), tb.parse(tf.text()))
