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

from SHBOXSEARCH import deepspace, fuelguard, fuelsafe as fsm, journal, systasks, taskstrip  # noqa: E402
from SHBOXSEARCH.state import ST  # noqa: E402

fails = 0
IN_SHIP = fsm.IN_SHIP


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        fails += 1


# --- the current star class: StartJump (Hyperspace) -> FSDJump, never set by hand
def ev(name, **kw):
    return dict(kw, event=name)


ST.db = None
ST.navroute = []
journal._on_start_jump("StartJump", ev("StartJump", JumpType="Hyperspace", StarSystem="Qux Alpha",
                                       SystemAddress=111, StarClass="K"), "", {})
journal._note_star_class("FSDJump", ev("FSDJump", StarSystem="Qux Alpha", SystemAddress=111))
check(ST.cur_star_class == "K", "StartJump's class lands on the FSDJump with the same address")
journal._on_start_jump("StartJump", ev("StartJump", JumpType="Hyperspace", SystemAddress=222, StarClass="M"), "", {})
journal._note_star_class("FSDJump", ev("FSDJump", StarSystem="Qux Beta", SystemAddress=333))
check(ST.cur_star_class is None, "another address: the class of the other system is never used")
journal._on_start_jump("StartJump", ev("StartJump", JumpType="Supercruise", SystemAddress=444, StarClass="M"),
                       "", {})
journal._note_star_class("FSDJump", ev("FSDJump", StarSystem="Qux Gamma", SystemAddress=444))
check(ST.cur_star_class is None, "a supercruise StartJump is not a jump")
journal._on_start_jump("StartJump", ev("StartJump", JumpType="Hyperspace", SystemAddress=555, StarClass="G"), "", {})
journal._note_star_class("Location", ev("Location", StarSystem="Qux Delta", SystemAddress=555))
check(ST.cur_star_class is None, "a Location does not take a StartJump's class")
journal._note_star_class("CarrierJump", ev("CarrierJump", StarSystem="Qux Delta", SystemAddress=555))
check(ST.cur_star_class is None, "nor does a CarrierJump")
journal._on_start_jump("StartJump", ev("StartJump", JumpType="Hyperspace", SystemAddress=666, StarClass="G"), "", {})
journal._on_load_game("LoadGame", ev("LoadGame", Commander="Other"), "", {})
journal._note_star_class("FSDJump", ev("FSDJump", StarSystem="Qux Eps", SystemAddress=666))
check(ST.cur_star_class is None, "LoadGame drops a pending StartJump")
journal._on_start_jump("StartJump", ev("StartJump", JumpType="Hyperspace", SystemAddress=111, StarClass="K"), "", {})
journal._note_star_class("FSDJump", ev("FSDJump", StarSystem="Qux Alpha", SystemAddress=111))
journal._on_load_game("LoadGame", ev("LoadGame", Commander="Other"), "", {})
check(ST.cur_star_class is None, "LoadGame: a stale class never stays")
# the database fallback: the system's class from NavRoute data, read-only
import tempfile  # noqa: E402
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402
TMP = tempfile.mkdtemp(prefix="shbox-calm-")
ST.db = SystemDB(os.path.join(TMP, "calm.sqlite"))
ST.db.ingest_journal_event({"event": "NavRoute", "Route": [
    {"StarSystem": "Qux Alpha", "SystemAddress": 111, "StarPos": [1, 2, 3], "StarClass": "G"}]})
ST.cur_id64 = 111
journal._note_star_class("Location", ev("Location", StarSystem="Qux Alpha", SystemAddress=111))
check(ST.cur_star_class == "G", "no class in the events: the database knows the system's star")
journal._on_load_game("LoadGame", ev("LoadGame", Commander="Same"), "", {})
check(ST.cur_star_class == "G", "LoadGame: reset, then the database again")
ST.db.cx.close()
ST.db = None
ST.cur_id64 = None

# --- the hops from the plotted route and the current star
ST.cur_system, ST.cur_star_class = "Qux Alpha", "N"
ST.navroute = [("Qux Alpha", "N", None), ("Qux Beta", "H", None), ("Qux Gamma", "K", None)]
check(fuelguard.scoop_hops() == ["N", "H", "K"], "the route's first entry is the current system, counted once")
ST.navroute = [("Qux Zeta", "N", None), ("Qux Gamma", "K", None)]
check(fuelguard.scoop_hops() == ["N"], "a route that does not hold the current system: only here")
ST.cur_star_class = None
ST.navroute = [("Qux Alpha", "G", None), ("Qux Beta", "H", None)]
check(fuelguard.scoop_hops() == ["G", "H"], "the class of the current star from the route entry")
ST.navroute = []
check(fuelguard.scoop_hops() == [None], "nothing known: one unknown")

# --- no cache: every reader computes the answer now (K7)
fs = deepspace.FuelState(capacity=32.0, level=22.0, max_jump=50.0, jumps=[(50.0, 5.0)] * 5)
fs.scoop = True
ST.fuel = fs
ST.cur_system, ST.cur_star_class = "Qux Alpha", "N"
ST.navroute = [("Qux Alpha", "N", None), ("Qux Beta", "K", None), ("Qux Gamma", "H", None)]
check(fs.jumps_left == 4 and fuelguard.scoop_ahead_now() is True, "a K star one hop ahead")
check("scoop star ahead" in fs.warning(fuelguard.scoop_ahead_now()), "warning() with the fresh answer")
check("KGBFOAM" in fs.warning(), "warning() without an answer is the old text")
check(fuelguard.lines(IN_SHIP, 100.0) == [("FUEL LOW ~4 JUMPS - scoop star ahead", fsm.DIM)], "the overlay line")
# jump to a system with no scoop star ahead - lines() is NOT called
ST.cur_system, ST.cur_star_class = "Qux Beta", "H"
ST.navroute = [("Qux Beta", "H", None)] + [("Qux %d" % k, "H", None) for k in range(5)]
check(fuelguard.scoop_ahead_now() is False, "after the jump, without lines(): not ahead")
check("KGBFOAM" in fs.warning(fuelguard.scoop_ahead_now()), "warning() is not calm any more")
check(taskstrip.fuel_calm() is False, "the task flow's calm is not stale")
ST.navroute = []                                         # NavRouteClear
check(fuelguard.scoop_ahead_now() is None and taskstrip.fuel_calm() is False, "route cleared: not calm")
ST.cur_star_class = "K"
check(taskstrip.fuel_calm() is True, "a scoopable star here is enough")
fs.unconfirmed = True                                    # K9b: a ship nothing confirmed yet
check(fuelguard.scoop_ahead_now() is None and taskstrip.fuel_calm() is False, "unconfirmed ship: never calm")
fs.unconfirmed = False
ST.navroute = [("Qux Beta", "H", None)]
ST.cur_star_class = "N"
ST.cur_system = "Qux Beta"

# --- K11: gather() puts the calm answer into the pre-jump fuel facts
ST.cur_system, ST.cur_star_class = "Qux Beta", "N"
ST.navroute = [("Qux Beta", "N", None), ("Qux B2", "K", None), ("Qux B3", "H", None)]
g = taskstrip.gather()
check(g.get("prejump", {}).get("fuel", {}).get("calm") is True, "gather: prejump fuel carries calm (%s)" % g.get("prejump"))
ST.navroute = [("Qux Beta", "N", None)] + [("Qux H%d" % k, "H", None) for k in range(5)]
g = taskstrip.gather()
check(g.get("prejump", {}).get("fuel", {}).get("calm") is False, "gather: not calm without a scoop star (%s)" % g.get("prejump"))
ST.navroute = [("Qux Beta", "H", None)]
ST.cur_star_class = "N"

# --- K9a: calm -> not calm starts the onset flicker like a worsening
fuelguard.WATCH.near = None
ST.navroute = [("Qux Beta", "N", None), ("Qux B2", "K", None), ("Qux B3", "H", None)]
fuelguard.WATCH.level, fuelguard.WATCH._calm = None, False
fuelguard.lines(IN_SHIP, 1000.0)
ST.navroute = [("Qux Beta", "N", None)] + [("Qux %d" % k, "H", None) for k in range(5)]
ln = fuelguard.lines(IN_SHIP, 1050.0)
check(ln and ln[0][1] == fsm.AMBER, "calm ended: the onset starts (second 0 is amber): %s" % ln)
ln = fuelguard.lines(IN_SHIP, 1051.2)
check(ln and ln[0][1] == fsm.DIM, "and alternates like any onset: %s" % ln)

# --- fuelguard.lines
fs.scoop = False
ln = fuelguard.lines(IN_SHIP, 3000.0)
check("scoop star ahead" not in ln[0][0], "no scoop fitted: never calm")
fs.scoop = True

# --- the task flow: the calm warning is a level no display calls up
al = systasks.Alerts()
al.status(1 << 19, 1.0)          # the game's own low-fuel flag
f = al.facts(4, True, calm=True)
check(f["fuel"].get("calm") is True, "the fact carries calm")
lvl, items = systasks._nn_fuel(f["fuel"])
check(systasks.msg("fuel_scoop_ahead") in items and systasks.msg("fuel_scoop_any") not in items,
      "K9c: the list says a scoop star lies ahead, not 'find one'")
check(lvl == "calm" and lvl not in ("warn", "danger"), "NN level when calm: %s" % lvl)
check(systasks.PRIO[lvl] == 0, "PRIO of calm is 0: no display takes it")
res = systasks.build({"alerts": f})
check([x["level"] for x in res["nn"]] == ["calm"], "build keeps the list, level calm")
causes = systasks.page_causes(res, {"alerts": f}, None, True)
check(all(c["level"] == 0 for c in causes["nn"] + causes["fuel"]) and causes["fuel"],
      "no cause above 0, and the tank's own fuel_low does not add one: %s" % causes["fuel"])
check(systasks.Displayer(["tasks", "fuel"]).tick(causes, 1)["page"] == "tasks", "the display stays where it is")
check(not systasks.next_text(res).startswith("⚠"), "K9c: no warning mark on a calm list: %s" % systasks.next_text(res))
check(not systasks.overlay_lines(res)[0][0].startswith("⚠"), "K9c: nor in the overlay block")
# K9d: a calm fuel cause never blocks E2 "the route needs more fuel"
e2 = dict(res, steps=[{"key": "jump", "checks": [{"key": "fuel", "state": "open", "warn": True}]}])
causes2 = systasks.page_causes(e2, {"alerts": f}, None, True)
check([c["level"] for c in causes2["fuel"]] == [systasks.PRIO["fuel"]], "K9d: E2 still raises: %s" % causes2["fuel"])
lines = systasks.overlay_lines(res)
check(lines[0][1] == "dim", "the overlay list is dim: %s" % lines[0][1])
f2 = al.facts(4, True)
check(systasks._nn_fuel(f2["fuel"])[0] == "warn" and "calm" not in f2["fuel"], "not calm: warn as before")
f3 = al.facts(2, True, calm=True)
check(systasks._nn_fuel(f3["fuel"])[0] == "warn", "critical (2 jumps) is never calm, even when told")

print("fuel calm: %s" % ("all OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
