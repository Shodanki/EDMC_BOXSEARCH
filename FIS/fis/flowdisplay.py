# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3.0 (FL): /api/display - the data of the cockpit displays, schema v1.

Read only. Off until the commander switches the cockpit displays on in
SETTINGS > COCKPIT DISPLAYS: then the answer says so and carries no data.
The FIS's own view `display` reads it, and so may devices we do not build
(an e-ink panel, a button box with a screen): the schema is described in
FIS/README.md, and a change raises "v".
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, List, Optional

from . import displayapproach, displaypad, displaysurface, displaytarget, flowfacts, linemsg
from .fleet import LOADING, loading
from .live import on_surface

# a page that fails is logged to the FIS console (not passed off as "no data")
log = logging.getLogger("fis.display")
_LOGGED: set = set()          # each failure once - /api/display is fetched many times a minute


def _loading(app: Any) -> bool:
    """F9 (5.4): the FIS's archive is still read (fleet.loading)."""
    return loading(getattr(app, "archive", None))


def _failed(what: str, exc: BaseException) -> None:
    """Log a page's failure with its traceback, the same one only once."""
    key = (what, type(exc).__name__, str(exc))
    if key not in _LOGGED and len(_LOGGED) < 100:
        _LOGGED.add(key)
        log.error("cockpit display %s: the page failed", what, exc_info=exc)


SCHEMA = 1
PAGES = ("tasks", "jump", "fuel", "flightplan", "debrief", "nn", "lamps", "target",   # T7, E3, E6, E1/E8, 5.4.0
         "surface", "mining", "system", "pad", "approach")     # 18.12.2026: + APPROACH
# E8c: the pages' titles for devices we do not build (the FIS's view has its own)
TITLES = {"tasks": ("TASKS", "AUFGABEN"), "jump": ("NEXT JUMP", "NÄCHSTER SPRUNG"),
          "fuel": ("FUEL & SAFETY", "TREIBSTOFF & SICHERHEIT"), "flightplan": ("FLIGHT PLAN", "FLUGPLAN"),
          "debrief": ("DEBRIEF", "RÜCKBLICK"), "nn": ("EMERGENCY", "NOTFALL"), "lamps": ("LAMPS", "LAMPEN"),
          "target": ("TARGET", "ZIEL"), "surface": ("PLANET CLOSE", "PLANET NAH"),
          "mining": ("MINING", "MINING"), "system": ("SYSTEM", "SYSTEM"), "pad": ("LANDING PAD", "LANDEPLATZ"),
          "approach": ("APPROACH", "ANFLUG")}
STATE_MARK = {"done": "✓", "active": "▸", "open": "○", "part": "◔", "na": "—", "warn": "▲"}
# 5.4.0 LAMPS: every WARNING and CAUTION lamp of the SHIP annunciator, and of
# the ADVISORY ones only these, which count in flight (user 11.12.2026; AUTODOCK and
# SC ASSIST added the same day)
LAMPS_INFO = ("gear", "hardpoints", "scoop", "mass_locked", "fsd_charging", "scooping", "autodock", "sc_assist")
# the lamps' names in the plain lines - as SHIP words them (ship.js LAMP)
LAMP_NAMES = {"hull_crit": "HULL CRITICAL", "life_support": "LIFE SUPPORT", "overheat": "OVERHEAT",
              "fuel_crit": "FUEL CRITICAL", "danger": "DANGER", "interdicted": "INTERDICTION",
              "canopy": "CANOPY BREACH", "shutdown": "SYSTEMS SHUTDOWN", "oxygen": "OXYGEN LOW",
              "shields_down": "SHIELDS DOWN", "hull": "HULL", "module_dmg": "MODULE DAMAGE",
              "module_off": "MODULE OFF", "ammo": "AMMO", "low_fuel": "FUEL LOW", "heat": "HEAT",
              "silent": "SILENT RUNNING", "fa_off": "FA OFF", "gear": "GEAR DOWN", "hardpoints": "HARDPOINTS",
              "scoop": "CARGO SCOOP", "mass_locked": "MASS LOCK", "fsd_charging": "FSD CHARGING",
              "scooping": "FUEL SCOOPING", "autodock": "AUTODOCK", "sc_assist": "SC ASSIST"}
# FSD CHARGING with its detail (shipview._info_lamps) - as SHIP words it (ship.js LAMP_DETAIL)
LAMP_DETAIL = {"jump": "FSD CHARGING · JUMP", "sc": "FSD CHARGING · SUPERCRUISE"}
# the rows of the page: SHIP's WARNING is the ALARM row, CAUTION the WARNING row
LAMP_ROW = {"warning": "ALARM", "caution": "WARNING", "advisory": "INFORMATION"}


def page_jump(facts: Dict[str, Any], live: Dict[str, Any], res: Optional[Dict[str, Any]] = None
              ) -> Dict[str, Any]:
    """NEXT JUMP: name, light years, star class, scoopable, where it comes from,
    jumps left on the plotted route, and the checks before the jump (E2)."""
    j = {k: v for k, v in (facts.get("jump") or {}).items() if k not in ("pos", "remaining")}
    step = next((s for s in (res or {}).get("steps") or [] if s.get("key") == "jump"), None)
    j["checks"] = (step or {}).get("checks") or []
    sc = (j.get("star_class") or "")
    from .model import is_scoopable
    j["scoop"] = is_scoopable(sc)            # the plugin's rule: "AeBe" and "MS" are no A or M star (5.6.0)
    tg = live.get("target") or {}
    j["remaining"] = tg.get("remaining_jumps") if tg.get("name") == j.get("name") else None
    return {"id": "jump", "level": 0, "jump": j}


def page_fuel(ship: Dict[str, Any]) -> Dict[str, Any]:
    """FUEL & SAFETY: the tank, full-range jumps left, the plugin's fuel warning."""
    f = (ship or {}).get("fuel") or {}
    keep = ("main", "reservoir", "capacity", "pct", "jumps_left", "range_ly", "jump_t", "warning", "scoop")
    out = {k: f.get(k) for k in keep}
    out["state"] = fuel_state(out.get("jumps_left"), bool(f.get("topped")))
    out["calm"] = bool(f.get("calm")) and out["state"] == "low"      # KOMFORT: dim, a scoop star lies ahead
    return {"id": "fuel", "level": 0, "fuel": out}


def page_lamps(ship: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """LAMPS (5.4.0): the SHIP annunciator's lamps in fixed places - all
    warnings, all cautions, the LAMPS_INFO advisories - each on or dark, "?"
    while only probable. `ship`: {"panel", "live"} (shipview.build_panel, or
    the SHIP sheet). Without Status.json all are dark. Level 0 always: no
    cause calls this page up, the commander switches to it."""
    from . import shipview
    ship = ship if isinstance(ship, dict) else {}
    live = bool(ship.get("live"))
    have = {p.get("key"): p for p in ship.get("panel") or [] if isinstance(p, dict)}
    level = dict(shipview.PANEL)
    keys = [k for k, lv in shipview.PANEL if lv in ("warning", "caution")] + list(LAMPS_INFO)
    lamps = [{"key": k, "level": level[k], "on": live and bool((have.get(k) or {}).get("on")),
              "probable": live and bool((have.get(k) or {}).get("probable"))} for k in keys]
    for x in lamps:
        if x["on"] and (have.get(x["key"]) or {}).get("detail"):
            x["detail"] = have[x["key"]]["detail"]          # FSD CHARGING: jump or supercruise
    return {"id": "lamps", "level": 0, "lamps": lamps, "live": live}


LAMPS_REBUILD_S = 5      # the timed lamps (heat, shutdown: 120 s) are at most this late


def _lamps_sig(app: Any, lv: Dict[str, Any], now: float) -> tuple:
    """What the annunciator depends on: Status.json, the music (AUTODOCK), the alerts, the ship,
    the fitting, the archive, ModulesInfo.json - and a coarse clock for the
    lamps that go out by themselves."""
    st, al = lv.get("status") or {}, lv.get("alerts") or []
    try:
        mi: Optional[float] = os.path.getmtime(os.path.join(app.cfg.journal_dir, "ModulesInfo.json"))
    except (OSError, TypeError):
        mi = None
    return (st.get("ts"), st.get("flags"), st.get("flags2"), (lv.get("ship") or {}).get("hull"), lv.get("fuel_warning"),
            lv.get("music"),
            len(al), al[-1].get("ts") if al else None, (lv.get("loadout") or {}).get("timestamp"),
            getattr(app.archive, "rev", None), mi, int(now // LAMPS_REBUILD_S))


def _ship_lamps(app: Any, live: Dict[str, Any], ship: Dict[str, Any], now: float) -> Dict[str, Any]:
    """The annunciator now (shipview.build_panel), with the plugin's fuel
    warning as the SHIP view passes it - built again only when one of its
    inputs moved (a Status.json burst refetches /api/display many times)."""
    from . import shipview
    lv = dict(live, fuel_warning=((ship or {}).get("fuel") or {}).get("warning"))
    try:
        return app.cached("display_lamps", _lamps_sig(app, lv, now),
                          lambda: shipview.build_panel(lv, app.archive, app.cfg.journal_dir, now))
    except Exception as exc:
        _failed("LAMPS", exc)
        return {}


def _target(app: Any, live: Dict[str, Any], jump: Dict[str, Any]) -> Dict[str, Any]:
    """TARGET (displaytarget.page_target); a failure is logged and leaves the page empty."""
    try:
        return displaytarget.page_target(app, live, jump)
    except Exception as exc:
        _failed("TARGET", exc)
        return {"id": "target", "level": 0, "jump": None, "ship": None, "station": None, "order": []}


def _surface(app: Any, live: Dict[str, Any]) -> Dict[str, Any]:
    """PLANET CLOSE (displaysurface.page_surface); a failure is logged and leaves the page empty."""
    try:
        return displaysurface.page_surface(app, live)
    except Exception as exc:
        _failed("PLANET CLOSE", exc)
        return {"id": "surface", "level": 0, "here": False, "body": None, "heading": None, "near": None}


def _approach(app: Any, live: Dict[str, Any]) -> Dict[str, Any]:
    """APPROACH (displayapproach.page_approach); a failure is logged and leaves the page empty."""
    try:
        return displayapproach.page_approach(app, live)
    except Exception as exc:
        _failed("APPROACH", exc)
        return {"id": "approach", "level": 0, "approach": None}


def _ore(goods: Any) -> Optional[int]:
    """The tonnes of ore: build_live's goods are a list of {"count"}, a plain number passes."""
    if isinstance(goods, (int, float)) and not isinstance(goods, bool):
        return int(goods)
    if isinstance(goods, list):
        return sum(int(g.get("count") or 0) for g in goods if isinstance(g, dict))
    return None


ROCK_MATS = 6               # 21.12.2026: the last rock's materials on the MINING page, richest first


def _last_rock(hold: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The last prospected rock of the hold: its material (the target's if it is in the rock,
    else the richest), the content, the richest material, its share - and (21.12.2026, user)
    every material with its share for the bars, the one followed marked."""
    rock = hold.get("last") or next(iter(hold.get("rocks") or []), None)
    mats = [m for m in (rock or {}).get("materials") or [] if isinstance(m, dict)]
    if not mats:
        return None
    top = max(mats, key=lambda m: m.get("pct") or 0)
    mat = next((m for m in mats if hold.get("key") and m.get("key") == hold["key"]), top)
    mats_out = [{"name": m.get("name"), "pct": m.get("pct"), "key": m is mat}
                for m in sorted(mats, key=lambda m: -(m.get("pct") or 0))[:ROCK_MATS]]
    return {"name": mat.get("name"), "content": rock.get("content"), "best": top.get("name"), "pct": mat.get("pct"),
            "mats": mats_out, "remaining": rock.get("remaining"), "motherlode": rock.get("motherlode")}


def page_mining(hold: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """MINING (5.4.0): the hold (limpets, ore, free), the rate per hour and the
    last rock, from mining.build_live's hold; 21.12.2026: the tonnes refined in the last
    ten minutes (seconds ago) for the REFINED bar, and the limpet balance (limpets over or
    short of a hold that ends full with none left, mining.limpet_balance). Without a hold (the mining gate
    is shut, or the hold could not be read) `mining` is None. Level 0 always."""
    if not isinstance(hold, dict):
        return {"id": "mining", "level": 0, "mining": None}
    per_hour = hold["per_hour"] if "per_hour" in hold else hold.get("rate_h")
    return {"id": "mining", "level": 0,
            "mining": {"limpets": hold.get("limpets"), "ore": _ore(hold.get("goods")), "free": hold.get("free"),
                       "capacity": hold.get("capacity"), "per_hour": per_hour, "last": _last_rock(hold),
                       "ticks": [t for t in hold.get("ticks") or [] if isinstance(t, (int, float))][-300:],
                       "balance": hold.get("balance")}}


def page_system(sig: str) -> Dict[str, Any]:
    """SYSTEM (5.4.0): the 3D view of the system - the browser draws it from
    the system record; `sig` says when that changed. Level 0 always."""
    return {"id": "system", "level": 0, "sig": sig}


def fuel_low(page: Dict[str, Any]) -> bool:
    """The FUEL page's tank is low and not calm: the cause that raises the displays
    (a calm warning - a scoop star lies ahead - calls up nothing)."""
    f = page.get("fuel") or {}
    return bool(f.get("state")) and not f.get("calm")


def fuel_state(jumps_left: Any, topped: bool = False) -> Optional[str]:
    """'critical' (2 full-range jumps or fewer), 'low' (5 or fewer) - the
    plugin's own thresholds (deepspace.FuelState.warning) - or None; a
    topped tank (it misses less than one such jump) is never low."""
    try:
        j = int(jumps_left)
    except (TypeError, ValueError):
        return None
    return "critical" if j <= 2 else "low" if j <= 5 and not topped else None


def _pos_reader(db: Any) -> Any:
    """(id64, name) -> position from the plugin's database, or None."""
    def pos_of(id64: Any, name: Any) -> Optional[list]:
        try:
            row = db.system_by_id64(int(id64)) if id64 else None
            if row is None and name:
                row = db.system_by_name(str(name).lower())
            if row is not None and row["x"] is not None:
                return [row["x"], row["y"], row["z"]]
        except Exception:
            return None
        return None
    return pos_of


def _current_id64(app: Any) -> Optional[int]:
    """The current system (app.current_id64: the journal, else db.last_visited); a failing database
    gives None - /api/display still answers."""
    try:
        return app.current_id64()
    except Exception as exc:
        _failed("current system", exc)
        return None


def _sys_sig(app: Any) -> str:
    """The SYSTEM page's sig: the current system and the database's change time, each None when
    it cannot be read (like displaysurface._mtime)."""
    return "%s:%s" % (_current_id64(app), displaysurface._mtime(app))


def gather(app: Any, settings: Dict[str, Any], ship: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The facts of the current system from the records the FIS serves."""
    from . import panelsweep
    live = app.live_state()
    id64 = _current_id64(app)
    sysrec = None
    if id64:
        try:
            sysrec = app.system(id64)
        except Exception:
            sysrec = None
    try:
        survey = app.cached("survey", app.db.mtime(), lambda: app.model.build_survey(app.db))
    except Exception:
        survey = None
    try:
        sweep = panelsweep.build(live, app.db)
    except Exception:
        sweep = None
    evs = _events(app)
    return flowfacts.build_facts(sysrec, live, survey, settings, sweep, _pos_reader(app.db),
                                 session=flowfacts.session_from(evs), mine=_mining(app, live, evs, survey),
                                 alerts=_alerts(app, live, evs, ship or {}),
                                 pre=lambda jmp: _prejump(app, jmp, live, ship or {}),
                                 minutes=_minutes(app, survey), values=_values(app, id64),
                                 risk_=_risk(app, live, settings), st=app.model.plugin().systasks,
                                 order=_sphere_next(app, live, survey))


def _sphere_next(app: Any, live: Dict[str, Any], survey: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The first target of the plugin's flight list (meta flight_order) that is
    not here and not flown yet, while the sphere is active: {name, pos,
    star_class}; None without one."""
    if not (survey or {}).get("active"):
        return None
    try:
        from .cartography import plugin_order
        here = str(((live or {}).get("system") or {}).get("name") or "").lower()
        for t in plugin_order(app.db.meta()) or []:
            if not t["n"] or t["n"].lower() == here:
                continue
            row = app.db.system_by_name(t["n"])
            if t["kind"] == "new" and row is not None and app.db.with_visits([dict(row)])[0].get("visited"):
                continue
            return {"name": t["n"], "pos": [t["x"], t["y"], t["z"]],
                    "star_class": row["star_class"] if row is not None else None}
    except Exception:
        return None
    return None


def _risk(app: Any, live: Dict[str, Any], settings: Dict[str, Any]) -> Dict[str, Any]:
    """E5: unsold data (the SHIP sheet's sum) and the own carrier's distance."""
    try:
        from . import emergency
        cpos = emergency._own_carrier(app.db)
    except Exception:
        cpos = None
    try:
        # F9: the unsold data comes with the archive - none until it is loaded
        unsold = None if _loading(app) else app._unsold_now()
    except Exception:
        unsold = None
    return flowfacts.risk(unsold, (live.get("system") or {}).get("pos"), cpos, settings)


def _values(app: Any, id64: Any) -> Dict[Any, Any]:
    """E4: what each body's scan and map pay (the plugin's bodyvalue)."""
    bv = getattr(app.model.plugin(), "bodyvalue", None)
    if not id64 or bv is None or not hasattr(bv, "scan_value"):
        return {}
    try:
        return flowfacts.body_values(app.db.bodies_for(int(id64), app.fid()), bv)
    except Exception:
        return {}


def _minutes(app: Any, survey: Any) -> List[float]:
    """E3: minutes per surveyed system - the very list STATISTICS uses."""
    sv = survey or {}
    if not sv.get("active") or not sv.get("center") or _loading(app):    # F9: learnt from the archive
        return []
    try:
        return app.survey_minutes(sv)[0]
    except Exception:
        return []


def _prejump(app: Any, jmp: Dict[str, Any], live: Dict[str, Any], ship: Dict[str, Any]) -> Dict[str, Any]:
    """E2: the facts of the checks before the jump (only with a next system)."""
    if not jmp.get("name"):
        return {}
    try:
        from . import emergency
        cpos = emergency._own_carrier(app.db)
    except Exception:
        cpos = None
    scoop = app.model.plugin().deepspace.is_scoopable
    return flowfacts.prejump(jmp, ship.get("fuel") or {}, flowfacts.ahead(live, app.model.plugin().systasks), cpos,
                             scoop, _tritium(app))


def _tritium(app: Any) -> Optional[Dict[str, Any]]:
    """TRITIUM: the carrier's jump plan (CARRIER > JUMP PLAN), only while one
    is open - what it needs against the carrier's tank and the hold. None
    until the archive is loaded (F9): the carrier's tank comes from it."""
    if _loading(app):
        return None
    try:
        from . import capi, jumpplan, shipview
        plan = (app.jumpplans.get(app.archive.commander()[0]) or {}).get("plan")
        if not plan or not plan.get("hops"):
            return None
        car = app.carrier_now()
        info = shipview.hold_tritium(capi.path_for(app.cfg.plugin_dir), time.time())
        hold = int((info or {}).get("t") or 0)
        out = jumpplan.build(plan, car, app.archive.own_carrier_events(), hold, time.time())
    except Exception:
        return None
    if out.get("arrived") or not out.get("need"):
        return None
    have = int((car or {}).get("fuel") or 0) + hold
    if info is None and have < int(out["need"]):
        return None                       # the hold is not known: no "short" to claim
    return {"need": int(out["need"]), "have": have,
            "short": any(r.get("short") for r in out.get("rows") or [] if not r.get("done"))}


def _alerts(app: Any, live: Dict[str, Any], evs: list, ship: Dict[str, Any]) -> Dict[str, Any]:
    """E1: the open emergencies, with what the FIS knows besides - the nearest
    scoop star (SG2) for fuel, the AFMU (Loadout) and the own carrier for the
    hull. Those lookups run only while such a list is open."""
    from .live import parse_ts
    st = app.model.plugin().systasks
    now = time.time()
    al = flowfacts.alerts_from(st, evs, (live.get("status") or {}).get("flags"), now, parse_ts)
    fuel = (ship or {}).get("fuel") or {}
    jl, scoop = fuel.get("jumps_left"), fuel.get("scoop")
    out = al.facts(jl, scoop, calm=True) if fuel.get("calm") else al.facts(jl, scoop)   # KOMFORT
    if "fuel" in out and not out["fuel"].get("no_scoop"):
        out["fuel"]["scoop"] = _scoop(app, live)
    elif "fuel" in out:
        p = _refuel(app, live, evs)
        if p is not None:                     # an older plugin's facts() has no refuel - never called with it
            out = al.facts(jl, scoop, refuel=p)   # False: searched, none in reach (final review M7)
    if "hull" in out:
        out["hull"].update(_hull_help(app, live))
    tw = getattr(app.model.plugin(), "threatwarn", None)
    if tw is not None:                     # 5.4: the threat warning (the live tracker's Watch)
        t = tw.nn_facts(tw.view(live.get("threat"), now))
        if t:
            out["threat"] = t
    return out


def _scoop(app: Any, live: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        from .fuelsafety import fuel_safety
        near = fuel_safety(app.db, live).get("near")
    except Exception:
        return None
    return {"name": near["name"], "ly": near.get("dist")} if near else None


def _refuel(app: Any, live: Dict[str, Any], evs: list) -> Any:
    """NS6: the nearest station or carrier with a fitting pad for a ship
    without a fuel scoop - one fuel_safety with the archive's events and the
    favourites, as the QRH asks (ruling 14d). False when it was searched
    (plugin 5.4, a position) and none is in reach - the plugin's
    refuelguard.fact() says the same (final review M7); None with a plugin
    older than 5.4, without a position or on any error - and None until
    the archive is loaded (final review 5.4: its stations and carriers are
    not read yet, a False would be "none in reach" from 0 events)."""
    if _loading(app):
        return None
    try:
        from .fuelsafety import fuel_safety
        fav = app.fuel_favourites() if hasattr(app, "fuel_favourites") else None
        fs = fuel_safety(app.db, live, evs, fav)
    except Exception:
        return None
    rf = fs.get("refuel")
    if not isinstance(rf, dict) or not ((live or {}).get("system") or {}).get("pos"):
        return None
    return (rf.get("near") or [False])[0]


def _hull_help(app: Any, live: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    try:
        from . import emergency
        lo = live.get("loadout") or app.archive.current_loadout() or {}
        if lo:
            out["afmu"] = bool(emergency.afmu(lo).get("have"))
        cpos, here = emergency._own_carrier(app.db), (live.get("system") or {}).get("pos")
        if cpos and here:
            out["carrier_ly"] = flowfacts._dist(cpos, here)
    except Exception:
        pass
    return out


def _events(app: Any) -> list:
    """The commander's journal events (the archive the FIS keeps)."""
    try:
        return app.archive.events()
    except Exception:
        return []


def _mining(app: Any, live: Dict[str, Any], evs: list, survey: Any) -> Optional[Dict[str, Any]]:
    """Mining facts - only after a prospector report of the last minutes or with
    a hotspot as target (the hold is read only then)."""
    from .live import parse_ts
    prospect = flowfacts.recent_prospect(evs, time.time(), parse_ts)
    dest = ((live.get("status") or {}).get("destination") or {}).get("name") or ""
    if not prospect["prospected"] and "hotspot" not in str(dest).lower():
        return None
    try:
        from . import mining
        hold = mining.build_live(app.archive, live, app.cfg.journal_dir, db=app.db, loading=_loading(app))
    except Exception:
        hold = None
    out = flowfacts.mining(prospect, hold, bool((survey or {}).get("carrier")))
    out["hold"] = hold            # the one hold of this answer: build() shows it on the MINING page
    return out


def page_debrief(app: Any, settings: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """E6/E7: the last systems, the session, one profile hint - from the
    journal archive (fis/debrief.py), cached while the journals stand still.
    F9 (5.4): None (and ``"archive": "loading"``) until the archive is loaded."""
    if _loading(app):
        return {"id": "debrief", "level": 0, "debrief": None, "archive": LOADING}
    from . import debrief, hazards
    from .fleet import calm_rev
    from .live import parse_ts
    p = app.model.plugin()
    st = p.systasks
    prof = st.profile_of({"profile": settings.get("custom") or settings.get("profile") or "full"})
    # 5.6: a mining line is no new state (fleet.DRIP); its time comes with the minute
    rev = calm_rev(app.archive)
    evs = _events(app)
    now = time.time() if now is None else now
    state = (rev, app.archive.commander()[0]) if rev is not None else (len(evs), evs[-1].get("timestamp") if evs else 0)
    sig = (state, prof.get("name"), tuple(prof.get("dss") or ()), tuple(app.cfg.hint_off), int(now // 60))

    def make() -> Dict[str, Any]:
        try:
            prices = app.archive.organic_values()
        except Exception:
            prices = {}
        return debrief.build(evs, st, prof, parse_ts, getattr(p, "bodyvalue", None),
                             getattr(p.sysroute, "VALUABLE", ()), prices, hazards.LEVEL, app.cfg.hint_off, now)
    return {"id": "debrief", "level": 0, "debrief": app.cached("debrief", sig, make)}


# a lamp's level is a word (shipview.PANEL: LAMP_ROW's keys); the situation layer compares numbers
LAMP_LEVEL = {"warning": 3, "caution": 2, "advisory": 1}
# the situation when situation() failed: nothing calls a page up
SITUATION_NONE = {"surface": False, "gui_focus": None, "destination": None, "ship_locked": None,
                  "fsd_target": None, "mining": False, "lamps_level": 0, "sys_sig": "", "pad": False,
                  "approach": False, "combat": False}


def lamp_level(v: Any) -> int:
    """A lamp's level as a number: "warning" 3, "caution" 2, "advisory" 1; a number as it is; else 0."""
    if isinstance(v, bool):
        return 0
    if isinstance(v, (int, float)):
        return int(v)
    return LAMP_LEVEL.get(str(v), 0)


def _id(v: Any) -> Optional[int]:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def destination(live: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Status.json's destination when it is a body or station in the current system (spec 12.1),
    as {name, key}. Status.json also names a system - one picked in the galaxy map (Body 0 under
    the system's own name) or the next system of a route: that is no destination here, and
    neither is any when the current system is not known."""
    dest = (live.get("status") or {}).get("destination") or None
    if not dest or not (dest.get("name") or dest.get("name_key")):
        return None
    here = live.get("system") or {}
    name = str(dest.get("name") or "")
    if _id(here.get("id64")) is None or _id(dest.get("system")) != _id(here.get("id64")):
        return None
    if name.casefold() == str(here.get("name") or "").casefold():
        return None
    return {"name": name,
            "key": "%s:%s:%s" % (dest.get("system"), dest.get("body"), dest.get("name_key") or dest.get("name"))}


def situation(live: Dict[str, Any], pages: List[Dict[str, Any]], mining: bool, sys_sig: str,
              now: Optional[float] = None) -> Dict[str, Any]:
    """MFD 5.4: the facts the browser's situation layer picks a page by - since LANDING PAD also `pad`:
    docking granted with a pad known (the live pad state, fis/pads.py, until it ends); since
    18.12.2026 `approach`: the approach aid leads to a known settlement (the APPROACH page); since
    19.12.2026 `combat`: a fight now (displaytarget.in_combat) - TARGET shows a locked ship at once."""
    status = live.get("status") or {}
    page = {p.get("id"): p for p in pages}
    dest = destination(live)
    lock = live.get("ship_target") or None
    tgt = live.get("target") or None
    fsd = None
    if tgt and tgt.get("name"):
        ts = tgt.get("ts")
        fsd = {"system": str(tgt["name"]), "ts": float(ts) if isinstance(ts, (int, float)) else 0.0}
    levels = [lamp_level(x.get("level")) for x in (page.get("lamps") or {}).get("lamps") or [] if x.get("on")]
    return {"surface": on_surface(status), "gui_focus": status.get("gui_focus"),
            "destination": dest,
            "ship_locked": "%s|%s" % (lock.get("pilot") or lock.get("pilot_key") or "", lock.get("ship_key") or
                                      lock.get("ship") or "") if lock else None,
            "fsd_target": fsd, "mining": bool(mining), "lamps_level": max(levels or [0]), "sys_sig": sys_sig,
            "pad": _pad_granted(live.get("pad")),
            # 18.12.2026: an approach to a known settlement (the APPROACH page) - LANDING PAD and
            # the approach's own pad block take over from the grant
            "approach": displayapproach.active(page.get("approach")) and not (live.get("pad") or {}).get("pad"),
            "combat": displaytarget.in_combat(live, time.time() if now is None else now)}


def _pad_granted(p: Any) -> bool:
    """A pad granted: the live pad dict (fis/pads.py) with its number - anything else is none.
    On the ground (18.12.2026) the approach leads: no switch to LANDING PAD."""
    return isinstance(p, dict) and bool(p.get("pad")) and not p.get("surface")


def build(app: Any, settings: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """The /api/display answer."""
    now = time.time() if now is None else now
    st = app.model.plugin().systasks
    out: Dict[str, Any] = {"v": SCHEMA, "generated": now, "available": st is not None,
                           "enabled": bool(app.cfg.displays), "settings": settings,
                           "auto_external": bool(getattr(app.cfg, "display_auto_external", False))}
    if st is None or not out["enabled"]:
        return out
    live = app.live_state()
    try:
        ship = app.model.build_ship(live, app.db)       # KOMFORT: the database knows the arrival star
    except Exception:
        ship = {}
    facts = gather(app, settings, ship)
    sys_sig = _sys_sig(app)
    res = st.build(facts, now)
    out["system"] = res.get("system")
    out["tasks"] = res
    deb = page_debrief(app, settings, now)
    jp = page_jump(facts, live, res)
    out["pages"] = [{"id": "tasks", "level": 0, "tasks": res}, jp, page_fuel(ship),
                    {"id": "flightplan", "level": 0, "plan": res.get("plan")}, deb,
                    {"id": "nn", "level": 0, "nn": res.get("nn") or []},
                    page_lamps(_ship_lamps(app, live, ship, now)), _target(app, live, jp["jump"]),
                    _surface(app, live), page_mining((facts.get("mining") or {}).get("hold")),
                    page_system(sys_sig), displaypad.page_pad(live), _approach(app, live)]
    _levels(st, out["pages"], res, facts, deb, fuel_low(out["pages"][2]))
    for p in out["pages"]:
        p["title"] = {"en": TITLES[p["id"]][0], "de": TITLES[p["id"]][1]}
        p["lines"] = lines(st, p)
    out["situation"] = _situation(live, out["pages"], bool(facts.get("mining")), sys_sig)
    top = max(out["pages"], key=lambda p: p["level"])
    out["recommended"] = top["id"] if top["level"] > 0 else "tasks"
    if deb.get("archive") == LOADING:          # F9: the archive's parts come once it is loaded
        out["archive"] = LOADING
    return out


def _situation(live: Dict[str, Any], pages: List[Dict[str, Any]], mining: bool, sys_sig: str) -> Dict[str, Any]:
    """situation(); a failure is logged and gives SITUATION_NONE - /api/display still answers."""
    try:
        return situation(live, pages, mining, sys_sig)
    except Exception as exc:
        _failed("SITUATION", exc)
        return dict(SITUATION_NONE, sys_sig=sys_sig)


def _ln(state: str, text: Any, msg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    out = {"state": state, "mark": STATE_MARK.get(state, "○"), "text": str(text)}
    if msg is not None:
        out["msg"] = msg
    return out


def _lt(state: str, m: Dict[str, Any]) -> Dict[str, Any]:
    """A line from a message (linemsg): the text is the message in English."""
    return _ln(state, linemsg.text(m), m)


def _lm(state: str, st: Any, m: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """A line from a text of the task model: as the plugin renders it, the message passed on."""
    return _ln(state, st.render(m), linemsg.task(m))


def lines(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    """E8c: a page as plain English lines with a state (done/active/open/part/
    na/warn) - for a device that shows text only (e-ink, a button box).
    Since 5.4.0 each line also carries its text as a message (`msg`, linemsg)."""
    fn = _LINES.get(page.get("id"))
    try:
        return fn(st, page) if fn else []
    except Exception:
        return []


def _lines_tasks(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    r = page.get("tasks") or {}
    out = [_lm("warn", st, x.get("title")) for x in r.get("nn") or []]
    for s in r.get("steps") or []:
        c = s.get("count")
        part = c and s.get("state") != "done" and 0 < c[0] < c[1]
        state = "part" if part and s.get("state") == "open" else s.get("state") or "open"
        if c and s.get("state") != "done":
            out.append(_lt(state, linemsg.wrap("{msg} {have}/{of}", s.get("label"), have=int(c[0]), of=int(c[1]))))
        else:
            out.append(_lm(state, st, s.get("label")))
    nxt = (r.get("next") or {}).get("text")
    if nxt:
        out.append(_lt("active", linemsg.wrap("Next: {msg}", nxt)))
    return out


def _ly_msg(ly: Any) -> Dict[str, Any]:
    return linemsg.msg("{ly} ly", ly=round(float(ly), 1) if ly is not None else "–")


def _lines_jump(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    j = page.get("jump") or {}
    if not j.get("name"):
        return [_lt("na", linemsg.msg("No target selected and no route plotted."))]
    parts = [linemsg.msg("{name}", name=j["name"]), _ly_msg(j.get("ly")),
             linemsg.msg("star {star}", star=j.get("star_class") or "?")]
    if j.get("scoop"):
        parts.append(linemsg.msg("scoopable"))
    out = [_lt("active", linemsg.join(parts))]
    for c in j.get("checks") or []:
        state = "done" if c.get("state") == "done" else "warn" if c.get("warn") else "open"
        out.append(_lm(state, st, c.get("text")))
    return out


# the fuel warning's line (fuel_state)
FUEL_STATE_LINE = {"critical": "Fuel critical", "low": "Fuel low"}


def _lines_fuel(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    f = page.get("fuel") or {}
    if f.get("main") is None:
        return [_lt("na", linemsg.msg("Fuel unknown."))]
    jl = f.get("jumps_left")
    m = linemsg.join([linemsg.msg("{main} t of {cap} t", main=round(float(f["main"]), 1), cap=f.get("capacity") or "?"),
                      linemsg.msg("{jumps} full jumps", jumps="?" if jl is None else jl)])
    out = [_lt("warn" if f.get("state") and not f.get("calm") else "done", m)]
    if f.get("calm"):
        out.append(_lt("part", linemsg.msg("Fuel low, a scoop star lies ahead")))
    elif f.get("state"):
        out.append(_lt("warn", linemsg.msg(FUEL_STATE_LINE.get(f["state"], "Fuel {state}"), state=f["state"])))
    return out


def _lines_plan(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    p = page.get("plan")
    if not p:
        return [_lt("na", linemsg.msg("No active sphere."))]
    return [_lt("done" if p.get("done") == p.get("total") else "part",
                linemsg.join([linemsg.msg("Sphere {done}/{total}", done=p.get("done"), total=p.get("total")),
                              linemsg.msg("{eta}", eta=st.eta_text(p.get("hours")))]))]


def _lines_debrief(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    d = page.get("debrief") or {}
    s = d.get("session")
    out = []
    if s:
        mins = s.get("minutes")
        out.append(_lt("done" if s.get("closed") else "active", linemsg.join([
            linemsg.msg("Session: {systems} systems", systems=int(s.get("systems") or 0)),
            linemsg.msg("{ly} ly", ly=round(float(s.get("ly") or 0), 1)),
            linemsg.msg("{min} min", min=mins if mins is not None else "–"),
            linemsg.msg("{n} first", n=int(s.get("first") or 0))])))
    for r in d.get("systems") or []:
        dss = r.get("dss") or [0, 0]
        out.append(_lt("active" if r.get("open") else "done", linemsg.join([
            linemsg.msg("{name}", name=r.get("name") or "?"),
            linemsg.msg("FSS {fss}", fss="✓" if r.get("fss") else "–"),
            linemsg.msg("DSS {dss}/{dss_of}", dss=int(dss[0]), dss_of=int(dss[1])),
            linemsg.msg("bio {n}", n=int(r.get("bio") or 0))])))
    return out


def _lines_nn(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for x in page.get("nn") or []:
        out.append(_lm("warn", st, x.get("title")))
        out += [_lm("open", st, i) for i in x.get("items") or []]
    return out


def _lines_lamps(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not page.get("live"):
        return [_lt("na", linemsg.msg("No ship status yet."))]
    out = [_lt("active" if x["level"] == "advisory" else "warn", linemsg.msg(
        "{row} · {lamp}{prob}", row=LAMP_ROW.get(x["level"], x["level"]),
        lamp=LAMP_DETAIL.get(x.get("detail")) or LAMP_NAMES.get(x["key"], x["key"]),
        prob="?" if x.get("probable") else ""))
        for x in page.get("lamps") or [] if x.get("on")]
    return out or [_lt("done", linemsg.msg("All clear."))]


def _lines_target(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [_ln(state, text, m) for state, text, m in displaytarget.msg_lines(page)]


def _lines_surface(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [_ln(state, text, m) for state, text, m in displaysurface.msg_lines(page)]


def _lines_pad(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [_ln(state, text, m) for state, text, m in displaypad.msg_lines(page)]


def _lines_approach(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [_ln(state, text, m) for state, text, m in displayapproach.msg_lines(page)]


def _num(v: Any) -> Any:
    return "–" if v is None else v


def _lines_mining(st: Any, page: Dict[str, Any]) -> List[Dict[str, Any]]:
    m = page.get("mining")
    if not m:
        return []
    out = [_lt("active", linemsg.join([linemsg.msg("Hold: {limpets} limpets", limpets=_num(m.get("limpets"))),
                                       linemsg.msg("{ore} t ore", ore=_num(m.get("ore"))),
                                       linemsg.msg("{free} t free", free=_num(m.get("free")))])),
           _lt("open", linemsg.msg("Rate: {rate} t/h", rate=_num(m.get("per_hour"))))]
    last = m.get("last")
    if last:
        out.append(_lt("open", linemsg.join([
            linemsg.msg("Last rock: {name} {pct} %", name=_num(last.get("name")), pct=_num(last.get("pct"))),
            linemsg.msg("{content}", content=_num(last.get("content")))])))
    return out


_LINES = {"tasks": _lines_tasks, "jump": _lines_jump, "fuel": _lines_fuel, "flightplan": _lines_plan,
          "debrief": _lines_debrief, "nn": _lines_nn, "lamps": _lines_lamps, "target": _lines_target,
          "surface": _lines_surface, "mining": _lines_mining, "pad": _lines_pad,
          "approach": _lines_approach}


def _levels(st: Any, pages: List[Dict[str, Any]], res: Dict[str, Any], facts: Dict[str, Any],
            deb: Dict[str, Any], fuel_low: bool = False) -> None:
    """E8: each page's level and causes (systasks.PRIO, the one table) - the
    display runs the rules (call up, return, acknowledge) in its browser."""
    s = (deb.get("debrief") or {}).get("session") or {}
    causes = st.page_causes(res, facts, s.get("last") if s.get("closed") else None, fuel_low)
    for p in pages:
        p["causes"] = causes.get(p["id"]) or []
        p["level"] = st.page_level(p["causes"])


__all__ = ["build", "gather", "SCHEMA"]
