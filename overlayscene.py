# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3: the overlay shows what fits the scene (user 06.12.2026).

Four scenes from Status.json:

* ``flight``      - the ship in space (also: no flags yet, the main menu);
* ``docked``      - in the ship, docked at a carrier or a station;
* ``aboard_foot`` - on foot aboard (hangar, social space, station), and in a
  taxi, a multicrew seat or a fighter - someone else flies, or the ship is
  not yours to steer;
* ``surface``     - landed, in the SRV or the Nomad, on foot on a planet.

The decided matrix (KONZEPT-OVERLAY-SZENARIEN-5.3.md):

=============  ======  ========================  ===========  =======
block          flight  docked                    aboard_foot  surface
=============  ======  ========================  ===========  =======
route/targets  yes     only with an active        -            -
                       sphere (exploring, not
                       trading)
briefing       yes     -                          -            -
TASKS          yes     -                          -            the body tasks
bio            yes     -                          -            yes
compass        yes*    -                          -            yes
mining         yes     -                          -            yes (ground)
state line     all     life support, rebuy       suit         life, fuel, suit, vehicle
notices, info  yes     yes                        yes          yes
=============  ======  ========================  ===========  =======

(*) the compass is only drawn below 25 km over a body anyway; in flight it
is the approach to a bio site, so it stays (builder's call).

Only the overlay steps aside - the FIS shows everything. Undocking brings
the route, a held-back briefing and the TASKS back at once. Nothing here
touches the game; it reads Status.json only.
"""

from __future__ import annotations

from typing import Any, Dict, FrozenSet, Optional

from .state import ST, logger

FLIGHT, DOCKED, ABOARD_FOOT, SURFACE = "flight", "docked", "aboard_foot", "surface"
SCENES = (FLIGHT, DOCKED, ABOARD_FOOT, SURFACE)

# Status.json Flags
F_DOCKED = 1 << 0
F_LANDED = 1 << 1
F_IN_FIGHTER = 1 << 25
F_IN_SRV = 1 << 26          # the Nomad reports as InSRV too (shipstate)
# Status.json Flags2
F2_ON_FOOT = 1 << 0
F2_IN_TAXI = 1 << 1
F2_MULTICREW = 1 << 2
F2_FOOT_STATION = 1 << 3
F2_FOOT_PLANET = 1 << 4
F2_FOOT_HANGAR = 1 << 13
F2_FOOT_SOCIAL = 1 << 14
F2_ABOARD = F2_FOOT_STATION | F2_FOOT_HANGAR | F2_FOOT_SOCIAL

# the overlay's groups a scene leaves out ("targets" also follows the sphere)
_OFF = {
    FLIGHT: frozenset(),
    DOCKED: frozenset({"brief", "tasks", "bio", "nav", "mine"}),
    ABOARD_FOOT: frozenset({"targets", "brief", "tasks", "bio", "nav", "mine"}),
    SURFACE: frozenset({"targets", "brief"}),
}

# the sources of the state line a scene keeps (journal._state_overlay)
STATE_SOURCES = ("life", "fuel", "suit", "ship", "wayfinder", "rebuy")
_STATE = {
    FLIGHT: frozenset(STATE_SOURCES),
    DOCKED: frozenset({"life", "rebuy"}),
    ABOARD_FOOT: frozenset({"suit"}),
    SURFACE: frozenset({"life", "fuel", "suit", "ship"}),
}

BODY_STEPS = ("bodies",)     # the TASKS steps that belong on the surface


def scene_of(flags: Any, flags2: Any, aboard: Optional[bool] = None) -> str:
    """The scene from Status.json's Flags and Flags2. ``aboard`` is
    sysdb.aboard_station(flags2) when known: it also knows a carrier
    docking, where the game may report a planet's latitude and longitude."""
    try:
        f, f2 = int(flags or 0), int(flags2 or 0)
    except (TypeError, ValueError):
        return FLIGHT
    if f2 & (F2_IN_TAXI | F2_MULTICREW) or f & F_IN_FIGHTER:
        return ABOARD_FOOT
    if f2 & F2_ON_FOOT:
        on_board = aboard if aboard is not None else bool(f2 & F2_ABOARD)
        return ABOARD_FOOT if on_board or f2 & F2_ABOARD else SURFACE
    if f & F_DOCKED:
        return DOCKED
    if f & (F_LANDED | F_IN_SRV):
        return SURFACE
    return FLIGHT


def blocked(scene: str, sphere_active: bool) -> FrozenSet[str]:
    """The overlay groups the scene leaves out. Docked, the route stays
    while a sphere is running (not paused): exploring from the carrier."""
    off = _OFF.get(scene, frozenset())
    if scene == DOCKED and not sphere_active:
        off = off | {"targets"}
    return off


def state_allowed(scene: Optional[str] = None) -> FrozenSet[str]:
    """The state line's sources for the scene (default: the current one)."""
    return _STATE.get(scene or SCENE.scene, _STATE[FLIGHT])


def tasks_view(res: Optional[Dict[str, Any]], scene: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The TASKS list as the overlay shows it in the scene: on the surface
    only the body tasks (open emergencies stay, the sphere and the chips
    go); elsewhere unchanged."""
    if (scene or SCENE.scene) != SURFACE or not isinstance(res, dict):
        return res
    steps = [s for s in res.get("steps") or [] if isinstance(s, dict) and s.get("key") in BODY_STEPS]
    nx = res.get("next") or {}
    return dict(res, steps=steps, plan=None, chips=[],
                next=nx if nx.get("key") in BODY_STEPS else {"key": None, "text": None})


class SceneWatch:
    """The current scene and what was last applied to the overlay."""

    def __init__(self) -> None:
        self.scene = FLIGHT
        self.applied: Optional[tuple] = None     # (scene, blocked groups) last sent

    def feed(self, entry: Dict[str, Any], aboard: Optional[bool] = None) -> bool:
        """A Status.json update; True when the scene changed."""
        if not isinstance(entry, dict) or "Flags" not in entry:
            return False
        new = scene_of(entry.get("Flags"), entry.get("Flags2"), aboard)
        if new == self.scene:
            return False
        logger.info("overlay | scene %s -> %s", self.scene, new)
        self.scene = new
        return True


SCENE = SceneWatch()


def dashboard(entry: Dict[str, Any]) -> None:
    """EDMC's Status.json hook (main thread): follow the scene, then apply."""
    if not isinstance(entry, dict) or "Flags" not in entry:
        return
    aboard = None
    db = getattr(ST, "db", None)
    if db is not None:
        try:
            aboard = bool(db.aboard_station(int(entry.get("Flags2") or 0)))
        except (TypeError, ValueError, AttributeError):
            aboard = None
    SCENE.feed(entry, aboard)
    apply()


def apply() -> bool:
    """Main thread: tell the overlay which groups the scene leaves out - at
    Status.json updates, and when a sphere starts, pauses or stops (panel).
    True when something changed; the TASKS block is then built again."""
    ov = getattr(ST, "overlay", None)
    if ov is None:
        return False
    off = blocked(SCENE.scene, bool(getattr(ST, "active", False)))
    now = (SCENE.scene, off)
    if now == SCENE.applied:
        return False
    SCENE.applied = now
    ov.set_scene(off)
    from . import taskstrip              # here: taskstrip reads tasks_view from this module
    taskstrip.apply()
    return True
