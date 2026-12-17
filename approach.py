# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
approach.py - a glide path to a known settlement (17.12.2026)
=============================================================
When the game's target (Status.json ``Destination``) is a settlement whose
place the plugin already knows - an earlier ``ApproachSettlement`` left a
surface mark with its latitude and longitude - this module works out, from
where the ship is, the way down like an instrument approach:

* distance and course to the settlement and the turn to it;
* the altitude a fixed glide path (SLOPE_DEG) asks for at that distance;
* how far above or below that path the ship is, and the angle it sees now;
* a state: ``on`` the path, ``high``, ``low``, or ``final`` in the last
  FINAL_M metres; farther out than SHOW_M (as soon as the game reports a
  position, up to COARSE_M) ``coarse``: course and distance only, and the
  altitude to meet the path at SHOW_M - coarse first, then fine (17.12.2026).

Read and display only - it gives numbers, it flies nothing. The altitude is
approximate: Status.json measures from the ground below the ship (from the
mean radius high up), and the settlement's own elevation is not known.

The result is plain numbers so the overlay, the FIS PLANET view and later a
3D planet view can draw it each their own way. No EDMC imports.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

if __package__:
    from .surfacenav import bearing_deg, course_text, fmt_dist, relative_deg, surface_distance_m
else:                                      # run on its own / from the FIS
    from surfacenav import bearing_deg, course_text, fmt_dist, relative_deg, surface_distance_m  # type: ignore

__all__ = ["SLOPE_DEG", "SHOW_M", "COARSE_M", "FINAL_M", "find_target", "solve", "lines", "unknown_line"]

Line = Tuple[str, str]

SLOPE_DEG = 6.0           # the glide path; steeper than an airliner's 3, a ship sinks fast
SHOW_M = 200000.0         # the glide path is judged from this distance on
COARSE_M = 5000000.0      # before that only course and distance (COARSE), up to here
FINAL_M = 2000.0          # the last part: the pads are in sight, the path no longer matters
TOL_FRAC = 0.2            # "on the path" within this share of the asked altitude ...
TOL_MIN_M = 100.0         # ... and never closer than this
LINE_MAX = 44             # like the other overlay blocks


def _num(v: Any) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def find_target(marks: Iterable[Any], name: Optional[str]) -> Optional[Dict[str, Any]]:
    """The settlement mark whose label is the target's name (case and
    spaces ignored), the newest with a position; None without one."""
    want = " ".join(str(name or "").split()).casefold()
    if not want:
        return None
    best = None
    for m in marks:
        m = dict(m)
        if m.get("kind") != "settlement" or " ".join(str(m.get("label") or "").split()).casefold() != want:
            continue
        lat, lon = _num(m.get("lat")), _num(m.get("lon"))
        if lat is None or lon is None:
            continue
        if best is None or str(m.get("ts") or "") >= str(best.get("ts") or ""):
            best = {"name": m.get("label"), "lat": lat, "lon": lon, "ts": m.get("ts")}
    return best


def solve(pos: Dict[str, Any], target: Optional[Dict[str, Any]], radius: Any) -> Optional[Dict[str, Any]]:
    """The approach from `pos` (lat, lon, alt, heading, landed, mode as the
    plugin keeps Status.json) to `target` (find_target) on a body of
    `radius` metres. None when there is nothing to show: no target, no
    position, landed or docked, out of the ship, or farther than COARSE_M.
    Between SHOW_M and COARSE_M the state is "coarse" and target_alt_m is
    the altitude where the path begins (at SHOW_M), with no deviation."""
    r = _num(radius)
    lat, lon = _num(pos.get("lat")), _num(pos.get("lon"))
    if not target or not r or r <= 0 or lat is None or lon is None:
        return None
    if pos.get("landed") or pos.get("docked") or (pos.get("mode") or "ship") != "ship":
        return None
    d = surface_distance_m(lat, lon, target["lat"], target["lon"], r)
    if d > COARSE_M:
        return None
    brg = bearing_deg(lat, lon, target["lat"], target["lon"])
    hdg, alt = _num(pos.get("heading")), _num(pos.get("alt"))
    coarse = d > SHOW_M
    want = min(d, SHOW_M) * math.tan(math.radians(SLOPE_DEG))
    dev = None if alt is None or coarse else alt - want
    tol = max(TOL_MIN_M, TOL_FRAC * want)
    if coarse:
        state = "coarse"
    elif d < FINAL_M:
        state = "final"
    elif dev is None:
        state = "unknown"
    else:
        state = "high" if dev > tol else "low" if dev < -tol else "on"
    return {"name": target["name"], "lat": target["lat"], "lon": target["lon"],
            "dist_m": d, "bearing": brg, "turn": None if hdg is None else relative_deg(brg, hdg),
            "slope_deg": SLOPE_DEG, "target_alt_m": want, "alt_m": alt, "dev_m": dev,
            "angle_now_deg": None if alt is None else math.degrees(math.atan2(alt, max(d, 1.0))),
            "state": state}


_SAY = {"on": "ON GLIDE PATH", "high": "HIGH - DESCEND", "low": "LOW - CLIMB",
        "final": "FINAL - PADS AHEAD", "unknown": "ALTITUDE NOT KNOWN"}


def _signed(m: float) -> str:
    return ("+" if m >= 0 else "-") + fmt_dist(abs(m))


def lines(res: Optional[Dict[str, Any]], heading: Any = None,
          colours: Optional[Dict[str, str]] = None) -> List[Line]:
    """Three overlay lines (LINE_MAX wide) for a solve() result:

        APPROACH Demolition Unlimited
        GLIDE 6 DEG  12.4 km brg 284 < 12
        ALT ~4.1 km / 1.3 km  HIGH - DESCEND +2.8 km

    Farther than SHOW_M (coarse) the third line, pale, says where the path
    begins: "PATH FROM 200 km AT ~21.0 km"."""
    if not res:
        return []
    col = colours or {}
    c_head, c_data = col.get("head", "#3EF2E0"), col.get("data", "#7CFF6B")
    c_warn = col.get("warn", "#FFB23E")
    hdg = _num(heading)
    head = ("APPROACH %s" % res["name"])[:LINE_MAX]
    glide = "GLIDE %g DEG" % res["slope_deg"]
    way = ("%-12s %7s %s" % (glide, fmt_dist(res["dist_m"]), course_text(res["bearing"], hdg)))[:LINE_MAX]
    state = res["state"]
    if state == "coarse":
        tail = "PATH FROM %s AT ~%s" % (fmt_dist(SHOW_M), fmt_dist(res["target_alt_m"]))
    elif state == "final" or res["alt_m"] is None:
        tail = _SAY[state]
    else:
        tail = "ALT ~%s / %s  %s" % (fmt_dist(max(res["alt_m"], 0.0)), fmt_dist(res["target_alt_m"]), _SAY[state])
        if state in ("high", "low") and len(tail) + 1 + len(_signed(res["dev_m"])) <= LINE_MAX:
            tail += " " + _signed(res["dev_m"])
    c_dim = col.get("dim", "#8FA3A6")
    colour = c_warn if state in ("high", "low") else c_head if state == "final" else \
        c_dim if state == "coarse" else c_data
    return [(head, c_head), (way, c_data), (tail[:LINE_MAX], colour)]


def unknown_line(name: Optional[str], colours: Optional[Dict[str, str]] = None) -> List[Line]:
    """The target is a settlement on this body whose place is not known yet:
    one pale line - the first ApproachSettlement records it."""
    if not name:
        return []
    dim = (colours or {}).get("dim", "#8FA3A6")
    return [("APPROACH %s - not known yet" % str(name)[:LINE_MAX - 25], dim)]
