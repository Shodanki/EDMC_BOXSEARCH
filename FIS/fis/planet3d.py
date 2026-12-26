# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.6: PLANET 3D - what the globe of a body needs, beside the 2D close view.

The PLANET answer (model.build_surface) already carries every place known on
the body - with latitude and longitude since 5.6 - and the live position. This
module adds what only the globe needs:

* the body: radius, gravity, class, the colour hints (composition,
  atmosphere), rings from the scan, tidally locked or not;
* a feel for its size: what it orbits (a moon of a planet, a planet of a
  star, a pair around a barycentre), how it ranks among the landable bodies
  in your own database, and the Moon and the Earth to compare;
* the own position as a point in space: the game's altitude is above the
  ground, or - with Status.json flag 29 - above the mean radius. Only the
  second gives the distance from the centre exactly; the first is off by the
  height of the ground below (shown with "~");
* the horizon distance from that altitude.

Nothing is drawn here and nothing guessed: there is no terrain in any game
file, and the rotation phase is not in the data either, so the globe has no
day and night side.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
from typing import Any, Dict, List, Optional

EARTH_R_M = 6371000.0
MOON_R_M = 1737400.0
G0 = 9.80665
FLAG_ALT_MEAN = 1 << 29          # Status.json Flags: altitude from the average radius
TIERS = (20, 40, 60, 80)         # percent of your landable bodies smaller: very small .. very large
MIN_RANK_N = 5                   # fewer landable bodies known: no rank
AUTO_2D_BELOW_M = 5000.0         # 5.6 (user 18.12.): the auto view goes 2D below 5 km ...
AUTO_3D_ABOVE_M = 8000.0         # ... and back to 3D above 8 km; between, it stays

__all__ = ["EARTH_R_M", "MOON_R_M", "FLAG_ALT_MEAN", "TIERS", "AUTO_2D_BELOW_M", "AUTO_3D_ABOVE_M",
           "size_rank", "parent_of", "position", "rings", "look", "missions_at", "globe"]


def _col(row: Any, key: str) -> Any:
    """A column of a body row, None where an older database lacks it."""
    try:
        return row[key] if row is not None and key in row.keys() else None
    except (IndexError, KeyError):
        return None


def size_rank(db: Any, radius: Optional[float]) -> Optional[Dict[str, Any]]:
    """How the body ranks by radius among the landable bodies in your own
    database: n, the percent of them that are smaller, and the tier 0..4
    (very small .. very large). None without a radius or with fewer than
    MIN_RANK_N landable bodies known."""
    if not radius:
        return None
    key = (getattr(db, "path", None), round(float(radius)))
    hit = _RANKS.get(key)
    now = time.monotonic()
    if hit is not None and now - hit[0] < RANK_TTL_S:
        return hit[1]
    out = _size_rank(db, float(radius))
    if len(_RANKS) >= 16:
        _RANKS.clear()
    _RANKS[key] = (now, out)
    return out


# 5.6 review: the rank scans every landable body - kept a while per database and
# radius, since PLANET is rebuilt on almost every Status.json change
RANK_TTL_S = 300.0
_RANKS: Dict[Any, Any] = {}


def _size_rank(db: Any, radius: float) -> Optional[Dict[str, Any]]:
    try:
        r = db.one("SELECT COUNT(*) AS n, SUM(CASE WHEN radius < ? THEN 1 ELSE 0 END) AS smaller "
                   "FROM bodies WHERE landable=1 AND radius IS NOT NULL", (float(radius),))
    except sqlite3.Error:            # an older database without the columns
        return None
    n = int(r["n"] or 0) if r is not None else 0
    if n < MIN_RANK_N:
        return None
    pct = int(round(100.0 * int(r["smaller"] or 0) / n))
    return {"n": n, "pct": pct, "tier": sum(1 for t in TIERS if pct >= t)}


def parent_of(db: Any, id64: int, brow: Any) -> Optional[Dict[str, Any]]:
    """What the body orbits: kind planet (so the body is a moon), star or
    barycentre, with the parent's name and radius where known; None when the
    scan named no parent."""
    pid = _col(brow, "parent_id")
    if pid is None:
        return None
    try:
        p = db.one("SELECT * FROM bodies WHERE sys_id64=? AND body_id=?", (int(id64), int(pid)))
    except sqlite3.Error:
        return None
    kind = (_col(p, "kind") or "").lower()
    if kind not in ("planet", "star", "barycentre"):
        return None
    out: Dict[str, Any] = {"kind": kind, "name": _col(p, "name")}
    if kind != "barycentre" and _col(p, "radius"):
        out["radius_m"] = round(float(p["radius"]))
    if kind == "star" and _col(p, "star_type"):
        out["star_type"] = p["star_type"]
    return out


def position(st: Dict[str, Any], radius: Optional[float]) -> Optional[Dict[str, Any]]:
    """The own position as the globe draws it: latitude, longitude, the
    altitude and what it is measured from (mean radius - exact - or the
    ground below - "~"), the distance from the centre, the horizon. None
    without a position on the body."""
    if st.get("lat") is None or st.get("lon") is None:
        return None
    alt = st.get("alt")
    flags = int(st.get("flags") or 0)
    mean = bool(flags & FLAG_ALT_MEAN)
    out: Dict[str, Any] = {"lat": float(st["lat"]), "lon": float(st["lon"]), "heading": st.get("heading"),
                           "alt_m": None if alt is None else round(float(alt), 1),
                           "alt_from": "mean" if mean else "ground", "exact": mean,
                           "down": bool(flags & 3)}          # docked (bit 0) or landed (bit 1)
    if alt is not None and radius:
        h = float(alt)
        out["centre_m"] = round(float(radius) + h, 1)
        if h > 0:
            out["horizon_m"] = round(math.sqrt(2.0 * float(radius) * h + h * h))
    return out


def rings(brow: Any, db: Any = None, id64: Optional[int] = None) -> List[Dict[str, Any]]:
    """The body's rings from its scan: name (without the body's), class, inner
    and outer radius (m) and (P1, 5.6.0) the hotspots a DSS found in each ring."""
    try:
        lst = json.loads(_col(brow, "rings_json") or "[]")
    except ValueError:
        return []
    spots = _ring_hotspots(db, id64)
    body = str(_col(brow, "name") or "")
    out = []
    for r in lst if isinstance(lst, list) else []:
        if isinstance(r, dict) and r.get("inner") and r.get("outer"):
            full = str(r.get("name") or "")
            short = full[len(body):].strip() if body and full.startswith(body) else full
            out.append({"name": short, "cls": r.get("cls"), "inner_m": float(r["inner"]), "outer_m": float(r["outer"]),
                        "mass_mt": r.get("mass"), "hotspots": spots.get(full.casefold(), [])})
    return out


def _ring_hotspots(db: Any, id64: Optional[int]) -> Dict[str, List[Dict[str, Any]]]:
    """P1: ring name (casefold) -> its hotspots [{material, count}], most first."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    if db is None or id64 is None:
        return out
    try:
        rows = db.hotspots_of(int(id64))
    except Exception:
        return out
    for h in rows:
        name = str(_col(h, "body_name") or "").casefold()
        if name:
            out.setdefault(name, []).append({"material": _col(h, "label") or _col(h, "material"),
                                             "count": int(_col(h, "count") or 1)})
    for lst in out.values():
        lst.sort(key=lambda h: -h["count"])
    return out


def signals(db: Any, id64: Optional[int], brow: Any) -> Optional[Dict[str, Any]]:
    """P2 (5.6.0): the body's signals from its scans (FSS / DSS): biological and
    geological counts, the genera known, and every other kind (mining
    location, Thargoid, Guardian, codex ...) as SYSTEM shows them. None
    without any."""
    body_id = _col(brow, "body_id")
    if db is None or id64 is None or body_id is None:
        return None
    try:
        rows = db.signals_of(int(id64), int(body_id))
    except Exception:
        return None
    from .model import body_signals
    out: Dict[str, Any] = {"bio": None, "geo": None, "genera": [], "other": body_signals(rows)}
    for r in rows:
        k = str(_col(r, "kind") or "")
        if k == "biological":
            out["bio"] = int(_col(r, "count") or 0)
        elif k == "geological":
            out["geo"] = int(_col(r, "count") or 0)
        elif k.startswith("genus:"):
            out["genera"].append(_col(r, "label") or k[6:])
    out["genera"].sort()
    if out["bio"] is None and out["geo"] is None and not out["genera"] and not out["other"]:
        return None
    return out


def look(brow: Any) -> Dict[str, Any]:
    """The colour hints of the surface: class, the main part of its make-up
    (Ice, Rock, Metal), the atmosphere's type (None for none) and whether it
    is tidally locked; `key` is the colour class SYSTEM uses too (model.colour_key),
    `temp_k` the surface temperature for the glow of a hot body (19.12.2026),
    `comp` the shares of the make-up and `pressure_pa` the air's pressure for
    the drawing (22.12.2026)."""
    from .model import colour_key
    comp: Dict[str, Any] = {}
    try:
        comp = json.loads(_col(brow, "composition") or "{}") or {}
    except ValueError:
        pass
    main = max(comp, key=lambda k: comp[k] or 0) if isinstance(comp, dict) and comp else None
    atmo = _col(brow, "atmo_type")
    return {"cls": _col(brow, "planet_class"), "main": main,
            "atmo": None if not atmo or atmo == "None" else atmo,
            "locked": bool(_col(brow, "tidal_lock")),
            "key": colour_key({"kind": _col(brow, "kind"), "planet_class": _col(brow, "planet_class"),
                               "star_type": _col(brow, "star_type")}) if brow is not None else None,
            "temp_k": _col(brow, "temp_k"),
            "comp": {k: round(float(v), 4) for k, v in comp.items() if isinstance(v, (int, float))}
            if isinstance(comp, dict) else {},
            "pressure_pa": _col(brow, "pressure")}


def missions_at(db: Any, labels: List[str], system: Optional[str] = None, fid: Optional[str] = None,
                now: Optional[float] = None) -> Dict[str, str]:
    """The settlements among `labels` that a mission sends you to (plugin
    table missions, 5.6): name -> "open" / "done" / "failed" / "abandoned" /
    "expired"; an open one wins over older finished ones. Only missions to
    this `system` and of the commander `fid` (rows without one count for
    both); an open mission past its expiry counts as "expired" - the game
    writes no end for one that runs out while it is closed. Empty for an
    older plugin database."""
    if not labels:
        return {}
    marks = ",".join("?" * len(labels))
    try:
        rows = db.query("SELECT settlement, state, expiry FROM missions WHERE settlement IN (%s) "
                        "AND (system IS NULL OR ? IS NULL OR system = ?) AND (fid IS NULL OR ? IS NULL OR fid = ?) "
                        "ORDER BY accepted_ts" % marks, tuple(labels) + (system, system, fid, fid))
    except sqlite3.Error:
        return {}
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if now is None else now))
    out: Dict[str, str] = {}
    for r in rows:
        state = r["state"] or "open"
        if state == "open" and r["expiry"] and str(r["expiry"]) < stamp:
            state = "expired"
        if out.get(r["settlement"]) != "open":
            out[r["settlement"]] = state
    return out


def globe(db: Any, id64: int, brow: Any, radius: Optional[float], st: Dict[str, Any],
          is_here: bool) -> Optional[Dict[str, Any]]:
    """Everything the globe adds to the PLANET answer; None without a radius."""
    if not radius:
        return None
    r = float(radius)
    g = _col(brow, "gravity")
    out: Dict[str, Any] = {
        "radius_m": round(r), "circumference_m": round(2.0 * math.pi * r),
        "km_per_deg": round(2.0 * math.pi * r / 360000.0, 2),
        "gravity_g": round(g / G0, 3) if g is not None else None,
        "parent": parent_of(db, id64, brow) if brow is not None else None,
        "rank": size_rank(db, r), "rings": rings(brow, db, id64), "look": look(brow),
        "signals": signals(db, id64, brow),
        "compare": {"moon_m": MOON_R_M, "earth_m": EARTH_R_M,
                    "moon_x": round(r / MOON_R_M, 3), "earth_x": round(r / EARTH_R_M, 3)},
        "auto": {"to_2d_below_m": AUTO_2D_BELOW_M, "to_3d_above_m": AUTO_3D_ABOVE_M},
        "me": position(st, r) if is_here else None}
    return out
