# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4.0 PLANET CLOSE: the cockpit display page `surface` - on or near a body
(Status.json has its name and a latitude) the body, the heading and the
nearest open bio mark: the closest earlier sample of a species not analysed
yet, with distance, bearing and whether it is far enough for the next
sample. The map itself is drawn by the display from /api/surface, the same
answer FIS PLANET draws (web/js/surfacedraw.js).
"""

import math
from typing import Any, Dict, List, Optional, Tuple

__all__ = ["page_surface", "lines", "nearest_open"]


def _empty(here: bool = False) -> Dict[str, Any]:
    return {"id": "surface", "level": 0, "here": here, "body": None, "heading": None, "near": None}


def nearest_open(surf: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The nearest earlier sample of an unfinished species (model.build_surface's
    `bio`, its points in metres around you) - None without one or off the body."""
    best: Optional[Tuple[float, Dict[str, Any], float, float]] = None
    if not surf.get("here") or not surf.get("me"):
        return None
    for b in surf.get("bio") or []:
        if b.get("done"):
            continue
        for x, y in b.get("points") or []:
            d = math.hypot(x, y)
            if best is None or d < best[0]:
                best = (d, b, x, y)
    if best is None:
        return None
    d, b, x, y = best
    rng = b.get("range_m")
    return {"species": b.get("species"), "samples": b.get("samples", len(b.get("points") or [])),
            "dist_m": round(d), "bearing": round((math.degrees(math.atan2(x, y)) + 360.0) % 360.0) % 360,
            "range_m": rng, "ok": rng is not None and d >= rng}


def page_surface(app: Any, live: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """PLANET CLOSE: {"id", "level": 0, "here", "body", "heading", "near"}.
    Off a body nothing is read; on one model.build_surface (the PLANET
    answer) once per place and database state."""
    st = (live or {}).get("status") or {}
    if not st.get("body_name") or st.get("lat") is None or st.get("lon") is None:
        return _empty()
    try:
        mt = app.db.mtime()
    except Exception:
        mt = None
    sig = ((live.get("system") or {}).get("id64"), st["body_name"], round(float(st["lat"]), 5),
           round(float(st["lon"]), 5), mt)
    surf = app.cached("display_surface", sig, lambda: app.model.build_surface(app.db, live))
    out = _empty(True)
    out.update(body=surf.get("short") or surf.get("body") or st["body_name"], heading=st.get("heading"),
               near=nearest_open(surf))
    return out


def lines(page: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The page as plain (state, text) lines."""
    if not page.get("here"):
        return [("na", "No body below you.")]
    head = str(page.get("body") or "?")
    if page.get("heading") is not None:
        head += " · heading %d°" % round(float(page["heading"]))
    out = [("active", head)]
    n = page.get("near")
    if not n:
        return out + [("na", "No open bio mark.")]
    why = "far enough" if n.get("ok") else "too close (%s m)" % (n.get("range_m") or "?")
    out.append(("active" if n.get("ok") else "open", "BIO · %s %s/3 · %d m · %d° · %s"
                % (n.get("species") or "?", n.get("samples") or 0, n["dist_m"], n["bearing"], why)))
    return out
