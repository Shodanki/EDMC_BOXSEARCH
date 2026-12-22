# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
SG1 (5.2.0): the plugin side of the dead-end check (deadend.py holds the
rules). When a jump target is selected, the overlay's briefing gets a
"ONE-WAY?" line right under its head if the jump is beyond the normal range
and no way back is known. Plugin database and journal only - nothing online,
nothing sent to the game.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Optional

from .state import ST, logger
from . import deadend

RAW = deadend.RawStock()        # jumponium on board, fed every journal event
REMAINING: Optional[int] = None  # FSDTarget's RemainingJumpsInRoute

__all__ = ["RAW", "verdict", "brief"]


def _carrier_ly(pos) -> Optional[float]:
    """Distance from the target to the own carrier, None when unknown."""
    c = ST.carrier or {}
    if not c.get("coords") or not pos:
        return None
    return math.dist(tuple(pos), tuple(c["coords"]))


def verdict(row: Any, star_class: Optional[str]) -> Optional[Dict[str, Any]]:
    """deadend.assess for a target row with a position, from where we are."""
    if row is None or row["x"] is None or not ST.cur_pos or ST.fuel is None:
        return None
    if REMAINING is not None and REMAINING > 1:
        return None                     # a plotted route: the game's own plot within range
    pos = (row["x"], row["y"], row["z"])
    rng = ST.fuel.reach                 # laden: shorter than MaxJumpRange
    dist = math.dist(ST.cur_pos, pos)
    if not rng or dist <= rng + 0.05:
        return deadend.assess(dist, rng, star_class, None, None, RAW.stock(), None)
    with ST.lock:
        near, wide = deadend.neighbours(ST.db.cx, pos, rng, skip=row["name"])
    return deadend.assess(dist, rng, star_class, near, wide, RAW.stock(), _carrier_ly(pos))


def brief(info: Dict[str, Any], row: Any, id64: Optional[int]) -> None:
    """Add the ONE-WAY? line (and the verdict) to a target's briefing."""
    try:
        v = verdict(row, info.get("star_class"))
    except Exception:
        logger.debug("dead-end check failed", exc_info=True)
        return
    if not v:
        return
    info["dead_end"] = v
    line = deadend.overlay_line(v)
    if line:
        info["one_way"] = line
        logger.info("briefing | %s: one-way? %.1f ly at %.1f ly range - %s", info.get("name"),
                    v["dist"], v["range"], "; ".join(v["missing"]))
