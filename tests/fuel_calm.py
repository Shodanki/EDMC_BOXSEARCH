# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4.0 (KOMFORT): the calmer low-fuel warning while a scoop star lies ahead.
The overlay line and the deepspace text are in tests/fuel_safety.py; here the
parts that need the plugin package: the hops fuelguard builds from the plotted
route and the current star, the lines it hands the overlay, and the task flow
(a calm warning must not call up the cockpit displays).

    python tests/fuel_calm.py      (from the plugin folder)
"""
import os
import sys

HERE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE_DIR)
import plugin_pkg  # noqa: E402
plugin_pkg.import_plugin()

from SHBOXSEARCH import deepspace, fuelguard, fuelsafe as fsm, systasks  # noqa: E402
from SHBOXSEARCH.state import ST  # noqa: E402

fails = 0
IN_SHIP = fsm.IN_SHIP


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        fails += 1


# --- the hops from the plotted route and the current star
ST.cur_system, ST.cur_star_class = "Qux Alpha", "N"
ST.navroute = [("Qux Alpha", "N", None), ("Qux Beta", "H", None), ("Qux Gamma", "K", None)]
check(fuelguard.scoop_hops() == ["N", "H", "K"], "the route's first entry is the current system, counted once")
ST.navroute = [("Qux Zeta", "N", None), ("Qux Gamma", "K", None)]
check(fuelguard.scoop_hops() == ["N"], "a route that does not hold the current system: only here")
ST.cur_star_class = None
ST.navroute = [("Qux Alpha", "G", None), ("Qux Beta", "H", None)]
check(fuelguard.scoop_hops() == ["G", "H"], "the current class from the route entry when none was noted")
ST.navroute = []
check(fuelguard.scoop_hops() == [None], "nothing known: one unknown")

# --- fuelguard.lines
fs = deepspace.FuelState(capacity=32.0, level=22.0, max_jump=50.0, jumps=[(50.0, 5.0)] * 5)
fs.scoop = True
ST.fuel = fs
ST.cur_system, ST.cur_star_class = "Qux Alpha", "N"
ST.navroute = [("Qux Alpha", "N", None), ("Qux Beta", "K", None), ("Qux Gamma", "H", None)]
fuelguard.WATCH.near = None
ln = fuelguard.lines(IN_SHIP, 100.0)
check(fs.jumps_left == 4 and ln == [("FUEL LOW ~4 JUMPS - scoop star ahead", fsm.DIM)], "calm line: %s" % ln)
check(fs.scoop_ahead is True and "scoop star ahead" in fs.warning(), "the FuelState knows it too")
ST.navroute = [("Qux Alpha", "N", None), ("Qux Beta", "H", None), ("Qux Gamma", "H", None),
               ("Qux Delta", "H", None), ("Qux Eps", "H", None)]
ln = fuelguard.lines(IN_SHIP, 200.0)
check(ln and ln[0][1] in (fsm.AMBER, fsm.DIM) and "scoop star ahead" not in ln[0][0], "no scoop star ahead: %s" % ln)
check(fs.scoop_ahead is False and "KGBFOAM" in fs.warning(), "and the text is the old one")
fs.scoop = False
ln = fuelguard.lines(IN_SHIP, 300.0)
check("scoop star ahead" not in ln[0][0], "no scoop fitted: never calm")

# --- the task flow: the calm warning is a level no display calls up
al = systasks.Alerts()
al.status(1 << 19, 1.0)          # the game's own low-fuel flag
f = al.facts(4, True, calm=True)
check(f["fuel"].get("calm") is True, "the fact carries calm")
lvl, items = systasks._nn_fuel(f["fuel"])
check(lvl == "calm" and lvl not in ("warn", "danger"), "NN level when calm: %s" % lvl)
check(systasks.PRIO[lvl] == 0, "PRIO of calm is 0: no display takes it")
res = systasks.build({"alerts": f})
check([x["level"] for x in res["nn"]] == ["calm"], "build keeps the list, level calm")
causes = systasks.page_causes(res, {"alerts": f}, None, True)
check(all(c["level"] == 0 for c in causes["nn"] + causes["fuel"]) and causes["fuel"],
      "no cause above 0, and the tank's own fuel_low does not add one: %s" % causes["fuel"])
check(systasks.Displayer(["tasks", "fuel"]).tick(causes, 1)["page"] == "tasks", "the display stays where it is")
lines = systasks.overlay_lines(res)
check(lines[0][1] == "dim", "the overlay list is dim: %s" % lines[0][1])
f2 = al.facts(4, True)
check(systasks._nn_fuel(f2["fuel"])[0] == "warn" and "calm" not in f2["fuel"], "not calm: warn as before")
f3 = al.facts(2, True, calm=True)
check(systasks._nn_fuel(f3["fuel"])[0] == "warn", "critical (2 jumps) is never calm, even when told")

print("fuel calm: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
