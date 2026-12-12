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
  * which points are usable (`usable`) and the nearest ones (`nearest`);
  * the flight target and the status text (`stop_for`, `point_text`);
  * NS4, the one automatic online lookup: the Spansh request body
    (`online_body`, `online_radius`), its answer (`parse_online`), the cache
    cells (`cell`, `cache_fresh`, `online_points`) and the ask gate (`AskGate`).

A refuel point is a dict: market_id, name, kind ("station" | "carrier"),
system, id64, x, y, z, pad ("S" | "M" | "L" | None), refuel, services, ts
(epoch seconds or None), source ("journal" | "Spansh") and access.
"""
from __future__ import annotations

import calendar
import json
import math
import sqlite3
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence

if __package__:
    from .fuelsafe import STOP_JUMPS, WARN_JUMPS
else:                                      # run on its own / from the FIS
    from fuelsafe import STOP_JUMPS, WARN_JUMPS  # type: ignore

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
                  "federation_gunship empire_trader ferdelance mamba python python_nx krait_mkii krait_light "
                  "type6 type7 type8 typex typex_2 typex_3 mandalay corsair"),
            ("L", "anaconda cutter federation_corvette type9 type9_military belugaliner orca panthermkii")):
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


def local_rows(cx: Any, pos: Sequence[float], radius: float) -> List[dict]:
    """The refuel points the commander docked at, in the cube of `radius` ly
    around `pos` (positions from the systems table; a point in a system
    without coordinates is left out), source "journal". `cx`: a sqlite3
    connection or anything with an execute returning rows. [] on any
    sqlite error (an older database) or a bad position. The plugin and the
    FIS both use it."""
    here = _pos3(pos)
    if here is None:
        return []
    r = float(radius)
    args = (here[0] - r, here[0] + r, here[1] - r, here[1] + r, here[2] - r, here[2] + r)
    try:
        rows = cx.execute(_SQL_POINTS, args).fetchall()
    except sqlite3.Error:
        return []
    return [_row_point(row) for row in rows]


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


def points_from_favourites(data: dict, fid: Optional[str], now: float) -> List[dict]:
    """Carrier points from the FIS favourites file for commander `fid`
    (`commanders[fid].online`, source "Spansh"); a bad shape gives []. `now` is
    not used (the age is judged later, in `usable`); it stays for the callers' signature."""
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


def point_text(p: dict, now: float) -> str:
    """"<station> in <system> <d> ly (<P> pad)", with the age of an online
    answer: "(<P> pad, Spansh <h> h ago)". The panel status, the log and the
    QRH answer use this one text."""
    tail = "%s pad" % p.get("pad")
    if p.get("source") == "Spansh" and p.get("ts") is not None:
        tail += ", Spansh %d h ago" % max(0, int((now - p["ts"]) // 3600))
    return "%s in %s %.0f ly (%s)" % (p.get("name"), p.get("system"), float(p.get("dist") or 0.0), tail)


def _access_all(p: dict) -> bool:
    return "".join(str(p.get("access") or "").lower().split()) == "all"


def usable(p: dict, need: str, now: float, own_callsign: Optional[str] = None) -> bool:
    """A point is usable when it sells fuel, fits the pad, and - for a
    carrier that is not the own one - was seen within CARRIER_STALE_S and
    is open to all (online) or was docked at (journal)."""
    if not p.get("refuel") or not fits(p, need):
        return False
    if p.get("kind") != "carrier":
        return True
    if own_callsign and str(p.get("name") or "").upper() == str(own_callsign).upper():
        return True
    ts = p.get("ts")
    if ts is None or now - ts > CARRIER_STALE_S:
        return False
    return p.get("source") == "journal" or _access_all(p)


def nearest(points: Iterable[dict], pos: Sequence[float], reach: float, need: str, now: float,
            n: int = LIST_N, own_callsign: Optional[str] = None) -> List[dict]:
    """Usable points within `reach` ly of `pos`, nearest first (at most `n`),
    each a copy with `dist` (2 decimals)."""
    here = _pos3(pos)
    if here is None:
        return []
    out: List[dict] = []
    for p in points:
        if p.get("x") is None or not usable(p, need, now, own_callsign):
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
    ship changes. A failed lookup still counts for its phase."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._done: set = set()
        self._ship: Any = None

    def phase(self, ship_key: Any, jumps_left: Optional[int]) -> None:
        """Note the ship and its fuel; a closed phase may be asked again."""
        low = jumps_left is not None and jumps_left <= WARN_JUMPS
        with self._lock:
            if ship_key != self._ship or not low:
                self._done.discard("low")
            self._ship = ship_key

    def due(self, key: str) -> bool:
        """True when `key` was not asked yet (in its phase)."""
        with self._lock:
            return key not in self._done

    def mark(self, key: str) -> None:
        """`key` was asked (whatever the answer)."""
        with self._lock:
            self._done.add(key)

    def take(self, key: str) -> bool:
        """due() and mark() at once, under the lock: True for exactly one caller."""
        with self._lock:
            if key in self._done:
                return False
            self._done.add(key)
            return True
