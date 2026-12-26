# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""5.6.0: TARGET lists the modules seen while cycling a locked ship's subsystems, and heavy weapons
raise its danger. The subsystems are the ones of the war zone 19.12.2026, 10:09:51-10:10:12 UTC
(an Imperial Navy Python Mk II of Nova Paresa), in the order the game wrote them."""

import os
import unittest

from fis import displaytarget as dt, targetmods
from fis.live import LiveTracker, parse_ts
from fis.model import plugin
from tests.test_api import make_cfg

T0 = parse_ts("2026-12-19T10:09:51Z")
CYCLED = [("$modularcargobaydoor_name;", "Cargo Hatch"), ("$hpt_plasmaaccelerator_fixed_large_name;", "Plasma Acc"),
          ("$hpt_plasmaaccelerator_fixed_large_name;", "Plasma Acc"), ("$hpt_beamlaser_fixed_large_name;", "Beam Laser"),
          ("$hpt_slugshot_fixed_large_name;", "Frag Cannon"),
          ("$hpt_dumbfiremissilerack_fixed_medium_name;", "Missile Rack"),
          ("$hpt_beamlaser_gimbal_medium_name;", "Beam Laser"), ("$hpt_cargoscanner_size0_class5_name;", "Manifest Scanner"),
          ("$hpt_heatsinklauncher_turret_tiny_name;", "Heatsink"), ("$hpt_chafflauncher_tiny_name;", "Chaff"),
          ("$hpt_shieldbooster_size0_class3_name;", "Shield Booster"), ("$ext_drive_class5_a_nx_name;", "Drive"),
          ("$int_powerplant_size6_class3_name;", "Power Plant"),
          ("$int_hyperdrive_overcharge_size5_class3_name;", "FSD (SCO)"),
          ("$int_lifesupport_size4_class3_name;", "Life Support")]


def setUpModule():
    make_cfg(os.devnull, ".")


def _ev(sub=None, loc=None, health=100.0, ship="python_nx", stage=3):
    e = {"event": "ShipTargeted", "TargetLocked": True, "Ship": ship, "ScanStage": stage,
         "PilotName": "$ShipName_Military_Empire;", "PilotName_Localised": "Imperial Navy Vessel",
         "PilotRank": "Expert", "ShieldHealth": 61.7, "HullHealth": 100.0, "Faction": "Nova Paresa",
         "LegalStatus": "Lawless"}
    if sub:
        e.update(Subsystem=sub, Subsystem_Localised=loc, SubsystemHealth=health)
    return e


def _cycled():
    st = LiveTracker._ship_target(_ev(), None, T0)
    for i, (sub, loc) in enumerate(CYCLED):
        st = LiveTracker._ship_target(_ev(sub, loc, 64.0 if loc == "Power Plant" else 100.0), st, T0 + i)
    return st


class TestCollect(unittest.TestCase):
    def test_every_module_once_per_type(self):
        st = _cycled()
        self.assertEqual(len(st["modules"]), 14, "15 lines, the plasma accelerator twice")
        self.assertEqual(st["modules"]["int_powerplant_size6_class3"], {"name": "Power Plant", "health": 0.64})

    def test_without_cycling_no_list(self):
        self.assertNotIn("modules", LiveTracker._ship_target(_ev(), None, T0))

    def test_another_ship_starts_empty(self):
        st = _cycled()
        other = LiveTracker._ship_target(_ev(ship="cutter"), st, T0 + 30)
        self.assertNotIn("modules", other)
        lower = LiveTracker._ship_target(_ev(stage=1), st, T0 + 30)
        self.assertNotIn("modules", lower, "a lower scan stage is a new ship of the same type")

    def test_the_kept_dict_is_not_changed(self):
        st = _cycled()
        before = dict(st["modules"])
        LiveTracker._ship_target(_ev("$hpt_railgun_fixed_medium_name;", "Rail Gun"), st, T0 + 40)
        self.assertEqual(st["modules"], before)


class TestSummary(unittest.TestCase):
    def test_groups_in_cycle_order(self):
        m = targetmods.summary(_cycled()["modules"])
        self.assertEqual([(w["label"], w["size"], w["mount"]) for w in m["weapons"]],
                         [("Plasma accelerator", "L", "fixed"), ("Beam laser", "L", "fixed"),
                          ("Fragment cannon", "L", "fixed"), ("Missiles", "M", "fixed"), ("Beam laser", "M", "gimbal")])
        self.assertEqual([d["label"] for d in m["defence"]], ["Heat sink", "Chaff", "Shield booster"])
        self.assertEqual([c["label"] for c in m["core"]],
                         ["Cargo hatch", "Drive", "Power plant", "FSD", "Life support"])
        self.assertTrue(m["heavy"], "a plasma accelerator")
        self.assertNotIn("Manifest Scanner", repr(m), "a scanner is no threat and no defence")

    def test_shield_cell_bank_is_defence(self):
        """10:10:15 the Python gave its shield cell bank - it counts with the defence, the interdictor with the core."""
        self.assertEqual(targetmods.classify("int_shieldcellbank_size4_class5")["group"], "defence")
        self.assertEqual(targetmods.classify("int_fsdinterdictor_size1_class3")["group"], "core")

    def test_core_without_game_name(self):
        """10:14:55 a Clipper's drive came without Subsystem_Localised - our own name, not the key."""
        st = LiveTracker._ship_target(_ev("$ext_drive_class5_a_empire_name;", None, ship="empire_trader"), None, T0)
        core = targetmods.summary(st["modules"])["core"]
        self.assertEqual(core[0]["label"], "Drive")

    def test_heavy(self):
        self.assertTrue(targetmods.classify("hpt_multicannon_gimbal_huge")["heavy"], "any huge weapon")
        self.assertTrue(targetmods.classify("hpt_railgun_fixed_small")["heavy"])
        self.assertFalse(targetmods.classify("hpt_pulselaser_gimbal_large")["heavy"])
        self.assertEqual(targetmods.classify("hpt_guardian_gausscannon_fixed_medium")["group"], "weapon",
                         "an unknown hardpoint counts as a weapon, by the game's name")
        self.assertIsNone(targetmods.summary(None))

    def test_raise_danger(self):
        heavy, light = {"heavy": True}, {"heavy": False}
        d = {"level": "medium", "score": 3, "why": ["why_rank"], "args": [{"rank": "Expert"}]}
        up = targetmods.raise_danger(d, heavy)
        self.assertEqual((up["level"], up["score"], up["why"], up["args"]),
                         ("high", 4, ["why_rank", "why_heavy"], [{"rank": "Expert"}, {}]))
        self.assertEqual(d["why"], ["why_rank"], "threatwarn's result is not changed")
        self.assertEqual(targetmods.raise_danger({"level": "low", "score": 1}, heavy)["level"], "medium")
        self.assertIs(targetmods.raise_danger(d, light), d)
        self.assertIs(targetmods.raise_danger(d, None), d)
        self.assertIsNone(targetmods.raise_danger(None, heavy))


class TestTarget(unittest.TestCase):
    def test_ship_block_and_lines(self):
        live = {"system": {"name": "ICZ HW-W b1-4"}, "status": {}, "music": "Combat_Dogfight", "combat_hits": {},
                "ship": {"shields_up": True}}
        st = _cycled()
        sh = dt.ship_block(st, live, plugin().threatwarn, T0 + 20)
        self.assertIn("why_heavy", sh["danger"]["why"])
        self.assertEqual(sh["modules"]["weapons"][0]["label"], "Plasma accelerator")
        plain = dt.ship_block(dict(st, modules=None), live, plugin().threatwarn, T0 + 20)
        self.assertNotIn("why_heavy", plain["danger"]["why"])
        self.assertLess(plain["danger"]["score"], sh["danger"]["score"])
        texts = [t for _, t in dt.lines({"order": ["ship"], "ship": sh})]
        self.assertIn("WEAPONS · Plasma accelerator L · Beam laser L · Fragment cannon L · Missiles M · Beam laser M",
                      texts)
        self.assertIn("DEFENCE · Heat sink · Chaff · Shield booster", texts)

    def test_view_draws_them(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "web", "js", "views", "display.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("export function tgtModules(sh)", js)
        self.assertIn("    tgtModules(sh),\n", js)
        self.assertIn('why_heavy: N_("heavy weapons")', js)
        self.assertNotIn("the game names no weapons", js)


if __name__ == "__main__":
    unittest.main()
