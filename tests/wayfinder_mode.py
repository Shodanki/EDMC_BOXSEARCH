# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WF3 (5.2.0, user 05.12.2026): the WAYFINDER switch, plugin side.

Off by default; only the FIS (GALAXY) switches it, through
FIS/wayfinder_mode.json, one entry per commander. Picks without a route
never switch it on - at most a one-time hint. It goes off by hand
("Deactivate" in the FIS) or by itself at the goal (arrival in the goal
system; "out of the region": a plotted route of more than one hop), with
the note "Goal reached - Wayfinder off"; the plugin remembers that in its
database, so the old file does not switch it on again. Off: every
WAYFINDER overlay line goes at once.

    python tests/wayfinder_mode.py      (from the plugin folder; no network)
"""
import json
import os
import sys
import tempfile
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
for m in ("config", "theme", "myNotebook", "monitor", "l10n", "companion", "plug",
          "EDMCLogging", "ttkHyperlinkLabel"):
    sys.modules[m] = mock.MagicMock()
try:                                  # CI images may lack Tk; no window is opened
    import tkinter  # noqa: F401
except ImportError:
    for m in ("tkinter", "tkinter.filedialog", "tkinter.ttk"):
        sys.modules[m] = mock.MagicMock()

import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import journal, wayfinderlive as wl, wayfindermode as wm  # noqa: E402
from SHBOXSEARCH.state import ST  # noqa: E402
from SHBOXSEARCH.sysdb import SystemDB  # noqa: E402

FAILS = 0
GOAL = {"kind": "system", "name": "Demo Goal", "id64": 4242, "pos": [1.0, 2.0, 3.0]}


def check(ok, what):
    global FAILS
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        FAILS += 1


def put(path, cmdrs):
    """The FIS's file (as FIS/fis/wayfindmode.write leaves it)."""
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "cmdrs": cmdrs}, fh)
    st = os.stat(path)
    os.utime(path, (st.st_atime, st.st_mtime + 1))      # a new mtime for check_file


def on(goal, ts=1000.0):
    return {"active": True, "goal": goal, "ts": ts, "off_reason": None, "off_ts": None}


def off(goal, reason="manual", ts=1000.0):
    return {"active": False, "goal": goal, "ts": ts, "off_reason": reason, "off_ts": ts + 5}


class FakeOverlay:
    def __init__(self):
        self.cleared = []

    def clear(self, what):
        self.cleared.append(what)


def reading(d):
    print("the file: one entry per commander, off by default")
    path = os.path.join(d, wm.FILE_NAME)
    check(not wm.read(path, "Cmdr A")["active"], "no file: off")
    put(path, {"Cmdr A": on(GOAL), "Cmdr B": off(GOAL)})
    check(wm.read(path, "Cmdr A")["active"] and wm.read(path, "Cmdr A")["goal"]["name"] == "Demo Goal",
          "Cmdr A: on, goal Demo Goal")
    check(not wm.read(path, "Cmdr B")["active"], "Cmdr B: off")
    check(not wm.read(path, "Cmdr C")["active"], "another commander: off")
    put(path, {"Cmdr A": on({"kind": "planet"})})
    check(not wm.read(path, "Cmdr A")["active"], "an unknown goal kind: off")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{broken")
    check(not wm.read(path, "Cmdr A")["active"], "a broken file: off")


def reached():
    print("the goal reached")
    check(wm.reached(GOAL, "FSDJump", {"SystemAddress": 4242, "StarSystem": "x"}), "arrival by id64")
    check(not wm.reached(GOAL, "FSDJump", {"SystemAddress": 1, "StarSystem": "Demo Goal"}),
          "another id64: not there, whatever the name")
    check(wm.reached({"kind": "carrier", "name": "Demo Goal"}, "CarrierJump", {"StarSystem": "demo goal"}),
          "without id64: by name")
    check(not wm.reached(GOAL, "FSDTarget", {"SystemAddress": 4242}), "a pick is no arrival")
    region = {"kind": "region"}
    check(not wm.reached(region, "NavRoute", {"Route": [{}]}), "region: a route of one entry is not out")
    check(wm.reached(region, "NavRoute", {"Route": [{}, {}]}), "region: a plotted route of two hops is out")
    check(not wm.reached(region, "FSDJump", {"SystemAddress": 4242}), "region: a jump alone is not out")


def switching(d):
    print("the plugin follows the FIS's switch; manual off clears every line")
    path = os.path.join(d, "sw_" + wm.FILE_NAME)
    ov = FakeOverlay()
    status = []
    with mock.patch.object(wm, "fis_path", return_value=path), \
            mock.patch.object(journal.panel, "_set_status", side_effect=status.append), \
            mock.patch.object(journal.fuelguard, "request") as req, \
            mock.patch.object(ST, "overlay", ov, create=True), \
            mock.patch.object(ST, "cmdr", "Cmdr A", create=True):
        wm.MODE.__init__()
        wl.WAY.__init__()
        journal._wayfinder_mode()
        check(not wm.active() and not wl.WAY.active, "default: off")
        wl.note_event("FSDTarget", {"SystemAddress": 21})
        wl.note_event("FSDTarget", {"SystemAddress": 22})
        journal._wayfinder_mode()
        check(wl.WAY.blocked and not wm.active(), "picks without a route: blocked, still off")
        check(wm.state_lines(True, 20.0, now=100.0)[0][0] == "galaxy map blocked here? WAYFINDER (experimental): FIS > GALAXY",
              "the hint points to FIS > GALAXY")
        check(wm.state_lines(True, 20.0, now=100.0 + wm.HINT_S + 1) == [], "the hint only once, then gone")
        put(path, {"Cmdr A": on(GOAL), "Cmdr B": off(GOAL)})
        journal._wayfinder_mode()
        check(wm.active() and wl.WAY.active, "the FIS switched it on")
        check(status[-1] == "WAYFINDER (experimental) on - goal Demo Goal" and req.call_count == 1,
              "status line; the fuel stop with the panel range")
        check(wm.goal_pos() == (1.0, 2.0, 3.0), "the goal's position for the rating")
        line = wm.state_lines(True, 20.0, now=200.0)
        check(line and line[0][0] == "WAYFINDER (experimental) on - goal Demo Goal - panel 20 ly", line)
        journal._wayfinder_mode()
        check(req.call_count == 1, "the same file: nothing again")
        wl.WAY.rating["Demo W1"] = "Demo W1 14.3 ly | closer"
        wl.WAY.next = "select in NAV panel Demo W1"
        check(wl.lines("Demo W1") != {}, "while on: the briefing lines")
        put(path, {"Cmdr A": off(GOAL), "Cmdr B": off(GOAL)})
        journal._wayfinder_mode()
        check(not wm.active() and not wl.WAY.active, "Deactivate in the FIS: off")
        check(wl.lines("Demo W1") == {} and not wl.WAY.rating and wl.WAY.next is None,
              "every WAYFINDER line gone at once")
        check(ov.cleared == ["brief"], "the overlay briefing cleared")
        check(status[-1] == "WAYFINDER (experimental) off - off (FIS)" and req.call_count == 2, "the normal range again")
        check(wm.state_lines(False, 20.0, now=300.0) == [], "off, not blocked: no line")
        with mock.patch.object(ST, "cmdr", "Cmdr B", create=True):
            put(path, {"Cmdr A": on(GOAL), "Cmdr B": off(GOAL)})
            journal._wayfinder_mode()
            check(not wm.active(), "another commander's switch does not count")
        journal._wayfinder_mode()
        check(wm.active(), "back to Cmdr A: on")
        wm.MODE.__init__()


def auto_off(d):
    print("auto-off at the goal; the old file does not switch it on again")
    path = os.path.join(d, "ao_" + wm.FILE_NAME)
    ov = FakeOverlay()
    status = []
    with mock.patch.object(wm, "fis_path", return_value=path), \
            mock.patch.object(journal.panel, "_set_status", side_effect=status.append), \
            mock.patch.object(journal.fuelguard, "request"), \
            mock.patch.object(ST, "overlay", ov, create=True), \
            mock.patch.object(ST, "cmdr", "Cmdr A", create=True):
        wm.MODE.__init__()
        put(path, {"Cmdr A": on(GOAL)})
        journal._wayfinder_mode()
        check(wm.active(), "on, goal Demo Goal")
        journal._wayfinder_goal("FSDJump", {"SystemAddress": 77, "StarSystem": "Somewhere"})
        check(wm.active(), "another system: still on")
        wl.WAY.next = "select in NAV panel X"
        journal._wayfinder_goal("FSDJump", {"SystemAddress": 4242, "StarSystem": "Demo Goal"})
        check(not wm.active() and not wl.WAY.active, "arrived in the goal system: off by itself")
        check(wl.WAY.next is None and ov.cleared == ["brief"], "its lines gone at once")
        check(status[-1] == "WAYFINDER (experimental) off - goal reached", status[-1:])
        line = wm.state_lines(False, 20.0)
        check(line and line[0][0] == "Goal reached - Wayfinder off", "the note (dim, no blinking): %s" % line)
        check(json.loads(ST.db.get_meta(wm.META_REACHED))["Cmdr A"] > 1000.0, "remembered in the database")
        wm.MODE.__init__()                  # EDMC restarted, the FIS not yet seen the arrival
        journal._wayfinder_mode()
        check(not wm.active(), "the old file does not switch it on again")
        put(path, {"Cmdr A": on(GOAL, ts=10 ** 10)})
        journal._wayfinder_mode()
        check(wm.active(), "a new switch-on after that: on again")
        wm.MODE.__init__()
        put(path, {"Cmdr A": on({"kind": "region"}, ts=10 ** 10 + 1)})
        journal._wayfinder_mode()
        check(wm.active() and wm.goal_pos() is None, "out of the region: on, no goal position")
        check(wm.state_lines(False, 18.0)[0][0] == "WAYFINDER (experimental) on - goal out of the region - panel 18 ly", "its line")
        journal._wayfinder_goal("NavRoute", {"Route": [{}]})
        check(wm.active(), "a route of one entry: still in the region")
        journal._wayfinder_goal("NavRoute", {"Route": [{}, {}, {}]})
        check(not wm.active(), "a plotted route: out of the region, off by itself")
        wm.MODE.__init__()


def wiring():
    print("hooks")
    src = {n: open(os.path.join(HERE, n), encoding="utf-8").read()
           for n in ("journal.py", "probewin.py", "prefs.py", "panel.py", "wayfinderlive.py")}
    j = src["journal.py"]
    check("_wayfinder_goal(ev, entry)" in j and "_wayfinder_mode()" in j
          and "wayfindermode.state_lines(" in j, "journal: every event, Status.json, the state line")
    check("wayfindermode" not in src["prefs.py"] and "wayfindermode" not in src["panel.py"]
          and "panelsweep.close" not in src["probewin.py"], "no switch in the plugin's panel or settings")
    check("return wayfindermode.active()" in src["wayfinderlive.py"], "WAY.active is the switch")
    m = open(os.path.join(HERE, "wayfindermode.py"), encoding="utf-8").read()
    check(wm.LABEL == "WAYFINDER (experimental)" and "NAV panel" in wm.TIP
          and "wayfindermode.LABEL" in j, "user 05.12.: marked experimental - overlay, panel status")
    check("requests" not in m and "netgate" not in m and "after(" not in m, "no network, no Tk timer")


def main():
    with tempfile.TemporaryDirectory() as d:
        ST.db = SystemDB(os.path.join(d, "t.sqlite"))
        try:
            reading(d)
            reached()
            switching(d)
            auto_off(d)
            wiring()
        finally:
            ST.db.cx.close()
            ST.db = None
    print("%d failure(s)" % FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
