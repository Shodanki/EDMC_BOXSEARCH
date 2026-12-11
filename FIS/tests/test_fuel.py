# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""The fuel model learns per ship and commander (11.11.: another commander's
ship made a Caspian look like 6 jumps of fuel); no warning before a jump to
a scoopable star."""

import os
import tempfile
import unittest

from fis.data import Database
from fis.live import LiveTracker

from . import fixtures as fx
from .test_api import make_cfg


def _e(t, ev, **kw):
    return dict({"timestamp": "2026-11-11T%sZ" % t, "event": ev}, **kw)


def _jump(t, ly, used, level):
    return _e(t, "FSDJump", StarSystem="S%s" % t, SystemAddress=hash(t) & 0xFFFF,
              StarPos=[0, 0, 0], JumpDist=ly, FuelUsed=used, FuelLevel=level)


SMALL = [_e("09:00:00", "Commander", FID="F2", Name="Second"),
         _e("09:00:01", "LoadGame", Commander="Second", Ship="krait_light", ShipID=7, FuelCapacity=32.0, FuelLevel=32.0),
         _e("09:00:02", "Loadout", Ship="krait_light", ShipID=7, MaxJumpRange=45.0,
            FuelCapacity={"Main": 32.0, "Reserve": 0.6})] + \
    [_jump("09:%02d:00" % i, 42.0, 6.5, 30.0) for i in range(1, 9)]
BIG = [_e("12:00:00", "Commander", FID="F1", Name="Main"),
       _e("12:00:01", "LoadGame", Commander="Main", Ship="explorer_nx", ShipID=3, FuelCapacity=176.0, FuelLevel=176.0),
       _e("12:00:02", "Loadout", Ship="explorer_nx", ShipID=3, MaxJumpRange=68.3,
          FuelCapacity={"Main": 176.0, "Reserve": 1.14}),
       _jump("12:10:00", 12.889, 0.130244, 175.87),
       _jump("12:20:00", 7.525, 0.033826, 174.7)]


class TestFuelPerShip(unittest.TestCase):
    def test_jumps_kept_apart(self):
        lt = LiveTracker(".")
        for e in SMALL + BIG:
            lt.feed(e)
        s = lt.snapshot()
        self.assertEqual(len(s["jumps"]), 2)                       # only the Caspian's
        for e in SMALL[:3]:                                        # back to the small ship
            lt.feed(e)
        self.assertEqual(len(lt.snapshot()["jumps"]), 8)

    def test_plugin_fuelstate(self):
        cfg_tmp = tempfile.mkdtemp()
        make_cfg(fx.make_db(os.path.join(cfg_tmp, "db.sqlite")), cfg_tmp)
        from fis import model
        ds = model.plugin().deepspace
        fs = ds.FuelState(176.0, 175.0, 68.3)
        fs.set_ship(("Second", 7))
        for _ in range(8):
            fs.add_jump(42.0, 6.5)
        fs.set_ship(("Main", 3))
        fs.add_jump(12.889, 0.130244)
        fs.add_jump(7.525, 0.033826)
        self.assertEqual(len(fs.jumps), 2)
        self.assertGreaterEqual(fs.jumps_left, 10)
        self.assertIsNone(fs.warning())
        fs.set_ship(("Second", 7))
        self.assertEqual(len(fs.jumps), 8)


def _burn(d, mass):
    """A size 7 drive: 1.2e-12 * (d * mass) ** 2.75 (20 ly at 1,921 t ~ 4.8 t)."""
    return 1.2e-12 * (d * mass) ** 2.75


def _panther(unladen=1857.0):
    return _e("14:00:01", "Loadout", Ship="panthermkii", ShipID=9, MaxJumpRange=30.0, UnladenMass=unladen,
              FuelCapacity={"Main": 64.0, "Reserve": 1.0},
              Modules=[{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size7_class5"}])


class TestFuelMass(unittest.TestCase):
    """SK2: every jump carries the ship's mass; the model fits dist * mass."""

    def _tracker(self):
        lt = LiveTracker(".")
        lt.feed(_e("14:00:00", "Commander", FID="F1", Name="Main"))
        lt.feed(_panther())
        for i, (d, cargo) in enumerate([(20.0, 0), (24.0, 0), (14.0, 1200), (16.0, 1200), (18.0, 1200)]):
            lt.feed(_e("14:%02d:00" % (i + 1), "Cargo", Vessel="Ship", Count=cargo))
            used = _burn(d, 1857.0 + 64.0 + cargo)
            lt.feed(_jump("14:%02d:30" % (i + 1), d, used, 64.0 - used))
        return lt

    def test_mass_per_jump(self):
        s = self._tracker().snapshot()
        self.assertEqual(len(s["jumps"]), 5)
        self.assertAlmostEqual(s["jumps"][0][2], 1857.0 + 64.0, places=6)
        self.assertAlmostEqual(s["jumps"][2][2], 1857.0 + 64.0 + 1200.0, places=6)

    def test_model_learnt_with_mass(self):
        cfg_tmp = tempfile.mkdtemp()
        make_cfg(fx.make_db(os.path.join(cfg_tmp, "db.sqlite")), cfg_tmp)
        from fis import model
        live = self._tracker().snapshot()
        m = model.build_ship(live)["fuel"]["model"]
        # 5.3: a drive without engineering is calibrated on these jumps (fsdmodel.Calibrated)
        self.assertEqual((m["source"], m["mass"], m["n"], m["calibrated"]), ("drive", True, 5, True))
        self.assertAlmostEqual(m["power"], 2.75, places=3)
        fs = model._fuel_state(live)
        self.assertAlmostEqual(fs.cost_of(20.0), _burn(20.0, 1857.0 + fs.level + 1200.0),
                               delta=0.01 * _burn(20.0, 3121.0))

    def test_supercharged_jump_not_learnt(self):
        """FSD injection / neutron star: four times the distance for the same fuel."""
        lt = self._tracker()
        e = _jump("14:30:30", 80.0, _burn(20.0, 1921.0), 60.0)
        e["BoostUsed"] = 4
        lt.feed(e)
        s = lt.snapshot()
        self.assertEqual(len(s["jumps"]), 5)
        self.assertEqual(s["fuel"]["main"], 60.0)          # the level is still taken

    def test_refit_is_another_history(self):
        lt = self._tracker()
        lt.feed(_panther(unladen=1757.0))          # 100 t lighter: another mass step
        self.assertEqual(lt.snapshot()["jumps"], [])
        lt.feed(_e("15:00:00", "LoadGame", Commander="Main", Ship="panthermkii", ShipID=9))
        self.assertEqual(lt.snapshot()["jumps"], [])  # LoadGame keeps the step
        lt.feed(_panther(unladen=1860.0))
        self.assertEqual(len(lt.snapshot()["jumps"]), 5)


class TestScoopableTarget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fis-fuel-")
        path = fx.make_db(os.path.join(cls.tmp, "db.sqlite"))
        make_cfg(path, cls.tmp)
        cls.db = Database(path)
        from fis import model
        cls.model = model

    def _briefing(self, star):
        lt = LiveTracker(".")
        for e in BIG:
            lt.feed(e)
        live = lt.snapshot()
        live["fuel"]["main"] = 60.0          # 4 full-range jumps: "fuel low"
        live["system"]["pos"] = [100.0, -20.0, 43.0]
        live["target"] = {"name": fx.SYS, "id64": fx.SYS_ID, "star_class": star}
        return self.model.build_briefing(self.db, live)["fuel"]

    def test_warning_only_when_the_target_cannot_refuel(self):
        f = self._briefing("L")            # brown dwarf: not scoopable
        self.assertTrue(f["warning"])
        self.assertTrue(f.get("scoop_at_target") is None)
        g = self._briefing("G")
        self.assertIsNone(g["warning"])
        self.assertTrue(g["scoop_at_target"])


class TestDriveFormula(unittest.TestCase):
    """5.3: the FIS prices jumps with the drive's own formula from the Loadout
    live keeps - the developer's Panther Mk II of 06.12.2026 (SCO 7A,
    engineered, guardian booster size 5)."""

    def test_from_the_loadout(self):
        cfg_tmp = tempfile.mkdtemp()
        make_cfg(fx.make_db(os.path.join(cfg_tmp, "db.sqlite")), cfg_tmp)
        from fis import model
        fsd = {"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size7_class5",
               "Engineering": {"Modifiers": [{"Label": "FSDOptimalMass", "Value": 4650.0},
                                             {"Label": "MaxFuelPerJump", "Value": 14.410001}]}}
        lt = LiveTracker(".")
        lt.feed(_e("14:00:00", "Commander", FID="F1", Name="Main"))
        lt.feed(_e("14:00:01", "Loadout", Ship="panthermkii", ShipID=30, MaxJumpRange=44.103043,
                   UnladenMass=1756.699951, FuelCapacity={"Main": 128.0, "Reserve": 1.11},
                   Modules=[fsd, {"Slot": "Slot06_Size5", "Item": "int_guardianfsdbooster_size5"}]))
        lt.feed(_e("14:01:00", "Cargo", Vessel="Ship", Count=1105))
        lt.feed(_jump("14:01:30", 23.609, 7.185818, 120.81))
        live = lt.snapshot()
        m = model.build_ship(live)["fuel"]["model"]
        self.assertEqual((m["source"], m["n"], m["drive"]), ("drive", 1, "7A SCO, booster +10.5 ly"))
        fs = model._fuel_state(live)
        self.assertAlmostEqual(fs.cost_of(23.609, 2989.7), 7.185818, delta=0.01)
        self.assertEqual(fs.jumps_left, 8)       # 120.81 t, 14.41 t at full range
        # the booster removed: another drive, judged only on the jumps made with it
        lt.feed(_e("14:02:00", "Loadout", Ship="panthermkii", ShipID=30, MaxJumpRange=33.6,
                   UnladenMass=1756.699951, FuelCapacity={"Main": 128.0, "Reserve": 1.11}, Modules=[fsd]))
        live = lt.snapshot()
        self.assertEqual(live["drive_jumps"], 0)
        m = model.build_ship(live)["fuel"]["model"]
        self.assertEqual((m["source"], m["n"], m["drive"]), ("drive", 0, "7A SCO"))


class TestCalibration(unittest.TestCase):
    """CAL1 (5.3, user 11.12.2026): the ship payload says whether the fuel
    figures are still assumed - state, k of need jumps, since (the journal
    time of the jump that calibrated the drive) and its age by the server's
    clock; the browser shows the notice for notice_s after it. A Kestrel Mk II
    with an SCO 4A drive without engineering."""

    LOADOUT = dict(Ship="kestrel_mkii", ShipID=7, MaxJumpRange=17.82, UnladenMass=356.4,
                   FuelCapacity={"Main": 16.0, "Reserve": 0.5},
                   Modules=[{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size4_class5"}])
    JUMPS = [(20.61, 2.926, 372.4), (21.12, 3.048, 369.9), (19.82, 2.675, 372.4)]

    def setUp(self):
        cfg_tmp = tempfile.mkdtemp()
        make_cfg(fx.make_db(os.path.join(cfg_tmp, "db.sqlite")), cfg_tmp)
        from fis import model
        self.model = model
        self.lt = LiveTracker(".")
        self.lt.feed(_e("10:00:00", "Commander", FID="F1", Name="Main"))
        self.lt.feed(_e("10:00:01", "Loadout", **self.LOADOUT))

    def _fly(self, i, t, unladen=356.4):
        d, u, m = self.JUMPS[i]
        self.lt.feed(_jump(t, d, u, round(m - unladen - u, 3)))

    def _calib(self, now=None):
        live = self.lt.snapshot()
        return self.model.fuel_calibration(self.model._fuel_state(live), now=now), live

    def test_assumed_then_calibrated(self):
        c, live = self._calib()
        self.assertEqual((c["state"], c["k"], c["need"], c["since"], c["age"]), ("assumed", 0, 2, None, None))
        self.assertEqual(self.model.build_ship(live)["fuel"]["calib"]["state"], "assumed")
        self._fly(0, "10:05:00")
        c, live = self._calib()
        self.assertEqual((c["state"], c["k"]), ("assumed", 1))
        self._fly(1, "10:10:00")
        flip = 1794391800.0       # 2026-11-11T10:10:00Z
        c, live = self._calib(now=flip + 5.0)
        self.assertEqual(live["drive_jump_ts"], [flip - 300.0, flip])
        self.assertEqual((c["state"], c["k"], c["since"], c["age"], c["notice_s"]), ("calibrated", 2, flip, 5.0, 20))
        self._fly(2, "10:15:00")
        c, _live = self._calib(now=flip + 600.0)
        self.assertEqual((c["state"], c["since"], c["age"]), ("calibrated", flip, 600.0), "a reload: old, nothing shown")
        self.assertIn("calib", self.model.build_ship(self.lt.snapshot())["fuel"])

    def test_a_refit_is_assumed_again(self):
        self._fly(0, "10:05:00")
        self._fly(1, "10:10:00")
        self.lt.feed(_e("10:20:00", "Loadout", **dict(self.LOADOUT, UnladenMass=362.1, MaxJumpRange=17.31)))
        c, live = self._calib()
        self.assertEqual((c["state"], c["k"], c["since"]), ("assumed", 0, None))
        self.assertEqual(live["drive_jump_ts"], [])

    def test_browser_texts(self):
        """The header cell's texts, English and German (i18n.js)."""
        from .test_i18n import german
        app = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js", "app.js"),
                   encoding="utf-8").read()
        de = german()
        for en, want in (("calibrating fuel use ({k}/{n} jumps)", "Treibstoffverbrauch wird kalibriert ({k}/{n} Sprünge)"),
                         ("fuel use calibrated", "Treibstoffverbrauch kalibriert")):
            self.assertIn('t("%s"' % en, app)
            self.assertEqual(de[en], want)
        self.assertIn("renderFuelCalib(f.calib)", app)


if __name__ == "__main__":
    unittest.main()
