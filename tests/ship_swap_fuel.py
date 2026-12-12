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

print("ship swap fuel: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
