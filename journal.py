# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""EDMC's journal and dashboard hooks.

``journal_entry`` sends each journal event to the code that handles it;
``dashboard_entry`` follows Status.json (surface position, compass,
sampling distance, mining). Both run on EDMC's main thread and hand slow
work to worker threads.
"""

from __future__ import annotations

import calendar
import json
import threading
import time
from typing import Any, Dict, List, Optional

from . import groundmine
from . import journalgap
from . import journalscan
from . import lifesupport
from . import rebuywarn
from . import fuelguard
from . import wayfinderlive
from . import wayfindermode
from . import panelsweep
from . import permitmarks
from . import oneway
from . import miningstat
from . import overlay
from . import overlayscene
from . import shipstate
from . import shipsync
from . import suittemp
from . import surfacenav
from .biopredict import COLONY_RANGE_M, surface_distance_m
from .procgen import star_pos
from .sysdb import CURRENT
from .sysroute import calibrate_from_journal, leg_distance_ls
from .state import CFG, POSITION_EVENTS, ST, cfg_bool, logger
from . import cockpit
from . import cockpitinfo
from . import taskstrip
from . import threatlive
from . import eddcheck
from . import findlog
from . import panel
from . import planning
from . import routewin
from . import spherepause
from . import padhint
from . import approach
from . import leavecheck
from . import habzone
from . import learnreset
from . import survey
from . import uithread


def journal_entry(cmdr: str, is_beta: bool, system: str, station: str,
                  entry: Dict[str, Any], state: Dict[str, Any]) -> None:
    """
    EDMC hook: one journal event, on the main thread. Keeps the commander
    (name and FID), stores the event, then hands it to the one handler for
    its name (_HANDLERS); long work goes to worker threads. Never raises -
    errors are logged.
    """
    if not ST.db:
        return
    if not journalgap.journal_event(entry):
        return                  # 4.12.1: stored by the plugin while EDMC passed nothing on
    if entry.get("event") == "ShutDown":
        # PLUGINS.md: EDMC's synthetic "ShutDown" (game gone) and the game's
        # own "Shutdown" are distinct names - both mean the same here
        entry = dict(entry, event="Shutdown")
    ev = entry.get("event")
    _track_commander(cmdr, state)
    shipsync.journal(ev, entry, state, _resynced_loadout)   # 5.3 (S1): a Loadout EDMC lost
    _dispatch(ev, entry, cmdr, state)


def _resynced_loadout(lo: Dict[str, Any]) -> None:
    """5.3 (S1): a Loadout EDMC did not pass on, read from the journal by
    shipsync - fed through the plugin like one EDMC passed on (main thread)."""
    _dispatch("Loadout", dict(lo), ST.cmdr or "", {})


def _dispatch(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """Store the event, then hand it to the one handler for its name
    (_HANDLERS) and the add-ons. Never raises - errors are logged."""
    try:
        if not _before_ingest(ev, entry, state):
            return
        with ST.lock:
            ST.db.ingest_journal_event(entry)
        if ev == "NavRoute" and ST.active:
            # every hop of a plotted route is a confirmed system now
            survey._prune_queues()
        survey._measure_work(ev, entry)
        _supercruise_timing(ev, entry)
        _system_time(ev)
        _fuel_on_jump(ev, entry, state)
        wayfinderlive.note_event(ev, entry)     # WAYFINDER: panel selections without a route
        _wayfinder_goal(ev, entry)              # WF3: the goal reached switches WAYFINDER off
        handler = _HANDLERS.get(ev)
        if handler is not None:
            handler(ev, entry, cmdr, state)
        if ev == "FSDJump":
            wayfinderlive.on_jump(ST.fuel.max_jump if ST.fuel else None, panel._set_status)
        cockpitinfo.journal(ev, entry)       # 4.12: the overlay's situation column
        here = state.get("SystemName") or ST.cur_system   # EDMC's system, for a start mid-session
        threat = threatlive.journal(ev, entry, here)   # 5.4: the threat warning (its column item, its emergency list)
        taskstrip.journal(ev, entry)         # 5.3.0 (FL): the task flow add-on lines / block
        if threat and ev not in taskstrip.EVENTS and (taskstrip.panel_on() or taskstrip.overlay_on()):
            taskstrip.request()              # 5.4: the threat list only when the warning changed
        spherepause.journal(ev, entry)       # 5.3: return to a paused sphere, the control hint
        padhint.journal(ev, entry)           # B3: where the granted landing pad lies
        _approach_docking(ev, entry)         # 18.12.2026: grant -> pad block, end -> approach
        _approach_autodock(ev, entry)        # 19.12.2026: the docking computer's descent teaches nothing
        leavecheck.journal(ev, entry)        # PoC A2: open DSS / bio when the FSD starts a jump
        habzone.journal(ev, entry)           # PoC A4: the arrival star's habitable zones
    except Exception:
        logger.exception("journal_entry(%s) failed", ev)


def _track_commander(cmdr: str, state: Dict[str, Any]) -> None:
    """The commander of this event (name and FID); a switch resets what
    belongs to the previous one. Never raises."""
    try:
        if cmdr and cmdr != ST.cmdr:
            if ST.cmdr is not None:
                planning._commander_switched()
            ST.cmdr = cmdr
        fid = state.get("FID") if isinstance(state, dict) else None
        if fid and fid != ST.db.fid:
            with ST.lock:
                ST.db.set_commander(fid, cmdr)
            planning._apply_main_cmdr()
    except Exception:
        logger.exception("journal_entry: commander switch failed")


def _before_ingest(ev: str, entry: Dict[str, Any], state: Dict[str, Any]) -> bool:
    """What every event does before it is stored: the ship's position at a
    body, the mining overlay, the plotted route. False: do not store it (a
    NavRoute while harvesting plotted routes is switched off)."""
    # Before the handlers: any event naming a body updates where we are.
    # Inside the dispatch chain whichever branch matched first swallowed it,
    # and the marker stopped moving.
    if entry.get("BodyID") is not None and ev in POSITION_EVENTS:
        routewin._note_position(entry)
    _mining_event(ev, entry, state)
    _VEHICLE.feed(ev, entry)                 # 5.0 (own-3): SRV or Nomad for the left line
    _LIFE.feed(ev, entry, _event_ts(entry))  # 5.0 (R8): life support off - Loadout, AFMU repairs
    _REBUY.feed(ev, entry)                   # 5.1.0 (RB1): the rebuy and the credits at login
    oneway.RAW.feed(ev, entry)               # 5.2.0 (SG1): jumponium on board
    # EDMC enriches NavRoute with the full Route array
    if ev == "NavRoute" and entry.get("Route"):
        cockpit._note_navroute(entry.get("Route"))
        try:
            cockpit._maybe_route_check(list(ST.navroute))
        except Exception:
            logger.debug("route check not started", exc_info=True)
    elif ev == "NavRouteClear":
        ST.navroute = []
    return not (ev == "NavRoute" and not cfg_bool(CFG["harvest_navroute"], True))


def _mining_event(ev: str, entry: Dict[str, Any], state: Dict[str, Any]) -> None:
    """Mining: rock, hold, rate, session and limpets on the overlay - and
    since 4.12 the Rhino on the ground (groundmine)."""
    if ev in groundmine.EVENTS:
        try:
            if ST.ground.feed(entry, journalscan.event_time(entry)):
                _mining_overlay(force=True)
            if ev == "LaunchSRV" and ST.ground.in_rhino:
                _rhino_out()
        except Exception:
            logger.debug("ground mining failed", exc_info=True)
    if ev in miningstat.EVENTS or ev in miningstat.PLACE or ev == "Cargo":
        try:
            cargo = state.get("Cargo") if isinstance(state, dict) else None
            changed = ST.mine.feed(entry, cargo=cargo)
            if ev == "Loadout":             # 5.1.0: what the HOLD line knows - for the log
                logger.info("mining | %s: hold %d t, mining ship %s", entry.get("ShipName") or entry.get("Ship"),
                            ST.mine.capacity, ST.mine.miner)
            if changed or (ev == "Cargo" and (ST.mine.active() or ST.mine.flying)):
                _mining_overlay(force=True)
        except Exception:
            logger.debug("mining overlay failed", exc_info=True)


def _rhino_out() -> None:
    """4.12: the Rhino is out - one log line with both holds; without the
    ship's numbers (EDMC started mid-session) the journal is read again."""
    g = ST.ground
    logger.info("ground mining | Rhino out: ship %s of %s t", g.ship_cargo, g.ship_capacity)
    if g.ship_cargo is None or not g.ship_capacity:
        uithread._run_async(survey._bootstrap_ground, label="ground mining")


def _supercruise_timing(ev: str, entry: Dict[str, Any]) -> None:
    """
    Supercruise timing, measured on the legs the route actually plans:
    body A -> body B inside one system. The distance comes from the
    orbital positions of both bodies at the moment of the flight.
    Up to 4.2.0 every SupercruiseEntry -> Exit was paired with the
    *arrival distance* of the target (its distance from the arrival
    star), which is not the distance flown, so the fit ended at the
    edge of its grid. The first leg after a jump is left out on purpose:
    it also holds what you do on arrival (honk, FSS), not just flying.
    """
    if ev == "SupercruiseEntry":
        if (ST.last_body_name and ST.cur_id64
                and ST.last_body_sys == ST.cur_id64):
            ST._sc_start = (time.time(), ST.last_body_name)
        else:
            ST._sc_start = None
    elif ev in ("FSDJump", "CarrierJump", "Shutdown", "LoadGame",
                "Died", "Resurrect"):
        ST._sc_start = None
    elif ev == "SupercruiseExit":
        start = ST._sc_start
        ST._sc_start = None
        dest = entry.get("Body")
        if start and ST.cur_id64 and dest and dest != start[1]:
            _supercruise_leg(start, dest, time.time() - start[0])


def _supercruise_leg(start, dest: str, dt: float) -> None:
    """One measured leg: keep it and recalibrate every 8 legs."""
    if not 5 < dt < 3600:
        return
    with ST.lock:
        rows = ST.db.bodies_of(ST.cur_id64)
    d = leg_distance_ls(rows, start[1], dest, at=time.time())
    if d and d > 1.0:
        ST.sc_segments.append((d, dt))
        if len(ST.sc_segments) % 8 == 0:
            ST.cost_model = calibrate_from_journal(
                ST.sc_segments[-200:], ST.cost_model)
            logger.info("supercruise model recalibrated: %s",
                        ST.cost_model.as_dict())


def _system_time(ev: str) -> None:
    """Minutes spent per system, from jump to jump."""
    if ev in ("FSDJump", "CarrierJump"):
        if ST._sys_enter is not None:
            spent = (time.time() - ST._sys_enter) / 60.0
            if 0.5 < spent < 180.0:      # ignore pauses and instant hops
                ST.sys_minutes.append(spent)
                del ST.sys_minutes[:-60]
        ST._sys_enter = time.time()


def _fuel_on_jump(ev: str, entry: Dict[str, Any], state: Any = None) -> None:
    """Fuel used per jump with the ship's mass (SK2), the level after it,
    the hold (Cargo), and a warning when low. 5.3 (S3): a jump that fits
    not this ship is not learnt, and shipsync looks for the right one."""
    if ev == "Cargo":
        try:
            ST.fuel.feed(entry)
        except (TypeError, ValueError):
            pass
    if ev == "FSDJump" and entry.get("FuelUsed") is not None:
        try:
            ts = journalscan.event_time(entry)
            ST.fuel.feed(entry, ts=ts)
            why, ST.fuel.suspect = ST.fuel.suspect, None
            if why:
                shipsync.foreign_jump(why, entry, state, _resynced_loadout)
            fuelguard.calib_after_jump()               # CAL1: this jump calibrated the drive
            w = ST.fuel.warning()
            if w:
                logger.info("fuel | %s", w)
        except (TypeError, ValueError):
            pass


# ---------------------------------------------------------------------------
# One handler per event name. Each event reaches at most one of them (as in
# the if/elif chain they replace); all take (ev, entry, cmdr, state).
# ---------------------------------------------------------------------------

def _restart_route_clock() -> None:
    """
    A game (re)start in the same system: the next tick starts a fresh leg.

    5.1.1 (re-audit 01.12.): the leg that spans the time the game was
    closed is no flying - on 28.11. a three-hour break became one leg and
    the route said "pace 23.1x the estimate, 527 min left". The next tick
    starts the clock, and the pace is measured afresh from there.
    """
    ST.route_started = None


def _remember_place(entry: Dict[str, Any], cmdr: str) -> None:
    """
    Keep the place just arrived at, with its journal time and commander, in
    the database (20.12.2026): when the game rewrites the journal, this is
    the only record of it left for the next start (planning._resolve_current_system).
    """
    if not (ST.db and ST.cur_system and ST.cur_id64 and ST.cur_pos and entry.get("timestamp")):
        return
    rec = {"system": ST.cur_system, "id64": ST.cur_id64, "pos": list(ST.cur_pos),
           "ts": entry["timestamp"], "cmdr": cmdr or ST.cmdr}
    try:
        with ST.lock:
            ST.db.set_meta(journalscan.LAST_PLACE, json.dumps(rec))
    except Exception:
        logger.debug("last place not stored", exc_info=True)


def _on_arrival(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """FSDJump, Location, CarrierJump: a new current system."""
    ST.awaiting_position = False
    panelsweep.on_arrival(entry)          # WF2: a new place, a new panel sweep
    if entry.get("SystemAddress") != ST.cur_id64:
        ST.route_done.clear()
        ST.route_started = None
        ST.route_feedback = ""
    elif ev == "Location":
        _restart_route_clock()
    if entry.get("SystemAddress") != ST.last_body_sys:
        ST.last_body_id = None
        ST.last_body_sys = None
        ST.last_body_name = ""
    ST.cur_system = entry.get("StarSystem")
    ST.cur_id64 = entry.get("SystemAddress")
    pos = star_pos(entry.get("StarPos"))
    if pos:
        ST.cur_pos = pos
    _remember_place(entry, cmdr)
    if ST.active:
        survey._prune_queues()
        survey._resort_queues()
        uithread._ui(survey._copy_flight)
    eddcheck.backfill()                  # FX4: once per session, local
    fuelguard.request()                  # SG2: the nearest scoop star, in its own thread
    findlog.warm()                       # FX5: the briefing's find odds
    _note_star_class(ev, entry)           # KOMFORT: before the briefing and the fuel warning use it
    if ev == "FSDJump":
        cockpit._overlay_briefing("arrival", ST.cur_system, ST.cur_id64, ST.cur_star_class)
        findlog.on_jump(entry)           # FX3: V0 prediction of a find
        if ST.active:
            threading.Thread(target=planning._update_route_targets, daemon=True,
                             name="SHBOX-navroute").start()
            planning._maybe_extend()
    if ev == "CarrierJump":
        # the carrier moved with us: its position is the new system
        with ST.lock:
            ST.carrier = ST.db.get_carrier()
    planning._request_route()
    uithread._ui(panel._refresh)


def _on_carrier(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """CarrierLocation, CarrierStats: the own carrier's position."""
    with ST.lock:
        ST.carrier = ST.db.get_carrier()
    if ST.carrier:
        logger.info("fleet carrier now at %s", ST.carrier["system"])
        panel._set_status("carrier: %s" % ST.carrier["system"])
    uithread._ui(panel._refresh)


def _on_docked(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """Docked: only docking at a fleet carrier tells us something here."""
    if entry.get("StationType") == "FleetCarrier":
        _on_carrier(ev, entry, cmdr, state)


def _on_approach(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """ApproachBody, Touchdown: tick the body off the in-system route."""
    routewin._route_auto_tick(entry.get("Body") or entry.get("BodyName"),
                              "approach" if ev == "ApproachBody" else "landed")


def _on_loadout(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """Loadout: the ship, its mass step and FSD, its jump range and tank."""
    try:
        ST.fuel.feed(entry, cmdr)
    except (TypeError, ValueError, AttributeError):
        pass
    shipsync.publish_ship(entry)         # H3: the FIS compares it with its own Loadout
    mj = entry.get("MaxJumpRange")
    if mj:
        ST.max_jump = float(mj)
    fuelguard.request()                  # SG2: another ship, another reach


def _on_startup(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """StartUp (EDMC started with the game running): where we are, the
    plotted route, and a fresh look at the route's targets."""
    if entry.get("StarSystem"):
        ST.cur_system = entry["StarSystem"]
        ST.cur_id64 = entry.get("SystemAddress") or ST.cur_id64
        pos = star_pos(entry.get("StarPos"))
        if pos:
            ST.cur_pos = pos
        ST.awaiting_position = False
        ST.cur_star_class = _lookup_star_class()
    _restart_route_clock()
    if not ST.awaiting_position:
        uithread._run_async(survey._recheck_route, "game restart", label="route recheck")
    route = state.get("NavRoute") if state else None
    if route and route.get("Route"):
        cockpit._note_navroute(route.get("Route"))
    if route and cfg_bool(CFG["harvest_navroute"], True):
        with ST.lock:
            ST.db.ingest_journal_event({"event": "NavRoute",
                                        "Route": route.get("Route", [])})


def _on_liftoff(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """Liftoff: lifting off usually ends a pause spent on the surface."""
    uithread._run_async(survey._recheck_route, "lift-off", label="route recheck")


def _on_body_scan(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """Scans and signals of a body: queues, biology, route ticks."""
    if not ST.cur_id64 and entry.get("SystemAddress"):
        ST.cur_id64 = entry["SystemAddress"]
        ST.cur_system = (entry.get("StarSystem") or entry.get("SystemName")
                         or ST.cur_system)
    if ST.active:
        survey._prune_queues()
    if ev == "ScanOrganic":
        _bio_event(entry)
    if ev == "ScanOrganic" and entry.get("ScanType") == "Analyse":
        cockpit._bio_model_reset()          # one more find to learn from
    if ev in ("SAAScanComplete", "ScanOrganic"):
        routewin._route_auto_tick(entry.get("BodyName") or entry.get("Body"),
                                  "mapped" if ev == "SAAScanComplete" else "sampled")
    if ev == "SAASignalsFound":
        routewin._route_reopen_bio(entry.get("BodyName"))
    if ev in ("FSSAllBodiesFound", "SAAScanComplete", "ScanOrganic",
              "FSSBodySignals", "SAASignalsFound"):
        planning._request_route()
    uithread._ui(panel._refresh)


def _lookup_star_class() -> Optional[str]:
    """The current system's main star class from the plugin database (read only); None when unknown."""
    try:
        with ST.lock:
            return ST.db.star_class_of(ST.cur_id64) if ST.db is not None else None
    except Exception:
        logger.debug("star class lookup failed", exc_info=True)
        return None


def _note_star_class(ev: str, entry: Dict[str, Any]) -> None:
    """KOMFORT: the new current system's main star class. The journal's FSDJump, Location and CarrierJump
    carry none, the Hyperspace StartJump before the jump does: used for the FSDJump with the same
    SystemAddress, never for another system. Else the database (NavRoute, EDSM, scans) knows it, or nothing."""
    cls = entry.get("StarClass") or None
    js, ST.jump_star = ST.jump_star, None
    if not cls and ev == "FSDJump" and js and js[0] == entry.get("SystemAddress"):
        cls = js[1]
    ST.cur_star_class = cls or _lookup_star_class()


def _on_start_jump(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """StartJump: a hyperspace jump names the destination star's class and address (KOMFORT)."""
    if entry.get("JumpType") == "Hyperspace":
        ST.jump_star = (entry.get("SystemAddress"), entry.get("StarClass") or None)


def _on_load_game(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """LoadGame: a class of before is dropped; the database may know the system's (KOMFORT)."""
    ST.jump_star = None
    ST.cur_star_class = _lookup_star_class()


def _on_fsd_target(ev: str, entry: Dict[str, Any], cmdr: str, state: Dict[str, Any]) -> None:
    """FSDTarget: the briefing for the selected system; a probe target
    selected in the galaxy map is confirmed."""
    nm = entry.get("Name")
    oneway.REMAINING = entry.get("RemainingJumpsInRoute")      # SG1: only a single jump is checked
    cockpit._overlay_briefing("target", nm, entry.get("SystemAddress"),
                              entry.get("StarClass"))
    eddcheck.check_target(entry)         # FX4: EDD by id64 before the jump
    wayfinderlive.on_target(entry, _wayfinder_brief)    # WAYFINDER: rate the panel selection
    panelsweep.note_target(entry)        # WF2: a selected system exists - stored when unknown
    permitmarks.note_target(entry)       # WF4: the hint where the target carries an own permit mark
    t = survey.current_probe()
    if t and nm == t.name:
        panel._set_status("confirmed: %s" % nm)
        if ST.active:
            survey._prune_queues()
    if ST.active:
        survey._prune_known_probes()
    uithread._ui(panel._refresh)


def _wayfinder_brief(entry: Dict[str, Any]) -> None:
    """Main thread: the target briefing again, now with WAYFINDER's rating."""
    cockpit._overlay_briefing("target", entry.get("Name"), entry.get("SystemAddress"),
                              entry.get("StarClass"))


_HANDLERS = {
    "FSDJump": _on_arrival,
    "Location": _on_arrival,
    "CarrierJump": _on_arrival,      # also refreshes the carrier (see there)
    "CarrierLocation": _on_carrier,
    "CarrierStats": _on_carrier,
    "StartJump": _on_start_jump,
    "LoadGame": _on_load_game,
    "Docked": _on_docked,
    "ApproachBody": _on_approach,
    "Touchdown": _on_approach,
    "Loadout": _on_loadout,
    "StartUp": _on_startup,
    "Liftoff": _on_liftoff,
    "Scan": _on_body_scan,
    "SAAScanComplete": _on_body_scan,
    "SAASignalsFound": _on_body_scan,
    "FSSBodySignals": _on_body_scan,
    "FSSDiscoveryScan": _on_body_scan,
    "FSSAllBodiesFound": _on_body_scan,
    "ScanOrganic": _on_body_scan,
    "FSDTarget": _on_fsd_target,
}


TRACK_STEP_M = 25.0       # store a point after this much movement ...
TRACK_MIN_S = 10.0        # ... or after this long when moved at least 3 m
TRACK_MAX_ALT = 25000.0   # metres: higher than this is flying, not exploring


def _surface_status(entry: Dict[str, Any]) -> None:
    """
    Status.json on or near a body: extend the surface track and update the
    exobiology distance line. The track exists nowhere else - the journal
    has no position stream - so it only grows while the plugin runs.
    """
    if not ST.db or "Flags" not in entry:
        return
    with ST.lock:
        pos = ST.db.note_status(entry)
    ST.status_dest = entry.get("Destination") or None     # the approach aid's target
    _glide_watch(entry, pos)
    if not pos or not ST.cur_id64:
        ST.last_track = None
        ST.approach_track.reset()
        _surface_left()
        return
    radius = float(pos.get("radius") or 0.0)
    alt = pos.get("alt")
    low = pos["landed"] or pos["mode"] != "ship" or (alt is not None and alt < TRACK_MAX_ALT)
    now = time.time()
    ST.approach_track.feed(pos, radius, now)      # only real fixes: the keep-alive redraw repeats the last
    _surface_route(pos["landed"] or pos["mode"] != "ship")
    if low and radius > 0:
        last = ST.last_track
        moved = (surface_distance_m(last["lat"], last["lon"], pos["lat"], pos["lon"], radius)
                 if last and last["body"] == pos["body"] else None)
        if (moved is None or moved >= TRACK_STEP_M or last["mode"] != pos["mode"]
                or (now - last["t"] >= TRACK_MIN_S and moved >= 3.0)):
            with ST.lock:
                ST.db.add_track_point(ST.cur_id64, pos, now)
            ST.last_track = dict(pos, t=now)
    _nav_overlay(pos, radius, now, low)
    _bio_distance_line(pos, radius, now)
    # 4.12: Status.json is quiet while you stand still - the compass is
    # redrawn from the last fix so it does not run out (it showed only
    # when a side panel was opened, which writes Status.json)
    ST._nav_args = (pos, radius, low) if low and radius > 0 else None
    if ST._nav_args:
        _nav_keep_start()


def _glide_watch(entry: Dict[str, Any], pos: Optional[Dict[str, Any]]) -> None:
    """18.12.2026: log where the game's glide begins and ends (Status.json
    Flags2), with the distance to the approach target; keep both ends as the
    approach's leg (the localizer's course, whether the glide is over) and
    learn the glide end from those near the target (approach.learn_glide_end).
    The glide's end opens the window for the sink rates (_sink_note) -
    not while the docking computer flies (_approach_autodock)."""
    glide = bool(int(entry.get("Flags2") or 0) & approach.GLIDE_BIT)
    if glide == ST._glide:
        return
    ST._glide = glide
    ST.approach_leg = approach.leg_edge(ST.approach_leg, glide, pos, time.time())
    ST.sink_open = not glide and not ST.autodock   # the sink rates count from the glide's end on ...
    if glide:
        ST.sink_samples = []                       # ... of a new approach
        _approach_reset()
    target = ST._approach_target
    res = approach.solve(pos, target, pos.get("radius"), end_alt=_glide_end_alt()) if pos and target else None
    logger.info(approach.glide_note(glide, (pos or {}).get("alt"), res))
    if not glide and res:
        _learn_glide_end((pos or {}).get("alt"), res["dist_m"])


def _approach_reset() -> None:
    """20.12.2026: the commander reset the approach learning in the FIS
    (learn_reset.json "approach"): forget the glide ends and the sink rates
    once, at the next approach (approach.reset_pending)."""
    since = learnreset.since(survey._learn_marks(), "approach")
    if not ST.db:
        return
    with ST.lock:
        applied = ST.db.get_meta(approach.RESET_KEY)
    if not approach.reset_pending(since, applied):
        return
    with ST.lock:
        ST.db.set_meta(approach.GLIDE_END_KEY, "[]")
        ST.db.set_meta(approach.SINK_KEY, "{}")
        ST.db.set_meta(approach.RESET_KEY, repr(since))
    ST.glide_ends, ST.sink_book = [], {}
    logger.info("approach | learning reset in the FIS - glide ends and sink rates forgotten")


def _glide_end_alt() -> float:
    """The learnt glide end height (database meta, read once)."""
    if ST.glide_ends is None:
        _approach_reset()
    if ST.glide_ends is None:
        try:
            with ST.lock:
                raw = ST.db.get_meta(approach.GLIDE_END_KEY) if ST.db else None
            ST.glide_ends = [float(v) for v in json.loads(raw)] if raw else []
        except (ValueError, TypeError):
            ST.glide_ends = []
    return approach.glide_end_alt(ST.glide_ends)


def _sink_book() -> Dict[str, Any]:
    """The learnt sink rates after the glide per ship type and gravity band (database meta, read once)."""
    if ST.sink_book is None:
        _approach_reset()
    if ST.sink_book is None:
        try:
            with ST.lock:
                raw = ST.db.get_meta(approach.SINK_KEY) if ST.db else None
            book = json.loads(raw) if raw else {}
            ST.sink_book = book if isinstance(book, dict) else {}
        except (ValueError, TypeError):
            ST.sink_book = {}
    return ST.sink_book


def _ship_type() -> Optional[str]:
    return getattr(ST.fuel, "ship_type", None) if ST.fuel else None


def _sink_plan() -> Dict[str, Any]:
    """The sink rate to plan with on this body (approach.sink_plan)."""
    return approach.sink_plan(_sink_book(), _ship_type(), ST.approach_g)


def _sink_note(res: Optional[Dict[str, Any]]) -> None:
    """One more sink rate of this approach when the fix teaches (approach.sink_samples):
    only from the glide's end until over the station (the final, the last km) -
    18.12.2026: the way down there and a hop to another pad without a glide
    made the learnt rate too low. 19.12.: not while the docking computer flies."""
    if not ST.sink_open or ST.autodock:
        return
    if res and res.get("state") == "final":
        ST.sink_open = False
        return
    v = approach.sink_samples(res)
    if v is not None:
        ST.sink_samples.append(v)


def _learn_sink() -> None:
    """Down after an approach: its sink rates after the glide teach the ship
    type's gravity band (database meta, the FIS reads it too)."""
    samples, ST.sink_samples = ST.sink_samples, []
    book = approach.learn_sink(_sink_book(), _ship_type(), samples, ST.approach_g)
    if book is None or not ST.db:
        return
    ST.sink_book = book
    with ST.lock:
        ST.db.set_meta(approach.SINK_KEY, json.dumps(book))
    plan = _sink_plan()
    logger.info("approach | sink rate learnt: %.0f m/s for %s, gravity band %s (%s here, %d approaches)",
                plan["sink"], _ship_type() or "?", plan["band"],
                "?" if ST.approach_g is None else "%.2f g" % ST.approach_g, plan["n"])


def _sink_down(pos: Dict[str, Any]) -> None:
    """Down: the window for sink rates closes until the next glide's end, and
    the approach's sink rates teach (_learn_sink)."""
    if pos.get("landed") or pos.get("docked") or pos.get("mode") != "ship":
        ST.sink_open = False
        if ST.sink_samples:
            _learn_sink()


def _learn_glide_end(alt: Any, dist: float) -> None:
    """One more glide end near the target: kept in the database's meta (the FIS reads it too)."""
    before = _glide_end_alt()
    ends = approach.learn_glide_end(ST.glide_ends, alt, dist)
    if ends is None or not ST.db:
        return
    ST.glide_ends = ends
    with ST.lock:
        ST.db.set_meta(approach.GLIDE_END_KEY, json.dumps(ends))
    logger.info("approach | glide end learnt: %.1f km (was %.1f km, from %d glides)",
                approach.glide_end_alt(ends) / 1000.0, before / 1000.0, len(ends))


NAV_KEEP_MS = 2000        # compass redraw while near a body and Status.json is quiet


def _nav_keep_start() -> None:
    """Start the compass redraw (main thread; one timer at a time)."""
    if ST._nav_timer or panel._frame is None:
        return
    ST._nav_timer = True
    try:
        panel._frame.after(NAV_KEEP_MS, _nav_keepalive)
    except Exception:                         # EDMC is closing
        ST._nav_timer = False


def _nav_keepalive() -> None:
    """Every NAV_KEEP_MS while near a body: the compass from the last fix."""
    ST._nav_timer = False
    args = ST._nav_args
    if not args:
        return
    try:
        if time.time() - ST._nav_shown >= NAV_KEEP_MS / 1000.0:
            pos, radius, low = args
            _nav_overlay(pos, radius, time.time(), low)
        if ST.ground.in_rhino:
            _mining_overlay()                # the ground block: rig and holds stay too
    except Exception:
        logger.debug("nav keep-alive failed", exc_info=True)
    _nav_keep_start()


def _surface_route(on_ground: bool) -> None:
    """4.12: landed, in the SRV or on foot the route block steps aside -
    the compass is what counts there; back when you lift off."""
    ov = getattr(ST, "overlay", None)
    if ov is not None:
        ov.mute_route(on_ground, "surface")


def _surface_left() -> None:
    """Away from the body: no compass to keep, the route block back."""
    if ST._nav_args is not None:
        ST._nav_args = None
        ov = getattr(ST, "overlay", None)
        if ov is not None:
            ov.clear("nav")
    _surface_route(False)


NAV_EVERY_S = 1.0         # compass refresh while a position is reported
NAV_LOST_S = 30.0         # how often the compass looks at the loss marks again


def _nav_lost(sys_id64: int, body_id: Optional[int]) -> List[str]:
    """Loss marks of this body for the commander playing (caller holds ST.lock)."""
    try:
        return ST.db.lost_of_body(ST.db.view_fid(CURRENT), sys_id64, body_id)
    except Exception:
        logger.debug("nav: lost marks failed", exc_info=True)
        return []


def _nav_overlay(pos: Dict[str, Any], radius: float, now: float, low: bool) -> None:
    """
    Overlay compass: direction and distance to the parked SRV, the parked
    ship, unfinished species and earlier finds on this body. Status.json
    reports the position in orbital cruise as well, so on the way down the
    same block lists what is known on the body ("KNOWN POINTS").
    """
    ov = getattr(ST, "overlay", None)
    if (ov is None or not ov.enabled or radius <= 0 or not ST.cur_id64
            or not cfg_bool(CFG["overlay_nav"], True) or now - ST._nav_shown < NAV_EVERY_S):
        return
    ST._nav_shown = now
    # a crash writes no surface mark: look at the loss marks twice a minute
    key = (ST.cur_id64, pos["body"], ST.db.marks_rev, int(now // NAV_LOST_S))
    c = ST._nav_cache
    if c is None or c[0] != key:
        with ST.lock:
            marks = [dict(m) for m in ST.db.marks_of(ST.cur_id64, pos["body"])]
            r = ST.db.cx.execute("SELECT body_id, sig_bio, genuses, gravity, mass_em FROM bodies WHERE "
                                 "sys_id64=? AND name=?", (ST.cur_id64, pos["body"])).fetchone()
            lost = _nav_lost(ST.cur_id64, r["body_id"] if r else None)
        genera = [g for g in ((r["genuses"] if r else None) or "").split(",") if g]
        c = ST._nav_cache = (key, marks, r["sig_bio"] if r else None, genera, lost, r["body_id"] if r else None)
        # 18.12.: the gravity for the approach's sink rate - the scan's, else from the body's size
        ST.approach_g = approach.body_gravity_g(r["gravity"] if r else None, radius, r["mass_em"] if r else None)
        _bio_resume(pos["body"], marks)
    if surfacenav.hover_gone(c[1], pos, radius):
        # 4.12: the SRV went too far - the hovering ship has flown off now
        with ST.lock:
            # game time of the fix (journal time), the PC clock only without one
            ST.db.mark_ship_gone(ST.cur_id64, pos["body"],
                                 time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(pos.get("gt") or now)),
                                 pos["lat"], pos["lon"])
        logger.info("surface | the hovering ship has flown off (SRV over %.0f m away) - recall it",
                    surfacenav.SHIP_LEAVE_M)
    lines = surfacenav.compass_lines(pos, c[1], radius, sig_bio=c[2], genera=c[3],
                                     colours=overlay.COL, orbit=not low, lost=c[4], now=now,
                                     hide_done=cfg_bool(CFG["overlay_bio_hide_done"], False))
    lines = _approach_lines(pos, radius, c[1], c[5]) + lines
    if lines:
        ov.show_nav(lines, seconds=4)
    ov.show_ils(ST._approach_res, 4, approach.ils_text(ST._approach_res))   # 18.12.: the G/S and LOC scales


def _approach_lines(pos: Dict[str, Any], radius: float, marks: List[Any], body_id: Any) -> List[Any]:
    """17.12.2026: the descent profile to the targeted settlement on this body
    (approach.py) - up to five lines on top of the compass; one pale line when
    the target is a settlement here whose place is not known yet. 18.12.:
    shown only while armed (approach.Arming: not again after landing there
    or leaving its area until 30 km away or up), the call at 7.5 km, and from
    the docking grant the pad block instead."""
    arm = ST.approach_arm
    dest = ST.status_dest or {}
    name = dest.get("Name_Localised") or dest.get("Name")
    ST._approach_target = ST._approach_res = None
    _sink_down(pos)
    if arm.grant is not None:
        return _pad_block(pos, radius, marks, name)
    if not name or str(name).startswith("$") or name == pos.get("body"):
        arm.target(None)
        return []
    arm.target(name)
    target = approach.find_target(marks, name)
    down = pos.get("landed") or pos.get("docked") or pos.get("mode") != "ship"
    if target is None:
        here = body_id is not None and dest.get("Body") == body_id and dest.get("System") == ST.cur_id64
        return approach.unknown_line(name, overlay.COL) if here and not down else []
    ST._approach_target = target
    now = time.time()
    d = surface_distance_m(pos["lat"], pos["lon"], target["lat"], target["lon"], radius) if radius > 0 else None
    called = arm.called
    if d is None or not arm.update(d, pos.get("alt"), bool(down), now):
        return []
    if arm.called and not called:
        logger.info("approach | %s in reach (%.1f km) - docking can be requested", target["name"], d / 1000.0)
    res = ST._approach_res = approach.solve(pos, target, radius, ST.approach_track.speed(now), ST.approach_leg,
                                            _glide_end_alt(), now, _sink_plan())
    _sink_note(res)
    lines = approach.lines(res, pos.get("heading"), overlay.COL)
    if lines and arm.calling(now):
        lines.insert(1, approach.call_line(overlay.COL))
    return lines


def _pad_block(pos: Dict[str, Any], radius: float, marks: List[Any], name: Any) -> List[Any]:
    """18.12.2026: from the docking grant until down - the pad, the altitude,
    the way to the pad when an own docking taught where it lies, else to the
    settlement's point (approach.pad_lines), and the speed for the way there."""
    grant = ST.approach_arm.grant or {}
    if pos.get("landed") or pos.get("docked") or pos.get("mode") != "ship":
        return []
    place = approach.pad_place(marks, grant.get("station"), grant.get("pad"))
    target = approach.find_target(marks, grant.get("station")) or approach.find_target(marks, name)
    now = time.time()
    speed = ST.approach_track.speed(now)
    aim = place or target                          # 18.12.: the speed hint to the pad, else the settlement
    res = approach.solve(pos, {"name": aim.get("label") or aim.get("name"), "lat": aim["lat"], "lon": aim["lon"]},
                         radius, speed, ST.approach_leg, _glide_end_alt(), now, _sink_plan()) if aim else None
    _sink_note(res)
    return approach.pad_lines(grant, pos, radius, place, target, speed, overlay.COL, res)


def _approach_docking(ev: str, entry: Dict[str, Any]) -> None:
    """18.12.2026: the docking grant hands the approach over to the pad block;
    docked, cancelled, timed out, denied or gone hands it back."""
    if ev == "DockingGranted":
        ST.approach_arm.granted(entry.get("LandingPad"), entry.get("StationName_Localised")
                                or entry.get("StationName"))
    elif ev in padhint.END_EVENTS:
        ST.approach_arm.ended()
        ST.autodock = False


AUTODOCK_MUSIC = "DockingComputer"   # the game's music while the docking computer flies the ship


def _approach_autodock(ev: str, entry: Dict[str, Any]) -> None:
    """19.12.2026 (Broo's Legacy, Anaconda): the docking computer flies from
    its music on - its descent is not the pilot's, so this approach's sink
    rates are dropped and the window stays shut (_sink_note, _glide_watch);
    another track or the end of the docking (_approach_docking) ends it."""
    if ev != "Music":
        return
    ST.autodock = entry.get("MusicTrack") == AUTODOCK_MUSIC
    if ST.autodock and (ST.sink_open or ST.sink_samples):
        logger.info("approach | docking computer flies - this approach teaches no sink rate")
    if ST.autodock:
        ST.sink_open, ST.sink_samples = False, []


MINE_EVERY_S = 5.0


def _mining_overlay(force: bool = False) -> None:
    """Overlay mining block (at most five lines) while you mine; gone ten
    minutes after the last mining event."""
    ov = getattr(ST, "overlay", None)
    if ov is None or not ov.enabled or not cfg_bool(CFG["overlay_mining"], True):
        return
    now = time.time()
    if ST.ground.in_rhino:
        _ground_overlay(ov, now, force)
        return
    _hold_capacity_check(now)
    if not ST.mine.active(now):
        ov.mute_route(False)                 # the route targets come back
        _flight_hold(ov, now, force)
        return
    ov.mute_route(True)                      # while mining they are no help
    if not force and now - ST._mine_shown < MINE_EVERY_S:
        return
    ST._mine_shown = now
    if ov.show_mining(ST.mine.lines(now, overlay.COL), seconds=30):
        ST._mine_drawn = True


HOLD_RETRY_S = 60.0


def _hold_capacity_check(now: float) -> None:
    """5.1.0 (user 24.11.): mining or flying out with no hold capacity known
    (HOLD showed limpets and ore, no free room) - read the newest journal's
    Loadout in a worker, at most once a minute."""
    m = ST.mine
    if m.capacity or not (m.flying or m.active(now)) or now - ST._mine_cap_asked < HOLD_RETRY_S:
        return
    ST._mine_cap_asked = now
    logger.info("mining | hold capacity unknown - reading it from the journal")
    uithread._run_async(survey._bootstrap_mining, label="mining hold")


def _flight_hold(ov: Any, now: float, force: bool) -> None:
    """MO1 (5.1.0): no mining session - in a mining ship in flight only the
    HOLD line (free room), else the block goes."""
    lines = ST.mine.flight_lines(overlay.COL)
    if not lines:
        if ST._mine_drawn:
            ov.clear("mine")
            ST._mine_drawn = False
        return
    if not force and now - ST._mine_shown < MINE_EVERY_S:
        return
    ST._mine_shown = now
    if ov.show_mining(lines, seconds=30):
        ST._mine_drawn = True


def _ground_overlay(ov: Any, now: float, force: bool) -> None:
    """4.12: in the Rhino the mining block is the ground block - the rig being
    collected, the Rhino's hold and what the ship takes (groundmine)."""
    if not force and now - ST._mine_shown < MINE_EVERY_S:
        return
    ST._mine_shown = now
    if ov.show_mining(ST.ground.lines(now, overlay.COL), seconds=30):
        ST._mine_drawn = True


def _bio_resume(body: str, marks: List[Dict[str, Any]]) -> None:
    """After an EDMC restart mid-sampling: pick up the species in progress."""
    if ST.bio_active is not None:
        return
    todo = [s for s in surfacenav.body_state(marks)["species"]
            if not s["analysed"] and s["points"] and s["samples"] < 3]
    if todo:
        s = max(todo, key=lambda x: x["last"] or "")
        ST.bio_active = {"body": body, "species": s["species"], "genus": s["genus"],
                         "points": list(s["points"])}


def _bio_distance_line(pos: Dict[str, Any], radius: float, now: float) -> None:
    """Overlay: distance to the previous samples of the species in progress."""
    b = ST.bio_active
    if not b or b["body"] != pos["body"] or radius <= 0 or not b["points"]:
        return
    if now - ST._bio_shown < 1.0:
        return
    ST._bio_shown = now
    rng = COLONY_RANGE_M.get(b["genus"] or "")
    near = min(surface_distance_m(la, lo, pos["lat"], pos["lon"], radius)
               for la, lo in b["points"])
    ok = rng is not None and near >= rng
    head = "BIO > %s  %d/3" % ((b["species"] or "?")[:30], len(b["points"]) + 1)
    if rng is None:
        line = ("%.0f m from nearest sample (range unknown)" % near, overlay.COL["dim"])
    else:
        line = ("%.0f m / %d m  %s" % (near, rng, "OK - sample here" if ok else "too close"),
                overlay.COL["data"] if ok else overlay.COL["warn"])
    ov = getattr(ST, "overlay", None)
    if ov is not None and ov.enabled:
        ov.show_bio([(head, overlay.COL["head"]), line], seconds=6)


def _bio_event(entry: Dict[str, Any]) -> None:
    """Follow Log -> Sample -> Analyse of one species for the distance line."""
    kind = entry.get("ScanType")
    pos = ST.db._pos if ST.db else None
    body = pos["body"] if pos else None
    species = entry.get("Species_Localised") or entry.get("Species")
    genus = entry.get("Genus_Localised") or entry.get("Genus")
    if kind == "Analyse":
        ST.bio_active = None
        ov = getattr(ST, "overlay", None)
        if ov is not None:
            ov.show_bio([("BIO > %s analysed" % (species or "?")[:30], overlay.COL["data"])],
                        seconds=6)
        return
    if kind not in ("Log", "Sample") or not pos:
        return
    b = ST.bio_active
    if kind == "Log" or not b or b["species"] != species or b["body"] != body:
        b = ST.bio_active = {"body": body, "species": species, "genus": genus, "points": []}
    b["points"].append((pos["lat"], pos["lon"]))


def dashboard_entry(cmdr: str, is_beta: bool, entry: Dict[str, Any]) -> None:
    """EDMC hook: Status.json changed, on the main thread. Surface position,
    the overlay's focus, mining, fuel, and the selected destination (the
    Destination field carries the id64 of any selected target). Never raises."""
    try:
        _surface_status(entry)
    except Exception:
        logger.debug("surface status failed", exc_info=True)
    # Which game screen is in front - the overlay steps aside for the maps,
    # FSS, DSS, codex and station services. Before any other check: it must
    # work even with destination harvesting switched off.
    ov = getattr(ST, "overlay", None)
    if ov is not None and "Flags" in entry:
        try:
            ov.set_focus(entry.get("GuiFocus", 0))
        except Exception:
            logger.debug("overlay focus failed", exc_info=True)
    try:
        overlayscene.dashboard(entry)        # 5.3: which blocks the scene shows
        ST.mine.status(entry)                # target hotspot -> material
        ST.ground.status(entry)              # 4.12: the Rhino's load between events
        cockpitinfo.dashboard(entry)         # 4.12: danger - unsold data at stake
        if threatlive.dashboard(entry) and (taskstrip.panel_on() or taskstrip.overlay_on()):
            taskstrip.request()              # 5.4: the threat list closes when it is quiet
        taskstrip.dashboard(entry)           # 5.3.0 (FL): emergency lists
        journalgap.status_tick()             # 4.12.1: EDMC quiet, the journal not?
        panelsweep.check_fis_file()          # WF2: "panel checked" from the FIS
        _wayfinder_mode()                    # WF3: the FIS's WAYFINDER switch
        _mining_overlay()                    # rate and ages move on; at most every 5 s
    except Exception:
        logger.debug("mining overlay failed", exc_info=True)
    _state_overlay(entry)                    # 5.0 (own-3): its own guard - a mining error must not hide it
    if not ST.db or not cfg_bool(CFG["harvest_destination"], True):
        return
    try:
        _status_fuel(entry)
        _status_destination(entry)
    except Exception:
        logger.exception("dashboard_entry failed")


_SUIT = suittemp.SuitWatch()
_VEHICLE = shipstate.VehicleWatch()
_LIFE = lifesupport.LifeSupportWatch()
_REBUY = rebuywarn.RebuyWatch()


def _event_ts(entry: Dict[str, Any]) -> Optional[float]:
    """A journal event's time as Unix time, or None."""
    try:
        return float(calendar.timegm(time.strptime(str(entry.get("timestamp"))[:19], "%Y-%m-%dT%H:%M:%S")))
    except (TypeError, ValueError):
        return None


def _life_lines(entry: Dict[str, Any], now: float) -> List[Any]:
    """R8: the red line while life support is (probably) off; an INFO line
    in the log at every change."""
    verdict, changed = _LIFE.check(entry.get("Flags"), now)
    if changed:
        logger.info("life support | %s", "%s (%s)" % (verdict["state"], verdict["why"]) if verdict else "on")
    return lifesupport.overlay_lines(verdict)


def _wayfinder_mode() -> None:
    """WF3, main thread at Status.json updates: the FIS's WAYFINDER switch
    (one stat; the file is read only when it changed)."""
    if ST.db is None:
        return
    with ST.lock:
        got = wayfindermode.check_file(ST.db, ST.cmdr)
    if got is True:
        g = wayfindermode.MODE.state.get("goal") or {}
        logger.info("wayfinder | on (FIS), goal %s %s", g.get("kind"), g.get("name") or "")
        panel._set_status("%s on - goal %s" % (wayfindermode.LABEL, g.get("name") or "out of the region"))
        fuelguard.request()                  # the NAV panel's range for the fuel stop
    elif got is False:
        _wayfinder_off("off (FIS)")


def _wayfinder_goal(ev: str, entry: Dict[str, Any]) -> None:
    """WF3, every journal event: arriving at the goal switches WAYFINDER off."""
    if not wayfindermode.active() or ST.db is None:
        return
    with ST.lock:
        done = wayfindermode.on_event(ev, entry, ST.db)
    if done:
        _wayfinder_off("goal reached")


def _wayfinder_off(why: str) -> None:
    """WF3: WAYFINDER went off - its overlay lines go at once, the ranges are
    the normal ones again."""
    wayfinderlive.WAY.clear()
    logger.info("wayfinder | %s", why)
    ov = getattr(ST, "overlay", None)
    if ov is not None:
        try:
            ov.clear("brief")                # the briefing with WAYFINDER's lines
        except Exception:
            logger.debug("overlay clear failed", exc_info=True)
    panel._set_status("%s off - %s" % (wayfindermode.LABEL, why))
    fuelguard.request()                      # the fuel stop with the normal range


def _state_overlay(entry: Dict[str, Any]) -> None:
    """The left line: out of supercruise gear, lights, hardpoints still out
    in the ship, SRV or Nomad (shipstate, setting "overlay_state"), then
    CALIBRATING FUEL USE while the fuel model is not calibrated (CAL1); on foot
    in heat or cold the suit's health and time left (suittemp, setting
    "overlay_suit"); first of all life support off (lifesupport, R8); when
    nothing else is to say, credits short of the rebuy (rebuywarn, RB1,
    setting "overlay_rebuy", off by default).
    Never raises; a failure is logged once."""
    global _STATE_FAILED
    ov = getattr(ST, "overlay", None)
    if ov is None or ("Flags" not in entry and "Flags2" not in entry):
        return
    try:
        use = overlayscene.state_allowed()           # 5.3: what the scene keeps (docked: warnings only)
        lines: List[Any] = _life_lines(entry, time.time()) if ov.enabled else []
        lines = lines if "life" in use else []
        if not lines and ov.enabled and "fuel" in use:
            lines = fuelguard.lines(entry.get("Flags"))      # SG2: fuel low / critical
        if not lines and ov.enabled and "suit" in use and cfg_bool(CFG["overlay_suit"], True):
            lines = _SUIT.feed(time.time(), entry.get("Flags2"), entry.get("Health"), entry.get("Temperature"))
        if not lines and ov.enabled and "ship" in use and cfg_bool(CFG["overlay_state"], True):
            lines = shipstate.reminder_lines(entry.get("Flags"), _VEHICLE.kind)
        if not lines and ov.enabled and "fuel" in use:       # CAL1: fuel use still assumed
            lines = fuelguard.calib_lines(entry.get("Flags"))
        if not lines and ov.enabled and "wayfinder" in use:  # WF3: WAYFINDER on / goal reached / hint
            mark = permitmarks.here_or_target(ST.cur_system, ST.cur_id64)     # WF4
            lines = wayfindermode.state_lines(wayfinderlive.WAY.blocked or mark, panelsweep.panel_ly(), marked=mark)
        rebuy = _REBUY.lines(entry)                  # always fed: Balance is live
        if not lines and ov.enabled and "rebuy" in use and cfg_bool(CFG["overlay_rebuy"], False):
            lines = rebuy
        ov.show_state(lines)
    except Exception:
        if not _STATE_FAILED:
            logger.warning("overlay | still-out line failed", exc_info=True)
        _STATE_FAILED = True


_STATE_FAILED = False


def _status_fuel(entry: Dict[str, Any]) -> None:
    """The main tank's level from Status.json."""
    fuel = entry.get("Fuel") or {}
    if fuel.get("FuelMain") is not None:
        try:
            ST.fuel.level = float(fuel["FuelMain"])
        except (TypeError, ValueError):
            pass


def _status_destination(entry: Dict[str, Any]) -> None:
    """A newly selected destination: a system selected in the galaxy map is
    confirmed to exist - store it, and drop it from the queues."""
    dest = entry.get("Destination")
    if not dest:
        return
    a = dest.get("System")
    if not a or a == ST.last_dest_id64:
        return
    ST.last_dest_id64 = a
    with ST.lock:
        new = ST.db.ingest_status_destination(dest)
    if new:
        logger.info("new system confirmed via target selection: %s", new)
        panel._set_status("confirmed: %s" % new)
        if ST.active:
            survey._prune_queues()
            survey._prune_known_probes()
    uithread._ui(panel._refresh)
