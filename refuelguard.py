# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NS3 (5.4.0): the plugin side of fuel without a fuel scoop - the own refuel
points first (refuel.py holds the rules).

Runs in the fuel worker thread (fuelguard.refresh, "SHBOX-fuel") only; it
never touches Tk - fuelguard hands the panel update to uithread._ui. Where a
scoopless ship can refuel, local first:

* the stations and carriers the commander docked at (the plugin database's
  refuel_points, one short query under ST.lock);
* the own fleet carrier, where it is now (ST.carrier), if a Docked there
  listed refuel;
* the known carriers of the FIS favourites file (read only, never written;
  a broken file counts as empty).

Only points with a pad the ship fits, fuel for sale and - for another
commander's carrier - a fresh sighting count (refuel.usable). refresh()
returns the nearest one; fuelguard keeps it in WATCH.refuel, so this module
imports neither fuelguard nor panel.

NS4 (5.4): when the fuel is low (fuelsafe.WARN_JUMPS) and nothing local is
in reach, ONE online lookup (_maybe_ask): Spansh stations/search over the
gateway's own service "spansh_fuel" (cap 50 a day, Spansh's pace) - only
without a fuel scoop, with the setting "refuel_online" on, never offline,
at most once per warning phase (refuel.AskGate), and from the cell cache
(table refuel_online) for 24 h. A failed lookup is not cached.

NS5 (5.4): the plotted route (refresh_route, after refresh in the same
worker): one box query over the route up to its critical jump and the local
points give a refuel stop beside the route or a station behind us; the
stored online answers join only when the local points give no stop (local
first, as the FIS plans it - review I1); one-way even then, ONE online
lookup per plotted route at its last safe point ("route:<last system>:<hops>"). One log line per
route and verdict; the cockpit reads the cached plan (current_plan).

Read and display only - nothing goes to the game.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional, Tuple

from .state import CFG, ST, cfg_bool, logger
from . import fuelsafe
from . import refuel

FAV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "FIS", "favourites.json")

# what the last check found: where, the pad needed, the usable points nearest
# first; "online" (NS4): the online answer used by the last check - its cell,
# time, radius, rows and whether one fits - or None; "plan" (NS5): the plan of
# the plotted route "route" (route_key); "logged": the route and verdict logged last
STATE: Dict[str, Any] = {"pos": None, "need": None, "near": [], "online": None, "plan": None,
                         "route": None, "logged": None}
GATE = refuel.AskGate()     # NS4: at most one online lookup per warning phase / route

__all__ = ["FAV_FILE", "STATE", "GATE", "local_points", "refresh", "best", "fact", "no_fit_text",
           "refresh_route", "route_key", "current_plan"]


def _now() -> float:
    """The time the checks are made at (tests set it)."""
    return time.time()


def _favourites() -> dict:
    """The FIS favourites file, read only; {} when missing or broken."""
    try:
        with open(FAV_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _own_callsign() -> Optional[str]:
    c = ST.carrier
    return (c.get("callsign") or None) if isinstance(c, dict) else None


def _own_carrier(cx: Any) -> Optional[dict]:
    """The own carrier as a refuel point at its current position, when a
    Docked there listed refuel (the stored row says so). Called with ST.lock held."""
    c = ST.carrier if isinstance(ST.carrier, dict) else None
    coords = c.get("coords") if c else None
    p = refuel.carrier_row(cx, _own_callsign())
    if p is None or not coords or len(coords) != 3:
        return None
    p.update(x=float(coords[0]), y=float(coords[1]), z=float(coords[2]),
             system=c.get("system") or p.get("system"), id64=c.get("id64") or p.get("id64"), own=True)
    return p


def local_points(pos: Any, reach: float) -> List[dict]:
    """Every local refuel point near `pos`: the docked-at ones in the cube of
    `reach` ly (one query under ST.lock), the own carrier where it is now
    and the favourites' known carriers. Any other entry named like the own
    carrier (an old docking spot, a favourites entry) is dropped
    (refuel.not_own; final review I2)."""
    if ST.db is None:
        return []
    own = _own_callsign()
    with ST.lock:
        rows = refuel.local_rows(ST.db.cx, pos, reach)
        mine = _own_carrier(ST.db.cx)
        fid = getattr(ST.db, "fid", None)
    rows = refuel.not_own(rows + refuel.points_from_favourites(_favourites(), fid, _now()), own)
    return rows + ([mine] if mine is not None else [])


def _ship_key(fs: Any) -> Any:
    """The ship a warning phase belongs to: (commander, ShipID) and its type."""
    ship = getattr(fs, "ship", None)
    return (tuple(ship[:2]) if isinstance(ship, (list, tuple)) else ship, getattr(fs, "ship_type", None))


def refresh(reach: Optional[float] = None) -> Optional[dict]:
    """Worker: the nearest usable refuel point within `reach` ly (default
    the safe range; fuelguard passes it cut to the NAV panel's range in the
    WAYFINDER region, as the FIS cuts it - final review I3) - the local
    points first; while the fuel is low and none of them is in reach, the
    online answer (NS4, _maybe_ask; its radius follows `reach`). Logs one
    line while the fuel is low. Returns the point (with dist) or None.
    STATE's pos, near and online are set together at the end (final review
    M5: never blanked while a lookup runs)."""
    fs, pos = ST.fuel, ST.cur_pos
    if ST.db is None or not pos or fs is None:
        return None
    now = _now()
    need = refuel.pad_for(getattr(fs, "ship_type", None))
    reach = fuelsafe.safe_range(fs) if reach is None else float(reach)
    GATE.phase(_ship_key(fs), fs.jumps_left)
    info: Optional[dict] = None
    near = refuel.nearest(local_points(pos, reach), pos, reach, need, now)
    lvl = fuelsafe.level_of(fs.jumps_left)
    if lvl and not near:
        online, info = _maybe_ask(pos, refuel.online_radius(reach), "low")
        near = refuel.nearest(online, pos, reach, need, now)
        _online_fit(info, near)
    STATE.update(pos=pos, need=need, near=near, online=info)
    if lvl:
        _log(lvl, fs.jumps_left, near, reach, need, now)
    return near[0] if near else None


def _online_fit(o: Optional[dict], near: List[dict]) -> None:
    """Whether the online answer `o` (_maybe_ask's status) held a fitting
    station; with one, the answer's time is that of the row the nearest
    point came from."""
    if o is None:
        return
    o["fit"] = bool(near)
    if near and near[0].get("checked") is not None:
        o["ts"] = near[0]["checked"]


def _log(lvl: str, jumps_left: Any, near: List[dict], reach: float, need: str, now: float) -> None:
    """The one log line of a check while the fuel is low."""
    if near:
        logger.info("fuel | %s, %s jumps left, no fuel scoop, refuel at %s", lvl, jumps_left,
                    refuel.point_text(near[0], now))
        return
    why = no_fit_text(now, here=False) or "no refuel stop known within %.0f ly" % reach
    logger.info("fuel | %s, %s jumps left, no fuel scoop, %s (%s pad)", lvl, jumps_left, why, need)


Online = Tuple[List[dict], Optional[dict]]    # (points, status {cell, ts, radius, cached} or None)


def _cached(cell: str, radius: float, now: float) -> Optional[Online]:
    """The points and status of a fresh stored answer for the cell that was
    asked with at least `radius`, else None (one short query under ST.lock)."""
    with ST.lock:
        row = ST.db.refuel_online_get(cell)
    if row is None or not refuel.cache_fresh(row[0], row[1], radius, now):
        return None
    info = {"cell": cell, "ts": row[0], "radius": row[1], "cached": True}
    return refuel.online_points([(row[0], row[2])], now), info


def _stored(now: float) -> Online:
    """Every fresh stored answer (at most refuel.CACHE_CELLS rows): the
    stop found at 5 jumps still counts after a jump into the next cell of
    the same phase, where nothing is asked. ([], None) without one."""
    with ST.lock:
        rows = ST.db.refuel_online_fresh(now)
    if not rows:
        return [], None
    return refuel.online_points(rows, now), {"cell": None, "ts": rows[0][0], "radius": None, "cached": True}


def _ask(pos: Any, radius: float, cell: str, now: float) -> Online:
    """The lookup itself, through the gateway (service refuel.SERVICE). On
    HTTP 200 with readable JSON the answer is kept for its cell; a failed
    one is not and gives ([], None)."""
    from . import planning                  # late: planning's imports lead back to this module
    resp = ST.net.request(refuel.SERVICE, "POST", refuel.SPANSH_STATIONS, "stations/search",
                          json=refuel.online_body(pos, radius), timeout=20)
    planning._flush_net_log()
    if resp is None or getattr(resp, "status_code", 0) != 200:
        logger.info("fuel | online refuel lookup: no answer (%s)", getattr(resp, "status_code", "not sent"))
        return [], None
    try:
        data = resp.json()
    except ValueError:
        logger.info("fuel | online refuel lookup: the answer is unreadable")
        return [], None
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        logger.info("fuel | online refuel lookup: no results list in the answer - not kept")
        return [], None
    points = refuel.parse_online(data, now)
    with ST.lock:
        ST.db.keep_refuel_online(cell, now, pos, radius, points)
    logger.info("fuel | online refuel lookup: %d stations within %.0f ly (Spansh)", len(points), radius)
    return [dict(p, checked=now) for p in points], {"cell": cell, "ts": now, "radius": radius, "cached": False}


def _maybe_ask(pos: Any, radius: float, key: str) -> Online:
    """NS4, worker: the online refuel points around `pos` - only for a ship
    without a fuel scoop and with the setting on (off: nothing online at
    all). A fresh stored answer for the cell is used without asking;
    otherwise Spansh is asked once per `key` ("low": the warning phase;
    "route:<key>": NS5) - never offline. Not asked (offline, the gate is
    closed) or failed: every fresh stored answer (another cell of the same
    phase). The caller has made sure nothing local is in reach. Returns
    (points, status): the status {cell, ts, radius, cached} of the answer
    used, or None - the caller decides what to keep (final review M5:
    nothing is signalled through STATE). ([], None) when nothing is known
    online."""
    if getattr(ST.fuel, "scoop", None) is not False or not cfg_bool(CFG["refuel_online"], True) \
            or ST.db is None:
        return [], None
    now = _now()
    cell = refuel.cell(pos)
    hit = _cached(cell, radius, now)
    if hit is not None:
        return hit
    if not ST.net.offline and GATE.take(key):      # a failed lookup still counts for its phase
        got = _ask(pos, radius, cell, now)
        if got[1] is not None:
            return got
    return _stored(now)                     # not asked here (or it failed): the stored answers


def best() -> Optional[dict]:
    """The nearest usable refuel point of the last check, while the ship is
    still where it was made; else None."""
    near = STATE["near"]
    return near[0] if near and STATE["pos"] == ST.cur_pos else None


def no_fit_text(now: float, here: bool = True) -> Optional[str]:
    """When the last check's online answer held no fitting station: "no
    fitting station in the online answer (Spansh, <h> h ago)" - for the
    panel (only while the ship is still where it was made) and the log."""
    o = STATE["online"]
    if not o or o.get("fit") is not False or (here and STATE["pos"] != ST.cur_pos):
        return None
    return "no fitting station in the online answer (Spansh, %d h ago)" % max(0, int((now - o["ts"]) // 3600))


def fact() -> Any:
    """For the task flow (systasks.Alerts.facts): the best point here, False
    when the check here found none, None when no check was made here yet."""
    p = best()
    if p:
        return p
    return False if STATE["pos"] is not None and STATE["pos"] == ST.cur_pos else None


# --------------------------------------------------------------------------
# NS5: the plotted route
# --------------------------------------------------------------------------

def route_key(navroute: Any) -> Optional[str]:
    """A plotted route's key: its last system's name and its hop count;
    None without a route. Two routes to the same destination with the same
    hop count share a key - they count as one route (one online lookup,
    one log line per verdict)."""
    if not navroute or len(navroute) < 2:
        return None
    return "%s:%d" % (navroute[-1][0], len(navroute) - 1)


def current_plan() -> Optional[dict]:
    """Main thread (cached state only): the last route plan while it
    belongs to the route plotted now, else None."""
    plan = STATE["plan"]
    return plan if plan is not None and STATE["route"] == route_key(ST.navroute) else None


def _route_rest(route: List[tuple]) -> List[tuple]:
    """The hops of the plotted route `route` (ST.navroute) still ahead as
    (name, pos), counted from the current system as cockpit._scoop_plan
    does; [] when a hop has no position or the current system is not on
    the route (review M3: no plan from a stale route)."""
    start = None
    for i, h in enumerate(route):
        if h[0] == ST.cur_system:
            start = i + 1
    if start is None:
        return []
    rest = [(h[0], h[2]) for h in route[start:]]
    return rest if all(p is not None for _n, p in rest) else []


def _unique(points: List[dict]) -> List[dict]:
    """The points once each (a carrier by its callsign, else by market, else
    system and name); the first wins."""
    seen, out = set(), []
    for p in points:
        if p.get("kind") == "carrier" and p.get("name"):          # review M4: a callsign in any case
            key = ("carrier", str(p["name"]).upper())
        else:
            key = p.get("market_id") if p.get("market_id") is not None else (p.get("id64"), p.get("name"))
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def _online_known(now: float) -> List[dict]:
    """The points of every fresh stored online answer (nothing with the
    setting off); one short query under ST.lock."""
    if not cfg_bool(CFG["refuel_online"], True):
        return []
    with ST.lock:
        rows = ST.db.refuel_online_fresh(now)
    return refuel.online_points(rows, now)


def _route_points(fs: Any, here: Any, rest: List[tuple], k: int, now: float) -> List[dict]:
    """The local refuel points for a route plan: ONE box query over here and
    the route points before the critical jump k, grown by refuel.SIDE_LY on
    each side; the local points within the safe range (for a station
    behind us). The stored online answers are not among them (_route_local)."""
    pts = [tuple(here)] + [tuple(p) for _n, p in rest[:k - 1]]
    lo = [min(p[i] for p in pts) - refuel.SIDE_LY for i in range(3)]
    hi = [max(p[i] for p in pts) + refuel.SIDE_LY for i in range(3)]
    with ST.lock:
        rows = refuel.box_rows(ST.db.cx, lo, hi)
    rows = refuel.not_own(rows, _own_callsign())     # the own carrier counts where it is now (local_points)
    return _unique(rows + local_points(here, fuelsafe.safe_range(fs)))


def _route_local(fs: Any, rest: List[tuple], here: Any, need: str, now: float) -> Tuple[Optional[dict], List[dict]]:
    """(plan, points) of a route not OK without points: the plan with the
    local points; without a stop among them (one-way or a station behind
    us), once more with the stored online answers added - local first, as
    the FIS plans it (review I1)."""
    plan = refuel.route_plan(fs, rest, here, [], need, now)
    if plan is None or plan["ok"]:
        return plan, []
    points = _route_points(fs, here, rest, plan["critical"]["n"], now)
    plan = refuel.route_plan(fs, rest, here, points, need, now)
    online = _online_known(now) if not plan["stops"] else []
    if online:
        points = _unique(points + online)
        plan = refuel.route_plan(fs, rest, here, points, need, now) or plan
    return plan, points


def _route_online(fs: Any, rest: List[tuple], here: Any, points: List[dict], key: str,
                  plan: dict, now: float) -> dict:
    """One-way with what is known: the online lookup of this route (once
    per plotted route) at its last safe point, and the plan again with
    its answer. The fuel phase's online state is never touched (final
    review M5: the panel reads it meanwhile)."""
    got, _info = _maybe_ask(plan["last_safe"]["pos"], refuel.online_radius(2 * fs.full_jump), "route:" + key)
    if not got:
        return plan
    need = refuel.pad_for(getattr(fs, "ship_type", None))
    return refuel.route_plan(fs, rest, here, _unique(points + got), need, now) or plan


def _route_detail(plan: dict, now: float) -> str:
    """The tail of the route's log line: " - <point>" for a stop or a
    station behind us; one-way " - best alternative: <point>" or " - Fuel Rats"."""
    p = plan["stops"][0]["point"] if plan["stops"] else plan["back"]
    if p:
        return " - " + refuel.point_text(p, now)
    if plan["one_way"]:
        return " - best alternative: " + refuel.point_text(plan["alt"], now) if plan["alt"] else " - Fuel Rats"
    return ""


def _route_log(key: str, plan: Optional[dict], now: float) -> bool:
    """The one log line of a route and its verdict (ok, warn, alert); with
    the station, its pad and - online - its source and age; one-way, the
    best alternative (plan["alt"]: the nearest of the points loaded for
    the plan - the box along the route, the safe range, the favourites and
    the stored online answers - not of every point known) or the Fuel
    Rats. True when it was logged (a new route or verdict)."""
    line = refuel.route_line(plan)
    if not line or STATE["logged"] == (key, line[1]):
        return False
    STATE["logged"] = (key, line[1])
    logger.info("fuel | route of %d jumps: %s%s", plan["jumps"], line[0], _route_detail(plan, now))
    return True


def refresh_route() -> bool:
    """NS5, worker (after refresh, in the fuel worker): the fuel along the
    plotted route for a ship without a fuel scoop - enough, a refuel stop
    beside the route, a station behind us, or one-way. Plans without
    points first (the critical jump), then with the local points of one
    box query, the stored online answers only without a stop among them
    (_route_local); one-way, it asks online once per plotted route
    (_route_online).
    Keeps STATE["plan"] and logs one line per route and verdict. True
    when the route or its verdict is new (the overlay's ROUTE item is put
    again - fuelguard)."""
    nav = list(ST.navroute or [])
    fs, here, key = ST.fuel, ST.cur_pos, route_key(nav)
    rest = _route_rest(nav)
    if ST.db is None or fs is None or not here or getattr(fs, "scoop", None) is not False or key is None:
        STATE.update(plan=None, route=None)
        return False
    now = _now()
    need = refuel.pad_for(getattr(fs, "ship_type", None))
    plan, points = _route_local(fs, rest, here, need, now)
    if plan is not None and plan["one_way"]:
        plan = _route_online(fs, rest, here, points, key, plan, now)
    STATE.update(plan=plan, route=key if plan is not None else None)
    return _route_log(key, plan, now)
