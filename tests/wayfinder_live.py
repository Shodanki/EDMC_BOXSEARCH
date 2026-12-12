# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""WAYFINDER live (NH2, 5.2.0): panel selections without a route start the
region, a plotted route ends it; a selection is rated by id64 from EDD (or
"~" from its boxel); after a jump the next pick is named; the overlay
briefing shows both; the work runs in worker threads. Fixture: the
geometry of the 05.12. flight (tests/wayfinder.py)."""
import importlib.util
import os
import sys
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
from SHBOXSEARCH import overlay, procgen, wayfindermode as wm, wayfinderlive as wl  # noqa: E402
from SHBOXSEARCH.state import ST  # noqa: E402

_spec = importlib.util.spec_from_file_location("wf_fixture", os.path.join(HERE, "tests", "wayfinder.py"))
fx = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fx)

FAILS = 0


def check(ok, what):
    global FAILS
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    if not ok:
        FAILS += 1


class FakeEDD:
    def __init__(self, rows):
        self.rows = rows

    def lookup_id64(self, ids):
        return [dict(r, id64=r["id64"]) for r in self.rows if r.get("id64") in ids]

    def fetch_stars(self, center, radius):
        return [r for r in self.rows]


def fixture():
    rows = fx.systems()
    for i, r in enumerate(rows):
        r["id64"] = 1000 + i
    goal = rows[-1]
    return rows, {"name": goal["name"], "x": goal["x"], "y": goal["y"], "z": goal["z"], "star_class": "N"}


def switch(on, kind="region", **goal):
    """WF3: the FIS's switch as the plugin holds it after check_file."""
    wm.MODE.__init__()
    if on:
        g = {"kind": kind, "name": goal.get("name"), "id64": goal.get("id64"), "pos": goal.get("pos")}
        wm.MODE.state = {"active": True, "goal": g, "ts": 1000.0}


def region():
    print("the region: panel selections without a route (WF3: only a hint)")
    wl.WAY.__init__()
    switch(False)
    wl.note_event("FSDTarget", {"SystemAddress": 11})
    check(not wl.WAY.blocked and not wl.WAY.active, "one selection: nothing")
    wl.note_event("FSDTarget", {"SystemAddress": 12})
    check(wl.WAY.blocked, "two in a row: the galaxy map seems blocked")
    check(not wl.WAY.active and wl.lines("x") == {}, "picks alone never switch WAYFINDER on - no lines")
    switch(True)
    check(wl.WAY.active, "the FIS's switch turns it on")
    wl.note_event("NavRoute", {"Route": [{}]})
    check(wl.WAY.blocked, "a route of one entry changes nothing")
    wl.note_event("NavRoute", {"Route": [{}, {}, {}]})
    check(not wl.WAY.blocked, "a plotted route ends the blocked region")
    switch(False)


def trade_loop():
    """W1 (live flight 11.12.): a plotted one-jump route, then the game repeats
    FSDTarget for the same system - no "galaxy map blocked here?"."""
    print("W1: targets on a route and repeated targets are no panel selections")
    wl.WAY.__init__()
    switch(False)
    hip = {"Name": "HIP 63880", "SystemAddress": 84120965866, "StarClass": "G", "RemainingJumpsInRoute": 1}
    wl.note_event("NavRoute", {})                  # the journal's NavRoute has no Route
    wl.note_event("FSDTarget", dict(hip))
    wl.note_event("FSDTarget", dict(hip))           # 12 minutes later, same system
    check(not wl.WAY.blocked and wl.WAY.unrouted == 0, "route targets never count")
    pick = {"Name": "Col 132 Sector KX-V b5-0", "SystemAddress": 5088596861969}
    wl.note_event("FSDTarget", dict(pick))
    wl.note_event("FSDTarget", dict(pick))
    wl.note_event("FSDTarget", dict(pick))
    check(not wl.WAY.blocked and wl.WAY.unrouted == 1, "the same panel pick three times counts once")
    wl.note_event("FSDTarget", {"Name": "Col 132 Sector KX-V b5-1", "SystemAddress": 5088596861970})
    check(wl.WAY.blocked, "two different panel picks: blocked")
    wl.note_event("FSDTarget", dict(hip))
    check(not wl.WAY.blocked, "a target on a plotted route ends the blocked region")


def rating(rows, ns):
    print("a selection rated by id64")
    wl.WAY.__init__()
    wl.WAY.unrouted = 2
    switch(True)
    ST.cur_pos = fx.START
    edd = FakeEDD(rows)
    with mock.patch.object(wl.eddcheck, "_edd", return_value=edd), \
            mock.patch.object(wl.eddstars, "nearest_jet", return_value=ns):
        w1 = rows[0]
        line = wl.rate_target({"Name": w1["name"], "SystemAddress": w1["id64"], "StarClass": "M"})
        check(line == "Demo W1 14.3 ly | 7.3 ly closer (21.7 to go) | class M, scoopable -> Demo Goal", line)
        unknown = procgen.id64_of_slot(3, (160, 69, 100), 4)
        line = wl.rate_target({"Name": "Demo Unknown", "SystemAddress": unknown, "StarClass": "K"})
        check(line and line.startswith("Demo Unknown ~"), "unknown to EDD: boxel centre, '~' (%s)" % line)
        nxt = wl.plan_next(45.0)
        check(nxt == "select in NAV panel Demo W1 (14.3 ly), 3 hops to Demo Goal", nxt)
    with mock.patch.object(wl.eddcheck, "_edd", return_value=None), \
            mock.patch.object(wl.eddstars, "nearest_jet", return_value=None):
        wl.WAY.goal = None
        check(wl.plan_next(45.0) is None, "without EDD: no plan")


def far_goal(rows):
    print("a far goal: EDD is read in a short piece (audit addendum 05.12.)")
    wl.WAY.__init__()
    switch(True)
    ST.cur_pos = fx.START
    asked = []

    class Spy(FakeEDD):
        def fetch_stars(self, center, radius):
            asked.append(radius)
            return []
    far = tuple(a + b for a, b in zip(fx.START, (2000.0, 0.0, 0.0)))
    with mock.patch.object(wl.eddcheck, "_edd", return_value=Spy([])), \
            mock.patch.object(wl.wayfindermode, "goal_pos", return_value=far):
        wl.plan_next(45.0)
    check(asked and max(asked) <= wl.LEG_LY / 2 + wl.wayfinder.PANEL_LY + 1e-6,
          "2000 ly away: a ball of %s ly at most, not 1020 (%s)" % (wl.LEG_LY / 2 + wl.wayfinder.PANEL_LY, asked))
    line = [{"name": "Line %d" % i, "x": fx.START[0] + 15.0 * i, "y": fx.START[1], "z": fx.START[2]}
            for i in range(1, 12)]
    with mock.patch.object(wl.eddcheck, "_edd", return_value=FakeEDD(line)), \
            mock.patch.object(wl.wayfindermode, "goal_pos", return_value=far):
        nxt = wl.plan_next(45.0)
    check(nxt is not None and nxt.startswith("select in NAV panel Line 1 (15.0 ly), toward ")
          and nxt.endswith("(2000 ly)"), "the pick heads toward the far goal (%s)" % nxt)
    switch(False)


def briefing():
    print("the overlay briefing")
    wl.WAY.__init__()
    switch(True)
    wl.WAY.rating["Demo W1"] = "Demo W1 14.3 ly | 7.3 ly closer (21.7 to go) | class M, scoopable"
    wl.WAY.next = "select in NAV panel Demo W1 (14.3 ly), 3 hops to Demo Goal"
    info = {"kind": "target", "name": "Demo W1", "star_class": "M"}
    info.update(wl.lines("Demo W1"))
    texts = [t for t, _c in overlay.briefing_lines(info)]
    check(any(t.startswith("WAYFINDER Demo W1 14.3 ly") for t in texts), "rating line (%s)" % texts)
    check(any(t.startswith("select in NAV panel Demo W1") for t in texts), "next pick line")
    switch(False)
    check(wl.lines("Demo W1") == {}, "WAYFINDER off: no lines")


def wiring():
    print("hooks and threads")
    src = {n: open(os.path.join(HERE, n), encoding="utf-8").read()
           for n in ("journal.py", "cockpit.py", "wayfinderlive.py")}
    check("wayfinderlive.note_event(ev, entry)" in src["journal.py"]
          and "wayfinderlive.on_target(entry, _wayfinder_brief)" in src["journal.py"]
          and "wayfinderlive.on_jump(" in src["journal.py"], "journal: count, rate on FSDTarget, plan after FSDJump")
    check("info.update(wayfinderlive.lines(name))" in src["cockpit.py"], "cockpit briefing takes the lines")
    w = src["wayfinderlive.py"]
    check(w.count("threading.Thread(") == 2 and w.count("uithread._ui(") == 2,
          "EDD is read in worker threads, Tk only through uithread._ui")
    fg = open(os.path.join(HERE, "fuelguard.py"), encoding="utf-8").read()
    check("min(reach, wayfinder.PANEL_LY) if wayfinderlive.WAY.active else reach" in fg
          and "reach = _reach()" in fg and "refuelguard.refresh(_reach())" in fg,
          "SG2 fuel stop: panel range in the region (scoop star and, final review I3, refuel point)")


def main():
    rows, ns = fixture()
    region()
    trade_loop()
    rating(rows, ns)
    far_goal(rows)
    briefing()
    wiring()
    print("%d failure(s)" % FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
