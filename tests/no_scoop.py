# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NS1 + NS7 (10.12.2026): a ship without a fuel scoop, and the tank after a
swap at the shipyard.

The session of 10.12.2026: an Explorer NX with a scoop jumped down to 15 t,
then the commander swapped to a Panther Mk II - no fuel scoop, 128 t, full.
The plugin said "fuel 15/128t", "SCOOP at the latest here", "find a KGBFOAM
star" and "SCOOP HERE": the old ship's level, and a scoop star for a ship
that cannot scoop. Replayed here with made-up names.

    python tests/no_scoop.py      (from the plugin folder)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
plugin_pkg.import_plugin()

from SHBOXSEARCH import deepspace as ds, fuelguard, fuelsafe as fsm, systasks  # noqa: E402
from SHBOXSEARCH.state import ST  # noqa: E402

fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        fails += 1


CMDR = "Cmdr"
NX = {"event": "Loadout", "Ship": "explorer_nx", "ShipID": 7, "UnladenMass": 600.0, "MaxJumpRange": 68.3,
      "FuelCapacity": {"Main": 176.0, "Reserve": 1.14},
      "Modules": [{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size8_class5_overchargebooster_mkii"},
                  {"Slot": "Slot01_Size5", "Item": "int_fuelscoop_size5_class5"}]}
PANTHER = {"event": "Loadout", "Ship": "panthermkii", "ShipID": 9, "UnladenMass": 1100.0, "MaxJumpRange": 44.1,
           "FuelCapacity": {"Main": 128.0, "Reserve": 1.11},
           "Modules": [{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_overcharge_size7_class5"},
                       {"Slot": "Slot01_Size8", "Item": "int_cargorack_size8_class1"}]}


def feed(fs, *events):
    for e in events:
        fs.feed(e, CMDR)


print("NS1: the Loadout tells whether a fuel scoop is fitted")
check(ds.scoop_fitted(NX) is True, "Explorer NX: scoop")
check(ds.scoop_fitted(PANTHER) is False, "Panther Mk II: no scoop")
check(ds.scoop_fitted({"event": "Loadout"}) is None and ds.scoop_fitted(None) is None, "no module list: unknown")

print("NS7: the swap of 10.12. - the old ship's level does not carry over")
fs = ds.FuelState()
feed(fs, NX, {"event": "FSDJump", "JumpDist": 60.0, "FuelUsed": 10.0, "FuelLevel": 15.0})
check(fs.scoop is True and fs.level == 15.0, "Explorer NX at 15 t, scoop fitted")
feed(fs, {"event": "ShipyardSwap", "ShipType": "panthermkii"}, PANTHER)
check(fs.capacity == 128.0 and fs.scoop is False, "Panther: 128 t tank, no scoop")
check(fs.level == 0.0, "the level is unknown after the swap (not the Explorer's 15 t)")
check("fuel ?/128t" in fs.summary() and "no fuel scoop" in fs.summary(), "summary: level not read yet, no scoop")
check(fs.jumps_left is None and fs.warning() is None, "no fuel warning from an unknown level")
fs.level = 128.0                     # Status.json: FuelMain
check(fs.level == 128.0 and "fuel 128/128t" in fs.summary(), "Status.json gives the real level")
feed(fs, dict(PANTHER, UnladenMass=1100.0))
check(fs.level == 128.0, "the same ship's Loadout again (outfitting) keeps the level")
feed(fs, {"event": "LoadGame", "ShipID": 9, "FuelLevel": 101.95})
check(abs(fs.level - 101.95) < 1e-9, "LoadGame: the tank at login")
feed(fs, {"event": "LoadGame", "ShipID": 7, "FuelLevel": 50.0})
check(fs.scoop is None, "LoadGame in another ship: scoop unknown until its Loadout")

print("NS1: the warnings never send a scoopless ship to a star")
fs = ds.FuelState(capacity=128.0, level=60.0, max_jump=44.0, jumps=[(44.0, 14.4)] * 6)
fs.scoop = False
w = fs.warning()
check(w is not None and "KGBFOAM" not in w and "station or carrier" in w, "5 jumps: %s" % w)
fs.level = 25.0
w = fs.warning()
check(w is not None and "scoop now" not in w and "dock now" in w, "2 jumps: %s" % w)
fs.scoop = True
check("KGBFOAM" in (ds.FuelState(capacity=128.0, level=60.0, max_jump=44.0, jumps=[(44.0, 14.4)] * 6).warning()
                    or ""), "with a scoop (or unknown) as before")

print("NS1: the plotted route has no scoop stops without a scoop")
fs = ds.FuelState(capacity=128.0, level=40.0, max_jump=44.0, jumps=[(44.0, 14.4)] * 6)
hops = [("Sys %d" % i, "G", 40.0) for i in range(1, 7)]
with_scoop = ds.scoop_plan(fs, hops, here=("Here", "K"))
check(with_scoop["latest"] and with_scoop["scoop"] is True, "with a scoop: scoop at the latest (as before)")
fs.scoop = False
plan = ds.scoop_plan(fs, hops, here=("Here", "K"))
check(not plan["latest"] and not plan["gaps"] and plan["scoop"] is False and plan["stranded"],
      "without: no scoop stop, the fuel ends on the route")
line = ds.scoop_line(plan)
check(line[1] == "alert" and "scoop star" not in line[0] and "dock to refuel" in line[0], "route line: %s" % line[0])
fs.level = 128.0
ok = ds.scoop_plan(fs, hops[:3], here=("Here", "K"))
check(ok["ok"] and ds.scoop_line(ok)[0].startswith("FUEL OK"), "enough fuel: FUEL OK")

print("NS1: the overlay line and the fuel stop")
near = {"name": "Star A", "dist": 0.0, "star_class": "G"}
lo = fsm.overlay_lines("low", 5, near, None, fsm.IN_SHIP, 99.0, scoop=False)
check(lo and "SCOOP HERE" not in lo[0][0] and "NO SCOOP: DOCK TO REFUEL" in lo[0][0] and len(lo[0][0]) <= 44,
      "low: %s" % (lo and lo[0][0]))
cr = fsm.overlay_lines("critical", 2, near, None, fsm.IN_SHIP, 99.0, scoop=False)
check(cr and "NO SCOOP: DOCK NOW" in cr[0][0] and len(cr[0][0]) <= 44, "critical: %s" % (cr and cr[0][0]))
check("SCOOP HERE" in fsm.overlay_lines("low", 5, near, None, fsm.IN_SHIP, 99.0)[0][0], "unknown scoop: as before")
watch = fsm.FuelWatch()
watch.near = {"name": "Star B", "dist": 12.0, "star_class": "K"}
check(watch.stop(2) is not None, "with a scoop: the fuel stop at 2 jumps")
watch.scoop = False
check(watch.stop(2) is None, "without: no scoop star as a flight target")

print("NS1: the plugin's fuel guard")
ST.fuel = ds.FuelState(capacity=128.0, level=60.0, max_jump=44.0, jumps=[(44.0, 14.4)] * 6)
ST.fuel.scoop = False
ST.cur_pos = (0.0, 0.0, 0.0)
fuelguard.WATCH.near, fuelguard.WATCH.pos = near, ST.cur_pos
check(fuelguard.stop_target() is None, "no flight target to a scoop star")
lines = fuelguard.lines(fsm.IN_SHIP)
check(lines and "NO SCOOP" in lines[0][0], "overlay: %s" % (lines and lines[0][0]))
said = []
orig = fuelguard.panel._set_status
fuelguard.panel._set_status = said.append
try:
    fuelguard.copy_scoop()
finally:
    fuelguard.panel._set_status = orig
check(said and "no fuel scoop" in said[0], "scoop button: %s" % (said and said[0]))

print("NS1: the task flow")
al = systasks.Alerts() if hasattr(systasks, "Alerts") else None
if al is not None:
    al.low_fuel = True
    f = al.facts(5, False)
    check(f["fuel"].get("no_scoop") is True, "alerts know there is no scoop")
    lvl, items = systasks._nn_fuel(f["fuel"])
    check(systasks.msg("fuel_no_scoop") in items and systasks.msg("fuel_scoop_any") not in items,
          "next need: refuel at a station or carrier, no KGBFOAM star")
    check("no_scoop" not in al.facts(5, True)["fuel"], "with a scoop: as before")
else:
    check(False, "systasks.Alerts exists")

print("no scoop: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
