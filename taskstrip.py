# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.3.0 (FL): the task flow of the current system in the plugin - two add-on
lines in EDMC's panel ("Tasks", "Next") and an add-on overlay block, both
switched off by default (EDMC settings; the FIS reads them from EDMC's
config.toml, read only). The existing lines (Fly, Probe,
Here, the route) and blocks (NEXT TARGETS, SITUATION) stay as they are.

journal() and dashboard() run on EDMC's main thread and only note what
they need (the honk, docked, the selected target, prospecting) and ask for
an update. The update gathers the facts from the database in a worker
thread, builds the list with systasks.build() and hands the drawing to
Tk's main thread through uithread._ui(). Nothing goes to the game.
"""

from __future__ import annotations

import json
import math
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

try:
    import tkinter as tk
except ImportError:  # pragma: no cover - EDMC always has Tk
    tk = None  # type: ignore[assignment]

from . import bodyvalue
from . import fuelsafe
from . import overlay
from . import overlayscene
from . import refuelguard
from . import systasks
from . import threatlive
from .state import CFG, ST, cfg_bool, cfg_int, cfg_str, logger
from .sysdb import CURRENT, VALUABLE_CLASSES
from .sysroute import shorten
from . import uithread

# events after which the list may have changed
EVENTS = frozenset({
    "FSDJump", "Location", "CarrierJump", "FSSDiscoveryScan", "FSSAllBodiesFound", "Scan",
    "SAAScanComplete", "SAASignalsFound", "FSSBodySignals", "ScanOrganic", "ApproachBody", "Touchdown",
    "FSDTarget", "NavRoute", "NavRouteClear", "Docked", "Undocked", "ProspectedAsteroid", "MiningRefined",
    "Cargo", "Loadout", "StartUp", "LoadGame",
    # E1: the emergencies
    "StartJump", "HeatWarning", "HeatDamage", "HullDamage", "Repair", "RepairAll", "JetConeDamage", "Died",
    "Resurrect"})
MINING_RECENT_S = 600.0          # prospected within this: mining mode
MAX_SYSTEM_MIN = 240.0           # E3: a longer stay (AFK, a break) is no measure of a system

RESULT: Optional[Dict[str, Any]] = None      # the last list built
_lock = threading.Lock()
_busy = False
_again = False


class Notes:
    """What the journal says that the database does not keep."""

    def __init__(self) -> None:
        self.honked: set = set()                 # SystemAddress with a honk this session
        self.docked = False
        self.populated = False
        self.target: Optional[Dict[str, Any]] = None
        self.prospect_t = 0.0
        self.prospected = 0
        self.best: Optional[str] = None
        self.session_systems = 0
        self.session_ly = 0.0
        self.arrived_t: Optional[float] = None
        self.minutes: List[float] = []           # E3: minutes per system this session

    def feed(self, ev: str, e: Dict[str, Any], now: Optional[float] = None) -> None:
        """One journal event."""
        now = time.time() if now is None else now
        if ev == "FSSDiscoveryScan" and e.get("SystemAddress"):
            self.honked.add(e["SystemAddress"])
        elif ev in ("Docked", "Undocked"):
            self.docked = ev == "Docked"
            self.arrived_t = None                # docked time is no survey time: no sample for this system
        elif ev in ("FSDJump", "Location", "CarrierJump"):
            self._arrival(ev, e)
            self.arrived_t = now if ev == "FSDJump" else None
        elif ev == "StartJump" and e.get("JumpType") == "Hyperspace" and self.arrived_t is not None:
            m = (now - self.arrived_t) / 60.0
            if 0 < m < MAX_SYSTEM_MIN:
                self.minutes = (self.minutes + [m])[-200:]
            self.arrived_t = None
        elif ev == "FSDTarget":
            self.target = {"name": e.get("Name"), "id64": e.get("SystemAddress"),
                           "star_class": e.get("StarClass"), "remaining": e.get("RemainingJumpsInRoute")}
        elif ev == "ProspectedAsteroid":
            self.prospect_t = now
            self.arrived_t = None                # nor is mining
            self.prospected += 1
            mats = [m for m in e.get("Materials") or [] if isinstance(m, dict)]
            if mats:
                m = max(mats, key=lambda x: float(x.get("Proportion") or 0))
                self.best = "%s %.0f %%" % (m.get("Name_Localised") or m.get("Name") or "?",
                                            float(m.get("Proportion") or 0))

    def _arrival(self, ev: str, e: Dict[str, Any]) -> None:
        self.docked = bool(e.get("Docked"))
        try:
            self.populated = int(e.get("Population") or 0) > 0
        except (TypeError, ValueError):
            self.populated = False
        if self.target and self.target.get("id64") == e.get("SystemAddress"):
            self.target = None
        if ev == "FSDJump":
            self.session_systems += 1
            try:
                self.session_ly += float(e.get("JumpDist") or 0)
            except (TypeError, ValueError):
                pass
            self.prospected, self.best = 0, None


NOTES = Notes()
ALERTS = systasks.Alerts()          # E1: the emergencies (journal + Status.json)


def panel_on() -> bool:
    """The two add-on lines in EDMC's panel (off by default)."""
    return cfg_bool(CFG["flow_panel"], False)


def overlay_on() -> bool:
    """The add-on overlay block (off by default)."""
    return cfg_bool(CFG["flow_overlay"], False)


def profile_name() -> str:
    """The profile chosen in the settings: one of systasks.PROFILES or "custom"."""
    p = cfg_str(CFG["flow_profile"], systasks.DEFAULT_PROFILE)
    return p if p in systasks.PROFILES or p == systasks.CUSTOM else systasks.DEFAULT_PROFILE


def low_kcr() -> int:
    """E4: a step "hardly pays" below this many thousand credits (default 50)."""
    return max(1, cfg_int(CFG["flow_low_kcr"], systasks.VALUE_LOW // 1_000))


def risk_mcr() -> int:
    """E5: unsold data is amber above this many million credits (default 50)."""
    return max(1, cfg_int(CFG["flow_risk_mcr"], systasks.RISK_DEFAULT // 1_000_000))


def profile() -> Any:
    """The profile for systasks: a name, or the custom choice as a dict."""
    p = profile_name()
    if p != systasks.CUSTOM:
        return p
    return systasks.custom_profile(cfg_bool(CFG["flow_honk"], False),
                                   cfg_str(CFG["flow_dss"], "valuable,terraform,bio"))


# ---------------------------------------------------------------------------
# EDMC's events (main thread)
# ---------------------------------------------------------------------------

def journal(ev: str, entry: Dict[str, Any]) -> None:
    """A journal event (main thread, after it is stored). Never raises."""
    try:
        NOTES.feed(ev, entry)
        ALERTS.feed(ev, entry, time.time())
        if ev in EVENTS and (panel_on() or overlay_on()):
            request()
    except Exception:
        logger.debug("tasks | %s failed", ev, exc_info=True)


def dashboard(entry: Dict[str, Any]) -> None:
    """Status.json (main thread): low fuel and overheating open an emergency
    list (E1); the heat list closes 60 s after the last heat message - Status
    comes every few seconds in flight, so it is checked here. Never raises."""
    try:
        now = time.time()
        changed = ALERTS.status((entry or {}).get("Flags"), now)
        changed = ALERTS.expired(now) or changed
        if changed and (panel_on() or overlay_on()):
            request()
    except Exception:
        logger.debug("tasks | dashboard failed", exc_info=True)


def request() -> None:
    """Build the list again in a worker - one at a time, the last request wins."""
    global _busy, _again
    with _lock:
        if _busy:
            _again = True
            return
        _busy = True
    threading.Thread(target=_worker, daemon=True, name="SHBOX-tasks").start()


def _worker() -> None:
    """Worker: facts from the database, the list, then the drawing on Tk's thread."""
    global RESULT, _busy, _again
    while True:
        try:
            RESULT = systasks.build(gather(), time.time())
        except Exception:
            logger.exception("tasks | could not build the list")
        with _lock:
            if not _again:
                _busy = False
                break
            _again = False
    uithread._ui(apply)


# ---------------------------------------------------------------------------
# the facts (worker)
# ---------------------------------------------------------------------------

def planet_facts(rows: List[Any], system: Optional[str]) -> List[Dict[str, Any]]:
    """The planets of the system as systasks wants them (sysdb.bodies_for rows),
    with what the scan pays and what the body pays once mapped (E4)."""
    out = []
    for r in rows:
        r = dict(r)
        if r.get("kind") != "Planet":
            continue
        out.append({"short": shorten(r.get("name") or "", system or "") or r.get("name"),
                    "ls": r.get("arrival_ls"), "terraform": r.get("terraform") or "",
                    "bio": r.get("sig_bio") or 0, "valuable": r.get("planet_class") in VALUABLE_CLASSES,
                    "first": r.get("was_discovered") == 0, "mapped": bool(r.get("mapped")),
                    "scan_cr": bodyvalue.scan_value(r), "map_cr": bodyvalue.body_values(r)["mapped"]})
    return out


def scans_worth(rows: List[Any]) -> int:
    """E4: what the scans of the system's bodies pay (FSS)."""
    return sum(bodyvalue.scan_value(dict(r)) for r in rows)


def stop_facts(route: Any, done: Any, system: Optional[str], full: bool = False) -> List[Dict[str, Any]]:
    """The stops of the in-system route (sysroute.SystemRoute) - only when it
    is this system's; full: the complete tour of a system with nothing
    outstanding (ST.route_full), all of it done."""
    if route is None or not getattr(route, "stops", None):
        return []
    if system and getattr(route, "system", None) and route.system != system:
        return []
    done = set(done or ())
    # a stop with nothing to do there (the arrival star the route starts at)
    # is a waypoint, not a task
    return [{"short": s.body.short or s.body.name, "ls": s.body.arrival_ls,
             "work": s.work, "done": full or s.body.body_id in done}
            for s in route.stops if getattr(s, "work", "")]


def route_left(navroute: Any, here: Any, left: Any = None) -> List[Any]:
    """The stops of the plotted route (ST.navroute) still ahead (systasks.route_ahead)."""
    hops = [h for h in navroute or [] if h]
    return hops[systasks.route_ahead([h[0] for h in hops], here, left):] if len(hops) > 1 else []


def jump_facts(target: Optional[Dict[str, Any]], here: Any, pos_of: Any, flight: Any,
               ahead: List[Any]) -> Dict[str, Any]:
    """The next system - the commander's selection first, then the sphere's next
    target, then the plotted route from where you are (route_left)."""
    def ly(p: Any) -> Optional[float]:
        try:
            return math.dist(here, p) if here and p else None
        except (TypeError, ValueError):
            return None
    if target and target.get("name"):
        pos = pos_of(target["name"])
        return {"name": target["name"], "ly": ly(pos), "star_class": target.get("star_class"),
                "source": "target", "pos": pos, "remaining": target.get("remaining")}
    if flight is not None:
        return {"name": flight.name, "ly": getattr(flight, "dist_origin", None), "source": "sphere"}
    if ahead:
        name, cls, pos = ahead[0]
        return {"name": name, "ly": ly(pos), "star_class": cls, "source": "route", "pos": pos,
                "remaining": len(ahead)}
    return {}


def prejump_facts(jump: Dict[str, Any], fuel: Any, hops: List[Any], carrier: Optional[Dict[str, Any]]
                  ) -> Dict[str, Any]:
    """E2: what the checks before the jump read - the tank (deepspace.FuelState),
    the jumps ahead on the route (route_left), the own carrier. Empty without a target."""
    from .deepspace import is_scoopable
    if not jump.get("name"):
        return {}
    out: Dict[str, Any] = {}
    n = max(1, int(jump.get("remaining") or 1))
    jl = getattr(fuel, "jumps_left", None)
    if jl is not None:
        out["fuel"] = {"jumps_left": jl, "need": n}
    cap, level = getattr(fuel, "capacity", 0) or 0, getattr(fuel, "level", 0) or 0
    if cap > 0:
        sc = jump.get("star_class")
        ahead = [h[1] for h in (hops or [])[:n] if h and h[1]]
        out["scoop"] = {"full": level >= cap * 0.99, "target": is_scoopable(sc) if sc else None,
                        "route": any(is_scoopable(c) for c in ahead), "n": n}
        if getattr(fuel, "scoop", None) is not None:
            out["scoop"]["fitted"] = fuel.scoop           # NS1: False - no scoop check
    reach = getattr(fuel, "range_left", None)
    coords = (carrier or {}).get("coords")
    if coords and jump.get("pos") and reach is not None:
        try:
            out["carrier"] = {"after_ly": math.dist(jump["pos"], coords),
                              "reach_ly": max(0.0, reach - float(jump.get("ly") or 0))}
        except (TypeError, ValueError):
            pass
    return out


def gather() -> Dict[str, Any]:
    """Worker: the facts of the current system."""
    from . import survey      # late: survey imports a lot of the plugin
    from . import panelsweep, wayfindermode
    sys_name, id64 = ST.cur_system, ST.cur_id64
    facts: Dict[str, Any] = {"system": {"name": sys_name, "id64": id64, "populated": NOTES.populated},
                             "sphere": sphere_facts(), "docked": NOTES.docked,
                             "mining_recent": time.time() - NOTES.prospect_t < MINING_RECENT_S,
                             "profile": profile(),
                             "session": {"systems": NOTES.session_systems, "ly": NOTES.session_ly}}
    if ST.db is not None and id64:
        with ST.lock:
            pr = ST.db.system_progress(id64, CURRENT)
            rows = ST.db.bodies_for(id64, ST.db.view_fid(CURRENT))
        pos_of = _pos_reader()
        facts["fss"] = {"honk": id64 in NOTES.honked, "body_count": pr.get("body_count"),
                        "scanned": pr.get("scanned"), "complete": bool(pr.get("fss_complete")),
                        "value": scans_worth(rows)}
        facts["dss"] = {"planets": planet_facts(rows, sys_name)}
    else:
        pos_of = (lambda name: None)
    facts["bodies"] = {"stops": stop_facts(ST.route, ST.route_done, sys_name, bool(ST.route_full))}
    hops = route_left(list(ST.navroute or []), sys_name, (NOTES.target or {}).get("remaining"))
    facts["jump"] = jump_facts(NOTES.target, ST.cur_pos, pos_of, survey.current_flight(), hops)
    with panelsweep.SWEEP.lock:
        selected = len(panelsweep.SWEEP.marked)
    facts["panel"] = {"wayfinder": wayfindermode.active(), "selected": selected,
                      "candidates": _candidates(panelsweep), "checked": _checked_here(panelsweep),
                      "sphere": bool(ST.active), "due": sweep_advice(panelsweep).get("due", 0)}
    facts["mining"] = mining_facts(ST.mine, NOTES, bool(ST.carrier))
    facts["alerts"] = ALERTS.facts(_jumps_left(), getattr(ST.fuel, "scoop", None), refuel=refuelguard.fact(),
                                   calm=fuel_calm())
    try:
        t = threatlive.facts()               # on the worker while the main thread may feed the Watch
    except Exception:
        logger.debug("tasks | threat facts failed", exc_info=True)
        t = None
    if t:
        facts["alerts"]["threat"] = t
    facts["risk"] = risk_facts(time.time())
    facts["value_low"] = low_kcr() * 1_000
    try:
        facts["prejump"] = prejump_facts(facts["jump"], ST.fuel, hops, ST.carrier)
        if "fuel" in facts["prejump"]:
            facts["prejump"]["fuel"]["calm"] = fuel_calm()          # KOMFORT: the same answer as the fuel list
    except Exception:
        logger.debug("tasks | checks before the jump failed", exc_info=True)
    return facts


def risk_facts(now: float) -> Dict[str, Any]:
    """E5: what a loss would cost (cockpitinfo's unsold sum, the same as the
    SITUATION risk line), the own carrier's distance, the threshold."""
    from . import cockpitinfo
    out: Dict[str, Any] = {"threshold": risk_mcr() * 1_000_000}
    try:
        u = cockpitinfo.unsold_now(now)
    except Exception:
        logger.debug("tasks | unsold data failed", exc_info=True)
        u = None
    out["unsold"] = (u or {}).get("value")
    coords = (ST.carrier or {}).get("coords")
    if coords and ST.cur_pos:
        try:
            out["carrier_ly"] = math.dist(coords, ST.cur_pos)
        except (TypeError, ValueError):
            pass
    return out


def _jumps_left() -> Optional[int]:
    """Full-range jumps the tank still holds (deepspace.FuelState), or None."""
    try:
        return ST.fuel.jumps_left
    except Exception:
        return None


def fuel_calm() -> bool:
    """KOMFORT: the low-fuel list is quiet - fuelsafe.calm, with the answer of this moment."""
    from . import fuelguard         # late: fuelguard imports taskstrip
    level = fuelsafe.level_of(_jumps_left(), bool(getattr(ST.fuel, "topped", False)))
    return fuelsafe.calm(level, getattr(ST.fuel, "scoop", None),
                         fuelguard.scoop_ahead_now())


_SPHERE: Dict[str, Any] = {"key": None, "done": None, "total": None}


def sphere_facts() -> Dict[str, Any]:
    """E3: the active sphere - systems visited of all known (the survey's own
    count, sysdb.sphere), read again after each jump; the minutes per system
    this session."""
    out: Dict[str, Any] = {"active": bool(ST.active), "minutes": list(NOTES.minutes)}
    if not ST.active or ST.center is None or ST.db is None:
        return out
    key = (tuple(ST.center), ST.radius, ST.cur_id64)
    if _SPHERE["key"] != key:
        with ST.lock:
            rows = ST.db.sphere(ST.center, ST.radius)
        _SPHERE.update(key=key, total=len(rows), done=sum(1 for r in rows if r["visited"]))
    out.update(done=_SPHERE["done"], total=_SPHERE["total"])
    return out


def mining_facts(mine: Any, notes: "Notes", carrier: bool) -> Dict[str, Any]:
    """HOTSPOT · PROSPECTOR · CARGO · CARRIER from the mining tracker (miningstat):
    the target hotspot, the hold, and tritium for the own carrier."""
    cargo = getattr(mine, "cargo", None) or {}
    key = mine.key() if hasattr(mine, "key") else None
    return {"hotspot": getattr(mine, "target_name", None), "at_ring": notes.prospected > 0,
            "prospected": notes.prospected, "best": notes.best,
            "cargo": sum(int(v or 0) for v in cargo.values()), "capacity": getattr(mine, "capacity", 0) or None,
            "limpets": int(cargo.get("drones") or 0),
            "tritium": carrier and (key or "").lower() == "tritium"}


def _pos_reader() -> Any:
    """A name -> position lookup in the database, cached for one update."""
    cache: Dict[str, Any] = {}

    def pos_of(name: str) -> Any:
        if name not in cache:
            with ST.lock:
                row = ST.db.system(name)
            cache[name] = (row["x"], row["y"], row["z"]) if row is not None and row["x"] is not None else None
        return cache[name]
    return pos_of


def _candidates(ps: Any) -> int:
    """Own probe candidates inside the panel's range here."""
    here = ps.SWEEP.here
    if not here:
        return 0
    with ps.SWEEP.lock:
        marked = dict(ps.SWEEP.marked)
    return len(ps.candidates_to_rule_out(list(ST.probe or []), here, ps.panel_ly(), marked))


_ADVICE: Dict[str, Any] = {"key": None, "out": {}}


def sweep_advice(ps: Any) -> Dict[str, Any]:
    """N4 (5.6.0, user 20.12.2026): in a survey sphere, whether a NAV panel
    sweep pays here and the next flight target where one would - worked out
    again only when the system, the lists or the sweeps change; stored for
    the FIS (meta panel_sweep_advice). {} outside a sphere."""
    if not ST.active or ST.db is None or not ST.cur_system or not ps.SWEEP.here:
        return {}
    probe, flight = list(ST.probe or []), list(ST.flight or [])
    with ST.lock:
        sweeps = ST.db.panel_sweeps()
    r = ps.panel_ly()
    key = (ST.cur_system, ps.SWEEP.here, len(probe), len(flight), len(sweeps), r)
    if key == _ADVICE["key"]:
        return _ADVICE["out"]
    here = ps.SWEEP.here
    out = {"system": ST.cur_system, "id64": ps.SWEEP.here_id64, "range": r, "ts": time.time(),
           "due": ps.sweep_due(here, probe, sweeps, r), "next": ps.next_point(here, flight, probe, sweeps, r),
           "covered": ps.covered_by(here, sweeps, r)}
    with ST.lock:
        ST.db.set_meta(ps.META_ADVICE, json.dumps(out))
    _ADVICE.update(key=key, out=out)
    return out


def _checked_here(ps: Any) -> bool:
    """'Panel checked' in this system (the last sweep closed here)."""
    if ST.db is None or not ST.cur_system:
        return False
    with ST.lock:
        raw = ST.db.get_meta(ps.META_LAST)
    try:
        last = json.loads(raw) if raw else {}
    except ValueError:
        return False
    return last.get("system") == ST.cur_system


# ---------------------------------------------------------------------------
# drawing (main thread)
# ---------------------------------------------------------------------------

_v_tasks: Any = None
_v_next: Any = None
_lbl_tasks: Any = None
_lbl_next: Any = None


def build_panel(frame: Any, row: int) -> None:
    """The two add-on lines, below every other line of the panel; hidden
    while switched off."""
    global _v_tasks, _v_next, _lbl_tasks, _lbl_next
    _v_tasks, _v_next = tk.StringVar(value=""), tk.StringVar(value="")
    _lbl_tasks = tk.Label(frame, textvariable=_v_tasks, anchor=tk.W, justify=tk.LEFT, wraplength=360)
    _lbl_tasks.grid(row=row, column=0, columnspan=2, sticky=tk.EW)
    _lbl_next = tk.Label(frame, textvariable=_v_next, anchor=tk.W, justify=tk.LEFT, wraplength=360)
    _lbl_next.grid(row=row + 1, column=0, columnspan=2, sticky=tk.EW)
    _lbl_tasks.grid_remove()
    _lbl_next.grid_remove()


def panel_lines(res: Optional[Dict[str, Any]]) -> Tuple[str, str]:
    """'Tasks  ✓FSS · DSS 2/3 · ...' and 'Next  DSS: map A 3 ...' - empty without a list."""
    if not res:
        return "", ""
    strip, nxt = systasks.strip_text(res), systasks.next_text(res)
    return ("Tasks  " + strip) if strip else "", ("Next   " + nxt) if nxt else ""


def overlay_lines(res: Optional[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """The TASKS block in the overlay's colours (overlay.COL)."""
    if not res:
        return []
    return [(t, overlay.COL.get(c, overlay.COL["data"])) for t, c in systasks.overlay_lines(res)]


def apply() -> None:
    """Main thread: the panel lines and the overlay block from the last list."""
    ov = getattr(ST, "overlay", None)
    if ov is not None and ov.enabled:
        ov.show_tasks(overlay_lines(overlayscene.tasks_view(RESULT)) if overlay_on() else [])
    if _lbl_tasks is None:
        return
    tasks, nxt = panel_lines(RESULT) if panel_on() else ("", "")
    for var, lbl, text in ((_v_tasks, _lbl_tasks, tasks), (_v_next, _lbl_next, nxt)):
        var.set(text)
        (lbl.grid() if text else lbl.grid_remove())


def settings_changed() -> None:
    """The EDMC settings were saved: redraw (the FIS reads them from EDMC's config)."""
    if panel_on() or overlay_on():
        request()
    else:
        apply()


__all__ = ["journal", "dashboard", "request", "gather", "build_panel", "apply", "panel_lines", "planet_facts",
           "stop_facts", "jump_facts", "prejump_facts", "sphere_facts", "risk_facts", "low_kcr", "settings_changed",
           "NOTES", "Notes", "ALERTS"]
