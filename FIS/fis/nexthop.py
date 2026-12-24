# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NH1 (5.0, user 19.11.2026): the next hop, one jump at a time.

In some regions the galaxy map wrongly shows the systems as permit-locked,
so the game plots no route there: the commander selects one system after
the other in the map and jumps hop by hop. Hardly anyone flies there, so
the chance of a system nobody has visited is above the average.

This lists the systems within the ship's jump range (Loadout MaxJumpRange)
around the current position that this commander has not visited, from the
plugin database (journals, EDDiscovery, Spansh, EDSM; read only), each with
the chance of a find (FX5 target_odds), its information level (I1: "in no
database" / "not checked" / "in a database") and the distance. The best
come first: the higher chance, then the less known, then the nearer. A
position the plugin only estimated from the name (boxel centre) is marked
approximate. The list is worked out again at every request, so after each
jump it starts from the new position.

Most systems out there are in no database at all, so the list also names
the boxels within reach (mass codes b to e, BOXEL_MCS) whose survey is not
complete: their galaxy map search prefix ("Col 132 Sector AB-C c8-") lists
every system of that boxel in the map, also the ones nobody has visited -
the plugin's probe idea (procgen.boxel_prefix), for the next hop. Per mass
code the nearest boxels without a known system first, then the nearest.
The distance is to the boxel's centre (~, up to half the boxel's size).

The FIS only lists and copies the name for the galaxy map's search: it
sends nothing to the game.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from . import wayfind

LIMIT = 10
BOXEL_MCS = (1, 2, 3, 4)          # mass codes b-e: 20, 40, 80, 160 ly boxels
BOXELS_PER_MC = 2
LEVEL_RANK = {"unchecked": 0, "checked": 1, "stub": 2, "known": 3, "inhabited": 4}     # 5.6.0: + stub

_SQL = ("SELECT name, id64, x, y, z, quality, sources, star_class, visited FROM systems "
        "WHERE x BETWEEN ? AND ? AND y BETWEEN ? AND ? AND z BETWEEN ? AND ? AND x IS NOT NULL")


def _range(live: Dict[str, Any]) -> float:
    from .model import reach_now
    return reach_now(live)


def _near(db: Any, pos: List[float], rng: float) -> List[Dict[str, Any]]:
    """The systems in the cube around pos, one row per system (best position)."""
    x, y, z = pos
    best: Dict[str, Dict[str, Any]] = {}
    raw = [dict(r) for r in db.query(_SQL, (x - rng, x + rng, y - rng, y + rng, z - rng, z + rng))]
    for r in db.with_visits(raw):
        k = str(r.get("name") or "").lower()
        if k and (k not in best or (r.get("quality") or 0) > (best[k].get("quality") or 0)):
            best[k] = r
    return list(best.values())


def build_nexthop(db: Any, live: Dict[str, Any], evs: Optional[List[Dict[str, Any]]] = None,
                  fav: Optional[Dict[str, Any]] = None, limit: int = LIMIT, since: Optional[float] = None,
                  marked: Any = None) -> Dict[str, Any]:
    """{from, range_ly, rows: [{name, id, ly, level, approx, odds, star_class,
    value, gain, dead_end, scoop, permit_mark, beyond_panel}], total, value,
    best, why}. since: the "exist" reset mark of LEARNING STATUS (LN1), for
    the hop values (LN3); marked: own permit marks (WF4); evs and fav (the
    archive's events, the favourites) go to the fuel check (NS6), so the
    fuel stop of a ship without a scoop is the QRH's."""
    from .learn import target_odds
    from .model import Q_ESTIMATE, info_level
    cur = (live or {}).get("system") or {}
    pos, rng = cur.get("pos"), wayfind.reach(live or {}, _range(live or {}))   # WAYFINDER: NAV panel range
    out: Dict[str, Any] = {"from": cur.get("name"), "range_ly": round(rng, 2) or None, "rows": [], "total": 0,
                           "panel": wayfind.in_region(live)}
    if not pos or rng <= 0 or db is None or not db.has_table("systems"):
        out["why"] = "no position" if not pos else "no range" if rng <= 0 else "no database"
        return out
    regions = db.shell_regions()
    wide = _near(db, pos, 2 * rng)            # LN3: the hops' onward systems too
    rows, near = [], [r for r in wide if all(abs(a - b) <= rng for a, b in zip(pos, (r["x"], r["y"], r["z"])))]
    for r in near:
        ly = math.dist(pos, (r["x"], r["y"], r["z"]))
        if ly < 0.05 or ly > rng or r.get("visited") or (cur.get("name") or "").lower() == str(r["name"]).lower():
            continue
        level = info_level(r, regions)[0]
        rows.append({"name": r["name"], "id": r["id64"], "ly": round(ly, 2), "level": level,
                     "approx": (r.get("quality") or 0) <= Q_ESTIMATE, "star_class": r.get("star_class") or None,
                     "odds": target_odds(db, r["name"], r.get("star_class"), level, r["y"],
                                         pos=(r["x"], r["y"], r["z"])),
                     "_pos": (r["x"], r["y"], r["z"]), "_rank": LEVEL_RANK.get(level, 9)})
    rows.sort(key=lambda h: (-((h["odds"] or {}).get("p") or 0), h["_rank"], h["ly"]))
    _fuel_stop(db, live or {}, out, evs, fav)
    done = _done(db)
    out["value"] = _value(db, rows, pos, rng, wide, done, out, cur, since, marked)
    for h in rows:
        x, y, z = h.pop("_pos")                # where the maps draw it (GALAXY, 22.12.2026)
        h.update(x=x, y=y, z=z)
        h.pop("_rank", None)
    out.update(rows=rows[:limit], total=len(rows), boxels=_boxels(db, pos, rng, near, done))
    out["best"] = _best(rows)
    return out


def _value(db: Any, rows: List[Dict[str, Any]], pos: List[float], rng: float, wide: List[Dict[str, Any]],
           done: set, out: Dict[str, Any], cur: Dict[str, Any], since: Optional[float],
           marked: Any = None) -> Optional[Dict[str, Any]]:
    """LN3: value and sort the hops (hopvalue.rank); None when it cannot."""
    from . import hopvalue
    from .learn import exist_model
    from .model import plugin
    p = plugin()
    try:
        model = exist_model(db, since)
        ds = getattr(p, "deepspace", None)
        rm = getattr(p, "regionmap", None)
        return hopvalue.rank(rows, pg=getattr(p, "procgen", None), model=model,
                             region_of=rm.find_region if rm else None, here=pos, rng=rng,
                             panel=hopvalue.panel_range(model, wayfind.PANEL_LY), wide=wide, done=done,
                             sw=hopvalue.sweeps(db), fuel_level=_scoop_level(out.get("fuel") or {}),
                             scoopable=getattr(ds, "is_scoopable", None), cur_name=str(cur.get("name") or ""),
                             marked=marked)
    except Exception:                    # never lose the list over the values
        return None


def _scoop_level(fuel: Dict[str, Any]) -> Optional[str]:
    """The fuel level that puts scoop stars first - none for a ship without a fuel scoop."""
    return None if fuel.get("scoop") is False else fuel.get("level")


_BEST: Dict[str, Any] = {"key": None, "t": 0.0, "out": None}
BEST_TTL_S = 10.0


def best_for_wayfinder(db: Any, live: Dict[str, Any], since: Optional[float] = None,
                       now: Optional[float] = None, marked: Any = None) -> Optional[Dict[str, Any]]:
    """LN3: the best hop for the search for the BRIEFING's WAYFINDER row -
    worked out at most every BEST_TTL_S for the same place and reach (the
    BRIEFING asks often)."""
    import time
    now = time.time() if now is None else now
    cur = (live or {}).get("system") or {}
    key = repr((id(db), cur.get("pos"), _range(live or {}), (live or {}).get("unrouted"), since))
    if _BEST["key"] == key and now - _BEST["t"] < BEST_TTL_S:
        return _BEST["out"]
    out = build_nexthop(db, live, since=since, marked=marked).get("best")
    _BEST.update(key=key, t=now, out=out)
    return out


def _best(rows: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """LN3: the best hop for the search, for WAYFINDER - with its reason."""
    h = rows[0] if rows else None
    if h is None or h.get("value") is None or h.get("dead_end") or h.get("beyond_panel"):
        return None
    keys = ("name", "ly", "approx", "value", "gain", "odds", "scoop", "star_class", "permit_mark")
    return {k: h.get(k) for k in keys}


def _done(db: Any) -> set:
    """The boxels whose survey is complete (plugin table boxels)."""
    return {r["key"] for r in db.query("SELECT key FROM boxels WHERE complete=1")} if db.has_table("boxels") else set()


def _fuel_stop(db: Any, live: Dict[str, Any], out: Dict[str, Any], evs: Optional[List[Dict[str, Any]]] = None,
               fav: Optional[Dict[str, Any]] = None) -> None:
    """SG2 (5.2.0): at 2 jumps of fuel or fewer the fuel stop comes first
    (NS6: without a fuel scoop a station or carrier with a fitting pad)."""
    from .fuelsafety import fuel_safety
    try:
        fs = fuel_safety(db, live, evs, fav)
    except Exception:            # never lose the list over the fuel check
        return
    if fs.get("stop"):
        out["fuel_stop"] = fs["stop"]
    if fs.get("level"):
        out["fuel"] = {k: fs.get(k) for k in ("level", "jumps_left", "reach_ly", "near", "est", "scoop")}


def _boxels(db: Any, pos: List[float], rng: float, near: List[Dict[str, Any]], done: set
            ) -> List[Dict[str, Any]]:
    """The boxels within reach whose survey is not complete, with the search
    prefix for the galaxy map (see the module text). Empty without procgen."""
    from .model import plugin
    pg = getattr(plugin(), "procgen", None)
    if pg is None:
        return []
    known: Dict[str, int] = {}
    for r in near:
        pn = pg.parse_name(r.get("name") or "")
        if pn is not None:
            known[pn.boxel_key] = known.get(pn.boxel_key, 0) + 1
    out: List[Dict[str, Any]] = []
    for mc in BOXEL_MCS:
        cand = []
        for g in pg.boxels_in_sphere(mc, pos, rng):
            ly = math.dist(pos, pg.boxel_center(g, mc))
            # every name of the boxel: where a hand-authored sphere (Col 121 ...) cuts it,
            # its systems inside carry that sector's name (user 05.12.)
            for name, rel in (pg.boxel_labels(g, mc) if ly <= rng else []):
                key = pg.boxel_key_of(name, mc, rel)
                if key and key not in done:
                    cand.append((known.get(key, 0) > 0, ly, key))
        for has, ly, key in sorted(cand)[:BOXELS_PER_MC]:
            out.append({"prefix": pg.boxel_prefix(key), "mc": "abcdefgh"[mc], "ly": round(ly, 1),
                        "half": round(pg.boxel_size(mc) / 2, 1), "known": known.get(key, 0)})
    return out
