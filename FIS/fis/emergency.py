# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
SG4 (5.2.0, user 29.11.2026): emergency checklists (QRH) for FIS > SHIP, and
SG3: the Fuel Rats card when the ship is truly stranded.

Like an airliner's quick reference handbook: one short checklist per common
emergency - fuel low, hull or modules damaged, life support off / canopy
cracked, stranded (no jump left), FSD damaged. The means on board come
first, then a jump to a star, carrier, station or settlement. Each check
carries the answer from our own data, written into its line when asked:

* jumps left and the nearest scoop star (SG2, fuelsafety);
* carriers and stations nearby - the journal and the plugin database first;
  online only on a click, through the gateway (carriers near me, Spansh);
* AFMU on board, switched on, its health and ammunition;
* repair limpets: the controller and the limpets in the hold;
* what can be synthesised from the materials on board - the commander's own
  recipes, plus "Life Support Basic" (iron 2, nickel 1), confirmed in the
  journal on 29.11.2026. No other grade of it was ever seen, none is guessed.

A list is "active" only while its emergency lasts; the FIS marks it then.

NS6 (5.4.0): a ship without a fuel scoop gets other steps (STEPS_NO_SCOOP):
a station or carrier with a landing pad it fits instead of a scoop star,
answered from fuelsafety's "refuel" in the plugin's words (refuel.point_text).
It is stranded only with no jump left and no such station or carrier within
the one shorter jump the fuel still pays for. Its FUEL LOW list ends with the
plotted route (STEPS_NO_SCOOP_END, answered from model.fuel_route's "refuel"):
enough fuel, a refuel stop before jump k, a station behind us, or one-way.

SG3: only when no jump is left and no scoop star is in reach, a card with
what the Fuel Rats' form asks (CMDR name, system name as in the game,
platform PC, the oxygen timer) plus fuel, the nearest known system and a
carrier nearby. The FIS only opens https://fuelrats.com/i-need-fuel in the
commander's own browser - it sends nothing and fills in nothing.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .fleet import limpet_functions
from .synthesis import CONFIRMED_SHIP     # Life Support Basic, confirmed 29.11.2026

__all__ = ["CONFIRMED_SHIP", "FUEL_RATS_URL", "STEPS_NO_SCOOP", "STEPS_NO_SCOOP_END", "build", "collect",
           "help_nearby", "synth_rows"]

FUEL_RATS_URL = "https://fuelrats.com/i-need-fuel"
HULL_LOW = 0.6           # systasks.HULL_LOW: the same hull opens the list in TASKS and here
FSD_LOW = 0.8
LISTS = ("fuel", "damage", "life", "stranded", "fsd")
SYNTH_FOR = {
    "fuel": ("fsd ",),
    "damage": ("module repair", "limpet"),
    "life": ("life support",),
    "stranded": ("fsd ",),
    "fsd": ("module repair",),
}


def _items(lo: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [m for m in (lo or {}).get("Modules") or [] if m.get("Item")]


REFILL = "module repair"          # the journal's name for the AFM Refill synthesis


def afmu(lo: Dict[str, Any], rows: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The auto field-maintenance unit: present, on, health, ammunition.
    The game's Loadout names no ammunition for an AFMU (test list 05.12.): then
    it is unknown, not empty - "ok" when a refill can be synthesised now
    (rows: synth_rows), else "open"."""
    ms = [m for m in _items(lo) if "int_repairer" in m["Item"].lower()]
    if not ms:
        return {"state": "bad", "text": "no AFMU fitted", "have": False}
    m = ms[0]
    on = m.get("On", True)
    works = on and (m.get("Health") or 0) > 0
    out = {"have": True, "on": on, "health": m.get("Health")}
    if "AmmoInClip" not in m and "AmmoInHopper" not in m:
        refill = sum(int(r.get("can") or 0) for r in rows or [] if r["name"].lower().startswith(REFILL))
        text = "AFMU %s, health %.0f %%, ammo not in the journal" % (
            "on" if on else "OFF", 100 * (m.get("Health") or 0))
        if refill:
            text += " · AFMU refill by synthesis ×%d" % refill
        return dict(out, ammo=None, state="bad" if not works else "ok" if refill else "open", text=text)
    ammo = (m.get("AmmoInClip") or 0) + (m.get("AmmoInHopper") or 0)
    return dict(out, ammo=ammo, state="ok" if works and ammo > 0 else "bad",
                text="AFMU %s, ammo %d, health %.0f %%" % ("on" if on else "OFF", ammo, 100 * (m.get("Health") or 0)))


def limpets(lo: Dict[str, Any], n_limpets: Optional[int]) -> Dict[str, Any]:
    """Repair limpet controller - or a multi-limpet controller with repair
    (rescue, xeno, universal; test list 05.12.) - and the limpets in the hold."""
    items = [m["Item"].lower() for m in _items(lo)]
    n = int(n_limpets or 0)
    if any(it.startswith("int_dronecontrol_repair") for it in items):
        return {"state": "ok" if n else "bad", "text": "repair controller fitted, %d limpets" % n}
    if "repair" in limpet_functions(items):          # rescue, xeno, universal (fleet.LIMPET_FUNCS)
        return {"state": "ok" if n else "bad", "text": "multi-limpet controller (repair) fitted, %d limpets" % n}
    return {"state": "bad", "text": "no repair limpet controller (%d limpets)" % n}


def synth_rows(recipes: List[Dict[str, Any]], have: Dict[str, int]) -> List[Dict[str, Any]]:
    """The ship's recipes with how often each can be made now; the confirmed
    Life Support Basic added when the commander's journal window lacks it."""
    rows = [{"name": r["name"], "can": r.get("can"),
             "materials": [(m["key"], m["need"]) for m in r.get("materials") or []]} for r in recipes or []]
    known = {r["name"].lower() for r in rows}
    for key, (name, mats) in CONFIRMED_SHIP.items():
        if key not in known:
            can = min(int(have.get(k, 0) or 0) // n for k, n in mats)
            rows.append({"name": name, "can": can, "materials": list(mats), "confirmed": True})
    return rows


def _synth_check(rows: List[Dict[str, Any]], key: str) -> Dict[str, Any]:
    """Which of the useful recipes can be made now."""
    pick = [r for r in rows if any(r["name"].lower().startswith(p) for p in SYNTH_FOR[key])]
    if not pick:
        return {"state": "open", "text": "no recipe for this made yet"}
    can = [r for r in pick if r.get("can")]
    txt = " · ".join("%s %s" % (r["name"], ("×%d" % r["can"]) if r.get("can") else "–") for r in pick)
    return {"state": "ok" if can else "bad", "text": txt}


def _nearest_station_old(evs: List[Dict[str, Any]], pos: List[float]) -> Optional[Tuple[float, str, List[str]]]:
    """help_nearby's own reading of the journal (5.2), for a plugin folder
    older than 5.4 (no refuel module): a Docked with a StationType that is
    not "FleetCarrier"."""
    syspos: Dict[Any, Tuple[float, ...]] = {}
    best: Optional[Tuple[float, str, List[str]]] = None
    for e in evs:
        if e.get("StarPos") and e.get("SystemAddress") is not None:
            syspos[e["SystemAddress"]] = tuple(e["StarPos"])
        if e.get("event") == "Docked" and e.get("StationType") not in ("FleetCarrier", None):
            p = syspos.get(e.get("SystemAddress"))
            srv = [s for s in ("repair", "refuel", "rearm") if s in (e.get("StationServices") or [])]
            if p and srv and (best is None or math.dist(pos, p) < best[0]):
                best = (math.dist(pos, p), e.get("StarSystem") or "?", srv)
    return best


def _nearest_station(evs: List[Dict[str, Any]], pos: Optional[List[float]]) -> Optional[Tuple[float, str, List[str]]]:
    """(ly, system, services) of the nearest station (no carrier) with
    repair, refuel or rearm the journal knows - refuel.points_from_events,
    with or without a MarketID. Since 5.4 a Docked without a StationType
    counts as a station too (it is no carrier). A plugin folder older than
    5.4: the old reading (_nearest_station_old). None without one."""
    from .fuelsafety import event_points
    from .model import plugin
    if not pos:
        return None
    rf = getattr(plugin(), "refuel", None)
    if rf is None:
        return _nearest_station_old(evs, pos)
    best: Optional[Tuple[float, str, List[str]]] = None
    for p in event_points(rf, evs):
        srv = [s for s in ("repair", "refuel", "rearm") if s in (p.get("services") or [])]
        if p.get("kind") != "station" or not srv:
            continue
        d = math.dist(pos, (p["x"], p["y"], p["z"]))
        if best is None or d < best[0]:
            best = (d, p.get("system") or "?", srv)
    return best


def help_nearby(evs: List[Dict[str, Any]], pos: Optional[List[float]],
                own_carrier: Optional[Tuple[float, float, float]],
                known: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The nearest carrier and the nearest station with repair, refuel or
    rearm that the journal knows (docked there before), with distances.
    ``known``: carriers.known_carriers(evs) when the caller has it already
    (F8, 5.4: the archive's memo), else it is replayed here."""
    from .carriers import known_carriers
    best = _nearest_station(evs, pos)
    if known is None:
        known = known_carriers(evs)
    cars = [tuple(c["pos"]) for c in known.values() if c.get("pos")]
    if own_carrier:
        cars.append(tuple(own_carrier))
    c_ly = min((math.dist(pos, c) for c in cars), default=None) if pos else None
    out: Dict[str, Any] = {"carrier_ly": round(c_ly, 1) if c_ly is not None else None, "station": None}
    if best:
        out["station"] = {"system": best[1], "ly": round(best[0], 1), "services": best[2]}
    bits = []
    if c_ly is not None:
        bits.append("carrier %.0f ly" % c_ly)
    if best:
        bits.append("station in %s %.0f ly (%s)" % (best[1], best[0], ", ".join(best[2])))
    out["state"] = "ok" if (c_ly is not None and c_ly <= 500) or (best and best[0] <= 500) else "bad"
    out["text"] = " · ".join(bits) or "nothing known nearby - ask online"
    return out


def _oxygen_help(helpn: Dict[str, Any]) -> Dict[str, Any]:
    """The nearest help, green only in this system: the oxygen lasts minutes
    (22.12.2026: a carrier 480 ly away was "ok")."""
    lys = [helpn.get("carrier_ly"), (helpn.get("station") or {}).get("ly")]
    near = any(ly is not None and ly < 0.1 for ly in lys)
    return {"state": "ok" if near else "bad", "text": helpn.get("text")}


NO_SCOOP = "no fuel scoop fitted - refuel at a station or carrier"


def _fuel_checks(fs: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """The answers about fuel: jumps left and the nearest scoop star."""
    jl, near = fs.get("jumps_left"), fs.get("near")
    jumps = {"state": "open", "text": "no fuel data yet"} if jl is None else {
        "state": "ok" if jl >= 1 else "bad",
        "text": "%d full-range jumps, reach %.0f ly" % (jl, fs.get("reach_ly") or 0)}
    if fs.get("scoop") is False:
        scoop = {"state": "bad", "text": NO_SCOOP}         # NS1: only a station or carrier helps
    elif near:
        scoop = {"state": "ok", "text": "%s (%s) %.1f ly" % (near["name"], near.get("star_class") or "?", near["dist"])
                 if near["dist"] >= 0.05 else "scoop here: %s (%s)" % (near["name"], near.get("star_class") or "?")}
    else:
        est = fs.get("est")
        scoop = {"state": "bad", "text": "no known scoop star in reach" + (
            " (~%.0f %% of arrival stars scoopable, seen %d)" % (100 * est["p"], est["n"]) if est else "")}
    return {"jumps": jumps, "scoop": scoop}


def _refuel_check(fs: Dict[str, Any]) -> Dict[str, Any]:
    """NS6: the station or carrier with a fitting pad nearest in reach, in
    the plugin's words (refuel.point_text); without one, why."""
    from .fuelsafety import _now
    from .model import plugin
    rf, info = getattr(plugin(), "refuel", None), fs.get("refuel")
    if rf is None or not isinstance(info, dict):
        return {"state": "bad", "text": NO_SCOOP}             # a plugin older than 5.4
    now = _now()
    if info.get("near"):
        p = dict(info["near"][0])
        p["ts"] = now - p["age_s"] if p.get("age_s") is not None else None
        return {"state": "ok", "text": rf.point_text(p, now)}
    if info.get("online_checked") is not None:
        return {"state": "bad", "text": "no fitting station in the online answer (Spansh, %d h ago)"
                % max(0, int((now - info["online_checked"]) // 3600))}
    return {"state": "bad", "text": "no station or carrier with an %s pad known in reach" % (info.get("pad") or "L")}


STEPS = {
    "fuel": [("fuel.1", "Stop jumping at full range - shorter hops burn far less", None),
             ("fuel.2", "Jumps left", "jumps"),
             ("fuel.3", "Nearest scoop star in reach - plot to it", "scoop"),
             ("fuel.4", "Fuel scoop fitted and on; approach to 50-80 % heat", None),
             ("fuel.5", "Carrier or station nearby", "help")],
    "damage": [("damage.1", "Leave danger, drop out of combat; shields up", None),
               ("damage.2", "AFMU on board and working - repair the worst module first", "afmu"),
               ("damage.3", "Repair limpets for the hull", "limpets"),
               ("damage.4", "Synthesis: AFMU refill, limpets", "synth"),
               ("damage.5", "Carrier or station with repair", "help")],
    "life": [("life.1", "Helmet on - watch the oxygen timer", None),
             ("life.2", "Synthesis Life Support (iron 2, nickel 1) - refills the oxygen", "synth"),
             ("life.3", "AFMU: repair life support", "afmu"),
             ("life.4", "Nearest station or carrier within the oxygen time", "help"),
             ("life.5", "No way in time: the Fuel Rats come for oxygen too", None)],
    "stranded": [("stranded.1", "Oxygen timer showing? If yes: quit to the main menu now", None),
                 ("stranded.2", "Jumps left", "jumps"),
                 ("stranded.3", "Scoop star in reach", "scoop"),
                 ("stranded.4", "Synthesis: FSD injection - a longer jump to a scoop star", "synth"),
                 ("stranded.5", "Carrier nearby that can come", "help"),
                 ("stranded.6", "Call the Fuel Rats (card below) - free, no strings", None)],
    "fsd": [("fsd.1", "Do not jump with the FSD below 80 % unless you must", None),
            ("fsd.2", "AFMU: repair the frame shift drive", "afmu"),
            ("fsd.3", "Synthesis: AFMU refill", "synth"),
            ("fsd.4", "Station or carrier with repair in reach", "help")],
}

# NS6 (5.4): without a fuel scoop these replace the scoop steps, by id
STEPS_NO_SCOOP = {
    "fuel.3": ("fuel.3n", "Station or carrier with a fitting landing pad in reach - plot to it", "refuel"),
    "fuel.4": ("fuel.4n", "Dock, refuel, and check the tank is full before the next jump", None),
    "stranded.3": ("stranded.3n", "Station or carrier with a fitting landing pad in reach", "refuel"),
    "stranded.4": ("stranded.4n", "Synthesis: FSD injection - a longer jump to a station or carrier", "synth"),
}


# NS6 (5.4): without a fuel scoop these follow the list's own steps
STEPS_NO_SCOOP_END = {
    "fuel": [("fuel.6n", "Plotted route: refuel stop or one-way", "route")],
}


def _steps(key: str, scoop: Any) -> List[Tuple[str, str, Optional[str]]]:
    """The steps of a list; without a fuel scoop (scoop False) the scoop
    steps swapped for STEPS_NO_SCOOP and STEPS_NO_SCOOP_END added, the rest
    as they are."""
    if scoop is not False:
        return STEPS[key]
    return [STEPS_NO_SCOOP.get(step[0], step) for step in STEPS[key]] + STEPS_NO_SCOOP_END.get(key, [])


def _spansh(p: Dict[str, Any]) -> str:
    """" · Spansh <h> h ago" for a point of an online answer (its age_s), else ""."""
    if p.get("source") != "Spansh" or p.get("age_s") is None:
        return ""
    return " · Spansh %d h ago" % max(0, int(p["age_s"] // 3600))


def _route_one_way(route: Dict[str, Any]) -> Dict[str, Any]:
    """One-way: where the fuel ends, and the best alternative or the Fuel Rats."""
    text = "ONE-WAY: fuel ends at jump %d" % ((route.get("critical") or {}).get("n") or 0)
    alt = route.get("alt")
    if alt:
        text += " · Best alternative: %s, %s, %.0f ly%s" % (
            alt.get("name"), alt.get("system"), float(alt.get("dist") or 0.0), _spansh(alt))
    else:
        text += " · No refuel stop known – the Fuel Rats help for free"
    return {"state": "bad", "text": text}


def _route_none(live: Dict[str, Any]) -> Dict[str, Any]:
    """Review M4: why there is no route plan - an older plugin, no route,
    not on it, fewer than 2 jumps ahead, else no fuel curve yet."""
    from .model import plugin
    if getattr(plugin(), "refuel", None) is None:
        why = "no route plan (plugin older than 5.4)"
    else:
        names = [h.get("name") for h in (live or {}).get("navroute") or []]
        cur = ((live or {}).get("system") or {}).get("name")
        if not names:
            why = "no route plotted"
        elif cur not in names:
            why = "not on the plotted route"
        elif names[::-1].index(cur) < 2:              # hops after the last mention of here
            why = "no route of 2 or more jumps ahead"
        else:
            why = "no fuel curve yet"
    return {"state": "open", "text": why}


def _route_check(route: Optional[Dict[str, Any]], live: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """NS6: the plotted route of a ship without a fuel scoop (model.fuel_route's
    "refuel", the plugin's refuel.route_plan): enough, a refuel stop before
    jump k, a station behind us, or one-way; without one, why (_route_none)."""
    if not isinstance(route, dict):
        return _route_none(live or {})
    if route.get("ok"):
        return {"state": "ok", "text": "Fuel enough – arrive with %.0f t (%d jumps left)"
                % (float(route.get("arrive_t") or 0.0), int(route.get("jumps_left_end") or 0))}
    if route.get("stops"):
        s = route["stops"][0]
        p = s.get("point") or {}
        return {"state": "ok", "text": "Refuel before jump %d: %s, %s, +%.0f ly detour, %s pad%s"
                % (s["n"] + 1, p.get("name"), p.get("system"), float(s.get("detour_ly") or 0.0), p.get("pad"),
                   _spansh(p))}
    if route.get("back"):
        b = route["back"]
        return {"state": "ok", "text": "Refuel first: %s, %s, %.0f ly back%s"
                % (b.get("name"), b.get("system"), float(b.get("dist") or 0.0), _spansh(b))}
    return _route_one_way(route)


def _stranded(fs: Dict[str, Any]) -> bool:
    """No jump left and no scoop star in reach - without a fuel scoop (NS6):
    no station or carrier with a fitting pad within the one shorter jump
    the fuel still pays for (fuelsafety's reach at 0 jumps)."""
    if fs.get("jumps_left") != 0:
        return False
    if fs.get("scoop") is False and isinstance(fs.get("refuel"), dict):
        return not fs["refuel"].get("near")
    return not fs.get("near")


TITLES = {"fuel": "FUEL LOW", "damage": "HULL / MODULES DAMAGED", "life": "LIFE SUPPORT OFF / CANOPY",
          "stranded": "STRANDED - NO JUMP LEFT", "fsd": "FSD DAMAGED"}


def _active(ship: Dict[str, Any], fs: Dict[str, Any], lo: Dict[str, Any], stranded: bool) -> Dict[str, bool]:
    """Which emergencies are on now."""
    lamps = {p["key"]: p["on"] for p in ship.get("panel") or []}
    hull = (ship.get("ship") or {}).get("hull")
    fsd = [m for m in _items(lo) if m.get("Slot") == "FrameShiftDrive"]
    return {
        "fuel": bool(fs.get("level")) or bool(lamps.get("low_fuel")),
        "damage": (hull is not None and hull < HULL_LOW) or bool(lamps.get("hull_crit")),
        "life": bool(lamps.get("life_support") or lamps.get("canopy") or lamps.get("oxygen")),
        "stranded": stranded,
        "fsd": bool(fsd) and (fsd[0].get("Health") if fsd[0].get("Health") is not None else 1.0) < FSD_LOW,
    }


def _rats(live: Dict[str, Any], cmdr: Optional[str], fs: Dict[str, Any],
          helpn: Dict[str, Any], near_sys: Optional[float]) -> Dict[str, Any]:
    """SG3: what the Fuel Rats' form and chat want to know."""
    fuel = (live.get("fuel") or {})
    return {"url": FUEL_RATS_URL, "cmdr": cmdr, "system": (live.get("system") or {}).get("name"),
            "scoop": fs.get("scoop"),
            "platform": "PC", "fuel_t": fuel.get("main"), "reservoir_t": fuel.get("reservoir"),
            "nearest_system_ly": near_sys, "carrier_ly": helpn.get("carrier_ly")}


def build(ship: Dict[str, Any], live: Dict[str, Any], fs: Dict[str, Any], lo: Dict[str, Any],
          recipes: List[Dict[str, Any]], have: Dict[str, int], helpn: Dict[str, Any],
          cmdr: Optional[str] = None, near_sys: Optional[float] = None,
          route: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{active: [...], stranded, lists: [{key, title, active, steps: [{id,
    text, check, answer}]}], rats (only when stranded)}. route: the refuel
    plan of the plotted route without a fuel scoop (model.fuel_route's
    "refuel"; None without a route) for step fuel.6n."""
    stranded = _stranded(fs)
    act = _active(ship, fs, lo, stranded)
    rows = synth_rows(recipes, have)
    answers = dict(_fuel_checks(fs), afmu=afmu(lo, rows), help=helpn,
                   limpets=limpets(lo, ((ship.get("logistics") or {}).get("limpets"))))
    if fs.get("scoop") is False:
        answers["refuel"] = _refuel_check(fs)
        answers["route"] = _route_check(route, live)
    lists = []
    for key in LISTS:
        steps = []
        for sid, text, check in _steps(key, fs.get("scoop")):
            ans = _synth_check(rows, key) if check == "synth" else answers.get(check) if check else None
            if sid == "life.4":
                ans = _oxygen_help(helpn)
            steps.append({"id": sid, "text": text, "check": check,
                          "answer": {"state": ans.get("state"), "text": ans.get("text")} if ans else None})
        lists.append({"key": key, "title": TITLES[key], "active": act[key], "steps": steps})
    lists.sort(key=lambda x: not x["active"])          # the active ones first, order kept
    out = {"active": [k for k in LISTS if act[k]], "stranded": stranded, "lists": lists}
    if stranded:
        out["rats"] = _rats(live, cmdr, fs, helpn, near_sys)
    return out


def _own_carrier(db: Any) -> Optional[Tuple[float, float, float]]:
    """The own carrier's position from the plugin database, or None."""
    try:
        r = db.one("SELECT v FROM meta WHERE k='carrier_pos'") if db.has_table("meta") else None
        if r and r[0]:
            x, y, z = (float(v) for v in str(r[0]).split(","))
            return (x, y, z)
    except (ValueError, TypeError):
        pass
    return None


def _nearest_system(db: Any, pos: Optional[List[float]], here: Optional[str], r: float = 200.0) -> Optional[float]:
    """Light years to the nearest other system the plugin database knows."""
    if not pos or db is None or not db.exists:
        return None
    x, y, z = pos
    rows = db.query("SELECT name, x, y, z FROM systems WHERE x BETWEEN ? AND ? AND y BETWEEN ? AND ? "
                    "AND z BETWEEN ? AND ? AND x IS NOT NULL", (x - r, x + r, y - r, y + r, z - r, z + r))
    ds = [math.dist(pos, (w[1], w[2], w[3])) for w in rows if str(w[0]).lower() != str(here or "").lower()]
    ds = [d for d in ds if d >= 0.05]
    return round(min(ds), 1) if ds else None


def collect(db: Any, archive: Any, live: Dict[str, Any], ship: Dict[str, Any],
            fav: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """build() with the FIS's data: fuel safety, the loadout, the ship's own
    recipes (ship["synthesis"]) and the stock, help nearby, the commander.
    fav: {"commanders": {fid: favourites}} - the known carriers for a ship
    without a fuel scoop (NS6), also for the refuel plan of the plotted
    route (model.fuel_route)."""
    from .fuelsafety import fuel_safety
    from .materials import stock
    from .model import fuel_route
    evs = archive.events()
    fs = fuel_safety(db, live, evs, fav)
    lo = live.get("loadout") or archive.current_loadout() or {}
    recipes = (ship.get("synthesis") or {}).get("recipes") or []
    cur = live.get("system") or {}
    from .carriers import known_of
    helpn = help_nearby(evs, cur.get("pos"), _own_carrier(db) if db is not None else None,
                        known=known_of(archive))
    try:
        cmdr = archive.commander()[1]
    except Exception:
        cmdr = None
    fr = fuel_route(live, db, evs, fav) if fs.get("scoop") is False else None
    return build(ship, live, fs, lo, recipes, stock(evs)["have"], helpn, cmdr,
                 _nearest_system(db, cur.get("pos"), cur.get("name")), route=(fr or {}).get("refuel"))
