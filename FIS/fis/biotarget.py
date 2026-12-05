# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
BZ1 + BZ2 (5.2.0, user 28.11.2026): bio targets from what was learnt.

BZ1 - a targeted search for a species or genus (Stratum Tectonicas, say):
from every landable planet in the plugin database (every scan on this PC),
how often the target was found by planet class and atmosphere, and by the
class of the system's main star. That says which bodies and star classes
fit; the known planets nobody has sampled the target on yet are then ranked
by that chance, with "~", the 95 % range and "learnt from n".

BZ2 - the BRIEFING's "suited for valuable bio" for the jump target: the
same chance for the valuable species (worth at least VALUABLE_CR at the
commander's own sale price) - per known landable planet of the target, or,
where none is known yet, by the main star class.

Local only: the plugin database (read only) and the commander's own sales.
Nothing is guessed: without a sale there is no "valuable", without n there
is no chance.
"""

from __future__ import annotations

import json
import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = ["VALUABLE_CR", "targets", "search", "briefing"]

VALUABLE_CR = 10_000_000
MIN_N = 3
_SQL = ("SELECT b.sys_id64, b.name, b.planet_class, b.atmo_type, b.sig_bio, b.genuses, b.bio_species, "
        "s.name AS sys_name, s.star_class, s.x, s.y, s.z, s.visited FROM bodies b LEFT JOIN "
        "(SELECT id64, name, star_class, x, y, z, visited, MAX(quality) q FROM systems GROUP BY id64) s "
        "ON s.id64 = b.sys_id64 WHERE b.kind = 'Planet' AND b.landable = 1")
_CACHE: Dict[str, Any] = {"key": None, "rows": None}


def _rows(db: Any) -> List[Dict[str, Any]]:
    """Every landable planet with what it carried - kept while the database
    stands still."""
    key = (id(db), db.mtime())
    if _CACHE["key"] != key:
        rows = []
        for r in db.query(_SQL):
            d = dict(r)
            d["found"] = _found(d)
            rows.append(d)
        _CACHE.update(key=key, rows=rows)
    return _CACHE["rows"]


def _found(r: Dict[str, Any]) -> List[str]:
    """Species and genera seen on a planet, lower case."""
    out = [g.strip().lower() for g in str(r.get("genuses") or "").split(",") if g.strip()]
    try:
        for s in json.loads(r.get("bio_species") or "[]"):
            if isinstance(s, dict):
                out += [str(s.get(k) or "").lower() for k in ("species", "genus") if s.get(k)]
            elif s:
                out.append(str(s).lower())
    except ValueError:
        pass
    return out


def _star(sc: Any) -> str:
    s = str(sc or "?")
    return s[:2] if s[:1] in ("D", "N") else s[:1]


def _wilson(k: int, n: int) -> Tuple[Optional[float], Optional[float]]:
    from .learn import wilson
    return wilson(k, n)


def _has(r: Dict[str, Any], target: str) -> bool:
    t = target.lower()
    return any(f == t or f.startswith(t + " ") for f in r["found"])


def _learn(rows: Iterable[Dict[str, Any]], target: str) -> Dict[str, Dict[Any, List[int]]]:
    """[found, planets] per (planet class, atmosphere), planet class and main star."""
    out: Dict[str, Dict[Any, List[int]]] = {"pair": {}, "pclass": {}, "star": {}}
    for r in rows:
        hit = 1 if _has(r, target) else 0
        for kind, key in (("pair", (r["planet_class"], r["atmo_type"] or "None")),
                          ("pclass", r["planet_class"]), ("star", _star(r["star_class"]))):
            c = out[kind].setdefault(key, [0, 0])
            c[0] += hit
            c[1] += 1
    return out


def _chance(learnt: Dict[str, Dict[Any, List[int]]], r: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The chance of the target on this planet: by planet class and
    atmosphere when that pair has data, else by planet class."""
    for kind, key in (("pair", (r["planet_class"], r["atmo_type"] or "None")), ("pclass", r["planet_class"])):
        k, n = learnt[kind].get(key, (0, 0))
        if n >= MIN_N:
            lo, hi = _wilson(k, n)
            return {"p": round(100.0 * k / n, 1), "lo": lo, "hi": hi, "n": n, "basis": kind}
    return None


def _fits(learnt: Dict[str, Dict[Any, List[int]]], kind: str, top: int = 5) -> List[Dict[str, Any]]:
    """The groups where the target was found most often (n >= MIN_N)."""
    out = []
    for key, (k, n) in learnt[kind].items():
        if n >= MIN_N and k:
            lo, hi = _wilson(k, n)
            out.append({"key": list(key) if isinstance(key, tuple) else key, "found": k, "n": n,
                        "p": round(100.0 * k / n, 1), "lo": lo, "hi": hi})
    return sorted(out, key=lambda x: (-x["p"], -x["n"]))[:top]


def targets(db: Any, values: Dict[str, Dict[str, int]]) -> List[Dict[str, Any]]:
    """The species seen on this PC, the valuable ones (own sale price) first,
    for the search's choice."""
    seen: Dict[str, int] = {}
    for r in _rows(db):
        for f in r["found"]:
            if " " in f:
                seen[f] = seen.get(f, 0) + 1
    names = {k.lower(): k for k in values}
    out = [{"name": names.get(s, s.title()), "planets": n, "value": (values.get(names.get(s, "")) or {}).get("value")}
           for s, n in seen.items()]
    for s, v in values.items():
        if s.lower() not in seen:
            out.append({"name": s, "planets": 0, "value": v.get("value")})
    return sorted(out, key=lambda x: (-(x["value"] or 0), -x["planets"], x["name"]))


def search(db: Any, target: str, pos: Optional[Sequence[float]] = None, radius: Optional[float] = None,
           limit: int = 15) -> Dict[str, Any]:
    """BZ1: where the target fits and the known planets with the best chance."""
    rows = _rows(db)
    learnt = _learn(rows, target)
    found = sum(1 for r in rows if _has(r, target))
    best: Dict[Any, Dict[str, Any]] = {}
    for r in rows:
        if _has(r, target) or r["x"] is None:
            continue
        ly = math.dist(pos, (r["x"], r["y"], r["z"])) if pos else None
        if radius and ly is not None and ly > radius:
            continue
        c = _chance(learnt, r)
        if not c or not c["p"]:
            continue
        cur = best.get(r["sys_id64"])
        if cur is None or c["p"] > cur["p"]:
            best[r["sys_id64"]] = dict(c, system=r["sys_name"], body=r["name"], star=r["star_class"],
                                       ly=round(ly, 1) if ly is not None else None,
                                       visited=bool(r["visited"]), planet_class=r["planet_class"],
                                       atmo=r["atmo_type"])
    systems = sorted(best.values(), key=lambda x: (-x["p"], x["ly"] if x["ly"] is not None else 1e9))
    return {"target": target, "found": found, "planets": len(rows),
            "fits": {"pair": _fits(learnt, "pair"), "star": _fits(learnt, "star")},
            "systems": systems[:limit], "candidates": len(systems)}


def _valuable(values: Dict[str, Dict[str, int]]) -> List[str]:
    return [s for s, v in values.items() if (v.get("value") or 0) >= VALUABLE_CR]


def _by_star(rows: List[Dict[str, Any]], valuable: List[str], star: str) -> Optional[Dict[str, Any]]:
    """Share of known systems with that main star class where a valuable
    species was found."""
    sysk: Dict[Any, bool] = {}
    for r in rows:
        if _star(r["star_class"]) != star:
            continue
        sysk[r["sys_id64"]] = sysk.get(r["sys_id64"], False) or any(_has(r, v) for v in valuable)
    n, k = len(sysk), sum(1 for v in sysk.values() if v)
    if n < MIN_N:
        return None
    lo, hi = _wilson(k, n)
    return {"p": round(100.0 * k / n, 1), "lo": lo, "hi": hi, "n": n, "basis": "star", "key": star}


def briefing(db: Any, sys_id64: Optional[int], star: Optional[str],
             values: Dict[str, Dict[str, int]]) -> Optional[Dict[str, Any]]:
    """BZ2: {p, lo, hi, n, basis, body, species, why} - the chance of a
    valuable species in the target system, or {why} when it cannot be said."""
    valuable = _valuable(values)
    if not valuable:
        return {"why": "no own sale of a species worth %d M Cr yet" % (VALUABLE_CR // 1_000_000)}
    rows = _rows(db)
    here = [r for r in rows if sys_id64 is not None and r["sys_id64"] == sys_id64]
    best = None
    for sp in valuable:
        learnt = None
        for r in here:
            if _has(r, sp):
                return {"p": 100.0, "lo": None, "hi": None, "n": 1, "basis": "found", "body": r["name"],
                        "species": sp, "why": "already found there"}
            learnt = learnt or _learn(rows, sp)
            c = _chance(learnt, r)
            if c and (best is None or c["p"] > best["p"]):
                best = dict(c, body=r["name"], species=sp)
    if best:
        best["why"] = "%s on a %s" % (best["species"], (best.get("body") or "planet"))
        return best
    if here:
        return {"why": "no landable planet there fits a valuable species", "p": 0.0, "n": len(here),
                "basis": "bodies", "lo": None, "hi": None}
    s = _by_star(rows, valuable, _star(star)) if star else None
    if s:
        s["why"] = "by the main star %s" % _star(star)
        return s
    return {"why": "too little learnt for this star class"}
