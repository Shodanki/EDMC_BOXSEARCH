# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
COLONY CANDIDATES (5.3, Z2): "you scanned these systems, and they would
make good colonies" - from the plugin's own database only.

Every system with scanned bodies that is not known as inhabited gets a
score made of plain reasons, each with its points and a cap, so the list
explains itself:

  elw / ww / aw   Earth-like, water and ammonia worlds
  terra           terraformable bodies
  lifegg          gas giants with water- or ammonia-based life
  rings           planets with rings; belts around stars count less
  bio / geo       bodies with biological / geological signals
  land            landable bodies (surface settlements)
  bodies          size of the system
  scoop           a scoopable main star (KGBFOAM) for the haulers
  near            within RULE_LY of a populated system the plugin knows

Nearness: the game lets a commander claim a system within about 15 ly of
a populated system (Trailblazers, 2025; the number most guides give, not
confirmed by a current patch note). The plugin knows only the populated
systems it saw in the journal (I1, source 'inhabited': population,
factions or a station). So "within 15 ly" is certain, a larger distance is
only an upper bound - a populated system you never visited may be closer.
A system colonised after your last visit still counts as free here.

Reads the database read-only; nothing is sent.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

RULE_LY = 15.0
MAX_ROWS = 500

# reason -> (points per item, items counted at most)
WEIGHTS: Dict[str, Tuple[int, int]] = {
    "elw": (30, 2), "ww": (15, 3), "aw": (15, 3), "terra": (8, 5), "lifegg": (4, 3),
    "rings": (5, 4), "belts": (2, 2), "bio": (3, 6), "geo": (2, 5), "land": (1, 10),
    "bodies": (1, 8), "scoop": (5, 1), "near": (15, 1),
}
ORDER = tuple(WEIGHTS)


def body_features(b: Any) -> List[str]:
    """The reasons one body row gives (planet class, terraform, signals, rings)."""
    pc = (b["planet_class"] or "").lower()
    out = []
    if pc.startswith("earthlike"):
        out.append("elw")
    elif pc.startswith("water world"):
        out.append("ww")
    elif pc.startswith("ammonia world"):
        out.append("aw")
    elif "gas giant with" in pc and "life" in pc:
        out.append("lifegg")
    if (b["terraform"] or "").lower().startswith("terraformable"):
        out.append("terra")
    if b["ring_classes"]:
        out.append("belts" if b["kind"] == "Star" else "rings")
    if b["sig_bio"]:
        out.append("bio")
    if b["sig_geo"]:
        out.append("geo")
    if b["landable"]:
        out.append("land")
    return out


def score(counts: Dict[str, int]) -> Tuple[int, List[Dict[str, Any]]]:
    """Points and the reasons behind them: [{k, n, p}] in a fixed order."""
    reasons = []
    for k in ORDER:
        n = counts.get(k) or 0
        if n <= 0:
            continue
        per, cap = WEIGHTS[k]
        reasons.append({"k": k, "n": n, "p": per * min(n, cap)})
    return sum(r["p"] for r in reasons), reasons


def nearest(pos: Optional[Tuple[float, float, float]],
            populated: Iterable[Tuple[str, float, float, float]]) -> Optional[Dict[str, Any]]:
    """The nearest populated system the plugin knows, {name, ly}, or None."""
    if pos is None:
        return None
    best = None
    for name, x, y, z in populated:
        d = math.dist(pos, (x, y, z))
        if best is None or d < best[1]:
            best = (name, d)
    return {"name": best[0], "ly": round(best[1], 1)} if best else None


def _scanned(bodies: List[Any]) -> int:
    """Stars, planets and moons; belt clusters and rings are no bodies of the game's count."""
    return sum(1 for b in bodies if b["kind"] in ("Star", "Planet"))


def scoops(star: Optional[str]) -> bool:
    """Whether a fuel scoop works at the main star - the plugin's rule, not the first letter."""
    from .model import is_scoopable
    return is_scoopable(star)


def _counts(bodies: List[Any], body_count: Optional[int], star: Optional[str]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for b in bodies:
        for k in body_features(b):
            counts[k] = counts.get(k, 0) + 1
    n = max(int(body_count or 0), _scanned(bodies))
    counts["bodies"] = n // 3
    counts["scoop"] = 1 if scoops(star) else 0
    return counts


def _main_star(row: Any, bodies: List[Any]) -> Optional[str]:
    if row["star_class"]:
        return row["star_class"]
    stars = sorted((b for b in bodies if b["kind"] == "Star"), key=lambda b: b["body_id"])
    return stars[0]["star_type"] if stars else None


def candidate(row: Any, bodies: List[Any], populated: List[Tuple[str, float, float, float]]) -> Dict[str, Any]:
    """One list row: score, reasons, nearest known populated system."""
    star = _main_star(row, bodies)
    counts = _counts(bodies, row["body_count"], star)
    pos = (row["x"], row["y"], row["z"]) if row["x"] is not None and (row["quality"] or 0) > 10 else None
    near = nearest(pos, populated)
    within = bool(near and near["ly"] <= RULE_LY)
    counts["near"] = 1 if within else 0
    pts, reasons = score(counts)
    return {"name": row["name"], "id64": row["id64"], "score": pts, "reasons": reasons,
            "near": near, "within": within, "star": star,
            "bodies": max(int(row["body_count"] or 0), _scanned(bodies)), "scanned": _scanned(bodies),
            "visited": bool(row["visited"]), "pos_known": pos is not None}


_POPULATED = ("SELECT name, x, y, z FROM systems WHERE (',' || COALESCE(sources, '') || ',') LIKE '%,inhabited,%' "
              "AND x IS NOT NULL AND quality > 10")
_SYSTEMS = ("SELECT name, id64, x, y, z, quality, star_class, body_count, sources, visited FROM systems "
            "WHERE id64 IN (SELECT DISTINCT sys_id64 FROM bodies)")
_BODIES = ("SELECT sys_id64, body_id, kind, planet_class, terraform, landable, sig_bio, sig_geo, ring_classes, "
           "star_type FROM bodies")


def build(db: Any) -> Dict[str, Any]:
    """The candidate list, best first, from the database (read-only)."""
    populated = [(r["name"], r["x"], r["y"], r["z"]) for r in db.query(_POPULATED)]
    by_sys: Dict[int, List[Any]] = {}
    for b in db.query(_BODIES):
        by_sys.setdefault(b["sys_id64"], []).append(b)
    rows, skipped = [], 0
    for s in db.query(_SYSTEMS):
        if "inhabited" in (s["sources"] or "").split(","):
            skipped += 1
            continue
        c = candidate(s, by_sys.get(s["id64"]) or [], populated)
        if any(r["k"] != "near" for r in c["reasons"]):        # nearness alone is no candidate
            rows.append(c)
    rows.sort(key=lambda c: (-c["score"], c["near"]["ly"] if c["near"] else 1e9, c["name"]))
    return {"rows": rows[:MAX_ROWS], "total": len(rows), "populated_known": len(populated),
            "inhabited_skipped": skipped, "rule_ly": RULE_LY,
            "weights": {k: {"per": p, "cap": c} for k, (p, c) in WEIGHTS.items()}}
