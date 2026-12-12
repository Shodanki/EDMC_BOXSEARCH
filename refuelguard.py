# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NS3 (5.4.0): the plugin side of fuel without a fuel scoop - the own refuel
points first (refuel.py holds the rules).

Runs in the fuel worker thread (fuelguard.refresh, "SHBOX-fuel") only; it
never touches Tk - fuelguard hands the panel update to uithread._ui. Where a
scoopless ship can refuel, local only, nothing online here:

* the stations and carriers the commander docked at (the plugin database's
  refuel_points, one short query under ST.lock);
* the own fleet carrier, where it is now (ST.carrier), if a Docked there
  listed refuel;
* the known carriers of the FIS favourites file (read only, never written;
  a broken file counts as empty).

Only points with a pad the ship fits, fuel for sale and - for another
commander's carrier - a fresh sighting count (refuel.usable). refresh()
returns the nearest one; fuelguard keeps it in WATCH.refuel, so this module
imports neither fuelguard nor panel.

Read and display only - nothing goes to the game.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

from .state import ST, logger
from . import fuelsafe
from . import refuel

FAV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "FIS", "favourites.json")

# what the last check found: where, the pad needed, the usable points nearest
# first; "online" (NS4) and "plan" (NS5) are filled by later steps
STATE: Dict[str, Any] = {"pos": None, "need": None, "near": [], "online": None, "plan": None}

__all__ = ["FAV_FILE", "STATE", "local_points", "refresh", "best", "fact"]


def _now() -> float:
    """The time the checks are made at (tests set it)."""
    return time.time()


def _favourites() -> dict:
    """The FIS favourites file, read only; {} when missing or broken."""
    try:
        with open(FAV_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _own_callsign() -> Optional[str]:
    c = ST.carrier
    return (c.get("callsign") or None) if isinstance(c, dict) else None


def _own_carrier(cx: Any) -> Optional[dict]:
    """The own carrier as a refuel point at its current position, when a
    Docked there listed refuel (the stored row says so). Called with ST.lock held."""
    c = ST.carrier if isinstance(ST.carrier, dict) else None
    coords = c.get("coords") if c else None
    p = refuel.carrier_row(cx, _own_callsign())
    if p is None or not coords or len(coords) != 3:
        return None
    p.update(x=float(coords[0]), y=float(coords[1]), z=float(coords[2]),
             system=c.get("system") or p.get("system"), id64=c.get("id64") or p.get("id64"))
    return p


def local_points(pos: Any, reach: float) -> List[dict]:
    """Every local refuel point near `pos`: the docked-at ones in the cube of
    `reach` ly (one query under ST.lock), the own carrier where it is now
    (its stored row is not used twice) and the favourites' known carriers."""
    if ST.db is None:
        return []
    own = _own_callsign()
    with ST.lock:
        rows = refuel.local_rows(ST.db.cx, pos, reach)
        mine = _own_carrier(ST.db.cx)
        fid = getattr(ST.db, "fid", None)
    if own:
        rows = [r for r in rows if str(r.get("name") or "").upper() != own.upper()]
    if mine is not None:
        rows.append(mine)
    return rows + refuel.points_from_favourites(_favourites(), fid, _now())


def refresh() -> Optional[dict]:
    """Worker: the nearest usable refuel point the fuel still reaches, from
    the local points; logs one line while the fuel is low. Returns the
    point (with dist) or None."""
    fs, pos = ST.fuel, ST.cur_pos
    if ST.db is None or not pos or fs is None:
        return None
    now = _now()
    need = refuel.pad_for(getattr(fs, "ship_type", None))
    reach = fuelsafe.safe_range(fs)
    near = refuel.nearest(local_points(pos, reach), pos, reach, need, now, own_callsign=_own_callsign())
    STATE.update(pos=pos, need=need, near=near)
    lvl = fuelsafe.level_of(fs.jumps_left)
    if lvl:
        if near:
            logger.info("fuel | %s, %s jumps left, no fuel scoop, refuel at %s", lvl, fs.jumps_left,
                        refuel.point_text(near[0], now))
        else:
            logger.info("fuel | %s, %s jumps left, no fuel scoop, no refuel stop known within %.0f ly (%s pad)",
                        lvl, fs.jumps_left, reach, need)
    return near[0] if near else None


def best() -> Optional[dict]:
    """The nearest usable refuel point of the last check, while the ship is
    still where it was made; else None."""
    near = STATE["near"]
    return near[0] if near and STATE["pos"] == ST.cur_pos else None


def fact() -> Any:
    """For the task flow (systasks.Alerts.facts): the best point here, False
    when the check here found none, None when no check was made here yet."""
    p = best()
    if p:
        return p
    return False if STATE["pos"] is not None and STATE["pos"] == ST.cur_pos else None
