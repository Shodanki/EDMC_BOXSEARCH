# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
SG1 (5.2.0): the dead-end check for the FIS's BRIEFING and GALAXY. The rules
are the plugin's (deadend.py); here they get the FIS's data: the jump target
(FSDTarget, NavRoute, Status), the plugin database (read only) for the known
systems around the target, the journal for the jumponium on board
(materials.stock) and for the carriers last seen (carriers.known_carriers),
and the own carrier's position from the plugin database.

Only a single jump counts: a plotted route of several jumps is the game's
own plot within range, so it gets no verdict. Nothing online.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

__all__ = ["build"]


def _target_pos(db: Any, tgt: Dict[str, Any]) -> Optional[List[float]]:
    """The target's position: the event's, else the plugin database's."""
    if tgt.get("pos"):
        return list(tgt["pos"])
    row = None
    if tgt.get("id64"):
        row = db.system_by_id64(tgt["id64"])
    if row is None and tgt.get("name"):
        row = db.system_by_name(tgt["name"])
    if row is None or row["x"] is None:
        return None
    return [row["x"], row["y"], row["z"]]


def _carrier_ly(db: Any, evs: List[Dict[str, Any]], tpos: List[float]) -> Optional[float]:
    """The nearest carrier we know (the own one, then those the journal saw)
    from the target, in ly; None when none has a position."""
    from .carriers import known_carriers
    pts = []
    try:
        r = db.one("SELECT v FROM meta WHERE k='carrier_pos'") if db.has_table("meta") else None
        if r and r[0]:
            pts.append(tuple(float(v) for v in str(r[0]).split(",")))
    except (ValueError, TypeError):
        pass
    for c in known_carriers(evs).values():
        if c.get("pos"):
            pts.append(tuple(c["pos"]))
    return min((math.dist(tpos, p) for p in pts if len(p) == 3), default=None)


def build(db: Any, live: Dict[str, Any], evs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """{target, star_class, boosted, one_way, level, dist, range, need, ok,
    missing, carrier_ly} for the selected jump target, or None."""
    from .materials import stock
    from .model import current_target, plugin
    dm = getattr(plugin(), "deadend", None)
    tgt = current_target(live or {})
    cur = ((live or {}).get("system") or {}).get("pos")
    rng = float(((live or {}).get("ship") or {}).get("max_jump") or 0.0)
    if dm is None or not tgt or not cur or rng <= 0 or db is None or not db.exists:
        return None
    if (tgt.get("remaining_jumps") or 1) > 1:
        return None                       # a plotted route: the game's own plot
    tpos = _target_pos(db, tgt)
    if not tpos:
        return None
    star = tgt.get("star_class")
    if not star:
        row = db.system_by_name(tgt.get("name") or "")
        star = row["star_class"] if row is not None else None
    dist = math.dist(cur, tpos)
    near = wide = None
    carrier = None
    st = stock(evs)
    have = {k: v for k, v in st["have"].items() if k in dm.RAW} if st.get("base_ts") else None
    if dist > rng + 0.05:
        cx = db.connect()
        try:
            near, wide = dm.neighbours(cx, tpos, rng, skip=tgt.get("name"))
        finally:
            cx.close()
        carrier = _carrier_ly(db, evs, tpos)
    v = dm.assess(dist, rng, star, near, wide, have, carrier)
    if v is None:
        return None
    v.update(target=tgt.get("name"), star_class=star,
             carrier_ly=round(carrier, 0) if carrier is not None else None)
    return v
