# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WF3 (5.2.0, user 05.12.2026): the WAYFINDER mode switch.

WAYFINDER navigation (picking systems in the cockpit's NAV panel where the
galaxy map selects nothing) is needed only in special cases, so it is off
by default and switched on by the commander - only in the FIS, GALAXY:
choose a goal (a system, the own carrier, or "out of the region") and
"Activate Wayfinder navigation". The FIS writes FIS/wayfinder_mode.json (a
user file, one entry per commander); the plugin reads it at its Status.json
updates. That one switch drives everything: the overlay's WAYFINDER lines,
the NAV panel range for NEXT HOP, the fuel stop and the dead-end check, and
the panel sweep.

It is an EXPERIMENTAL feature (user 05.12.2026), named "WAYFINDER
(experimental)" wherever it shows (LABEL, TIP): it relies on the cockpit's
NAV panel and on regions where the galaxy map is blocked.

It goes off by hand ("Deactivate") or by itself when the goal is reached:
arriving in the goal system, or for "out of the region" a plotted route of
more than one hop (the galaxy map works again). The plugin remembers that
in its database (meta), so an older file does not switch it on again.

Picks without a route (WAYFINDER_LIVE's count) never switch it on - at most
a one-time hint points to the FIS. While off, panel picks are still stored
as existence evidence (WF2) for the learning.

The pure parts (read, reached) are also used by the FIS. Read and display
only: nothing goes to the game.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, Optional

FILE_NAME = "wayfinder_mode.json"
META_REACHED = "wayfinder_reached"       # {commander: ts} - the goal reached, off since
NOTE_S = 600.0                           # "goal reached" stays this long
HINT_S = 60.0                            # the hint once per blocked region, this long
KINDS = ("system", "carrier", "region")
ARRIVALS = ("FSDJump", "CarrierJump", "Location")
LABEL = "WAYFINDER (experimental)"          # user 05.12.: an experimental feature, said wherever it shows
TIP = "experimental - relies on the cockpit NAV panel; galaxy map blocked regions"

__all__ = ["FILE_NAME", "read", "reached", "MODE", "check_file", "on_event", "state_lines",
           "active", "goal_pos"]


def read(path: str, cmdr: Optional[str]) -> Dict[str, Any]:
    """The commander's entry of the mode file: {active, goal, ts, off_reason,
    off_ts}; inactive when the file, the entry or its goal is missing or bad."""
    off: Dict[str, Any] = {"active": False, "goal": None, "ts": 0.0, "off_reason": None, "off_ts": None}
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return off
    e = ((got or {}).get("cmdrs") or {}).get(cmdr or "") if isinstance(got, dict) else None
    if not isinstance(e, dict):
        return off
    goal = e.get("goal") if isinstance(e.get("goal"), dict) else None
    if goal is not None and goal.get("kind") not in KINDS:
        goal = None
    try:
        ts = float(e.get("ts") or 0)
    except (TypeError, ValueError):
        ts = 0.0
    return {"active": bool(e.get("active")) and goal is not None, "goal": goal, "ts": ts,
            "off_reason": e.get("off_reason"), "off_ts": e.get("off_ts")}


def reached(goal: Optional[Dict[str, Any]], ev: str, entry: Dict[str, Any]) -> bool:
    """True when this journal event reaches the goal: an arrival in the goal
    system (by id64, else by name), or for "region" a plotted route of more
    than one hop."""
    if not goal:
        return False
    if goal.get("kind") == "region":
        return ev == "NavRoute" and len(entry.get("Route") or []) > 1
    if ev not in ARRIVALS:
        return False
    gid, sid = goal.get("id64"), entry.get("SystemAddress")
    if gid and sid:
        return int(gid) == int(sid)
    name = str(goal.get("name") or "").lower()
    return bool(name) and name == str(entry.get("StarSystem") or "").lower()


class Mode:
    """The mode as the plugin sees it now."""

    def __init__(self) -> None:
        self.state: Dict[str, Any] = {"active": False, "goal": None, "ts": 0.0}
        self.mtime = 0.0
        self.cmdr: Optional[str] = None
        self.reached_ts = 0.0             # the goal reached at (this commander)
        self.note: Optional[str] = None   # "Goal reached - Wayfinder off"
        self.note_ts = 0.0
        self.hint_ts = 0.0                # the one-time hint shown at (0: not in this region yet)

    @property
    def active(self) -> bool:
        """On: switched on in the FIS and the goal not reached since."""
        return bool(self.state.get("active")) and self.state.get("ts", 0.0) > self.reached_ts


MODE = Mode()


def active() -> bool:
    """WAYFINDER mode on (WF3)."""
    return MODE.active


def goal_pos() -> Optional[tuple]:
    """The goal's position when the mode is on and the goal has one."""
    g = MODE.state.get("goal") if MODE.active else None
    p = (g or {}).get("pos")
    return tuple(float(v) for v in p) if isinstance(p, (list, tuple)) and len(p) == 3 else None


def fis_path() -> str:
    """FIS/wayfinder_mode.json next to this module."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "FIS", FILE_NAME)


def _reached_meta(db: Any, cmdr: Optional[str]) -> float:
    try:
        got = json.loads(db.get_meta(META_REACHED) or "{}")
        return float(got.get(cmdr or "", 0.0))
    except (ValueError, TypeError, AttributeError):
        return 0.0


def check_file(db: Any, cmdr: Optional[str], path: Optional[str] = None, force: bool = False) -> Optional[bool]:
    """Main thread, at Status.json updates (cheap: one stat): read the FIS's
    switch when the file or the commander changed. Returns the new "active"
    when it changed, else None. db: the plugin database (the caller holds
    ST.lock when it reads it), for the goal reached before."""
    path = path or fis_path()
    try:
        mt = os.stat(path).st_mtime
    except OSError:
        mt = 0.0
    if not force and mt == MODE.mtime and cmdr == MODE.cmdr:
        return None
    was = MODE.active
    MODE.mtime, MODE.cmdr = mt, cmdr
    MODE.state = read(path, cmdr)
    MODE.reached_ts = _reached_meta(db, cmdr) if db is not None else 0.0
    if MODE.active:
        MODE.note = None
    return MODE.active if MODE.active != was else None


def on_event(ev: str, entry: Dict[str, Any], db: Any, now: Optional[float] = None) -> bool:
    """Main thread, every journal event: the goal reached switches the mode
    off (remembered in db meta - the caller holds ST.lock). True when it did."""
    if not MODE.active or not reached(MODE.state.get("goal"), ev, entry):
        return False
    now = time.time() if now is None else now
    MODE.reached_ts = max(now, MODE.state.get("ts", 0.0) + 1e-3)
    MODE.note, MODE.note_ts = "Goal reached - Wayfinder off", now
    if db is not None:
        try:
            got = json.loads(db.get_meta(META_REACHED) or "{}")
            if not isinstance(got, dict):
                got = {}
        except ValueError:
            got = {}
        got[MODE.cmdr or ""] = MODE.reached_ts
        db.set_meta(META_REACHED, json.dumps(got))
    return True


def state_lines(blocked: bool, panel_ly: float, now: Optional[float] = None, marked: bool = False) -> list:
    """The overlay's WAYFINDER state line (lowest priority in the state block):
    on - goal and panel range; just off at the goal - the note; off where the
    galaxy map seems blocked - the hint, once per region for HINT_S (a
    plotted route ends the region; marked: here or the target carries an
    own permit mark, WF4). [] otherwise. No blinking."""
    if __package__:
        from .overlay import COL
    else:                                  # pragma: no cover - the FIS never draws it
        from overlay import COL  # type: ignore
    now = time.time() if now is None else now
    if not blocked:
        MODE.hint_ts = 0.0
    if MODE.active:
        g = MODE.state.get("goal") or {}
        goal = "out of the region" if g.get("kind") == "region" else (g.get("name") or "?")
        return [("%s on - goal %s - panel %.0f ly" % (LABEL, goal[:40], panel_ly), COL["warn"])]
    if MODE.note and now - MODE.note_ts <= NOTE_S:
        return [(MODE.note, COL["dim"])]
    if blocked and not MODE.hint_ts:
        MODE.hint_ts = now
    if blocked and now - MODE.hint_ts <= HINT_S:
        return [("permit mark here - %s: FIS > GALAXY" % LABEL if marked
                 else "galaxy map blocked here? %s: FIS > GALAXY" % LABEL, COL["dim"])]
    return []
