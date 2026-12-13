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
Hidden while threatwarn.SHOW is False.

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
_logged: Dict[str, Any] = {"start": None, "level": 0, "closed": []}   # what the log has said already
_clock = time.time                                         # the tests set the clock


def _event_time(entry: Dict[str, Any]) -> float:
    """The event's own UTC time (the game writes it from the PC clock); now when it has none."""
    ts = entry.get("timestamp") if isinstance(entry, dict) else None
    try:
        return float(calendar.timegm(time.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S")))
    except (TypeError, ValueError, OverflowError):
        return _clock()


def _log(snap: Dict[str, Any]) -> None:
    """One INFO line when an encounter opens, rises to level 3 or closes (with its outcome)."""
    enc = snap.get("open")
    if enc is not None and (enc["start"], enc["level"]) != (_logged["start"], _logged["level"]):
        what = "rises to level 3" if enc["start"] == _logged["start"] else "opens at level %d" % enc["level"]
        logger.info("threat | encounter %s in %s (%d attackers)", what, enc["system"], len(enc["attackers"]))
        _logged["start"], _logged["level"] = enc["start"], enc["level"]
    for c in snap.get("closed") or []:
        if c["start"] not in _logged["closed"]:
            _logged["closed"].append(c["start"])
            del _logged["closed"][:-threatwarn.KEEP_CLOSED]
            logger.info("threat | encounter closed in %s: %s", c["system"], c["outcome"])


def facts(now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """facts["alerts"]["threat"] for the task flow, or None (nothing open, or the feature is hidden)."""
    if not threatwarn.SHOW:
        return None
    now = _clock() if now is None else now
    return threatwarn.nn_facts(threatwarn.view(WATCH.snapshot(), now))


def _show(now: float) -> None:
    """Put the open warning into the situation column, or take it away."""
    if not threatwarn.SHOW:
        return
    v = threatwarn.view(WATCH.snapshot(), now)
    lines = [(t, situation.COL[c]) for t, c in threatwarn.overlay_lines(v)]
    if v and lines:
        cockpitinfo._put("threat", lines, ttl=max(1.0, v["until"] - now))
    else:
        with cockpitinfo._lock:
            cockpitinfo.BOARD.drop("threat")
    cockpitinfo.draw()                       # at once, not on the 5 s tick (returns early with the overlay off)


def journal(ev: str, entry: Dict[str, Any]) -> bool:
    """A journal event (main thread, after it is stored). True when the warning changed. Never raises."""
    if not threatwarn.SHOW or ev not in threatwarn.EVENTS:
        return False
    try:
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
    if not threatwarn.SHOW:
        return False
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
