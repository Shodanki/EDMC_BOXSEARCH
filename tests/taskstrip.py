# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3.0 (FL): the task flow in the plugin (taskstrip.py) end to end - journal
events in, the add-on lines of EDMC's panel out. Switched off (the
default) nothing is shown and nothing is computed; switched on, the steps
follow the honk, the scans and the maps; the existing panel lines stay.

    python tests/taskstrip.py      (from the plugin folder)
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import state, taskstrip, uithread  # noqa: E402
from SHBOXSEARCH.sysdb import CMDR_READY, SystemDB  # noqa: E402

sys.stdout.reconfigure(errors="replace")    # the marks on a Windows console
fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


class Var:
    def __init__(self):
        self.v = ""

    def set(self, v):
        self.v = v

    def get(self):
        return self.v


class Label:
    def __init__(self):
        self.shown = False

    def grid(self, **kw):
        self.shown = True

    def grid_remove(self):
        self.shown = False


class SyncThread:
    """The worker runs at once - the test sees its result."""

    def __init__(self, target, daemon=None, name=None, args=()):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


ST = state.ST
ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
ST.db.set_meta(CMDR_READY, "test")
cfg = {}
plugin_pkg.use_settings(cfg)
uithread._run_async = lambda fn, *a, label="": fn(*a)
uithread._ui = lambda fn: fn()
taskstrip.threading.Thread = SyncThread
taskstrip._v_tasks, taskstrip._v_next = Var(), Var()
taskstrip._lbl_tasks, taskstrip._lbl_next = Label(), Label()
STATE = {"FID": "F42"}
T = "2027-01-15T08:%02d:00Z"
built = []
_build = taskstrip.systasks.build
taskstrip.systasks.build = lambda f, now=None: built.append(1) or _build(f, now)


def ev(e, minute=0):
    load.journal_entry("Cmdr", False, "", "", dict(e, timestamp=T % minute), STATE)


def lines():
    return (taskstrip._v_tasks.get() if taskstrip._lbl_tasks.shown else None,
            taskstrip._v_next.get() if taskstrip._lbl_next.shown else None)


print("switched off (the default): nothing shown, nothing computed")
ev({"event": "LoadGame", "Commander": "Cmdr", "FID": "F42"})
ev({"event": "FSDJump", "StarSystem": "Test Sys", "SystemAddress": 99, "StarPos": [1.0, 2.0, 3.0],
    "JumpDist": 12.5, "Population": 0}, 1)
check(lines() == (None, None), "no add-on lines")
check(not built, "no list built while both switches are off")
check(not taskstrip.panel_on() and not taskstrip.overlay_on(), "both switches off by default")

print("switched on")
cfg[state.CFG["flow_panel"]] = True
taskstrip.settings_changed()
check(json.loads(ST.db.get_meta(taskstrip.META_SETTINGS))["panel"] is True,
      "the settings are stored for the FIS (meta %s)" % taskstrip.META_SETTINGS)
t, n = lines()
check(t is not None and t.startswith("Tasks  FSS"), "Tasks line (%s)" % t)
check(n == "Next   Honk: discovery scan", "Next line: the honk (%s)" % n)

ev({"event": "FSSDiscoveryScan", "SystemAddress": 99, "BodyCount": 3, "Progress": 0.2}, 2)
ev({"event": "Scan", "ScanType": "Detailed", "StarSystem": "Test Sys", "SystemAddress": 99, "BodyID": 0,
    "BodyName": "Test Sys", "StarType": "K", "StellarMass": 0.7, "WasDiscovered": True, "DistanceFromArrivalLS": 0}, 3)
ev({"event": "Scan", "ScanType": "Detailed", "StarSystem": "Test Sys", "SystemAddress": 99, "BodyID": 1,
    "BodyName": "Test Sys 1", "PlanetClass": "Earthlike body", "MassEM": 1.0, "WasDiscovered": False,
    "WasMapped": False, "Landable": False, "DistanceFromArrivalLS": 400.0}, 3)
t, n = lines()
check(n == "Next   Finish the FSS: 1 bodies open", "after the honk and two scans: FSS (%s)" % n)
ev({"event": "Scan", "ScanType": "Detailed", "StarSystem": "Test Sys", "SystemAddress": 99, "BodyID": 2,
    "BodyName": "Test Sys 2", "PlanetClass": "Icy body", "MassEM": 0.01, "WasDiscovered": True,
    "WasMapped": False, "Landable": False, "DistanceFromArrivalLS": 900.0}, 4)
ev({"event": "FSSAllBodiesFound", "SystemName": "Test Sys", "SystemAddress": 99, "Count": 3}, 4)
t, n = lines()
check(t.startswith("Tasks  ✓FSS · DSS 0/1"), "FSS done, one planet to map (%s)" % t)
check(n.startswith("Next   DSS: map 1 · valuable · 400 LS"), "the earth-like next (%s)" % n)
ev({"event": "SAAScanComplete", "BodyName": "Test Sys 1", "SystemAddress": 99, "BodyID": 1,
    "ProbesUsed": 5, "EfficiencyTarget": 6}, 5)
t, n = lines()
check("✓DSS" in t, "mapped: DSS done (%s)" % t)
ev({"event": "FSDTarget", "Name": "Next Sys", "SystemAddress": 100, "StarClass": "G", "RemainingJumpsInRoute": 1}, 6)
t, n = lines()
check(n.startswith("Next   System done – jump: Next Sys"), "the selected target is the jump (%s)" % n)

print("docked in a populated system: the bubble line")
ev({"event": "FSDJump", "StarSystem": "Busy Sys", "SystemAddress": 101, "StarPos": [5.0, 2.0, 3.0],
    "JumpDist": 4.0, "Population": 12000}, 7)
t, n = lines()
check(t is None and n == "Next   Free flight – no task here · today: 2 systems, 16 ly",
      "no steps, the session in one quiet line (%s / %s)" % (t, n))

print("switched off again")
cfg[state.CFG["flow_panel"]] = False
taskstrip.settings_changed()
check(lines() == (None, None), "the lines go away")

print("\n%s" % ("ALL OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
