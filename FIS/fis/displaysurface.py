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

import json
import math
from typing import Any, Dict, List, Optional, Tuple

from . import linemsg

__all__ = ["page_surface", "surface_now", "lines", "msg_lines", "nearest_open", "shown_body", "surface_answer"]


def _fid(app: Any) -> Optional[str]:
    """The commander playing (5.6: their missions on the globe), None without one."""
    fn = getattr(app, "fid", None)
    try:
        return fn() if callable(fn) else None
    except Exception:
        return None


def _empty(here: bool = False) -> Dict[str, Any]:
    return {"id": "surface", "level": 0, "here": here, "body": None, "heading": None, "near": None, "sig": None}


def _mtime(app: Any) -> Any:
    try:
        return app.db.mtime()
    except Exception:
        return None


def surface_answer(app: Any, live: Optional[Dict[str, Any]], id64: Optional[int] = None,
                   body: Optional[str] = None) -> Dict[str, Any]:
    """/api/surface (model.build_surface with the archive), once per state:
    the body asked for, the database, the archive and what of the live state
    the answer shows (Status.json - position, heading, life support, SRV
    cargo -, the vehicle and the suit). A burst of requests builds it once.

    F9 (5.4): while the archive is still read, built without it and not
    cached - the bio values (``bio_all``) and the Rhino's ship part come
    once it is loaded; the answer says ``"archive": "loading"``."""
    live = live or {}
    if not body:
        id64, body = shown_body(app, live)
    from .fleet import LOADING, loading
    if loading(getattr(app, "archive", None)):
        return dict(app.model.build_surface(app.db, live, id64, body, archive=None, fid=_fid(app)), archive=LOADING)
    rev = getattr(getattr(app, "archive", None), "rev", None)
    sig = (id64, body, _mtime(app), rev, (live.get("system") or {}).get("id64"),
           json.dumps([live.get("status"), live.get("vehicle"), live.get("suit")], sort_keys=True, default=str))
    ar = getattr(app, "archive", None)
    fid = _fid(app)
    out = app.cached("surface_answer", sig,
                     lambda: app.model.build_surface(app.db, live, id64, body, archive=ar, fid=fid))
    if out.get("rhino") is not None and ar is not None:
        # F6 review (5.4): whether you are on a rig moves with the clock - the
        # Rhino's part at the time asked, as model.build_surface makes it
        from .mining import rhino_hold
        out = dict(out, rhino=rhino_hold(live, evs=ar.events()))
    return out


def shown_body(app: Any, live: Dict[str, Any]) -> Tuple[Optional[int], Optional[str]]:
    """PLANET with no body asked for (user 20.12.2026): the body below you - and
    off a body the last one shown, so a planet you only flew past stays until
    you come close to another (it no longer springs back to the last body you
    landed on). (None, None): the model's own choice - below you, or after a
    start the last body with marks. Remembered per FIS, for every client."""
    st = live.get("status") or {}
    sid = (live.get("system") or {}).get("id64")
    if st.get("body_name") and st.get("lat") is not None and sid:
        app.surface_shown = (sid, st["body_name"])
        return None, None
    last = getattr(app, "surface_shown", None)
    return (last[0], last[1]) if last else (None, None)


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


def surface_now(app: Any, live: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[list]]:
    """(model.build_surface of the body below you, the map's sig) - (None, None)
    off a body. Built once per place, height, target, glide leg, speed fixes, ship and database state; the
    sig (place and database) says when the display fetches the map again. 19.12.: the music too
    (the docking computer, model._surface_approach).
    18.12.2026: also the APPROACH page's source (displayapproach)."""
    st = (live or {}).get("status") or {}
    if not st.get("body_name") or st.get("lat") is None or st.get("lon") is None:
        return None, None
    sig = [(live.get("system") or {}).get("id64"), st["body_name"], round(float(st["lat"]), 5),
           round(float(st["lon"]), 5), _mtime(app)]
    key = tuple(sig) + (st.get("alt") if st.get("alt") is None else round(float(st["alt"])),
                        int(st.get("flags") or 0), int(st.get("flags2") or 0),
                        json.dumps(st.get("destination"), sort_keys=True, default=str),
                        json.dumps(live.get("approach_leg"), sort_keys=True, default=str),
                        json.dumps(live.get("approach_fixes"), sort_keys=True, default=str),
                        str((live.get("ship") or {}).get("type") or ""), str(live.get("music") or ""))
    return app.cached("display_surface", key, lambda: app.model.build_surface(app.db, live)), sig


def page_surface(app: Any, live: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """PLANET CLOSE: {"id", "level": 0, "here", "body", "heading", "near"}.
    Off a body nothing is read; on one model.build_surface (the PLANET
    answer) once per place and database state (surface_now)."""
    surf, sig = surface_now(app, live)
    if surf is None:
        return _empty()
    st = live.get("status") or {}
    out = _empty(True)
    # sig: the display fetches /api/surface for the map again only when it moved
    out.update(body=surf.get("short") or surf.get("body") or st["body_name"], heading=st.get("heading"),
               near=nearest_open(surf), sig=sig)
    return out


def msg_lines(page: Dict[str, Any]) -> List[Tuple[str, str, Dict[str, Any]]]:
    """The page as plain (state, text, message) lines (5.4.0: linemsg)."""
    m = linemsg.msg
    if not page.get("here"):
        return [linemsg.line("na", m("No body below you."))]
    head = [m("{body}", body=str(page.get("body") or "?"))]
    if page.get("heading") is not None:
        head.append(m("heading {heading}°", heading=round(float(page["heading"]))))
    out = [linemsg.line("active", linemsg.join(head))]
    n = page.get("near")
    if not n:
        return out + [linemsg.line("na", m("No open bio mark."))]
    why = m("far enough") if n.get("ok") else m("too close ({m} m)", m=n.get("range_m") or "?")
    out.append(linemsg.line("active" if n.get("ok") else "open", linemsg.join([
        m("BIO"), m("{species} {samples}/3", species=n.get("species") or "?", samples=n.get("samples") or 0),
        m("{dist} m", dist=int(n["dist_m"])), m("{bearing}°", bearing=int(n["bearing"])), why])))
    return out


def lines(page: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The page as plain (state, text) lines."""
    return [(state, text) for state, text, _m in msg_lines(page)]
