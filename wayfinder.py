# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
WAYFINDER navigation (NH2, 5.2.0 - the user's name, 05.12.): hops through
the cockpit's NAVIGATION panel.

Where the galaxy map shows a wrong permit (Col 132 Sector, 05.12.) it can
select nothing - no route, not even a target. Only the NAVIGATION panel
works: it lists the systems up to about PANEL_LY, and those can be
selected there. So the range there is min(jump range, PANEL_LY), and a
neutron boost cannot be used.

plan() builds the shortest chain of such hops from where you are towards a
goal through the systems known (EDDiscovery's file, our database); rate()
says what a selection in the panel (journal FSDTarget) is worth: how much
closer it brings you, its class, whether it can be scooped. A system that
no database knows gets the centre of its boxel from the id64, marked "~".

Pure functions: no file, no network, no Tk.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

if __package__:
    from . import fuelsafe
    from . import procgen
else:                                      # from the FIS
    import fuelsafe  # type: ignore
    import procgen  # type: ignore

PANEL_LY = 20.0          # the farthest system the panel lists (live test 05.12.: "20.0Ly")
MAX_HOPS = 25

Pos = Tuple[float, float, float]

__all__ = ["PANEL_LY", "hop_limit", "plan", "approx_pos", "rate", "rate_text"]


def hop_limit(jump_range: Optional[float]) -> float:
    """The longest hop the panel allows with this jump range."""
    return min(float(jump_range), PANEL_LY) if jump_range and jump_range > 0 else PANEL_LY


def _cells(rows: List[Dict[str, Any]], size: float) -> Dict[Tuple[int, int, int], List[int]]:
    grid: Dict[Tuple[int, int, int], List[int]] = {}
    for i, r in enumerate(rows):
        grid.setdefault(tuple(int(math.floor(r["p"][k] / size)) for k in range(3)), []).append(i)
    return grid


def _near(grid, size: float, p: Sequence[float]) -> Iterable[int]:
    c = [int(math.floor(p[k] / size)) for k in range(3)]
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                yield from grid.get((c[0] + dx, c[1] + dy, c[2] + dz), ())


def plan(start: Sequence[float], goal: Sequence[float], systems: Iterable[Dict[str, Any]],
         hop: float, max_hops: int = MAX_HOPS) -> Optional[List[Dict[str, Any]]]:
    """
    The fewest hops of at most `hop` ly from start to goal through the known
    systems (dicts with name, x, y, z); among chains of the same length the
    one that ends each hop nearest the goal. Each hop: name, dist (ly),
    left (ly to the goal after it), and the system's own fields. The last
    hop is the goal (its known system's fields, or name None). None when no
    chain is found.
    """
    goal = tuple(float(v) for v in goal)
    rows, at_goal = [], {"name": None}
    for s in systems:
        p = (float(s["x"]), float(s["y"]), float(s["z"]))
        if math.dist(p, goal) < 0.05:
            at_goal = dict(s)
        elif math.dist(p, tuple(start)) > 0.05:
            rows.append(dict(s, p=p))
    grid = _cells(rows, hop)
    last = dict(at_goal, p=goal)
    if math.dist(tuple(start), goal) <= hop:
        return _chain([last], {0: None}, 0, tuple(start), goal)
    frontier: List[Tuple[Pos, Optional[int]]] = [(tuple(start), None)]   # type: ignore[list-item]
    back: Dict[int, Optional[int]] = {}
    for _ in range(max_hops):
        nxt: Dict[int, Optional[int]] = {}
        for p, at in frontier:
            for i in _near(grid, hop, p):
                if i in back or i in nxt or math.dist(p, rows[i]["p"]) > hop:
                    continue
                nxt[i] = at
        if not nxt:
            return None
        back.update(nxt)
        done = [i for i in nxt if math.dist(rows[i]["p"], goal) <= hop + 1e-9]
        if done:
            end = min(done, key=lambda i: math.dist(rows[i]["p"], goal))
            rows.append(last)
            back[len(rows) - 1] = end
            return _chain(rows, back, len(rows) - 1, tuple(start), goal)
        # keep the nearest few hundred to the goal: the chain heads there
        keep = sorted(nxt, key=lambda i: math.dist(rows[i]["p"], goal))[:400]
        frontier = [(rows[i]["p"], i) for i in keep]
    return None


def _chain(rows, back, end, start, goal) -> List[Dict[str, Any]]:
    seq = []
    i: Optional[int] = end
    while i is not None:
        seq.append(i)
        i = back[i]
    seq.reverse()
    out, prev = [], start
    for i in seq:
        r = rows[i]
        h = {k: v for k, v in r.items() if k != "p"}
        h.update(dist=round(math.dist(prev, r["p"]), 2), left=round(math.dist(r["p"], goal), 2))
        out.append(h)
        prev = r["p"]
    return out


def approx_pos(id64: Optional[int]) -> Optional[Pos]:
    """The centre of the boxel an id64 names - a system no database knows,
    within half a boxel ("~")."""
    if not id64:
        return None
    try:
        return tuple(procgen.decode_id64(int(id64))["center"])  # type: ignore[return-value]
    except (TypeError, ValueError):
        return None


def rate(here: Sequence[float], target: Sequence[float], goal: Optional[Sequence[float]],
         star_class: Optional[str], approx: bool = False) -> Dict[str, Any]:
    """What a selection in the panel is worth: hop length, how much closer
    it brings you to the goal (negative: leads away), class, scoopable."""
    d = math.dist(tuple(here), tuple(target))
    out: Dict[str, Any] = {"dist": round(d, 1), "in_panel": d <= PANEL_LY + 0.05, "approx": approx,
                           "star_class": star_class or None,
                           "scoop": bool(star_class) and fuelsafe.is_scoopable(star_class),
                           "closer": None, "left": None}
    if goal is not None:
        out["left"] = round(math.dist(tuple(target), tuple(goal)), 1)
        out["closer"] = round(math.dist(tuple(here), tuple(goal)) - out["left"], 1)
    return out


def rate_text(name: str, r: Dict[str, Any]) -> str:
    """One line for the overlay / panel."""
    t = "~" if r["approx"] else ""
    parts = ["%s %s%.1f ly" % (name, t, r["dist"])]
    if r["closer"] is not None:
        if r["closer"] > 0.05:
            parts.append("%s%.1f ly closer (%.1f to go)" % (t, r["closer"], r["left"]))
        else:
            parts.append("leads away %s%.1f ly" % (t, -r["closer"]))
    if r["star_class"]:
        parts.append("class %s%s" % (r["star_class"], ", scoopable" if r["scoop"] else ""))
    if not r["in_panel"]:
        parts.append("beyond the panel's %.1f ly" % PANEL_LY)
    return " | ".join(parts)
