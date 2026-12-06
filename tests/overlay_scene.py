# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3: the overlay shows what fits the scene (overlayscene.py) - Status.json
in, the overlay's blocks out. One part per column of the decided matrix:

* flight       - everything;
* docked       - the route only while a sphere runs (not paused), the state
                 line only its warnings (life support, rebuy), notices and
                 the situation column; nothing else;
* aboard_foot  - hangar, social space, station, also taxi, multicrew and
                 fighter: the suit line, notices and the column;
* surface      - landed, SRV/Nomad, on foot on a planet: TASKS with the body
                 tasks only, bio, compass, ground mining, the vehicle/suit
                 line; no route, no briefing.

Plus: undocking brings the route, the TASKS and a held-back briefing back at
once; the scene's mute and the surface's own mute lift each other not.

    python tests/overlay_scene.py      (from the plugin folder)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plugin_pkg  # noqa: E402
load = plugin_pkg.import_plugin()
from SHBOXSEARCH import journal, overlay, overlayscene, state, systasks, taskstrip, uithread  # noqa: E402
from SHBOXSEARCH.overlayscene import ABOARD_FOOT, DOCKED, FLIGHT, SURFACE  # noqa: E402
from SHBOXSEARCH.sysdb import CMDR_READY, SystemDB  # noqa: E402

sys.stdout.reconfigure(errors="replace")
fails = 0


def check(ok, what):
    global fails
    print("  [%s] %s" % ("OK" if ok else "FAIL", what))
    fails += 0 if ok else 1


class Client:
    """Records what the overlay sends."""

    def __init__(self):
        self.sent = []

    def send_message(self, mid, text, colour, x, y, ttl=0, size="small"):
        self.sent.append((mid, text))

    def shown(self, group):
        last = {}
        for mid, text in self.sent:
            if mid.startswith("shbox-%s-" % group):
                last[mid] = text
        return [t for t in last.values() if t]


ST = state.ST
ST.db = SystemDB(os.path.join(tempfile.mkdtemp(), "t.sqlite"))
ST.db.set_meta(CMDR_READY, "test")
cfg = {}
plugin_pkg.use_settings(cfg)
uithread._run_async = lambda fn, *a, label="": fn(*a)
uithread._ui = lambda fn: fn()

IN_SHIP, SUPERCRUISE = 1 << 24, 1 << 4
GROUPS = ("brief", "tasks", "bio", "nav", "mine", "state", "info", "notice")
LINE = [("x", "#ffffff")]


def fresh():
    c = Client()
    ov = overlay.CockpitOverlay(client=c)
    ST.overlay = ov
    overlayscene.SCENE.__init__()
    return ov, c


def column(scene, sphere=False):
    """(route shown?, the groups that draw) in the scene."""
    ov, _c = fresh()
    ov.set_scene(overlayscene.blocked(scene, sphere))
    return not ov.mute_targets, {g for g in GROUPS if ov.draw(g, LINE, ttl=5)}


print("the scene from Status.json")
for flags, flags2, aboard, want, what in (
        (0, 0, None, FLIGHT, "no flags (main menu): flight, nothing hidden"),
        (IN_SHIP | SUPERCRUISE, 0, None, FLIGHT, "supercruise"),
        (IN_SHIP | 1, 0, None, DOCKED, "docked in the ship"),
        (IN_SHIP | 1, 0, True, DOCKED, "docked at a carrier (aboard_station) - still in the ship"),
        (0, 1 | 1 << 13, None, ABOARD_FOOT, "on foot in the hangar"),
        (0, 1 | 1 << 14, None, ABOARD_FOOT, "on foot in the social space"),
        (0, 1 | 1 << 3, None, ABOARD_FOOT, "on foot in a station"),
        (0, 1 | 1 << 4, True, ABOARD_FOOT, "on foot on a carrier parked by a planet (the game says OnPlanet)"),
        (0, 1 | 1 << 4, False, SURFACE, "on foot on a planet"),
        (IN_SHIP | 2, 0, None, SURFACE, "landed"),
        (1 << 26, 0, None, SURFACE, "in the SRV / Nomad"),
        (0, 1 << 1, None, ABOARD_FOOT, "taxi: like on foot aboard"),
        (IN_SHIP, 1 << 2, None, ABOARD_FOOT, "multicrew: like on foot aboard"),
        (1 << 25, 0, None, ABOARD_FOOT, "fighter: like on foot aboard"),
        ("x", None, None, FLIGHT, "unreadable flags: flight")):
    check(overlayscene.scene_of(flags, flags2, aboard) == want, what)

print("column flight: everything")
route, drawn = column(FLIGHT)
check(route and drawn == set(GROUPS), "route, briefing, TASKS, bio, compass, mining, state, column, notices")
check(overlayscene.state_allowed(FLIGHT) == frozenset(overlayscene.STATE_SOURCES), "every state line source")

print("column docked: the route only with a running sphere")
route, drawn = column(DOCKED, sphere=False)
check(not route, "no running sphere (trading): no route")
check(drawn == {"state", "info", "notice"}, "only state, column and notices: %s" % sorted(drawn))
route, drawn = column(DOCKED, sphere=True)
check(route and drawn == {"state", "info", "notice"}, "running sphere: the route stays, the rest as without")
check(overlayscene.state_allowed(DOCKED) == {"life", "rebuy"}, "state line: life support and rebuy warnings only")

print("column aboard on foot")
route, drawn = column(ABOARD_FOOT, sphere=True)
check(not route, "no route, even with a running sphere")
check(drawn == {"state", "info", "notice"}, "only state, column and notices: %s" % sorted(drawn))
check(overlayscene.state_allowed(ABOARD_FOOT) == {"suit"}, "state line: the suit")

print("column surface")
route, drawn = column(SURFACE, sphere=True)
check(not route, "no route (as since 4.12)")
check(drawn == {"tasks", "bio", "nav", "mine", "state", "info", "notice"}, "no briefing: %s" % sorted(drawn))
check(overlayscene.state_allowed(SURFACE) == {"life", "fuel", "suit", "ship"}, "state line: vehicle and suit")
res = {"mode": "explore", "system": "Test Sys", "profile": "standard",
       "steps": [systasks._step("fss", "done"), systasks._step("dss", "open", count=(0, 2)),
                 systasks._step("bodies", "open", count=(0, 1))],
       "next": {"key": "dss", "text": systasks.raw("map 2 bodies")}, "nn": [],
       "chips": [{"key": "hull", "text": systasks.raw("Hull 54 %")}],
       "plan": None}
view = overlayscene.tasks_view(res, SURFACE)
check([s["key"] for s in view["steps"]] == ["bodies"] and view["chips"] == [] and not view["next"]["text"],
      "TASKS on the surface: the body tasks only")
check(overlayscene.tasks_view(res, FLIGHT) is res and overlayscene.tasks_view(None, SURFACE) is None,
      "elsewhere unchanged")

print("the hook: Status.json -> scene -> overlay, TASKS rebuilt")
ov, c = fresh()
cfg[state.CFG["flow_overlay"]] = True
taskstrip.RESULT = res
ST.active = False
load.dashboard_entry("Cmdr", False, {"event": "Status", "Flags": IN_SHIP | SUPERCRUISE, "Flags2": 0})
check(any("DSS" in t for t in c.shown("tasks")), "in flight the whole strip: %s" % c.shown("tasks"))
load.dashboard_entry("Cmdr", False, {"event": "Status", "Flags": IN_SHIP | 2, "Flags2": 0})
check(overlayscene.SCENE.scene == SURFACE, "landed: scene surface")
t = " ".join(c.shown("tasks"))
check("Bodies" in t and "DSS" not in t and "Hull" not in t, "landed: the body tasks only: %s" % c.shown("tasks"))
load.dashboard_entry("Cmdr", False, {"event": "Status", "Flags": IN_SHIP | 1, "Flags2": 0})
check(overlayscene.SCENE.scene == DOCKED and not c.shown("tasks"), "docked: TASKS gone")
del cfg[state.CFG["flow_overlay"]]
taskstrip.RESULT = None

print("docked: starting or pausing a sphere moves the route (panel refresh)")
ov, c = fresh()
ov._last_targets = [("NEXT TARGETS", "#fff"), ("Test Sys 1", "#fff")]
overlayscene.SCENE.scene = DOCKED
ST.active = False
check(overlayscene.apply() and ov.mute_targets, "docked, no sphere: route hidden")
ST.active = True
check(overlayscene.apply() and not ov.mute_targets and c.shown("targets"), "sphere started: the route at once")
check(not overlayscene.apply(), "nothing new: nothing sent again")
ST.active = False                    # spherepause.pause() clears ST.active
check(overlayscene.apply() and ov.mute_targets and not c.shown("targets"), "sphere paused: route gone again")

print("undocking: route, TASKS and a held-back briefing come back at once")
ov, c = fresh()
ov._last_targets = [("NEXT TARGETS", "#fff"), ("Test Sys 1", "#fff")]
ov._last_tasks = [("TASKS Test Sys", "#fff")]
ov.set_scene(overlayscene.blocked(DOCKED, False))
ov.show_briefing({"name": "Next Sys"}, seconds=10)
check(not c.shown("brief") and not c.shown("targets") and not c.shown("tasks"), "docked: none of the three")
ov.set_scene(overlayscene.blocked(FLIGHT, False))
check(c.shown("targets") and c.shown("tasks") and c.shown("brief"), "undocked: all three back")

print("the scene's mute and the surface's own mute")
ov, c = fresh()
ov._last_targets = [("NEXT TARGETS", "#fff")]
ov.mute_route(True, "surface")
ov.set_scene(overlayscene.blocked(SURFACE, True))
ov.set_scene(overlayscene.blocked(FLIGHT, True))
check(ov.mute_targets, "the scene lifts only its own reason - still on the ground")
ov.mute_route(False, "surface")
check(not ov.mute_targets and c.shown("targets"), "off the ground: the route back")
ov.mute_route(True, "mining")
ov.set_scene(overlayscene.blocked(DOCKED, False))
ov.set_scene(overlayscene.blocked(FLIGHT, False))
check(ov.mute_targets, "mining keeps its own reason too")

print("the state line per scene (journal._state_overlay)")
ov, c = fresh()
real_fuel, real_suit = journal.fuelguard.lines, journal._SUIT.feed
journal.fuelguard.lines = lambda flags: [("FUEL LOW", "#ff0000")]
journal._SUIT.feed = lambda *a: [("SUIT COLD", "#00ffff")]
try:
    load.dashboard_entry("Cmdr", False, {"event": "Status", "Flags": IN_SHIP | SUPERCRUISE, "Flags2": 0})
    check(c.shown("state") == ["FUEL LOW"], "flight: the fuel warning")
    load.dashboard_entry("Cmdr", False, {"event": "Status", "Flags": IN_SHIP | 1, "Flags2": 0})
    check(not c.shown("state"), "docked: no fuel or suit line")
    load.dashboard_entry("Cmdr", False, {"event": "Status", "Flags": 0, "Flags2": 1 | 1 << 13})
    check(c.shown("state") == ["SUIT COLD"], "on foot in the hangar: the suit")
    load.dashboard_entry("Cmdr", False, {"event": "Status", "Flags": 1 << 26, "Flags2": 0})
    check(c.shown("state") == ["FUEL LOW"], "in the SRV: fuel and vehicle lines")
finally:
    journal.fuelguard.lines, journal._SUIT.feed = real_fuel, real_suit

print("notices and the column in every scene")
for sc in (FLIGHT, DOCKED, ABOARD_FOOT, SURFACE):
    ov, c = fresh()
    ov.set_scene(overlayscene.blocked(sc, False))
    check(ov.show_notice([("SHBOX · hint", "#ffb23e")]) and ov.show_info(LINE), "%s: notice and column" % sc)

print("\n%s" % ("ALL OK" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
