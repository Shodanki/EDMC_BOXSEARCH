# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3: RETURN POINTS - places to come back to.

Two kinds of entry:

* the **paused sphere** - the plugin keeps it (spherepause, meta key
  ``sphere_paused`` in its database) while it is paused; read only here;
* systems **remembered by hand** ("Remember as return point" in BRIEFING,
  SYSTEM and GALAXY), in FIS/return_points.json - personal, never in the
  repository - per commander (FID), because one journal folder can hold
  several commanders: key -> name, id64, position, when, a short note.

Written atomically (temporary file + os.replace); a broken file is read as
empty and kept aside as .bad (the pattern of favourites.py). Nothing goes
online and nothing goes to the game: a carrier jump plan to a point is the
JUMP PLAN's own planning, the commander enters every jump.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Sequence

MAX_POINTS = 100
MAX_NOTE = 120
MAX_NAME = 80
META_KEY = "sphere_paused"       # the plugin's spherepause.META_KEY
_FID = re.compile(r"^[A-Za-z0-9_]{1,24}$")


def _fid(fid: Optional[str]) -> str:
    return fid if fid and _FID.match(fid) else "_"


def _num(v: Any) -> Optional[float]:
    """A finite number, or None (no NaN / Infinity in the file)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def clean_pos(pos: Any) -> Optional[List[float]]:
    """[x, y, z] of three finite numbers, or None."""
    if not isinstance(pos, (list, tuple)) or len(pos) != 3:
        return None
    p = [_num(v) for v in pos]
    return None if None in p else p


def _key(name: str, id64: Optional[int]) -> str:
    return str(id64) if id64 else "n:" + name.lower()


class ReturnPointStore:
    """The remembered systems in FIS/return_points.json: read again when the
    file changes, written atomically, one writer at a time."""
    def __init__(self, path: str) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._data: Optional[Dict[str, Any]] = None
        self._mtime: Optional[float] = None

    def _load(self) -> Dict[str, Any]:
        try:
            mt = os.path.getmtime(self.path)
        except OSError:
            mt = None
        if self._data is not None and mt == self._mtime:
            return self._data
        data: Dict[str, Any] = {"version": 1, "commanders": {}}
        if mt is not None:
            try:
                with open(self.path, encoding="utf-8") as fh:
                    got = json.load(fh)
                if not (isinstance(got, dict) and isinstance(got.get("commanders"), dict)):
                    raise ValueError("unexpected layout")
                data = got
            except (OSError, ValueError):
                try:
                    os.replace(self.path, self.path + ".bad")
                except OSError:
                    pass
        self._data, self._mtime = data, mt
        return data

    def _save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh, ensure_ascii=False, indent=1, allow_nan=False)
        os.replace(tmp, self.path)
        try:
            self._mtime = os.path.getmtime(self.path)
        except OSError:
            self._mtime = None

    def _points(self, fid: Optional[str]) -> Dict[str, Any]:
        c = self._load()["commanders"].setdefault(_fid(fid), {})
        return c.setdefault("points", {})

    def get(self, fid: Optional[str]) -> List[Dict[str, Any]]:
        """One commander's points, newest first (copies)."""
        with self._lock:
            pts = [dict(p) for p in self._points(fid).values()]
        return sorted(pts, key=lambda p: -(p.get("added") or 0))

    def add(self, fid: Optional[str], name: str, id64: Optional[int] = None,
            pos: Any = None, note: Optional[str] = None, now: Optional[float] = None) -> Dict[str, Any]:
        """Remember a system (again: the note and position are updated, the
        time stays). Raises ValueError without a name or with a full list."""
        name = str(name or "").strip()[:MAX_NAME]
        if not name:
            raise ValueError("no system")
        with self._lock:
            pts = self._points(fid)
            k = _key(name, id64)
            p = pts.get(k) or next((v for kk, v in pts.items() if v.get("name", "").lower() == name.lower()), None)
            if p is None:
                if len(pts) >= MAX_POINTS:
                    raise ValueError("too many return points")
                p = pts[k] = {"name": name, "id64": id64, "added": time.time() if now is None else now,
                              "note": "", "pos": None}
            p["id64"] = p.get("id64") or id64
            p["pos"] = clean_pos(pos) or p.get("pos")
            if note is not None:
                p["note"] = str(note).replace("\r", " ").replace("\n", " ").strip()[:MAX_NOTE]
            self._save()
            return dict(p)

    def remove(self, fid: Optional[str], name: str, id64: Optional[int] = None) -> bool:
        """Forget a system (by id64 or name). True when one was removed."""
        name = str(name or "").strip().lower()
        with self._lock:
            pts = self._points(fid)
            gone = [k for k, v in pts.items()
                    if (id64 and str(v.get("id64")) == str(id64)) or (name and v.get("name", "").lower() == name)]
            for k in gone:
                del pts[k]
            if gone:
                self._save()
        return bool(gone)


def paused_sphere(db: Any) -> Optional[Dict[str, Any]]:
    """The plugin's paused sphere (read only), or None."""
    try:
        row = db.one("SELECT v FROM meta WHERE k=?", (META_KEY,))
        got = json.loads(row["v"]) if row is not None and row["v"] else None
    except (ValueError, TypeError, KeyError):
        return None
    if not isinstance(got, dict) or clean_pos(got.get("center")) is None or not _num(got.get("radius")):
        return None
    return got


def _dist(a: Optional[Sequence[float]], b: Optional[Sequence[float]]) -> Optional[float]:
    if not a or not b:
        return None
    return round(math.dist(tuple(a), tuple(b)), 1)


def build(points: List[Dict[str, Any]], paused: Optional[Dict[str, Any]],
          you: Optional[Sequence[float]], carrier: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """RETURN POINTS for the page: the paused sphere first, then the points,
    each with its distance to you and to the carrier (ly; None unknown)."""
    car_pos = clean_pos((carrier or {}).get("pos"))
    you = clean_pos(you)
    sph = None
    if paused:
        c = clean_pos(paused.get("center"))
        r = _num(paused.get("radius")) or 0.0
        dy, dc = _dist(you, c), _dist(car_pos, c)
        sph = {"label": paused.get("label"), "center": c, "radius": r,
               "paused_at": _num(paused.get("paused_at")), "anchor": paused.get("anchor"),
               "carrier_system": paused.get("carrier_system_at_pause"),
               "returned_at": _num(paused.get("returned_at")), "returned_via": paused.get("returned_via"),
               "dist_you": dy, "dist_carrier": dc, "inside": dy is not None and dy <= r}
    rows = [dict(p, dist_you=_dist(you, p.get("pos")), dist_carrier=_dist(car_pos, p.get("pos"))) for p in points]
    return {"paused": sph, "points": rows, "max": MAX_POINTS,
            "carrier": {"system": carrier.get("system")} if carrier and carrier.get("system") else None}
