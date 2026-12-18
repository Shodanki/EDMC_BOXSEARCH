# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4: TARGET BUILD - compare a Coriolis export with the current ship; the materials of the open
engineering steps against the stock (recipes only from the export, stock and history from the journal).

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
import re
import threading
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import craftstats, engineers, equipment, favourites, fleet, inventory, userfile
from . import targetnames as tn
from .targetnames import (ARMOUR, CORE, GROUPS, MATERIAL_EXCEPTIONS, RATING, SHIPS, VARIANTS,  # noqa: F401
                          families, family_of, norm, ship_symbol)

log = logging.getLogger("fis.targetbuild")

MAX_BYTES = 512 * 1024              # the pasted export text, UTF-8 bytes
FILE = "target_builds.json"
SCHEMA_PREFIX = "https://coriolis.io/schemas/ship-loadout/"
LINK_PREFIX = "https://coriolis.io/"
MAX_LINK = 2000                     # a kept link: at most this long, no blanks or control characters
MAX_PER_SECTION = 200               # modules read per section
MAX_UNREAD = 50                     # "not read" lines kept
_CABINS = {"economyclasspassengercabin": 1, "businessclasspassengercabin": 2, "firstclasspassengercabin": 3,
           "luxurypassengercabin": 4}       # the journal's class number of a passenger cabin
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


def _shown(own: Any, fdname: str) -> str:
    """The export's own display name of a blueprint or experimental, else the symbol cleaned into words."""
    if isinstance(own, str) and own.strip():
        return own.strip()
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", re.sub(r"^special_", "", fdname, flags=re.I))
    return words.replace("_", " ").strip().title()


def _eng(bp: Any) -> Optional[Dict[str, Any]]:
    """The engineering of one module (blueprint, grade, experimental, recipes) or None."""
    if not isinstance(bp, dict):
        return None
    name, grade = bp.get("fdname"), _int(bp.get("grade"))
    if not isinstance(name, str) or not name or grade is None:
        return None
    sp = bp.get("special") if isinstance(bp.get("special"), dict) else {}
    exp = sp.get("edname")
    exp = exp if isinstance(exp, str) and exp else None
    return {"blueprint": name, "grade": grade, "exp": exp,
            "blueprint_name": _shown(bp.get("name"), name), "exp_name": _shown(sp.get("name"), exp) if exp else None,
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
    return {"group": "core", "slot": slot, "label": _label(tn.CORE_NAMES.get(key, key), d),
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
            "cls": _CABINS.get(g) or _rating(d, bool(row and row["rated"])),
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


def _no_constant(name: str) -> Any:
    raise ValueError("not a JSON number: " + name)


def _finite(text: str) -> float:
    v = float(text)
    if not math.isfinite(v):
        raise ValueError("number out of range: " + text[:40])
    return v


def read_export(text: str) -> Dict[str, Any]:
    """The decoded JSON object of a pasted export (a leading BOM and blanks are fine). Raises ParseError:
    too_large (over MAX_BYTES), not_json (not JSON, not an object, NaN, Infinity or a number beyond float
    range, text that is no UTF-8 such as a lone surrogate - such a value could not be stored), not_coriolis
    (valid JSON, but no object)."""
    if not isinstance(text, str):
        raise ParseError("not_json")
    try:
        size = len(text.encode("utf-8"))
    except UnicodeEncodeError:
        raise ParseError("not_json") from None
    if size > MAX_BYTES:
        raise ParseError("too_large")
    try:
        data = json.loads(text.lstrip("\ufeff"), parse_constant=_no_constant, parse_float=_finite)
        json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")      # as the file will have it
    except (ValueError, RecursionError):                    # UnicodeEncodeError is a ValueError
        raise ParseError("not_json") from None
    if not isinstance(data, dict):
        raise ParseError("not_coriolis")
    return data


def parse(text: str) -> Dict[str, Any]:
    """Read a pasted Coriolis export into a target (see the module doc). Raises ParseError."""
    return target_of(read_export(text))


def target_of(data: Dict[str, Any]) -> Dict[str, Any]:
    """The target of a decoded export (``read_export``, or the one kept in the user file). Raises
    ParseError: not_coriolis."""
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
    """The layout of the user file: every commander a dict, its ``ships`` (when there) a dict of dicts -
    a hand-edited file of another shape is set aside instead of failing every answer."""
    if not isinstance(data, dict) or not isinstance(data.get("commanders"), dict):
        return False
    for c in data["commanders"].values():
        if not isinstance(c, dict):
            return False
        ships = c.get("ships")
        if ships is not None and not (isinstance(ships, dict) and all(isinstance(e, dict) for e in ships.values())):
            return False
    return True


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
        """Write ``_data``: serialised whole first (a value that cannot be stored raises before any file is
        touched), then a temporary file and the replace; no temporary file is left after a failure."""
        tmp = self.path + ".tmp"
        try:
            payload = json.dumps(self._data, ensure_ascii=False, indent=1, allow_nan=False).encode("utf-8")
            with open(tmp, "wb") as fh:
                fh.write(payload)
            favourites._replace(tmp, self.path)
        except BaseException:
            self._data = None           # not written: the next read takes the file as it is (the change is gone)
            try:
                os.remove(tmp)
            except OSError:
                pass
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
        copy = json.loads(json.dumps(entry, allow_nan=False))        # ValueError: nothing touched yet
        with self._lock:
            self._ships(fid, True)[str(int(ship_id))] = copy
            self._save()                # on any failure it forgets the changed data: the file is the truth

    def remove(self, fid: Optional[str], ship_id: int) -> bool:
        """Forget the target of one ship. True when there was one."""
        with self._lock:
            ships = self._ships(fid)
            if str(int(ship_id)) not in ships:
                return False
            del ships[str(int(ship_id))]
            self._save()
            return True


# ------------------------------------------------------------ compare with the ship
_CANON: Dict[str, str] = {f: row["family"] for row in GROUPS.values() for f in families(row)}
_SIZE_WORD = {1: "small", 2: "medium", 3: "large", 4: "huge"}
STATES = ("fit", "eng", "wrong", "missing", "stored", "unchecked", "remove")


def _same(a: Optional[str], b: Optional[str]) -> bool:
    return bool(a) and bool(b) and str(a).lower() == str(b).lower()


def eng_state(want: Optional[Dict[str, Any]], have: Optional[Dict[str, Any]]) -> Tuple[str, List[str]]:
    """("fit", []) or ("eng", missing) with missing from "blueprint", "grade", "experimental"
    (without the blueprint, the grade and the experimental the target asks for are open too).
    Blueprint and experimental compare without case; a level at or above the grade is enough
    (the quality is ignored); a target without engineering is always "fit"."""
    if not want:
        return "fit", []
    have = have if isinstance(have, dict) else {}
    if not _same(want.get("blueprint"), have.get("BlueprintName")):
        return "eng", ["blueprint"] + (["grade"] if want.get("grade") else []) \
            + (["experimental"] if want.get("exp") else [])
    missing: List[str] = []
    level = have.get("Level")
    if not isinstance(level, int) or level < (want.get("grade") or 0):
        missing.append("grade")
    if want.get("exp") and not _same(want["exp"], have.get("ExperimentalEffect")):
        missing.append("experimental")
    return ("eng", missing) if missing else ("fit", [])


def _have(m: Dict[str, Any]) -> Dict[str, Any]:
    """One fitted module of the Loadout as the matching sees it."""
    item = equipment.item_key(m.get("Item"))
    c = equipment.classify(item)
    mount = re.search(r"_(fixed|gimbal|turret)_", item)
    fam = "armour_" + item.split("_armour_", 1)[1] if c["group"] == "armour" else family_of(item)
    eng = m.get("Engineering") if isinstance(m.get("Engineering"), dict) else None
    return {"slot": m.get("Slot") or "", "item": item, "family": fam, "size": c["size"], "cls": c["cls"],
            "mount": mount.group(1) if mount else None, "eng": eng}


def _exact(w: Dict[str, Any], h: Dict[str, Any]) -> bool:
    """The fitted module is the target one: family (any journal spelling), size, the class
    where the target has one, and the mount where both know it."""
    if _CANON.get(w["family"], w["family"]) != _CANON.get(h["family"], h["family"]):
        return False
    if None not in (w["size"], h["size"]) and w["size"] != h["size"]:
        return False
    if w["cls"] is not None and w["cls"] != h["cls"]:
        return False
    return w["mount"] is None or h["mount"] is None or w["mount"] == h["mount"]


def _kin(w: Dict[str, Any], h: Dict[str, Any]) -> bool:
    """The same kind of module, or a named variant of it (a plain target against a fitted variant: wrong)."""
    return (_CANON.get(w["family"], w["family"]) == _CANON.get(h["family"], h["family"])
            or h["item"].startswith(w["family"] + "_"))


def _step(w: Dict[str, Any], have_eng: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The open engineering step of a target module (see compare), or None without engineering."""
    e = w.get("eng")
    if not e:
        return None
    cur = have_eng if have_eng and _same(e["blueprint"], have_eng.get("BlueprintName")) else None
    level = cur.get("Level") if cur else None
    return {"blueprint": e["blueprint"], "from_grade": level if isinstance(level, int) else 0,
            "quality": cur.get("Quality") if cur and isinstance(level, int) else None,
            "to_grade": e["grade"], "exp": e["exp"], "blueprint_name": e["blueprint_name"],
            "exp_name": e["exp_name"], "missing": eng_state(e, have_eng)[1], "grades": e["grades"],
            "exp_components": e["exp_components"], "label": w["label"]}


def _target_item(w: Dict[str, Any]) -> str:
    """A synthetic journal item name of a target module, for ``classify`` and ``fits_slot``."""
    fam, size, cls = w["family"], w["size"], w["cls"] or 1
    if w["group"] == "hardpoint":
        return "%s_%s_%s" % (fam, w["mount"] or "fixed", _SIZE_WORD.get(size, "small"))
    if w["group"] == "utility":
        return "%s_size0_class%d" % (fam, cls)
    return "%s_size%d_class%d" % (fam, size or 1, cls)


def _fits_known(w: Dict[str, Any], loadout: Dict[str, Any]) -> bool:
    """Whether a slot of this ship is known that takes the module (a Loadout lists filled slots only)."""
    if not w["family"] or w["group"] == "armour":
        return True
    item = _target_item(w)
    c = equipment.classify(item)
    return any(equipment.fits_slot(item, c, s) for s in equipment.ship_slots(loadout))


def _stored_for(w: Dict[str, Any], stored: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The stored module that would do (an engineered one with an equal blueprint first; a plain one
    first when the target is not engineered); it is taken out of ``stored`` so that a second missing module
    does not use it again, hence ``count`` is 1 for each row."""
    cand = []
    for x in stored:
        h = _have({"Item": x.get("item")})
        if _exact(w, h):
            cand.append(x)
    if not cand:
        return None
    bp = (w.get("eng") or {}).get("blueprint")
    cand.sort(key=lambda x: (not _same(bp, x.get("eng")), (not x.get("eng")) if bp else bool(x.get("eng"))))
    x = cand[0]
    stored.remove(x)
    return {"where": x.get("place") or "station", "system": x.get("system"), "market": x.get("market"), "count": 1}


def _row(w: Optional[Dict[str, Any]], h: Optional[Dict[str, Any]], state: str, group: str,
         missing: Optional[List[str]] = None) -> Dict[str, Any]:
    level = (h["eng"] or {}).get("Level") if h else None
    return {"group": group, "target": w["label"] if w else None,
            "now": fleet.module_name(h["item"]) if h else None, "state": state, "missing": missing or [],
            "grade_now": level if isinstance(level, int) else None, "stored": None, "fits_known": True,
            "step": None}


def _lookup(row: Dict[str, Any], w: Dict[str, Any], ctx: Tuple[Dict[str, Any], List[Dict[str, Any]]]
            ) -> Dict[str, Any]:
    """Missing or wrong: where it is stored, whether a known slot takes it, and the full engineering step."""
    row["stored"] = _stored_for(w, ctx[1])
    row["fits_known"] = _fits_known(w, ctx[0])
    row["step"] = _step(w, None)
    return row


def _paired(w: Dict[str, Any], h: Dict[str, Any], exact: bool, ctx: Tuple[Dict[str, Any], List[Dict[str, Any]]]
            ) -> Dict[str, Any]:
    """The row of a target module met by a fitted one: fit, eng or wrong."""
    if not exact:
        return _lookup(_row(w, h, "wrong", w["group"]), w, ctx)
    state, missing = eng_state(w.get("eng"), h["eng"])
    row = _row(w, h, state, w["group"], missing)
    if state == "eng":
        row["step"] = _step(w, h["eng"])
    return row


def _match_core(wants: List[Dict[str, Any]], haves: List[Dict[str, Any]], ctx: Any) -> List[Dict[str, Any]]:
    """Core and armour: matched by slot."""
    by_slot = {h["slot"]: h for h in haves}
    rows = []
    for w in wants:
        h = by_slot.get(w["slot"])
        if w["family"] is None:
            rows.append(_row(w, None, "unchecked", w["group"]))
        elif h is None:
            rows.append(_lookup(_row(w, None, "missing", w["group"]), w, ctx))
        else:
            rows.append(_paired(w, h, _exact(w, h), ctx))
    return rows


_SLOT_SIZES = (("tiny", 0), ("small", 1), ("medium", 2), ("large", 3), ("huge", 4))


def _room(w: Dict[str, Any], h: Dict[str, Any]) -> Optional[int]:
    """How much larger the hardpoint or utility slot of a fitted module is than the target (0: its own
    size), None when the target does not fit in it. Optional slots and unknown sizes: 0."""
    s = h["slot"].lower()
    size = next((n for pre, n in _SLOT_SIZES if s.startswith(pre)), None) if "hardpoint" in s else None
    if w["group"] not in ("hardpoint", "utility") or size is None or w["size"] is None:
        return 0
    return size - w["size"] if size >= w["size"] else None


def _pick(w: Dict[str, Any], haves: List[Dict[str, Any]], used: set, same_kind: bool) -> Optional[int]:
    """The free fitted module in the slot closest to the target's size (same kind only, or any)."""
    cand = [(room, h["slot"], j) for j, h in enumerate(haves)
            if j not in used and (not same_kind or _kin(w, h)) and (room := _room(w, h)) is not None]
    return min(cand)[2] if cand else None


def _assign(wants: List[Dict[str, Any]], haves: List[Dict[str, Any]]) -> Dict[int, Tuple[int, bool]]:
    """Wanted index -> (fitted index, exact). Exact pairs first, the best engineering match first (a plain target
    prefers a plain module), so that equal modules with different engineering find each other in any
    order; then the same family as wrong; then, for weapons and utilities, whatever sits in a slot that
    takes the target as wrong (its replacement). Wrong pairs stay in a slot the target fits, the closest
    size first, the largest target first, so a row never pairs a large target with a medium slot."""
    pairs = sorted((len(eng_state(w.get("eng"), h["eng"])[1]), bool(h["eng"]) and not w.get("eng"), i, j)
                   for i, w in enumerate(wants) if w["family"] is not None
                   for j, h in enumerate(haves) if _exact(w, h))
    got: Dict[int, Tuple[int, bool]] = {}
    used = set()
    for _, _, i, j in pairs:
        if i not in got and j not in used:
            got[i] = (j, True)
            used.add(j)
    order = sorted((i for i, w in enumerate(wants) if w["family"] is not None),
                   key=lambda i: (-(wants[i]["size"] or 0), i))
    for same_kind in (True, False):
        for i in order:
            if i in got or (not same_kind and wants[i]["group"] not in ("hardpoint", "utility")):
                continue
            j = _pick(wants[i], haves, used, same_kind)
            if j is not None:
                got[i] = (j, False)
                used.add(j)
    return got


def _match_multiset(group: str, wants: List[Dict[str, Any]], haves: List[Dict[str, Any]], ctx: Any
                    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Hardpoints, utilities and optionals as multisets. Returns (rows for the wanted ones in
    their order, the fitted modules left over)."""
    got = _assign(wants, haves)
    left = [h for j, h in enumerate(haves) if j not in {g[0] for g in got.values()}]
    pair = {i: (haves[j], ex) for i, (j, ex) in got.items()}
    rows = []
    for i, w in enumerate(wants):
        if w["family"] is None:
            rows.append(_row(w, None, "unchecked", group))
        elif i in pair:
            rows.append(_paired(w, pair[i][0], pair[i][1], ctx))
        else:
            rows.append(_lookup(_row(w, None, "missing", group), w, ctx))
    return rows, left


def compare(target: Dict[str, Any], loadout: Dict[str, Any], stored: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The target against the fitted modules of the Loadout (and the storage list).
    Returns {"rows": [...], "counts": {...}}; a row has group, target, now, state
    (fit, eng, wrong, missing, unchecked, remove), missing, grade_now, stored, fits_known and step."""
    mods = [m for m in loadout.get("Modules") or [] if isinstance(m, dict)]
    haves = [_have(m) for m in mods if fleet.slot_group(m.get("Slot") or "") in ("core", "optional", "hardpoints",
                                                                                 "utility")]
    ctx = (loadout, list(stored or []))
    rows: List[Dict[str, Any]] = []
    wanted = target.get("modules") or []
    for group in ("core", "armour"):
        rows += _match_core([w for w in wanted if w["group"] == group],
                            [h for h in haves if (h["slot"] == "Armour") == (group == "armour")], ctx)
    slot_groups = {"hardpoint": "hardpoints", "utility": "utility", "optional": "optional"}
    for group, sg in slot_groups.items():
        part, left = _match_multiset(group, [w for w in wanted if w["group"] == group],
                                     [h for h in haves if fleet.slot_group(h["slot"]) == sg], ctx)
        unsure = any(w["family"] is None for w in wanted if w["group"] == group)   # a leftover may be that one
        rows += part + ([] if unsure else [_row(None, h, "remove", group) for h in left])
    counts = {k: 0 for k in STATES}
    for r in rows:
        counts[r["state"]] += 1
        counts["stored"] += 1 if r["stored"] else 0
    return {"rows": rows, "counts": counts}


def engineers_for(steps: List[Dict[str, Any]], sc: Any) -> List[Dict[str, Any]]:
    """Who the journal knows for each open step (``Row.step``): every engineer who ever did
    the step's blueprint, with the highest grade done (a lower bound). ``remote``: the
    engineer's pinned blueprint is this one; ``in_person``: an experimental effect, or
    nobody unlocked has it pinned; ``known`` False: not in the journal at all."""
    out = []
    for s in steps:
        who = []
        for eid in sorted(sc.eng):
            it = sc.eng[eid]
            grade = engineers.grade_of(it, s["blueprint"])
            if grade is None:
                continue
            pinned = str((it["pinned"] or {}).get("blueprint") or "").lower()
            who.append({"id": eid, "name": it["name"] or "#%d" % eid, "grade": grade,
                        "unlocked": it["progress"] == "Unlocked",
                        "remote": bool(pinned) and pinned == str(s["blueprint"]).lower()})
        out.append({"label": s["label"], "blueprint": s["blueprint"], "to_grade": s["to_grade"],
                    "exp": s["exp"], "blueprint_name": s.get("blueprint_name"),
                    "exp_name": s.get("exp_name"), "who": who, "known": bool(who),
                    "in_person": bool(s["exp"]) or not any(w["remote"] and w["unlocked"] for w in who)})
    return out


# ---- materials per roll (T6) ------------------------------------------------------------------------------

_SOURCES = ("srv", "mining", "raw", "manufactured", "encoded")


def roll_estimates(evs: Iterable[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    """{grade: {"rolls", "samples"}}: how many rolls a grade takes to fill its quality, from the
    commander's own ``EngineerCraft`` events. One roll gains ``Quality`` minus the previous
    ``Quality`` of the same slot (or module), blueprint and grade; the first one gains its Quality.
    Gains of zero or less (a new module) are ignored. An estimate, no guarantee."""
    last: Dict[Tuple[Any, str, int], float] = {}
    gains: Dict[int, List[float]] = {}
    for e in evs:
        if not isinstance(e, dict):
            continue
        q, level = e.get("Quality"), e.get("Level")
        if e.get("event") != "EngineerCraft" or isinstance(q, bool) or not isinstance(q, (int, float)) \
                or isinstance(level, bool) or not isinstance(level, int):
            continue
        key = (e.get("Slot") or e.get("Module"), str(e.get("BlueprintName") or "").lower(), level)
        gain = q - last.get(key, 0.0)
        last[key] = q
        if gain > 0 and math.isfinite(1 / gain):
            gains.setdefault(level, []).append(gain)
    return {lv: {"rolls": max(1, math.ceil(1 / (sum(g) / len(g)) - 1e-9)), "samples": len(g)}
            for lv, g in gains.items()}


def _resolve(n: str, known: Dict[str, str], keys: Any) -> Optional[str]:
    if not n:
        return None
    if n in keys:
        return n
    return known.get(n) or MATERIAL_EXCEPTIONS.get(n)


def material_key(name: str, known: Dict[str, str], have: Iterable[str] = ()) -> Optional[str]:
    """The journal symbol of a material named in the export, or None (never a guess). In this order:
    the normalised name when it is a symbol the commander has (``have``) or knows (``known`` values);
    the commander's own localised name (``known``: normalised name -> symbol); our small table of
    encoded names (``MATERIAL_EXCEPTIONS``)."""
    return _resolve(norm(name), known, set(known.values()).union(have))


_NAMED = {"Materials": ("Raw", "Manufactured", "Encoded"), "EngineerCraft": ("Ingredients",),
          "Synthesis": ("Materials",), "TechnologyBroker": ("Materials",), "MissionCompleted": ("MaterialsReward",)}
_TOP = ("MaterialCollected", "MaterialDiscarded", "ScientificResearch")


def _named(e: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    """The dicts of one event that carry a material's ``Name`` (and maybe ``Name_Localised``)."""
    ev = e.get("event") if isinstance(e, dict) else None
    if not isinstance(ev, str):
        return ()
    parts: List[Any] = [e] if ev in _TOP else [e.get("Paid"), e.get("Received")] if ev == "MaterialTrade" else []
    for k in _NAMED.get(ev, ()):
        if isinstance(e.get(k), list):          # damaged lines: only a list holds materials, never guessed
            parts.extend(e[k])
    return [p for p in parts if isinstance(p, dict)]


def known_names(evs: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    """{normalised name: symbol} of every material the journal ever named, held now or not: the
    symbol itself and its localised name (``Name_Localised`` / ``Material_Localised``), from the
    Materials lists, collected, discarded, traded, crafted, synthesised, brokered and rewarded
    materials. A name never seen is not here - it stays unknown, never guessed."""
    known: Dict[str, str] = {}
    for e in evs:
        for p in _named(e):
            raw = p.get("Name") or p.get("Material")
            if not isinstance(raw, str) or not norm(raw):
                continue
            key = raw.strip().lower()
            known[norm(key)] = key
            loc = p.get("Name_Localised") or p.get("Material_Localised")
            if isinstance(loc, str) and loc and "$" not in loc and norm(loc):
                known[norm(loc)] = key
    return known


def stock(evs: Iterable[Dict[str, Any]]) -> Tuple[Dict[str, int], Dict[str, str]]:
    """What is on board, from the journal's ``Materials`` event and what happened since: ({symbol:
    count}, {normalised name: symbol}) - the second one is every name the journal ever named
    (``known_names``, also materials now at zero), for ``material_key``."""
    evs = [e for e in evs if isinstance(e, dict) and isinstance(e.get("event"), str)]
    rows = inventory.ship_materials(evs)["rows"]
    known = known_names(evs)
    for r in rows:
        known.setdefault(norm(r["name"]), r["key"])
    return {r["key"]: r["count"] for r in rows}, known


_MAX_GRADE = 5
_MAX_COUNT = 100000


def _grade(v: Any) -> int:
    return min(max(v, 0), _MAX_GRADE) if isinstance(v, int) and not isinstance(v, bool) else 0


def _clean(comps: Any) -> Dict[str, int]:
    """Only well-formed components: a name and a count of 1 .. _MAX_COUNT."""
    if not isinstance(comps, dict):
        return {}
    return {k: v for k, v in comps.items() if isinstance(k, str) and isinstance(v, int)
            and not isinstance(v, bool) and 0 < v <= _MAX_COUNT}


def _recipes(grades: Any) -> Dict[int, Dict[str, int]]:
    out: Dict[int, Dict[str, int]] = {}
    for k, v in (grades.items() if isinstance(grades, dict) else ()):
        try:
            out[int(k)] = _clean(v)
        except (TypeError, ValueError, OverflowError):
            continue
    return out


def _hist(history: Any, grade: int) -> Optional[Dict[str, Any]]:
    """The roll estimate of a grade, or None (no history, or an entry that is not one)."""
    h = history.get(grade) if isinstance(history, dict) else None
    return h if isinstance(h, dict) and _int(h.get("rolls")) and h["rolls"] > 0 else None


def step_lines(step: Dict[str, Any], history: Dict[int, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The recipe lines of one open step (``Row.step``), each ``{"grade", "kind", "rolls", "samples",
    "components"}``; ``rolls`` None where the history has no estimate for that grade, ``samples`` the
    rolls behind that estimate (None for a fixed one-roll line). Only what is really open: with
    ``step["missing"]`` given, no grade lines unless "grade" is in it and no experimental unless
    "experimental" is:
    - "finish": an unfinished current grade (0 < quality < 1), the rest of its rolls;
    - "grade": each grade from the current one + 1 up to, but not including, the target, the
      estimated rolls to fill it; "target": the target grade, one roll;
    - "exp": the experimental's components, once (grade 0)."""
    if not isinstance(step, dict):
        return []
    frm, to, q = _grade(step.get("from_grade")), _grade(step.get("to_grade")), step.get("quality")
    miss = step.get("missing")
    miss = miss if isinstance(miss, (list, tuple, set)) else None      # anything else: no filter
    grades = _recipes(step.get("grades"))
    lines: List[Dict[str, Any]] = []
    if miss is None or "grade" in miss:
        if to > frm > 0 and isinstance(q, (int, float)) and not isinstance(q, bool) and 0 < q < 1:
            h = _hist(history, frm)
            # the history keeps only the rolled-up count, so this rounds up and errs high
            rolls = max(1, math.ceil((1 - q) * h["rolls"] - 1e-9)) if h else None
            lines.append({"grade": frm, "kind": "finish", "rolls": rolls, "samples": h.get("samples") if h else None,
                          "components": grades.get(frm) or {}})
        for g in range(frm + 1, to + 1):
            last, h = g == to, _hist(history, g)
            lines.append({"grade": g, "kind": "target" if last else "grade", "components": grades.get(g) or {},
                          "rolls": 1 if last else (h["rolls"] if h else None),
                          "samples": None if last or not h else h.get("samples")})
    if step.get("exp") and (miss is None or "experimental" in miss):
        lines.append({"grade": 0, "kind": "exp", "rolls": 1, "samples": None,
                      "components": _clean(step.get("exp_components"))})
    return lines


def _need(row: Dict[str, Any], n: int, ln: Dict[str, Any]) -> None:
    row["per_roll"] += n
    rolls = ln["rolls"]
    row["need_est"] = None if rolls is None or row["need_est"] is None else row["need_est"] + n * rolls
    if ln["samples"] is not None:
        row["samples"] = ln["samples"] if row["samples"] is None else min(row["samples"], ln["samples"])


def materials(steps: List[Dict[str, Any]], have: Dict[str, int], history: Dict[int, Dict[str, Any]],
              known: Dict[str, str]) -> List[Dict[str, Any]]:
    """The materials of all open steps, one row per material (``name`` as in the export, ``key`` or
    None, ``have``, ``per_roll`` with one roll per grade, ``need_est`` with the estimated rolls or
    None without history, ``samples`` the fewest history rolls behind ``need_est`` (None when it is
    None or needs no history), ``short``, ``unknown``, ``for`` the part labels). ``short`` is None
    when the material's symbol is unknown. Estimates, no guarantee (EN) / Schätzung, ohne Gewähr (DE)."""
    rows: Dict[Any, Dict[str, Any]] = {}
    keys = set(known.values()).union(have)
    for s in steps:
        for ln in step_lines(s, history):
            for name, n in ln["components"].items():
                key = _resolve(norm(name), known, keys)
                r = rows.setdefault(key or name, {
                    "name": name, "key": key, "have": int(have.get(key) or 0) if key else 0, "per_roll": 0,
                    "need_est": 0, "samples": None, "short": None, "unknown": key is None, "for": []})
                _need(r, n, ln)
                if s.get("label") not in r["for"]:
                    r["for"].append(s.get("label"))
    for r in rows.values():
        if r["need_est"] is None:
            r["samples"] = None
        if r["key"]:
            r["short"] = max(0, (r["per_roll"] if r["need_est"] is None else r["need_est"]) - r["have"])
    return list(rows.values())


def _categories(evs: List[Dict[str, Any]]) -> Dict[str, str]:
    """{symbol: lower-case category} from every event that names one."""
    cats: Dict[str, str] = {}
    for e in evs:
        for part in (e, e.get("Paid"), e.get("Received")):
            if isinstance(part, dict) and (part.get("Name") or part.get("Material")) and part.get("Category"):
                cats.setdefault(str(part.get("Name") or part.get("Material")).lower(), str(part["Category"]).lower())
        for cat in ("Raw", "Manufactured", "Encoded") if e.get("event") == "Materials" else ():
            for m in e.get(cat) or []:
                cats.setdefault(str(m.get("Name") or "").lower(), cat.lower())
    return cats


def _traders(evs: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{trader type: the last trade}, each with the station docked at before it."""
    out: Dict[str, Dict[str, Any]] = {}
    station = system = None
    for e in evs:
        if e.get("event") == "Docked":
            station, system = e.get("StationName"), e.get("StarSystem")
        elif e.get("event") == "MaterialTrade" and e.get("TraderType"):
            out[str(e["TraderType"]).lower()] = {"station": station, "system": system, "ts": e.get("timestamp")}
    return out


def where_found(keys: Iterable[str], evs: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Per material symbol where the commander got it: ``from`` ("srv", "mining", "raw", "manufactured",
    "encoded" or None - the main source of what was collected) and ``trader`` (the last
    ``MaterialTrade`` of the material's category: station, system, ts - or None)."""
    evs = list(evs)
    mats = craftstats.collect(evs)[0]
    cats, traders = _categories(evs), _traders(evs)
    out = {}
    for k in keys:
        src = mats.get(k, {}).get("from") or {}
        main = max(src, key=src.get) if src else None
        out[k] = {"from": main if main in _SOURCES else None, "trader": traders.get(cats.get(k, ""))}
    return out


# ---- the answer (T7) ----------------------------------------------------------------------------------------

def _last_loadout(evs: Iterable[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    lo = None
    for e in evs:
        if e.get("event") == "Loadout" and isinstance(e.get("Modules"), list):
            lo = e
    return lo


def _own_names(fl: Dict[str, Any]) -> Dict[str, str]:
    """{normalised ship name: journal symbol} of the commander's own (localised) ship names."""
    own = {norm(v): k for k, v in (fl.get("names") or {}).items() if isinstance(v, str)}
    own.update({norm(s.get("type_name")): s["type"] for s in fl.get("ships") or [] if s.get("type")})
    own.pop("", None)
    return own


def _ship_of(target: Dict[str, Any], own: Dict[str, str]) -> Optional[str]:
    """The journal symbol of the export's ship: the ship name decides when there is one (never
    a guess when it does not resolve); the Coriolis ship ids only for an export without a name."""
    names = [target["ship_name"]] if target["ship_name"].strip() else target["ship_ids"]
    for n in names:
        sym = ship_symbol(n, own)
        if sym:
            return sym.lower()
    return None


def prepare(text: str, evs: List[Dict[str, Any]], fl: Dict[str, Any], now: float) -> Tuple[int, Dict[str, Any]]:
    """A pasted export as the entry to store for the current ship: ``(ship_id, {"name", "pasted_at",
    "ship", "export"})``. Raises ParseError: not_json, not_coriolis, too_large (``parse``), no_ship (no
    Loadout seen), unknown_ship (the ship name does not resolve), wrong_ship (it is not the current ship)."""
    export = read_export(text)
    target = target_of(export)
    lo = _last_loadout(evs)
    if lo is None or isinstance(lo.get("ShipID"), bool) or not isinstance(lo.get("ShipID"), int):
        raise ParseError("no_ship")
    sym = _ship_of(target, _own_names(fl))
    if sym is None:
        raise ParseError("unknown_ship")
    if sym != str(lo.get("Ship") or "").lower():
        raise ParseError("wrong_ship")
    return lo["ShipID"], {"name": target["name"], "pasted_at": int(now), "ship": sym, "export": export}


def _stored(archive: Any, journal_dir: Optional[str], evs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The modules in storage now; those on the commander's own carrier get ``place`` "carrier"."""
    snap = equipment.latest_snapshot(journal_dir, archive.commander()[0])
    items = equipment.stored_now(snap, evs)
    cid = ((archive.carrier() or {}).get("stats") or {}).get("CarrierID")
    for x in items:
        if cid is not None and x.get("market") == cid:
            x["place"] = "carrier"
    return items


def open_steps(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The open engineering steps of the compare rows, in row order."""
    return [r["step"] for r in rows if r.get("step")]


def _other_type(entry: Dict[str, Any], ship_type: Any) -> bool:
    """True when the entry was pasted for another ship type than the one the ShipID names now (the game
    gives a sold ship's ShipID to a new ship)."""
    sym = entry.get("ship")
    return isinstance(sym, str) and bool(sym) and bool(ship_type) and sym.lower() != str(ship_type).lower()


def _others(saved: Dict[str, Dict[str, Any]], fl: Dict[str, Any], current: Any) -> List[Dict[str, Any]]:
    """The targets stored for the commander's other ships (not one pasted for a ship that ShipID no longer
    names)."""
    ships = {s["id"]: s for s in fl.get("ships") or []}
    out = []
    for key, entry in saved.items():
        sid = int(key) if str(key).isdigit() else None
        if sid is None or sid == current or not isinstance(entry, dict):
            continue
        sh = ships.get(sid) or {}
        if _other_type(entry, sh.get("type")):
            continue
        sym = str(entry.get("ship") or sh.get("type") or "")
        out.append({"id": sid, "name": sh.get("name"), "target_name": entry.get("name") or "",
                    "type_name": sh.get("type_name") or tn.ship_name(sym)})
    return sorted(out, key=lambda o: o["id"])


def _stat_block(target: Optional[Dict[str, Any]], lo: Dict[str, Any]) -> Dict[str, Any]:
    return {"coriolis": dict(target["stats"]) if target else {},
            "loadout": {"MaxJumpRange": lo.get("MaxJumpRange"), "UnladenMass": lo.get("UnladenMass")}}


_WARNED: Dict[Any, bool] = {}


def _stored_target(entry: Optional[Dict[str, Any]], sid: Any) -> Tuple[Optional[Dict[str, Any]], bool]:
    """(the stored export read again, unreadable): ``(None, False)`` when there is no entry,
    ``(None, True)`` when the file was edited into something that is no export (logged once per entry)."""
    if not isinstance(entry, dict):
        return None, False
    try:
        return target_of(entry.get("export")), False
    except ParseError as e:
        key = (sid, entry.get("pasted_at"), entry.get("name"))
        if key not in _WARNED:
            if len(_WARNED) > 50:
                _WARNED.clear()
            _WARNED[key] = True
            log.warning("the stored target build of ship %s cannot be read again (%s)", sid, e.code)
        return None, True


def _event_parts(archive: Any) -> Dict[str, Any]:
    """What the journal alone gives, once per journal state (a paste or a removal rebuilds only the rest):
    the engineers scan (shared with /api/engineers), the stock with the known names, the roll history.
    Each build reads the events itself, after memo() took the state key (F4)."""
    scan = archive.memo("engineers_scan", lambda: engineers.scan(archive.events()), clone=lambda x: x)
    have, known = archive.memo("targetbuild_stock", lambda: stock(archive.events()), clone=lambda x: x)
    history = archive.memo("targetbuild_rolls", lambda: roll_estimates(archive.events()), clone=lambda x: x)
    return {"scan": scan, "have": have, "known": known, "history": history}


def _material_rows(steps: List[Dict[str, Any]], evs: List[Dict[str, Any]], parts: Dict[str, Any]
                   ) -> List[Dict[str, Any]]:
    rows = materials(steps, parts["have"], parts["history"], parts["known"])
    found = where_found([r["key"] for r in rows if r["key"]], evs)
    for r in rows:
        r["found"] = found.get(r["key"]) if r["key"] else None
    return rows


def build(archive: Any, journal_dir: Optional[str], saved: Dict[str, Dict], now: float) -> Dict[str, Any]:
    """The answer of GET /api/targetbuild for the ship in the last Loadout: ``ship``, ``target`` (None
    without one), the compare ``rows`` and ``counts``, the ``materials`` and the ``engineers`` of the open
    steps, ``stats``, the targets of ``others`` ships; ``{"empty": True}`` without a Loadout;
    ``target_unreadable`` True when an entry is stored that no longer reads as an export. An estimate,
    no guarantee (EN) / Schätzung, ohne Gewähr (DE). ``saved``: the commander's entries by ShipID. ``now``
    is part of the signature the plan fixed; the answer holds nothing that moves with the clock, so it is
    not used."""
    evs = archive.events()
    lo = _last_loadout(evs)
    if lo is None:
        return {"empty": True}
    fl = archive.fleet()
    sid = lo.get("ShipID")
    sh = next((s for s in fl["ships"] if s["id"] == sid), {})
    ship = {"id": sid, "type": str(lo.get("Ship") or "").lower(), "name": lo.get("ShipName") or sh.get("name"),
            "type_name": sh.get("type_name") or tn.ship_name(lo.get("Ship"))}
    entry = saved.get(str(sid)) if isinstance(saved, dict) else None
    other_ship = isinstance(entry, dict) and _other_type(entry, ship["type"])
    target, unreadable = _stored_target(None if other_ship else entry, sid)
    out: Dict[str, Any] = {"ship": ship, "target": None, "rows": [], "counts": {k: 0 for k in STATES},
                           "materials": [], "engineers": [], "stats": _stat_block(target, lo),
                           "others": _others(saved or {}, fl, sid), "estimate": True}
    if unreadable:
        out["target_unreadable"] = True
    if other_ship:
        out["target_other_ship"] = True      # pasted for a ship that had this ShipID before: no target now
    if target is not None:
        out["target"] = {"name": entry.get("name") or target["name"], "pasted_at": entry.get("pasted_at"),
                         "link": target["link"], "ship_name": target["ship_name"], "unread": target["unread"]}
        out.update(compare(target, lo, _stored(archive, journal_dir, evs)))
        steps = open_steps(out["rows"])
        parts = _event_parts(archive)
        out["materials"] = _material_rows(steps, evs, parts)
        out["engineers"] = engineers_for(steps, parts["scan"])
    return out
