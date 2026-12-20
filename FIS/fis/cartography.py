# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
STAR CHART NEARBY (5.6.0, 20.12.2026): the GALAXY layer around your ship.

The near range at a glance, for the 3D map's layer and its "room" view:

  systems    known systems in the radius with their star class and data
             level: visited, known, or "name only" (Spansh stub)
  gaps       names missing in the number row of a boxel we know (n2 between
             known ones), and the next number after the highest ("after") -
             each a system that very likely exists
  unchecked  boxels of mass code a and b in the radius with no system known
             and not in the plugin's survey (table boxels)
  order      the plugin's flight list (meta flight_order, written by the
             plugin's flightshare.py) - or, without it, nearest first over
             the gaps and unvisited systems, marked as a suggestion
  counts     the numbers for the side frame

The radius follows the density: about DENSE known systems, at least the
panel range PANEL_LY, at most MAX_LY.

Reads the plugin database only.
"""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .data import Database

PANEL_LY = 20.0          # the navigation panel's range: the smallest radius
MAX_LY = 60.0
DENSE = 150              # known systems the radius tries to hold
ORDER_N = 25             # flight list entries drawn
STUB = "spansh_stub"     # pseudo source of a name-only system (plugin 5.6.0)


def _plugin():
    from .model import plugin
    return plugin()


def _r(v: float, nd: int = 2) -> float:
    return round(float(v), nd)


def radius_for(dists: Sequence[float]) -> float:
    """The chart radius: the distance of the DENSE-th nearest known system,
    within PANEL_LY .. MAX_LY; MAX_LY when fewer are known."""
    ds = sorted(dists)
    if len(ds) < DENSE:
        return MAX_LY
    return _r(min(MAX_LY, max(PANEL_LY, ds[DENSE - 1])), 1)


def _star_classes(db: Database, ids: List[int]) -> Dict[int, str]:
    """The main star's class of each system from its scanned bodies."""
    out: Dict[int, str] = {}
    if not ids or not db.has_table("bodies"):
        return out
    for i in range(0, len(ids), 400):
        part = ids[i:i + 400]
        rows = db.query("SELECT sys_id64, star_type FROM bodies WHERE star_type IS NOT NULL AND sys_id64 IN (%s) "
                        "ORDER BY sys_id64, body_id" % ",".join("?" * len(part)), tuple(part))
        for r in rows:
            out.setdefault(r["sys_id64"], r["star_type"])
    return out


def _level(row: Any) -> str:
    if row["visited"]:
        return "visited"
    return "stub" if STUB in (row["sources"] or "").split(",") else "known"


def _systems(db: Database, you: Sequence[float]) -> Tuple[List[Dict[str, Any]], float, set]:
    """Known systems in the radius, the radius, and every name seen near."""
    reach = MAX_LY + 10
    rows = db.query("SELECT name, id64, x, y, z, visited, sources, star_class FROM systems "
                    "WHERE x IS NOT NULL AND x BETWEEN ? AND ? AND y BETWEEN ? AND ? AND z BETWEEN ? AND ?",
                    (you[0] - reach, you[0] + reach, you[1] - reach, you[1] + reach, you[2] - reach, you[2] + reach))
    near = [(math.dist((r["x"], r["y"], r["z"]), you), r) for r in rows]
    radius = radius_for([d for d, _ in near])
    inside = sorted(((d, r) for d, r in near if d <= radius), key=lambda p: p[0])
    stars = _star_classes(db, [r["id64"] for _, r in inside if r["id64"] and not r["star_class"]])
    out = [{"n": r["name"], "id": r["id64"], "x": _r(r["x"]), "y": _r(r["y"]), "z": _r(r["z"]),
            "star": r["star_class"] or stars.get(r["id64"]), "level": _level(r), "ly": _r(d, 1)}
           for d, r in inside]
    return out, radius, {r["name"] for _, r in near}


def _absent(db: Database) -> set:
    return {r["name"] for r in db.query("SELECT name FROM absent")} if db.has_table("absent") else set()


def _boxel_rows(pg: Any, systems: List[Dict[str, Any]]) -> Dict[tuple, Dict[str, Any]]:
    """Known systems grouped by physical boxel: (mc, index) -> name parts, numbers."""
    box: Dict[tuple, Dict[str, Any]] = {}
    for s in systems:
        pn = pg.parse_name(s["n"] or "")
        if pn is None:
            continue
        g = tuple(pg.boxel_index_of_coords(s["x"], s["y"], s["z"], pn.mc))
        b = box.setdefault((pn.mc, g), {"pn": pn, "n2": set()})
        b["n2"].add(pn.n2)
    return box


def _known_n2(db: Database, pg: Any, pn: Any) -> set:
    """Every number n2 the database knows in this boxel, near or not: a boxel of mass code d to h
    is 80 to 1280 ly wide, most of its known systems lie outside the chart's query cube (audit
    20.12.2026, P-2: they were reported as gaps)."""
    key = pn.boxel_key
    pre = pg.boxel_prefix(key)
    out = set()
    # a range on the name key, not LIKE: it walks the primary key index, LIKE would read every row
    for r in db.query("SELECT name FROM systems WHERE name >= ? AND name < ?", (pre, pre + "\uffff")):
        p = pg.parse_name(r["name"] or "")
        if p is not None and p.boxel_key == key:
            out.add(p.n2)
    return out


def _gaps(db: Database, pg: Any, box: Dict[tuple, Dict[str, Any]], names: set, absent: set,
          you: Sequence[float], radius: float) -> List[Dict[str, Any]]:
    """Unknown numbers between and just after the known ones of each boxel with a known system near -
    only boxels whose centre (where a gap is drawn) lies inside the chart."""
    out = []
    for (mc, g), b in box.items():
        c = pg.boxel_center(g, mc)
        if math.dist(c, you) > radius:
            continue
        b["n2"] |= _known_n2(db, pg, b["pn"])
        top = max(b["n2"])
        for n2 in range(0, top + 2):
            if n2 in b["n2"]:
                continue
            nm = b["pn"].with_n2(n2)
            if nm in names or nm in absent:
                continue
            out.append({"n": nm, "x": _r(c[0], 1), "y": _r(c[1], 1), "z": _r(c[2], 1), "mc": "abcdefgh"[mc],
                        "kind": "after" if n2 > top else "gap", "ly": _r(math.dist(c, you), 1)})
    return out


def _surveyed(db: Database) -> set:
    """Boxel keys ("Sector AB-C b1") the plugin's survey has looked at."""
    return {r["key"] for r in db.query("SELECT key FROM boxels")} if db.has_table("boxels") else set()


def _unchecked(pg: Any, box: Dict[tuple, Dict[str, Any]], you: Sequence[float],
               radius: float, surveyed: set) -> List[Dict[str, Any]]:
    out = []
    for mc in (0, 1):
        for g in pg.boxels_in_sphere(mc, you, radius):
            g = tuple(g)
            if (mc, g) in box:
                continue
            c = pg.boxel_center(g, mc)
            if math.dist(c, you) > radius:
                continue
            lab = pg.boxel_labels(g, mc)
            nm = pg.make_name(lab[0][0], mc, lab[0][1], 0) if lab else None
            # the boxels key, not the name cut at its last dash: with n1 = 0 there is no dash before
            # n2 ("Synuefe ZO-A a0") - audit 20.12.2026, P-3
            if nm and any(pg.boxel_key_of(sec, mc, idx) in surveyed for sec, idx in lab):
                continue
            out.append({"n": nm, "x": _r(c[0], 1), "y": _r(c[1], 1), "z": _r(c[2], 1), "mc": "ab"[mc],
                        "ly": _r(math.dist(c, you), 1)})
    return out


def plugin_order(meta: Dict[str, str]) -> Optional[List[Dict[str, Any]]]:
    """The plugin's flight list from meta flight_order: [{n, kind, x, y, z}] -
    targets without a position left out; None when there is none."""
    try:
        rec = json.loads(meta.get("flight_order") or "null")
    except ValueError:
        return None
    if not isinstance(rec, dict) or not rec.get("targets"):
        return None
    out = []
    for t in rec["targets"][:ORDER_N]:
        p = t.get("p") if isinstance(t, dict) else None
        if isinstance(p, list) and len(p) == 3 and all(isinstance(v, (int, float)) for v in p):
            out.append({"n": t.get("name"), "kind": t.get("kind"), "x": p[0], "y": p[1], "z": p[2]})
    return out or None


def nearest_order(you: Sequence[float], todo: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Nearest first from you over the points given, at most ORDER_N."""
    left, here, out = list(todo), tuple(you), []
    while left and len(out) < ORDER_N:
        k = min(range(len(left)), key=lambda j: math.dist((left[j]["x"], left[j]["y"], left[j]["z"]), here))
        p = left.pop(k)
        out.append({"n": p["n"], "kind": p.get("kind") or "system", "x": p["x"], "y": p["y"], "z": p["z"]})
        here = (p["x"], p["y"], p["z"])
    return out


def build(db: Database, you: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The star chart around `you` ({name, x, y, z}); empty without a position."""
    if not you or you.get("x") is None or not db.has_table("systems"):
        return {"you": None, "radius": None, "systems": [], "gaps": [], "unchecked": [], "order": None,
                "counts": None}
    at = (float(you["x"]), float(you["y"]), float(you["z"]))
    pg = _plugin().procgen
    systems, radius, names = _systems(db, at)
    box = _boxel_rows(pg, systems)
    gaps = _gaps(db, pg, box, names, _absent(db), at, radius)
    unchecked = _unchecked(pg, box, at, radius, _surveyed(db))
    pts = plugin_order(db.meta())
    order = {"source": "plugin", "points": pts} if pts else {
        "source": "nearest",
        "points": nearest_order(at, gaps + [dict(s, kind="system") for s in systems if s["level"] != "visited"])}
    counts = {"known": sum(1 for s in systems if s["level"] == "known"),
              "visited": sum(1 for s in systems if s["level"] == "visited"),
              "stub": sum(1 for s in systems if s["level"] == "stub"),
              "gaps": sum(1 for g in gaps if g["kind"] == "gap"), "after": sum(1 for g in gaps if g["kind"] == "after"),
              "unchecked": len(unchecked)}
    return {"you": {"name": you.get("name"), "x": at[0], "y": at[1], "z": at[2]}, "radius": radius,
            "panel": PANEL_LY, "systems": systems, "gaps": gaps, "unchecked": unchecked, "order": order,
            "counts": counts}
