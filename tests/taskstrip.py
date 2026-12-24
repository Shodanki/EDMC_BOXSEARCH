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
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import overlay, state, taskstrip, uithread  # noqa: E402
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


class Client:
    """Records what the overlay sends."""

    def __init__(self):
        self.sent = []

    def send_message(self, mid, text, colour, x, y, ttl=0, size="small"):
        self.sent.append((mid, text, colour, x, y))

    def shown(self, group):
        last = {}
        for mid, text, _c, x, y in self.sent:
            if mid.startswith("shbox-%s-" % group):
                last[mid] = (text, x, y)
        return [v for v in last.values() if v[0]]


ST = state.ST
client = Client()
ST.overlay = overlay.CockpitOverlay(client=client)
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
check("DSS 0/1 ~" in t and t.split("DSS 0/1 ~")[1].split()[0].endswith("M"),
      "E4: what mapping the earth-like adds, in Mcr (%s)" % t)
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

print("mining without a sphere")


class Mine:
    target_name = "Tritium Hotspot"
    capacity = 64
    cargo = {"tritium": 30, "drones": 10}

    def key(self):
        return "tritium"


n = taskstrip.Notes()
n.feed("ProspectedAsteroid", {"Materials": [{"Name": "Tritium", "Proportion": 31.0},
                                            {"Name": "Bauxite", "Proportion": 9.0}]})
m = taskstrip.mining_facts(Mine(), n, carrier=True)
check(m == {"hotspot": "Tritium Hotspot", "at_ring": True, "prospected": 1, "best": "Tritium 31 %",
            "cargo": 40, "limpets": 10, "capacity": 64, "tritium": True}, "hotspot, best rock, hold, tritium for the carrier (%s)" % m)
check(not taskstrip.mining_facts(Mine(), n, carrier=False)["tritium"], "no carrier: no CARRIER step")
r = taskstrip.systasks.build({"mining_recent": True, "mining": m})
check(taskstrip.systasks.next_text(r) == "Fill the hold: 24 t free", taskstrip.systasks.next_text(r))

print("E2: the facts of the checks before the jump")


class Fuel:
    jumps_left, capacity, level, range_left = 2, 32.0, 20.0, 120.0


jf = taskstrip.jump_facts({"name": "Next Sys", "star_class": "L", "remaining": 3}, [0.0, 0.0, 0.0],
                          lambda name: [30.0, 0.0, 0.0], None, [])
route = [("Here", "K", None), ("Next Sys", "L", None), ("Two", "T", None), ("Three", "G", None)]
pj = taskstrip.prejump_facts(jf, Fuel(), taskstrip.route_left(route, "Here", 3), {"coords": (90.0, 0.0, 0.0)})
check(pj["fuel"] == {"jumps_left": 2, "need": 3}, "fuel: 2 full jumps for the 3 of the route (%s)" % pj["fuel"])
check(pj["scoop"] == {"full": False, "target": False, "route": True, "n": 3},
      "an L dwarf as target, a G star on the route")
check(round(pj["carrier"]["after_ly"]) == 60 and round(pj["carrier"]["reach_ly"]) == 90,
      "the carrier 60 ly from the target, 90 ly of reach left after the jump (%s)" % pj["carrier"])
check(taskstrip.prejump_facts({}, Fuel(), route, None) == {}, "no target: no checks")
# 22.12.2026: in "Next Sys" two stops are left - the star passed does not count, "next" is not the one flown
left = taskstrip.route_left(route, "Next Sys")
check([h[0] for h in left] == ["Two", "Three"], "the stops ahead (%s)" % left)
jr = taskstrip.jump_facts(None, [0.0, 0.0, 0.0], lambda name: None, None, left)
check((jr["name"], jr["remaining"]) == ("Two", 2), "no target selected: the next stop of the route (%s)" % jr)


class Stop:
    def __init__(self, bid, work):
        self.work, self.body = work, type("B", (), {"short": str(bid), "name": str(bid), "arrival_ls": 9.0, "body_id": bid})


class Route:
    system, stops = "Here", [Stop(1, "first"), Stop(2, "DSS")]


check([s["done"] for s in taskstrip.stop_facts(Route, {2}, "Here")] == [False, True], "a stop ticked is done")
check([s["done"] for s in taskstrip.stop_facts(Route, set(), "Here", True)] == [True, True],
      "the full tour of a finished system: nothing to do")
r = taskstrip.systasks.build({"jump": jf, "prejump": pj, "fss": {"complete": True}})
check(taskstrip.systasks.strip_text(r).endswith("Jump ✓2/3"), taskstrip.systasks.strip_text(r))

print("E3: the sphere's progress and the minutes per system")
n = taskstrip.Notes()
n.feed("FSDJump", {"StarSystem": "A", "SystemAddress": 1}, now=1000.0)
n.feed("StartJump", {"JumpType": "Supercruise"}, now=1100.0)
n.feed("StartJump", {"JumpType": "Hyperspace"}, now=1600.0)
n.feed("FSDJump", {"StarSystem": "B", "SystemAddress": 2}, now=1650.0)
n.feed("StartJump", {"JumpType": "Hyperspace"}, now=1650.0 + 60 * 300)
check(n.minutes == [10.0], "arrival to the next hyperspace start: 10 min; a 5 h stay is no measure (%s)" % n.minutes)
for _ev in ("ProspectedAsteroid", "Docked"):
    n.feed("FSDJump", {"StarSystem": "C", "SystemAddress": 3}, now=30000.0)
    n.feed(_ev, {}, now=30100.0)
    n.feed("StartJump", {"JumpType": "Hyperspace"}, now=33000.0)
check(n.minutes == [10.0], "a system with mining or a landing on a pad is no measure of the survey (%s)" % n.minutes)
_sphere, _active, _center = ST.db.sphere, ST.active, ST.center
ST.db.sphere = lambda c, r: [{"visited": 1}, {"visited": 1}, {"visited": 0}]
ST.active, ST.center = True, (0.0, 0.0, 0.0)
sf = taskstrip.sphere_facts()
check((sf["active"], sf["done"], sf["total"]) == (True, 2, 3), "2 of 3 known systems visited (%s)" % sf)
ST.db.sphere, ST.active, ST.center = _sphere, _active, _center
check(taskstrip.sphere_facts() == {"active": False, "minutes": list(taskstrip.NOTES.minutes)}, "no sphere: no count")

print("E5: unsold data at stake")
from SHBOXSEARCH import cockpitinfo  # noqa: E402
_un, _car, _pos = cockpitinfo.unsold_now, ST.carrier, ST.cur_pos
cockpitinfo.unsold_now = lambda now=None: {"value": 60_000_000}
ST.carrier, ST.cur_pos = {"coords": (0.0, 0.0, 1200.0)}, (0.0, 0.0, 0.0)
rf = taskstrip.risk_facts(0.0)
check(rf == {"threshold": 50_000_000, "unsold": 60_000_000, "carrier_ly": 1200.0}, "the sum, the carrier, 50 Mcr (%s)" % rf)
cfg[state.CFG["flow_risk_mcr"]] = 100
check(taskstrip.risk_facts(0.0)["threshold"] == 100_000_000, "the threshold from the settings")
del cfg[state.CFG["flow_risk_mcr"]]
check(taskstrip.low_kcr() == 50, "E4: hardly pays below 50 kcr by default")
cfg[state.CFG["flow_low_kcr"]] = 5
check(taskstrip.low_kcr() == 5, "E4: the threshold from the settings")
del cfg[state.CFG["flow_low_kcr"]]
cockpitinfo.unsold_now, ST.carrier, ST.cur_pos = _un, _car, _pos

print("the profile 'custom'")
cfg[state.CFG["flow_profile"]] = "custom"
cfg[state.CFG["flow_honk"]] = True
cfg[state.CFG["flow_dss"]] = "all"
check(taskstrip.profile() == {"name": "custom", "fss": "honk", "dss": ("all",), "bodies": True},
      "custom from the settings (%s)" % (taskstrip.profile(),))
cfg[state.CFG["flow_profile"]] = "nonsense"
check(taskstrip.profile() == "full", "an unknown name: full")
del cfg[state.CFG["flow_profile"]]

print("switched off again")
cfg[state.CFG["flow_panel"]] = False
taskstrip.settings_changed()
check(lines() == (None, None), "the lines go away")
check(client.shown("tasks") == [], "the overlay block was never drawn while its switch is off")

print("the overlay block (its own switch)")
cfg[state.CFG["flow_overlay"]] = True
ev({"event": "FSDJump", "StarSystem": "Test Sys", "SystemAddress": 99, "StarPos": [1.0, 2.0, 3.0],
    "JumpDist": 4.0, "Population": 0}, 8)
got = client.shown("tasks")
check(len(got) == 3 and got[0][0] == "TASKS  Test Sys" and got[-1][0].startswith("▸ "),
      "head, strip, next action (%s)" % [g[0] for g in got])
check(all(len(g[0]) <= 44 for g in got), "every line within 44 characters")
check(lines() == (None, None), "the panel lines stay off - each has its own switch")
info_x = overlay.ANCHORS["top-right"][0]
check(got[0][1] == info_x and got[0][2] > overlay.ANCHORS["top-right"][1] + overlay.MAX_INFO * 16,
      "in the situation column's corner, below the column (%s)" % (got[0][1:],))
ST.overlay.set_focus(6)
client.sent.clear()
ST.overlay.set_focus(0)
check(len(client.shown("tasks")) == 3, "drawn again when the galaxy map closes")
for pos in overlay.POSITIONS:
    o = overlay.CockpitOverlay(client=Client())
    o.position = pos
    for size, lh in overlay.LINE_H.items():
        o.size = size
        tx, ty = o._tasks_origin()
        ix, iy = o._info_origin()
        tasks = (ty, ty + overlay.MAX_TASKS * lh)
        info = (iy, iy + overlay.MAX_INFO * lh)
        own_x = overlay.ANCHORS[pos][0]
        apart = tasks[1] <= info[0] or tasks[0] >= info[1]
        check(tx == ix != own_x and apart and 0 <= tasks[0] and tasks[1] <= 960,
              "%s/%s: beside the route blocks, clear of the situation column %s %s" % (pos, size, tasks, info))

print("E1: an emergency list in front of the normal list")
cfg[state.CFG["flow_panel"]] = True
ev({"event": "HullDamage", "Health": 0.54, "PlayerPilot": True}, 9)
got = client.shown("tasks")
colour = [c for mid, text, c, _x, _y in client.sent if text == got[0][0]][-1]
check(got[0][0] == "⚠ HULL DAMAGED" and colour == overlay.COL["alert"],
      "overlay: the list replaces TASKS, red (%s %s)" % (got[0][0], colour))
check(got[1][0] == "· Hull 54 %", "its first item (%s)" % (got[1][0],))
t, n = lines()
check(n == "Next   ⚠ HULL DAMAGED – Hull 54 %", "panel: the Next line names it (%s)" % n)
check(t is not None and t.startswith("Tasks  ✓FSS"), "the normal list stays, folded into its strip (%s)" % t)
ev({"event": "FSDJump", "StarSystem": "Test Sys", "SystemAddress": 99, "StarPos": [1.0, 2.0, 3.0],
    "JumpDist": 4.0, "Population": 0}, 10)
t, n = lines()
check(t.endswith("Hull 54 %") and not n.startswith("Next   ⚠"), "after the jump: a quiet chip (%s / %s)" % (t, n))
ev({"event": "RepairAll", "Cost": 1000}, 11)
check(not lines()[0].endswith("Hull 54 %"), "repaired: gone")
load.dashboard_entry("Cmdr", False, {"event": "Status", "Flags": (1 << 19) | (1 << 24), "GuiFocus": 0})
check(lines()[1].startswith("Next   ⚠ FUEL LOW"), "Status flag low fuel: FUEL LOW (%s)" % lines()[1])
load.dashboard_entry("Cmdr", False, {"event": "Status", "Flags": 1 << 24, "GuiFocus": 0})
check(not lines()[1].startswith("Next   ⚠"), "flag gone: closed (%s)" % lines()[1])
ev({"event": "HeatWarning"}, 12)
check(lines()[1].startswith("Next   ⚠ HEAT"), "HeatWarning: HEAT (%s)" % lines()[1])
taskstrip.ALERTS.heat_t -= taskstrip.systasks.HEAT_CLOSE_S
load.dashboard_entry("Cmdr", False, {"event": "Status", "Flags": 1 << 24, "GuiFocus": 0})
check(not lines()[1].startswith("Next   ⚠"), "60 s later, at the next Status: closed by itself (%s)" % lines()[1])
cfg[state.CFG["flow_panel"]] = False

cfg[state.CFG["flow_overlay"]] = False
taskstrip.settings_changed()
check(client.shown("tasks") == [], "switched off: the block is blanked")

print("N4 (5.6.0): the sweep advice - stored for the FIS, worked out again only on a change")
import json  # noqa: E402
from SHBOXSEARCH import panelsweep  # noqa: E402
calls = []
_due, _next = panelsweep.sweep_due, panelsweep.next_point
panelsweep.sweep_due = lambda *a: calls.append("due") or 3
panelsweep.next_point = lambda *a: {"name": "Hop", "ly": 12.0, "candidates": 2}
_act, _sys = ST.active, ST.cur_system
ST.active, ST.cur_system = False, "Here"
panelsweep.SWEEP.reset((1.0, 2.0, 3.0), 77)
taskstrip._ADVICE.update(key=None, out={})
check(taskstrip.sweep_advice(panelsweep) == {}, "no sphere: no advice")
ST.active = True
a = taskstrip.sweep_advice(panelsweep)
stored = json.loads(ST.db.get_meta(panelsweep.META_ADVICE) or "{}")
check(a["due"] == 3 and stored.get("system") == "Here" and stored.get("id64") == 77
      and stored.get("next", {}).get("name") == "Hop" and stored.get("covered", 0) is None, "advice stored for the FIS (%s)" % stored)
taskstrip.sweep_advice(panelsweep)
check(calls == ["due"], "unchanged: not worked out again (%s)" % calls)
ST.cur_system = "There"
taskstrip.sweep_advice(panelsweep)
check(calls == ["due", "due"], "another system: worked out again")
panelsweep.sweep_due, panelsweep.next_point = _due, _next
ST.active, ST.cur_system = _act, _sys
taskstrip._ADVICE.update(key=None, out={})

print("\n%s" % ("ALL OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
