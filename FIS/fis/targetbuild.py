# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4: TARGET BUILD - compare a Coriolis export with the current ship.

This part is the user file ``FIS/target_builds.json``: the export the
commander pasted as the target build of a ship, one per commander (FID) and
ShipID. It is personal, written only by the FIS, never shipped and never in
the repository. Read and display only: nothing goes online and nothing goes
to the game.

Layout: ``{"version": 1, "commanders": {fid: {"ships": {"7": {"name",
"pasted_at", "ship", "export"}}}}}``. Written atomically (temporary file +
`favourites._replace`, which tries again on a Windows PermissionError); a
broken file is read as empty and kept aside as ``.bad-<UTC time>``; a file
that cannot be read right now is left alone and nothing is written
(`userfile.FileBusy`, as for the other personal files).
"""

from __future__ import annotations

import json
import logging
import math
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from . import favourites, userfile
from .targetnames import (ARMOUR, CORE, GROUPS, MATERIAL_EXCEPTIONS, RATING, SHIPS, VARIANTS,  # noqa: F401
                          family_of, norm, ship_symbol)

log = logging.getLogger("fis.targetbuild")

MAX_BYTES = 512 * 1024              # the pasted export text, UTF-8 bytes
FILE = "target_builds.json"
SCHEMA_PREFIX = "https://coriolis.io/schemas/ship-loadout/"
LINK_PREFIX = "https://coriolis.io/"
MAX_LINK = 2000                     # a kept link: at most this long, no blanks or control characters
MAX_PER_SECTION = 200               # modules read per section
MAX_UNREAD = 50                     # "not read" lines kept
_MOUNTS = (("fixed", "fixed"), ("gimb", "gimbal"), ("turret", "turret"))


class ParseError(ValueError):
    """The pasted text is not a usable export. ``code``: not_json, not_coriolis or too_large."""
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _int(v: Any) -> Optional[int]:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _comps(c: Any) -> Dict[str, int]:
    """Material name -> count, only well-formed positive entries."""
    if not isinstance(c, dict):
        return {}
    return {k: v for k, v in c.items() if isinstance(k, str) and _int(v) and v > 0}


def _grades(g: Any) -> Dict[int, Dict[str, int]]:
    """The per-grade recipes of a blueprint: a dict keyed "1".."5" or a list (grade = position)."""
    if isinstance(g, list):
        pairs = list(enumerate(g, 1))
    elif isinstance(g, dict):
        pairs = [(k, v) for k, v in g.items()]
    else:
        return {}
    out: Dict[int, Dict[str, int]] = {}
    for k, v in pairs:
        try:
            n = int(k)
        except (TypeError, ValueError):
            continue
        if isinstance(v, dict):
            out[n] = _comps(v.get("components"))
    return out


def _eng(bp: Any) -> Optional[Dict[str, Any]]:
    """The engineering of one module (blueprint, grade, experimental, recipes) or None."""
    if not isinstance(bp, dict):
        return None
    name, grade = bp.get("fdname"), _int(bp.get("grade"))
    if not isinstance(name, str) or not name or grade is None:
        return None
    sp = bp.get("special") if isinstance(bp.get("special"), dict) else {}
    exp = sp.get("edname")
    return {"blueprint": name, "grade": grade, "exp": exp if isinstance(exp, str) and exp else None,
            "grades": _grades(bp.get("grades")), "exp_components": _comps(sp.get("components"))}


def _family(name: Any, group_key: str, base: str, generic: str) -> Optional[str]:
    """The family of a module: the base one, a known variant, or None (not checkable)
    when the export names something we cannot place."""
    n = norm(name) if isinstance(name, str) else ""
    if not n or n == generic:
        return base
    hit = VARIANTS.get((group_key, n))
    return hit[0] if hit else None


def _rating(d: Dict[str, Any], rated: bool) -> Optional[int]:
    r = d.get("rating")
    return RATING.get(r) if rated and isinstance(r, str) else None


def _label(group: str, d: Dict[str, Any]) -> str:
    """The export's own ``name``, else group + class + rating + mount."""
    name = d.get("name")
    if isinstance(name, str) and name:
        return name
    cls, rating = _int(d.get("class")), d.get("rating")
    parts = [group, "%s%s" % ("" if cls is None else cls, rating if isinstance(rating, str) else "")]
    if isinstance(d.get("mount"), str):
        parts.append(d["mount"])
    return " ".join(parts)


def _core(key: str, d: Any) -> Dict[str, Any]:
    """One core slot (raises ValueError with the reason when it cannot be read)."""
    slot, base = CORE[key]
    if not isinstance(d, dict):
        raise ValueError("not an object")
    size = _int(d.get("class"))
    if size is None:
        raise ValueError("no class")
    name = d.get("name")
    return {"group": "core", "slot": slot, "label": _label(key, d),
            "family": _family(name, key, base, norm(key)), "size": size, "cls": _rating(d, True),
            "mount": None, "eng": _eng(d.get("blueprint"))}


def _mount(v: Any) -> Optional[str]:
    n = norm(v)
    return next((m for pre, m in _MOUNTS if n.startswith(pre)), None)


def _slot_mod(kind: str, d: Any) -> Dict[str, Any]:
    """One hardpoint, utility or optional internal entry (ValueError when unreadable)."""
    if not isinstance(d, dict):
        raise ValueError("not an object")
    group = d.get("group")
    size = _int(d.get("class"))
    if not isinstance(group, str) or not group.strip():
        raise ValueError("no group")
    if size is None:
        raise ValueError("no class")
    g = norm(group)
    row = GROUPS.get(g)
    name = d.get("name")
    family = _family(name, g, row["family"], g) if row else None
    return {"group": kind, "slot": None, "label": _label(group, d), "family": family, "size": size,
            "cls": _rating(d, bool(row and row["rated"])),
            "mount": _mount(d.get("mount")) if kind == "hardpoint" else None, "eng": _eng(d.get("blueprint"))}


def _armour(b: Any) -> Dict[str, Any]:
    name = b.get("name") if isinstance(b, dict) else b
    if not isinstance(name, str) or not name:
        raise ValueError("no name")
    suffix = ARMOUR.get(norm(name))
    return {"group": "armour", "slot": "Armour", "label": name, "family": "armour_" + suffix if suffix else None,
            "size": None, "cls": None, "mount": None, "eng": None}


def _clean_url(url: str) -> bool:
    return len(url) <= MAX_LINK and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url)


def _link(refs: Any, unread: List[str]) -> Tuple[Optional[str], List[str]]:
    """(first coriolis.io https link or None, the raw shipId list); other URLs go to ``unread``."""
    link: Optional[str] = None
    ids: List[str] = []
    for r in refs if isinstance(refs, list) else []:
        if not isinstance(r, dict):
            continue
        if isinstance(r.get("shipId"), str):
            ids.append(r["shipId"])
        url = r.get("url")
        if not isinstance(url, str):
            continue
        if url.startswith(LINK_PREFIX) and _clean_url(url):
            link = link or url
        else:
            unread.append("link not kept (only https://coriolis.io/ is used): " + url[:200])
    return link, ids


def _stats(st: Any) -> Dict[str, float]:
    """Only the finite numbers of the export's stats."""
    if not isinstance(st, dict):
        return {}
    out: Dict[str, float] = {}
    for k, v in st.items():
        if not isinstance(k, str) or isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        try:
            f = float(v)
        except (OverflowError, ValueError):         # an integer too big for a float
            continue
        if math.isfinite(f):
            out[k] = f
    return out


def _read_all(comps: Dict[str, Any], top: Dict[str, Any], mods: List[Dict[str, Any]], unread: List[str]) -> None:
    def sect(name: str) -> Any:
        return comps.get(name) if name in comps else top.get(name)

    std = sect("standard")
    std = std if isinstance(std, dict) else {}
    for key in CORE:
        if std.get(key) is None:
            continue
        try:
            mods.append(_core(key, std[key]))
        except ValueError as e:
            unread.append("standard %s: %s" % (key, e))
    if std.get("bulkheads") is not None:
        try:
            mods.append(_armour(std["bulkheads"]))
        except ValueError as e:
            unread.append("standard bulkheads: %s" % e)
    for part, kind in (("hardpoints", "hardpoint"), ("utility", "utility"), ("internal", "optional")):
        items = sect(part)
        items = items if isinstance(items, list) else []
        if len(items) > MAX_PER_SECTION:
            unread.append("%s: only the first %d entries are read" % (part, MAX_PER_SECTION))
        for i, d in enumerate(items[:MAX_PER_SECTION]):
            if d is None:
                continue
            try:
                mods.append(_slot_mod(kind, d))
            except ValueError as e:
                unread.append("%s[%d]: %s" % (part, i, e))


def parse(text: str) -> Dict[str, Any]:
    """Read a pasted Coriolis export into a target (see the module doc). Raises ParseError."""
    if not isinstance(text, str):
        raise ParseError("not_json")
    if len(text.encode("utf-8", "replace")) > MAX_BYTES:
        raise ParseError("too_large")
    try:
        data = json.loads(text.lstrip("\ufeff"))
    except (ValueError, RecursionError):
        raise ParseError("not_json") from None
    if not isinstance(data, dict) or not str(data.get("$schema", "")).startswith(SCHEMA_PREFIX):
        raise ParseError("not_coriolis")
    comps = data.get("components") if isinstance(data.get("components"), dict) else {}
    parts = ("standard", "hardpoints", "utility", "internal")
    if not any(isinstance(comps.get(k, data.get(k)), (dict, list)) for k in parts):
        raise ParseError("not_coriolis")
    mods: List[Dict[str, Any]] = []
    unread: List[str] = []
    _read_all(comps, data, mods, unread)
    link, ids = _link(data.get("references"), unread)
    if len(unread) > MAX_UNREAD:
        unread[MAX_UNREAD:] = ["... %d more" % (len(unread) - MAX_UNREAD)]
    name, ship = data.get("name"), data.get("ship")
    return {"name": name if isinstance(name, str) else "", "ship_name": ship if isinstance(ship, str) else "",
            "ship_ids": ids, "link": link, "modules": mods, "unread": unread, "stats": _stats(data.get("stats"))}


def _valid(data: Any) -> bool:
    return isinstance(data, dict) and isinstance(data.get("commanders"), dict)


class TargetStore:
    """The pasted target builds in FIS/target_builds.json: read again when the
    file changes, written atomically, one writer at a time."""
    def __init__(self, path: str) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._data: Optional[Dict[str, Any]] = None
        self._mtime: Optional[float] = None

    def mtime(self) -> Optional[float]:
        """The file's modification time (None: no file or not readable)."""
        try:
            return os.path.getmtime(self.path)
        except OSError:
            return None

    def _load(self) -> Dict[str, Any]:
        try:
            mt: Optional[float] = os.path.getmtime(self.path)
        except FileNotFoundError:
            mt = None
        except OSError:
            raise userfile.FileBusy(os.path.basename(self.path)) from None      # leave it alone
        if self._data is not None and mt == self._mtime:
            return self._data
        data: Dict[str, Any] = {"version": 1, "commanders": {}}
        if mt is not None:
            got = userfile.read_json(self.path, _valid)
            if got is not None:
                data = got
        self._data, self._mtime = data, mt
        return data

    def _save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh, ensure_ascii=False, indent=1, allow_nan=False)
        try:
            favourites._replace(tmp, self.path)
        except OSError:
            self._data = None           # not written: the next read takes the file as it is
            raise
        try:
            self._mtime = os.path.getmtime(self.path)
        except OSError:
            self._mtime = None

    def _ships(self, fid: Optional[str], create: bool = False) -> Dict[str, Any]:
        cmdrs = self._load()["commanders"]
        key = favourites._fid(fid)
        c = cmdrs.setdefault(key, {}) if create else cmdrs.get(key, {})
        if not isinstance(c.get("ships"), dict):
            if not create:
                return {}
            c["ships"] = {}
        return c["ships"]

    def get(self, fid: Optional[str]) -> Dict[str, Dict[str, Any]]:
        """One commander's target builds keyed by str(ship_id) (copies)."""
        with self._lock:
            return json.loads(json.dumps(self._ships(fid)))

    def set(self, fid: Optional[str], ship_id: int, entry: Dict[str, Any]) -> None:
        """Store the target of one ship (a new paste replaces the old one)."""
        with self._lock:
            self._ships(fid, True)[str(int(ship_id))] = json.loads(json.dumps(entry))
            self._save()

    def remove(self, fid: Optional[str], ship_id: int) -> bool:
        """Forget the target of one ship. True when there was one."""
        with self._lock:
            ships = self._ships(fid)
            if str(int(ship_id)) not in ships:
                return False
            del ships[str(int(ship_id))]
            self._save()
            return True
