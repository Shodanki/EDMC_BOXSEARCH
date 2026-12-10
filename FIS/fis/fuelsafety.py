# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
SG2 (5.2.0): fuel safety in the FIS - jumps left, the nearest scoop star the
fuel still reaches, and at 2 jumps or fewer the fuel stop that NEXT HOP puts
first. The rules are the plugin's (fuelsafe.py); the data is the plugin
database (read only) and the live state - nothing online.

SG3 (Fuel Rats) and SG4 (QRH) ask the same function.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from . import wayfind

__all__ = ["fuel_safety"]


def fuel_safety(db: Any, live: Dict[str, Any]) -> Dict[str, Any]:
    """{level, jumps_left, reach_ly, pct, near, est, stop, why}: level None /
    "low" / "critical"; near the nearest reachable scoop star {name, dist,
    star_class, source}; est the learnt share {p, n, mc} for "~"; stop the
    fuel stop {name, dist, star_class, reason} at 2 jumps or fewer."""
    from .model import _fuel_state, plugin
    fsm = getattr(plugin(), "fuelsafe", None)
    out: Dict[str, Any] = {"level": None, "jumps_left": None, "reach_ly": None, "pct": None,
                           "near": None, "est": None, "stop": None}
    if fsm is None:
        out["why"] = "plugin older than 5.2"
        return out
    fs = _fuel_state(live or {})
    if fs.capacity <= 0:
        out["why"] = "no ship data yet"
        return out
    jl = fs.jumps_left
    out["scoop"] = getattr(fs, "scoop", None)
    reach = wayfind.reach(live, fsm.safe_range(fs))      # WAYFINDER: only the NAV panel's range can be selected
    out.update(level=fsm.level_of(jl), jumps_left=jl, reach_ly=round(reach, 1), pct=round(fs.pct, 1))
    if out["scoop"] is False:
        out["why"] = "no fuel scoop fitted"        # NS1: no scoop star is looked for
        return out
    cur = (live or {}).get("system") or {}
    pos = cur.get("pos")
    if not pos or db is None or not db.exists or not db.has_table("systems"):
        out["why"] = "no position" if not pos else "no database"
        return out
    cx = db.connect()
    try:
        radius = min(fsm.NEAR_R, max(reach, float(fs.max_jump or 0.0)))
        near = fsm.nearest_scoop(fsm.scoop_rows(cx, pos, radius), pos, reach)
        share = fsm.masscode_share((r[0], r[1]) for r in cx.execute(
            "SELECT id64, star_class FROM systems WHERE star_class IS NOT NULL AND star_class != '' "
            "AND id64 IS NOT NULL"))
    finally:
        cx.close()
    mc = (int(cur["id64"]) & 7) if cur.get("id64") else None
    out.update(near=_clean(near), est=fsm.estimate_here(share, mc), stop=fsm.fuel_stop(jl, near))
    return out


def _clean(near: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Only what the browser shows."""
    if not near:
        return None
    return {"name": near["name"], "dist": near["dist"], "star_class": near.get("star_class"),
            "source": near.get("source")}
