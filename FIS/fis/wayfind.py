# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WAYFINDER in the FIS (NH2, 5.2.0): the same as the plugin's overlay line,
for the BRIEFING. Where the galaxy map selects nothing, systems are picked in
the cockpit's NAVIGATION panel; the journal then has FSDTarget with no
plotted route. After WATCH such picks in a row (live.py counts them) the
BRIEFING rates the pick - by id64 from EDDiscovery's file, else the centre of
its boxel ("~") - against the nearest neutron star, and names the next pick.
The maths is the plugin's (wayfinder.py, eddstars.py); EDD is read only.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

WATCH = 2
GOAL_R = 150.0
PANEL_LY = 20.0           # the plugin's wayfinder.PANEL_LY (the FIS also runs without the plugin)
_CACHE: Dict[str, Any] = {"key": None, "out": None}


def in_region(live: Optional[Dict[str, Any]]) -> bool:
    """WAYFINDER is on (WF3: switched on in GALAXY with a goal, live["wayfinder"]).
    Picks without a route alone never switch it on - they only give a hint."""
    return bool(((live or {}).get("wayfinder") or {}).get("active"))


def reach(live: Optional[Dict[str, Any]], rng: float) -> float:
    """A jump reach as far as it can be selected: in the region the NAV
    panel's PANEL_LY at most (NEXT HOP, the fuel stop)."""
    return min(rng, PANEL_LY) if in_region(live) else rng


def build(live: Optional[Dict[str, Any]], edd: Any) -> Dict[str, Any]:
    """{active, rating, next, goal} for the BRIEFING; active False outside
    the region. rating: wayfinder.rate() with name and panel, worded by the
    JS in the FIS language. edd: jumpplan.EddStars or None."""
    live = live or {}
    if not in_region(live):
        return {"active": False}
    here = (live.get("system") or {}).get("pos")
    tgt = live.get("target") or {}
    src = getattr(edd, "source", None)
    out: Dict[str, Any] = {"active": True, "rating": None, "next": None, "goal": None}
    if not here or src is None:
        return out
    key = repr((tuple(here), tgt.get("id64"), tgt.get("name")))
    if _CACHE["key"] == key:
        return _CACHE["out"]
    out.update(_compute(tuple(here), tgt, src))
    _CACHE.update(key=key, out=out)
    return out


def _compute(here: Tuple[float, float, float], tgt: Dict[str, Any], src: Any) -> Dict[str, Any]:
    import eddstars  # type: ignore   # the plugin's modules (FIS sets sys.path)
    import wayfinder  # type: ignore

    def read(p, r):
        rows = src.fetch_stars(p, r)
        return None if rows is None else eddstars.with_class(rows)
    ns = eddstars.nearest_jet(here, ("neutron",), GOAL_R, read=read)
    goal = (ns["x"], ns["y"], ns["z"]) if ns else None
    out: Dict[str, Any] = {"goal": ns["name"] if ns else None}
    if tgt.get("name"):
        pos, approx = _pos_of(src, wayfinder, tgt.get("id64"))
        if pos is not None:
            r = wayfinder.rate(here, pos, goal, tgt.get("star_class"), approx=approx)
            out["rating"] = dict(r, name=tgt["name"], panel=wayfinder.PANEL_LY)  # the JS words it (EN/DE)
    if goal:
        d = math.dist(here, goal)
        mid = tuple((a + b) / 2 for a, b in zip(here, goal))
        hops = wayfinder.plan(here, goal, src.fetch_stars(mid, d / 2 + wayfinder.PANEL_LY) or [], wayfinder.PANEL_LY)
        if hops:
            h = hops[0]
            out["next"] = {"name": h.get("name") or ns["name"], "dist": h["dist"], "hops": len(hops)}
    return out


def _pos_of(src: Any, wayfinder: Any, id64: Optional[int]) -> Tuple[Any, bool]:
    if id64:
        try:
            rows = src.lookup_id64([int(id64)]) or []
        except Exception:
            rows = []
        if rows:
            return (rows[0]["x"], rows[0]["y"], rows[0]["z"]), False
    return wayfinder.approx_pos(id64), True
