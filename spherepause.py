# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""Pause a survey sphere and come back to it (5.3, return points).

A commander leaves the exploration area for a while - a community goal in
the bubble, say - and wants to carry on exactly there afterwards. "Stop"
ends a sphere and a new "Start" centres on wherever you are, so:

* **Pause** keeps the running sphere - centre, radius, mass codes, label,
  sphere id - in the plugin's database (meta key ``sphere_paused``) and
  stops the survey. **Resume** takes it up again with those values, without
  re-centring. **Stop** while paused discards the pause.
* **Return:** with a carrier, the carrier is the anchor - when it comes to a
  place inside the paused sphere (or back to the system it stood in when
  paused), or when the ship comes back to it there, the panel and the
  overlay say "Paused sphere reached - continue exploring?". Without a
  carrier the first system inside the sphere does. Only a click resumes.
* **Control hint:** with a carrier, the ship jumps out of the sphere
  (running or paused), the carrier stays in it and no carrier jump is
  announced (an open CarrierJumpRequest) - once, a line in the overlay and
  the panel says so, with the real state. Again only after the ship was
  back inside.

Nothing is paused or resumed by itself and nothing goes to the game. Runs on
EDMC's main thread only (the journal hook and the panel's buttons); the
SHBOX FIS reads the meta key, read only.
"""

from __future__ import annotations

import calendar
import json
import math
import time
from typing import Any, Dict, Optional, Sequence, Tuple

from .state import CFG, ST, cfg_set, get_masscodes, logger
from . import cockpitinfo
from . import flightshare
from . import overlay
from . import panel
from . import survey
from . import uithread

META_KEY = "sphere_paused"
ARRIVED_AFTER_S = 5 * 60   # a carrier jump without you aboard counts as done this long after departure
NOTICE_S = 20              # seconds a notice stays in the overlay (a line, not a dialog)
LABEL_PAUSE, LABEL_RESUME = "Pause", "Resume"

PAUSE: Optional[Dict[str, Any]] = None   # the paused sphere, as stored (None: nothing paused)
_loaded_db: Any = None                   # the database PAUSE was read from
_last_pos: Optional[Tuple[float, float, float]] = None   # the ship before this event
_hint_armed = True                       # the control hint may come (again)
_dest_pos: Dict[str, Any] = {}           # carrier jump destinations: name -> position

# panel widgets (main thread only; built by build_button / build_panel)
_btn = None
_v_line = None
_lbl_line = None


# ---------------------------------------------------------------- pure parts
def inside(pos: Optional[Sequence[float]], center: Optional[Sequence[float]], radius: float) -> Optional[bool]:
    """Is pos within the sphere? None when a position is unknown."""
    if not pos or not center:
        return None
    try:
        return math.dist(tuple(pos), tuple(center)) <= float(radius)
    except (TypeError, ValueError):
        return None


def carrier_in(p: Dict[str, Any], system: Optional[str], pos: Optional[Sequence[float]]) -> Optional[bool]:
    """The carrier counts as at the paused sphere: inside it, or in the system
    it stood in when paused. None when its place is unknown."""
    if system and p.get("carrier_system_at_pause") and system == p["carrier_system_at_pause"]:
        return True
    return inside(pos, p.get("center"), p.get("radius") or 0.0)


def returned(p: Dict[str, Any], ship_in: Optional[bool], car_in: Optional[bool]) -> Optional[str]:
    """How the commander came back ("carrier" | "ship"), or None. Only a
    change from outside to inside counts - pausing inside never reports."""
    if p.get("anchor") == "carrier":
        if car_in and p.get("carrier_in") is False:
            return "carrier"
        if car_in and ship_in and p.get("ship_in") is False:
            return "ship"            # back by ship to a carrier that stayed
        return None
    if ship_in and p.get("ship_in") is False:
        return "ship"
    return None


def hint_text(paused: bool, system: str) -> str:
    """The control hint, with the real state of the exploration."""
    state = "exploration paused" if paused else "exploration still running"
    return "Sphere left · %s · carrier stays at %s - is that right?" % (state, system or "?")


RETURN_TEXT = "Paused sphere reached - continue exploring? (Resume in the EDMC panel)"


def _iso_epoch(ts: Any) -> Optional[float]:
    """The journal's time ("2026-12-06T10:00:00Z") as epoch seconds."""
    try:
        return float(calendar.timegm(time.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S")))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- the store
def paused() -> Optional[Dict[str, Any]]:
    """The paused sphere (read once from the database), or None."""
    global PAUSE, _loaded_db
    if ST.db is None:
        return None
    if _loaded_db is not ST.db:
        _loaded_db = ST.db
        PAUSE = None
        try:
            with ST.lock:
                raw = ST.db.get_meta(META_KEY)
            got = json.loads(raw) if raw else None
            if isinstance(got, dict) and got.get("center") and got.get("radius"):
                PAUSE = got
        except (ValueError, TypeError):
            logger.warning("pause | stored paused sphere unreadable - ignored")
    return PAUSE


def _save(p: Optional[Dict[str, Any]]) -> None:
    """Store (or with None remove) the paused sphere."""
    global PAUSE
    PAUSE = p
    with ST.lock:
        ST.db.set_meta(META_KEY, json.dumps(p) if p else "")


def _sphere_origin(sphere_id: Optional[int]) -> str:
    """'carrier' or 'free' - how the sphere was started (its history row)."""
    if not sphere_id:
        return "free"
    with ST.lock:
        row = ST.db.cx.execute("SELECT origin FROM spheres WHERE id=?", (sphere_id,)).fetchone()
    return (row[0] if row and row[0] else "free")


def carrier_place(now: Optional[float] = None) -> Tuple[Optional[str], Optional[Tuple[float, float, float]]]:
    """Where the own carrier is: the remembered place, or the destination of
    a jump whose departure has passed while you were not aboard."""
    now = time.time() if now is None else now
    car = ST.carrier or {}
    system, pos = car.get("system"), car.get("coords")
    w = cockpitinfo.CARRIER
    if w.departure is not None and w.dest and now > w.departure + ARRIVED_AFTER_S and w.dest != system:
        upd = _iso_epoch(car.get("updated"))
        if upd is None or upd < w.departure:
            return w.dest, _find_pos(w.dest)
    return system, (tuple(pos) if pos else None)


def _find_pos(name: str) -> Optional[Tuple[float, float, float]]:
    """A system's position from the plugin's database (cached)."""
    if _dest_pos.get(name) is None:            # unknown stays unknown only until it is known
        with ST.lock:
            row = ST.db.system(name)
        _dest_pos[name] = (row["x"], row["y"], row["z"]) if row and row["x"] is not None else None
    return _dest_pos[name]


def jump_planned(now: Optional[float] = None) -> bool:
    """An own carrier jump is announced and not yet done (journal:
    CarrierJumpRequest without CarrierJumpCancelled or CarrierJump)."""
    return cockpitinfo.CARRIER.pending(time.time() if now is None else now)


# ---------------------------------------------------------------- the actions
def pause() -> bool:
    """Pause the running sphere (the panel's Pause). True when paused."""
    if not (ST.db and ST.active and ST.center):
        _status("no running sphere to pause")
        return False
    with ST.lock:
        sid = ST.sphere_id or ST.db.record_sphere(ST.center, ST.radius, ST.start_system, "free")
    car = ST.carrier or {}
    csys, cpos = carrier_place()
    p = {"sphere_id": sid, "label": ST.start_system, "center": list(ST.center), "radius": ST.radius,
         "masscodes": get_masscodes(), "origin": _sphere_origin(sid), "paused_at": time.time(),
         "anchor": "carrier" if car.get("system") else "ship",
         "carrier_system_at_pause": csys if car.get("system") else None,
         "returned_at": None, "returned_via": None}
    p["ship_in"] = inside(ST.cur_pos, p["center"], p["radius"])
    p["carrier_in"] = carrier_in(p, csys, cpos) if p["anchor"] == "carrier" else None
    ST.active = False
    with ST.lock:
        ST.db.save_survey(False, ST.start_system, ST.center, ST.radius, get_masscodes())
    _save(p)
    ST.flight = []
    flightshare.publish(ST.flight)
    ST.probe = []
    logger.info("pause | sphere %s r=%.0f ly paused (anchor %s%s)", p["label"], p["radius"], p["anchor"],
                " at %s" % csys if p["carrier_system_at_pause"] else "")
    _status("sphere %s paused - Resume continues it, Stop discards it" % (p["label"] or "?"))
    _refresh()
    return True


def resume() -> bool:
    """Take the paused sphere up again with its stored values (the panel's
    Resume) - never re-centred. True when resumed."""
    p = paused()
    if not p:
        _status("no paused sphere")
        return False
    if ST.active:
        _status("a sphere is running - stop it before resuming the paused one")
        return False
    mc = [int(m) for m in p.get("masscodes") or [] if str(m).isdigit()]
    if mc and mc != get_masscodes():
        cfg_set(CFG["masscodes"], ",".join(str(m) for m in mc))   # the sphere's own mass codes
        logger.info("pause | mass codes back to the paused sphere's: %s", mc)
    ST.center = tuple(p["center"])
    ST.start_system = p.get("label")
    ST.radius = float(p["radius"])
    ST.active = True
    ST.finished_announced = False
    with ST.lock:
        ST.sphere_id = ST.db.record_sphere(ST.center, ST.radius, ST.start_system, p.get("origin") or "free")
        ST.db.save_survey(True, ST.start_system, ST.center, ST.radius, get_masscodes())
    _save(None)
    logger.info("pause | sphere %s r=%.0f ly resumed", ST.start_system, ST.radius)
    _status("sphere %s resumed (r %.0f ly)" % (ST.start_system or "?", ST.radius))
    uithread._run_async(survey._start_worker, label="resuming survey")
    _refresh()
    return True


def discard() -> bool:
    """Stop while paused: the pause is dropped, Start begins a new sphere."""
    p = paused()
    if not p:
        return False
    _save(None)
    logger.info("pause | paused sphere %s discarded", p.get("label"))
    _status("paused sphere %s discarded - Start begins a new one" % (p.get("label") or "?"))
    _refresh()
    return True


def on_button() -> None:
    """The panel's Pause / Resume button."""
    try:
        if ST.active:
            pause()
        elif paused():
            resume()
        else:
            _status("no running sphere to pause")
    except Exception:
        logger.exception("pause | button failed")


# ---------------------------------------------------------------- the journal
def journal(ev: str, entry: Dict[str, Any]) -> None:
    """EDMC journal event (main thread, after the plugin's own handlers):
    the return to a paused sphere and the control hint. Never raises."""
    global _last_pos
    try:
        prev, _last_pos = _last_pos, ST.cur_pos
        if ST.db is None:
            return
        _watch_return(entry)
        if ev == "FSDJump":
            _control_hint(prev)
    except Exception:
        logger.exception("pause | %s failed", ev)


def _watch_return(entry: Dict[str, Any]) -> None:
    """Paused: has the anchor come back into the sphere? Stored on a change."""
    p = paused()
    if not p:
        return
    ship_in = inside(ST.cur_pos, p["center"], p["radius"])
    csys, cpos = carrier_place()
    car_in = carrier_in(p, csys, cpos) if p.get("anchor") == "carrier" else None
    via = returned(p, ship_in, car_in)
    q = dict(p)
    if ship_in is not None:
        q["ship_in"] = ship_in
    if car_in is not None:
        q["carrier_in"] = car_in
    if via:
        q["returned_at"] = _iso_epoch(entry.get("timestamp")) or time.time()
        q["returned_via"] = via
    elif q.get("returned_at") and not (car_in if p.get("anchor") == "carrier" else ship_in):
        q["returned_at"] = q["returned_via"] = None      # gone out again
    if q != p:
        _save(q)
    if via:
        logger.info("pause | paused sphere %s reached (%s)", p.get("label"), via)
        _status(RETURN_TEXT)
        _notice(RETURN_TEXT)
        _refresh()


def _current_sphere() -> Optional[Tuple[Sequence[float], float, bool]]:
    """(centre, radius, paused) of the running or the paused sphere."""
    if ST.active and ST.center:
        return ST.center, ST.radius, False
    p = paused()
    return (p["center"], p["radius"], True) if p else None


def _control_hint(prev: Optional[Sequence[float]]) -> None:
    """After a jump: out of the sphere by ship while the carrier stays in it
    and no carrier jump is announced - once, until the ship was back."""
    global _hint_armed
    sph = _current_sphere()
    if sph is None or not (ST.carrier or {}).get("system"):
        return
    center, radius, is_paused = sph
    now_in = inside(ST.cur_pos, center, radius)
    if now_in:
        _hint_armed = True
        return
    if now_in is None or not _hint_armed or not inside(prev, center, radius):
        return
    csys, cpos = carrier_place()
    p = paused()
    stays = carrier_in(p, csys, cpos) if (is_paused and p) else inside(cpos, center, radius)
    if not stays or jump_planned():
        return
    _hint_armed = False
    text = hint_text(is_paused, csys or "?")
    logger.info("pause | %s", text)
    _status(text)
    _notice(text)


# ---------------------------------------------------------------- panel and overlay
def _status(text: str) -> None:
    """A line in the panel's status row."""
    panel._set_status(text)


def _notice(text: str) -> None:
    """One amber line in the overlay for NOTICE_S seconds (none without one)."""
    ov = getattr(ST, "overlay", None)
    if ov is not None:
        ov.show_notice([("SHBOX · " + text, overlay.COL["warn"])], seconds=NOTICE_S)


def _refresh() -> None:
    """Redraw the panel (main thread)."""
    uithread._ui(panel._refresh)


def build_button(bar: Any) -> Any:
    """The Pause / Resume button, right of Start in the panel's button row."""
    global _btn
    import tkinter as tk
    _btn = tk.Button(bar, text=LABEL_PAUSE, width=6, command=on_button)
    _btn.pack(side=tk.LEFT, padx=(3, 0))
    return _btn


def build_panel(frame: Any, row: int) -> None:
    """The paused-sphere line, hidden while nothing is paused."""
    global _v_line, _lbl_line
    import tkinter as tk
    _v_line = tk.StringVar(value="")
    _lbl_line = tk.Label(frame, textvariable=_v_line, anchor=tk.W, justify=tk.LEFT, wraplength=360)
    _lbl_line.grid(row=row, column=0, columnspan=2, sticky=tk.EW)
    _lbl_line.grid_remove()


def panel_line(p: Optional[Dict[str, Any]], pos: Optional[Sequence[float]]) -> str:
    """'PAUSED  <label> r 50 ly · 812 ly away' - or the return question."""
    if not p:
        return ""
    if p.get("returned_at"):
        return "PAUSED  %s - reached: Resume continues, Stop discards" % (p.get("label") or "?")
    d = None
    if pos and p.get("center"):
        d = max(0.0, math.dist(tuple(pos), tuple(p["center"])) - float(p["radius"]))
    away = " · %.0f ly away" % d if d else (" · inside" if d is not None else "")
    return "PAUSED  %s r %.0f ly%s" % (p.get("label") or "?", float(p["radius"]), away)


def refresh_panel() -> None:
    """The button's label and state and the paused line (main thread)."""
    p = paused()
    if _btn is not None:
        try:
            _btn.config(text=LABEL_RESUME if (p and not ST.active) else LABEL_PAUSE,
                        state="normal" if (ST.active or p) else "disabled")
        except Exception:
            pass
    if _v_line is not None and _lbl_line is not None:
        line = panel_line(p, ST.cur_pos) if not ST.active else ""
        _v_line.set(line)
        (_lbl_line.grid() if line else _lbl_line.grid_remove())
