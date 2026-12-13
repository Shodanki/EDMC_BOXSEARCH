# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
shipsync.py - the ship actually flown, when EDMC loses its Loadout (5.3)
=========================================================================
07.12.2026: the overlay showed the Panther's fuel and range all morning
while the commander flew an Eagle, an Asp and a Type-9; the FIS, which
reads the journal itself, was right. EDMC's "Ship Loadout" export was on
without an output folder, so EDMC crashed writing that file on every
Loadout before passing the event on - no plugin got one (EDMC's
EDMarketConnector.py journal_event: monitor.export_ship() comes first).

EDMC's own ship state is updated before that crash, so the next event
EDMC does pass on names the new ShipID. Then

  S1  a worker waits WAIT_S, reads the newest journal's Loadout of that
      ship (written since the last change of ship) and, unless EDMC passed
      it on meanwhile, the main thread feeds it through the plugin as if
      EDMC had (journal._resynced_loadout);
  S3  a jump the fuel model calls foreign (deepspace.FuelState.foreign_jump)
      asks the same, for the newest Loadout of any ship;
  H1  a Loadout that EDMC should have passed on (newer than its first
      event this session) is a lost one: one warning in EDMC's log, a line
      in the panel, a few lines on the overlay and - through the database's
      meta table (META_KEY) - a banner in the FIS. All of it goes when EDMC
      passes a Loadout on again.

A Loadout from before EDMC's first event (EDMC started while the game ran)
is taken quietly: EDMC never passes those on.

Sync is plain Python (tests/ship_sync.py). journal() and foreign_jump() run
on the main thread; the journal is read in a worker that reaches Tk only
through uithread._ui(). Only the journal folder is read.
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable, Dict, Iterable, List, Optional

from . import cockpitinfo
from . import journalscan
from . import maintenance
from . import panel
from . import situation
from . import uithread
from .state import ST, logger

# events that change the ship: its Loadout follows them in the journal
SWAP_EVENTS = ("ShipyardSwap", "ShipyardBuy", "ShipyardNew", "LoadGame")
ANY = "any"              # S3: the newest Loadout of whichever ship
RETRY_S = 30.0           # one look per ship this often at most
NOFIND_S = 5.0           # after a look that found nothing, the next this soon
WAIT_S = 2.0             # the worker waits this long: a Loadout EDMC passes on arrives meanwhile
META_KEY = "edmc_loadout_lost"
SHIP_KEY = "plugin_ship"   # H3: the ship the plugin applied last, for the FIS's cross-check
BOARD_S = 120.0          # s the overlay warning stays

Apply = Callable[[Dict[str, Any]], None]


class Sync:
    """What the plugin knows of the ship's Loadout, and what EDMC lost."""

    def __init__(self) -> None:
        self.seen_id: Any = None        # ShipID of the Loadout the plugin has
        self.seen_ts = ""               # and its journal time
        self.first_ts = ""              # journal time of EDMC's first event this session
        self.asked: Dict[Any, float] = {}
        self.lost = 0                   # Loadouts EDMC did not pass on, since the last it did
        self.ship = ""                  # the ship of the last lost one
        self.unconfirmed = ""           # S2: journal time of a ship taken from an older file, "" = confirmed

    def confirm(self) -> bool:
        """A LoadGame or Loadout confirms the ship. True when it was unconfirmed."""
        was = bool(self.unconfirmed)
        self.unconfirmed = ""
        return was

    def event(self, entry: Dict[str, Any]) -> None:
        """Every event EDMC passes on: the first one's time."""
        if not self.first_ts:
            self.first_ts = str(entry.get("timestamp") or "")

    def delivered(self, e: Dict[str, Any]) -> bool:
        """EDMC passed a Loadout on. True when that ends a run of lost ones."""
        self.seen_id, self.seen_ts = e.get("ShipID"), str(e.get("timestamp") or "")
        back = self.lost > 0
        self.lost, self.ship = 0, ""
        return back

    def wants(self, sid: Any, wall: float, plugin_sid: Any = None, force: bool = False) -> Any:
        """The ShipID whose Loadout to look up in the journal (ANY: the
        newest of any ship), or None: EDMC's ShipID is not the plugin's
        ship; force: a foreign jump (S3)."""
        have = self.seen_id if self.seen_id is not None else plugin_sid
        if force:
            key = sid if sid is not None else ANY
        elif sid is None or sid == have:
            return None
        else:
            key = sid
        if wall - self.asked.get(key, -1e18) < RETRY_S:
            return None
        self.asked[key] = wall
        return key

    def nothing(self, key: Any, wall: float) -> None:
        """A look found no Loadout (the swap was written, its Loadout not
        yet): the next may come after NOFIND_S."""
        self.asked[key] = wall - RETRY_S + NOFIND_S

    def accept(self, lo: Dict[str, Any], plugin_sid: Any = None) -> Optional[str]:
        """Main thread, a Loadout read from the journal: "lost" (EDMC should
        have passed it on), "start" (from before EDMC's first event) or None
        (the plugin has it already, or EDMC passed it on meanwhile)."""
        sid, ts = lo.get("ShipID"), str(lo.get("timestamp") or "")
        have = self.seen_id if self.seen_id is not None else plugin_sid
        if sid == have and (self.seen_id is None or ts <= self.seen_ts):
            return None
        self.seen_id, self.seen_ts = sid, ts
        if self.first_ts and ts >= self.first_ts:
            self.lost += 1
            self.ship = str(lo.get("ShipName") or "").strip() or str(lo.get("Ship") or "?")
            return "lost"
        return "start"


def newest_loadout(events: Iterable[Dict[str, Any]], sid: Any) -> Optional[Dict[str, Any]]:
    """The Loadout of ship sid (ANY: of any ship) since the journal's last
    change of ship - an older one of the same ship (flown earlier in the
    session) is not what EDMC lost."""
    best = None
    for e in events:
        ev = e.get("event")
        if ev in SWAP_EVENTS:
            best = None
        elif ev == "Loadout" and (sid == ANY or e.get("ShipID") == sid):
            best = e
    return best


def unconfirmed_since(newest: Iterable[Dict[str, Any]], ship: Any, ship_ts: str) -> Optional[str]:
    """S2: ship_ts when a ship is known (ship) but the newest journal holds
    neither LoadGame nor Loadout - it came from an older file - else None."""
    if ship is None:
        return None
    if any(e.get("event") in ("LoadGame", "Loadout") for e in newest):
        return None
    return ship_ts or None


def note_text(lost: int, ship: str, unconfirmed: str = "") -> str:
    """H1: the panel line while EDMC loses Loadouts; H2: while the ship is
    unconfirmed; else ""."""
    if not lost:
        if unconfirmed:
            return ("ship unconfirmed - the journal started without LoadGame, ship taken from %s; "
                    "relog to confirm" % unconfirmed)
        return ""
    return ("EDMC did not pass on the loadout of %s (%dx) - read from the journal. "
            "EDMC Settings > Output: 'Ship Loadout' on without a folder?" % (ship, lost))


SYNC = Sync()


def _plugin_sid() -> Any:
    ship = getattr(ST.fuel, "ship", None) if ST.fuel else None
    return ship[1] if isinstance(ship, tuple) and len(ship) > 1 else None


def journal(ev: str, entry: Dict[str, Any], state: Any, apply: Apply) -> None:
    """journal.journal_entry (main thread), every event EDMC passes on.
    Never raises."""
    try:
        SYNC.event(entry)
        if ev in ("LoadGame", "Loadout"):
            _confirm()
        if ev == "Loadout":
            if SYNC.delivered(entry):
                logger.info("ship | EDMC passes on Loadouts again")
                _show()
            return
        sid = state.get("ShipID") if isinstance(state, dict) else None
        key = SYNC.wants(sid, time.time(), _plugin_sid())
        if key is not None:
            _look(key, apply)
    except Exception:
        logger.exception("ship | sync failed")


def foreign_jump(why: str, entry: Dict[str, Any], state: Any, apply: Apply) -> None:
    """S3 (main thread): the jump just made fits not the plugin's ship -
    look for the newest Loadout. Never raises."""
    try:
        logger.info("fuel | jump to %s not learnt: %s - another ship?", entry.get("StarSystem"), why)
        sid = state.get("ShipID") if isinstance(state, dict) else None
        key = SYNC.wants(sid, time.time(), _plugin_sid(), force=True)
        if key is not None:
            _look(key, apply, forced=True)
    except Exception:
        logger.exception("ship | sync after a foreign jump failed")


def _look(key: Any, apply: Apply, forced: bool = False) -> None:
    uithread._run_async(_find, key, apply, forced, label="ship sync")


def _find(key: Any, apply: Apply, forced: bool) -> None:
    """Worker: after WAIT_S (EDMC passes a working Loadout on meanwhile;
    the game writes ShipyardSwap, ShipLocker, Loadout and EDMC's ShipID
    changes with the first), the newest journal's Loadout of that ship,
    handed to the main thread - which takes it only if EDMC did not."""
    time.sleep(WAIT_S)
    if uithread._shutting_down():
        return
    d = maintenance._journal_dir()
    files = journalscan.journal_files(d, last=1) if d else []
    needles = ('"Loadout"',) + tuple('"%s"' % e for e in SWAP_EVENTS)
    lo = newest_loadout(journalscan.read_events_matching(files, needles), key)
    if lo is None:
        logger.info("ship | no Loadout of %s in the newest journal%s",
                    "any ship" if key == ANY else "ship %s" % key,
                    " - the ship stays unclear" if forced else "")
        wall = time.time()
        uithread._ui(lambda: SYNC.nothing(key, wall))
        return
    uithread._ui(lambda: _take(lo, apply, forced))


def _take(lo: Dict[str, Any], apply: Apply, forced: bool) -> None:
    """Main thread: feed the Loadout read from the journal, unless the
    plugin has it by now."""
    how = SYNC.accept(lo, _plugin_sid())
    name = str(lo.get("ShipName") or "").strip() or lo.get("Ship")
    if how is None:
        _confirm()              # the newest journal's Loadout is the ship the plugin has: confirmed
        if forced:
            logger.info("ship | the newest Loadout is %s, the ship the plugin has - the jump stays "
                        "unexplained", name)
        return
    if how == "lost":
        logger.warning("ship | EDMC did not pass on the Loadout of %s (%s) - read from the journal. "
                       "EDMC's Settings > Output: 'Ship Loadout' export switched on without a folder? "
                       "EDMC then fails on every Loadout and no plugin gets it", name, lo.get("timestamp"))
    else:
        logger.info("ship | Loadout of %s (%s) taken from the journal", name, lo.get("timestamp"))
    apply(lo)
    _confirm()
    if how == "lost":
        _show()


def mark_unconfirmed(since: str) -> None:
    """S2 (main thread): the fuel bootstrap took the ship from an older
    journal, the newest holds no LoadGame - unconfirmed until the next
    LoadGame or Loadout."""
    if ST.fuel is not None and ST.fuel.ship_ts != since:
        return                  # a newer LoadGame/Loadout was fed meanwhile
    SYNC.unconfirmed = since
    if ST.fuel is not None:
        ST.fuel.unconfirmed = True
    logger.info("ship | the newest journal has no LoadGame - ship taken from %s, unconfirmed until the next login",
                since)
    _show()


def _confirm() -> None:
    """Main thread: a LoadGame or Loadout ends the unconfirmed state."""
    if SYNC.confirm():
        if ST.fuel is not None:
            ST.fuel.unconfirmed = False
        logger.info("ship | confirmed")
        _show()


def _show() -> None:
    """Main thread: the panel line, the overlay lines and the FIS note -
    or none of them once EDMC passes Loadouts on again."""
    ST.ship_note = note_text(SYNC.lost, SYNC.ship, SYNC.unconfirmed)
    if SYNC.lost:
        cockpitinfo._put("ship", situation.loadout_lost_lines(SYNC.ship), BOARD_S)
    elif SYNC.unconfirmed:
        cockpitinfo._put("ship", situation.unconfirmed_lines(SYNC.unconfirmed), BOARD_S)
    else:
        cockpitinfo._put("ship", [], 1.0)
    panel._refresh()
    doc = json.dumps({"ts": time.time(), "n": SYNC.lost, "ship": SYNC.ship}) if SYNC.lost else ""
    uithread._run_async(_store_meta, META_KEY, doc, label="ship note")


def publish_ship(lo: Dict[str, Any]) -> None:
    """H3 (main thread): the ship of a Loadout the plugin applied, for the
    FIS (meta SHIP_KEY) - it compares it with the Loadout it read itself.
    The database is written by a worker. Never raises."""
    try:
        doc = {"id": lo.get("ShipID"), "type": str(lo.get("Ship") or "").lower(),
               "name": str(lo.get("ShipName") or "").strip(), "ts": time.time()}
        uithread._run_async(_store_meta, SHIP_KEY, json.dumps(doc), label="ship note")
    except Exception:
        logger.exception("ship | publishing the ship failed")


def _store_meta(key: str, doc: str) -> None:
    """Worker: a note for the FIS in the database's meta table ("" = none)."""
    if ST.db is None:
        return
    with ST.lock:
        ST.db.set_meta(key, doc)


__all__: List[str] = ["Sync", "SYNC", "newest_loadout", "unconfirmed_since", "mark_unconfirmed", "note_text",
                      "journal", "foreign_jump", "publish_ship", "ANY", "META_KEY", "SHIP_KEY", "SWAP_EVENTS"]
