# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
SG2 (5.2.0): fuel safety in the FIS - jumps left, the nearest scoop star the
fuel still reaches, and at 2 jumps or fewer the fuel stop that NEXT HOP puts
first. The rules are the plugin's (fuelsafe.py); the data is the plugin
database (read only) and the live state - nothing online.

SG3 (Fuel Rats) and SG4 (QRH) ask the same function.

NS6 (5.4.0): a ship without a fuel scoop gets the stations and carriers with
a landing pad it fits instead (key "refuel"; the rules are the plugin's
refuel.py), nearest first, from - all read only, the FIS never asks online:

* the plugin database: the stations and carriers the commander docked at
  (refuel_points) and the stored answers of the plugin's one online lookup
  (refuel_online, each with its age) - unless the plugin's switch *fuel
  stops online* is off, then none (C-02); the own fleet carrier only where it
  is parked now (meta carrier_pos), never at an old docking spot;
* the FIS archive's own Docked events (journals and the EDD archive);
* the known carriers of the favourites file (FavouriteStore).

As in the plugin, the stored online answers count only when nothing
docked at (or a known carrier) is in reach. At 2 jumps or fewer the nearest
one is the fuel stop.

NS6 (5.4.0), the plotted route (route_refuel): the plugin's refuel.route_plan
- enough fuel, a refuel stop beside the route, a station behind us, or
one-way - with the same points plus the docked-at ones in a box along the
route up to the critical jump (as refuelguard.refresh_route). The stored
online answers join only when the local points give no stop beside the
route (one-way, or only a station behind us) - local first, the plugin's
order too.
"""

from __future__ import annotations

import math
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import wayfind

__all__ = ["fuel_safety", "event_points", "route_refuel", "scoop_ahead", "star_class_here"]

_SETTINGS: Optional[Callable[[], Optional[Dict[str, Any]]]] = None
NEAR_KEYS = ("name", "system", "dist", "pad", "kind", "source", "age_s")
_EVC_LOCK = threading.Lock()
_EVC: Dict[str, Any] = {"key": None, "points": []}


def use_settings(fn: Optional[Callable[[], Optional[Dict[str, Any]]]]) -> None:
    """C-02 (5.4): the function that reads the plugin's settings (the FIS
    config's _plugin_settings); None forgets it."""
    global _SETTINGS
    _SETTINGS = fn


def online_allowed() -> bool:
    """False only when the plugin's switch "fuel stops online"
    (shboxsearch_refuel_online) is read and off; unreadable or unknown
    settings behave as before (stored answers shown)."""
    try:
        cfg = _SETTINGS() if _SETTINGS is not None else None
        v = cfg.get("shboxsearch_refuel_online") if isinstance(cfg, dict) else None
    except Exception:
        return True
    return not (v is False or (v is not None and str(v).strip().lower() in ("false", "0")))


def star_class_here(live: Dict[str, Any], db: Any = None) -> Optional[str]:
    """KOMFORT: the main star class of the current system - the live state's
    (StartJump + FSDJump with the same address, live.py), else the plugin
    database's (read only: the system row, journal / EDSM / NavRoute); None
    when unknown. FSDJump, Location and CarrierJump carry none themselves."""
    cur = (live or {}).get("system") or {}
    if cur.get("star_class"):
        return cur["star_class"]
    try:
        row = db.system_by_id64(cur["id64"]) if db is not None and cur.get("id64") else None
        return (row["star_class"] or None) if row is not None else None
    except Exception:
        return None


def scoop_ahead(live: Dict[str, Any], db: Any = None, jumps_left: Optional[int] = None) -> Optional[bool]:
    """KOMFORT: is a scoop star at hand - the plugin's rule (fuelsafe.scoop_ahead)
    over the current star and the plotted route (live["navroute"], the
    NavRoute.json hops; its entry for the current system counts once, a
    route without it adds nothing). Worked out now, never kept. None when
    unknown or with a plugin older than 5.4. `jumps_left`: the tank's full
    jumps (default: the live fuel state's)."""
    from .model import _fuel_state, plugin
    fsm = getattr(plugin(), "fuelsafe", None)
    if fsm is None or not hasattr(fsm, "scoop_ahead"):
        return None
    if jumps_left is None:
        jumps_left = _fuel_state(live or {}).jumps_left
    route = (live or {}).get("navroute") or []
    name = ((live or {}).get("system") or {}).get("name")
    idx = None
    for i, h in enumerate(route):
        if h.get("name") == name:
            idx = i
    here = star_class_here(live, db) or (route[idx].get("star_class") if idx is not None else None)
    hops = [here] + [h.get("star_class") for h in route[idx + 1:]] if idx is not None else [here]
    return fsm.scoop_ahead(hops, jumps_left)


def _now() -> float:
    """The time the checks are made at (tests set it)."""
    return time.time()


def fuel_safety(db: Any, live: Dict[str, Any], evs: Optional[List[Dict[str, Any]]] = None,
                fav: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{level, jumps_left, reach_ly, pct, near, est, stop, why}: level None /
    "low" / "critical"; near the nearest reachable scoop star {name, dist,
    star_class, source}; est the learnt share {p, n, mc} for "~"; stop the
    fuel stop {name, dist, star_class, reason} at 2 jumps or fewer.

    NS6 (5.4): without a fuel scoop "refuel" {pad, near: [{name, system,
    dist, pad, kind, source, age_s}] (at most refuel.LIST_N), online_checked}
    and the stop {name (the system), station, pad, dist, reason} - with a
    plugin older than 5.4 no "refuel" and no stop. evs: the FIS archive's
    events; fav: {"commanders": {fid: favourites}} (FavouriteStore.get)."""
    from .model import _fuel_state, plugin
    fsm = getattr(plugin(), "fuelsafe", None)
    out: Dict[str, Any] = {"level": None, "jumps_left": None, "reach_ly": None, "pct": None,
                           "near": None, "est": None, "stop": None}
    if fsm is None:
        out["why"] = "plugin older than 5.2"
        return out
    fs = _fuel_state(live or {})
    if fs.capacity <= 0:
        out["why"] = "no ship data yet"
        return out
    jl = fs.jumps_left
    out["scoop"] = getattr(fs, "scoop", None)
    reach = wayfind.reach(live, fsm.safe_range(fs))      # WAYFINDER: only the NAV panel's range can be selected
    out.update(level=fsm.level_of(jl, fs.topped), jumps_left=jl, reach_ly=round(reach, 1), pct=round(fs.pct, 1))
    if out["scoop"] is False:
        out["why"] = "no fuel scoop fitted"        # NS1: no scoop star is looked for
        rf = getattr(plugin(), "refuel", None)
        if rf is not None:                         # NS6: a station or carrier with a fitting pad
            out["refuel"], first = _refuel(rf, db, live, fs, reach, evs, fav, _now())
            out["stop"] = rf.stop_for(jl, first)
        return out
    cur = (live or {}).get("system") or {}
    pos = cur.get("pos")
    if not pos or db is None or not db.exists or not db.has_table("systems"):
        out["why"] = "no position" if not pos else "no database"
        return out
    cx = db.connect()
    try:
        radius = min(fsm.NEAR_R, max(reach, float(fs.max_jump or 0.0)))
        near = fsm.nearest_scoop(fsm.scoop_rows(cx, pos, radius), pos, reach)
        share = fsm.masscode_share((r[0], r[1]) for r in cx.execute(
            "SELECT id64, star_class FROM systems WHERE star_class IS NOT NULL AND star_class != '' "
            "AND id64 IS NOT NULL"))
    finally:
        cx.close()
    mc = (int(cur["id64"]) & 7) if cur.get("id64") else None
    out.update(near=_clean(near), est=fsm.estimate_here(share, mc), stop=fsm.fuel_stop(jl, near))
    return out


def _clean(near: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Only what the browser shows."""
    if not near:
        return None
    return {"name": near["name"], "dist": near["dist"], "star_class": near.get("star_class"),
            "source": near.get("source")}


def event_points(rf: Any, evs: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """refuel.points_from_events of the archive's events, kept while the
    events are the same (the archive hands out a new list with the same
    event dicts; QRH and NEXT HOP ask often)."""
    if not evs:
        return []
    first, last = evs[0], evs[-1]
    with _EVC_LOCK:
        k = _EVC["key"]
        if k is not None and k[0] == len(evs) and k[1] is first and k[2] is last:
            return _EVC["points"]
    points = rf.points_from_events(evs)
    with _EVC_LOCK:
        _EVC.update(key=(len(evs), first, last), points=points)
    return points


def _online(rf: Any, db: Any, pos: List[float], now: float) -> Tuple[List[Dict[str, Any]], Optional[float]]:
    """The points of the plugin's stored online answers (fresh ones only)
    and the time of the newest fresh answer asked around a circle that holds
    `pos` (None without one). Nothing while the plugin's switch "fuel stops
    online" is off (C-02)."""
    if not online_allowed():
        return [], None
    if not db.has_table("refuel_online"):
        return [], None
    rows = db.query("SELECT ts, rows, ref_x, ref_y, ref_z, radius FROM refuel_online")
    points = rf.online_points(((r[0], r[1]) for r in rows), now)
    here = [r[0] for r in rows if isinstance(r[0], (int, float)) and now - r[0] < rf.CACHE_S
            and None not in (r[2], r[3], r[4], r[5]) and math.dist(pos, (r[2], r[3], r[4])) <= r[5]]
    return points, (max(here) if here else None)


def _own_carrier(rf: Any, cx: Any) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """(callsign, refuel point) of the own fleet carrier, as the plugin's
    refuelguard._own_carrier: the point at the position sysdb.set_carrier
    keeps in meta, only when a Docked there listed refuel (a refuel_points
    row exists); (None, None) without a callsign."""
    try:
        meta = dict(cx.execute("SELECT k, v FROM meta WHERE k IN ('carrier_callsign', 'carrier_pos', "
                               "'carrier_system')").fetchall())
    except sqlite3.Error:
        return None, None
    own = meta.get("carrier_callsign") or None
    p = rf.carrier_row(cx, own) if own else None
    try:
        xyz = [float(c) for c in str(meta.get("carrier_pos") or "").split(",")]
    except ValueError:
        xyz = []
    if p is None or len(xyz) != 3:
        return own, None
    p.update(x=xyz[0], y=xyz[1], z=xyz[2], system=meta.get("carrier_system") or p.get("system"), own=True)
    return own, p


def _sources(rf: Any, db: Any, pos: List[float], reach: float, evs: Optional[List[Dict[str, Any]]],
             fav: Optional[Dict[str, Any]], now: float
             ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Optional[float], Optional[str]]:
    """The local refuel points near `pos` (docked at, the own carrier, the
    favourites' carriers - the plugin's refuelguard.local_points; any other
    entry named like the own carrier is dropped, refuel.not_own), the
    points of the stored online answers, the time of the online answer for
    here and the own carrier's callsign."""
    local: List[Dict[str, Any]] = []
    online: List[Dict[str, Any]] = []
    checked, own, mine = None, None, None
    if db is not None and db.exists and db.has_table("refuel_points") and db.has_table("systems"):
        cx = db.connect()
        try:
            local = rf.local_rows(cx, pos, reach)
            own, mine = _own_carrier(rf, cx)
        finally:
            cx.close()
    if db is not None and db.exists:
        online, checked = _online(rf, db, pos, now)
    cmdrs = (fav or {}).get("commanders") if isinstance(fav, dict) else None
    favs = [p for fid in (cmdrs if isinstance(cmdrs, dict) else {}) for p in rf.points_from_favourites(fav, fid)]
    journal = rf.not_own(local + event_points(rf, evs) + favs, own) + ([mine] if mine else [])
    return rf.unique_points(journal), rf.unique_points(online), checked, own


def _refuel(rf: Any, db: Any, live: Dict[str, Any], fs: Any, reach: float, evs: Optional[List[Dict[str, Any]]],
            fav: Optional[Dict[str, Any]], now: float) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """({pad, near, online_checked}, the nearest usable point or None)."""
    need = rf.pad_for(getattr(fs, "ship_type", None))
    pos = ((live or {}).get("system") or {}).get("pos")
    out: Dict[str, Any] = {"pad": need, "near": [], "online_checked": None}
    if not pos:
        return out, None
    local, online, out["online_checked"], _own = _sources(rf, db, list(pos), reach, evs, fav, now)
    near = rf.nearest(local, pos, reach, need, now, rf.LIST_N)
    if not near:                                   # the plugin's order: online only when nothing local is in reach
        near = rf.nearest(online, pos, reach, need, now, rf.LIST_N)
    out["near"] = [_row(rf, p, now) for p in near]
    return out, (near[0] if near else None)


def _row(rf: Any, p: Dict[str, Any], now: float) -> Dict[str, Any]:
    """Only what the browser shows; age_s: seconds since the time the age
    is told from (refuel.shown_ts: a Spansh station's answer, else the
    sighting; None unknown)."""
    row = {k: p.get(k) for k in NEAR_KEYS[:-1]}
    ts = rf.shown_ts(p)
    row["age_s"] = round(now - ts) if isinstance(ts, (int, float)) else None
    return row


# --------------------------------------------------------------------------
# NS6 (5.4): the plotted route of a ship without a fuel scoop
# --------------------------------------------------------------------------

def _box(rf: Any, db: Any, pts: List[Tuple[float, float, float]]) -> List[Dict[str, Any]]:
    """The docked-at refuel points in the box over `pts`, grown by
    refuel.SIDE_LY on each side (one query, refuel.box_rows)."""
    if db is None or not db.exists or not db.has_table("refuel_points") or not db.has_table("systems"):
        return []
    lo = [min(p[i] for p in pts) - rf.SIDE_LY for i in range(3)]
    hi = [max(p[i] for p in pts) + rf.SIDE_LY for i in range(3)]
    cx = db.connect()
    try:
        return rf.box_rows(cx, lo, hi)
    finally:
        cx.close()


def _route_points(rf: Any, db: Any, fs: Any, here: List[float], rest: List[Tuple[str, Any]], k: int,
                  evs: Optional[List[Dict[str, Any]]], fav: Optional[Dict[str, Any]], now: float
                  ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(local points, stored online points) for a route plan:
    the docked-at points within the safe range of here, the archive's, the
    favourites' carriers and the own carrier where it is now (_sources),
    and the docked-at ones in the box over here and the route points
    before the critical jump k (the own carrier's old spots left out)."""
    local, online, _checked, own = _sources(rf, db, here, rf.safe_range(fs), evs, fav, now)
    box = _box(rf, db, [tuple(here)] + [tuple(p) for _n, p in rest[:k - 1]])
    return rf.unique_points(local + rf.not_own(box, own)), online


def _route_out(rf: Any, plan: Dict[str, Any], start: int, now: float) -> Dict[str, Any]:
    """The plan for the browser: route indices ("idx", as the navpoints'
    "n"; start - 1 = here) for the stops, the critical jump and the last
    safe point; the points shortened to what the browser shows (_row)."""
    out = dict(plan)
    out["stops"] = [dict(s, idx=start + s["n"] - 1, point=_row(rf, s["point"], now)) for s in plan["stops"]]
    for key in ("critical", "last_safe"):
        if plan.get(key):
            out[key] = dict(plan[key], idx=start + plan[key]["n"] - 1)
    for key in ("back", "alt"):
        if plan.get(key):
            out[key] = _row(rf, plan[key], now)
    return out


def route_refuel(db: Any, fs: Any, here: Optional[List[float]], rest: List[Tuple[str, Any]], start: int,
                 evs: Optional[List[Dict[str, Any]]] = None, fav: Optional[Dict[str, Any]] = None
                 ) -> Optional[Dict[str, Any]]:
    """NS6: refuel.route_plan for the hops ahead `rest` [(name, pos)] of a
    ship without a fuel scoop (fs.scoop False), from `here`; `start`: the
    route index of rest[0]. Plans without points first (the critical
    jump), then with the local points; without a stop among them (one-way
    or only a station behind us), once more with the stored online answers
    added (local first, as refuelguard._route_local). None with a scoop, a
    plugin older than 5.4, a hop without a position or no plan."""
    from .model import plugin
    rf = getattr(plugin(), "refuel", None)
    if rf is None or not hasattr(rf, "route_plan") or getattr(fs, "scoop", None) is not False:
        return None
    if not here or any(p is None for _n, p in rest):
        return None
    now = _now()
    need = rf.pad_for(getattr(fs, "ship_type", None))
    plan = rf.route_plan(fs, rest, here, [], need, now)
    if plan is None:
        return None
    if not plan["ok"]:
        local, online = _route_points(rf, db, fs, list(here), rest, plan["critical"]["n"], evs, fav, now)
        plan = rf.route_plan(fs, rest, here, local, need, now)
        if not plan["stops"] and online:
            plan = rf.route_plan(fs, rest, here, rf.unique_points(local + online), need, now) or plan
    return _route_out(rf, plan, start, now)
