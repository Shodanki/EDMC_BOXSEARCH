# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
The fuel model with the ship's mass (SK2, 5.0).

The drive burns fuel = l * (dist * mass / optimal mass) ** power. Up to 4.12
the plugin fitted used = a * dist ** b; a ship whose mass changes (a hold
filled with 1,200 t, a tank run down) scattered by 32 % around that curve
on the developer's journals, and by 0-12 % with the mass. These tests feed
journal-shaped events through deepspace.FuelState.feed, as the plugin and
the journal replay do.

    python tests/fuel_model.py      (from the plugin folder)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import deepspace as ds  # noqa: E402
import fuelsafe as fsm  # noqa: E402

FSD7 = "int_hyperdrive_overcharge_size7_class5"
L_CONST, POWER = 1.2e-12, 2.75      # a size 7 drive: 20 ly at 1,921 t ~ 4.8 t


def loadout(ship_id=9, unladen=1857.0, item=FSD7, cap=64.0):
    """A Loadout event with the fields the model reads."""
    return {"event": "Loadout", "Ship": "panthermkii", "ShipID": ship_id, "UnladenMass": unladen,
            "MaxJumpRange": 30.0, "FuelCapacity": {"Main": cap, "Reserve": 1.0},
            "Modules": [{"Slot": "FrameShiftDrive", "Item": item}]}


def burn(d, mass):
    """What the game's drive would use for a jump of d ly at that mass."""
    return L_CONST * (d * mass) ** POWER


def fly(fs, hops, cargo=0.0, level=64.0, unladen=1857.0):
    """Jumps as FSDJump events, each with the fuel the drive really burns."""
    fs.feed({"event": "Cargo", "Vessel": "Ship", "Count": cargo})
    for d in hops:
        used = burn(d, unladen + level + cargo)
        level -= used
        fs.feed({"event": "FSDJump", "JumpDist": d, "FuelUsed": used, "FuelLevel": level})
        level = 64.0                         # scooped full again
    return level


class FuelModel(unittest.TestCase):
    """deepspace.FuelState with the mass in the curve."""

    def test_fsd_power(self):
        """The prior power comes from the drive's size."""
        self.assertEqual(ds.fsd_power(FSD7), 2.75)
        self.assertEqual(ds.fsd_power("int_hyperdrive_size5_class5"), 2.45)
        self.assertEqual(ds.fsd_power("int_hyperdrive_overcharge_size8_class5_overchargebooster_mkii"), 2.5)
        self.assertIsNone(ds.fsd_power("int_shieldgenerator_size5_class5"))
        self.assertIsNone(ds.fsd_power(None))

    def test_mass_in_the_fit(self):
        """Empty and with 1,200 t in the hold: one curve over dist * mass
        fits both, a curve over the distance alone does not. (A drive with
        no formula at all - since 5.3 a known one is calibrated, fsd_model.py.)"""
        fs = ds.FuelState()
        fs.feed(loadout(item="int_hyperdrive_size9_class5"), "Cmdr")
        fly(fs, [20.0, 24.0, 28.0])
        fly(fs, [14.0, 16.0, 18.0], cargo=1200.0)
        lm = fs.learned()
        self.assertEqual(lm["source"], "fit")
        self.assertTrue(lm["mass"])
        self.assertEqual(lm["n"], 6)
        self.assertAlmostEqual(lm["power"], POWER, places=3)
        self.assertLess(lm["spread_pct"], 0.1)
        # the forecast follows the hold: laden costs more than empty
        fs.level, fs.cargo = 64.0, 1200.0
        laden = fs.cost_of(20.0)
        fs.cargo = 0.0
        empty = fs.cost_of(20.0)
        self.assertAlmostEqual(laden, burn(20.0, 1857.0 + 64.0 + 1200.0), delta=laden * 0.01)
        self.assertAlmostEqual(empty, burn(20.0, 1857.0 + 64.0), delta=empty * 0.01)
        # the old curve over the distance alone, on the same jumps
        # (the measured Panther Mk II: power 0.94, implausible - or a wide scatter)
        old = ds.FuelState(jumps=[j[:2] for j in fs.jumps])._fit_full()
        self.assertTrue(old is None or old[3] > 0.10)

    def test_prior_below_four_jumps(self):
        """Up to three jumps the power is the FSD's; the scaling uses the mass."""
        fs = ds.FuelState()
        fs.feed(loadout(), "Cmdr")
        fly(fs, [20.0])
        lm = fs.learned()
        self.assertEqual((lm["source"], lm["power"], lm["n"]), ("prior", 2.75, 1))
        fs.level, fs.cargo = 64.0, 0.0
        self.assertAlmostEqual(fs.cost_of(25.0), burn(25.0, 1857.0 + 64.0), delta=0.01 * burn(25.0, 1921.0))
        self.assertIn("1 of 4 jumps to learn", fs.summary())

    def test_learnt_per_mass_step(self):
        """A refit that changes the unladen mass by 50 t or more is another
        history; LoadGame of the same ship keeps the step."""
        fs = ds.FuelState()
        fs.feed(loadout(unladen=1857.0), "Cmdr")
        fly(fs, [20.0, 22.0, 24.0, 26.0])
        first = fs.ship
        self.assertEqual(len(fs.jumps), 4)
        fs.feed({"event": "LoadGame", "ShipID": 9}, "Cmdr")
        self.assertEqual((fs.ship, len(fs.jumps)), (first, 4))
        fs.feed(loadout(unladen=1757.0), "Cmdr")
        self.assertNotEqual(fs.ship, first)
        self.assertEqual(fs.jumps, [])
        fs.feed(loadout(unladen=1861.0), "Cmdr")             # back, within the step
        self.assertEqual((fs.ship, len(fs.jumps)), (first, 4))
        fs.feed(loadout(ship_id=3), "Other")                  # another commander's ship
        self.assertEqual(fs.jumps, [])

    def test_reset(self):
        """Reset forgets the ship's jumps; read again, the older ones stay out."""
        fs = ds.FuelState()
        fs.feed(loadout(), "Cmdr")
        for i, d in enumerate([20.0, 22.0, 24.0, 26.0]):       # 50 t left: what a 64 t tank can hold (S3)
            fs.feed({"event": "FSDJump", "JumpDist": d, "FuelUsed": burn(d, 1921.0), "FuelLevel": 50.0},
                    ts=1000.0 + i)
        self.assertEqual(fs.learned()["n"], 4)
        fs.reset(2000.0)
        self.assertEqual(fs.learned(), {"source": "none", "power": 2.75, "mass": False,
                                        "spread_pct": None, "n": 0})
        self.assertFalse(fs.feed({"event": "FSDJump", "JumpDist": 20.0, "FuelUsed": 1.0, "FuelLevel": 60.0},
                                 ts=1500.0))
        self.assertTrue(fs.feed({"event": "FSDJump", "JumpDist": 20.0, "FuelUsed": 1.0, "FuelLevel": 60.0},
                                ts=2500.0))

    def test_supercharged_jumps_are_not_learnt(self):
        """FSD injection and neutron jumps go further on the same fuel (the
        developer's Explorer NX, BoostUsed 3: +466 % against the drive)."""
        fs = ds.FuelState()
        fs.feed(loadout(), "Cmdr")
        for boost in (1, 2, 3, 4):
            self.assertFalse(fs.feed({"event": "FSDJump", "JumpDist": 80.0, "FuelUsed": burn(20.0, 1921.0),
                                      "FuelLevel": 50.0, "BoostUsed": boost}))
        self.assertEqual(fs.learned()["n"], 0)
        self.assertTrue(fs.feed({"event": "FSDJump", "JumpDist": 20.0, "FuelUsed": burn(20.0, 1921.0),
                                 "FuelLevel": 50.0, "BoostUsed": 0}))
        self.assertEqual(fs.level, 50.0)

    def test_old_data_without_mass(self):
        """Jumps without a Loadout mass: the curve over the distance, as up to 4.12."""
        jumps = [(d, 0.01 * d ** 2.6) for d in (10.0, 20.0, 30.0, 40.0, 50.0)]
        fs = ds.FuelState(capacity=32.0, level=32.0, max_jump=50.0, jumps=jumps)
        lm = fs.learned()
        self.assertEqual((lm["source"], lm["mass"]), ("fit", False))
        self.assertAlmostEqual(fs.cost_of(25.0), 0.01 * 25.0 ** 2.6, places=6)
        self.assertIn("learned from 5 jumps", fs.summary())


# The developer's Panther Mk II on 06.12.2026 (dist, fuel used, mass before
# the jump): seven jumps with 1,105 t of performance enhancers, eight trade
# hops Slatus - Puppis Sector ON-T b3-5 with 1,105 t, five empty jumps. SCO
# drive and a guardian FSD booster - the booster's fixed light years bend
# the curve over dist * mass.
PANTHER_0612 = [
    (27.7, 11.13, 2990), (29.8, 13.53, 2979), (27.5, 10.8, 2965), (30.1, 13.71, 2954),
    (29.4, 12.8, 2941), (29.7, 13.51, 2990), (28.8, 12.35, 2976), (7.6, 0.31, 2964),
    (23.6, 7.19, 2990), (23.6, 7.19, 2990), (23.6, 7.19, 2990), (23.6, 7.19, 2990),
    (23.6, 7.19, 2990), (23.6, 7.19, 2990), (23.6, 7.19, 2990), (23.6, 7.19, 2990),
    (42.1, 14.4, 1885), (41.7, 13.81, 1870), (42.0, 13.86, 1856), (40.3, 12.21, 1843),
    (37.3, 9.75, 1830)]


class FullHold(unittest.TestCase):
    """06.12.2026: a full hold made every jump a fuel warning. The longest
    jump was priced at MaxJumpRange (quoted for an empty ship) with today's
    mass - a jump the laden ship cannot make. The drive never burns more
    than its maximum fuel per jump; laden, the longest jump is shorter."""

    def _panther(self, level, cargo):
        fs = ds.FuelState(capacity=128.0, level=level, max_jump=44.103, jumps=PANTHER_0612)
        fs.unladen, fs.cargo = 1756.7, cargo
        return fs

    def test_trade_hop_with_a_full_hold(self):
        """120.8 of 128 t after a 7.2 t hop: no warning (it said 3 jumps, 'low')."""
        fs = self._panther(120.81, 1105.0)
        self.assertGreaterEqual(fs.jumps_left, 8)
        self.assertIsNone(fs.warning())
        # the longest jump now is the laden one, ~30 ly as flown, not 44
        self.assertTrue(27.0 < fs.full_jump < 34.0, fs.full_jump)
        self.assertAlmostEqual(fs.range_left, fs.jumps_left * fs.full_jump, places=6)
        self.assertIn("jumps at max %.0f ly" % fs.full_jump, fs.summary())
        self.assertAlmostEqual(fsm.safe_range(fs), fs.range_left, places=6)
        self.assertIsNone(fsm.level_of(fs.jumps_left))       # no SCOOP HERE in the overlay

    def test_full_jump_costs_the_drive_maximum(self):
        """The longest jump costs the drive's maximum, laden or not: 14.4 t,
        the dearest jump the Panther used (42.1 ly empty)."""
        fs = self._panther(120.81, 1105.0)
        self.assertAlmostEqual(fs.full_jump_cost, 14.4, places=6)
        fs = self._panther(64.0, 0.0)
        self.assertAlmostEqual(fs.full_jump_cost, 14.4, places=6)
        self.assertEqual(fs.jumps_left, 4)           # 64 / 14.4
        self.assertAlmostEqual(fs.full_jump, 44.103, places=3)

    def test_empty_after_a_laden_run(self):
        """LOGCHECK 06.12.: after the trade loop the curve put an empty 42 ly
        jump at 10.1 t (14.4 real), and 113.6 t read 10 full jumps. The
        curve must not undercut the drive's maximum: 7 jumps."""
        fs = self._panther(113.6, 0.0)
        self.assertLess(fs.cost_of(42.07), 12.0)     # the bent curve, as flown
        self.assertEqual(fs.jumps_left, 7)
        self.assertIsNone(fs.warning())
        fs = self._panther(73.7, 0.0)                # ICZ LX-T b3-1: 5 jumps, low
        self.assertEqual(fs.jumps_left, 5)
        self.assertTrue(fs.warning().startswith("fuel low"))

    def test_still_warns_when_it_is_low(self):
        fs = self._panther(40.0, 1105.0)
        self.assertEqual(fs.jumps_left, 2)
        self.assertTrue(fs.warning().startswith("FUEL CRITICAL"))

    def test_plain_drive_with_a_full_hold(self):
        """No booster: the drive's maximum comes from MaxJumpRange at the
        unladen mass, even if the ship never flew that far."""
        fs = ds.FuelState()
        fs.feed(loadout(), "Cmdr")                    # 30 ly empty
        fly(fs, [14.0, 16.0, 18.0, 20.0], cargo=400.0)
        fs.level = 64.0
        most = 0.0                                    # MaxJumpRange: unladen + the fuel of that jump
        for _ in range(6):
            most = burn(30.0, 1857.0 + most)
        self.assertAlmostEqual(fs.full_jump_cost, most, delta=most * 0.01)
        self.assertEqual(fs.jumps_left, int(64.0 / fs.full_jump_cost))
        self.assertLess(fs.full_jump, 30.0)
        # what it said before: the 30 ly jump at 2,321 t, nearly twice the fuel
        self.assertLess(int(64.0 / fs.cost_of(30.0)), fs.jumps_left)

    def test_without_the_unladen_mass_nothing_changes(self):
        """Old data (no Loadout mass): the cost at full range, as up to 5.3."""
        jumps = [(d, 0.01 * d ** 2.6) for d in (10.0, 20.0, 30.0, 40.0, 50.0)]
        fs = ds.FuelState(capacity=32.0, level=32.0, max_jump=50.0, jumps=jumps)
        self.assertAlmostEqual(fs.full_jump_cost, fs.cost_of(50.0), places=9)
        self.assertEqual(fs.full_jump, 50.0)
        self.assertEqual(fs.jumps_left, fs.jumps_at(50.0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
