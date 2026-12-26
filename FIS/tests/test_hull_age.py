# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""19.12.2026: hull and module state carry their age. The game wrote no HullDamage in a 14-minute war-zone fight;
the SHIP view went on showing the Loadout's 99 % as if live while the hull was at 39 %."""

import os
import unittest

from fis import shipview
from fis.live import LiveTracker, parse_ts

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _feed(lt, ts, ev, **kw):
    lt.feed(dict({"timestamp": ts, "event": ev}, **kw))
    return lt.snapshot()["ship"]


class TestLiveHullAge(unittest.TestCase):
    def setUp(self):
        self.lt = LiveTracker(".")
        _feed(self.lt, "2026-12-19T07:18:19Z", "Loadout", Ship="anaconda", HullHealth=0.988651, Modules=[])

    def test_loadout_is_the_source(self):
        s = self.lt.snapshot()["ship"]
        self.assertEqual((s["hull"], s["hull_src"]), (0.988651, "loadout"))
        self.assertEqual(s["hull_ts"], parse_ts("2026-12-19T07:18:19Z"))
        self.assertIsNone(s.get("harm_ts"))

    def test_shields_down_and_limpets_mark_a_change(self):
        s = _feed(self.lt, "2026-12-19T07:22:17Z", "ShieldState", ShieldsUp=False)
        self.assertEqual(s["harm_ts"], parse_ts("2026-12-19T07:22:17Z"))
        _feed(self.lt, "2026-12-19T07:23:33Z", "ShieldState", ShieldsUp=True)
        s = _feed(self.lt, "2026-12-19T07:24:04Z", "RepairDrone", HullRepaired=43.27)
        self.assertEqual(s["harm_ts"], parse_ts("2026-12-19T07:24:04Z"), "limpets change the hull by an unknown share")
        s = _feed(self.lt, "2026-12-19T07:25:00Z", "HeatDamage")
        self.assertEqual(s["harm_ts"], parse_ts("2026-12-19T07:25:00Z"))
        s = _feed(self.lt, "2026-12-19T07:26:00Z", "JetConeDamage", Module="$int_hyperdrive_size7_class5_name;")
        self.assertEqual(s["harm_ts"], parse_ts("2026-12-19T07:26:00Z"))
        self.assertEqual(s["hull"], 0.988651, "the value stays; only its age is marked")

    def test_hull_damage_is_fresh(self):
        s = _feed(self.lt, "2026-12-19T07:30:00Z", "HullDamage", Health=0.6, PlayerPilot=True, Fighter=False)
        self.assertEqual((s["hull"], s["hull_src"], s["hull_ts"]), (0.6, "damage", parse_ts("2026-12-19T07:30:00Z")))

    def test_repairs(self):
        s = _feed(self.lt, "2026-12-19T07:38:26Z", "Docked", StationName="Bay Beacon")
        self.assertIsNone(s.get("repair_ts"), "docking repairs nothing")
        s = _feed(self.lt, "2026-12-19T07:54:00Z", "Repair", Items=["$modularcargobaydoor_name;"], Cost=50)
        self.assertEqual((s["hull"], s["repair_ts"]), (0.988651, parse_ts("2026-12-19T07:54:00Z")),
                         "a module repair leaves the hull")
        # audit 5.5.1 F-1: older journals write one Item; a module there, or nothing, leaves the hull
        s = _feed(self.lt, "2026-12-19T07:54:10Z", "Repair", Item="$int_powerplant_size5_class5_name;", Cost=80)
        self.assertEqual(s["hull"], 0.988651, "one module Item leaves the hull")
        s = _feed(self.lt, "2026-12-19T07:54:20Z", "Repair", Item="Hull", Cost=80)
        self.assertEqual((s["hull"], s["hull_src"]), (1.0, "repair"), "one Item Hull repairs it")
        s = _feed(self.lt, "2026-12-19T07:55:08Z", "Repair", Items=["$anaconda_cockpit_name;", "Hull", "Wear"], Cost=588)
        self.assertEqual((s["hull"], s["hull_src"]), (1.0, "repair"), "a repair of the hull sets it whole")
        lt = LiveTracker(".")
        _feed(lt, "2026-12-19T07:18:19Z", "Loadout", Ship="anaconda", HullHealth=0.5, Modules=[])
        s = _feed(lt, "2026-12-19T07:54:55Z", "RepairAll", Cost=99578)
        self.assertEqual((s["hull"], s["hull_src"], s["hull_ts"]), (1.0, "repair", parse_ts("2026-12-19T07:54:55Z")))
        self.assertEqual(s["repair_ts"], parse_ts("2026-12-19T07:54:55Z"))
        s = _feed(lt, "2026-12-19T07:56:00Z", "AfmuRepairs", Module="$int_powerplant_size8_class5_name;",
                  FullyRepaired=True, Health=1.0)
        self.assertEqual(s["repair_ts"], parse_ts("2026-12-19T07:56:00Z"), "the AFMU repairs modules")


class TestHullState(unittest.TestCase):
    LO = {"HullHealth": 0.988651}

    def test_from_the_loadout(self):
        h = shipview.hull_state({}, self.LO, 100.0)
        self.assertEqual(h, {"hull": 0.988651, "hull_ts": 100.0, "hull_src": "loadout", "hull_old": False})

    def test_old_after_a_change(self):
        ship = {"hull": 0.988651, "hull_ts": 100.0, "hull_src": "loadout", "harm_ts": 300.0}
        self.assertTrue(shipview.hull_state(ship, self.LO, 100.0)["hull_old"])
        ship.update(hull=0.6, hull_ts=400.0, hull_src="damage")
        self.assertFalse(shipview.hull_state(ship, self.LO, 100.0)["hull_old"], "a newer reading is current again")
        self.assertTrue(shipview.hull_state({"harm_ts": 5.0}, {"HullHealth": 1.0}, None)["hull_old"],
                        "no reading time and a change: old")

    def test_modules_old(self):
        self.assertFalse(shipview.modules_old({}, 100.0))
        self.assertFalse(shipview.modules_old({"harm_ts": 50.0, "repair_ts": 90.0}, 100.0))
        self.assertTrue(shipview.modules_old({"harm_ts": 150.0}, 100.0), "combat since the Loadout")
        self.assertTrue(shipview.modules_old({"repair_ts": 150.0}, 100.0), "a repair since the Loadout")


class TestShipViewShowsTheAge(unittest.TestCase):
    def test_texts(self):
        with open(os.path.join(ROOT, "web", "js", "views", "ship.js"), encoding="utf-8") as fh:
            js = fh.read()
        with open(os.path.join(ROOT, "web", "js", "i18n.js"), encoding="utf-8") as fh:
            de = fh.read()
        for key in ("as of {t} (Loadout)", "last known {t} – may differ since the fight",
                    "Since then: combat or repairs – the modules may differ."):
            self.assertIn('t("%s"' % key, js)
            self.assertIn('"%s":' % key, de)
        self.assertIn("hull_old", js)
        self.assertIn("modules_old", js)
        qrh = js.split("function qrhView()", 1)[1].split("\nfunction ", 1)[0]
        self.assertIn("data.ship.loadout_ts", qrh, "QRH: FSD/AFMU answers say the Loadout's time")
        self.assertIn("data.ship.modules_old", qrh)
        self.assertEqual(js.count('"%" + oldMark()') + js.count('" %" + oldMark()'), 3, "ammo marked in every place")   # 5.6: + beside the cutaway
        self.assertIn("data.ship.ammo_old", js.split("const oldMark", 1)[1].split("\n", 1)[0])

    def test_crime_totals_say_their_day(self):
        with open(os.path.join(ROOT, "web", "js", "views", "cmdrstatus.js"), encoding="utf-8") as fh:
            js = fh.read()
        self.assertIn('C.ts ? t("as of {d}"', js, "the Statistics totals are from the last login")


if __name__ == "__main__":
    unittest.main()


T_LO, T_BUY, T_KILL = (parse_ts(x) for x in ("2026-12-19T07:18:19Z", "2026-12-19T07:54:56Z", "2026-12-19T08:03:31Z"))


def _gun(n=366, pct=17, full=2190):
    return {"name": "Multi-Cannon", "health": 1.0, "on": True, "ammo": n, "ammo_pct": pct, "ammo_full": full}


class TestAmmoAge(unittest.TestCase):
    """19.12.2026: the FIS lit AMMO at 17 % from the login Loadout although the commander had bought ammunition
    twice since - the game writes no new Loadout for that, and no event for a shot."""

    def test_live_keeps_rearm_and_shots(self):
        lt = LiveTracker(".")
        _feed(lt, "2026-12-19T07:18:19Z", "Loadout", Ship="anaconda", HullHealth=1.0, Modules=[])
        s = _feed(lt, "2026-12-19T07:54:56Z", "BuyAmmo", Cost=3651)
        self.assertEqual(s["rearm_ts"], T_BUY)
        for ev in ("FactionKillBond", "Bounty", "CapShipBond", "UnderAttack"):
            s = _feed(lt, "2026-12-19T08:03:31Z", ev)
            self.assertEqual(s["fire_ts"], T_KILL, ev)

    def test_rearm_fills_every_weapon_and_the_lamp_goes_out(self):
        allm = [_gun(), _gun(600, 27)]
        self.assertFalse(shipview.ammo_now(allm, {"rearm_ts": T_BUY}, T_LO))
        self.assertEqual([(x["ammo"], x["ammo_pct"], x["ammo_src"]) for x in allm], [(2190, 100, "rearm")] * 2)
        self.assertEqual(shipview._ship_report(allm, [], None, 0.0)["lowammo"], [])

    def test_shots_after_the_reading_make_it_an_upper_bound(self):
        allm = [_gun()]
        self.assertTrue(shipview.ammo_now(allm, {"fire_ts": T_KILL}, T_LO))
        self.assertEqual((allm[0]["ammo_pct"], allm[0]["ammo_old"]), (17, True))
        self.assertEqual(len(shipview._ship_report(allm, [], None, 0.0)["lowammo"]), 1, "17 % at most is still low")
        allm = [_gun()]
        self.assertTrue(shipview.ammo_now(allm, {"rearm_ts": T_BUY, "fire_ts": T_KILL}, T_LO))
        self.assertEqual((allm[0]["ammo_pct"], allm[0]["ammo_old"]), (100, True))

    def test_old_rearm_and_old_shots_change_nothing(self):
        allm = [_gun()]
        self.assertFalse(shipview.ammo_now(allm, {"rearm_ts": T_LO - 60, "fire_ts": T_LO - 30}, T_LO))
        self.assertEqual((allm[0]["ammo_pct"], allm[0].get("ammo_old")), (17, None))

    def test_unknown_full_keeps_the_count(self):
        allm = [_gun(pct=None, full=None)]
        shipview.ammo_now(allm, {"rearm_ts": T_BUY}, T_LO)
        self.assertEqual((allm[0]["ammo"], allm[0]["ammo_pct"]), (366, None))

    def test_synthesis_refills_the_weapons_it_feeds(self):
        """19.12.2026 10:20-10:24: "Ammo Standard" and "Cannon Ammo Standard" synthesised mid-fight, ammo was empty."""
        lt = LiveTracker(".")
        _feed(lt, "2026-12-19T07:18:19Z", "Loadout", Ship="anaconda", HullHealth=1.0, Modules=[])
        _feed(lt, "2026-12-19T09:20:41Z", "Synthesis", Name="Ammo Standard")
        s = _feed(lt, "2026-12-19T09:23:50Z", "Synthesis", Name="Cannon Ammo Standard")
        t_mc, t_frag = parse_ts("2026-12-19T09:20:41Z"), parse_ts("2026-12-19T09:23:50Z")
        self.assertEqual(s["synth"], {"ammo": t_mc, "cannon ammo": t_frag})
        mc, frag = dict(_gun(0, 0), item="hpt_multicannon_gimbal_large"), dict(_gun(0, 0, 183), item="hpt_slugshot_turret_medium")
        beam = {"name": "Beam Laser", "item": "hpt_beamlaser_gimbal_huge", "ammo": None}
        self.assertFalse(shipview.ammo_now([mc, frag, beam], {"synth": s["synth"], "fire_ts": T_KILL}, T_LO))
        self.assertEqual([(x["ammo_pct"], x["ammo_src"]) for x in (mc, frag)], [(100, "synthesis")] * 2)
        self.assertEqual(shipview._ship_report([mc, frag], [], None, 0.0)["lowammo"], [])
        other = dict(_gun(0, 0), item="hpt_railgun_fixed_small")
        shipview.ammo_now([other], {"synth": s["synth"]}, T_LO)
        self.assertEqual(other["ammo_pct"], 0, "an unknown weapon is not refilled by a guess")

    def test_fire_after_the_synthesis_is_an_upper_bound_again(self):
        mc = dict(_gun(0, 0), item="hpt_multicannon_turret_medium")
        t = parse_ts("2026-12-19T09:20:41Z")
        self.assertTrue(shipview.ammo_now([mc], {"synth": {"ammo": t}, "fire_ts": t + 60}, T_LO))
        self.assertEqual((mc["ammo_pct"], mc["ammo_old"]), (100, True))

    def test_a_fuel_synthesis_is_no_ammunition(self):
        lt = LiveTracker(".")
        _feed(lt, "2026-12-19T07:18:19Z", "Loadout", Ship="anaconda", HullHealth=1.0, Modules=[])
        s = _feed(lt, "2026-12-19T09:20:41Z", "Synthesis", Name="Fuel Standard")
        self.assertIsNone(s.get("synth"))

    def test_view_marks_by_ammo_age(self):
        with open(os.path.join(ROOT, "web", "js", "views", "ship.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn("data.ship.ammo_old", js)
