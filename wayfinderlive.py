# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WAYFINDER navigation, live (NH2, 5.2.0): the plugin side of wayfinder.py.

Where the galaxy map can select nothing (a wrong permit, Col 132 Sector,
05.12.) systems are selected in the cockpit's NAVIGATION panel. The game
then writes FSDTarget with no NavRoute - and without RemainingJumpsInRoute,
which the game adds to every target on a plotted route. After WATCH_TARGETS
such selections of different systems in a row the galaxy map seems blocked;
a plotted route (NavRoute with more than one hop, or a target on a route)
ends that. The same system selected again (the game repeats FSDTarget, e.g.
after leaving a station) does not count. No region is hard-coded.

WF3 (5.2.0, user 05.12.): that count never switches WAYFINDER on - it only
gives a hint. WAYFINDER works while its mode is on (wayfindermode, switched
in the FIS's GALAXY with a goal). While on:
* every selection (FSDTarget) is rated in a worker thread - its position by
  id64 from EDDiscovery's file, else the centre of its boxel ("~") - and the
  overlay briefing shows "n ly closer / leads away, class, scoopable";
* after every FSDJump the chain to the goal (the mode's goal; for "out of
  the region" the nearest neutron star EDD knows) is planned again: "select in NAV panel <name> (n ly)" in the
  overlay briefing and the panel's status line.

Read and display only - nothing goes to the game.
"""

from __future__ import annotations

import math
import threading
from typing import Any, Dict, Optional

from . import eddcheck
from . import eddstars
from . import wayfinder
from . import wayfindermode
from .state import ST, logger
from . import uithread

WATCH_TARGETS = 2          # panel selections without a route before the region counts
GOAL_R = 150.0             # ly: the nearest neutron star searched this far
LEG_LY = 100.0             # ly: a far goal (WF3): plan toward a point this far along the course
# (EDD is read in a ball of LEG_LY / 2 + PANEL_LY at most)

__all__ = ["WAY", "note_event", "on_target", "on_jump", "lines"]


class Way:
    """What WAYFINDER knows now."""

    def __init__(self) -> None:
        self.unrouted = 0               # FSDTargets since the last plotted route
        self.last_target: Optional[int] = None  # SystemAddress of the last panel selection
        self.goal: Optional[Dict[str, Any]] = None
        self.rating: Dict[str, str] = {}  # target name -> rating line
        self.next: Optional[str] = None   # "select in NAV panel ..." after a jump
        self.lock = threading.Lock()

    @property
    def active(self) -> bool:
        """WAYFINDER mode on (WF3, switched in the FIS)."""
        return wayfindermode.active()

    @property
    def blocked(self) -> bool:
        """WATCH_TARGETS panel selections without a route: the galaxy map
        seems blocked here (only a hint - WF3)."""
        return self.unrouted >= WATCH_TARGETS

    def clear(self) -> None:
        """The mode went off: no rating, no next pick, no goal kept."""
        with self.lock:
            self.rating = {}
        self.next = None
        self.goal = None


WAY = Way()


def note_event(ev: str, entry: Dict[str, Any]) -> None:
    """Main thread, cheap: count panel selections; a plotted route ends the region.

    W1 (5.3.0, live flight 11.12.): a target on a plotted route carries
    RemainingJumpsInRoute and is no panel selection; the same system selected
    again is not a new one - a trade loop showed "galaxy map blocked here?"."""
    if ev == "FSDTarget":
        if entry.get("RemainingJumpsInRoute") is not None:
            WAY.unrouted = 0
            WAY.last_target = None
            return
        addr = entry.get("SystemAddress")
        if addr is None or addr != WAY.last_target:
            WAY.unrouted += 1
        WAY.last_target = addr
    elif ev == "NavRoute" and len(entry.get("Route") or []) > 1:
        WAY.unrouted = 0
        WAY.last_target = None
        WAY.next = None


def _pos_of(id64: Optional[int]) -> tuple:
    """(position, approximate) of a selected system: EDD by id64, else the boxel."""
    edd = eddcheck._edd()
    if edd is not None and id64:
        try:
            rows = edd.lookup_id64([int(id64)]) or []
        except Exception:
            rows = []
        if rows:
            r = rows[0]
            return (r["x"], r["y"], r["z"]), False
    return wayfinder.approx_pos(id64), True


def _goal(here: Any) -> Optional[Dict[str, Any]]:
    """The goal: the mode's goal (WF3), else - "out of the region" - the
    nearest neutron star EDD knows (kept until reached)."""
    gp = wayfindermode.goal_pos()
    if gp is not None:
        return {"name": (wayfindermode.MODE.state.get("goal") or {}).get("name") or "goal", "pos": gp}
    g = WAY.goal
    if g is None or math.dist(tuple(here), g["pos"]) < 0.05:
        ns = eddstars.nearest_jet(here, ("neutron",), GOAL_R)
        WAY.goal = g = ({"name": ns["name"], "pos": (ns["x"], ns["y"], ns["z"])} if ns else None)
    return g


def rate_target(entry: Dict[str, Any]) -> Optional[str]:
    """Worker: the rating line of one panel selection, or None."""
    here = ST.cur_pos
    name, id64 = entry.get("Name"), entry.get("SystemAddress")
    if not here or not name:
        return None
    pos, approx = _pos_of(id64)
    if pos is None:
        return None
    g = _goal(here)
    r = wayfinder.rate(here, pos, g["pos"] if g else None, entry.get("StarClass"), approx=approx)
    text = wayfinder.rate_text(name, r)
    if g:
        text += " -> %s" % g["name"]
    return text


def plan_next(jump_range: Optional[float]) -> Optional[str]:
    """Worker: the next pick by name after a jump, or None."""
    here = ST.cur_pos
    g = _goal(here) if here else None
    edd = eddcheck._edd()
    if not g or edd is None or not hasattr(edd, "fetch_stars"):
        return None
    d = math.dist(tuple(here), g["pos"])
    aim = g["pos"] if d <= LEG_LY else tuple(a + (b - a) * LEG_LY / d for a, b in zip(here, g["pos"]))
    leg = min(d, LEG_LY)
    mid = tuple((a + b) / 2 for a, b in zip(here, aim))
    rows = edd.fetch_stars(mid, leg / 2 + wayfinder.PANEL_LY) or []      # a short piece, however far the goal
    hops = wayfinder.plan(here, aim, rows, wayfinder.hop_limit(jump_range))
    if not hops:
        return None
    h = hops[0]
    if d > LEG_LY:
        return "select in NAV panel %s (%.1f ly), toward %s (%.0f ly)" % (
            h.get("name") or g["name"], h["dist"], g["name"], d)
    return "select in NAV panel %s (%.1f ly), %d hop%s to %s" % (
        h.get("name") or g["name"], h["dist"], len(hops), "" if len(hops) == 1 else "s", g["name"])


def on_target(entry: Dict[str, Any], show: Any) -> None:
    """FSDTarget in the region: rate it in a worker, then show(entry) on Tk's thread."""
    if not WAY.active:
        return

    def work() -> None:
        try:
            line = rate_target(entry)
        except Exception:
            logger.debug("wayfinder rating failed", exc_info=True)
            return
        if line:
            with WAY.lock:
                WAY.rating[entry.get("Name") or ""] = line
            logger.info("wayfinder | %s", line)
            uithread._ui(lambda: show(entry))
    threading.Thread(target=work, daemon=True, name="SHBOX-wayfinder").start()


def on_jump(jump_range: Optional[float], status: Any) -> None:
    """FSDJump in the region: plan the next hop in a worker; status(text) on Tk's thread."""
    if not WAY.active:
        return

    def work() -> None:
        try:
            line = plan_next(jump_range)
        except Exception:
            logger.debug("wayfinder plan failed", exc_info=True)
            return
        WAY.next = line
        if line:
            logger.info("wayfinder | %s", line)
            uithread._ui(lambda: status("WAYFINDER: " + line))
    threading.Thread(target=work, daemon=True, name="SHBOX-wayfinder").start()


def lines(name: Optional[str]) -> Dict[str, str]:
    """For the overlay briefing: the rating of this target and the next pick."""
    out: Dict[str, str] = {}
    if not WAY.active:
        return out
    with WAY.lock:
        r = WAY.rating.get(name or "")
    if r:
        out["wayfinder"] = r
    if WAY.next:
        out["wayfinder_next"] = WAY.next
    return out
