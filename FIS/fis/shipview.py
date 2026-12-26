# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
SHIP and CARRIER: what the views show, prepared for a glance.

SHIP is organised the way the people on a fighter's deck look at it:

  annunciator  an aircraft-style warning panel, three levels - WARNING (red,
               act now), CAUTION (amber, needs attention), ADVISORY (cyan,
               a state you set: lights, night vision, gear ...). Every lamp
               has a fixed place, dark when off, so a glance shows what changed
  engineer     integrity and on/off of every module by slot group, power draw
               per priority against the power plant, pips, ammunition,
               engineering, a short damage and function report
  logistics    cargo by commodity, capacity, limpets, fuel, ship locker

CARRIER reads like a navy ship's sheet: identity, position and orders,
tritium and range, hold usage, finances, services - and for the CAG the air
wing: every ship in the hangar with its role ratings.

Only what the game's files hold. Module health and ammunition are snapshots
(the game writes them when you dock, outfit or log in), marked with their time.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional, Tuple

from . import fleet as fl
from . import powerplant
from .live import parse_ts

# Status.json Flags / Flags2 bits used by the panel
F = {"docked": 0, "landed": 1, "gear": 2, "shields": 3, "supercruise": 4, "fa_off": 5,
     "hardpoints": 6, "wing": 7, "lights": 8, "scoop": 9, "silent": 10, "scooping": 11,
     "mass_locked": 16, "fsd_charging": 17, "fsd_cooldown": 18, "low_fuel": 19,
     "overheating": 20, "danger": 22, "interdicted": 23, "in_ship": 24, "in_fighter": 25,
     "in_srv": 26, "analysis": 27, "night_vision": 28}
F2 = {"on_foot": 0, "low_oxygen": 6, "low_health": 7, "hyperdrive_charging": 19, "sc_assist": 21}

RECENT_S = 120          # a heat warning / shutdown counts this long
MODULE_CAUTION = 0.80   # integrity below this: caution
MODULE_WARNING = 0.50
HULL_CAUTION = 0.80
HULL_WARNING = 0.50

# the panel: (key, level) in fixed order - the browser words and places them
PANEL = [
    ("hull_crit", "warning"), ("life_support", "warning"), ("overheat", "warning"), ("fuel_crit", "warning"),
    ("danger", "warning"), ("interdicted", "warning"), ("canopy", "warning"),
    ("shutdown", "warning"), ("oxygen", "warning"),
    ("shields_down", "caution"), ("hull", "caution"), ("module_dmg", "caution"),
    ("module_off", "caution"), ("ammo", "caution"), ("low_fuel", "caution"),
    ("heat", "caution"), ("silent", "caution"), ("fa_off", "caution"),
    ("lights", "advisory"), ("night_vision", "advisory"), ("gear", "advisory"),
    ("scoop", "advisory"), ("hardpoints", "advisory"), ("supercruise", "advisory"),
    ("scooping", "advisory"), ("fsd_charging", "advisory"), ("fsd_cooldown", "advisory"),
    ("mass_locked", "advisory"), ("analysis", "advisory"), ("docked", "advisory"),
    ("landed", "advisory"), ("autodock", "advisory"), ("sc_assist", "advisory"),     # 5.4.0: A1, SC ASSIST
]


def _bit(v: int, n: int) -> bool:
    return bool((v or 0) >> n & 1)


def _read_json(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _ammo_full(archive: fl.Archive) -> Dict[tuple, int]:
    """Full ammunition per (slot, weapon): the most ever seen in a fitting."""
    full: Dict[tuple, int] = {}
    for e in archive.events():
        if e["event"] != "Loadout":
            continue
        for m in e.get("Modules") or []:
            n = (m.get("AmmoInClip") or 0) + (m.get("AmmoInHopper") or 0)
            if n:
                k = (m.get("Slot"), m.get("Item"))
                full[k] = max(full.get(k, 0), n)
    return full


def ship_task(archive: Optional[fl.Archive], lo: Dict[str, Any]) -> Dict[str, Any]:
    """5.6: what the ship is made for - the ratings of its fitting as in AIR
    WING, and what the role check misses for the task it is best at. No
    archive (F9: the journals are still read) = without the vehicles launched."""
    from . import rolecheck
    ships = archive.fleet()["ships"] if archive is not None else []
    me = next((s for s in ships if s.get("id") == lo.get("ShipID")), {})
    rating = fl.rate_loadout(lo, me.get("vehicles"))
    res = rolecheck.check_ship(lo, None)["roles"].get(rating["primary"] or "", [])
    return dict(rating, missing=[{"id": c["id"], "level": c["level"]} for c in res if c["status"] == "missing"])


def build_shipstatus(live: Dict[str, Any], archive: fl.Archive, journal_dir: str, db: Any = None,
                     now: Optional[float] = None, lost_hidden: Any = None,
                     unsold_limits: Optional[Dict[str, int]] = None,
                     value_since: Optional[float] = None,
                     sold_marks: Optional[Dict[str, float]] = None, loading: bool = False) -> Dict[str, Any]:
    """The SHIP view: status, modules, fuel, data at risk (with the own
    limits and the commander's SM1 sold marks), cargo, ships lost or hidden.
    loading (F9, 5.4): the archive is still read - jumponium, hazards and
    unsold data (with the ships lost) are None until it is loaded."""
    now = time.time() if now is None else now
    st = live.get("status") or {}
    flags, flags2 = int(st.get("flags") or 0), int(st.get("flags2") or 0)
    lo = live.get("loadout") or archive.current_loadout()
    ship = live.get("ship") or {}
    alerts = live.get("alerts") or []
    out: Dict[str, Any] = {"generated": now, "status_ts": st.get("ts")}
    if not lo:
        out["empty"] = True
        return out

    names = archive.ship_names(archive.events())
    hull = _hull(ship, lo)
    out["ship"] = {"type": names.get((lo.get("Ship") or "").lower(),
                                     (lo.get("Ship") or "").replace("_", " ").title()),
                   "name": lo.get("ShipName"), "ident": lo.get("ShipIdent"), "size": fl.ship_size(lo.get("Ship")),
                   "hull": hull, "rebuy": lo.get("Rebuy"),
                   "value": (lo.get("HullValue") or 0) + (lo.get("ModulesValue") or 0),
                   "max_jump": lo.get("MaxJumpRange"), "mass": lo.get("UnladenMass"),
                   "cargo_cap": lo.get("CargoCapacity"), "loadout_ts": parse_ts(lo.get("timestamp"))}
    out["ship"].update(hull_state(ship, lo, out["ship"]["loadout_ts"]))
    out["ship"]["task"] = ship_task(None if loading else archive, lo)
    out["ship"]["modules_old"] = modules_old(ship, out["ship"]["loadout_ts"])

    # ---------------------------------------------------------- modules
    info, groups, capacity, allm, draw = _module_state(lo, archive, journal_dir, st, flags)
    out["ship"]["ammo_old"] = ammo_now(allm, ship, out["ship"]["loadout_ts"])
    by_prio = []
    for p in range(1, 6):
        by_prio.append(round(sum(x["power"] or 0.0 for x in allm if x["priority"] <= p), 2))
    out["modules"] = groups
    pips = st.get("pips") or [None, None, None]
    out["power"] = {"draw": round(draw, 2), "capacity": capacity,
                    "load_pct": round(100.0 * draw / capacity) if capacity else None,
                    "by_priority": by_prio,
                    "pips": [p / 2.0 if p is not None else None for p in pips],
                    "source_ts": parse_ts(info.get("timestamp"))}

    # ---------------------------------------------------------- report
    rep = _ship_report(allm, alerts, capacity, draw)
    out["report"] = rep["report"]
    out["integrity"] = {"min": min((x["health"] for x in allm if x["health"] is not None), default=None),
                        "damaged": len(rep["damaged"]), "off": len(rep["off"]), "modules": len(allm)}

    # ---------------------------------------------------------- panel
    panel = _panel_now(live, st, flags, flags2, hull, alerts, rep, lo, info, now)
    master = "warning" if any(p["on"] for p in panel if p["level"] == "warning") else (
        "caution" if any(p["on"] for p in panel if p["level"] == "caution") else "normal")
    out["panel"] = panel
    out["master"] = master
    out["live"] = bool(st)
    out["pad"] = live.get("pad")             # PoC B3: the pad granted, until down

    # ---------------------------------------------------------- logistics
    from . import hazards, materials
    here = (live.get("system") or {}).get("pos")
    out["jumponium"] = None if loading else materials.build_jumponium(archive, db, here)
    out["hazards"] = None if loading else hazards.build_hazards(archive, now=now, encounters=_encounters(live, now))
    out["logistics"] = _ship_logistics(live, st, lo, ship, journal_dir, archive.events())
    out["target"] = build_target(live, db)
    out["unsold"] = None if loading else _unsold(archive, unsold_limits, value_since, sold_marks)
    if out["unsold"] is not None and db is not None and hasattr(db, "lost_summary"):
        try:
            # where data went down with the ship and is not redone yet - all
            # of it, without what the commander hid from the list (SHIP ->
            # LOST DATA), with the distance from here
            from . import losthidden
            fid = archive.commander()[0]
            hid = lost_hidden.get(fid) if lost_hidden is not None else []
            vis, n_hid = losthidden.apply(db.lost_summary(fid), hid, (live.get("system") or {}).get("pos"))
            out["unsold"] = dict(out["unsold"], lost_systems=vis, lost_hidden=n_hid,
                                 lost_caps=list(losthidden.CAPS_LY))
        except Exception:
            pass
    return out


def _encounters(live: Dict[str, Any], now: float) -> Optional[List[Dict[str, Any]]]:
    """The closed attacks for the HAZARD LOG (threat warning, in memory); None without the plugin's module."""
    from .model import plugin
    tw = getattr(plugin(), "threatwarn", None)
    if tw is None:
        return None
    return tw.history(live.get("threat"), now)


def build_panel(live: Dict[str, Any], archive: fl.Archive, journal_dir: str,
                now: Optional[float] = None) -> Dict[str, Any]:
    """5.4.0: the annunciator alone, for the cockpit display's LAMPS page -
    the same lamps as build_shipstatus, without the rest of the sheet.
    {"panel": [{key, level, on, probable?, why?}], "live": Status.json read}."""
    now = time.time() if now is None else now
    st = live.get("status") or {}
    flags, flags2 = int(st.get("flags") or 0), int(st.get("flags2") or 0)
    lo = live.get("loadout") or archive.current_loadout() or {}
    alerts = live.get("alerts") or []
    info, _, capacity, allm, draw = (_module_state(lo, archive, journal_dir, st, flags) if lo
                                     else ({}, {}, None, [], 0.0))
    ammo_now(allm, live.get("ship") or {}, parse_ts(lo.get("timestamp")))
    rep = _ship_report(allm, alerts, capacity, draw)
    panel = _panel_now(live, st, flags, flags2, _hull(live.get("ship") or {}, lo), alerts, rep, lo, info, now)
    return {"panel": panel, "live": bool(st)}


# the steps build_shipstatus and build_panel share, so their lamps cannot drift apart
def _hull(ship: Dict[str, Any], lo: Dict[str, Any]) -> Any:
    """The hull: the live one, else the Loadout's."""
    return ship.get("hull") if ship.get("hull") is not None else lo.get("HullHealth")


def hull_state(ship: Dict[str, Any], lo: Dict[str, Any], loadout_ts: Optional[float]) -> Dict[str, Any]:
    """The hull with its age (19.12.2026): the value, when the game wrote it and from what (loadout, damage,
    repair), and hull_old when shields went down or limpets repaired since - then it is only the last known one."""
    if ship.get("hull") is not None:
        hull, ts, src = ship["hull"], ship.get("hull_ts"), ship.get("hull_src") or "loadout"
    else:
        hull, ts, src = lo.get("HullHealth"), loadout_ts, "loadout"
    harm = ship.get("harm_ts")
    return {"hull": hull, "hull_ts": ts, "hull_src": src, "hull_old": bool(harm and (ts is None or harm > ts))}


def modules_old(ship: Dict[str, Any], loadout_ts: Optional[float]) -> bool:
    """Module health comes from the last Loadout only: has a fight or a repair happened since?"""
    since = max((t for t in (ship.get("harm_ts"), ship.get("repair_ts")) if t), default=None)
    return bool(since and (loadout_ts is None or since > loadout_ts))


# Which weapons an ammunition synthesis refills (recipe without grade -> item key starts). From the
# commander's own journals 19.12.2026: "Ammo" for the multi-cannons, "Cannon Ammo" with fragment cannons
# (hpt_slugshot) and no cannon fitted. An unknown recipe refills nothing.
SYNTH_AMMO = {"ammo": ("hpt_multicannon",), "cannon ammo": ("hpt_cannon", "hpt_slugshot")}


def _synth_ts(item: Any, synth: Dict[str, Any]) -> Optional[float]:
    """The last synthesis that refilled this weapon, or None."""
    it = str(item or "").lower()
    hits = [t for recipe, t in synth.items() if t and any(it.startswith(p) for p in SYNTH_AMMO.get(recipe, ()))]
    return max(hits) if hits else None


def ammo_now(allm: List[Dict[str, Any]], ship: Dict[str, Any], loadout_ts: Optional[float]) -> bool:
    """Ammunition as it stands now (19.12.2026). The Loadout's count is from login or outfitting; a BuyAmmo
    since fills every weapon whose full load we know, an ammunition synthesis the weapons it feeds; a kill
    or an attack after that makes the count an upper bound (the game writes no event for a shot). Changes
    allm in place; True when shots followed a weapon's reading."""
    rearm, fire = ship.get("rearm_ts"), ship.get("fire_ts")
    synth = ship.get("synth") or {}
    old = False
    for x in allm:
        if x.get("ammo") is None:
            continue
        ref = loadout_ts
        for src, t in (("rearm", rearm), ("synthesis", _synth_ts(x.get("item"), synth))):
            if t and (ref is None or t > ref):
                ref = t
                if x.get("ammo_full"):
                    x.update(ammo=x["ammo_full"], ammo_pct=100, ammo_src=src)
        if fire and (ref is None or fire > ref):
            x["ammo_old"] = old = True
    return old


def _module_state(lo: Dict[str, Any], archive: fl.Archive, journal_dir: str, st: Dict[str, Any], flags: int
                  ) -> Tuple[Dict[str, Any], Dict[str, List[Dict[str, Any]]], Optional[float],
                             List[Dict[str, Any]], float]:
    """ModulesInfo.json, the modules by group, the power plant's capacity,
    all modules in one list and their power draw."""
    info = _read_json(os.path.join(journal_dir, "ModulesInfo.json")) or {}
    groups, capacity = _ship_modules(lo, info, archive, flying=_flying(st, flags))
    allm = [x for g in groups.values() for x in g]
    return info, groups, capacity, allm, sum(x["power"] or 0.0 for x in allm)


def _panel_now(live: Dict[str, Any], st: Dict[str, Any], flags: int, flags2: int, hull: Any,
               alerts: List[Dict[str, Any]], rep: Dict[str, Any], lo: Dict[str, Any], info: Dict[str, Any],
               now: float) -> List[Dict[str, Any]]:
    """The annunciator's lamps, life support included."""
    panel = _ship_panel(live, st, flags, flags2, hull, alerts, rep, now)
    _life_support(panel, flags, lo, info, alerts, now, fight=_in_fight(live, now))
    _info_lamps(panel, live, lo, flags2)
    return panel


def _info_lamps(panel: List[Dict[str, Any]], live: Dict[str, Any], lo: Dict[str, Any], flags2: int) -> None:
    """5.4.0: AUTODOCK (A1) - a docking computer fitted and on, and the
    game's docking-computer music the latest track (live.music: a Docked,
    an Undocked or another track ends it; the computer takes over once
    docking is granted and the throttle is at 0); FSD CHARGING's detail -
    a jump (Flags2 bit 19, hyperdrive charging) or supercruise."""
    for p in panel:
        if p["key"] == "autodock":
            p["on"] = live.get("music") == "DockingComputer" and _docking_computer(lo)
        elif p["key"] == "fsd_charging" and p["on"]:
            p["detail"] = "jump" if _bit(flags2, F2["hyperdrive_charging"]) else "sc"


def _docking_computer(lo: Dict[str, Any]) -> bool:
    """A docking computer (any variant: int_dockingcomputer...) fitted and on (no On: on,
    as _ship_modules reads it)."""
    return any(str(m.get("Item") or "").lower().startswith("int_dockingcomputer") and m.get("On", True)
               for m in (lo or {}).get("Modules") or [] if isinstance(m, dict))


def _flying(st: Dict[str, Any], flags: int) -> bool:
    """In the ship and neither docked nor landed, by Status.json."""
    return bool(st) and _bit(flags, 24) and not _bit(flags, 0) and not _bit(flags, 1)


def _ship_modules(lo: Dict[str, Any], info: Dict[str, Any], archive: fl.Archive, flying: bool = False
                  ) -> Tuple[Dict[str, List[Dict[str, Any]]], Optional[float]]:
    """The modules by group with power, engineering and ammunition, and the
    power plant's capacity.

    The game writes a Loadout with the thrusters off when the SRV docks on
    the ground, and none after Liftoff; while the ship flies its thrusters
    are on, whatever that older Loadout says."""
    # by slot and module: ModulesInfo.json can still be the previous ship's after a swap
    power = {(m.get("Slot"), str(m.get("Item") or "").lower()): m for m in info.get("Modules") or []}
    ammo_full = archive.ammo_full() if hasattr(archive, "ammo_full") else _ammo_full(archive)
    groups: Dict[str, List[Dict[str, Any]]] = {"hardpoints": [], "utility": [], "core": [], "optional": []}
    capacity = None
    for m in lo.get("Modules") or []:
        g = fl.slot_group(m.get("Slot"))
        if g == "cosmetic":
            continue
        eng = m.get("Engineering") or {}
        mods = {x.get("Label"): x.get("Value") for x in eng.get("Modifiers") or []}
        if m.get("Slot") == "PowerPlant":   # engineered value, else the stock one
            capacity = float(mods["PowerCapacity"]) if mods.get("PowerCapacity") else powerplant.stock_capacity(
                m.get("Item"))
        pw = power.get((m.get("Slot"), str(m.get("Item") or "").lower())) or {}
        on = m.get("On", True)
        if flying and m.get("Slot") == "MainEngines":
            on = True
        item = {"slot": m.get("Slot"), "item": str(m.get("Item") or "").lower(), "size": fl.slot_size(m.get("Slot")),
                "name": fl.module_name(m.get("Item")), "on": on,
                "priority": (pw.get("Priority", m.get("Priority")) or 0) + 1,
                "health": m.get("Health"), "power": pw.get("Power"),
                "eng": ("%s G%s" % (eng.get("BlueprintName", "").split("_")[-1], eng.get("Level"))
                        if eng else None),
                "experimental": eng.get("ExperimentalEffect_Localised") if eng else None}
        if m.get("AmmoInClip") is not None or m.get("AmmoInHopper") is not None:
            n = (m.get("AmmoInClip") or 0) + (m.get("AmmoInHopper") or 0)
            full = ammo_full.get((m.get("Slot"), m.get("Item")))
            item["ammo"] = n
            item["ammo_full"] = full
            item["ammo_pct"] = round(100.0 * n / full) if full else None
        groups[g].append(item)
    return groups, capacity


def _ship_report(allm: List[Dict[str, Any]], alerts: List[Dict[str, Any]], capacity: Optional[float],
                 draw: float) -> Dict[str, Any]:
    """Damaged, switched off, empty or low modules, AFMU repairs, power over capacity."""
    damaged = sorted([x for x in allm if x["health"] is not None and x["health"] < MODULE_CAUTION],
                     key=lambda x: x["health"])
    off = [x for x in allm if x["on"] is False]
    empty = [x for x in allm if x.get("ammo") == 0]
    lowammo = [x for x in allm if x.get("ammo_pct") is not None and 0 < x["ammo_pct"] < 25]
    report = []
    for x in damaged:
        report.append({"level": "warning" if x["health"] < MODULE_WARNING else "caution",
                       "key": "module_damaged", "what": x["name"], "value": round(x["health"] * 100)})
    for x in off:
        report.append({"level": "caution", "key": "module_off", "what": x["name"]})
    for x in empty:
        report.append({"level": "caution", "key": "ammo_empty", "what": x["name"]})
    for x in lowammo:
        report.append({"level": "caution", "key": "ammo_low", "what": x["name"], "value": x["ammo_pct"]})
    for a in alerts[-8:]:
        if a.get("event") == "AfmuRepairs":
            report.append({"level": "advisory", "key": "afmu",
                           "what": fl.readable_module(a.get("module"), a.get("module_key")),
                           "value": round((a.get("health") or 0) * 100), "ts": a.get("ts")})
    if capacity and draw > capacity:
        report.append({"level": "caution", "key": "power_over", "value": round(100 * draw / capacity)})
    return {"report": report, "damaged": damaged, "off": off, "empty": empty, "lowammo": lowammo}


def _in_fight(live: Dict[str, Any], now: float) -> bool:
    """19.12.2026: combat music, or shot at within a minute - DANGER is then lit by the fight."""
    hit = (live.get("combat_hits") or {}).get("attacked")
    return str(live.get("music") or "").startswith("Combat") or (hit is not None and 0 <= now - hit <= 60)


def _life_support(panel: List[Dict[str, Any]], flags: int, lo: Dict[str, Any], info: Dict[str, Any],
                  alerts: List[Dict[str, Any]], now: float, fight: bool = False) -> None:
    """R8: the LIFE SUPPORT lamp (with "?" while only probable) and why
    DANGER is lit - from the plugin's lifesupport.judge, which the overlay
    asks too. Without that plugin module the lamp stays dark."""
    from .model import _optional
    ls = _optional("lifesupport")
    lo_ts = parse_ts(lo.get("timestamp"))
    verdict = None
    if ls is not None:
        since = lo_ts or 0.0
        service = [(a.get("ts"), a.get("event"), a.get("module_key"), a.get("full")) for a in alerts
                   if a.get("event") in ("ModuleInfo", "AfmuRepairs") and (a.get("ts") or 0) >= since]
        try:
            verdict = ls.judge(flags, lo, info, service, now, lo_ts, parse_ts(info.get("timestamp")), fight=fight)
        except Exception:
            verdict = None
    for p in panel:
        if p["key"] == "life_support":
            p["on"] = bool(verdict)
            if verdict:
                p["probable"] = verdict["state"] == "probable"
        elif p["key"] == "danger" and p["on"]:
            p["why"] = ("life_support" if verdict else "overheat" if _bit(flags, F["overheating"])
                        else "interdicted" if _bit(flags, F["interdicted"]) else None)


def _ship_panel(live: Dict[str, Any], st: Dict[str, Any], flags: int, flags2: int, hull: Any,
                alerts: List[Dict[str, Any]], rep: Dict[str, Any], now: float) -> List[Dict[str, Any]]:
    """The warning panel's lamps."""
    def recent(ev: str) -> bool:
        return any(a.get("event") == ev and now - (a.get("ts") or 0) <= RECENT_S for a in alerts)

    in_ship = _bit(flags, F["in_ship"]) or not (_bit(flags, F["in_srv"]) or _bit(flags2, F2["on_foot"]))
    parked = _bit(flags, F["docked"]) or _bit(flags, F["landed"])
    fuel_w = (live.get("fuel_warning") or "")
    lamps = {
        "hull_crit": hull is not None and hull < HULL_WARNING,
        "overheat": _bit(flags, F["overheating"]),
        "fuel_crit": bool(fuel_w) and "critical" in fuel_w.lower(),
        "danger": _bit(flags, F["danger"]),
        "interdicted": _bit(flags, F["interdicted"]),
        "canopy": any(a.get("event") == "CockpitBreached" for a in alerts),
        "shutdown": recent("SystemsShutdown"),
        "oxygen": _bit(flags2, F2["low_oxygen"]),
        "shields_down": bool(st) and in_ship and not parked and not _bit(flags, F["shields"]),
        "hull": hull is not None and HULL_WARNING <= hull < HULL_CAUTION,
        "module_dmg": bool(rep["damaged"]),
        "module_off": bool(rep["off"]),
        "ammo": bool(rep["empty"] or rep["lowammo"]),
        "low_fuel": _bit(flags, F["low_fuel"]),
        "heat": recent("HeatWarning") or recent("HeatDamage"),
        "silent": _bit(flags, F["silent"]),
        "fa_off": _bit(flags, F["fa_off"]),
        "sc_assist": _bit(flags2, F2["sc_assist"]),       # 5.4.0: supercruise assist engaged
    }
    for k in ("lights", "night_vision", "gear", "scoop", "hardpoints", "supercruise", "scooping",
              "fsd_charging", "fsd_cooldown", "mass_locked", "analysis", "docked", "landed"):
        lamps[k] = _bit(flags, F[k])
    if lamps["supercruise"]:
        # L1 (live flight 11.12.): in supercruise the game sets bit 6 when the
        # DSS or another analysis tool is selected - no weapons are out there
        lamps["hardpoints"] = False
    return [{"key": k, "level": lv, "on": bool(lamps.get(k))} for k, lv in PANEL]


def _ship_logistics(live: Dict[str, Any], st: Dict[str, Any], lo: Dict[str, Any], ship: Dict[str, Any],
                    journal_dir: str, evs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Cargo, limpets, fuel, the ship locker, the balance."""
    from .mining import ship_hold
    cargo = _read_json(os.path.join(journal_dir, "Cargo.json")) or {}
    held, count = ship_hold(cargo, evs)                 # 22.12.2026: out in the SRV the hold read empty
    inv = [{"name": c.get("Name_Localised") or (c.get("Name") or "").capitalize(),
            "key": c.get("Name"), "count": c.get("Count") or 0, "stolen": bool(c.get("Stolen")),
            "mission": bool(c.get("MissionID"))}
           for c in held]
    inv.sort(key=lambda c: -c["count"])
    used = max(count or 0, sum(c["count"] for c in inv))
    limpets = sum(c["count"] for c in inv if (c["key"] or "").lower() == "drones")
    locker = _read_json(os.path.join(journal_dir, "ShipLocker.json")) or {}
    fuel = live.get("fuel") or {}
    jumps = None
    try:                                     # B-24: jumps until the tank is empty
        from . import forecast
        from .model import _fuel_state
        jumps = forecast.jumps(_fuel_state(live)) if ship.get("fuel_capacity") else None
    except Exception:
        jumps = None
    return {
        "cargo": inv, "used": used, "capacity": lo.get("CargoCapacity"),
        "free": (lo.get("CargoCapacity") or 0) - used if lo.get("CargoCapacity") is not None else None,
        "limpets": limpets, "cargo_ts": parse_ts(cargo.get("timestamp")),
        "fuel": {"main": fuel.get("main"), "reservoir": fuel.get("reservoir"),
                 "capacity": ship.get("fuel_capacity"), "reserve_cap": ship.get("reserve_capacity"),
                 "jumps": jumps},
        "locker": {k: sum(i.get("Count") or 0 for i in locker.get(k) or [])
                   for k in ("Items", "Components", "Consumables", "Data")},
        "balance": st.get("balance"),
    }


_UNSOLD_CACHE: Dict[str, Any] = {"key": None, "val": None}


def _bodyvalue() -> Any:
    """The plugin's bodyvalue module (B6), None when the plugin cannot be
    loaded (then the exploration data is only counted)."""
    try:
        from .model import plugin
        return getattr(plugin(), "bodyvalue", None)
    except Exception:
        return None


def _unsold(archive: Any, limits: Optional[Dict[str, int]] = None,
            value_since: Optional[float] = None,
            sold_marks: Optional[Dict[str, float]] = None) -> Optional[Dict[str, Any]]:
    """M4, worked out again only when the journals, the commander's limits,
    the value model's reset (B6) or the sold marks (SM1) changed (the SHIP
    sheet asks about once a second)."""
    from . import unsold
    from .fleet import calm_rev
    try:
        archive.refresh()
        key = (id(archive), calm_rev(archive), tuple(sorted((limits or {}).items())), value_since,
               tuple(sorted((sold_marks or {}).items())))
        if key[1] is not None and _UNSOLD_CACHE["key"] == key:
            return _UNSOLD_CACHE["val"]
        from .ledger import unexplained_income
        evs, bv = archive.events(), _bodyvalue()
        val = unsold.build_unsold(evs, archive.organic_values(), limits,
                                  body_value=bv, value_since=value_since, sold_marks=sold_marks,
                                  rises=unexplained_income(evs) if bv else None)    # SM1
        _UNSOLD_CACHE.update(key=key, val=val)
        return val
    except Exception:            # a broken journal line must not cost the sheet
        return None


def build_target(live: Dict[str, Any], db: Any = None) -> Dict[str, Any]:
    """E5: what is selected right now - the destination of Status.json (a
    body, station or signal in this system, or another system), the FSD
    target of the galaxy map and the locked ship (ShipTargeted), read only."""
    st = live.get("status") or {}
    cur = live.get("system") or {}
    dest = st.get("destination") or None
    d_out = None
    if dest and (dest.get("system") or dest.get("name")):
        here = dest.get("system") is not None and dest.get("system") == cur.get("id64")
        d_out = {"name": dest.get("name"), "here": here, "body_id": dest.get("body")}
        if here and dest.get("body") is not None and db is not None:
            try:
                row = db.body(int(cur["id64"]), int(dest["body"]))
            except Exception:
                row = None
            if row is not None:
                d_out["body"] = row["name"]
                d_out["arrival_ls"] = row["arrival_ls"]
        if not here:
            fsd = live.get("target") or {}
            if fsd.get("id64") is not None and fsd.get("id64") == dest.get("system"):
                d_out["system"] = fsd.get("name")
    return {"destination": d_out, "fsd": live.get("target"),
            "ship": live.get("ship_target"), "system": cur.get("name")}


def _ship_tritium(journal_dir: Optional[str]) -> Optional[int]:
    if not journal_dir:
        return None
    cargo = _read_json(os.path.join(journal_dir, "Cargo.json")) or {}
    if cargo.get("Vessel", "Ship") != "Ship":
        return None
    return sum(c.get("Count") or 0 for c in cargo.get("Inventory") or []
               if (c.get("Name") or "").lower() == "tritium")


def _tritium_more(archive: fl.Archive, live: Dict[str, Any], c: Dict[str, Any],
                  journal_dir: Optional[str], now: float, capi_path: Optional[str] = None) -> Dict[str, Any]:
    """B2: what the ship carries and what you mined, in carrier jumps; the
    tritium for the end of the plotted route."""
    from . import galaxy, mining
    tank, load = int(c["fuel"] or 0), c["load"] or 0
    model = (c.get("tritium_model") or {}).get("model")
    per = fl.tritium_for_jump(fl.CARRIER_MAX_JUMP, load, tank, model) or 1
    out: Dict[str, Any] = {"to_full": max(0, fl.CARRIER_TANK - tank)}
    hold = hold_tritium(capi_path, now)
    if hold:
        out["hold"] = hold
        if hold["t"]:
            # tritium in the hold weighs already (it is cargo): as fuel it moves
            # from the load into the tank, jump by jump
            out["with_hold"] = fl.carrier_range(tank + hold["t"], max(0, load - hold["t"]), model=model)
    ship = _ship_tritium(journal_dir)
    if ship is not None:
        out["ship"] = ship
        if ship:
            out["with_ship"] = fl.carrier_range(min(fl.CARRIER_TANK, tank + ship), load, model=model)
    s = mining.session(archive.events(), now)
    if s and s["tritium"]:
        out["mined"] = {"t": s["tritium"], "active": s["active"], "end": s["end"],
                        "jumps": round(s["tritium"] / per, 1),
                        "ly": round(s["tritium"] / per * fl.CARRIER_MAX_JUMP, 0)}
    route = [h for h in live.get("navroute") or [] if h.get("pos")]
    loc = (c.get("location") or {}).get("StarSystem")
    here = galaxy._positions(archive)(loc) if loc else None
    if route and here:
        dest = route[-1]
        ly = sum((a - b) ** 2 for a, b in zip(dest["pos"], here)) ** 0.5
        if ly > 1:
            out["trip"] = dict(fl.carrier_trip(ly, load, tank, model), to=dest.get("name"))
    out["time"] = _jump_times(archive, c, out)
    return out


def _jump_times(archive: fl.Archive, c: Dict[str, Any], out: Dict[str, Any]) -> Dict[str, Any]:
    """5.0 JUMP PLAN: how long the jumps take - countdown learnt from your
    own jumps, cooldown - for the tank's range and the route's end."""
    from . import jumpplan
    tm = jumpplan.timing(archive.own_carrier_events())
    rng = fl.carrier_range(c["fuel"] or 0, c["load"] or 0, model=(c.get("tritium_model") or {}).get("model"))
    n = rng["jumps"] + (1 if rng["ly"] > rng["jumps"] * fl.CARRIER_MAX_JUMP + 1 else 0)
    res = {"timing": tm, "range": jumpplan.trip_time(n, tm)}
    if out.get("trip"):
        res["trip"] = jumpplan.trip_time(out["trip"]["jumps"], tm)
    return res


def _capi_hold(capi_path: Optional[str], now: float) -> Optional[Dict[str, Any]]:
    from . import capi
    d = capi.load(capi_path, now)
    return {k: d[k] for k in ("saved", "age_s", "hold", "hold_total", "tritium", "fuel")} if d else None


def hold_tritium(capi_path: Optional[str], now: float) -> Optional[Dict[str, Any]]:
    """Tritium in the carrier's hold from Frontier's answer stored by the
    plugin, with its age, or None."""
    from . import capi
    d = capi.load(capi_path, now)
    return {"t": d["tritium"], "age_s": d["age_s"], "saved": d["saved"]} if d else None


def visiting_carrier(archive: Any, live: Dict[str, Any], journal_dir: Optional[str],
                     own_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """
    M7: docked at someone else's fleet carrier - what its market buys and
    sells, from Market.json (written when you open the commodity market).
    Only while docked (Status.json), only when the last docking was this
    very market and only with a Market.json opened since, so an old file
    never shows. A hint how you can
    help - tritium for the next jump, trade orders - nothing is sent.
    """
    if not journal_dir or not (int((live.get("status") or {}).get("flags") or 0) & 1):
        return None
    m = _read_json(os.path.join(journal_dir, "Market.json")) or {}
    if m.get("StationType") != "FleetCarrier" or not m.get("MarketID"):
        return None
    if own_id and m.get("MarketID") == own_id:
        return None
    # the docking: a Docked event - or, when the game was loaded on the pad,
    # the Location written with Docked: true. The market must be younger
    # than it, else Market.json is from an earlier visit.
    dock = None
    try:
        dock = next((e for e in reversed(archive.events())
                     if e.get("event") == "Docked"
                     or (e.get("event") == "Location" and e.get("Docked"))), None)
    except Exception:
        dock = None
    if not dock or dock.get("MarketID") != m.get("MarketID"):
        return None
    if (m.get("timestamp") or "") < (dock.get("timestamp") or ""):
        return None
    cargo = _read_json(os.path.join(journal_dir, "Cargo.json")) or {}
    carry = {}
    inv = cargo.get("Inventory") if isinstance(cargo, dict) and cargo.get("Vessel", "Ship") == "Ship" else None
    for c in inv if isinstance(inv, list) else []:
        if isinstance(c, dict):               # a broken entry is skipped, not the whole hint
            carry[(c.get("Name") or "").lower()] = int(c.get("Count") or 0)
    buys, sells = [], []
    for it in m.get("Items") or []:
        key = (it.get("Name") or "").strip("$;").replace("_name", "").lower()
        name = it.get("Name_Localised") or key.capitalize()
        if int(it.get("Demand") or 0) > 0:
            buys.append({"key": key, "name": name, "price": int(it.get("SellPrice") or 0),
                         "demand": int(it.get("Demand") or 0), "carry": carry.get(key, 0)})
        if int(it.get("Stock") or 0) > 0:
            sells.append({"key": key, "name": name, "price": int(it.get("BuyPrice") or 0),
                          "stock": int(it.get("Stock") or 0)})
    buys.sort(key=lambda b: (-(b["carry"] > 0), -(b["key"] == "tritium"), -b["demand"]))
    sells.sort(key=lambda s: -s["stock"])
    return {"callsign": m.get("StationName"), "system": m.get("StarSystem"),
            "access": m.get("CarrierDockingAccess"), "market_ts": m.get("timestamp"),
            "buys": buys, "sells": sells}


def credits_now(archive: fl.Archive, live: Optional[Dict[str, Any]]) -> Optional[int]:
    """RB1: the commander's credits - live from Status.json (Balance), else
    from the last login (LoadGame Credits); None when neither is known."""
    bal = ((live or {}).get("status") or {}).get("balance")
    if bal is not None:
        return int(bal)
    last = None
    for e in archive.events():
        if e["event"] == "LoadGame" and e.get("Credits") is not None:
            last = e["Credits"]
    return int(last) if last is not None else None


def build_carrier(archive: fl.Archive, live: Dict[str, Any],
                  now: Optional[float] = None, journal_dir: Optional[str] = None,
                  capi_path: Optional[str] = None) -> Dict[str, Any]:
    """The CARRIER view: the own carrier, its jumps and hold, the fleet."""
    now = time.time() if now is None else now
    c = archive.carrier()
    fleet = archive.fleet()
    out: Dict[str, Any] = {"generated": now, "fleet": fleet["ships"], "hangar": fleet["hangar"],
                           "credits": credits_now(archive, live)}
    own_id = ((c or {}).get("stats") or {}).get("CarrierID")
    vis = visiting_carrier(archive, live or {}, journal_dir, own_id)
    if vis:
        out["visiting"] = vis
    if not c:
        out["empty"] = True
        return out
    s = c["stats"]
    su = s.get("SpaceUsage") or {}
    fin = s.get("Finance") or {}
    loc = c.get("location") or {}
    learn = c.get("tritium_model") or fl.learn_tritium([])
    rng = fl.carrier_range(c["fuel"] or 0, c["load"] or 0, model=learn["model"])
    up = c.get("upkeep") or {}
    avail = fin.get("AvailableBalance")
    # Frontier's own figure beats the estimate from the balance history
    from . import capi
    capd = capi.load(capi_path, now)
    fup = (capd or {}).get("upkeep")
    per_week = fup["per_week"] if fup and fup.get("per_week") else up.get("per_week")
    weeks = (avail / per_week) if per_week and avail else None
    out.update({
        "ident": {"name": s.get("Name"), "callsign": s.get("Callsign"), "type": s.get("CarrierType"),
                  "access": s.get("DockingAccess"), "notorious": s.get("AllowNotorious"),
                  "decommission": s.get("PendingDecommission"), "stats_ts": parse_ts(s.get("timestamp"))},
        "position": {"system": loc.get("StarSystem"), "body_id": loc.get("BodyID"),
                     "ts": parse_ts(c.get("arrived") or loc.get("timestamp")), "pending": c.get("pending"),
                     "jumps": list(reversed(c.get("jumps") or []))},
        "tritium": {"tank": c["fuel"], "tank_max": fl.CARRIER_TANK, "load": c["load"],
                    "range": rng, "per_max_jump": rng["per_jump"],
                    "formula": "5 + ly x (load + tritium + %d) / %d" % (learn["base"], learn["div"]),
                    "learnt": {k: learn[k] for k in ("learnt", "n", "max_err")},
                    **_tritium_more(archive, live, c, journal_dir, now, capi_path)},
        "space": {"total": su.get("TotalCapacity"), "crew": su.get("Crew"), "cargo": su.get("Cargo"),
                  "reserved": su.get("CargoSpaceReserved"), "ships": su.get("ShipPacks"),
                  "modules": su.get("ModulePacks"), "free": su.get("FreeSpace")},
        "finance": {"balance": fin.get("CarrierBalance"), "reserve": fin.get("ReserveBalance"),
                    "available": avail, "reserve_pct": fin.get("ReservePercent"),
                    "per_week": per_week, "per_week_estimate": up.get("per_week"),
                    "per_week_source": "frontier" if fup and fup.get("per_week") else "estimate",
                    "upkeep": fup, "drift_per_week": up.get("drift_per_week"),
                    "basis_days": up.get("days"), "weeks_left": round(weeks, 1) if weeks else None,
                    "taxes": {k.replace("TaxRate_", ""): v for k, v in fin.items() if k.startswith("TaxRate_")}},
        "capi": _capi_hold(capi_path, now),
        "services": [{"role": x.get("CrewRole"), "active": x.get("Activated"),
                      "enabled": x.get("Enabled"), "crew": x.get("CrewName")}
                     for x in s.get("Crew") or []],
    })
    # CT1: what the carrier buys and sells, and what is still wanted
    from . import carriertrade
    out["trade"] = carriertrade.build_trade(capi_path, archive.events(), own_id, now)
    return out
