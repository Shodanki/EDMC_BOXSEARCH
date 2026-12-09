# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
Test helper (PoC B6): play a journal sequence through the plugin's EDMC hook
and catch what goes wrong where no test looks - in worker threads, in queued
UI updates and in the plugin's error log.

The idea comes from the test harness of dwomble/EDMC-PluginLib (MIT): event
replay with relative times, and a check that no background thread raised.
Nothing of its code is used; this is the plugin's own, small version on top
of plugin_pkg.

    import journal_replay as jr
    seq = jr.sequence([{"dt": 0, "event": "FSDJump", "StarSystem": "{sys}", ...},
                       {"dt": 30, "event": "FSSDiscoveryScan", ...}],
                      start="2027-01-15T09:00:00Z", sys="Replay Sys")
    with jr.Trouble() as trouble:
        jr.play(seq)
    assert not trouble.found, trouble.found
"""
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

ISO = "%Y-%m-%dT%H:%M:%SZ"


def _fill(v: Any, kw: Dict[str, Any]) -> Any:
    if isinstance(v, str) and "{" in v:
        return v.format(**kw)
    if isinstance(v, list):
        return [_fill(x, kw) for x in v]
    if isinstance(v, dict):
        return {k: _fill(x, kw) for k, x in v.items()}
    return v


def sequence(events: Iterable[Dict[str, Any]], start: str = "2027-01-15T09:00:00Z",
             **kw: Any) -> List[Dict[str, Any]]:
    """The events with real timestamps: "dt" is seconds after the one before
    (default 1); "{name}" in any string is filled from kw."""
    t = datetime.strptime(start, ISO).replace(tzinfo=timezone.utc)
    out = []
    for i, e in enumerate(events):
        e = dict(e)
        dt = float(e.pop("dt", 0 if i == 0 else 1))
        t += timedelta(seconds=dt)
        e = _fill(e, kw)
        e["timestamp"] = t.strftime(ISO)
        out.append(e)
    return out


def settle(timeout: float = 10.0) -> None:
    """Wait until the plugin's worker threads (SHBOX-*) are done - what the
    seconds between two journal events give them in the game."""
    for t in threading.enumerate():
        if t.name.startswith("SHBOX-") and t is not threading.current_thread():
            t.join(timeout=timeout)


def _ts(e: Dict[str, Any]) -> Optional[float]:
    try:
        return datetime.strptime(e["timestamp"], ISO).replace(tzinfo=timezone.utc).timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def play(events: Iterable[Dict[str, Any]], cmdr: str = "Cmdr", ui: bool = True,
         gap_s: float = 2.0) -> Dict[str, Any]:
    """Each event through journal.journal_entry, with the system and station
    EDMC would pass along; with ui, queued UI updates run right after each
    event, as EDMC's main loop would. Where gap_s or more of game time lies
    between two events, the workers finish first (settle): debounced work
    such as the route rebuild is done by then in the game too. The state
    dict at the end."""
    from SHBOXSEARCH import journal, uithread
    system: Optional[str] = None
    station: Optional[str] = None
    state: Dict[str, Any] = {}
    last: Optional[float] = None
    for e in events:
        now = _ts(e)
        if last is not None and now is not None and now - last >= gap_s:
            settle()
            if ui:
                uithread._ui_drain()
        last = now if now is not None else last
        ev = e.get("event")
        if ev in ("FSDJump", "Location", "CarrierJump") and e.get("StarSystem"):
            system = e["StarSystem"]
        if ev == "Docked":
            station = e.get("StationName")
        elif ev in ("Undocked", "FSDJump"):
            station = None
        journal.journal_entry(cmdr, False, system, station, dict(e), state)
        if ui:
            uithread._ui_drain()
    return state


class _Catch(logging.Handler):
    def __init__(self, found: List[str]) -> None:
        super().__init__(logging.ERROR)
        self.found = found

    def emit(self, record: logging.LogRecord) -> None:
        self.found.append("log: " + record.getMessage())


class Trouble:
    """Collects, while active: exceptions a thread did not catch, errors
    the plugin logged (its workers log and go on), and UI updates that
    raised. ``found`` lists them; empty is good."""

    def __init__(self) -> None:
        self.found: List[str] = []

    def __enter__(self) -> "Trouble":
        from SHBOXSEARCH.state import logger
        self._logger = logger
        self._handler = _Catch(self.found)
        logger.addHandler(self._handler)
        self._hook = threading.excepthook

        def hook(args: Any) -> None:
            self.found.append("thread %s: %r" % (args.thread.name if args.thread else "?", args.exc_value))
        threading.excepthook = hook
        return self

    def __exit__(self, *exc: Any) -> None:
        settle()                             # the workers this replay started
        threading.excepthook = self._hook
        self._logger.removeHandler(self._handler)
