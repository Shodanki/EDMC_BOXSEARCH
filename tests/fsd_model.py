# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
The drive's own fuel formula from the Loadout (fsdmodel, 5.3).

fuel = l * (d_base * mass / optimal mass) ** p, and a guardian FSD booster
adds B * (fuel / max fuel) ** (1/p) light years - its bonus shrinks with the
fuel a jump burns. Checked on the developer's journals of 06.12.2026: the
Panther Mk II's 21 jumps (laden 1,105 t and empty, booster size 5) to 0.0 %,
and on 07.12.2026 the size-8 SCO Mk II of two Explorer NX: p 2.5, l 11.07.

    python tests/fsd_model.py      (from the plugin folder)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import deepspace as ds  # noqa: E402
import fsdmodel as fm  # noqa: E402

SCO7A = "int_hyperdrive_overcharge_size7_class5"
MK2 = "int_hyperdrive_overcharge_size8_class5_overchargebooster_mkii"


def panther(mods=(("FSDOptimalMass", 4650.0), ("MaxFuelPerJump", 14.410001)), booster=True, item=SCO7A):
    """The Panther Mk II's Loadout of 06.12.2026, the fields the model reads."""
    fsd = {"Slot": "FrameShiftDrive", "Item": item}
    if mods:
        fsd["Engineering"] = {"BlueprintName": "FSD_LongRange", "Level": 5,
                              "Modifiers": [{"Label": k, "Value": v} for k, v in mods]}
    modules = [fsd]
    if booster:
        modules.append({"Slot": "Slot06_Size5", "Item": "int_guardianfsdbooster_size5"})
    return {"event": "Loadout", "Ship": "panthermkii", "ShipID": 30, "UnladenMass": 1756.699951,
            "MaxJumpRange": 44.103043, "FuelCapacity": {"Main": 128.0, "Reserve": 1.11}, "Modules": modules}


# (dist, fuel used, mass before the jump) - journal of 06.12.2026
JUMPS = [(27.68, 11.129306, 2989.7), (29.787, 13.525872, 2978.571), (7.597, 0.312933, 2963.84),
         (23.609, 7.185818, 2989.7), (42.069, 14.401953, 1884.7), (41.667, 13.805721, 1870.298),
         (40.299, 12.211691, 1842.636), (37.315, 9.748174, 1830.424)]


class Drive(unittest.TestCase):
    def test_reads_the_loadout(self):
        d = fm.from_loadout(panther())
        self.assertEqual((d.size, d.rating, d.sco), (7, "A", True))
        self.assertEqual((d.power, d.linear), (2.75, 0.013))
        self.assertEqual((d.opt, d.boost), (4650.0, 10.5))
        self.assertAlmostEqual(d.max_fuel, 14.41, places=3)

    def test_every_jump_of_the_day(self):
        """Laden and empty, short and long: within 0.1 %."""
        d = fm.from_loadout(panther())
        for dist, used, mass in JUMPS:
            self.assertAlmostEqual(d.fuel(dist, mass), used, delta=used * 0.001, msg=(dist, mass))
            self.assertAlmostEqual(d.reach(used, mass), dist, delta=0.05)

    def test_max_fuel_from_the_range(self):
        """Without MaxFuelPerJump in the Loadout: solved from MaxJumpRange."""
        d = fm.from_loadout(panther(mods=(("FSDOptimalMass", 4650.0),)))
        self.assertAlmostEqual(d.max_fuel, 14.41, delta=0.01)
        self.assertAlmostEqual(d.fuel(42.069, 1884.7), 14.401953, delta=0.02)

    def test_booster_bonus_shrinks_with_the_fuel(self):
        d = fm.from_loadout(panther())
        self.assertAlmostEqual(d.boost_ly(d.max_fuel), 10.5, places=6)
        self.assertAlmostEqual(d.boost_ly(7.185818), 8.15, delta=0.05)
        no = fm.from_loadout(panther(booster=False))
        self.assertEqual(no.boost, 0.0)
        self.assertGreater(no.fuel(23.609, 2989.7), d.fuel(23.609, 2989.7) * 3)

    def test_unknown_drives_stay_with_the_curve(self):
        """Other sizes of the SCO Mk II, unknown sizes and broken Loadouts
        give no drive model; no optimal mass (not engineered) and SCO
        ratings without a known l give one to calibrate."""
        self.assertIsInstance(fm.from_loadout(panther(mods=())), fm.Calibrated)
        self.assertIsInstance(fm.from_loadout(nx(1554.599976, 48.757774, None, False)), fm.Calibrated)
        self.assertIsInstance(fm.from_loadout(panther(item="int_hyperdrive_overcharge_size7_class1")), fm.Calibrated)
        self.assertIsNone(fm.from_loadout(panther(item="int_hyperdrive_overcharge_size7_class5_overchargebooster_mkii")))
        self.assertIsNone(fm.from_loadout(panther(item="int_hyperdrive_size9_class5")))
        for junk in (None, {}, {"Modules": None}, {"Modules": [{"Slot": "FrameShiftDrive"}]},
                     dict(panther(), UnladenMass="x"), dict(panther(), MaxJumpRange=None)):
            self.assertIsNone(fm.from_loadout(junk))
        self.assertIsNone(fm.from_loadout(dict(panther(mods=(("FSDOptimalMass", 4650.0),)), MaxJumpRange=None)))


def nx(unladen, max_jump, opt, booster):
    """An Explorer NX's Loadout with the size-8 SCO Mk II (the developer's of 11.11. and 07.12.2026)."""
    fsd = {"Slot": "FrameShiftDrive", "Item": MK2}
    if opt:
        fsd["Engineering"] = {"Modifiers": [{"Label": "FSDOptimalMass", "Value": opt}]}
    modules = [fsd] + ([{"Slot": "Slot05_Size5", "Item": "int_guardianfsdbooster_size5"}] if booster else [])
    return {"event": "Loadout", "Ship": "explorer_nx", "ShipID": 44, "UnladenMass": unladen, "MaxJumpRange": max_jump,
            "FuelCapacity": {"Main": 176.0, "Reserve": 1.14}, "Modules": modules}


# (dist, fuel used, mass before the jump) - journals of 11.11.2026 (no booster) and of the booster ship
NX_PLAIN = [(42.13, 6.535326, 1778.6), (42.682, 6.699818, 1773.135), (40.186, 5.614503, 1754.915),
            (32.351, 3.262602, 1754.783)]
NX_BOOST = [(56.192, 5.204064, 1720.704), (32.223, 1.302108, 1725.83), (38.13, 1.936009, 1705.555),
            (47.957, 3.281519, 1668.298)]


class SCOMk2(unittest.TestCase):
    """The SCO Mk II has its own constants - not those of size 8 (2.9)."""

    def test_its_own_constants(self):
        d = fm.from_loadout(nx(1554.599976, 48.757774, 5837.5, False))
        self.assertEqual((d.power, d.linear, d.mk2, d.sco), (2.5, 0.01107, True, True))
        self.assertEqual(d.label(), "8A SCO Mk II")
        self.assertAlmostEqual(d.max_fuel, 6.80, delta=0.01)       # from MaxJumpRange; 6.70 t burnt at most

    def test_jumps_with_and_without_the_booster(self):
        plain = fm.from_loadout(nx(1554.599976, 48.757774, 5837.5, False))
        boost = fm.from_loadout(nx(1542.109985, 68.301498, 6864.899902, True))
        self.assertEqual(boost.label(), "8A SCO Mk II, booster +10.5 ly")
        for d, jumps in ((plain, NX_PLAIN), (boost, NX_BOOST)):
            for dist, used, mass in jumps:
                self.assertAlmostEqual(d.fuel(dist, mass), used, delta=used * 0.005, msg=(dist, mass))

    def test_another_drive_signature(self):
        sco = fm.from_loadout(panther())
        mk2 = fm.from_loadout(nx(1542.109985, 68.301498, 6864.899902, True))
        self.assertNotEqual(sco.signature(), mk2.signature())


def type8(boost=False):
    """The developer's Type-8 of 07.12.2026: SCO 5C, no engineering."""
    modules = [{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size5_class3"}]
    if boost:
        modules.append({"Slot": "Slot04_Size3", "Item": "int_guardianfsdbooster_size3"})
    return {"event": "Loadout", "Ship": "type8", "ShipID": 32, "UnladenMass": 535.799988, "MaxJumpRange": 22.774776,
            "FuelCapacity": {"Main": 32.0, "Reserve": 0.52}, "Modules": modules}


# (dist, fuel used, mass before the jump) - its six jumps of 07.12.2026, 0 t cargo
TYPE8 = [(19.686, 3.941951, 567.8), (20.767, 4.417708, 563.9), (19.141, 3.551327, 559.6),
         (21.655, 4.730814, 556.1), (19.899, 3.823367, 554.8), (15.693, 2.118501, 552.8)]


class CalibratedDrive(unittest.TestCase):
    """No engineering: the form by size, the constant from the ship's jumps."""

    def test_type8_from_two_jumps(self):
        cal = fm.from_loadout(type8())
        self.assertIsNone(cal.calibrate(TYPE8[:1]))                   # one jump fits any constant
        d = cal.calibrate(TYPE8[:2])
        self.assertTrue(d.calibrated)
        self.assertEqual(d.label(), "5C SCO")
        self.assertAlmostEqual(d.max_fuel, 5.00, delta=0.01)          # the 5C's max fuel, from MaxJumpRange
        for dist, used, mass in TYPE8:
            self.assertAlmostEqual(d.fuel(dist, mass), used, delta=used * 0.001, msg=dist)

    def test_same_as_the_known_formula(self):
        """The engineered Panther's jumps, calibrated without its engineering
        data: the same max fuel and fuel as from the Loadout - booster included."""
        known = fm.from_loadout(panther())
        cal = fm.from_loadout(panther(mods=())).calibrate(JUMPS)
        self.assertAlmostEqual(cal.max_fuel, known.max_fuel, delta=0.02)
        for dist, used, mass in JUMPS:
            self.assertAlmostEqual(cal.fuel(dist, mass), known.fuel(dist, mass), delta=0.02)

    def test_small_and_massless_jumps_do_not_calibrate(self):
        cal = fm.from_loadout(type8())
        self.assertIsNone(cal.calibrate([(7.6, 0.31, 560.0), (19.686, 3.941951), (20.0, 4.0, None)]))
        self.assertIsNone(cal.calibrate([(1.0, 3.9, 560.0), (1.0, 4.4, 560.0)]))     # no solution

    def test_in_fuel_state(self):
        fs = ds.FuelState()
        fs.feed(type8(), "Cmdr")
        for d, u, m in TYPE8:
            fs.add_jump(d, u, m)
        lm = fs.learned()
        self.assertEqual((lm["source"], lm["calibrated"], lm["n"]), ("drive", True, 6))
        self.assertAlmostEqual(fs.full_jump_cost, 5.0, delta=0.01)
        fs.level = 30.0
        self.assertIn("drive formula 5C SCO from its own jumps, 5.0 t", fs.summary())
        fs.feed(type8(boost=True), "Cmdr")                            # a booster fitted: calibrated anew
        self.assertEqual(fs.learned()["source"], "fit")

    def test_a_calibrated_formula_does_not_call_jumps_foreign(self):
        """S3 judges only with the Loadout's formula: one calibrated on two
        odd jumps must not lock the right ones out."""
        fs = ds.FuelState()
        fs.feed(type8(), "Cmdr")
        for d, u, m in TYPE8[:2]:
            fs.add_jump(d, u * 1.3, m)                       # a bad start
        self.assertTrue(fs.drive_model().calibrated)
        d, u, m = TYPE8[2]
        self.assertTrue(fs.feed({"event": "FSDJump", "JumpDist": d, "FuelUsed": u, "FuelLevel": m - 535.799988 - u}))
        self.assertIsNone(fs.suspect)


class InFuelState(unittest.TestCase):
    def _fs(self, level, cargo, jumps=()):
        fs = ds.FuelState()
        fs.feed(panther(), "Cmdr")            # the Loadout switches to this ship's history ...
        for d, u, m in jumps:                 # ... and these jumps are made with its drive
            fs.add_jump(d, u, m)
        fs.level, fs.cargo = level, cargo
        return fs

    def test_the_model_prices_the_jumps(self):
        fs = self._fs(120.81, 1105.0)
        self.assertEqual(fs.learned()["source"], "drive")
        self.assertAlmostEqual(fs.cost_of(23.609, 2989.7), 7.185818, delta=0.01)
        self.assertAlmostEqual(fs.full_jump_cost, 14.41, places=2)
        self.assertEqual(fs.jumps_left, 8)
        self.assertTrue(29.5 < fs.full_jump < 31.0, fs.full_jump)      # laden: ~30 ly, as flown
        self.assertIn("drive", fs.summary())

    def test_right_from_the_first_jump(self):
        """No jumps learnt: the Loadout alone prices them."""
        fs = self._fs(113.6, 0.0)
        self.assertEqual(fs.learned()["n"], 0)
        self.assertAlmostEqual(fs.cost_of(42.069, 1884.7), 14.401953, delta=0.02)
        self.assertEqual(fs.jumps_left, 7)

    def test_a_model_that_misses_falls_back(self):
        """Jumps the formula misses by more than 5 % (another drive, a wrong
        constant): the learnt curve again."""
        wrong = [(d, u * 1.3, m) for d, u, m in JUMPS] * 2
        fs = self._fs(100.0, 0.0, wrong)
        self.assertEqual(fs.learned()["source"], "fit")
        right = [(d, u, m) for d, u, m in JUMPS]
        fs = self._fs(100.0, 0.0, right)
        lm = fs.learned()
        # checked on the jumps over 0.5 t (the 7.6 ly hop of 0.31 t is too small to judge)
        self.assertEqual((lm["source"], lm["n"]), ("drive", len(JUMPS) - 1))
        self.assertLess(lm["spread_pct"], 0.1)

    def test_a_new_drive_is_judged_on_its_own_jumps(self):
        """Jumps with another drive of the same ship (here 30 % off) do not
        condemn the new one; the Loadout of the same drive keeps the count."""
        fs = ds.FuelState()
        fs.feed(panther(booster=False), "Cmdr")
        for d, u, m in JUMPS:
            fs.add_jump(d, u * 1.3, m)
        self.assertEqual(fs.learned()["source"], "fit")      # this drive misses them
        fs.feed(panther(), "Cmdr")                           # the booster fitted
        self.assertEqual((fs.learned()["source"], fs.learned()["n"]), ("drive", 0))
        fs.add_jump(*JUMPS[0])
        fs.feed(panther(), "Cmdr")                           # next login, same drive
        self.assertEqual((fs.learned()["source"], fs.learned()["n"]), ("drive", 1))

    def test_another_ship_drops_the_model(self):
        fs = self._fs(100.0, 0.0)
        fs.feed({"event": "Loadout", "Ship": "type9", "ShipID": 6, "UnladenMass": 1152.3, "MaxJumpRange": 30.4,
                 "FuelCapacity": {"Main": 80.0}, "Modules": [{"Slot": "FrameShiftDrive",
                                                             "Item": "int_hyperdrive_size6_class5"}]}, "Cmdr")
        self.assertIsInstance(fs.drive, fm.Calibrated)        # the Type-9's own, not engineered ...
        self.assertIsNone(fs.drive_model())                   # ... and no jumps to calibrate on yet


def jump(dist, used, level, boost=None):
    """An FSDJump with the fields the fuel model reads."""
    e = {"event": "FSDJump", "JumpDist": dist, "FuelUsed": used, "FuelLevel": level}
    if boost:
        e["BoostUsed"] = boost
    return e


class ForeignJumps(unittest.TestCase):
    """S3 (07.12.2026): EDMC lost four Loadouts; the plugin learnt an Eagle's,
    an Asp's and a Type-9's jumps as the Panther's. A jump the ship's drive
    cannot have made is not learnt and says why."""

    def _panther(self):
        fs = ds.FuelState()
        fs.feed(panther(), "Cmdr")
        return fs

    def test_the_ships_own_jump_is_learnt(self):
        fs = self._panther()
        self.assertTrue(fs.feed(jump(42.069, 14.401953, 1884.7 - 1756.699951 - 14.401953)))
        self.assertIsNone(fs.suspect)
        self.assertEqual(len(fs.jumps), 1)

    def test_an_eagle_jump_is_not_the_panthers(self):
        """07.12. 07:13: 14.016 ly for 0.939 t with 4.5 t left - the Eagle's
        drive to 0.01 %, the Panther's would burn 0.61 t."""
        fs = self._panther()
        self.assertFalse(fs.feed(jump(14.016, 0.939311, 4.545458)))
        self.assertEqual(fs.jumps, [])
        self.assertIn("burns 0.6", fs.suspect)
        self.assertEqual(fs.level, 4.545458)            # the level is still taken

    def test_more_fuel_than_the_tank_holds(self):
        fs = self._panther()
        fs.feed(jump(20.0, 4.0, 127.0))
        self.assertIn("tank holds 128", fs.suspect)
        self.assertEqual(fs.jumps, [])

    def test_supercharged_and_small_jumps_are_not_judged(self):
        fs = self._panther()
        self.assertFalse(fs.feed(jump(160.0, 14.0, 100.0, boost=4)))    # neutron: 4x the range, not learnt
        self.assertIsNone(fs.suspect)                                    # ... and not called foreign
        self.assertEqual(fs.level, 100.0)
        self.assertTrue(fs.feed(jump(3.0, 0.15, 99.0)))                  # 0.15 t: too small to judge
        self.assertIsNone(fs.suspect)

    def test_without_a_drive_model_only_the_tank_counts(self):
        fs = ds.FuelState()
        fs.feed(panther(mods=()), "Cmdr")                 # not engineered: no formula
        self.assertTrue(fs.feed(jump(14.016, 0.939311, 4.545458)))
        self.assertIsNone(fs.suspect)


KESTREL_SCO4A = "int_hyperdrive_overcharge_size4_class5"
MK2_4 = "int_hyperdrive_overcharge_size4_class5_overchargebooster_mkii"     # no formula in fsdmodel
MK2_6 = "int_hyperdrive_overcharge_size6_class5_overchargebooster_mkii"
# (dist, fuel used, mass before the jump) - Kestrel Mk II, SCO 4A without engineering, full tank 16 t
KESTREL = [(20.61, 2.926, 372.4), (21.12, 3.048, 369.9), (19.82, 2.675, 372.4)]


def kestrel(ship_id=7, unladen=356.4, max_jump=17.82, item=KESTREL_SCO4A):
    """A Kestrel Mk II's Loadout: SCO 4A, no engineering - calibrated on its own jumps."""
    return {"event": "Loadout", "Ship": "kestrel_mkii", "ShipID": ship_id, "UnladenMass": unladen,
            "MaxJumpRange": max_jump, "FuelCapacity": {"Main": 16.0, "Reserve": 0.5},
            "Modules": [{"Slot": "FrameShiftDrive", "Item": item}]}


def kestrel_jump(fs, i, ts, unladen=356.4):
    """KESTREL[i] as an FSDJump fed at journal time ts; True when learnt."""
    d, u, m = KESTREL[i % len(KESTREL)]
    return fs.feed({"event": "FSDJump", "JumpDist": d, "FuelUsed": u, "FuelLevel": m - unladen - u},
                   "Cmdr", ts)


def calibrated_kestrel(**kw):
    fs = ds.FuelState()
    fs.feed(kestrel(**kw), "Cmdr")
    kestrel_jump(fs, 0, 1000.0, kw.get("unladen", 356.4))
    kestrel_jump(fs, 1, 1060.0, kw.get("unladen", 356.4))
    return fs


class Calibration(unittest.TestCase):
    """CAL1 (5.3, user 11.12.2026; round 3): FuelState.calibration() through
    deepspace.CalibrationBook - "assumed" until the ship's own jumps with
    this drive calibrate it, then "calibrated" for good under its key K
    (commander, ShipID, drive): one first calibration per K."""

    def test_assumed_until_two_jumps(self):
        fs = ds.FuelState()
        self.assertEqual(fs.calibration(), {"state": "assumed", "k": 0, "need": 2, "since": None})   # no Loadout
        fs.feed(kestrel(), "Cmdr")
        self.assertIsInstance(fs.drive, fm.Calibrated)
        self.assertEqual(fs.calibration(), {"state": "assumed", "k": 0, "need": 2, "since": None})
        self.assertTrue(kestrel_jump(fs, 0, 1000.0))
        self.assertEqual(fs.calibration(), {"state": "assumed", "k": 1, "need": 2, "since": None})
        self.assertTrue(kestrel_jump(fs, 1, 1060.0))
        self.assertEqual(fs.calibration(), {"state": "calibrated", "k": 2, "need": 2, "since": 1060.0})
        self.assertEqual(fs.book.drain(), [(fs.calibration_key(), 1060.0)])
        self.assertTrue(kestrel_jump(fs, 2, 1120.0))
        self.assertEqual(fs.calibration()["since"], 1060.0, "the flip keeps its time")
        self.assertEqual(fs.book.drain(), [])

    def test_a_refit_starts_again_and_a_refit_back_is_calibrated(self):
        """I-1: a refit back to a fit flown before - no calibrating, no second first calibration."""
        fs = calibrated_kestrel()
        key_a = fs.calibration_key()
        fs.feed(kestrel(unladen=362.1, max_jump=17.31), "Cmdr")       # another module: mass and range
        self.assertNotEqual(fs.calibration_key(), key_a)
        self.assertEqual(fs.calibration(), {"state": "assumed", "k": 0, "need": 2, "since": None})
        kestrel_jump(fs, 0, 2000.0, unladen=362.1)
        kestrel_jump(fs, 1, 2060.0, unladen=362.1)
        self.assertEqual(fs.calibration()["since"], 2060.0)
        fs.feed(kestrel(), "Cmdr")                                      # the fit of the morning again
        self.assertEqual(fs.calibration(), {"state": "calibrated", "k": 2, "need": 2, "since": 1060.0})
        kestrel_jump(fs, 0, 3000.0)
        kestrel_jump(fs, 1, 3060.0)
        self.assertEqual([t for _k, t in fs.book.drain()], [1060.0, 2060.0], "one first calibration per key")

    def test_swap_back_to_a_calibrated_ship_is_no_new_flip(self):
        fs = calibrated_kestrel()
        fs.feed(type8(), "Cmdr")                                        # another ship, never flown
        self.assertEqual(fs.calibration(), {"state": "assumed", "k": 0, "need": 2, "since": None})
        fs.feed(kestrel(), "Cmdr")                                      # back
        self.assertEqual(fs.calibration(), {"state": "calibrated", "k": 2, "need": 2, "since": 1060.0})
        kestrel_jump(fs, 2, 3000.0)
        self.assertEqual(len(fs.book.drain()), 1)

    def test_load_game_takes_the_ships_last_key(self):
        fs = calibrated_kestrel()
        fs.feed(type8(), "Cmdr")
        fs.feed({"event": "LoadGame", "Commander": "Cmdr", "ShipID": 7, "FuelLevel": 16.0}, "Cmdr")
        self.assertEqual(fs.calibration()["state"], "calibrated")
        fs.feed({"event": "LoadGame", "Commander": "Cmdr", "ShipID": 99, "FuelLevel": 16.0}, "Cmdr")
        self.assertEqual(fs.calibration()["state"], "assumed", "a ship without a Loadout yet")

    def test_engineered_drive_needs_its_jumps_too(self):
        """The Loadout's formula is known, but checked on no jump yet."""
        fs = ds.FuelState()
        fs.feed(panther(), "Cmdr")
        self.assertEqual(fs.learned()["source"], "drive")
        self.assertEqual(fs.calibration()["state"], "assumed")
        for i, (d, u, m) in enumerate(JUMPS[:2]):
            fs.add_jump(d, u, m, ts=500.0 + i)
        self.assertEqual(fs.calibration(), {"state": "calibrated", "k": 2, "need": 2, "since": 501.0})

    def test_short_hops_keep_it_calibrated(self):
        """C-1 (the Explorer NX's survey, 29.11.2026): after calibration 25 hops
        under 0.5 t - the window holds none the drive can be checked on - and
        the state stays calibrated, without a second first calibration."""
        fs = ds.FuelState()
        fs.feed(nx(1554.599976, 48.757774, 5837.5, False), "Cmdr")
        for i, (d, u, m) in enumerate(NX_PLAIN[:2]):
            fs.add_jump(d, u, m, ts=100.0 + i)
        self.assertEqual(fs.calibration()["state"], "calibrated")
        for i in range(25):
            fs.add_jump(7.6, 0.31 if i % 3 else 0.0024, 1700.0, ts=200.0 + i)
        self.assertEqual(fs.calibration(), {"state": "calibrated", "k": 2, "need": 2, "since": 101.0})
        self.assertEqual(len(fs.book.drain()), 1)

    def test_short_hops_do_not_count(self):
        fs = ds.FuelState()
        fs.feed(kestrel(), "Cmdr")
        for i in range(5):
            fs.add_jump(4.0, 0.3, 360.0, ts=10.0 + i)
        self.assertEqual(fs.calibration(), {"state": "assumed", "k": 0, "need": 2, "since": None})

    def test_a_missed_check_stays_calibrated(self):
        """M-1: jumps the formula misses by 30 % - the model's accuracy shows
        elsewhere, the state stays calibrated (no misleading "1 of 2")."""
        fs = calibrated_kestrel()
        for i in range(4):
            fs.add_jump(20.0, 3.4, 372.4, ts=5000.0 + i)
        self.assertEqual(fs.calibration()["state"], "calibrated")

    def test_loadout_jitter_is_the_same_key(self):
        """M-3: Loadouts of the same ship jitter in the last digits."""
        a = ds.cal_key("Cmdr", kestrel(max_jump=17.820043, unladen=356.399994))
        self.assertEqual(a, ds.cal_key("Cmdr", kestrel(max_jump=17.820035, unladen=356.4)))
        self.assertEqual(ds.cal_key("Cmdr", kestrel(item=MK2_4, max_jump=17.82)),
                         ds.cal_key("Cmdr", kestrel(item=MK2_4, max_jump=17.83, unladen=356.45)))
        self.assertNotEqual(a, ds.cal_key("Cmdr", kestrel(max_jump=17.31, unladen=362.1)))
        self.assertNotEqual(a, ds.cal_key("Other", kestrel()))
        self.assertIsNone(ds.cal_key("Cmdr", {"event": "Loadout"}))

    def test_preloaded_from_the_database(self):
        """I-3: what the plugin's database knows is calibrated at once, with its time."""
        fs = ds.FuelState()
        fs.book.preload({ds.cal_key("Cmdr", kestrel()): 42.0})
        fs.feed(kestrel(), "Cmdr")
        self.assertEqual(fs.calibration(), {"state": "calibrated", "k": 2, "need": 2, "since": 42.0})
        kestrel_jump(fs, 0, 1000.0)
        kestrel_jump(fs, 1, 1060.0)
        self.assertEqual(fs.book.drain(), [])


def unknown_drive_jumps():
    """Five jumps of a Panther with an SCO Mk II of size 7 (no formula in
    fsdmodel): (dist, used, mass before), burning as a size-7 drive would."""
    out = []
    for d in (18.0, 22.0, 26.0, 30.0, 24.0):
        m = 1857.0 + 64.0
        out.append((d, 1.2e-12 * (d * m) ** 2.75, m))
    return out


class CalibrationUnknownDrive(unittest.TestCase):
    """A drive the model does not know is calibrated on the learnt curve -
    after MIN_FIT jumps made with it, never with older jumps of another drive."""

    def test_learnt_curve_calibrates_once(self):
        fs = ds.FuelState()
        fs.feed(panther(mods=(), booster=False, item="int_hyperdrive_overcharge_size7_class5_overchargebooster_mkii"),
                "Cmdr")
        self.assertIsNone(fs.drive)
        need = ds.FuelState.MIN_FIT
        self.assertEqual(fs.calibration(), {"state": "assumed", "k": 0, "need": need, "since": None})
        flips = []
        for i, (d, u, m) in enumerate(unknown_drive_jumps()):
            fs.add_jump(d, u, m, ts=100.0 + i)
            flips += fs.book.drain()
            if i < need - 1:
                self.assertEqual((fs.calibration()["state"], fs.calibration()["k"]), ("assumed", i + 1))
        self.assertEqual(fs.learned()["source"], "fit")
        self.assertEqual([t for _k, t in flips], [103.0], "exactly one flip, at the MIN_FIT-th jump")
        self.assertEqual(fs.calibration(), {"state": "calibrated", "k": need, "need": need, "since": 103.0})

    def test_refit_known_to_unknown_counts_only_its_own_jumps(self):
        """I-2: the SCO 4A was calibrated; the Mk II fitted has no jumps of its own."""
        fs = calibrated_kestrel()
        kestrel_jump(fs, 2, 1120.0)
        fs.feed(kestrel(item=MK2_4), "Cmdr")
        self.assertIsNone(fs.drive)
        self.assertEqual(fs.calibration(), {"state": "assumed", "k": 0, "need": 4, "since": None})
        for i in range(4):
            kestrel_jump(fs, i, 2000.0 + i)
        self.assertEqual(fs.calibration(), {"state": "calibrated", "k": 4, "need": 4, "since": 2003.0})

    def test_refit_unknown_to_unknown_starts_again(self):
        fs = ds.FuelState()
        fs.feed(kestrel(item=MK2_4), "Cmdr")
        for i in range(4):
            kestrel_jump(fs, i, 100.0 + i)
        self.assertEqual(fs.calibration()["state"], "calibrated")
        fs.feed(kestrel(item=MK2_6), "Cmdr")
        self.assertEqual(fs.calibration(), {"state": "assumed", "k": 0, "need": 4, "since": None})

    def test_no_loadout_is_still_assumed(self):
        """Without a Loadout nothing is known of the drive."""
        fs = ds.FuelState()
        for i, (d, u, m) in enumerate(unknown_drive_jumps()):
            fs.add_jump(d, u, m, ts=100.0 + i)
        self.assertEqual(fs.calibration()["state"], "assumed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
