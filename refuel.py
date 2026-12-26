# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
NS2 (5.4.0): fuel for a ship without a fuel scoop - the pad size of a ship
and the places where it can refuel.

A ship that cannot scoop must be sent to a station or carrier it can land at,
never to a star. This module is pure (standard library only; the FIS imports
it too) and holds the rules of this task:

  * the pad each ship needs (`pad_for`) and the largest pad a station has
    (`max_pad`); a station whose pad is unknown is never recommended;
  * refuel points from the journal's `Docked` events (`point_from_docked`,
    `points_from_events`) and from the FIS favourites file
    (`points_from_favourites`);
  * the plugin database's tables (`SCHEMA_SQL`) and the docked-at points
    near a position (`local_rows`, `carrier_row`; NS3);
  * which points are usable (`usable`; the own carrier's old entries are
    dropped by `not_own`), each point once (`unique_points`) and the
    nearest ones (`nearest`);
  * the flight target and the status text (`stop_for`, `point_text`);
  * NS4, the one automatic online lookup: the Spansh request body
    (`online_body`, `online_radius`), its answer (`parse_online`), the cache
    cells (`cell`, `cache_fresh`, `online_points`) and the ask gate (`AskGate`);
  * NS5, the plotted route: enough fuel, a refuel stop beside it, a station
    behind us, or one-way (`route_plan`, `route_line`; the points beside a
    route come from one box query, `box_rows`).

A refuel point is a dict: market_id, name, kind ("station" | "carrier"),
system, id64, x, y, z, pad ("S" | "M" | "L" | None), refuel, services, ts
(epoch seconds or None), source ("journal" | "Spansh") and access; the own
carrier's point at its current position also has own=True.
"""
from __future__ import annotations

import calendar
import json
import math
import sqlite3
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

if __package__:
    from .fuelsafe import LINE_MAX, STOP_JUMPS, WARN_JUMPS, safe_range
else:                                      # run on its own / from the FIS
    from fuelsafe import LINE_MAX, STOP_JUMPS, WARN_JUMPS, safe_range  # type: ignore

SERVICE = "spansh_fuel"       # the netgate service of the one automatic query (NS4)
LIST_N = 10                   # usable points kept, nearest first
CARRIER_STALE_S = 7 * 86400   # another commander's carrier counts this long after its sighting
SIDE_LY = 20.0                # a refuel stop may lie this far from a route system
RESERVE_JUMPS = 2             # full-range jumps kept in the tank on a route
CELL_LY = 50.0                # edge of a cache cell
CACHE_S = 86400               # an online answer is fresh this long
CACHE_CELLS = 64              # cache rows kept
ONLINE_SIZE = 50              # rows asked of Spansh
SPANSH_STATIONS = "https://spansh.co.uk/api/stations/search"

PAD_RANK = {"S": 1, "M": 2, "L": 3}

# NS3: the plugin database's tables (sysdb appends this to its SCHEMA; the FIS
# test fixtures use it too). refuel_online is the cache of the online query (NS4).
SCHEMA_SQL = """
-- 5.4 NS3: stations and carriers the commander docked at (journal Docked),
-- one row per market, the newest Docked wins; the position comes from systems
CREATE TABLE IF NOT EXISTS refuel_points (market_id INTEGER PRIMARY KEY, name TEXT, kind TEXT,
    sys_id64 INTEGER, system TEXT, pad TEXT, refuel INTEGER, services TEXT, ts REAL);
-- 5.4 NS4: the answer of the one online query per cache cell
CREATE TABLE IF NOT EXISTS refuel_online (cell TEXT PRIMARY KEY, ts REAL, ref_x REAL, ref_y REAL,
    ref_z REAL, radius REAL, rows TEXT);
"""

_SQL_POINTS = ("SELECT r.market_id, r.name, r.kind, r.sys_id64, IFNULL(r.system, s.name), r.pad, r.refuel, "
               "r.services, r.ts, s.x, s.y, s.z FROM refuel_points r JOIN systems s ON s.id64 = r.sys_id64 "
               "WHERE s.x BETWEEN ? AND ? AND s.y BETWEEN ? AND ? AND s.z BETWEEN ? AND ?")
_SQL_CALLSIGN = ("SELECT market_id, name, kind, sys_id64, system, pad, refuel, services, ts, NULL, NULL, NULL "
                 "FROM refuel_points WHERE kind = 'carrier' AND UPPER(name) = UPPER(?) ORDER BY ts DESC LIMIT 1")


def _ship_pads() -> Dict[str, str]:
    """Our own game knowledge: the landing pad each ship needs, keyed by the
    journal's lower-case Ship name. Only types we are sure of; anything else
    counts as L (see pad_for), which is the safe side."""
    table: Dict[str, str] = {}
    for pad, names in (
            ("S", "sidewinder eagle hauler adder viper viper_mkiv cobramkiii cobramkiv cobramkv diamondback "
                  "diamondbackxl empire_eagle empire_courier vulture dolphin smallcombat01_nx kestrel_mkii"),
            ("M", "asp asp_scout independant_trader federation_dropship federation_dropship_mkii "
                  "federation_gunship ferdelance mamba python python_nx krait_mkii krait_light "
                  "type6 type8 typex typex_2 typex_3 mandalay corsair "
                  "mediumtransport01 "                      # Lynx Highliner (user 18.12.2026)
                  "lakonminer"),                            # Type-11 Prospector (Frontier: medium, 18.12.2026)
            ("L", "anaconda cutter federation_corvette type9 type9_military belugaliner orca panthermkii "
                  "empire_trader type7 "
                  "explorer_nx")):                          # Caspian Explorer (Frontier: large, 18.12.2026)
        for name in names.split():
            table[name] = pad
    return table


SHIP_PAD: Dict[str, str] = _ship_pads()

# Station types, normalised (lower case, no spaces or hyphens): journal and Spansh spellings
TYPE_PAD: Dict[str, str] = {
    "coriolis": "L", "coriolisstarport": "L", "orbis": "L", "orbisstarport": "L",
    "ocellus": "L", "ocellusstarport": "L", "bernal": "L", "dodec": "L", "dodecstarport": "L",
    "asteroidbase": "L", "craterport": "L", "planetaryport": "L",
    "fleetcarrier": "L", "drakeclasscarrier": "L",
    "outpost": "M",
}
CARRIER_TYPES = ("fleetcarrier", "drakeclasscarrier")

_PAD_KEYS = (("L", ("Large", "large_pads")), ("M", ("Medium", "medium_pads")), ("S", ("Small", "small_pads")))


def pad_for(ship_type: Optional[str]) -> str:
    """The pad size a ship needs; an unknown or missing type counts as "L"."""
    if isinstance(ship_type, str):
        return SHIP_PAD.get(ship_type.strip().lower(), "L")
    return "L"


def _norm(station_type: Any) -> str:
    return "".join(c for c in str(station_type or "").lower() if c not in " -_")


def _count(pads: dict, keys: Sequence[str]) -> Optional[float]:
    for k in keys:
        v = pads.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return v
    return None


def _pad_from_counts(pads: dict) -> Optional[str]:
    """Largest pad with a count > 0, or None; "" when no count is given at all."""
    seen = False
    for pad, keys in _PAD_KEYS:
        n = _count(pads, keys)
        if n is not None:
            seen = True
            if n > 0:
                return pad
    return None if seen else ""


def max_pad(pads: Optional[dict], station_type: Optional[str]) -> Optional[str]:
    """The largest pad a station has: from the journal's `LandingPads` or
    Spansh's pad counts (counts beat the type), else from the station type;
    None when it cannot be told (such a station is never recommended)."""
    kind = TYPE_PAD.get(_norm(station_type))
    if isinstance(pads, dict):
        found = _pad_from_counts(pads)
        if found != "":
            return found
        flag = pads.get("has_large_pad")
        if flag is True:
            return "L"
        if flag is False:                  # no large pad: at best a medium one
            return "M" if _norm(station_type) == "outpost" else None
    return kind


def fits(point: dict, need: str) -> bool:
    """True when the point's pad is at least `need`; False when it is unknown."""
    have = PAD_RANK.get(point.get("pad") or "")
    return have is not None and have >= PAD_RANK.get(need, PAD_RANK["L"])


def _epoch(ts: Any) -> Optional[float]:
    """Epoch seconds of a journal or Spansh time ("2026-12-10T19:00:00Z", "2026-12-10 18:41:19+00"),
    None when unreadable."""
    t = str(ts or "")[:19].replace(" ", "T")
    try:
        return float(calendar.timegm(time.strptime(t, "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return None


def _pos3(pos: Any) -> Optional[tuple]:
    if not isinstance(pos, (list, tuple)) or len(pos) != 3:
        return None
    try:
        v = tuple(float(c) for c in pos)
    except (TypeError, ValueError):
        return None
    return v if all(math.isfinite(c) for c in v) else None


def point_from_docked(e: dict, pos: Optional[Sequence[float]]) -> Optional[dict]:
    """A refuel point from a `Docked` event and the system's position, or
    None when the entry is no `Docked`."""
    if not isinstance(e, dict) or e.get("event") != "Docked":
        return None
    kind_t = e.get("StationType")
    services = [str(s).lower() for s in (e.get("StationServices") or []) if isinstance(s, str)]
    xyz = _pos3(pos)
    mid = e.get("MarketID")
    return {
        "market_id": mid if isinstance(mid, int) and not isinstance(mid, bool) else None,
        "name": e.get("StationName"),
        "kind": "carrier" if _norm(kind_t) in CARRIER_TYPES else "station",
        "system": e.get("StarSystem"), "id64": e.get("SystemAddress"),
        "x": xyz[0] if xyz else None, "y": xyz[1] if xyz else None, "z": xyz[2] if xyz else None,
        "pad": max_pad(e.get("LandingPads"), kind_t),
        "refuel": "refuel" in services, "services": services,
        "ts": _epoch(e.get("timestamp")), "source": "journal", "access": None,
    }


def points_from_events(evs: Iterable[dict]) -> List[dict]:
    """Refuel points from journal events. Positions come from the `StarPos` of
    earlier Location, FSDJump and CarrierJump events (by `SystemAddress`);
    the newest `Docked` per market wins; one without a known position is dropped."""
    where: Dict[Any, Sequence[float]] = {}
    best: Dict[Any, dict] = {}
    for e in evs:
        if not isinstance(e, dict):
            continue
        ev = e.get("event")
        if ev in ("Location", "FSDJump", "CarrierJump") and _pos3(e.get("StarPos")):
            where[e.get("SystemAddress")] = e["StarPos"]
        elif ev == "Docked":
            p = point_from_docked(e, where.get(e.get("SystemAddress")))
            if p is None or p["x"] is None:
                continue
            key = p["market_id"] if p["market_id"] is not None else (p["id64"], p["name"])
            old = best.get(key)
            if old is None or (p["ts"] or 0.0) >= (old["ts"] or 0.0):
                best[key] = p
    return list(best.values())


def _services(text: Any) -> List[str]:
    try:
        v = json.loads(text) if text else []
    except (TypeError, ValueError):
        return []
    return [str(s) for s in v] if isinstance(v, list) else []


def _row_point(r: Sequence[Any]) -> dict:
    """A refuel_points row (see _SQL_POINTS) as a point dict."""
    return {"market_id": r[0], "name": r[1], "kind": r[2] or "station", "id64": r[3], "system": r[4],
            "pad": r[5], "refuel": bool(r[6]), "services": _services(r[7]), "ts": r[8],
            "x": r[9], "y": r[10], "z": r[11], "source": "journal", "access": None}


def box_rows(cx: Any, lo: Any, hi: Any) -> List[dict]:
    """The refuel points the commander docked at, in the box from corner
    `lo` to corner `hi` (positions from the systems table; a point in a
    system without coordinates is left out), source "journal". `cx`: a
    sqlite3 connection or anything with an execute returning rows. [] on
    any sqlite error (an older database) or a bad corner."""
    a, b = _pos3(lo), _pos3(hi)
    if a is None or b is None:
        return []
    try:
        rows = cx.execute(_SQL_POINTS, (a[0], b[0], a[1], b[1], a[2], b[2])).fetchall()
    except sqlite3.Error:
        return []
    return [_row_point(row) for row in rows]


def local_rows(cx: Any, pos: Sequence[float], radius: float) -> List[dict]:
    """The docked-at refuel points in the cube of `radius` ly around `pos`
    (box_rows); [] for a bad position. The plugin and the FIS both use it."""
    here = _pos3(pos)
    if here is None:
        return []
    r = float(radius)
    return box_rows(cx, [c - r for c in here], [c + r for c in here])


def carrier_row(cx: Any, callsign: Optional[str]) -> Optional[dict]:
    """The newest refuel point stored for a carrier callsign, without a
    position (the own carrier moves: the caller puts it where it is now);
    None when unknown or on any sqlite error."""
    if not callsign:
        return None
    try:
        row = cx.execute(_SQL_CALLSIGN, (str(callsign),)).fetchone()
    except sqlite3.Error:
        return None
    return _row_point(row) if row else None


def _fav_point(cs: str, o: dict) -> Optional[dict]:
    xyz = _pos3(o.get("pos"))
    if xyz is None:
        return None
    services = [str(s).lower() for s in (o.get("services") or []) if isinstance(s, str)]
    return {"market_id": None, "name": cs, "kind": "carrier", "system": o.get("system"),
            "id64": o.get("id64"), "x": xyz[0], "y": xyz[1], "z": xyz[2], "pad": "L",
            "refuel": "refuel" in services, "services": services, "ts": _epoch(o.get("ts")),
            "source": "Spansh", "access": o.get("access")}


def _enrich(points: Dict[str, dict], favs: dict) -> None:
    """A favourite's stored lookup adds the docking access to a callsign
    already present (the lookup carries no services of its own; every point
    here has its position from the online entry already)."""
    for cs, f in favs.items():
        o = f.get("online") if isinstance(f, dict) else None
        p = points.get(cs)
        if p is None or not isinstance(o, dict) or not o.get("found"):
            continue
        if not p["access"] and o.get("docking_access"):
            p["access"] = o["docking_access"]


def points_from_favourites(data: dict, fid: Optional[str]) -> List[dict]:
    """Carrier points from the FIS favourites file for commander `fid`
    (`commanders[fid].online`, source "Spansh"); a bad shape gives []. The
    age is judged later, in `usable`."""
    try:
        cmdr = data["commanders"][fid]
        online, favs = cmdr.get("online") or {}, cmdr.get("favourites") or {}
        if not isinstance(online, dict) or not isinstance(favs, dict):
            return []
        points: Dict[str, dict] = {}
        for cs, o in online.items():
            p = _fav_point(cs, o) if isinstance(o, dict) else None
            if p is not None:
                points[cs] = p
        _enrich(points, favs)
        return list(points.values())
    except (KeyError, TypeError, AttributeError):
        return []


def stop_for(jumps_left: Optional[int], p: Optional[dict]) -> Optional[dict]:
    """The flight target once the tank is down to STOP_JUMPS: the refuel
    point and why, else None."""
    if p is None or jumps_left is None or jumps_left > STOP_JUMPS:
        return None
    return {"name": p.get("system"), "station": p.get("name"), "pad": p.get("pad"), "dist": p.get("dist"),
            "x": p.get("x"), "y": p.get("y"), "z": p.get("z"), "id64": p.get("id64"),
            "reason": "refuel stop: %d full-range jumps left, %s (%s pad)"
                      % (jumps_left, p.get("name"), p.get("pad"))}


def shown_ts(p: dict) -> Optional[float]:
    """The time a point's age is told from: for a Spansh station the time
    of the online answer (`checked`, online_points), for a carrier - and
    without `checked` - its `ts` (a carrier's sighting decides whether it
    counts, CARRIER_STALE_S)."""
    if p.get("source") == "Spansh" and p.get("kind") != "carrier" and p.get("checked") is not None:
        return p["checked"]
    return p.get("ts")


def point_text(p: dict, now: float) -> str:
    """"<station> in <system> <d> ly (<P> pad)", with the age of an online
    answer: "(<P> pad, Spansh <h> h ago)" (shown_ts). The panel status, the
    log and the QRH answer use this one text."""
    tail = "%s pad" % p.get("pad")
    ts = shown_ts(p)
    if p.get("source") == "Spansh" and ts is not None:
        tail += ", Spansh %d h ago" % max(0, int((now - ts) // 3600))
    return "%s in %s %.0f ly (%s)" % (p.get("name"), p.get("system"), float(p.get("dist") or 0.0), tail)


def _access_all(p: dict) -> bool:
    return "".join(str(p.get("access") or "").lower().split()) == "all"


def unique_points(points: Iterable[dict]) -> List[dict]:
    """The points once each - a carrier by its callsign (any case), else by
    market, else system and name; the first wins (the callers put the
    journal's first, so the journal beats Spansh). The plugin and the FIS
    both use it."""
    seen, out = set(), []
    for p in points:
        if p.get("kind") == "carrier" and p.get("name"):
            key: Any = ("carrier", str(p["name"]).upper())
        else:
            key = p.get("market_id") if p.get("market_id") is not None else (p.get("id64"), p.get("name"))
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def not_own(points: Iterable[dict], own_callsign: Optional[str]) -> List[dict]:
    """The points without any named like the own carrier's callsign (any
    case): its old docking spots and a favourites entry are not where it is
    now. The plugin and the FIS drop them before adding the own carrier's
    point at its current position (flag "own")."""
    if not own_callsign:
        return list(points)
    own = str(own_callsign).upper()
    return [p for p in points if str(p.get("name") or "").upper() != own]


def usable(p: dict, need: str, now: float) -> bool:
    """A point is usable when it sells fuel, fits the pad, and - for a
    carrier that is not the own one - was seen within CARRIER_STALE_S and
    is open to all (online) or was docked at (journal). The own carrier's
    point built at its current position (flag "own", never a name match)
    counts at any age."""
    if not p.get("refuel") or not fits(p, need):
        return False
    if p.get("kind") != "carrier" or p.get("own") is True:
        return True
    ts = p.get("ts")
    if ts is None or now - ts > CARRIER_STALE_S:
        return False
    return p.get("source") == "journal" or _access_all(p)


def nearest(points: Iterable[dict], pos: Sequence[float], reach: float, need: str, now: float,
            n: int = LIST_N) -> List[dict]:
    """Usable points within `reach` ly of `pos`, nearest first (at most `n`),
    each a copy with `dist` (2 decimals)."""
    here = _pos3(pos)
    if here is None:
        return []
    out: List[dict] = []
    for p in points:
        if p.get("x") is None or not usable(p, need, now):
            continue
        d = math.dist((p["x"], p["y"], p["z"]), here)
        if d <= reach + 1e-6:
            out.append(dict(p, dist=round(d, 2)))
    out.sort(key=lambda q: q["dist"])
    return out[:n]


# --------------------------------------------------------------------------
# NS4: the one automatic online lookup (Spansh stations/search)
# --------------------------------------------------------------------------

def cell(pos: Sequence[float]) -> str:
    """The cache cell of a position: "ix:iy:iz", each floor(c / CELL_LY)."""
    return ":".join(str(int(math.floor(float(c) / CELL_LY))) for c in pos)


def online_radius(reach: float) -> float:
    """The radius asked online: `reach` rounded up to 50 ly, 50 to 500 ly."""
    try:
        r = math.ceil(float(reach) / 50.0) * 50.0
    except (TypeError, ValueError, OverflowError):
        r = 50.0
    return min(500.0, max(50.0, r))


def online_body(pos: Sequence[float], radius: float) -> dict:
    """The request body: the working H2 body of the FIS ("carriers near me",
    FIS/fis/online.py CarrierLookup.nearby) without its type filter - the
    ONLINE_SIZE nearest stations within `radius`. No pad, service or access
    filter is sent (their names are not verified); refuel, pad and access are
    judged here from the answer's rows (parse_online)."""
    return {"filters": {"distance": {"min": "0", "max": str(int(radius))}},
            "sort": [{"distance": {"direction": "asc"}}], "size": ONLINE_SIZE, "page": 0,
            "reference_coords": {"x": float(pos[0]), "y": float(pos[1]), "z": float(pos[2])}}


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _online_row(r: dict, now: float) -> Optional[dict]:
    """One Spansh station row as a refuel point; None without coordinates.
    The pad comes from the pad counts, else the type, else None."""
    xyz = (r.get("system_x"), r.get("system_y"), r.get("system_z"))
    if not all(_num(v) for v in xyz):
        return None
    kind_t = r.get("type")
    names = [str(s.get("name")).lower() for s in (r.get("services") or []) if isinstance(s, dict) and s.get("name")]
    mid, ts = r.get("market_id"), _epoch(r.get("updated_at"))
    return {"market_id": mid if _num(mid) else None, "name": r.get("name"),
            "kind": "carrier" if _norm(kind_t) in CARRIER_TYPES else "station",
            "system": r.get("system_name"), "id64": r.get("system_id64"),
            "x": float(xyz[0]), "y": float(xyz[1]), "z": float(xyz[2]),
            "pad": max_pad(r, kind_t), "refuel": "refuel" in names, "services": names,
            "ts": now if ts is None else ts, "source": "Spansh", "access": r.get("carrier_docking_access") or None}


def parse_online(data: Any, now: float) -> List[dict]:
    """The refuel points of a Spansh stations/search answer (source "Spansh",
    ts from updated_at, else `now`). Rows without coordinates are dropped;
    anything that is not a dict with a `results` list gives []. Never raises."""
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    out = []
    for r in rows:
        p = _online_row(r, now) if isinstance(r, dict) else None
        if p is not None:
            out.append(p)
    return out


def cache_fresh(ts: Any, radius: Any, need: float, now: float) -> bool:
    """A stored answer counts: younger than CACHE_S and asked with a radius
    of at least `need` (the cell is the row's key)."""
    return _num(ts) and _num(radius) and now - ts < CACHE_S and radius >= need


def online_points(rows: Iterable[Sequence[Any]], now: float) -> List[dict]:
    """The points of the fresh cache rows ((ts, rows_json) pairs), each with
    `checked` (the time of the answer). The plugin and the FIS use it."""
    out: List[dict] = []
    for ts, text in rows:
        if not _num(ts) or now - ts >= CACHE_S:
            continue
        try:
            points = json.loads(text) if text else []
        except (TypeError, ValueError):
            continue
        out += [dict(p, checked=ts) for p in points if isinstance(p, dict)] if isinstance(points, list) else []
    return out


class AskGate:
    """At most one online lookup per warning phase ("low") and per plotted
    route ("route:<key>"). A phase opens at jumps_left <= WARN_JUMPS and
    ends when jumps_left rises above it, is None (after a refuel) or the
    ship changes. A route's key counts for CACHE_S (final review D2: the
    same route plotted again a day later may ask again). A failed lookup
    still counts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._done: Dict[str, float] = {}     # key -> when it was taken
        self._ship: Any = None

    def phase(self, ship_key: Any, jumps_left: Optional[int], topped: bool = False) -> None:
        """Note the ship and its fuel; a closed phase may be asked again."""
        low = jumps_left is not None and jumps_left <= WARN_JUMPS and not topped
        with self._lock:
            if ship_key != self._ship or not low:
                self._done.pop("low", None)
            self._ship = ship_key

    def take(self, key: str, now: Optional[float] = None) -> bool:
        """True for exactly one caller per `key` (in its phase; a route's
        key again after CACHE_S): checks and marks it asked at once, under
        the lock, whatever the answer. `now`: epoch seconds (default the
        clock)."""
        t = time.time() if now is None else float(now)
        with self._lock:
            when = self._done.get(key)
            if when is not None and not (key.startswith("route:") and t - when >= CACHE_S):
                return False
            self._done[key] = t
            return True


# --------------------------------------------------------------------------
# NS5: the plotted route - enough, a refuel stop, or one-way
# --------------------------------------------------------------------------

def _leg_cost(fs: Any, d: float) -> Optional[float]:
    """Fuel for a leg of `d` ly: nothing for one under 0.01 ly (a station in
    the route system; a drive model has no burn for 0 ly - fsdmodel), else
    the fuel curve (None without one)."""
    return 0.0 if d < 0.01 else fs.cost_of(d)


def _route_levels(fs: Any, pos: List[tuple]) -> Optional[List[float]]:
    """The tank at each route point (index 0 = here), each jump paid at
    its own length with the fuel curve now; None without a curve."""
    lv = [min(float(fs.level), float(fs.capacity))]
    for a, b in zip(pos, pos[1:]):
        c = _leg_cost(fs, math.dist(a, b))
        if c is None:
            return None
        lv.append(lv[-1] - max(0.0, c))
    return lv


def _route_stops(fs: Any, pos: List[tuple], lv: List[float], k: int, use: List[dict]) -> List[dict]:
    """Usable points within SIDE_LY of a route point j < k whose leg the
    tank at j pays; per point the j with the smallest detour (on a tie the
    later j), sorted by detour, then the later j; at most 3."""
    best: Dict[int, tuple] = {}
    for i, p in enumerate(use):
        xyz = (float(p["x"]), float(p["y"]), float(p["z"]))
        for j in range(k):
            d = math.dist(pos[j], xyz)
            c = _leg_cost(fs, d) if d <= SIDE_LY + 1e-6 else None
            if c is None or lv[j] < c:
                continue
            det = d + math.dist(xyz, pos[j + 1]) - math.dist(pos[j], pos[j + 1])
            if i not in best or det <= best[i][0] + 1e-9:
                best[i] = (det, j, d)
    stops = [{"n": j, "point": dict(use[i], dist=round(d, 2)), "detour_ly": round(max(0.0, det), 2)}
             for i, (det, j, d) in best.items()]
    stops.sort(key=lambda s: (s["detour_ly"], -s["n"]))
    return stops[:3]


def _route_start(fs: Any, route: Sequence[Tuple[str, Sequence[float]]],
                 here: Sequence[float]) -> Optional[Tuple[List[tuple], List[float], float]]:
    """(positions, tank levels, full-jump cost) of a route, or None without
    a tank, a level, a fuel curve or a route of 2 hops or more."""
    if float(getattr(fs, "capacity", 0.0) or 0.0) <= 0 or float(getattr(fs, "level", 0.0) or 0.0) <= 0 \
            or len(route or ()) < 2:
        return None
    pos = [_pos3(here)] + [_pos3(p) for _n, p in route]
    full = fs.full_jump_cost
    if any(p is None for p in pos) or not full or full <= 0:
        return None
    lv = _route_levels(fs, pos)
    return (pos, lv, float(full)) if lv is not None else None


def route_plan(fs: Any, route: Sequence[Tuple[str, Sequence[float]]], here: Sequence[float],
               points: List[dict], need: str, now: float) -> Optional[dict]:
    """NS5: the fuel along a plotted route for a ship without a fuel scoop.
    `route`: the hops ahead as (name, pos), here not included; `points`:
    the known refuel points. None without a tank, a level, a fuel curve
    or a route of 2 hops or more. Else a dict:

      jumps, ok (no jump ends below RESERVE_JUMPS full jumps of fuel),
      arrive_t and jumps_left_end (when ok), critical {n, name} (the first
      jump that ends below the reserve), last_safe {n, pos} (the route
      point before it; 0 = here), stops [{n, point, detour_ly}] (at most 3,
      usable points within SIDE_LY of a route point j < critical whose leg
      the tank pays there; the jump j + 1 leaves that point), back (with no
      stop: the nearest usable point within safe_range of here), one_way
      (not ok, no stop, no back), alt (the nearest usable point of
      `points` at any range - in the plugin only the points loaded for the
      plan: the box along the route, the safe range, the favourites and
      the stored online answers) and rats (one-way, no alt)."""
    start = _route_start(fs, route, here)
    if start is None:
        return None
    pos, lv, full = start
    n, reserve = len(route), RESERVE_JUMPS * full
    k = next((j for j in range(1, n + 1) if lv[j] < reserve), None)
    plan: Dict[str, Any] = {"jumps": n, "ok": k is None, "arrive_t": None, "jumps_left_end": None,
                            "critical": None, "last_safe": None, "stops": [], "back": None,
                            "one_way": False, "alt": None, "rats": False}
    if k is None:
        plan.update(arrive_t=round(lv[n], 1), jumps_left_end=int(lv[n] / full))
        return plan
    plan.update(critical={"n": k, "name": route[k - 1][0]}, last_safe={"n": k - 1, "pos": list(pos[k - 1])})
    use = [p for p in points if p.get("x") is not None and usable(p, need, now)]
    plan["stops"] = _route_stops(fs, pos, lv, k, use)
    if not plan["stops"]:
        back = nearest(use, pos[0], safe_range(fs), need, now, 1)
        plan["back"] = back[0] if back else None
    alt = nearest(use, pos[0], math.inf, need, now, 1)
    plan["alt"] = alt[0] if alt else None
    plan["one_way"] = not plan["stops"] and plan["back"] is None
    plan["rats"] = plan["one_way"] and plan["alt"] is None
    return plan


def _named(head: str, p: dict, tail: str) -> str:
    """head + the point's system + tail in LINE_MAX characters; only the
    system name is cut."""
    name = str(p.get("system") or p.get("name") or "")[:max(0, LINE_MAX - len(head) - len(tail))].rstrip()
    return (head + name + tail)[:LINE_MAX]


def route_line(plan: Optional[dict]) -> Optional[Tuple[str, str]]:
    """One overlay line for a route plan: (text, level "ok" | "warn" |
    "alert"), at most LINE_MAX characters; None without a plan."""
    if not plan:
        return None
    if plan["ok"]:
        return ("FUEL OK - arrive %.0f t (%d jumps left)" % (plan["arrive_t"], plan["jumps_left_end"]), "ok")
    if plan["stops"]:
        s = plan["stops"][0]
        return (_named("REFUEL before jump %d: " % (s["n"] + 1), s["point"], " +%.0f LY" % s["detour_ly"]), "warn")
    if plan["back"]:
        b = plan["back"]
        return (_named("REFUEL FIRST: ", b, " %.0f LY" % float(b.get("dist") or 0.0)), "warn")
    return ("ONE-WAY: fuel ends at jump %d" % plan["critical"]["n"], "alert")
