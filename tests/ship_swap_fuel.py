# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NS7 (10.12.2026): the tank after a swap at the shipyard.

The session of 10.12.2026: an Explorer NX jumped down to 15 t, then the
commander swapped to a Panther Mk II with a full 128 t tank. The plugin said
"fuel 15/128t (12%)" - the old ship's level. Replayed with made-up data.

    python tests/ship_swap_fuel.py      (from the plugin folder)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import deepspace as ds  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        fails += 1


CMDR = "Cmdr"
NX = {"event": "Loadout", "Ship": "explorer_nx", "ShipID": 7, "UnladenMass": 600.0, "MaxJumpRange": 68.3,
      "FuelCapacity": {"Main": 176.0, "Reserve": 1.14}, "Modules": []}
PANTHER = {"event": "Loadout", "Ship": "panthermkii", "ShipID": 9, "UnladenMass": 1100.0, "MaxJumpRange": 44.1,
           "FuelCapacity": {"Main": 128.0, "Reserve": 1.11}, "Modules": []}

fs = ds.FuelState()
for e in (NX, {"event": "FSDJump", "JumpDist": 60.0, "FuelUsed": 10.0, "FuelLevel": 15.0}):
    fs.feed(e, CMDR)
check(fs.level == 15.0, "Explorer NX at 15 t")
for e in ({"event": "ShipyardSwap", "ShipType": "panthermkii"}, PANTHER):
    fs.feed(e, CMDR)
check(fs.capacity == 128.0 and fs.level == 0.0, "after the swap: 128 t tank, level unknown (not 15 t)")
check(fs.summary().startswith("fuel ?/128t (level not read yet)"), "summary: %s" % fs.summary())
check(fs.jumps_left is None and fs.warning() is None, "no fuel warning from an unknown level")
fs.level = 128.0                                    # Status.json: FuelMain
fs.feed(dict(PANTHER), CMDR)
check(fs.level == 128.0, "the same ship's Loadout again (outfitting) keeps the level")
fs.feed({"event": "LoadGame", "ShipID": 9, "FuelLevel": 101.95}, CMDR)
check(abs(fs.level - 101.95) < 1e-9, "LoadGame: the tank at login")
fs.feed({"event": "LoadGame", "ShipID": 9, "FuelLevel": True}, CMDR)
check(abs(fs.level - 101.95) < 1e-9, "a broken FuelLevel is ignored")

# S4 (13.12.2026): a ShipID the game gave to another ship (sold, bought again) is another ship
s4 = ds.FuelState()
EAGLE = {"event": "Loadout", "Ship": "Eagle", "ShipID": 7, "UnladenMass": 50.0, "MaxJumpRange": 20.0,
         "FuelCapacity": {"Main": 8.0, "Reserve": 0.34}, "Modules": []}
ASP = dict(EAGLE, Ship="Asp", UnladenMass=280.0, FuelCapacity={"Main": 32.0, "Reserve": 0.63})
s4.feed(EAGLE, CMDR)
for i in range(3):
    s4.add_jump(10.0 + i, 0.5 + i * 0.1, 60.0)
check(len(s4.jumps) == 3, "S4: three jumps learnt on the Eagle")
s4.feed(ASP, CMDR)
check(s4.jumps == [], "S4: ShipID 7 is an Asp now - the Eagle's jumps are not its history")
check(s4.retype(CMDR, 7, "asp") is False, "S4: the same type again changes nothing")
s4.add_jump(30.0, 2.0, 400.0)
s4.feed(dict(ASP), CMDR)
check(len(s4.jumps) == 1, "S4: the Asp's Loadout again drops nothing")
s4.feed({"event": "LoadGame", "ShipID": 7, "Ship": "Asp"}, CMDR)
check(len(s4.jumps) == 1, "S4: LoadGame of the same type (case) drops nothing")
check(s4.retype(CMDR, 7, None) is False, "S4: an unknown type drops nothing")
check(s4.retype(CMDR, 7, "eagle") is True and s4.jumps == [], "S4: retype reports the change")
s5 = ds.FuelState()
s5.feed(EAGLE, CMDR)
s5.add_jump(10.0, 0.5, 60.0)
s5.feed({"event": "Loadout", "Ship": "Eagle", "ShipID": 8, "UnladenMass": 50.0, "Modules": []}, CMDR)
check(s5.jumps == [] and len(s5._by_ship.get((CMDR, 7, ds.mass_tier(50.0)), [])) == 1,
      "S4: another ShipID keeps ShipID 7's history")
s6 = ds.FuelState()
s6.feed({"event": "LoadGame", "ShipID": 7, "Ship": "Eagle"}, CMDR)
s6.add_jump(10.0, 0.5, 60.0)
s6.feed({"event": "LoadGame", "ShipID": 7, "Ship": "Asp"}, CMDR)
check(s6.jumps == [], "S4: LoadGame with another type drops the history")

print("ship swap fuel: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
