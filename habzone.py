# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Habitable zones of the arrival star (PoC A4).

As soon as the arrival star is scanned - before the FSS - say at which
distances the valuable worlds can orbit it: Earth-like, water and ammonia
worlds, and terraformable planets.

The physics: a body without atmosphere at distance d from a star of radius R
and surface temperature T reaches the black-body temperature

    T_bb = T * sqrt(R / (2 d))      so      d = R / 2 * (T / T_bb)^2

Each world class keeps to a band of black-body temperatures. The bands are
the community's figures (Jackie Silver's Hab-Zone Calculator, Frontier
forums); the developer's own journals agree (PoC check 09.12.2026: water
worlds at 188-240 K, terraformable high metal content bodies at 214-315 K,
all inside their bands). A planet's own distance is its time-averaged orbit
around its star, so for planets of the arrival star the zone reads as
arrival distance in light seconds.

Pure functions; ``journal`` is the plugin's hook (main thread). The SHBOX
FIS can import the pure part.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

LS_M = 299_792_458.0       # metres in a light second

# world class: (hot edge, cold edge) of its black-body temperature in K
BANDS: Dict[str, Tuple[float, float]] = {
    "ELW": (278.0, 227.0),
    "WW": (307.0, 156.0),
    "AW": (193.0, 117.0),
    "TF": (315.0, 223.0),       # terraformable
}

_shown: Optional[int] = None    # id64 of the system already announced


def distance_ls(radius_m: float, temp_k: float, bb_k: float) -> float:
    """Distance in light seconds at which a body reaches the black-body
    temperature bb_k around a star of radius_m and temp_k."""
    return radius_m / 2.0 * (temp_k / bb_k) ** 2 / LS_M


def black_body_k(radius_m: float, temp_k: float, dist_m: float) -> float:
    """Black-body temperature at dist_m from the star (the inverse)."""
    return temp_k * math.sqrt(radius_m / (2.0 * dist_m))


def zones(radius_m: Any, temp_k: Any) -> List[Tuple[str, float, float]]:
    """[(class, inner ls, outer ls)] for a star; [] without usable data
    (a black hole has no surface temperature)."""
    try:
        r, t = float(radius_m), float(temp_k)
    except (TypeError, ValueError):
        return []
    if not (r > 0 and t > 0 and math.isfinite(r) and math.isfinite(t)):
        return []
    return [(k, distance_ls(r, t, hot), distance_ls(r, t, cold)) for k, (hot, cold) in BANDS.items()]


def _fmt(ls: float) -> str:
    """Light seconds, short."""
    if ls >= 10000:
        return "%dk" % round(ls / 1000)
    return "%d" % round(ls)


def zone_text(entry: Dict[str, Any]) -> str:
    """One line for a star's Scan event, or ""."""
    zs = zones(entry.get("Radius"), entry.get("SurfaceTemperature"))
    if not zs:
        return ""
    parts = ["%s %s-%s" % (k, _fmt(a), _fmt(b)) for k, a, b in zs]
    return "Hab zones (ls): " + " · ".join(parts)


def is_arrival_star(entry: Dict[str, Any]) -> bool:
    """A star's Scan at the arrival point."""
    return bool(entry.get("StarType")) and float(entry.get("DistanceFromArrivalLS") or 0.0) < 1.0


def journal(ev: str, entry: Dict[str, Any]) -> None:
    """EDMC journal event (main thread): the arrival star's Scan puts its
    zones in the panel's status and the log, once per system. Never raises."""
    global _shown
    try:
        if ev != "Scan" or not is_arrival_star(entry):
            return
        sys_id = entry.get("SystemAddress")
        if sys_id is not None and sys_id == _shown:
            return
        text = zone_text(entry)
        if not text:
            return
        _shown = sys_id
        from .state import logger
        from . import panel
        logger.info("habzone | %s %s: %s", entry.get("BodyName"), entry.get("StarType"), text)
        panel._set_status(text)
    except Exception:
        from .state import logger
        logger.exception("habzone | %s failed", ev)
