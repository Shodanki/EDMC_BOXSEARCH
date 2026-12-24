# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4.0: the cockpit display's TARGET page - what the FIS knows about what
the commander has selected, in three blocks, the newest selection on top:

  jump     the FSD target (or the plotted route's next system): the NEXT
           JUMP page's facts, the distance, and the own knowledge of it
  ship     the locked ship (ShipTargeted) as far as it is scanned, with the
           game 4.5 bounties and fines by scope; NPC or CMDR by the pilot key
  station  Status.json's destination. The game logs nothing when a station
           is selected, so its details come from the commander's own history
           only: the newest Docked there (by MarketID, or by name in that
           system), an ApproachSettlement for a settlement. A signal source
           gets its threat, a body its distance.

Read only, local only: the journal archive the FIS keeps (fleet.EVENTS,
the EDDiscovery archive too when switched on) and the plugin's database.
No cAPI, no online lookup. Level 0 always: nothing calls this page up.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple

from . import combat, linemsg, missions as mi, targetmods, targetnames
from .fleet import LOADING, calm_rev, loading
from .live import parse_ts

# the services a station offers, in plain words (StationServices, lower case);
# the order is the order on the page - display.js words them (SERVICE)
SERVICES = (("refuel", "refuel"), ("repair", "repair"), ("rearm", "rearm"), ("outfitting", "outfitting"),
            ("shipyard", "shipyard"), ("commodities", "market"), ("blackmarket", "black market"),
            ("exploration", "cartographics"), ("vistagenomics", "Vista Genomics"),
            ("searchrescue", "search and rescue"), ("materialtrader", "material trader"),
            ("techbroker", "technology broker"), ("engineer", "engineer"), ("pioneersupplies", "Pioneer Supplies"),
            ("missions", "missions"))
# game 4.5: a scanned ship's bounties and fines by scope (live.SHIP_TARGET_45)
FINES = (("global_bounty", "reward on kill"), ("global_fine", "global fine"),
         ("unconfirmed_faction_bounty", "unconfirmed bounty (faction)"),
         ("unconfirmed_faction_fine", "unconfirmed fine (faction)"),
         ("unconfirmed_power_bounty", "unconfirmed bounty (power)"),
         ("unconfirmed_power_fine", "unconfirmed fine (power)"))
# the station types in plain words (StationType); display.js words them (STATION_TYPE), an unknown one stays raw
# T5: Location and Market.json say "Bernal" where Docked says "Ocellus" - the same station, worded alike
STATION_TYPES = (("Coriolis", "Coriolis starport"), ("Orbis", "Orbis starport"), ("Ocellus", "Ocellus starport"),
                 ("Bernal", "Ocellus starport"),
                 ("Outpost", "outpost"), ("AsteroidBase", "asteroid base"), ("MegaShip", "megaship"),
                 ("FleetCarrier", "fleet carrier"), ("CraterOutpost", "surface outpost"),
                 ("CraterPort", "surface port"), ("OnFootSettlement", "settlement"),
                 ("SurfaceStation", "surface station"), ("PlanetaryConstructionDepot", "planetary construction site"),
                 ("SpaceConstructionDepot", "orbital construction site"), ("Dodec", "Dodec starport"),
                 ("SquadronCarrier", "squadron carrier"),
                 ("carrier", "carrier?"))     # T6: not a game type - a callsign in the name, no FSS signal
# T1/T6: FSSSignalDiscovered's SignalType of a station -> its StationType (STATION_TYPES); any
# other "Station<Type>" whose <Type> is in STATION_TYPES is that type
SIGNAL_STATION = {"StationBernalSphere": "Ocellus", "StationONeilOrbis": "Orbis", "StationONeilCylinder": "Orbis",
                  "StationAsteroid": "AsteroidBase",
                  "StationMegaShip": "MegaShip", "Megaship": "MegaShip", "Outpost": "Outpost",
                  "FleetCarrier": "FleetCarrier", "SquadronCarrier": "SquadronCarrier"}
# T6: a carrier's callsign at the end of its name ("NAME XXX-XXX")
CALLSIGN = re.compile(r"(?:^|\s)[A-Z0-9]{3}-[A-Z0-9]{3}$")
ARRIVAL = ("FSDJump", "Location", "CarrierJump")
# T3: the USS types in plain words, by the destination key "$USS_<Type>;" - every USS is named
# "Unidentified signal source"; display.js words them (USS_TYPE), an unknown one keeps that name
USS_TYPES = (("HighGradeEmissions", "High grade emissions"), ("DegradedEmissions", "Degraded emissions"),
             ("ConvoyDispersalPattern", "Convoy dispersal pattern"), ("WeaponsFire", "Weapons fire"),
             ("PowerEmissions", "Power emissions"), ("EncodedEmissions", "Encoded emissions"),
             ("Distress", "Distress call"), ("DistressSignal", "Distress call"), ("Ceremonial", "Ceremonial comms"),
             ("TradingBeacon", "Trading beacon"), ("MissionTarget", "Mission target"),
             ("NonHuman", "Non-human signal source"))
_USS_KEY = re.compile(r"^\$USS_(\w+);$")
# the English game's USSType_Localised where it differs from the table's word (real journals)
USS_GAME_EN = {"PowerEmissions": ("Power Wreckage Signature",)}
CONSTRUCTION_KEY = "$EXT_PANEL_ColonisationShip"     # T2: a construction site's destination key
PLACES = ("place", "construction")                   # T2: kinds whose body is the parent body ("place at")
# a legal status in the caution colour, as SHIP shows it (ship.js LEGAL_BAD)
LEGAL_BAD = ("Wanted", "WantedEnemy", "Enemy", "Hunter", "Thargoid")
BODY_KINDS = ("Star", "Planet")


def pilot_kind(pilot_key: Any) -> Optional[str]:
    """"cmdr" or "npc" from the journal's PilotName key, else None."""
    k = str(pilot_key or "")
    return "cmdr" if k.startswith("$cmdr_decorate") else "npc" if k.startswith("$npc_name_decorate") else None


def in_combat(live: Dict[str, Any], now: float) -> bool:
    """19.12.2026: a fight now - a stay in a combat zone (live "combat_zone", from the drop until
    supercruise), the game's combat music, or being shot at or pulled out of supercruise
    within combat.ALERT_S, or the hardpoints out with the combat HUD (combat.combat_state)."""
    if live.get("combat_zone") or str(live.get("music") or "").startswith("Combat_"):
        return True
    return combat.combat_state(live, now).get("level") in ("alert", "combat")


def side_of(st: Dict[str, Any], live: Dict[str, Any], missions: Optional[List[Dict[str, Any]]] = None
            ) -> Optional[str]:
    """"ally" or "enemy" when the locked ship's faction is a side of this system's conflict, as the
    commander's own last kill bond here tells it (live "side"), else as an open conflict mission names
    it (5.6.0, missions.side_by_missions); None otherwise."""
    side = live.get("side") or {}
    fac = str(st.get("faction") or "").casefold()
    if not fac:
        return None
    if side and side.get("system") == (live.get("system") or {}).get("name"):
        if fac == str(side.get("ally") or "").casefold():
            return "ally"
        if fac == str(side.get("enemy") or "").casefold():
            return "enemy"
    return mi.side_by_missions(fac, missions)


def _danger(st: Dict[str, Any], kind: Optional[str], live: Dict[str, Any], tw: Any,
            mods: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """threatwarn's attacker rule for the locked ship (player, rank, size) and the own shields, one point
    more for heavy weapons seen (5.6.0, targetmods); None without the plugin's module."""
    if tw is None:
        return None
    try:
        shields = (live.get("ship") or {}).get("shields_up")
        a = {"kind": "player" if kind == "cmdr" else kind, "rank": st.get("rank"), "ship_key": st.get("ship_key")}
        return targetmods.raise_danger(tw.danger([a], shields if isinstance(shields, bool) else None, None), mods)
    except Exception:
        return None


def ship_block(st: Optional[Dict[str, Any]], live: Optional[Dict[str, Any]] = None, tw: Any = None,
               now: Optional[float] = None, missions: Optional[List[Dict[str, Any]]] = None
               ) -> Optional[Dict[str, Any]]:
    """The locked ship (live.ship_target), with NPC / CMDR and the 4.5
    bounties and fines that are not zero; None without a lock. With the live
    state (19.12.2026) also its side in the conflict, the danger (threatwarn,
    None without it) and age_s, the seconds since the game last wrote it."""
    if not isinstance(st, dict) or not st.get("ship"):
        return None
    out = {k: v for k, v in st.items() if k not in ("ship_key", "pilot_key", "modules")}
    out["modules"] = targetmods.summary(st.get("modules"))
    key = str(st.get("ship_key") or "")
    if key and st.get("ship") == key.replace("_", " ").title():     # the game sent no name: ours ("Python Mk II")
        out["ship"] = targetnames.ship_name(key)
    out["kind"] = pilot_kind(st.get("pilot_key"))
    out["fines"] = [{"key": k, "value": st[k]} for k, _ in FINES if st.get(k)]
    if isinstance(live, dict):
        now = time.time() if now is None else now
        out["side"] = side_of(st, live, missions)
        out["danger"] = _danger(st, out["kind"], live, tw, out["modules"])
        ts = st.get("ts")
        out["age_s"] = int(max(0.0, now - ts)) if isinstance(ts, (int, float)) else None
    return out


# ------------------------------------------------------------ station history
def _station_rec(e: Dict[str, Any]) -> Dict[str, Any]:
    """The details of one Docked or ApproachSettlement."""
    fac = e.get("StationFaction") or {}
    econ = e.get("StationEconomy_Localised") or e.get("StationEconomy")
    if not econ and e.get("StationEconomies"):
        first = e["StationEconomies"][0] or {}
        econ = first.get("Name_Localised") or first.get("Name")
    have = {str(s).lower() for s in e.get("StationServices") or []}
    pads = e.get("LandingPads") or {}
    return {"name": e.get("StationName_Localised") or e.get("StationName") or e.get("Name_Localised") or e.get("Name"),
            "type": e.get("StationType"), "market_id": e.get("MarketID"),
            "faction": fac.get("Name") if isinstance(fac, dict) else fac,
            "faction_state": fac.get("FactionState") if isinstance(fac, dict) else None,
            "government": e.get("StationGovernment_Localised") or e.get("StationGovernment"),
            "economy": econ, "services": [k for k, _ in SERVICES if k in have],
            "pads": {"S": pads.get("Small"), "M": pads.get("Medium"), "L": pads.get("Large")} if pads else None,
            "dist_ls": e.get("DistFromStarLS"), "state": e.get("StationState"),
            "system": e.get("StarSystem"), "body": e.get("BodyName")}


def _names(e: Dict[str, Any]) -> List[str]:
    return [str(n).lower() for n in (e.get("StationName"), e.get("StationName_Localised"),
                                     e.get("Name"), e.get("Name_Localised")) if n]


def _newer(old: Any, ts: float) -> bool:
    """A record of time `ts` replaces `old` (a dict with "ts", or None)."""
    return old is None or ts >= (old.get("ts") or 0)


def _dock(slot: Dict[str, Any], e: Dict[str, Any], ts: float) -> None:
    """A Docked replaces the docking record; a Location (Docked: true, the
    game loaded on a pad) keeps only name, type and MarketID in the archive
    (fleet._slim_position), so it updates the older record's time and those."""
    old = slot.get("docked")
    if not _newer(old, ts):
        return
    rec = dict(_station_rec(e), ts=ts)
    if e.get("event") == "Location" and old:
        rec = dict(old, **{k: v for k, v in rec.items() if v not in (None, [])})
    slot["docked"] = rec


def station_index(evs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The commander's stations from the journal archive: per MarketID the
    newest Docked (or Location on a pad) and ApproachSettlement; (system,
    name) -> MarketID, with DockingGranted (it has no system: the one the
    commander was in). Newest by time, not by place in the list."""
    by_market: Dict[Any, Dict[str, Any]] = {}
    by_name: Dict[Tuple[Any, str], Dict[str, Any]] = {}
    here = None
    for e in evs:
        ev = e.get("event")
        if ev in ARRIVAL:
            here = e.get("SystemAddress")
            if not (ev == "Location" and e.get("Docked")):
                continue
        if ev not in ("Docked", "ApproachSettlement", "DockingGranted", "Location") or e.get("MarketID") is None:
            continue
        mid, ts = e["MarketID"], parse_ts(e.get("timestamp")) or 0.0
        sys_ = e.get("SystemAddress", here) if ev != "DockingGranted" else here
        for n in _names(e):
            if _newer(by_name.get((sys_, n)), ts):
                by_name[(sys_, n)] = {"mid": mid, "ts": ts}
        slot = by_market.setdefault(mid, {}) if ev != "DockingGranted" else {}
        if ev == "ApproachSettlement" and _newer(slot.get("approach"), ts):
            slot["approach"] = dict(_station_rec(e), ts=ts)
        elif ev in ("Docked", "Location"):
            _dock(slot, e, ts)
    return {"by_market": by_market, "by_name": {k: v["mid"] for k, v in by_name.items()}}


def _known(index: Dict[str, Any], sys_: Any, name: Any, mid: Any = None) -> Optional[Dict[str, Any]]:
    """The details of the station `name` in system `sys_` (or of MarketID
    `mid`, when given), from the history."""
    if mid is None:
        mid = index["by_name"].get((sys_, str(name or "").lower()))
    slot = index["by_market"].get(mid) if mid is not None else None
    if not slot:
        return None
    dk, ap = slot.get("docked"), slot.get("approach")
    out: Dict[str, Any] = {}
    # the older record first, the newer one over it: the settlement's
    # approach only fills what the docking lacks, unless it is newer
    for rec in sorted((r for r in (dk, ap) if r), key=lambda r: r.get("ts") or 0):
        out.update({k: v for k, v in rec.items() if v not in (None, [])})
    out["kind"] = "station" if dk and dk.get("type") != "OnFootSettlement" else "settlement"
    out["last_docked"] = dk.get("ts") if dk else None
    out["market_id"] = mid
    out.pop("ts", None)
    return out


def _since_arrival(evs: List[Dict[str, Any]]) -> Iterator[Dict[str, Any]]:
    """The events since the last arrival in a system, newest first."""
    for e in reversed(evs):
        if e.get("event") in ARRIVAL:
            return
        yield e


def drop_market(evs: List[Dict[str, Any]], name: Any) -> Any:
    """T1: the MarketID of the newest SupercruiseDestinationDrop at `name`
    since the arrival - a drop at a station names the station as its Type,
    with Threat 0 and its MarketID. None without one."""
    want = str(name or "").lower()
    for e in _since_arrival(evs):
        if e.get("event") == "SupercruiseDestinationDrop" and e.get("MarketID") is not None and want and \
                want in {str(n).lower() for n in (e.get("Type"), e.get("Type_Localised")) if n}:
            return e["MarketID"]
    return None


def _signal_station(e: Dict[str, Any]) -> Optional[str]:
    """The StationType of an FSSSignalDiscovered, None for no station."""
    sig = str(e.get("SignalType") or "")
    if sig in SIGNAL_STATION:
        return SIGNAL_STATION[sig]
    if sig.startswith("Station") and sig[7:] in dict(STATION_TYPES):
        return sig[7:]
    return sig if e.get("IsStation") and sig else None


def fss_station(evs: List[Dict[str, Any]], sys_: Any, name: Any) -> Optional[str]:
    """T1/T6: the StationType of the station or carrier `name` (exact name)
    from the FSSSignalDiscovered of system `sys_` since the arrival; None
    when no station of that name was found."""
    for e in _since_arrival(evs):
        if e.get("event") == "FSSSignalDiscovered" and e.get("SystemAddress") == sys_ and name and \
                name in (e.get("SignalName"), e.get("SignalName_Localised")):
            typ = _signal_station(e)
            if typ:
                return typ
    return None


def uss_type(key: Any) -> Optional[str]:
    """T3: the type in a USS destination key "$USS_<Type>;", else None."""
    m = _USS_KEY.match(str(key or ""))
    return m.group(1) if m else None


def _signal_names(evs: List[Dict[str, Any]], sys_: Any, name: Any, key: Any) -> set:
    """The names a picked signal source goes by, lower case: its name and
    key - for a USS (every one is "Unidentified signal source") its key, the
    USSType the FSS found under that key since the arrival (a drop's Type),
    and the type's English word (an English game's localised Type)."""
    typ = uss_type(key)
    if typ is None:
        return {str(n).lower() for n in (name, key) if n}
    want = {str(key).lower()} | ({dict(USS_TYPES)[typ].lower()} if typ in dict(USS_TYPES) else set())
    want |= {w.lower() for w in USS_GAME_EN.get(typ, ())}
    for e in _since_arrival(evs):
        if e.get("event") == "FSSSignalDiscovered" and e.get("SystemAddress") == sys_ and \
                str(e.get("SignalName") or "").lower() == str(key).lower():
            want |= {str(n).lower() for n in (e.get("USSType"), e.get("USSType_Localised")) if n}
    return want


def _fss_threat(e: Dict[str, Any]) -> Any:
    """An FSSSignalDiscovered's threat: the game writes ThreatLevel (USSThreat
    is the old USSDrop's field, read only as a fallback)."""
    thr = e.get("ThreatLevel")
    return thr if thr is not None else e.get("USSThreat")


def signal_threat(evs: List[Dict[str, Any]], sys_: Any, name: Any, picked: Any = 0,
                  key: Any = None) -> Optional[int]:
    """The threat of the signal source `name` the commander picked (at time
    `picked`, Status.json's dest_ts), since the arrival in this system: the
    newest SupercruiseDestinationDrop of that type after the pick; without
    one the FSSSignalDiscovered of the type - only when they all agree
    (several sources of different threat: which one is unknown, None).
    A drop with a MarketID is at a station (T1), never a signal source.
    `key`: the destination's raw key - a USS matches by it (T3)."""
    want = _signal_names(evs, sys_, name, key)
    seen: set = set()
    for e in reversed(evs):
        ev = e.get("event")
        if ev in ARRIVAL:
            break
        if ev == "FSSSignalDiscovered" and e.get("SystemAddress") == sys_:
            names, thr = (e.get("USSType_Localised"), e.get("USSType"), e.get("SignalName_Localised"),
                          e.get("SignalName")), _fss_threat(e)
        elif ev == "SupercruiseDestinationDrop" and e.get("MarketID") is None:
            names, thr = (e.get("Type_Localised"), e.get("Type")), e.get("Threat")
        else:
            continue
        if not (want and isinstance(thr, int) and want & {str(n).lower() for n in names if n}):
            continue
        if ev == "FSSSignalDiscovered":
            seen.add(thr)
        elif (parse_ts(e.get("timestamp")) or 0) >= (picked or 0):
            return thr
    return seen.pop() if len(seen) == 1 else None


def _body(db: Any, sys_: Any, body_id: Any) -> Optional[Any]:
    if db is None or sys_ is None or body_id is None:
        return None
    try:
        return db.body(int(sys_), int(body_id))
    except Exception:
        return None


def station_block(index: Dict[str, Any], evs: List[Dict[str, Any]], live: Dict[str, Any],
                  db: Any = None) -> Optional[Dict[str, Any]]:
    """STATION / DESTINATION: Status.json's destination (or, without one,
    the station whose pad was granted) - None for nothing or a system."""
    st = live.get("status") or {}
    dest = st.get("destination") or {}
    pad = live.get("pad") or None
    here = (live.get("system") or {}).get("id64")
    name, sys_ = dest.get("name"), dest.get("system")
    if not name and pad and pad.get("station"):
        name, sys_ = pad["station"], here
    if not name:
        return None
    if pad and str(pad.get("station") or "").lower() != str(name).lower():
        pad = None
    # T1: a drop at the destination with a MarketID - a station, found by its
    # MarketID in the history even under another name (a renamed carrier)
    mid = drop_market(evs, name) if sys_ == here else None
    out = _known(index, sys_, name) or (_known(index, sys_, name, mid) if mid is not None else None)
    if out is not None:
        return dict(out, name=out.get("name") or name, known=True, pad=pad)
    return _unknown(evs, (db, st.get("dest_ts"), mid, dest.get("name_key")), name, sys_, dest.get("body"), pad, here)


def _unknown(evs: List[Dict[str, Any]], ctx: Tuple[Any, Any, Any, Any], name: Any, sys_: Any, body_id: Any,
             pad: Any, here: Any) -> Optional[Dict[str, Any]]:
    """A destination not in the docking history: a signal source, a station
    or carrier never docked at (its type from the FSS), a body, a place never
    docked at (with its body id; "carrier?" by a callsign in its name) - or a
    system (None: the jump block shows it).
    `ctx`: the database, the time the destination was picked, the MarketID
    of a drop there (drop_market), the destination's raw key (a USS's type, T3)."""
    db, picked, mid, key = ctx
    base = {"name": name, "known": False, "pad": pad, "last_docked": None}
    threat = signal_threat(evs, sys_, name, picked, key) if sys_ == here else None
    uss = uss_type(key)
    if threat is not None or uss:
        return dict(base, kind="signal", threat=threat, **({"uss": uss} if uss in dict(USS_TYPES) else {}))
    # T1: a drop there with a MarketID; T6: a station or carrier of that exact
    # name among the signals found here (a carrier's name has no type in it)
    typ = fss_station(evs, sys_, name) if sys_ == here else None
    if mid is not None or typ:
        return dict(base, kind="station", type=typ, **({"market_id": mid} if mid is not None else {}))
    # T2: Status.json's Body is the PARENT body of a site, a settlement, a
    # beacon, a RES, a USS or a carrier - a body only when the names agree
    row = _body(db, sys_, body_id) if sys_ == here else None
    named = row["name"] if row is not None else None      # a row may have no name yet: keep the id
    at = {"body": named} if named else {"body_id": body_id or None}
    if construction_site(name) or construction_site(key):
        return dict(base, kind="construction", **at)
    if CALLSIGN.search(str(name or "")):
        return dict(base, kind="place", type="carrier", **at)      # T6: "carrier?"
    if named and str(named).lower() == str(name).lower():
        return dict(base, kind="body", body=named, dist_ls=row["arrival_ls"])
    if sys_ != here and not body_id and not pad:
        return None
    return dict(base, kind="place", **at)


def construction_site(name: Any) -> bool:
    """T2: a colonisation construction site, by its key or its localised name."""
    s = str(name or "")
    return s.startswith(CONSTRUCTION_KEY) or "construction site" in s.lower()


# ------------------------------------------------------------ jump target
def _hop(live: Dict[str, Any], name: Any) -> Dict[str, Any]:
    tg = live.get("target") or {}
    if tg.get("name") == name:
        hop = next((h for h in live.get("navroute") or [] if h.get("name") == name), {})
        return dict(hop, id64=tg.get("id64") or hop.get("id64"))
    return next((h for h in live.get("navroute") or [] if h.get("name") == name), {})


def _dist(a: Any, b: Any) -> Optional[float]:
    try:
        return round(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)) ** 0.5, 2)
    except (TypeError, ValueError):
        return None


def _knowledge(db: Any, fid: Any, id64: Any, name: Any) -> Dict[str, Any]:
    """Visited before (when), bodies known, bodies discovered by the commander."""
    if db is None:
        return {}
    try:
        row = db.system_by_id64(int(id64)) if id64 else None
        if row is None and name:
            row = db.system_by_name(str(name))
        row = db.system_for(row, fid)
        if row is None:
            return {"visited": False}
        sid = row["id64"]
        bodies = [b for b in db.bodies_for(int(sid), fid) if b["kind"] in BODY_KINDS] if sid else []
    except Exception:
        return {}
    return {"visited": bool(row["visited"]), "visited_ts": parse_ts(row["visited_ts"]) if row["visited"] else None,
            "body_count": row["body_count"], "bodies": len(bodies),
            "first": sum(1 for b in bodies if b["scanned"] and b["was_discovered"] == 0)}


def jump_block(jump: Optional[Dict[str, Any]], live: Dict[str, Any], db: Any = None,
               fid: Any = None, known: Any = None) -> Optional[Dict[str, Any]]:
    """JUMP TARGET: the NEXT JUMP page's facts (flowdisplay.page_jump), the
    distance from the route's StarPos where the database has no position,
    and what the commander knows of the system (`known(id64, name)`, the
    cached _knowledge; without it the database is asked directly)."""
    if not isinstance(jump, dict) or not jump.get("name"):
        return None
    out = {k: jump.get(k) for k in ("name", "ly", "star_class", "scoop", "remaining", "source")}
    hop = _hop(live, jump["name"])
    if out["ly"] is None and hop.get("pos"):
        out["ly"] = _dist((live.get("system") or {}).get("pos"), hop["pos"])
    out["id64"] = hop.get("id64")
    out.update(known(out["id64"], jump["name"]) if known else _knowledge(db, fid, out["id64"], jump["name"]))
    return out


# ------------------------------------------------------------ the page
def _history(app: Any, evs: List[Dict[str, Any]], sig: Any) -> Dict[str, Any]:
    """station_index, rebuilt only when sig changes: the archive's calm revision (no
    mining line names a station), read BEFORE evs were, and the commander."""
    return app.cached("display_stations", sig, lambda: station_index(evs))


def _missions(app: Any, evs: List[Dict[str, Any]], sig: Any, now: float) -> List[Dict[str, Any]]:
    """The open conflict missions: the pass over the archive once per sig (as _history), the
    expiry checked each time (audit 20.12.2026, P-4: a Status.json burst walked every event each time)."""
    every = app.cached("display_missions", sig, lambda: mi.conflict_missions(evs, float("-inf")))
    return [m for m in every if (parse_ts(m.get("expiry")) or float("inf")) > now]


def _known_cached(app: Any, db: Any, fid: Any) -> Any:
    """_knowledge once per system and database state (a Status.json burst
    refetches /api/display many times; the database changes far less)."""
    try:
        mt = db.mtime()
    except Exception:
        mt = None

    def known(id64: Any, name: Any) -> Dict[str, Any]:
        return app.cached("display_target_known", (id64, name, fid, mt), lambda: _knowledge(db, fid, id64, name))
    return known


def page_target(app: Any, live: Dict[str, Any], jump: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """TARGET: {"id", "level": 0, "jump", "ship", "station", "order", "combat", "missions"} - each
    block None when absent; `order` the present ones, newest selection first
    (the times the live state keeps: FSDTarget, the lock, the destination);
    in a fight (in_combat, 19.12.2026) the locked ship always first. `missions`
    the open conflict missions (5.6.0, missions.py), None without any."""
    live = live if isinstance(live, dict) else {}
    rev = None
    try:
        rev = calm_rev(app.archive)       # before the events: one read in between is then only read again
        evs = app.archive.events()
    except Exception:
        evs = []
    try:
        fid = app.fid()
    except Exception:
        fid = None
    db = getattr(app, "db", None)
    st = live.get("status") or {}
    now = time.time()
    try:
        tw = getattr(app.model.plugin(), "threatwarn", None)
    except Exception:
        tw = None
    fight = in_combat(live, now)
    # F9 (5.4): what you know of a station (the docking history, the FSS) comes
    # from the archive - none until it is loaded, the page says "loading"
    wait = loading(getattr(app, "archive", None))
    ms = [] if wait else _missions(app, evs, (rev, fid), now)
    blocks = {"jump": (jump_block(jump, live, db, fid, _known_cached(app, db, fid)),
                       (live.get("target") or {}).get("ts") or live.get("route_ts")),
              "ship": (ship_block(live.get("ship_target"), live, tw, now, ms),
                       float("inf") if fight else (live.get("ship_target") or {}).get("ts")),
              "station": (None if wait else station_block(_history(app, evs, (rev, fid)), evs, live, db),
                          max(st.get("dest_ts") or 0, (live.get("pad") or {}).get("ts") or 0))}
    order = sorted((k for k in ("jump", "ship", "station") if blocks[k][0] is not None),
                   key=lambda k: -(blocks[k][1] or 0))
    out: Dict[str, Any] = {"id": "target", "level": 0, "order": order, "combat": fight, "missions": ms or None}
    out.update({k: v[0] for k, v in blocks.items()})
    if wait and ((st.get("destination") or {}).get("name") or (live.get("pad") or {}).get("station")):
        out["archive"] = LOADING          # a destination or station picked: its block follows
    return out


# ------------------------------------------------------------ plain lines
def _pct(v: Any) -> str:
    return "–" if v is None else "%d" % round(float(v) * 100)


# a line: (state, message) - linemsg gives the English text and the message for the display language
_Line = Tuple[str, Dict[str, Any]]


def _lines_jump(j: Dict[str, Any]) -> List[_Line]:
    m = linemsg.msg
    parts = [m("JUMP TARGET"), m("{name}", name=j["name"]),
             m("{ly} ly", ly=round(float(j["ly"]), 1) if j.get("ly") is not None else "–"),
             m("star {star}", star=j.get("star_class") or "?")]
    if j.get("scoop"):
        parts.append(m("scoopable"))
    if j.get("remaining"):
        parts.append(m("{n} jump left" if j["remaining"] == 1 else "{n} jumps left", n=j["remaining"]))
    out = [("active", linemsg.join(parts))]
    if j.get("visited") is not None:
        seen = m("Visited {day}", day=_day(j.get("visited_ts"))) if j.get("visited") else m("Not visited yet")
        out.append(("done" if j.get("visited") else "open", linemsg.join([
            seen, m("{n} bodies known", n=int(j.get("bodies") or 0)),
            m("{first} discovered by you", first=int(j.get("first") or 0))])))
    return out


def _lines_ship(sh: Dict[str, Any]) -> List[_Line]:
    m = linemsg.msg
    who = m("{pilot} ({kind})", pilot=sh.get("pilot") or "?", kind=sh["kind"].upper()) if sh.get("kind") \
        else m("{pilot}", pilot=sh.get("pilot") or "?")
    bits = [m("SHIP"), m("{ship}", ship=sh["ship"]), who]
    bits += [m("{%s}" % k, **{k: str(sh[k])}) for k in ("rank", "legal", "faction", "power") if sh.get(k)]
    out = [("warn" if sh.get("legal") in LEGAL_BAD else "active", linemsg.join(bits))]
    if sh.get("shield") is not None or sh.get("hull") is not None:
        out.append(("open", linemsg.join([m("Shield {shield} %", shield=_pct(sh.get("shield"))),
                                          m("hull {hull} %", hull=_pct(sh.get("hull"))),
                                          m("scan {n}/3", n=sh.get("stage") or 0)])))
    money = [("bounty", sh.get("bounty"))] + [(dict(FINES)[f["key"]], f["value"]) for f in sh.get("fines") or []]
    out += [("open", m("{word} {cr} Cr", word=word, cr="{:,}".format(int(v)))) for word, v in money if v]
    out += [("open", m(txt)) for txt in targetmods.line_texts(sh.get("modules") or {})]
    return out


def _station_bits(st: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Name, kind or type, the body (a place AT its parent body, T2), distance, threat."""
    m = linemsg.msg
    kind = dict(STATION_TYPES).get(st.get("type"), st.get("type"))
    name = dict(USS_TYPES).get(st.get("uss")) or st.get("name") or "?"
    bits = [m("{name}", name=str(name))] + ([m("construction site")] if st.get("kind") == "construction" else [])
    if kind:
        bits.append(m("{kind}", kind=str(kind)))
    if st.get("body"):
        bits.append(m("place at {body}" if st.get("kind") in PLACES else "{body}", body=st["body"]))
    if st.get("body_id") is not None:
        bits.append(m("body {n}", n=st["body_id"]))
    if st.get("dist_ls") is not None:
        bits.append(m("{ls} LS", ls=round(float(st["dist_ls"]))))
    if st.get("threat") is not None:
        bits.append(m("threat {threat}", threat=st["threat"]))
    return bits


def _lines_station(st: Dict[str, Any]) -> List[_Line]:
    m = linemsg.msg
    head = m("STATION") if st.get("kind") in ("station", "settlement") else m("DESTINATION")
    out = [("active", linemsg.join([head] + _station_bits(st)))]
    if st.get("pad"):
        out.append(("active", m("Pad {pad}", pad=st["pad"].get("pad"))))
    if st.get("last_docked"):
        out.append(("done", m("Last docked {day}", day=_day(st["last_docked"]))))
    elif not st.get("known") and st.get("kind") in ("place", "station", "construction"):
        out.append(("na", m("Details after the first docking.")))
    return out


def _day(ts: Any) -> str:
    try:
        return time.strftime("%Y-%m-%d", time.gmtime(float(ts)))
    except (TypeError, ValueError, OverflowError, OSError):
        return "?"


def _lines_missions(ms: List[Dict[str, Any]]) -> List[_Line]:
    """5.6.0: one line per open conflict mission; a done one says where it is handed in."""
    m = linemsg.msg
    out: List[_Line] = []
    for x in ms:
        if x.get("done"):
            out.append(("warn", linemsg.join([m("MISSION DONE"), m("{name}", name=str(x.get("name") or "?")),
                                              m("hand in at {station}, {system}", station=str(x.get("station") or "?"),
                                                system=str(x.get("system") or "?"))])))
        else:
            out.append(("open", linemsg.join([m("MISSION"), m("{name}", name=str(x.get("name") or "?")),
                                              m("for {who} · against {enemy}", who=str(x.get("for") or "?"),
                                                enemy=str(x.get("against") or "?"))])))
    return out


def msg_lines(page: Dict[str, Any]) -> List[Tuple[str, str, Dict[str, Any]]]:
    """The page as plain (state, text, message) lines, newest block first (5.4.0: linemsg), then the
    open conflict missions (5.6.0)."""
    fn = {"jump": _lines_jump, "ship": _lines_ship, "station": _lines_station}
    out: List[_Line] = []
    for k in page.get("order") or []:
        if page.get(k):
            out += fn[k](page[k])
    out += _lines_missions(page.get("missions") or [])
    return [linemsg.line(state, m) for state, m in out or [("na", linemsg.msg("Nothing selected."))]]


def lines(page: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The page as plain (state, text) lines, newest block first."""
    return [(state, text) for state, text, _m in msg_lines(page)]


__all__ = ["page_target", "lines", "msg_lines", "SERVICES", "FINES", "STATION_TYPES", "USS_TYPES"]
