# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4 threat warning in the plugin: feeds threatwarn.Watch from the journal and
Status.json, puts the overlay lines into the situation column (cockpitinfo)
and hands the open warning to the task flow's emergency lists (taskstrip).

Main thread only, no worker, no after(), no Tk call, no network: EDMC calls
journal() and dashboard() on its main thread, and each call is O(1) for an
event the Watch ignores. The overlay is drawn by cockpitinfo (only when the
overlay is on); the cockpit displays and the FIS warn without it.

Known limit: after an EDMC start the system security stays unknown until the next Location or FSDJump
(the Watch learns it only from those events), so the help line says "Security unknown" until then.
"""
from __future__ import annotations

import calendar
import time
from typing import Any, Dict, Optional

from . import cockpitinfo
from . import situation
from . import threatwarn
from .state import logger

WATCH = threatwarn.Watch()
_logged: Dict[str, Any] = {"start": None, "level": 0, "closed": [], "shut": False}   # what the log has said
_clock = time.time                                         # the tests set the clock
_cargo: Dict[str, Optional[int]] = {"stolen": None}       # J2: stolen tonnes aboard, from the last Cargo list


def _scan(ev: str, entry: Dict[str, Any]) -> bool:
    """J2 (5.6.0): Cargo keeps the stolen tonnes; Scanned shows a short hint (a warning with stolen
    goods aboard) in the situation column. True when a hint was put up."""
    if ev == "Cargo":
        got = threatwarn.stolen_aboard(entry)
        if got is not None:
            _cargo["stolen"] = got
        return False
    lines = threatwarn.scan_lines(entry, _cargo["stolen"])
    logger.info("threat | scanned: %s (stolen aboard: %s t)", entry.get("ScanType"), _cargo["stolen"])
    cockpitinfo._put("scan", [(t, situation.COL[c]) for t, c in lines], ttl=threatwarn.SCAN_SHOW_S)
    cockpitinfo.draw()
    return True


def _event_time(entry: Dict[str, Any]) -> float:
    """The event's own UTC time (the game writes it from the PC clock); now when it has none."""
    ts = entry.get("timestamp") if isinstance(entry, dict) else None
    try:
        return float(calendar.timegm(time.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S")))
    except (TypeError, ValueError, OverflowError):
        return _clock()


def _open_word(enc: Dict[str, Any]) -> Optional[str]:
    """What the log says of the open encounter: it opens, resumes after a quiet close, rises; None: nothing new."""
    if enc["start"] != _logged["start"]:
        return "opens at level %d" % enc["level"]
    if _logged["shut"]:
        return "resumes"
    return "rises to level 3" if enc["level"] != _logged["level"] else None


def _log(snap: Dict[str, Any]) -> None:
    """One INFO line when an encounter opens, rises to level 3, resumes or closes (with its outcome).
    19.12.2026: a hit soon after a quiet close rejoins the encounter - the log says so and logs its next close
    too, instead of falling silent after the first close while the fight went on."""
    enc = snap.get("open")
    what = _open_word(enc) if enc is not None else None
    if what:
        logger.info("threat | encounter %s in %s (%d attackers)", what, enc["system"], len(enc["attackers"]))
        _logged["start"], _logged["level"], _logged["shut"] = enc["start"], enc["level"], False
    for c in snap.get("closed") or []:
        key = (c["start"], c["end"])
        if key not in _logged["closed"]:
            _logged["closed"].append(key)
            del _logged["closed"][:-threatwarn.KEEP_CLOSED]
            _logged["shut"] = _logged["shut"] or c["start"] == _logged["start"]
            logger.info("threat | encounter closed in %s: %s", c["system"], c["outcome"])


def facts(now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """facts["alerts"]["threat"] for the task flow, or None (nothing open)."""
    now = _clock() if now is None else now
    return threatwarn.nn_facts(threatwarn.view(WATCH.snapshot(), now))


def _show(now: float) -> None:
    """Put the open warning into the situation column, or take it away."""
    v = threatwarn.view(WATCH.snapshot(), now)
    lines = [(t, situation.COL[c]) for t, c in threatwarn.overlay_lines(v)]
    if v and lines:
        cockpitinfo._put("threat", lines, ttl=max(1.0, v["until"] - now))
    else:
        with cockpitinfo._lock:
            cockpitinfo.BOARD.drop("threat")
    cockpitinfo.draw()                       # at once, not on the 5 s tick (returns early with the overlay off)


def journal(ev: str, entry: Dict[str, Any], here: Optional[str] = None) -> bool:
    """A journal event (main thread, after it is stored). True when the warning changed. ``here``: the
    system EDMC knows, for an EDMC started mid-session (19.12.2026). Never raises."""
    if ev in ("Scanned", "Cargo"):
        try:
            _scan(ev, entry)                 # its own column item - the threat list is not touched
        except Exception:
            logger.debug("threat | %s failed", ev, exc_info=True)
        return False
    if ev not in threatwarn.EVENTS:
        return False
    try:
        WATCH.note_system(here)
        if not WATCH.feed(ev, entry, _event_time(entry)):
            return False
        _log(WATCH.snapshot())
        _show(_clock())
        return True
    except Exception:
        logger.debug("threat | %s failed", ev, exc_info=True)
        return False


def dashboard(entry: Dict[str, Any]) -> bool:
    """Status.json (main thread): the shields bit, and a quiet encounter closes. True when the warning changed."""
    try:
        now = _clock()
        changed = WATCH.status((entry or {}).get("Flags"))
        changed = WATCH.tick(now) or changed
        if changed:
            _log(WATCH.snapshot())
            _show(now)
        return changed
    except Exception:
        logger.debug("threat | dashboard failed", exc_info=True)
        return False
