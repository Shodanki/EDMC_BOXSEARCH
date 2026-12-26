# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Builds the JSON snapshots the web interface draws.

All maths that already exists in the plugin is imported, not re-written:
sysroute (Kepler positions, route order), biopredict (genus forecast),
deepspace (fuel model, scoopable), procgen (boxel names).
"""

from __future__ import annotations

import calendar
import json
import math
import sqlite3
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import jetcone
from . import wayfind
from .data import MAIN, Database, _json

G0 = 9.80665
ATM = 101325.0
LS_PER_M = 1.0 / 299792458.0

_plugin = None   # lazily imported plugin modules


def plugin():
    """The plugin's pure modules. Imported late so config can set sys.path."""
    global _plugin
    if _plugin is None:
        import sys
        # the plugin folder is read-only for us: no __pycache__ written there
        keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            import biopredict  # type: ignore
            import deepspace  # type: ignore
            import procgen  # type: ignore
            import sysroute  # type: ignore
            try:
                import surfacenav  # type: ignore   # plugin 4.5+
            except ImportError:
                surfacenav = None
            try:
                import shells  # type: ignore   # plugin 4.6+, info levels 4.7+
                if not hasattr(shells, "info_level"):
                    shells = None
            except ImportError:
                shells = None
            try:
                import biosig  # type: ignore   # plugin 4.11.1+: one signal, several species
            except ImportError:
                biosig = None
            try:
                import groundmine  # type: ignore   # plugin 4.12+: Rhino and ship hold
            except ImportError:
                groundmine = None
            try:
                import regionmap  # type: ignore   # plugin 4.10+: codex regions
                regionmap.region_names()           # load the map now, no bytecode
            except Exception:
                regionmap = None
        finally:
            sys.dont_write_bytecode = keep

        class _P:
            pass
        p = _P()
        p.sysroute, p.biopredict, p.deepspace, p.procgen = \
            sysroute, biopredict, deepspace, procgen
        p.surfacenav = surfacenav
        p.shells = shells
        p.regionmap = regionmap
        p.biosig = biosig
        p.groundmine = groundmine
        p.learnreset = _optional("learnreset")     # plugin 5.0+: model resets (SK3)
        p.bodyvalue = _optional("bodyvalue")       # plugin 4.12+: what exploration data is worth (B6)
        p.findodds = _optional("findodds")         # plugin 5.0+: chance of a find, V0 (FX3)
        p.callcount = _optional("callcount")       # plugin 5.1+: the FIS's own online requests (A4)
        p.fuelsafe = _optional("fuelsafe")         # plugin 5.2+: nearest scoop star, fuel stop (SG2)
        p.deadend = _optional("deadend")           # plugin 5.2+: ONE-WAY? before a boosted jump (SG1)
        p.existmodel = _optional("existmodel")     # plugin 5.2+: where a system exists, learnt (LN1)
        p.permitmarks = _optional("permitmarks")   # plugin 5.2+: own permit marks (WF4)
        p.systasks = _optional("systasks")         # plugin 5.3+: the task flow (FL)
        p.refuel = _optional("refuel")             # plugin 5.4+: fuel without a fuel scoop (NS6)
        p.threatwarn = _optional("threatwarn")     # plugin 5.4+: the threat warning's Watch
        p.approach = _optional("approach")         # plugin 5.4+: glide path to a known settlement
        _plugin = p
    return _plugin


def _optional(name: str) -> Any:
    """A plugin module that older plugins lack, or None (no bytecode written)."""
    import importlib
    import sys
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        return importlib.import_module(name)
    except ImportError:
        return None
    finally:
        sys.dont_write_bytecode = keep


def region_of(pos: Optional[Sequence[float]], id64: Optional[int] = None) -> Optional[Tuple[int, str]]:
    """Codex region (id, name) of a position, else of an id64's boxel - or
    None (outside, unknown, or a plugin older than 4.10)."""
    rm = getattr(plugin(), "regionmap", None)
    if rm is None:
        return None
    try:
        if pos:
            return rm.find_region(float(pos[0]), float(pos[1]), float(pos[2]))
        if id64:
            return rm.find_region_for_id64(int(id64))
    except Exception:
        return None
    return None


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

Q_ESTIMATE = 10      # sysdb: a position derived from name/id64 (boxel centre)


def info_level(row: Any, regions: Optional[Dict[str, list]]) -> Tuple[str, List[str]]:
    """I1 information level of a system row: known / inhabited / checked
    (asked, nobody has it = 'in no database') / unchecked (nobody asked).
    Same rule as the plugin briefing (shells.info_level)."""
    if row is None:
        return "unchecked", []
    srcs = set((row["sources"] or "").split(","))
    pos = None
    q = row["quality"] if "quality" in row.keys() else None
    if row["x"] is not None and (q is None or q > Q_ESTIMATE):
        pos = (row["x"], row["y"], row["z"])
    sh = plugin().shells
    if sh is None:                         # older plugin: the old rule
        return ("known" if Database.known_sources(row) else "checked"), []
    return sh.info_level(srcs, pos, regions or {})


def _r(v: Optional[float], nd: int = 2) -> Optional[float]:
    if v is None:
        return None
    try:
        return round(float(v), nd)
    except (TypeError, ValueError):
        return None


def _dist3(a: Sequence[float], b: Sequence[float]) -> float:
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def body_class(row) -> str:
    """Display class: planet class, star type or 'Belt' / 'Barycentre'."""
    if row["kind"] == "Star":
        return row["star_type"] or "Star"
    return row["planet_class"] or row["kind"] or "?"


# Colour category for the 3D view and the legend - kept rule based and small
def colour_key(row) -> str:
    """The display colour class of a body: star class, remnant, planet class or
    belt."""
    if row["kind"] == "Star":
        st = (row["star_type"] or "?").upper()
        if st.startswith(("D", "N", "H")) or st in ("SUPERMASSIVEBLACKHOLE",):
            return "star-remnant"
        head = st.split("_", 1)[0]                          # "M_RedGiant" is an M; "TTS" is no T dwarf (5.6.0)
        if head in ("TTS", "AEBE"):
            return "star-" + head.lower()
        if head.startswith(("C", "S", "MS")):               # carbon stars and their kin: deep red
            return "star-c"
        return "star-" + (head if len(head) == 1 and head in "OBAFGKMLTY" else "x").lower()
    pc = (row["planet_class"] or "").lower()
    if "gas giant" in pc or "water giant" in pc:        # before water/ammonia: "with water based life"
        return _gas_key(pc)
    if "earthlike" in pc:
        return "elw"
    if "water world" in pc:
        return "water"
    if "ammonia" in pc:
        return "ammonia"
    if "icy" in pc:
        return "icy"
    if "metal rich" in pc:
        return "metalrich"
    if "metal" in pc:
        return "metal"
    if "rocky ice" in pc:
        return "rockyice"
    if "rocky" in pc:
        return "rocky"
    return "other"


GAS_KEYS = (("water giant", "watergiant"), ("water based", "gas-water"), ("ammonia based", "gas-ammonia"),
            ("helium", "gas-helium"), ("class v ", "gas-5"), ("class iv ", "gas-4"), ("class iii ", "gas-3"),
            ("class ii ", "gas-2"), ("class i ", "gas-1"))


def _gas_key(pc: str) -> str:
    """The colour class of a gas giant (19.12.2026): its Sudarsky class or what lives in it; "gas"
    for one the table does not know."""
    return next((key for part, key in GAS_KEYS if part in pc), "gas")


def is_scoopable(star_type: Optional[str]) -> bool:
    """True for star classes a fuel scoop works at (the plugin's rule)."""
    return bool(plugin().deepspace.is_scoopable(star_type))


def boost_kind(star_type: Optional[str]) -> Optional[str]:
    """B8: a jet cone to supercharge the FSD - neutron star (x4) or white dwarf (x1.5)."""
    s = (star_type or "").strip()
    if s == "N":
        return "neutron"
    if s.startswith("D") and len(s) <= 3 and s[1:].isalpha() or s == "D":
        return "white_dwarf"
    return None


def hazard_kind(star_type: Optional[str]) -> Optional[str]:
    """HZ1 (user 05.12.): a star that can hurt, as the overlay warns of it -
    neutron star or white dwarf (jet cones, heat), black hole."""
    s = (star_type or "").strip()
    if s in ("H", "SupermassiveBlackHole"):
        return "black_hole"
    return boost_kind(s)


# ---------------------------------------------------------------------------
# system (TAKTIK)
# ---------------------------------------------------------------------------

def _orbit_points(sr: Any, b: Any, parent_pos: Sequence[float], n: int = 72
                  ) -> Optional[List[List[float]]]:
    """The orbit line of a body, in the same chained frame as its position
    (5.0, K1: every orbit in the frame of its parent)."""
    pts = sr.orbit_points(b, parent_pos, n)
    if not pts:
        return None
    return [[round(v, 3) for v in q] for q in pts]


def _pole(sr: Any, b: Any) -> Optional[List[float]]:
    """The pole of the body's equator (sysroute.equator_pole), rounded; the
    FIS turns the rings of the body into that plane."""
    p = sr.equator_pole(b)
    return [round(v, 4) for v in p] if p else None


def _jet(r: Any) -> Optional[str]:
    """HZ2: the jet kind of a star row (jetcone.jet), None for any other body."""
    if r["kind"] != "Star" or "star_type" not in r.keys():
        return None
    return jetcone.jet(boost_kind(r["star_type"]))


def _kepler(b: Any) -> Optional[Dict[str, Any]]:
    """The Kepler watch of one body (sysroute SK1): the error of the model at
    the scan in % of its own orbit and of the arrival distance, and whether
    the game's distance placed it. None when the body could not be checked."""
    c = getattr(b, "check", None)
    if not c or getattr(b, "kind", None) == "Ring":     # a ring's scan carries no orbit of its own
        return None
    return {"orbit_pct": round(c[0] * 100.0, 2), "arrival_pct": round(c[1] * 100.0, 2),
            "trusted": bool(getattr(b, "trusted", False))}


def _rings(row, hotspots: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> List[Dict[str, Any]]:
    """Rings with class, width - and the hotspots you mapped in each (DSS)."""
    out = []
    for r in _json(row["rings_json"], []) or []:
        out.append({"name": r.get("name"), "cls": r.get("cls"),
                    "hotspots": (hotspots or {}).get(r.get("name") or "", []),
                    "mass": r.get("mass"),
                    "inner_km": _r((r.get("inner") or 0) / 1000.0, 0),
                    "outer_km": _r((r.get("outer") or 0) / 1000.0, 0),
                    "belt": "Belt" in (r.get("name") or "")})
    return out


# M10: what the FSS lists as a place to go - not the passing signal sources
POI_TYPES = {
    "FleetCarrier": "carrier", "SquadronCarrier": "carrier",
    "NavBeacon": "beacon", "ResourceExtraction": "extraction", "Titan": "station",
    "Outpost": "station", "Installation": "station", "Megaship": "station",
    "StationCoriolis": "station", "StationONeilCylinder": "station", "StationONeilOrbis": "station",
    "StationBernalSphere": "station", "StationMegaShip": "station", "StationAsteroid": "station",
    "Station": "station",
}
POI_ORDER = {"station": 0, "settlement": 1, "carrier": 2, "extraction": 3, "beacon": 4}


def nav_beacon(archive: Any, id64: int) -> Optional[Dict[str, Any]]:
    """The last NavBeaconScan in this system: every body is known from the
    beacon (data, but no discovery and no exploration data of your own)."""
    if archive is None:
        return None
    try:
        hit = None
        for e in archive.events():
            if e.get("event") == "NavBeaconScan" and e.get("SystemAddress") == id64:
                hit = e
    except Exception:
        return None
    if hit is None:
        return None
    return {"ts": hit.get("timestamp"), "bodies": hit.get("NumBodies")}


def map_note(bodies: List[Dict[str, Any]], body_count: Any, poi: Any,
             beacon: Any) -> Optional[Dict[str, Any]]:
    """5.3: why the SYSTEM map stays empty - no body of the system scanned yet.

    The FSS discovery scan only counts the bodies; a body's place comes with
    its Scan (resolved in the FSS, scanned close by, or every body at once
    from a nav beacon). After a carrier jump not even the arrival star is
    scanned. None as soon as one body is scanned."""
    if any(b.get("kind") for b in bodies):
        return None
    try:
        known = max(int(body_count or 0), len(bodies))
    except (TypeError, ValueError):
        known = len(bodies)
    has_beacon = any(p.get("kind") == "beacon" for p in (poi or []))
    return {"scanned": 0, "known": known, "beacon": bool(has_beacon and not beacon)}


def system_poi(db: Database, id64: int, archive: Any = None) -> List[Dict[str, Any]]:
    """
    M10: points of interest of one system, from your own journals and the
    plugin database - stations, outposts, installations and megaships,
    settlements (with their body), fleet carriers seen there, nav beacons
    and extraction sites. Latest sighting per name; docking adds the
    distance from the arrival star.
    """
    pois: Dict[Tuple[str, str], Dict[str, Any]] = {}
    evs = []
    if archive is not None:
        try:
            archive.refresh()
            evs = [e for e in archive.events() if e.get("SystemAddress") == id64]
        except Exception:
            evs = []
    for e in evs:
        ev = e.get("event")
        if ev == "FSSSignalDiscovered":
            _poi_signal(pois, e)
        elif ev == "Docked":
            _poi_docked(pois, e)
    _poi_settlements(db, id64, pois)
    _merge_carriers(pois)
    out = list(pois.values())
    # by kind; carriers come and go - the latest sightings first
    carriers = sorted((p for p in out if p["kind"] == "carrier"),
                      key=lambda p: p.get("seen") or "", reverse=True)
    rest = sorted((p for p in out if p["kind"] != "carrier"),
                  key=lambda p: (POI_ORDER.get(p["kind"], 9), p["name"]))
    before = [p for p in rest if POI_ORDER.get(p["kind"], 9) < POI_ORDER["carrier"]]
    after = [p for p in rest if POI_ORDER.get(p["kind"], 9) > POI_ORDER["carrier"]]
    return before + carriers + after


def _poi_signal(pois: Dict[Tuple[str, str], Dict[str, Any]], e: Dict[str, Any]) -> None:
    """A place the FSS showed (station, carrier, beacon, site ...)."""
    st = e.get("SignalType") or ""
    kind = POI_TYPES.get(st) or ("station" if e.get("IsStation") and st != "FleetCarrier" else None)
    if not kind:
        return
    name = e.get("SignalName_Localised") or e.get("SignalName") or ""
    if not name or name.startswith("$"):
        return
    p = pois.setdefault((kind, name), {"kind": kind, "type": st, "name": name})
    p["seen"] = max(p.get("seen") or "", e.get("timestamp") or "")


def _poi_docked(pois: Dict[Tuple[str, str], Dict[str, Any]], e: Dict[str, Any]) -> None:
    """A place you docked at, with its distance from the arrival star."""
    name = e.get("StationName_Localised") or e.get("StationName") or ""
    st = e.get("StationType") or ""
    kind = POI_TYPES.get(st, "station")
    if not name:
        return
    p = pois.setdefault((kind, name), {"kind": kind, "type": st, "name": name})
    p["seen"] = max(p.get("seen") or "", e.get("timestamp") or "")
    p["docked"] = True
    if e.get("DistFromStarLS") is not None:
        p["dist_ls"] = _r(e.get("DistFromStarLS"), 0)
        p["_dist"] = float(e.get("DistFromStarLS"))       # S2: exact, for place_pois


def _poi_settlements(db: Database, id64: int, pois: Dict[Tuple[str, str], Dict[str, Any]]) -> None:
    """Settlements from the plugin database, with their body."""
    srow = db.system_by_id64(id64)
    sysname = srow["name"] if srow is not None else ""
    try:
        rows = db.settlements_of(id64)
    except Exception:
        rows = []
    for r in rows:
        body = r["body_name"] or ""
        short = body[len(sysname):].strip() if sysname and body.startswith(sysname) else body
        pois[("settlement", (r["label"] or "") + "@" + body)] = {
            "kind": "settlement", "type": "Settlement", "name": r["label"] or "?", "body": short,
            "body_name": body, "lat": _r(r["lat"], 4), "lon": _r(r["lon"], 4), "seen": r["ts"]}


def _merge_carriers(pois: Dict[Tuple[str, str], Dict[str, Any]]) -> None:
    """A carrier seen in the FSS ("NAME K7Q-12Z") and docked at ("K7Q-12Z")
    is one carrier: one line with name and callsign (11.11.)."""
    from .carriers import is_callsign, parse_signal
    merged: Dict[str, Dict[str, Any]] = {}
    for key in [k for k in pois if k[0] == "carrier"]:
        p = pois.pop(key)
        nm = p["name"]
        cs = nm if is_callsign(nm) else (parse_signal(nm) or {}).get("callsign")
        if not cs:
            pois[key] = p
            continue
        m = merged.get(cs)
        if m is None:
            merged[cs] = p
            continue
        for k, v in p.items():
            if k == "name":
                if len(v) > len(m["name"]):
                    m["name"] = v                      # the one with the name
            elif k == "seen":
                m["seen"] = max(m.get("seen") or "", v or "")
            elif m.get(k) is None:
                m[k] = v
    for cs, p in merged.items():
        pois[("carrier", cs)] = p


PLACE_TOL_LS = 1.0       # S2: a station orbits within a light second or so of its body
PLACE_TOL_REL = 0.003    # ... or 0.3 % of its distance from the star, far out
CARRIER_PLACE_H = 24.0   # a carrier moves on: placed only this long after docking


def place_pois(poi: List[Dict[str, Any]], rows: Iterable[Any],
               bodies: Iterable[Dict[str, Any]], now: float) -> None:
    """
    S2: a station or carrier you docked at, beside its body in the map. The
    game names no parent body for a station - Docked gives its distance from
    the arrival star (DistFromStarLS), the scans give every body's. The body
    whose distance matches (within PLACE_TOL_LS, or PLACE_TOL_REL far out) is
    where it is; with none, it stays in the list only - no guessed place.
    Sets p["near"]; for a carrier also "fresh" (docked within CARRIER_PLACE_H):
    another commander's carrier is drawn only while fresh, your favourites as
    long as their newest known position is this system (server, S2b).
    """
    short = {b.get("body_id"): b.get("short") or b.get("name") for b in bodies}
    cand = []
    for r in rows:
        try:
            ls = r["arrival_ls"]
        except (KeyError, IndexError):
            ls = None
        if ls is not None:
            cand.append((float(ls), r["body_id"], r["name"]))
    from .live import parse_ts
    for p in poi:
        d = p.pop("_dist", None)
        if d is None or not cand or p.get("kind") not in ("station", "carrier"):
            continue
        ls, bid, name = min(cand, key=lambda c: abs(c[0] - d))
        if abs(ls - d) <= max(PLACE_TOL_LS, PLACE_TOL_REL * d):
            p["near"] = {"body_id": bid, "name": name, "short": short.get(bid) or name,
                         "off_ls": _r(abs(ls - d), 2)}
            if p["kind"] == "carrier":
                seen = parse_ts(p.get("seen")) if p.get("seen") else None
                p["near"]["fresh"] = seen is not None and now - seen <= CARRIER_PLACE_H * 3600


def build_system(db: Database, id64: int, live: Optional[Dict[str, Any]] = None,
                 filters: Sequence[str] = ("todo",),
                 now: Optional[float] = None,
                 cost_model: Any = None,
                 order_model: Any = None,
                 skip_arrival: bool = False,
                 archive: Any = None,
                 fid: Optional[str] = None,
                 at_scan: bool = False) -> Dict[str, Any]:
    """Everything TAKTIK needs: bodies at Kepler positions, orbits, route, fix.
    at_scan (Z3a, 5.3): each body where its scan saw it, not moved on to now.

    fid (C1): the commander playing - scans, maps, first discoveries and
    species are their own, what is known about the bodies is shared."""
    p = plugin()
    sr = p.sysroute
    now = time.time() if now is None else now
    srow = db.system_for(db.system_by_id64(id64), fid)
    rows = db.bodies_for(id64, fid)
    out = _system_head(db, id64, srow, rows, fid, now)
    name = out["name"]
    if not rows:
        out["fix"] = _fix(out, {}, live, now)
        try:
            poi = system_poi(db, id64, archive)
        except Exception:
            poi = []
        out["map_note"] = map_note([], out["body_count"], poi, nav_beacon(archive, id64))
        return out

    hs_by_ring = _hotspots_by_ring(db, id64)
    bodies, by_row = _system_bodies(p, db, rows, name, None if at_scan else now)
    out["scanned_ts"] = max((r["scan_ts"] or 0 for r in rows), default=0) or None   # SC1
    rt = _system_route(sr, db, bodies, name, filters, cost_model, order_model, skip_arrival, fid, id64)
    if not any(b.pos for b in bodies.values()):
        sr.resolve_positions(bodies)

    for bid, b in sorted(bodies.items()):
        out["bodies"].append(_body_entry(sr, bid, b, by_row[bid], bodies, hs_by_ring))
    # SK1: the Kepler watch - how many places the game's own distances confirm
    out["kepler"] = sr.check_summary(bodies) if hasattr(sr, "check_summary") else None

    out["bio"] = bio_list(db, id64, rows, out["bodies"])
    out["bio_multi"] = _multi_stats(db, out["bio"], archive)
    lost = [b for b in out["bodies"] if b["flags"]["lost"]]
    if lost:
        out["lost"] = {"bodies": len(lost),
                       "scan": sum(1 for b in lost if "scan" in b["flags"]["lost"]),
                       "map": sum(1 for b in lost if "map" in b["flags"]["lost"]),
                       "bio": [w[4:] for b in lost for w in b["flags"]["lost"] if w.startswith("bio:")]}
    _system_places(db, id64, archive, rows, out, now)
    from . import science
    try:
        out["report"] = science.system_report([dict(r) for r in rows], out)
    except Exception:                       # a report must never cost the map
        out["report"] = []

    route, cm = rt["route"], rt["cm"]
    legs, next_idx = _route_legs(route, rows, out, rt["start"], rt["full"])
    out["route"] = {
        "filters": rt["flist"], "full_tour": rt["full"], "legs": legs, "next": next_idx,
        "start": rt["route_from"],
        "summary": route.summary(), "total_ls": round(route.total_ls, 0),
        "total_min": round(route.total_s / 60.0, 1), "skipped": route.skipped,
        "cost_model": cm.as_dict(),
        "calibrated": cm is not sr.DEFAULT_MODEL,
    }
    out["fix"] = _fix(out, by_row, live, now)
    return out


def _system_head(db: Database, id64: int, srow: Any, rows: Any, fid: Optional[str],
                 now: float) -> Dict[str, Any]:
    """The SYSTEM record without its bodies: name, star, position, state."""
    name = srow["name"] if srow is not None else None
    if not name and rows:
        # derive system name from the main star's name
        star = min(rows, key=lambda r: r["body_id"])
        name = star["name"]
    return {
        "id64": id64, "name": name, "known": srow is not None,
        "star_class": srow["star_class"] if srow is not None else None,
        "pos": [srow["x"], srow["y"], srow["z"]] if srow is not None and srow["x"] is not None else None,
        "body_count": srow["body_count"] if srow is not None else None,
        "fss_complete": bool(srow["fss_complete"]) if srow is not None else False,
        "visited": bool(srow["visited"]) if srow is not None else False,
        "known_sources": Database.known_sources(srow),
        # SC1 (5.1.0): how old what we know is - the system row, your newest scan
        "known_updated": srow["updated"] if srow is not None else None,
        "info_level": info_level(srow, db.shell_regions())[0],
        "bodies": [], "route": None, "fix": None, "generated": now,
        # C1: other commanders on this PC who have been here
        "also_by": db.explorers(id64, but=fid) if fid else [],
    }


def _hotspots_by_ring(db: Database, id64: int) -> Dict[str, List[Dict[str, Any]]]:
    """Ring hotspots by ring name (the journal knows no position in the ring)."""
    hs_by_ring: Dict[str, List[Dict[str, Any]]] = {}
    try:
        for h in db.hotspots_of(id64):
            hs_by_ring.setdefault(h["body_name"] or "", []).append(
                {"material": h["label"] or h["material"], "count": h["count"]})
    except Exception:
        hs_by_ring = {}
    return hs_by_ring


def _system_bodies(p: Any, db: Database, rows: Any, name: Optional[str], now: Optional[float]) -> Tuple[Any, Any]:
    """The plugin's Body objects for the rows (short names, rings, bio
    hints as the plugin builds them) and the rows by body id."""
    sr = p.sysroute
    bodies = sr.bodies_from_rows(rows, now=now)
    for b in bodies.values():
        b.short = sr.shorten(b.name, name or "")
    by_row = {r["body_id"]: r for r in rows}
    for bid, b in bodies.items():
        b.rings = bool(by_row[bid]["ring_classes"] or by_row[bid]["rings_json"])

    # bio hints exactly as the plugin builds them
    try:
        model = p.biopredict.BioModel.learn(db.bio_training_rows())
        for b in bodies.values():
            b.bio_hint = model.hint(by_row[b.body_id])
    except Exception:
        pass
    return bodies, by_row


def _system_route(sr: Any, db: Database, bodies: Any, name: Optional[str], filters: Sequence[str],
                  cost_model: Any, order_model: Any, skip_arrival: bool, fid: Optional[str],
                  id64: int) -> Dict[str, Any]:
    """The route in the plugin's order: route, the cost model, its start and filters."""
    # route in the plugin's order (plan_route resolves positions as well)
    flist = list(filters) or ["todo"]
    # order with the model the plugin uses, times with the measured one
    cm = cost_model or sr.DEFAULT_MODEL
    om = order_model or cm
    # R3: arrived on board a carrier in a system you had not explored - the
    # route of this visit starts at the carrier's body, the arrival star left
    # out (the plugin decided it at the arrival; same rule, same data)
    start, route_from = (0.0, 0.0, 0.0), None
    r3 = db.route_start(fid, id64) if fid else None
    if r3 and hasattr(sr, "start_at_body"):
        at = sr.start_at_body(bodies, r3[0])
        if at:
            start, skip_arrival = at, True
            route_from = {"body_id": r3[0], "name": r3[1],
                          "short": sr.shorten(r3[1], name or "") if r3[1] else None}
    route = sr.plan_route(name or "", bodies, model=om, filters=flist,
                          skip_arrival=skip_arrival, start=start)
    full = False
    if not route.stops and "all" not in flist:
        route = sr.plan_route(name or "", bodies, model=om, filters=["all"],
                              skip_arrival=skip_arrival, start=start)
        full = bool(route.stops)            # nothing left to do: the whole system, "all done"
    if om is not cm:
        _recost(route, cm)
    return {"route": route, "cm": cm, "full": full, "start": start, "route_from": route_from,
            "flist": flist}


def _body_entry(sr: Any, bid: int, b: Any, r: Any, bodies: Any,
                hs_by_ring: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """One body of the SYSTEM record: place, orbit, size, rings, flags."""
    pos = list(b.pos or (0.0, 0.0, 0.0))
    parent = bodies.get(b.parent_id) if b.parent_id is not None else None
    if parent is not None and parent.pos is not None:
        ppos = parent.pos
    else:
        ppos = (pos[0] - b.rel[0], pos[1] - b.rel[1], pos[2] - b.rel[2])
    radius = r["radius"]
    return {
        "body_id": bid, "name": b.name, "short": b.short,
        "kind": r["kind"], "cls": body_class(r), "colour": colour_key(r),
        "parent_id": b.parent_id,
        "pos": [round(v, 6) for v in pos],              # 1e-6 LS: a moon pair turns within 0.005 LS
        # where the orbit is centred (parent body or unscanned barycentre)
        "ppos": [round(v, 6) for v in ppos],
        "orbit": _orbit_points(sr, b, ppos) if r["kind"] != "Ring" else None,
        # the equator: rings and moons lie in it (K2), None when unknown
        "pole": _pole(sr, b),
        # SK1: error at the scan in % of the own orbit; placed by the game's distance
        "kepler": _kepler(b),
        "radius_km": _r(radius / 1000.0, 1) if radius else None,
        "radius_ls": (radius * LS_PER_M) if radius else None,
        "arrival_ls": _r(r["arrival_ls"], 1),
        "landable": bool(r["landable"]),
        "terraform": r["terraform"] or "",
        "rings": _rings(r, hs_by_ring),
        "group": sr.group_label(b), "moon": sr.is_moon(b),
        "flags": _body_flags(sr, b, r),
        "bio_hint": b.bio_hint,
        # HZ2: a neutron star / white dwarf has jet cones - no direction (not in the game data)
        "jet": _jet(r),
    }


def _body_flags(sr: Any, b: Any, r: Any) -> Dict[str, Any]:
    """The flags of a body: first discovery, mapped, signals, work, losses."""
    return {
        "first": r["was_discovered"] == 0,
        "first_map": r["was_mapped"] == 0 and r["kind"] == "Planet",
        "mapped": bool(r["mapped"]),
        "footfall": r["was_footfalled"] == 0 and bool(r["landable"]),
        "bio": int(r["sig_bio"] or 0),
        "geo": int(r["sig_geo"] or 0),
        "organics": int(r["organics"] or 0),
        "valuable": (r["planet_class"] in sr.VALUABLE
                     or (r["terraform"] or "") == "Terraformable"),
        "wants_dss": b.wants_dss, "wants_bio": b.wants_bio,
        # lost with the ship, still to redo: "scan", "map", "bio:<species>"
        "lost": _json(r["lost_what"], []) if "lost_what" in r.keys() else [],
    }


def _system_places(db: Database, id64: int, archive: Any, rows: Any, out: Dict[str, Any],
                   now: float) -> None:
    """M10: stations, settlements, carriers, beacons - and a mark on the body."""
    try:
        out["poi"] = system_poi(db, id64, archive)
    except Exception:
        out["poi"] = []
    try:
        place_pois(out["poi"], rows, out["bodies"], now)
    except Exception:                       # a place must never cost the map
        for p in out["poi"]:
            p.pop("_dist", None)
    out["nav_beacon"] = nav_beacon(archive, id64)
    out["map_note"] = map_note(out["bodies"], out.get("body_count"), out["poi"], out["nav_beacon"])
    by_body = {}
    for p in out["poi"]:
        if p["kind"] == "settlement":
            by_body[p["body_name"]] = by_body.get(p["body_name"], 0) + 1
    if by_body:
        for b in out["bodies"]:
            n = by_body.get(b.get("name"))
            if n:
                b["flags"]["settlement"] = n


def _route_legs(route: Any, rows: Any, out: Dict[str, Any], start: Any,
                full: bool) -> Tuple[List[Dict[str, Any]], Optional[int]]:
    """The route's legs for the map, and the number of the next one not done."""
    done_ids = {r["body_id"] for r in rows if r["route_done"]}
    lost_ids = {b["body_id"] for b in out["bodies"] if b["flags"]["lost"]}
    legs = []
    next_idx = None
    prev = start
    for i, s in enumerate(route.stops, 1):
        b = s.body
        done = b.body_id in done_ids        # the plugin's own route ticks
        if not done and next_idx is None and not full:
            next_idx = i
        legs.append({
            "n": i, "body_id": b.body_id, "short": b.short,
            "from": [round(v, 3) for v in prev], "to": [round(v, 3) for v in b.pos],
            "leg_ls": round(s.leg_ls, 1), "leg_min": round(s.leg_s / 60.0, 1),
            "cum_min": round(s.cum_s / 60.0, 1),
            "work": (s.work + (" | " + b.bio_hint if b.bio_hint and b.wants_bio else "")),
            "group": s.group, "group_start": s.group_start, "moon": s.is_moon,
            "done": done, "lost": bool(lost_ids and b.body_id in lost_ids),
            "label": "LEG %d · %.0f LS · ~%.0f min" % (i, s.leg_ls, max(1.0, s.leg_s / 60.0)),
        })
        prev = b.pos
    return legs, next_idx


def bio_list(db: Database, id64: int, rows, bodies: List[Dict[str, Any]]
             ) -> List[Dict[str, Any]]:
    """
    TAKTIK: every body of the system with biology - analysed species (from
    the ScanOrganic history), species being sampled (samples taken, from
    the surface marks), genera the DSS named but nobody has started, and
    the forecast for bodies only the FSS has counted.
    """
    import json as _json
    p = plugin()
    short = {b["body_id"]: b for b in bodies}
    out: List[Dict[str, Any]] = []
    codex = db.codex_species(id64) if hasattr(db, "codex_species") else {}

    def col(r, k):
        try:
            return r[k]
        except (IndexError, KeyError):       # older plugin database
            return None

    for r in sorted(rows, key=lambda r: col(r, "arrival_ls") or 0.0):
        sig = int(col(r, "sig_bio") or 0)
        try:
            analysed = _json.loads(col(r, "bio_species") or "[]")
        except (TypeError, ValueError):
            analysed = []
        genera = [g for g in (col(r, "genuses") or "").split(",") if g]
        if not sig and not analysed and not genera:
            continue
        species: List[Dict[str, Any]] = []
        done = set()
        for a in analysed:
            nm = a.get("species") or "?"
            if nm not in done:
                done.add(nm)
                species.append({"species": nm, "genus": a.get("genus"), "state": "done",
                                "samples": 3})
        if p.surfacenav and r["name"]:
            st = p.surfacenav.body_state([dict(m) for m in db.surface_marks(id64, r["name"])])
            for s in st["species"]:
                if not s["analysed"] and s["species"] not in done:
                    species.append({"species": s["species"], "genus": s["genus"],
                                    "state": "open", "samples": s["samples"]})
        # 4.11.1: species the codex saw here (Brain Trees: one signal, several
        # species) and nobody has sampled yet are open, too
        bs = p.biosig
        res = bs.open_bio(sig, genera, analysed, codex.get(r["body_id"], ())) if bs else None
        for sp in (res or {}).get("open_species", []):
            if sp not in {s["species"] for s in species}:
                species.append({"species": sp, "genus": bs.genus_of(sp), "state": "open", "samples": 0})
        started = {s["genus"] for s in species if s["genus"]}
        b = short.get(r["body_id"]) or {}
        out.append({
            "body_id": r["body_id"], "short": b.get("short") or r["name"],
            "arrival_ls": _r(col(r, "arrival_ls"), 0), "signals": sig,
            "species": species,
            "missing": [g for g in genera if g not in started],
            "multi": (res or {}).get("multi", []),
            "hint": None if genera else b.get("bio_hint"),
        })
    return out


_MULTI_CACHE: Dict[str, Any] = {"key": None, "val": {}}


def _multi_stats(db: Database, bio: List[Dict[str, Any]], archive: Any = None) -> Dict[str, Any]:
    """BT2: for each multi-species genus on this system's bodies, how many
    species one signal stood for on the bodies found so far (biosig
    species_per_signal), worked out again when the database or the archive
    changed. 5.0 EA2: the archive's codex entries and analyses count too."""
    genera = sorted({g for b in bio for g in b.get("multi") or []})
    bs = plugin().biosig
    if not genera or bs is None or not hasattr(bs, "species_per_signal") or not hasattr(db, "genus_finds"):
        return {}
    key = (id(db), db.mtime(), getattr(archive, "rev", None))
    if _MULTI_CACHE["key"] != key:
        _MULTI_CACHE.update(key=key, val={})
    out = {}
    for g in genera:
        if g not in _MULTI_CACHE["val"]:
            suffix = next((s for s, gg in getattr(bs, "_SPECIES_SUFFIX", {}).items() if gg == g), g)
            try:
                from .fleet import ALL_COMMANDERS
                evs = archive.events(ALL_COMMANDERS) if archive is not None else None
                _MULTI_CACHE["val"][g] = bs.species_per_signal(db.genus_finds(g, suffix, evs))
            except Exception:
                _MULTI_CACHE["val"][g] = None
        out[g] = _MULTI_CACHE["val"][g]
    return out


def _recost(route: Any, cm: Any) -> None:
    """Re-time the legs of a planned route with another cost model."""
    cum = 0.0
    for s in route.stops:
        s.leg_s = cm.hop(s.leg_ls)
        s.work_s = cm.work(s.body)
        cum += s.leg_s + s.work_s
        s.cum_s = cum
    route.model = cm


_FIX_EVENTS = ("ApproachBody", "SupercruiseExit", "Touchdown", "Liftoff",
               "SAAScanComplete", "ScanOrganic", "Disembark", "Embark",
               "ApproachSettlement", "Status", "FSDJump", "Location", "CarrierJump")


def _fix(system: Dict[str, Any], by_row: Dict[int, Any],
         live: Optional[Dict[str, Any]], now: float) -> Optional[Dict[str, Any]]:
    """The last known reference point - never an exact ship position."""
    if not live:
        return None
    cur = (live.get("system") or {})
    if cur.get("id64") != system.get("id64"):
        return None
    fx = live.get("last_fix") or {}
    body_id = fx.get("body_id")
    body_name = fx.get("body")
    if fx.get("system_id64") not in (None, system.get("id64")):
        body_id, body_name = None, None
    if body_id is None and body_name:
        # Status.json names the body but carries no BodyID
        for b in system["bodies"]:
            if b["name"] == body_name:
                body_id = b["body_id"]
                break
    if body_id is None:
        # after a jump: the arrival star
        star = None
        for b in system["bodies"]:
            if b["kind"] == "Star" and (b["arrival_ls"] or 0) <= 0.01:
                star = b
                break
        if star is None and system["bodies"]:
            star = min(system["bodies"], key=lambda b: b["body_id"])
        if star is not None:
            body_id, body_name = star["body_id"], star["name"]
        event = fx.get("event") or "FSDJump"
    else:
        event = fx.get("event")
    pos = None
    short = body_name
    for b in system["bodies"]:
        if b["body_id"] == body_id:
            pos, short = b["pos"], b["short"]
            break
    ts = fx.get("ts") or (cur.get("ts"))
    age = (now - ts) / 60.0 if ts else None
    # English label for API users; the browser builds its own in the
    # display language from short + age_min
    label = "LAST FIX · %s" % (short or "?")
    if age is not None:
        label += " · %d min ago" % max(0, int(age))
    return {"body_id": body_id, "body": body_name, "short": short, "event": event,
            "pos": pos, "ts": ts, "age_min": _r(age, 1), "label": label,
            "lat": fx.get("lat"), "lon": fx.get("lon"), "alt": fx.get("alt"),
            "exact": False}


# ---------------------------------------------------------------------------
# body (PLANET)
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# ATLAS (plugin 4.3): signals on bodies, materials picked up
# ---------------------------------------------------------------------------

def sig_label(kind: str, label: Optional[str]) -> str:
    """The display name of a stored signal kind."""
    if kind == "genus:Brain Trees":
        return "Brain Trees"
    if kind == "mining_location":
        return "Planetary Mining Location"
    if kind.startswith("genus:"):
        return "Bio: " + (label or kind[6:])
    if kind.startswith("codex:"):
        return "Codex: " + (label or kind[6:])
    return label or kind


def sig_tone(kind: str) -> str:
    """The colour tone of a signal kind: violet Thargoid, cyan Guardian ..."""
    if kind in ("site:nonhuman", "thargoid", "uss:nonhuman"):
        return "violet"
    if kind in ("site:guardian", "guardian"):
        return "cyan"
    if kind == "genus:Brain Trees" or kind == "mining_location":
        return "amber"
    return "green"


# genera are shown in the bio block already; Brain Trees stay - engineering
_SIG_SKIP = ("biological", "geological")


def body_signals(rows) -> List[Dict[str, Any]]:
    """The signals of a body for display (one line per kind; genera are shown
    with the biology)."""
    out = []
    for r in rows:
        k = r["kind"]
        if k in _SIG_SKIP or (k.startswith("genus:") and k != "genus:Brain Trees"):
            continue
        out.append({"kind": k, "label": sig_label(k, r["label"]), "count": r["count"],
                    "tone": sig_tone(k)})
    out.sort(key=lambda x: (x["tone"] != "violet", -(x["count"] or 0)))
    return out


def system_signals(rows) -> List[Dict[str, Any]]:
    """The signals of a system, summed per kind, for display."""
    agg: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        k = r["kind"]
        if k.startswith("genus:") and k != "genus:Brain Trees":
            continue
        a = agg.setdefault(k, {"kind": k, "label": sig_label(k, r["label"]), "bodies": 0,
                               "total": 0, "tone": sig_tone(k)})
        a["bodies"] += 1
        a["total"] += int(r["count"] or 1)
    return sorted(agg.values(), key=lambda x: (x["tone"] != "violet", -x["total"]))


ATLAS_VIEWS = ("rings", "signals", "materials", "finds", "bio", "systems")
SYSTEM_STATES = ("unvisited", "visited", "surveyed", "only_us", "absent")


def survey_rows(db: Database) -> Dict[str, Any]:
    """
    M6/M14: every system of the active survey sphere with its state - known
    to the online sources but not visited yet, visited, surveyed (FSS
    complete) - plus the names checked in the galaxy map and found not to
    exist. "only_us": no online source knows the system. Read only, from
    the plugin database.
    """
    s = db.survey()
    out: Dict[str, Any] = {"survey": None, "systems": []}
    if s is None or s["cx"] is None:
        return out
    c = (s["cx"], s["cy"], s["cz"])
    out["survey"] = {"start_system": s["start_system"], "center": list(c), "radius": s["radius"],
                     "active": bool(s["active"]), "started": s["started"]}
    regions = db.shell_regions()
    for r in db.systems_in_sphere(c[0], c[1], c[2], s["radius"] or 0.0):
        srcs = Database.known_sources(r)
        state = "surveyed" if r["fss_complete"] else "visited" if r["visited"] else "unvisited"
        level = info_level(r, regions)[0]
        out["systems"].append({
            "name": r["name"], "id64": r["id64"], "x": r["x"], "y": r["y"], "z": r["z"],
            "from_centre_ly": _r(math.dist((r["x"], r["y"], r["z"]), c), 2),
            # I1: "known to no online source" only where they were asked
            "state": state, "only_us": level == "checked", "level": level, "sources": srcs,
            "bodies": r["body_count"]})
    for r in db.absent_all():
        out["systems"].append({"name": r["name"], "id64": None, "x": None, "y": None, "z": None,
                               "from_centre_ly": None, "state": "absent", "only_us": False,
                               "sources": [], "bodies": None, "checked": r["ts"]})
    return out


def _atlas_systems(db: Database, kind: Optional[str], near: Optional[Sequence[float]],
                   limit: int, q: Optional[str], max_ly: Optional[float]) -> Dict[str, Any]:
    """ATLAS SYSTEMS (M6): the survey sphere's systems, nearest first."""
    text = (q or "").strip().lower()
    items = []
    for r in survey_rows(db)["systems"]:
        if kind == "only_us" and not r["only_us"]:
            continue
        if kind and kind != "only_us" and r["state"] != kind:
            continue
        if text and text not in r["name"].lower():
            continue
        it: Dict[str, Any] = {"system": r["name"], "id64": r["id64"], "body": None, "count": None,
                              "key": r["state"], "only_us": r["only_us"], "sources": r["sources"],
                              "bodies": r["bodies"], "dist_ly": None, "rel": None}
        if near and r["x"] is not None:
            dx, dy, dz = r["x"] - near[0], r["y"] - near[1], r["z"] - near[2]
            it["dist_ly"] = _r(math.sqrt(dx * dx + dy * dy + dz * dz), 1)
            it["rel"] = [_r(dx, 2), _r(dy, 2), _r(dz, 2)]
        if max_ly and near and (it["dist_ly"] is None or it["dist_ly"] > max_ly):
            continue
        items.append(it)
    items.sort(key=lambda x: (x["dist_ly"] if x["dist_ly"] is not None else 1e9, x["system"]))
    for it in items:
        it["body_short"] = ""
    return {"view": "systems", "kind": kind, "q": q or "", "max_ly": max_ly,
            "total": len(items), "items": items[:limit]}


def survey_export(db: Database, fmt: str) -> Any:
    """M14: the survey sphere as CSV (text) or JSON (dict)."""
    data = survey_rows(db)
    if fmt == "json":
        return data
    import csv
    import io as _io
    buf = _io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["name", "id64", "x", "y", "z", "from_centre_ly", "state", "only_us",
                "sources", "bodies"])
    for r in data["systems"]:
        w.writerow([r["name"], r["id64"] or "", r["x"] if r["x"] is not None else "",
                    r["y"] if r["y"] is not None else "", r["z"] if r["z"] is not None else "",
                    r["from_centre_ly"] if r["from_centre_ly"] is not None else "", r["state"],
                    "1" if r["only_us"] else "0", "|".join(r["sources"]),
                    r["bodies"] if r["bodies"] is not None else ""])
    return buf.getvalue()


# M1: Horizons-era organics the genetic sampler is assumed not to analyse -
# a body whose only open signals are these counts as done. Not confirmed in
# game. Brain Trees were on this list up to 4.11.0, wrongly: the journals
# show them sampled (ScanOrganic) and sold to Vista Genomics (1 593 700 Cr
# each), and one Brain Trees signal can be several species (biosig).
CODEX_ONLY_GENERA = {"Anemone", "Bark Mounds", "Crystalline Shards",
                     "Sinuous Tubers", "Amphora Plant"}


def _bio_item(r) -> Dict[str, Any]:
    """open/done of one body's bio signals (ATLAS BIOLOGY, M1)."""
    sig, done_n = int(r["sig_bio"] or 0), int(r["organics"] or 0)
    analysed = [a for a in (_json(r["bio_species"], []) or []) if isinstance(a, dict)]
    got = {a.get("genus") for a in analysed if a.get("genus")}
    genera = [g.strip() for g in (r["genuses"] or "").split(",") if g.strip()]
    missing = [g for g in genera if g not in got]
    codex_only = [g for g in missing if g in CODEX_ONLY_GENERA]
    keys = r.keys() if hasattr(r, "keys") else ()
    seen = [x for x in ((r["codex"] if "codex" in keys else None) or "").split("|") if x]
    bs = plugin().biosig
    if bs is not None:
        res = bs.open_bio(sig, [g for g in genera if g not in CODEX_ONLY_GENERA], analysed, seen)
        open_n, open_species, multi = res["open"], res["open_species"], res["multi"]
        if not genera:
            open_n = max(0, open_n - len(codex_only))
    else:
        open_n, open_species, multi = max(0, sig - done_n - len(codex_only)), [], []
    return {"key": "open" if open_n else "done", "signals": sig,
            "analysed": len(analysed) if multi else min(done_n, sig), "open": open_n,
            "missing": [g for g in missing if g not in CODEX_ONLY_GENERA],
            "codex_only": codex_only, "open_species": open_species, "multi": multi,
            "species": sorted({a.get("species") for a in analysed if a.get("species")})}


def _ring_class(v: Optional[str]) -> str:
    return (v or "").replace("eRingClass_", "")


def build_atlas(db: Database, view: str, kind: Optional[str],
                near: Optional[Sequence[float]], limit: int = 40,
                q: Optional[str] = None, max_ly: Optional[float] = None,
                archive: Any = None) -> Dict[str, Any]:
    """
    ATLAS: everything found of one kind, nearest system first.

    rings     ring hotspots (material, count, ring class); with one material
              picked, after them the rings where it came only beside another
              hotspot (secondary, from your prospecting and refining)
    signals   body signals, DSS genera, codex and pickup-marked sites
    materials materials picked up, per body
    finds     ground finds with latitude/longitude (codex, analysed species,
              settlements, screenshots)

    `q` filters on system, body and label; `max_ly` drops everything farther
    away (far from the bubble, finds 2000 ly back would swamp list and map;
    places without coordinates stay out too then). Every item carries id64 and, when
    the body is known, body_id - the browser opens PLANET with them - and
    `rel` (ly from you: x, z in the galactic plane, y up) for the small map.
    """
    view = view if view in ATLAS_VIEWS else "signals"
    if view == "systems":
        return _atlas_systems(db, kind, near, limit, q, max_ly)
    rows = {"rings": db.atlas_rings, "materials": db.atlas_materials,
            "finds": db.atlas_finds, "bio": db.atlas_bio}.get(view, db.atlas_signals)(kind)
    text = q.strip().lower() if q else None
    items = []
    extra = _atlas_secondary(db, kind, archive) if view == "rings" and kind else []
    for r in list(rows) + extra:
        it = r.pop("_item") if isinstance(r, dict) and "_item" in r else _atlas_item(view, kind, r)
        if it is None:
            continue
        if text and not any(text in str(v or "").lower()
                            for v in (it["system"], it["body"], it.get("label"), it.get("detail"))):
            continue
        if near and r["x"] is not None:
            dx, dy, dz = r["x"] - near[0], r["y"] - near[1], r["z"] - near[2]
            it["dist_ly"] = _r(math.sqrt(dx * dx + dy * dy + dz * dz), 1)
            it["rel"] = [_r(dx, 2), _r(dy, 2), _r(dz, 2)]
        if max_ly and near and (it["dist_ly"] is None or it["dist_ly"] > max_ly):
            continue
        items.append(it)
    # user 20.12.2026: a hotspot of the material always comes first, the rings
    # where it is only secondary after all of them
    items.sort(key=lambda x: (bool(x.get("secondary")), x["dist_ly"] if x["dist_ly"] is not None else 1e9,
                              -(x["count"] or 0)))
    totals = None
    if view == "bio":
        # M1: the sums over everything matching (not just the shown page)
        totals = {"bodies": len(items),
                  "bodies_open": sum(1 for it in items if it["open"]),
                  "signals": sum(it["signals"] for it in items),
                  "analysed": sum(it["analysed"] for it in items),
                  "open": sum(it["open"] for it in items)}
    out = items[:limit]
    _atlas_bodies(db, out)
    res = {"view": view, "kind": kind, "q": q or "", "max_ly": max_ly,
           "total": len(items), "items": out}
    if totals is not None:
        res["totals"] = totals
    if extra:
        res["secondary"] = sum(1 for it in items if it.get("secondary"))
    return res


_YIELDS: Dict[str, Any] = {"key": None, "rings": {}}


def _ring_yields(archive: Any) -> Dict[str, Dict[str, Any]]:
    """prospect.ring_yields over every commander's journals, once per archive change."""
    if archive is None:
        return {}
    from . import prospect
    from .fleet import ALL_COMMANDERS
    key = (id(archive), getattr(archive, "rev", None))
    if _YIELDS["key"] != key:
        _YIELDS["rings"] = prospect.ring_yields(archive.events(ALL_COMMANDERS))
        _YIELDS["key"] = key
    return _YIELDS["rings"]


def _atlas_secondary(db: Database, kind: str, archive: Any) -> List[Dict[str, Any]]:
    """
    User 20.12.2026: rings where the material came only beside another hotspot
    (LTD primary, tritium secondary) - your prospector found it in the rocks or
    your refinery made it, but the ring has no hotspot of it. The yield is far
    lower, so they are marked and come after every hotspot. Rings without a
    known hotspot stay out (the user: only where the ring is a mix).
    """
    from . import prospect
    yields = _ring_yields(archive)
    want = prospect._key(kind)
    if not yields or not want:
        return []
    rings: Dict[str, Dict[str, Any]] = {}
    for r in db.atlas_rings():
        g = rings.setdefault(r["body_name"], {"row": r, "keys": set(), "labels": []})
        g["keys"].add(prospect._key(r["material"]))
        g["labels"].append(r["label"] or r["material"])
    out = []
    for name, y in yields.items():
        m = (y.get("mats") or {}).get(want)
        g = rings.get(name)
        if not m or not g or want in g["keys"] or not (m["rocks"] or m["refined"]):
            continue
        r = g["row"]
        it = _atlas_item("rings", kind, r)
        n = y.get("rocks") or 0
        it.update(key=kind, label=m["name"], count=None, secondary=True, primary=sorted(g["labels"]),
                  rocks=m["rocks"], of_rocks=n, refined=m["refined"],
                  share=round(100.0 * m["rocks"] / n) if n else None,
                  avg=round(m["sum"] / m["rocks"], 1) if m["rocks"] else None)
        out.append({"_item": it, "x": r["x"], "y": r["y"], "z": r["z"]})
    return out


def _atlas_item(view: str, kind: Optional[str], r: Any) -> Optional[Dict[str, Any]]:
    """One ATLAS entry from a row of its view; None when the bio filter drops it."""
    keys = r.keys()
    sysname = r["sys_name"] or str(r["sys_id64"])
    body = r["body_name"] if "body_name" in keys else None
    it: Dict[str, Any] = {"system": sysname, "id64": r["sys_id64"], "body": body,
                          "count": r["count"], "dist_ly": None, "rel": None}
    if view == "materials":
        it.update(key=r["material"], label=r["label"], category=r["category"],
                  last=(r["last"] or "")[:10])
    elif view == "rings":
        it.update(key=r["material"], label=r["label"] or r["material"],
                  ring_class=_ring_class(r["ring_class"]))
        if r["body_id"] is not None:
            it["body_id"] = r["body_id"]
    elif view == "bio":
        it.update(_bio_item(r), label=None, count=None, body_id=r["body_id"])
        if kind in ("open", "done") and it["key"] != kind:
            return None
    elif view == "finds":
        it.update(key=r["kind"], label=r["label"], detail=r["detail"],
                  lat=_r(r["lat"], 4), lon=_r(r["lon"], 4), last=(r["last"] or "")[:10])
    else:
        it.update(key=r["kind"], label=sig_label(r["kind"], r["label"]))
        if r["body_id"] is not None and r["body_id"] >= 0:
            it["body_id"] = r["body_id"]
    return it


def _atlas_bodies(db: Database, out: List[Dict[str, Any]]) -> None:
    """Body names -> body_id, so a click can open the datasheet; short names."""
    need = [it for it in out if "body_id" not in it and it.get("body")]
    if need:
        ids = db.body_ids(it["id64"] for it in need)
        for it in need:
            bid = ids.get((it["id64"], it["body"]))
            if bid is not None:
                it["body_id"] = bid
    for it in out:
        sysn = it["system"] or ""
        b = it.get("body") or ""
        it["body_short"] = b[len(sysn):].strip() if sysn and b.startswith(sysn) else b


def build_atlas_kinds(db: Database, view: str) -> List[Dict[str, Any]]:
    """The second picker: what kinds exist in one atlas view, with counts."""
    out = []
    if view == "systems":
        rows = survey_rows(db)["systems"]
        n = {k: 0 for k in SYSTEM_STATES}
        for r in rows:
            n[r["state"]] += 1
            n["only_us"] += 1 if r["only_us"] else 0
        return [{"key": k, "label": k, "count": n[k]} for k in SYSTEM_STATES if n[k]]
    if view == "bio":
        n = {"open": 0, "done": 0}
        for r in db.atlas_bio():
            n[_bio_item(r)["key"]] += 1
        return [{"key": k, "label": k, "count": n[k]} for k in ("open", "done") if n[k]]
    for r in db.atlas_kinds(view):
        label = r["label"] or r["key"]
        if view == "signals":
            label = sig_label(r["key"], r["label"])
        elif view == "materials" and r["category"]:
            label = "%s · %s" % (r["category"], label)
        out.append({"key": r["key"], "label": label, "count": r["n"]})
    if view == "signals":       # the kinds "all" leaves out come last (stable sort keeps the counts' order)
        out.sort(key=lambda k: k["key"] in Database.SIGNALS_APART)
    return out


_PROSPECTS: Dict[str, Any] = {"key": None, "pros": {}}


def _ring_prospects(archive: Any) -> Dict[str, Dict[str, Any]]:
    """Prospecting per ring from the journals of EVERY commander (the
    knowledge is shared, only the exploration is per commander), computed
    once per archive change."""
    if archive is None:
        return {}
    from . import prospect
    from .fleet import ALL_COMMANDERS
    try:
        key = (id(archive), getattr(archive, "rev", None))
    except Exception:
        key = None
    if key is None or _PROSPECTS["key"] != key:
        _PROSPECTS["pros"] = prospect.ring_prospects(archive.events(ALL_COMMANDERS))
        _PROSPECTS["key"] = key
    return _PROSPECTS["pros"]


def _ring_mining(db: Database, rings: List[Dict[str, Any]], archive: Any) -> None:
    """
    Under each ring: what the rocks there held (your prospecting) and, for
    each of its hotspots, what the rocks of rings of this class with such a
    hotspot held - the materials to expect next to it.
    """
    from . import learn, prospect
    pros = _ring_prospects(archive)
    # L3: your mining runs (t/h) - every commander's, like the prospecting
    try:
        runs = learn.runs_of(archive)
    except Exception:
        runs = []
    if not pros and not runs:
        return
    ring_hs: Dict[str, Any] = {}
    try:
        for h in db.query("SELECT body_name, material, ring_class FROM hotspots"):
            cls, keys = ring_hs.get(h["body_name"], (prospect.ring_class(h["ring_class"]), []))
            keys.append(prospect._key(h["material"]))
            ring_hs[h["body_name"]] = (cls, keys)
    except Exception:
        return
    pool = prospect.expectations(pros, ring_hs) if pros else {}
    rates = learn.ring_rates(runs, learn.ring_classes(db)) if runs else {}
    for g in rings:
        name = g.get("name") or ""
        g["prospect"] = prospect.summary(pros.get(name))
        cls = prospect.ring_class(g.get("cls")) or ring_hs.get(name, ("", []))[0]
        # L3: your tonnes per hour in this very ring, per material
        own = [dict(a, mat=m) for (rn, m), a in (rates.get("ring") or {}).items() if rn == name]
        g["rates"] = sorted(own, key=lambda a: -(a["t_h"] or 0))
        exp = []
        for h in g.get("hotspots") or []:
            k = prospect._key(h.get("key") or h["material"])
            e = prospect.expected_for(pool, cls, k, skip_ring=name) if pool else None
            rate = learn.expected_rate(rates, name, cls, k) if rates else None
            if e or rate:
                item = dict(e or {}, hotspot=h["material"])
                if rate:
                    item["rate"] = rate
                exp.append(item)
        g["expected"] = exp


def _ring_spots(db: Database, rings: List[Dict[str, Any]], archive: Any) -> None:
    """SP1 (5.1.0, user 25.11.): under each ring, per hotspot material and per
    material mined there - the chance of a good field before mining (MP4) and
    your record there (MP3), from every commander's journals as the overlay."""
    if archive is None:
        return
    from . import fieldodds, mining
    mf = fieldodds.mf()
    if mf is None:
        return
    evs = mining._shared_events(archive)
    m, rf, _smp = fieldodds.model(evs, db)
    rated = fieldodds.rated(evs, db)
    for g in rings:
        name = g.get("name") or ""
        mats = {mf.mat_key(h.get("key") or h.get("material")): h.get("material") for h in g.get("hotspots") or []}
        for f in rated:
            if f["ring"] == name:
                mats.setdefault(f["mat"], f["mat_name"])
        g["spots"] = [{"mat": k, "name": label, "odds": mf.odds_for(m, rf, name, k),
                       "field": mf.field_of(rated, name, k)} for k, label in mats.items() if k]


def _self_ring_spots(db: Database, out: Dict[str, Any], archive: Any) -> Optional[List[Dict[str, Any]]]:
    """SP1: a ring opened itself (the body you are at while mining) - its
    own spots, as under its planet's RINGS."""
    name = out.get("name") or ""
    if out.get("rings") or not name.endswith(("Ring", "Belt")):
        return None
    me = [{"name": name, "hotspots": [{"material": h["label"] or h["material"], "key": h["material"]}
                                      for h in db.hotspots_of(out["id64"], out["body_id"])]}]
    _ring_spots(db, me, archive)
    return me[0].get("spots") or None


def _ground_mining(db: Database, body_name: str, planet_class: Optional[str]) -> Optional[Dict[str, Any]]:
    """
    Ground mining (Rhino rigs) on this body - tonnes per material and the
    rigs collected - and what rigs on other bodies of this planet class
    yielded: what to expect here. From the plugin's "refined" marks (one
    per tonne, written where the rig was collected).
    """
    if not db.has_table("surface_marks"):
        return None
    rows = db.query("SELECT m.body_name, m.label, m.ts, m.lat, m.lon, b.planet_class "
                    "FROM surface_marks m LEFT JOIN bodies b ON b.name = m.body_name "
                    "WHERE m.kind = 'refined'")
    if not rows:
        return None
    here: Dict[str, int] = {}
    pool: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        typ = (r["label"] or "?").split("#")[0]
        if r["body_name"] == body_name:
            here[typ] = here.get(typ, 0) + 1
        elif planet_class and r["planet_class"] == planet_class:
            p = pool.setdefault(typ, {"t": 0, "bodies": set()})
            p["t"] += 1
            p["bodies"].add(r["body_name"])
    out: Dict[str, Any] = {}
    if here:
        rigs = 0
        try:
            nav = plugin().surfacenav
            marks = [dict(m) for m in db.query("SELECT * FROM surface_marks WHERE body_name = ?",
                                               (body_name,))]
            rigs = len(nav.body_state(marks)["rigs"]) if nav else 0
        except Exception:
            rigs = 0
        out["here"] = {"rigs": rigs, "tonnes": sum(here.values()),
                       "mats": [{"name": k, "t": v} for k, v in sorted(here.items(), key=lambda kv: -kv[1])]}
    try:
        # L3: rigs on bodies of this class - tonnes per rig, rigs per hour
        from . import learn
        rr = learn.rig_rates_db(db).get(planet_class or "?") if planet_class else None
        if rr:
            out["rate"] = dict(rr, cls=planet_class)
    except Exception:
        pass
    if pool:
        out["expected"] = {"cls": planet_class, "bodies": len(set().union(*(p["bodies"] for p in pool.values()))),
                           "mats": [{"name": k, "t": p["t"], "bodies": len(p["bodies"])}
                                    for k, p in sorted(pool.items(), key=lambda kv: -kv[1]["t"])]}
    return out or None


def _bio_seen(db: Database, p: Any, id64: int, body_id: int, r: Any,
              species: List[Dict[str, Any]]) -> Dict[str, Any]:
    """PLANET INFO: codex species of the body, the open ones, multi genera."""
    seen = (db.codex_species(id64, body_id).get(body_id, []) if hasattr(db, "codex_species") else [])
    if p.biosig is None:
        return {"seen": seen, "open_species": [], "multi": []}
    genera = [g.strip() for g in (r["genuses"] or "").split(",") if g.strip()]
    res = p.biosig.open_bio(int(r["sig_bio"] or 0), genera, species, seen)
    return {"seen": seen, "open_species": res["open_species"], "multi": res["multi"]}


def build_body(db: Database, id64: int, body_id: int, archive: Any = None,
               fid: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """PLANET INFO. fid: the commander playing - scanned, mapped and species
    analysed are their own (C1), and what they lost in a crash is named until
    they have redone it; the body's data itself is shared knowledge."""
    r = db.body(id64, body_id)
    if r is None:
        return None
    if fid:
        own = next((x for x in db.bodies_for(id64, fid) if x["body_id"] == body_id), None)
        if own is not None:
            r = own
    p = plugin()
    srow = db.system_by_id64(id64)
    sysname = srow["name"] if srow is not None else ""
    comp = _json(r["atmo_comp"], {}) or {}
    mats = _json(r["materials"], {}) or {}
    solid = _json(r["composition"], {}) or {}
    species = _json(r["bio_species"], []) or []
    # ring hotspots: the journal gives each ring its own BodyID, so they are
    # found by the ring names of this body (or by body_id when it is a ring
    # itself) - by the planet's body_id there are none (F4)
    hotspots, hs_by_ring = _body_hotspots(db, id64, body_id, r)
    out: Dict[str, Any] = {
        "id64": id64, "body_id": body_id, "system": sysname,
        "name": r["name"], "short": p.sysroute.shorten(r["name"] or "", sysname),
        # SC1 (5.1.0): where the sheet's data comes from and how old it is
        "provenance": {"scan_ts": r["scan_ts"], "updated": r["updated"],
                       "system_sources": Database.known_sources(srow) if srow is not None else [],
                       "system_updated": srow["updated"] if srow is not None else None},
        "kind": r["kind"], "cls": body_class(r), "colour": colour_key(r),
        "terraform": r["terraform"] or "", "landable": bool(r["landable"]),
        "arrival_ls": _r(r["arrival_ls"], 1),
        "radius_km": _r((r["radius"] or 0) / 1000.0, 1) if r["radius"] else None,
        "mass_em": _r(r["mass_em"], 4),
        "gravity_g": _r(r["gravity"] / G0, 3) if r["gravity"] is not None else None,
        "temp_k": _r(r["temp_k"], 0),
        "pressure_atm": _r(r["pressure"] / ATM, 4) if r["pressure"] is not None else None,
        "pressure_pa": _r(r["pressure"], 0),
        "atmosphere": r["atmosphere"] or "",
        "atmo_type": r["atmo_type"] or "",
        "atmo_comp": sorted(([k, _r(v, 2)] for k, v in comp.items()),
                            key=lambda kv: -(kv[1] or 0)),
        "volcanism": r["volcanism"] or "",
        "composition": sorted(([k, _r(100.0 * v, 1)] for k, v in solid.items()),
                              key=lambda kv: -(kv[1] or 0)),
        "materials": sorted(([k, _r(v, 2)] for k, v in mats.items()),
                            key=lambda kv: -(kv[1] or 0)),
        "rotation_d": _r(r["rotation"] / 86400.0, 3) if r["rotation"] else None,
        "tidal_lock": bool(r["tidal_lock"]),
        "axial_tilt_deg": _r(math.degrees(r["axial_tilt"]), 2) if r["axial_tilt"] is not None else None,
        "orbit": {
            "sma_ls": _r((r["sma"] or 0) * LS_PER_M, 2) if r["sma"] else None,
            "ecc": _r(r["ecc"], 4), "inc_deg": _r(r["inc"], 2),
            "period_d": _r(r["period"] / 86400.0, 2) if r["period"] else None,
            "peri_deg": _r(r["peri"], 1), "node_deg": _r(r["node"], 1),
        },
        "was_discovered": (None if r["was_discovered"] is None else bool(r["was_discovered"])),
        "reserve": (r["reserve"] or "").replace("Resources", "").strip() or None,
        "rings": _rings(r, hs_by_ring),
        "flags": {
            "first": r["was_discovered"] == 0,
            "first_map": r["was_mapped"] == 0 and r["kind"] == "Planet",
            "mapped": bool(r["mapped"]), "scanned": bool(r["scanned"]),
            "footfall": r["was_footfalled"] == 0 and bool(r["landable"]),
        },
        "bio": {
            "signals": int(r["sig_bio"] or 0), "geo": int(r["sig_geo"] or 0),
            "analysed": int(r["organics"] or 0),
            "genera": [g.strip() for g in (r["genuses"] or "").split(",") if g.strip()],
            "species": [{"species": s.get("species"), "variant": s.get("variant"),
                         "genus": s.get("genus"), "date": (s.get("ts") or "")[:10]} for s in species],
            "prediction": [],
            # 4.11.1: what the codex saw here, what of it is not sampled, and
            # the genera that report one signal for several species
            **_bio_seen(db, p, id64, body_id, r, species),
        },
        "hotspots": hotspots,
        # lost with the ship, not redone yet: "scan", "map", "bio:<species>"
        "lost": ({"what": _json(r["lost_what"], []), "ts": (r["lost_ts"] or "")[:10]}
                 if "lost_what" in r.keys() and r["lost_what"] else None),
        "signals": body_signals(db.signals_of(id64, body_id)),
        "materials_found": [{"label": m["label"], "category": m["category"],
                             "count": m["count"], "last": (m["last"] or "")[:10]}
                            for m in db.materials_at(id64, r["name"])],
    }
    if r["kind"] == "Star":
        out["star"] = _body_star(r)
    _body_parent(out, db, p, id64, body_id, r, sysname)
    _body_visits(out, db, id64, r)
    if archive is not None:
        _body_journal(out, archive, id64, body_id)
    _body_outlook(out, db, p, r, srow)
    from . import science
    try:
        _ring_mining(db, out["rings"], archive)    # rocks per ring, what to expect at a hotspot
    except Exception:
        pass
    try:
        _ring_spots(db, out["rings"], archive)     # SP1: chance of a good field, your record there
        out["ring_spots"] = _self_ring_spots(db, out, archive)
    except Exception:
        pass
    try:
        out["ground"] = _ground_mining(db, r["name"] or "", r["planet_class"])
    except Exception:
        out["ground"] = None
    out["report"] = science.body_report(out)
    out["report_level"] = science.worst(out["report"])
    return out


def _body_star(r: Any) -> Dict[str, Any]:
    """A star's own data for PLANET INFO."""
    return {
        "type": r["star_type"], "subclass": r["subclass"],
        "luminosity": r["luminosity"], "mass_sol": _r(r["stellar_mass"], 4),
        "abs_mag": _r(r["abs_mag"], 3), "age_my": r["age_my"],
        "scoopable": is_scoopable(r["star_type"]),
    }


def _body_parent(out: Dict[str, Any], db: Database, p: Any, id64: int, body_id: int, r: Any,
                 sysname: str) -> None:
    """What it orbits (a barycentre stands for a pair of bodies)."""
    if r["parent_id"] is not None:
        par = db.body(id64, r["parent_id"])
        if par is not None and par["name"]:
            out["parent"] = p.sysroute.shorten(par["name"], sysname)
        elif par is not None:
            # a barycentre: name the partner(s) sharing it
            mates = [p.sysroute.shorten(x["name"] or "", sysname) for x in db.bodies_of(id64)
                     if x["parent_id"] == r["parent_id"] and x["body_id"] != body_id and x["name"]]
            out["parent"] = "barycentre" + (" + " + ", ".join(mates[:3]) if mates else "")


def _body_visits(out: Dict[str, Any], db: Database, id64: int, r: Any) -> None:
    """Your own visits to the surface."""
    if r["name"]:
        marks = db.surface_marks(id64, r["name"])
        landings = [m for m in marks if m["kind"] == "touchdown"]
        if landings or marks:
            out["visits"] = {"landings": len(landings), "marks": len(marks),
                             "last": (max(m["ts"] for m in marks) or "")[:10] if marks else None}


def _body_journal(out: Dict[str, Any], archive: Any, id64: int, body_id: int) -> None:
    """From the journals: the DSS of the body, what its species paid."""
    try:
        out["dss"] = archive.dss(id64, body_id)
        values = archive.organic_values()
        for s in out["bio"]["species"]:
            v = values.get(s.get("species") or "")
            if v:
                s["value"], s["bonus"] = v["value"], v["bonus"]
    except Exception:  # pragma: no cover - journals are best effort
        pass


def _body_outlook(out: Dict[str, Any], db: Database, p: Any, r: Any, srow: Any) -> None:
    """What may live here. Signals reported: which genera (the forecast). None
    known yet: how often such a planet carries life (B-24). Mapped, or scanned
    in a system whose FSS is complete, without a signal: nothing (5.6.0, user
    24.12.2026 - an airless ice world at 20 K was given Brain Trees 50 %)."""
    if (r["sig_bio"] or 0) > 0:
        _body_prediction(out, db, p, r)
        return
    looked = r["mapped"] or (r["scanned"] and srow is not None and srow["fss_complete"])
    if r["landable"] and not looked:
        out["bio"]["chance"] = _bio_chance(db, r)


def _body_prediction(out: Dict[str, Any], db: Database, p: Any, r: Any) -> None:
    """The genus forecast learnt from your own samples."""
    try:
        model = p.biopredict.BioModel.learn(db.bio_training_rows())
        out["bio"]["prediction"] = [
            {"genus": g, "score": round(s, 2), "finds": n}
            for g, s, n in model.predict(r, limit=6)]
        out["bio"]["model"] = model.summary()
    except Exception as exc:  # pragma: no cover - model is best effort
        out["bio"]["model"] = "forecast not available: %s" % exc


def _body_hotspots(db: Database, id64: int, body_id: int, r: Any) -> Tuple[List[Dict[str, Any]], Any]:
    """The ring hotspots of a body, and the same by ring for its rings."""
    ring_names = {g.get("name") for g in (_json(r["rings_json"], []) or []) if g.get("name")}
    hotspots = [{"material": h["label"] or h["material"], "count": h["count"],
                 "ring": h["body_name"], "key": h["material"]} for h in db.hotspots_of(id64)
                if h["body_name"] in ring_names or h["body_id"] == body_id]
    hs_by_ring: Dict[str, List[Dict[str, Any]]] = {}
    for h in hotspots:
        # the label for the view ("Void Opal"), the game's material ("Opal")
        # to match the prospector reports and mining runs
        hs_by_ring.setdefault(h["ring"] or "", []).append(
            {"material": h["material"], "count": h["count"], "key": h.pop("key")})
    return hotspots, hs_by_ring


# ---------------------------------------------------------------------------
# SURFACE: track, marks, exobiology colony circles
# ---------------------------------------------------------------------------


def _iso_epoch(ts: Optional[str]) -> Optional[float]:
    try:
        return calendar.timegm(time.strptime(ts, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return None


def _local_xy(lat: float, lon: float, lat0: float, lon0: float, radius: float):
    """Equirectangular projection around (lat0, lon0) in metres - fine for the
    few kilometres around a landing site."""
    dlon = (lon - lon0 + 540.0) % 360.0 - 180.0
    x = radius * math.cos(math.radians(lat0)) * math.radians(dlon)
    y = radius * math.radians(lat - lat0)
    return x, y


# Status.json Flags2 (on foot)
F2_ON_FOOT, F2_LOW_O2, F2_LOW_HEALTH, F2_COLD, F2_HOT, F2_VERY_COLD, F2_VERY_HOT, F2_BREATHABLE = (
    0, 6, 7, 8, 9, 10, 11, 16)


def life_support(st: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """B5: suit oxygen, health and temperature while on foot - None otherwise."""
    f2 = int(st.get("flags2") or 0)
    if not f2 & (1 << F2_ON_FOOT):
        return None
    bit = lambda n: bool(f2 & (1 << n))      # noqa: E731
    return {"oxygen": st.get("oxygen"), "health": st.get("health"), "temp_k": st.get("temp_k"),
            "gravity": st.get("gravity"), "breathable": bit(F2_BREATHABLE),
            "low_oxygen": bit(F2_LOW_O2), "low_health": bit(F2_LOW_HEALTH),
            "cold": bit(F2_COLD), "hot": bit(F2_HOT), "very_cold": bit(F2_VERY_COLD), "very_hot": bit(F2_VERY_HOT)}


def build_surface(db: Database, live: Optional[Dict[str, Any]],
                  id64: Optional[int] = None, body: Optional[str] = None,
                  archive: Any = None, fid: Optional[str] = None) -> Dict[str, Any]:
    """The SURFACE view of a body: track, marks, samples; on foot with the life
    support. fid: the commander playing, whose missions the globe marks."""
    out = _build_surface(db, live, id64, body)
    _surface_globe(db, live, out, fid)
    _surface_bio_all(db, archive, out)
    life = life_support((live or {}).get("status") or {})
    if life:
        out = dict(out, life=life, suit=(live or {}).get("suit"))
    from .mining import rhino_hold
    rh = rhino_hold(live, evs=archive.events() if archive is not None else None)
    if rh:
        out = dict(out, rhino=rh)
    return out


def _surface_globe(db: Database, live: Optional[Dict[str, Any]], out: Dict[str, Any],
                   fid: Optional[str] = None) -> None:
    """5.6 PLANET 3D: what the globe adds (planet3d.globe) - the body, its
    size among your landable bodies, the own position with its altitude's
    reference - and the mission state of the settlements on it."""
    if not out.get("radius_m") or not out.get("id64") or not out.get("body"):
        return
    from . import planet3d
    brow = db.body_by_name(out["id64"], out["body"])
    g = planet3d.globe(db, out["id64"], brow, out["radius_m"], (live or {}).get("status") or {},
                       bool(out.get("here")))
    if g is None:
        return
    out["globe"] = g
    names = sorted({m["label"] for m in out.get("marks") or [] if m.get("kind") == "settlement" and m.get("label")})
    states = planet3d.missions_at(db, names, out.get("system"), fid)
    for m in out.get("marks") or []:
        if m.get("kind") == "settlement" and m.get("label") in states:
            m["mission"] = states[m["label"]]


def _surface_bio_all(db: Database, archive: Any, out: Dict[str, Any]) -> None:
    """
    5.1.0 (bio display, variant 1): every collectable bio of the body, one
    row each - finished, begun, not started (biosig.species_rows, the same
    logic as the overlay) - with its value: what your own sales paid for the
    species, or "~" the mean of your sales of its genus.
    """
    p = plugin()
    if p.biosig is None or not out.get("body") or not out.get("id64"):
        return
    brow = db.body_by_name(out["id64"], out["body"])
    if brow is None:
        return
    keys = set(brow.keys())

    def col(k: str) -> Any:                          # an older plugin database lacks columns
        return brow[k] if k in keys else None

    analysed = [a for a in _json(col("bio_species"), []) if isinstance(a, dict)]
    analysed += [{"species": b["species"], "genus": b["genus"]} for b in out.get("bio") or [] if b.get("done")]
    progress = [{"species": b["species"], "genus": b["genus"],
                 "samples": b["samples"] if b.get("samples") is not None else len(b.get("points") or [])}
                for b in out.get("bio") or [] if not b.get("done")]
    genera = [g.strip() for g in (col("genuses") or "").split(",") if g.strip()]
    try:
        seen = db.codex_species(out["id64"], brow["body_id"]).get(brow["body_id"], [])
    except Exception:                                # no signals table yet
        seen = []
    rows = p.biosig.species_rows(analysed, progress, genera, seen)
    try:
        values = archive.organic_values() if archive is not None else {}
    except Exception:  # pragma: no cover - journals are best effort
        values = {}
    by_genus: Dict[str, List[int]] = {}
    for name, v in values.items():
        if v.get("value"):
            by_genus.setdefault(p.biosig.genus_of(name) or "", []).append(int(v["value"]))
    for r in rows:
        v = values.get(r["species"] or "")
        if v and v.get("value"):
            r["value"] = int(v["value"])
        elif by_genus.get(r["genus"] or ""):
            vals = by_genus[r["genus"]]
            r["value"], r["est"] = int(round(sum(vals) / len(vals))), True
    out["bio_all"] = {"signals": int(col("sig_bio") or 0), "rows": rows}


def backpack(journal_dir: Optional[str]) -> Optional[Dict[str, Any]]:
    """M5: what you carry on foot (Backpack.json): consumables by name,
    goods / components / data as counts."""
    if not journal_dir:
        return None
    import json as _j
    import os as _os
    try:
        with open(_os.path.join(journal_dir, "Backpack.json"), encoding="utf-8") as fh:
            bp = _j.load(fh)
    except (OSError, ValueError):
        return None
    count = lambda k: sum(int(i.get("Count") or 0) for i in bp.get(k) or [])   # noqa: E731
    return {"consumables": [{"name": i.get("Name_Localised") or i.get("Name"), "count": int(i.get("Count") or 0)}
                            for i in bp.get("Consumables") or []],
            "items": count("Items"), "components": count("Components"), "data": count("Data"),
            "ts": bp.get("timestamp")}


def _build_surface(db: Database, live: Optional[Dict[str, Any]],
                   id64: Optional[int] = None, body: Optional[str] = None) -> Dict[str, Any]:
    """SURFACE without life support: the body (given, where you are, or the
    last one with marks), track, marks, rigs, vehicles, biology, framing."""
    live = live or {}
    st = live.get("status") or {}
    here = bool(st.get("body_name") and st.get("lat") is not None)
    if not body:
        id64, body = _surface_which(db, live, st, here, id64, body)
    out: Dict[str, Any] = {"body": body, "id64": id64, "here": False, "track": [],
                           "marks": [], "bio": [], "me": None, "active": None}
    if not body or not id64:
        return out
    p = plugin()
    srow = db.system_by_id64(id64)
    sysname = srow["name"] if srow is not None else ""
    out["system"] = sysname
    out["short"] = p.sysroute.shorten(body, sysname) if sysname else body
    brow = db.body_by_name(id64, body)
    radius = (float(st["radius"]) if here and st.get("body_name") == body and st.get("radius")
              else (float(brow["radius"]) if brow is not None and brow["radius"] else None))
    track = db.surface_track(id64, body)
    marks = db.surface_marks(id64, body)
    out["radius_m"] = _r(radius, 0)
    if brow is not None:
        out["gravity_g"] = _r(brow["gravity"] / G0, 3) if brow["gravity"] is not None else None
        out["body_id"] = brow["body_id"]
    is_here = here and st.get("body_name") == body
    out["here"] = is_here
    # centre: where you are, else the last positioned mark, else the track
    if is_here:
        lat0, lon0 = float(st["lat"]), float(st["lon"])
    else:
        pos = [m for m in marks if m["lat"] is not None] or list(track)
        if not pos or not radius:
            out["marks"] = [{"kind": m["kind"],
                             "label": m["label"], "ts": m["ts"], "x": None, "y": None}
                            for m in marks if m["kind"] != "refined"]
            return out
        lat0, lon0 = float(pos[-1]["lat"]), float(pos[-1]["lon"])
    if not radius:
        return out
    out["center"] = {"lat": lat0, "lon": lon0}

    def xy(la: float, lo: float) -> Tuple[float, float]:
        return _local_xy(la, lo, lat0, lon0, radius)

    _surface_track(out, track, xy)
    me_xy = (0.0, 0.0) if is_here else None
    _surface_marks(out, marks, xy, me_xy)
    _surface_pads(p, out, marks, xy, me_xy)
    # where the SRV / the ship stand - the points to get back to
    nav = p.surfacenav.body_state([dict(m) for m in marks], radius) if p.surfacenav else None
    _surface_rigs(out, nav, xy, me_xy)
    out["marks"].sort(key=lambda m: m.get("ts") or "")
    _surface_vehicles(out, nav, xy, me_xy)
    _surface_bio(out, nav, getattr(p.biopredict, "COLONY_RANGE_M", {}), xy, me_xy)
    _surface_focus(out, track, marks, xy, is_here)
    if is_here:
        out["me"] = {"x": 0.0, "y": 0.0, "heading": st.get("heading"), "alt": st.get("alt"),
                     "mode": ("foot" if (st.get("flags2") or 0) & 1 else
                              "srv" if (st.get("flags") or 0) & (1 << 26) else "ship")}
        if out["me"]["mode"] == "srv":
            out["me"]["vehicle"] = live.get("vehicle")      # "SRV Rhino", "Nomad" (M2)
        out["approach"] = _surface_approach(p, st, marks, radius, xy, live, db, brow)
    return out


AUTODOCK_MUSIC = "DockingComputer"   # the game's music while the docking computer flies (live.py A1)


def _surface_approach(p: Any, st: Dict[str, Any], marks: Any, radius: float, xy: Any,
                      live: Optional[Dict[str, Any]] = None, db: Any = None,
                      brow: Any = None) -> Optional[Dict[str, Any]]:
    """17.12.2026: the glide path to the targeted settlement on this body
    (plugin approach.py), with the settlement's place on the local map;
    None without a target whose place is known, or when down. 18.12.: with
    the ground speed and sink rate of the last fixes, the glide's leg (the
    live state's approach_fixes / approach_leg) and the learnt glide end
    (the database's meta, written by the plugin); the course's start on the
    map (course_x/course_y) for the corridor; with the sink rate to plan
    with after the glide (the plugin's learnt one for this ship type and the
    body's gravity band - meta approach_sinks - and the body's gravity: the
    scan's, else from its size) for the speed target. 19.12.: `autodock`
    while the docking computer flies (its music) - the pages then give no orders."""
    ap = getattr(p, "approach", None)
    dest = st.get("destination") or {}
    if ap is None or not dest.get("name"):
        return None
    target = ap.find_target([dict(m) for m in marks], dest["name"])
    if target is None:
        return None
    flags, flags2 = int(st.get("flags") or 0), int(st.get("flags2") or 0)
    pos = {"lat": st.get("lat"), "lon": st.get("lon"), "alt": st.get("alt"), "heading": st.get("heading"),
           "body": st.get("body_name"), "landed": bool(flags & 2), "docked": bool(flags & 1),
           "mode": "foot" if flags2 & 1 else "srv" if flags & (1 << 26) else "ship"}
    now = time.time()
    res = ap.solve(pos, target, radius, _approach_speed(ap, live, radius, now), (live or {}).get("approach_leg"),
                   _glide_end(ap, db), now, _sink_plan(ap, db, live, brow, radius))
    if res is None:
        return None
    x, y = xy(target["lat"], target["lon"])
    out = {k: (_r(v, 1) if isinstance(v, float) and k not in ("lat", "lon") else v) for k, v in res.items()}
    out.update(x=_r(x, 1), y=_r(y, 1), target_lat=target["lat"], target_lon=target["lon"])   # 5.6: the globe's line
    if res.get("course"):
        cx, cy = xy(res["course"]["lat"], res["course"]["lon"])
        out.update(course_x=_r(cx, 1), course_y=_r(cy, 1))
    for k in ("gs_dots", "loc_deg"):
        if out.get(k) is not None:
            out[k] = _r(res[k], 2)
    if (live or {}).get("music") == AUTODOCK_MUSIC:
        out["autodock"] = True                     # 19.12.: the docking computer flies - no orders
    return out


def _approach_speed(ap: Any, live: Optional[Dict[str, Any]], radius: float, now: float) -> Optional[Dict[str, float]]:
    """Ground speed and sink rate of the last Status.json fixes (approach.Track, fed again each time)."""
    tr = ap.Track()
    for fx in (live or {}).get("approach_fixes") or []:
        tr.feed(fx, radius, fx.get("t") or 0.0)
    return tr.speed(now)


def _sink_plan(ap: Any, db: Any, live: Optional[Dict[str, Any]], brow: Any, radius: float) -> Dict[str, Any]:
    """The sink rate to plan with after the glide (plugin approach.sink_plan): the
    learnt book (meta approach_sinks), the ship type, the body's gravity."""
    try:
        row = db.one("SELECT v FROM meta WHERE k=?", (ap.SINK_KEY,)) if db is not None else None
        book = json.loads(row["v"]) if row and row["v"] else {}
    except (ValueError, TypeError, AttributeError, sqlite3.Error):
        book = {}
    keys = brow.keys() if brow is not None else ()
    g = ap.body_gravity_g(brow["gravity"] if "gravity" in keys else None, radius,
                          brow["mass_em"] if "mass_em" in keys else None)
    return ap.sink_plan(book, ((live or {}).get("ship") or {}).get("type"), g)


def _glide_end(ap: Any, db: Any) -> float:
    """The glide end the plugin learnt (meta approach_glide_ends, a JSON list), else its default."""
    try:
        row = db.one("SELECT v FROM meta WHERE k=?", (ap.GLIDE_END_KEY,)) if db is not None else None
        return ap.glide_end_alt(json.loads(row["v"]) if row and row["v"] else [])
    except (ValueError, TypeError, AttributeError, sqlite3.Error):
        return ap.GLIDE_END_ALT_M


def _surface_which(db: Database, live: Dict[str, Any], st: Dict[str, Any], here: bool,
                   id64: Optional[int], body: Optional[str]) -> Tuple[Optional[int], Optional[str]]:
    """No body asked for: the one you are on, else the last one with marks."""
    if here:
        body = st.get("body_name")
        id64 = id64 or (live.get("system") or {}).get("id64")
    else:
        last = db.surface_last_body()
        if last is not None:
            id64, body = last["sys_id64"], last["body_name"]
    return id64, body


def _dist_bearing(item: Dict[str, Any], x: float, y: float) -> None:
    """Distance (m) and bearing (degrees) from where you are, at the centre."""
    item["dist_m"] = round(math.hypot(x, y), 0)
    item["bearing"] = round((math.degrees(math.atan2(x, y)) + 360.0) % 360.0, 0)


def _surface_track(out: Dict[str, Any], track: Any, xy: Any) -> None:
    """The track as segments of one mode; thinned to at most ~4000 points."""
    step = max(1, len(track) // 4000)
    seg: Optional[Dict[str, Any]] = None
    for i, r in enumerate(track):
        if i % step and i != len(track) - 1:
            continue
        x, y = xy(r["lat"], r["lon"])
        if seg is None or seg["mode"] != r["mode"]:
            seg = {"mode": r["mode"] or "ship", "pts": []}
            out["track"].append(seg)
        seg["pts"].append([round(x, 1), round(y, 1)])


def _surface_marks(out: Dict[str, Any], marks: Any, xy: Any, me_xy: Any) -> None:
    """The marks on the map (refined tonnes are shown as rigs)."""
    for m in marks:
        if m["kind"] in ("refined", "pad"):
            continue                 # one per tonne - shown as rigs below; pads one per pad (_surface_pads)
        item = {"kind": m["kind"],
                "label": m["label"], "detail": m["detail"], "ts": m["ts"], "x": None, "y": None}
        if m["lat"] is not None:
            x, y = xy(m["lat"], m["lon"])
            item["x"], item["y"] = round(x, 1), round(y, 1)
            item["lat"], item["lon"] = m["lat"], m["lon"]     # 5.6: the globe places it
            if me_xy is not None:
                _dist_bearing(item, x, y)
        out["marks"].append(item)


def _surface_pads(p: Any, out: Dict[str, Any], marks: Any, xy: Any, me_xy: Any) -> None:
    """18.12.2026: the landing pads learnt from own dockings at ground
    stations (plugin approach.pads) - one per pad, the mean of its dockings."""
    ap = getattr(p, "approach", None)
    if ap is None or not hasattr(ap, "pads"):
        return
    for pad in ap.pads([dict(m) for m in marks]):
        x, y = xy(pad["lat"], pad["lon"])
        item = {"kind": "pad", "label": pad["label"], "detail": pad["station"], "n": pad["n"], "ts": pad["ts"],
                "x": round(x, 1), "y": round(y, 1), "lat": pad["lat"], "lon": pad["lon"]}
        if me_xy is not None:
            _dist_bearing(item, x, y)
        out["marks"].append(item)


def _surface_rigs(out: Dict[str, Any], nav: Any, xy: Any, me_xy: Any) -> None:
    """Rhino rigs, where they were collected - numbered per launch, in time order."""
    for r in (nav or {}).get("rigs") or []:
        x, y = xy(r["lat"], r["lon"])
        item = {"kind": "rig", "label": "Rig %d · %d t %s" % (r["n"], r["tonnes"], r["type"]),
                "detail": r["type"], "n": r["n"], "tonnes": r["tonnes"], "ts": r["ts"],
                "x": round(x, 1), "y": round(y, 1), "lat": r["lat"], "lon": r["lon"]}
        if me_xy is not None:
            _dist_bearing(item, x, y)
        out["marks"].append(item)


def _surface_vehicles(out: Dict[str, Any], nav: Any, xy: Any, me_xy: Any) -> None:
    """Where the SRV is parked and the ship stands - or that the ship has
    flown off and must be recalled (4.12: ship_away)."""
    away = nav.get("ship_away") if nav else None
    if away:
        out["ship_away"] = {"ts": away["ts"], "why": away["why"]}
    for key in ("parked", "ship"):
        v = nav[key] if nav else None
        if v is None:
            continue
        x, y = xy(v["lat"], v["lon"])
        item = {"x": round(x, 1), "y": round(y, 1), "ts": v["ts"], "lat": v["lat"], "lon": v["lon"],
                "label": (v["detail"] or "SRV") if key == "parked" else "ship"}
        if key == "ship" and isinstance(v, dict) and v.get("hover"):
            item["hover"] = True     # dropped the Rhino in a hover: it waits there
        if me_xy is not None:
            _dist_bearing(item, x, y)
        out[key] = item


def _surface_bio(out: Dict[str, Any], nav: Any, ranges: Dict[str, Any], xy: Any, me_xy: Any) -> None:
    """Exobiology: samples per species with the colony range of the genus;
    surfacenav restarts a species' count on a new Log like the game does."""
    groups: Dict[str, Dict[str, Any]] = {}
    if nav is not None:
        for s in nav["species"]:
            pts = [[round(v, 1) for v in xy(la, lo)]
                   for la, lo in s["points"]]
            groups[s["species"]] = {"species": s["species"], "genus": s["genus"],
                                    "range_m": ranges.get(s["genus"] or ""), "points": pts,
                                    "done": s["analysed"], "samples": s["samples"]}
    for m in out["marks"]:
        if nav is not None or not m["kind"].startswith("bio_") or m["x"] is None:
            continue
        g = groups.setdefault(m["label"], {"species": m["label"], "genus": m["detail"],
                                           "range_m": ranges.get(m["detail"] or ""),
                                           "points": [], "done": False})
        if m["kind"] == "bio_analyse":
            g["done"] = True
        else:
            g["points"].append([m["x"], m["y"]])
    for g in groups.values():
        if me_xy is not None and g["points"] and not g["done"]:
            g["nearest_m"] = round(min(math.hypot(px, py) for px, py in g["points"]), 0)
            g["ok"] = g["range_m"] is not None and g["nearest_m"] >= g["range_m"]
    # E10: the species being worked on = the unfinished one with the newest
    # log/sample mark; the map draws it bright and dims the others
    newest: Dict[str, str] = {}
    for m in out["marks"]:
        if m["kind"] in ("bio_log", "bio_sample") and m["label"] and m["ts"]:
            newest[m["label"]] = max(newest.get(m["label"], ""), str(m["ts"]))
    open_ = [g for g in groups.values() if not g["done"] and g["species"] in newest]
    active = max(open_, key=lambda g: newest[g["species"]]) if open_ else None
    for g in groups.values():
        g["active"] = g is active
    out["active"] = ({"species": active["species"], "genus": active["genus"]}
                     if active is not None else None)
    out["bio"] = list(groups.values())


def _surface_focus(out: Dict[str, Any], track: Any, marks: Any, xy: Any, is_here: bool) -> None:
    """Initial framing: the latest visit only (3 h before the last activity);
    older visits to the same body may lie hundreds of km away."""
    stamps = [(r["ts"], r["lat"], r["lon"]) for r in track]
    stamps += [(_iso_epoch(m["ts"]), m["lat"], m["lon"]) for m in marks if m["lat"] is not None]
    stamps = [t for t in stamps if t[0] is not None]
    if stamps:
        last = max(t[0] for t in stamps)
        pts = [xy(la, lo) for t, la, lo in stamps if t >= last - 3 * 3600]
        if is_here:
            pts.append((0.0, 0.0))
        out["focus"] = {"minX": min(p[0] for p in pts), "maxX": max(p[0] for p in pts),
                        "minY": min(p[1] for p in pts), "maxY": max(p[1] for p in pts)}


# ---------------------------------------------------------------------------
# BRIEFING
# ---------------------------------------------------------------------------

def reach_now(live: Dict[str, Any]) -> float:
    """What one jump reaches now, laden as the ship is (FuelState.reach); the
    Loadout's MaxJumpRange with an older plugin, 0 when unknown."""
    try:
        fs = _fuel_state(live or {})
        return max(0.0, float(getattr(fs, "reach", None) or fs.max_jump or 0.0))
    except (TypeError, ValueError):
        return 0.0


def _fuel_state(live: Dict[str, Any]):
    ds = plugin().deepspace
    ship = live.get("ship") or {}
    fuel = live.get("fuel") or {}
    fs = ds.FuelState(capacity=float(ship.get("fuel_capacity") or 0.0),
                      level=float(fuel.get("main") or 0.0),
                      max_jump=float(ship.get("max_jump") or 0.0),
                      jumps=[tuple(j) for j in live.get("jumps") or []])
    # SK2: the mass now and the FSD's power for the prior
    try:
        fs.unladen = float(ship.get("unladen") or 0.0)
        fs.cargo = float(ship.get("cargo_t") or 0.0)
    except (TypeError, ValueError):
        pass
    fs.fsd = ship.get("fsd")
    # 5.3: the drive's own formula from the Loadout kept by live (older plugins: none)
    mk = getattr(ds, "drive_from_loadout", None)
    if mk is not None and isinstance(live.get("loadout"), dict):
        fs.set_drive(mk(live["loadout"]), live.get("drive_jumps") or 0)
    # NS1 (10.12.2026): a fuel scoop fitted or not - no scoop advice without one
    sf = getattr(ds, "scoop_fitted", None)
    if sf is not None and isinstance(live.get("loadout"), dict):
        fs.scoop = sf(live["loadout"])
    # NS6 (5.4): the ship type for the landing pad it needs (refuel.pad_for)
    if isinstance(live.get("loadout"), dict):
        fs.ship_type = live["loadout"].get("Ship")
    return fs


def boxel_info(db: Database, name: str) -> Optional[Dict[str, Any]]:
    """What our database knows about the boxel a procgen name sits in."""
    pg = plugin().procgen
    pn = pg.parse_name(name or "")
    if pn is None:
        return None
    key = pn.boxel_key
    row = db.boxel(key)
    known = [s for s in db.systems_with_prefix(pn.prefix)
             if (pg.parse_name(s["name"]) or pn).boxel_key == key
             and pg.parse_name(s["name"]) is not None]
    absent = db.absent_in(key)
    n2_max = row["n2_max"] if row is not None else None
    counts = [s["body_count"] for s in known if s["body_count"]]
    visited = [s for s in known if s["visited"]]
    bio_sys = 0
    for s in visited:
        if s["id64"] and db.one("SELECT 1 FROM bodies WHERE sys_id64=? AND sig_bio>0 LIMIT 1",
                                (s["id64"],)):
            bio_sys += 1
    open_n = None
    if n2_max is not None:
        seen = {pg.parse_name(s["name"]).n2 for s in known} | {a["n2"] for a in absent}
        open_n = sum(1 for n in range(0, n2_max + 1) if n not in seen)
    return {
        "key": key, "mc": pn.mc, "size_ly": pn.size, "n2": pn.n2,
        "complete": bool(row["complete"]) if row is not None else False,
        "n2_max": n2_max, "known": len(known), "visited": len(visited),
        "absent": len(absent), "candidates_open": open_n,
        "avg_bodies": round(sum(counts) / len(counts), 1) if counts else None,
        "bio_systems": bio_sys,
    }


def current_target(live: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """FSDTarget beats NavRoute's next hop beats Status.json Destination."""
    t = live.get("target")
    if t and t.get("name"):
        return dict(t)
    route = live.get("navroute") or []
    cur = (live.get("system") or {}).get("name")
    # NavRoute.json starts with the system it was plotted from; only trust it
    # while we are on it, and never point back at a hop already flown
    names = [h.get("name") for h in route]
    if cur in names:
        i = len(names) - 1 - names[::-1].index(cur)
        if i + 1 < len(route):
            return dict(route[i + 1], source="NavRoute")
    dest = ((live.get("status") or {}).get("destination") or {})
    if dest.get("system") and dest.get("system") != (live.get("system") or {}).get("id64"):
        return {"name": dest.get("name"), "id64": dest.get("system"),
                "source": "Status"}
    return None


def _navpoints(db: Database, live: Dict[str, Any], limit: int = 14) -> List[Dict[str, Any]]:
    """The plotted route after the current system, with what we know of each hop."""
    route = live.get("navroute") or []
    cur = (live.get("system") or {}).get("name")
    regions = db.shell_regions()
    start = 0
    for i, h in enumerate(route):
        if h.get("name") == cur:
            start = i + 1
    out = []
    prev = (live.get("system") or {}).get("pos")
    for n, h in enumerate(route[start:start + limit], start):
        row = db.system_by_id64(h["id64"]) if h.get("id64") else None
        pos = h.get("pos")
        out.append({"n": n, "name": h.get("name"), "id64": h.get("id64"),
                    "star_class": h.get("star_class"),
                    "scoopable": is_scoopable(h.get("star_class")) if h.get("star_class") else None,
                    "boost": boost_kind(h.get("star_class")),
                    "hazard": hazard_kind(h.get("star_class")),
                    "jump_ly": _r(_dist3(prev, pos), 2) if prev and pos else None,
                    "known_sources": Database.known_sources(row),
                    "level": info_level(row, regions)[0],
                    "visited": bool(row["visited"]) if row is not None else False})
        prev = pos
    return out


def fuel_route(live: Dict[str, Any], db: Any = None, evs: Optional[List[Dict[str, Any]]] = None,
               fav: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """
    F1: along a plotted route of two or more jumps, where to scoop at the
    latest (deepspace.scoop_plan with the ship's own fuel curve and tank).
    Marks are route indices like the navpoints' "n"; None without a route,
    a ship or a fuel model.

    NS6 (5.4): without a fuel scoop also "refuel" - the plugin's
    refuel.route_plan with route indices "idx" (fuelsafety.route_refuel;
    db: the plugin database, evs: the FIS archive's events, fav: the
    favourites as fuel_safety takes them). Not there with a scoop or a
    plugin older than 5.4.
    """
    route = live.get("navroute") or []
    cur = (live.get("system") or {}).get("name")
    start = 0
    for i, h in enumerate(route):
        if h.get("name") == cur:
            start = i + 1
    rest = route[start:]
    if len(rest) < 2 or not live.get("ship"):
        return None
    ds = plugin().deepspace
    if not hasattr(ds, "scoop_plan"):
        return None
    prev = (live.get("system") or {}).get("pos") or (route[start - 1].get("pos") if start else None)
    hops = []
    for h in rest:
        pos = h.get("pos")
        d = _dist3(prev, pos) if prev and pos else 0.0
        hops.append((h.get("name"), h.get("star_class"), d))
        prev = pos
    here_cls = route[start - 1].get("star_class") if start else None
    fs = _fuel_state(live)
    plan = ds.scoop_plan(fs, hops, here=(cur, here_cls))
    if plan is None:
        return None
    here = (live.get("system") or {}).get("pos") or (route[start - 1].get("pos") if start else None)
    # review M3: no refuel plan from a route the current system is not on (as the plugin)
    rp = _refuel_route(db, fs, here, [(h.get("name"), h.get("pos")) for h in rest], start, evs, fav) \
        if start else None
    if rp is not None:
        plan["refuel"] = rp
    for m in plan["latest"]:
        m["idx"] = start + m["n"] - 1          # route index; -1 + start = here
    for g in plan["gaps"]:
        g["idx"] = [start + g["from"] - 1, start + g["to"] - 1]
    if plan["stranded"]:
        plan["stranded"]["idx"] = start + plan["stranded"]["n"] - 1
    return plan


def _refuel_route(db: Any, fs: Any, here: Any, rest: List[Tuple[str, Any]], start: int,
                  evs: Optional[List[Dict[str, Any]]], fav: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """fuelsafety.route_refuel; None on any error (the scoop plan stays)."""
    if getattr(fs, "scoop", None) is not False:
        return None
    try:
        from .fuelsafety import route_refuel
        return route_refuel(db, fs, here, rest, start, evs, fav)
    except Exception:
        return None


def _navpoints_for(db: Database, live: Dict[str, Any], fid: Optional[str]) -> List[Dict[str, Any]]:
    """_navpoints with 'visited' as this commander's own (C1)."""
    pts = _navpoints(db, live)
    if not fid or not db.cmdr_ready():
        return pts
    ids = [p["id64"] for p in pts if p.get("id64")]
    rows = db.with_visits([{"id64": i, "visited": 0, "fss_complete": 0} for i in ids], fid)
    seen = {r["id64"]: bool(r["visited"]) for r in rows}
    lost = {d["id64"] for d in db.lost_summary(fid)}
    for p in pts:
        p["visited"] = seen.get(p.get("id64"), False)
        p["lost"] = p.get("id64") in lost         # data lost there in a crash
    return pts


def _sphere_of(db: Database, pos: Optional[Sequence[float]]) -> Optional[Dict[str, Any]]:
    """Where the target lies relative to the active survey sphere."""
    if not pos:
        return None
    try:
        s = db.survey()
    except Exception:
        return None
    if s is None or s["cx"] is None or not s["radius"]:
        return None
    d = _dist3(pos, (s["cx"], s["cy"], s["cz"]))
    return {"name": s["start_system"], "radius": _r(s["radius"], 1),
            "from_centre_ly": _r(d, 1), "inside": d <= s["radius"],
            "active": bool(s["active"])}


_BIO_RATES: Dict[str, Any] = {}


def _bio_chance(db: Database, r: Any) -> Optional[Dict[str, Any]]:
    """B-24: the chance that this landable planet carries life, from BQ1's
    rates (kept while the database stands still)."""
    try:
        from . import forecast, learn
        key = (id(db), db.mtime())
        if _BIO_RATES.get("key") != key:
            _BIO_RATES.update(key=key, rates=learn.bio_rates(db))
        return forecast.bio_chance(dict(r), _BIO_RATES["rates"])
    except Exception:
        return None


FIND_KINDS = ("codex", "settlement", "screenshot", "material")


def approach_info(db: Database, live: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Near a body (Status.json names it, orbital cruise or landed): what you
    already know there - finds, species not finished, where the SRV waits,
    the body's signals and gravity."""
    st = live.get("status") or {}
    body = st.get("body_name")
    sid = (live.get("system") or {}).get("id64")
    if not body or not sid:
        return None
    marks = [dict(m) for m in db.surface_marks(sid, body)]
    finds: List[Dict[str, Any]] = []
    seen = set()
    for m in reversed(marks):
        if m["kind"] in FIND_KINDS and (m["kind"], m["label"]) not in seen:
            seen.add((m["kind"], m["label"]))
            finds.append({"kind": m["kind"], "label": m["label"]})
    p = plugin()
    nav = p.surfacenav.body_state(marks) if getattr(p, "surfacenav", None) and marks else None
    species = [{"species": s["species"], "samples": s["samples"]} for s in (nav or {}).get("species", [])
               if not s["analysed"]]
    row = db.one("SELECT sig_bio, sig_geo, organics, gravity, landable FROM bodies WHERE sys_id64=? AND name=?",
                 (int(sid), body))
    out = {"body": body, "short": p.sysroute.shorten(body, (live.get("system") or {}).get("name") or ""),
           "finds": finds[:8], "species": species, "parked": bool(nav and nav.get("parked")),
           "bio": int(row["sig_bio"] or 0) if row else 0, "geo": int(row["sig_geo"] or 0) if row else 0,
           "analysed": int(row["organics"] or 0) if row else 0,
           "gravity_g": _r((row["gravity"] or 0) / 9.80665, 2) if row and row["gravity"] else None,
           "landable": bool(row["landable"]) if row else None}
    if not (finds or species or out["parked"] or out["bio"] or out["geo"]):
        return None
    return out


def build_briefing(db: Database, live: Optional[Dict[str, Any]],
                   fid: Optional[str] = None, edd: Any = None, evs: Optional[List[Dict[str, Any]]] = None,
                   fav: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The BRIEFING of the jump target: system, star, what is known about it,
    the plotted route. evs, fav: the FIS archive's events and the favourites
    for the refuel plan of a ship without a fuel scoop (NS6, fuel_route)."""
    live = live or {}
    tgt = current_target(live)
    out: Dict[str, Any] = {"target": None, "generated": time.time(),
                           "navroute": _navpoints_for(db, live, fid)}
    try:
        out["approach"] = approach_info(db, live)
    except Exception:                     # never cost the briefing
        out["approach"] = None
    try:
        out["wayfinder"] = wayfind.build(live, edd)    # WAYFINDER (5.2.0)
    except Exception:
        out["wayfinder"] = None
    try:
        from . import panelsweep
        out["panel_sweep"] = panelsweep.build(live, db)   # WF2 (5.2.0)
    except Exception:
        out["panel_sweep"] = None
    try:
        fr = fuel_route(live, db, evs, fav)        # NS6: the refuel plan without a fuel scoop
    except Exception:
        fr = None
    out["fuel_route"] = fr
    if fr:
        _mark_fuel_route(out["navroute"], fr)
    if not tgt:
        return out
    name, id64 = tgt.get("name"), tgt.get("id64")
    row = (db.system_by_id64(id64) if id64 else None) or (db.system_by_name(name) if name else None)
    shared = row
    row = db.system_for(row, fid) if fid else row       # C1: visited = by you
    star = tgt.get("star_class") or (row["star_class"] if row is not None else None)
    tpos = tgt.get("pos") or ([row["x"], row["y"], row["z"]] if row is not None and row["x"] is not None else None)
    cpos = (live.get("system") or {}).get("pos")
    dist = _r(_dist3(cpos, tpos), 2) if cpos and tpos else None
    known = Database.known_sources(row)
    level, checked_by = info_level(row, db.shell_regions())
    route = live.get("navroute") or []
    idx = next((i for i, h in enumerate(route) if h.get("name") == name), None)
    out["target"] = {
        "name": name, "id64": id64, "source": tgt.get("source"),
        "star_class": star, "scoopable": is_scoopable(star) if star else None,
        "boost": boost_kind(star),
        "hazard": hazard_kind(star),
        "distance_ly": dist, "in_db": row is not None,
        "visited": bool(row["visited"]) if row is not None else False,
        "known_sources": known, "in_no_database": level == "checked",
        "level": level, "checked_by": checked_by,
        "body_count": row["body_count"] if row is not None else None,
        "remaining_jumps": tgt.get("remaining_jumps"),
        "navpoint": [idx, len(route) - 1] if idx is not None and len(route) > 1 else None,
        "also_by": (db.explorers(shared["id64"], but=fid)
                    if fid and shared is not None and shared["id64"] else []),
        # visited, yes - but what you did there went down with the ship
        "lost": next((d for d in db.lost_summary(fid)
                      if shared is not None and d["id64"] == shared["id64"]), None) if fid else None,
    }
    # 4.10: codex region of the target, and whether the jump leaves yours
    reg = region_of(tpos, id64)
    here = region_of(cpos) if cpos else None
    out["target"]["region"] = reg[1] if reg else None
    out["target"]["region_from"] = here[1] if here and reg and here[0] != reg[0] else None
    out["boxel"] = boxel_info(db, name) if name else None
    out["sphere"] = _sphere_of(db, tpos)
    sid = id64 or (row["id64"] if row is not None else None)
    out["signals"] = system_signals(db.signals_of(sid)) if sid else []
    out["materials_found"] = ([{"label": m["label"], "count": m["count"],
                                "body": m["body_name"]} for m in db.materials_at(sid)][:6]
                              if sid else [])
    if live.get("ship"):
        out["fuel"] = _briefing_fuel(live, dist, out["target"]["scoopable"])
    # expectation text, rule based
    exp = []
    bx = out["boxel"]
    if bx and bx["avg_bodies"]:
        exp.append({"key": "avg_bodies", "n": round(bx["avg_bodies"]), "of": bx["known"]})
    if bx and bx["visited"]:
        exp.append({"key": "bio_neighbours", "n": bx["bio_systems"], "of": bx["visited"]})
    # data, not sentences: the browser words them in the display language
    out["expectation"] = exp
    out["status"] = _briefing_status(known, level, row)
    from .learn import target_odds          # FX5: the chance of a find there
    out["target"]["odds"] = target_odds(db, name, star, level, tpos[1] if tpos else None, pos=tpos)
    return out


def _mark_fuel_route(navroute: List[Dict[str, Any]], fr: Dict[str, Any]) -> None:
    """Mark the route's points: latest scoop, no scoop star, fuel runs out;
    without a fuel scoop (NS6) the point beside the refuel stop."""
    late = {m["idx"] for m in fr["latest"]}
    stops = {s["idx"] for s in (fr.get("refuel") or {}).get("stops") or []}
    gap = set()
    for g in fr["gaps"]:
        gap.update(range(g["idx"][0], g["idx"][1] + 1))
    for p in navroute:
        if p["n"] in late:
            p["scoop_latest"] = True
        if p["n"] in gap:
            p["fuel_gap"] = True
        if fr["stranded"] and p["n"] == fr["stranded"]["idx"]:
            p["fuel_out"] = True
        if p["n"] in stops:
            p["refuel_stop"] = True


def _briefing_fuel(live: Dict[str, Any], dist: Optional[float], scoopable: Optional[bool]) -> Dict[str, Any]:
    """Fuel for the jump to the target: level, cost, jumps left after it."""
    fs = _fuel_state(live)
    f = {"level": _r(fs.level, 1), "capacity": _r(fs.capacity, 0),
         "jumps_left": fs.jumps_left, "warning": fs.warning()}
    reach = getattr(fs, "reach", None) or fs.max_jump    # laden: shorter (06.12.2026)
    if dist and reach and dist > reach + 0.05:
        # beyond one jump: the game will route it, a per-jump forecast lies
        f["beyond_range"] = True
    elif dist:
        cost = fs.cost_of(dist)
        if cost is not None:
            after = max(0.0, fs.level - cost)
            f["cost_t"] = _r(cost, 2)
            f["after_t"] = _r(after, 1)
            fs2 = _fuel_state(live)
            fs2.level = after
            f["jumps_after"] = fs2.jumps_left
    # a scoopable target: you refuel where you arrive - no fuel warning
    # as long as the jump itself is covered (11.11.: a G star, 5+ jumps)
    if f.get("warning") and scoopable and not f.get("beyond_range") and getattr(fs, "scoop", None) is not False \
            and (f.get("cost_t") is None or fs.level > f["cost_t"]):
        f["warning"] = None
        f["scoop_at_target"] = True
    return f


def _briefing_status(known: Any, level: Optional[str], row: Any) -> str:
    """What the BRIEFING says the target is: inhabited, unchecked, only us,
    unknown, visited or known."""
    if level == "stub" and not (row is not None and row["visited"]):
        return "stub"              # 5.6.0: Spansh has the name, no body - nobody scanned it
    if not known and level == "inhabited":
        return "inhabited"         # population/station: surely known
    if not known and level == "unchecked":
        return "unchecked"         # I1: nobody asked - never "unknown"
    if not known and row is not None and row["visited"]:
        return "only_us"           # visited, but in no external database
    if not known:
        return "unknown"           # first discovery possible
    if row is not None and row["visited"]:
        return "visited"
    return "known"


# ---------------------------------------------------------------------------
# SHIP
# ---------------------------------------------------------------------------

FLAGS = {
    0: "docked", 1: "landed", 2: "gear", 3: "shields", 4: "supercruise",
    5: "fa_off", 6: "hardpoints", 7: "in_wing", 8: "lights", 9: "cargo_scoop",
    10: "silent", 11: "scooping", 16: "fsd_mass_locked", 17: "fsd_charging",
    18: "fsd_cooldown", 19: "low_fuel", 20: "overheating", 21: "has_latlong",
    22: "in_danger", 23: "interdicted", 24: "in_ship", 25: "in_fighter",
    26: "in_srv", 27: "hud_analysis", 28: "night_vision", 30: "fsd_jump",
}

GUI_FOCUS = {0: "NONE", 1: "INTERNAL", 2: "EXTERNAL", 3: "COMMS", 4: "ROLE",
             5: "STATION", 6: "GALAXY MAP", 7: "SYSTEM MAP", 8: "ORRERY",
             9: "FSS", 10: "SAA", 11: "CODEX"}


# V1: what Status.json says about the vehicle (Flags bits, seen 11.11.2026 in
# the Nomad, Scarab and Rhino)
VEHICLE_FLAGS = ((8, "lights"), (31, "high_beam"), (12, "handbrake"), (15, "drive_assist"),
                 (13, "turret"), (14, "under_ship"), (28, "night_vision"), (27, "analysis"),
                 (6, "hardpoints"), (9, "cargo_scoop"), (3, "shields"), (22, "danger"),
                 (19, "low_fuel"))


def _bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial great-circle bearing from point 1 to point 2, degrees 0..360."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def _vehicle_view(v: Dict[str, Any], now: float,
                  tanks: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    flags = int(v.get("flags") or 0)
    on = [n for bit, n in VEHICLE_FLAGS if flags & (1 << bit)]
    if v.get("nomad"):
        # the Nomad flies: landed / gear instead of the SRV's handbrake and turret
        on = [n for n in on if n not in ("handbrake", "drive_assist", "turret", "under_ship")]
        if flags & 4:
            on.append("gear")
    out = {k: v.get(k) for k in ("type", "name", "edition", "nomad", "since", "cargo", "refined",
                                 "materials", "samples", "landings", "flying", "on_foot",
                                 "pips", "fire_group", "ended", "how")}
    out["flags"] = on if not v.get("on_foot") else []
    out["minutes"] = _r((((v.get("ended") or now) - v["since"]) / 60.0), 1) if v.get("since") else None
    out["fuel"] = _r(v.get("fuel"), 3)
    out["fuel_start"] = _r(v.get("fuel_start"), 3)
    if v.get("fuel") is not None and v.get("fuel_start") is not None:
        out["fuel_used"] = _r(max(0.0, v["fuel_start"] - v["fuel"]), 3)
    # V1b: the tank size learnt after a refuel synthesis (vehicletanks.py)
    cap = (tanks or {}).get(v.get("type") or "")
    if cap and cap.get("t"):
        out["capacity"] = cap["t"]
        out["capacity_ts"] = cap.get("ts")
        if v.get("fuel") is not None:
            out["fuel_pct"] = _r(min(100.0, 100.0 * v["fuel"] / cap["t"]), 0)
    pos = v.get("pos")
    out["pos"] = ({"body": pos.get("body"), "lat": _r(pos.get("lat"), 4), "lon": _r(pos.get("lon"), 4),
                   "alt": _r(pos.get("alt"), 0), "heading": pos.get("heading")} if pos else None)
    spot = v.get("ship_spot")
    if pos and spot and spot.get("body") == pos.get("body") and pos.get("lat") is not None:
        r = pos.get("radius") or spot.get("radius")
        if r:
            d = plugin().biopredict.surface_distance_m(pos["lat"], pos["lon"], spot["lat"], spot["lon"], r)
            brg = _bearing(pos["lat"], pos["lon"], spot["lat"], spot["lon"])
            out["ship"] = {"dist_m": _r(d, 0), "bearing": _r(brg, 0),
                           "landed": spot.get("landed")}
    return out


def build_vehicle(live: Optional[Dict[str, Any]], now: Optional[float] = None,
                  tanks: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """
    V1: the surface vehicle - SRV (Scarab, Rhino) or Nomad - from what the
    game really writes: type and edition (Launch*), the vehicle's own tank
    (Status.json FuelReservoir), cargo, position, flags, pips; refined tonnes,
    samples and landings from the journal; distance and bearing to where the
    ship was. Hull, ammunition and modules are in no game file.
    """
    live = live or {}
    now = time.time() if now is None else now
    v, last = live.get("srv"), live.get("srv_last")
    return {"active": v is not None,
            "vehicle": _vehicle_view(v, now, tanks) if v else None,
            "last": _vehicle_view(last, now, tanks) if last and not v else None,
            "generated": now}


def decode_flags(flags: int) -> List[str]:
    """The names of the bits set in Status.json's Flags."""
    return [n for bit, n in FLAGS.items() if flags & (1 << bit)]


def build_ship(live: Optional[Dict[str, Any]], db: Any = None) -> Dict[str, Any]:
    """The ship's state for the cockpit view: status flags, fuel, ship,
    location (db: the plugin's database, for the fuel calibrations)."""
    live = live or {}
    st = live.get("status") or {}
    ship = live.get("ship") or {}
    fuel = live.get("fuel") or {}
    out: Dict[str, Any] = {
        "ship": ship, "system": live.get("system"),
        "fuel": {"main": _r(fuel.get("main"), 2), "reservoir": _r(fuel.get("reservoir"), 2),
                 "capacity": ship.get("fuel_capacity")},
        "flags": decode_flags(int(st.get("flags") or 0)),
        "gui_focus": st.get("gui_focus"),
        "gui_focus_name": GUI_FOCUS.get(st.get("gui_focus") or 0, "?"),
        "target": current_target(live), "destination": st.get("destination"),
        "jumping": live.get("jumping"),
        "status_ts": st.get("ts"),
    }
    from .combat import combat_state
    out["combat"] = combat_state(live, time.time(), getattr(plugin(), "threatwarn", None))   # M8 + 5.4 threat
    if ship.get("fuel_capacity"):
        fs = _fuel_state(live)
        ahead = _scoop_ahead(live, db, fs)
        out["fuel"].update(pct=_r(fs.pct, 1), jumps_left=fs.jumps_left,
                           range_ly=_r(fs.range_left, 0), topped=fs.topped, jump_t=_r(fs.full_jump_cost, 2),
                           warning=fs.warning(ahead) if ahead is not None else fs.warning(),
                           calm=_fuel_calm(fs, ahead),
                           summary=fs.summary(), samples=fs.samples, scoop=getattr(fs, "scoop", None),
                           model=fs.learned() if hasattr(fs, "learned") else None,
                           calib=fuel_calibration(live, db))
    return out


def _scoop_ahead(live: Dict[str, Any], db: Any, fs: Any) -> Optional[bool]:
    """KOMFORT: fuelsafety.scoop_ahead; None on any error (the old warning stays)."""
    try:
        from .fuelsafety import scoop_ahead
        fsm = plugin().fuelsafe
        if fsm is None or fsm.level_of(fs.jumps_left, fs.topped) != "low":   # only a low tank can be calm
            return None
        return scoop_ahead(live, db, fs.jumps_left)
    except Exception:
        return None


def _fuel_calm(fs: Any, ahead: Optional[bool]) -> bool:
    """KOMFORT: the low-fuel warning is dim - the plugin's fuelsafe.calm (never critical)."""
    fsm = getattr(plugin(), "fuelsafe", None)
    if fsm is None or not hasattr(fsm, "calm"):
        return False
    return bool(fsm.calm(fsm.level_of(fs.jumps_left, fs.topped), getattr(fs, "scoop", None), ahead))


CALIB_NOTICE_S = 20      # CAL1: s "calibrated" stays, as the overlay's notice


def known_calibration(db: Any, key: Optional[str]) -> Tuple[bool, Optional[float]]:
    """CAL1: (known, Unix time) of a ship + drive key in the plugin's table
    fuel_calibrations - read only; (False, None) without the table (an older
    plugin) or the database."""
    if db is None or not key or not db.has_table("fuel_calibrations"):
        return False, None
    try:
        row = db.one("SELECT ts FROM fuel_calibrations WHERE cal_key=?", (key,))
    except sqlite3.Error:
        return False, None
    return (row is not None), (row["ts"] if row is not None else None)


def fuel_calibration(live: Dict[str, Any], db: Any = None, now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """CAL1 (5.3, user 11.12.2026): does the fuel model still work with
    assumptions? The live replay's CalibrationBook state (state "assumed" /
    "calibrated", k of need jumps, since: the journal time of the jump that
    calibrated this ship + drive), calibrated too when the plugin's database
    knows the key - a restart that replays fewer journals, a refit back. The
    database's time is the first one. age: seconds since by the server's
    clock; the browser shows "calibrated" for notice_s after it, never again
    on a reload. None with an older plugin."""
    c = (live or {}).get("calib")
    if not c:
        return None
    c = dict(c)
    known, ts = known_calibration(db, c.get("key"))
    if known:
        c.update(state="calibrated", k=c["need"], since=ts)
    c.pop("key", None)
    now = time.time() if now is None else now
    c["age"] = round(now - c["since"], 1) if c.get("since") is not None else None
    c["notice_s"] = CALIB_NOTICE_S
    return c


# ---------------------------------------------------------------------------
# SURVEY (sphere progress)
# ---------------------------------------------------------------------------

def build_survey(db: Database) -> Dict[str, Any]:
    """The survey state: active sphere, spheres, boxel counts, the own carrier."""
    s = db.survey()
    meta = db.meta()
    out: Dict[str, Any] = {"active": False, "spheres": [], "boxels": db.boxel_counts()}
    if meta.get("carrier_system"):
        out["carrier"] = {"name": meta.get("carrier_name"), "callsign": meta.get("carrier_callsign"),
                          "system": meta.get("carrier_system"), "updated": meta.get("carrier_updated")}
    for sp in db.spheres():
        out["spheres"].append({"id": sp["id"], "label": sp["label"], "center": [sp["cx"], sp["cy"], sp["cz"]],
                               "radius": sp["radius"], "origin": sp["origin"],
                               "started": sp["started"], "closed": sp["closed"]})
    if s is None or s["cx"] is None:
        return out
    out.update(active=bool(s["active"]), start_system=s["start_system"],
               center=[s["cx"], s["cy"], s["cz"]], radius=s["radius"],
               masscodes=s["masscodes"], started=s["started"], updated=s["updated"])
    rows = db.systems_in_sphere(s["cx"], s["cy"], s["cz"], s["radius"] or 0.0)
    visited = [r for r in rows if r["visited"]]
    regions = db.shell_regions()
    only_us = [r for r in visited if info_level(r, regions)[0] == "checked"]
    # C1: the survey counts for the main commander; the others are named
    main = db.view_fid(MAIN)
    if main:
        out["commander"] = db.commander_name(main) or main
        also = []
        for c in db.commanders():
            if c["fid"] == main:
                continue
            n = sum(1 for r in db.with_visits(rows, c["fid"]) if r["visited"])
            if n:
                also.append({"name": c["name"] or c["fid"], "visited": n})
        out["also_by"] = also
    out["systems"] = {
        "known": len(rows), "visited": len(visited),
        "fss_complete": sum(1 for r in rows if r["fss_complete"]),
        "only_us": len(only_us),
        "pct_visited": _r(100.0 * len(visited) / len(rows), 1) if rows else None,
    }
    return out
