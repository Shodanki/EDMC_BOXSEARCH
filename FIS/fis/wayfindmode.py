# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WF3 (5.2.0, user 05.12.2026): the WAYFINDER switch, FIS side.

The only control is in GALAXY: a goal (the focused system, the own carrier,
or "out of the region") and "Activate Wayfinder navigation" / "Deactivate".
The FIS writes FIS/wayfinder_mode.json (a user file: one entry per
commander, the others kept) and the plugin reads it (wayfindermode.py, the
same format). This module:

* the effective state for the live state (live["wayfinder"]): on only while
  switched on and the goal not reached - arriving in the goal system, for
  "out of the region" a plotted route of more than one hop, or the plugin's
  own record of the goal reached (meta wayfinder_reached); reached switches
  it off in the file too, with the reason, so the FIS and the plugin agree;
* blocked(live): picks without a route - only for the hint, never on;
* the write for POST /api/wayfinder (the FIS page only; with LAN the token).

Read and display only towards the game; the plugin database is only read.
"""

from __future__ import annotations

import json
import math
import os
import time
from typing import Any, Dict, Optional

from . import jsonsafe, userfile

FILE_NAME = "wayfinder_mode.json"
KINDS = ("system", "carrier", "region")
NOTE_S = 600.0              # "goal reached" is shown this long
WATCH = 2                   # picks without a route: the galaxy map seems blocked (wayfind.WATCH)
OFFER_PICKS = 1             # BRIEFING offers the switch after this many picks without a route

__all__ = ["FILE_NAME", "state", "write", "goal_from", "blocked", "offer"]


def _valid(got: Any) -> bool:
    return isinstance(got, dict) and isinstance(got.get("cmdrs"), dict)


def _load(path: str) -> Dict[str, Any]:
    """The file for reading: empty when missing, unreadable or broken (never
    before a write - write() reads through userfile, audit 5.6 S-1)."""
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return {"version": 1, "cmdrs": {}}
    if not _valid(got):
        return {"version": 1, "cmdrs": {}}
    return got


def _entry(path: str, cmdr: Optional[str]) -> Dict[str, Any]:
    e = _load(path)["cmdrs"].get(cmdr or "")
    return e if isinstance(e, dict) else {}


def write(path: str, cmdr: Optional[str], active: bool, goal: Optional[Dict[str, Any]] = None,
          reason: Optional[str] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """Switch on (with a goal) or off (with the reason: manual / reached) for
    this commander; the other commanders' entries are kept. Atomic.
    Audit 5.6 S-1: read as a user file - a broken one is set aside as
    ``.bad-<UTC>`` first; one that cannot be read now raises
    `userfile.FileBusy` and nothing is written (the server answers 503)."""
    now = time.time() if now is None else now
    data = userfile.read_json(path, _valid) or {"version": 1, "cmdrs": {}}
    old = data["cmdrs"].get(cmdr or "") or {}
    if active:
        e = {"active": True, "goal": goal, "ts": now, "off_reason": None, "off_ts": None}
    else:
        e = {"active": False, "goal": old.get("goal"), "ts": old.get("ts") or now,
             "off_reason": reason or "manual", "off_ts": now}
    data["cmdrs"][cmdr or ""] = e
    data["version"] = 1
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, path)
    return e


def blocked(live: Optional[Dict[str, Any]]) -> bool:
    """WATCH picks without a plotted route: the galaxy map seems blocked here."""
    return ((live or {}).get("unrouted") or 0) >= WATCH


def offer(live: Optional[Dict[str, Any]], active: bool, marked: bool) -> bool:
    """5.4: BRIEFING offers the one-click switch ("out of the region") while
    WAYFINDER is off and a pick got no route, or the system is marked by hand."""
    return (not active) and (((live or {}).get("unrouted") or 0) >= OFFER_PICKS or bool(marked))


def _reached(goal: Dict[str, Any], ts: float, live: Dict[str, Any], plugin_reached: float) -> bool:
    if plugin_reached > ts:
        return True
    if goal.get("kind") == "region":
        return (live.get("route_ts") or 0) > ts
    cur = live.get("system") or {}
    if goal.get("id64") and cur.get("id64"):
        return int(goal["id64"]) == int(cur["id64"])
    name = str(goal.get("name") or "").lower()
    return bool(name) and name == str(cur.get("name") or "").lower()


def _plugin_reached(db: Any, cmdr: Optional[str]) -> float:
    try:
        if db is None or not db.has_table("meta"):
            return 0.0
        r = db.query("SELECT v FROM meta WHERE k=?", ("wayfinder_reached",))
        return float(json.loads(r[0]["v"]).get(cmdr or "", 0.0)) if r else 0.0
    except (ValueError, TypeError, AttributeError, KeyError):
        return 0.0


def state(path: str, cmdr: Optional[str], live: Dict[str, Any], db: Any = None,
          now: Optional[float] = None) -> Dict[str, Any]:
    """{active, goal, ts, note, blocked}: the effective WAYFINDER state. The
    goal reached switches it off in the file (reason "reached")."""
    now = time.time() if now is None else now
    e = _entry(path, cmdr)
    goal = e.get("goal") if isinstance(e.get("goal"), dict) and e["goal"].get("kind") in KINDS else None
    try:
        ts = float(e.get("ts") or 0)
    except (TypeError, ValueError):
        ts = 0.0
    active = bool(e.get("active")) and goal is not None
    if active and _reached(goal, ts, live or {}, _plugin_reached(db, cmdr)):
        try:
            e = write(path, cmdr, False, reason="reached", now=now)
        except (OSError, userfile.FileBusy):
            e = dict(e, off_reason="reached", off_ts=now)
        active = False
    note = None
    if not active and e.get("off_reason") == "reached" and now - float(e.get("off_ts") or 0) <= NOTE_S:
        note = "reached"
    return {"active": active, "goal": goal, "ts": ts, "note": note, "blocked": blocked(live)}


def _num(v: Any) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def goal_from(body: Any, db: Any = None) -> Dict[str, Any]:
    """The goal of a POST body {kind, name, id64, pos}, checked; {"error"} when bad.
    A system named only gets its id64 and position from the plugin database."""
    if not isinstance(body, dict) or body.get("kind") not in KINDS:
        return {"error": "kind"}
    kind = body["kind"]
    if kind == "region":
        return {"kind": "region", "name": None, "id64": None, "pos": None}
    name = str(body.get("name") or "")[:80] or None
    id64 = jsonsafe.to_id64(body["id64"]) if body.get("id64") is not None else None
    if body.get("id64") is not None and id64 is None and str(body["id64"]).strip().isdigit():
        return {"error": "id64"}            # audit 5.4 S-B6: beyond SQLite's range (was a 500)
    pos = body.get("pos")
    pos = [_num(v) for v in pos] if isinstance(pos, (list, tuple)) and len(pos) == 3 else None
    if pos is not None and None in pos:
        pos = None
    if not name and not id64:
        return {"error": "no system"}
    if db is not None and (pos is None or id64 is None):
        row = (db.system_by_id64(id64) if id64 else None) or (db.system_by_name(name) if name else None)
        if row is not None:
            id64 = id64 or row["id64"]
            name = name or row["name"]
            if pos is None and row["x"] is not None:
                pos = [row["x"], row["y"], row["z"]]
    return {"kind": kind, "name": name, "id64": id64, "pos": pos}
