# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
SG2 (5.2.0): the plugin side of fuel safety (fuelsafe.py holds the rules).

* After every jump, a game start and a new loadout a background thread
  looks up the nearest scoop star the fuel still reaches, in the plugin
  database and (NS1) EDDiscovery's local file - no network - and the learnt
  share per mass code.
* Status.json: the overlay's fuel line (amber at 5 jumps, red at 2) in the
  left column, after "life support off".
* At 2 jumps or fewer the flight target is the fuel stop (survey.current_flight).
* CAL1 (5.3, user 11.12.2026): while the fuel figures stand on assumptions
  (a new ship, a new or refitted drive - deepspace.CalibrationBook) the
  state line says CALIBRATING FUEL USE in flight; the jump that calibrates
  a ship + drive for the first time shows FUEL USE CALIBRATED once for
  20 s. Calibrated keys are kept in the plugin's database (table
  fuel_calibrations), so neither a restart nor a refit back brings it again;
  EDMC's start (the journal replay) shows nothing.
* The panel's "scoop" button copies the nearest scoop star to the clipboard.
* NS3 (5.4): without a fuel scoop the same thread asks refuelguard for the
  nearest station or carrier with a fitting pad (WATCH.refuel); the
  overlay line, the fuel stop at 2 jumps and the button ("refuel") use it.
  NS5 (5.4): then the plotted route (refuelguard.refresh_route).

Read and display only - nothing goes to the game.
"""

from __future__ import annotations

import threading
import time
from typing import Any, List, Optional

from .boxelplan import Target
from .overlay import COL
from .state import ST, logger
from . import eddstars
from . import fuelsafe
from . import panel
from . import refuel
from . import refuelguard
from . import taskstrip
from . import uithread
from . import wayfinder
from . import wayfinderlive

K_FUEL = "fuel"
WATCH = fuelsafe.FuelWatch()
_SHARE: dict = {}
_LOCK = threading.Lock()
CALIB_NOTICE_S = 20         # CAL1: s the "calibrated" notice stays
BOOT = threading.Event()    # CAL1: set once the fuel bootstrap has replayed the journals

__all__ = ["K_FUEL", "WATCH", "scoop_hops", "scoop_ahead_now",
           "request", "refresh", "lines", "stop_target", "copy_scoop",
           "calib_lines", "calib_after_jump", "calib_preload", "calib_booted", "BOOT", "CALIB_NOTICE_S"]


def _share() -> dict:
    """The learnt share of scoopable arrival stars per mass code, worked out
    once per session (database lock held only for the one query)."""
    if not _SHARE and ST.db is not None:
        with ST.lock:
            rows = ST.db.cx.execute("SELECT id64, star_class FROM systems WHERE star_class IS NOT NULL "
                                    "AND star_class != '' AND id64 IS NOT NULL").fetchall()
        _SHARE.update(fuelsafe.masscode_share((r[0], r[1]) for r in rows))
    return _SHARE


def refresh() -> None:
    """Background: the nearest reachable scoop star from the plugin database."""
    if ST.db is None or not ST.cur_pos or ST.fuel is None:
        return
    WATCH.scoop = getattr(ST.fuel, "scoop", None)
    if WATCH.scoop is False:
        # NS1: no fuel scoop fitted - a scoop star helps nothing; only a station or carrier does.
        # NS3: the nearest one with a fitting pad (refuelguard logs the line)
        _refresh_no_scoop()
        return
    with _LOCK:
        reach = _reach()
        radius = min(fuelsafe.NEAR_R, max(reach, float(ST.fuel.max_jump or 0.0)))
        with ST.lock:
            rows = fuelsafe.scoop_rows(ST.db.cx, ST.cur_pos, radius)
            here_ls = _here_ls()
        rows = merge_rows(rows, _edd_scoop(ST.cur_pos, reach))
        near = fuelsafe.nearest_scoop(rows, ST.cur_pos, reach, here_ls=here_ls)
        mc = (int(ST.cur_id64) & 7) if ST.cur_id64 else None
        est = fuelsafe.estimate_here(_share(), mc)
        WATCH.near, WATCH.est, WATCH.pos = near, est, ST.cur_pos
    lvl = fuelsafe.level_of(ST.fuel.jumps_left, ST.fuel.topped)
    if lvl:
        logger.info("fuel | %s, %s jumps left, reach %.0f ly: %s", lvl, ST.fuel.jumps_left, reach,
                    ("%s (%s) %.1f ly" % (near["name"], near["star_class"], near["dist"])) if near
                    else "no known scoop star in reach")
    uithread._ui(panel._refresh)


def _reach() -> float:
    """The safe range, cut in the WAYFINDER region to what the NAV panel
    lists (wayfinder.PANEL_LY) - only that can be selected. The scoop star
    and (final review I3) the refuel point use it, as the FIS does
    (wayfind.reach)."""
    reach = fuelsafe.safe_range(ST.fuel)
    return min(reach, wayfinder.PANEL_LY) if wayfinderlive.WAY.active else reach


def _refresh_no_scoop() -> None:
    """Worker, no fuel scoop (NS3): the nearest refuel point and the position
    its check was made at, set together under _LOCK; the panel is redrawn
    and, when the result changed, the task flow is built again. The reach
    is cut as the scoop branch cuts it (_reach)."""
    with _LOCK:
        before = (WATCH.refuel, WATCH.pos)
        WATCH.near = None
        WATCH.refuel = refuelguard.refresh(_reach())
        WATCH.pos = refuelguard.STATE["pos"]
        changed = (WATCH.refuel, WATCH.pos) != before
    uithread._ui(panel._refresh)
    if changed:
        taskstrip.request()        # thread-safe: the list is built in its own worker
    if refuelguard.refresh_route():    # NS5: the plotted route, in this worker too
        from . import cockpitinfo      # late: cockpitinfo -> cockpit -> panel
        cockpitinfo.route_fuel_item()  # a new route or verdict: the overlay's ROUTE item again


def _edd_scoop(pos: Any, reach: float) -> List[dict]:
    """NS1: scoop stars EDDiscovery's file knows within reach (outside
    ST.lock; [] without EDD or on any read problem)."""
    try:
        return eddstars.scoop_rows(pos, min(reach, fuelsafe.NEAR_R))
    except Exception:
        logger.debug("EDD scoop star read failed", exc_info=True)
        return []


def merge_rows(own: List[dict], edd: List[dict]) -> List[dict]:
    """Our own rows first; EDD adds only names we do not have."""
    seen = {r["name"].lower() for r in own if r.get("name")}
    return list(own) + [r for r in edd if r["name"].lower() not in seen]


def _here_ls() -> Optional[float]:
    """How far the body we are at is from the arrival star (ls), from its
    scan; None when we are at none in this system or it was never scanned.
    Called with ST.lock held."""
    if ST.last_body_id is None or ST.last_body_sys != ST.cur_id64 or not ST.cur_id64:
        return None
    try:
        r = ST.db.cx.execute("SELECT arrival_ls FROM bodies WHERE sys_id64 = ? AND body_id = ?",
                             (ST.cur_id64, ST.last_body_id)).fetchone()
    except Exception:
        return None
    return float(r[0]) if r and r[0] is not None else None


_REQ_LOCK = threading.Lock()
_busy = False               # a fuel worker runs
_again = False              # asked again meanwhile: one more check when it ends


def request() -> None:
    """Main thread: start the lookup in its own thread (never blocks). One
    worker at a time; calls while it runs (an online lookup may take
    a while - NS4) coalesce into one more check after it."""
    global _busy, _again
    with _REQ_LOCK:
        if _busy:
            _again = True
            return
        _busy = True
    threading.Thread(target=_worker, daemon=True, name="SHBOX-fuel").start()


def _worker() -> None:
    """The fuel worker: checks until no request came in during the last one.
    A BaseException (SystemExit, KeyboardInterrupt - _guarded catches only
    Exception) frees the worker slot before it goes on (final review D1), so
    the next request() starts a new worker."""
    global _busy, _again
    try:
        while True:
            _guarded()
            with _REQ_LOCK:
                if not _again:
                    _busy = False
                    return
                _again = False
    except BaseException:
        with _REQ_LOCK:
            _busy = _again = False
        raise


def _guarded() -> None:
    """refresh(), with its failure logged."""
    try:
        refresh()
    except Exception:
        logger.debug("fuel safety lookup failed", exc_info=True)


def scoop_hops() -> List[Optional[str]]:
    """KOMFORT: the star classes of the current system, then the next hops of
    the plotted route (ST.navroute; its first entry is the current system and
    counts once). A route without the current system adds nothing."""
    route = ST.navroute or []
    idx = None
    for i, h in enumerate(route):
        if h[0] == ST.cur_system:
            idx = i
    here = ST.cur_star_class or (route[idx][1] if idx is not None else None)
    return [here] + [h[1] for h in route[idx + 1:]] if idx is not None else [here]


def scoop_ahead_now() -> Optional[bool]:
    """KOMFORT: is a scoop star at hand - worked out now from the current
    star, the plotted route and the tank, never kept (a jump or a cleared
    route changes the answer). None when unknown, and for a ship nothing
    has confirmed yet (S2)."""
    fs = ST.fuel
    if fs is None or getattr(fs, "unconfirmed", False):
        return None
    return fuelsafe.scoop_ahead(scoop_hops(), fs.jumps_left)


def lines(flags: Any, now: Optional[float] = None) -> List[Any]:
    """The overlay's fuel line for a Status.json entry; [] when fine."""
    if ST.fuel is None:
        return []
    WATCH.scoop, WATCH.topped = getattr(ST.fuel, "scoop", None), ST.fuel.topped
    WATCH.ahead = scoop_ahead_now()
    return WATCH.lines(ST.fuel.jumps_left, flags, time.time() if now is None else now)


def calib_lines(flags: Any) -> List[Any]:
    """CAL1: the state line while the fuel model works with assumptions -
    in the ship and away from a pad only, like the fuel warning; [] once
    calibrated, and [] until the fuel bootstrap has ended (before it, the
    plugin knows no Loadout yet - no flash at EDMC's start)."""
    try:
        f = int(flags or 0)
    except (TypeError, ValueError):
        return []
    if ST.fuel is None or not BOOT.is_set() or not f & fuelsafe.IN_SHIP or f & (fuelsafe.DOCKED | fuelsafe.LANDED):
        return []
    c = ST.fuel.calibration()
    if c["state"] != "assumed":
        return []
    return [("CALIBRATING FUEL USE - %d of %d jumps" % (c["k"], c["need"]), fuelsafe.AMBER)]


def calib_after_jump() -> bool:
    """CAL1, after a live jump was fed (main thread): the ship + drive keys
    this jump calibrated for the first time (deepspace.CalibrationBook) go
    into the plugin's database (a worker thread) and get the overlay notice
    FUEL USE CALIBRATED for CALIB_NOTICE_S - once per key, ever: a refit or
    swap back to a calibrated key is calibrated already. Before the fuel
    bootstrap has ended they are only kept (the database may know them).
    True when the notice was shown."""
    fs = ST.fuel
    new = fs.book.drain() if fs is not None else []
    if not new:
        return False
    _spawn(_keep_calibrations, new)
    if not BOOT.is_set():
        return False
    logger.info("fuel | fuel use calibrated (%d of %d jumps of this drive)", fs.book.need(), fs.book.need())
    ov = getattr(ST, "overlay", None)
    if ov is not None:
        ov.show_notice([("FUEL USE CALIBRATED", COL["data"])], seconds=CALIB_NOTICE_S)
    return True


def _spawn(fn: Any, *args: Any) -> None:
    """Run fn(*args) in a daemon worker thread (the database write)."""
    threading.Thread(target=fn, args=args, daemon=True, name="SHBOX-fuelcal").start()


def _keep_calibrations(rows: List[Any]) -> None:
    """Worker: the calibrated keys into the plugin's database; never raises."""
    try:
        if ST.db is not None:
            with ST.lock:
                ST.db.keep_fuel_calibrations(rows)
    except Exception:
        logger.debug("fuel calibration not stored", exc_info=True)


def calib_preload() -> None:
    """Bootstrap (worker): the calibrations the database knows, before the
    journals are replayed."""
    if ST.db is None or ST.fuel is None:
        return
    try:
        with ST.lock:
            known = ST.db.fuel_calibrations()
    except Exception as exc:        # review 3: a bad read must not cost the fuel replay
        logger.warning("fuel | stored calibrations not read: %s", exc)
        return
    ST.fuel.book.preload(known)


def calib_booted() -> None:
    """Bootstrap (worker), at its end: what the replay calibrated is stored
    without a notice; from now on the overlay line and the notice are live."""
    try:
        if ST.fuel is not None:
            _keep_calibrations(ST.fuel.book.drain())
    finally:
        BOOT.set()


def _copy_refuel(survey: Any) -> None:
    """NS3 button: the refuel point's system to the clipboard; in that
    system already, or none known, a status line instead."""
    p = WATCH.refuel if WATCH.pos == ST.cur_pos else None
    if p and float(p.get("dist") or 0.0) >= 0.05:
        survey._copy(p.get("system"))
    elif p:
        panel._set_status("refuel here: " + refuel.point_text(p, time.time()))
    else:
        panel._set_status("no fuel scoop fitted - refuel at a station or carrier")


def stop_target() -> Optional[Target]:
    """At 2 jumps or fewer: the fuel stop as a flight target, else None.
    With a scoop it is gone once you arrive (distance 0) or have scooped.
    NS3: without a fuel scoop the nearest refuel point (station or carrier
    with a fitting pad); it stays at distance 0 too - in its system the ship
    still has to fly to the station - until the tank is refilled."""
    if ST.fuel is None or WATCH.pos != ST.cur_pos:
        return None
    WATCH.scoop = getattr(ST.fuel, "scoop", None)
    stop = WATCH.stop(ST.fuel.jumps_left)
    if not stop:
        return None
    n = (WATCH.refuel if WATCH.scoop is False else WATCH.near) or {}
    t = Target(stop["name"], K_FUEL, stop["dist"], pos=(n.get("x"), n.get("y"), n.get("z")),
               detail=stop["reason"], id64=n.get("id64"))
    t.dist_origin = stop["dist"]
    return t


def copy_scoop() -> None:
    """Button: the nearest scoop star the fuel reaches, to the clipboard -
    without a fuel scoop (NS3) the system of the nearest refuel point."""
    from . import survey
    if ST.fuel is not None and getattr(ST.fuel, "scoop", None) is False:
        _copy_refuel(survey)
        return
    n = WATCH.near if WATCH.pos == ST.cur_pos else None
    if n and n["dist"] >= 0.05:
        survey._copy(n["name"])
    elif n and n.get("far_ls"):
        panel._set_status(fuelsafe.scoop_text(n))
    elif n:
        panel._set_status("scoop star here: %s (%s)" % (n["name"], n.get("star_class") or "?"))
    else:
        panel._set_status("no known scoop star within %.0f ly" % fuelsafe.safe_range(ST.fuel)
                          if ST.fuel else "no fuel data yet")
